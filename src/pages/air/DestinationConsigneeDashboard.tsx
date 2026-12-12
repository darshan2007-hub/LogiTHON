import React, { useState } from 'react';
import { CheckCircle2, FileText, MapPin, PackageCheck } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import {
  recordGroundHandlingApi,
  updateMilestoneApi,
} from '../../services/ecosystemApi';

export const DestinationConsigneeDashboard: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const shipments = ecosystemOverview?.shipments ?? [];
  const bookings = ecosystemOverview?.air_bookings ?? [];
  const docs = ecosystemOverview?.documents ?? [];
  const [busyId, setBusyId] = useState<string | null>(null);

  const isDestAgent = user.role === 'destination_agent';

  const handleConfirmDelivery = async (shipmentId: string) => {
    setBusyId(shipmentId);
    try {
      if (isDestAgent) {
        await recordGroundHandlingApi(user.id, user.role, {
          shipment_id: shipmentId,
          operation_type: 'cargo_release',
          terminal_location: 'Destination Cargo Release Bay',
          packages_accepted: 40,
          security_screening_status: 'cleared',
          screening_method: 'Import Customs Release',
          remarks: 'Cargo released to consignee.',
        }).catch(() => {});
      }
      await updateMilestoneApi(
        user.id,
        user.role,
        shipmentId,
        'DELIVERED',
        `Delivery confirmed by ${user.company}.`
      );
      await refreshEcosystem();
      addToast({ title: `Delivery confirmed for ${shipmentId}`, variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Unable to update delivery',
        description: err instanceof Error ? err.message : 'Check milestone permissions.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-[#DDD8D0] pb-5">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
          {isDestAgent ? 'Destination Agent Workspace' : 'Importer / Consignee Workspace'} · {user.company}
        </p>
        <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
          {isDestAgent
            ? 'Destination Receiving, Release & Final Delivery'
            : 'Inbound Consignments & Release Tracking'}
        </h1>
        <p className="mt-1 text-sm text-[#77736D]">
          Monitor arriving flights &amp; vessels, verify import clearance releases, and confirm final consignee delivery.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Inbound Shipments</span>
            <MapPin className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {shipments.length}
          </p>
        </div>
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Active Flight Arrivals</span>
            <PackageCheck className="h-4 w-4 text-[#28734D]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {bookings.length}
          </p>
        </div>
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Accessible Docs</span>
            <FileText className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {docs.length}
          </p>
        </div>
      </div>

      <div className="rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-3">
        <h2 className="font-serif text-lg font-semibold text-[#1A1A1A] border-b border-[#EEEAE2] pb-2">
          Consignments Assigned for Arrival &amp; Delivery
        </h2>
        {shipments.length === 0 ? (
          <p className="py-8 text-center text-xs text-[#77736D]">
            No inbound consignments assigned to your account yet.
          </p>
        ) : (
          shipments.map((s) => (
            <div
              key={s.shipment_id}
              className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-4 flex flex-col gap-3 md:flex-row md:items-center md:justify-between text-xs"
            >
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-[#1A1A1A]">
                    {s.shipment_id} — {s.shipment_name}
                  </span>
                  <span className="rounded-sm bg-[#EDF3FC] px-2 py-0.5 text-[10px] font-medium text-[#1D4ED8]">
                    {s.transport_mode}
                  </span>
                </div>
                <p className="mt-1 text-[#4F4B45]">
                  {s.origin_port} → {s.destination_port} · Current Milestone: <strong>{s.current_milestone}</strong>
                </p>
                {s.consignee_details && (
                  <p className="mt-0.5 text-[#77736D]">Consignee: {s.consignee_details}</p>
                )}
              </div>
              <button
                type="button"
                disabled={busyId === s.shipment_id || s.current_milestone === 'DELIVERED'}
                onClick={() => void handleConfirmDelivery(s.shipment_id)}
                className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {s.current_milestone === 'DELIVERED' ? 'Delivered' : 'Confirm Final Delivery'}
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
