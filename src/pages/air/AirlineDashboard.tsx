import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, FileText, Plane, ShieldCheck } from 'lucide-react';
import { useApp } from '../../context/AppContext';

export const AirlineDashboard: React.FC = () => {
  const { user, ecosystemOverview } = useApp();
  const airShipments = (ecosystemOverview?.shipments ?? []).filter(
    (s) => s.transport_mode === 'AIR_FREIGHT'
  );
  const bookings = ecosystemOverview?.air_bookings ?? [];
  const docs = ecosystemOverview?.documents ?? [];

  const confirmedCount = bookings.filter((b) => b.space_status === 'confirmed').length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 border-b border-[#DDD8D0] pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Airline Carrier Workspace · {user.company}
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            Airline Flight &amp; MAWB Operations
          </h1>
          <p className="mt-1 text-sm text-[#77736D]">
            Confirm cargo hold allocations, issue Master Air Waybills (MAWB), and publish flight departure, transit, and arrival updates.
          </p>
        </div>

        <Link
          to="/airline/bookings"
          className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
        >
          Manage Flight Bookings
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Air Consignments</span>
            <Plane className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {airShipments.length}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">Assigned air freight files</p>
        </div>

        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Flight Bookings Confirmed</span>
            <CheckCircle2 className="h-4 w-4 text-[#28734D]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {confirmedCount} / {bookings.length}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">Manual airline status updates</p>
        </div>

        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>MAWBs &amp; Air Docs</span>
            <FileText className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {docs.length}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">Role-isolated air waybills</p>
        </div>

        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Telemetry Provenance</span>
            <ShieldCheck className="h-4 w-4 text-[#B77924]" />
          </div>
          <p className="mt-2 text-sm font-semibold text-[#1A1A1A]">Manual Carrier Desk</p>
          <p className="mt-1 text-[11px] text-[#77736D]">Live airline API not integrated</p>
        </div>
      </div>

      <div className="rounded-sm border border-[#DDD8D0] bg-white p-5">
        <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-3">
          <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
            Active Flight Allocations
          </h2>
          <Link to="/airline/bookings" className="text-xs font-medium text-[#D94E28] hover:underline">
            Update Schedules &amp; MAWB →
          </Link>
        </div>
        {bookings.length === 0 ? (
          <p className="py-8 text-center text-xs text-[#77736D]">
            No flight bookings assigned yet.
          </p>
        ) : (
          <div className="mt-3 divide-y divide-[#EEEAE2]">
            {bookings.map((bk) => (
              <div key={bk.air_booking_id} className="py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div>
                  <p className="font-semibold text-[#1A1A1A]">
                    {bk.flight_number} · {bk.shipment_id} ({bk.booking_reference})
                  </p>
                  <p className="text-[#4F4B45]">
                    {bk.departure_airport} → {bk.arrival_airport} · STD: {bk.scheduled_departure} · STA: {bk.scheduled_arrival}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {bk.mawb_number && (
                    <span className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2 py-0.5 font-mono text-[11px]">
                      MAWB {bk.mawb_number}
                    </span>
                  )}
                  <span className="rounded-sm bg-[#EBF5EF] px-2 py-0.5 font-medium uppercase text-[#28734D]">
                    {bk.booking_status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
