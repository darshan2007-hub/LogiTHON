import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check, Edit3 } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { TransportMode } from '../../types';

const STEPS = [
  'Basic Information',
  'Cargo Details',
  'Route Information',
  'Transport Information',
  'Additional Information',
  'Review & Confirm',
];

const SPECIAL_REQ_OPTIONS = [
  'Temperature monitoring',
  'Moisture barrier / Desiccants',
  'Phytosanitary inspection',
  'ISPM-15 certified timber',
  'Dangerous goods / UN label',
  'Shock / Tilt indicator',
];

export const CreateShipmentPage: React.FC = () => {
  const { createShipment } = useApp();
  const navigate = useNavigate();

  const [step, setStep] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);

  // Step 1
  const [name, setName] = useState('');
  const [reference, setReference] = useState(
    `EXP-2026-${Math.floor(450 + Math.random() * 500)}`
  );
  const [cargoDescription, setCargoDescription] = useState('');
  const [cargoCategory, setCargoCategory] = useState('Agricultural & Food Products');
  const [hsCode, setHsCode] = useState('0904.11.20');

  // Step 2
  const [quantity, setQuantity] = useState('');
  const [weightKg, setWeightKg] = useState('12500');
  const [volumeCbm, setVolumeCbm] = useState('24.5');
  const [packagingType, setPackagingType] = useState('20ft Dry Container (FCL)');
  const [specialRequirements, setSpecialRequirements] = useState<string[]>([
    'Moisture barrier / Desiccants',
  ]);

  // Step 3
  const [originCountry, setOriginCountry] = useState('India');
  const [originLocation, setOriginLocation] = useState('');
  const [originPort, setOriginPort] = useState('Chennai Port (INMAA)');
  const [destinationCountry, setDestinationCountry] = useState('Germany');
  const [destinationLocation, setDestinationLocation] = useState('');
  const [destinationPort, setDestinationPort] = useState('Port of Hamburg (DEHAM)');
  const [preferredPorts, setPreferredPorts] = useState('Chennai Port -> Port of Hamburg');

  // Step 4
  const [transportMode, setTransportMode] = useState<TransportMode>('Sea Freight');
  const [expectedDeparture, setExpectedDeparture] = useState('2026-12-22');
  const [expectedArrival, setExpectedArrival] = useState('2027-01-18');
  const [incoterms, setIncoterms] = useState('CIF Hamburg');

  // Step 5
  const [specialInstructions, setSpecialInstructions] = useState('');
  const [notes, setNotes] = useState('');

  const toggleRequirement = (req: string) => {
    setSpecialRequirements((prev) =>
      prev.includes(req) ? prev.filter((r) => r !== req) : [...prev, req]
    );
  };

  const validateStep = (targetStep: number): boolean => {
    const errs: string[] = [];
    if (targetStep === 0) {
      if (!name.trim()) errs.push('Shipment name is required.');
      if (!reference.trim()) errs.push('Shipment reference is required.');
      if (!cargoDescription.trim()) errs.push('Cargo description is required.');
    } else if (targetStep === 1) {
      if (!quantity.trim()) errs.push('Cargo quantity is required.');
      if (!weightKg || Number(weightKg) <= 0) errs.push('Enter a valid weight in kg.');
      if (!volumeCbm || Number(volumeCbm) <= 0) errs.push('Enter a valid volume in m³.');
    } else if (targetStep === 2) {
      if (!originCountry.trim() || !originLocation.trim())
        errs.push('Origin country and location are required.');
      if (!destinationCountry.trim() || !destinationLocation.trim())
        errs.push('Destination country and location are required.');
    } else if (targetStep === 3) {
      if (!expectedDeparture || !expectedArrival)
        errs.push('Expected departure and arrival dates are required.');
      if (expectedArrival < expectedDeparture)
        errs.push('Expected arrival cannot precede departure date.');
    }
    setErrors(errs);
    return errs.length === 0;
  };

  const handleNext = () => {
    if (validateStep(step)) {
      setStep((s) => Math.min(STEPS.length - 1, s + 1));
    }
  };

  const handleConfirm = () => {
    const created = createShipment({
      reference: reference.trim(),
      name: name.trim(),
      cargoDescription: cargoDescription.trim(),
      cargoCategory,
      quantity: quantity.trim(),
      weightKg: Number(weightKg),
      volumeCbm: Number(volumeCbm),
      packagingType,
      specialRequirements,
      originCountry: originCountry.trim(),
      originLocation: originLocation.trim(),
      originPort: originPort.trim(),
      destinationCountry: destinationCountry.trim(),
      destinationLocation: destinationLocation.trim(),
      destinationPort: destinationPort.trim(),
      preferredPorts: preferredPorts.trim() || `${originPort} -> ${destinationPort}`,
      transportMode,
      expectedDeparture,
      expectedArrival,
      specialInstructions: specialInstructions.trim() || 'Standard export handling.',
      notes: notes.trim(),
      incoterms: incoterms.trim() || 'FOB',
      hsCode: hsCode.trim() || '0000.00',
    });
    navigate(`/shipments/${created.id}`);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="New Export Consignment"
        title="Create Shipment"
        description="Register cargo specifications, route preferences, and schedule details to initialize a shared stakeholder workspace."
      />

      {/* Horizontal Step Indicator */}
      <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
        <div className="grid min-w-[680px] grid-cols-6 divide-x divide-[#DDD8D0]">
          {STEPS.map((label, idx) => {
            const isActive = idx === step;
            const isCompleted = idx < step;
            return (
              <button
                key={label}
                type="button"
                onClick={() => {
                  if (idx <= step) {
                    setErrors([]);
                    setStep(idx);
                  }
                }}
                className={`flex items-center gap-2.5 px-3.5 py-3 text-left transition-colors ${
                  isActive
                    ? 'bg-[#F0EDE7] border-b-2 border-b-[#D94E28]'
                    : isCompleted
                      ? 'bg-[#FAF8F5] hover:bg-[#F0EDE7]/50'
                      : 'bg-white opacity-60 cursor-default'
                }`}
              >
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center border text-[11px] font-semibold ${
                    isCompleted
                      ? 'border-[#1E5631] bg-[#1E5631] text-white'
                      : isActive
                        ? 'border-[#D94E28] bg-[#D94E28] text-white'
                        : 'border-[#DDD8D0] text-[#77736D]'
                  }`}
                >
                  {isCompleted ? <Check className="h-3 w-3" /> : idx + 1}
                </span>
                <span className="text-xs font-medium text-[#1A1A1A] leading-tight">
                  {label}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {errors.length > 0 && (
        <div className="border border-[#EBBAB0] bg-[#FDF0ED] px-4 py-3 text-xs text-[#B42318] space-y-1">
          {errors.map((err) => (
            <p key={err}>• {err}</p>
          ))}
        </div>
      )}

      {/* Step Panels */}
      <div className="border border-[#DDD8D0] bg-white p-6 md:p-8">
        {step === 0 && (
          <div className="space-y-5 max-w-3xl">
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Step 1 — Basic Information
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Shipment Name *
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Organic Cardamom Lot — Q4 Dispatch"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Shipment Reference *
                </label>
                <input
                  type="text"
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 font-mono text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Cargo Category
                </label>
                <select
                  value={cargoCategory}
                  onChange={(e) => setCargoCategory(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:outline-none"
                >
                  <option>Agricultural & Food Products</option>
                  <option>Industrial Machinery & Components</option>
                  <option>Pharmaceuticals & Medical Supplies</option>
                  <option>Textiles & Apparel</option>
                  <option>Electronics & Energy Systems</option>
                  <option>Chemicals & Specialty Materials</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  HS Tariff Code
                </label>
                <input
                  type="text"
                  value={hsCode}
                  onChange={(e) => setHsCode(e.target.value)}
                  placeholder="e.g. 0908.31.10"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 font-mono text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Cargo Description *
              </label>
              <textarea
                rows={3}
                value={cargoDescription}
                onChange={(e) => setCargoDescription(e.target.value)}
                placeholder="Describe goods, commercial grade, inner packaging, and palletization..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-5 max-w-3xl">
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Step 2 — Cargo Details
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Quantity & Units *
                </label>
                <input
                  type="text"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  placeholder="e.g. 320 Bags (16 Pallets)"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Gross Weight (kg) *
                </label>
                <input
                  type="number"
                  min="1"
                  value={weightKg}
                  onChange={(e) => setWeightKg(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm tabular-nums focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Volume (m³) *
                </label>
                <input
                  type="number"
                  min="0.1"
                  step="0.1"
                  value={volumeCbm}
                  onChange={(e) => setVolumeCbm(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm tabular-nums focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Packaging / Equipment Type
              </label>
              <select
                value={packagingType}
                onChange={(e) => setPackagingType(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:outline-none"
              >
                <option>20ft Dry Container (FCL)</option>
                <option>40ft High Cube Container</option>
                <option>20ft Reefer Container</option>
                <option>ISPM-15 Certified Timber Crates (LCL)</option>
                <option>Active Thermal Air ULD</option>
                <option>20ft Ventilated Container</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-2">
                Special Cargo Requirements
              </label>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {SPECIAL_REQ_OPTIONS.map((req) => {
                  const checked = specialRequirements.includes(req);
                  return (
                    <label
                      key={req}
                      className={`flex items-center gap-2.5 border px-3 py-2 text-xs cursor-pointer transition-colors ${
                        checked
                          ? 'border-[#D94E28] bg-[#FDF4ED] text-[#1A1A1A]'
                          : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#57534E]'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleRequirement(req)}
                        className="accent-[#D94E28]"
                      />
                      {req}
                    </label>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-5 max-w-3xl">
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Step 3 — Route Information
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Origin Country *
                </label>
                <input
                  type="text"
                  value={originCountry}
                  onChange={(e) => setOriginCountry(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Origin City / Factory Location *
                </label>
                <input
                  type="text"
                  value={originLocation}
                  onChange={(e) => setOriginLocation(e.target.value)}
                  placeholder="e.g. Kochi, Kerala"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Destination Country *
                </label>
                <input
                  type="text"
                  value={destinationCountry}
                  onChange={(e) => setDestinationCountry(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Destination City / Consignee Hub *
                </label>
                <input
                  type="text"
                  value={destinationLocation}
                  onChange={(e) => setDestinationLocation(e.target.value)}
                  placeholder="e.g. Munich Distribution Park"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Origin Port / Airport
                </label>
                <input
                  type="text"
                  value={originPort}
                  onChange={(e) => setOriginPort(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Destination Port / Airport
                </label>
                <input
                  type="text"
                  value={destinationPort}
                  onChange={(e) => setDestinationPort(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Preferred Ports / Corridor Notes
              </label>
              <input
                type="text"
                value={preferredPorts}
                onChange={(e) => setPreferredPorts(e.target.value)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-5 max-w-3xl">
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Step 4 — Transport Information
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Transport Mode
                </label>
                <select
                  value={transportMode}
                  onChange={(e) => setTransportMode(e.target.value as TransportMode)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:outline-none"
                >
                  <option value="Sea Freight">Sea Freight</option>
                  <option value="Air Freight">Air Freight</option>
                  <option value="Multimodal">Multimodal</option>
                  <option value="Rail Freight">Rail Freight</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Incoterms 2020
                </label>
                <input
                  type="text"
                  value={incoterms}
                  onChange={(e) => setIncoterms(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Expected Departure Date *
                </label>
                <input
                  type="date"
                  value={expectedDeparture}
                  onChange={(e) => setExpectedDeparture(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Expected Arrival Date *
                </label>
                <input
                  type="date"
                  value={expectedArrival}
                  onChange={(e) => setExpectedArrival(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
                />
              </div>
            </div>
          </div>
        )}

        {step === 4 && (
          <div className="space-y-5 max-w-3xl">
            <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
              Step 5 — Additional Information
            </h2>
            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Special Handling & Carrier Instructions
              </label>
              <textarea
                rows={3}
                value={specialInstructions}
                onChange={(e) => setSpecialInstructions(e.target.value)}
                placeholder="Stowage requirements, seal verification rules, or dock appointment notes..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Internal Shipment Notes
              </label>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Buyer delivery windows, customs broker reminders, or insurance notes..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
          </div>
        )}

        {step === 5 && (
          <div className="space-y-6">
            <div>
              <h2 className="font-serif text-xl font-semibold text-[#1A1A1A]">
                Step 6 — Review & Confirmation
              </h2>
              <p className="mt-1 text-xs text-[#77736D]">
                Verify all consignment particulars before opening the shared workspace.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {[
                {
                  title: 'Basic Information',
                  editStep: 0,
                  rows: [
                    ['Shipment Name', name],
                    ['Reference', reference],
                    ['Category / HS', `${cargoCategory} (${hsCode})`],
                    ['Description', cargoDescription],
                  ],
                },
                {
                  title: 'Cargo Details',
                  editStep: 1,
                  rows: [
                    ['Quantity', quantity],
                    ['Weight / Volume', `${weightKg} kg · ${volumeCbm} m³`],
                    ['Packaging', packagingType],
                    ['Requirements', specialRequirements.join(', ') || 'None'],
                  ],
                },
                {
                  title: 'Route Information',
                  editStep: 2,
                  rows: [
                    ['Origin', `${originLocation}, ${originCountry}`],
                    ['Destination', `${destinationLocation}, ${destinationCountry}`],
                    ['Ports', `${originPort} → ${destinationPort}`],
                    ['Preferred Routing', preferredPorts],
                  ],
                },
                {
                  title: 'Transport & Notes',
                  editStep: 3,
                  rows: [
                    ['Mode & Incoterms', `${transportMode} · ${incoterms}`],
                    ['ETD → ETA', `${expectedDeparture} → ${expectedArrival}`],
                    ['Instructions', specialInstructions || 'Standard export handling'],
                    ['Notes', notes || '—'],
                  ],
                },
              ].map((block) => (
                <div
                  key={block.title}
                  className="border border-[#DDD8D0] bg-[#FAF8F5] p-4 space-y-2.5"
                >
                  <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[#1A1A1A]">
                      {block.title}
                    </h3>
                    <button
                      type="button"
                      onClick={() => setStep(block.editStep)}
                      className="inline-flex items-center gap-1 text-xs font-medium text-[#D94E28] hover:underline"
                    >
                      <Edit3 className="h-3 w-3" />
                      Edit
                    </button>
                  </div>
                  <dl className="space-y-1.5 text-xs">
                    {block.rows.map(([k, v]) => (
                      <div key={k} className="flex justify-between gap-4">
                        <dt className="text-[#77736D] shrink-0">{k}</dt>
                        <dd className="font-medium text-[#1A1A1A] text-right">{v}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Wizard Footer Navigation */}
        <div className="mt-8 flex items-center justify-between border-t border-[#DDD8D0] pt-5">
          <button
            type="button"
            disabled={step === 0}
            onClick={() => {
              setErrors([]);
              setStep((s) => Math.max(0, s - 1));
            }}
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium text-[#1A1A1A] disabled:opacity-40 hover:bg-[#F0EDE7]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Previous Step
          </button>

          {step < STEPS.length - 1 ? (
            <button
              type="button"
              onClick={handleNext}
              className="inline-flex items-center gap-1.5 rounded-sm bg-[#1A1A1A] px-5 py-2 text-xs font-medium text-white hover:bg-[#333333]"
            >
              Continue
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleConfirm}
              className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-6 py-2.5 text-xs font-medium text-white hover:bg-[#BD411F]"
            >
              <Check className="h-4 w-4" />
              Confirm & Create Shipment
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
