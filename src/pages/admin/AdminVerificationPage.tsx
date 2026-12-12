import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Clock, ShieldCheck, XCircle } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { adminListProvidersApi, adminVerifyProviderApi } from '../../services/ecosystemApi';
import { PageHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/common/EmptyState';
import { ProviderAccount } from '../../types';

export const AdminVerificationPage: React.FC = () => {
  const { user, addToast } = useApp();
  const [providers, setProviders] = useState<ProviderAccount[]>([]);
  const [filter, setFilter] = useState<string>('all');
  const [notesByProvider, setNotesByProvider] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadProviders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await adminListProvidersApi(
        user.id,
        user.role,
        filter === 'all' ? undefined : filter
      );
      setProviders(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load provider verification queue.');
    } finally {
      setLoading(false);
    }
  }, [user.id, user.role, filter]);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  const handleDecision = async (providerId: string, decision: 'verified' | 'rejected') => {
    setBusyId(providerId);
    try {
      const updated = await adminVerifyProviderApi(user.id, user.role, providerId, {
        decision,
        notes: notesByProvider[providerId]?.trim() || '',
      });
      setProviders((prev) =>
        prev.map((p) => (p.provider_id === providerId ? updated : p))
      );
      addToast({
        title: `Provider ${decision === 'verified' ? 'Verified' : 'Rejected'}`,
        description: `${updated.company_name} status updated & provider notified.`,
        variant: decision === 'verified' ? 'success' : 'warning',
      });
    } catch (err) {
      addToast({
        title: 'Verification action failed',
        description: err instanceof Error ? err.message : 'Permission check failed.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Platform Governance"
        title="Provider Verification Queue"
        description="Inspect submitted business registration numbers, tax IDs, and compliance documentation before granting verified badges."
      />

      <div className="flex flex-wrap items-center gap-2">
        {[
          { id: 'all', label: 'All Providers' },
          { id: 'pending_verification', label: 'Pending Review' },
          { id: 'verified', label: 'Verified' },
          { id: 'rejected', label: 'Rejected' },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setFilter(tab.id)}
            className={`rounded-sm border px-3.5 py-1.5 text-xs font-medium ${
              filter === tab.id
                ? 'border-[#1A1A1A] bg-[#1A1A1A] text-white'
                : 'border-[#DDD8D0] bg-white text-[#4F4B45]'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {error ? (
        <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] p-4 text-xs text-[#B42318]">
          {error}
        </div>
      ) : loading ? (
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-8 text-center text-xs text-[#77736D]">
          Loading verification queue...
        </div>
      ) : providers.length === 0 ? (
        <EmptyState
          title="No provider submissions in this view."
          description="Service providers requesting verification will appear here."
        />
      ) : (
        <div className="space-y-4">
          {providers.map((p) => (
            <div
              key={p.provider_id}
              className="rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#EEEAE2] pb-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-[#D94E28]" />
                    <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                      {p.company_name}
                    </h2>
                    <span className="rounded-sm bg-[#F0EDE7] px-2 py-0.5 text-[11px] uppercase tracking-wider text-[#57534E]">
                      {p.category.replace(/_/g, ' ')}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-[#77736D]">
                    {p.location}, {p.country} · Contact: {p.contact_name} ({p.contact_email})
                  </p>
                </div>

                <span
                  className={`inline-flex items-center gap-1 rounded-sm px-2.5 py-1 text-xs font-medium ${
                    p.verification_status === 'verified'
                      ? 'bg-[#EBF5EF] text-[#28734D]'
                      : p.verification_status === 'rejected'
                        ? 'bg-[#FDF0ED] text-[#B42318]'
                        : 'bg-[#FEF9EC] text-[#92400E]'
                  }`}
                >
                  {p.verification_status === 'verified' ? (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  ) : p.verification_status === 'rejected' ? (
                    <XCircle className="h-3.5 w-3.5" />
                  ) : (
                    <Clock className="h-3.5 w-3.5" />
                  )}
                  {p.verification_status.replace(/_/g, ' ').toUpperCase()}
                </span>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-3 text-xs bg-[#FAF8F5] border border-[#EEEAE2] p-3">
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Registration No.</span>
                  <p className="font-mono font-medium text-[#1A1A1A]">
                    {p.registration_number || 'Not submitted'}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Tax / GST / IEC ID</span>
                  <p className="font-mono font-medium text-[#1A1A1A]">
                    {p.tax_id || 'Not submitted'}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Submitted References</span>
                  <p className="text-[#1A1A1A]">
                    {p.verification_documents?.length
                      ? p.verification_documents.join(', ')
                      : p.verification_notes || 'Awaiting provider submission'}
                  </p>
                </div>
              </div>

              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <input
                  type="text"
                  value={notesByProvider[p.provider_id] ?? ''}
                  onChange={(e) =>
                    setNotesByProvider((prev) => ({
                      ...prev,
                      [p.provider_id]: e.target.value,
                    }))
                  }
                  placeholder="Reviewer decision notes (required/recommended when rejecting)..."
                  className="flex-1 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={busyId === p.provider_id}
                    onClick={() => void handleDecision(p.provider_id, 'rejected')}
                    className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3.5 py-2 text-xs font-medium text-[#B42318] hover:bg-[#f9e1dc] disabled:opacity-50"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={busyId === p.provider_id}
                    onClick={() => void handleDecision(p.provider_id, 'verified')}
                    className="rounded-sm bg-[#28734D] px-4 py-2 text-xs font-medium text-white hover:bg-[#1e593b] disabled:opacity-50"
                  >
                    Approve &amp; Verify
                  </button>
                </div>
              </div>

              {p.verification_history && p.verification_history.length > 0 && (
                <div className="border-t border-[#EEEAE2] pt-2 text-[11px] text-[#77736D] space-y-1">
                  <p className="font-semibold text-[#1A1A1A]">Verification Audit Trail</p>
                  {p.verification_history.slice(0, 3).map((h, idx) => (
                    <p key={idx}>
                      • {h.decision.toUpperCase()} by {h.reviewer_name} ({h.decided_at.slice(0, 10)})
                      {h.notes ? ` — ${h.notes}` : ''}
                    </p>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
