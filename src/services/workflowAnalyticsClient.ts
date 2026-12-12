export type AnalyticsMode = 'day' | 'week' | 'month' | 'year' | 'custom' | 'multi_year';

export type StakeholderAnalyticsRole =
  | 'Exporter'
  | 'Freight Forwarder'
  | 'Customs Broker'
  | 'Transporter';

export type ComputedStageState = 'COMPLETED' | 'ACTIVE' | 'READY' | 'BLOCKED' | 'LOCKED';
export type DocApprovalState = 'APPROVED' | 'UPLOADED' | 'MISSING' | 'REJECTED';

export interface HistoryAnalyticsRequest {
  mode: AnalyticsMode;
  specificDate?: string;
  startDate?: string;
  endDate?: string;
  yearSpan: number;
  shipmentId?: string | null;
  bucketFilter?: string | null;
}

export interface WorkflowNode {
  stageId: string;
  stepNumber: number;
  title: string;
  role: StakeholderAnalyticsRole;
  slaHours: number;
  durationHours: number;
  inDegreeStatic: number;
  unmetDependencies: number;
  predecessors: string[];
  requiredDocs: string[];
  earliestStart: number;
  earliestFinish: number;
  latestStart: number;
  latestFinish: number;
  slackHours: number;
  isCriticalPath: boolean;
  computedState: ComputedStageState;
  overdueHours: number;
  completedAt?: string | null;
}

export interface WorkflowBlocker {
  blockedTask: string;
  blockedStageId?: string;
  blockerReason: string;
  responsibleRole: StakeholderAnalyticsRole;
  unlockCondition: string;
  rootStageId?: string;
  hops?: number;
  resolvedAt?: string;
}

export interface WorkflowAnalysisResult {
  shipmentId: string;
  topologicalOrder: string[];
  projectDurationHours: number;
  remainingWorkHours: number;
  hoursToCutoff: number;
  missingOrRejectedDocsCount: number;
  cutoffRiskScore: number;
  riskLevel: 'NORMAL' | 'HIGH' | 'CRITICAL';
  criticalPathStages: string[];
  nodes: WorkflowNode[];
  blockers: WorkflowBlocker[];
  historicalResolvedBlockers?: WorkflowBlocker[];
}

export interface TimeSeriesBucket {
  bucketKey: string;
  label: string;
  completedCount: number;
  avgDurationHours: number;
  p50Hours: number;
  p90Hours: number;
  emaDurationHours: number;
  onTimeRatePct: number;
  iqrOutlierCount: number;
  exporterDelayPct: number;
  forwarderDelayPct: number;
  customsDelayPct: number;
  transporterDelayPct: number;
}

export interface HistoricalStageTimestamp {
  stageId: string;
  stepNumber: number;
  title: string;
  role: StakeholderAnalyticsRole;
  slaHours: number;
  actualHours: number;
  overdueHours: number;
  status: string;
  startedAt: string;
  completedAt: string;
}

export interface HistoricalDocAudit {
  name: string;
  ownerRole: StakeholderAnalyticsRole;
  status: DocApprovalState;
  versionCount: number;
  auditTrail: string[];
}

export interface HistoricalShipmentRecord {
  shipmentId: string;
  name: string;
  route: string;
  originPort: string;
  destinationPort: string;
  cargo: string;
  completionDate: string;
  totalDurationHours: number;
  targetSlaHours: number;
  onTime: boolean;
  primaryBottleneckRole: StakeholderAnalyticsRole;
  delayHoursByRole: Record<StakeholderAnalyticsRole, number>;
  totalOverdueHours: number;
  docRevisions: number;
  documentCount: number;
  documents: HistoricalDocAudit[];
  stageTimestamps: HistoricalStageTimestamp[];
  resolvedBlockers: WorkflowBlocker[];
  status: string;
  isIqrOutlier?: boolean;
}

export interface HistoryAnalyticsResponse {
  granularity: 'hour' | 'day' | 'week' | 'month' | 'year';
  dateRange: { start: string; end: string };
  bucketFilter?: string | null;
  kpis: {
    completedShipments: number;
    p50Hours: number;
    p90Hours: number;
    iqrThresholdHours: number;
    iqrOutliersCount: number;
    onTimeRatePct: number;
    overdueTaskRatePct: number;
    avgDocRevisions: number;
    docReworkRate: number;
    bottleneckAttributionIndex: Record<StakeholderAnalyticsRole, number>;
  };
  timeSeries: TimeSeriesBucket[];
  documentFunnel: Array<{ status: string; count: number }>;
  workflowAnalysis: WorkflowAnalysisResult;
  shipments: HistoricalShipmentRecord[];
  sourceMode?: 'backend' | 'local';
}

export interface StageDefinition {
  stageId: string;
  stepNumber: number;
  title: string;
  role: StakeholderAnalyticsRole;
  slaHours: number;
  requiredDocs: string[];
  predecessors: string[];
}

export const EXPORT_DAG_STAGES: StageDefinition[] = [
  {
    stageId: 'STG-1',
    stepNumber: 1,
    title: 'Create & Invite Stakeholders',
    role: 'Exporter',
    slaHours: 6,
    requiredDocs: [],
    predecessors: [],
  },
  {
    stageId: 'STG-2',
    stepNumber: 2,
    title: 'Accept & Book Vessel Space',
    role: 'Freight Forwarder',
    slaHours: 14,
    requiredDocs: ['Booking Confirmation'],
    predecessors: ['STG-1'],
  },
  {
    stageId: 'STG-3',
    stepNumber: 3,
    title: 'Upload Invoice & Packing List',
    role: 'Exporter',
    slaHours: 12,
    requiredDocs: ['Commercial Invoice', 'Packing List'],
    predecessors: ['STG-1'],
  },
  {
    stageId: 'STG-4',
    stepNumber: 4,
    title: 'Pick Up & Move to Port / Depot',
    role: 'Transporter',
    slaHours: 22,
    requiredDocs: ['Transport Receipt'],
    predecessors: ['STG-2', 'STG-3'],
  },
  {
    stageId: 'STG-5',
    stepNumber: 5,
    title: 'Shipping Bill & Export Clearance',
    role: 'Customs Broker',
    slaHours: 20,
    requiredDocs: [
      'Commercial Invoice',
      'Packing List',
      'Certificate of Origin',
      'Customs Declaration',
    ],
    predecessors: ['STG-3', 'STG-4'],
  },
  {
    stageId: 'STG-6',
    stepNumber: 6,
    title: 'Load, Bill of Lading & Departure',
    role: 'Freight Forwarder',
    slaHours: 18,
    requiredDocs: ['Bill of Lading', 'VGM Declaration'],
    predecessors: ['STG-2', 'STG-5'],
  },
];

export const DEFAULT_LIVE_STAGES_STATE: Record<
  string,
  { status: ComputedStageState; durationHours?: number; overdueHours?: number }
> = {
  'STG-1': { status: 'COMPLETED', durationHours: 5.5 },
  'STG-2': { status: 'COMPLETED', durationHours: 14.0 },
  'STG-3': { status: 'COMPLETED', durationHours: 11.5 },
  'STG-4': { status: 'ACTIVE', durationHours: 22.0, overdueHours: 0 },
  'STG-5': { status: 'LOCKED', durationHours: 20.0, overdueHours: 4.5 },
  'STG-6': { status: 'LOCKED', durationHours: 18.0 },
};

export const DEFAULT_LIVE_DOCUMENT_STATUSES: Record<string, DocApprovalState> = {
  'Booking Confirmation': 'APPROVED',
  'Commercial Invoice': 'APPROVED',
  'Packing List': 'APPROVED',
  'Transport Receipt': 'UPLOADED',
  'Certificate of Origin': 'REJECTED',
  'Customs Declaration': 'MISSING',
  'Bill of Lading': 'MISSING',
  'VGM Declaration': 'MISSING',
};

// ---------------------------------------------------------------------------
// Local DAG + Kahn + CPM + Reverse-BFS Evaluator (matches Python backend)
// ---------------------------------------------------------------------------

export function evaluateWorkflowDagLocal(
  stagesState: Record<
    string,
    { status?: ComputedStageState; durationHours?: number; overdueHours?: number; completedAt?: string }
  > = DEFAULT_LIVE_STAGES_STATE,
  documentStatuses: Record<string, DocApprovalState> = DEFAULT_LIVE_DOCUMENT_STATUSES,
  hoursToCutoff = 30,
  shipmentId = 'EXP-2026-0418'
): WorkflowAnalysisResult {
  const stageMap: Record<
    string,
    StageDefinition & {
      durationHours: number;
      rawStatus: ComputedStageState;
      overdueHours: number;
      completedAt?: string;
    }
  > = {};
  const inDegree: Record<string, number> = {};
  const adj: Record<string, string[]> = {};
  const revAdj: Record<string, string[]> = {};

  EXPORT_DAG_STAGES.forEach((st) => {
    adj[st.stageId] = [];
    revAdj[st.stageId] = [];
  });

  for (const st of EXPORT_DAG_STAGES) {
    const ov = stagesState[st.stageId] ?? {};
    stageMap[st.stageId] = {
      ...st,
      durationHours: Number(ov.durationHours ?? st.slaHours),
      rawStatus: ov.status ?? 'LOCKED',
      overdueHours: Number(ov.overdueHours ?? 0),
      completedAt: ov.completedAt,
    };
    inDegree[st.stageId] = st.predecessors.length;
    for (const p of st.predecessors) {
      adj[p].push(st.stageId);
      revAdj[st.stageId].push(p);
    }
  }

  // Kahn's Topological Sort
  const kahnDeg = { ...inDegree };
  const queue: string[] = Object.keys(kahnDeg).filter((k) => kahnDeg[k] === 0);
  const topoOrder: string[] = [];
  while (queue.length > 0) {
    const curr = queue.shift()!;
    topoOrder.push(curr);
    for (const nxt of adj[curr]) {
      kahnDeg[nxt] -= 1;
      if (kahnDeg[nxt] === 0) queue.push(nxt);
    }
  }

  // Forward Pass (ES / EF)
  const es: Record<string, number> = {};
  const ef: Record<string, number> = {};
  for (const sid of topoOrder) {
    const preds = stageMap[sid].predecessors;
    es[sid] = preds.length > 0 ? Math.max(...preds.map((p) => ef[p])) : 0;
    ef[sid] = es[sid] + stageMap[sid].durationHours;
  }

  const projectDuration = Math.max(...Object.values(ef), 0);

  // Backward Pass (LS / LF)
  const ls: Record<string, number> = {};
  const lf: Record<string, number> = {};
  for (const sid of [...topoOrder].reverse()) {
    const succs = adj[sid];
    lf[sid] = succs.length > 0 ? Math.min(...succs.map((s) => ls[s])) : projectDuration;
    ls[sid] = lf[sid] - stageMap[sid].durationHours;
  }

  const missingOrRejectedDocsCount = Object.values(documentStatuses).filter(
    (s) => s === 'MISSING' || s === 'REJECTED'
  ).length;

  const computedStateMap: Record<string, ComputedStageState> = {};
  const unmetPredsMap: Record<string, number> = {};

  for (const sid of topoOrder) {
    const node = stageMap[sid];
    const unmet = node.predecessors.filter((p) => computedStateMap[p] !== 'COMPLETED').length;
    unmetPredsMap[sid] = unmet;
    const unapproved = node.requiredDocs.filter(
      (d) => (documentStatuses[d] ?? 'MISSING') !== 'APPROVED'
    );
    const hasRejected = node.requiredDocs.some((d) => documentStatuses[d] === 'REJECTED');

    let state: ComputedStageState;
    if (node.rawStatus === 'COMPLETED') {
      state = 'COMPLETED';
    } else if (hasRejected || node.overdueHours > 0) {
      state = 'BLOCKED';
    } else if (node.rawStatus === 'ACTIVE' && unmet === 0) {
      state = 'ACTIVE';
    } else if (unmet === 0 && unapproved.length === 0) {
      state = 'READY';
    } else if (unmet === 0 && unapproved.length > 0) {
      state = node.rawStatus === 'BLOCKED' || node.rawStatus === 'ACTIVE' ? 'BLOCKED' : 'LOCKED';
    } else {
      state = 'LOCKED';
    }
    computedStateMap[sid] = state;
  }

  const blockers: WorkflowBlocker[] = [];
  const nodes: WorkflowNode[] = [];

  for (const sid of topoOrder) {
    const node = stageMap[sid];
    const state = computedStateMap[sid];
    const slack = Number((ls[sid] - es[sid]).toFixed(2));
    const isCriticalPath = Math.abs(slack) < 1e-6;

    if (state === 'LOCKED' || state === 'BLOCKED') {
      const bfsQ: Array<[string, number]> = [[sid, 0]];
      const visited = new Set<string>([sid]);
      let rootCause: WorkflowBlocker | null = null;

      while (bfsQ.length > 0) {
        const [currId, hops] = bfsQ.shift()!;
        const currNode = stageMap[currId];
        const currUnapproved = currNode.requiredDocs.filter(
          (d) => (documentStatuses[d] ?? 'MISSING') !== 'APPROVED'
        );
        const currState = computedStateMap[currId];

        if (
          currUnapproved.length > 0 ||
          currNode.overdueHours > 0 ||
          (currId !== sid && currState !== 'COMPLETED' && currNode.predecessors.length === 0)
        ) {
          const firstDoc = currUnapproved[0];
          const docStatus = firstDoc ? documentStatuses[firstDoc] ?? 'MISSING' : 'MISSING';
          rootCause = {
            blockedTask: `Stage ${node.stepNumber}: ${node.title}`,
            blockedStageId: sid,
            blockerReason: firstDoc
              ? `Required document '${firstDoc}' has status ${docStatus}`
              : `Upstream stage '${currNode.title}' overdue by ${currNode.overdueHours.toFixed(1)}h`,
            responsibleRole: currNode.role,
            unlockCondition: firstDoc
              ? `Upload and obtain APPROVED status for ${firstDoc}`
              : `Complete Stage ${currNode.stepNumber} (${currNode.title})`,
            rootStageId: currId,
            hops,
          };
          if (currNode.predecessors.every((p) => computedStateMap[p] === 'COMPLETED')) {
            break;
          }
        }

        for (const pred of revAdj[currId]) {
          if (!visited.has(pred) && computedStateMap[pred] !== 'COMPLETED') {
            visited.add(pred);
            bfsQ.push([pred, hops + 1]);
          }
        }
      }
      if (rootCause) blockers.push(rootCause);
    }

    nodes.push({
      stageId: sid,
      stepNumber: node.stepNumber,
      title: node.title,
      role: node.role,
      slaHours: node.slaHours,
      durationHours: node.durationHours,
      inDegreeStatic: inDegree[sid],
      unmetDependencies: unmetPredsMap[sid],
      predecessors: node.predecessors,
      requiredDocs: node.requiredDocs,
      earliestStart: Number(es[sid].toFixed(2)),
      earliestFinish: Number(ef[sid].toFixed(2)),
      latestStart: Number(ls[sid].toFixed(2)),
      latestFinish: Number(lf[sid].toFixed(2)),
      slackHours: slack,
      isCriticalPath,
      computedState: state,
      overdueHours: node.overdueHours,
      completedAt: node.completedAt ?? null,
    });
  }

  const remainingWork = nodes
    .filter((n) => n.computedState !== 'COMPLETED')
    .reduce((acc, n) => acc + n.durationHours, 0);
  const safeCutoff = Math.max(hoursToCutoff, 1);
  const cutoffRiskScore = Number(
    (0.6 * (remainingWork / safeCutoff) + 0.4 * missingOrRejectedDocsCount).toFixed(3)
  );

  return {
    shipmentId,
    topologicalOrder: topoOrder,
    projectDurationHours: Number(projectDuration.toFixed(2)),
    remainingWorkHours: Number(remainingWork.toFixed(2)),
    hoursToCutoff: Number(safeCutoff.toFixed(2)),
    missingOrRejectedDocsCount,
    cutoffRiskScore,
    riskLevel:
      cutoffRiskScore >= 1.5 ? 'CRITICAL' : cutoffRiskScore >= 0.9 ? 'HIGH' : 'NORMAL',
    criticalPathStages: nodes.filter((n) => n.isCriticalPath).map((n) => n.stageId),
    nodes,
    blockers,
  };
}

// ---------------------------------------------------------------------------
// Local Deterministic 10-Year Historical Seed & Fallback Stats Engine
// ---------------------------------------------------------------------------

const ROLES: StakeholderAnalyticsRole[] = [
  'Exporter',
  'Freight Forwarder',
  'Customs Broker',
  'Transporter',
];

const CORRIDORS_LOCAL = [
  ['INMAA → DEHAM', 'Chennai Port (INMAA)', 'Hamburg (DEHAM)', 'Malabar Black Pepper & Turmeric'],
  ['INTUT → DEHAM', 'Tuticorin (INTUT)', 'Hamburg (DEHAM)', 'Organic Cotton Apparel & Textiles'],
  ['INCOK → DEBRV', 'Cochin Port (INCOK)', 'Bremerhaven (DEBRV)', 'Arabica Coffee Beans & Spices'],
  ['INNSA → DEHAM', 'Nhava Sheva (INNSA)', 'Hamburg (DEHAM)', 'Precision CNC Auto Components'],
] as const;

const DOC_TEMPLATES_LOCAL: Array<[string, StakeholderAnalyticsRole]> = [
  ['Commercial Invoice', 'Exporter'],
  ['Packing List', 'Exporter'],
  ['Booking Confirmation', 'Freight Forwarder'],
  ['Transport Receipt', 'Transporter'],
  ['Certificate of Origin', 'Exporter'],
  ['Customs Declaration', 'Customs Broker'],
  ['VGM Declaration', 'Freight Forwarder'],
  ['Bill of Lading', 'Freight Forwarder'],
];

function createSeededRng(seed: number) {
  let state = seed >>> 0;
  return () => {
    state = (1664525 * state + 1013904223) >>> 0;
    return state / 0xffffffff;
  };
}

let cachedLocalHistory: HistoricalShipmentRecord[] | null = null;

function getLocalHistoricalShipments(): HistoricalShipmentRecord[] {
  if (cachedLocalHistory) return cachedLocalHistory;
  const rng = createSeededRng(20260418);
  const now = new Date('2026-12-11T16:30:00.000Z');
  const out: HistoricalShipmentRecord[] = [];
  let counter = 100;

  const pushRecord = (dt: Date, dense = false) => {
    counter += 1;
    const yr = dt.getUTCFullYear();
    const [route, originPort, destPort, cargo] =
      CORRIDORS_LOCAL[Math.floor(rng() * CORRIDORS_LOCAL.length)];
    const shpId = `EXP-${yr}-${String(counter).padStart(4, '0')}`;
    const eff = Math.max(0.82, 1.12 - (yr - 2017) * 0.03);
    const spike = rng() < (dense ? 0.09 : 0.11);
    const roleWeights = [0.2, 0.44, 0.8, 1.0];
    const rw = rng();
    const bottleneckRole = ROLES[roleWeights.findIndex((w) => rw <= w)] ?? 'Customs Broker';

    const roleDelays: Record<StakeholderAnalyticsRole, number> = {
      Exporter: 0,
      'Freight Forwarder': 0,
      'Customs Broker': 0,
      Transporter: 0,
    };

    const stageTimestamps: HistoricalStageTimestamp[] = [];
    let cursorMs = dt.getTime() - 96 * eff * 3600_000;
    let totalDur = 0;

    for (const st of EXPORT_DAG_STAGES) {
      const base = st.slaHours * eff;
      let extra = 0;
      if (st.role === bottleneckRole && (spike || rng() < 0.45)) {
        extra = Number((8 + rng() * (spike ? 34 : 12)).toFixed(1));
      } else if (rng() < 0.22) {
        extra = Number((1.5 + rng() * 5).toFixed(1));
      }
      const actual = Number(Math.max(2.5, base * (0.78 + rng() * 0.3) + extra).toFixed(1));
      roleDelays[st.role] = Number((roleDelays[st.role] + extra).toFixed(1));
      totalDur += actual;
      const startIso = new Date(cursorMs).toISOString();
      cursorMs += actual * 3600_000;
      const endIso = new Date(cursorMs).toISOString();

      stageTimestamps.push({
        stageId: st.stageId,
        stepNumber: st.stepNumber,
        title: st.title,
        role: st.role,
        slaHours: st.slaHours,
        actualHours: actual,
        overdueHours: extra,
        status: 'COMPLETED',
        startedAt: startIso,
        completedAt: endIso,
      });
    }

    totalDur = Number(totalDur.toFixed(1));
    let totalRevisions = 0;
    const documents: HistoricalDocAudit[] = DOC_TEMPLATES_LOCAL.map(([docName, owner]) => {
      const revised = rng() < (spike ? 0.28 : 0.14);
      const ver = spike && revised && rng() < 0.3 ? 3 : revised ? 2 : 1;
      totalRevisions += ver - 1;
      return {
        name: docName,
        ownerRole: owner,
        status: 'APPROVED',
        versionCount: ver,
        auditTrail:
          ver > 1
            ? [
                `v1 uploaded by ${owner}`,
                'v1 rejected — HS/weight verification tolerance',
                `v${ver} re-submitted & APPROVED`,
              ]
            : [`v1 uploaded by ${owner}`, 'v1 APPROVED'],
      };
    });

    const worstStage = [...stageTimestamps].sort((a, b) => b.overdueHours - a.overdueHours)[0];
    const resolvedBlockers: WorkflowBlocker[] =
      spike || Math.max(...Object.values(roleDelays)) >= 8
        ? [
            {
              blockedTask: `Stage ${worstStage.stepNumber}: ${worstStage.title}`,
              blockerReason: `${worstStage.role} exceeded SLA by ${worstStage.overdueHours.toFixed(1)}h`,
              responsibleRole: worstStage.role,
              unlockCondition: 'Document revision approved & milestone handoff verified',
              resolvedAt: worstStage.completedAt,
            },
          ]
        : [];

    const onTime = totalDur <= 100;
    out.push({
      shipmentId: shpId,
      name: `${cargo} (${originPort.split(' ')[0]} → ${destPort.split(' ')[0]})`,
      route,
      originPort,
      destinationPort: destPort,
      cargo,
      completionDate: dt.toISOString(),
      totalDurationHours: totalDur,
      targetSlaHours: 92,
      onTime,
      primaryBottleneckRole: bottleneckRole,
      delayHoursByRole: roleDelays,
      totalOverdueHours: Number(
        Object.values(roleDelays)
          .reduce((a, b) => a + b, 0)
          .toFixed(1)
      ),
      docRevisions: totalRevisions,
      documentCount: documents.length,
      documents,
      stageTimestamps,
      resolvedBlockers,
      status: spike ? 'Completed (Anomaly)' : !onTime ? 'Completed (Delayed)' : 'Completed',
    });
  };

  for (let yr = 2017; yr <= 2026; yr += 1) {
    const maxM = yr === 2026 ? 11 : 12;
    for (let m = 1; m <= maxM; m += 1) {
      const cnt = 3 + Math.floor(rng() * 2);
      for (let i = 0; i < cnt; i += 1) {
        const day = 1 + Math.floor(rng() * 27);
        const hr = 6 + Math.floor(rng() * 15);
        pushRecord(new Date(Date.UTC(yr, m - 1, day, hr, Math.floor(rng() * 59))));
      }
    }
  }

  for (let d = 1; d <= 30; d += 1) {
    const cnt = 1 + Math.floor(rng() * 2);
    for (let i = 0; i < cnt; i += 1) {
      const dt = new Date(now.getTime() - d * 86400_000);
      dt.setUTCHours(8 + Math.floor(rng() * 12), Math.floor(rng() * 59), 0, 0);
      pushRecord(dt, true);
    }
  }

  for (const hr of [2, 5, 8, 10, 12, 14, 15]) {
    const dt = new Date(now.getTime());
    dt.setUTCHours(hr, 15 + Math.floor(rng() * 35), 0, 0);
    pushRecord(dt, true);
  }

  out.sort((a, b) => b.completionDate.localeCompare(a.completionDate));
  cachedLocalHistory = out;
  return out;
}

function percentile(sorted: number[], pct: number): number {
  if (sorted.length === 0) return 0;
  if (sorted.length === 1) return sorted[0];
  const k = (sorted.length - 1) * (pct / 100);
  const f = Math.floor(k);
  const c = Math.ceil(k);
  if (f === c) return sorted[f];
  return sorted[f] + (sorted[c] - sorted[f]) * (k - f);
}

function getBucketInfo(dt: Date, gran: HistoryAnalyticsResponse['granularity']): [string, string] {
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const d = String(dt.getUTCDate()).padStart(2, '0');
  const h = String(dt.getUTCHours()).padStart(2, '0');
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  if (gran === 'hour') return [`${y}-${m}-${d} ${h}:00`, `${h}:00`];
  if (gran === 'day') return [`${y}-${m}-${d}`, `${months[dt.getUTCMonth()]} ${d}`];
  if (gran === 'week') {
    const startOfYear = new Date(Date.UTC(y, 0, 1));
    const wk = Math.max(1, Math.ceil(((dt.getTime() - startOfYear.getTime()) / 86400_000 + 1) / 7));
    return [`${y}-W${String(wk).padStart(2, '0')}`, `W${String(wk).padStart(2, '0')} '${String(y).slice(2)}`];
  }
  if (gran === 'month') return [`${y}-${m}`, `${months[dt.getUTCMonth()]} '${String(y).slice(2)}`];
  return [`${y}`, `${y}`];
}

export function computeHistoryAnalyticsLocal(
  req: HistoryAnalyticsRequest
): HistoryAnalyticsResponse {
  const now = new Date('2026-12-11T23:59:59.000Z');
  let startDt: Date;
  let endDt: Date;

  if (req.mode === 'day') {
    const base = req.specificDate ? new Date(`${req.specificDate}T00:00:00.000Z`) : new Date(now);
    startDt = new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth(), base.getUTCDate(), 0, 0, 0));
    endDt = new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth(), base.getUTCDate(), 23, 59, 59));
  } else if (req.mode === 'week') {
    endDt = now;
    startDt = new Date(now.getTime() - 6 * 86400_000);
    startDt.setUTCHours(0, 0, 0, 0);
  } else if (req.mode === 'month') {
    endDt = now;
    startDt = new Date(now.getTime() - 29 * 86400_000);
    startDt.setUTCHours(0, 0, 0, 0);
  } else if (req.mode === 'year') {
    endDt = now;
    startDt = new Date(now.getTime() - 364 * 86400_000);
    startDt.setUTCHours(0, 0, 0, 0);
  } else if (req.mode === 'multi_year') {
    endDt = now;
    startDt = new Date(Date.UTC(now.getUTCFullYear() - req.yearSpan + 1, 0, 1, 0, 0, 0));
  } else {
    startDt = req.startDate
      ? new Date(`${req.startDate}T00:00:00.000Z`)
      : new Date(Date.UTC(now.getUTCFullYear() - 1, 0, 1));
    endDt = req.endDate ? new Date(`${req.endDate}T23:59:59.000Z`) : now;
  }

  const deltaDays = Math.max(0, (endDt.getTime() - startDt.getTime()) / 86400_000);
  const granularity: HistoryAnalyticsResponse['granularity'] =
    deltaDays <= 1.2
      ? 'hour'
      : deltaDays <= 31.5
        ? 'day'
        : deltaDays <= 180.5
          ? 'week'
          : deltaDays <= 732
            ? 'month'
            : 'year';

  const all = getLocalHistoricalShipments();
  const windowRecords = all.filter((s) => {
    const t = new Date(s.completionDate).getTime();
    return t >= startDt.getTime() && t <= endDt.getTime();
  });

  const durs = [...windowRecords.map((s) => s.totalDurationHours)].sort((a, b) => a - b);
  const q1 = percentile(durs, 25);
  const p50 = percentile(durs, 50);
  const q3 = percentile(durs, 75);
  const p90 = percentile(durs, 90);
  const upperFence = durs.length > 0 ? q3 + 1.5 * (q3 - q1) : 9999;

  const flagged = windowRecords.map((s) => ({
    ...s,
    isIqrOutlier: durs.length >= 4 && s.totalDurationHours > upperFence,
  }));

  const ledger = req.bucketFilter
    ? flagged.filter((s) => getBucketInfo(new Date(s.completionDate), granularity)[0] === req.bucketFilter)
    : flagged;

  const grouped = new Map<string, { label: string; items: typeof flagged }>();
  for (const s of flagged) {
    const [k, label] = getBucketInfo(new Date(s.completionDate), granularity);
    const entry = grouped.get(k) ?? { label, items: [] };
    entry.items.push(s);
    grouped.set(k, entry);
  }

  const keys = [...grouped.keys()].sort();
  const alpha = 2 / (Math.min(Math.max(keys.length, 1), 7) + 1);
  let emaPrev: number | null = null;

  const timeSeries: TimeSeriesBucket[] = keys.map((k) => {
    const { label, items } = grouped.get(k)!;
    const bd = [...items.map((x) => x.totalDurationHours)].sort((a, b) => a - b);
    const avg = bd.reduce((a, b) => a + b, 0) / bd.length;
    const ema = emaPrev === null ? avg : alpha * avg + (1 - alpha) * emaPrev;
    emaPrev = ema;

    const rSum = Object.fromEntries(
      ROLES.map((r) => [r, items.reduce((acc, x) => acc + x.delayHoursByRole[r], 0)])
    ) as Record<StakeholderAnalyticsRole, number>;
    const rTot = Object.values(rSum).reduce((a, b) => a + b, 0);

    return {
      bucketKey: k,
      label,
      completedCount: items.length,
      avgDurationHours: Number(avg.toFixed(1)),
      p50Hours: Number(percentile(bd, 50).toFixed(1)),
      p90Hours: Number(percentile(bd, 90).toFixed(1)),
      emaDurationHours: Number(ema.toFixed(1)),
      onTimeRatePct: Number(((items.filter((x) => x.onTime).length / items.length) * 100).toFixed(1)),
      iqrOutlierCount: items.filter((x) => x.isIqrOutlier).length,
      exporterDelayPct: rTot > 0 ? Number(((rSum.Exporter / rTot) * 100).toFixed(1)) : 25,
      forwarderDelayPct: rTot > 0 ? Number(((rSum['Freight Forwarder'] / rTot) * 100).toFixed(1)) : 25,
      customsDelayPct: rTot > 0 ? Number(((rSum['Customs Broker'] / rTot) * 100).toFixed(1)) : 25,
      transporterDelayPct: rTot > 0 ? Number(((rSum.Transporter / rTot) * 100).toFixed(1)) : 25,
    };
  });

  const cohort = ledger.length > 0 ? ledger : flagged;
  const totalCount = cohort.length;
  const totalDocs = cohort.reduce((a, s) => a + s.documentCount, 0);
  const totalRework = cohort.reduce((a, s) => a + s.docRevisions, 0);
  const overdueStages = cohort.reduce(
    (a, s) => a + s.stageTimestamps.filter((st) => st.overdueHours > 0).length,
    0
  );

  const overallRoleDelay = Object.fromEntries(
    ROLES.map((r) => [r, cohort.reduce((acc, s) => acc + s.delayHoursByRole[r], 0)])
  ) as Record<StakeholderAnalyticsRole, number>;
  const delaySum = Object.values(overallRoleDelay).reduce((a, b) => a + b, 0);

  const selected = req.shipmentId
    ? all.find((s) => s.shipmentId === req.shipmentId)
    : undefined;

  const workflowAnalysis: WorkflowAnalysisResult = selected
    ? {
        ...evaluateWorkflowDagLocal(
          Object.fromEntries(
            selected.stageTimestamps.map((st) => [
              st.stageId,
              {
                status: 'COMPLETED',
                durationHours: st.actualHours,
                overdueHours: st.overdueHours,
                completedAt: st.completedAt,
              },
            ])
          ),
          Object.fromEntries(selected.documents.map((d) => [d.name, 'APPROVED' as DocApprovalState])),
          48,
          selected.shipmentId
        ),
        historicalResolvedBlockers: selected.resolvedBlockers,
      }
    : evaluateWorkflowDagLocal();

  return {
    granularity,
    dateRange: { start: startDt.toISOString(), end: endDt.toISOString() },
    bucketFilter: req.bucketFilter ?? null,
    kpis: {
      completedShipments: totalCount,
      p50Hours: Number(p50.toFixed(1)),
      p90Hours: Number(p90.toFixed(1)),
      iqrThresholdHours: Number(upperFence.toFixed(1)),
      iqrOutliersCount: cohort.filter((s) => s.isIqrOutlier).length,
      onTimeRatePct:
        totalCount > 0
          ? Number(((cohort.filter((s) => s.onTime).length / totalCount) * 100).toFixed(1))
          : 0,
      overdueTaskRatePct:
        totalCount > 0 ? Number(((overdueStages / (totalCount * 6)) * 100).toFixed(1)) : 0,
      avgDocRevisions: totalCount > 0 ? Number((totalRework / totalCount).toFixed(2)) : 0,
      docReworkRate: totalDocs > 0 ? Number((totalRework / totalDocs).toFixed(3)) : 0,
      bottleneckAttributionIndex: {
        Exporter: delaySum > 0 ? Number(((overallRoleDelay.Exporter / delaySum) * 100).toFixed(1)) : 25,
        'Freight Forwarder':
          delaySum > 0
            ? Number(((overallRoleDelay['Freight Forwarder'] / delaySum) * 100).toFixed(1))
            : 25,
        'Customs Broker':
          delaySum > 0
            ? Number(((overallRoleDelay['Customs Broker'] / delaySum) * 100).toFixed(1))
            : 25,
        Transporter:
          delaySum > 0 ? Number(((overallRoleDelay.Transporter / delaySum) * 100).toFixed(1)) : 25,
      },
    },
    timeSeries,
    documentFunnel: [
      { status: 'Approved (v1 Clean)', count: Math.max(totalDocs - totalRework, 0) },
      { status: 'Revised (v2/v3 -> Approved)', count: totalRework },
      { status: 'In Review / Uploaded', count: Math.max(1, Math.floor(totalCount * 0.08)) },
      {
        status: 'Missing / Rejected Alerts',
        count: cohort.reduce((a, s) => a + s.resolvedBlockers.length, 0),
      },
    ],
    workflowAnalysis,
    shipments: ledger.slice(0, 150),
    sourceMode: 'local',
  };
}

export async function fetchAnalyticsHistory(
  req: HistoryAnalyticsRequest
): Promise<HistoryAnalyticsResponse> {
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 3000);
    const res = await fetch('/api/analytics/history', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal: controller.signal,
    });
    window.clearTimeout(timer);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = (await res.json()) as HistoryAnalyticsResponse;
    return { ...data, sourceMode: 'backend' };
  } catch {
    return computeHistoryAnalyticsLocal(req);
  }
}

export async function evaluateWorkflowDagApi(
  shipmentId: string,
  hoursToCutoff: number,
  stagesState: Record<
    string,
    { status?: ComputedStageState; durationHours?: number; overdueHours?: number }
  >,
  documentStatuses: Record<string, DocApprovalState>
): Promise<WorkflowAnalysisResult> {
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 2500);
    const res = await fetch('/api/analytics/workflow/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        shipmentId,
        hoursToCutoff,
        stagesState,
        documentStatuses,
      }),
      signal: controller.signal,
    });
    window.clearTimeout(timer);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return (await res.json()) as WorkflowAnalysisResult;
  } catch {
    return evaluateWorkflowDagLocal(stagesState, documentStatuses, hoursToCutoff, shipmentId);
  }
}
