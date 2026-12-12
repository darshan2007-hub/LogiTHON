import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, MessageSquare, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { BookingRequest } from '../../types';
import { formatShortDate, formatWeight } from '../../utils/formatters';

export const BookingRequestsPage: React.FC = () => {
  const { bookings, respondToBooking } = useApp();
  const [clarifyTarget, setClarifyTarget] = useState<BookingRequest | null>(null);
  const [remarks, setRemarks] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);

  const handleAction = async (
    bookingId: string,
    status: BookingRequest['status'],
    note?: string
  ) => {
    setBusyId(bookingId);
    try {
      await respondToBooking(bookingId, status, note);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Shipping Line — Carrier Allocation"
        title="Booking Requests"
        description="Review incoming ocean booking requests, verify equipment specs, and confirm or request clarification on sailing slots."
      />

      <div className="space-y-4">
        {bookings.length === 0 ? (
          <EmptyState
            title="No shipping line booking requests yet."
            description="Incoming ocean booking requests sent to your shipping line will appear here."
          />
        ) : bookings.map((bk) => (
          <div key={bk.id} className="border border-[#DDD8D0] bg-white p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DDD8D0] pb-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="font-mono text-xs font-semibold text-[#D94E28]">
                  {bk.bookingRef}
                </span>
                <span className="font-mono text-xs text-[#77736D]">· {bk.shipmentRef}</span>
                <StatusBadge status={bk.status} />
              </div>
              <span className="text-xs text-[#77736D]">
                Preferred Sailing: <strong className="text-[#1A1A1A]">{formatShortDate(bk.preferredSailingDate)}</strong>
              </span>
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
              <div className="md:col-span-6 space-y-1">
                <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                  {bk.cargoDescription}
                </h2>
                <p className="text-xs text-[#57534E]">
                  Exporter: <strong className="text-[#1A1A1A]">{bk.exporter}</strong> · Forwarder: <strong className="text-[#1A1A1A]">{bk.forwarder}</strong>
                </p>
                <p className="text-xs text-[#77736D] pt-1">
                  Instructions: {bk.specialInstructions}
                </p>
              </div>

              <div className="md:col-span-6 grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">POL → POD</span>
                  <p className="font-medium text-[#1A1A1A]">
                    {bk.originPort} → {bk.destinationPort}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Weight &amp; Pkgs</span>
                  <p className="font-medium tabular-nums">
                    {formatWeight(bk.weightKg)} · {bk.packages}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Equipment</span>
                  <p className="font-medium text-[#1A1A1A]">{bk.containerType}</p>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[#DDD8D0]">
              <Link
                to={`/shipments/${bk.shipmentId}`}
                className="text-xs font-medium text-[#1A1A1A] hover:text-[#D94E28] underline underline-offset-4"
              >
                Inspect Shipment Workspace
              </Link>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setClarifyTarget(bk);
                    setRemarks(bk.remarks ?? '');
                  }}
                  className="inline-flex items-center gap-1.5 rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  <MessageSquare className="h-3.5 w-3.5" />
                  Request Clarification
                </button>
                <button
                  type="button"
                  disabled={busyId === bk.id}
                  onClick={() => void handleAction(bk.id, 'Rejected', 'Vessel deck slot full on requested ETD.')}
                  className="inline-flex items-center gap-1.5 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-1.5 text-xs font-medium text-[#B42318] hover:bg-[#f9e1dc] disabled:opacity-50"
                >
                  <X className="h-3.5 w-3.5" />
                  Reject
                </button>
                <button
                  type="button"
                  disabled={busyId === bk.id}
                  onClick={() => void handleAction(bk.id, 'Confirmed', 'Booking confirmed on scheduled vessel loop.')}
                  className="inline-flex items-center gap-1.5 rounded-sm bg-[#1E5631] px-4 py-1.5 text-xs font-medium text-white hover:bg-[#174427] disabled:opacity-50"
                >
                  <Check className="h-3.5 w-3.5" />
                  {busyId === bk.id ? 'Saving...' : 'Accept Booking'}
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>

      {clarifyTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-[#1A1A1A]/45" onClick={() => setClarifyTarget(null)} />
          <div className="relative z-10 w-full max-w-md border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4">
            <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Request Clarification — {clarifyTarget.bookingRef}
            </h3>
            <textarea
              rows={3}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder="Specify missing cargo dims, DG code, or cut-off confirmation..."
              className="w-full rounded-sm border border-[#DDD8D0] bg-white p-3 text-xs"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setClarifyTarget(null)}
                className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busyId === clarifyTarget.id}
                onClick={() => {
                  const target = clarifyTarget;
                  setClarifyTarget(null);
                  void handleAction(target.id, 'Info Requested', remarks);
                }}
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white disabled:opacity-50"
              >
                Send Request
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
