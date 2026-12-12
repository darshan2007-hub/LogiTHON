import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Calendar, Package, Scale, Ship } from 'lucide-react';
import { Shipment, ShipmentStakeholder, ShipmentStatus } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { formatShortDate, formatVolume, formatWeight, ROLE_LABELS } from '../../utils/formatters';

interface ShipmentHeaderProps {
  shipment: Shipment;
  stakeholders: ShipmentStakeholder[];
  onStatusChange?: (status: ShipmentStatus) => void;
  statusOptions?: ShipmentStatus[];
  canOpenPlanning?: boolean;
  actions?: React.ReactNode;
}

const STATUS_OPTIONS: ShipmentStatus[] = [
  'Draft',
  'Planning',
  'Documentation',
  'Customs Review',
  'Booking Confirmed',
  'In Transit',
  'Cleared',
  'Action Required',
];

export const ShipmentHeader: React.FC<ShipmentHeaderProps> = ({
  shipment,
  stakeholders,
  onStatusChange,
  statusOptions = STATUS_OPTIONS,
  canOpenPlanning = true,
  actions,
}) => {
  return (
    <section className="border border-[#DDD8D0] bg-white">
      <div className="flex flex-col gap-5 border-b border-[#DDD8D0] p-6 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="border border-[#DDD8D0] bg-[#F0EDE7] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#1A1A1A]">
              {shipment.reference}
            </span>
            <StatusBadge status={shipment.status} size="md" />
            <span className="text-xs text-[#77736D]">
              Incoterms: <strong className="text-[#1A1A1A]">{shipment.incoterms}</strong>
            </span>
            <span className="text-xs text-[#77736D]">
              HS: <strong className="font-mono text-[#1A1A1A]">{shipment.hsCode}</strong>
            </span>
          </div>

          <h1 className="font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            {shipment.name}
          </h1>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-[#57534E]">
            <span className="inline-flex items-center gap-1.5 font-medium text-[#1A1A1A]">
              <span>{shipment.originLocation}</span>
              <ArrowRight className="h-3.5 w-3.5 text-[#D94E28]" />
              <span>{shipment.destinationLocation}</span>
            </span>
            <span className="inline-flex items-center gap-1.5 text-xs text-[#77736D]">
              <Ship className="h-3.5 w-3.5" />
              {shipment.transportMode} · {shipment.originPort} → {shipment.destinationPort}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {onStatusChange && (
            <select
              aria-label="Update shipment status"
              value={shipment.status}
              onChange={(e) => onStatusChange(e.target.value as ShipmentStatus)}
              className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs font-medium text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none cursor-pointer"
            >
              {!statusOptions.includes(shipment.status) && (
                <option value={shipment.status} disabled>
                  Status: {shipment.status}
                </option>
              )}
              {statusOptions.map((st) => (
                <option key={st} value={st}>
                  Status: {st}
                </option>
              ))}
            </select>
          )}
          {canOpenPlanning && (
            <Link
              to={`/planning?shipment=${shipment.id}`}
              className="rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7] transition-colors"
            >
              Open AI Planning
            </Link>
          )}
          {actions}
        </div>
      </div>

      {/* Cargo & Participating Stakeholders Strip */}
      <div className="grid grid-cols-1 divide-y divide-[#DDD8D0] bg-[#FAF8F5] md:grid-cols-12 md:divide-x md:divide-y-0">
        <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4 md:col-span-7">
          <div>
            <p className="flex items-center gap-1 text-[11px] uppercase tracking-wider text-[#77736D]">
              <Package className="h-3 w-3" /> Quantity
            </p>
            <p className="mt-1 text-xs font-medium text-[#1A1A1A]">{shipment.quantity}</p>
          </div>
          <div>
            <p className="flex items-center gap-1 text-[11px] uppercase tracking-wider text-[#77736D]">
              <Scale className="h-3 w-3" /> Gross Weight / Vol
            </p>
            <p className="mt-1 text-xs font-medium text-[#1A1A1A] tabular-nums">
              {formatWeight(shipment.weightKg)} · {formatVolume(shipment.volumeCbm)}
            </p>
          </div>
          <div>
            <p className="flex items-center gap-1 text-[11px] uppercase tracking-wider text-[#77736D]">
              <Calendar className="h-3 w-3" /> ETD → ETA
            </p>
            <p className="mt-1 text-xs font-medium text-[#1A1A1A] tabular-nums">
              {formatShortDate(shipment.expectedDeparture)} → {formatShortDate(shipment.expectedArrival)}
            </p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wider text-[#77736D]">
              Equipment / Vessel
            </p>
            <p className="mt-1 text-xs font-medium text-[#1A1A1A] truncate">
              {shipment.vesselName ?? shipment.packagingType}
            </p>
          </div>
        </div>

        <div className="p-4 md:col-span-5">
          <p className="text-[11px] uppercase tracking-wider text-[#77736D]">
            Participating Stakeholders ({stakeholders.length})
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {stakeholders.length === 0 ? (
              <span className="text-xs text-[#77736D]">No external stakeholders invited yet.</span>
            ) : (
              stakeholders.map((s) => (
                <span
                  key={s.id}
                  className="inline-flex items-center gap-1.5 border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      s.invitationStatus === 'Accepted'
                        ? 'bg-[#1E5631]'
                        : s.invitationStatus === 'Pending'
                          ? 'bg-[#D94E28]'
                          : 'bg-[#B42318]'
                    }`}
                  />
                  <span className="font-medium text-[#1A1A1A]">{ROLE_LABELS[s.role]}:</span>
                  <span className="text-[#57534E] truncate max-w-[130px]">{s.company}</span>
                </span>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
};
