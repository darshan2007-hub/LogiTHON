import React from 'react';
import {
  Anchor,
  CheckSquare,
  Compass,
  Container,
  FileCheck,
  FilePlus,
  PackagePlus,
  ShieldCheck,
  Ship,
  Truck,
  UserCheck,
  UserPlus,
} from 'lucide-react';
import { ActivityEvent, ActivityType } from '../../types';
import { ROLE_LABELS } from '../../utils/formatters';

interface ActivityTimelineProps {
  events: ActivityEvent[];
  showShipmentRef?: boolean;
}

const EVENT_TYPE_META: Record<
  ActivityType,
  { label: string; icon: React.ComponentType<{ className?: string }> }
> = {
  shipment_created: { label: 'Shipment Created', icon: PackagePlus },
  planning_generated: { label: 'Planning Generated', icon: Compass },
  document_uploaded: { label: 'Document Uploaded', icon: FilePlus },
  document_processed: { label: 'Document Processed', icon: FileCheck },
  task_created: { label: 'Task Created', icon: CheckSquare },
  task_updated: { label: 'Task Updated', icon: CheckSquare },
  stakeholder_invited: { label: 'Stakeholder Invited', icon: UserPlus },
  collaboration_response: { label: 'Collaboration Response', icon: UserCheck },
  transport_updated: { label: 'Transport Update', icon: Truck },
  clearance_updated: { label: 'Customs Clearance', icon: ShieldCheck },
  booking_updated: { label: 'Vessel Booking', icon: Ship },
  container_allocated: { label: 'Container Allocated', icon: Container },
  bl_updated: { label: 'Bill of Lading', icon: Anchor },
};

export const ActivityTimeline: React.FC<ActivityTimelineProps> = ({
  events,
  showShipmentRef = true,
}) => {
  return (
    <div className="border border-[#DDD8D0] bg-white p-5">
      <ol className="relative border-l border-[#DDD8D0] ml-3 space-y-6">
        {events.map((evt, idx) => {
          const meta = EVENT_TYPE_META[evt.type];
          const Icon = meta.icon;
          const actorRoleLabel =
            evt.actorRole === 'ai_planner'
              ? 'System Engine'
              : ROLE_LABELS[evt.actorRole];

          return (
            <li key={evt.id} className="ml-6 relative">
              <span
                className={`absolute -left-[35px] top-0.5 flex h-5 w-5 items-center justify-center border ${
                  idx === 0
                    ? 'border-[#D94E28] bg-[#D94E28] text-white'
                    : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#57534E]'
                }`}
              >
                <Icon className="h-3 w-3" />
              </span>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="border border-[#DDD8D0] bg-[#F0EDE7] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#1A1A1A]">
                    {meta.label}
                  </span>
                  {showShipmentRef && (
                    <span className="font-mono text-xs font-semibold text-[#D94E28]">
                      {evt.shipmentRef}
                    </span>
                  )}
                </div>
                <span className="text-xs tabular-nums text-[#77736D]">
                  {evt.date} · {evt.time}
                </span>
              </div>

              <h4 className="mt-1.5 text-sm font-medium text-[#1A1A1A]">
                {evt.title}
              </h4>
              <p className="mt-0.5 text-xs leading-relaxed text-[#57534E]">
                {evt.description}
              </p>
              <p className="mt-1.5 text-[11px] text-[#77736D]">
                <strong className="font-medium text-[#1A1A1A]">{evt.actorName}</strong>{' '}
                · {actorRoleLabel} · {evt.actorCompany}
              </p>
            </li>
          );
        })}
      </ol>
    </div>
  );
};
