import React, { useEffect, useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import {
  ActiveContainerSVG,
  ContainerShipTopSVG,
  ContainerStackSVG,
  ReachStackerSVG,
  SemiTruckSideSVG,
  SemiTruckTopSVG,
} from './JourneyAssets';
import { STAKEHOLDERS } from '../data/shipmentData';
import {
  Anchor,
  ArrowDown,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  FileCheck2,
  Globe2,
  PackageCheck,
  Plane,
  ShieldCheck,
  Ship,
  Truck,
  Warehouse,
} from 'lucide-react';

gsap.registerPlugin(ScrollTrigger);

const STAGE_ICONS = [
  Warehouse,
  FileCheck2,
  Truck,
  CheckCircle2,
  Ship,
  Warehouse,
  Plane,
  ShieldCheck,
  Globe2,
  PackageCheck,
];

interface LogisticsJourneyProps {
  onShipComplete: () => void;
}

export const LogisticsJourney: React.FC<LogisticsJourneyProps> = ({
  onShipComplete,
}) => {
  const desktopContainerRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const completedRef = useRef(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    completedRef.current = false;
    const mm = gsap.matchMedia();

    mm.add('(min-width: 1024px)', () => {
      if (!desktopContainerRef.current || !stageRef.current) return;

      const tl = gsap.timeline({
        scrollTrigger: {
          trigger: desktopContainerRef.current,
          start: 'top top',
          end: 'bottom bottom',
          scrub: 0.9,
          pin: stageRef.current,
          anticipatePin: 1,
          onUpdate: (self) => {
            if (self.progress >= 0.985 && self.direction === 1 && !completedRef.current) {
              completedRef.current = true;
              timerRef.current = window.setTimeout(() => {
                onShipComplete();
              }, 700);
            } else if (self.progress < 0.95 && completedRef.current) {
              completedRef.current = false;
              if (timerRef.current) {
                window.clearTimeout(timerRef.current);
                timerRef.current = null;
              }
            }
          },
        },
      });

      // --- PHASE 1: LOGICONNECT OPENING YARD LIFT & TRUCK LOAD (0.0 -> 3.0) ---
      tl.set('.lj-phase-1', { autoAlpha: 1 })
        .set('.lj-phase-2', { autoAlpha: 0 })
        .set('.lj-phase-3', { autoAlpha: 0 })
        .set('.lj-phase-4', { autoAlpha: 0 });

      tl.to(
        '.lj-stack',
        { x: 140, y: 120, scale: 0.55, autoAlpha: 0, duration: 1.1, ease: 'power2.inOut' },
        0.2
      )
        .to(
          '.lj-crane',
          { x: -160, autoAlpha: 0, duration: 1.0, ease: 'power2.in' },
          0.35
        )
        .to(
          '.lj-active-box',
          { x: -95, y: -35, scale: 1.08, duration: 0.9, ease: 'power2.out' },
          0.2
        )
        .fromTo(
          '.lj-truck-entry',
          { x: -340, autoAlpha: 0 },
          { x: 0, autoAlpha: 1, duration: 1.0, ease: 'power2.out' },
          0.6
        )
        .to(
          '.lj-active-box',
          { x: -82, y: 42, scale: 1.05, duration: 0.7, ease: 'power3.inOut' },
          1.35
        )
        .to('.lj-phase1-caption', { autoAlpha: 0, y: -15, duration: 0.4 }, 1.8)
        .to('.lj-phase-1', { autoAlpha: 0, duration: 0.45 }, 2.2);

      // --- PHASE 2: HORIZONTAL HIGHWAY & 5-STAKEHOLDER TRACK (2.2 -> 6.0) ---
      tl.to('.lj-phase-2', { autoAlpha: 1, duration: 0.4 }, 2.2)
        .fromTo(
          '.lj-watermark',
          { xPercent: 18 },
          { xPercent: -35, duration: 3.6, ease: 'none' },
          2.3
        )
        .fromTo(
          '.lj-highway-truck',
          { xPercent: -35 },
          { xPercent: 48, duration: 3.6, ease: 'none' },
          2.3
        )
        .fromTo(
          '.lj-cards-track',
          { xPercent: 4 },
          { xPercent: -56, duration: 3.6, ease: 'none' },
          2.3
        )
        .to('.lj-phase-2', { autoAlpha: 0, duration: 0.45 }, 5.75);

      // --- PHASE 3: TOP-DOWN HIGHWAY SPLIT-SCREEN & PEEL (5.8 -> 8.2) ---
      tl.to('.lj-phase-3', { autoAlpha: 1, duration: 0.4 }, 5.8)
        .fromTo(
          '.lj-top-truck',
          { yPercent: -120 },
          { yPercent: 115, duration: 1.9, ease: 'none' },
          6.0
        )
        .to('.lj-split-left', { xPercent: -102, duration: 1.1, ease: 'power3.inOut' }, 7.2)
        .to('.lj-split-right', { xPercent: 102, duration: 1.1, ease: 'power3.inOut' }, 7.2)
        .to('.lj-center-road', { autoAlpha: 0, duration: 0.6 }, 7.3)
        .to('.lj-phase-3', { autoAlpha: 0, duration: 0.3 }, 8.1);

      // --- PHASE 4: TOP-DOWN CARGO SHIP OCEAN ZOOM-OUT (7.3 -> 10.5) ---
      tl.to('.lj-phase-4', { autoAlpha: 1, duration: 0.6 }, 7.3)
        .fromTo(
          '.lj-ship-wrap',
          { scale: 2.35, yPercent: 18 },
          { scale: 0.66, yPercent: 0, duration: 2.6, ease: 'power2.out' },
          7.6
        )
        .fromTo(
          '.lj-ocean-overlay',
          { autoAlpha: 0, y: 24 },
          { autoAlpha: 1, y: 0, duration: 0.9, ease: 'power2.out' },
          9.2
        );
    }, desktopContainerRef);

    return () => {
      if (timerRef.current) {
        window.clearTimeout(timerRef.current);
      }
      mm.revert();
    };
  }, [onShipComplete]);

  return (
    <section id="journey" className="relative bg-[#F5F4F0] text-[#050A14]">
      {/* =========================================================
          DESKTOP CINEMATIC SCROLL-SCRUBBED STAGE (lg+)
      ========================================================= */}
      <div ref={desktopContainerRef} className="hidden lg:block relative h-[480vh]">
        <div
          ref={stageRef}
          className="relative w-full h-screen overflow-hidden bg-[#F5F4F0]"
        >
          {/* PHASE 1: LOGICONNECT OPENING YARD REACH STACKER -> TRUCK LOAD */}
          <div className="lj-phase-1 absolute inset-0 flex flex-col justify-between px-12 pt-20 pb-8 bg-grid-light">
            {/* Editorial LOGICONNECT Opening Header */}
            <div className="lj-phase1-caption max-w-[1440px] w-full mx-auto flex items-start justify-between gap-8 pt-2">
              <div>
                <div className="inline-flex items-center gap-2.5 border border-[#050A14]/20 bg-white px-3 py-1.5">
                  <span className="w-2 h-2 bg-[#0052CC]" />
                  <span className="font-mono-tech text-[10px] uppercase tracking-[0.2em] text-[#050A14] font-semibold">
                    LOGICONNECT • DIGITAL LOGISTICS CONNECTIVITY
                  </span>
                </div>

                <h1 className="font-display text-6xl xl:text-7xl font-extrabold uppercase leading-[0.86] mt-3 text-[#050A14]">
                  LOGISTICS.{' '}
                  <span className="text-[#0052CC]">CONNECTED.</span>
                </h1>
                <p className="text-base xl:text-lg text-[#050A14]/75 mt-2 max-w-xl">
                  One shipment. Five stakeholders. One shared workspace.
                </p>
              </div>

              <div className="border border-[#050A14]/20 bg-white px-5 py-4 max-w-xs">
                <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#0052CC] font-semibold">
                  ACTIVE CONTAINER: MSCU-482910-4
                </div>
                <p className="text-xs text-[#050A14]/75 mt-1.5 leading-relaxed">
                  Scroll down to trace the shipment from yard lift through ocean arrival—then sign in to your stakeholder portal.
                </p>
              </div>
            </div>

            {/* Mechanical Yard Composition */}
            <div className="relative max-w-[1320px] w-full mx-auto h-[410px] flex items-end justify-center">
              {/* Reach Stacker */}
              <div className="lj-crane absolute left-[8%] bottom-[42px] w-[380px] z-10">
                <ReachStackerSVG className="w-full h-auto" />
              </div>

              {/* Active White Container being lifted & dropped */}
              <div className="lj-active-box absolute left-[41%] bottom-[205px] w-[315px] z-20">
                <ActiveContainerSVG className="w-full h-auto drop-shadow-md" />
              </div>

              {/* Right Container Stack */}
              <div className="lj-stack absolute right-[6%] bottom-[38px] w-[360px] z-10">
                <ContainerStackSVG className="w-full h-auto" />
              </div>

              {/* Waiting Semi Truck */}
              <div className="lj-truck-entry absolute left-[24%] bottom-[22px] w-[525px] z-10">
                <SemiTruckSideSVG className="w-full h-auto" withContainer={false} />
              </div>

              {/* Yard Ground Line */}
              <div className="absolute bottom-[20px] left-0 right-0 h-[2px] bg-[#050A14]/25" />
            </div>

            {/* Bottom Stakeholder & Scroll Prompt Strip */}
            <div className="max-w-[1440px] w-full mx-auto flex items-center justify-between border-t border-[#050A14]/15 pt-3.5 font-mono-tech text-[11px] uppercase tracking-[0.14em] text-[#050A14]/70">
              <div className="flex items-center gap-4">
                <span>01 EXPORTER</span>
                <ArrowRight className="w-3.5 h-3.5 text-[#0052CC]" />
                <span>02 FORWARDER</span>
                <ArrowRight className="w-3.5 h-3.5 text-[#0052CC]" />
                <span>03 TRANSPORTER</span>
                <ArrowRight className="w-3.5 h-3.5 text-[#0052CC]" />
                <span>04 CUSTOMS</span>
                <ArrowRight className="w-3.5 h-3.5 text-[#0052CC]" />
                <span>05 SHIPPING LINE</span>
              </div>

              <span className="inline-flex items-center gap-2 text-[#0052CC] font-semibold">
                SCROLL TO TRACE SHIPMENT
                <ArrowDown className="w-3.5 h-3.5 animate-bounce" />
              </span>
            </div>
          </div>

          {/* PHASE 2: SPLIT HORIZON HIGHWAY + DARK NAVY HORIZONTAL CARDS */}
          <div className="lj-phase-2 absolute inset-0 flex flex-col opacity-0 pointer-events-none">
            <div className="relative h-[44%] bg-[#EAE8E0] overflow-hidden flex items-end border-b-4 border-[#1E293B]">
              <div className="lj-watermark absolute top-16 left-0 whitespace-nowrap select-none pointer-events-none">
                <span className="font-display font-extrabold text-[11rem] xl:text-[13rem] uppercase tracking-tight text-[#050A14]/[0.06] leading-none">
                  LOGICONNECT • FIVE STAKEHOLDERS •
                </span>
              </div>

              <div className="relative z-10 w-full flex justify-center pb-4">
                <div className="lj-highway-truck w-[520px]">
                  <SemiTruckSideSVG className="w-full h-auto" withContainer={true} />
                </div>
              </div>
              <div className="absolute bottom-0 left-0 right-0 h-5 bg-[#1E293B]" />
            </div>

            <div className="relative h-[56%] bg-[#050A14] text-[#F5F4F0] px-12 py-10 flex flex-col justify-between overflow-hidden">
              <div className="flex items-end justify-between max-w-[1440px] w-full mx-auto">
                <div>
                  <span className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#1D6FF2]">
                    LOGICONNECT MULTIMODAL WORKSPACE
                  </span>
                  <h2 className="font-display text-4xl xl:text-5xl font-bold uppercase mt-1">
                    EVERY STAKEHOLDER ON THE SAME CLOCK
                  </h2>
                </div>
                <span className="font-mono-tech text-xs text-[#F5F4F0]/50">
                  SHIPMENT #LC-8492-RTM • LIVE TELEMETRY
                </span>
              </div>

              <div className="lj-cards-track flex items-stretch gap-6 w-max my-auto pl-6">
                {STAKEHOLDERS.slice(0, 5).map((s, idx) => {
                  const Icon = STAGE_ICONS[idx] ?? Anchor;
                  return (
                    <div
                      key={s.id}
                      className="w-[340px] xl:w-[370px] border border-[#F5F4F0]/15 bg-[#0B1324] p-6 flex flex-col justify-between shrink-0"
                    >
                      <div>
                        <div className="flex items-center justify-between border-b border-[#F5F4F0]/10 pb-3">
                          <span className="font-mono-tech text-xs font-semibold text-[#1D6FF2]">
                            STAGE {s.index}
                          </span>
                          <Icon className="w-5 h-5 text-[#F5F4F0]/75" />
                        </div>
                        <h3 className="font-display text-3xl font-bold uppercase mt-4 tracking-wide">
                          {s.shortName}
                        </h3>
                        <div className="font-mono-tech text-[11px] text-[#F5F4F0]/55 mt-0.5">
                          {s.company}
                        </div>
                        <p className="text-xs text-[#F5F4F0]/75 mt-3 leading-relaxed">
                          {s.roleSummary}
                        </p>
                      </div>
                      <div className="mt-5 pt-3 border-t border-[#F5F4F0]/10 flex items-center justify-between font-mono-tech text-[10px] uppercase text-[#F5F4F0]/65">
                        <span>MILESTONE:</span>
                        <span className="text-[#F5F4F0] font-semibold">{s.primaryMilestone}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* PHASE 3: TOP-DOWN HIGHWAY SPLIT-SCREEN & PEEL */}
          <div className="lj-phase-3 absolute inset-0 opacity-0 pointer-events-none">
            <div className="lj-split-left absolute top-0 bottom-0 left-0 w-[calc(50%-58px)] bg-[#F5F4F0] z-20 p-14 flex flex-col justify-between border-r border-[#050A14]/15">
              <div className="pt-14">
                <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#0052CC]">
                  LOGICONNECT CORRIDOR SYNC
                </span>
                <h2 className="font-display text-6xl xl:text-7xl font-extrabold uppercase leading-[0.88] text-[#050A14] mt-3">
                  RELIABILITY
                  <br />
                  AT EVERY
                  <br />
                  MILESTONE
                </h2>
              </div>
              <p className="text-sm xl:text-base text-[#050A14]/75 max-w-sm leading-relaxed border-l-2 border-[#0052CC] pl-4">
                When the transporter gates in at Yangshan Terminal, LogiConnect automatically unlocks the commercial document pack for the Customs Broker—no email chains required.
              </p>
            </div>

            <div className="lj-center-road absolute top-0 bottom-0 left-1/2 -translate-x-1/2 w-[116px] bg-[#0B0F17] z-20 flex justify-center overflow-hidden">
              <div className="w-[2px] h-full border-l-2 border-dashed border-[#F5F4F0]/35" />
              <div className="lj-top-truck absolute top-1/2 -translate-y-1/2 w-[66px]">
                <SemiTruckTopSVG className="w-full h-auto" />
              </div>
            </div>

            <div className="lj-split-right absolute top-0 bottom-0 right-0 w-[calc(50%-58px)] bg-[#F5F4F0] z-20 p-14 flex flex-col justify-between border-l border-[#050A14]/15">
              <div className="pt-14 max-w-sm ml-auto text-right">
                <span className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#050A14]/55">
                  MILESTONE GATE MS-03 → MS-04
                </span>
                <h3 className="font-display text-3xl xl:text-4xl font-bold uppercase text-[#050A14] mt-2">
                  REAL-TIME HANDOFF TRACKING
                </h3>
                <p className="text-sm text-[#050A14]/70 mt-3 leading-relaxed">
                  Track every container seal check, customs pre-filing, and berth window across five independent companies simultaneously.
                </p>
              </div>
              <div className="ml-auto font-mono-tech text-xs uppercase tracking-[0.16em] text-[#0052CC]">
                NEXT LEG: OCEAN VESSEL → PARTNER LOGIN →
              </div>
            </div>
          </div>

          {/* PHASE 4: TOP-DOWN CARGO SHIP OCEAN ZOOM-OUT -> PROCEED TO LOGIN */}
          <div className="lj-phase-4 absolute inset-0 bg-[#051329] opacity-0 overflow-hidden">
            <img
              src="/images/ocean-surface.jpg"
              alt="Deep blue ocean water surface from above"
              className="absolute inset-0 w-full h-full object-cover opacity-90"
            />
            <div className="absolute inset-0 bg-[#050A14]/35" />

            <div className="lj-ship-wrap absolute inset-0 flex items-center justify-center will-change-transform pointer-events-none">
              <div className="relative w-[270px] flex items-center justify-center">
                <div className="absolute -top-24 left-1/2 -translate-x-1/2 w-56 h-48 bg-gradient-to-t from-white/20 to-transparent blur-md animate-wake pointer-events-none" />
                <ContainerShipTopSVG className="w-full h-auto relative z-10 drop-shadow-2xl" />
              </div>
            </div>

            {/* Ocean Overlays + Login Transition Button */}
            <div className="lj-ocean-overlay absolute inset-0 z-20 max-w-[1440px] mx-auto px-12 pt-24 pb-12 flex flex-col justify-between pointer-events-none">
              <div className="flex items-start justify-between">
                <div className="max-w-xs border-t border-[#F5F4F0]/35 pt-3">
                  <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#60A5FA]">
                    COMPLIANCE WITHOUT COMPROMISE
                  </div>
                  <p className="text-xs text-[#F5F4F0]/80 mt-1.5 leading-relaxed">
                    Every electronic Bill of Lading, VGM, and EU customs declaration stays version-locked and audit-ready.
                  </p>
                </div>

                <div className="max-w-xs border-t border-[#F5F4F0]/35 pt-3 text-right">
                  <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#60A5FA]">
                    SHIPMENT ARRIVAL READY
                  </div>
                  <p className="text-xs text-[#F5F4F0]/80 mt-1.5 leading-relaxed">
                    MV Nordic Horizon synced across all five stakeholders. Enter the Partner Login to manage this shipment.
                  </p>
                </div>
              </div>

              <div className="flex items-end justify-between border-t border-[#F5F4F0]/25 pt-5">
                <div className="flex items-center gap-3">
                  <Anchor className="w-5 h-5 text-[#60A5FA]" />
                  <div>
                    <span className="font-display text-3xl uppercase tracking-wide text-[#F5F4F0] block leading-none">
                      MV NORDIC HORIZON — 5/5 PARTIES CONNECTED
                    </span>
                    <span className="font-mono-tech text-[10px] text-emerald-400 uppercase tracking-[0.16em]">
                      ● CONTINUING TO PARTNER LOGIN...
                    </span>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={onShipComplete}
                  className="pointer-events-auto px-6 py-3.5 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-xs uppercase tracking-[0.16em] font-semibold flex items-center gap-2 cursor-pointer shadow-xl border border-white/20 transition-colors"
                >
                  Proceed to Login Page
                  <ArrowUpRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* =========================================================
          TABLET & MOBILE RESPONSIVE JOURNEY (< lg)
      ========================================================= */}
      <div className="lg:hidden pt-24 pb-16 px-5 sm:px-8 bg-[#F5F4F0] text-[#050A14]">
        <div className="max-w-3xl mx-auto">
          <div className="inline-flex items-center gap-2 border border-[#050A14]/20 bg-white px-3 py-1">
            <span className="w-2 h-2 bg-[#0052CC]" />
            <span className="font-mono-tech text-[10px] uppercase tracking-[0.18em] font-semibold">
              LOGICONNECT
            </span>
          </div>
          <h1 className="font-display text-5xl sm:text-6xl font-extrabold uppercase leading-[0.88] mt-3">
            LOGISTICS. <span className="text-[#0052CC]">CONNECTED.</span>
          </h1>
          <p className="text-sm sm:text-base text-[#050A14]/75 mt-3">
            One shipment. Five stakeholders. One shared workspace.
          </p>

          {/* Reach Stacker + Truck Visual */}
          <div className="mt-7 border border-[#050A14]/15 bg-[#EBE9E1] p-4 sm:p-6">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-end">
              <ReachStackerSVG className="w-full max-w-[260px] mx-auto h-auto" />
              <ContainerStackSVG className="w-full max-w-[240px] mx-auto h-auto" />
            </div>
            <div className="mt-4 pt-4 border-t border-[#050A14]/15">
              <SemiTruckSideSVG className="w-full max-w-md mx-auto h-auto" withContainer={true} />
            </div>
          </div>

          {/* Stakeholder Sequential Rail */}
          <div className="mt-8 space-y-4">
            {STAKEHOLDERS.map((s, idx) => {
              const Icon = STAGE_ICONS[idx] ?? Anchor;
              return (
                <div
                  key={s.id}
                  className="border border-[#050A14]/20 bg-white p-5 flex flex-col gap-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tech text-xs font-semibold text-[#0052CC]">
                      {s.index} / {s.shortName}
                    </span>
                    <Icon className="w-4 h-4 text-[#050A14]/70" />
                  </div>
                  <div className="text-xs font-mono-tech text-[#050A14]/55">{s.company}</div>
                  <p className="text-sm text-[#050A14]/80 leading-relaxed">{s.roleSummary}</p>
                  <div className="pt-2 border-t border-[#050A14]/10 flex items-center justify-between font-mono-tech text-[10px] uppercase">
                    <span className="text-[#050A14]/55">HANDOFF: {s.handoffTo}</span>
                    <span className="text-[#0052CC] font-semibold">{s.primaryMilestone}</span>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Ocean Ship Arrival -> Login Transition */}
          <div className="mt-8 relative overflow-hidden bg-[#051329] text-[#F5F4F0] p-6 border border-[#050A14]">
            <img
              src="/images/ocean-surface.jpg"
              alt="Ocean surface"
              className="absolute inset-0 w-full h-full object-cover opacity-75"
            />
            <div className="relative z-10 flex flex-col items-center text-center gap-4">
              <div className="w-24">
                <ContainerShipTopSVG className="w-full h-auto" />
              </div>
              <div className="font-display text-3xl uppercase font-bold">
                SHIPMENT AT SEA — READY FOR PARTNER LOGIN
              </div>
              <button
                type="button"
                onClick={onShipComplete}
                className="w-full sm:w-auto px-6 py-3.5 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-xs uppercase tracking-[0.16em] font-semibold flex items-center justify-center gap-2 cursor-pointer"
              >
                Continue to Login Page
                <ArrowUpRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
