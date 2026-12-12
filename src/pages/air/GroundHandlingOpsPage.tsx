import React, { useState } from 'react';
import { CheckCircle2, ShieldCheck } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { recordGroundHandlingApi } from '../../services/ecosystemApi';
import { GroundHandlingOperationRecord } from '../../types';

export const GroundHandlingOpsPage: React.FC = () => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const airShipments = (ecosystemOverview?.shipments ?? []).filter(
    (s) => s.transport_mode === 'AIR_FREIGHT'
  );
  const ops = ecosystemOverview?.ground_handling_operations ?? [];

  const [shipmentId, setShipmentId] = useState(airShipments[0]?.shipment_id || '');
  const [opType, setOpType] =
    useState<GroundHandlingOperationRecord['operation_type']>('cargo_acceptance');
  const [terminalLocation, setTerminalLocation] = useState('');
  const [packagesAccepted, setPackagesAccepted] = useState('');
  const [screeningStatus, setScreeningStatus] =
    useState<GroundHandlingOperationRecord['security_screening_status']>('pending');
  const [screeningMethod, setScreeningMethod] = useState('');
  const [uldNumber, setUldNumber] = useState('');
  const [remarks, setRemarks] = useState('');
  const [busy, setBusy] = useState(false);

  const activeShipmentId = shipmentId || airShipments[0]?.shipment_id || '';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeShipmentId) {
      addToast({ title: 'No air shipment assigned yet', variant: 'warning' });
      return;
    }
    setBusy(true);
    try {
      await recordGroundHandlingApi(user.id, user.role, {
        shipment_id: activeShipmentId,
        operation_type: opType,
        terminal_location: terminalLocation,
        packages_accepted: Number(packagesAccepted) || 0,
        security_screening_status: screeningStatus,
        screening_method: screeningMethod,
        uld_number: uldNumber.trim() || undefined,
        remarks: remarks.trim() || `Air terminal ${opType.replace(/_/g, ' ')} recorded.`,
      });
      await refreshEcosystem();
      setRemarks('');
      addToast({ title: `Terminal event recorded (${opType.replace(/_/g, ' ')})`, variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Terminal update failed',
        description: err instanceof Error ? err.message : 'Check assignment & role permissions.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-[#DDD8D0] pb-5">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
          Airport Cargo Terminal Handling
        </p>
        <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
          Cargo Acceptance, Security Screening &amp; Aircraft Loading
        </h1>
        <p className="mt-1 text-sm text-[#77736D]">
          Execute physical airport cargo terminal workflows with piece verification, SPX security clearance, and ULD loading.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSubmit}
          className="lg:col-span-5 rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-3 h-fit"
        >
          <h2 className="font-serif text-lg font-semibold text-[#1A1A1A] border-b border-[#EEEAE2] pb-2">
            Log Terminal Activity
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
              <label className="block text-xs font-medium mb-1">Operation Stage</label>
              <select
                value={opType}
                onChange={(e) =>
                  setOpType(e.target.value as GroundHandlingOperationRecord['operation_type'])
                }
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              >
                <option value="cargo_acceptance">Cargo Acceptance</option>
                <option value="security_screening">Security Screening</option>
                <option value="carriage_acceptance">Accepted for Carriage</option>
                <option value="cargo_loading">Cargo Loading (ULD)</option>
                <option value="destination_receiving">Destination Terminal Receiving</option>
                <option value="cargo_release">Consignee Cargo Release</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Security Screening</label>
              <select
                value={screeningStatus}
                onChange={(e) =>
                  setScreeningStatus(
                    e.target.value as GroundHandlingOperationRecord['security_screening_status']
                  )
                }
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              >
                <option value="cleared">Cleared (SPX)</option>
                <option value="pending">Pending Inspection</option>
                <option value="hold">Hold / Escalate</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Terminal Location</label>
              <input
                type="text"
                required
                value={terminalLocation}
                onChange={(e) => setTerminalLocation(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Pieces Accepted</label>
              <input
                type="number"
                min={0}
                value={packagesAccepted}
                onChange={(e) => setPackagesAccepted(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Screening Method</label>
              <input
                type="text"
                value={screeningMethod}
                onChange={(e) => setScreeningMethod(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">ULD Number (Optional)</label>
              <input
                type="text"
                value={uldNumber}
                onChange={(e) => setUldNumber(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Remarks</label>
            <textarea
              rows={2}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder="Visual check, seal condition, or ULD weight note..."
              className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" />
            Save Terminal Event
          </button>
        </form>

        <div className="lg:col-span-7 space-y-3">
          {ops.length === 0 ? (
            <div className="rounded-sm border border-[#DDD8D0] bg-white p-10 text-center text-xs text-[#77736D]">
              No terminal handling logs recorded yet.
            </div>
          ) : (
            ops.map((op) => (
              <div key={op.handling_id} className="rounded-sm border border-[#DDD8D0] bg-white p-4 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[#1A1A1A] capitalize">
                    {op.shipment_id} · {op.operation_type.replace(/_/g, ' ')}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-sm bg-[#EBF5EF] px-2 py-0.5 font-medium text-[#28734D]">
                    <ShieldCheck className="h-3 w-3" /> {op.security_screening_status.toUpperCase()}
                  </span>
                </div>
                <p className="text-[#4F4B45]">
                  {op.terminal_location} · {op.packages_accepted} pieces · {op.screening_method}
                  {op.uld_number ? ` · ULD ${op.uld_number}` : ''}
                </p>
                <p className="text-[#77736D]">{op.remarks}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
