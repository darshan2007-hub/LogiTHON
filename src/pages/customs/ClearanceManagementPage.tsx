import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { LogiMap } from '../../components/maps/LogiMap';
import { buildCustomsPortMapData } from '../../data/mapLocations';
import { ClearanceRecord, ClearanceStatus } from '../../types';

const CLEARANCE_STATUSES: ClearanceStatus[] = [
  'Documents Pending',
  'Under Verification',
  'Declaration Prepared',
  'Submitted',
  'Examination Required',
  'Clearance Approved',
  'Clearance Rejected',
];

export const ClearanceManagementPage: React.FC = () => {
  const { clearances, shipments, saveShipmentClearance } = useApp();
  const [selected, setSelected] = useState<ClearanceRecord | null>(clearances[0] ?? null);
  const [targetShipmentId, setTargetShipmentId] = useState(shipments[0]?.id ?? '');
  const [declarationRef, setDeclarationRef] = useState(selected?.declarationRef ?? '');
  const [hsCode, setHsCode] = useState(selected?.hsCode ?? '');
  const [commercialValue, setCommercialValue] = useState(selected?.commercialValue ?? '');
  const [notes, setNotes] = useState(selected?.notes ?? '');
  const [pendingReq, setPendingReq] = useState(selected?.pendingRequirement ?? '');
  const [nextStatus, setNextStatus] = useState<ClearanceStatus>(
    selected?.status ?? 'Under Verification'
  );
  const [saving, setSaving] = useState(false);

  const activeRecord =
    clearances.find((c) => c.id === selected?.id) ?? clearances[0] ?? null;

  const handleSelect = (rec: ClearanceRecord) => {
    setSelected(rec);
    setTargetShipmentId(rec.shipmentId);
    setDeclarationRef(rec.declarationRef);
    setHsCode(rec.hsCode);
    setCommercialValue(rec.commercialValue);
    setNotes(rec.notes);
    setPendingReq(rec.pendingRequirement);
    setNextStatus(rec.status);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const shpId = activeRecord?.shipmentId || targetShipmentId || shipments[0]?.id;
    if (!shpId) return;
    setSaving(true);
    try {
      await saveShipmentClearance(shpId, {
        declarationRef: declarationRef.trim() || undefined,
        hsCode: hsCode.trim() || undefined,
        commercialValue: commercialValue.trim() || undefined,
        status: nextStatus,
        pendingRequirement: pendingReq,
        notes,
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Customs Compliance & Filing"
        title="Clearance Management"
        description="Prepare customs declarations, track regulatory examinations, and issue import/export clearance releases."
      />

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-12">
        {/* Left Clearance Records Table */}
        <div className="xl:col-span-8">
          {clearances.length === 0 ? (
            <EmptyState
              title="No customs clearance filings yet."
              description="File or update a Shipping Bill / Customs declaration using the panel on the right for any assigned shipment."
            />
          ) : (
          <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
            <table className="w-full min-w-[780px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
                  <th className="px-4 py-3">Shipment / Declaration</th>
                  <th className="px-4 py-3">Exporter &amp; Cargo</th>
                  <th className="px-4 py-3">HS / Value</th>
                  <th className="px-4 py-3">Pending Requirement</th>
                  <th className="px-4 py-3">Customs Status</th>
                  <th className="px-4 py-3 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DDD8D0]">
                {clearances.map((rec) => {
                  const isActive = activeRecord?.id === rec.id;
                  return (
                    <tr
                      key={rec.id}
                      onClick={() => handleSelect(rec)}
                      className={`cursor-pointer transition-colors ${
                        isActive ? 'bg-[#FDF4ED]/70' : 'hover:bg-[#FAF8F5]'
                      }`}
                    >
                      <td className="px-4 py-3.5">
                        <p className="font-mono text-xs font-semibold text-[#D94E28]">
                          {rec.shipmentRef}
                        </p>
                        <p className="font-mono text-[11px] text-[#77736D]">
                          {rec.declarationRef}
                        </p>
                      </td>
                      <td className="px-4 py-3.5 text-xs">
                        <p className="font-medium text-[#1A1A1A]">{rec.cargo}</p>
                        <p className="text-[11px] text-[#77736D]">{rec.exporter}</p>
                      </td>
                      <td className="px-4 py-3.5 text-xs">
                        <p className="font-mono text-[#1A1A1A]">{rec.hsCode}</p>
                        <p className="text-[11px] text-[#77736D]">{rec.commercialValue}</p>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-[#57534E] max-w-[200px]">
                        {rec.pendingRequirement}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={rec.status} />
                      </td>
                      <td
                        className="px-4 py-3.5 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Link
                          to={`/shipments/${rec.shipmentId}`}
                          className="text-xs font-medium text-[#1A1A1A] hover:text-[#D94E28] underline underline-offset-4"
                        >
                          Shipment
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          )}
        </div>

        {/* Right Detailed Clearance Panel */}
        {(activeRecord || shipments.length > 0) && (
          <div className="xl:col-span-4">
            <div className="border border-[#DDD8D0] bg-white p-6 space-y-5">
              <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-[#D94E28]" />
                  <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                    {activeRecord?.declarationRef || 'New Customs Filing'}
                  </h2>
                </div>
                {activeRecord && <StatusBadge status={activeRecord.status} />}
              </div>

              {activeRecord ? (
                <div className="text-xs space-y-1.5 border border-[#DDD8D0] bg-[#FAF8F5] p-3.5">
                  <p><strong>Shipment:</strong> {activeRecord.shipmentRef}</p>
                  <p><strong>Destination:</strong> {activeRecord.destination}</p>
                  <p><strong>Submission Date:</strong> {activeRecord.submissionDate}</p>
                  <p><strong>Clearance Date:</strong> {activeRecord.clearanceDate || 'Pending'}</p>
                </div>
              ) : (
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Select Shipment
                  </label>
                  <select
                    value={targetShipmentId || shipments[0]?.id || ''}
                    onChange={(e) => setTargetShipmentId(e.target.value)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs font-medium"
                  >
                    {shipments.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.reference} — {s.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <form onSubmit={handleSave} className="space-y-4">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                      Shipping Bill / Declaration Ref
                    </label>
                    <input
                      type="text"
                      value={declarationRef}
                      onChange={(e) => setDeclarationRef(e.target.value)}
                      placeholder="SB-2026-..."
                      className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                      HS Code
                    </label>
                    <input
                      type="text"
                      value={hsCode}
                      onChange={(e) => setHsCode(e.target.value)}
                      placeholder="0904.11"
                      className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-2 text-xs"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Update Customs Status
                  </label>
                  <select
                    value={nextStatus}
                    onChange={(e) => setNextStatus(e.target.value as ClearanceStatus)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs font-medium focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                  >
                    {CLEARANCE_STATUSES.map((st) => (
                      <option key={st} value={st}>
                        {st}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Pending Requirement
                  </label>
                  <input
                    type="text"
                    value={pendingReq}
                    onChange={(e) => setPendingReq(e.target.value)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Broker Compliance Notes
                  </label>
                  <textarea
                    rows={3}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                  />
                </div>

                <button
                  type="submit"
                  disabled={saving}
                  className="w-full rounded-sm bg-[#D94E28] py-2.5 text-xs font-medium text-white hover:bg-[#BD411F] disabled:opacity-50"
                >
                  {saving ? 'Saving to Backend...' : 'Save Customs Clearance Record'}
                </button>
              </form>
            </div>

            {/* Compact Port Location Map linked to selected clearance */}
            {(() => {
              const shpId = activeRecord?.shipmentId || targetShipmentId || shipments[0]?.id;
              const linkedShipment = shipments.find((s) => s.id === shpId);
              if (!linkedShipment) return null;
              const cusMap = buildCustomsPortMapData(linkedShipment);
              return (
                <div className="mt-6">
                  <LogiMap
                    title={`Port & Clearance Location (${linkedShipment.reference})`}
                    subtitle={`${linkedShipment.originPort} → ${linkedShipment.destinationPort}`}
                    markers={cusMap.markers}
                    paths={cusMap.paths}
                    heightClass="h-[210px]"
                    footerRight={linkedShipment.destinationPort}
                  />
                </div>
              );
            })()}
          </div>
        )}
      </div>
    </div>
  );
};
