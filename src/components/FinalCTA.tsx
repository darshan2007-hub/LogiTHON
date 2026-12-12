import React from 'react';
import { ContainerShipTopSVG } from './JourneyAssets';
import { ArrowUpRight, ShieldCheck, Globe } from 'lucide-react';

interface FinalCTAProps {
  onOpenPortal: (initialTab?: 'portal' | 'demo') => void;
}

export const FinalCTA: React.FC<FinalCTAProps> = ({ onOpenPortal }) => {
  return (
    <section className="relative min-h-[82vh] w-full overflow-hidden bg-[#051329] text-[#F5F4F0] flex flex-col justify-between py-20 sm:py-24 border-t border-[#F5F4F0]/15">
      {/* Real deep Prussian ocean background */}
      <img
        src="/images/ocean-surface.jpg"
        alt="Deep blue open ocean texture"
        className="absolute inset-0 w-full h-full object-cover opacity-85"
      />
      <div className="absolute inset-0 bg-gradient-to-b from-[#050A14]/70 via-[#051329]/45 to-[#050A14]/90" />

      {/* Centered Top-Down Vessel Silhouette (echoing video's final scene) */}
      <div className="absolute inset-0 flex items-center justify-center pointer-events-none opacity-45 sm:opacity-65">
        <div className="relative w-24 sm:w-32">
          <div className="absolute -top-12 left-1/2 -translate-x-1/2 w-20 h-28 bg-gradient-to-t from-white/25 to-transparent blur-md animate-wake" />
          <ContainerShipTopSVG className="w-full h-auto" />
        </div>
      </div>

      {/* Top Left & Top Right Editorial Pillars (echoing video frame 00:12) */}
      <div className="relative z-10 max-w-[1440px] w-full mx-auto px-5 sm:px-8 lg:px-12 grid grid-cols-1 md:grid-cols-2 gap-8">
        <div className="max-w-sm border-t border-[#F5F4F0]/30 pt-4">
          <div className="flex items-center gap-2 font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#60A5FA]">
            <ShieldCheck className="w-4 h-4" />
            COMPLIANCE WITHOUT COMPROMISE
          </div>
          <p className="text-xs sm:text-sm text-[#F5F4F0]/75 mt-2 leading-relaxed">
            Built around DCSA eBL standards, ISO 27001 role isolation, and WCO customs data models from factory floor to destination discharge.
          </p>
        </div>

        <div className="max-w-sm md:ml-auto md:text-right border-t border-[#F5F4F0]/30 pt-4">
          <div className="flex items-center md:justify-end gap-2 font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#60A5FA]">
            <Globe className="w-4 h-4" />
            FIVE STAKEHOLDERS. ZERO SILOS.
          </div>
          <p className="text-xs sm:text-sm text-[#F5F4F0]/75 mt-2 leading-relaxed">
            Onboard your exporters, forwarders, hauliers, customs brokers, and ocean carriers into one unified shipment room in under 48 hours.
          </p>
        </div>
      </div>

      {/* Center Display CTA */}
      <div className="relative z-10 max-w-[1440px] w-full mx-auto px-5 sm:px-8 lg:px-12 text-center my-auto py-16">
        <span className="font-mono-tech text-xs uppercase tracking-[0.22em] text-[#60A5FA]">
          08 / DEPLOY LOGICONNECT
        </span>
        <h2 className="font-display font-extrabold uppercase text-5xl sm:text-7xl lg:text-8xl leading-[0.88] mt-3 text-[#F5F4F0]">
          READY TO CONNECT
          <br />
          EVERY SHIPMENT?
        </h2>

        <div className="mt-9 flex flex-wrap items-center justify-center gap-4">
          <button
            type="button"
            onClick={() => onOpenPortal('portal')}
            className="px-8 py-4 bg-[#F5F4F0] text-[#050A14] hover:bg-[#0052CC] hover:text-white font-mono-tech text-xs uppercase tracking-[0.18em] font-semibold transition-colors flex items-center gap-2 cursor-pointer"
          >
            Access Partner Portal
            <ArrowUpRight className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => onOpenPortal('demo')}
            className="px-8 py-4 bg-[#0052CC] text-white hover:bg-[#1D6FF2] border border-[#1D6FF2] font-mono-tech text-xs uppercase tracking-[0.18em] font-semibold transition-colors cursor-pointer"
          >
            Request Corridor Walkthrough
          </button>
        </div>
      </div>

      <div className="relative z-10 max-w-[1440px] w-full mx-auto px-5 sm:px-8 lg:px-12 flex items-center justify-between font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#F5F4F0]/55">
        <span>CORRIDOR: ASIA — EUROPE — AMERICAS</span>
        <span>UPTIME: 99.98% OPERATIONAL SLA</span>
      </div>
    </section>
  );
};
