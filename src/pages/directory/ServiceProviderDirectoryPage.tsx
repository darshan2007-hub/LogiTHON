import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Building2,
  CheckCircle2,
  Filter,
  Mail,
  MapPin,
  Phone,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Star,
  Warehouse,
  X,
} from 'lucide-react';
import { LogiMap } from '../../components/maps/LogiMap';
import { useApp } from '../../context/AppContext';
import { MapMarkerPoint } from '../../data/mapLocations';
import {
  createServiceRequestApi,
  fetchEcosystemProviders,
} from '../../services/ecosystemApi';
import {
  ProviderAccount,
  ProviderCategory,
  ProviderMatchResult,
  ServiceCategory,
} from '../../types';

const CATEGORY_TABS: Array<{ id: 'all' | ProviderCategory; label: string }> = [
  { id: 'all', label: 'All Providers' },
  { id: 'freight_forwarder', label: 'Freight Forwarders' },
  { id: 'customs_broker', label: 'Customs Brokers' },
  { id: 'transporter', label: 'Transporters' },
  { id: 'shipping_line', label: 'Shipping Lines' },
  { id: 'warehouse', label: 'Warehouses' },
];

const CATEGORY_TO_SERVICE: Record<ProviderCategory, ServiceCategory> = {
  freight_forwarder: 'freight_quotation',
  customs_broker: 'customs_clearance',
  transporter: 'cargo_transportation',
  shipping_line: 'shipping_line_booking',
  warehouse: 'warehousing',
};

const CATEGORY_LABEL: Record<ProviderCategory, string> = {
  freight_forwarder: 'Freight Forwarder',
  customs_broker: 'Customs Broker',
  transporter: 'Transporter',
  shipping_line: 'Shipping Line',
  warehouse: 'Warehouse Provider',
};

export const ServiceProviderDirectoryPage: React.FC = () => {
  const { user, addToast, ecosystemOverview, refreshEcosystem } = useApp();
  const [category, setCategory] = useState<'all' | ProviderCategory>('all');
  const [search, setSearch] = useState('');
  const [locationFilter, setLocationFilter] = useState('');
  const [serviceFilter, setServiceFilter] = useState('');
  const [laneFilter, setLaneFilter] = useState('');
  const [cargoFilter, setCargoFilter] = useState('');
  const [selectedShipmentId, setSelectedShipmentId] = useState<string>('');
  const [smartMatchEnabled, setSmartMatchEnabled] = useState(true);

  const [results, setResults] = useState<ProviderMatchResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [profileModal, setProfileModal] = useState<ProviderMatchResult | null>(null);
  const [requestTarget, setRequestTarget] = useState<ProviderAccount | null>(null);
  const [reqShipmentId, setReqShipmentId] = useState<string>('');
  const [reqDate, setReqDate] = useState<string>('2026-07-01');
  const [reqNotes, setReqNotes] = useState<string>('');
  const [submitting, setSubmitting] = useState(false);

  const availableShipments = useMemo(
    () => ecosystemOverview?.shipments ?? [],
    [ecosystemOverview]
  );

  useEffect(() => {
    if (!selectedShipmentId && availableShipments.length > 0) {
      setSelectedShipmentId(availableShipments[0].shipment_id);
      setReqShipmentId(availableShipments[0].shipment_id);
    }
  }, [availableShipments, selectedShipmentId]);

  const activeShipment = useMemo(
    () => availableShipments.find((s) => s.shipment_id === selectedShipmentId) ?? null,
    [availableShipments, selectedShipmentId]
  );

  const loadProviders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchEcosystemProviders({
        category: category === 'all' ? undefined : category,
        search,
        location: locationFilter,
        service_type: serviceFilter,
        trade_lane: laneFilter,
        cargo_type:
          cargoFilter || (smartMatchEnabled && activeShipment ? activeShipment.cargo_type : ''),
        origin: smartMatchEnabled && activeShipment ? activeShipment.origin_port : undefined,
        destination:
          smartMatchEnabled && activeShipment ? activeShipment.destination_port : undefined,
      });
      setResults(data.providers);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load service providers.');
    } finally {
      setLoading(false);
    }
  }, [
    category,
    search,
    locationFilter,
    serviceFilter,
    laneFilter,
    cargoFilter,
    smartMatchEnabled,
    activeShipment,
  ]);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  const mapMarkers: MapMarkerPoint[] = useMemo(
    () =>
      results.map((item) => ({
        id: item.provider.provider_id,
        label: item.provider.company_name,
        code: item.provider.logo_initials,
        lat: item.provider.latitude,
        lng: item.provider.longitude,
        kind:
          item.provider.category === 'warehouse'
            ? 'delivery'
            : item.provider.category === 'shipping_line'
              ? 'vessel'
              : item.provider.category === 'transporter'
                ? 'vehicle'
                : 'origin_port',
        subtitle: `${CATEGORY_LABEL[item.provider.category]} · ${item.provider.location}`,
        details: [
          `Services: ${item.provider.services_offered.slice(0, 2).join(', ')}`,
          `Trade Lanes: ${item.provider.trade_lanes.slice(0, 2).join(', ') || 'Multi-region'}`,
          `Verification: ${item.provider.verification_status.replace('_', ' ')}`,
        ],
      })),
    [results]
  );

  const handleOpenRequestModal = (provider: ProviderAccount) => {
    setRequestTarget(provider);
    setReqShipmentId(selectedShipmentId || availableShipments[0]?.shipment_id || '');
    setReqNotes('');
  };

  const handleSendServiceRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!requestTarget || !reqShipmentId) return;
    setSubmitting(true);
    try {
      await createServiceRequestApi(user.id, user.role, {
        shipment_id: reqShipmentId,
        service_category: CATEGORY_TO_SERVICE[requestTarget.category],
        provider_id: requestTarget.provider_id,
        required_service_date: reqDate,
        additional_instructions: reqNotes.trim(),
      });
      await refreshEcosystem();
      addToast({
        title: `Service request sent to ${requestTarget.company_name}`,
        description: `Dispatched for shipment ${reqShipmentId}.`,
        variant: 'success',
      });
      setRequestTarget(null);
    } catch (err) {
      addToast({
        title: 'Unable to send service request',
        description: err instanceof Error ? err.message : 'Request failed.',
        variant: 'error',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const canDispatchRequest = user.role === 'exporter' || user.role === 'freight_forwarder';

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 border-b border-[#DDD8D0] pb-5 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#77736D]">
            Multi-Provider Ecosystem Directory
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-[#1A1A1A] md:text-3xl">
            Service Provider Directory
          </h1>
          <p className="mt-1 text-sm text-[#77736D]">
            Discover Freight Forwarders, Customs Brokers, Transporters, Shipping Lines, and Warehouses across trade corridors.
          </p>
        </div>

        {/* Smart Partner Matching Selector */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs">
            <Sparkles className="h-4 w-4 text-[#D94E28]" />
            <span className="font-medium text-[#1A1A1A]">Smart Match:</span>
            <select
              value={selectedShipmentId}
              onChange={(e) => setSelectedShipmentId(e.target.value)}
              className="bg-transparent text-xs font-medium text-[#1A1A1A] focus:outline-none"
            >
              {availableShipments.length === 0 ? (
                <option value="">All Corridors</option>
              ) : (
                availableShipments.map((s) => (
                  <option key={s.shipment_id} value={s.shipment_id}>
                    {s.shipment_id} ({s.cargo_type})
                  </option>
                ))
              )}
            </select>
            <button
              type="button"
              onClick={() => setSmartMatchEnabled((prev) => !prev)}
              className={`ml-1 rounded-sm px-2 py-0.5 text-[11px] font-medium transition-colors ${
                smartMatchEnabled
                  ? 'bg-[#D94E28] text-white'
                  : 'bg-[#F0EDE7] text-[#4F4B45]'
              }`}
            >
              {smartMatchEnabled ? 'On' : 'Off'}
            </button>
          </div>
        </div>
      </div>

      {/* Category Tabs */}
      <div className="flex flex-wrap gap-2">
        {CATEGORY_TABS.map((tab) => {
          const active = category === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setCategory(tab.id)}
              className={`rounded-sm border px-3.5 py-2 text-xs font-medium transition-colors ${
                active
                  ? 'border-[#1A1A1A] bg-[#1A1A1A] text-[#FAF8F5]'
                  : 'border-[#DDD8D0] bg-white text-[#4F4B45] hover:border-[#1A1A1A]'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Search & Filter Grid */}
      <div className="grid grid-cols-1 gap-3 rounded-sm border border-[#DDD8D0] bg-white p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#77736D]" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search company name..."
            className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] py-2 pl-9 pr-3 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
        </div>
        <input
          type="text"
          value={locationFilter}
          onChange={(e) => setLocationFilter(e.target.value)}
          placeholder="Filter by location (e.g. Chennai)"
          className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
        />
        <input
          type="text"
          value={serviceFilter}
          onChange={(e) => setServiceFilter(e.target.value)}
          placeholder="Service type (e.g. Reefer)"
          className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
        />
        <input
          type="text"
          value={laneFilter}
          onChange={(e) => setLaneFilter(e.target.value)}
          placeholder="Trade lane (e.g. Rotterdam)"
          className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
        />
        <div className="flex gap-2">
          <input
            type="text"
            value={cargoFilter}
            onChange={(e) => setCargoFilter(e.target.value)}
            placeholder="Cargo type (e.g. Spices)"
            className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
          <button
            type="button"
            onClick={() => {
              setSearch('');
              setLocationFilter('');
              setServiceFilter('');
              setLaneFilter('');
              setCargoFilter('');
            }}
            className="shrink-0 rounded-sm border border-[#DDD8D0] px-2.5 text-xs text-[#77736D] hover:bg-[#F0EDE7]"
            title="Reset filters"
          >
            <Filter className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Map Overview */}
      {results.length > 0 && (
        <LogiMap
          title="Provider Operations Network"
          subtitle="Geographical hub coverage across registered freight, customs, drayage, liner, and CFS warehouse partners."
          badgeText={`${results.length} providers matched`}
          markers={mapMarkers}
          paths={[]}
          heightClass="h-[260px]"
        />
      )}

      {/* Results */}
      {error && (
        <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] p-4 text-xs text-[#B42318]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-64 animate-pulse rounded-sm border border-[#DDD8D0] bg-white p-5" />
          ))}
        </div>
      ) : results.length === 0 ? (
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-10 text-center">
          <Building2 className="mx-auto h-8 w-8 text-[#77736D]" />
          <p className="mt-2 font-serif text-lg font-medium text-[#1A1A1A]">
            No service providers matched your filters
          </p>
          <p className="mt-1 text-xs text-[#77736D]">
            Clear one or more trade lane, cargo, or location filters to inspect all network partners.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {results.map((item) => {
            const p = item.provider;
            const isVerified = p.verification_status === 'verified';
            return (
              <div
                key={p.provider_id}
                className="flex flex-col justify-between rounded-sm border border-[#DDD8D0] bg-white p-5"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center border border-[#1A1A1A] bg-[#FAF8F5] text-xs font-semibold text-[#1A1A1A]">
                        {p.logo_initials}
                      </div>
                      <div>
                        <h3 className="font-serif text-base font-semibold text-[#1A1A1A] leading-snug">
                          {p.company_name}
                        </h3>
                        <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-[#77736D]">
                          {CATEGORY_LABEL[p.category]}
                        </p>
                      </div>
                    </div>

                    {isVerified ? (
                      <span className="inline-flex items-center gap-1 rounded-sm bg-[#EBF5EF] px-2 py-0.5 text-[11px] font-medium text-[#28734D]">
                        <ShieldCheck className="h-3 w-3" /> Verified
                      </span>
                    ) : (
                      <span className="rounded-sm bg-[#F0EDE7] px-2 py-0.5 text-[11px] text-[#77736D]">
                        Pending
                      </span>
                    )}
                  </div>

                  {smartMatchEnabled && item.is_recommended && (
                    <div className="mt-3 rounded-sm border border-[#F2CFC4] bg-[#F9EAE3] px-3 py-2 text-[11px] text-[#9A3316]">
                      <div className="flex items-center justify-between font-semibold">
                        <span className="inline-flex items-center gap-1">
                          <Sparkles className="h-3 w-3" /> Smart Match ({item.match_score}%)
                        </span>
                      </div>
                      {item.match_reasons.length > 0 && (
                        <p className="mt-0.5 text-[11px] text-[#7A2A12]">
                          {item.match_reasons.join(' · ')}
                        </p>
                      )}
                    </div>
                  )}

                  <div className="mt-3 space-y-1.5 text-xs text-[#4F4B45]">
                    <p className="flex items-center gap-1.5">
                      <MapPin className="h-3.5 w-3.5 text-[#77736D]" />
                      {p.location}, {p.country}
                    </p>
                    <p className="flex items-center gap-1.5">
                      <Warehouse className="h-3.5 w-3.5 text-[#77736D]" />
                      Cargo: {p.supported_cargo_types.slice(0, 3).join(', ')}
                    </p>
                    <div className="flex flex-wrap gap-1 pt-1">
                      {p.services_offered.slice(0, 3).map((srv) => (
                        <span
                          key={srv}
                          className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2 py-0.5 text-[11px] text-[#4F4B45]"
                        >
                          {srv}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-[#EEEAE2] pt-3">
                  <div className="text-xs text-[#77736D]">
                    {p.rating !== null ? (
                      <span className="inline-flex items-center gap-1 font-medium text-[#1A1A1A]">
                        <Star className="h-3.5 w-3.5 fill-[#D94E28] text-[#D94E28]" />
                        {p.rating.toFixed(1)} ({p.review_count})
                      </span>
                    ) : (
                      <span>No ratings yet</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setProfileModal(item)}
                      className="rounded-sm border border-[#DDD8D0] px-2.5 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
                    >
                      View Profile
                    </button>
                    {canDispatchRequest && (
                      <button
                        type="button"
                        onClick={() => handleOpenRequestModal(p)}
                        className="inline-flex items-center gap-1 rounded-sm bg-[#D94E28] px-2.5 py-1.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
                      >
                        <Send className="h-3 w-3" /> Request
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Provider Profile Modal */}
      {profileModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
          <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-sm border border-[#DDD8D0] bg-white p-6">
            <div className="flex items-start justify-between border-b border-[#DDD8D0] pb-4">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                  {CATEGORY_LABEL[profileModal.provider.category]}
                </p>
                <h2 className="mt-1 font-serif text-xl font-semibold text-[#1A1A1A]">
                  {profileModal.provider.company_name}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setProfileModal(null)}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-4 text-xs text-[#4F4B45]">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3">
                  <p className="font-semibold text-[#1A1A1A]">Contact Desk</p>
                  <p className="mt-1">{profileModal.provider.contact_name}</p>
                  <p className="mt-0.5 flex items-center gap-1">
                    <Mail className="h-3 w-3" /> {profileModal.provider.contact_email}
                  </p>
                  <p className="mt-0.5 flex items-center gap-1">
                    <Phone className="h-3 w-3" /> {profileModal.provider.contact_phone}
                  </p>
                </div>
                <div className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3">
                  <p className="font-semibold text-[#1A1A1A]">Corridors & Regions</p>
                  <p className="mt-1">
                    Regions: {profileModal.provider.operating_regions.join(', ')}
                  </p>
                  <p className="mt-0.5">
                    Lanes: {profileModal.provider.trade_lanes.join(', ') || 'Custom'}
                  </p>
                </div>
              </div>

              <div>
                <p className="font-semibold text-[#1A1A1A]">Services & Cargo Coverage</p>
                <p className="mt-1">Services: {profileModal.provider.services_offered.join(' · ')}</p>
                <p className="mt-1">
                  Supported Cargo: {profileModal.provider.supported_cargo_types.join(' · ')}
                </p>
              </div>

              <div>
                <p className="font-semibold text-[#1A1A1A]">Verified Partner Feedback</p>
                {profileModal.provider.reviews.length === 0 ? (
                  <p className="mt-1 text-[#77736D]">No customer reviews recorded yet.</p>
                ) : (
                  <div className="mt-2 space-y-2">
                    {profileModal.provider.reviews.map((rev) => (
                      <div key={rev.review_id} className="rounded-sm border border-[#DDD8D0] p-3">
                        <div className="flex items-center justify-between font-medium text-[#1A1A1A]">
                          <span>{rev.author_name}</span>
                          <span>{rev.rating.toFixed(1)} / 5.0</span>
                        </div>
                        <p className="mt-1 text-[#4F4B45]">{rev.comment}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="mt-6 flex justify-end gap-2 border-t border-[#DDD8D0] pt-4">
              <button
                type="button"
                onClick={() => setProfileModal(null)}
                className="rounded-sm border border-[#DDD8D0] px-4 py-2 text-xs font-medium text-[#1A1A1A]"
              >
                Close
              </button>
              {canDispatchRequest && (
                <button
                  type="button"
                  onClick={() => {
                    const target = profileModal.provider;
                    setProfileModal(null);
                    handleOpenRequestModal(target);
                  }}
                  className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BC3E22]"
                >
                  Request Service
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Request Service Modal */}
      {requestTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
          <form
            onSubmit={handleSendServiceRequest}
            className="w-full max-w-md rounded-sm border border-[#DDD8D0] bg-white p-6 space-y-4"
          >
            <div className="flex items-start justify-between border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                  Digital Service Request
                </p>
                <h2 className="mt-1 font-serif text-lg font-semibold text-[#1A1A1A]">
                  Request {requestTarget.company_name}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setRequestTarget(null)}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Target Shipment *
              </label>
              <select
                value={reqShipmentId}
                onChange={(e) => setReqShipmentId(e.target.value)}
                required
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              >
                {availableShipments.map((s) => (
                  <option key={s.shipment_id} value={s.shipment_id}>
                    {s.shipment_id} — {s.shipment_name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Required Service Date *
              </label>
              <input
                type="date"
                required
                value={reqDate}
                onChange={(e) => setReqDate(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Additional Instructions
              </label>
              <textarea
                rows={3}
                value={reqNotes}
                onChange={(e) => setReqNotes(e.target.value)}
                placeholder="Include container, cut-off, or cargo handling notes..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>

            <div className="flex justify-end gap-2 border-t border-[#DDD8D0] pt-3">
              <button
                type="button"
                onClick={() => setRequestTarget(null)}
                className="rounded-sm border border-[#DDD8D0] px-4 py-2 text-xs font-medium text-[#1A1A1A]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting || !reqShipmentId}
                className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {submitting ? 'Sending...' : 'Send Service Request'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
