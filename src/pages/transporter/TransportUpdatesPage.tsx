import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { MapPin, Truck } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/common/EmptyState';
import { recordVehicleTrackingApi } from '../../services/ecosystemApi';
import { VehicleTrackingStatus } from '../../types';

const TRACKING_STAGES: Array<{ value: VehicleTrackingStatus; label: string }> = [
  { value: 'assigned', label: 'Vehicle Assigned' },
  { value: 'en_route_to_pickup', label: 'En Route to Pickup' },
  { value: 'cargo_picked_up', label: 'Cargo Picked Up' },
  { value: 'in_transit', label: 'In Transit' },
  { value: 'reached_port_or_airport', label: 'Reached Port / Airport' },
  { value: 'delivered', label: 'Delivered / Handed Over' },
  { value: 'delay_reported', label: 'Delay Reported' },
];

export const TransportUpdatesPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();

  const vehicles = useMemo(
    () => ecosystemOverview?.vehicles ?? [],
    [ecosystemOverview]
  );
  const events = useMemo(
    () => ecosystemOverview?.vehicle_tracking_events ?? [],
    [ecosystemOverview]
  );

  const [selectedVehicleId, setSelectedVehicleId] = useState('');
  const activeVehicle =
    vehicles.find((v) => v.vehicle_id === selectedVehicleId) ?? vehicles[0] ?? null;

  const [newStatus, setNewStatus] = useState<VehicleTrackingStatus>('en_route_to_pickup');
  const [location, setLocation] = useState('');
  const [eta, setEta] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  const activeEvents = useMemo(
    () =>
      activeVehicle
        ? events.filter((ev) => ev.vehicle_id === activeVehicle.vehicle_id)
        : [],
    [events, activeVehicle]
  );

  const handleRecordUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeVehicle) return;
    setBusy(true);
    try {
      await recordVehicleTrackingApi(user.id, user.role, activeVehicle.shipment_id, {
        status: newStatus,
        location: location.trim() || activeVehicle.pickup_location,
        note: note.trim(),
        estimated_arrival: eta.trim() || undefined,
        source: activeVehicle.gps_available ? 'gps_api' : 'manual_update',
      });
      await refreshEcosystem();
      setNote('');
      addToast({
        title: `Updated ${activeVehicle.vehicle_number}`,
        description: `Recorded ${newStatus.replace(/_/g, ' ')} at ${location || activeVehicle.pickup_location}.`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Tracking update failed',
        description: err instanceof Error ? err.message : 'Unable to save status.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Fleet Execution & Handover"
        title="Transport Updates & Movement Log"
        description="Post authorized manual transport progress updates from factory pickup through port/airport cargo handover."
        actions={
          vehicles.length > 0 ? (
            <select
              aria-label="Select vehicle"
              value={activeVehicle?.vehicle_id ?? ''}
              onChange={(e) => setSelectedVehicleId(e.target.value)}
              className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs font-medium text-[#1A1A1A]"
            >
              {vehicles.map((v) => (
                <option key={v.vehicle_id} value={v.vehicle_id}>
                  {v.vehicle_number} — {v.shipment_id}
                </option>
              ))}
            </select>
          ) : undefined
        }
      />

      {!activeVehicle ? (
        <EmptyState
          title="No assigned vehicles to update yet"
          description="Submit vehicle details on an assigned transport shipment first under Assigned Pickups."
          action={
            <Link
              to="/assignments"
              className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white"
            >
              Go to My Assignments
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-5 border border-[#DDD8D0] bg-white p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="font-mono text-xs font-semibold text-[#D94E28]">
                  {activeVehicle.vehicle_number} · {activeVehicle.shipment_id}
                </p>
                <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                  Post Tracking Update
                </h2>
              </div>
              <Link
                to={`/tracking/vehicle/${encodeURIComponent(activeVehicle.vehicle_number)}`}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#1A1A1A] underline"
              >
                <Truck className="h-3.5 w-3.5" /> Public Tracker
              </Link>
            </div>

            <div className="rounded-sm border border-[#EFE2CE] bg-[#FEF7EA] p-3 text-[11px] text-[#8F5B12]">
              {activeVehicle.gps_available
                ? `GPS Provider Active: ${activeVehicle.gps_provider || 'Configured Feed'}`
                : 'Live GPS feed unavailable — status updates posted here are clearly labeled as Authorized Manual Updates.'}
            </div>

            <form onSubmit={handleRecordUpdate} className="space-y-3 text-xs">
              <div>
                <label className="block font-medium text-[#1A1A1A] mb-1">Tracking Status *</label>
                <select
                  value={newStatus}
                  onChange={(e) => setNewStatus(e.target.value as VehicleTrackingStatus)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                >
                  {TRACKING_STAGES.map((st) => (
                    <option key={st.value} value={st.value}>
                      {st.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-medium text-[#1A1A1A] mb-1">Current Location *</label>
                <input
                  type="text"
                  required
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g. Sriperumbudur Toll Plaza / Chennai CFS Gate 4"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block font-medium text-[#1A1A1A] mb-1">Updated ETA (Optional)</label>
                <input
                  type="text"
                  value={eta}
                  onChange={(e) => setEta(e.target.value)}
                  placeholder="YYYY-MM-DD HH:MM"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block font-medium text-[#1A1A1A] mb-1">Checkpoint Remarks</label>
                <textarea
                  rows={3}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Seal check verified, gate-in token received, or traffic delay note..."
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-sm bg-[#D94E28] py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
              >
                {busy ? 'Recording Update...' : 'Post Authorized Tracking Update'}
              </button>
            </form>
          </div>

          <div className="xl:col-span-7 border border-[#DDD8D0] bg-white p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
              <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                Recorded Movement Timeline ({activeEvents.length})
              </h2>
              <span className="text-xs text-[#77736D]">
                Last known: <strong className="text-[#1A1A1A]">{activeVehicle.last_known_location}</strong>
              </span>
            </div>

            {activeEvents.length === 0 ? (
              <p className="rounded-sm bg-[#FAF8F5] p-6 text-center text-xs text-[#77736D]">
                No checkpoint events posted yet. Record pickup or transit progress on the left.
              </p>
            ) : (
              <div className="space-y-3">
                {activeEvents.map((ev) => (
                  <div key={ev.event_id} className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-4 text-xs space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="rounded-sm bg-[#1A1A1A] px-2 py-0.5 text-[10px] font-semibold uppercase text-white">
                        {ev.status.replace(/_/g, ' ')}
                      </span>
                      <span className="text-[11px] text-[#77736D]">
                        {ev.recorded_at.slice(0, 16).replace('T', ' ')} · {ev.source_label}
                      </span>
                    </div>
                    <p className="font-medium text-[#1A1A1A] flex items-center gap-1.5 pt-1">
                      <MapPin className="h-3.5 w-3.5 text-[#D94E28]" />
                      {ev.location}
                    </p>
                    {ev.note && <p className="text-[#4F4B45]">{ev.note}</p>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
