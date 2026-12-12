import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Award,
  CheckCircle2,
  Clock,
  FileText,
  HelpCircle,
  Scale,
  Star,
  XCircle,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import {
  acceptQuotationApi,
  fetchEcosystemProviders,
  postCommunicationApi,
  rejectQuotationApi,
} from '../../services/ecosystemApi';
import { ProviderAccount, QuotationRecord, QuotationStatus } from '../../types';

const STATUS_STYLE: Record<QuotationStatus, string> = {
  submitted: 'bg-[#EDF3FC] text-[#1D4ED8]',
  revised: 'bg-[#FEF7EA] text-[#B77924]',
  accepted: 'bg-[#EBF5EF] text-[#28734D]',
  unselected: 'bg-[#F0EDE7] text-[#77736D]',
  rejected: 'bg-[#FDF0ED] text-[#C44835]',
  withdrawn: 'bg-[#FDF0ED] text-[#C44835]',
};

export const QuotationComparisonPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const shipments = ecosystemOverview?.shipments ?? [];
  const allQuotes = ecosystemOverview?.quotations ?? [];

  const [selectedShipmentId, setSelectedShipmentId] = useState<string>(
    shipments[0]?.shipment_id || ''
  );
  const [quoteTypeFilter, setQuoteTypeFilter] = useState<'all' | 'freight_forwarder' | 'transporter'>(
    user.role === 'freight_forwarder' ? 'transporter' : 'freight_forwarder'
  );
  const [providerMap, setProviderMap] = useState<Record<string, ProviderAccount>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [clarifyQuote, setClarifyQuote] = useState<QuotationRecord | null>(null);
  const [clarifyNote, setClarifyNote] = useState('');

  useEffect(() => {
    fetchEcosystemProviders({})
      .then((res) => {
        const next: Record<string, ProviderAccount> = {};
        res.providers.forEach((m) => {
          next[m.provider.provider_id] = m.provider;
        });
        setProviderMap(next);
      })
      .catch(() => {});
  }, []);

  const activeShipmentId = selectedShipmentId || shipments[0]?.shipment_id || '';
  const activeShipment = shipments.find((s) => s.shipment_id === activeShipmentId);

  const visibleQuotes = useMemo(() => {
    return allQuotes.filter((q) => {
      if (activeShipmentId && q.shipment_id !== activeShipmentId) return false;
      if (quoteTypeFilter !== 'all' && q.quotation_type !== quoteTypeFilter) return false;
      return true;
    });
  }, [allQuotes, activeShipmentId, quoteTypeFilter]);

  const handleAcceptQuotation = async (quote: QuotationRecord) => {
    setBusyId(quote.quotation_id);
    try {
      await acceptQuotationApi(user.id, user.role, quote.quotation_id);
      await refreshEcosystem();
      addToast({
        title:
          quote.quotation_type === 'transporter'
            ? `Transporter assigned: ${quote.provider_name}`
            : `Primary Freight Forwarder assigned: ${quote.provider_name}`,
        description: `Quotation ${quote.quotation_id} accepted; quotation history preserved.`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Unable to accept quotation',
        description: err instanceof Error ? err.message : 'Action denied.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleRejectQuotation = async (quote: QuotationRecord) => {
    setBusyId(quote.quotation_id);
    try {
      await rejectQuotationApi(user.id, user.role, quote.quotation_id, 'Not selected in commercial comparison.');
      await refreshEcosystem();
      addToast({
        title: `Quotation ${quote.quotation_id} rejected`,
        description: `${quote.provider_name} has been notified.`,
        variant: 'info',
      });
    } catch (err) {
      addToast({
        title: 'Unable to reject quotation',
        description: err instanceof Error ? err.message : 'Action denied.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleAskClarification = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clarifyQuote || !clarifyNote.trim()) return;
    setBusyId(clarifyQuote.quotation_id);
    try {
      await postCommunicationApi(user.id, user.role, clarifyQuote.shipment_id, {
        message_type: 'chat',
        body: `[Clarification on ${clarifyQuote.quotation_id}] ${clarifyNote.trim()}`,
        target_provider_category:
          clarifyQuote.quotation_type === 'transporter' ? 'transporter' : 'freight_forwarder',
      });
      await refreshEcosystem();
      addToast({
        title: `Clarification sent to ${clarifyQuote.provider_name}`,
        variant: 'success',
      });
      setClarifyQuote(null);
      setClarifyNote('');
    } catch (err) {
      addToast({
        title: 'Unable to send clarification',
        description: err instanceof Error ? err.message : 'Action failed.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#DDD8D0] pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Multi-Forwarder Commercial Evaluation
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            Quotation Comparison & Selection
          </h1>
          <p className="mt-1 text-sm text-[#77736D]">
            {user.role === 'exporter'
              ? 'Compare total landed freight quotes, transit speed, included/excluded charges, and select your Primary Freight Forwarder.'
              : 'Review your submitted freight quotations and selection history.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-sm border border-[#DDD8D0] bg-white p-0.5 text-xs">
            {(
              [
                ['freight_forwarder', 'Forwarder Quotes'],
                ['transporter', 'Transporter Quotes'],
                ['all', 'All'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setQuoteTypeFilter(key)}
                className={`rounded-sm px-2.5 py-1.5 font-medium transition-colors ${
                  quoteTypeFilter === key
                    ? 'bg-[#1A1A1A] text-white'
                    : 'text-[#4F4B45] hover:bg-[#FAF8F5]'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          {shipments.length > 0 && (
            <select
              value={activeShipmentId}
              onChange={(e) => setSelectedShipmentId(e.target.value)}
              className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs font-medium text-[#1A1A1A]"
            >
              {shipments.map((s) => (
                <option key={s.shipment_id} value={s.shipment_id}>
                  {s.shipment_id} — {s.shipment_name}
                </option>
              ))}
            </select>
          )}
          {user.role === 'exporter' && (
            <Link
              to="/providers"
              className="rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
            >
              + Request More Quotes
            </Link>
          )}
        </div>
      </div>

      {/* Primary Forwarder Banner if already selected */}
      {activeShipment?.assigned_providers?.freight_forwarder && (
        <div className="flex items-center justify-between rounded-sm border border-[#B7DBC6] bg-[#EBF5EF] px-4 py-3 text-xs text-[#28734D]">
          <div className="flex items-center gap-2">
            <Award className="h-4 w-4 shrink-0" />
            <span>
              Primary Freight Forwarder assigned:{' '}
              <strong>{activeShipment.assigned_providers.freight_forwarder.company_name}</strong>{' '}
              (Quotation {activeShipment.assigned_providers.freight_forwarder.quotation_id || 'Selected'})
            </span>
          </div>
          <Link to="/service-requests" className="underline font-medium">
            Manage Service Requests
          </Link>
        </div>
      )}

      {visibleQuotes.length === 0 ? (
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-10 text-center">
          <Scale className="mx-auto h-8 w-8 text-[#77736D]" />
          <p className="mt-2 font-serif text-lg font-medium text-[#1A1A1A]">
            No quotations submitted for this shipment yet
          </p>
          <p className="mt-1 text-xs text-[#77736D]">
            Send freight quotation requests to multiple Freight Forwarders from the Service Provider Directory.
          </p>
        </div>
      ) : (
        <>
          {/* Side-by-side comparison cards */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {visibleQuotes.map((quote) => {
              const isAccepted = quote.status === 'accepted';
              const isActionable = quote.status === 'submitted' || quote.status === 'revised';
              const providerInfo = providerMap[quote.provider_id];
              const canDecide =
                isActionable &&
                ((quote.quotation_type === 'freight_forwarder' && user.role === 'exporter') ||
                  (quote.quotation_type === 'transporter' &&
                    (user.role === 'freight_forwarder' || user.role === 'exporter')));
              return (
                <div
                  key={quote.quotation_id}
                  className={`flex flex-col justify-between rounded-sm border bg-white p-5 ${
                    isAccepted ? 'border-[#28734D] ring-1 ring-[#28734D]' : 'border-[#DDD8D0]'
                  }`}
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-mono text-[11px] text-[#77736D]">
                          {quote.quotation_id}
                          {quote.revision_number > 1 ? ` · v${quote.revision_number}` : ''}
                        </p>
                        <h3 className="mt-0.5 font-serif text-lg font-semibold text-[#1A1A1A]">
                          {quote.provider_name}
                        </h3>
                        <p className="mt-0.5 text-[11px] text-[#77736D]">
                          {providerInfo?.rating !== null && providerInfo?.rating !== undefined ? (
                            <span className="inline-flex items-center gap-1 text-[#1A1A1A] font-medium">
                              <Star className="h-3 w-3 fill-[#D94E28] text-[#D94E28]" />
                              {providerInfo.rating.toFixed(1)} ({providerInfo.review_count} reviews)
                            </span>
                          ) : (
                            'Not yet rated'
                          )}
                        </p>
                      </div>
                      <span
                        className={`rounded-sm px-2 py-0.5 text-[11px] font-medium uppercase ${
                          STATUS_STYLE[quote.status]
                        }`}
                      >
                        {quote.status}
                      </span>
                    </div>

                    <div className="border-y border-[#EEEAE2] py-3 flex items-baseline justify-between">
                      <div>
                        <span className="text-[11px] uppercase tracking-[0.12em] text-[#77736D]">
                          Estimated Cost {quote.is_estimate ? '(Estimate)' : ''}
                        </span>
                        <p className="font-serif text-2xl font-semibold text-[#1A1A1A]">
                          {quote.currency} {quote.total_cost.toLocaleString()}
                        </p>
                      </div>
                      <div className="text-right">
                        <span className="text-[11px] uppercase tracking-[0.12em] text-[#77736D]">
                          Transit Time
                        </span>
                        <p className="flex items-center justify-end gap-1 text-sm font-semibold text-[#1A1A1A]">
                          <Clock className="h-3.5 w-3.5 text-[#D94E28]" />
                          {quote.transit_time_days} Days
                        </p>
                      </div>
                    </div>

                    {(quote.freight_charges != null ||
                      quote.transport_charges != null ||
                      quote.handling_charges != null ||
                      quote.customs_charges != null ||
                      quote.other_charges != null) && (
                      <div className="grid grid-cols-2 gap-x-3 gap-y-1 rounded-sm bg-[#FAF8F5] p-2.5 text-[11px]">
                        {quote.freight_charges != null && (
                          <div className="flex justify-between">
                            <span className="text-[#77736D]">Freight:</span>
                            <span className="font-medium">{quote.currency} {quote.freight_charges.toLocaleString()}</span>
                          </div>
                        )}
                        {quote.transport_charges != null && (
                          <div className="flex justify-between">
                            <span className="text-[#77736D]">Transport:</span>
                            <span className="font-medium">{quote.currency} {quote.transport_charges.toLocaleString()}</span>
                          </div>
                        )}
                        {quote.handling_charges != null && (
                          <div className="flex justify-between">
                            <span className="text-[#77736D]">Handling:</span>
                            <span className="font-medium">{quote.currency} {quote.handling_charges.toLocaleString()}</span>
                          </div>
                        )}
                        {quote.customs_charges != null && (
                          <div className="flex justify-between">
                            <span className="text-[#77736D]">Customs:</span>
                            <span className="font-medium">{quote.currency} {quote.customs_charges.toLocaleString()}</span>
                          </div>
                        )}
                        {quote.other_charges != null && (
                          <div className="flex justify-between">
                            <span className="text-[#77736D]">Other:</span>
                            <span className="font-medium">{quote.currency} {quote.other_charges.toLocaleString()}</span>
                          </div>
                        )}
                      </div>
                    )}

                    <p className="text-xs text-[#4F4B45] leading-relaxed">
                      {quote.service_details}
                    </p>
                    {(quote.carrier_or_shipping_line || quote.vessel_or_flight_info) && (
                      <p className="text-xs font-medium text-[#1A1A1A]">
                        Carrier / Schedule: {[quote.carrier_or_shipping_line, quote.vessel_or_flight_info].filter(Boolean).join(' · ')}
                      </p>
                    )}
                    {quote.airline_name && (
                      <p className="text-xs font-medium text-[#1A1A1A]">
                        Airline & Routing: {quote.airline_name}
                        {quote.flight_routing ? ` · ${quote.flight_routing}` : ''}
                        {quote.rate_per_kg ? ` · ${quote.currency} ${quote.rate_per_kg}/kg` : ''}
                      </p>
                    )}

                    <div className="space-y-1.5 text-xs">
                      <p className="font-medium text-[#28734D]">
                        Included: {quote.included_charges.join(', ') || 'Standard freight'}
                      </p>
                      <p className="text-[#77736D]">
                        Excluded: {quote.excluded_charges.join(', ') || 'None specified'}
                      </p>
                      <p className="text-[#77736D]">Valid until: {quote.validity_until}</p>
                      <p className="flex items-start gap-1 text-[#4F4B45]">
                        <FileText className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#77736D]" />
                        {quote.terms}
                      </p>
                    </div>
                  </div>

                  {canDecide && (
                    <div className="mt-5 space-y-2">
                      <button
                        type="button"
                        disabled={busyId === quote.quotation_id}
                        onClick={() => void handleAcceptQuotation(quote)}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        {busyId === quote.quotation_id
                          ? 'Assigning...'
                          : quote.quotation_type === 'transporter'
                            ? 'Select & Assign Transporter'
                            : 'Accept & Assign Primary Forwarder'}
                      </button>
                      <div className="grid grid-cols-2 gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setClarifyQuote(quote);
                            setClarifyNote('');
                          }}
                          className="inline-flex items-center justify-center gap-1 rounded-sm border border-[#DDD8D0] px-3 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
                        >
                          <HelpCircle className="h-3.5 w-3.5" /> Clarify
                        </button>
                        <button
                          type="button"
                          disabled={busyId === quote.quotation_id}
                          onClick={() => void handleRejectQuotation(quote)}
                          className="inline-flex items-center justify-center gap-1 rounded-sm border border-[#EBBAB0] px-3 py-1.5 text-xs font-medium text-[#C44835] hover:bg-[#FDF0ED]"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          {clarifyQuote && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
              <form
                onSubmit={handleAskClarification}
                className="w-full max-w-md rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-4"
              >
                <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                  Ask Clarification — {clarifyQuote.provider_name}
                </h3>
                <textarea
                  required
                  rows={3}
                  value={clarifyNote}
                  onChange={(e) => setClarifyNote(e.target.value)}
                  placeholder="Ask about port handling exclusions, free days, or schedule validity..."
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setClarifyQuote(null)}
                    className="rounded-sm border border-[#DDD8D0] px-3.5 py-2 text-xs font-medium"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={busyId === clarifyQuote.quotation_id}
                    className="rounded-sm bg-[#1A1A1A] px-4 py-2 text-xs font-medium text-white"
                  >
                    Send Message
                  </button>
                </div>
              </form>
            </div>
          )}
        </>
      )}
    </div>
  );
};
