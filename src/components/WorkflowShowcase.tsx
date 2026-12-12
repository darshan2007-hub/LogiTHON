import React, { useState } from 'react';
import { SHIPMENT_META, WORKFLOW_MILESTONES } from '../data/shipmentData';
import { ArrowRight, CheckCircle2, Lock, MapPin, Radio } from 'lucide-react';

export const WorkflowShowcase: React.FC = () => {
  const [selectedIdx, setSelectedIdx] = useState(3); // Default to MS-04 Pre-Arrival Customs
  const activeStep = WORKFLOW_MILESTONES[selectedIdx];

  return (
    <section
      id="workflow"
      className="relative bg-[#F5F4F0] text-[#050A14] py-20 sm:py-28 lg:py-32 border-t border-[#050A14]/15 bg-grid-light"
    >
      <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12">
        {/* Header */}
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-12 border-b border-[#050A14]/20">
          <div>
            <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#0052CC] font-semibold">
              07 / SHIPMENT WORKFLOW SHOWCASE
            </span>
            <h2 className="font-display text-5xl sm:text-6xl lg:text-7xl font-extrabold uppercase leading-[0.88] mt-3">
              24-DAY CORRIDOR
              <br />
              IN ONE TIMELINE
            </h2>
          </div>

          <div className="border border-[#050A14]/20 bg-white px-5 py-3.5 font-mono-tech text-xs">
            <div className="text-[10px] text-[#050A14]/50 uppercase">CORRIDOR CASE STUDY</div>
            <div className="font-semibold text-[#050A14] mt-0.5">
              {SHIPMENT_META.origin} → {SHIPMENT_META.destination}
            </div>
          </div>
        </div>

        {/* Interactive 5-Milestone Scrubber Bar */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 border-b border-[#050A14]/20">
          {WORKFLOW_MILESTONES.map((step, i) => {
            const isSelected = i === selectedIdx;
            return (
              <button
                key={step.id}
                type="button"
                onClick={() => setSelectedIdx(i)}
                className={`text-left p-5 transition-colors border-b lg:border-b-0 border-r border-[#050A14]/15 last:border-r-0 cursor-pointer ${
                  isSelected
                    ? 'bg-[#050A14] text-[#F5F4F0]'
                    : 'bg-[#F5F4F0] hover:bg-[#EBE9E1] text-[#050A14]'
                }`}
              >
                <div className="flex items-center justify-between font-mono-tech text-[10px]">
                  <span className={isSelected ? 'text-[#1D6FF2]' : 'text-[#0052CC]'}>{step.code}</span>
                  <span className={isSelected ? 'text-[#F5F4F0]/55' : 'text-[#050A14]/50'}>
                    {step.day}
                  </span>
                </div>
                <div className="font-display text-xl sm:text-2xl font-bold uppercase mt-2 leading-tight">
                  {step.stakeholderName}
                </div>
                <div
                  className={`font-mono-tech text-[10px] mt-2 uppercase ${
                    isSelected ? 'text-[#F5F4F0]/75' : 'text-[#050A14]/65'
                  }`}
                >
                  {step.status === 'completed'
                    ? '● Verified'
                    : step.status === 'active'
                    ? '◐ Active Gate'
                    : '○ Scheduled'}
                </div>
              </button>
            );
          })}
        </div>

        {/* Active Milestone Inspection Panel */}
        <div className="grid grid-cols-1 lg:grid-cols-12 border-b border-[#050A14]/20 bg-white">
          <div className="lg:col-span-7 p-6 sm:p-10 lg:border-r border-[#050A14]/20">
            <div className="flex flex-wrap items-center gap-3 font-mono-tech text-xs">
              <span className="px-2.5 py-1 bg-[#0052CC] text-white font-semibold">
                {activeStep.code}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[#050A14]/70">
                <MapPin className="w-3.5 h-3.5 text-[#0052CC]" />
                {activeStep.location}
              </span>
              <span className="text-[#050A14]/45">•</span>
              <span className="text-[#050A14]/65">{activeStep.timestamp}</span>
            </div>

            <h3 className="font-display text-4xl sm:text-5xl font-extrabold uppercase mt-5 text-[#050A14]">
              {activeStep.title}
            </h3>

            <p className="text-base text-[#050A14]/80 mt-4 leading-relaxed max-w-2xl">
              {activeStep.handoffNote}
            </p>

            {/* Next / Prev Controls */}
            <div className="mt-8 pt-6 border-t border-[#050A14]/15 flex items-center justify-between">
              <div className="font-mono-tech text-[11px] uppercase text-[#050A14]/55">
                OWNER: <strong className="text-[#050A14]">{activeStep.stakeholderName}</strong>
              </div>
              <button
                type="button"
                onClick={() => setSelectedIdx((prev) => (prev + 1) % WORKFLOW_MILESTONES.length)}
                className="inline-flex items-center gap-2 px-4 py-2 bg-[#050A14] text-[#F5F4F0] hover:bg-[#0052CC] font-mono-tech text-[11px] uppercase tracking-[0.14em] transition-colors cursor-pointer"
              >
                Next Milestone
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div className="lg:col-span-5 p-6 sm:p-10 bg-[#EBE9E1] flex flex-col justify-between">
            <div>
              <div className="font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#050A14]/60 mb-4">
                DOCUMENTS UNLOCKED AT THIS GATE
              </div>
              <div className="space-y-3">
                {activeStep.unlockedDocs.map((doc) => (
                  <div
                    key={doc}
                    className="p-4 bg-white border border-[#050A14]/15 flex items-center justify-between gap-3"
                  >
                    <span className="font-mono-tech text-xs text-[#050A14] font-medium">{doc}</span>
                    {activeStep.status === 'locked' ? (
                      <Lock className="w-4 h-4 text-amber-600 shrink-0" />
                    ) : activeStep.status === 'active' ? (
                      <Radio className="w-4 h-4 text-[#0052CC] shrink-0 animate-pulse" />
                    ) : (
                      <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-8 pt-4 border-t border-[#050A14]/15 font-mono-tech text-[11px] text-[#050A14]/65 flex items-center justify-between">
              <span>ZERO-EMAIL HANDOFF PROTOCOL</span>
              <span className="text-[#0052CC] font-semibold">VERIFIED</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
