import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, PackageCheck, PlaneTakeoff, ShieldCheck } from 'lucide-react';
import { useApp } from '../../context/AppContext';

export const GroundHandlerDashboard: React.FC = () => {
  const { user, ecosystemOverview } = useApp();
  const airShipments = (ecosystemOverview?.shipments ?? []).filter(
    (s) => s.transport_mode === 'AIR_FREIGHT'
  );
  const ops = ecosystemOverview?.ground_handling_operations ?? [];

  const clearedCount = ops.filter((o) => o.security_screening_status === 'cleared').length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 border-b border-[#DDD8D0] pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Air Cargo Terminal / GHA · {user.company}
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            Terminal Acceptance &amp; Security Screening
          </h1>
          <p className="mt-1 text-sm text-[#77736D]">
            Record airport shed cargo receipts, X-Ray/ETD security screening results, ULD build-up, and aircraft tarmac loading.
          </p>
        </div>

        <Link
          to="/ground-handling/operations"
          className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
        >
          Open Terminal Handling Desk
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Air Consignments at Terminal</span>
            <PackageCheck className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {airShipments.length}
          </p>
        </div>
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Security Cleared Events</span>
            <ShieldCheck className="h-4 w-4 text-[#28734D]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {clearedCount}
          </p>
        </div>
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Total Terminal Logs</span>
            <PlaneTakeoff className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {ops.length}
          </p>
        </div>
      </div>

      <div className="rounded-sm border border-[#DDD8D0] bg-white p-5">
        <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-3">
          <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
            Assigned Air Cargo Lots
          </h2>
          <Link to="/ground-handling/operations" className="text-xs font-medium text-[#D94E28] hover:underline">
            Log Acceptance / Screening →
          </Link>
        </div>
        <div className="mt-3 divide-y divide-[#EEEAE2]">
          {airShipments.length === 0 && (
            <p className="py-8 text-center text-xs text-[#77736D]">
              No air cargo lots assigned to terminal handling yet.
            </p>
          )}
          {airShipments.map((s) => (
            <div key={s.shipment_id} className="py-3 flex items-center justify-between gap-4 text-xs">
              <div>
                <p className="font-semibold text-[#1A1A1A]">
                  {s.shipment_id} — {s.shipment_name}
                </p>
                <p className="text-[#77736D]">
                  {s.origin_port} → {s.destination_port} · Stage: {s.current_milestone}
                </p>
              </div>
              <Link
                to="/ground-handling/operations"
                className="rounded-sm border border-[#DDD8D0] px-2.5 py-1 font-medium hover:bg-[#FAF8F5]"
              >
                Handle Shed Event
              </Link>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
