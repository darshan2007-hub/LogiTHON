import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Clock,
  MapPin,
  Phone,
  RefreshCw,
  ShieldCheck,
  Truck,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { LogiMap } from '../../components/maps/LogiMap';
import { MapMarkerPoint } from '../../data/mapLocations';
import { fetchVehicleTrackingApi } from '../../services/ecosystemApi';
import { VehicleTrackingViewResponse } from '../../types';

export const VehicleTrackingPage: React.FC = () => {
  const { vehicleNumber = '' } = useParams<{ vehicleNumber: string }>();
  const { user } = useApp();
  const decodedVehicleNumber = decodeURIComponent(vehicleNumber);

  const [data, setData] = useState<VehicleTrackingViewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadTracking = useCallback(async () => {
    if (!decodedVehicleNumber) return;
    setLoading(true);
    setError(null);
    try {
      const resp = await fetchVehicleTrackingApi(user.id, user.role, decodedVehicleNumber);
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load vehicle tracking details.');
    } finally {
      setLoading(false);
    }
  }, [decodedVehicleNumber, user.id, user.role]);

  useEffect(() => {
    void loadTracking();
  }, [loadTracking]);

  const gpsMarkers: MapMarkerPoint[] = useMemo(() => {
    if (!data) return [];
    return data.events
      .filter((ev) => ev.latitude != null && ev.longitude != null)
      .map((ev) => ({
        id: ev.event_id,
        label: `${ev.vehicle_number} — ${ev.location}`,
        code: ev.status.toUpperCase(),
        lat: ev.latitude as number,
        lng: ev.longitude as number,
        kind: 'vehicle' as const,
        subtitle: `${ev.source_label} · ${ev.recorded_at.slice(0, 16).replace('T', ' ')}`,
        details: [ev.note || 'Authorized checkpoint recorded'],
      }));
  }, [data]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Inland & Port Handover Tracking"
        title={`Vehicle ${decodedVehicleNumber || 'Tracking'}`}
        description="View verified transport assignment, driver contact, route schedule, and authorized milestone updates."
        actions={
          <div className="flex items-center gap-2">
            <Link
              to="/shipments"
              className="inline-flex items-center gap-1.5 rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back to Shipments
            </Link>
            <button
              type="button"
              onClick={() => void loadTracking()}
              className="inline-flex items-center gap-1.5 rounded-sm bg-[#1A1A1A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#333333]"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </button>
          </div>
        }
      />

      {loading ? (
        <div className="h-48 animate-pulse rounded-sm border border-[#DDD8D0] bg-white p-6" />
      ) : error || !data ? (
        <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] p-6 text-xs text-[#B42318] space-y-2">
          <p className="font-semibold text-sm">Vehicle Tracking Unavailable</p>
          <p>{error || 'No authorized tracking record found for this vehicle.'}</p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Honest Live vs Manual Banner */}
          <div
            className={`flex items-start gap-3 rounded-sm border px-4 py-3 text-xs ${
              data.live_gps_available
                ? 'border-[#B7DBC6] bg-[#EBF5EF] text-[#28734D]'
                : 'border-[#EFE2CE] bg-[#FEF7EA] text-[#8F5B12]'
            }`}
          >
            {data.live_gps_available ? (
              <ShieldCheck className="h-4 w-4 shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            )}
            <div>
              <p className="font-semibold">
                {data.live_gps_available
                  ? 'Live Telematics Feed Active'
                  : 'Live GPS Tracking Unavailable — Authorized Manual Updates'}
              </p>
              <p className="mt-0.5">{data.tracking_status_banner}</p>
            </div>
          </div>

          {/* Core Vehicle & Driver Card + Shipment Card */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-7 rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EEEAE2] pb-3">
                <div className="flex items-center gap-2">
                  <Truck className="h-4 w-4 text-[#D94E28]" />
                  <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                    {data.vehicle.vehicle_number} · {data.vehicle.vehicle_type}
                  </h2>
                </div>
                <span className="rounded-sm bg-[#1A1A1A] px-2.5 py-1 text-[11px] font-semibold uppercase text-white">
                  {data.vehicle.current_status.replace(/_/g, ' ')}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-4 text-xs sm:grid-cols-3">
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Transport Company</span>
                  <p className="mt-0.5 font-semibold text-[#1A1A1A]">
                    {data.vehicle.transport_company_name}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Driver Name</span>
                  <p className="mt-0.5 font-semibold text-[#1A1A1A]">
                    {data.vehicle.driver_name}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Driver Contact</span>
                  <p className="mt-0.5 flex items-center gap-1 font-medium text-[#1A1A1A]">
                    <Phone className="h-3 w-3 text-[#D94E28]" />
                    {data.vehicle.driver_contact}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Vehicle Capacity</span>
                  <p className="mt-0.5 font-medium text-[#1A1A1A]">
                    {data.vehicle.vehicle_capacity}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Pickup Location</span>
                  <p className="mt-0.5 font-medium text-[#1A1A1A]">
                    {data.vehicle.pickup_location}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Port / Airport Delivery</span>
                  <p className="mt-0.5 font-medium text-[#1A1A1A]">
                    {data.vehicle.delivery_destination}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Departure / Arrival</span>
                  <p className="mt-0.5 font-medium text-[#1A1A1A]">
                    {data.vehicle.expected_departure_time || 'TBD'} →{' '}
                    {data.vehicle.expected_arrival_time || 'TBD'}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Last Known Location</span>
                  <p className="mt-0.5 font-semibold text-[#D94E28]">
                    {data.vehicle.last_known_location}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Confirmed By</span>
                  <p className="mt-0.5 font-medium text-[#28734D]">
                    {data.vehicle.confirmed_by_name || 'Pending Forwarder Review'}
                  </p>
                </div>
              </div>
            </div>

            <div className="lg:col-span-5 rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-3">
                <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                  Linked Shipment
                </h2>
                <Link
                  to={`/shipments/${data.shipment.shipment_id}`}
                  className="font-medium text-[#D94E28] hover:underline"
                >
                  Open Workspace →
                </Link>
              </div>
              <p className="font-mono font-semibold text-[#1A1A1A]">
                {data.shipment.shipment_id} · {data.shipment.transport_mode}
              </p>
              <p className="font-medium text-[#1A1A1A]">{data.shipment.shipment_name}</p>
              <p className="text-[#4F4B45]">
                Cargo: {data.shipment.cargo_name} ({data.shipment.gross_weight_kg.toLocaleString()} kg)
              </p>
              <p className="text-[#4F4B45]">
                Corridor: {data.shipment.origin_port} → {data.shipment.destination_port}
              </p>
              <p className="text-[#77736D]">
                Exporter: {data.shipment.exporter_name}
              </p>
              {data.vehicle.tracking_reference_id && (
                <p className="font-mono text-[11px] text-[#77736D]">
                  Integration Ref: {data.vehicle.tracking_reference_id}
                </p>
              )}
            </div>
          </div>

          {gpsMarkers.length > 0 && (
            <LogiMap
              title={`Verified GPS Checkpoints — ${data.vehicle.vehicle_number}`}
              subtitle="Displaying only coordinates actually reported by integrated GPS checkpoints."
              badgeText="Verified GPS Points"
              markers={gpsMarkers}
              paths={[]}
              heightClass="h-[260px]"
            />
          )}

          {/* Tracking Timeline */}
          <div className="rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-4">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A] border-b border-[#EEEAE2] pb-3">
              Tracking Status Timeline ({data.events.length})
            </h2>
            {data.events.length === 0 ? (
              <p className="rounded-sm bg-[#FAF8F5] p-6 text-center text-xs text-[#77736D]">
                Vehicle details confirmed. No transit checkpoint events recorded yet.
              </p>
            ) : (
              <div className="space-y-3">
                {data.events.map((ev) => (
                  <div
                    key={ev.event_id}
                    className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-4 text-xs space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="rounded-sm bg-[#1A1A1A] px-2 py-0.5 text-[10px] font-semibold uppercase text-white">
                        {ev.status.replace(/_/g, ' ')}
                      </span>
                      <span className="inline-flex items-center gap-1.5 text-[11px] text-[#77736D]">
                        <Clock className="h-3 w-3" />
                        {ev.recorded_at.slice(0, 16).replace('T', ' ')} · {ev.source_label}
                      </span>
                    </div>
                    <p className="font-medium text-[#1A1A1A] flex items-center gap-1.5">
                      <MapPin className="h-3.5 w-3.5 text-[#D94E28]" />
                      {ev.location}
                    </p>
                    {ev.note && <p className="text-[#4F4B45]">{ev.note}</p>}
                    {ev.estimated_arrival && (
                      <p className="text-[11px] text-[#28734D]">
                        Updated ETA: {ev.estimated_arrival}
                      </p>
                    )}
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
