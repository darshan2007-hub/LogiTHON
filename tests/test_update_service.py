"""Tests for UpdateService idempotency, concurrency, adapter isolation, privacy, and persistence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.data_loader import LogisticsDataLoader
from app.notification_adapters import (
    InAppNotificationAdapter,
    MockEmailNotificationAdapter,
    MockSMSNotificationAdapter,
)
from app.schemas import (
    ActivityAction,
    AgentEvent,
    AgentEventPayload,
    AgentEventType,
    AgentName,
    LogisticsPlanResponse,
    NotificationChannel,
    NotificationStatus,
    PlanningStatus,
    ShipmentAnalysis,
    StakeholderRole,
)
from app.update_event_handler import UpdateEventHandler
from app.update_message_builder import UpdateMessageBuilder
from app.update_service import (
    ResolvedRecipient,
    UnauthorizedNotificationAccessError,
    UpdateService,
)


def _seed_plan(loader: LogisticsDataLoader) -> None:
    loader.save_plan(
        LogisticsPlanResponse(
            shipment_id="SHP001",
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


@pytest.mark.parametrize("backend", ["json", "sqlite"])
def test_external_adapter_failure_preserves_in_app_and_survives_restart(
    tmp_path: Path, backend: str
) -> None:
    db_url = f"sqlite:///{(tmp_path / 'updates.db').as_posix()}"
    loader1 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    _seed_plan(loader1)

    svc1 = UpdateService(
        data_loader=loader1,
        adapters=[
            InAppNotificationAdapter(),
            MockEmailNotificationAdapter(simulate_failure=True),
            MockSMSNotificationAdapter(simulate_failure=False),
        ],
    )
    evt = AgentEvent(
        event_id="EVT-UPD-1",
        shipment_id="SHP001",
        event_type=AgentEventType.DOCUMENT_VALIDATION_PASSED,
        source_agent=AgentName.DOCUMENT_AGENT,
        correlation_id="COR-UPD-1",
        idempotency_key="doc-pass-1",
        payload=AgentEventPayload(
            summary="Invoice validated",
            data_source="system",
            details={"document_type": "COMMERCIAL_INVOICE"},
        ),
    )
    built = UpdateMessageBuilder(llm_enabled=False).build(evt)
    recipients = [
        ResolvedRecipient("EXP001", StakeholderRole.EXPORTER),
        ResolvedRecipient("PRT-FF-1", StakeholderRole.FREIGHT_FORWARDER),
    ]

    res1 = svc1.record_event_update(event=evt, built=built, recipients=recipients)
    assert res1.created_new is True
    assert len(res1.notifications) == 6  # 2 recipients x 3 channels

    in_app_exp = [
        n
        for n in res1.notifications
        if n.recipient_user_id == "EXP001" and n.channel == NotificationChannel.IN_APP
    ][0]
    email_exp = [
        n
        for n in res1.notifications
        if n.recipient_user_id == "EXP001" and n.channel == NotificationChannel.EMAIL_MOCK
    ][0]
    sms_exp = [
        n
        for n in res1.notifications
        if n.recipient_user_id == "EXP001" and n.channel == NotificationChannel.SMS_MOCK
    ][0]

    assert in_app_exp.status == NotificationStatus.SENT
    assert email_exp.status == NotificationStatus.FAILED
    assert sms_exp.status == NotificationStatus.PREPARED  # mock external never claims 'sent'

    # Idempotent replay creates zero duplicate updates or notifications
    res_replay = svc1.record_event_update(event=evt, built=built, recipients=recipients)
    assert res_replay.created_new is False
    assert res_replay.update.update_id == res1.update.update_id

    # Cross-stakeholder read isolation: PRT-FF-1 cannot mark EXP001's notification read
    with pytest.raises(UnauthorizedNotificationAccessError):
        svc1.mark_notification_read(in_app_exp.notification_id, actor_id="PRT-FF-1")

    read_notif = svc1.mark_notification_read(in_app_exp.notification_id, actor_id="EXP001")
    assert read_notif.is_read is True
    assert read_notif.read_at is not None

    # Reload persistence across fresh loader
    loader2 = (
        LogisticsDataLoader(backend="json", state_dir=tmp_path / "state")
        if backend == "json"
        else LogisticsDataLoader(backend="sqlite", database_url=db_url)
    )
    reloaded_updates = loader2.list_updates("SHP001")
    assert len(reloaded_updates) == 1
    assert reloaded_updates[0].update_id == res1.update.update_id

    reloaded_exp_ntfs = UpdateService(data_loader=loader2).list_shipment_notifications(
        "SHP001", actor_id="EXP001"
    )
    assert reloaded_exp_ntfs.count == 3
    assert all(n.recipient_user_id == "EXP001" for n in reloaded_exp_ntfs.notifications)
    reloaded_read = loader2.get_notification(in_app_exp.notification_id)
    assert reloaded_read.is_read is True
    assert reloaded_read.read_at is not None
    assert any(
        a.action == ActivityAction.NOTIFICATION_MARKED_READ
        for a in loader2.list_activities("SHP001")
    )


def test_concurrent_duplicate_event_processing_creates_single_update(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'conc_upd.db').as_posix()}"
    loader = LogisticsDataLoader(backend="sqlite", database_url=db_url)
    _seed_plan(loader)

    evt = AgentEvent(
        event_id="EVT-CONC-1",
        shipment_id="SHP001",
        event_type=AgentEventType.PLAN_GENERATED,
        source_agent=AgentName.LOGISTICS_PLANNING_AGENT,
        correlation_id="COR-CONC-1",
        idempotency_key="conc-plan-1",
        payload=AgentEventPayload(summary="Plan generated", data_source="demo"),
    )
    handler = UpdateEventHandler(data_loader=loader)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _i: handler.handle_event(evt), range(4)))

    assert sum(1 for r in results if r.created_new) == 1
    assert len(loader.list_updates("SHP001")) == 1
    assert len(loader.list_notifications("SHP001")) == 3  # 1 exporter x 3 default channels
