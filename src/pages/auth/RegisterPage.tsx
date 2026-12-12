import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Check } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { StakeholderRole } from '../../types';
import { ROLE_DESCRIPTIONS, ROLE_LABELS } from '../../utils/formatters';

const ROLE_OPTIONS: StakeholderRole[] = [
  'exporter',
  'freight_forwarder',
  'transporter',
  'customs',
  'shipping_liner',
  'warehouse',
];

const ROLE_DASHBOARD: Record<StakeholderRole, string> = {
  exporter: '/dashboard/exporter',
  freight_forwarder: '/dashboard/forwarder',
  transporter: '/dashboard/transporter',
  customs: '/dashboard/customs',
  shipping_liner: '/dashboard/liner',
  warehouse: '/dashboard/warehouse',
};

export const RegisterPage: React.FC = () => {
  const { register } = useApp();
  const navigate = useNavigate();

  const [role, setRole] = useState<StakeholderRole>('exporter');
  const [name, setName] = useState('');
  const [title, setTitle] = useState('');
  const [company, setCompany] = useState('');
  const [location, setLocation] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !company.trim() || !email.trim() || password.length < 6) {
      setError('Complete all required fields (password must be at least 6 characters).');
      return;
    }
    register({
      name: name.trim(),
      email: email.trim(),
      company: company.trim(),
      title: title.trim(),
      phone: phone.trim(),
      location: location.trim(),
      role,
    });
    navigate(ROLE_DASHBOARD[role]);
  };

  return (
    <div className="min-h-screen bg-[#FAF8F5] text-[#1A1A1A] px-4 py-10 md:px-8">
      <div className="mx-auto max-w-5xl">
        <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center bg-[#1A1A1A] text-xs font-semibold tracking-wider text-[#FAF8F5]">
              LC
            </div>
            <div>
              <span className="font-serif text-lg font-semibold block leading-none">
                LogiConnect
              </span>
              <span className="text-[10px] uppercase tracking-[0.14em] text-[#77736D]">
                Organization Onboarding
              </span>
            </div>
          </div>

          <Link
            to="/login"
            className="text-xs font-medium text-[#1A1A1A] underline underline-offset-4 hover:text-[#D94E28]"
          >
            Already registered? Sign In
          </Link>
        </div>

        <form onSubmit={handleSubmit} className="mt-8 grid grid-cols-1 gap-10 lg:grid-cols-12">
          {/* Left: Role Selection */}
          <div className="lg:col-span-5 space-y-4">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                Step 1 · Stakeholder Identity
              </p>
              <h1 className="mt-1.5 font-serif text-2xl font-semibold text-[#1A1A1A]">
                Select your operational role
              </h1>
              <p className="mt-1 text-xs leading-relaxed text-[#77736D]">
                Your workspace navigation, document checklist, and dashboard priorities adapt to your role.
              </p>
            </div>

            <div className="space-y-2.5">
              {ROLE_OPTIONS.map((r) => {
                const selected = role === r;
                return (
                  <button
                    key={r}
                    type="button"
                    onClick={() => setRole(r)}
                    className={`w-full border p-4 text-left transition-colors ${
                      selected
                        ? 'border-[#D94E28] bg-white'
                        : 'border-[#DDD8D0] bg-[#F0EDE7]/60 hover:bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-sm text-[#1A1A1A]">
                        {ROLE_LABELS[r]}
                      </span>
                      {selected && (
                        <span className="flex h-5 w-5 items-center justify-center bg-[#D94E28] text-white">
                          <Check className="h-3 w-3" />
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-[#77736D]">
                      {ROLE_DESCRIPTIONS[r]}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right: User & Company Details */}
          <div className="lg:col-span-7 border border-[#DDD8D0] bg-white p-6 md:p-8 space-y-5">
            <div className="border-b border-[#DDD8D0] pb-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                Step 2 · User & Company Details
              </p>
              <h2 className="mt-1 font-serif text-xl font-semibold text-[#1A1A1A]">
                Create {ROLE_LABELS[role]} Workspace
              </h2>
            </div>

            {error && (
              <div className="border border-[#EBBAB0] bg-[#FDF0ED] px-4 py-3 text-xs text-[#B42318]">
                {error}
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Full Name *
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Rajesh Nair"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Job Title
                </label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Export Operations Lead"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Company / Organization *
                </label>
                <input
                  type="text"
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                  placeholder="e.g. Southern Trade Exports Ltd."
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  City & Country
                </label>
                <input
                  type="text"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g. Kochi, India"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Work Email *
                </label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Phone Number
                </label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91 484 230 1900"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Password *
              </label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 6 characters"
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>

            <div className="pt-2 flex items-center justify-between gap-4 border-t border-[#DDD8D0]">
              <span className="text-xs text-[#77736D]">
                Selected role: <strong className="text-[#1A1A1A]">{ROLE_LABELS[role]}</strong>
              </span>
              <button
                type="submit"
                className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#BD411F] active:scale-[0.99] transition-all"
              >
                Create Account
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
