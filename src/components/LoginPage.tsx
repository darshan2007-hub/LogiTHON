import React, { useState } from 'react';
import { STAKEHOLDERS, StakeholderId } from '../data/shipmentData';
import { toFrontendRole } from '../lib/roles';
import { demoLoginApi, DemoLoginResponse, USE_MOCK_DATA } from '../services/backendApi';
import {
  ArrowLeft,
  ArrowRight,
  Eye,
  EyeOff,
  Lock,
  Mail,
  Ship,
} from 'lucide-react';

interface LoginPageProps {
  onLoginSuccess: (
    role: StakeholderId,
    email: string,
    session?: DemoLoginResponse
  ) => void;
  onReplayIntro: () => void;
}

interface DemoAccount {
  role: StakeholderId;
  label: string;
  email: string;
  password: string;
  acceptedDomains: string[];
}

const DEMO_ACCOUNTS: DemoAccount[] = [
  {
    role: 'exporter',
    label: 'Exporter',
    email: 'demo@exporter.com',
    password: 'demo1234',
    acceptedDomains: ['@exporter.com', '@expoter.com'],
  },
  {
    role: 'forwarder',
    label: 'Freight Forwarder',
    email: 'demo@forwarder.com',
    password: 'demo1234',
    acceptedDomains: ['@forwarder.com', '@forwader.com'],
  },
  {
    role: 'transporter',
    label: 'Transporter',
    email: 'demo@transporter.com',
    password: 'demo1234',
    acceptedDomains: ['@transporter.com', '@transporte.com'],
  },
  {
    role: 'customs',
    label: 'Customs Broker',
    email: 'demo@customs.com',
    password: 'demo1234',
    acceptedDomains: ['@customs.com'],
  },
  {
    role: 'shipping_line',
    label: 'Shipping Line',
    email: 'demo@shippingline.com',
    password: 'demo1234',
    acceptedDomains: ['@shippingline.com'],
  },
  {
    role: 'warehouse',
    label: 'Warehouse Provider',
    email: 'demo@warehouse.com',
    password: 'demo1234',
    acceptedDomains: ['@warehouse.com'],
  },
];

function resolveAccountFromEmail(rawEmail: string): DemoAccount | undefined {
  const normalized = rawEmail.trim().toLowerCase();
  return DEMO_ACCOUNTS.find((acc) =>
    acc.acceptedDomains.some((domain) => normalized.endsWith(domain))
  );
}

export const LoginPage: React.FC<LoginPageProps> = ({
  onLoginSuccess,
  onReplayIntro,
}) => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const matchedAccount = resolveAccountFromEmail(email);
  const matchedStakeholder = matchedAccount
    ? STAKEHOLDERS.find((s) => s.id === matchedAccount.role)
    : undefined;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (USE_MOCK_DATA) {
      const account = resolveAccountFromEmail(email);
      if (!account) {
        setError(
          'Unrecognized domain. Use an ID ending with @exporter.com, @forwarder.com, @transporter.com, @customs.com, @shippingline.com, or @warehouse.com.'
        );
        return;
      }

      if (password !== account.password) {
        setError('Invalid password. For testing, use demo password: demo1234');
        return;
      }

      onLoginSuccess(account.role, email.trim());
      return;
    }

    setSubmitting(true);
    try {
      const session = await demoLoginApi(email.trim(), password);
      const frontendRole = toFrontendRole(session.role);
      const stakeholderId: StakeholderId =
        frontendRole === 'freight_forwarder'
          ? 'forwarder'
          : frontendRole === 'shipping_liner'
            ? 'shipping_line'
            : frontendRole;
      onLoginSuccess(stakeholderId, session.email, session);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to sign in. Verify your credentials and backend connection.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-[#050A14] text-[#F5F4F0] grid grid-cols-1 lg:grid-cols-12">
      {/* Left Editorial Maritime Visual Panel */}
      <div className="lg:col-span-6 relative overflow-hidden bg-[#051329] flex flex-col justify-between p-6 sm:p-10 lg:p-14 border-b lg:border-b-0 lg:border-r border-[#F5F4F0]/15">
        <img
          src="/images/hero-port.jpg"
          alt="International container port terminal"
          className="absolute inset-0 w-full h-full object-cover opacity-40"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-[#050A14] via-[#050A14]/75 to-[#050A14]/65" />
        <div className="absolute inset-0 bg-grid-dark pointer-events-none" />

        <div className="relative z-10 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 border border-[#F5F4F0]/30 bg-[#0052CC] flex items-center justify-center">
              <Ship className="w-4 h-4 text-white" />
            </div>
            <div>
              <div className="font-display text-2xl font-bold tracking-wider uppercase leading-none">
                LOGICONNECT
              </div>
              <div className="font-mono-tech text-[9px] tracking-[0.2em] text-[#F5F4F0]/55 uppercase mt-0.5">
                PARTNER WORKSPACE GATEWAY
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onReplayIntro}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#F5F4F0]/25 hover:border-[#F5F4F0] font-mono-tech text-[10px] uppercase tracking-[0.15em] text-[#F5F4F0]/85 hover:text-white transition-colors cursor-pointer"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Replay Journey
          </button>
        </div>

        <div className="relative z-10 my-12 lg:my-auto">
          <h1 className="font-display text-5xl sm:text-6xl xl:text-7xl font-extrabold uppercase leading-[0.88]">
            ONE SHIPMENT.
            <br />
            SIX STAKEHOLDERS.
            <br />
            ONE LOGIN.
          </h1>
          <p className="text-sm sm:text-base text-[#F5F4F0]/75 mt-5 max-w-md leading-relaxed">
            Your login ID automatically routes you to your organization&apos;s scoped LogiConnect portal—with role-specific milestones, documents, and handoff approvals.
          </p>
        </div>

        <div className="relative z-10 font-mono-tech text-[10px] uppercase tracking-[0.18em] text-[#F5F4F0]/45">
          LOGICONNECT DIGITAL FREIGHT WORKSPACE
        </div>
      </div>

      {/* Right Warm Ivory Login Panel — Strictly Login ID + Password */}
      <div className="lg:col-span-6 bg-[#F5F4F0] text-[#050A14] flex flex-col justify-center p-6 sm:p-12 lg:p-16 bg-grid-light">
        <div className="max-w-md w-full mx-auto">
          <div className="border-b border-[#050A14]/20 pb-5">
            <span className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#0052CC] font-semibold">
              STAKEHOLDER SIGN IN
            </span>
            <h2 className="font-display text-4xl sm:text-5xl font-extrabold uppercase leading-none mt-2">
              PARTNER LOGIN
            </h2>
          </div>

          <form onSubmit={handleSubmit} className="mt-7 space-y-5">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label
                  htmlFor="login-email"
                  className="font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#050A14]/65"
                >
                  LOGIN ID (WORK EMAIL)
                </label>
                {matchedStakeholder && (
                  <span className="font-mono-tech text-[10px] uppercase text-[#0052CC] font-semibold">
                    ROLE: {matchedStakeholder.shortName}
                  </span>
                )}
              </div>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#050A14]/45 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  id="login-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setError('');
                  }}
                  className="w-full pl-10 pr-4 py-3.5 bg-white border border-[#050A14]/25 text-sm text-[#050A14] focus:outline-none focus:border-[#0052CC]"
                  placeholder="demo@exporter.com"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block font-mono-tech text-[10px] uppercase tracking-[0.16em] text-[#050A14]/65 mb-1.5"
              >
                PASSWORD
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#050A14]/45 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setError('');
                  }}
                  className="w-full pl-10 pr-11 py-3.5 bg-white border border-[#050A14]/25 text-sm text-[#050A14] focus:outline-none focus:border-[#0052CC]"
                  placeholder="Enter password"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-[#050A14]/45 hover:text-[#050A14] cursor-pointer"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div className="p-3 bg-[#B62925]/10 border border-[#B62925] text-xs text-[#B62925] leading-relaxed">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-4 bg-[#0052CC] hover:bg-[#1D6FF2] disabled:opacity-60 text-white font-mono-tech text-xs uppercase tracking-[0.18em] font-semibold transition-colors flex items-center justify-center gap-2 cursor-pointer"
            >
              {submitting ? 'Signing In...' : 'Sign In'}
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
