import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Bookmark,
  Building2,
  CheckCircle2,
  Filter,
  Mail,
  MapPin,
  Phone,
  Scale,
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
  fetchMyProviderProfileApi,
  seedDemoProvidersApi,
  submitProviderReviewApi,
  submitProviderVerificationApi,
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
  { id: 'airline', label: 'Airlines' },
  { id: 'ground_handler', label: 'Air Cargo Terminals / GHA' },
  { id: 'customs_broker', label: 'Customs Brokers' },
  { id: 'transporter', label: 'Transporters' },
  { id: 'shipping_line', label: 'Shipping Lines' },
  { id: 'warehouse', label: 'Warehouses' },
  { id: 'destination_agent', label: 'Destination Agents' },
];

const CATEGORY_TO_SERVICE: Record<ProviderCategory, ServiceCategory> = {
  freight_forwarder: 'freight_quotation',
  customs_broker: 'customs_clearance',
  transporter: 'cargo_transportation',
  shipping_line: 'shipping_line_booking',
  warehouse: 'warehousing',
  airline: 'airline_booking',
  ground_handler: 'airport_ground_handling',
  destination_agent: 'destination_handling',
  importer: 'destination_handling',
};

const CATEGORY_LABEL: Record<ProviderCategory, string> = {
  freight_forwarder: 'Freight Forwarder',
  customs_broker: 'Customs Broker',
  transporter: 'Transporter',
  shipping_line: 'Shipping Line',
  warehouse: 'Warehouse Provider',
  airline: 'Airline Carrier',
  ground_handler: 'Air Terminal / GHA',
  destination_agent: 'Destination Agent',
  importer: 'Importer / Consignee',
};

const CARGO_CATEGORIES: string[] = [
  'Agricultural & Food Products',
  'Perishable Cargo',
  'Temperature-Controlled Cargo',
  'Dangerous Goods',
  'Fragile Cargo',
  'General Cargo',
  'Industrial Machinery & Components',
  'Pharmaceuticals & Medical Supplies',
  'Textiles & Apparel',
  'Electronics & Energy Systems',
  'Chemicals & Specialty Materials',
];

const formatModeLabel = (mode: string) => {
  if (mode === 'AIR_FREIGHT') return 'Air Cargo';
  if (mode === 'ROAD_TRANSPORT') return 'Road Transport';
  return 'Sea Freight';
};

export const ServiceProviderDirectoryPage: React.FC = () => {
  const { user, addToast, ecosystemOverview, refreshEcosystem } = useApp();
  const [searchParams] = useSearchParams();
  const initialCategory = searchParams.get('category') as ProviderCategory | null;
  const initialShipmentId = searchParams.get('shipmentId') || '';

  const [category, setCategory] = useState<'all' | ProviderCategory>(initialCategory || 'all');
  const [search, setSearch] = useState('');
  const [locationFilter, setLocationFilter] = useState('');
  const [serviceFilter, setServiceFilter] = useState('');
  const [laneFilter, setLaneFilter] = useState('');
  const [cargoFilter, setCargoFilter] = useState('');
  const [matchOrigin, setMatchOrigin] = useState('');
  const [matchDestination, setMatchDestination] = useState('');
  const [matchMode, setMatchMode] = useState('');
  const [matchHandling, setMatchHandling] = useState('');
  const [selectedShipmentId, setSelectedShipmentId] = useState<string>(initialShipmentId);
  const [smartMatchEnabled, setSmartMatchEnabled] = useState(true);
  const [shortlistIds, setShortlistIds] = useState<string[]>([]);
  const [showShortlistOnly, setShowShortlistOnly] = useState(false);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [seedingDemo, setSeedingDemo] = useState(false);

  const [results, setResults] = useState<ProviderMatchResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [profileModal, setProfileModal] = useState<ProviderMatchResult | null>(null);
  const [requestTarget, setRequestTarget] = useState<ProviderAccount | null>(null);
  const [reqShipmentId, setReqShipmentId] = useState<string>('');
  const [reqDate, setReqDate] = useState<string>('2026-07-01');
  const [reqNotes, setReqNotes] = useState<string>('');
  const [submitting, setSubmitting] = useState(false);

  // Provider self-verification state (Phase 5)
  const [myProvider, setMyProvider] = useState<ProviderAccount | null>(null);
  const [verifRegNo, setVerifRegNo] = useState('');
  const [verifTaxId, setVerifTaxId] = useState('');
  const [verifNotes, setVerifNotes] = useState('');
  const [verifDocRef, setVerifDocRef] = useState('');
  const [verifBusy, setVerifBusy] = useState(false);

  // Review submission state (Phase 6)
  const [reviewRating, setReviewRating] = useState<number>(5);
  const [reviewComment, setReviewComment] = useState('');
  const [reviewShipmentId, setReviewShipmentId] = useState('');
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const isServiceProviderRole = user.role !== 'exporter' && user.role !== 'admin';

  useEffect(() => {
    if (!isServiceProviderRole) return;
    fetchMyProviderProfileApi(user.id, user.role)
      .then((prov) => {
        setMyProvider(prov);
        setVerifRegNo(prov.registration_number || '');
        setVerifTaxId(prov.tax_id || '');
        setVerifNotes(prov.verification_notes || '');
      })
      .catch(() => setMyProvider(null));
  }, [isServiceProviderRole, user.id, user.role]);

  const handleVerificationSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!verifRegNo.trim()) return;
    setVerifBusy(true);
    try {
      const updated = await submitProviderVerificationApi(user.id, user.role, {
        registration_number: verifRegNo.trim(),
        tax_id: verifTaxId.trim(),
        verification_notes: verifNotes.trim(),
        document_references: verifDocRef
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setMyProvider(updated);
      addToast({
        title: 'Verification credentials submitted',
        description: 'Status set to Pending Review for Administrator inspection.',
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Verification submission failed',
        description: err instanceof Error ? err.message : 'Unable to save verification.',
        variant: 'error',
      });
    } finally {
      setVerifBusy(false);
    }
  };

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profileModal) return;
    setReviewError(null);
    setReviewBusy(true);
    try {
      const updated = await submitProviderReviewApi(
        user.id,
        user.role,
        profileModal.provider.provider_id,
        {
          rating: reviewRating,
          comment: reviewComment.trim(),
          shipment_id: reviewShipmentId || undefined,
          source: 'platform',
        }
      );
      setProfileModal((prev) => (prev ? { ...prev, provider: updated } : null));
      setResults((prev) =>
        prev.map((item) =>
          item.provider.provider_id === updated.provider_id
            ? { ...item, provider: updated }
            : item
        )
      );
      setReviewComment('');
      addToast({
        title: 'Review submitted',
        description: `Feedback saved for ${updated.company_name}.`,
        variant: 'success',
      });
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : 'Unable to submit review.');
    } finally {
      setReviewBusy(false);
    }
  };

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

  useEffect(() => {
    if (activeShipment) {
      setMatchOrigin(activeShipment.origin_port || '');
      setMatchDestination(activeShipment.destination_port || '');
      setCargoFilter(activeShipment.cargo_type || '');
      setMatchMode(activeShipment.transport_mode || '');
      setMatchHandling(activeShipment.special_handling || '');
    }
  }, [activeShipment]);

  const toggleShortlist = (providerId: string) => {
    setShortlistIds((prev) =>
      prev.includes(providerId) ? prev.filter((id) => id !== providerId) : [...prev, providerId]
    );
  };

  const toggleCompare = (providerId: string) => {
    setCompareIds((prev) => {
      if (prev.includes(providerId)) return prev.filter((id) => id !== providerId);
      if (prev.length >= 3) {
        addToast({
          title: 'Compare limit reached',
          description: 'You can compare up to 3 providers at once.',
          variant: 'info',
        });
        return prev;
      }
      return [...prev, providerId];
    });
  };

  const handleSeedDemoProviders = async () => {
    setSeedingDemo(true);
    try {
      const res = await seedDemoProvidersApi();
      addToast({
        title: 'Demo provider catalog loaded',
        description: `${res.inserted} demo companies added (${res.total_demo_providers} total demo records, clearly marked DEMO DATA).`,
        variant: 'info',
      });
      await loadProviders();
    } catch (err) {
      addToast({
        title: 'Unable to load demo providers',
        description: err instanceof Error ? err.message : 'Request failed.',
        variant: 'error',
      });
    } finally {
      setSeedingDemo(false);
    }
  };

  const loadProviders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const effectiveCargo =
        cargoFilter || (smartMatchEnabled && activeShipment ? activeShipment.cargo_type : '');
      const effectiveOrigin = smartMatchEnabled
        ? matchOrigin || activeShipment?.origin_port || undefined
        : undefined;
      const effectiveDestination = smartMatchEnabled
        ? matchDestination || activeShipment?.destination_port || undefined
        : undefined;
      const effectiveMode = smartMatchEnabled
        ? matchMode ||
          (activeShipment &&
          (category === 'freight_forwarder' ||
            category === 'shipping_line' ||
            category === 'airline' ||
            category === 'ground_handler')
            ? activeShipment.transport_mode
            : undefined)
        : undefined;
      const data = await fetchEcosystemProviders({
        category: category === 'all' ? undefined : category,
        search,
        location: locationFilter,
        service_type: serviceFilter,
        trade_lane: laneFilter,
        cargo_type: effectiveCargo,
        origin: effectiveOrigin,
        destination: effectiveDestination,
        transport_mode: effectiveMode,
        special_handling: smartMatchEnabled ? matchHandling || undefined : undefined,
        weight_kg:
          smartMatchEnabled && activeShipment && category === 'transporter'
            ? activeShipment.gross_weight_kg
            : undefined,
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
    matchOrigin,
    matchDestination,
    matchMode,
    matchHandling,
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
          item.provider.category === 'warehouse' || item.provider.category === 'ground_handler'
            ? 'delivery'
            : item.provider.category === 'shipping_line' || item.provider.category === 'airline'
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
      {isServiceProviderRole && (
        <section className="rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                Provider Verification Status
              </p>
              <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                Organization Verification Filing
              </h2>
            </div>
            <span
              className={`rounded-sm px-2.5 py-1 text-xs font-medium ${
                myProvider?.verification_status === 'verified'
                  ? 'bg-[#EBF5EF] text-[#28734D]'
                  : myProvider?.verification_status === 'rejected'
                    ? 'bg-[#FDF0ED] text-[#B42318]'
                    : 'bg-[#FEF9EC] text-[#92400E]'
              }`}
            >
              {(myProvider?.verification_status || 'pending_verification').replace(/_/g, ' ').toUpperCase()}
            </span>
          </div>
          {myProvider?.verification_status === 'rejected' && myProvider.verification_notes && (
            <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-2 text-xs text-[#B42318]">
              Rejection note: {myProvider.verification_notes}
            </div>
          )}
          <form onSubmit={handleVerificationSubmit} className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <input
              type="text"
              required
              value={verifRegNo}
              onChange={(e) => setVerifRegNo(e.target.value)}
              placeholder="Registration / IEC / MC No.*"
              className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            />
            <input
              type="text"
              value={verifTaxId}
              onChange={(e) => setVerifTaxId(e.target.value)}
              placeholder="Tax / GST ID"
              className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            />
            <input
              type="text"
              value={verifDocRef}
              onChange={(e) => setVerifDocRef(e.target.value)}
              placeholder="Compliance refs (comma-separated)"
              className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={verifBusy}
              className="rounded-sm bg-[#1A1A1A] px-3 py-2 text-xs font-medium text-white hover:bg-[#333] disabled:opacity-50"
            >
              {verifBusy ? 'Submitting...' : 'Submit for Admin Review'}
            </button>
          </form>
        </section>
      )}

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
      <div className="space-y-3 rounded-sm border border-[#DDD8D0] bg-white p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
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
            placeholder="Base/service city (e.g. Chennai)"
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
            placeholder="Trade lane (e.g. Singapore)"
            className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
          <div className="flex gap-2">
            <select
              aria-label="Cargo category filter"
              value={cargoFilter}
              onChange={(e) => setCargoFilter(e.target.value)}
              className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
            >
              <option value="">All Cargo Categories</option>
              {CARGO_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => {
                setSearch('');
                setLocationFilter('');
                setServiceFilter('');
                setLaneFilter('');
                setCargoFilter('');
                setMatchOrigin('');
                setMatchDestination('');
                setMatchMode('');
                setMatchHandling('');
                setShowShortlistOnly(false);
              }}
              className="shrink-0 rounded-sm border border-[#DDD8D0] px-2.5 text-xs text-[#77736D] hover:bg-[#F0EDE7]"
              title="Reset all filters & match criteria"
            >
              <Filter className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Smart Recommendation Criteria Row */}
        <div className="grid grid-cols-1 gap-3 border-t border-[#EEEAE2] pt-3 sm:grid-cols-2 lg:grid-cols-5">
          <input
            type="text"
            value={matchOrigin}
            onChange={(e) => setMatchOrigin(e.target.value)}
            placeholder="Origin port / city (e.g. Chennai)"
            className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-1.5 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
          <input
            type="text"
            value={matchDestination}
            onChange={(e) => setMatchDestination(e.target.value)}
            placeholder="Destination port / city (e.g. Dubai)"
            className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-1.5 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
          <select
            aria-label="Transport mode filter"
            value={matchMode}
            onChange={(e) => setMatchMode(e.target.value)}
            className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-1.5 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          >
            <option value="">All Transport Modes</option>
            <option value="SEA_FREIGHT">Sea Freight</option>
            <option value="AIR_FREIGHT">Air Cargo</option>
            <option value="ROAD_TRANSPORT">Road Transport</option>
          </select>
          <input
            type="text"
            value={matchHandling}
            onChange={(e) => setMatchHandling(e.target.value)}
            placeholder="Special handling (e.g. Cold Chain)"
            className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-1.5 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowShortlistOnly((prev) => !prev)}
              className={`inline-flex items-center gap-1 rounded-sm border px-2.5 py-1.5 text-xs font-medium ${
                showShortlistOnly
                  ? 'border-[#D94E28] bg-[#F9EAE3] text-[#D94E28]'
                  : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#4F4B45]'
              }`}
            >
              <Bookmark className="h-3.5 w-3.5" /> Shortlist ({shortlistIds.length})
            </button>
            {compareIds.length >= 2 && (
              <button
                type="button"
                onClick={() => setCompareOpen(true)}
                className="inline-flex items-center gap-1 rounded-sm bg-[#1A1A1A] px-2.5 py-1.5 text-xs font-medium text-white hover:bg-[#333]"
              >
                <Scale className="h-3.5 w-3.5" /> Compare ({compareIds.length})
              </button>
            )}
          </div>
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
      ) : (showShortlistOnly ? results.filter((r) => shortlistIds.includes(r.provider.provider_id)) : results).length === 0 ? (
        <div className="rounded-sm border border-[#DDD8D0] bg-white p-10 text-center">
          <Building2 className="mx-auto h-8 w-8 text-[#77736D]" />
          <p className="mt-2 font-serif text-lg font-medium text-[#1A1A1A]">
            {showShortlistOnly
              ? 'No providers shortlisted yet.'
              : 'No service providers available yet.'}
          </p>
          <p className="mt-1 text-xs text-[#77736D]">
            {showShortlistOnly
              ? 'Use the bookmark icon on any provider card to shortlist candidates for comparison.'
              : 'Registered logistics partners will appear here once they join LogiConnect, or adjust active filters above.'}
          </p>
          {!showShortlistOnly && results.length === 0 && (
            <button
              type="button"
              onClick={handleSeedDemoProviders}
              disabled={seedingDemo}
              className="mt-4 inline-flex items-center gap-1.5 rounded-sm border border-[#D94E28] bg-[#F9EAE3] px-3.5 py-2 text-xs font-medium text-[#9A3316] hover:bg-[#F5D8CC] disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {seedingDemo ? 'Loading Demo Dataset...' : 'Load Static Demo Providers (Sample Data)'}
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {(showShortlistOnly
            ? results.filter((r) => shortlistIds.includes(r.provider.provider_id))
            : results
          ).map((item) => {
            const p = item.provider;
            const isVerified = p.verification_status === 'verified' && !p.is_demo;
            const isShortlisted = shortlistIds.includes(p.provider_id);
            const isCompared = compareIds.includes(p.provider_id);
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

                    <div className="flex flex-wrap items-center justify-end gap-1">
                      {p.is_demo && (
                        <span className="rounded-sm border border-[#E6C38E] bg-[#FEF6E6] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#92400E]">
                          DEMO DATA
                        </span>
                      )}
                      {p.is_demo ? (
                        <span className="rounded-sm bg-[#F0EDE7] px-2 py-0.5 text-[10px] font-medium text-[#5C5852]">
                          {p.verification_label || 'DEMO / NOT VERIFIED'}
                        </span>
                      ) : isVerified ? (
                        <span className="inline-flex items-center gap-1 rounded-sm bg-[#EBF5EF] px-2 py-0.5 text-[11px] font-medium text-[#28734D]">
                          <ShieldCheck className="h-3 w-3" /> Verified
                        </span>
                      ) : p.verification_status === 'rejected' ? (
                        <span className="rounded-sm bg-[#FDF0ED] px-2 py-0.5 text-[11px] font-medium text-[#B42318]">
                          Rejected
                        </span>
                      ) : (
                        <span className="rounded-sm bg-[#F0EDE7] px-2 py-0.5 text-[11px] text-[#77736D]">
                          Pending
                        </span>
                      )}
                    </div>
                  </div>

                  {p.description && (
                    <p className="mt-2.5 line-clamp-2 text-xs text-[#5C5852]">
                      {p.description}
                    </p>
                  )}

                  {smartMatchEnabled && (item.is_recommended || item.match_reasons.length > 0) && (
                    <div className="mt-3 rounded-sm border border-[#F2CFC4] bg-[#F9EAE3] px-3 py-2 text-[11px] text-[#9A3316]">
                      <div className="flex items-center justify-between font-semibold">
                        <span className="inline-flex items-center gap-1">
                          <Sparkles className="h-3 w-3" /> Match Score: {item.match_score}%
                        </span>
                      </div>
                      {item.match_reasons.length > 0 && (
                        <ul className="mt-1 list-disc pl-4 text-[11px] text-[#7A2A12] space-y-0.5">
                          {item.match_reasons.map((reason) => (
                            <li key={reason}>{reason}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}

                  <div className="mt-3 space-y-1.5 text-xs text-[#4F4B45]">
                    <p className="flex items-center gap-1.5">
                      <MapPin className="h-3.5 w-3.5 shrink-0 text-[#77736D]" />
                      <span>
                        {p.location}
                        {p.service_locations?.length ? ` · Coverage: ${p.service_locations.slice(0, 4).join(', ')}` : `, ${p.country}`}
                      </span>
                    </p>
                    <p className="flex items-center gap-1.5">
                      <Warehouse className="h-3.5 w-3.5 shrink-0 text-[#77736D]" />
                      <span>Cargo: {p.supported_cargo_types.slice(0, 3).join(', ')}</span>
                    </p>
                    {p.supported_modes?.length > 0 && (
                      <p className="text-[11px] text-[#77736D]">
                        Modes: {p.supported_modes.map(formatModeLabel).join(' · ')}
                        {' · '}
                        <span className={p.is_available ? 'font-medium text-[#28734D]' : 'font-medium text-[#B42318]'}>
                          {p.is_available ? 'Available' : 'Busy'}
                        </span>
                      </p>
                    )}
                    {p.special_handling_capabilities && p.special_handling_capabilities.length > 0 && (
                      <p className="text-[11px] text-[#5C5852]">
                        Handling: {p.special_handling_capabilities.slice(0, 3).join(' · ')}
                      </p>
                    )}
                    {p.indicative_pricing_note && (
                      <p className="text-[11px] font-medium text-[#4F4B45]">
                        Pricing: {p.indicative_pricing_note}
                      </p>
                    )}
                    {p.category === 'transporter' && (
                      <p className="text-[11px] text-[#4F4B45]">
                        Fleet: {p.available_vehicle_types?.join(', ') || 'Registered fleet'}
                        {p.max_vehicle_capacity_kg ? ` · Max ${p.max_vehicle_capacity_kg.toLocaleString()} kg` : ''}
                      </p>
                    )}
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

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#EEEAE2] pt-3">
                  <div className="text-xs text-[#77736D]">
                    {p.rating !== null ? (
                      <span className="inline-flex flex-wrap items-center gap-1 font-medium text-[#1A1A1A]">
                        <Star className="h-3.5 w-3.5 fill-[#D94E28] text-[#D94E28]" />
                        {p.rating.toFixed(1)} ({p.review_count})
                        <span className="ml-1 rounded-sm bg-[#F0EDE7] px-1.5 py-0.5 text-[10px] font-normal text-[#77736D]">
                          {p.rating_is_demo ? 'Sample Demo' : p.rating_source === 'external' ? 'External' : 'Platform'}
                        </span>
                      </span>
                    ) : (
                      <span>Not yet rated</span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => toggleShortlist(p.provider_id)}
                      title={isShortlisted ? 'Remove from Shortlist' : 'Add to Shortlist'}
                      className={`rounded-sm border p-1.5 text-xs ${
                        isShortlisted
                          ? 'border-[#D94E28] bg-[#F9EAE3] text-[#D94E28]'
                          : 'border-[#DDD8D0] text-[#77736D] hover:bg-[#FAF8F5]'
                      }`}
                    >
                      <Bookmark className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleCompare(p.provider_id)}
                      title={isCompared ? 'Remove from Compare' : 'Compare Provider'}
                      className={`inline-flex items-center gap-1 rounded-sm border px-2 py-1.5 text-xs font-medium ${
                        isCompared
                          ? 'border-[#1A1A1A] bg-[#1A1A1A] text-white'
                          : 'border-[#DDD8D0] text-[#4F4B45] hover:bg-[#FAF8F5]'
                      }`}
                    >
                      <Scale className="h-3 w-3" /> {isCompared ? 'Added' : 'Compare'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setProfileModal(item)}
                      className="rounded-sm border border-[#DDD8D0] px-2.5 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
                    >
                      View Provider
                    </button>
                    {canDispatchRequest && (
                      <button
                        type="button"
                        onClick={() => handleOpenRequestModal(p)}
                        className="inline-flex items-center gap-1 rounded-sm bg-[#D94E28] px-2.5 py-1.5 text-xs font-medium text-white hover:bg-[#BC3E22]"
                      >
                        <Send className="h-3 w-3" /> Send Request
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
              {profileModal.provider.is_demo && (
                <div className="rounded-sm border border-[#E6C38E] bg-[#FEF6E6] px-3 py-2 text-[11px] font-medium text-[#92400E]">
                  DEMO DATA — Fictional provider entry ({profileModal.provider.verification_label || 'DEMO / NOT VERIFIED'}). Sample pricing, completed shipment count ({profileModal.provider.completed_jobs_count}), and demo ratings are for testing/demonstration only.
                </div>
              )}
              {profileModal.provider.description && (
                <p className="text-xs text-[#4F4B45]">{profileModal.provider.description}</p>
              )}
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
                  {profileModal.provider.indicative_pricing_note && (
                    <p className="mt-1 font-medium text-[#1A1A1A]">
                      Indicative Rate: {profileModal.provider.indicative_pricing_note}
                    </p>
                  )}
                </div>
                <div className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3">
                  <p className="font-semibold text-[#1A1A1A]">Corridors & Regions</p>
                  <p className="mt-1">
                    Locations: {profileModal.provider.service_locations?.join(', ') || profileModal.provider.location}
                  </p>
                  <p className="mt-0.5">
                    Regions: {profileModal.provider.operating_regions.join(', ')}
                  </p>
                  <p className="mt-0.5">
                    Lanes: {profileModal.provider.trade_lanes.join(', ') || 'Custom'}
                  </p>
                </div>
              </div>

              <div>
                <p className="font-semibold text-[#1A1A1A]">Services, Cargo & Special Handling</p>
                <p className="mt-1">Services: {profileModal.provider.services_offered.join(' · ')}</p>
                <p className="mt-1">
                  Supported Cargo: {profileModal.provider.supported_cargo_types.join(' · ')}
                </p>
                {profileModal.provider.special_handling_capabilities &&
                  profileModal.provider.special_handling_capabilities.length > 0 && (
                    <p className="mt-1">
                      Special Handling: {profileModal.provider.special_handling_capabilities.join(' · ')}
                    </p>
                  )}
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

                {canDispatchRequest && (
                  <form onSubmit={handleSubmitReview} className="mt-4 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3 space-y-2.5">
                    <p className="font-semibold text-[#1A1A1A]">Submit Partner Review</p>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <select
                        aria-label="Star rating"
                        value={reviewRating}
                        onChange={(e) => setReviewRating(Number(e.target.value))}
                        className="rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value={5}>5 Stars — Excellent</option>
                        <option value={4}>4 Stars — Good</option>
                        <option value={3}>3 Stars — Satisfactory</option>
                        <option value={2}>2 Stars — Needs Improvement</option>
                        <option value={1}>1 Star — Poor</option>
                      </select>
                      <select
                        aria-label="Related shipment"
                        value={reviewShipmentId}
                        onChange={(e) => setReviewShipmentId(e.target.value)}
                        className="rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value="">General Partner Review</option>
                        {availableShipments.map((s) => (
                          <option key={s.shipment_id} value={s.shipment_id}>
                            Shipment: {s.shipment_id}
                          </option>
                        ))}
                      </select>
                    </div>
                    <textarea
                      rows={2}
                      required
                      minLength={3}
                      value={reviewComment}
                      onChange={(e) => setReviewComment(e.target.value)}
                      placeholder="Write verified performance feedback..."
                      className="w-full rounded-sm border border-[#DDD8D0] bg-white p-2 text-xs"
                    />
                    {reviewError && (
                      <p className="text-[11px] font-medium text-[#B42318]">{reviewError}</p>
                    )}
                    <button
                      type="submit"
                      disabled={reviewBusy}
                      className="rounded-sm bg-[#1A1A1A] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#333] disabled:opacity-50"
                    >
                      {reviewBusy ? 'Submitting Review...' : 'Post Review'}
                    </button>
                  </form>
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

      {/* Compare Providers Modal */}
      {compareOpen && compareIds.length > 0 && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
          <div className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-sm border border-[#DDD8D0] bg-white p-6">
            <div className="flex items-start justify-between border-b border-[#DDD8D0] pb-4">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                  Side-by-Side Comparison
                </p>
                <h2 className="mt-1 font-serif text-xl font-semibold text-[#1A1A1A]">
                  Compare Logistics Service Providers ({compareIds.length})
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setCompareOpen(false)}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {(() => {
              const compared = results.filter((r) => compareIds.includes(r.provider.provider_id));
              return (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs text-[#4F4B45]">
                    <thead>
                      <tr className="border-b border-[#DDD8D0] bg-[#FAF8F5]">
                        <th className="p-2.5 font-semibold text-[#1A1A1A]">Attribute</th>
                        {compared.map((item) => (
                          <th key={item.provider.provider_id} className="p-2.5 font-semibold text-[#1A1A1A]">
                            <div>{item.provider.company_name}</div>
                            <div className="text-[10px] font-normal text-[#77736D]">
                              {CATEGORY_LABEL[item.provider.category]}
                            </div>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EEEAE2]">
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Verification</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.is_demo
                              ? item.provider.verification_label || 'DEMO / NOT VERIFIED'
                              : item.provider.verification_status}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Match Score</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5 font-semibold text-[#D94E28]">
                            {item.match_score}%
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Locations</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.service_locations?.join(', ') || item.provider.location}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Modes</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.supported_modes.map(formatModeLabel).join(', ')}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Supported Cargo</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.supported_cargo_types.join(', ')}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Special Handling</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.special_handling_capabilities?.join(', ') || 'Standard'}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Indicative Pricing</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.indicative_pricing_note || 'On quotation'}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-[#1A1A1A]">Rating</td>
                        {compared.map((item) => (
                          <td key={item.provider.provider_id} className="p-2.5">
                            {item.provider.rating !== null
                              ? `${item.provider.rating.toFixed(1)} (${item.provider.review_count})${item.provider.rating_is_demo ? ' — Sample Demo' : ''}`
                              : 'Not yet rated'}
                          </td>
                        ))}
                      </tr>
                    </tbody>
                  </table>
                </div>
              );
            })()}
          </div>
        </div>
      )}
    </div>
  );
};
