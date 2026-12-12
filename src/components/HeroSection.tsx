import React, { useEffect, useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { ArrowDown, ArrowUpRight, Compass } from 'lucide-react';

gsap.registerPlugin(ScrollTrigger);

interface HeroSectionProps {
  onOpenPortal: (initialTab?: 'portal' | 'demo') => void;
}

export const HeroSection: React.FC<HeroSectionProps> = ({ onOpenPortal }) => {
  const heroRef = useRef<HTMLElement>(null);
  const bgRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const ctx = gsap.context(() => {
      // Smooth staggered entrance reveal
      gsap.from('.hero-reveal', {
        y: 36,
        opacity: 0,
        duration: 0.9,
        stagger: 0.1,
        ease: 'power3.out',
        clearProps: 'transform',
      });

      // Subtle parallax on port photography during scroll
      if (bgRef.current && heroRef.current) {
        gsap.to(bgRef.current, {
          yPercent: 18,
          scale: 1.06,
          ease: 'none',
          scrollTrigger: {
            trigger: heroRef.current,
            start: 'top top',
            end: 'bottom top',
            scrub: true,
          },
        });
      }
    }, heroRef);

    return () => ctx.revert();
  }, []);

  return (
    <section
      id="hero"
      ref={heroRef}
      className="relative min-h-[100svh] w-full overflow-hidden bg-[#050A14] flex flex-col justify-between pt-24 pb-8"
    >
      {/* Full-bleed aerial port photography with parallax */}
      <div
        ref={bgRef}
        className="absolute inset-0 z-0 will-change-transform"
      >
        <img
          src="/images/hero-port.jpg"
          alt="International deepwater container terminal with gantry cranes and cargo ship at twilight"
          className="w-full h-full object-cover object-center opacity-85"
        />
        {/* Editorial dark vignette for crisp typography legibility */}
        <div className="absolute inset-0 bg-gradient-to-r from-[#050A14]/95 via-[#050A14]/65 to-[#050A14]/25" />
        <div className="absolute inset-0 bg-gradient-to-t from-[#050A14] via-transparent to-[#050A14]/60" />
      </div>

      {/* Architectural coordinate grid overlay */}
      <div className="absolute inset-0 bg-grid-dark pointer-events-none z-[1]" />

      {/* Animated industrial telemetry SVG lines */}
      <svg
        className="absolute right-6 top-28 w-44 h-44 sm:w-64 sm:h-64 pointer-events-none z-[2] opacity-40 hidden md:block"
        viewBox="0 0 240 240"
        fill="none"
        aria-hidden="true"
      >
        <rect x="20" y="20" width="200" height="200" stroke="#F5F4F0" strokeOpacity="0.22" strokeDasharray="4 4" />
        <line x1="20" y1="80" x2="220" y2="80" stroke="#0052CC" strokeWidth="1" className="animate-pulse-line" />
        <line x1="150" y1="20" x2="150" y2="220" stroke="#F5F4F0" strokeOpacity="0.25" />
        <circle cx="150" cy="80" r="4" fill="#1D6FF2" />
        <text x="158" y="74" fill="#F5F4F0" fontSize="9" fontFamily="JetBrains Mono, monospace" opacity="0.8">
          31.2304° N
        </text>
        <text x="158" y="92" fill="#F5F4F0" fontSize="9" fontFamily="JetBrains Mono, monospace" opacity="0.6">
          121.4737° E
        </text>
      </svg>

      {/* Top Corridor Status Strip */}
      <div className="relative z-10 max-w-[1440px] w-full mx-auto px-5 sm:px-8 lg:px-12 pt-4">
        <div className="hero-reveal inline-flex flex-wrap items-center gap-3 border border-[#F5F4F0]/20 bg-[#050A14]/80 px-3.5 py-2">
          <Compass className="w-3.5 h-3.5 text-[#1D6FF2]" />
          <span className="font-mono-tech text-[10px] sm:text-xs uppercase tracking-[0.18em] text-[#F5F4F0]/85">
            DIGITAL LOGISTICS CONNECTIVITY PLATFORM
          </span>
          <span className="hidden sm:inline-block w-1 h-1 bg-[#F5F4F0]/35" />
          <span className="hidden sm:inline-block font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#1D6FF2]">
            ACTIVE CORRIDOR: CNSHA → NLRTM
          </span>
        </div>
      </div>

      {/* Main Editorial Hero Content */}
      <div
        ref={contentRef}
        className="relative z-10 max-w-[1440px] w-full mx-auto px-5 sm:px-8 lg:px-12 my-auto py-10"
      >
        <div className="max-w-4xl">
          <h1 className="hero-reveal font-display font-extrabold uppercase text-[#F5F4F0] text-[4.25rem] sm:text-[6.25rem] lg:text-[8.25rem] xl:text-[9.5rem] leading-[0.86] tracking-[-0.025em]">
            LOGISTICS.
            <br />
            <span className="text-[#F5F4F0] inline-flex items-baseline gap-4">
              CONNECTED.
              <span className="hidden sm:inline-block w-4 h-4 sm:w-6 sm:h-6 bg-[#0052CC] mb-2" />
            </span>
          </h1>

          <p className="hero-reveal mt-6 sm:mt-8 text-lg sm:text-2xl text-[#F5F4F0]/85 font-normal max-w-xl leading-snug">
            One shipment. Five stakeholders. One shared workspace.
          </p>

          <p className="hero-reveal mt-3 text-sm sm:text-base text-[#F5F4F0]/60 max-w-lg leading-relaxed">
            Eliminate fragmented email threads, blind carrier handoffs, and demurrage penalties by synchronizing exporters, forwarders, transporters, customs brokers, and shipping lines on a single operational timeline.
          </p>

          {/* Action Buttons */}
          <div className="hero-reveal mt-8 sm:mt-10 flex flex-wrap items-center gap-4">
            <button
              type="button"
              onClick={() => {
                document.querySelector('#platform')?.scrollIntoView({ behavior: 'smooth' });
              }}
              className="px-7 py-4 bg-[#F5F4F0] text-[#050A14] hover:bg-[#0052CC] hover:text-white font-mono-tech text-xs uppercase tracking-[0.18em] font-semibold transition-colors duration-200 flex items-center gap-2.5 cursor-pointer"
            >
              Explore Platform
              <ArrowDown className="w-4 h-4" />
            </button>

            <button
              type="button"
              onClick={() => onOpenPortal('portal')}
              className="px-7 py-4 bg-[#0052CC] text-white hover:bg-[#1D6FF2] border border-[#1D6FF2] font-mono-tech text-xs uppercase tracking-[0.18em] font-semibold transition-colors duration-200 flex items-center gap-2.5 cursor-pointer"
            >
              Access Portal
              <ArrowUpRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Bottom Telemetry Bar & Scroll Indicator */}
      <div className="relative z-10 max-w-[1440px] w-full mx-auto px-5 sm:px-8 lg:px-12 border-t border-[#F5F4F0]/15 pt-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="grid grid-cols-2 sm:flex sm:items-center gap-5 sm:gap-10">
            <div>
              <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/45">
                CONTAINER UNIT
              </div>
              <div className="font-mono-tech text-xs text-[#F5F4F0] mt-0.5">
                MSCU-482910-4 (40&apos; HC)
              </div>
            </div>
            <div>
              <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/45">
                CONNECTED PARTIES
              </div>
              <div className="font-mono-tech text-xs text-[#F5F4F0] mt-0.5">
                05 / 05 STAKEHOLDERS LIVE
              </div>
            </div>
            <div className="hidden md:block">
              <div className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#F5F4F0]/45">
                VESSEL ASSIGNMENT
              </div>
              <div className="font-mono-tech text-xs text-[#F5F4F0] mt-0.5">
                MV NORDIC HORIZON • V.048W
              </div>
            </div>
          </div>

          <a
            href="#journey"
            onClick={(e) => {
              e.preventDefault();
              document.querySelector('#journey')?.scrollIntoView({ behavior: 'smooth' });
            }}
            className="inline-flex items-center gap-3 font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#F5F4F0]/80 hover:text-white group"
          >
            <span>SCROLL TO TRACE SHIPMENT</span>
            <span className="w-7 h-7 border border-[#F5F4F0]/35 flex items-center justify-center group-hover:bg-[#0052CC] group-hover:border-[#0052CC] transition-colors">
              <ArrowDown className="w-3.5 h-3.5 animate-bounce" />
            </span>
          </a>
        </div>
      </div>
    </section>
  );
};
