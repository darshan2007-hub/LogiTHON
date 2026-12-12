import React from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Boxes,
  ClipboardCheck,
  FileText,
  ThermometerSnowflake,
  Warehouse,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';

export const WarehouseDashboard: React.FC = () => {
  const { user, ecosystemOverview } = useApp();
  const shipments = ecosystemOverview?.shipments ?? [];
  const requests = (ecosystemOverview?.service_requests ?? []).filter(
    (r) => r.service_category === 'warehousing'
  );
  const warehouseOps = ecosystemOverview?.warehouse_operations ?? [];
  const documents = ecosystemOverview?.documents ?? [];

  const inStorageCount = warehouseOps.filter((o) => o.storage_status === 'in_storage').length;
  const releasedCount = warehouseOps.filter((o) => o.storage_status === 'released').length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 border-b border-[#DDD8D0] pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Warehouse Provider Workspace · {user.company}
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            Warehouse & CFS Operations
          </h1>
          <p className="mt-1 text-sm text-[#77736D]">
            Manage incoming warehousing requests, cargo receiving bays, humidity-controlled storage telemetry, and cargo release handoffs.
          </p>
        </div>

        <Link
          to="/warehouse/operations"
          className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
        >
          Open Cargo Receiving & Storage
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {/* Metrics */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Assigned Shipments</span>
            <Warehouse className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {shipments.length}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">Active CFS / cold-chain lots</p>
        </div>

        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Warehouse Requests</span>
            <ClipboardCheck className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {requests.length}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">Incoming exporter/forwarder bookings</p>
        </div>

        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Bays Active / Released</span>
            <ThermometerSnowflake className="h-4 w-4 text-[#28734D]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {inStorageCount} / {releasedCount}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">In storage vs cargo released</p>
        </div>

        <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#77736D]">
            <span>Warehouse Documents</span>
            <FileText className="h-4 w-4 text-[#D94E28]" />
          </div>
          <p className="mt-2 font-serif text-2xl font-semibold text-[#1A1A1A]">
            {documents.length}
          </p>
          <p className="mt-1 text-[11px] text-[#77736D]">Tally, packing & gate receipts</p>
        </div>
      </div>

      {/* Main Content */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7 rounded-sm border border-[#DDD8D0] bg-white p-5">
          <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-3">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Assigned Warehouse Shipments
            </h2>
            <Link to="/warehouse/operations" className="text-xs font-medium text-[#D94E28] hover:underline">
              Record Receiving / Release →
            </Link>
          </div>
          {shipments.length === 0 ? (
            <div className="py-8 text-center text-xs text-[#77736D]">
              No shipments currently assigned to {user.company}.
            </div>
          ) : (
            <div className="mt-3 divide-y divide-[#EEEAE2]">
              {shipments.map((s) => (
                <div key={s.shipment_id} className="py-3 flex items-center justify-between gap-4">
                  <div>
                    <p className="text-xs font-semibold text-[#1A1A1A]">
                      {s.shipment_id} — {s.shipment_name}
                    </p>
                    <p className="text-xs text-[#77736D]">
                      {s.cargo_name} ({s.gross_weight_kg.toLocaleString()} kg) · Stage: {s.current_milestone}
                    </p>
                  </div>
                  <Link
                    to="/warehouse/operations"
                    className="shrink-0 rounded-sm border border-[#DDD8D0] px-2.5 py-1 text-xs font-medium hover:bg-[#FAF8F5]"
                  >
                    Manage Bay
                  </Link>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 rounded-sm border border-[#DDD8D0] bg-white p-5">
          <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-3">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Recent Bay Telemetry & Logs
            </h2>
            <Boxes className="h-4 w-4 text-[#77736D]" />
          </div>
          {warehouseOps.length === 0 ? (
            <p className="py-8 text-center text-xs text-[#77736D]">
              No bay receiving or release logs recorded yet.
            </p>
          ) : (
            <div className="mt-3 space-y-3">
              {warehouseOps.slice(0, 5).map((op) => (
                <div key={op.operation_id} className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3 text-xs">
                  <div className="flex items-center justify-between font-medium text-[#1A1A1A]">
                    <span>{op.shipment_id} · {op.bay_location}</span>
                    <span className="capitalize text-[#28734D]">{op.storage_status.replace('_', ' ')}</span>
                  </div>
                  <p className="mt-1 text-[#4F4B45]">
                    {op.packages_received} packages
                    {op.temperature_c != null ? ` · ${op.temperature_c}°C` : ''}
                    {op.humidity_pct != null ? ` · ${op.humidity_pct}% RH` : ''}
                  </p>
                  {op.remarks && <p className="mt-1 text-[#77736D]">{op.remarks}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
