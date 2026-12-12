import React, { useState } from 'react';
import { Boxes, CheckCircle2, PackageCheck, Thermometer } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { recordWarehouseOperationApi, updateMilestoneApi } from '../../services/ecosystemApi';

export const WarehouseOperationsPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const shipments = ecosystemOverview?.shipments ?? [];
  const warehouseOps = ecosystemOverview?.warehouse_operations ?? [];

  const [shipmentId, setShipmentId] = useState(shipments[0]?.shipment_id || '');
  const [operationType, setOperationType] = useState<
    'cargo_receiving' | 'storage_update' | 'cargo_release'
  >('cargo_receiving');
  const [bayLocation, setBayLocation] = useState('');
  const [packagesReceived, setPackagesReceived] = useState('');
  const [temperatureC, setTemperatureC] = useState('');
  const [humidityPct, setHumidityPct] = useState('');
  const [storageStatus, setStorageStatus] = useState<
    'awaiting_cargo' | 'received' | 'in_storage' | 'released'
  >('received');
  const [remarks, setRemarks] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const activeShipmentId = shipmentId || shipments[0]?.shipment_id || '';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeShipmentId) {
      addToast({ title: 'No shipment assigned yet', variant: 'warning' });
      return;
    }
    setSubmitting(true);
    try {
      await recordWarehouseOperationApi(user.id, user.role, {
        shipment_id: activeShipmentId,
        operation_type: operationType,
        bay_location: bayLocation,
        packages_received: Number(packagesReceived) || 0,
        temperature_c: temperatureC ? Number(temperatureC) : null,
        humidity_pct: humidityPct ? Number(humidityPct) : null,
        storage_status: storageStatus,
        remarks: remarks.trim() || `Warehouse ${operationType.replace('_', ' ')} completed.`,
      });
      if (operationType === 'cargo_receiving') {
        await updateMilestoneApi(
          user.id,
          user.role,
          shipmentId,
          'PORT_RECEIVED',
          `Cargo received at ${bayLocation}.`
        ).catch(() => {});
      }
      await refreshEcosystem();
      setRemarks('');
      addToast({
        title: 'Warehouse operation recorded',
        description: `${shipmentId} logged at ${bayLocation} (${storageStatus}).`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Unable to record operation',
        description: err instanceof Error ? err.message : 'Permission check failed.',
        variant: 'error',
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-[#DDD8D0] pb-5">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
          CFS & Storage Execution
        </p>
        <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
          Cargo Receiving, Storage & Release
        </h1>
        <p className="mt-1 text-sm text-[#77736D]">
          Log gate-in cargo receiving, bonded bay storage telemetry, and authorized cargo release handoffs.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Form */}
        <form
          onSubmit={handleSubmit}
          className="lg:col-span-5 rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-4"
        >
          <h2 className="font-serif text-lg font-semibold text-[#1A1A1A] border-b border-[#EEEAE2] pb-2">
            Log Warehouse Event
          </h2>

          <div>
            <label className="block text-xs font-medium mb-1">Assigned Shipment *</label>
            <select
              value={shipmentId}
              onChange={(e) => setShipmentId(e.target.value)}
              className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            >
              {shipments.length === 0 ? (
                <option value="">No shipments assigned yet</option>
              ) : (
                shipments.map((s) => (
                  <option key={s.shipment_id} value={s.shipment_id}>
                    {s.shipment_id} — {s.shipment_name}
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Operation Type</label>
              <select
                value={operationType}
                onChange={(e) =>
                  setOperationType(
                    e.target.value as 'cargo_receiving' | 'storage_update' | 'cargo_release'
                  )
                }
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              >
                <option value="cargo_receiving">Cargo Receiving</option>
                <option value="storage_update">Storage Update</option>
                <option value="cargo_release">Cargo Release</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Storage Status</label>
              <select
                value={storageStatus}
                onChange={(e) =>
                  setStorageStatus(
                    e.target.value as 'awaiting_cargo' | 'received' | 'in_storage' | 'released'
                  )
                }
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              >
                <option value="awaiting_cargo">Awaiting Cargo</option>
                <option value="received">Received</option>
                <option value="in_storage">In Storage</option>
                <option value="released">Released</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Bay / CFS Location</label>
              <input
                type="text"
                required
                value={bayLocation}
                onChange={(e) => setBayLocation(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Packages / Units</label>
              <input
                type="number"
                min={0}
                value={packagesReceived}
                onChange={(e) => setPackagesReceived(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Temperature (°C)</label>
              <input
                type="number"
                step="0.1"
                value={temperatureC}
                onChange={(e) => setTemperatureC(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Humidity (%)</label>
              <input
                type="number"
                step="0.5"
                value={humidityPct}
                onChange={(e) => setHumidityPct(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Inspection & Release Remarks</label>
            <textarea
              rows={3}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder="Seal verification, pallet condition, moisture reading..."
              className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" />
            {submitting ? 'Saving Warehouse Log...' : 'Save Warehouse Operation'}
          </button>
        </form>

        {/* Ledger */}
        <div className="lg:col-span-7 rounded-sm border border-[#DDD8D0] bg-white p-5">
          <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-2">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Warehouse Storage & Release Ledger
            </h2>
            <Boxes className="h-4 w-4 text-[#77736D]" />
          </div>

          {warehouseOps.length === 0 ? (
            <div className="py-12 text-center text-xs text-[#77736D]">
              <PackageCheck className="mx-auto h-7 w-7 text-[#77736D] mb-2" />
              No warehouse operations recorded yet.
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              {warehouseOps.map((op) => (
                <div key={op.operation_id} className="rounded-sm border border-[#DDD8D0] p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[#1A1A1A]">
                      {op.shipment_id} · {op.bay_location}
                    </span>
                    <span className="rounded-sm bg-[#EBF5EF] px-2 py-0.5 font-medium capitalize text-[#28734D]">
                      {op.storage_status.replace('_', ' ')}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-4 text-[#4F4B45]">
                    <span>Action: {op.operation_type.replace('_', ' ')}</span>
                    <span>Packages: {op.packages_received}</span>
                    {op.temperature_c != null && (
                      <span className="inline-flex items-center gap-1">
                        <Thermometer className="h-3.5 w-3.5 text-[#D94E28]" />
                        {op.temperature_c}°C / {op.humidity_pct ?? '--'}% RH
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 text-[#77736D]">{op.remarks}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
