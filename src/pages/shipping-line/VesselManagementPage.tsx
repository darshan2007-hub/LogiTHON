import React, { useState } from 'react';
import { Anchor, Ship } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { LogiMap } from '../../components/maps/LogiMap';
import { buildVesselTrackingMapData } from '../../data/mapLocations';
import { BillOfLadingRecord, SailingStatus } from '../../types';
import { formatShortDate } from '../../utils/formatters';

const SAILING_STATUSES: SailingStatus[] = [
  'Scheduled',
  'Booking Open',
  'Booking Confirmed',
  'Departed',
  'In Transit',
  'Arrived',
  'Delayed',
];

export const VesselManagementPage: React.FC = () => {
  const { vessels, containers, updateVesselStatus, billOfLadings, updateBillOfLadingStatus } =
    useApp();
  const [previewBl, setPreviewBl] = useState<BillOfLadingRecord | null>(null);
  const [selectedVesselId, setSelectedVesselId] = useState(vessels[0]?.id ?? '');
  const trackedVessel = vessels.find((v) => v.id === selectedVesselId) ?? vessels[0];
  const trackedContainer = trackedVessel
    ? containers.find((c) => trackedVessel.shipmentRefs.includes(c.shipmentRef))
    : undefined;

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Ocean Carrier Schedules & B/L Issuance"
        title="Vessel &amp; Sailing Details"
        description="Manage vessel departure/arrival status and execute the milestone-gated Bill of Lading workflow."
      />

      {/* Vessel Schedules Table */}
      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <Ship className="h-4 w-4 text-[#D94E28]" />
          <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
            Active Vessel Schedules
          </h2>
        </div>

        {vessels.length === 0 ? (
          <EmptyState
            title="No active vessel schedules yet."
            description="Confirmed sea freight carrier bookings will appear here."
          />
        ) : (
        <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
          <table className="w-full min-w-[820px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
                <th className="px-4 py-3">Vessel &amp; Voyage</th>
                <th className="px-4 py-3">POL → POD</th>
                <th className="px-4 py-3">ETD / ATD</th>
                <th className="px-4 py-3">ETA / ATA</th>
                <th className="px-4 py-3">Shipments</th>
                <th className="px-4 py-3">Sailing Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DDD8D0]">
              {vessels.map((v) => (
                <tr key={v.id} className="hover:bg-[#FAF8F5]">
                  <td className="px-4 py-3.5">
                    <p className="font-medium text-[#1A1A1A]">{v.vesselName}</p>
                    <p className="font-mono text-[11px] text-[#77736D]">{v.voyageNumber}</p>
                  </td>
                  <td className="px-4 py-3.5 text-xs text-[#57534E]">
                    {v.originPort} → {v.destinationPort}
                  </td>
                  <td className="px-4 py-3.5 text-xs tabular-nums">
                    <p>{formatShortDate(v.etd)}</p>
                    <p className="text-[11px] text-[#77736D]">ATD: {v.atd}</p>
                  </td>
                  <td className="px-4 py-3.5 text-xs tabular-nums">
                    <p>{formatShortDate(v.eta)}</p>
                    <p className="text-[11px] text-[#77736D]">ATA: {v.ata}</p>
                  </td>
                  <td className="px-4 py-3.5 font-mono text-xs text-[#D94E28]">
                    {v.shipmentRefs.join(', ')}
                  </td>
                  <td className="px-4 py-3.5">
                    <select
                      aria-label={`Sailing status for ${v.vesselName}`}
                      value={v.status}
                      onChange={(e) =>
                        updateVesselStatus(v.id, e.target.value as SailingStatus)
                      }
                      className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-1.5 text-xs font-medium text-[#1A1A1A]"
                    >
                      {SAILING_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}

        {/* Vessel Tracking Map (Manual Entry — Live AIS Not Connected) */}
        {trackedVessel &&
          (() => {
            const vslMap = buildVesselTrackingMapData(trackedVessel, trackedContainer);
            return (
              <div className="pt-2 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[#57534E]">
                    Tracked Vessel:
                  </span>
                  <select
                    aria-label="Select vessel for tracking map"
                    value={trackedVessel.id}
                    onChange={(e) => setSelectedVesselId(e.target.value)}
                    className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-xs font-medium text-[#1A1A1A]"
                  >
                    {vessels.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.vesselName} ({v.voyageNumber}) — {v.originPort} → {v.destinationPort}
                      </option>
                    ))}
                  </select>
                </div>
                <LogiMap
                  title={`Vessel Tracking Map — ${trackedVessel.vesselName} (${trackedVessel.voyageNumber})`}
                  subtitle={`${trackedVessel.originPort} → ${trackedVessel.destinationPort} · Status: ${trackedVessel.status}`}
                  badgeText="Manual Carrier Entry (Live AIS Not Connected)"
                  markers={vslMap.markers}
                  paths={vslMap.paths}
                  heightClass="h-[300px]"
                  footerRight={`ETA: ${formatShortDate(trackedVessel.eta)}`}
                />
              </div>
            );
          })()}
      </section>

      {/* Bill of Lading Workflow Section */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Anchor className="h-4 w-4 text-[#D94E28]" />
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Bill of Lading Workflow (Milestone-Gated)
            </h2>
          </div>
          <span className="text-xs text-[#77736D]">
            Final B/L requires confirmed booking &amp; container allocation
          </span>
        </div>

        <div className="space-y-4">
          {billOfLadings.map((bl) => (
            <div key={bl.id} className="border border-[#DDD8D0] bg-white p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DDD8D0] pb-3">
                <div className="flex items-center gap-2.5">
                  <span className="font-mono text-xs font-semibold text-[#D94E28]">
                    {bl.blNumber}
                  </span>
                  <span className="font-mono text-xs text-[#77736D]">
                    · {bl.shipmentRef}
                  </span>
                  <StatusBadge status={bl.status} />
                </div>
                <span className="text-xs text-[#77736D]">Issue Date: {bl.issueDate}</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Shipper</span>
                  <p className="font-medium text-[#1A1A1A]">{bl.shipper}</p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Consignee</span>
                  <p className="font-medium text-[#1A1A1A]">{bl.consignee}</p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Vessel / Container</span>
                  <p className="font-medium text-[#1A1A1A]">
                    {bl.vesselName} ({bl.voyageNumber}) · {bl.containerNumber}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-[#77736D]">Cargo &amp; Terms</span>
                  <p className="font-medium text-[#1A1A1A]">
                    {bl.grossWeight} · {bl.freightTerms}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[#DDD8D0]">
                <button
                  type="button"
                  onClick={() => setPreviewBl(bl)}
                  className="rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  Preview Draft B/L
                </button>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => updateBillOfLadingStatus(bl.id, 'B/L Under Review')}
                    className="rounded-sm border border-[#E7D39F] bg-[#FEF9EC] px-3.5 py-1.5 text-xs font-medium text-[#92400E]"
                  >
                    Move to B/L Under Review
                  </button>
                  <button
                    type="button"
                    onClick={() => updateBillOfLadingStatus(bl.id, 'Final B/L Issued')}
                    className="rounded-sm bg-[#1E5631] px-4 py-1.5 text-xs font-medium text-white hover:bg-[#174427]"
                  >
                    Issue Final B/L
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {previewBl && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-[#1A1A1A]/45" onClick={() => setPreviewBl(null)} />
          <div className="relative z-10 w-full max-w-2xl border border-[#DDD8D0] bg-white p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="font-mono text-xs text-[#D94E28]">{previewBl.blNumber}</p>
                <h3 className="font-serif text-xl font-semibold">
                  Bill of Lading — {previewBl.status}
                </h3>
              </div>
              <StatusBadge status={previewBl.status} size="md" />
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs border border-[#DDD8D0] bg-[#FAF8F5] p-4">
              <p><strong>Shipper:</strong> {previewBl.shipper}</p>
              <p><strong>Consignee:</strong> {previewBl.consignee}</p>
              <p><strong>Notify Party:</strong> {previewBl.notifyParty}</p>
              <p><strong>Container:</strong> {previewBl.containerNumber}</p>
              <p><strong>Port of Loading:</strong> {previewBl.portOfLoading}</p>
              <p><strong>Port of Discharge:</strong> {previewBl.portOfDischarge}</p>
              <p><strong>Packages:</strong> {previewBl.packages}</p>
              <p><strong>Gross Weight:</strong> {previewBl.grossWeight}</p>
            </div>
            <p className="text-xs text-[#57534E]">
              <strong>Cargo Description:</strong> {previewBl.cargoDescription}
            </p>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setPreviewBl(null)}
                className="rounded-sm bg-[#1A1A1A] px-4 py-2 text-xs font-medium text-white"
              >
                Close Preview
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
