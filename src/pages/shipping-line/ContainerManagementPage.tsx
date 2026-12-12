import React, { useState } from 'react';
import { Container, Plus } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { ContainerAllocation, ContainerSizeType } from '../../types';

const CONTAINER_TYPES: ContainerSizeType[] = [
  '20FT Standard',
  '40FT Standard',
  '40FT High Cube',
  'Refrigerated Container',
];

export const ContainerManagementPage: React.FC = () => {
  const { containers, shipments, bookings, saveContainerAllocation } = useApp();

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ContainerAllocation | null>(null);
  const [shipmentId, setShipmentId] = useState(shipments[0]?.id ?? '');
  const [bookingRef, setBookingRef] = useState(bookings[0]?.bookingRef ?? '');
  const [containerNumber, setContainerNumber] = useState('');
  const [containerType, setContainerType] = useState<ContainerSizeType>('40FT High Cube');
  const [capacity, setCapacity] = useState('');
  const [gateInStatus, setGateInStatus] =
    useState<ContainerAllocation['gateInStatus']>('Gate-In Scheduled');
  const [allocationDate, setAllocationDate] = useState('');
  const [gateInDeadline, setGateInDeadline] = useState('');
  const [remarks, setRemarks] = useState('');
  const [saving, setSaving] = useState(false);

  const openModal = (existing?: ContainerAllocation) => {
    if (existing) {
      setEditing(existing);
      setShipmentId(existing.shipmentId);
      setBookingRef(existing.bookingRef);
      setContainerNumber(existing.containerNumber);
      setContainerType(existing.containerType);
      setCapacity(existing.capacity);
      setGateInStatus(existing.gateInStatus);
      setAllocationDate(existing.allocationDate);
      setGateInDeadline(existing.gateInDeadline);
      setRemarks(existing.remarks);
    } else {
      setEditing(null);
      setShipmentId(shipments[0]?.id ?? '');
      setBookingRef(bookings[0]?.bookingRef ?? '');
      setContainerNumber('');
      setContainerType('40FT High Cube');
      setCapacity('');
      setGateInStatus('Gate-In Scheduled');
      setAllocationDate(new Date().toISOString().slice(0, 10));
      setGateInDeadline('');
      setRemarks('');
    }
    setModalOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await saveContainerAllocation({
        id: editing?.id,
        shipmentId,
        bookingRef,
        containerNumber,
        containerType,
        capacity,
        gateInStatus,
        allocationDate,
        gateInDeadline,
        remarks,
      });
      setModalOpen(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Equipment Control"
        title="Container Management"
        description="Allocate ISO shipping containers to confirmed vessel bookings and monitor port gate-in milestones."
        actions={
          <button
            type="button"
            onClick={() => openModal()}
            className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
          >
            <Plus className="h-3.5 w-3.5" />
            Allocate Container
          </button>
        }
      />

      {containers.length === 0 ? (
        <EmptyState
          title="No container allocations yet."
          description="Allocate an ISO container to any assigned shipment to persist equipment & gate-in status."
        />
      ) : (
      <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
        <table className="w-full min-w-[820px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
              <th className="px-4 py-3">Container No.</th>
              <th className="px-4 py-3">Shipment / Booking</th>
              <th className="px-4 py-3">Type &amp; Capacity</th>
              <th className="px-4 py-3">Allocation</th>
              <th className="px-4 py-3">Gate-In Status</th>
              <th className="px-4 py-3">Gate-In Deadline</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DDD8D0]">
            {containers.map((c) => (
              <tr key={c.id} className="hover:bg-[#FAF8F5]">
                <td className="px-4 py-3.5 font-mono text-xs font-semibold text-[#1A1A1A]">
                  <span className="inline-flex items-center gap-1.5">
                    <Container className="h-3.5 w-3.5 text-[#D94E28]" />
                    {c.containerNumber}
                  </span>
                </td>
                <td className="px-4 py-3.5 text-xs">
                  <p className="font-mono font-semibold text-[#D94E28]">{c.shipmentRef}</p>
                  <p className="font-mono text-[11px] text-[#77736D]">{c.bookingRef}</p>
                </td>
                <td className="px-4 py-3.5 text-xs">
                  <p className="font-medium text-[#1A1A1A]">{c.containerType}</p>
                  <p className="text-[11px] text-[#77736D]">{c.capacity}</p>
                </td>
                <td className="px-4 py-3.5">
                  <StatusBadge status={c.allocationStatus} />
                </td>
                <td className="px-4 py-3.5">
                  <StatusBadge status={c.gateInStatus} />
                </td>
                <td className="px-4 py-3.5 font-mono text-xs text-[#57534E]">
                  {c.gateInDeadline}
                </td>
                <td className="px-4 py-3.5 text-right">
                  <button
                    type="button"
                    onClick={() => openModal(c)}
                    className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-1 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                  >
                    Edit / Gate-In
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      )}

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-[#1A1A1A]/45" onClick={() => setModalOpen(false)} />
          <form
            onSubmit={handleSubmit}
            className="relative z-10 w-full max-w-lg border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4"
          >
            <h3 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              {editing ? `Update Allocation — ${editing.containerNumber}` : 'Allocate Shipping Container'}
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Shipment ID</label>
                <select
                  value={shipmentId}
                  onChange={(e) => setShipmentId(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
                >
                  {shipments.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.reference} — {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Booking Reference</label>
                <input
                  type="text"
                  required
                  value={bookingRef}
                  onChange={(e) => setBookingRef(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 font-mono text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Container Number</label>
                <input
                  type="text"
                  required
                  value={containerNumber}
                  onChange={(e) => setContainerNumber(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Container Type</label>
                <select
                  value={containerType}
                  onChange={(e) => setContainerType(e.target.value as ContainerSizeType)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
                >
                  {CONTAINER_TYPES.map((ct) => (
                    <option key={ct} value={ct}>
                      {ct}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Capacity</label>
                <input
                  type="text"
                  required
                  value={capacity}
                  onChange={(e) => setCapacity(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Gate-In Status</label>
                <select
                  value={gateInStatus}
                  onChange={(e) =>
                    setGateInStatus(e.target.value as ContainerAllocation['gateInStatus'])
                  }
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
                >
                  <option value="Not Arrived">Not Arrived</option>
                  <option value="Gate-In Scheduled">Gate-In Scheduled</option>
                  <option value="Gate-In Confirmed">Gate-In Confirmed</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Gate-In Deadline</label>
                <input
                  type="text"
                  required
                  value={gateInDeadline}
                  onChange={(e) => setGateInDeadline(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 font-mono text-xs"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium mb-1">Remarks</label>
              <input
                type="text"
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
              />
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
                disabled={saving}
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white disabled:opacity-50"
              >
                {saving ? 'Saving...' : 'Save Allocation'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
