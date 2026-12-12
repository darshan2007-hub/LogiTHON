"""LogiConnect Workflow Graph Engine & 10-Year Historical Analytics Service.

Implements:
1. 6-Stage India->Germany Sea Export DAG & Kahn's Topological Unlock Engine
2. Critical Path Method (CPM) Forward/Backward Pass, Total Float/Slack & Cut-Off Risk Score
3. Reverse-BFS Root-Cause Blocker Attribution
4. 10-Year Deterministic Seed Generator (2017-2026) & Statistical Time-Series Engine
   (P50, P90, IQR Anomaly Detection, EMA, Bottleneck Attribution Index, Document Rework Rate)
"""

from __future__ import annotations

import math
import random
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# 6-Stage Export DAG Definition (India -> Germany Sea Export)
# ---------------------------------------------------------------------------

STAGE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "stageId": "STG-1",
        "stepNumber": 1,
        "title": "Create & Invite Stakeholders",
        "role": "Exporter",
        "slaHours": 6.0,
        "requiredDocs": [],
        "predecessors": [],
    },
    {
        "stageId": "STG-2",
        "stepNumber": 2,
        "title": "Accept & Book Vessel Space",
        "role": "Freight Forwarder",
        "slaHours": 14.0,
        "requiredDocs": ["Booking Confirmation"],
        "predecessors": ["STG-1"],
    },
    {
        "stageId": "STG-3",
        "stepNumber": 3,
        "title": "Upload Invoice & Packing List",
        "role": "Exporter",
        "slaHours": 12.0,
        "requiredDocs": ["Commercial Invoice", "Packing List"],
        "predecessors": ["STG-1"],
    },
    {
        "stageId": "STG-4",
        "stepNumber": 4,
        "title": "Pick Up & Move to Port / Depot",
        "role": "Transporter",
        "slaHours": 22.0,
        "requiredDocs": ["Transport Receipt"],
        "predecessors": ["STG-2", "STG-3"],
    },
    {
        "stageId": "STG-5",
        "stepNumber": 5,
        "title": "Shipping Bill & Export Clearance",
        "role": "Customs Broker",
        "slaHours": 20.0,
        "requiredDocs": [
            "Commercial Invoice",
            "Packing List",
            "Certificate of Origin",
            "Customs Declaration",
        ],
        "predecessors": ["STG-3", "STG-4"],
    },
    {
        "stageId": "STG-6",
        "stepNumber": 6,
        "title": "Load, Bill of Lading & Departure",
        "role": "Freight Forwarder",
        "slaHours": 18.0,
        "requiredDocs": ["Bill of Lading", "VGM Declaration"],
        "predecessors": ["STG-2", "STG-5"],
    },
]

STAKEHOLDER_ROLES = [
    "Exporter",
    "Freight Forwarder",
    "Customs Broker",
    "Transporter",
]

CORRIDORS = [
    ("INMAA → DEHAM", "Chennai Port (INMAA)", "Hamburg (DEHAM)", "Malabar Black Pepper & Turmeric"),
    ("INTUT → DEHAM", "Tuticorin (INTUT)", "Hamburg (DEHAM)", "Organic Cotton Apparel & Textiles"),
    ("INCOK → DEBRV", "Cochin Port (INCOK)", "Bremerhaven (DEBRV)", "Arabica Coffee Beans & Spices"),
    ("INNSA → DEHAM", "Nhava Sheva (INNSA)", "Hamburg (DEHAM)", "Precision CNC Auto Components"),
    ("INMAA → DEBRV", "Chennai Port (INMAA)", "Bremerhaven (DEBRV)", "Pharmaceutical APIs & Cold-Chain"),
]

DOC_TEMPLATES = [
    ("Commercial Invoice", "Exporter"),
    ("Packing List", "Exporter"),
    ("Booking Confirmation", "Freight Forwarder"),
    ("Transport Receipt", "Transporter"),
    ("Certificate of Origin", "Exporter"),
    ("Customs Declaration", "Customs Broker"),
    ("VGM Declaration", "Freight Forwarder"),
    ("Bill of Lading", "Freight Forwarder"),
]


class HistoryAnalyticsRequest(BaseModel):
    mode: Literal["day", "week", "month", "year", "custom", "multi_year"] = "year"
    specificDate: Optional[str] = None
    startDate: Optional[str] = None
    endDate: Optional[str] = None
    yearSpan: int = Field(default=1, ge=1, le=10)
    shipmentId: Optional[str] = None
    bucketFilter: Optional[str] = None


class WorkflowEvaluatePayload(BaseModel):
    shipmentId: str = "EXP-2026-0418"
    hoursToCutoff: float = 36.0
    stagesState: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    documentStatuses: Dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 1. Kahn's Topological Unlock + 2. CPM & Slack + 3. Reverse-BFS Blocker
# ---------------------------------------------------------------------------

def evaluate_workflow_dag(
    stages_state: Optional[Dict[str, Dict[str, Any]]] = None,
    document_statuses: Optional[Dict[str, str]] = None,
    hours_to_cutoff: float = 36.0,
    shipment_id: str = "EXP-2026-0418",
) -> Dict[str, Any]:
    """Run Kahn's topological sort, CPM forward/backward pass, and Reverse-BFS blocker analysis."""
    stage_map: Dict[str, Dict[str, Any]] = {}
    in_degree: Dict[str, int] = {}
    adj: Dict[str, List[str]] = defaultdict(list)
    rev_adj: Dict[str, List[str]] = defaultdict(list)

    stages_state = stages_state or {}
    document_statuses = document_statuses or {}

    for st in STAGE_DEFINITIONS:
        sid = st["stageId"]
        override = stages_state.get(sid, {})
        duration = float(override.get("durationHours", st["slaHours"]))
        raw_status = override.get("status", "LOCKED")
        stage_map[sid] = {
            **st,
            "durationHours": duration,
            "rawStatus": raw_status,
            "completedAt": override.get("completedAt"),
            "startedAt": override.get("startedAt"),
            "overdueHours": float(override.get("overdueHours", 0.0)),
        }
        in_degree[sid] = len(st["predecessors"])
        for p in st["predecessors"]:
            adj[p].append(sid)
            rev_adj[sid].append(p)

    # Kahn's Topological Sort
    kahn_in_deg = dict(in_degree)
    queue: deque[str] = deque([sid for sid, deg in kahn_in_deg.items() if deg == 0])
    topo_order: List[str] = []
    while queue:
        curr = queue.popleft()
        topo_order.append(curr)
        for nxt in adj[curr]:
            kahn_in_deg[nxt] -= 1
            if kahn_in_deg[nxt] == 0:
                queue.append(nxt)

    # Forward Pass (ES / EF)
    es: Dict[str, float] = {}
    ef: Dict[str, float] = {}
    for sid in topo_order:
        preds = stage_map[sid]["predecessors"]
        es[sid] = max((ef[p] for p in preds), default=0.0)
        ef[sid] = es[sid] + stage_map[sid]["durationHours"]

    project_duration = max(ef.values(), default=0.0)

    # Backward Pass (LS / LF)
    ls: Dict[str, float] = {}
    lf: Dict[str, float] = {}
    for sid in reversed(topo_order):
        succs = adj[sid]
        lf[sid] = min((ls[s] for s in succs), default=project_duration)
        ls[sid] = lf[sid] - stage_map[sid]["durationHours"]

    # Determine Unlock State via unmet topological dependencies & document approval
    node_results: List[Dict[str, Any]] = []
    blockers: List[Dict[str, Any]] = []
    missing_or_rejected_docs = 0

    for doc_name, st_val in document_statuses.items():
        if st_val in ("MISSING", "REJECTED"):
            missing_or_rejected_docs += 1

    # Helper: compute computed state per node
    computed_state_map: Dict[str, str] = {}
    unmet_preds_map: Dict[str, int] = {}

    for sid in topo_order:
        node = stage_map[sid]
        preds = node["predecessors"]
        unmet_preds = sum(1 for p in preds if computed_state_map.get(p) != "COMPLETED")
        unmet_preds_map[sid] = unmet_preds

        req_docs = node["requiredDocs"]
        unapproved_docs = [
            d for d in req_docs if document_statuses.get(d, "MISSING") != "APPROVED"
        ]

        raw = node["rawStatus"]
        if raw == "COMPLETED":
            state = "COMPLETED"
        elif any(document_statuses.get(d) == "REJECTED" for d in req_docs) or node["overdueHours"] > 0:
            state = "BLOCKED"
        elif raw == "ACTIVE" and unmet_preds == 0:
            state = "ACTIVE"
        elif unmet_preds == 0 and len(unapproved_docs) == 0:
            state = "READY"
        elif unmet_preds == 0 and len(unapproved_docs) > 0:
            state = "BLOCKED" if raw in ("BLOCKED", "ACTIVE") else "LOCKED"
        else:
            state = "LOCKED"

        computed_state_map[sid] = state

    # Reverse-BFS Root-Cause Blocker Attribution for any LOCKED or BLOCKED node
    for sid in topo_order:
        state = computed_state_map[sid]
        slack = round(ls[sid] - es[sid], 2)
        is_critical = abs(slack) < 1e-6

        if state in ("LOCKED", "BLOCKED"):
            # Traverse backwards along incoming prerequisite edges
            bfs_q: deque[Tuple[str, int]] = deque([(sid, 0)])
            visited = {sid}
            root_cause = None

            while bfs_q:
                curr_id, hops = bfs_q.popleft()
                curr_node = stage_map[curr_id]
                curr_unapproved = [
                    d
                    for d in curr_node["requiredDocs"]
                    if document_statuses.get(d, "MISSING") != "APPROVED"
                ]
                curr_state = computed_state_map[curr_id]

                if curr_unapproved or curr_node["overdueHours"] > 0 or (
                    curr_id != sid and curr_state != "COMPLETED" and not curr_node["predecessors"]
                ):
                    if curr_unapproved:
                        first_doc = curr_unapproved[0]
                        doc_st = document_statuses.get(first_doc, "MISSING")
                        reason = f"Required document '{first_doc}' has status {doc_st}"
                        condition = f"Upload and obtain APPROVED status for {first_doc}"
                    else:
                        reason = f"Upstream stage '{curr_node['title']}' overdue by {curr_node['overdueHours']:.1f}h"
                        condition = f"Complete Stage {curr_node['stepNumber']} ({curr_node['title']})"

                    root_cause = {
                        "blockedTask": f"Stage {stage_map[sid]['stepNumber']}: {stage_map[sid]['title']}",
                        "blockedStageId": sid,
                        "blockerReason": reason,
                        "responsibleRole": curr_node["role"],
                        "unlockCondition": condition,
                        "rootStageId": curr_id,
                        "hops": hops,
                    }
                    # Keep searching only if predecessor itself is blocked so we trace deepest root
                    if all(computed_state_map.get(p) == "COMPLETED" for p in curr_node["predecessors"]):
                        break

                for pred in rev_adj[curr_id]:
                    if pred not in visited and computed_state_map.get(pred) != "COMPLETED":
                        visited.add(pred)
                        bfs_q.append((pred, hops + 1))

            if root_cause:
                blockers.append(root_cause)

        node_results.append(
            {
                "stageId": sid,
                "stepNumber": stage_map[sid]["stepNumber"],
                "title": stage_map[sid]["title"],
                "role": stage_map[sid]["role"],
                "slaHours": stage_map[sid]["slaHours"],
                "durationHours": stage_map[sid]["durationHours"],
                "inDegreeStatic": in_degree[sid],
                "unmetDependencies": unmet_preds_map[sid],
                "predecessors": stage_map[sid]["predecessors"],
                "requiredDocs": stage_map[sid]["requiredDocs"],
                "earliestStart": round(es[sid], 2),
                "earliestFinish": round(ef[sid], 2),
                "latestStart": round(ls[sid], 2),
                "latestFinish": round(lf[sid], 2),
                "slackHours": slack,
                "isCriticalPath": is_critical,
                "computedState": state,
                "overdueHours": stage_map[sid]["overdueHours"],
                "completedAt": stage_map[sid]["completedAt"],
            }
        )

    remaining_work = sum(
        n["durationHours"] for n in node_results if n["computedState"] != "COMPLETED"
    )
    safe_cutoff = max(float(hours_to_cutoff), 1.0)
    cutoff_risk_score = round(
        0.6 * (remaining_work / safe_cutoff) + 0.4 * missing_or_rejected_docs, 3
    )

    return {
        "shipmentId": shipment_id,
        "topologicalOrder": topo_order,
        "projectDurationHours": round(project_duration, 2),
        "remainingWorkHours": round(remaining_work, 2),
        "hoursToCutoff": round(safe_cutoff, 2),
        "missingOrRejectedDocsCount": missing_or_rejected_docs,
        "cutoffRiskScore": cutoff_risk_score,
        "riskLevel": (
            "CRITICAL" if cutoff_risk_score >= 1.5 else "HIGH" if cutoff_risk_score >= 0.9 else "NORMAL"
        ),
        "criticalPathStages": [n["stageId"] for n in node_results if n["isCriticalPath"]],
        "nodes": node_results,
        "blockers": blockers,
    }


# ---------------------------------------------------------------------------
# 4. Deterministic 10-Year Historical Seed Generator (2017 - 2026)
# ---------------------------------------------------------------------------

def _generate_historical_shipments() -> List[Dict[str, Any]]:
    """Generate ~440 deterministic historical India->Germany shipments across 2017-2026."""
    rng = random.Random(20260418)
    now = datetime(2026, 12, 11, 16, 30, 0, tzinfo=timezone.utc)
    records: List[Dict[str, Any]] = []

    counter = 100

    def _build_shipment(comp_dt: datetime, is_recent_dense: bool = False) -> Dict[str, Any]:
        nonlocal counter
        counter += 1
        year = comp_dt.year
        corridor, origin_port, dest_port, cargo = rng.choice(CORRIDORS)
        shp_id = f"EXP-{year}-{counter:04d}"

        # Deterministic slight improvement in efficiency in recent years + occasional spikes
        year_efficiency = max(0.82, 1.12 - (year - 2017) * 0.03)
        spike = rng.random() < (0.09 if is_recent_dense else 0.11)

        bottleneck_role = rng.choices(
            STAKEHOLDER_ROLES, weights=[0.20, 0.24, 0.36, 0.20], k=1
        )[0]

        stage_timestamps: List[Dict[str, Any]] = []
        role_delays: Dict[str, float] = {r: 0.0 for r in STAKEHOLDER_ROLES}
        cursor_dt = comp_dt - timedelta(hours=96 * year_efficiency)

        total_dur = 0.0
        for st in STAGE_DEFINITIONS:
            base_sla = st["slaHours"] * year_efficiency
            extra_delay = 0.0
            if st["role"] == bottleneck_role and (spike or rng.random() < 0.45):
                extra_delay = round(rng.uniform(8.0, 42.0 if spike else 20.0), 1)
            elif rng.random() < 0.22:
                extra_delay = round(rng.uniform(1.5, 6.5), 1)

            actual_dur = round(max(2.5, base_sla * rng.uniform(0.78, 1.08) + extra_delay), 1)
            role_delays[st["role"]] = round(role_delays[st["role"]] + extra_delay, 1)
            total_dur += actual_dur

            start_dt = cursor_dt
            end_dt = cursor_dt + timedelta(hours=actual_dur)
            cursor_dt = end_dt

            stage_timestamps.append(
                {
                    "stageId": st["stageId"],
                    "stepNumber": st["stepNumber"],
                    "title": st["title"],
                    "role": st["role"],
                    "slaHours": st["slaHours"],
                    "actualHours": actual_dur,
                    "overdueHours": extra_delay,
                    "status": "COMPLETED",
                    "startedAt": start_dt.isoformat(),
                    "completedAt": end_dt.isoformat(),
                }
            )

        total_dur = round(total_dur, 1)
        target_sla = 92.0
        on_time = total_dur <= target_sla + 8.0

        # Documents & revision audit trail
        docs: List[Dict[str, Any]] = []
        total_revisions = 0
        for doc_name, owner in DOC_TEMPLATES:
            revised = rng.random() < (0.28 if spike else 0.14)
            ver = 3 if (spike and revised and rng.random() < 0.3) else (2 if revised else 1)
            total_revisions += ver - 1
            # Occasional non-approved historical anomaly snapshot or final approved state
            doc_status = "APPROVED"
            if ver > 1:
                audit = [
                    f"v1 uploaded by {owner}",
                    f"v1 rejected — HS/weight tolerance check",
                    f"v{ver} re-submitted & APPROVED",
                ]
            else:
                audit = [f"v1 uploaded by {owner}", "v1 APPROVED"]

            docs.append(
                {
                    "name": doc_name,
                    "ownerRole": owner,
                    "status": doc_status,
                    "versionCount": ver,
                    "auditTrail": audit,
                }
            )

        resolved_blockers = []
        if spike or max(role_delays.values()) >= 8.0:
            worst_stage = max(stage_timestamps, key=lambda s: s["overdueHours"])
            resolved_blockers.append(
                {
                    "blockedTask": f"Stage {worst_stage['stepNumber']}: {worst_stage['title']}",
                    "blockerReason": f"{worst_stage['role']} turnaround exceeded SLA by {worst_stage['overdueHours']:.1f}h",
                    "responsibleRole": worst_stage["role"],
                    "unlockCondition": "Document revision approved & milestone handoff confirmed",
                    "resolvedAt": worst_stage["completedAt"],
                }
            )

        return {
            "shipmentId": shp_id,
            "name": f"{cargo} ({origin_port.split()[0]} → {dest_port.split()[0]})",
            "route": corridor,
            "originPort": origin_port,
            "destinationPort": dest_port,
            "cargo": cargo,
            "completionDate": comp_dt.isoformat(),
            "totalDurationHours": total_dur,
            "targetSlaHours": target_sla,
            "onTime": on_time,
            "primaryBottleneckRole": bottleneck_role,
            "delayHoursByRole": role_delays,
            "totalOverdueHours": round(sum(role_delays.values()), 1),
            "docRevisions": total_revisions,
            "documentCount": len(docs),
            "documents": docs,
            "stageTimestamps": stage_timestamps,
            "resolvedBlockers": resolved_blockers,
            "status": "Completed (Anomaly)" if spike else ("Completed (Delayed)" if not on_time else "Completed"),
        }

    # 1. Historical multi-year entries from 2017-01-01 to 2026-11-25 (~38 per year)
    for yr in range(2017, 2027):
        max_month = 11 if yr == 2026 else 12
        for m in range(1, max_month + 1):
            count_in_month = rng.randint(3, 4)
            for _ in range(count_in_month):
                day = rng.randint(1, 28)
                hour = rng.randint(6, 21)
                dt = datetime(yr, m, day, hour, rng.randint(0, 59), tzinfo=timezone.utc)
                records.append(_build_shipment(dt))

    # 2. Dense recent 30 days up to 2026-12-11 so Month, Week, and Today (Day) views pop!
    for days_ago in range(1, 31):
        day_dt = now - timedelta(days=days_ago)
        for _ in range(rng.randint(1, 3)):
            dt = day_dt.replace(hour=rng.randint(7, 20), minute=rng.randint(0, 59))
            records.append(_build_shipment(dt, is_recent_dense=True))

    # 3. Multiple hourly entries TODAY (2026-12-11) for Today (Day) hourly bucketing
    for hr in [2, 5, 8, 10, 12, 14, 15]:
        dt = now.replace(hour=hr, minute=rng.randint(5, 50))
        records.append(_build_shipment(dt, is_recent_dense=True))

    records.sort(key=lambda r: r["completionDate"], reverse=True)
    return records


HISTORICAL_SHIPMENTS_CACHE: List[Dict[str, Any]] = _generate_historical_shipments()


# ---------------------------------------------------------------------------
# Statistical Helpers: P50, P90, IQR, EMA, BAI, Rework Rate
# ---------------------------------------------------------------------------

def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def _select_granularity(start_dt: datetime, end_dt: datetime) -> str:
    delta_days = max(0.0, (end_dt - start_dt).total_seconds() / 86400.0)
    if delta_days <= 1.2:
        return "hour"
    if delta_days <= 31.5:
        return "day"
    if delta_days <= 180.5:
        return "week"
    if delta_days <= 732.0:
        return "month"
    return "year"


def _bucket_key_and_label(dt: datetime, granularity: str) -> Tuple[str, str]:
    if granularity == "hour":
        key = dt.strftime("%Y-%m-%d %H:00")
        return key, dt.strftime("%H:00")
    if granularity == "day":
        key = dt.strftime("%Y-%m-%d")
        return key, dt.strftime("%b %d")
    if granularity == "week":
        iso = dt.isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        return key, f"W{iso.week:02d} '{str(iso.year)[2:]}"
    if granularity == "month":
        key = dt.strftime("%Y-%m")
        return key, dt.strftime("%b '%y")
    key = dt.strftime("%Y")
    return key, key


def compute_history_analytics(req: HistoryAnalyticsRequest) -> Dict[str, Any]:
    """Compute time-bucketed metrics, IQR anomalies, EMA, BAI, Rework Rate, and live DAG eval."""
    now = datetime(2026, 12, 11, 23, 59, 59, tzinfo=timezone.utc)

    # Resolve [start_dt, end_dt] window
    if req.mode == "day":
        target_day = (
            datetime.fromisoformat(req.specificDate).replace(tzinfo=timezone.utc)
            if req.specificDate
            else now
        )
        start_dt = target_day.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = target_day.replace(hour=23, minute=59, second=59, microsecond=0)
    elif req.mode == "week":
        end_dt = now
        start_dt = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif req.mode == "month":
        end_dt = now
        start_dt = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif req.mode == "year":
        end_dt = now
        start_dt = (now - timedelta(days=364)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif req.mode == "multi_year":
        end_dt = now
        start_dt = datetime(now.year - req.yearSpan + 1, 1, 1, tzinfo=timezone.utc)
    else:  # custom
        start_dt = (
            datetime.fromisoformat(req.startDate).replace(tzinfo=timezone.utc)
            if req.startDate
            else datetime(now.year - 1, 1, 1, tzinfo=timezone.utc)
        )
        end_dt = (
            datetime.fromisoformat(req.endDate).replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
            if req.endDate
            else now
        )

    granularity = _select_granularity(start_dt, end_dt)

    # Filter shipments in date range
    window_shipments = [
        s
        for s in HISTORICAL_SHIPMENTS_CACHE
        if start_dt <= datetime.fromisoformat(s["completionDate"]) <= end_dt
    ]

    # IQR Anomaly Detection on filtered cohort
    durations = sorted(s["totalDurationHours"] for s in window_shipments)
    q1 = _percentile(durations, 25.0)
    p50 = _percentile(durations, 50.0)
    q3 = _percentile(durations, 75.0)
    p90 = _percentile(durations, 90.0)
    iqr = q3 - q1
    upper_fence = q3 + 1.5 * iqr if durations else 9999.0

    flagged_shipments: List[Dict[str, Any]] = []
    for s in window_shipments:
        is_iqr_outlier = s["totalDurationHours"] > upper_fence and len(durations) >= 4
        flagged_shipments.append({**s, "isIqrOutlier": is_iqr_outlier})

    # Optional sub-slice drilldown (when clicking a bar on Chart 1/2)
    ledger_shipments = flagged_shipments
    if req.bucketFilter:
        ledger_shipments = [
            s
            for s in flagged_shipments
            if _bucket_key_and_label(datetime.fromisoformat(s["completionDate"]), granularity)[0]
            == req.bucketFilter
        ]

    # Group into time buckets
    buckets_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    bucket_labels: Dict[str, str] = {}
    for s in flagged_shipments:
        dt = datetime.fromisoformat(s["completionDate"])
        b_key, b_label = _bucket_key_and_label(dt, granularity)
        buckets_raw[b_key].append(s)
        bucket_labels[b_key] = b_label

    sorted_keys = sorted(buckets_raw.keys())
    n_buckets = max(len(sorted_keys), 1)
    alpha = 2.0 / (min(n_buckets, 7) + 1.0)
    ema_prev: Optional[float] = None

    series: List[Dict[str, Any]] = []
    for b_key in sorted_keys:
        items = buckets_raw[b_key]
        b_durs = sorted(x["totalDurationHours"] for x in items)
        b_avg = sum(b_durs) / len(b_durs)
        ema_val = b_avg if ema_prev is None else (alpha * b_avg + (1.0 - alpha) * ema_prev)
        ema_prev = ema_val

        role_totals = {r: sum(x["delayHoursByRole"][r] for x in items) for r in STAKEHOLDER_ROLES}
        total_role_delay = sum(role_totals.values())
        bai = {
            r: round((role_totals[r] / total_role_delay * 100.0), 1) if total_role_delay > 0 else 25.0
            for r in STAKEHOLDER_ROLES
        }

        on_time_cnt = sum(1 for x in items if x["onTime"])
        series.append(
            {
                "bucketKey": b_key,
                "label": bucket_labels[b_key],
                "completedCount": len(items),
                "avgDurationHours": round(b_avg, 1),
                "p50Hours": round(_percentile(b_durs, 50.0), 1),
                "p90Hours": round(_percentile(b_durs, 90.0), 1),
                "emaDurationHours": round(ema_val, 1),
                "onTimeRatePct": round(on_time_cnt / len(items) * 100.0, 1),
                "iqrOutlierCount": sum(1 for x in items if x["isIqrOutlier"]),
                "exporterDelayPct": bai["Exporter"],
                "forwarderDelayPct": bai["Freight Forwarder"],
                "customsDelayPct": bai["Customs Broker"],
                "transporterDelayPct": bai["Transporter"],
            }
        )

    # Overall Summary KPIs across ledger/window
    active_cohort = ledger_shipments if ledger_shipments else flagged_shipments
    total_count = len(active_cohort)
    on_time_total = sum(1 for s in active_cohort if s["onTime"])
    total_stages = total_count * 6
    overdue_stages = sum(
        1 for s in active_cohort for st in s["stageTimestamps"] if st["overdueHours"] > 0
    )

    total_docs = sum(s["documentCount"] for s in active_cohort)
    total_rework = sum(s["docRevisions"] for s in active_cohort)
    doc_rework_rate = round(total_rework / total_docs, 3) if total_docs > 0 else 0.0
    avg_revisions_per_shp = round(total_rework / total_count, 2) if total_count > 0 else 0.0

    # Overall Bottleneck Attribution Index (BAI)
    overall_role_delay = {
        r: sum(s["delayHoursByRole"][r] for s in active_cohort) for r in STAKEHOLDER_ROLES
    }
    overall_delay_sum = sum(overall_role_delay.values())
    overall_bai = {
        r: round((overall_role_delay[r] / overall_delay_sum * 100.0), 1)
        if overall_delay_sum > 0
        else 25.0
        for r in STAKEHOLDER_ROLES
    }

    # Document Checklist Funnel breakdown
    doc_funnel = [
        {"status": "Approved (v1 Clean)", "count": max(total_docs - total_rework, 0)},
        {"status": "Revised (v2/v3 -> Approved)", "count": total_rework},
        {"status": "In Review / Uploaded", "count": max(1, int(total_count * 0.08))},
        {"status": "Missing / Rejected Alerts", "count": sum(len(s["resolvedBlockers"]) for s in active_cohort)},
    ]

    # Evaluate Live / Selected Shipment DAG + CPM + Reverse-BFS
    selected_shp = None
    if req.shipmentId:
        selected_shp = next(
            (s for s in HISTORICAL_SHIPMENTS_CACHE if s["shipmentId"] == req.shipmentId),
            None,
        )

    if selected_shp:
        dag_eval = evaluate_workflow_dag(
            stages_state={
                st["stageId"]: {
                    "status": "COMPLETED",
                    "durationHours": st["actualHours"],
                    "overdueHours": st["overdueHours"],
                    "completedAt": st["completedAt"],
                }
                for st in selected_shp["stageTimestamps"]
            },
            document_statuses={d["name"]: "APPROVED" for d in selected_shp["documents"]},
            hours_to_cutoff=48.0,
            shipment_id=selected_shp["shipmentId"],
        )
        # Preserve historical resolved blockers on replay
        dag_eval["historicalResolvedBlockers"] = selected_shp["resolvedBlockers"]
    else:
        # Live active workspace sample showing Kahn unlock + Critical Path + Reverse-BFS Blocker
        dag_eval = evaluate_workflow_dag(
            stages_state={
                "STG-1": {"status": "COMPLETED", "durationHours": 5.5},
                "STG-2": {"status": "COMPLETED", "durationHours": 14.0},
                "STG-3": {"status": "COMPLETED", "durationHours": 11.5},
                "STG-4": {"status": "ACTIVE", "durationHours": 22.0, "overdueHours": 0.0},
                "STG-5": {"status": "LOCKED", "durationHours": 20.0, "overdueHours": 4.5},
                "STG-6": {"status": "LOCKED", "durationHours": 18.0},
            },
            document_statuses={
                "Booking Confirmation": "APPROVED",
                "Commercial Invoice": "APPROVED",
                "Packing List": "APPROVED",
                "Transport Receipt": "UPLOADED",
                "Certificate of Origin": "REJECTED",
                "Customs Declaration": "MISSING",
                "Bill of Lading": "MISSING",
                "VGM Declaration": "MISSING",
            },
            hours_to_cutoff=30.0,
            shipment_id="EXP-2026-0418",
        )

    return {
        "granularity": granularity,
        "dateRange": {"start": start_dt.isoformat(), "end": end_dt.isoformat()},
        "bucketFilter": req.bucketFilter,
        "kpis": {
            "completedShipments": total_count,
            "p50Hours": round(p50, 1),
            "p90Hours": round(p90, 1),
            "iqrThresholdHours": round(upper_fence, 1),
            "iqrOutliersCount": sum(1 for s in active_cohort if s["isIqrOutlier"]),
            "onTimeRatePct": round(on_time_total / total_count * 100.0, 1) if total_count > 0 else 0.0,
            "overdueTaskRatePct": round(overdue_stages / total_stages * 100.0, 1) if total_stages > 0 else 0.0,
            "avgDocRevisions": avg_revisions_per_shp,
            "docReworkRate": doc_rework_rate,
            "bottleneckAttributionIndex": overall_bai,
        },
        "timeSeries": series,
        "documentFunnel": doc_funnel,
        "workflowAnalysis": dag_eval,
        "shipments": ledger_shipments[:150],
    }
