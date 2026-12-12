import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Info, RefreshCw, RotateCcw } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { ROLE_LABELS } from '../../utils/formatters';

export const AlertsCentrePage: React.FC = () => {
  const { alerts, toggleAlertResolved, shipments, syncShipmentWithAgents, coordinationPhase } = useApp();

  const [severityFilter, setSeverityFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [showResolved, setShowResolved] = useState(false);

  const filtered = useMemo(() => {
    return alerts.filter((a) => {
      if (!showResolved && a.resolved) return false;
      if (severityFilter !== 'all' && a.severity !== severityFilter) return false;
      if (sourceFilter !== 'all' && a.sourceMode !== sourceFilter) return false;
      return true;
    });
  }, [alerts, severityFilter, sourceFilter, showResolved]);

  const liveCount = alerts.filter((a) => !a.resolved && a.sourceMode === 'Live Workspace').length;
  const simCount = alerts.filter((a) => !a.resolved && a.sourceMode === 'Simulated Scenario').length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Exception Monitoring"
        title="Blocker & Alert Centre"
        description="Monitor missing documents, delayed tasks, validation discrepancies, pending stakeholder responses, and simulated operational scenarios."
        actions={
          shipments[0] ? (
            <button
              type="button"
              disabled={Boolean(coordinationPhase)}
              onClick={() => syncShipmentWithAgents(shipments[0].id)}
              className="inline-flex items-center gap-1.5 border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:border-[#1A1A1A] disabled:opacity-60 transition-colors"
            >
              <RefreshCw className={`h-3.5 w-3.5 text-[#D94E28] ${coordinationPhase ? 'animate-spin' : ''}`} />
              <span>{coordinationPhase ?? 'Analyze Blockers (5-Agent)'}</span>
            </button>
          ) : undefined
        }
      />

      {/* Explicit Distinction Banner: Live Operational vs Simulated Demo States */}
      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-[#F0EDE7] p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5 text-xs text-[#1A1A1A]">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#D94E28]" />
          <p>
            <strong>Operational vs. Simulated Transparency:</strong>{' '}
            <span className="text-[#57534E]">
              Items tagged <strong>Live Workspace</strong> reflect real document, task, and invitation state in this session ({liveCount} open). Items tagged <strong>Simulated Scenario</strong> demonstrate external vessel/tarmac contingencies ({simCount} open).
            </span>
          </p>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[#DDD8D0] bg-white p-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown
            label="Severity"
            value={severityFilter}
            onChange={setSeverityFilter}
            options={[
              { label: 'All Severities', value: 'all' },
              { label: 'Critical', value: 'Critical' },
              { label: 'High', value: 'High' },
              { label: 'Medium', value: 'Medium' },
              { label: 'Low', value: 'Low' },
            ]}
          />
          <FilterDropdown
            label="Source"
            value={sourceFilter}
            onChange={setSourceFilter}
            options={[
              { label: 'All Sources', value: 'all' },
              { label: 'Live Workspace', value: 'Live Workspace' },
              { label: 'Simulated Scenario', value: 'Simulated Scenario' },
            ]}
          />
        </div>

        <label className="inline-flex items-center gap-2 text-xs text-[#1A1A1A] cursor-pointer">
          <input
            type="checkbox"
            checked={showResolved}
            onChange={(e) => setShowResolved(e.target.checked)}
            className="accent-[#D94E28]"
          />
          Include resolved alerts
        </label>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No active blockers in this view"
          description="All matching exceptions have been resolved or filtered out."
        />
      ) : (
        <div className="divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white">
          {filtered.map((alert) => (
            <div
              key={alert.id}
              className={`flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between ${
                alert.resolved ? 'opacity-65 bg-[#FAF8F5]' : ''
              }`}
            >
              <div className="space-y-2 max-w-3xl">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={alert.severity} />
                  <StatusBadge status={alert.sourceMode} />
                  <span className="border border-[#DDD8D0] bg-[#FAF8F5] px-2 py-0.5 text-[11px] font-medium text-[#57534E]">
                    {alert.category}
                  </span>
                  <span className="font-mono text-xs font-semibold text-[#D94E28]">
                    {alert.shipmentRef}
                  </span>
                </div>

                <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                  {alert.title}
                </h3>
                <p className="text-xs leading-relaxed text-[#57534E]">
                  {alert.description}
                </p>
                <p className="text-[11px] text-[#77736D]">
                  Owner: <strong className="text-[#1A1A1A]">{ROLE_LABELS[alert.ownerRole]}</strong> ·
                  Detected {alert.detectedAt} · Recommended: {alert.recommendedAction}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <Link
                  to={alert.targetPath}
                  className="inline-flex items-center gap-1 rounded-sm border border-[#1A1A1A] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#1A1A1A] hover:text-white transition-colors"
                >
                  Open Module <ArrowRight className="h-3.5 w-3.5" />
                </Link>
                <button
                  type="button"
                  onClick={() => toggleAlertResolved(alert.id)}
                  className={`inline-flex items-center gap-1.5 rounded-sm border px-3.5 py-2 text-xs font-medium transition-colors ${
                    alert.resolved
                      ? 'border-[#DDD8D0] bg-white text-[#1A1A1A] hover:bg-[#F0EDE7]'
                      : 'border-[#B8D6C1] bg-[#EEF5F0] text-[#1E5631] hover:bg-[#dcecdf]'
                  }`}
                >
                  {alert.resolved ? (
                    <>
                      <RotateCcw className="h-3.5 w-3.5" /> Reopen
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" /> Mark Resolved
                    </>
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
