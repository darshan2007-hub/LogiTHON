import React, { useEffect, useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

gsap.registerPlugin(ScrollTrigger);

const STEPS = [
  {
    num: '01',
    tag: 'INITIALIZATION',
    title: 'CREATE ONE SHARED SHIPMENT ROOM',
    desc: 'Every booking spins up a single persistent workspace indexed by container number, incoterm, and port corridor—replacing scattered email threads.',
    spec: 'ROOM ID: #LC-8492-RTM',
  },
  {
    num: '02',
    tag: 'ACCESS CONTROL',
    title: 'CONNECT FIVE STAKEHOLDERS BY ROLE',
    desc: 'Exporter, Freight Forwarder, Transporter, Customs Broker, and Shipping Line join the same room with strict field-level visibility.',
    spec: 'RBAC: 5 SCOPED PORTALS',
  },
  {
    num: '03',
    tag: 'EXECUTION ENGINE',
    title: 'MILESTONES UNLOCK DOCUMENTS AUTOMATICALLY',
    desc: 'Gate-In receipts, VGM weights, and customs packs unlock downstream workflows the instant upstream milestones are verified.',
    spec: 'GATE: MS-01 → MS-05',
  },
  {
    num: '04',
    tag: 'EXCEPTION GUARDRAILS',
    title: 'SURFACE BLOCKERS BEFORE DEMURRAGE HITS',
    desc: 'Berth shifts, missing chamber stamps, or hold flags notify only the accountable owner with SLA timers and immutable audit trails.',
    spec: 'AUDIT: ISO 27001 / DCSA',
  },
];

export const HowItWorks: React.FC = () => {
  const sectionRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const ctx = gsap.context(() => {
      gsap.from('.hiw-step', {
        y: 30,
        opacity: 0,
        duration: 0.7,
        stagger: 0.12,
        ease: 'power2.out',
        clearProps: 'transform',
        scrollTrigger: {
          trigger: sectionRef.current,
          start: 'top 75%',
          once: true,
        },
      });
    }, sectionRef);

    return () => ctx.revert();
  }, []);

  return (
    <section
      id="how-it-works"
      ref={sectionRef}
      className="relative bg-[#050A14] text-[#F5F4F0] py-20 sm:py-28 lg:py-32 border-t border-[#F5F4F0]/15 bg-grid-dark"
    >
      <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-12 border-b border-[#F5F4F0]/15">
          <div>
            <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#1D6FF2]">
              04 / OPERATING MECHANICS
            </span>
            <h2 className="font-display text-5xl sm:text-6xl lg:text-7xl font-extrabold uppercase leading-[0.88] mt-3">
              HOW LOGICONNECT
              <br />
              SYNCHRONIZES FREIGHT
            </h2>
          </div>
          <p className="text-sm sm:text-base text-[#F5F4F0]/65 max-w-md leading-relaxed">
            Built around physical logistics milestones rather than generic chat feeds—so every document and handoff arrives exactly when the next party needs it.
          </p>
        </div>

        {/* Architectural Horizontal 4-Step Rail (sharp hairline dividers, not SaaS cards) */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 border-b border-[#F5F4F0]/15">
          {STEPS.map((step, index) => (
            <div
              key={step.num}
              className={`hiw-step py-10 md:px-7 flex flex-col justify-between ${
                index < 3 ? 'lg:border-r border-[#F5F4F0]/15' : ''
              } ${index % 2 === 0 ? 'md:border-r lg:border-r' : ''} border-b md:border-b-0 border-[#F5F4F0]/15`}
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-display text-5xl font-extrabold text-[#0052CC]">
                    {step.num}
                  </span>
                  <span className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#F5F4F0]/45">
                    {step.tag}
                  </span>
                </div>

                <h3 className="font-display text-2xl sm:text-3xl font-bold uppercase leading-tight mt-6 text-[#F5F4F0]">
                  {step.title}
                </h3>

                <p className="text-sm text-[#F5F4F0]/70 mt-4 leading-relaxed">
                  {step.desc}
                </p>
              </div>

              <div className="mt-8 pt-4 border-t border-[#F5F4F0]/10 font-mono-tech text-[11px] uppercase tracking-[0.14em] text-[#1D6FF2]">
                {step.spec}
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
};
