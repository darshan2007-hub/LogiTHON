import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, KeyRound, Mail } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { toFrontendRole } from '../../lib/roles';
import { demoLoginApi, USE_MOCK_DATA } from '../../services/backendApi';
import { StakeholderRole } from '../../types';

const ROLE_DASHBOARD: Record<StakeholderRole, string> = {
  exporter: '/dashboard/exporter',
  freight_forwarder: '/dashboard/forwarder',
  transporter: '/dashboard/transporter',
  customs: '/dashboard/customs',
  shipping_liner: '/dashboard/liner',
  warehouse: '/dashboard/warehouse',
};

export const LoginPage: React.FC = () => {
  const { login, loginWithSession, addToast } = useApp();
  const navigate = useNavigate();

  const [email, setEmail] = useState('demo@exporter.com');
  const [password, setPassword] = useState('demo1234');
  const [rememberMe, setRememberMe] = useState(true);
  const [forgotOpen, setForgotOpen] = useState(false);
  const [resetEmail, setResetEmail] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password.trim()) {
      setError('Enter both your work email and password to continue.');
      return;
    }
    setError('');
    if (USE_MOCK_DATA) {
      login(email, undefined, rememberMe);
      const inferredRole: StakeholderRole = email.includes('freight') || email.includes('nordic')
        ? 'freight_forwarder'
        : email.includes('customs') || email.includes('portclear')
          ? 'customs'
          : email.includes('liner') || email.includes('pacific')
            ? 'shipping_liner'
            : 'exporter';
      navigate(ROLE_DASHBOARD[inferredRole]);
      return;
    }

    setSubmitting(true);
    try {
      const session = await demoLoginApi(email.trim(), password);
      loginWithSession(session);
      const role = toFrontendRole(session.role);
      navigate(ROLE_DASHBOARD[role]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemoLogin = async (role: StakeholderRole, demoEmail: string) => {
    if (USE_MOCK_DATA) {
      login(demoEmail, role, true);
      navigate(ROLE_DASHBOARD[role]);
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      const session = await demoLoginApi(demoEmail, 'demo1234');
      loginWithSession(session);
      navigate(ROLE_DASHBOARD[toFrontendRole(session.role)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleResetPassword = (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetEmail.trim()) return;
    addToast({
      title: 'Password reset instructions sent',
      description: `Check ${resetEmail.trim()} for a recovery link.`,
      variant: 'info',
    });
    setForgotOpen(false);
    setResetEmail('');
  };

  return (
    <div className="min-h-screen bg-[#FAF8F5] text-[#1A1A1A] grid grid-cols-1 lg:grid-cols-12">
      {/* Left Editorial Brief Column */}
      <div className="lg:col-span-5 flex flex-col justify-between border-b border-[#DDD8D0] bg-[#F0EDE7] p-8 lg:border-b-0 lg:border-r lg:p-12">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center bg-[#1A1A1A] text-xs font-semibold tracking-wider text-[#FAF8F5]">
              LC
            </div>
            <span className="font-serif text-lg font-semibold">LogiConnect</span>
          </div>

          <p className="mt-12 text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Digital Logistics · Connected Operations
          </p>
          <h1 className="mt-3 font-serif text-3xl font-semibold leading-tight text-[#1A1A1A] md:text-4xl">
            One shipment. Every stakeholder. One connected workspace.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-[#57534E]">
            Coordinate international export consignments across exporters, freight forwarders,
            customs teams, and shipping lines without scattered spreadsheets or lost handoffs.
          </p>
        </div>

        <div className="mt-10 border-t border-[#DDD8D0] pt-6">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
            Instant Role Inspection
          </p>
          <p className="mt-1 text-xs text-[#57534E]">
            Sign in directly to any stakeholder desk with pre-loaded export data:
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            {[
              { role: 'exporter' as const, label: 'Exporter Desk', email: 'ananya@kaverispices.in' },
              { role: 'freight_forwarder' as const, label: 'Forwarder Desk', email: 'h.lindqvist@nordicbridge-freight.com' },
              { role: 'customs' as const, label: 'Customs Desk', email: 'w.vanderberg@portclear-customs.nl' },
              { role: 'shipping_liner' as const, label: 'Shipping Liner Desk', email: 'ml.tan@pacificcrest-lines.sg' },
            ].map((item) => (
              <button
                key={item.role}
                type="button"
                onClick={() => handleDemoLogin(item.role, item.email)}
                className="border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-left text-xs font-medium text-[#1A1A1A] hover:border-[#1A1A1A] hover:bg-white transition-colors"
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Right Sign-in Form Column */}
      <div className="lg:col-span-7 flex items-center justify-center p-8 lg:p-16">
        <div className="w-full max-w-md space-y-7">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
              Account Sign In
            </p>
            <h2 className="mt-1.5 font-serif text-2xl font-semibold text-[#1A1A1A]">
              Access your operations desk
            </h2>
          </div>

          {error && (
            <div className="border border-[#EBBAB0] bg-[#FDF0ED] px-4 py-3 text-xs text-[#B42318]">
              {error}
            </div>
          )}

          {!forgotOpen ? (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1.5">
                  Work Email
                </label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#77736D]" />
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@company.com"
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#77736D]" />
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white py-2.5 pl-9 pr-3 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex items-center justify-between pt-1">
                <label className="inline-flex items-center gap-2 text-xs text-[#57534E] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-3.5 w-3.5 accent-[#D94E28]"
                  />
                  Remember me on this workstation
                </label>
                <button
                  type="button"
                  onClick={() => setForgotOpen(true)}
                  className="text-xs font-medium text-[#D94E28] hover:underline"
                >
                  Forgot password?
                </button>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="mt-2 flex w-full items-center justify-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#BD411F] disabled:opacity-60 active:scale-[0.99] transition-all"
              >
                {submitting ? 'Signing In...' : 'Sign In to Workspace'}
                <ArrowRight className="h-4 w-4" />
              </button>
            </form>
          ) : (
            <form
              onSubmit={handleResetPassword}
              className="space-y-4 border border-[#DDD8D0] bg-white p-5"
            >
              <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                Reset Password
              </h3>
              <p className="text-xs text-[#77736D]">
                Enter your registered work email to receive a password recovery link.
              </p>
              <input
                type="email"
                required
                value={resetEmail}
                onChange={(e) => setResetEmail(e.target.value)}
                placeholder="name@company.com"
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
              />
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setForgotOpen(false)}
                  className="rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A]"
                >
                  Back to Login
                </button>
                <button
                  type="submit"
                  className="rounded-sm bg-[#D94E28] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
                >
                  Send Recovery Link
                </button>
              </div>
            </form>
          )}

          <div className="border-t border-[#DDD8D0] pt-5 text-xs text-[#57534E]">
            New organization on LogiConnect?{' '}
            <Link
              to="/register"
              className="font-medium text-[#1A1A1A] underline underline-offset-4 hover:text-[#D94E28]"
            >
              Register your company & stakeholder role
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
};
