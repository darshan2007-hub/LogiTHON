import React from 'react';
import { ArrowUp } from 'lucide-react';

interface FooterProps {
  onOpenPortal: (initialTab?: 'portal' | 'demo') => void;
}

export const Footer: React.FC<FooterProps> = ({ onOpenPortal }) => {
  const scrollTo = (selector: string) => {
    document.querySelector(selector)?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <footer className="bg-[#050A14] text-[#F5F4F0] border-t border-[#F5F4F0]/15 pt-16 pb-10">
      <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-10 pb-14 border-b border-[#F5F4F0]/15">
          <div className="md:col-span-5">
            <div className="font-display text-4xl sm:text-5xl font-extrabold uppercase tracking-wide">
              LOGICONNECT
            </div>
            <p className="text-sm text-[#F5F4F0]/65 mt-3 max-w-sm leading-relaxed">
              Digital Logistics Connectivity &amp; Collaboration Platform unifying exporters, freight forwarders, transporters, customs brokers, and shipping lines.
            </p>
            <div className="mt-6 inline-flex items-center gap-2 font-mono-tech text-[11px] text-emerald-400">
              <span className="w-2 h-2 bg-emerald-400 rounded-full animate-pulse" />
              ALL MARITIME &amp; CUSTOMS CORRIDORS OPERATIONAL
            </div>
          </div>

          <div className="md:col-span-3 space-y-3">
            <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#F5F4F0]/45">
              PLATFORM SECTIONS
            </div>
            <ul className="space-y-2 text-sm text-[#F5F4F0]/80">
              <li>
                <button type="button" onClick={() => scrollTo('#journey')} className="hover:text-[#1D6FF2] cursor-pointer">
                  Shipment Journey
                </button>
              </li>
              <li>
                <button type="button" onClick={() => scrollTo('#problem')} className="hover:text-[#1D6FF2] cursor-pointer">
                  Connectivity Problem
                </button>
              </li>
              <li>
                <button type="button" onClick={() => scrollTo('#stakeholders')} className="hover:text-[#1D6FF2] cursor-pointer">
                  Five Stakeholders
                </button>
              </li>
              <li>
                <button type="button" onClick={() => scrollTo('#platform')} className="hover:text-[#1D6FF2] cursor-pointer">
                  Workspace Previews
                </button>
              </li>
              <li>
                <button type="button" onClick={() => scrollTo('#workflow')} className="hover:text-[#1D6FF2] cursor-pointer">
                  Workflow Showcase
                </button>
              </li>
            </ul>
          </div>

          <div className="md:col-span-4 space-y-3">
            <div className="font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#F5F4F0]/45">
              PARTNER ACCESS &amp; STANDARDS
            </div>
            <p className="text-xs text-[#F5F4F0]/65 leading-relaxed">
              ISO 27001 Certified • DCSA Track &amp; Trace API • WCO Data Model v3.11 • Electronic Bill of Lading Ready
            </p>
            <div className="pt-2 flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => onOpenPortal('portal')}
                className="px-4 py-2 bg-[#0052CC] hover:bg-[#1D6FF2] text-white font-mono-tech text-[11px] uppercase tracking-[0.14em] cursor-pointer transition-colors"
              >
                Partner Portal
              </button>
              <button
                type="button"
                onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
                className="px-4 py-2 border border-[#F5F4F0]/25 hover:border-[#F5F4F0] font-mono-tech text-[11px] uppercase tracking-[0.14em] inline-flex items-center gap-1.5 cursor-pointer"
              >
                Top
                <ArrowUp className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        <div className="pt-6 flex flex-col sm:flex-row items-center justify-between gap-4 font-mono-tech text-[11px] text-[#F5F4F0]/45">
          <span>© 2026 LOGICONNECT TECHNOLOGIES. ALL RIGHTS RESERVED.</span>
          <span>ONE SHIPMENT. FIVE STAKEHOLDERS. ONE SHARED WORKSPACE.</span>
        </div>
      </div>
    </footer>
  );
};
