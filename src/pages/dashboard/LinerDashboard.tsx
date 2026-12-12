import React from 'react';
import { Link } from 'react-router-dom';
import { Anchor, ArrowRight, Check, Ship, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { ActivityTimeline } from '../../components/timeline/ActivityTimeline';
import { formatShortDate, ROLE_LABELS } from '../../utils/formatters';

export const LinerDashboard: React.FC = () => {
  const {
    user,
    shipments,
    stakeholders,
    documents,
    tasks,
    activities,
    bookings,
    respondToBooking,
    containers,
    vessels,
    billOfLadings,
  } = useApp();

  const maritimeShipments = shipments.filter(
    (s) => s.transportMode === 'Sea Freight' || s.transportMode === 'Multimodal'
  );
  const linerDocs = documents.filter(
    (d) =>
      d.type === 'Bill of Lading' ||
      d.type === 'VGM Declaration' ||
      d.uploadedByRole === 'shipping_liner'
  );
  const linerTasks = tasks.filter(
    (t) => t.status !== 'Completed' && (t.assignedRole === 'shipping_liner' || t.title.toLowerCase().includes('vgm'))
  );

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow={`Shipping Liner Desk · ${user.company}`}
        title="Vessel Allocation & Bill of Lading Desk"
        description="Manage vessel bookings, container equipment assignments, VGM cut-offs, and Master Bill of Lading coordination."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              to="/containers"
              className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
            >
              Container Management
            </Link>
            <Link
              to="/bookings"
              className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
            >
              Review Booking Requests
            </Link>
          </div>
        }
      />

      {/* Liner Summary Strip */}
      <div className="grid grid-cols-2 divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white md:grid-cols-4 md:divide-x md:divide-y-0">
        <div className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            Pending Bookings
          </p>
          <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-[#D94E28]">
            {bookings.filter((b) => b.status === 'Pending').length}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">Requests awaiting confirmation</p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            Confirmed Bookings
          </p>
          <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-[#1E5631]">
            {bookings.filter((b) => b.status === 'Confirmed').length}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">Locked vessel slots</p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            Allocated Containers
          </p>
          <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-[#1A1A1A]">
            {containers.filter((c) => c.allocationStatus === 'Allocated').length}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">Active ISO units</p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            B/L Pending
          </p>
          <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-[#1A1A1A]">
            {billOfLadings.filter((b) => b.status !== 'Final B/L Issued').length}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">Draft &amp; review stage</p>
        </div>
      </div>

      {/* Incoming Vessel Booking Requests */}
      <section className="border border-[#DDD8D0] bg-white">
        <div className="flex items-center justify-between border-b border-[#DDD8D0] px-5 py-4">
          <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
            Vessel Booking Requests ({bookings.length})
          </h2>
          <Link to="/bookings" className="text-xs font-medium text-[#D94E28] hover:underline">
            All booking requests
          </Link>
        </div>
        <div className="divide-y divide-[#DDD8D0]">
          {bookings.length === 0 && (
            <p className="p-6 text-center text-xs text-[#77736D]">
              No vessel booking requests yet.
            </p>
          )}
          {bookings.map((bk) => (
            <div
              key={bk.id}
              className="p-5 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between"
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-mono font-semibold text-[#D94E28]">{bk.bookingRef}</span>
                  <span className="font-mono text-[#77736D]">· {bk.shipmentRef}</span>
                  <StatusBadge status={bk.status} />
                </div>
                <p className="text-sm font-medium text-[#1A1A1A]">
                  {bk.cargoDescription} ({bk.containerType})
                </p>
                <p className="text-xs text-[#57534E]">
                  {bk.originPort} → {bk.destinationPort} · Sailing {formatShortDate(bk.preferredSailingDate)} · {bk.forwarder}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <Link
                  to={`/shipments/${bk.shipmentId}`}
                  className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  View
                </Link>
                {bk.status === 'Pending' && (
                  <>
                    <button
                      type="button"
                      onClick={() => respondToBooking(bk.id, 'Rejected')}
                      className="inline-flex items-center gap-1 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-1.5 text-xs font-medium text-[#B42318]"
                    >
                      <X className="h-3.5 w-3.5" />
                      Reject
                    </button>
                    <button
                      type="button"
                      onClick={() => respondToBooking(bk.id, 'Confirmed')}
                      className="inline-flex items-center gap-1 rounded-sm bg-[#1E5631] px-3 py-1.5 text-xs font-medium text-white"
                    >
                      <Check className="h-3.5 w-3.5" />
                      Accept
                    </button>
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-12">
        <div className="xl:col-span-8 space-y-8">
          {/* Vessel & Container Allocation Table */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Ship className="h-4 w-4 text-[#D94E28]" />
                <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
                  Relevant Vessel Bookings & Equipment
                </h2>
              </div>
              <Link
                to="/shipments"
                className="text-xs font-medium text-[#D94E28] hover:underline"
              >
                All shipments
              </Link>
            </div>
            <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
              {maritimeShipments.length === 0 ? (
                <p className="p-8 text-center text-xs text-[#77736D]">
                  No assigned sea freight shipments yet.
                </p>
              ) : (
              <table className="w-full min-w-[680px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
                    <th className="px-4 py-3">Booking / Ref</th>
                    <th className="px-4 py-3">Vessel & Equipment</th>
                    <th className="px-4 py-3">POL → POD</th>
                    <th className="px-4 py-3">ETD</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Workspace</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DDD8D0]">
                  {maritimeShipments.map((shp) => (
                    <tr key={shp.id} className="hover:bg-[#FAF8F5]">
                      <td className="px-4 py-3.5">
                        <p className="font-mono text-xs font-semibold text-[#1A1A1A]">
                          {shp.bookingReference ?? 'Pending Booking'}
                        </p>
                        <p className="text-[11px] text-[#77736D]">{shp.reference}</p>
                      </td>
                      <td className="px-4 py-3.5 text-xs">
                        <p className="font-medium text-[#1A1A1A]">
                          {shp.vesselName ?? 'Awaiting Vessel Assignment'}
                        </p>
                        <p className="text-[11px] text-[#77736D]">
                          {shp.containerAllocation ?? shp.packagingType}
                        </p>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-[#57534E]">
                        {shp.originPort} → {shp.destinationPort}
                      </td>
                      <td className="px-4 py-3.5 text-xs tabular-nums">
                        {formatShortDate(shp.expectedDeparture)}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={shp.status} />
                      </td>
                      <td className="px-4 py-3.5 text-right">
                        <Link
                          to={`/shipments/${shp.id}`}
                          className="inline-flex items-center gap-1 text-xs font-medium text-[#1A1A1A] hover:text-[#D94E28]"
                        >
                          Open <ArrowRight className="h-3.5 w-3.5" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              )}
            </div>
          </section>

          {/* Recent Activities */}
          <section className="space-y-3">
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Carrier & Port Activity
            </h2>
            <ActivityTimeline events={activities.slice(0, 4)} />
          </section>
        </div>

        {/* Right Rail: Document Overview, Collaboration Status, Pending Tasks */}
        <div className="xl:col-span-4 space-y-6">
          {/* Upcoming Sailings */}
          <section className="border border-[#DDD8D0] bg-white">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] px-5 py-3.5">
              <h3 className="font-serif text-base font-semibold text-[#1A1A1A]">
                Upcoming Vessel Sailings
              </h3>
              <Link to="/vessels" className="text-xs font-medium text-[#D94E28] hover:underline">
                Schedules &amp; B/L
              </Link>
            </div>
            <div className="divide-y divide-[#DDD8D0]">
              {vessels.map((v) => (
                <div key={v.id} className="px-4 py-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-[#1A1A1A]">
                      {v.vesselName} ({v.voyageNumber})
                    </span>
                    <StatusBadge status={v.status} />
                  </div>
                  <p className="text-[11px] text-[#77736D]">
                    {v.originPort} → {v.destinationPort} · ETD {formatShortDate(v.etd)}
                  </p>
                </div>
              ))}
            </div>
          </section>

          <section className="border border-[#DDD8D0] bg-white">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] px-5 py-3.5">
              <div className="flex items-center gap-2">
                <Anchor className="h-4 w-4 text-[#D94E28]" />
                <h3 className="font-serif text-base font-semibold text-[#1A1A1A]">
                  B/L & Carrier Documents
                </h3>
              </div>
              <Link to="/documents" className="text-xs font-medium text-[#D94E28] hover:underline">
                Centre
              </Link>
            </div>
            <div className="divide-y divide-[#DDD8D0]">
              {linerDocs.map((doc) => (
                <Link
                  key={doc.id}
                  to={`/documents/${doc.id}`}
                  className="flex items-center justify-between gap-2 px-4 py-3 text-xs hover:bg-[#FAF8F5]"
                >
                  <div className="min-w-0">
                    <p className="font-medium text-[#1A1A1A] truncate">{doc.name}</p>
                    <p className="text-[11px] text-[#77736D]">{doc.shipmentRef}</p>
                  </div>
                  <StatusBadge status={doc.reviewStatus} />
                </Link>
              ))}
            </div>
          </section>

          <section className="border border-[#DDD8D0] bg-white">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] px-5 py-3.5">
              <h3 className="font-serif text-base font-semibold text-[#1A1A1A]">
                Collaboration Status
              </h3>
              <Link
                to="/collaboration"
                className="text-xs font-medium text-[#D94E28] hover:underline"
              >
                Directory
              </Link>
            </div>
            <div className="divide-y divide-[#DDD8D0]">
              {stakeholders
                .filter((s) => s.role === 'shipping_liner' || s.role === 'freight_forwarder')
                .slice(0, 4)
                .map((stk) => (
                  <div
                    key={stk.id}
                    className="flex items-center justify-between gap-2 px-4 py-3 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-[#1A1A1A] truncate">{stk.company}</p>
                      <p className="text-[11px] text-[#77736D]">{ROLE_LABELS[stk.role]}</p>
                    </div>
                    <StatusBadge status={stk.invitationStatus} />
                  </div>
                ))}
            </div>
          </section>

          <section className="border border-[#DDD8D0] bg-white">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] px-5 py-3.5">
              <h3 className="font-serif text-base font-semibold text-[#1A1A1A]">
                Pending Vessel Tasks
              </h3>
              <Link to="/tasks" className="text-xs font-medium text-[#D94E28] hover:underline">
                Tasks
              </Link>
            </div>
            <div className="divide-y divide-[#DDD8D0]">
              {linerTasks.map((t) => (
                <div key={t.id} className="p-4 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[#77736D]">{t.shipmentRef}</span>
                    <StatusBadge status={t.priority} />
                  </div>
                  <p className="font-medium text-[#1A1A1A]">{t.title}</p>
                  <p className="text-[11px] text-[#77736D]">Due {formatShortDate(t.dueDate)}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
