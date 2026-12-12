import React, { useState } from 'react';
import { STAKEHOLDERS, StakeholderId, SHIPMENT_META } from '../data/shipmentData';
import { X, CheckCircle2, ArrowRight, Shield } from 'lucide-react';

interface PortalModalProps {
  open: boolean;
  initialTab: 'portal' | 'demo';
  onClose: () => void;
}

export const PortalModal: React.FC<PortalModalProps> = ({ open, initialTab, onClose }) => {
  const [tab, setTab] = useState<'portal' | 'demo'>(initialTab);
  const [role, setRole] = useState<StakeholderId>('exporter');
  const [corridorSubmitted, setCorridorSubmitted] = useState(false);
  const [orgName, setOrgName] = useState('');
  const [corridor, setCorridor] = useState('Asia — Europe (CNSHA → NLRTM)');

  if (!open) return null;

  const activeStakeholder = STAKEHOLDERS.find((s) => s.id === role) ?? STAKEHOLDERS[0];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setCorridorSubmitted(true);
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-[#050A14]/85 flex items-center justify-center p-4 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-label="LogiConnect Partner Portal and Walkthrough"
    >
      <div className="w-full max-w-2xl bg-[#0B1324] border border-[#F5F4F0]/25 text-[#F5F4F0] shadow-2xl overflow-hidden">
        {/* Top Modal Header */}
        <div className="px-6 py-4 bg-[#050A14] border-b border-[#F5F4F0]/15 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="w-2.5 h-2.5 bg-[#0052CC]" />
            <span className="font-mono-tech text-xs uppercase tracking-[0.18em]">
              LOGICONNECT PORTAL GATEWAY
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 border border-[#F5F4F0]/20 hover:border-[#F5F4F0] text-[#F5F4F0] cursor-pointer"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Mode Tabs */}
        <div className="grid grid-cols-2 border-b border-[#F5F4F0]/15 font-mono-tech text-xs uppercase tracking-[0.14em]">
          <button
            type="button"
            onClick={() => setTab('portal')}
            className={`py-3.5 cursor-pointer transition-colors ${
              tab === 'portal'
                ? 'bg-[#0052CC] text-white font-semibold'
                : 'bg-[#050A14] text-[#F5F4F0]/65 hover:text-white'
            }`}
          >
            Role-Based Portal Preview
          </button>
          <button
            type="button"
            onClick={() => setTab('demo')}
            className={`py-3.5 cursor-pointer transition-colors ${
              tab === 'demo'
                ? 'bg-[#0052CC] text-white font-semibold'
                : 'bg-[#050A14] text-[#F5F4F0]/65 hover:text-white'
            }`}
          >
            Corridor Onboarding
          </button>
        </div>

        {/* Content */}
        <div className="p-6 sm:p-8">
          {tab === 'portal' ? (
            <div className="space-y-5">
              <div>
                <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#1D6FF2]">
                  SELECT STAKEHOLDER WORKSPACE
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 mt-3">
                  {STAKEHOLDERS.map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setRole(s.id)}
                      className={`p-2.5 border text-left font-mono-tech text-[10px] uppercase cursor-pointer transition-colors ${
                        role === s.id
                          ? 'bg-[#F5F4F0] text-[#050A14] border-[#F5F4F0] font-semibold'
                          : 'bg-[#050A14] text-[#F5F4F0]/75 border-[#F5F4F0]/20 hover:border-[#F5F4F0]/50'
                      }`}
                    >
                      <div>{s.index}</div>
                      <div className="mt-1 truncate">{s.name}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="border border-[#F5F4F0]/20 bg-[#050A14] p-5 space-y-4">
                <div className="flex items-center justify-between border-b border-[#F5F4F0]/10 pb-3">
                  <div>
                    <div className="font-display text-2xl uppercase font-bold">
                      {activeStakeholder.company}
                    </div>
                    <div className="font-mono-tech text-[11px] text-[#1D6FF2]">
                      SHIPMENT #{SHIPMENT_META.id} • ROLE: {activeStakeholder.shortName}
                    </div>
                  </div>
                  <Shield className="w-5 h-5 text-emerald-400" />
                </div>

                <p className="text-xs text-[#F5F4F0]/80 leading-relaxed">
                  {activeStakeholder.portalVisibility}
                </p>

                <div className="flex items-center justify-between pt-2">
                  <span className="font-mono-tech text-[10px] text-[#F5F4F0]/55">
                    PRIMARY MILESTONE: {activeStakeholder.primaryMilestone}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      document.querySelector('#platform')?.scrollIntoView({ behavior: 'smooth' });
                    }}
                    className="inline-flex items-center gap-1.5 px-4 py-2 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-[10px] uppercase cursor-pointer"
                  >
                    Open in Platform Workbench
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ) : corridorSubmitted ? (
            <div className="py-8 text-center space-y-4">
              <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto" />
              <h3 className="font-display text-3xl uppercase font-bold">
                CORRIDOR BRIEF CONFIGURED
              </h3>
              <p className="text-sm text-[#F5F4F0]/75 max-w-md mx-auto">
                Your preview configuration for <strong className="text-white">{orgName || 'your organization'}</strong> on corridor <span className="font-mono-tech text-[#1D6FF2]">{corridor}</span> is ready to inspect in the interactive workspace.
              </p>
              <button
                type="button"
                onClick={() => {
                  setCorridorSubmitted(false);
                  onClose();
                }}
                className="px-6 py-3 bg-[#F5F4F0] text-[#050A14] font-mono-tech text-xs uppercase tracking-[0.14em] font-semibold cursor-pointer"
              >
                Return to Platform
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/65 mb-1.5">
                  ORGANIZATION NAME
                </label>
                <input
                  type="text"
                  required
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="e.g. Vanguard Global Multimodal"
                  className="w-full px-3.5 py-2.5 bg-[#050A14] border border-[#F5F4F0]/25 text-sm text-[#F5F4F0] focus:outline-none focus:border-[#1D6FF2]"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/65 mb-1.5">
                    PRIMARY STAKEHOLDER ROLE
                  </label>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value as StakeholderId)}
                    className="w-full px-3.5 py-2.5 bg-[#050A14] border border-[#F5F4F0]/25 text-sm text-[#F5F4F0] focus:outline-none focus:border-[#1D6FF2]"
                  >
                    {STAKEHOLDERS.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/65 mb-1.5">
                    PRIMARY TRADE CORRIDOR
                  </label>
                  <select
                    value={corridor}
                    onChange={(e) => setCorridor(e.target.value)}
                    className="w-full px-3.5 py-2.5 bg-[#050A14] border border-[#F5F4F0]/25 text-sm text-[#F5F4F0] focus:outline-none focus:border-[#1D6FF2]"
                  >
                    <option>Asia — Europe (CNSHA → NLRTM)</option>
                    <option>Trans-Pacific (CNYTN → USLAX)</option>
                    <option>Intra-Europe / UK (DEHAM → GBFXT)</option>
                    <option>India — Middle East (INNSA → AEJEA)</option>
                  </select>
                </div>
              </div>

              <button
                type="submit"
                className="w-full py-3.5 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-xs uppercase tracking-[0.16em] font-semibold cursor-pointer transition-colors"
              >
                Configure Corridor Walkthrough
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
