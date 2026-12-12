import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Box,
  Calendar,
  CheckCircle2,
  Clock,
  FileWarning,
  Filter,
  GitBranch,
  Layers,
  Moon,
  Play,
  RefreshCw,
  ShieldAlert,
  Sun,
  TrendingUp,
  X,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Shipment3DGraph } from '../../components/analytics/Shipment3DGraph';
import {
  AnalyticsMode,
  ComputedStageState,
  DEFAULT_LIVE_DOCUMENT_STATUSES,
  DEFAULT_LIVE_STAGES_STATE,
  DocApprovalState,
  evaluateWorkflowDagApi,
  fetchAnalyticsHistory,
  HistoricalShipmentRecord,
  HistoryAnalyticsRequest,
  HistoryAnalyticsResponse,
  WorkflowAnalysisResult,
} from '../../services/workflowAnalyticsClient';

import { useApp } from '../../context/AppContext';

type PresetId = 'day' | 'week' | 'month' | 'year' | '1y' | '3y' | '5y' | '10y';
type ViewLayout = 'split' | '3d_focus' | 'charts_only';

const todayIso = new Date().toISOString().slice(0, 10);

const PRESETS: Array<{ id: PresetId; label: string; req: HistoryAnalyticsRequest }> = [
  { id: 'day', label: 'Today (Day)', req: { mode: 'day', specificDate: todayIso, yearSpan: 1 } },
  { id: 'week', label: 'This Week', req: { mode: 'week', yearSpan: 1 } },
  { id: 'month', label: 'This Month', req: { mode: 'month', yearSpan: 1 } },
  { id: 'year', label: 'This Year', req: { mode: 'year', yearSpan: 1 } },
  { id: '1y', label: '1Y', req: { mode: 'multi_year', yearSpan: 1 } },
  { id: '3y', label: '3Y', req: { mode: 'multi_year', yearSpan: 3 } },
  { id: '5y', label: '5Y', req: { mode: 'multi_year', yearSpan: 5 } },
  { id: '10y', label: '10Y', req: { mode: 'multi_year', yearSpan: 10 } },
];

const ROLE_COLORS: Record<string, string> = {
  Exporter: '#38bdf8',
  'Freight Forwarder': '#f97316',
  'Customs Broker': '#f43f5e',
  Transporter: '#a3e635',
};

const DOC_BADGE_CLASS: Record<DocApprovalState, string> = {
  APPROVED: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  UPLOADED: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  MISSING: 'bg-slate-500/15 text-slate-300 border-slate-500/30',
  REJECTED: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
};

export const AnalyticsDashboardPage: React.FC = () => {
  const { shipments } = useApp();
  const [darkMode, setDarkMode] = useState<boolean>(true);
  const [viewLayout, setViewLayout] = useState<ViewLayout>('split');

  // Time Filter State
  const [activePreset, setActivePreset] = useState<PresetId | null>('1y');
  const [requestState, setRequestState] = useState<HistoryAnalyticsRequest>({
    mode: 'multi_year',
    yearSpan: 1,
  });
  const [specificDate, setSpecificDate] = useState<string>(todayIso);
  const [customStart, setCustomStart] = useState<string>(todayIso);
  const [customEnd, setCustomEnd] = useState<string>(todayIso);
  const [yearSpanSelect, setYearSpanSelect] = useState<number>(1);
  const [bucketFilter, setBucketFilter] = useState<string | null>(null);

  // Analytics Data
  const [data, setData] = useState<HistoryAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  // Interactive Workflow Sandbox / Replay State
  const [liveWorkflow, setLiveWorkflow] = useState<WorkflowAnalysisResult | null>(null);
  const [docStatuses, setDocStatuses] = useState<Record<string, DocApprovalState>>(
    DEFAULT_LIVE_DOCUMENT_STATUSES
  );
  const [stagesState, setStagesState] = useState<
    Record<string, { status: ComputedStageState; durationHours?: number; overdueHours?: number }>
  >(DEFAULT_LIVE_STAGES_STATE);
  const [hoursToCutoff, setHoursToCutoff] = useState<number>(30);
  const [selectedStageId, setSelectedStageId] = useState<string | null>(null);
  const [replayNonce, setReplayNonce] = useState<number>(0);

  // Side Drawer Selected Completed Shipment
  const [drawerShipment, setDrawerShipment] = useState<HistoricalShipmentRecord | null>(null);

  const loadAnalytics = useCallback(
    async (req: HistoryAnalyticsRequest, selectedShpId?: string | null) => {
      setLoading(true);
      const res = await fetchAnalyticsHistory({
        ...req,
        bucketFilter,
        shipmentId: selectedShpId ?? null,
      });
      setData(res);
      if (selectedShpId) {
        setLiveWorkflow(res.workflowAnalysis);
      }
      setLoading(false);
    },
    [bucketFilter]
  );

  useEffect(() => {
    loadAnalytics(requestState, drawerShipment?.shipmentId ?? null);
  }, [requestState, bucketFilter, loadAnalytics, drawerShipment?.shipmentId]);

  // Evaluate interactive DAG whenever live doc/stage controls change (unless viewing a historical replay)
  const activeShipmentRef = shipments[0]?.reference ?? '';
  useEffect(() => {
    if (drawerShipment) return;
    let cancelled = false;
    evaluateWorkflowDagApi(activeShipmentRef, hoursToCutoff, stagesState, docStatuses).then(
      (res) => {
        if (!cancelled) setLiveWorkflow(res);
      }
    );
    return () => {
      cancelled = true;
    };
  }, [activeShipmentRef, docStatuses, stagesState, hoursToCutoff, drawerShipment]);

  const handlePresetClick = (preset: (typeof PRESETS)[number]) => {
    setActivePreset(preset.id);
    setBucketFilter(null);
    setDrawerShipment(null);
    if (preset.req.yearSpan) setYearSpanSelect(preset.req.yearSpan);
    setRequestState(preset.req);
  };

  const handleSpecificDateApply = (dateStr: string) => {
    setSpecificDate(dateStr);
    setActivePreset(null);
    setBucketFilter(null);
    setDrawerShipment(null);
    setRequestState({ mode: 'day', specificDate: dateStr, yearSpan: 1 });
  };

  const handleCustomRangeApply = () => {
    setActivePreset(null);
    setBucketFilter(null);
    setDrawerShipment(null);
    setRequestState({
      mode: 'custom',
      startDate: customStart,
      endDate: customEnd,
      yearSpan: 1,
    });
  };

  const handleYearSpanChange = (span: number) => {
    setYearSpanSelect(span);
    const matching = PRESETS.find(
      (p) => p.req.mode === 'multi_year' && p.req.yearSpan === span
    );
    setActivePreset(matching ? matching.id : null);
    setBucketFilter(null);
    setDrawerShipment(null);
    setRequestState({ mode: 'multi_year' as AnalyticsMode, yearSpan: span });
  };

  const handleBarDrilldown = (bucketKey: string) => {
    setBucketFilter((prev) => (prev === bucketKey ? null : bucketKey));
  };

  const handleInspectShipment = (record: HistoricalShipmentRecord) => {
    setDrawerShipment(record);
    setReplayNonce((n) => n + 1);
  };

  const handleResetLiveSandbox = () => {
    setDrawerShipment(null);
    setStagesState(DEFAULT_LIVE_STAGES_STATE);
    setDocStatuses(DEFAULT_LIVE_DOCUMENT_STATUSES);
    setHoursToCutoff(30);
    setSelectedStageId(null);
  };

  const activeWorkflow = liveWorkflow ?? data?.workflowAnalysis ?? null;

  // Throughput scale factor for 3D spheres
  const throughputScale = useMemo(() => {
    const cnt = data?.kpis.completedShipments ?? 40;
    return Math.min(1.28, Math.max(0.85, 0.85 + Math.log10(Math.max(cnt, 2)) * 0.16));
  }, [data?.kpis.completedShipments]);

  // Dynamic theme tokens (Dark Operational Console vs LogiConnect Warm Ivory)
  const theme = darkMode
    ? {
        page: 'bg-[#0B101B] text-slate-100',
        card: 'bg-[#121927] border-slate-800/90',
        subCard: 'bg-[#0D1320] border-slate-800',
        muted: 'text-slate-400',
        heading: 'text-white',
        input: 'bg-[#0B101B] border-slate-700 text-slate-100',
        pillIdle: 'bg-[#161F31] text-slate-300 border-slate-700 hover:border-slate-500',
        pillActive: 'bg-[#D94E28] text-white border-[#D94E28]',
        gridStroke: '#1e293b',
        axisStroke: '#64748b',
        tableRowHover: 'hover:bg-slate-800/45',
      }
    : {
        page: 'bg-[#F7F6F2] text-[#1A1A1A]',
        card: 'bg-white border-[#DDD8D0]',
        subCard: 'bg-[#FAF8F5] border-[#DDD8D0]',
        muted: 'text-[#77736D]',
        heading: 'text-[#1A1A1A]',
        input: 'bg-white border-[#DDD8D0] text-[#1A1A1A]',
        pillIdle: 'bg-white text-[#57534E] border-[#DDD8D0] hover:border-[#1A1A1A]',
        pillActive: 'bg-[#D94E28] text-white border-[#D94E28]',
        gridStroke: '#E5E1D9',
        axisStroke: '#77736D',
        tableRowHover: 'hover:bg-[#FAF8F5]',
      };

  const maxProjectFinish = useMemo(() => {
    if (!activeWorkflow) return 100;
    return Math.max(
      ...activeWorkflow.nodes.map((n) => n.latestFinish),
      activeWorkflow.projectDurationHours,
      1
    );
  }, [activeWorkflow]);

  return (
    <div className={`-m-4 md:-m-8 min-h-[calc(100vh-4rem)] p-4 md:p-8 transition-colors ${theme.page}`}>
      <div className="mx-auto max-w-[1440px] space-y-6">
        {/* Header & Theme / Layout Controls */}
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-widest text-[#D94E28]">
              <GitBranch className="h-3.5 w-3.5" />
              <span>DAG Workflow Engine · 10-Year Historical Drill-Down</span>
              {data && (
                <span
                  className={`ml-2 rounded px-1.5 py-0.5 text-[10px] font-medium border ${
                    data.sourceMode === 'backend'
                      ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-400'
                      : 'border-amber-500/40 bg-amber-500/10 text-amber-400'
                  }`}
                >
                  {data.sourceMode === 'backend' ? 'FastAPI Engine Live' : 'Local Math Fallback'}
                </span>
              )}
            </div>
            <h1 className={`mt-1 text-2xl font-semibold tracking-tight ${theme.heading}`}>
              LogiConnect Workflow & Historical Analytics
            </h1>
            <p className={`text-xs ${theme.muted}`}>
              India → Germany Sea Export Corridor · Kahn&apos;s Topological Unlock, CPM Critical Path, Reverse-BFS Blockers, P50/P90, IQR &amp; EMA.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* 3D / 2D Layout Toggle */}
            <div className={`inline-flex rounded border p-0.5 ${theme.subCard}`}>
              {[
                { id: 'split', label: 'Split 3D + Charts' },
                { id: '3d_focus', label: 'Full 3D Stage' },
                { id: 'charts_only', label: '2D Charts Only' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setViewLayout(opt.id as ViewLayout)}
                  className={`rounded-sm px-2.5 py-1 text-xs font-medium transition-colors ${
                    viewLayout === opt.id
                      ? 'bg-[#D94E28] text-white'
                      : `${theme.muted} hover:text-current`
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {/* Dark / Light Console Toggle */}
            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              className={`inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-xs font-medium transition-colors ${theme.pillIdle}`}
              title="Toggle Dark Operational Console / Light LogiConnect Theme"
            >
              {darkMode ? <Sun className="h-3.5 w-3.5 text-amber-400" /> : <Moon className="h-3.5 w-3.5" />}
              <span>{darkMode ? 'Light Shell' : 'Dark Console'}</span>
            </button>
          </div>
        </div>

        {/* 1. Interactive Time-Filter Bar */}
        <div className={`rounded border p-4 space-y-3 ${theme.card}`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => handlePresetClick(preset)}
                  className={`rounded-sm border px-2.5 py-1 text-xs font-medium transition-colors ${
                    activePreset === preset.id ? theme.pillActive : theme.pillIdle
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className={`inline-flex items-center gap-1 rounded border px-2 py-1 ${theme.subCard}`}>
                <Filter className="h-3 w-3 text-[#D94E28]" />
                Granularity:{' '}
                <strong className="uppercase">{data?.granularity ?? 'month'}</strong>
              </span>
              {bucketFilter && (
                <button
                  type="button"
                  onClick={() => setBucketFilter(null)}
                  className="inline-flex items-center gap-1 rounded border border-[#D94E28]/50 bg-[#D94E28]/15 px-2 py-1 text-xs font-medium text-[#D94E28]"
                >
                  <span>Slice: {bucketFilter}</span>
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1 border-t border-slate-800/30">
            {/* Specific Date Picker */}
            <div className="flex items-center gap-1.5 text-xs">
              <Calendar className={`h-3.5 w-3.5 ${theme.muted}`} />
              <span className={theme.muted}>Specific Date:</span>
              <input
                type="date"
                value={specificDate}
                max="2026-12-11"
                min="2017-01-01"
                onChange={(e) => handleSpecificDateApply(e.target.value)}
                className={`rounded-sm border px-2 py-1 text-xs ${theme.input}`}
              />
            </div>

            {/* Custom Range Picker */}
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className={theme.muted}>Range:</span>
              <input
                type="date"
                value={customStart}
                max={customEnd}
                min="2017-01-01"
                onChange={(e) => setCustomStart(e.target.value)}
                className={`rounded-sm border px-2 py-1 text-xs ${theme.input}`}
              />
              <span className={theme.muted}>→</span>
              <input
                type="date"
                value={customEnd}
                min={customStart}
                max="2026-12-11"
                onChange={(e) => setCustomEnd(e.target.value)}
                className={`rounded-sm border px-2 py-1 text-xs ${theme.input}`}
              />
              <button
                type="button"
                onClick={handleCustomRangeApply}
                className={`rounded-sm border px-2.5 py-1 text-xs font-medium ${theme.pillIdle}`}
              >
                Apply Range
              </button>
            </div>

            {/* 1–10 Years Selector Dropdown */}
            <div className="flex items-center gap-1.5 text-xs ml-auto">
              <span className={theme.muted}>Lookback Span:</span>
              <select
                value={yearSpanSelect}
                onChange={(e) => handleYearSpanChange(Number(e.target.value))}
                className={`rounded-sm border px-2.5 py-1 text-xs font-medium ${theme.input}`}
              >
                {Array.from({ length: 10 }, (_, idx) => idx + 1).map((yr) => (
                  <option key={yr} value={yr}>
                    {yr} {yr === 1 ? 'Year (2026)' : `Years (${2027 - yr}–2026)`}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* 2. Top KPI Summary Row */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className={`rounded border p-4 ${theme.card}`}>
            <div className="flex items-center justify-between text-xs">
              <span className={theme.muted}>Completed Shipments</span>
              <Layers className="h-4 w-4 text-sky-400" />
            </div>
            <div className={`mt-2 text-2xl font-semibold tabular-nums ${theme.heading}`}>
              {data?.kpis.completedShipments ?? '—'}
            </div>
            <div className="mt-1 text-[11px] text-amber-400">
              {data?.kpis.iqrOutliersCount ?? 0} IQR outliers (&gt;{data?.kpis.iqrThresholdHours ?? 0}h)
            </div>
          </div>

          <div className={`rounded border p-4 ${theme.card}`}>
            <div className="flex items-center justify-between text-xs">
              <span className={theme.muted}>Median P50 vs P90</span>
              <Clock className="h-4 w-4 text-emerald-400" />
            </div>
            <div className={`mt-2 text-2xl font-semibold tabular-nums ${theme.heading}`}>
              {data ? `${data.kpis.p50Hours}h` : '—'}
            </div>
            <div className={`mt-1 text-[11px] ${theme.muted}`}>
              P90 tail: <strong className={theme.heading}>{data?.kpis.p90Hours ?? 0}h</strong>
            </div>
          </div>

          <div className={`rounded border p-4 ${theme.card}`}>
            <div className="flex items-center justify-between text-xs">
              <span className={theme.muted}>On-Time Departure</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            </div>
            <div className={`mt-2 text-2xl font-semibold tabular-nums ${theme.heading}`}>
              {data ? `${data.kpis.onTimeRatePct}%` : '—'}
            </div>
            <div className="mt-1 text-[11px] text-emerald-400">Target SLA 92h–100h</div>
          </div>

          <div className={`rounded border p-4 ${theme.card}`}>
            <div className="flex items-center justify-between text-xs">
              <span className={theme.muted}>Overdue Stage Rate</span>
              <AlertTriangle className="h-4 w-4 text-amber-400" />
            </div>
            <div className={`mt-2 text-2xl font-semibold tabular-nums ${theme.heading}`}>
              {data ? `${data.kpis.overdueTaskRatePct}%` : '—'}
            </div>
            <div className={`mt-1 text-[11px] ${theme.muted}`}>Across 6 DAG stages</div>
          </div>

          <div className={`rounded border p-4 ${theme.card}`}>
            <div className="flex items-center justify-between text-xs">
              <span className={theme.muted}>Avg Doc Revisions</span>
              <FileWarning className="h-4 w-4 text-rose-400" />
            </div>
            <div className={`mt-2 text-2xl font-semibold tabular-nums ${theme.heading}`}>
              {data ? data.kpis.avgDocRevisions : '—'}
            </div>
            <div className={`mt-1 text-[11px] ${theme.muted}`}>
              Rework rate: <strong>{data ? (data.kpis.docReworkRate * 100).toFixed(1) : '0'}%</strong>
            </div>
          </div>

          <div className={`rounded border p-4 ${theme.card}`}>
            <div className="flex items-center justify-between text-xs">
              <span className={theme.muted}>Cut-Off Risk Score R</span>
              <ShieldAlert
                className={`h-4 w-4 ${
                  activeWorkflow?.riskLevel === 'CRITICAL'
                    ? 'text-rose-500'
                    : activeWorkflow?.riskLevel === 'HIGH'
                      ? 'text-amber-400'
                      : 'text-emerald-400'
                }`}
              />
            </div>
            <div className={`mt-2 text-2xl font-semibold tabular-nums ${theme.heading}`}>
              {activeWorkflow ? activeWorkflow.cutoffRiskScore : '—'}
            </div>
            <div
              className={`mt-1 text-[11px] font-medium ${
                activeWorkflow?.riskLevel === 'CRITICAL'
                  ? 'text-rose-400'
                  : activeWorkflow?.riskLevel === 'HIGH'
                    ? 'text-amber-400'
                    : 'text-emerald-400'
              }`}
            >
              {activeWorkflow?.riskLevel ?? 'NORMAL'} · {activeWorkflow?.remainingWorkHours ?? 0}h rem
            </div>
          </div>
        </div>

        {/* 3. Three.js 3D Workflow Constellation + Live DAG Simulator */}
        {viewLayout !== 'charts_only' && activeWorkflow && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div
              className={`rounded border p-4 space-y-3 ${theme.card} ${
                viewLayout === '3d_focus' ? 'lg:col-span-12' : 'lg:col-span-7'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className={`flex items-center gap-2 text-sm font-semibold ${theme.heading}`}>
                    <Box className="h-4 w-4 text-[#D94E28]" />
                    <span>
                      3D Dependency Constellation — {activeWorkflow.shipmentId}
                      {drawerShipment ? ' (Historical Replay)' : ' (Live Kahn + CPM Graph)'}
                    </span>
                  </h2>
                  <p className={`text-[11px] ${theme.muted}`}>
                    Topological order: {activeWorkflow.topologicalOrder.join(' → ')} · Critical Path:{' '}
                    {activeWorkflow.criticalPathStages.join(' → ')}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  {drawerShipment && (
                    <button
                      type="button"
                      onClick={handleResetLiveSandbox}
                      className={`inline-flex items-center gap-1 rounded-sm border px-2.5 py-1 text-xs ${theme.pillIdle}`}
                    >
                      <RefreshCw className="h-3 w-3" /> Back to Live DAG
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setReplayNonce((n) => n + 1)}
                    className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#BC3E22] transition-colors"
                  >
                    <Play className="h-3 w-3" /> Replay Handoffs
                  </button>
                </div>
              </div>

              <Shipment3DGraph
                nodes={activeWorkflow.nodes}
                selectedStageId={selectedStageId}
                onSelectStage={(sid) => setSelectedStageId((prev) => (prev === sid ? null : sid))}
                throughputScale={throughputScale}
                replayNonce={replayNonce}
                darkMode={darkMode}
              />
            </div>

            {/* Interactive Kahn / CPM / Reverse-BFS Sandbox & Root-Cause Attribution */}
            <div
              className={`rounded border p-4 flex flex-col justify-between gap-4 ${theme.card} ${
                viewLayout === '3d_focus' ? 'lg:col-span-12' : 'lg:col-span-5'
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className={`text-sm font-semibold ${theme.heading}`}>
                    {drawerShipment
                      ? 'Resolved Root-Cause Blockers (Replay)'
                      : 'Interactive Kahn & Reverse-BFS Gate Simulator'}
                  </h3>
                  {!drawerShipment && (
                    <div className="flex items-center gap-2 text-xs">
                      <span className={theme.muted}>Cut-Off T:</span>
                      <input
                        type="range"
                        min={6}
                        max={72}
                        value={hoursToCutoff}
                        onChange={(e) => setHoursToCutoff(Number(e.target.value))}
                        className="w-20 accent-[#D94E28]"
                      />
                      <span className="font-mono font-semibold">{hoursToCutoff}h</span>
                    </div>
                  )}
                </div>

                {!drawerShipment && (
                  <div className="grid grid-cols-2 gap-1.5">
                    {Object.entries(docStatuses).map(([docName, st]) => {
                      const nextOrder: DocApprovalState[] = [
                        'APPROVED',
                        'UPLOADED',
                        'MISSING',
                        'REJECTED',
                      ];
                      const handleCycle = () => {
                        const next = nextOrder[(nextOrder.indexOf(st) + 1) % nextOrder.length];
                        setDocStatuses((prev) => ({ ...prev, [docName]: next }));
                      };
                      return (
                        <button
                          key={docName}
                          type="button"
                          onClick={handleCycle}
                          title="Click to cycle document status (recomputes Kahn unlock + Reverse-BFS blockers)"
                          className={`flex items-center justify-between rounded border px-2 py-1.5 text-left text-[11px] transition-colors ${theme.subCard}`}
                        >
                          <span className="truncate pr-1 font-medium">{docName}</span>
                          <span
                            className={`shrink-0 rounded border px-1.5 py-0.5 text-[9px] font-semibold ${DOC_BADGE_CLASS[st]}`}
                          >
                            {st}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}

                {/* Reverse-BFS Blocker Cards */}
                <div className="space-y-2 max-h-[205px] overflow-y-auto pr-1">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-rose-400">
                    Reverse-BFS Root-Cause Blockers (
                    {drawerShipment
                      ? (activeWorkflow.historicalResolvedBlockers?.length ?? 0)
                      : activeWorkflow.blockers.length}
                    )
                  </div>

                  {(drawerShipment
                    ? activeWorkflow.historicalResolvedBlockers ?? []
                    : activeWorkflow.blockers
                  ).length === 0 ? (
                    <div className={`rounded border p-3 text-xs text-emerald-400 ${theme.subCard}`}>
                      No active blockers. All upstream topological dependencies &amp; documents satisfied.
                    </div>
                  ) : (
                    (drawerShipment
                      ? activeWorkflow.historicalResolvedBlockers ?? []
                      : activeWorkflow.blockers
                    ).map((blk, i) => (
                      <div
                        key={`${blk.blockedTask}-${i}`}
                        className="rounded border border-rose-500/35 bg-rose-500/10 p-2.5 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-rose-300">{blk.blockedTask}</span>
                          <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-medium text-rose-200">
                            {blk.responsibleRole}
                          </span>
                        </div>
                        <p className="text-[11px] text-rose-200/90">{blk.blockerReason}</p>
                        <p className="text-[10px] text-slate-300">
                          <strong>Unlock:</strong> {blk.unlockCondition}
                        </p>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className={`rounded border px-3 py-2 text-[11px] ${theme.subCard}`}>
                <span className={theme.muted}>Formula: </span>
                <span className="font-mono">
                  R = 0.6·({activeWorkflow.remainingWorkHours}h / {activeWorkflow.hoursToCutoff}h) +
                  0.4·({activeWorkflow.missingOrRejectedDocsCount}) ={' '}
                  <strong>{activeWorkflow.cutoffRiskScore}</strong>
                </span>
              </div>
            </div>
          </div>
        )}

        {/* 4. Recharts 2D Data Visualizations */}
        {viewLayout !== '3d_focus' && data && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Chart 1: Shipment Throughput & EMA Trend */}
            <div className={`rounded border p-4 ${theme.card}`}>
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h3 className={`flex items-center gap-1.5 text-sm font-semibold ${theme.heading}`}>
                    <TrendingUp className="h-4 w-4 text-sky-400" />
                    <span>Shipment Throughput &amp; EMA Turnaround Trend</span>
                  </h3>
                  <p className={`text-[11px] ${theme.muted}`}>
                    Click any bar to drill down into that {data.granularity} slice in the table below.
                  </p>
                </div>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.timeSeries}>
                    <CartesianGrid strokeDasharray="3 3" stroke={theme.gridStroke} />
                    <XAxis dataKey="label" stroke={theme.axisStroke} tick={{ fontSize: 11 }} />
                    <YAxis yAxisId="left" stroke={theme.axisStroke} tick={{ fontSize: 11 }} />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      stroke="#f97316"
                      tick={{ fontSize: 11 }}
                      unit="h"
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: darkMode ? '#0f172a' : '#ffffff',
                        borderColor: darkMode ? '#334155' : '#ddd8d0',
                        fontSize: '12px',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Bar
                      yAxisId="left"
                      dataKey="completedCount"
                      name="Completed Shipments"
                      radius={[3, 3, 0, 0]}
                      cursor="pointer"
                      onClick={(barData) => {
                        const key = (barData as unknown as { bucketKey?: string })?.bucketKey;
                        if (key) handleBarDrilldown(key);
                      }}
                    >
                      {data.timeSeries.map((entry) => (
                        <Cell
                          key={entry.bucketKey}
                          fill={
                            bucketFilter === entry.bucketKey
                              ? '#D94E28'
                              : entry.iqrOutlierCount > 0
                                ? '#f59e0b'
                                : '#38bdf8'
                          }
                        />
                      ))}
                    </Bar>
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="emaDurationHours"
                      name="EMA Duration (h)"
                      stroke="#f97316"
                      strokeWidth={2.4}
                      dot={{ r: 3 }}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Chart 2: Stakeholder Bottleneck Attribution Index (BAI) */}
            <div className={`rounded border p-4 ${theme.card}`}>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className={`flex items-center gap-1.5 text-sm font-semibold ${theme.heading}`}>
                    <Activity className="h-4 w-4 text-rose-400" />
                    <span>Stakeholder Bottleneck Attribution Index (BAI %)</span>
                  </h3>
                  <p className={`text-[11px] ${theme.muted}`}>
                    Share of total overdue delay hours attributed per role across time.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 text-[10px]">
                  {Object.entries(data.kpis.bottleneckAttributionIndex).map(([role, pct]) => (
                    <span
                      key={role}
                      className={`rounded border px-1.5 py-0.5 ${theme.subCard}`}
                    >
                      <span
                        className="mr-1 inline-block h-2 w-2 rounded-full"
                        style={{ backgroundColor: ROLE_COLORS[role] }}
                      />
                      {role}: <strong>{pct}%</strong>
                    </span>
                  ))}
                </div>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.timeSeries}>
                    <CartesianGrid strokeDasharray="3 3" stroke={theme.gridStroke} />
                    <XAxis dataKey="label" stroke={theme.axisStroke} tick={{ fontSize: 11 }} />
                    <YAxis stroke={theme.axisStroke} tick={{ fontSize: 11 }} domain={[0, 100]} unit="%" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: darkMode ? '#0f172a' : '#ffffff',
                        borderColor: darkMode ? '#334155' : '#ddd8d0',
                        fontSize: '12px',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Bar dataKey="exporterDelayPct" stackId="bai" name="Exporter" fill="#38bdf8" />
                    <Bar
                      dataKey="forwarderDelayPct"
                      stackId="bai"
                      name="Freight Forwarder"
                      fill="#f97316"
                    />
                    <Bar
                      dataKey="customsDelayPct"
                      stackId="bai"
                      name="Customs Broker"
                      fill="#f43f5e"
                    />
                    <Bar
                      dataKey="transporterDelayPct"
                      stackId="bai"
                      name="Transporter"
                      fill="#a3e635"
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Chart 3: 6-Stage DAG Swimlane & CPM Gantt Slack View */}
            {activeWorkflow && (
              <div className={`rounded border p-4 ${theme.card}`}>
                <div className="mb-3 flex items-center justify-between">
                  <div>
                    <h3 className={`text-sm font-semibold ${theme.heading}`}>
                      6-Stage DAG Swimlane &amp; CPM Gantt Slack View
                    </h3>
                    <p className={`text-[11px] ${theme.muted}`}>
                      Total duration {activeWorkflow.projectDurationHours}h · Critical Path tasks have Slack S = 0h.
                    </p>
                  </div>
                </div>

                <div className="space-y-2.5">
                  {activeWorkflow.nodes.map((node) => {
                    const leftPct = (node.earliestStart / maxProjectFinish) * 100;
                    const durPct = Math.max((node.durationHours / maxProjectFinish) * 100, 4);
                    const slackPct = (node.slackHours / maxProjectFinish) * 100;
                    const barColor =
                      node.computedState === 'BLOCKED'
                        ? 'bg-rose-500'
                        : node.computedState === 'COMPLETED' || node.computedState === 'READY'
                          ? 'bg-emerald-500'
                          : node.computedState === 'ACTIVE'
                            ? 'bg-amber-500'
                            : 'bg-slate-500';

                    return (
                      <div
                        key={node.stageId}
                        onClick={() =>
                          setSelectedStageId((prev) =>
                            prev === node.stageId ? null : node.stageId
                          )
                        }
                        className={`cursor-pointer rounded border p-2 transition-colors ${
                          selectedStageId === node.stageId
                            ? 'border-[#D94E28] bg-[#D94E28]/10'
                            : theme.subCard
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-[10px] font-semibold opacity-70">
                              {node.stageId}
                            </span>
                            <span className="font-medium">{node.title}</span>
                            <span className={`text-[10px] ${theme.muted}`}>({node.role})</span>
                          </div>
                          <div className="flex items-center gap-2 text-[10px] font-mono">
                            <span>deg⁻={node.unmetDependencies}</span>
                            <span>
                              ES:{node.earliestStart}h → EF:{node.earliestFinish}h
                            </span>
                            <span
                              className={`rounded px-1.5 py-0.5 font-semibold ${
                                node.isCriticalPath
                                  ? 'bg-rose-500/20 text-rose-400'
                                  : 'bg-sky-500/15 text-sky-400'
                              }`}
                            >
                              {node.isCriticalPath
                                ? 'CRITICAL PATH (S=0)'
                                : `Slack +${node.slackHours}h`}
                            </span>
                          </div>
                        </div>

                        {/* Horizontal Gantt Track */}
                        <div className="relative mt-2 h-3 w-full overflow-hidden rounded bg-slate-800/40">
                          <div
                            className={`absolute top-0 bottom-0 rounded-sm ${barColor}`}
                            style={{ left: `${leftPct}%`, width: `${durPct}%` }}
                          />
                          {node.slackHours > 0 && (
                            <div
                              className="absolute top-0.5 bottom-0.5 border border-dashed border-sky-400/70 bg-sky-400/20"
                              style={{
                                left: `${leftPct + durPct}%`,
                                width: `${slackPct}%`,
                              }}
                              title={`Float / Slack: ${node.slackHours}h`}
                            />
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Chart 4: Document Checklist & Revision Funnel */}
            <div className={`rounded border p-4 ${theme.card}`}>
              <div className="mb-3">
                <h3 className={`text-sm font-semibold ${theme.heading}`}>
                  Document Checklist &amp; Revision Funnel (v1 → v2/v3)
                </h3>
                <p className={`text-[11px] ${theme.muted}`}>
                  Rework rate {(data.kpis.docReworkRate * 100).toFixed(1)}% across {data.kpis.completedShipments} completed shipments.
                </p>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.documentFunnel} layout="vertical" margin={{ left: 28 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={theme.gridStroke} />
                    <XAxis type="number" stroke={theme.axisStroke} tick={{ fontSize: 11 }} />
                    <YAxis
                      dataKey="status"
                      type="category"
                      width={155}
                      stroke={theme.axisStroke}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: darkMode ? '#0f172a' : '#ffffff',
                        borderColor: darkMode ? '#334155' : '#ddd8d0',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="count" name="Documents" radius={[0, 4, 4, 0]}>
                      {data.documentFunnel.map((entry, idx) => (
                        <Cell
                          key={entry.status}
                          fill={['#22c55e', '#f59e0b', '#38bdf8', '#ef4444'][idx % 4]}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        )}

        {/* 5. Completed Process Details Ledger */}
        <div className={`rounded border p-4 ${theme.card}`}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className={`text-sm font-semibold ${theme.heading}`}>
                Completed Process Details Ledger ({data?.shipments.length ?? 0} shown)
              </h3>
              <p className={`text-[11px] ${theme.muted}`}>
                Click any shipment row to open its 6-stage timeline, document version audit drawer &amp; trigger 3D handoff replay.
              </p>
            </div>
            {loading && <span className="text-xs text-[#D94E28]">Updating cohort...</span>}
          </div>

          {(data?.shipments ?? []).length === 0 ? (
            <div className={`rounded border border-dashed p-8 text-center text-xs ${theme.subCard} ${theme.muted}`}>
              No completed shipments recorded yet. Completed shipments and milestone durations will appear here once transactions are processed.
            </div>
          ) : (
            <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className={`border-b text-[11px] uppercase ${theme.muted} border-slate-700/40`}>
                <tr>
                  <th className="py-2.5 pr-3">Shipment ID</th>
                  <th className="py-2.5 pr-3">Route &amp; Cargo</th>
                  <th className="py-2.5 pr-3">Completion Date</th>
                  <th className="py-2.5 pr-3">Total Duration</th>
                  <th className="py-2.5 pr-3">Primary Bottleneck Role</th>
                  <th className="py-2.5 pr-3">Doc Revisions</th>
                  <th className="py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/30">
                {(data?.shipments ?? []).slice(0, 35).map((row) => (
                  <tr
                    key={row.shipmentId}
                    onClick={() => handleInspectShipment(row)}
                    className={`cursor-pointer transition-colors ${theme.tableRowHover} ${
                      drawerShipment?.shipmentId === row.shipmentId ? 'bg-[#D94E28]/10' : ''
                    }`}
                  >
                    <td className="py-2.5 pr-3 font-mono font-semibold text-[#D94E28]">
                      {row.shipmentId}
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="font-medium">{row.route}</div>
                      <div className={`text-[11px] ${theme.muted}`}>{row.cargo}</div>
                    </td>
                    <td className="py-2.5 pr-3 font-mono">
                      {row.completionDate.slice(0, 16).replace('T', ' ')}
                    </td>
                    <td className="py-2.5 pr-3 font-mono">
                      <span>{row.totalDurationHours}h</span>
                      {row.isIqrOutlier && (
                        <span className="ml-1.5 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-400">
                          IQR Outlier
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className="mr-1.5 inline-block h-2 w-2 rounded-full"
                        style={{ backgroundColor: ROLE_COLORS[row.primaryBottleneckRole] }}
                      />
                      {row.primaryBottleneckRole}
                    </td>
                    <td className="py-2.5 pr-3 font-mono">{row.docRevisions}</td>
                    <td className="py-2.5">
                      <span
                        className={`inline-flex rounded border px-2 py-0.5 text-[10px] font-medium ${
                          row.onTime
                            ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-400'
                            : 'border-amber-500/30 bg-amber-500/15 text-amber-400'
                        }`}
                      >
                        {row.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          )}
        </div>
      </div>

      {/* 6. Historical Shipment Audit Side Drawer */}
      {drawerShipment && (
        <div className="fixed inset-y-0 right-0 z-50 w-full max-w-md overflow-y-auto border-l border-slate-800 bg-[#0F172A] p-6 text-slate-100 shadow-2xl">
          <div className="flex items-start justify-between border-b border-slate-800 pb-4">
            <div>
              <div className="text-[11px] font-mono uppercase tracking-wider text-[#D94E28]">
                Historical Process Replay · {drawerShipment.shipmentId}
              </div>
              <h3 className="mt-1 text-lg font-semibold text-white">{drawerShipment.name}</h3>
              <p className="text-xs text-slate-400">
                {drawerShipment.route} · Completed {drawerShipment.completionDate.slice(0, 10)} ·{' '}
                {drawerShipment.totalDurationHours}h total
              </p>
            </div>
            <button
              type="button"
              onClick={handleResetLiveSandbox}
              className="rounded border border-slate-700 p-1.5 text-slate-300 hover:bg-slate-800"
              aria-label="Close drawer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="mt-5 space-y-5">
            {/* Step-by-Step Timestamps Across All 6 Stages */}
            <div>
              <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                6-Stage Execution Timestamps
              </h4>
              <div className="space-y-2">
                {drawerShipment.stageTimestamps.map((st) => (
                  <div
                    key={st.stageId}
                    className="rounded border border-slate-800 bg-slate-900/70 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">
                        {st.stepNumber}. {st.title}
                      </span>
                      <span className="font-mono text-emerald-400">{st.actualHours}h</span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                      <span>{st.role}</span>
                      <span>
                        {st.startedAt.slice(5, 16).replace('T', ' ')} →{' '}
                        {st.completedAt.slice(5, 16).replace('T', ' ')}
                      </span>
                    </div>
                    {st.overdueHours > 0 && (
                      <div className="mt-1 text-[10px] text-rose-400">
                        SLA Overdue: +{st.overdueHours}h
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Document Version Audit Trail */}
            <div>
              <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                Document Version Audit Trail
              </h4>
              <div className="space-y-2">
                {drawerShipment.documents.map((doc) => (
                  <div
                    key={doc.name}
                    className="rounded border border-slate-800 bg-slate-900/70 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-white">{doc.name}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          doc.versionCount > 1
                            ? 'bg-amber-500/20 text-amber-300'
                            : 'bg-emerald-500/20 text-emerald-300'
                        }`}
                      >
                        v{doc.versionCount} · {doc.status}
                      </span>
                    </div>
                    <div className="mt-1 space-y-0.5 text-[10px] text-slate-400">
                      {doc.auditTrail.map((line, i) => (
                        <div key={i}>• {line}</div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
