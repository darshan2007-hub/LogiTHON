import React, { useState } from 'react';
import { Menu, X, ArrowUpRight, RotateCcw, LogOut } from 'lucide-react';
import { STAKEHOLDERS, StakeholderId } from '../data/shipmentData';

interface NavbarProps {
  mode: 'intro' | 'workspace';
  activeRole?: StakeholderId;
  onGoToLogin: () => void;
  onReplayIntro: () => void;
}

const WORKSPACE_LINKS = [
  { label: 'Problem', href: '#problem' },
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'Stakeholders', href: '#stakeholders' },
  { label: 'Platform', href: '#platform' },
  { label: 'Workflow', href: '#workflow' },
];

export const Navbar: React.FC<NavbarProps> = ({
  mode,
  activeRole,
  onGoToLogin,
  onReplayIntro,
}) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const roleObj = STAKEHOLDERS.find((s) => s.id === activeRole);
  const isIntro = mode === 'intro';

  const handleLinkClick = (e: React.MouseEvent<HTMLAnchorElement>, href: string) => {
    e.preventDefault();
    setMobileOpen(false);
    document.querySelector(href)?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <>
      <header
        className={`fixed top-0 left-0 right-0 z-50 transition-colors duration-300 border-b ${
          isIntro
            ? 'bg-[#F5F4F0]/90 border-[#050A14]/12 text-[#050A14] backdrop-blur-sm'
            : 'bg-[#050A14]/95 border-[#F5F4F0]/15 text-[#F5F4F0] backdrop-blur-sm'
        }`}
      >
        <div className="max-w-[1440px] mx-auto px-5 sm:px-8 lg:px-12 h-16 flex items-center justify-between">
          <button
            type="button"
            onClick={onReplayIntro}
            className="flex items-center gap-3 text-left cursor-pointer"
          >
            <div className="w-8 h-8 bg-[#0052CC] flex items-center justify-center">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="2" y="5" width="20" height="14" stroke="#F5F4F0" strokeWidth="1.75" />
                <line x1="7" y1="5" x2="7" y2="19" stroke="#F5F4F0" strokeWidth="1.4" />
                <line x1="12" y1="5" x2="12" y2="19" stroke="#F5F4F0" strokeWidth="1.4" />
                <line x1="17" y1="5" x2="17" y2="19" stroke="#F5F4F0" strokeWidth="1.4" />
              </svg>
            </div>
            <div className="flex flex-col">
              <span className="font-display text-xl sm:text-2xl font-bold tracking-wider leading-none uppercase">
                LOGICONNECT
              </span>
              <span
                className={`font-mono-tech text-[9px] tracking-[0.2em] uppercase hidden sm:block ${
                  isIntro ? 'text-[#050A14]/55' : 'text-[#F5F4F0]/55'
                }`}
              >
                {roleObj ? `${roleObj.shortName} PORTAL • #LC-8492-RTM` : 'CNSHA — NLRTM CORRIDOR'}
              </span>
            </div>
          </button>

          {isIntro ? (
            <div className="hidden md:flex items-center gap-4 font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#050A14]/65">
              <span>01 EXPORTER</span>
              <span className="text-[#0052CC]">→</span>
              <span>02 FORWARDER</span>
              <span className="text-[#0052CC]">→</span>
              <span>03 TRANSPORTER</span>
              <span className="text-[#0052CC]">→</span>
              <span>04 CUSTOMS</span>
              <span className="text-[#0052CC]">→</span>
              <span>05 SHIPPING LINE</span>
            </div>
          ) : (
            <nav className="hidden lg:flex items-center gap-7" aria-label="Workspace navigation">
              {WORKSPACE_LINKS.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  onClick={(e) => handleLinkClick(e, link.href)}
                  className="font-mono-tech text-xs uppercase tracking-[0.15em] text-[#F5F4F0]/75 hover:text-white transition-colors"
                >
                  {link.label}
                </a>
              ))}
            </nav>
          )}

          <div className="hidden sm:flex items-center gap-3">
            {isIntro ? (
              <button
                type="button"
                onClick={onGoToLogin}
                className="px-4 py-2 font-mono-tech text-[11px] uppercase tracking-[0.14em] bg-[#0052CC] text-white hover:bg-[#1D6FF2] transition-colors flex items-center gap-1.5 cursor-pointer"
              >
                Partner Login
                <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={onReplayIntro}
                  className="px-3.5 py-2 font-mono-tech text-[11px] uppercase tracking-[0.14em] border border-[#F5F4F0]/25 text-[#F5F4F0]/85 hover:border-white flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Replay Intro
                </button>
                <button
                  type="button"
                  onClick={onGoToLogin}
                  className="px-3.5 py-2 font-mono-tech text-[11px] uppercase tracking-[0.14em] bg-[#0052CC] text-white hover:bg-[#1D6FF2] flex items-center gap-1.5 cursor-pointer"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  Switch Role / Logout
                </button>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileOpen((prev) => !prev)}
            className={`sm:hidden p-2 border ${
              isIntro ? 'border-[#050A14]/25 text-[#050A14]' : 'border-[#F5F4F0]/25 text-[#F5F4F0]'
            }`}
            aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          >
            {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>

        {mobileOpen && (
          <div
            className={`sm:hidden px-5 py-5 space-y-4 border-t ${
              isIntro
                ? 'bg-[#F5F4F0] border-[#050A14]/15 text-[#050A14]'
                : 'bg-[#050A14] border-[#F5F4F0]/15 text-[#F5F4F0]'
            }`}
          >
            {!isIntro && (
              <nav className="flex flex-col space-y-2.5">
                {WORKSPACE_LINKS.map((link) => (
                  <a
                    key={link.href}
                    href={link.href}
                    onClick={(e) => handleLinkClick(e, link.href)}
                    className="font-display text-2xl uppercase py-1 border-b border-[#F5F4F0]/10"
                  >
                    {link.label}
                  </a>
                ))}
              </nav>
            )}
            <div className="flex flex-col gap-2.5">
              {!isIntro && (
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    onReplayIntro();
                  }}
                  className="w-full py-3 font-mono-tech text-xs uppercase border border-[#F5F4F0]/25"
                >
                  Replay Intro Journey
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  onGoToLogin();
                }}
                className="w-full py-3 font-mono-tech text-xs uppercase bg-[#0052CC] text-white"
              >
                {isIntro ? 'Partner Login' : 'Switch Role / Logout'}
              </button>
            </div>
          </div>
        )}
      </header>

      <button
        type="button"
        onClick={onGoToLogin}
        className="hidden md:flex fixed right-0 top-1/2 -translate-y-1/2 z-40 bg-[#0052CC] hover:bg-[#1D6FF2] text-white px-2.5 py-4 flex-col items-center gap-2 border-l border-t border-b border-white/20 transition-colors cursor-pointer shadow-lg"
        aria-label="Open Partner Login"
      >
        <span className="font-mono-tech text-[10px] tracking-[0.2em] uppercase [writing-mode:vertical-rl] rotate-180 font-semibold">
          {isIntro ? 'PARTNER LOGIN' : 'SWITCH ROLE'}
        </span>
      </button>
    </>
  );
};
