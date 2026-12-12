import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  ClipboardList,
  HelpCircle,
  IndianRupee,
  X,
  XCircle,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { respondServiceRequestApi, submitQuotationApi } from '../../services/ecosystemApi';
import { ServiceRequestRecord, ServiceRequestStatus } from '../../types';

const STATUS_BADGES: Record<ServiceRequestStatus, string> = {
  pending: 'bg-[#F9EAE3] text-[#D94E28]',
  accepted: 'bg-[#EBF5EF] text-[#28734D]',
  rejected: 'bg-[#FDF0ED] text-[#C44835]',
  info_requested: 'bg-[#FEF7EA] text-[#B77924]',
  quotation_submitted: 'bg-[#EDF3FC] text-[#1D4ED8]',
  selected: 'bg-[#1A1A1A] text-white',
  closed: 'bg-[#F0EDE7] text-[#77736D]',
};

export const ServiceRequestsPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const [statusFilter, setStatusFilter] = useState<'all' | ServiceRequestStatus>('all');
  const [quoteModalReq, setQuoteModalReq] = useState<ServiceRequestRecord | null>(null);
  const [currency, setCurrency] = useState('INR');
  const [totalCost, setTotalCost] = useState('45000');
  const [transitDays, setTransitDays] = useState('23');
  const [serviceDetails, setServiceDetails] = useState('');
  const [includedCharges, setIncludedCharges] = useState('Origin THC, Bill of Lading, VGM Filing');
  const [excludedCharges, setExcludedCharges] = useState('Customs Duty, Marine Insurance');
  const [validityUntil, setValidityUntil] = useState('2026-07-31');
  const [terms, setTerms] = useState('Payment within 15 days of B/L issuance.');
  const [busyId, setBusyId] = useState<string | null>(null);

  const requests = useMemo(() => {
    const items = ecosystemOverview?.service_requests ?? [];
    if (statusFilter === 'all') return items;
    return items.filter((r) => r.status === statusFilter);
  }, [ecosystemOverview, statusFilter]);

  const handleRespond = async (
    req: ServiceRequestRecord,
    action: 'accept' | 'reject' | 'request_info'
  ) => {
    setBusyId(req.request_id);
    try {
      const note =
        action === 'request_info'
          ? 'Please confirm HS code, gross weight, and stuffing schedule.'
          : action === 'accept'
            ? 'Service request accepted; ready to coordinate.'
            : 'Capacity unavailable for requested sailings.';
      await respondServiceRequestApi(user.id, user.role, req.request_id, action, note);
      await refreshEcosystem();
      addToast({
        title: `Request ${req.request_id} updated`,
        description: `Marked as ${action.replace('_', ' ')}.`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Action failed',
        description: err instanceof Error ? err.message : 'Unable to update request.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleSubmitQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quoteModalReq) return;
    setBusyId(quoteModalReq.request_id);
    try {
      await submitQuotationApi(user.id, user.role, {
        service_request_id: quoteModalReq.request_id,
        currency,
        total_cost: Number(totalCost) || 45000,
        transit_time_days: Number(transitDays) || 23,
        service_details:
          serviceDetails.trim() ||
          `Direct corridor handling (${quoteModalReq.origin} -> ${quoteModalReq.destination})`,
        included_charges: includedCharges
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        excluded_charges: excludedCharges
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        validity_until: validityUntil,
        terms,
      });
      await refreshEcosystem();
      addToast({
        title: 'Quotation submitted',
        description: `Sent quotation to ${quoteModalReq.exporter_name}.`,
        variant: 'success',
      });
      setQuoteModalReq(null);
    } catch (err) {
      addToast({
        title: 'Quotation submission failed',
        description: err instanceof Error ? err.message : 'Check fields and retry.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 border-b border-[#DDD8D0] pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Multi-Provider Coordination
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            Digital Service Requests
          </h1>
          <p className="mt-1 text-sm text-[#77736D]">
            Track incoming and dispatched RFQs, customs clearance bookings, drayage dispatches, vessel slots, and warehousing requests.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/providers"
            className="rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
          >
            Browse Directory
          </Link>
          {user.role === 'exporter' && (
            <Link
              to="/quotations"
              className="rounded-sm bg-[#D94E28] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#BC3E22]"
            >
              Compare Quotations
            </Link>
          )}
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-2">
        {(
          [
            'all',
            'pending',
            'quotation_submitted',
            'accepted',
            'info_requested',
            'selected',
            'rejected',
          ] as const
        ).map((st) => (
          <button
            key={st}
            type="button"
            onClick={() => setStatusFilter(st)}
            className={`rounded-sm border px-3 py-1.5 text-xs font-medium capitalize transition-colors ${
              statusFilter === st
                ? 'border-[#1A1A1A] bg-[#1A1A1A] text-white'
                : 'border-[#DDD8D0] bg-white text-[#4F4B45] hover:border-[#1A1A1A]'
            }`}
          >
            {st.replace('_', ' ')}
          </button>
        ))}
      </div>

      {requests.length === 0 ? (
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-10 text-center">
          <ClipboardList className="mx-auto h-8 w-8 text-[#77736D]" />
          <p className="mt-2 font-serif text-lg font-medium text-[#1A1A1A]">
            No service requests match this filter
          </p>
          <p className="mt-1 text-xs text-[#77736D]">
            {user.role === 'exporter'
              ? 'Visit the Service Provider Directory to send RFQs or service requests.'
              : 'New exporter service requests assigned to your company will appear here.'}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {requests.map((req) => {
            const isAssignedRecipient = req.provider_user_id === user.id;
            return (
              <div
                key={req.request_id}
                className="rounded-sm border border-[#DDD8D0] bg-white p-5"
              >
                <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[#1A1A1A]">
                        {req.request_id}
                      </span>
                      <span className="text-xs text-[#77736D]">·</span>
                      <span className="text-xs font-medium text-[#1A1A1A]">
                        {req.shipment_id} — {req.shipment_name}
                      </span>
                      <span
                        className={`rounded-sm px-2 py-0.5 text-[11px] font-medium capitalize ${
                          STATUS_BADGES[req.status]
                        }`}
                      >
                        {req.status.replace('_', ' ')}
                      </span>
                    </div>
                    <p className="text-xs text-[#4F4B45]">
                      Service:{' '}
                      <strong className="capitalize">
                        {req.service_category.replace(/_/g, ' ')}
                      </strong>{' '}
                      · Provider: <strong>{req.provider_name}</strong> · Exporter:{' '}
                      <strong>{req.exporter_name}</strong>
                    </p>
                    <p className="text-xs text-[#77736D]">
                      {req.origin} → {req.destination} · {req.cargo_summary} · Required by{' '}
                      {req.required_service_date}
                    </p>
                    {req.additional_instructions && (
                      <p className="text-xs italic text-[#4F4B45]">
                        “{req.additional_instructions}”
                      </p>
                    )}
                    {req.provider_response_note && (
                      <p className="text-xs text-[#28734D]">
                        Latest note: {req.provider_response_note}
                      </p>
                    )}
                  </div>

                  {isAssignedRecipient &&
                    req.status !== 'selected' &&
                    req.status !== 'closed' &&
                    req.status !== 'rejected' && (
                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        {req.service_category === 'freight_quotation' && (
                          <button
                            type="button"
                            disabled={busyId === req.request_id}
                            onClick={() => {
                              setQuoteModalReq(req);
                              setServiceDetails('');
                            }}
                            className="inline-flex items-center gap-1 rounded-sm bg-[#D94E28] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
                          >
                            <IndianRupee className="h-3.5 w-3.5" /> Submit Quotation
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busyId === req.request_id}
                          onClick={() => void handleRespond(req, 'accept')}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#28734D] px-3 py-1.5 text-xs font-medium text-[#28734D] hover:bg-[#EBF5EF]"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                        </button>
                        <button
                          type="button"
                          disabled={busyId === req.request_id}
                          onClick={() => void handleRespond(req, 'request_info')}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#DDD8D0] px-3 py-1.5 text-xs font-medium text-[#4F4B45] hover:bg-[#FAF8F5]"
                        >
                          <HelpCircle className="h-3.5 w-3.5" /> Ask Info
                        </button>
                        <button
                          type="button"
                          disabled={busyId === req.request_id}
                          onClick={() => void handleRespond(req, 'reject')}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#EBBAB0] px-3 py-1.5 text-xs font-medium text-[#C44835] hover:bg-[#FDF0ED]"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </div>
                    )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Submit Quotation Modal */}
      {quoteModalReq && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
          <form
            onSubmit={handleSubmitQuote}
            className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-sm border border-[#DDD8D0] bg-white p-6 space-y-4"
          >
            <div className="flex items-start justify-between border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                  Submit Freight Quotation
                </p>
                <h2 className="mt-1 font-serif text-lg font-semibold text-[#1A1A1A]">
                  {quoteModalReq.shipment_id} — {quoteModalReq.exporter_name}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setQuoteModalReq(null)}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-xs font-medium mb-1">Currency</label>
                <select
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                >
                  <option value="INR">INR (₹)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="USD">USD ($)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Total Cost *</label>
                <input
                  type="number"
                  required
                  min={1}
                  value={totalCost}
                  onChange={(e) => setTotalCost(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Transit Days *</label>
                <input
                  type="number"
                  required
                  min={1}
                  value={transitDays}
                  onChange={(e) => setTransitDays(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium mb-1">Service Details *</label>
              <input
                type="text"
                required
                value={serviceDetails}
                onChange={(e) => setServiceDetails(e.target.value)}
                placeholder="Direct vessel sailing, container prep & slot allocation"
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium mb-1">Included Charges</label>
                <input
                  type="text"
                  value={includedCharges}
                  onChange={(e) => setIncludedCharges(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Excluded Charges</label>
                <input
                  type="text"
                  value={excludedCharges}
                  onChange={(e) => setExcludedCharges(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium mb-1">Valid Until *</label>
                <input
                  type="date"
                  required
                  value={validityUntil}
                  onChange={(e) => setValidityUntil(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Terms</label>
                <input
                  type="text"
                  value={terms}
                  onChange={(e) => setTerms(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 border-t border-[#DDD8D0] pt-3">
              <button
                type="button"
                onClick={() => setQuoteModalReq(null)}
                className="rounded-sm border border-[#DDD8D0] px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyId === quoteModalReq.request_id}
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BC3E22]"
              >
                Submit Quotation
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
