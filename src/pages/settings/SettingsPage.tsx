import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, LogOut, Save } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { ConfirmationModal } from '../../components/common/ConfirmationModal';
import { fetchIntegrationStatusApi } from '../../services/ecosystemApi';
import { IntegrationStatusResponse } from '../../types';
import { ROLE_LABELS } from '../../utils/formatters';

export const SettingsPage: React.FC = () => {
  const { user, updateProfile, logout } = useApp();
  const navigate = useNavigate();

  const [name, setName] = useState(user.name);
  const [title, setTitle] = useState(user.title);
  const [company, setCompany] = useState(user.company);
  const [email, setEmail] = useState(user.email);
  const [phone, setPhone] = useState(user.phone);
  const [location, setLocation] = useState(user.location);
  const [timezone, setTimezone] = useState(user.timezone);
  const [dateFormat, setDateFormat] = useState(user.dateFormat);
  const [notifications, setNotifications] = useState(user.notifications);
  const [avatarPreview, setAvatarPreview] = useState<string | undefined>(user.avatarUrl);
  const [logoutConfirmOpen, setLogoutConfirmOpen] = useState(false);
  const [integrationHealth, setIntegrationHealth] = useState<IntegrationStatusResponse | null>(null);

  useEffect(() => {
    fetchIntegrationStatusApi()
      .then(setIntegrationHealth)
      .catch(() => setIntegrationHealth(null));
  }, []);

  useEffect(() => {
    setName(user.name);
    setTitle(user.title);
    setCompany(user.company);
    setEmail(user.email);
    setPhone(user.phone);
    setLocation(user.location);
    setTimezone(user.timezone);
    setDateFormat(user.dateFormat);
    setNotifications(user.notifications);
    setAvatarPreview(user.avatarUrl);
  }, [user]);

  const handleAvatarChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        setAvatarPreview(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const initials = name
      .split(' ')
      .map((n) => n[0])
      .join('')
      .toUpperCase()
      .slice(0, 2);
    updateProfile({
      name: name.trim(),
      title: title.trim(),
      company: company.trim(),
      email: email.trim(),
      phone: phone.trim(),
      location: location.trim(),
      timezone,
      dateFormat,
      notifications,
      avatarUrl: avatarPreview,
      avatarInitials: initials || user.avatarInitials,
    });
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Account Management"
        title="Profile & Settings"
        description="Manage your personal details, organization profile, active stakeholder role, and operational notification preferences."
        actions={
          <button
            type="button"
            onClick={() => setLogoutConfirmOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-4 py-2 text-xs font-medium text-[#B42318] hover:bg-[#f9e1dc]"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        }
      />

      <form onSubmit={handleSave} className="space-y-8 max-w-4xl">
        {/* Section 1: User Information & Avatar */}
        <section className="border border-[#DDD8D0] bg-white p-6 space-y-5">
          <div className="border-b border-[#DDD8D0] pb-3">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              User Information & Profile Picture
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-5">
            {avatarPreview ? (
              <img
                src={avatarPreview}
                alt={name}
                className="h-16 w-16 object-cover border border-[#DDD8D0]"
              />
            ) : (
              <div className="flex h-16 w-16 items-center justify-center bg-[#1A1A1A] font-serif text-xl font-semibold text-[#FAF8F5]">
                {user.avatarInitials}
              </div>
            )}

            <div>
              <label className="inline-flex cursor-pointer items-center gap-2 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]">
                <Camera className="h-3.5 w-3.5" />
                Upload Profile Photo
                <input
                  type="file"
                  accept="image/*"
                  onChange={handleAvatarChange}
                  className="hidden"
                />
              </label>
              <p className="mt-1.5 text-[11px] text-[#77736D]">
                Visible to invited shipment collaborators in workspace headers.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Full Name
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Role Title
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Work Email
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Contact Phone
              </label>
              <input
                type="text"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
          </div>
        </section>

        {/* Section 2: Company & Stakeholder Role */}
        <section className="border border-[#DDD8D0] bg-white p-6 space-y-5">
          <div className="border-b border-[#DDD8D0] pb-3">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Company Details & Stakeholder Role
            </h2>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Organization Name
              </label>
              <input
                type="text"
                value={company}
                onChange={(e) => setCompany(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Office Location
              </label>
              <input
                type="text"
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-[#1A1A1A] mb-2">
              Authenticated Stakeholder Role
            </label>
            <div className="inline-flex items-center border border-[#DDD8D0] bg-[#FAF8F5] px-4 py-2.5 text-xs font-medium text-[#1A1A1A]">
              {ROLE_LABELS[user.role]}
            </div>
          </div>
        </section>

        {/* Section 3: Account Preferences */}
        <section className="border border-[#DDD8D0] bg-white p-6 space-y-5">
          <div className="border-b border-[#DDD8D0] pb-3">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Account & Notification Preferences
            </h2>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Operational Timezone
              </label>
              <select
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:outline-none"
              >
                <option>Asia/Kolkata (IST)</option>
                <option>Europe/Berlin (CET)</option>
                <option>Europe/Amsterdam (CET)</option>
                <option>Asia/Singapore (SGT)</option>
                <option>UTC</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Date Display Format
              </label>
              <select
                value={dateFormat}
                onChange={(e) =>
                  setDateFormat(e.target.value as 'DD MMM YYYY' | 'YYYY-MM-DD' | 'MM/DD/YYYY')
                }
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:outline-none"
              >
                <option value="DD MMM YYYY">DD MMM YYYY (08 Dec 2026)</option>
                <option value="YYYY-MM-DD">YYYY-MM-DD (2026-12-08)</option>
                <option value="MM/DD/YYYY">MM/DD/YYYY (12/08/2026)</option>
              </select>
            </div>
          </div>

          <div className="divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-[#FAF8F5]">
            {[
              {
                key: 'documentAlerts' as const,
                label: 'Document validation alerts & missing-field warnings',
              },
              {
                key: 'taskAssignments' as const,
                label: 'New task assignments and due-date reminders',
              },
              {
                key: 'stakeholderInvites' as const,
                label: 'Stakeholder invitation responses',
              },
              {
                key: 'customsUpdates' as const,
                label: 'Customs review and clearance status changes',
              },
              {
                key: 'dailyDigest' as const,
                label: 'Morning shipment ledger summary email',
              },
            ].map((item) => (
              <label
                key={item.key}
                className="flex items-center justify-between px-4 py-3 text-xs text-[#1A1A1A] cursor-pointer"
              >
                <span>{item.label}</span>
                <input
                  type="checkbox"
                  checked={notifications[item.key]}
                  onChange={(e) =>
                    setNotifications((prev) => ({
                      ...prev,
                      [item.key]: e.target.checked,
                    }))
                  }
                  className="h-4 w-4 accent-[#D94E28]"
                />
              </label>
            ))}
          </div>
        </section>

        <div className="flex items-center justify-end gap-3">
          <button
            type="submit"
            className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#BD411F]"
          >
            <Save className="h-4 w-4" />
            Save Profile & Preferences
          </button>
        </div>
      </form>

      {integrationHealth && (
        <section className="border border-[#DDD8D0] bg-white p-6 space-y-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
              External &amp; System Connectivity
            </p>
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Platform Integration Readiness
            </h2>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {integrationHealth.integrations.map((item) => (
              <div key={item.name} className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3.5 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#1A1A1A]">{item.name}</span>
                  <span
                    className={`rounded-sm px-2 py-0.5 text-[10px] font-medium uppercase ${
                      item.status === 'connected'
                        ? 'bg-[#EBF5EF] text-[#28734D]'
                        : item.status === 'manual_fallback'
                          ? 'bg-[#FEF9EC] text-[#92400E]'
                          : 'bg-[#F0EDE7] text-[#57534E]'
                    }`}
                  >
                    {item.status.replace(/_/g, ' ')}
                  </span>
                </div>
                <p className="text-[#4F4B45]">{item.details}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      <ConfirmationModal
        open={logoutConfirmOpen}
        title="Sign out of LogiConnect?"
        description="You will be returned to the sign-in screen."
        confirmLabel="Sign Out"
        destructive
        onCancel={() => setLogoutConfirmOpen(false)}
        onConfirm={() => {
          setLogoutConfirmOpen(false);
          logout();
          navigate('/login');
        }}
      />
    </div>
  );
};
