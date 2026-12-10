"""Stage 9.3c tests for CoordinatorAgent isolation, bounded cascade, leases, and security."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.coordinator_agent import CoordinationAuthorizationError, CoordinatorAgent
from app.data_loader import DataLoaderError, LogisticsDataLoader
from app.document_service import DocumentService
from app.document_storage import DocumentStorageConfig, LocalFilesystemDocumentStorage
from app.event_delivery_service import DeliveryAuthorizationError, EventDeliveryService
from app.event_service import EventService
from app.schemas import (
    AgentEventCreateRequest,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    CoordinationPhase,
    DeliveryStatus,
    DocumentMetadata,
    DocumentStatus,
    LogisticsPlanResponse,
    PlanningStatus,
    ShipmentAnalysis,
)


def _seed_plan(loader: LogisticsDataLoader, shipment_id: str) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id=shipment_id,
            exporter_id="EXP001",
            planning_status=PlanningStatus.RECOMMENDATIONS_GENERATED,
            shipment_analysis=ShipmentAnalysis(
                cargo_type="Electronic components",
                cargo_category="electronics",
                recommended_mode="sea",
                mode_recommendation_reason="Sea LCL",
                package_count=100,
                total_weight_kg=5000.0,
            ),
        )
    )


def test_coordinator_claims_only_own_deliveries_and_isolates_shipments(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'coord_iso.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")
    _seed_plan(loader, "SHP002")

    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)

    # Targeted delivery to BLOCKER_AGENT must NOT be claimable by CoordinatorAgent
    evt_blk_only = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_UPLOADED,
            source_agent=AgentName.DOCUMENT_AGENT,
            target_agent=AgentName.BLOCKER_AGENT,
            idempotency_key="iso-blk-only",
            payload=AgentEventPayload(summary="Blk only", data_source="system"),
        ),
        authenticated_source_agent=AgentName.DOCUMENT_AGENT,
    )
    blk_dlv = loader.list_deliveries_for_event(evt_blk_only.event_id)[0]

    # Targeted COORD events on SHP001 and SHP002
    evt_s1 = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="iso-s1-task",
            payload=AgentEventPayload(summary="Task S1", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )
    evt_s2 = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP002",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="iso-s2-task",
            payload=AgentEventPayload(summary="Task S2", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )

    agent = CoordinatorAgent(data_loader=loader, delivery_service=dlv_svc, event_service=evt_svc)

    # Direct claim on another agent's delivery raises DeliveryAuthorizationError
    with pytest.raises(DeliveryAuthorizationError):
        agent.process_delivery(blk_dlv.delivery_id)
    assert (
        loader.list_deliveries_for_event(evt_blk_only.event_id)[0].delivery_status
        == DeliveryStatus.PENDING
    )

    # Running SHP001 cycle leaves SHP002 deliveries and SHP001 BLOCKER_AGENT delivery untouched (when cascade=False)
    cycle = agent.run_coordination_cycle(shipment_id="SHP001", cascade=False)
    assert cycle.coordinator_processed == 1
    assert loader.list_deliveries_for_event(evt_s1.event_id)[0].delivery_status == DeliveryStatus.PROCESSED
    assert loader.list_deliveries_for_event(evt_s2.event_id)[0].delivery_status == DeliveryStatus.PENDING
    assert (
        loader.list_deliveries_for_event(evt_blk_only.event_id)[0].delivery_status
        == DeliveryStatus.PENDING
    )
    if loader._engine is not None:
        loader._engine.dispose()


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_cascade_order_end_to_end_and_shipment_status_separation(
    tmp_path: Path, backend: str
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'cascade.db').as_posix()}"
    loader = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    _seed_plan(loader, "SHP001")
    _seed_plan(loader, "SHP002")

    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)
    storage = LocalFilesystemDocumentStorage(base_dir=tmp_path / "docs")
    storage_cfg = DocumentStorageConfig(storage_dir=tmp_path / "docs")
    doc_svc = DocumentService(
        data_loader=loader,
        storage=storage,
        storage_config=storage_cfg,
        event_service=evt_svc,
    )

    # Upload mismatch invoice on SHP001 with auto_process=False AND an uploaded invoice on SHP002
    doc_svc.upload_document(
        shipment_id="SHP001",
        filename="invoice_shp1.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\n"
            b"Invoice Number: INV-CASC-1\n"
            b"Invoice Date: 2026-12-10\n"
            b"Exporter Name: Chennai Tech Exports\n"
            b"Consignee Name: Singapore Systems Pte Ltd\n"
            b"Cargo Description: Electronic components\n"
            b"Gross Weight: 9500 kg\n"
            b"Total Value: 30000\n"
            b"Currency: USD\n"
        ),
        uploaded_by="EXP001",
        auto_process=False,
    )
    doc_shp2, _ = doc_svc.upload_document(
        shipment_id="SHP002",
        filename="invoice_shp2.txt",
        content_type="text/plain",
        data=(
            b"COMMERCIAL INVOICE\n"
            b"Invoice Number: INV-CASC-2\n"
            b"Gross Weight: 5000 kg\n"
        ),
        uploaded_by="EXP001",
        auto_process=False,
    )

    agent = CoordinatorAgent(
        data_loader=loader,
        delivery_service=dlv_svc,
        event_service=evt_svc,
        document_agent=doc_svc.document_agent,
    )

    # Instrument cascade order: Document -> Blocker -> Coordinator -> Update
    call_order: list[str] = []
    orig_doc = agent._run_document_step
    orig_blk = agent.blocker_agent.process_pending_deliveries
    orig_crd = agent.process_pending_deliveries
    orig_upd = agent.update_agent.process_pending_deliveries

    def _trace_doc(**kw):
        call_order.append("document")
        return orig_doc(**kw)

    def _trace_blk(**kw):
        call_order.append("blocker")
        return orig_blk(**kw)

    def _trace_crd(**kw):
        call_order.append("coordinator")
        return orig_crd(**kw)

    def _trace_upd(**kw):
        call_order.append("update")
        return orig_upd(**kw)

    agent._run_document_step = _trace_doc  # type: ignore[method-assign]
    agent.blocker_agent.process_pending_deliveries = _trace_blk  # type: ignore[method-assign]
    agent.process_pending_deliveries = _trace_crd  # type: ignore[method-assign]
    agent.update_agent.process_pending_deliveries = _trace_upd  # type: ignore[method-assign]

    res = agent.run_coordination_cycle(shipment_id="SHP001", cascade=True)

    assert call_order[:4] == ["document", "blocker", "coordinator", "update"]
    assert res.documents_processed == 1
    assert res.blocker_deliveries_processed >= 1
    assert res.coordinator_processed >= 2  # DOCUMENT_UPLOADED, DOCUMENT_VALIDATION_FAILED, BLOCKER_DETECTED
    assert res.update_deliveries_processed >= 2
    assert res.more_work_available is False

    # Blocker detected & stakeholder update generated strictly for SHP001; SHP002 untouched!
    assert len(loader.list_blockers("SHP001")) >= 1
    assert len(loader.list_updates("SHP001")) >= 2
    assert loader.get_document(doc_shp2.document_id).processing_status == DocumentStatus.UPLOADED
    assert loader.list_blockers("SHP002") == []
    assert loader.list_updates("SHP002") == []

    # Physical plan status stayed untouched while coordination_phase reflects ATTENTION_REQUIRED
    assert loader.get_plan("SHP001").planning_status == PlanningStatus.RECOMMENDATIONS_GENERATED
    coord_state = loader.get_coordination_state("SHP001")
    assert coord_state is not None
    assert coord_state.coordination_phase == CoordinationPhase.ATTENTION_REQUIRED
    if loader._engine is not None:
        loader._engine.dispose()


def test_max_cascade_rounds_enforced_and_prevents_infinite_loops(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'bounded.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")

    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)

    # Publish 5 COORDINATOR_AGENT deliveries; cap per-step at 1 and max_cascade_rounds=2
    for idx in range(5):
        evt_svc.publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP001",
                event_type=AgentEventType.TASK_CREATED,
                source_agent=AgentName.PLATFORM_SERVICE,
                target_agent=AgentName.COORDINATOR_AGENT,
                idempotency_key=f"bounded-evt-{idx}",
                payload=AgentEventPayload(summary=f"Task {idx}", data_source="system"),
            ),
            authenticated_source_agent=AgentName.PLATFORM_SERVICE,
        )

    agent = CoordinatorAgent(data_loader=loader, delivery_service=dlv_svc, event_service=evt_svc)
    res = agent.run_coordination_cycle(
        shipment_id="SHP001",
        cascade=True,
        max_cascade_rounds=2,
        max_items_per_step=1,
    )
    assert res.rounds_executed == 2
    assert res.coordinator_processed == 2
    assert res.more_work_available is True
    assert res.remaining_pending_deliveries[AgentName.COORDINATOR_AGENT.value] == 3

    # Self-loop check: event emitted by COORDINATOR_AGENT must be skipped safely without cascading
    self_evt = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.SHIPMENT_STATUS_CHANGED,
            source_agent=AgentName.COORDINATOR_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="coord-self-evt",
            payload=AgentEventPayload(summary="Self ping", data_source="system"),
        ),
        authenticated_source_agent=AgentName.COORDINATOR_AGENT,
    )
    self_dlv = loader.list_deliveries_for_event(self_evt.event_id)[0]
    self_out = agent.process_delivery(self_dlv.delivery_id)
    assert self_out.skipped_self_loop is True
    assert self_out.delivery_status == DeliveryStatus.PROCESSED
    if loader._engine is not None:
        loader._engine.dispose()


def test_lease_recovery_authorization_retries_terminal_failures_and_doc_ownership(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'recovery.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")
    _seed_plan(loader, "SHP002")

    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)
    agent = CoordinatorAgent(data_loader=loader, delivery_service=dlv_svc, event_service=evt_svc)

    # 1) User-triggered / unauthorized lease recovery MUST be rejected
    with pytest.raises(CoordinationAuthorizationError):
        agent.recover_expired_leases(acting_agent=AgentName.UPDATE_AGENT)
    with pytest.raises(CoordinationAuthorizationError):
        agent.run_coordination_cycle(
            shipment_id="SHP001",
            authorized_internal=False,
            recover_leases=True,
        )

    # 2) Expired leases across COORDINATOR and BLOCKER recover globally when authorized;
    #    each agent still claims ONLY its own deliveries, and duplicate dedup works safely.
    t0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    evt = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.PARTNER_ACCEPTED,
            source_agent=AgentName.PLATFORM_SERVICE,
            idempotency_key="lease-test-1",
            payload=AgentEventPayload(summary="Partner accepted", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )
    dlvs = {d.recipient_agent: d for d in loader.list_deliveries_for_event(evt.event_id)}
    coord_dlv = dlv_svc.claim_delivery(
        dlvs[AgentName.COORDINATOR_AGENT].delivery_id,
        acting_agent=AgentName.COORDINATOR_AGENT,
        worker_id="crashed-coord",
        lease_seconds=10,
        now=t0,
    )
    dlv_svc.claim_delivery(
        dlvs[AgentName.BLOCKER_AGENT].delivery_id,
        acting_agent=AgentName.BLOCKER_AGENT,
        worker_id="crashed-blk",
        lease_seconds=10,
        now=t0,
    )
    # Simulate worker crash AFTER updating coordination state cleanly, BEFORE acking delivery:
    evt_obj = evt_svc.get_event(evt.event_id)
    agent.coordinator_service.record_event_coordination(
        evt_obj, consumer_idempotency_key=coord_dlv.consumer_idempotency_key
    )

    cyc = agent.run_coordination_cycle(
        authorized_internal=True,
        acting_agent=AgentName.COORDINATOR_AGENT,
        recover_leases=True,
        cascade=True,
        now=t0 + timedelta(seconds=30),
    )
    assert cyc.recovered_leases is not None
    assert cyc.recovered_leases.recovered_count == 2
    assert cyc.coordinator_skipped >= 1  # duplicate_ignored ack without double increment!
    assert loader.get_coordination_state("SHP001").processed_event_count == 1
    dlv_by_agent = {d.recipient_agent: d for d in loader.list_deliveries_for_event(evt.event_id)}
    assert dlv_by_agent[AgentName.COORDINATOR_AGENT].delivery_status == DeliveryStatus.PROCESSED
    assert dlv_by_agent[AgentName.BLOCKER_AGENT].delivery_status == DeliveryStatus.PROCESSED
    assert dlv_by_agent[AgentName.UPDATE_AGENT].delivery_status == DeliveryStatus.PROCESSED
    # Non-cascaded agents' deliveries remain untouched (never claimed by Coordinator)
    assert dlv_by_agent[AgentName.LOGISTICS_PLANNING_AGENT].delivery_status == DeliveryStatus.PENDING
    assert dlv_by_agent[AgentName.DOCUMENT_AGENT].delivery_status == DeliveryStatus.PENDING

    # 3) Retryable failure (transient DataLoaderError) vs terminal failure (missing shipment / doc mismatch)
    evt_retry = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.TASK_CREATED,
            source_agent=AgentName.PLATFORM_SERVICE,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="retry-dlv-1",
            payload=AgentEventPayload(summary="Task", data_source="system"),
        ),
        authenticated_source_agent=AgentName.PLATFORM_SERVICE,
    )
    dlv_retry = loader.list_deliveries_for_event(evt_retry.event_id)[0]
    orig_rec = agent.coordinator_service.record_event_coordination
    agent.coordinator_service.record_event_coordination = lambda *_a, **_kw: (_ for _ in ()).throw(
        DataLoaderError("Simulated transient failure")
    )  # type: ignore[method-assign]
    retry_out = agent.process_delivery(dlv_retry.delivery_id, now=t0 + timedelta(minutes=1))
    assert retry_out.delivery_status == DeliveryStatus.RETRY_SCHEDULED

    agent.coordinator_service.record_event_coordination = orig_rec  # type: ignore[method-assign]
    retry_ok = agent.process_delivery(dlv_retry.delivery_id, now=t0 + timedelta(minutes=2))
    assert retry_ok.delivery_status == DeliveryStatus.PROCESSED

    # 4) Cross-shipment document mismatch & non-UPLOADED document guards
    foreign_doc = DocumentMetadata(
        document_id="DOC-OWN-2",
        shipment_id="SHP002",
        original_filename="inv2.pdf",
        file_format="pdf",
        mime_type="application/pdf",
        file_size=100,
        checksum_sha256="f" * 64,
        uploaded_by="EXP001",
        processing_status=DocumentStatus.QUARANTINED,
    )
    loader.save_document(foreign_doc, storage_key="SHP002/quar.pdf")
    evt_mismatch = evt_svc.publish_event(
        AgentEventCreateRequest(
            shipment_id="SHP001",
            event_type=AgentEventType.DOCUMENT_UPLOADED,
            source_agent=AgentName.DOCUMENT_AGENT,
            target_agent=AgentName.COORDINATOR_AGENT,
            idempotency_key="doc-mismatch-evt",
            payload=AgentEventPayload(
                summary="Tampered doc ref",
                data_source="system",
                related_record_id="DOC-OWN-2",
            ),
        ),
        authenticated_source_agent=AgentName.DOCUMENT_AGENT,
    )
    dlv_mis = loader.list_deliveries_for_event(evt_mismatch.event_id)[0]
    mis_out = agent.process_delivery(dlv_mis.delivery_id)
    assert mis_out.delivery_status == DeliveryStatus.FAILED
    assert mis_out.error is not None and "SHP002" in mis_out.error

    # _run_document_step must ignore QUARANTINED / already-processed documents
    assert agent._run_document_step(shipment_id="SHP002", max_items=10, failed_doc_ids=set()) == 0
    if loader._engine is not None:
        loader._engine.dispose()


def test_concurrent_coordinator_workers_process_deliveries_without_duplicates(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "conc_coord_agent.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader, "SHP001")
    dlv_svc = EventDeliveryService(data_loader=loader)
    evt_svc = EventService(data_loader=loader, delivery_service=dlv_svc)

    for idx in range(6):
        evt_svc.publish_event(
            AgentEventCreateRequest(
                shipment_id="SHP001",
                event_type=AgentEventType.TASK_CREATED,
                source_agent=AgentName.PLATFORM_SERVICE,
                target_agent=AgentName.COORDINATOR_AGENT,
                idempotency_key=f"conc-crd-{idx}",
                payload=AgentEventPayload(summary=f"Task {idx}", data_source="system"),
            ),
            authenticated_source_agent=AgentName.PLATFORM_SERVICE,
        )
    if loader._engine is not None:
        loader._engine.dispose()

    def _worker(name: str) -> list[str]:
        w_loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
        try:
            w_agent = CoordinatorAgent(data_loader=w_loader)
            outs = w_agent.process_pending_deliveries(shipment_id="SHP001", worker_id=name)
            return [o.delivery_id for o in outs if o.delivery_status == DeliveryStatus.PROCESSED]
        finally:
            if w_loader._engine is not None:
                w_loader._engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker, "coord-w1")
        f2 = pool.submit(_worker, "coord-w2")
        d1 = f1.result()
        d2 = f2.result()

    assert len(d1) + len(d2) == 6
    assert set(d1).isdisjoint(set(d2))

    verify_loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    state = verify_loader.get_coordination_state("SHP001")
    assert state is not None
    assert state.processed_event_count == 6
    assert len(verify_loader.list_processed_coordinator_events("SHP001")) == 6
    if verify_loader._engine is not None:
        verify_loader._engine.dispose()
