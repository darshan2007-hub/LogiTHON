import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Mail, MapPin, Phone, UserPlus } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { fetchEcosystemProviders } from '../../services/ecosystemApi';
import { ProviderAccount, StakeholderRole } from '../../types';
import { ROLE_LABELS } from '../../utils/formatters';

interface PartnerRecord {
  id: string;
  company: string;
  role: StakeholderRole;
  serviceCategory: string;
  contactPerson: string;
  email: string;
  phone: string;
  location: string;
  partnershipStatus: 'Accepted' | 'Pending';
}

const SECTIONS: { role: StakeholderRole; title: string }[] = [
  { role: 'transporter', title: 'Transporters' },
  { role: 'shipping_liner', title: 'Shipping Lines' },
  { role: 'customs', title: 'Customs Brokers' },
];

function mapProviderRole(category: ProviderAccount['category']): StakeholderRole {
  switch (category) {
    case 'customs_broker':
      return 'customs';
    case 'shipping_line':
      return 'shipping_liner';
    case 'transporter':
      return 'transporter';
    case 'warehouse':
      return 'warehouse';
    case 'airline':
      return 'airline';
    case 'ground_handler':
      return 'ground_handler';
    case 'destination_agent':
      return 'destination_agent';
    case 'importer':
      return 'importer';
    default:
      return 'freight_forwarder';
  }
}

export const PartnerManagementPage: React.FC = () => {
  const { shipments, inviteStakeholder, addToast } = useApp();
  const [partners, setPartners] = useState<PartnerRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [profileTarget, setProfileTarget] = useState<PartnerRecord | null>(null);
  const [assignTarget, setAssignTarget] = useState<PartnerRecord | null>(null);
  const [selectedShipmentId, setSelectedShipmentId] = useState(shipments[0]?.id ?? '');

  const loadPartners = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await fetchEcosystemProviders({});
      const mapped: PartnerRecord[] = resp.providers.map((item) => ({
        id: item.provider.provider_id,
        company: item.provider.company_name,
        role: mapProviderRole(item.provider.category),
        serviceCategory: item.provider.services_offered[0] ?? 'Logistics Services',
        contactPerson: item.provider.contact_name,
        email: item.provider.contact_email,
        phone: item.provider.contact_phone || 'Not provided',
        location: [item.provider.location, item.provider.country].filter(Boolean).join(', '),
        partnershipStatus:
          item.provider.verification_status === 'verified' ? 'Accepted' : 'Pending',
      }));
      setPartners(mapped);
    } catch {
      setPartners([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPartners();
  }, [loadPartners]);

  const handleAssignSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTarget || !selectedShipmentId) return;
    inviteStakeholder({
      shipmentId: selectedShipmentId,
      name: assignTarget.contactPerson,
      company: assignTarget.company,
      role: assignTarget.role,
      email: assignTarget.email,
      phone: assignTarget.phone,
      responsibilities: assignTarget.serviceCategory,
    });
    setAssignTarget(null);
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Freight Forwarder Network"
        title="Partner Management"
        description="Coordinate registered transporters, ocean shipping lines, and licensed customs brokers across your export corridors."
        actions={
          <Link
            to="/providers"
            className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
          >
            Open Service Directory
          </Link>
        }
      />

      {loading ? (
        <div className="border border-[#DDD8D0] bg-white p-8 text-center text-xs text-[#77736D]">
          Loading registered logistics partners...
        </div>
      ) : partners.length === 0 ? (
        <EmptyState
          title="No service providers available yet."
          description="Registered transporters, shipping lines, and customs brokers will appear here once they join LogiConnect."
        />
      ) : (
        SECTIONS.map((sec) => {
          const list = partners.filter((p) => p.role === sec.role);
          return (
            <section key={sec.role} className="space-y-3">
              <h2 className="font-serif text-xl font-semibold text-[#1A1A1A] border-b border-[#DDD8D0] pb-2">
                {sec.title} ({list.length})
              </h2>
              {list.length === 0 ? (
                <p className="border border-dashed border-[#DDD8D0] bg-[#FAF8F5] p-4 text-xs text-[#77736D]">
                  No {sec.title.toLowerCase()} registered yet.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  {list.map((partner) => (
                    <div
                      key={partner.id}
                      className="border border-[#DDD8D0] bg-white p-5 flex flex-col justify-between space-y-4"
                    >
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#D94E28]">
                              {partner.serviceCategory}
                            </p>
                            <h3 className="font-serif text-lg font-semibold text-[#1A1A1A] mt-0.5">
                              {partner.company}
                            </h3>
                          </div>
                          <StatusBadge status={partner.partnershipStatus} />
                        </div>

                        <div className="mt-3 space-y-1 text-xs text-[#57534E]">
                          <p>
                            Contact: <strong className="text-[#1A1A1A]">{partner.contactPerson}</strong>
                          </p>
                          <p className="flex items-center gap-1.5">
                            <Mail className="h-3.5 w-3.5 text-[#77736D]" /> {partner.email}
                          </p>
                          <p className="flex items-center gap-1.5">
                            <Phone className="h-3.5 w-3.5 text-[#77736D]" /> {partner.phone}
                          </p>
                          <p className="flex items-center gap-1.5">
                            <MapPin className="h-3.5 w-3.5 text-[#77736D]" /> {partner.location}
                          </p>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-[#DDD8D0]">
                        <button
                          type="button"
                          onClick={() => setProfileTarget(partner)}
                          className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                        >
                          View Profile
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            addToast({
                              title: `Message logged for ${partner.contactPerson}`,
                              description: `Sent operational ping to ${partner.email}.`,
                              variant: 'info',
                            })
                          }
                          className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                        >
                          Contact Partner
                        </button>
                        <button
                          type="button"
                          onClick={() => setAssignTarget(partner)}
                          disabled={shipments.length === 0}
                          className="ml-auto inline-flex items-center gap-1 rounded-sm bg-[#D94E28] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#BD411F] disabled:opacity-50"
                        >
                          <UserPlus className="h-3.5 w-3.5" />
                          Assign to Shipment
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          );
        })
      )}

      {/* View Profile Modal */}
      {profileTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-[#1A1A1A]/45" onClick={() => setProfileTarget(null)} />
          <div className="relative z-10 w-full max-w-md border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#D94E28]">
              {ROLE_LABELS[profileTarget.role]}
            </p>
            <h3 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              {profileTarget.company}
            </h3>
            <div className="border border-[#DDD8D0] bg-white p-4 text-xs space-y-2">
              <p><strong>Service Scope:</strong> {profileTarget.serviceCategory}</p>
              <p><strong>Primary Contact:</strong> {profileTarget.contactPerson}</p>
              <p><strong>Email:</strong> {profileTarget.email}</p>
              <p><strong>Phone:</strong> {profileTarget.phone}</p>
              <p><strong>Location:</strong> {profileTarget.location}</p>
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setProfileTarget(null)}
                className="rounded-sm bg-[#1A1A1A] px-4 py-2 text-xs font-medium text-white"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Assign to Shipment Modal */}
      {assignTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-[#1A1A1A]/45" onClick={() => setAssignTarget(null)} />
          <form
            onSubmit={handleAssignSubmit}
            className="relative z-10 w-full max-w-md border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4"
          >
            <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Assign {assignTarget.company}
            </h3>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Select Shipment
              </label>
              <select
                value={selectedShipmentId}
                onChange={(e) => setSelectedShipmentId(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
              >
                {shipments.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.reference} — {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAssignTarget(null)}
                className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white"
              >
                Confirm Assignment
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
