import React from 'react';
import { PartnerOption } from '../../types';
import { ROLE_LABELS } from '../../utils/formatters';

interface PartnerRecommendationProps {
  partners: PartnerOption[];
  onInvitePartner?: (partner: PartnerOption) => void;
}

export const PartnerRecommendation: React.FC<PartnerRecommendationProps> = ({
  partners,
  onInvitePartner,
}) => {
  return (
    <div className="divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white">
      {partners.map((partner) => (
        <div
          key={partner.id}
          className="flex flex-col gap-4 p-5 md:flex-row md:items-center md:justify-between hover:bg-[#FAF8F5] transition-colors"
        >
          <div className="space-y-1 max-w-2xl">
            <div className="flex flex-wrap items-center gap-2">
              <span className="border border-[#DDD8D0] bg-[#F0EDE7] px-2 py-0.5 text-[11px] font-medium text-[#1A1A1A]">
                {ROLE_LABELS[partner.role]}
              </span>
              <h4 className="font-medium text-[#1A1A1A]">{partner.company}</h4>
              {partner.recommended && (
                <span className="text-[11px] font-semibold text-[#D94E28]">
                  • Primary Match
                </span>
              )}
            </div>
            <p className="text-xs text-[#57534E]">{partner.rationale}</p>
            <div className="flex flex-wrap gap-x-5 gap-y-1 pt-1 text-xs text-[#77736D]">
              <span>HQ: {partner.headquarters}</span>
              <span>Track record: {partner.corridorExperience}</span>
              <span>Capacity: {partner.activeCapacity}</span>
            </div>
          </div>

          <div className="flex items-center gap-4 shrink-0">
            <div className="text-right">
              <p className="text-[11px] uppercase tracking-wider text-[#77736D]">
                On-time Rate
              </p>
              <p className="text-base font-semibold tabular-nums text-[#1E5631]">
                {partner.onTimeRate}
              </p>
            </div>
            {onInvitePartner && (
              <button
                type="button"
                onClick={() => onInvitePartner(partner)}
                className="rounded-sm border border-[#1A1A1A] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#1A1A1A] hover:text-white transition-colors"
              >
                Invite to Shipment
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
};
