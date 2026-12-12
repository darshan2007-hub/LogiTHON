import React, { useMemo, useState } from 'react';
import { UserPlus } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/common/SearchInput';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { StakeholderList } from '../../components/collaboration/StakeholderList';
import { InvitationDialog } from '../../components/collaboration/InvitationDialog';
import { EmptyState } from '../../components/common/EmptyState';
import { canInviteStakeholders } from '../../utils/permissions';

export const CollaborationPage: React.FC = () => {
  const { user, shipments, stakeholders, inviteStakeholder, respondToInvitation } = useApp();
  const canInvite = canInviteStakeholders(user.role);

  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [inviteOpen, setInviteOpen] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return stakeholders.filter((s) => {
      if (roleFilter !== 'all' && s.role !== roleFilter) return false;
      if (statusFilter !== 'all' && s.invitationStatus !== statusFilter) return false;
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        s.company.toLowerCase().includes(q) ||
        s.email.toLowerCase().includes(q)
      );
    });
  }, [stakeholders, search, roleFilter, statusFilter]);

  const acceptedCount = stakeholders.filter((s) => s.invitationStatus === 'Accepted').length;
  const pendingCount = stakeholders.filter((s) => s.invitationStatus === 'Pending').length;

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Multi-Organization Workspace Access"
        title="Stakeholder Collaboration"
        description={
          canInvite
            ? 'Invite freight forwarders, customs brokers, and shipping lines into shipment workspaces and track invitation confirmations.'
            : 'View confirmed partner organizations participating across assigned shipment workspaces.'
        }
        actions={
          canInvite ? (
            <button
              type="button"
              onClick={() => setInviteOpen(true)}
              className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
            >
              <UserPlus className="h-3.5 w-3.5" />
              Invite Stakeholder
            </button>
          ) : undefined
        }
      />

      {/* Collaboration Summary Strip */}
      <div className="grid grid-cols-1 divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white md:grid-cols-3 md:divide-x md:divide-y-0">
        <div className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            Participating Organizations
          </p>
          <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-[#1A1A1A]">
            {acceptedCount}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">Confirmed workspace access</p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            Pending Invitations
          </p>
          <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-[#D94E28]">
            {pendingCount}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">Awaiting stakeholder acceptance</p>
        </div>
        <div className="p-5 flex flex-col justify-between bg-[#FAF8F5]">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
              {canInvite ? 'Direct Invitation Panel' : 'Workspace Role Scope'}
            </p>
            <p className="mt-1 text-xs text-[#57534E]">
              {canInvite
                ? 'Assign scoped read/write permissions per shipment reference and role.'
                : 'Invitation management is restricted to Exporters and Freight Forwarders.'}
            </p>
          </div>
          {canInvite && (
            <button
              type="button"
              onClick={() => setInviteOpen(true)}
              className="mt-3 self-start rounded-sm border border-[#1A1A1A] bg-white px-3.5 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#1A1A1A] hover:text-white transition-colors"
            >
              Open Invitation Form
            </button>
          )}
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search contact name, company, or email..."
          className="w-full sm:max-w-sm"
        />
        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown
            label="Role"
            value={roleFilter}
            onChange={setRoleFilter}
            options={[
              { label: 'All Roles', value: 'all' },
              { label: 'Exporter', value: 'exporter' },
              { label: 'Freight Forwarder', value: 'freight_forwarder' },
              { label: 'Customs', value: 'customs' },
              { label: 'Shipping Liner', value: 'shipping_liner' },
            ]}
          />
          <FilterDropdown
            label="Invitation"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Accepted', value: 'Accepted' },
              { label: 'Pending', value: 'Pending' },
              { label: 'Declined', value: 'Declined' },
            ]}
          />
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No stakeholders match"
          description="Try clearing your search or invite a new stakeholder to a shipment."
        />
      ) : (
        <StakeholderList
          stakeholders={filtered}
          shipments={shipments}
          onRespondInvitation={respondToInvitation}
        />
      )}

      <InvitationDialog
        open={inviteOpen}
        shipments={shipments}
        onClose={() => setInviteOpen(false)}
        onInvite={inviteStakeholder}
      />
    </div>
  );
};
