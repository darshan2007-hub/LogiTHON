import React, { useState } from 'react';
import {
  ACTIVITY_TIMELINE,
  SHIPMENT_ALERTS,
  SHIPMENT_DOCUMENTS,
  SHIPMENT_META,
  SHIPMENT_TASKS,
  STAKEHOLDERS,
  StakeholderId,
  WORKFLOW_MILESTONES,
} from '../data/shipmentData';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileCheck,
  FileText,
  Layers,
  Lock,
  Shield,
  Unlock,
  UserCheck,
} from 'lucide-react';

type FeatureKey =
  | 'workspace'
  | 'unlocking'
  | 'tasks'
  | 'documents'
  | 'alerts'
  | 'timeline'
  | 'portals';

interface FeatureNav {
  key: FeatureKey;
  index: string;
  label: string;
  caption: string;
}

const FEATURES: FeatureNav[] = [
  {
    key: 'workspace',
    index: '01',
    label: 'Shared Shipment Workspace',
    caption: 'Single container room unifying specs, route, and all 5 stakeholders.',
  },
  {
    key: 'unlocking',
    index: '02',
    label: 'Milestone-Based Document Unlocking',
    caption: 'Documents automatically unlock downstream when upstream gates verify.',
  },
  {
    key: 'tasks',
    index: '03',
    label: 'Task & Handoff Management',
    caption: 'Clear cross-company accountability with live SLA countdowns.',
  },
  {
    key: 'documents',
    index: '04',
    label: 'Document Management',
    caption: 'Version-controlled B/Ls, invoices, and gate receipts in one ledger.',
  },
  {
    key: 'alerts',
    index: '05',
    label: 'Blocker & Delay Alerts',
    caption: 'Instant berth or customs exception flags routed to the exact owner.',
  },
  {
    key: 'timeline',
    index: '06',
    label: 'Shipment Activity Timeline',
    caption: 'Immutable chronological UTC audit trail across all five organizations.',
  },
  {
    key: 'portals',
    index: '07',
    label: 'Role-Based Partner Portals',
    caption: 'Scoped workspaces tailored to what each partner needs to execute.',
  },
];

export const PlatformFeatures: React.FC = () => {
  const [activeFeature, setActiveFeature] = useState<FeatureKey>('workspace');
  const [selectedRole, setSelectedRole] = useState<StakeholderId>('forwarder');
  const [unlockedGate4, setUnlockedGate4] = useState(false);
  const [acknowledgedAlerts, setAcknowledgedAlerts] = useState<Record<string, boolean>>({});
  const [completedTasks, setCompletedTasks] = useState<Record<string, boolean>>({});

  const currentRole = STAKEHOLDERS.find((s) => s.id === selectedRole) ?? STAKEHOLDERS[1];

  return (
    <section
      id="platform"
      className="relative bg-[#050A14] text-[#F5F4F0] py-20 sm:py-28 lg:py-32 border-t border-[#F5F4F0]/15 bg-grid-dark"
    >
      <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12">
        {/* Header */}
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-12 border-b border-[#F5F4F0]/15">
          <div>
            <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#1D6FF2]">
              06 / PLATFORM INTERFACE
            </span>
            <h2 className="font-display text-5xl sm:text-6xl lg:text-7xl font-extrabold uppercase leading-[0.88] mt-3">
              BUILT FOR REAL
              <br />
              OPERATIONAL EXECUTION
            </h2>
          </div>
          <p className="text-sm sm:text-base text-[#F5F4F0]/65 max-w-md leading-relaxed">
            Explore seven interactive views of shipment <span className="font-mono-tech text-[#F5F4F0]">#{SHIPMENT_META.id}</span> inside the LogiConnect workspace.
          </p>
        </div>

        {/* Main Workbench Split */}
        <div className="grid grid-cols-1 lg:grid-cols-12 border-b border-[#F5F4F0]/15">
          {/* Left 7-Feature Selector Rail */}
          <div className="lg:col-span-4 lg:border-r border-[#F5F4F0]/15 divide-y divide-[#F5F4F0]/10">
            {FEATURES.map((feat) => {
              const active = feat.key === activeFeature;
              return (
                <button
                  key={feat.key}
                  type="button"
                  onClick={() => setActiveFeature(feat.key)}
                  className={`w-full text-left px-5 py-5 transition-colors cursor-pointer ${
                    active
                      ? 'bg-[#0052CC] text-white'
                      : 'bg-[#050A14] text-[#F5F4F0]/80 hover:bg-[#0B1324]'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span
                      className={`font-mono-tech text-[10px] uppercase tracking-[0.18em] ${
                        active ? 'text-white/80' : 'text-[#1D6FF2]'
                      }`}
                    >
                      MODULE {feat.index}
                    </span>
                    {active && (
                      <span className="font-mono-tech text-[10px] uppercase tracking-[0.15em] bg-white/15 px-2 py-0.5">
                        ACTIVE VIEW
                      </span>
                    )}
                  </div>
                  <div className="font-display text-2xl font-bold uppercase tracking-wide mt-1">
                    {feat.label}
                  </div>
                  <p className={`text-xs mt-1 leading-relaxed ${active ? 'text-white/85' : 'text-[#F5F4F0]/55'}`}>
                    {feat.caption}
                  </p>
                </button>
              );
            })}
          </div>

          {/* Right Realistic Platform Preview Console */}
          <div className="lg:col-span-8 bg-[#080F1D] flex flex-col justify-between">
            {/* Persistent Shipment Room Top Bar */}
            <div className="px-5 sm:px-7 py-4 bg-[#0B1324] border-b border-[#F5F4F0]/15 flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="w-2.5 h-2.5 bg-emerald-400" />
                <div>
                  <div className="font-mono-tech text-xs font-semibold text-[#F5F4F0]">
                    SHIPMENT #{SHIPMENT_META.id} • {SHIPMENT_META.containerNo}
                  </div>
                  <div className="font-mono-tech text-[10px] text-[#F5F4F0]/55">
                    {SHIPMENT_META.origin} → {SHIPMENT_META.destination} • {SHIPMENT_META.equipment}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2 font-mono-tech text-[10px] uppercase">
                <span className="px-2.5 py-1 border border-[#F5F4F0]/20 text-[#F5F4F0]/80">
                  {SHIPMENT_META.incoterm}
                </span>
                <span className="px-2.5 py-1 bg-[#0052CC]/25 border border-[#0052CC] text-[#60A5FA]">
                  5/5 PARTIES LIVE
                </span>
              </div>
            </div>

            {/* Dynamic Feature Body */}
            <div className="p-5 sm:p-7 min-h-[460px]">
              {/* 01. SHARED SHIPMENT WORKSPACE */}
              {activeFeature === 'workspace' && (
                <div className="space-y-6">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#F5F4F0]/10 pb-4">
                    <div>
                      <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#1D6FF2]">
                        UNIFIED SHIPMENT ROOM
                      </div>
                      <h3 className="font-display text-3xl uppercase font-bold mt-1">
                        {SHIPMENT_META.commodity}
                      </h3>
                    </div>
                    <div className="font-mono-tech text-right text-xs">
                      <div className="text-[#F5F4F0]/55">VESSEL / VOYAGE</div>
                      <div className="text-[#F5F4F0] font-semibold">
                        {SHIPMENT_META.vessel} ({SHIPMENT_META.voyage})
                      </div>
                    </div>
                  </div>

                  {/* Specs Strip */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 border border-[#F5F4F0]/15 divide-y sm:divide-y-0 sm:divide-x divide-[#F5F4F0]/15 bg-[#050A14]">
                    <div className="p-3.5">
                      <div className="font-mono-tech text-[10px] text-[#F5F4F0]/45">SEAL NUMBER</div>
                      <div className="font-mono-tech text-xs text-[#F5F4F0] mt-1">{SHIPMENT_META.sealNo}</div>
                    </div>
                    <div className="p-3.5">
                      <div className="font-mono-tech text-[10px] text-[#F5F4F0]/45">VERIFIED GROSS MASS</div>
                      <div className="font-mono-tech text-xs text-[#F5F4F0] mt-1">{SHIPMENT_META.weight}</div>
                    </div>
                    <div className="p-3.5">
                      <div className="font-mono-tech text-[10px] text-[#F5F4F0]/45">CURRENT MILESTONE</div>
                      <div className="font-mono-tech text-xs text-[#1D6FF2] mt-1">MS-04 PRE-FILING</div>
                    </div>
                    <div className="p-3.5">
                      <div className="font-mono-tech text-[10px] text-[#F5F4F0]/45">SCHEDULED ETA</div>
                      <div className="font-mono-tech text-xs text-emerald-400 mt-1">{SHIPMENT_META.eta}</div>
                    </div>
                  </div>

                  {/* Connected Organizations Table */}
                  <div>
                    <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/55 mb-2.5">
                      CONNECTED WORKSPACE PARTICIPANTS (5/5 VERIFIED)
                    </div>
                    <div className="border border-[#F5F4F0]/15 divide-y divide-[#F5F4F0]/10 bg-[#050A14]">
                      {STAKEHOLDERS.map((s) => (
                        <div
                          key={s.id}
                          className="px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs"
                        >
                          <div className="flex items-center gap-3">
                            <span className="font-mono-tech text-[10px] px-2 py-0.5 bg-[#0B1324] border border-[#F5F4F0]/15 text-[#1D6FF2]">
                              {s.shortName}
                            </span>
                            <span className="font-medium text-[#F5F4F0]">{s.company}</span>
                          </div>
                          <div className="flex items-center gap-4 font-mono-tech text-[11px]">
                            <span className="text-[#F5F4F0]/55 hidden sm:inline">{s.city}</span>
                            <span className="text-emerald-400">● SYNCED</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {/* 02. MILESTONE-BASED DOCUMENT UNLOCKING */}
              {activeFeature === 'unlocking' && (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#F5F4F0]/10 pb-4">
                    <div>
                      <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#1D6FF2]">
                        AUTOMATED GATE RULES
                      </div>
                      <h3 className="font-display text-3xl uppercase font-bold mt-1">
                        MILESTONE-DRIVEN DOCUMENT RELEASE
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setUnlockedGate4((v) => !v)}
                      className="px-3.5 py-2 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-[11px] uppercase tracking-[0.12em] cursor-pointer transition-colors"
                    >
                      {unlockedGate4 ? 'Reset Gate MS-04 Simulation' : 'Simulate MS-04 Clearance → Unlock MBL'}
                    </button>
                  </div>

                  <div className="space-y-3">
                    {WORKFLOW_MILESTONES.map((ms) => {
                      const effectiveStatus =
                        ms.id === 'm5' && unlockedGate4
                          ? 'active'
                          : ms.id === 'm4' && unlockedGate4
                          ? 'completed'
                          : ms.status;

                      return (
                        <div
                          key={ms.id}
                          className="border border-[#F5F4F0]/15 bg-[#050A14] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                        >
                          <div>
                            <div className="flex items-center gap-2.5 font-mono-tech text-[10px]">
                              <span className="text-[#1D6FF2] font-semibold">{ms.code}</span>
                              <span className="text-[#F5F4F0]/45">•</span>
                              <span className="text-[#F5F4F0]/65">{ms.stakeholderName.toUpperCase()}</span>
                            </div>
                            <div className="font-display text-xl uppercase font-bold mt-1">
                              {ms.title}
                            </div>
                            <div className="flex flex-wrap gap-2 mt-2">
                              {ms.unlockedDocs.map((doc) => (
                                <span
                                  key={doc}
                                  className="inline-flex items-center gap-1.5 font-mono-tech text-[10px] px-2.5 py-1 border border-[#F5F4F0]/15 bg-[#0B1324]"
                                >
                                  {effectiveStatus === 'locked' ? (
                                    <Lock className="w-3 h-3 text-amber-400" />
                                  ) : (
                                    <Unlock className="w-3 h-3 text-emerald-400" />
                                  )}
                                  {doc}
                                </span>
                              ))}
                            </div>
                          </div>

                          <div className="font-mono-tech text-[10px] uppercase shrink-0">
                            {effectiveStatus === 'completed' && (
                              <span className="px-2.5 py-1 bg-emerald-500/15 border border-emerald-500/40 text-emerald-400">
                                VERIFIED &amp; UNLOCKED
                              </span>
                            )}
                            {effectiveStatus === 'active' && (
                              <span className="px-2.5 py-1 bg-[#0052CC]/25 border border-[#1D6FF2] text-[#60A5FA]">
                                UNLOCKED • IN PROGRESS
                              </span>
                            )}
                            {effectiveStatus === 'locked' && (
                              <span className="px-2.5 py-1 bg-amber-500/10 border border-amber-500/35 text-amber-300">
                                LOCKED UNTIL MS-04
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 03. TASK & HANDOFF MANAGEMENT */}
              {activeFeature === 'tasks' && (
                <div className="space-y-5">
                  <div className="border-b border-[#F5F4F0]/10 pb-4 flex items-center justify-between">
                    <div>
                      <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#1D6FF2]">
                        CROSS-COMPANY EXECUTION
                      </div>
                      <h3 className="font-display text-3xl uppercase font-bold mt-1">
                        ASSIGNED TASKS &amp; SLA HANDOFFS
                      </h3>
                    </div>
                    <span className="font-mono-tech text-xs text-[#F5F4F0]/55">
                      CLICK ANY TASK TO SIGN OFF
                    </span>
                  </div>

                  <div className="border border-[#F5F4F0]/15 divide-y divide-[#F5F4F0]/10 bg-[#050A14]">
                    {SHIPMENT_TASKS.map((task) => {
                      const isDone = task.status === 'Done' || completedTasks[task.id];
                      return (
                        <div
                          key={task.id}
                          className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                        >
                          <div className="flex items-start gap-3.5">
                            <button
                              type="button"
                              onClick={() =>
                                setCompletedTasks((prev) => ({
                                  ...prev,
                                  [task.id]: !prev[task.id],
                                }))
                              }
                              className={`mt-0.5 w-5 h-5 border flex items-center justify-center shrink-0 cursor-pointer transition-colors ${
                                isDone
                                  ? 'bg-emerald-500 border-emerald-500 text-[#050A14]'
                                  : 'border-[#F5F4F0]/35 hover:border-[#1D6FF2]'
                              }`}
                              aria-label={`Toggle completion for ${task.title}`}
                            >
                              {isDone && <CheckCircle2 className="w-3.5 h-3.5" />}
                            </button>
                            <div>
                              <div
                                className={`text-sm font-medium ${
                                  isDone ? 'line-through text-[#F5F4F0]/50' : 'text-[#F5F4F0]'
                                }`}
                              >
                                {task.title}
                              </div>
                              <div className="font-mono-tech text-[10px] text-[#F5F4F0]/55 mt-1">
                                OWNER: {task.ownerCompany.toUpperCase()} • {task.dependency}
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-3 font-mono-tech text-[10px] shrink-0">
                            <span className="text-[#F5F4F0]/65 flex items-center gap-1">
                              <Clock className="w-3 h-3 text-[#1D6FF2]" />
                              {isDone ? 'Signed Off' : task.sla}
                            </span>
                            <span
                              className={`px-2 py-1 border ${
                                isDone
                                  ? 'border-emerald-500/40 text-emerald-400'
                                  : 'border-[#1D6FF2]/50 text-[#60A5FA]'
                              }`}
                            >
                              {isDone ? 'DONE' : task.status.toUpperCase()}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 04. DOCUMENT MANAGEMENT */}
              {activeFeature === 'documents' && (
                <div className="space-y-5">
                  <div className="border-b border-[#F5F4F0]/10 pb-4 flex items-center justify-between">
                    <div>
                      <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#1D6FF2]">
                        VERSIONED TRADE LEDGER
                      </div>
                      <h3 className="font-display text-3xl uppercase font-bold mt-1">
                        VERIFIED SHIPMENT DOCUMENTS
                      </h3>
                    </div>
                    <span className="font-mono-tech text-xs text-[#F5F4F0]/60">
                      5 ARTIFACTS TRACKED
                    </span>
                  </div>

                  <div className="overflow-x-auto border border-[#F5F4F0]/15 bg-[#050A14]">
                    <table className="w-full text-left border-collapse">
                      <thead>
                        <tr className="border-b border-[#F5F4F0]/15 font-mono-tech text-[10px] uppercase text-[#F5F4F0]/50">
                          <th className="p-3.5">DOCUMENT</th>
                          <th className="p-3.5">OWNER</th>
                          <th className="p-3.5">UNLOCK GATE</th>
                          <th className="p-3.5">VERSION</th>
                          <th className="p-3.5 text-right">STATUS</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#F5F4F0]/10 text-xs">
                        {SHIPMENT_DOCUMENTS.map((doc) => (
                          <tr key={doc.id} className="hover:bg-[#0B1324] transition-colors">
                            <td className="p-3.5">
                              <div className="flex items-center gap-2 font-medium text-[#F5F4F0]">
                                <FileText className="w-3.5 h-3.5 text-[#1D6FF2] shrink-0" />
                                {doc.name}
                              </div>
                              <div className="font-mono-tech text-[10px] text-[#F5F4F0]/45 mt-0.5">
                                {doc.code}
                              </div>
                            </td>
                            <td className="p-3.5 font-mono-tech text-[11px] text-[#F5F4F0]/75">
                              {doc.ownerLabel}
                            </td>
                            <td className="p-3.5 font-mono-tech text-[11px] text-[#F5F4F0]/60">
                              {doc.unlockGate}
                            </td>
                            <td className="p-3.5 font-mono-tech text-[11px] text-[#F5F4F0]/80">
                              {doc.version}
                            </td>
                            <td className="p-3.5 text-right font-mono-tech text-[10px]">
                              <span
                                className={`px-2 py-0.5 border ${
                                  doc.status === 'Verified'
                                    ? 'border-emerald-500/40 text-emerald-400'
                                    : doc.status === 'Unlocked'
                                    ? 'border-[#1D6FF2]/50 text-[#60A5FA]'
                                    : 'border-amber-500/40 text-amber-300'
                                }`}
                              >
                                {doc.status.toUpperCase()}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 05. BLOCKER & DELAY ALERTS */}
              {activeFeature === 'alerts' && (
                <div className="space-y-5">
                  <div className="border-b border-[#F5F4F0]/10 pb-4 flex items-center justify-between">
                    <div>
                      <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#B62925]">
                        EXCEPTION MONITORING
                      </div>
                      <h3 className="font-display text-3xl uppercase font-bold mt-1">
                        LIVE BLOCKERS &amp; DELAY ALERTS
                      </h3>
                    </div>
                    <span className="font-mono-tech text-xs text-amber-400">
                      2 OPEN • 1 RESOLVED
                    </span>
                  </div>

                  <div className="space-y-3">
                    {SHIPMENT_ALERTS.map((alert) => {
                      const resolved =
                        alert.severity === 'Resolved' || acknowledgedAlerts[alert.id];
                      return (
                        <div
                          key={alert.id}
                          className={`border p-4 bg-[#050A14] ${
                            resolved
                              ? 'border-[#F5F4F0]/15 opacity-75'
                              : alert.severity === 'High'
                              ? 'border-[#B62925]'
                              : 'border-amber-500/50'
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2.5">
                              <AlertTriangle
                                className={`w-4 h-4 ${
                                  resolved
                                    ? 'text-emerald-400'
                                    : alert.severity === 'High'
                                    ? 'text-[#B62925]'
                                    : 'text-amber-400'
                                }`}
                              />
                              <span className="font-display text-xl uppercase font-bold">
                                {alert.title}
                              </span>
                            </div>
                            <span className="font-mono-tech text-[10px] text-[#F5F4F0]/50">
                              {alert.timestamp}
                            </span>
                          </div>

                          <div className="font-mono-tech text-[10px] uppercase text-[#1D6FF2] mt-1.5">
                            NODE: {alert.corridorNode} • OWNER: {alert.impactedParty}
                          </div>
                          <p className="text-xs text-[#F5F4F0]/75 mt-2 leading-relaxed">
                            {alert.detail}
                          </p>

                          <div className="mt-3 pt-3 border-t border-[#F5F4F0]/10 flex items-center justify-between">
                            <span className="font-mono-tech text-[10px] uppercase text-[#F5F4F0]/55">
                              STATUS: {resolved ? 'ACKNOWLEDGED & RESOLVED' : `${alert.severity.toUpperCase()} PRIORITY`}
                            </span>
                            {!resolved && (
                              <button
                                type="button"
                                onClick={() =>
                                  setAcknowledgedAlerts((prev) => ({ ...prev, [alert.id]: true }))
                                }
                                className="px-3 py-1.5 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-[10px] uppercase cursor-pointer transition-colors"
                              >
                                {alert.actionLabel}
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 06. SHIPMENT ACTIVITY TIMELINE */}
              {activeFeature === 'timeline' && (
                <div className="space-y-5">
                  <div className="border-b border-[#F5F4F0]/10 pb-4 flex items-center justify-between">
                    <div>
                      <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#1D6FF2]">
                        IMMUTABLE AUDIT STREAM
                      </div>
                      <h3 className="font-display text-3xl uppercase font-bold mt-1">
                        CROSS-STAKEHOLDER ACTIVITY LOG
                      </h3>
                    </div>
                    <span className="font-mono-tech text-xs text-[#F5F4F0]/55">UTC SYNCHRONIZED</span>
                  </div>

                  <div className="border-l border-[#0052CC] ml-2 pl-6 space-y-6 py-2">
                    {ACTIVITY_TIMELINE.map((ev) => (
                      <div key={ev.id} className="relative">
                        <span className="absolute -left-[29px] top-1 w-2.5 h-2.5 bg-[#0052CC] border border-[#F5F4F0]" />
                        <div className="flex flex-wrap items-center justify-between gap-2 font-mono-tech text-[10px]">
                          <span className="text-[#1D6FF2] font-semibold">{ev.actor.toUpperCase()}</span>
                          <span className="text-[#F5F4F0]/50">{ev.time}</span>
                        </div>
                        <div className="text-sm text-[#F5F4F0] mt-1">{ev.action}</div>
                        <div className="inline-flex items-center gap-1.5 mt-2 px-2 py-0.5 bg-[#050A14] border border-[#F5F4F0]/15 font-mono-tech text-[10px] text-[#F5F4F0]/75">
                          <FileCheck className="w-3 h-3 text-emerald-400" />
                          {ev.artifact}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 07. ROLE-BASED PARTNER PORTALS */}
              {activeFeature === 'portals' && (
                <div className="space-y-5">
                  <div className="border-b border-[#F5F4F0]/10 pb-4">
                    <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#1D6FF2]">
                      SWITCH ACTIVE VIEWER PERSPECTIVE
                    </div>
                    <h3 className="font-display text-3xl uppercase font-bold mt-1">
                      ROLE-BASED PARTNER PORTAL SIMULATOR
                    </h3>
                  </div>

                  {/* Role Tabs */}
                  <div className="flex flex-wrap gap-2">
                    {STAKEHOLDERS.map((role) => (
                      <button
                        key={role.id}
                        type="button"
                        onClick={() => setSelectedRole(role.id)}
                        className={`px-3 py-2 font-mono-tech text-[10px] uppercase tracking-[0.12em] border transition-colors cursor-pointer ${
                          selectedRole === role.id
                            ? 'bg-[#0052CC] border-[#1D6FF2] text-white'
                            : 'bg-[#050A14] border-[#F5F4F0]/20 text-[#F5F4F0]/70 hover:text-white'
                        }`}
                      >
                        {role.index} {role.shortName}
                      </button>
                    ))}
                  </div>

                  {/* Dynamic Scoped View */}
                  <div className="border border-[#F5F4F0]/20 bg-[#050A14] p-5 space-y-5">
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#F5F4F0]/10 pb-4">
                      <div className="flex items-center gap-3">
                        <UserCheck className="w-5 h-5 text-[#1D6FF2]" />
                        <div>
                          <div className="font-mono-tech text-[10px] text-[#1D6FF2]">
                            LOGGED IN AS {currentRole.shortName}
                          </div>
                          <div className="font-semibold text-sm text-[#F5F4F0]">
                            {currentRole.company}
                          </div>
                        </div>
                      </div>
                      <span className="inline-flex items-center gap-1.5 font-mono-tech text-[10px] px-2.5 py-1 bg-[#0B1324] border border-[#F5F4F0]/15 text-[#F5F4F0]/80">
                        <Shield className="w-3 h-3 text-emerald-400" />
                        SCOPED PERMISSIONS ACTIVE
                      </span>
                    </div>

                    <div>
                      <div className="font-mono-tech text-[10px] uppercase text-[#F5F4F0]/50">
                        PORTAL DATA VISIBILITY RULE
                      </div>
                      <p className="text-sm text-[#F5F4F0]/85 mt-1">{currentRole.portalVisibility}</p>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
                      <div className="border border-[#F5F4F0]/15 p-3.5 bg-[#080F1D]">
                        <div className="font-mono-tech text-[10px] text-[#F5F4F0]/50 mb-2">
                          PERMITTED ACTIONS
                        </div>
                        <ul className="space-y-1.5 text-xs text-[#F5F4F0]/80">
                          {currentRole.keyActions.map((a) => (
                            <li key={a}>• {a}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="border border-[#F5F4F0]/15 p-3.5 bg-[#080F1D]">
                        <div className="font-mono-tech text-[10px] text-[#F5F4F0]/50 mb-2">
                          ACCESSIBLE ARTIFACTS
                        </div>
                        <ul className="space-y-1.5 font-mono-tech text-[11px] text-[#60A5FA]">
                          {currentRole.ownedDocuments.map((d) => (
                            <li key={d}>→ {d}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Bottom Console Status Bar */}
            <div className="px-5 sm:px-7 py-3 bg-[#050A14] border-t border-[#F5F4F0]/15 flex items-center justify-between font-mono-tech text-[10px] text-[#F5F4F0]/50">
              <span className="flex items-center gap-2">
                <Layers className="w-3.5 h-3.5 text-[#1D6FF2]" />
                ILLUSTRATIVE SHIPMENT SANDBOX • #LC-8492-RTM
              </span>
              <span>DCSA v3.0 COMPLIANT</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
