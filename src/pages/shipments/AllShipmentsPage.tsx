import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/common/SearchInput';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { ShipmentTable } from '../../components/shipments/ShipmentTable';
import { EmptyState } from '../../components/common/EmptyState';
import { canCreateShipment } from '../../utils/permissions';

type SortKey = 'reference' | 'name' | 'status' | 'lastUpdated';

const PAGE_SIZE = 5;

export const AllShipmentsPage: React.FC = () => {
  const { user, shipments, stakeholders } = useApp();

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [modeFilter, setModeFilter] = useState('all');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [sortKey, setSortKey] = useState<SortKey>('lastUpdated');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);

  const categories = useMemo(
    () => Array.from(new Set(shipments.map((s) => s.cargoCategory))),
    [shipments]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return shipments
      .filter((s) => {
        if (statusFilter !== 'all' && s.status !== statusFilter) return false;
        if (modeFilter !== 'all' && s.transportMode !== modeFilter) return false;
        if (categoryFilter !== 'all' && s.cargoCategory !== categoryFilter) return false;
        if (!q) return true;
        return (
          s.reference.toLowerCase().includes(q) ||
          s.name.toLowerCase().includes(q) ||
          s.originLocation.toLowerCase().includes(q) ||
          s.destinationLocation.toLowerCase().includes(q) ||
          s.originCountry.toLowerCase().includes(q) ||
          s.destinationCountry.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        const valA = a[sortKey];
        const valB = b[sortKey];
        const cmp = String(valA).localeCompare(String(valB));
        return sortDir === 'asc' ? cmp : -cmp;
      });
  }, [shipments, search, statusFilter, modeFilter, categoryFilter, sortKey, sortDir]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages);
  const paginated = filtered.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE
  );

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Shipment Register"
        title="All Shipments"
        description="Search, filter, and open any international export consignment workspace."
        actions={
          canCreateShipment(user.role) ? (
            <Link
              to="/shipments/new"
              className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F] transition-colors"
            >
              <Plus className="h-3.5 w-3.5" />
              Create New Shipment
            </Link>
          ) : undefined
        }
      />

      {/* Filter & Search Toolbar */}
      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 lg:flex-row lg:items-center lg:justify-between">
        <SearchInput
          value={search}
          onChange={(val) => {
            setSearch(val);
            setPage(1);
          }}
          placeholder="Search reference, shipment name, origin, or destination..."
          className="w-full lg:max-w-sm"
        />

        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown
            label="Status"
            value={statusFilter}
            onChange={(val) => {
              setStatusFilter(val);
              setPage(1);
            }}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Planning', value: 'Planning' },
              { label: 'Documentation', value: 'Documentation' },
              { label: 'Customs Review', value: 'Customs Review' },
              { label: 'Booking Confirmed', value: 'Booking Confirmed' },
              { label: 'In Transit', value: 'In Transit' },
              { label: 'Action Required', value: 'Action Required' },
            ]}
          />

          <FilterDropdown
            label="Mode"
            value={modeFilter}
            onChange={(val) => {
              setModeFilter(val);
              setPage(1);
            }}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Sea Freight', value: 'Sea Freight' },
              { label: 'Air Freight', value: 'Air Freight' },
              { label: 'Multimodal', value: 'Multimodal' },
            ]}
          />

          <FilterDropdown
            label="Cargo"
            value={categoryFilter}
            onChange={(val) => {
              setCategoryFilter(val);
              setPage(1);
            }}
            options={[
              { label: 'All Categories', value: 'all' },
              ...categories.map((c) => ({ label: c, value: c })),
            ]}
          />
        </div>
      </div>

      {/* Table or Empty State */}
      {paginated.length === 0 ? (
        <EmptyState
          title="No matching shipments"
          description="No export consignments match your current search or filter criteria."
          action={
            <button
              type="button"
              onClick={() => {
                setSearch('');
                setStatusFilter('all');
                setModeFilter('all');
                setCategoryFilter('all');
              }}
              className="rounded-sm border border-[#1A1A1A] bg-white px-4 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#1A1A1A] hover:text-white transition-colors"
            >
              Reset Filters
            </button>
          }
        />
      ) : (
        <>
          <ShipmentTable
            shipments={paginated}
            stakeholders={stakeholders}
            sortKey={sortKey}
            sortDirection={sortDir}
            onSort={handleSort}
          />

          {/* Pagination */}
          <div className="flex flex-wrap items-center justify-between gap-3 border border-[#DDD8D0] bg-white px-4 py-3 text-xs text-[#77736D]">
            <span>
              Showing <strong className="text-[#1A1A1A]">{(currentPage - 1) * PAGE_SIZE + 1}</strong>–
              <strong className="text-[#1A1A1A]">
                {Math.min(currentPage * PAGE_SIZE, filtered.length)}
              </strong>{' '}
              of <strong className="text-[#1A1A1A]">{filtered.length}</strong> shipments
            </span>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={currentPage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-1 text-[#1A1A1A] disabled:opacity-40 hover:bg-[#F0EDE7]"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <span className="px-2 tabular-nums text-[#1A1A1A]">
                Page {currentPage} of {totalPages}
              </span>
              <button
                type="button"
                disabled={currentPage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center gap-1 border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-1 text-[#1A1A1A] disabled:opacity-40 hover:bg-[#F0EDE7]"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
