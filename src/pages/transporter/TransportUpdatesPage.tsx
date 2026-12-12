import React, { useState } from 'react';
import { CheckCircle2, FileText, MapPin, Upload } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { DocumentUpload } from '../../components/documents/DocumentUpload';
import { LogiMap } from '../../components/maps/LogiMap';
import { buildTransporterMapData } from '../../data/mapLocations';
import { TransportStage } from '../../types';

const STAGES: TransportStage[] = [
  'Assignment Received',
  'Assignment Accepted',
  'Vehicle Dispatched',
  'Cargo Picked Up',
  'In Transit',
  'Reached Port',
  'Cargo Delivered',
];

export const TransportUpdatesPage: React.FC = () => {
  const {
    transportAssignments,
    updateTransportStage,
    shipments,
    documents,
    uploadDocument,
  } = useApp();

  const [selectedId, setSelectedId] = useState(transportAssignments[0]?.id ?? '');
  const active =
    transportAssignments.find((a) => a.id === selectedId) ?? transportAssignments[0];

  const [modalOpen, setModalOpen] = useState(false);
  const [newStage, setNewStage] = useState<TransportStage>('Reached Port');
  const [updateTime, setUpdateTime] = useState(new Date().toISOString().slice(0, 16).replace('T', ' '));
  const [location, setLocation] = useState('');
  const [remarks, setRemarks] = useState('');
  const [docName, setDocName] = useState('');

  const transportDocs = documents.filter(
    (d) =>
      d.type === 'Transport Receipt' ||
      d.type === 'Proof of Delivery' ||
      d.type === 'VGM Declaration' ||
      d.uploadedByRole === 'transporter'
  );

  const handleOpenModal = () => {
    if (!active) return;
    const currentIdx = STAGES.indexOf(active.stage);
    const nextStage = STAGES[Math.min(STAGES.length - 1, currentIdx + 1)];
    setNewStage(nextStage);
    setLocation(active.deliveryLocation);
    setRemarks('');
    setDocName('');
    setModalOpen(true);
  };

  const handleSubmitUpdate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!active) return;
    updateTransportStage(active.id, {
      stage: newStage,
      timestamp: updateTime,
      location: location.trim() || active.deliveryLocation,
      remarks: remarks.trim() || `Stage progressed to ${newStage}.`,
      documentAttached: docName.trim() || undefined,
    });
    setModalOpen(false);
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Fleet Execution & Proof of Delivery"
        title="Transport Updates"
        description="Advance shipment movement stages, record port gate-in timestamps, and upload transport receipts or Proof of Delivery."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Select assignment"
              value={active?.id ?? ''}
              onChange={(e) => setSelectedId(e.target.value)}
              className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs font-medium text-[#1A1A1A]"
            >
              {transportAssignments.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.assignmentCode} — {a.shipmentRef}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleOpenModal}
              className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
            >
              Update Transport Status
            </button>
          </div>
        }
      />

      {active && (
        <>
          {/* 7-Stage Status Tracker */}
          <section className="border border-[#DDD8D0] bg-white p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="font-mono text-xs font-semibold text-[#D94E28]">
                  {active.shipmentRef} · {active.vehicleNumber}
                </p>
                <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
                  {active.pickupLocation} → {active.deliveryLocation}
                </h2>
              </div>
              <StatusBadge status={active.stage} size="md" />
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
              {STAGES.map((st, idx) => {
                const currentIdx = STAGES.indexOf(active.stage);
                const done = idx < currentIdx;
                const current = idx === currentIdx;
                return (
                  <div
                    key={st}
                    className={`border p-3 text-xs ${
                      current
                        ? 'border-[#D94E28] bg-[#FDF4ED]'
                        : done
                          ? 'border-[#B8D6C1] bg-[#EEF5F0]'
                          : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#77736D]'
                    }`}
                  >
                    <div className="flex items-center justify-between font-mono text-[10px]">
                      <span>0{idx + 1}</span>
                      {done && <CheckCircle2 className="h-3.5 w-3.5 text-[#1E5631]" />}
                    </div>
                    <p className="mt-1.5 font-medium text-[#1A1A1A]">{st}</p>
                  </div>
                );
              })}
            </div>
          </section>

          {/* Vehicle Tracking Map (Simulated Demo GPS) */}
          {(() => {
            const trnMap = buildTransporterMapData(active);
            return (
              <LogiMap
                title={`Vehicle Tracking Map — ${active.vehicleNumber}`}
                subtitle={`Driver: ${active.driverName} (${active.driverPhone}) · ${active.vehicleType}`}
                badgeText="Simulated Demo GPS"
                markers={trnMap.markers}
                paths={trnMap.paths}
                heightClass="h-[290px]"
                footerRight={`Est. Arrival: ${active.deliveryDeadline} (${Math.round(trnMap.progressRatio * 100)}% route)`}
              />
            );
          })()}

          {/* Two-column: Movement Updates Log + Transport Documents */}
          <div className="grid grid-cols-1 gap-8 xl:grid-cols-12">
            <section className="xl:col-span-6 border border-[#DDD8D0] bg-white p-6 space-y-4">
              <h2 className="font-serif text-lg font-semibold text-[#1A1A1A] border-b border-[#DDD8D0] pb-3">
                Movement History ({active.updates.length})
              </h2>
              <div className="space-y-4">
                {active.updates.map((u) => (
                  <div key={u.id} className="border border-[#DDD8D0] bg-[#FAF8F5] p-4 space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <StatusBadge status={u.stage} />
                      <span className="font-mono text-[11px] text-[#77736D]">{u.timestamp}</span>
                    </div>
                    <p className="text-xs font-medium text-[#1A1A1A] flex items-center gap-1.5 pt-1">
                      <MapPin className="h-3.5 w-3.5 text-[#D94E28]" />
                      {u.location}
                    </p>
                    <p className="text-xs text-[#57534E]">{u.remarks}</p>
                    {u.documentAttached && (
                      <p className="text-[11px] font-mono text-[#1E5631] pt-1">
                        Attached: {u.documentAttached}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </section>

            <section className="xl:col-span-6 space-y-5">
              <DocumentUpload
                shipments={shipments}
                defaultShipmentId={active.shipmentId}
                onUpload={uploadDocument}
              />

              <div className="border border-[#DDD8D0] bg-white p-5 space-y-3">
                <h3 className="font-serif text-base font-semibold text-[#1A1A1A]">
                  Transport &amp; Delivery Documents
                </h3>
                <div className="divide-y divide-[#DDD8D0]">
                  {transportDocs.map((doc) => (
                    <div
                      key={doc.id}
                      className="flex items-center justify-between py-2.5 text-xs"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <FileText className="h-3.5 w-3.5 text-[#D94E28] shrink-0" />
                        <div className="truncate">
                          <p className="font-medium text-[#1A1A1A] truncate">{doc.name}</p>
                          <p className="text-[11px] text-[#77736D]">
                            {doc.shipmentRef} · {doc.type}
                          </p>
                        </div>
                      </div>
                      <StatusBadge status={doc.reviewStatus} />
                    </div>
                  ))}
                </div>
              </div>
            </section>
          </div>
        </>
      )}

      {/* Update Status Modal */}
      {modalOpen && active && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-[#1A1A1A]/45" onClick={() => setModalOpen(false)} />
          <form
            onSubmit={handleSubmitUpdate}
            className="relative z-10 w-full max-w-lg border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4"
          >
            <h3 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Update Transport Status — {active.shipmentRef}
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  New Status
                </label>
                <select
                  value={newStage}
                  onChange={(e) => setNewStage(e.target.value as TransportStage)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
                >
                  {STAGES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Update Date &amp; Time
                </label>
                <input
                  type="text"
                  required
                  value={updateTime}
                  onChange={(e) => setUpdateTime(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 font-mono text-xs"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Location
              </label>
              <input
                type="text"
                required
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="e.g., Chennai Port Gate B3"
                className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Remarks
              </label>
              <textarea
                rows={2}
                required
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                placeholder="Enter gate-in timestamp, seal number, or delivery notes..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Supporting Document Filename (Optional)
              </label>
              <div className="relative">
                <Upload className="h-3.5 w-3.5 text-[#77736D] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={docName}
                  onChange={(e) => setDocName(e.target.value)}
                  placeholder="e.g., Gate_In_EIR_0418.pdf"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white pl-8 pr-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
              >
                Save &amp; Post to Timeline
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
