import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Truck, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/common/SearchInput';
import { EmptyState } from '../../components/common/EmptyState';
import { respondServiceRequestApi, submitVehicleDetailsApi } from '../../services/ecosystemApi';
import { formatShortDate, formatWeight } from '../../utils/formatters';

export const MyAssignmentsPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();

  const assignedShipments = useMemo(() => {
    const all = ecosystemOverview?.shipments ?? [];
    return all.filter(
      (s) => s.assigned_providers?.transporter?.provider_user_id === user.id
    );
  }, [ecosystemOverview, user.id]);

  const pendingTransportRequests = useMemo(() => {
    return (ecosystemOverview?.service_requests ?? []).filter(
      (r) =>
        r.provider_user_id === user.id &&
        r.service_category === 'cargo_transportation' &&
        (r.status === 'pending' || r.status === 'info_requested')
    );
  }, [ecosystemOverview, user.id]);

  const vehiclesByShipment = useMemo(() => {
    const map: Record<string, NonNullable<typeof ecosystemOverview>['vehicles'][number]> = {};
    (ecosystemOverview?.vehicles ?? []).forEach((v) => {
      map[v.shipment_id] = v;
    });
    return map;
  }, [ecosystemOverview]);

  const [search, setSearch] = useState('');
  const [selectedShipmentId, setSelectedShipmentId] = useState<string>('');
  const [busy, setBusy] = useState(false);

  const activeShipment =
    assignedShipments.find((s) => s.shipment_id === selectedShipmentId) ??
    assignedShipments[0] ??
    null;
  const activeVehicle = activeShipment ? vehiclesByShipment[activeShipment.shipment_id] : undefined;

  // Vehicle assignment form fields
  const [vehicleNumber, setVehicleNumber] = useState('');
  const [vehicleType, setVehicleType] = useState('40ft Container Truck');
  const [vehicleCapacity, setVehicleCapacity] = useState('22,000 kg');
  const [driverName, setDriverName] = useState('');
  const [driverContact, setDriverContact] = useState('');
  const [pickupLocation, setPickupLocation] = useState('');
  const [deliveryDestination, setDeliveryDestination] = useState('');
  const [expectedDeparture, setExpectedDeparture] = useState('');
  const [expectedArrival, setExpectedArrival] = useState('');
  const [trackingReferenceId, setTrackingReferenceId] = useState('');
  const [gpsAvailable, setGpsAvailable] = useState(false);
  const [gpsProvider, setGpsProvider] = useState('');

  const selectShipment = (shipmentId: string) => {
    setSelectedShipmentId(shipmentId);
    const shp = assignedShipments.find((s) => s.shipment_id === shipmentId);
    const veh = vehiclesByShipment[shipmentId];
    setVehicleNumber(veh?.vehicle_number ?? '');
    setVehicleType(veh?.vehicle_type ?? '40ft Container Truck');
    setVehicleCapacity(veh?.vehicle_capacity ?? '22,000 kg');
    setDriverName(veh?.driver_name ?? '');
    setDriverContact(veh?.driver_contact ?? '');
    setPickupLocation(veh?.pickup_location ?? shp?.origin ?? '');
    setDeliveryDestination(veh?.delivery_destination ?? shp?.origin_port ?? '');
    setExpectedDeparture(veh?.expected_departure_time ?? shp?.cargo_ready_date ?? '');
    setExpectedArrival(veh?.expected_arrival_time ?? shp?.required_service_date ?? '');
    setTrackingReferenceId(veh?.tracking_reference_id ?? '');
    setGpsAvailable(Boolean(veh?.gps_available));
    setGpsProvider(veh?.gps_provider ?? '');
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return assignedShipments.filter((s) => {
      if (!q) return true;
      const veh = vehiclesByShipment[s.shipment_id];
      return (
        s.shipment_id.toLowerCase().includes(q) ||
        s.shipment_name.toLowerCase().includes(q) ||
        s.origin.toLowerCase().includes(q) ||
        s.origin_port.toLowerCase().includes(q) ||
        (veh?.vehicle_number.toLowerCase().includes(q) ?? false)
      );
    });
  }, [assignedShipments, vehiclesByShipment, search]);

  const handleSaveVehicle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeShipment) return;
    setBusy(true);
    try {
      const saved = await submitVehicleDetailsApi(user.id, user.role, activeShipment.shipment_id, {
        vehicle_number: vehicleNumber.trim().toUpperCase(),
        vehicle_type: vehicleType.trim(),
        vehicle_capacity: vehicleCapacity.trim(),
        driver_name: driverName.trim(),
        driver_contact: driverContact.trim(),
        transport_company_name: user.company,
        pickup_location: (pickupLocation || activeShipment.origin).trim(),
        delivery_destination: (deliveryDestination || activeShipment.origin_port).trim(),
        expected_departure_time: expectedDeparture,
        expected_arrival_time: expectedArrival,
        tracking_reference_id: trackingReferenceId.trim() || undefined,
        gps_available: gpsAvailable,
        gps_provider: gpsAvailable ? gpsProvider.trim() || undefined : undefined,
      });
      await refreshEcosystem();
      addToast({
        title: `Vehicle ${saved.vehicle_number} submitted`,
        description: 'Sent to Freight Forwarder for verification and exporter sharing.',
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Vehicle submission failed',
        description: err instanceof Error ? err.message : 'Check registration format & fields.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Transporter Dispatch"
        title="Assigned Pickups & Vehicle Details"
        description="Respond to transport service requests and submit verified vehicle registration, driver contact, and route schedule details."
      />

      {/* Incoming Service / Final Assignment Requests */}
      {pendingTransportRequests.length > 0 && (
        <section className="border border-[#F2CFC4] bg-[#F9EAE3]/40 p-5 space-y-3">
          <h2 className="font-serif text-base font-semibold text-[#1A1A1A]">
            Pending Transport Service Requests ({pendingTransportRequests.length})
          </h2>
          <div className="space-y-2.5">
            {pendingTransportRequests.map((req) => (
              <div
                key={req.request_id}
                className="flex flex-col gap-3 rounded-sm border border-[#DDD8D0] bg-white p-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="text-xs space-y-1">
                  <p className="font-semibold text-[#1A1A1A]">
                    {req.shipment_id} — {req.shipment_name}
                  </p>
                  <p className="text-[#4F4B45]">
                    {req.origin} → {req.destination} · {req.cargo_summary} · Required by{' '}
                    {req.required_service_date}
                  </p>
                  {req.additional_instructions && (
                    <p className="italic text-[#77736D]">“{req.additional_instructions}”</p>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await respondServiceRequestApi(
                          user.id,
                          user.role,
                          req.request_id,
                          'accept',
                          'Fleet available for requested route; preparing quotation.',
                          true,
                          'Available for pickup slot'
                        );
                        await refreshEcosystem();
                        addToast({ title: `Accepted ${req.request_id}`, variant: 'success' });
                      } catch (err) {
                        addToast({
                          title: 'Action failed',
                          description: err instanceof Error ? err.message : 'Error',
                          variant: 'error',
                        });
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-sm bg-[#1E5631] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#174427]"
                  >
                    <Check className="h-3.5 w-3.5" /> Indicate Available
                  </button>
                  <Link
                    to="/service-requests"
                    className="rounded-sm bg-[#D94E28] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
                  >
                    Submit Transport Quote
                  </Link>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await respondServiceRequestApi(
                          user.id,
                          user.role,
                          req.request_id,
                          'reject',
                          'No suitable vehicle capacity available for this date.',
                          false,
                          'Unavailable'
                        );
                        await refreshEcosystem();
                        addToast({ title: `Declined ${req.request_id}`, variant: 'info' });
                      } catch (err) {
                        addToast({
                          title: 'Action failed',
                          description: err instanceof Error ? err.message : 'Error',
                          variant: 'error',
                        });
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-sm border border-[#EBBAB0] px-3 py-1.5 text-xs font-medium text-[#C44835]"
                  >
                    <X className="h-3.5 w-3.5" /> Decline
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 lg:flex-row lg:items-center lg:justify-between">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search assigned shipment ID, origin, port, or vehicle registration..."
          className="w-full lg:max-w-sm"
        />
        <span className="text-xs text-[#77736D]">
          Confirmed Transport Assignments: <strong className="text-[#1A1A1A]">{assignedShipments.length}</strong>
        </span>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No assigned transport jobs yet"
          description="When a Freight Forwarder or Exporter confirms your transport assignment, submit vehicle and driver details here."
          action={
            <Link
              to="/service-requests"
              className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white"
            >
              View Incoming Service Requests
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-6 space-y-4">
            {filtered.map((shp) => {
              const active = activeShipment?.shipment_id === shp.shipment_id;
              const veh = vehiclesByShipment[shp.shipment_id];
              return (
                <div
                  key={shp.shipment_id}
                  onClick={() => selectShipment(shp.shipment_id)}
                  className={`border p-5 bg-white cursor-pointer transition-colors ${
                    active ? 'border-[#D94E28]' : 'border-[#DDD8D0] hover:border-[#1A1A1A]'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-[#D94E28]">
                      {shp.shipment_id} · {shp.transport_mode}
                    </span>
                    <span className="rounded-sm bg-[#F0EDE7] px-2 py-0.5 text-[11px] font-medium uppercase text-[#4F4B45]">
                      {veh ? veh.confirmation_status.replace('_', ' ') : 'Awaiting Vehicle'}
                    </span>
                  </div>
                  <h3 className="font-serif text-lg font-semibold text-[#1A1A1A] mt-2">
                    {shp.shipment_name}
                  </h3>
                  <p className="text-xs text-[#57534E] mt-1">
                    Pickup: {shp.origin} → Handover: {shp.origin_port}
                  </p>
                  <div className="grid grid-cols-3 gap-3 mt-4 pt-3 border-t border-[#DDD8D0] text-xs">
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Weight</span>
                      <p className="font-medium tabular-nums">{formatWeight(shp.gross_weight_kg)}</p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Ready Date</span>
                      <p className="font-medium tabular-nums">
                        {formatShortDate(shp.cargo_ready_date || shp.required_service_date)}
                      </p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Vehicle</span>
                      <p className="font-mono font-semibold text-[#1A1A1A]">
                        {veh ? veh.vehicle_number : 'Not submitted'}
                      </p>
                    </div>
                  </div>
                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[#DDD8D0] text-xs">
                    <Link
                      to={`/shipments/${shp.shipment_id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="font-medium text-[#1A1A1A] hover:text-[#D94E28] underline underline-offset-4"
                    >
                      Open Shipment Workspace
                    </Link>
                    {veh && (
                      <Link
                        to={`/tracking/vehicle/${encodeURIComponent(veh.vehicle_number)}`}
                        onClick={(e) => e.stopPropagation()}
                        className="font-mono font-semibold text-[#D94E28] hover:underline"
                      >
                        Tracking View ({veh.vehicle_number}) →
                      </Link>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {activeShipment && (
            <div className="xl:col-span-6">
              <div className="border border-[#DDD8D0] bg-white p-6 space-y-5 sticky top-24">
                <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
                  <div className="flex items-center gap-2">
                    <Truck className="h-4 w-4 text-[#D94E28]" />
                    <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                      Submit Vehicle Details — {activeShipment.shipment_id}
                    </h2>
                  </div>
                  {activeVehicle && (
                    <span className="rounded-sm bg-[#FAF8F5] border border-[#DDD8D0] px-2 py-0.5 text-[11px] font-medium">
                      {activeVehicle.confirmation_status.replace('_', ' ')}
                    </span>
                  )}
                </div>

                <form onSubmit={handleSaveVehicle} className="space-y-3.5 text-xs">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">
                        Vehicle Registration Number *
                      </label>
                      <input
                        type="text"
                        required
                        value={vehicleNumber}
                        onChange={(e) => setVehicleNumber(e.target.value)}
                        placeholder="e.g. TN-09-AB-1234"
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 font-mono text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">
                        Tracking Reference ID (Optional)
                      </label>
                      <input
                        type="text"
                        value={trackingReferenceId}
                        onChange={(e) => setTrackingReferenceId(e.target.value)}
                        placeholder="FASTag / Fleet ELD ID"
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 font-mono text-xs"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Vehicle Type *</label>
                      <input
                        type="text"
                        required
                        value={vehicleType}
                        onChange={(e) => setVehicleType(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Vehicle Capacity *</label>
                      <input
                        type="text"
                        required
                        value={vehicleCapacity}
                        onChange={(e) => setVehicleCapacity(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Driver Name *</label>
                      <input
                        type="text"
                        required
                        value={driverName}
                        onChange={(e) => setDriverName(e.target.value)}
                        placeholder="Driver full name"
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Driver Contact *</label>
                      <input
                        type="text"
                        required
                        value={driverContact}
                        onChange={(e) => setDriverContact(e.target.value)}
                        placeholder="+91 98..."
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Pickup Location *</label>
                      <input
                        type="text"
                        required
                        value={pickupLocation || activeShipment.origin}
                        onChange={(e) => setPickupLocation(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">
                        Delivery Destination (Port / Airport) *
                      </label>
                      <input
                        type="text"
                        required
                        value={deliveryDestination || activeShipment.origin_port}
                        onChange={(e) => setDeliveryDestination(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Expected Departure</label>
                      <input
                        type="text"
                        value={expectedDeparture}
                        onChange={(e) => setExpectedDeparture(e.target.value)}
                        placeholder="YYYY-MM-DD HH:MM"
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-[#1A1A1A] mb-1">Expected Arrival</label>
                      <input
                        type="text"
                        value={expectedArrival}
                        onChange={(e) => setExpectedArrival(e.target.value)}
                        placeholder="YYYY-MM-DD HH:MM"
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
                      />
                    </div>
                  </div>

                  <div className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3 space-y-2">
                    <label className="inline-flex items-center gap-2 font-medium text-[#1A1A1A]">
                      <input
                        type="checkbox"
                        checked={gpsAvailable}
                        onChange={(e) => setGpsAvailable(e.target.checked)}
                      />
                      Verified GPS Telematics Feed Available
                    </label>
                    {gpsAvailable ? (
                      <input
                        type="text"
                        value={gpsProvider}
                        onChange={(e) => setGpsProvider(e.target.value)}
                        placeholder="GPS Provider Name"
                        className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1.5 text-xs"
                      />
                    ) : (
                      <p className="text-[11px] text-[#77736D]">
                        Without verified telematics integration, tracking will honestly display authorized manual milestone updates only.
                      </p>
                    )}
                  </div>

                  <button
                    type="submit"
                    disabled={busy}
                    className="w-full rounded-sm bg-[#D94E28] py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
                  >
                    {busy ? 'Submitting...' : 'Submit Vehicle & Driver Details for Confirmation'}
                  </button>
                </form>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
