import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpDown, ArrowRight, Truck } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { Shipment, ShipmentStakeholder } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { EmptyState } from '../common/EmptyState';
import { ROLE_LABELS } from '../../utils/formatters';

interface ShipmentTableProps {
  shipments: Shipment[];
  stakeholders: ShipmentStakeholder[];
  sortKey?: 'reference' | 'name' | 'status' | 'lastUpdated';
  sortDirection?: 'asc' | 'desc';
  onSort?: (key: 'reference' | 'name' | 'status' | 'lastUpdated') => void;
  compact?: boolean;
}

export const ShipmentTable: React.FC<ShipmentTableProps> = ({
  shipments,
  stakeholders,
  sortKey,
  onSort,
  compact = false,
}) => {
  const { ecosystemOverview } = useApp();
  const renderSortButton = (
    label: string,
    key: 'reference' | 'name' | 'status' | 'lastUpdated'
  ) => {
    if (!onSort) return <span>{label}</span>;
    return (
      <button
        type="button"
        onClick={() => onSort(key)}
        className={`inline-flex items-center gap-1 text-left font-semibold uppercase tracking-wider hover:text-[#1A1A1A] ${
          sortKey === key ? 'text-[#D94E28]' : 'text-[#77736D]'
        }`}
      >
        {label}
        <ArrowUpDown className="h-3 w-3" />
      </button>
    );
  };

  if (shipments.length === 0) {
    return (
      <EmptyState
        title="No shipments yet"
        description="Create or receive your first shipment assignment to start managing export logistics."
      />
    );
  }

  return (
    <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
      <table className="w-full min-w-[780px] border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
            <th className="px-4 py-3">{renderSortButton('Reference', 'reference')}</th>
            <th className="px-4 py-3">{renderSortButton('Shipment', 'name')}</th>
            <th className="px-4 py-3">Origin → Destination</th>
            {!compact && <th className="px-4 py-3">Cargo / Mode</th>}
            {!compact && <th className="px-4 py-3">Stakeholders</th>}
            <th className="px-4 py-3">{renderSortButton('Status', 'status')}</th>
            <th className="px-4 py-3">{renderSortButton('Last Updated', 'lastUpdated')}</th>
            <th className="px-4 py-3 text-right">Workspace</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#DDD8D0]">
          {shipments.map((shp) => {
            const members = stakeholders.filter((s) => s.shipmentId === shp.id);
            const ecoShip = (ecosystemOverview?.shipments ?? []).find(
              (es) => es.shipment_id === shp.reference || es.shipment_id === shp.id
            );
            const visibleVehicle = (ecosystemOverview?.vehicles ?? []).find(
              (v) => v.shipment_id === (ecoShip?.shipment_id ?? shp.reference)
            );
            return (
              <tr
                key={shp.id}
                className="group hover:bg-[#FAF8F5] transition-colors"
              >
                <td className="px-4 py-3.5 font-mono text-xs font-semibold text-[#1A1A1A] whitespace-nowrap">
                  <Link
                    to={`/shipments/${shp.id}`}
                    className="hover:text-[#D94E28] transition-colors"
                  >
                    {shp.reference}
                  </Link>
                </td>
                <td className="px-4 py-3.5 max-w-[260px]">
                  <Link
                    to={`/shipments/${shp.id}`}
                    className="block font-medium text-[#1A1A1A] group-hover:text-[#D94E28] transition-colors truncate"
                  >
                    {shp.name}
                  </Link>
                  <span className="text-xs text-[#77736D]">{shp.cargoCategory}</span>
                </td>
                <td className="px-4 py-3.5 text-xs text-[#1A1A1A] whitespace-nowrap">
                  <div className="flex items-center gap-1.5 font-medium">
                    <span>{shp.originCountry}</span>
                    <ArrowRight className="h-3 w-3 text-[#77736D]" />
                    <span>{shp.destinationCountry}</span>
                  </div>
                  <div className="text-[11px] text-[#77736D]">
                    {shp.originPort} → {shp.destinationPort}
                  </div>
                </td>
                {!compact && (
                  <td className="px-4 py-3.5 text-xs">
                    <div className="font-medium text-[#1A1A1A]">{shp.transportMode}</div>
                    <div className="text-[11px] text-[#77736D] tabular-nums">
                      {shp.weightKg.toLocaleString()} kg · {shp.volumeCbm} m³
                    </div>
                  </td>
                )}
                {!compact && (
                  <td className="px-4 py-3.5">
                    {members.length === 0 ? (
                      <span className="text-xs text-[#77736D]">Exporter only</span>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        {members.slice(0, 3).map((m) => (
                          <span
                            key={m.id}
                            title={`${ROLE_LABELS[m.role]}: ${m.company}`}
                            className="border border-[#DDD8D0] bg-[#FAF8F5] px-1.5 py-0.5 text-[10px] font-medium text-[#57534E]"
                          >
                            {ROLE_LABELS[m.role].split(' ')[0]}
                          </span>
                        ))}
                        {members.length > 3 && (
                          <span className="px-1 text-[10px] text-[#77736D]">
                            +{members.length - 3}
                          </span>
                        )}
                      </div>
                    )}
                  </td>
                )}
                <td className="px-4 py-3.5 whitespace-nowrap">
                  <div className="space-y-1">
                    <StatusBadge status={shp.status} />
                    {visibleVehicle && (
                      <div>
                        <Link
                          to={`/tracking/vehicle/${encodeURIComponent(visibleVehicle.vehicle_number)}`}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#F2CFC4] bg-[#F9EAE3] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#9A3316] hover:bg-[#D94E28] hover:text-white transition-colors"
                          title="Open vehicle tracking details"
                        >
                          <Truck className="h-2.5 w-2.5" />
                          {visibleVehicle.vehicle_number}
                        </Link>
                      </div>
                    )}
                  </div>
                </td>
                <td className="px-4 py-3.5 text-xs text-[#77736D] tabular-nums whitespace-nowrap">
                  {shp.lastUpdated}
                </td>
                <td className="px-4 py-3.5 text-right whitespace-nowrap">
                  <Link
                    to={`/shipments/${shp.id}`}
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#1A1A1A] hover:text-[#D94E28] transition-colors"
                  >
                    Open
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
