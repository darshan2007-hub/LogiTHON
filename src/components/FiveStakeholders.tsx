import React, { useState } from 'react';
import { STAKEHOLDERS, StakeholderId } from '../data/shipmentData';
import { ArrowRight, Check, FileText, Lock, ShieldCheck } from 'lucide-react';

export const FiveStakeholders: React.FC = () => {
  const [activeId, setActiveId] = useState<StakeholderId>('exporter');
  const active = STAKEHOLDERS.find((s) => s.id === activeId) ?? STAKEHOLDERS[0];

  return (
    <section
      id="stakeholders"
      className="relative bg-[#F5F4F0] text-[#050A14] py-20 sm:py-28 lg:py-32 border-t border-[#050A14]/15"
    >
      <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-12 border-b border-[#050A14]/20">
          <div>
            <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#0052CC] font-semibold">
              05 / FIVE STAKEHOLDERS
            </span>
            <h2 className="font-display text-5xl sm:text-6xl lg:text-7xl font-extrabold uppercase leading-[0.88] mt-3">
              FIVE ORGANIZATIONS.
              <br />
              ONE OPERATIONAL TRUTH.
            </h2>
          </div>
          <p className="text-sm sm:text-base text-[#050A14]/75 max-w-md leading-relaxed">
            Select any stakeholder below to inspect their exact handoff responsibilities, documents owned, and scoped portal view inside LogiConnect.
          </p>
        </div>

        {/* Interactive Split Dossier */}
        <div className="grid grid-cols-1 lg:grid-cols-12 border-b border-[#050A14]/20">
          {/* Left Index Selector */}
          <div className="lg:col-span-5 lg:border-r border-[#050A14]/20 divide-y divide-[#050A14]/15">
            {STAKEHOLDERS.map((s) => {
              const isSelected = s.id === active.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setActiveId(s.id)}
                  className={`w-full text-left px-5 sm:px-7 py-6 transition-colors flex items-center justify-between cursor-pointer ${
                    isSelected
                      ? 'bg-[#050A14] text-[#F5F4F0]'
                      : 'bg-[#F5F4F0] text-[#050A14] hover:bg-[#EBE9E1]'
                  }`}
                >
                  <div>
                    <div
                      className={`font-mono-tech text-[10px] uppercase tracking-[0.18em] ${
                        isSelected ? 'text-[#1D6FF2]' : 'text-[#050A14]/50'
                      }`}
                    >
                      STAKEHOLDER {s.index} • {s.city}
                    </div>
                    <div className="font-display text-3xl sm:text-4xl font-bold uppercase mt-1 tracking-wide">
                      {s.shortName}
                    </div>
                    <div
                      className={`text-xs mt-0.5 ${
                        isSelected ? 'text-[#F5F4F0]/65' : 'text-[#050A14]/65'
                      }`}
                    >
                      {s.company}
                    </div>
                  </div>
                  <ArrowRight
                    className={`w-5 h-5 shrink-0 transition-transform ${
                      isSelected ? 'text-[#1D6FF2] translate-x-1' : 'text-[#050A14]/40'
                    }`}
                  />
                </button>
              );
            })}
          </div>

          {/* Right Detailed Stakeholder Dossier */}
          <div className="lg:col-span-7 p-6 sm:p-10 lg:p-12 bg-white flex flex-col justify-between">
            <div>
              {/* Top Chain Bar */}
              <div className="flex flex-wrap items-center justify-between gap-3 pb-6 border-b border-[#050A14]/15">
                <div className="inline-flex items-center gap-2 font-mono-tech text-[11px] uppercase tracking-[0.14em]">
                  <span className="px-2.5 py-1 bg-[#EBE9E1] text-[#050A14]">{active.handoffFrom}</span>
                  <ArrowRight className="w-3.5 h-3.5 text-[#0052CC]" />
                  <span className="px-2.5 py-1 bg-[#0052CC] text-white font-semibold">
                    {active.shortName}
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-[#0052CC]" />
                  <span className="px-2.5 py-1 bg-[#EBE9E1] text-[#050A14]">{active.handoffTo}</span>
                </div>

                <span className="font-mono-tech text-[11px] uppercase tracking-[0.14em] text-[#0052CC] font-semibold">
                  {active.primaryMilestone}
                </span>
              </div>

              <h3 className="font-display text-4xl sm:text-5xl font-extrabold uppercase mt-6 text-[#050A14]">
                {active.name} Role Dossier
              </h3>
              <p className="text-base text-[#050A14]/80 mt-3 leading-relaxed max-w-2xl">
                {active.roleSummary}
              </p>

              {/* Two-Column Breakdown: Actions & Owned Docs */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8 mt-8 pt-8 border-t border-[#050A14]/15">
                <div>
                  <div className="font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#050A14]/55 mb-4 flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-[#0052CC]" />
                    PRIMARY WORKSPACE ACTIONS
                  </div>
                  <ul className="space-y-3">
                    {active.keyActions.map((act) => (
                      <li key={act} className="flex items-start gap-2.5 text-sm text-[#050A14]/85">
                        <Check className="w-4 h-4 text-[#0052CC] shrink-0 mt-0.5" />
                        <span>{act}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div>
                  <div className="font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#050A14]/55 mb-4 flex items-center gap-2">
                    <FileText className="w-4 h-4 text-[#0052CC]" />
                    DOCUMENTS OWNED &amp; ISSUED
                  </div>
                  <div className="space-y-2">
                    {active.ownedDocuments.map((doc) => (
                      <div
                        key={doc}
                        className="px-3.5 py-2.5 border border-[#050A14]/15 bg-[#F5F4F0] font-mono-tech text-xs text-[#050A14]"
                      >
                        {doc}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* Bottom Scoped Portal Banner */}
            <div className="mt-10 p-4 border border-[#050A14]/20 bg-[#050A14] text-[#F5F4F0] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-start sm:items-center gap-3">
                <Lock className="w-4 h-4 text-[#1D6FF2] shrink-0 mt-0.5 sm:mt-0" />
                <div>
                  <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#1D6FF2]">
                    SCOPED PORTAL PERMISSIONS
                  </div>
                  <div className="text-xs text-[#F5F4F0]/85 mt-0.5">{active.portalVisibility}</div>
                </div>
              </div>
              <span className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-emerald-400 shrink-0">
                ● ACTIVE ROLE
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
