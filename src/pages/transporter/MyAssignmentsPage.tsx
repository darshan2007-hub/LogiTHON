import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Truck, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/common/SearchInput';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { TransportAssignment } from '../../types';
import { formatShortDate, formatWeight } from '../../utils/formatters';

export const MyAssignmentsPage: React.FC = () => {
  const {
    transportAssignments,
    respondToTransportAssignment,
    updateVehicleDriver,
  } = useApp();

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');
  const [selected, setSelected] = useState<TransportAssignment | null>(
    transportAssignments[0] ?? null
  );
  const [rejectTarget, setRejectTarget] = useState<TransportAssignment | null>(null);
  const [rejectReason, setRejectReason] = useState('');

  const [vehicleNumber, setVehicleNumber] = useState(selected?.vehicleNumber ?? '');
  const [vehicleType, setVehicleType] = useState(selected?.vehicleType ?? '');
  const [containerCapacity, setContainerCapacity] = useState(
    selected?.containerCapacity ?? ''
  );
  const [driverName, setDriverName] = useState(selected?.driverName ?? '');
  const [driverPhone, setDriverPhone] = useState(selected?.driverPhone ?? '');

  const selectAssignment = (a: TransportAssignment) => {
    setSelected(a);
    setVehicleNumber(a.vehicleNumber);
    setVehicleType(a.vehicleType);
    setContainerCapacity(a.containerCapacity);
    setDriverName(a.driverName);
    setDriverPhone(a.driverPhone);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return transportAssignments.filter((a) => {
      if (statusFilter !== 'all' && a.decision !== statusFilter) return false;
      if (priorityFilter !== 'all' && a.priority !== priorityFilter) return false;
      if (!q) return true;
      return (
        a.assignmentCode.toLowerCase().includes(q) ||
        a.shipmentRef.toLowerCase().includes(q) ||
        a.exporter.toLowerCase().includes(q) ||
        a.pickupLocation.toLowerCase().includes(q) ||
        a.deliveryLocation.toLowerCase().includes(q) ||
        a.vehicleNumber.toLowerCase().includes(q)
      );
    });
  }, [transportAssignments, search, statusFilter, priorityFilter]);

  const handleSaveVehicle = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    updateVehicleDriver(selected.id, {
      vehicleNumber,
      vehicleType,
      containerCapacity,
      driverName,
      driverPhone,
    });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Transporter Dispatch"
        title="My Assignments"
        description="Accept or reject haulage assignments, inspect cargo handling instructions, and assign vehicle and driver details."
      />

      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 lg:flex-row lg:items-center lg:justify-between">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search shipment ID, pickup, destination, or vehicle..."
          className="w-full lg:max-w-sm"
        />
        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown
            label="Decision"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Pending', value: 'Pending' },
              { label: 'Accepted', value: 'Accepted' },
              { label: 'Rejected', value: 'Rejected' },
            ]}
          />
          <FilterDropdown
            label="Priority"
            value={priorityFilter}
            onChange={setPriorityFilter}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Urgent', value: 'Urgent' },
              { label: 'High', value: 'High' },
              { label: 'Medium', value: 'Medium' },
            ]}
          />
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No matching assignments"
          description="Try clearing search or filter criteria."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          {/* Left Assignments List */}
          <div className="xl:col-span-7 space-y-4">
            {filtered.map((a) => {
              const active = selected?.id === a.id;
              return (
                <div
                  key={a.id}
                  onClick={() => selectAssignment(a)}
                  className={`border p-5 bg-white cursor-pointer transition-colors ${
                    active ? 'border-[#D94E28]' : 'border-[#DDD8D0] hover:border-[#1A1A1A]'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[#D94E28]">
                        {a.assignmentCode}
                      </span>
                      <span className="font-mono text-xs text-[#77736D]">
                        · {a.shipmentRef}
                      </span>
                      <StatusBadge status={a.priority} />
                    </div>
                    <StatusBadge status={a.decision} />
                  </div>

                  <h3 className="font-serif text-lg font-semibold text-[#1A1A1A] mt-2">
                    {a.cargoDescription}
                  </h3>
                  <p className="text-xs text-[#57534E] mt-1">
                    {a.pickupLocation} → {a.deliveryLocation}
                  </p>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4 pt-3 border-t border-[#DDD8D0] text-xs">
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Weight</span>
                      <p className="font-medium tabular-nums">{formatWeight(a.weightKg)}</p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Packages</span>
                      <p className="font-medium">{a.packages}</p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Pickup</span>
                      <p className="font-medium tabular-nums">{formatShortDate(a.pickupDate)}</p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-[#77736D]">Deadline</span>
                      <p className="font-medium tabular-nums">
                        {formatShortDate(a.deliveryDeadline)}
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[#DDD8D0]">
                    <Link
                      to={`/shipments/${a.shipmentId}`}
                      onClick={(e) => e.stopPropagation()}
                      className="text-xs font-medium text-[#1A1A1A] hover:text-[#D94E28] underline underline-offset-4"
                    >
                      View Shipment Workspace
                    </Link>

                    <div
                      className="flex items-center gap-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      {a.decision === 'Pending' && (
                        <>
                          <button
                            type="button"
                            onClick={() => setRejectTarget(a)}
                            className="inline-flex items-center gap-1 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-1.5 text-xs font-medium text-[#B42318] hover:bg-[#f9e1dc]"
                          >
                            <X className="h-3.5 w-3.5" />
                            Reject
                          </button>
                          <button
                            type="button"
                            onClick={() => respondToTransportAssignment(a.id, 'Accepted')}
                            className="inline-flex items-center gap-1 rounded-sm bg-[#1E5631] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#174427]"
                          >
                            <Check className="h-3.5 w-3.5" />
                            Accept Assignment
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Right Vehicle & Driver Details Editor */}
          {selected && (
            <div className="xl:col-span-5">
              <div className="border border-[#DDD8D0] bg-white p-6 space-y-5 sticky top-24">
                <div className="flex items-center gap-2 border-b border-[#DDD8D0] pb-3">
                  <Truck className="h-4 w-4 text-[#D94E28]" />
                  <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                    Vehicle &amp; Driver Allocation ({selected.assignmentCode})
                  </h2>
                </div>

                <div className="border border-[#DDD8D0] bg-[#FAF8F5] p-3 text-xs space-y-1">
                  <p className="font-semibold text-[#1A1A1A]">Special Handling Instructions</p>
                  <p className="text-[#57534E]">{selected.specialInstructions}</p>
                </div>

                <form onSubmit={handleSaveVehicle} className="space-y-3.5">
                  <div>
                    <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                      Vehicle Registration Number
                    </label>
                    <input
                      type="text"
                      required
                      value={vehicleNumber}
                      onChange={(e) => setVehicleNumber(e.target.value)}
                      className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 font-mono text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                    />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                        Vehicle Type
                      </label>
                      <input
                        type="text"
                        required
                        value={vehicleType}
                        onChange={(e) => setVehicleType(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                        Container Capacity
                      </label>
                      <input
                        type="text"
                        required
                        value={containerCapacity}
                        onChange={(e) => setContainerCapacity(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                        Assigned Driver
                      </label>
                      <input
                        type="text"
                        required
                        value={driverName}
                        onChange={(e) => setDriverName(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                        Driver Contact Number
                      </label>
                      <input
                        type="text"
                        required
                        value={driverPhone}
                        onChange={(e) => setDriverPhone(e.target.value)}
                        className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                      />
                    </div>
                  </div>

                  <button
                    type="submit"
                    className="w-full rounded-sm bg-[#1A1A1A] py-2.5 text-xs font-medium text-white hover:bg-[#D94E28] transition-colors"
                  >
                    Save Vehicle &amp; Driver Details
                  </button>
                </form>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Rejection Reason Modal */}
      {rejectTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-[#1A1A1A]/45"
            onClick={() => setRejectTarget(null)}
          />
          <div className="relative z-10 w-full max-w-md border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4">
            <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Reject Assignment {rejectTarget.assignmentCode}
            </h3>
            <p className="text-xs text-[#57534E]">
              Provide a reason so the Freight Forwarder can re-allocate another carrier.
            </p>
            <textarea
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g., Reefer trailer unavailable for requested pickup slot..."
              className="w-full rounded-sm border border-[#DDD8D0] bg-white p-3 text-xs focus:border-[#1A1A1A] focus:outline-none"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRejectTarget(null)}
                className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  respondToTransportAssignment(rejectTarget.id, 'Rejected', rejectReason);
                  setRejectReason('');
                  setRejectTarget(null);
                }}
                className="rounded-sm bg-[#B42318] px-4 py-2 text-xs font-medium text-white"
              >
                Confirm Reject
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
