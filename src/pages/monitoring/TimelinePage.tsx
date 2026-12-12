import React, { useMemo, useState } from 'react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/common/SearchInput';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { ActivityTimeline } from '../../components/timeline/ActivityTimeline';
import { EmptyState } from '../../components/common/EmptyState';

export const TimelinePage: React.FC = () => {
  const { activities, shipments } = useApp();

  const [search, setSearch] = useState('');
  const [shipmentFilter, setShipmentFilter] = useState('all');
  const [typeFilter, setTypeFilter] = useState('all');

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return activities.filter((a) => {
      if (shipmentFilter !== 'all' && a.shipmentId !== shipmentFilter) return false;
      if (typeFilter !== 'all' && a.type !== typeFilter) return false;
      if (!q) return true;
      return (
        a.title.toLowerCase().includes(q) ||
        a.description.toLowerCase().includes(q) ||
        a.actorName.toLowerCase().includes(q) ||
        a.shipmentRef.toLowerCase().includes(q)
      );
    });
  }, [activities, search, shipmentFilter, typeFilter]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Audit & Event Ledger"
        title="Shipment Activity Timeline"
        description="Chronological record of shipment creation, AI planning runs, document processing, task updates, and stakeholder invitations."
      />

      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 lg:flex-row lg:items-center lg:justify-between">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search event, actor, or shipment reference..."
          className="w-full lg:max-w-sm"
        />
        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown
            label="Shipment"
            value={shipmentFilter}
            onChange={setShipmentFilter}
            options={[
              { label: 'All Shipments', value: 'all' },
              ...shipments.map((s) => ({ label: s.reference, value: s.id })),
            ]}
          />
          <FilterDropdown
            label="Event"
            value={typeFilter}
            onChange={setTypeFilter}
            options={[
              { label: 'All Types', value: 'all' },
              { label: 'Shipment Created', value: 'shipment_created' },
              { label: 'Planning Generated', value: 'planning_generated' },
              { label: 'Document Uploaded', value: 'document_uploaded' },
              { label: 'Document Processed', value: 'document_processed' },
              { label: 'Task Created', value: 'task_created' },
              { label: 'Task Updated', value: 'task_updated' },
              { label: 'Stakeholder Invited', value: 'stakeholder_invited' },
              { label: 'Collaboration Response', value: 'collaboration_response' },
            ]}
          />
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No matching activity events"
          description="Adjust your filters to inspect historical events across shipments."
        />
      ) : (
        <ActivityTimeline events={filtered} />
      )}
    </div>
  );
};
