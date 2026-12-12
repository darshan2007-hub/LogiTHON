import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Award,
  CheckCircle2,
  Clock,
  FileText,
  Scale,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { acceptQuotationApi } from '../../services/ecosystemApi';
import { QuotationRecord, QuotationStatus } from '../../types';

const STATUS_STYLE: Record<QuotationStatus, string> = {
  submitted: 'bg-[#EDF3FC] text-[#1D4ED8]',
  accepted: 'bg-[#EBF5EF] text-[#28734D]',
  unselected: 'bg-[#F0EDE7] text-[#77736D]',
  withdrawn: 'bg-[#FDF0ED] text-[#C44835]',
};

export const QuotationComparisonPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const shipments = ecosystemOverview?.shipments ?? [];
  const allQuotes = ecosystemOverview?.quotations ?? [];

  const [selectedShipmentId, setSelectedShipmentId] = useState<string>(
    shipments.find((s) => s.shipment_id === 'EXP-2026-0419')?.shipment_id ||
      shipments[0]?.shipment_id ||
      ''
  );
  const [acceptingId, setAcceptingId] = useState<string | null>(null);

  const activeShipmentId =
    selectedShipmentId ||
    shipments.find((s) => s.shipment_id === 'EXP-2026-0419')?.shipment_id ||
    shipments[0]?.shipment_id ||
    '';

  const activeShipment = shipments.find((s) => s.shipment_id === activeShipmentId);

  const visibleQuotes = useMemo(() => {
    if (!activeShipmentId) return allQuotes;
    return allQuotes.filter((q) => q.shipment_id === activeShipmentId);
  }, [allQuotes, activeShipmentId]);

  const handleAcceptQuotation = async (quote: QuotationRecord) => {
    setAcceptingId(quote.quotation_id);
    try {
      await acceptQuotationApi(user.id, user.role, quote.quotation_id);
      await refreshEcosystem();
      addToast({
        title: `Primary Freight Forwarder assigned: ${quote.provider_name}`,
        description: `Quotation ${quote.quotation_id} accepted; competing forwarders notified cleanly.`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Unable to accept quotation',
        description: err instanceof Error ? err.message : 'Action denied.',
        variant: 'error',
      });
    } finally {
      setAcceptingId(null);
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

        <div className="flex items-center gap-3">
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
              const isSubmitted = quote.status === 'submitted';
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
                        </p>
                        <h3 className="mt-0.5 font-serif text-lg font-semibold text-[#1A1A1A]">
                          {quote.provider_name}
                        </h3>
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
                          Total Estimated Cost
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

                    <p className="text-xs text-[#4F4B45] leading-relaxed">
                      {quote.service_details}
                    </p>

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

                  {user.role === 'exporter' && isSubmitted && (
                    <button
                      type="button"
                      disabled={acceptingId === quote.quotation_id}
                      onClick={() => void handleAcceptQuotation(quote)}
                      className="mt-5 inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      {acceptingId === quote.quotation_id
                        ? 'Assigning Primary Forwarder...'
                        : 'Select as Primary Forwarder'}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
};
