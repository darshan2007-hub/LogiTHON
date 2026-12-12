import React, { useState, useEffect, useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { AlertCircle, CheckCircle2, Mail, Layers } from 'lucide-react';

gsap.registerPlugin(ScrollTrigger);

const FRAGMENTED_ROWS = [
  {
    code: '01 / COMMUNICATION',
    metric: '42+ Email Threads',
    detail: 'Per container move across forwarders, hauliers, and customs teams—with critical attachments buried in replies.',
  },
  {
    code: '02 / DOCUMENT LOCKS',
    metric: '68% Manual Re-Keying',
    detail: 'Commercial invoices, packing lists, and HBLs re-typed between disconnected ERP and customs portals.',
  },
  {
    code: '03 / BLIND HANDOFFS',
    metric: '19 hrs Average Delay',
    detail: 'Customs brokers wait blindly for terminal gate-in receipts while trucks wait for customs pre-release.',
  },
  {
    code: '04 / DEMURRAGE RISK',
    metric: '$1,450 / Day Exposure',
    detail: 'Late berth alerts and missing VGM confirmations trigger avoidable port storage and detention penalties.',
  },
];

const CONNECTED_ROWS = [
  {
    code: '01 / WORKSPACE',
    metric: '1 Shared Shipment Room',
    detail: 'All five stakeholders operate inside #LC-8492-RTM with immutable context and zero CC-chain clutter.',
  },
  {
    code: '02 / AUTOMATION',
    metric: 'Milestone-Unlocked Docs',
    detail: 'Terminal Gate-In automatically verifies the EIR and unlocks the Customs Pre-Filing pack in seconds.',
  },
  {
    code: '03 / VISIBILITY',
    metric: 'Real-Time Handoffs',
    detail: 'Every party sees live container status, SLA countdowns, and upstream dependencies scoped to their role.',
  },
  {
    code: '04 / PROTECTION',
    metric: 'Zero Blind-Spot Alerts',
    detail: 'Berth shifts and HS code flags surface immediately to the exact responsible party with one-click resolution.',
  },
];

export const ConnectivityProblem: React.FC = () => {
  const [mode, setMode] = useState<'fragmented' | 'connected'>('fragmented');
  const sectionRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const ctx = gsap.context(() => {
      gsap.from('.prob-animate', {
        y: 28,
        opacity: 0,
        duration: 0.75,
        stagger: 0.08,
        ease: 'power2.out',
        clearProps: 'transform',
        scrollTrigger: {
          trigger: sectionRef.current,
          start: 'top 78%',
          once: true,
        },
      });
    }, sectionRef);
    return () => ctx.revert();
  }, []);

  const rows = mode === 'fragmented' ? FRAGMENTED_ROWS : CONNECTED_ROWS;

  return (
    <section
      id="problem"
      ref={sectionRef}
      className="relative bg-[#F5F4F0] text-[#050A14] py-20 sm:py-28 lg:py-32 border-t border-[#050A14]/15 bg-grid-light"
    >
      <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12">
        {/* Editorial Split Header */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-end pb-12 border-b border-[#050A14]/20">
          <div className="lg:col-span-7 prob-animate">
            <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#B62925] font-semibold">
              03 / THE CONNECTIVITY PROBLEM
            </span>
            <h2 className="font-display text-5xl sm:text-6xl lg:text-7xl font-extrabold uppercase leading-[0.88] mt-3">
              GLOBAL FREIGHT RUNS
              <br />
              ON DISCONNECTED SILOS
            </h2>
          </div>

          <div className="lg:col-span-5 prob-animate flex flex-col justify-between gap-6">
            <p className="text-sm sm:text-base text-[#050A14]/75 leading-relaxed">
              Modern ports move containers in minutes, yet the five organizations responsible for every shipment still coordinate via fragmented emails, PDFs, and delayed phone calls.
            </p>

            {/* Interactive State Switch */}
            <div className="inline-flex border border-[#050A14] bg-[#EBE9E1] p-1 w-full sm:w-auto self-start">
              <button
                type="button"
                onClick={() => setMode('fragmented')}
                className={`flex-1 sm:flex-none px-4 py-2.5 font-mono-tech text-[11px] uppercase tracking-[0.14em] transition-colors flex items-center justify-center gap-2 cursor-pointer ${
                  mode === 'fragmented'
                    ? 'bg-[#050A14] text-[#F5F4F0]'
                    : 'text-[#050A14]/70 hover:text-[#050A14]'
                }`}
              >
                <Mail className="w-3.5 h-3.5" />
                Fragmented Silos
              </button>
              <button
                type="button"
                onClick={() => setMode('connected')}
                className={`flex-1 sm:flex-none px-4 py-2.5 font-mono-tech text-[11px] uppercase tracking-[0.14em] transition-colors flex items-center justify-center gap-2 cursor-pointer ${
                  mode === 'connected'
                    ? 'bg-[#0052CC] text-white'
                    : 'text-[#050A14]/70 hover:text-[#050A14]'
                }`}
              >
                <Layers className="w-3.5 h-3.5" />
                With LogiConnect
              </button>
            </div>
          </div>
        </div>

        {/* Asymmetric Editorial Grid (NO bento grid, NO 3-col cards) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 border-b border-[#050A14]/20">
          {/* Left Schematic Visual Panel */}
          <div className="lg:col-span-5 py-10 lg:pr-10 lg:border-r border-[#050A14]/20 flex flex-col justify-between prob-animate">
            <div>
              <div className="font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#050A14]/55">
                ARCHITECTURE COMPARISON
              </div>
              <h3 className="font-display text-3xl sm:text-4xl font-bold uppercase mt-2">
                {mode === 'fragmented'
                  ? 'LINEAR EMAIL CHAINS BREAK AT EVERY HANDOFF'
                  : 'PARALLEL WORKSPACE SYNCS ALL FIVE PARTIES'}
              </h3>
            </div>

            {/* Clean Architectural SVG Diagram */}
            <div className="my-8 border border-[#050A14]/20 bg-white p-6">
              {mode === 'fragmented' ? (
                <svg viewBox="0 0 380 210" className="w-full h-auto" aria-label="Broken linear handoff chain">
                  {/* Chaotic back-and-forth lines */}
                  <path d="M40 50 Q 110 10, 180 50" stroke="#B62925" strokeWidth="1.5" strokeDasharray="4 4" fill="none" />
                  <path d="M180 50 Q 250 90, 320 50" stroke="#B62925" strokeWidth="1.5" strokeDasharray="4 4" fill="none" />
                  <path d="M40 155 Q 190 95, 320 155" stroke="#B62925" strokeWidth="1.5" strokeDasharray="3 3" fill="none" />
                  <line x1="80" y1="50" x2="80" y2="155" stroke="#050A14" strokeOpacity="0.25" strokeDasharray="2 3" />
                  <line x1="280" y1="50" x2="280" y2="155" stroke="#050A14" strokeOpacity="0.25" strokeDasharray="2 3" />

                  {[
                    { x: 20, y: 36, label: 'EXP' },
                    { x: 160, y: 36, label: 'FWD' },
                    { x: 300, y: 36, label: 'TRN' },
                    { x: 80, y: 140, label: 'CUS' },
                    { x: 260, y: 140, label: 'SHP' },
                  ].map((node) => (
                    <g key={node.label}>
                      <rect x={node.x} y={node.y} width="56" height="30" fill="#F5F4F0" stroke="#050A14" strokeWidth="1.5" />
                      <text x={node.x + 15} y={node.y + 19} fill="#050A14" fontSize="10" fontWeight="700" fontFamily="JetBrains Mono, monospace">
                        {node.label}
                      </text>
                    </g>
                  ))}

                  {/* Error badge */}
                  <rect x="128" y="88" width="124" height="24" fill="#B62925" />
                  <text x="140" y="104" fill="#FFFFFF" fontSize="9" fontWeight="600" fontFamily="JetBrains Mono, monospace">
                    SILOED ATTACHMENTS
                  </text>
                </svg>
              ) : (
                <svg viewBox="0 0 380 210" className="w-full h-auto" aria-label="Synchronized LogiConnect shared workspace hub">
                  {/* Direct spokes to central hub */}
                  {[
                    [48, 42],
                    [332, 42],
                    [48, 168],
                    [332, 168],
                    [190, 24],
                  ].map(([x, y], i) => (
                    <line
                      key={`spoke-${i}`}
                      x1="190"
                      y1="105"
                      x2={x}
                      y2={y}
                      stroke="#0052CC"
                      strokeWidth="2"
                    />
                  ))}

                  {/* Center Workspace Core */}
                  <rect x="124" y="84" width="132" height="42" fill="#050A14" stroke="#0052CC" strokeWidth="2" />
                  <text x="142" y="109" fill="#F5F4F0" fontSize="10" fontWeight="700" fontFamily="JetBrains Mono, monospace">
                    LC-8492 ROOM
                  </text>

                  {[
                    { x: 20, y: 28, label: 'EXP-01' },
                    { x: 162, y: 10, label: 'FWD-02' },
                    { x: 304, y: 28, label: 'TRN-03' },
                    { x: 20, y: 152, label: 'CUS-04' },
                    { x: 304, y: 152, label: 'SHP-05' },
                  ].map((node) => (
                    <g key={node.label}>
                      <rect x={node.x} y={node.y} width="56" height="28" fill="#0052CC" />
                      <text x={node.x + 9} y={node.y + 18} fill="#FFFFFF" fontSize="9.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
                        {node.label}
                      </text>
                    </g>
                  ))}
                </svg>
              )}
            </div>

            <div className="flex items-center gap-2 font-mono-tech text-xs">
              {mode === 'fragmented' ? (
                <>
                  <AlertCircle className="w-4 h-4 text-[#B62925]" />
                  <span className="text-[#B62925] font-semibold">STATUS: HIGH EXCEPTION &amp; DEMURRAGE RISK</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-4 h-4 text-[#0052CC]" />
                  <span className="text-[#0052CC] font-semibold">STATUS: SINGLE SOURCE OF SHIPMENT TRUTH</span>
                </>
              )}
            </div>
          </div>

          {/* Right Stacked Editorial Rows */}
          <div className="lg:col-span-7 divide-y divide-[#050A14]/15">
            {rows.map((item) => (
              <div
                key={item.code}
                className="py-7 lg:pl-10 flex flex-col sm:flex-row sm:items-baseline justify-between gap-4 prob-animate"
              >
                <div className="sm:w-1/2">
                  <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#050A14]/50">
                    {item.code}
                  </div>
                  <div
                    className={`font-display text-3xl sm:text-4xl font-bold uppercase mt-1 ${
                      mode === 'fragmented' ? 'text-[#050A14]' : 'text-[#0052CC]'
                    }`}
                  >
                    {item.metric}
                  </div>
                </div>
                <p className="sm:w-1/2 text-sm text-[#050A14]/75 leading-relaxed">
                  {item.detail}
                </p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
};
