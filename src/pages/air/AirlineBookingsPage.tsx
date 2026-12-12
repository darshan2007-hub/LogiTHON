import React, { useState } from 'react';
import { CheckCircle2, Info, Plane } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { createAirBookingApi, updateAirBookingApi } from '../../services/ecosystemApi';
import { AirBookingRecord } from '../../types';

export const AirlineBookingsPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const airShipments = (ecosystemOverview?.shipments ?? []).filter(
    (s) => s.transport_mode === 'AIR_FREIGHT'
  );
  const bookings = ecosystemOverview?.air_bookings ?? [];

  const [shipmentId, setShipmentId] = useState(airShipments[0]?.shipment_id || '');
  const [flightNumber, setFlightNumber] = useState('');
  const [depAirport, setDepAirport] = useState('');
  const [arrAirport, setArrAirport] = useState('');
  const [schedDep, setSchedDep] = useState('');
  const [schedArr, setSchedArr] = useState('');
  const [mawbInput, setMawbInput] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);

  const activeShipmentId = shipmentId || airShipments[0]?.shipment_id || '';

  const handleCreateBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeShipmentId) {
      addToast({ title: 'No air shipment selected', variant: 'warning' });
      return;
    }
    setBusyId('create');
    try {
      await createAirBookingApi(user.id, user.role, {
        shipment_id: activeShipmentId,
        airline_provider_id: user.id,
        flight_number: flightNumber,
        departure_airport: depAirport,
        arrival_airport: arrAirport,
        scheduled_departure: schedDep,
        scheduled_arrival: schedArr,
        mawb_number: mawbInput || undefined,
        space_status: user.role === 'airline' ? 'confirmed' : 'requested',
        remarks: 'Air cargo flight booking registered.',
      });
      await refreshEcosystem();
      addToast({ title: `Flight booking ${flightNumber} saved`, variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Air booking failed',
        description: err instanceof Error ? err.message : 'Unable to save booking.',
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleStatusUpdate = async (
    booking: AirBookingRecord,
    booking_status: AirBookingRecord['booking_status'],
    space_status?: AirBookingRecord['space_status']
  ) => {
    setBusyId(booking.air_booking_id);
    try {
      await updateAirBookingApi(user.id, user.role, booking.air_booking_id, {
        booking_status,
        space_status,
        mawb_number: mawbInput || booking.mawb_number || undefined,
        actual_departure: booking_status === 'departed' ? new Date().toISOString().slice(0, 16) : undefined,
        actual_arrival: booking_status === 'arrived' ? new Date().toISOString().slice(0, 16) : undefined,
        delay_reason: booking_status === 'delayed' ? 'Weather / Airport Slot Holding' : undefined,
        remarks: `Flight ${booking.flight_number} status set to ${booking_status}.`,
      });
      await refreshEcosystem();
      addToast({ title: `Flight ${booking.flight_number} marked ${booking_status}`, variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Schedule update failed',
        description: err instanceof Error ? err.message : 'Permission check failed.',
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
          Air Freight Carrier &amp; Booking Coordination
        </p>
        <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
          Airline Bookings &amp; Flight Schedules
        </h1>
        <p className="mt-1 text-sm text-[#77736D]">
          Coordinate aircraft hold capacity, MAWB assignment, departure/arrival updates, and schedule revisions.
        </p>
      </div>

      <div className="rounded-sm border border-[#F2CFC4] bg-[#F9EAE3]/60 px-4 py-3 text-xs text-[#7A2A12] flex items-center gap-2">
        <Info className="h-4 w-4 shrink-0 text-[#D94E28]" />
        <span>
          Flight status, space confirmations, and arrival updates recorded here reflect manual airline/forwarder entries. External live carrier tracking APIs are not connected.
        </span>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleCreateBooking}
          className="lg:col-span-5 rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-3 h-fit"
        >
          <h2 className="font-serif text-lg font-semibold text-[#1A1A1A] border-b border-[#EEEAE2] pb-2">
            Create / Request Flight Allocation
          </h2>
          <div>
            <label className="block text-xs font-medium mb-1">Air Freight Shipment *</label>
            <select
              value={shipmentId}
              onChange={(e) => setShipmentId(e.target.value)}
              className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            >
              {airShipments.length === 0 ? (
                <option value="">No air freight shipments assigned yet</option>
              ) : (
                airShipments.map((s) => (
                  <option key={s.shipment_id} value={s.shipment_id}>
                    {s.shipment_id} — {s.shipment_name}
                  </option>
                ))
              )}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Flight Number *</label>
              <input
                type="text"
                required
                value={flightNumber}
                onChange={(e) => setFlightNumber(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">AWB / MAWB Number</label>
              <input
                type="text"
                value={mawbInput}
                onChange={(e) => setMawbInput(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Departure Airport</label>
              <input
                type="text"
                required
                value={depAirport}
                onChange={(e) => setDepAirport(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Arrival Airport</label>
              <input
                type="text"
                required
                value={arrAirport}
                onChange={(e) => setArrAirport(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Scheduled Departure</label>
              <input
                type="text"
                required
                value={schedDep}
                onChange={(e) => setSchedDep(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Scheduled Arrival</label>
              <input
                type="text"
                required
                value={schedArr}
                onChange={(e) => setSchedArr(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={busyId === 'create'}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" />
            Save Flight Booking
          </button>
        </form>

        <div className="lg:col-span-7 space-y-3">
          {bookings.map((bk) => (
            <div key={bk.air_booking_id} className="rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EEEAE2] pb-2">
                <span className="inline-flex items-center gap-2 font-serif text-base font-semibold text-[#1A1A1A]">
                  <Plane className="h-4 w-4 text-[#D94E28]" />
                  {bk.airline_name} · {bk.flight_number} ({bk.shipment_id})
                </span>
                <span className="rounded-sm bg-[#EDF3FC] px-2 py-0.5 text-[11px] font-medium uppercase text-[#1D4ED8]">
                  Space: {bk.space_status} · Status: {bk.booking_status}
                </span>
              </div>
              <p className="text-xs text-[#4F4B45]">
                {bk.departure_airport} → {bk.arrival_airport} · Ref: <strong>{bk.booking_reference}</strong>
                {bk.mawb_number ? ` · MAWB: ${bk.mawb_number}` : ''}
              </p>
              <p className="text-xs text-[#77736D]">
                STD: {bk.scheduled_departure} · STA: {bk.scheduled_arrival}
                {bk.actual_departure ? ` · ATD: ${bk.actual_departure}` : ''}
                {bk.actual_arrival ? ` · ATA: ${bk.actual_arrival}` : ''}
              </p>

              <div className="flex flex-wrap gap-2 pt-1">
                {bk.space_status !== 'confirmed' && (
                  <button
                    type="button"
                    disabled={busyId === bk.air_booking_id}
                    onClick={() => void handleStatusUpdate(bk, 'confirmed', 'confirmed')}
                    className="rounded-sm bg-[#28734D] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1E5631]"
                  >
                    Confirm Space &amp; MAWB
                  </button>
                )}
                <button
                  type="button"
                  disabled={busyId === bk.air_booking_id}
                  onClick={() => void handleStatusUpdate(bk, 'departed')}
                  className="rounded-sm border border-[#DDD8D0] px-3 py-1.5 text-xs font-medium hover:bg-[#FAF8F5]"
                >
                  Mark Flight Departed
                </button>
                <button
                  type="button"
                  disabled={busyId === bk.air_booking_id}
                  onClick={() => void handleStatusUpdate(bk, 'arrived')}
                  className="rounded-sm border border-[#28734D] px-3 py-1.5 text-xs font-medium text-[#28734D] hover:bg-[#EBF5EF]"
                >
                  Mark Flight Arrived
                </button>
                <button
                  type="button"
                  disabled={busyId === bk.air_booking_id}
                  onClick={() => void handleStatusUpdate(bk, 'delayed')}
                  className="rounded-sm border border-[#C44835] px-3 py-1.5 text-xs font-medium text-[#C44835] hover:bg-[#FDF0ED]"
                >
                  Report Delay
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
