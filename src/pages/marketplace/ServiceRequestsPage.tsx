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
import {
  respondServiceRequestApi,
  reviseQuotationApi,
  submitQuotationApi,
} from '../../services/ecosystemApi';
import { QuotationRecord, ServiceRequestRecord, ServiceRequestStatus } from '../../types';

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
  const [editingQuote, setEditingQuote] = useState<QuotationRecord | null>(null);
  const [currency, setCurrency] = useState('INR');
  const [freightCharges, setFreightCharges] = useState('');
  const [transportCharges, setTransportCharges] = useState('');
  const [handlingCharges, setHandlingCharges] = useState('');
  const [customsCharges, setCustomsCharges] = useState('');
  const [otherCharges, setOtherCharges] = useState('');
  const [totalCost, setTotalCost] = useState('');
  const [transitDays, setTransitDays] = useState('');
  const [serviceDetails, setServiceDetails] = useState('');
  const [carrierOrLine, setCarrierOrLine] = useState('');
  const [vesselOrFlight, setVesselOrFlight] = useState('');
  const [includedCharges, setIncludedCharges] = useState('');
  const [excludedCharges, setExcludedCharges] = useState('');
  const [validityUntil, setValidityUntil] = useState('');
  const [terms, setTerms] = useState('Standard DCSA / FIATA terms apply.');
  const [airlineName, setAirlineName] = useState('');
  const [flightRouting, setFlightRouting] = useState('');
  const [ratePerKg, setRatePerKg] = useState('');
  const [revisionNote, setRevisionNote] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);

  const quotations = useMemo(
    () => ecosystemOverview?.quotations ?? [],
    [ecosystemOverview]
  );

  const requests = useMemo(() => {
    const items = ecosystemOverview?.service_requests ?? [];
    if (statusFilter === 'all') return items;
    return items.filter((r) => r.status === statusFilter);
  }, [ecosystemOverview, statusFilter]);

  const handleRespond = async (
    req: ServiceRequestRecord,
    action: 'accept' | 'reject' | 'request_info',
    available?: boolean
  ) => {
    setBusyId(req.request_id);
    try {
      const note =
        action === 'request_info'
          ? 'Please confirm HS code, gross weight, and stuffing schedule.'
          : action === 'accept'
            ? req.service_category === 'cargo_transportation'
              ? 'Available to inspect & submit transport quote / vehicle assignment.'
              : 'Service request accepted; ready to coordinate.'
            : 'Capacity unavailable for requested sailings or schedule.';
      await respondServiceRequestApi(
        user.id,
        user.role,
        req.request_id,
        action,
        note,
        available,
        available === undefined ? '' : available ? 'Available for requested pickup date' : 'Unavailable'
      );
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

  const openQuoteModal = (req: ServiceRequestRecord, existingQuote?: QuotationRecord) => {
    setQuoteModalReq(req);
    setEditingQuote(existingQuote ?? null);
    setCurrency(existingQuote?.currency || 'INR');
    setFreightCharges(existingQuote?.freight_charges ? String(existingQuote.freight_charges) : '');
    setTransportCharges(existingQuote?.transport_charges ? String(existingQuote.transport_charges) : '');
    setHandlingCharges(existingQuote?.handling_charges ? String(existingQuote.handling_charges) : '');
    setCustomsCharges(existingQuote?.customs_charges ? String(existingQuote.customs_charges) : '');
    setOtherCharges(existingQuote?.other_charges ? String(existingQuote.other_charges) : '');
    setTotalCost(existingQuote ? String(existingQuote.total_cost) : '');
    setTransitDays(existingQuote ? String(existingQuote.transit_time_days) : '');
    setServiceDetails(existingQuote?.service_details || '');
    setCarrierOrLine(existingQuote?.carrier_or_shipping_line || '');
    setVesselOrFlight(existingQuote?.vessel_or_flight_info || '');
    setIncludedCharges(existingQuote?.included_charges.join(', ') || '');
    setExcludedCharges(existingQuote?.excluded_charges.join(', ') || '');
    setValidityUntil(existingQuote?.validity_until || '');
    setTerms(existingQuote?.terms || 'Standard DCSA / FIATA terms apply.');
    setAirlineName(existingQuote?.airline_name || '');
    setFlightRouting(existingQuote?.flight_routing || '');
    setRatePerKg(existingQuote?.rate_per_kg ? String(existingQuote.rate_per_kg) : '');
    setRevisionNote('');
  };

  const computedItemizedSum =
    (Number(freightCharges) || 0) +
    (Number(transportCharges) || 0) +
    (Number(handlingCharges) || 0) +
    (Number(customsCharges) || 0) +
    (Number(otherCharges) || 0);

  const handleSubmitQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quoteModalReq) return;
    const finalTotal = Number(totalCost) || computedItemizedSum;
    if (!finalTotal || finalTotal <= 0) {
      addToast({
        title: 'Enter a valid cost',
        description: 'Provide itemized charges or total estimated cost.',
        variant: 'error',
      });
      return;
    }
    setBusyId(quoteModalReq.request_id);
    try {
      if (editingQuote) {
        await reviseQuotationApi(user.id, user.role, editingQuote.quotation_id, {
          freight_charges: Number(freightCharges) || undefined,
          transport_charges: Number(transportCharges) || undefined,
          handling_charges: Number(handlingCharges) || undefined,
          customs_charges: Number(customsCharges) || undefined,
          other_charges: Number(otherCharges) || undefined,
          total_cost: finalTotal,
          transit_time_days: Number(transitDays) || 1,
          service_details: serviceDetails.trim(),
          carrier_or_shipping_line: carrierOrLine.trim() || undefined,
          vessel_or_flight_info: vesselOrFlight.trim() || undefined,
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
          airline_name: airlineName.trim() || undefined,
          flight_routing: flightRouting.trim() || undefined,
          revision_note: revisionNote.trim() || 'Updated quotation figures.',
        });
        await refreshEcosystem();
        addToast({
          title: `Quotation ${editingQuote.quotation_id} revised`,
          description: `Sent updated estimate to ${quoteModalReq.exporter_name}.`,
          variant: 'success',
        });
      } else {
        await submitQuotationApi(user.id, user.role, {
          service_request_id: quoteModalReq.request_id,
          currency,
          freight_charges: Number(freightCharges) || undefined,
          transport_charges: Number(transportCharges) || undefined,
          handling_charges: Number(handlingCharges) || undefined,
          customs_charges: Number(customsCharges) || undefined,
          other_charges: Number(otherCharges) || undefined,
          total_cost: finalTotal,
          transit_time_days: Number(transitDays) || 1,
          origin: quoteModalReq.origin,
          destination: quoteModalReq.destination,
          service_details:
            serviceDetails.trim() ||
            `Direct corridor handling (${quoteModalReq.origin} -> ${quoteModalReq.destination})`,
          carrier_or_shipping_line: carrierOrLine.trim() || undefined,
          vessel_or_flight_info: vesselOrFlight.trim() || undefined,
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
          airline_name: airlineName.trim() || undefined,
          flight_routing: flightRouting.trim() || undefined,
          rate_per_kg: Number(ratePerKg) > 0 ? Number(ratePerKg) : undefined,
          is_estimate: true,
        });
        await refreshEcosystem();
        addToast({
          title: 'Quotation submitted',
          description: `Sent estimate to ${quoteModalReq.exporter_name}.`,
          variant: 'success',
        });
      }
      setQuoteModalReq(null);
      setEditingQuote(null);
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
            No quotation requests yet.
          </p>
          <p className="mt-1 text-xs text-[#77736D]">
            {user.role === 'exporter'
              ? 'Send a service request from the Service Provider Directory to receive quotations from logistics providers.'
              : 'New exporter service requests assigned to your company will appear here.'}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {requests.map((req) => {
            const isAssignedRecipient = req.provider_user_id === user.id;
            const existingQuote = quotations.find(
              (q) => q.service_request_id === req.request_id && q.provider_user_id === user.id
            );
            const supportsQuote =
              req.service_category === 'freight_quotation' ||
              req.service_category === 'cargo_transportation';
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
                        {supportsQuote && !existingQuote && (
                          <button
                            type="button"
                            disabled={busyId === req.request_id}
                            onClick={() => openQuoteModal(req)}
                            className="inline-flex items-center gap-1 rounded-sm bg-[#D94E28] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
                          >
                            <IndianRupee className="h-3.5 w-3.5" />{' '}
                            {req.service_category === 'cargo_transportation'
                              ? 'Submit Transport Quote'
                              : 'Submit Quotation'}
                          </button>
                        )}
                        {supportsQuote &&
                          existingQuote &&
                          (existingQuote.status === 'submitted' || existingQuote.status === 'revised') && (
                            <button
                              type="button"
                              disabled={busyId === req.request_id}
                              onClick={() => openQuoteModal(req, existingQuote)}
                              className="inline-flex items-center gap-1 rounded-sm border border-[#D94E28] px-3 py-1.5 text-xs font-medium text-[#D94E28] hover:bg-[#F9EAE3]"
                            >
                              <IndianRupee className="h-3.5 w-3.5" /> Revise Quote (v{existingQuote.revision_number})
                            </button>
                          )}
                        <button
                          type="button"
                          disabled={busyId === req.request_id}
                          onClick={() => void handleRespond(req, 'accept', true)}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#28734D] px-3 py-1.5 text-xs font-medium text-[#28734D] hover:bg-[#EBF5EF]"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />{' '}
                          {req.service_category === 'cargo_transportation' ? 'Accept / Available' : 'Accept'}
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
                  {editingQuote
                    ? `Revise Quotation ${editingQuote.quotation_id} (v${editingQuote.revision_number + 1})`
                    : quoteModalReq.service_category === 'cargo_transportation'
                      ? 'Submit Transport Quotation (Estimate)'
                      : 'Submit Freight Quotation (Estimate)'}
                </p>
                <h2 className="mt-1 font-serif text-lg font-semibold text-[#1A1A1A]">
                  {quoteModalReq.shipment_id} — {quoteModalReq.exporter_name}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => {
                  setQuoteModalReq(null);
                  setEditingQuote(null);
                }}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-xs font-medium mb-1">
                  {quoteModalReq.service_category === 'cargo_transportation'
                    ? 'Base Transport Cost'
                    : 'Sea / Air Freight Charges'}
                </label>
                <input
                  type="number"
                  min={0}
                  value={quoteModalReq.service_category === 'cargo_transportation' ? transportCharges : freightCharges}
                  onChange={(e) =>
                    quoteModalReq.service_category === 'cargo_transportation'
                      ? setTransportCharges(e.target.value)
                      : setFreightCharges(e.target.value)
                  }
                  placeholder="0"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              {quoteModalReq.service_category !== 'cargo_transportation' && (
                <div>
                  <label className="block text-xs font-medium mb-1">Transport Charges</label>
                  <input
                    type="number"
                    min={0}
                    value={transportCharges}
                    onChange={(e) => setTransportCharges(e.target.value)}
                    placeholder="0"
                    className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                  />
                </div>
              )}
              <div>
                <label className="block text-xs font-medium mb-1">Handling Charges</label>
                <input
                  type="number"
                  min={0}
                  value={handlingCharges}
                  onChange={(e) => setHandlingCharges(e.target.value)}
                  placeholder="0"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Customs Charges</label>
                <input
                  type="number"
                  min={0}
                  value={customsCharges}
                  onChange={(e) => setCustomsCharges(e.target.value)}
                  placeholder="0"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Other Charges</label>
                <input
                  type="number"
                  min={0}
                  value={otherCharges}
                  onChange={(e) => setOtherCharges(e.target.value)}
                  placeholder="0"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-xs font-medium mb-1">Currency</label>
                <select
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  disabled={Boolean(editingQuote)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                >
                  <option value="INR">INR (₹)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="USD">USD ($)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">
                  Estimated Total Cost *
                  {computedItemizedSum > 0 && !totalCost && (
                    <span className="ml-1 text-[10px] text-[#28734D]">({computedItemizedSum.toLocaleString()})</span>
                  )}
                </label>
                <input
                  type="number"
                  min={1}
                  required={!computedItemizedSum}
                  value={totalCost || (computedItemizedSum > 0 ? String(computedItemizedSum) : '')}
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

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-xs font-medium mb-1">Carrier / Airline (Optional)</label>
                <input
                  type="text"
                  value={airlineName}
                  onChange={(e) => setAirlineName(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Flight / Port Routing</label>
                <input
                  type="text"
                  value={flightRouting}
                  onChange={(e) => setFlightRouting(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Rate / kg (Air)</label>
                <input
                  type="number"
                  value={ratePerKg}
                  onChange={(e) => setRatePerKg(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium mb-1">Carrier / Shipping Line / Fleet</label>
                <input
                  type="text"
                  value={carrierOrLine}
                  onChange={(e) => setCarrierOrLine(e.target.value)}
                  placeholder="e.g. Maersk / Emirates SkyCargo"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Vessel / Voyage or Flight No.</label>
                <input
                  type="text"
                  value={vesselOrFlight}
                  onChange={(e) => setVesselOrFlight(e.target.value)}
                  placeholder="e.g. MV Horizon V-402 / EK-545"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            </div>

            {editingQuote && (
              <div>
                <label className="block text-xs font-medium mb-1">Revision Note</label>
                <input
                  type="text"
                  value={revisionNote}
                  onChange={(e) => setRevisionNote(e.target.value)}
                  placeholder="Reason for updated estimate..."
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-[#DDD8D0] pt-3">
              <button
                type="button"
                onClick={() => {
                  setQuoteModalReq(null);
                  setEditingQuote(null);
                }}
                className="rounded-sm border border-[#DDD8D0] px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyId === quoteModalReq.request_id}
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BC3E22]"
              >
                {editingQuote ? 'Save & Resubmit Revision' : 'Submit Quotation'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
