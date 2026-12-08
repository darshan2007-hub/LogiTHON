"""Blocker orchestration service managing detection, lifecycle transitions, task creation, and events."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from app.blocker_analyzer import BlockerAnalyzer
from app.blocker_classifier import BlockerClassifier
from app.blocker_detector import BlockerDetector
from app.collaboration_service import CollaborationService
from app.data_loader import LogisticsDataLoader, RecordNotFoundError
from app.event_service import EventService
from app.schemas import (
    ActivityAction,
    ActivityLogRecord,
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    BlockerAnalysisResponse,
    BlockerAssignRequest,
    BlockerCandidate,
    BlockerCategory,
    BlockerListResponse,
    BlockerRecord,
    BlockerRiskNature,
    BlockerSeverity,
    BlockerStatus,
    BlockerStatusHistoryEntry,
    BlockerStatusUpdateRequest,
    BlockerSummaryResponse,
    BlockerTaskCreateRequest,
    ShipmentTaskCreateRequest,
    ShipmentTaskRecord,
    TaskPriority,
)


class BlockerValidationError(ValueError):
    """Raised when a blocker status, assignment, or task request fails validation."""


class InvalidBlockerStateError(Exception):
    """Raised when a requested blocker lifecycle transition is not allowed."""


_ACTIVE_STATUSES = {
    BlockerStatus.OPEN,
    BlockerStatus.ACKNOWLEDGED,
    BlockerStatus.IN_PROGRESS,
    BlockerStatus.REOPENED,
    BlockerStatus.ESCALATED,
}

_ALLOWED_TRANSITIONS: Dict[BlockerStatus, set[BlockerStatus]] = {
    BlockerStatus.OPEN: {
        BlockerStatus.ACKNOWLEDGED,
        BlockerStatus.IN_PROGRESS,
        BlockerStatus.RESOLVED,
        BlockerStatus.DISMISSED,
        BlockerStatus.ESCALATED,
    },
    BlockerStatus.ACKNOWLEDGED: {
        BlockerStatus.IN_PROGRESS,
        BlockerStatus.RESOLVED,
        BlockerStatus.DISMISSED,
        BlockerStatus.ESCALATED,
    },
    BlockerStatus.IN_PROGRESS: {
        BlockerStatus.RESOLVED,
        BlockerStatus.DISMISSED,
        BlockerStatus.ESCALATED,
    },
    BlockerStatus.ESCALATED: {
        BlockerStatus.ACKNOWLEDGED,
        BlockerStatus.IN_PROGRESS,
        BlockerStatus.RESOLVED,
        BlockerStatus.DISMISSED,
    },
    BlockerStatus.REOPENED: {
        BlockerStatus.ACKNOWLEDGED,
        BlockerStatus.IN_PROGRESS,
        BlockerStatus.RESOLVED,
        BlockerStatus.DISMISSED,
        BlockerStatus.ESCALATED,
    },
    BlockerStatus.RESOLVED: {BlockerStatus.REOPENED},
    BlockerStatus.DISMISSED: {BlockerStatus.REOPENED},
}

_EVENT_BY_STATUS: Dict[BlockerStatus, AgentEventType] = {
    BlockerStatus.ACKNOWLEDGED: AgentEventType.BLOCKER_ACKNOWLEDGED,
    BlockerStatus.IN_PROGRESS: AgentEventType.BLOCKER_UPDATED,
    BlockerStatus.RESOLVED: AgentEventType.BLOCKER_RESOLVED,
    BlockerStatus.DISMISSED: AgentEventType.BLOCKER_DISMISSED,
    BlockerStatus.ESCALATED: AgentEventType.BLOCKER_ESCALATED,
    BlockerStatus.REOPENED: AgentEventType.BLOCKER_REOPENED,
}

_ACTIVITY_BY_STATUS: Dict[BlockerStatus, ActivityAction] = {
    BlockerStatus.ACKNOWLEDGED: ActivityAction.BLOCKER_ACKNOWLEDGED,
    BlockerStatus.IN_PROGRESS: ActivityAction.BLOCKER_UPDATED,
    BlockerStatus.RESOLVED: ActivityAction.BLOCKER_RESOLVED,
    BlockerStatus.DISMISSED: ActivityAction.BLOCKER_DISMISSED,
    BlockerStatus.ESCALATED: ActivityAction.BLOCKER_ESCALATED,
    BlockerStatus.REOPENED: ActivityAction.BLOCKER_REOPENED,
}


def compute_blocker_fingerprint(candidate: BlockerCandidate) -> str:
    """Compute canonical deduplication fingerprint for a detected blocker."""
    return (
        f"{candidate.shipment_id}:{candidate.category.value}:"
        f"{candidate.source_type}:{candidate.source_id}:{candidate.detection_rule_id}"
    )


class BlockerService:
    """Coordinates blocker analysis, deduplication, resolution workflows, task creation, and events."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        detector: Optional[BlockerDetector] = None,
        classifier: Optional[BlockerClassifier] = None,
        analyzer: Optional[BlockerAnalyzer] = None,
        collaboration_service: Optional[CollaborationService] = None,
        event_service: Optional[EventService] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.collaboration_service = collaboration_service or CollaborationService(
            data_loader=self.data_loader
        )
        self.detector = detector or BlockerDetector(
            data_loader=self.data_loader,
            collaboration_service=self.collaboration_service,
            clock=self.clock,
        )
        self.classifier = classifier or BlockerClassifier()
        self.analyzer = analyzer or BlockerAnalyzer()
        self.event_service = event_service or EventService(data_loader=self.data_loader)

    def _require_shipment(self, shipment_id: str) -> None:
        if self.data_loader.get_plan(shipment_id) is None:
            raise RecordNotFoundError(
                f"Shipment '{shipment_id}' not found. Generate a logistics plan first."
            )

    def _log_activity(
        self,
        *,
        shipment_id: str,
        actor_id: str,
        action: ActivityAction,
        description: str,
        related_record_id: str,
    ) -> ActivityLogRecord:
        record = ActivityLogRecord(
            activity_id=f"ACT-{uuid.uuid4().hex[:12].upper()}",
            shipment_id=shipment_id,
            actor_id=actor_id,
            action=action,
            description=description,
            related_record_id=related_record_id,
            timestamp=self.clock(),
        )
        return self.data_loader.save_activity(record)

    def _publish_blocker_event(
        self,
        *,
        blocker: BlockerRecord,
        event_type: AgentEventType,
        idempotency_key: str,
        summary: str,
    ) -> str:
        """Publish a strictly sanitized blocker lifecycle event as AgentName.BLOCKER_AGENT."""
        event = self.event_service.publish_event(
            AgentEventCreateRequest(
                shipment_id=blocker.shipment_id,
                event_type=event_type,
                source_agent=AgentName.BLOCKER_AGENT,
                correlation_id=blocker.correlation_id,
                idempotency_key=idempotency_key,
                payload=AgentEventPayload(
                    summary=summary,
                    data_source="system",
                    related_record_id=blocker.blocker_id,
                    status=blocker.status.value,
                    details={
                        "blocker_id": blocker.blocker_id,
                        "shipment_id": blocker.shipment_id,
                        "category": blocker.category.value,
                        "severity": blocker.severity.value,
                        "status": blocker.status.value,
                        "source_type": blocker.source_type,
                        "source_id": blocker.source_id,
                        "correlation_id": blocker.correlation_id,
                        "risk_nature": blocker.risk_nature.value,
                        "detection_rule_id": blocker.detection_rule_id,
                    },
                ),
            ),
            authenticated_source_agent=AgentName.BLOCKER_AGENT,
        )
        return event.event_id

    @staticmethod
    def build_summary(shipment_id: str, blockers: List[BlockerRecord]) -> BlockerSummaryResponse:
        by_severity: Dict[str, int] = {sev.value: 0 for sev in BlockerSeverity}
        by_status: Dict[str, int] = {st.value: 0 for st in BlockerStatus}
        active_count = 0
        confirmed_count = 0
        potential_count = 0
        info_count = 0

        for blocker in blockers:
            by_severity[blocker.severity.value] = by_severity.get(blocker.severity.value, 0) + 1
            by_status[blocker.status.value] = by_status.get(blocker.status.value, 0) + 1
            if blocker.status in _ACTIVE_STATUSES:
                active_count += 1
                if blocker.risk_nature == BlockerRiskNature.CONFIRMED_BLOCKER:
                    confirmed_count += 1
                elif blocker.risk_nature == BlockerRiskNature.POTENTIAL_RISK:
                    potential_count += 1
                else:
                    info_count += 1

        return BlockerSummaryResponse(
            shipment_id=shipment_id,
            total=len(blockers),
            active_count=active_count,
            confirmed_blocker_count=confirmed_count,
            potential_risk_count=potential_count,
            informational_warning_count=info_count,
            by_severity=by_severity,
            by_status=by_status,
        )

    def analyze_shipment(
        self,
        shipment_id: str,
        *,
        actor_id: str = AgentName.BLOCKER_AGENT.value,
        correlation_id: Optional[str] = None,
    ) -> BlockerAnalysisResponse:
        """Detect, classify, analyze, deduplicate/persist blockers, and publish events."""
        self._require_shipment(shipment_id)
        detection = self.detector.detect(shipment_id)
        corr_id = correlation_id or f"COR-BLK-{uuid.uuid4().hex[:10].upper()}"
        now = detection.evaluated_at

        new_ids: List[str] = []
        reopened_ids: List[str] = []
        updated_ids: List[str] = []
        published_event_ids: List[str] = []

        for raw_candidate in detection.candidates:
            classified = self.classifier.classify(raw_candidate)
            recommendation = self.analyzer.analyze_candidate(classified)
            fingerprint = compute_blocker_fingerprint(classified)
            assert classified.severity is not None

            candidate_record = BlockerRecord(
                blocker_id=f"BLK-{uuid.uuid4().hex[:12].upper()}",
                shipment_id=shipment_id,
                fingerprint=fingerprint,
                category=classified.category,
                custom_category_label=classified.custom_category_label,
                severity=classified.severity,
                risk_nature=classified.risk_nature,
                title=classified.title,
                description=classified.description,
                source_type=classified.source_type,
                source_id=classified.source_id,
                evidence=classified.evidence,
                responsible_stakeholder_role=(
                    classified.responsible_stakeholder_role
                    or recommendation.suggested_stakeholder_role
                ),
                responsible_user_id=classified.responsible_user_id,
                recommended_action=classified.recommended_action,
                recommendation=recommendation,
                status=BlockerStatus.OPEN,
                status_history=[
                    BlockerStatusHistoryEntry(
                        from_status=None,
                        to_status=BlockerStatus.OPEN,
                        changed_by=actor_id,
                        reason=f"Detected via rule {classified.detection_rule_id}",
                        changed_at=now,
                    )
                ],
                recurrence_count=1,
                detected_at=now,
                updated_at=now,
                detection_rule_id=classified.detection_rule_id,
                correlation_id=corr_id,
            )

            persisted, outcome = self.data_loader.upsert_detected_blocker(
                candidate_record, actor_id=actor_id
            )

            if outcome == "created":
                new_ids.append(persisted.blocker_id)
                self._log_activity(
                    shipment_id=shipment_id,
                    actor_id=actor_id,
                    action=ActivityAction.BLOCKER_DETECTED,
                    description=(
                        f"Detected {persisted.severity.value} {persisted.category.value}: "
                        f"{persisted.title} ({persisted.blocker_id})."
                    ),
                    related_record_id=persisted.blocker_id,
                )
                evt_id = self._publish_blocker_event(
                    blocker=persisted,
                    event_type=AgentEventType.BLOCKER_DETECTED,
                    idempotency_key=f"blocker:{persisted.blocker_id}:detected:r{persisted.recurrence_count}",
                    summary=(
                        f"Detected {persisted.severity.value} {persisted.category.value} blocker "
                        f"for shipment {shipment_id} ({persisted.blocker_id})."
                    ),
                )
                published_event_ids.append(evt_id)
            elif outcome == "reopened":
                reopened_ids.append(persisted.blocker_id)
                self._log_activity(
                    shipment_id=shipment_id,
                    actor_id=actor_id,
                    action=ActivityAction.BLOCKER_REOPENED,
                    description=(
                        f"Reopened blocker {persisted.blocker_id} (recurrence #{persisted.recurrence_count})."
                    ),
                    related_record_id=persisted.blocker_id,
                )
                evt_id = self._publish_blocker_event(
                    blocker=persisted,
                    event_type=AgentEventType.BLOCKER_REOPENED,
                    idempotency_key=f"blocker:{persisted.blocker_id}:reopened:r{persisted.recurrence_count}",
                    summary=(
                        f"Blocker {persisted.blocker_id} reopened on shipment {shipment_id} "
                        f"(recurrence #{persisted.recurrence_count})."
                    ),
                )
                published_event_ids.append(evt_id)
            elif outcome == "updated":
                updated_ids.append(persisted.blocker_id)

        all_blockers = self.data_loader.list_blockers(shipment_id=shipment_id)
        summary = self.build_summary(shipment_id, all_blockers)

        return BlockerAnalysisResponse(
            shipment_id=shipment_id,
            correlation_id=corr_id,
            evaluated_at=now,
            blockers=all_blockers,
            summary=summary,
            published_event_ids=published_event_ids,
            new_blocker_ids=new_ids,
            reopened_blocker_ids=reopened_ids,
            updated_blocker_ids=updated_ids,
            warnings=detection.warnings,
        )

    def list_shipment_blockers(
        self,
        shipment_id: str,
        *,
        status: Optional[BlockerStatus] = None,
        severity: Optional[BlockerSeverity] = None,
        category: Optional[BlockerCategory] = None,
    ) -> BlockerListResponse:
        self._require_shipment(shipment_id)
        blockers = self.data_loader.list_blockers(
            shipment_id=shipment_id,
            status=status,
            severity=severity,
            category=category,
        )
        return BlockerListResponse(
            shipment_id=shipment_id,
            count=len(blockers),
            blockers=blockers,
        )

    def get_blocker(self, blocker_id: str) -> BlockerRecord:
        return self.data_loader.get_blocker(blocker_id)

    def get_shipment_summary(self, shipment_id: str) -> BlockerSummaryResponse:
        self._require_shipment(shipment_id)
        blockers = self.data_loader.list_blockers(shipment_id=shipment_id)
        return self.build_summary(shipment_id, blockers)

    def update_blocker_status(
        self,
        blocker_id: str,
        request: BlockerStatusUpdateRequest,
        *,
        actor_id: str,
    ) -> BlockerRecord:
        """Transition blocker status with authorization, audit history, activity log, and event."""
        blocker = self.data_loader.get_blocker(blocker_id)
        target_status = request.status

        if target_status == blocker.status:
            raise InvalidBlockerStateError(
                f"Blocker '{blocker_id}' already has status '{blocker.status.value}'."
            )
        allowed = _ALLOWED_TRANSITIONS.get(blocker.status, set())
        if target_status not in allowed:
            raise InvalidBlockerStateError(
                f"Cannot transition blocker '{blocker_id}' from '{blocker.status.value}' to '{target_status.value}'."
            )

        now = self.clock()
        history = list(blocker.status_history)
        reason = request.dismissal_reason or request.note
        history.append(
            BlockerStatusHistoryEntry(
                from_status=blocker.status,
                to_status=target_status,
                changed_by=actor_id,
                reason=reason,
                changed_at=now,
            )
        )

        notes = list(blocker.resolution_notes)
        if request.note:
            notes.append(f"[{now.isoformat()}] {actor_id}: {request.note}")

        resolved_at = now if target_status == BlockerStatus.RESOLVED else (
            None if target_status == BlockerStatus.REOPENED else blocker.resolved_at
        )
        dismissal_reason = (
            (request.dismissal_reason or request.note)
            if target_status == BlockerStatus.DISMISSED
            else (None if target_status == BlockerStatus.REOPENED else blocker.dismissal_reason)
        )
        recurrence = (
            blocker.recurrence_count + 1
            if target_status == BlockerStatus.REOPENED
            else blocker.recurrence_count
        )

        updated = blocker.model_copy(
            update={
                "status": target_status,
                "status_history": history,
                "resolution_notes": notes,
                "dismissal_reason": dismissal_reason,
                "resolved_at": resolved_at,
                "recurrence_count": recurrence,
                "updated_at": now,
            }
        )
        saved = self.data_loader.save_blocker(updated)

        activity_action = _ACTIVITY_BY_STATUS.get(target_status, ActivityAction.BLOCKER_UPDATED)
        self._log_activity(
            shipment_id=saved.shipment_id,
            actor_id=actor_id,
            action=activity_action,
            description=(
                f"Blocker {saved.blocker_id} transitioned '{blocker.status.value}' -> '{target_status.value}'."
            ),
            related_record_id=saved.blocker_id,
        )

        event_type = _EVENT_BY_STATUS.get(target_status, AgentEventType.BLOCKER_UPDATED)
        self._publish_blocker_event(
            blocker=saved,
            event_type=event_type,
            idempotency_key=f"blocker:{saved.blocker_id}:{target_status.value}:h{len(saved.status_history)}",
            summary=(
                f"Blocker {saved.blocker_id} on shipment {saved.shipment_id} moved to '{target_status.value}'."
            ),
        )
        return saved

    def assign_blocker(
        self,
        blocker_id: str,
        request: BlockerAssignRequest,
        *,
        actor_id: str,
    ) -> BlockerRecord:
        """Assign responsible stakeholder role and/or user ID to a blocker."""
        blocker = self.data_loader.get_blocker(blocker_id)
        now = self.clock()
        notes = list(blocker.resolution_notes)
        if request.note:
            notes.append(f"[{now.isoformat()}] {actor_id}: {request.note}")

        updated = blocker.model_copy(
            update={
                "responsible_stakeholder_role": (
                    request.responsible_stakeholder_role or blocker.responsible_stakeholder_role
                ),
                "responsible_user_id": (
                    request.responsible_user_id
                    if request.responsible_user_id is not None
                    else blocker.responsible_user_id
                ),
                "resolution_notes": notes,
                "updated_at": now,
            }
        )
        saved = self.data_loader.save_blocker(updated)

        self._log_activity(
            shipment_id=saved.shipment_id,
            actor_id=actor_id,
            action=ActivityAction.BLOCKER_ASSIGNED,
            description=(
                f"Assigned blocker {saved.blocker_id} to role='{saved.responsible_stakeholder_role}' "
                f"user='{saved.responsible_user_id}'."
            ),
            related_record_id=saved.blocker_id,
        )
        assign_sig = f"{saved.responsible_stakeholder_role or ''}:{saved.responsible_user_id or ''}:n{len(saved.resolution_notes)}"
        self._publish_blocker_event(
            blocker=saved,
            event_type=AgentEventType.BLOCKER_UPDATED,
            idempotency_key=f"blocker:{saved.blocker_id}:assigned:{assign_sig}",
            summary=f"Updated assignment for blocker {saved.blocker_id} on shipment {saved.shipment_id}.",
        )
        return saved

    def create_task_for_blocker(
        self,
        blocker_id: str,
        request: Optional[BlockerTaskCreateRequest] = None,
        *,
        actor_id: str,
    ) -> Tuple[ShipmentTaskRecord, BlockerRecord]:
        """Explicitly create (or idempotently reuse) a ShipmentTaskRecord linked to blocker_id."""
        req = request or BlockerTaskCreateRequest()
        blocker = self.data_loader.get_blocker(blocker_id)
        if blocker.status == BlockerStatus.DISMISSED:
            raise InvalidBlockerStateError(
                f"Cannot create resolution task for dismissed blocker '{blocker_id}'."
            )

        rec_title = (
            (blocker.recommendation.suggested_task_title if blocker.recommendation else None)
            or blocker.recommended_action[:120]
            or f"Resolve blocker {blocker.blocker_id}"
        )
        title = req.title or rec_title
        description = req.description or (
            blocker.recommendation.suggested_task_description
            if blocker.recommendation
            else blocker.description
        )
        assigned_to = req.assigned_to or blocker.responsible_user_id or blocker.responsible_stakeholder_role

        default_priority: TaskPriority = (
            "critical"
            if blocker.severity == BlockerSeverity.CRITICAL
            else ("high" if blocker.severity == BlockerSeverity.HIGH else "medium")
        )
        priority: TaskPriority = req.priority or default_priority
        idem_key = req.idempotency_key or f"blocker-task:{blocker.blocker_id}"

        task = self.collaboration_service.create_task(
            blocker.shipment_id,
            ShipmentTaskCreateRequest(
                title=title,
                description=description,
                assigned_to=assigned_to,
                created_by=actor_id,
                due_date=req.due_date,
                priority=priority,
                category=blocker.category.value.lower(),
                idempotency_key=idem_key,
            ),
            authenticated_actor_id=actor_id,
        )

        if task.task_id not in blocker.linked_task_ids:
            updated = blocker.model_copy(
                update={
                    "linked_task_ids": [*blocker.linked_task_ids, task.task_id],
                    "updated_at": self.clock(),
                }
            )
            blocker = self.data_loader.save_blocker(updated)

        return task, blocker
