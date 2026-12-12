import React, { useState, useEffect } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import { Shipment, StakeholderRole } from '../../types';

interface InvitationDialogProps {
  open: boolean;
  shipments: Shipment[];
  defaultShipmentId?: string;
  onClose: () => void;
  onInvite: (payload: {
    shipmentId: string;
    name: string;
    company: string;
    role: StakeholderRole;
    email: string;
    phone: string;
    responsibilities: string;
  }) => void;
}

export const InvitationDialog: React.FC<InvitationDialogProps> = ({
  open,
  shipments,
  defaultShipmentId,
  onClose,
  onInvite,
}) => {
  const [shipmentId, setShipmentId] = useState(
    defaultShipmentId ?? shipments[0]?.id ?? ''
  );
  const [role, setRole] = useState<StakeholderRole>('customs');
  const [name, setName] = useState('');
  const [company, setCompany] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [responsibilities, setResponsibilities] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (open) {
      setShipmentId(defaultShipmentId ?? shipments[0]?.id ?? '');
      setError('');
    }
  }, [open, defaultShipmentId, shipments]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !company.trim() || !email.trim()) {
      setError('Please enter stakeholder name, company, and email address.');
      return;
    }
    onInvite({
      shipmentId,
      name: name.trim(),
      company: company.trim(),
      role,
      email: email.trim(),
      phone: phone.trim() || '+31 10 400 9000',
      responsibilities:
        responsibilities.trim() || 'Workspace document & milestone collaboration',
    });
    setName('');
    setCompany('');
    setEmail('');
    setPhone('');
    setResponsibilities('');
    onClose();
  };

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 bg-[#1A1A1A]/40"
          />
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 8 }}
            transition={{ type: 'spring', stiffness: 420, damping: 32 }}
            className="relative z-10 w-full max-w-lg border border-[#DDD8D0] bg-[#FAF8F5] p-6"
          >
            <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
                  Stakeholder Access
                </p>
                <h3 className="font-serif text-xl font-semibold text-[#1A1A1A]">
                  Invite Collaborator to Shipment
                </h3>
              </div>
              <button
                type="button"
                onClick={onClose}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              {error && (
                <p className="border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-2 text-xs text-[#B42318]">
                  {error}
                </p>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Shipment
                  </label>
                  <select
                    value={shipmentId}
                    onChange={(e) => setShipmentId(e.target.value)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  >
                    {shipments.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.reference} — {s.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Stakeholder Role
                  </label>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value as StakeholderRole)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  >
                    <option value="freight_forwarder">Freight Forwarder</option>
                    <option value="customs">Customs</option>
                    <option value="shipping_liner">Shipping Liner</option>
                    <option value="exporter">Exporter</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Contact Name *
                  </label>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. Pieter Vermeulen"
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Company Name *
                  </label>
                  <input
                    type="text"
                    value={company}
                    onChange={(e) => setCompany(e.target.value)}
                    placeholder="e.g. Delta Port Customs B.V."
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Work Email *
                  </label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@company.com"
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Phone
                  </label>
                  <input
                    type="text"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+31 10 490 2200"
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Operational Scope
                </label>
                <input
                  type="text"
                  value={responsibilities}
                  onChange={(e) => setResponsibilities(e.target.value)}
                  placeholder="e.g. Import customs clearance and phytosanitary filing"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                />
              </div>

              <div className="flex items-center justify-end gap-2.5 border-t border-[#DDD8D0] pt-4">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
                >
                  Send Invitation
                </button>
              </div>
            </form>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};
