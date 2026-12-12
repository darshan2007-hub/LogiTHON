"""Controlled, shipment-authorized backend tool suite executed on behalf of Gemini tool calls."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from app.blocker_service import BlockerService
from app.chatbot.chatbot_schemas import ChatSourceReference
from app.chatbot.document_retriever import DocumentRetriever, _as_str, _extract_page_num
from app.coordinator_service import CoordinatorService
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.document_service import DocumentService
from app.schemas import CollaborationStatus, DocumentMetadata, LogisticsPlanResponse
from app.update_service import UpdateService

logger = logging.getLogger(__name__)


class AuthorizedLogisticsToolkit:
    """Executes authorized logistics, tracking, party, document, and workflow tools for one actor."""

    def __init__(
        self,
        *,
        actor_id: str,
        data_loader: LogisticsDataLoader,
        document_service: DocumentService,
        blocker_service: BlockerService,
        update_service: UpdateService,
        coordinator_service: CoordinatorService,
        retriever: DocumentRetriever,
        reference_time: Optional[datetime] = None,
    ) -> None:
        self.actor_id = actor_id
        self.data_loader = data_loader
        self.document_service = document_service
        self.blocker_service = blocker_service
        self.update_service = update_service
        self.coordinator_service = coordinator_service
        self.retriever = retriever
        self.now = reference_time or datetime.now(timezone.utc)

        # Telemetry & structured response payload collected across tool calls in one request
        self.collected_data: Dict[str, Any] = {}
        self.collected_sources: List[ChatSourceReference] = []
        self._seen_source_keys: Set[Tuple[str, Optional[int]]] = set()
        self.warnings: List[str] = []
        self.called_tools: List[str] = []
        self.resolved_shipment_id: Optional[str] = None
        self.detected_intent: str = "general_logistics_query"

    # ------------------------------------------------------------------
    # Authorization Gate (Strictly Server-Side)
    # ------------------------------------------------------------------

    def _is_actor_authorized(self, plan: LogisticsPlanResponse) -> bool:
        if plan.exporter_id == self.actor_id:
            return True
        collabs = self.data_loader.list_collaborations(shipment_id=plan.shipment_id)
        return any(
            c.status == CollaborationStatus.ACCEPTED
            and c.partner_user_id is not None
            and c.partner_user_id == self.actor_id
            for c in collabs
        )

    def _authorized_plans(self) -> List[LogisticsPlanResponse]:
        all_plans = self.data_loader.list_plans()
        return [p for p in all_plans if self._is_actor_authorized(p)]

    def _require_authorized_shipment(self, shipment_id: str) -> LogisticsPlanResponse:
        clean_id = (shipment_id or "").strip()
        if not clean_id:
            raise ValueError("shipment_id is required.")
        plan = self.data_loader.get_plan(clean_id)
        if plan is None:
            raise RecordNotFoundError(f"Shipment '{clean_id}' was not found in the backend.")
        if not self._is_actor_authorized(plan):
            raise PermissionError(
                f"Access denied: user '{self.actor_id}' is not authorized for shipment '{clean_id}'."
            )
        self.resolved_shipment_id = clean_id
        return plan

    def _add_source(self, src: ChatSourceReference) -> None:
        key = (src.document_id, src.page)
        if key not in self._seen_source_keys:
            self._seen_source_keys.add(key)
            self.collected_sources.append(src)

    def _doc_to_dict(self, doc: DocumentMetadata, *, is_latest: bool = True) -> Dict[str, Any]:
        up_ts = doc.upload_timestamp.isoformat()
        src = ChatSourceReference(
            document_id=doc.document_id,
            filename=doc.original_filename,
            page=1,
            source_type="document",
            document_type=_as_str(doc.document_type),
            upload_timestamp=up_ts,
            processing_status=_as_str(doc.processing_status),
            validation_status=_as_str(doc.validation_status),
            download_url=f"/api/v1/documents/{doc.document_id}/download",
        )
        self._add_source(src)
        return {
            "document_id": doc.document_id,
            "shipment_id": doc.shipment_id,
            "filename": doc.original_filename,
            "document_type": _as_str(doc.document_type),
            "file_format": doc.file_format,
            "file_size": doc.file_size,
            "upload_timestamp": up_ts,
            "uploaded_by": doc.uploaded_by,
            "processing_status": _as_str(doc.processing_status),
            "validation_status": _as_str(doc.validation_status),
            "is_latest": is_latest,
            "download_url": f"/api/v1/documents/{doc.document_id}/download",
        }

    # ------------------------------------------------------------------
    # Shipment & Tracking Tools
    # ------------------------------------------------------------------

    def get_shipment_details(self, shipment_id: str) -> Dict[str, Any]:
        """Return full authorized shipment summary, cargo metrics, ports, and routes."""
        self.detected_intent = "get_shipment_details"
        plan = self._require_authorized_shipment(shipment_id)
        origin = plan.origin_port_recommendations[0] if plan.origin_port_recommendations else None
        dest = (
            plan.destination_port_recommendations[0]
            if plan.destination_port_recommendations
            else None
        )
        route = plan.route_recommendations[0] if plan.route_recommendations else None

        details = {
            "shipment_id": plan.shipment_id,
            "exporter_id": plan.exporter_id,
            "planning_status": _as_str(plan.planning_status),
            "generated_at": plan.generated_at.isoformat(),
            "cargo_type": plan.shipment_analysis.cargo_type,
            "cargo_category": plan.shipment_analysis.cargo_category,
            "recommended_mode": _as_str(plan.shipment_analysis.recommended_mode),
            "package_count": plan.shipment_analysis.package_count,
            "package_type": plan.shipment_analysis.package_type,
            "total_weight_kg": plan.shipment_analysis.total_weight_kg,
            "cargo_ready_date": str(plan.shipment_analysis.cargo_ready_date)
            if plan.shipment_analysis.cargo_ready_date
            else None,
            "origin_port": f"{origin.port_name} ({origin.port_code})" if origin else None,
            "destination_port": f"{dest.port_name} ({dest.port_code})" if dest else None,
            "primary_route": f"{route.origin_port_code} -> {route.destination_port_code}"
            if route
            else None,
            "summary": plan.summary,
            "warnings": plan.warnings,
            "expected_delivery_date": None,  # Not fabricated unless in extracted document
        }

        # Check extracted documents for any container or delivery date field
        for doc in self.data_loader.list_documents(plan.shipment_id):
            try:
                ext = self.data_loader.get_document_extraction(doc.document_id)
                if "container_details" in ext.fields and ext.fields["container_details"].value:
                    details["container_number"] = str(ext.fields["container_details"].value)
            except RecordNotFoundError:
                pass

        self.collected_data["shipment"] = details
        return details

    def search_shipments(
        self, query: str = "", filter_status: str = "", include_previous: bool = False
    ) -> Dict[str, Any]:
        """Search actor's authorized shipments by text, delay/status filter, or chronological order."""
        self.detected_intent = "search_shipments"
        plans = self._authorized_plans()
        q = (query or "").strip().lower()
        fs = (filter_status or "").strip().lower()

        matches: List[Dict[str, Any]] = []
        for idx, p in enumerate(plans):
            blockers = self.data_loader.list_blockers(shipment_id=p.shipment_id)
            has_open_blocker = any(_as_str(b.status) in ("open", "in_progress", "escalated", "reopened") for b in blockers)
            origin = p.origin_port_recommendations[0].port_name if p.origin_port_recommendations else ""
            dest = p.destination_port_recommendations[0].port_name if p.destination_port_recommendations else ""

            if fs == "delayed" and not has_open_blocker:
                continue
            if q and not include_previous:
                haystack = " ".join(
                    [
                        p.shipment_id,
                        p.shipment_analysis.cargo_type,
                        p.shipment_analysis.cargo_category,
                        origin,
                        dest,
                        p.summary or "",
                    ]
                ).lower()
                if q not in haystack and q not in ("latest", "previous", "all"):
                    continue

            matches.append(
                {
                    "shipment_id": p.shipment_id,
                    "cargo_type": p.shipment_analysis.cargo_type,
                    "planning_status": _as_str(p.planning_status),
                    "origin_port": origin or None,
                    "destination_port": dest or None,
                    "generated_at": p.generated_at.isoformat(),
                    "active_blockers_count": sum(
                        1
                        for b in blockers
                        if _as_str(b.status) in ("open", "in_progress", "escalated", "reopened")
                    ),
                    "chronological_rank": idx + 1,
                }
            )

        if include_previous or q == "previous":
            # Skip index 0 (latest) if >1 authorized shipment exists and caller wants the previous one
            previous = matches[1] if len(matches) > 1 else (matches[0] if matches else None)
            if previous:
                self.resolved_shipment_id = previous["shipment_id"]
            self.collected_data["shipments"] = matches
            return {"count": len(matches), "previous_shipment": previous, "shipments": matches}

        if len(matches) == 1:
            self.resolved_shipment_id = matches[0]["shipment_id"]
        self.collected_data["shipments"] = matches
        return {"count": len(matches), "shipments": matches}

    def get_shipment_status(self, shipment_id: str) -> Dict[str, Any]:
        """Return current planning status, coordination phase, and active blockers."""
        self.detected_intent = "get_shipment_status"
        plan = self._require_authorized_shipment(shipment_id)
        coord = self.data_loader.get_coordination_state(shipment_id)
        blockers = self.data_loader.list_blockers(shipment_id=shipment_id)
        result = {
            "shipment_id": shipment_id,
            "planning_status": _as_str(plan.planning_status),
            "coordination_phase": _as_str(coord.coordination_phase) if coord else None,
            "readiness_status": _as_str(coord.coordination_phase) if coord else None,
            "active_blocker_count": len(
                [b for b in blockers if _as_str(b.status) in ("open", "in_progress", "escalated", "reopened")]
            ),
            "generated_at": plan.generated_at.isoformat(),
        }
        self.collected_data["shipment"] = {**self.get_shipment_details(shipment_id), **result}
        return result

    def get_shipment_tracking(self, shipment_id: str, limit: int = 10) -> Dict[str, Any]:
        """Return latest recorded tracking, coordination, update, and activity events honestly."""
        self.detected_intent = "get_shipment_tracking"
        plan = self._require_authorized_shipment(shipment_id)

        coord = self.data_loader.get_coordination_state(shipment_id)
        updates = self.update_service.list_shipment_updates(shipment_id).updates
        activities = self.data_loader.list_activities(shipment_id=shipment_id)

        timeline: List[Dict[str, Any]] = []
        for act in activities:
            timeline.append(
                {
                    "timestamp": act.timestamp.isoformat(),
                    "event_type": _as_str(act.action),
                    "description": act.description,
                    "actor": act.actor_id,
                    "source": "activity_log",
                }
            )
        for upd in updates:
            timeline.append(
                {
                    "timestamp": upd.created_at.isoformat(),
                    "event_type": _as_str(upd.update_category),
                    "description": f"{upd.title}: {upd.message}",
                    "actor": "UpdateAgent",
                    "source": "shipment_update",
                }
            )
        timeline.sort(key=lambda x: x["timestamp"], reverse=True)
        limited = timeline[: max(1, min(limit, 25))]

        origin = plan.origin_port_recommendations[0].port_name if plan.origin_port_recommendations else None
        dest = (
            plan.destination_port_recommendations[0].port_name
            if plan.destination_port_recommendations
            else None
        )
        tracking = {
            "shipment_id": shipment_id,
            "live_carrier_tracking_integrated": False,
            "tracking_note": (
                "Live third-party ocean carrier AIS/GPS tracking is not integrated; "
                "showing latest events recorded in LogiTHON."
            ),
            "current_recorded_status": _as_str(coord.coordination_phase) if coord else _as_str(plan.planning_status),
            "origin": origin,
            "destination": dest,
            "latest_event": limited[0] if limited else None,
            "events": limited,
        }
        self.collected_data["tracking"] = tracking
        return tracking

    def get_container_details(
        self, container_number: str, shipment_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Search authorized shipments and documents for a specific container number."""
        self.detected_intent = "track_container"
        target_cn = (container_number or "").strip().upper()
        if not target_cn:
            raise ValueError("container_number is required.")

        plans = (
            [self._require_authorized_shipment(shipment_id)]
            if shipment_id
            else self._authorized_plans()
        )
        matches: List[Dict[str, Any]] = []
        for p in plans:
            for doc in self.data_loader.list_documents(p.shipment_id):
                matched = False
                matched_text = None
                try:
                    ext = self.data_loader.get_document_extraction(doc.document_id)
                    cfield = ext.fields.get("container_details")
                    if cfield and cfield.value and target_cn in str(cfield.value).upper():
                        matched = True
                        matched_text = str(cfield.value)
                except RecordNotFoundError:
                    pass
                if not matched:
                    chunks, _ = self.retriever._chunk_raw_segments(doc)
                    for pg, txt in chunks:
                        if target_cn in txt.upper():
                            matched = True
                            matched_text = txt[:250]
                            self._add_source(
                                ChatSourceReference(
                                    document_id=doc.document_id,
                                    filename=doc.original_filename,
                                    page=pg,
                                    source_type="document",
                                )
                            )
                            break
                if matched:
                    self._doc_to_dict(doc)
                    tracking = self.get_shipment_tracking(p.shipment_id, limit=5)
                    matches.append(
                        {
                            "container_number": target_cn,
                            "shipment_id": p.shipment_id,
                            "document_id": doc.document_id,
                            "filename": doc.original_filename,
                            "matched_detail": matched_text,
                            "tracking": tracking,
                        }
                    )

        return {
            "container_number": target_cn,
            "found": len(matches) > 0,
            "live_carrier_tracking_integrated": False,
            "note": (
                "Matched recorded shipment documents."
                if matches
                else f"No shipment document or booking record in your authorized workspace references container '{target_cn}'."
            ),
            "matches": matches,
        }

    def get_shipment_history(self, shipment_id: str) -> Dict[str, Any]:
        """Return full chronological shipment activity & event history."""
        self.detected_intent = "get_shipment_history"
        self._require_authorized_shipment(shipment_id)
        activities = self.data_loader.list_activities(shipment_id=shipment_id)
        events = [
            {
                "timestamp": a.timestamp.isoformat(),
                "event_type": _as_str(a.action),
                "description": a.description,
                "actor": a.actor_id,
                "related_record_id": a.related_record_id,
            }
            for a in activities
        ]
        events.sort(key=lambda e: e["timestamp"], reverse=True)
        self.collected_data["tracking"] = {
            "shipment_id": shipment_id,
            "live_carrier_tracking_integrated": False,
            "events": events,
        }
        return {"shipment_id": shipment_id, "count": len(events), "events": events}

    # ------------------------------------------------------------------
    # Party Identification Tools (Strict Role Separation + Conflict Checks)
    # ------------------------------------------------------------------

    def _collect_party_evidence(self, shipment_id: str) -> Dict[str, Any]:
        plan = self._require_authorized_shipment(shipment_id)
        docs = self.data_loader.list_documents(shipment_id)

        parties: Dict[str, List[Dict[str, str]]] = {
            "exporter": [{"value": plan.exporter_id, "source": f"Shipment Plan ({shipment_id})"}],
            "importer": [],
            "shipper": [],
            "consignee": [],
            "notify_party": [],
        }

        for doc in docs:
            try:
                ext = self.data_loader.get_document_extraction(doc.document_id)
            except RecordNotFoundError:
                continue
            self._doc_to_dict(doc)
            f = ext.fields
            if f.get("exporter_name") and f["exporter_name"].value:
                addr = (
                    f" ({f['exporter_address'].value})"
                    if f.get("exporter_address") and f["exporter_address"].value
                    else ""
                )
                parties["exporter"].append(
                    {
                        "value": f"{f['exporter_name'].value}{addr}",
                        "source": f"{doc.original_filename} ({doc.document_id})",
                    }
                )
            if f.get("shipper") and f["shipper"].value:
                parties["shipper"].append(
                    {
                        "value": str(f["shipper"].value),
                        "source": f"{doc.original_filename} ({doc.document_id})",
                    }
                )
            if f.get("consignee_name") and f["consignee_name"].value:
                addr = (
                    f" ({f['consignee_address'].value})"
                    if f.get("consignee_address") and f["consignee_address"].value
                    else ""
                )
                parties["consignee"].append(
                    {
                        "value": f"{f['consignee_name'].value}{addr}",
                        "source": f"{doc.original_filename} ({doc.document_id})",
                    }
                )
            if f.get("consignee") and f["consignee"].value:
                parties["consignee"].append(
                    {
                        "value": str(f["consignee"].value),
                        "source": f"{doc.original_filename} ({doc.document_id})",
                    }
                )
            if f.get("notify_party") and f["notify_party"].value:
                parties["notify_party"].append(
                    {
                        "value": str(f["notify_party"].value),
                        "source": f"{doc.original_filename} ({doc.document_id})",
                    }
                )

            # Check raw text explicitly for Importer lines since Schema uses consignee_name/buyer
            chunks, _ = self.retriever._chunk_raw_segments(doc)
            for _, txt in chunks:
                for line in txt.splitlines():
                    m = re.match(r"^\s*importer(?:\s+name)?\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
                    if m:
                        parties["importer"].append(
                            {
                                "value": m.group(1).strip(),
                                "source": f"{doc.original_filename} ({doc.document_id})",
                            }
                        )

        conflicts: Dict[str, bool] = {}
        for role_key, entries in parties.items():
            # Compare distinct document-extracted values (excluding plain ID plan fallback for exporter)
            doc_vals = {
                e["value"].split(" (")[0].strip().lower()
                for e in entries
                if not e["source"].startswith("Shipment Plan")
            }
            conflicts[role_key] = len(doc_vals) > 1

        structured_parties = {
            "shipment_id": shipment_id,
            "parties": parties,
            "conflicts": conflicts,
        }
        self.collected_data["parties"] = structured_parties
        return structured_parties

    def get_exporter_details(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_exporter_details"
        info = self._collect_party_evidence(shipment_id)
        return {
            "shipment_id": shipment_id,
            "role": "exporter",
            "records": info["parties"]["exporter"],
            "has_conflict": info["conflicts"]["exporter"],
        }

    def get_importer_details(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_importer_details"
        info = self._collect_party_evidence(shipment_id)
        return {
            "shipment_id": shipment_id,
            "role": "importer",
            "records": info["parties"]["importer"],
            "consignee_records": info["parties"]["consignee"],
            "note": (
                "No explicit 'Importer' field recorded separately; see consignee_records if applicable."
                if not info["parties"]["importer"]
                else None
            ),
        }

    def get_consignee_details(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_consignee_details"
        info = self._collect_party_evidence(shipment_id)
        return {
            "shipment_id": shipment_id,
            "role": "consignee",
            "records": info["parties"]["consignee"],
            "notify_party_records": info["parties"]["notify_party"],
            "has_conflict": info["conflicts"]["consignee"],
        }

    def get_shipper_details(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_shipper_details"
        info = self._collect_party_evidence(shipment_id)
        return {
            "shipment_id": shipment_id,
            "role": "shipper",
            "records": info["parties"]["shipper"],
            "exporter_records": info["parties"]["exporter"],
            "has_conflict": info["conflicts"]["shipper"],
        }

    # ------------------------------------------------------------------
    # Document & Historical Document Tools
    # ------------------------------------------------------------------

    def list_shipment_documents(
        self,
        shipment_id: str,
        days_back: Optional[int] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List documents for an authorized shipment with optional actual timestamp range filter."""
        self.detected_intent = "list_documents"
        self._require_authorized_shipment(shipment_id)
        docs = self.document_service.list_shipment_documents(shipment_id).documents

        start_dt: Optional[datetime] = None
        end_dt: Optional[datetime] = None
        if days_back is not None and days_back > 0:
            start_dt = self.now - timedelta(days=int(days_back))
        if date_from:
            start_dt = datetime.fromisoformat(date_from.replace("Z", "+00:00"))
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=timezone.utc)
        if date_to:
            end_dt = datetime.fromisoformat(date_to.replace("Z", "+00:00"))
            if end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=timezone.utc)

        # Mark latest per document_type chronologically
        sorted_docs = sorted(docs, key=lambda d: d.upload_timestamp, reverse=True)
        seen_types: Set[str] = set()
        results: List[Dict[str, Any]] = []
        for d in sorted_docs:
            dtype = _as_str(d.document_type)
            is_latest = dtype not in seen_types
            seen_types.add(dtype)

            ts = d.upload_timestamp if d.upload_timestamp.tzinfo else d.upload_timestamp.replace(tzinfo=timezone.utc)
            if start_dt and ts < start_dt:
                continue
            if end_dt and ts > end_dt:
                continue
            results.append(self._doc_to_dict(d, is_latest=is_latest))

        self.collected_data["documents"] = results
        return {"shipment_id": shipment_id, "count": len(results), "documents": results}

    def search_documents(self, query: str, shipment_id: Optional[str] = None) -> Dict[str, Any]:
        """Search documents across authorized shipment(s) by filename, type, or extracted content."""
        self.detected_intent = "search_documents"
        plans = (
            [self._require_authorized_shipment(shipment_id)]
            if shipment_id
            else self._authorized_plans()
        )
        q = (query or "").strip().lower()
        matches: List[Dict[str, Any]] = []
        for p in plans:
            for d in self.data_loader.list_documents(p.shipment_id):
                matched = q in d.original_filename.lower() or q in _as_str(d.document_type).lower()
                if not matched:
                    try:
                        ext = self.data_loader.get_document_extraction(d.document_id)
                        if any(q in str(v.value).lower() for v in ext.fields.values() if v.value is not None):
                            matched = True
                    except RecordNotFoundError:
                        pass
                if not matched:
                    chunks, _ = self.retriever._chunk_raw_segments(d)
                    if any(q in txt.lower() for _, txt in chunks):
                        matched = True
                if matched:
                    matches.append(self._doc_to_dict(d))

        self.collected_data["documents"] = matches
        return {"query": query, "count": len(matches), "documents": matches}

    def get_document_details(self, document_id: str) -> Dict[str, Any]:
        """Retrieve metadata and validation details for one authorized document."""
        self.detected_intent = "get_document_details"
        doc = self.document_service.get_document(document_id)
        self._require_authorized_shipment(doc.shipment_id)
        info = self._doc_to_dict(doc)
        try:
            val = self.document_service.get_validation(document_id)
            info["validation_errors"] = [e.message for e in val.errors]
            info["validation_warnings"] = [w.message for w in val.warnings]
        except RecordNotFoundError:
            info["validation_errors"] = []
            info["validation_warnings"] = []
        self.collected_data["documents"] = [info]
        return info

    def get_document_history(
        self, shipment_id: Optional[str] = None, document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Return chronological document upload history & human review audit trail, marking historical vs latest."""
        self.detected_intent = "get_document_history"
        target_shipment = shipment_id
        if document_id and not target_shipment:
            target_doc = self.document_service.get_document(document_id)
            target_shipment = target_doc.shipment_id
        if not target_shipment:
            raise ValueError("Either shipment_id or document_id must be provided.")

        self._require_authorized_shipment(target_shipment)
        docs = self.document_service.list_shipment_documents(target_shipment).documents
        if document_id:
            docs = [d for d in docs if d.document_id == document_id]

        sorted_docs = sorted(docs, key=lambda d: d.upload_timestamp, reverse=True)
        seen_types: Set[str] = set()
        versions: List[Dict[str, Any]] = []
        for idx, d in enumerate(sorted_docs):
            dtype = _as_str(d.document_type)
            is_latest = dtype not in seen_types
            seen_types.add(dtype)
            reviews = self.data_loader.list_document_reviews(d.document_id)
            entry = self._doc_to_dict(d, is_latest=is_latest)
            entry["version_label"] = "Latest Active" if is_latest else f"Historical Snapshot (#{len(sorted_docs) - idx})"
            entry["review_history"] = [
                {
                    "review_id": r.review_id,
                    "reviewer_id": r.reviewer_id,
                    "reviewed_at": r.reviewed_at.isoformat(),
                    "notes": r.notes,
                    "decision_count": len(r.decisions),
                }
                for r in reviews
            ]
            versions.append(entry)

        doc_activities = [
            {
                "timestamp": a.timestamp.isoformat(),
                "action": _as_str(a.action),
                "description": a.description,
                "related_record_id": a.related_record_id,
            }
            for a in self.data_loader.list_activities(shipment_id=target_shipment)
            if "document" in _as_str(a.action).lower()
        ]
        doc_activities.sort(key=lambda x: x["timestamp"], reverse=True)

        self.collected_data["documents"] = versions
        return {
            "shipment_id": target_shipment,
            "total_versions": len(versions),
            "versions": versions,
            "activity_history": doc_activities,
        }

    def get_document_extracted_content(self, document_id: str) -> Dict[str, Any]:
        """Retrieve extracted structured fields and raw text content safely via DocumentService."""
        self.detected_intent = "summarize_document"
        doc = self.document_service.get_document(document_id)
        self._require_authorized_shipment(doc.shipment_id)
        doc_dict = self._doc_to_dict(doc)

        extracted: Dict[str, Any] = {}
        try:
            ext = self.document_service.get_extraction(document_id)
            for fname, fval in ext.fields.items():
                if fval.value is not None:
                    extracted[fname] = {
                        "value": fval.value,
                        "confidence": fval.confidence,
                        "page": _extract_page_num(fval.source_reference),
                    }
        except RecordNotFoundError:
            pass

        raw_chunks, warn = self.retriever._chunk_raw_segments(doc)
        if warn:
            self.warnings.append(warn)
        raw_text_preview = "\n".join(txt for _, txt in raw_chunks[:4])[:2500]
        for pg, _ in raw_chunks[:3]:
            if pg:
                self._add_source(
                    ChatSourceReference(
                        document_id=doc.document_id,
                        filename=doc.original_filename,
                        page=pg,
                        source_type="document",
                        download_url=f"/api/v1/documents/{doc.document_id}/download",
                    )
                )

        self.collected_data["documents"] = [doc_dict]
        return {
            "document": doc_dict,
            "extracted_fields": extracted,
            "untrusted_content_block": (
                f"<untrusted_document_content>\n{raw_text_preview}\n</untrusted_document_content>"
                if raw_text_preview
                else "No readable text available."
            ),
            "storage_warning": warn,
        }

    def get_missing_documents(self, shipment_id: str) -> Dict[str, Any]:
        """Check configured checklist and return missing/required document types."""
        self.detected_intent = "get_missing_documents"
        self._require_authorized_shipment(shipment_id)
        try:
            reqs = self.document_service.get_requirements(shipment_id)
            return {
                "shipment_id": shipment_id,
                "checklist_configured": True,
                "required_document_types": [_as_str(t) for t in reqs.required_document_types],
                "missing_document_types": [_as_str(t) for t in reqs.missing_document_types],
            }
        except RecordNotFoundError:
            docs = self.document_service.list_shipment_documents(shipment_id).documents
            return {
                "shipment_id": shipment_id,
                "checklist_configured": False,
                "uploaded_types": [_as_str(d.document_type) for d in docs],
                "missing_document_types": [],
                "note": "No mandatory document checklist has been explicitly configured on the backend for this shipment yet.",
            }

    # ------------------------------------------------------------------
    # Workflow, Blocker, Customs, & Collaborator Tools
    # ------------------------------------------------------------------

    def get_shipment_blockers(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_shipment_blockers"
        self._require_authorized_shipment(shipment_id)
        blockers = self.blocker_service.list_shipment_blockers(shipment_id).blockers
        items = [
            {
                "blocker_id": b.blocker_id,
                "title": b.title,
                "description": b.description,
                "severity": _as_str(b.severity),
                "status": _as_str(b.status),
                "category": _as_str(b.category),
                "recommended_action": b.recommended_action,
                "detected_at": b.detected_at.isoformat(),
            }
            for b in blockers
        ]
        self.collected_data["blockers"] = items
        return {"shipment_id": shipment_id, "count": len(items), "blockers": items}

    def get_workflow_updates(self, shipment_id: str, limit: int = 5) -> Dict[str, Any]:
        self.detected_intent = "get_workflow_updates"
        self._require_authorized_shipment(shipment_id)
        updates = self.update_service.list_shipment_updates(shipment_id).updates
        sorted_updates = sorted(updates, key=lambda u: u.created_at, reverse=True)
        items = [
            {
                "update_id": u.update_id,
                "title": u.title,
                "message": u.message,
                "category": _as_str(u.update_category),
                "severity": _as_str(u.severity),
                "created_at": u.created_at.isoformat(),
            }
            for u in sorted_updates[: max(1, min(limit, 20))]
        ]
        self.collected_data["updates"] = items
        return {"shipment_id": shipment_id, "count": len(items), "updates": items}

    def get_customs_clearance_status(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_customs_clearance_status"
        self._require_authorized_shipment(shipment_id)
        docs = self.document_service.list_shipment_documents(shipment_id).documents
        blockers = self.blocker_service.list_shipment_blockers(shipment_id).blockers
        coord = self.data_loader.get_coordination_state(shipment_id)
        customs_blockers = [
            {"title": b.title, "status": _as_str(b.status), "severity": _as_str(b.severity)}
            for b in blockers
            if "custom" in b.title.lower() or "document" in _as_str(b.category).lower()
        ]
        doc_summary = [self._doc_to_dict(d) for d in docs]
        self.collected_data["documents"] = doc_summary
        return {
            "shipment_id": shipment_id,
            "coordination_phase": _as_str(coord.coordination_phase) if coord else None,
            "readiness_status": _as_str(coord.coordination_phase) if coord else None,
            "documents_count": len(docs),
            "customs_related_blockers": customs_blockers,
        }

    def get_shipment_collaborators(self, shipment_id: str) -> Dict[str, Any]:
        self.detected_intent = "get_shipment_collaborators"
        self._require_authorized_shipment(shipment_id)
        collabs = self.data_loader.list_collaborations(shipment_id=shipment_id)
        items = [
            {
                "collaboration_id": c.collaboration_id,
                "partner_id": c.partner_id,
                "partner_name": c.partner_name,
                "service_type": _as_str(c.partner_service_type),
                "status": _as_str(c.status),
                "responsibility": c.requested_responsibility,
            }
            for c in collabs
        ]
        self.collected_data["collaborators"] = items
        return {"shipment_id": shipment_id, "count": len(items), "collaborators": items}

    # ------------------------------------------------------------------
    # Safe Dispatcher Registry
    # ------------------------------------------------------------------

    def dispatch(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Execute an explicitly registered backend tool safely, returning structured JSON."""
        registry: Dict[str, Callable[..., Dict[str, Any]]] = {
            "get_shipment_details": self.get_shipment_details,
            "search_shipments": self.search_shipments,
            "get_shipment_status": self.get_shipment_status,
            "get_shipment_tracking": self.get_shipment_tracking,
            "get_container_details": self.get_container_details,
            "get_shipment_history": self.get_shipment_history,
            "get_exporter_details": self.get_exporter_details,
            "get_importer_details": self.get_importer_details,
            "get_consignee_details": self.get_consignee_details,
            "get_shipper_details": self.get_shipper_details,
            "list_shipment_documents": self.list_shipment_documents,
            "search_documents": self.search_documents,
            "get_document_details": self.get_document_details,
            "get_document_history": self.get_document_history,
            "get_document_extracted_content": self.get_document_extracted_content,
            "get_missing_documents": self.get_missing_documents,
            "get_shipment_blockers": self.get_shipment_blockers,
            "get_workflow_updates": self.get_workflow_updates,
            "get_customs_clearance_status": self.get_customs_clearance_status,
            "get_shipment_collaborators": self.get_shipment_collaborators,
        }
        fn = registry.get(tool_name)
        if fn is None:
            return {"error": f"Tool '{tool_name}' is not registered."}
        self.called_tools.append(tool_name)
        try:
            clean_args = {k: v for k, v in (args or {}).items() if v is not None}
            return fn(**clean_args)
        except PermissionError as exc:
            return {"error": "UNAUTHORIZED", "message": str(exc)}
        except RecordNotFoundError as exc:
            return {"error": "NOT_FOUND", "message": str(exc)}
        except (TypeError, ValueError) as exc:
            return {"error": "INVALID_ARGUMENTS", "message": str(exc)}
        except Exception as exc:
            logger.warning("Tool '%s' failed with %s", tool_name, type(exc).__name__)
            return {"error": "TOOL_EXECUTION_ERROR", "message": "Unable to retrieve requested records."}
