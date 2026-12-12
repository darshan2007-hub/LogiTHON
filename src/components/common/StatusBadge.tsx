import React from 'react';

interface StatusBadgeProps {
  status: string;
  size?: 'sm' | 'md';
}

const STATUS_MAP: Record<string, string> = {
  // Shipment statuses
  Draft: 'bg-[#F0EDE7] text-[#57534E] border-[#DDD8D0]',
  Planning: 'bg-[#F0EDE7] text-[#1A1A1A] border-[#C8C2B8]',
  Documentation: 'bg-[#FDF4ED] text-[#9A3412] border-[#F3C8B2]',
  'Customs Review': 'bg-[#FEF9EC] text-[#854D0E] border-[#E7D39F]',
  'Booking Confirmed': 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'In Transit': 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  Cleared: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'Action Required': 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',

  // Document statuses
  Uploaded: 'bg-[#F0EDE7] text-[#44403C] border-[#DDD8D0]',
  Processing: 'bg-[#EDF3F8] text-[#1D4ED8] border-[#BFD3E6]',
  Extracted: 'bg-[#F0EDE7] text-[#1A1A1A] border-[#C8C2B8]',
  Validated: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'Needs Review': 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  Approved: 'bg-[#EEF5F0] text-[#14532D] border-[#A7D3B5]',
  Rejected: 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',
  Verified: 'bg-[#EEF5F0] text-[#14532D] border-[#A7D3B5]',
  Missing: 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',
  Completed: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  Queued: 'bg-[#F0EDE7] text-[#57534E] border-[#DDD8D0]',
  Flagged: 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  Passed: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'Issues Found': 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',

  // Task & Priority & Alert statuses
  Pending: 'bg-[#F0EDE7] text-[#57534E] border-[#DDD8D0]',
  'In Progress': 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  'Under Review': 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  Blocked: 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',
  Urgent: 'bg-[#D94E28]/10 text-[#B43817] border-[#D94E28]/35',
  Critical: 'bg-[#FDF0ED] text-[#991B1B] border-[#E5A99E]',
  High: 'bg-[#FDF4ED] text-[#9A3412] border-[#F3C8B2]',
  Medium: 'bg-[#FEF9EC] text-[#854D0E] border-[#E7D39F]',
  Low: 'bg-[#F0EDE7] text-[#57534E] border-[#DDD8D0]',

  // Invitation statuses
  Accepted: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  Declined: 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',

  // Source modes
  'Live Workspace': 'bg-[#1A1A1A] text-[#FAF8F5] border-[#1A1A1A]',
  'Simulated Scenario': 'bg-[#F0EDE7] text-[#57534E] border-[#C8C2B8]',

  // Five-role operational statuses
  Confirmed: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  Allocated: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'Gate-In Confirmed': 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'Gate-In Scheduled': 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  'Not Arrived': 'bg-[#F0EDE7] text-[#57534E] border-[#DDD8D0]',
  'Clearance Approved': 'bg-[#EEF5F0] text-[#14532D] border-[#A7D3B5]',
  'Clearance Rejected': 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',
  'Examination Required': 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  'Declaration Prepared': 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  Submitted: 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  'Under Verification': 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  'Documents Pending': 'bg-[#FDF4ED] text-[#9A3412] border-[#F3C8B2]',
  'Final B/L Issued': 'bg-[#EEF5F0] text-[#14532D] border-[#A7D3B5]',
  'B/L Under Review': 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  'Draft B/L': 'bg-[#F0EDE7] text-[#1A1A1A] border-[#C8C2B8]',
  'Cargo Delivered': 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  'Info Requested': 'bg-[#FEF9EC] text-[#92400E] border-[#E7D39F]',
  Sent: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
  Prepared: 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  Delayed: 'bg-[#FDF0ED] text-[#B42318] border-[#EBBAB0]',
  Departed: 'bg-[#EDF3F8] text-[#1E40AF] border-[#BFD3E6]',
  Arrived: 'bg-[#EEF5F0] text-[#1E5631] border-[#B8D6C1]',
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, size = 'sm' }) => {
  const styles =
    STATUS_MAP[status] ?? 'bg-[#F0EDE7] text-[#1A1A1A] border-[#DDD8D0]';
  const sizing =
    size === 'sm' ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs';

  return (
    <span
      className={`inline-flex items-center gap-1.5 border font-medium tracking-wide rounded-sm whitespace-nowrap ${styles} ${sizing}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-80" />
      {status}
    </span>
  );
};
