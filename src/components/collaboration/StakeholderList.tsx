import React from 'react';
import { Mail, Phone, Check, X } from 'lucide-react';
import { InvitationStatus, Shipment, ShipmentStakeholder } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { ROLE_LABELS } from '../../utils/formatters';

interface StakeholderListProps {
  stakeholders: ShipmentStakeholder[];
  shipments?: Shipment[];
  onRespondInvitation?: (stakeholderId: string, decision: InvitationStatus) => void;
}

export const StakeholderList: React.FC<StakeholderListProps> = ({
  stakeholders,
  shipments = [],
  onRespondInvitation,
}) => {
  return (
    <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
      <table className="w-full min-w-[760px] border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
            <th className="px-4 py-3">Stakeholder & Company</th>
            <th className="px-4 py-3">Role</th>
            {shipments.length > 0 && <th className="px-4 py-3">Shipment</th>}
            <th className="px-4 py-3">Contact</th>
            <th className="px-4 py-3">Scope</th>
            <th className="px-4 py-3">Invitation</th>
            {onRespondInvitation && <th className="px-4 py-3 text-right">Response</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-[#DDD8D0]">
          {stakeholders.map((stk) => {
            const shp = shipments.find((s) => s.id === stk.shipmentId);
            return (
              <tr key={stk.id} className="hover:bg-[#FAF8F5] transition-colors">
                <td className="px-4 py-3.5">
                  <p className="font-medium text-[#1A1A1A]">{stk.name}</p>
                  <p className="text-xs text-[#77736D]">{stk.company}</p>
                </td>
                <td className="px-4 py-3.5 whitespace-nowrap">
                  <span className="border border-[#DDD8D0] bg-[#F0EDE7] px-2 py-0.5 text-xs font-medium text-[#1A1A1A]">
                    {ROLE_LABELS[stk.role]}
                  </span>
                </td>
                {shipments.length > 0 && (
                  <td className="px-4 py-3.5 font-mono text-xs text-[#1A1A1A] whitespace-nowrap">
                    {shp?.reference ?? stk.shipmentId}
                  </td>
                )}
                <td className="px-4 py-3.5 text-xs text-[#57534E]">
                  <div className="flex items-center gap-1.5">
                    <Mail className="h-3 w-3 text-[#77736D]" />
                    <span>{stk.email}</span>
                  </div>
                  <div className="mt-0.5 flex items-center gap-1.5 text-[#77736D]">
                    <Phone className="h-3 w-3" />
                    <span>{stk.phone}</span>
                  </div>
                </td>
                <td className="px-4 py-3.5 text-xs text-[#57534E] max-w-[230px]">
                  {stk.responsibilities}
                </td>
                <td className="px-4 py-3.5 whitespace-nowrap">
                  <StatusBadge status={stk.invitationStatus} />
                </td>
                {onRespondInvitation && (
                  <td className="px-4 py-3.5 text-right whitespace-nowrap">
                    {stk.invitationStatus === 'Pending' ? (
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onRespondInvitation(stk.id, 'Accepted')}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#B8D6C1] bg-[#EEF5F0] px-2.5 py-1 text-xs font-medium text-[#1E5631] hover:bg-[#dcecdf]"
                        >
                          <Check className="h-3 w-3" />
                          Accept
                        </button>
                        <button
                          type="button"
                          onClick={() => onRespondInvitation(stk.id, 'Declined')}
                          className="inline-flex items-center gap-1 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-2.5 py-1 text-xs font-medium text-[#B42318] hover:bg-[#f9e1dc]"
                        >
                          <X className="h-3 w-3" />
                          Decline
                        </button>
                      </div>
                    ) : (
                      <span className="text-xs text-[#77736D]">
                        {stk.respondedAt ? `Updated ${stk.respondedAt}` : 'Recorded'}
                      </span>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
