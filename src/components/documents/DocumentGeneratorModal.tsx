import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileText,
  Plus,
  RefreshCw,
  Send,
  Trash2,
  X,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import {
  fetchDocumentTemplatesApi,
  fetchTemplatePrefillApi,
  generateDocumentFromTemplateApi,
  previewGeneratedDocumentPdfApi,
} from '../../services/ecosystemApi';
import {
  DocumentTemplateId,
  DocumentTemplatePrefillResponse,
  DocumentTemplateSummary,
  EcosystemShipmentRecord,
  ProviderCategory,
  TemplateLineItem,
} from '../../types';

interface DocumentGeneratorModalProps {
  open: boolean;
  onClose: () => void;
  defaultShipmentId?: string;
}

const SHARE_PARTNER_OPTIONS: Array<{ id: ProviderCategory; label: string }> = [
  { id: 'freight_forwarder', label: 'Freight Forwarder' },
  { id: 'shipping_line', label: 'Shipping Line' },
  { id: 'customs_broker', label: 'Customs Broker' },
  { id: 'transporter', label: 'Transporter' },
  { id: 'warehouse', label: 'Warehouse' },
  { id: 'destination_agent', label: 'Destination Agent' },
];

export const DocumentGeneratorModal: React.FC<DocumentGeneratorModalProps> = ({
  open,
  onClose,
  defaultShipmentId = '',
}) => {
  const { user, addToast, ecosystemOverview, refreshEcosystem } = useApp();

  const shipments: EcosystemShipmentRecord[] = useMemo(
    () => ecosystemOverview?.shipments ?? [],
    [ecosystemOverview]
  );

  const [templates, setTemplates] = useState<DocumentTemplateSummary[]>([]);
  const [selectedShipmentId, setSelectedShipmentId] = useState<string>(defaultShipmentId);
  const [selectedTemplateId, setSelectedTemplateId] = useState<DocumentTemplateId | ''>('');
  const [prefill, setPrefill] = useState<DocumentTemplatePrefillResponse | null>(null);
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({});
  const [lineItems, setLineItems] = useState<TemplateLineItem[]>([]);
  const [sharedCategories, setSharedCategories] = useState<ProviderCategory[]>([]);

  const [loadingTemplates, setLoadingTemplates] = useState(false);
  const [loadingPrefill, setLoadingPrefill] = useState(false);
  const [renderingPreview, setRenderingPreview] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    if (defaultShipmentId) {
      setSelectedShipmentId(defaultShipmentId);
    } else if (!selectedShipmentId && shipments.length > 0) {
      setSelectedShipmentId(shipments[0].shipment_id);
    }
  }, [defaultShipmentId, selectedShipmentId, shipments]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoadingTemplates(true);
    setError(null);
    fetchDocumentTemplatesApi(user.id, user.role)
      .then((list) => {
        if (!active) return;
        setTemplates(list);
        if (list.length > 0) {
          setSelectedTemplateId((prev) =>
            prev && list.some((t) => t.template_id === prev) ? prev : list[0].template_id
          );
        } else {
          setSelectedTemplateId('');
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to load permitted templates.');
      })
      .finally(() => {
        if (active) setLoadingTemplates(false);
      });
    return () => {
      active = false;
    };
  }, [open, user.id, user.role]);

  const refreshPreviewPdf = useCallback(
    async (
      shipmentId: string,
      tplId: DocumentTemplateId,
      fields: Record<string, string>,
      items: TemplateLineItem[]
    ) => {
      setRenderingPreview(true);
      try {
        const blob = await previewGeneratedDocumentPdfApi(user.id, user.role, shipmentId, tplId, {
          fields,
          line_items: items,
        });
        const nextUrl = URL.createObjectURL(blob);
        setPreviewUrl((prev) => {
          if (prev) URL.revokeObjectURL(prev);
          return nextUrl;
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to render PDF preview.');
      } finally {
        setRenderingPreview(false);
      }
    },
    [user.id, user.role]
  );

  useEffect(() => {
    if (!open || !selectedShipmentId || !selectedTemplateId) return;
    let active = true;
    setLoadingPrefill(true);
    setError(null);
    fetchTemplatePrefillApi(user.id, user.role, selectedShipmentId, selectedTemplateId)
      .then((data) => {
        if (!active) return;
        setPrefill(data);
        const mapped: Record<string, string> = {};
        data.fields.forEach((f) => {
          mapped[f.key] = f.value;
        });
        setFieldValues(mapped);
        setLineItems(data.line_items);
        setSharedCategories(data.default_shared_categories);
        void refreshPreviewPdf(selectedShipmentId, selectedTemplateId, mapped, data.line_items);
      })
      .catch((err) => {
        if (!active) return;
        setPrefill(null);
        setError(err instanceof Error ? err.message : 'Unable to load shipment prefill.');
      })
      .finally(() => {
        if (active) setLoadingPrefill(false);
      });
    return () => {
      active = false;
    };
  }, [open, selectedShipmentId, selectedTemplateId, user.id, user.role, refreshPreviewPdf]);

  const liveMissingMandatory = useMemo(() => {
    if (!prefill) return [];
    const missing = prefill.fields
      .filter((f) => f.required && !(fieldValues[f.key] || '').trim())
      .map((f) => f.label);
    if (
      selectedTemplateId === 'international_freight_quotation' ||
      selectedTemplateId === 'domestic_freight_quotation'
    ) {
      const hasAmount = lineItems.some((item) => {
        const num = Number((item.amount || '').replace(/[^0-9.-]/g, ''));
        return Number.isFinite(num) && num > 0;
      });
      if (!hasAmount) {
        missing.push('At least one priced line item amount');
      }
    } else if (selectedTemplateId === 'bill_of_lading') {
      const hasCargo = lineItems.some((item) => (item.description || '').trim().length > 0);
      if (!hasCargo) {
        missing.push('Order Information cargo line');
      }
    } else if (selectedTemplateId === 'commercial_invoice') {
      const hasProduct = lineItems.some((item) => {
        const descOk = (item.description || '').trim().length > 0;
        const q = Number((item.qty || '').replace(/[^0-9.-]/g, ''));
        const p = Number((item.unit_price || '').replace(/[^0-9.-]/g, ''));
        const tv = Number((item.total_value || '').replace(/[^0-9.-]/g, ''));
        return descOk && ((Number.isFinite(q) && q > 0 && Number.isFinite(p) && p > 0) || (Number.isFinite(tv) && tv > 0));
      });
      if (!hasProduct) {
        missing.push('At least one product line with description and unit price / total value');
      }
    }
    return missing;
  }, [prefill, fieldValues, lineItems, selectedTemplateId]);

  const sections = useMemo(() => {
    if (!prefill) return [];
    const order: string[] = [];
    const map = new Map<string, typeof prefill.fields>();
    prefill.fields.forEach((f) => {
      if (!map.has(f.section)) {
        order.push(f.section);
        map.set(f.section, []);
      }
      map.get(f.section)!.push(f);
    });
    return order.map((sec) => ({ section: sec, fields: map.get(sec)! }));
  }, [prefill]);

  const handleFieldChange = (key: string, value: string) => {
    setFieldValues((prev) => ({ ...prev, [key]: value }));
  };

  const handleLineItemChange = (index: number, key: keyof TemplateLineItem, value: string) => {
    setLineItems((prev) =>
      prev.map((item, idx) => {
        if (idx !== index) return item;
        const updated = { ...item, [key]: value };
        if (selectedTemplateId === 'commercial_invoice' && (key === 'qty' || key === 'unit_price')) {
          const q = Number((updated.qty || '').replace(/[^0-9.-]/g, ''));
          const p = Number((updated.unit_price || '').replace(/[^0-9.-]/g, ''));
          if (Number.isFinite(q) && q > 0 && Number.isFinite(p) && p > 0) {
            updated.total_value = (q * p).toFixed(2);
          }
        }
        return updated;
      })
    );
  };

  const handleAddLineItem = () => {
    setLineItems((prev) => [
      ...prev,
      selectedTemplateId === 'bill_of_lading'
        ? { container_marks: '', packages: '', description: '', hs_code: '', gross_weight: '', cbm: '' }
        : selectedTemplateId === 'commercial_invoice'
          ? { description: '', hs_code: '', qty: '', unit: 'PCS', net_weight: '', unit_price: '', total_value: '' }
          : { description: '', dims_cm: '-', weight: '-', rate_per_kg: '-', amount: '' },
    ]);
  };

  const invoiceTotals = useMemo(() => {
    if (selectedTemplateId !== 'commercial_invoice') return null;
    const subtotal = lineItems.reduce((acc, item) => {
      const q = Number((item.qty || '').replace(/[^0-9.-]/g, ''));
      const p = Number((item.unit_price || '').replace(/[^0-9.-]/g, ''));
      if (Number.isFinite(q) && q > 0 && Number.isFinite(p) && p > 0) return acc + q * p;
      const tv = Number((item.total_value || '').replace(/[^0-9.-]/g, ''));
      return acc + (Number.isFinite(tv) ? tv : 0);
    }, 0);
    const freight = Number((fieldValues.freight_amount || '').replace(/[^0-9.-]/g, '')) || 0;
    const insurance = Number((fieldValues.insurance_amount || '').replace(/[^0-9.-]/g, '')) || 0;
    return {
      subtotal,
      freight,
      insurance,
      total: subtotal + freight + insurance,
    };
  }, [selectedTemplateId, lineItems, fieldValues.freight_amount, fieldValues.insurance_amount]);

  const handleRemoveLineItem = (index: number) => {
    setLineItems((prev) => prev.filter((_, idx) => idx !== index));
  };

  const toggleShareCategory = (cat: ProviderCategory) => {
    setSharedCategories((prev) =>
      prev.includes(cat) ? prev.filter((c) => c !== cat) : [...prev, cat]
    );
  };

  const handleGenerateAndSave = async () => {
    if (!selectedShipmentId || !selectedTemplateId) return;
    if (liveMissingMandatory.length > 0) {
      setError(`Complete mandatory fields first: ${liveMissingMandatory.join(', ')}.`);
      return;
    }
    setGenerating(true);
    setError(null);
    try {
      const saved = await generateDocumentFromTemplateApi(
        user.id,
        user.role,
        selectedShipmentId,
        selectedTemplateId,
        {
          fields: fieldValues,
          line_items: lineItems,
          shared_categories: sharedCategories,
        }
      );
      await refreshEcosystem();
      addToast({
        title: `Generated ${saved.file_name} (v${saved.version})`,
        description: 'Saved securely to Document Centre and shared with authorized partners.',
        variant: 'success',
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to generate document.');
    } finally {
      setGenerating(false);
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3 md:p-6">
      <div className="flex max-h-[94vh] w-full max-w-7xl flex-col overflow-hidden rounded-sm border border-[#DDD8D0] bg-[#FAF8F5]">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-[#DDD8D0] bg-white px-5 py-3.5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#D94E28]">
              Official Template Document Generator
            </p>
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Auto-Populate, Preview & Save Shipment Document
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-sm p-1 text-[#77736D] hover:bg-[#F0EDE7] hover:text-[#1A1A1A]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Selector Bar */}
        <div className="grid grid-cols-1 gap-3 border-b border-[#DDD8D0] bg-white px-5 py-3 md:grid-cols-2">
          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
              Target Shipment
            </label>
            <select
              value={selectedShipmentId}
              onChange={(e) => setSelectedShipmentId(e.target.value)}
              className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1A1A1A]"
            >
              {shipments.length === 0 ? (
                <option value="">No shipments available</option>
              ) : (
                shipments.map((s) => (
                  <option key={s.shipment_id} value={s.shipment_id}>
                    {s.shipment_id} — {s.shipment_name} ({s.transport_mode === 'AIR_FREIGHT' ? 'Air' : 'Sea'})
                  </option>
                ))
              )}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
              Permitted Template ({user.role})
            </label>
            {loadingTemplates ? (
              <p className="py-2 text-xs text-[#77736D]">Loading permitted templates...</p>
            ) : templates.length === 0 ? (
              <p className="py-2 text-xs text-[#B42318]">
                No document templates are enabled for your current role ({user.role}).
              </p>
            ) : (
              <select
                value={selectedTemplateId}
                onChange={(e) => setSelectedTemplateId(e.target.value as DocumentTemplateId)}
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1A1A1A]"
              >
                {templates.map((tpl) => (
                  <option key={tpl.template_id} value={tpl.template_id}>
                    {tpl.title} — {tpl.subtitle}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        {/* Draft Notice & Validation Banner */}
        <div className="space-y-2 px-5 pt-3">
          {prefill && (
            <div className="flex items-start gap-2 rounded-sm border border-[#E6C38E] bg-[#FEF6E6] px-3 py-2 text-[11px] text-[#92400E]">
              <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{prefill.draft_disclaimer}</span>
            </div>
          )}
          {liveMissingMandatory.length > 0 && (
            <div className="flex items-start gap-2 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-2 text-xs text-[#B42318]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <span className="font-semibold">Missing mandatory fields (never auto-fabricated): </span>
                <span>{liveMissingMandatory.join(' · ')}</span>
              </div>
            </div>
          )}
          {error && (
            <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-2 text-xs text-[#B42318]">
              {error}
            </div>
          )}
        </div>

        {/* Split Editor + Live Original-Template PDF Preview */}
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-hidden p-5 lg:grid-cols-12">
          {/* Left: Editable Populated Fields */}
          <div className="space-y-4 overflow-y-auto pr-1 lg:col-span-6">
            {loadingPrefill ? (
              <div className="rounded-sm border border-[#DDD8D0] bg-white p-8 text-center text-xs text-[#77736D]">
                Auto-populating fields from shipment, booking, and quotation records...
              </div>
            ) : !prefill ? (
              <div className="rounded-sm border border-[#DDD8D0] bg-white p-8 text-center text-xs text-[#77736D]">
                Select an eligible shipment and template above to populate fields.
              </div>
            ) : (
              <>
                {sections.map((grp) => (
                  <div key={grp.section} className="rounded-sm border border-[#DDD8D0] bg-white p-4 space-y-2.5">
                    <h3 className="border-b border-[#EEEAE2] pb-1.5 text-xs font-semibold uppercase tracking-wider text-[#D94E28]">
                      {grp.section}
                    </h3>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {grp.fields.map((f) => {
                        const val = fieldValues[f.key] ?? '';
                        const isMissing = f.required && !val.trim();
                        const isTextarea =
                          f.key === 'scope_of_work' ||
                          f.key === 'notes_terms' ||
                          f.key === 'exporter_shipper' ||
                          f.key === 'consignee' ||
                          f.key === 'buyer_importer' ||
                          f.key === 'notify_party' ||
                          f.key === 'amount_in_words';
                        return (
                          <div key={f.key} className={isTextarea ? 'sm:col-span-2' : ''}>
                            <label className="mb-1 flex items-center justify-between text-[11px] font-medium text-[#1A1A1A]">
                              <span>
                                {f.label}
                                {f.required && <span className="ml-0.5 text-[#D94E28]">*</span>}
                              </span>
                              {isMissing && (
                                <span className="text-[10px] font-semibold text-[#B42318]">Required</span>
                              )}
                            </label>
                            {isTextarea ? (
                              <textarea
                                rows={2}
                                value={val}
                                onChange={(e) => handleFieldChange(f.key, e.target.value)}
                                placeholder={f.source_hint}
                                className={`w-full rounded-sm border px-2.5 py-1.5 text-xs focus:outline-none ${
                                  isMissing
                                    ? 'border-[#D94E28] bg-[#FFF8F6]'
                                    : 'border-[#DDD8D0] bg-[#FAF8F5] focus:border-[#1A1A1A] focus:bg-white'
                                }`}
                              />
                            ) : (
                              <input
                                type="text"
                                value={val}
                                onChange={(e) => handleFieldChange(f.key, e.target.value)}
                                placeholder={f.source_hint}
                                className={`w-full rounded-sm border px-2.5 py-1.5 text-xs focus:outline-none ${
                                  isMissing
                                    ? 'border-[#D94E28] bg-[#FFF8F6]'
                                    : 'border-[#DDD8D0] bg-[#FAF8F5] focus:border-[#1A1A1A] focus:bg-white'
                                }`}
                              />
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}

                {/* Line Items Table Editor */}
                <div className="rounded-sm border border-[#DDD8D0] bg-white p-4 space-y-2.5">
                  <div className="flex items-center justify-between border-b border-[#EEEAE2] pb-1.5">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[#D94E28]">
                      {selectedTemplateId === 'bill_of_lading'
                        ? '7. Order Information Lines'
                        : selectedTemplateId === 'commercial_invoice'
                          ? `Product Line Items (${lineItems.length}${lineItems.length > 7 ? ' — Multi-Page PDF' : ''})`
                          : '6. Itemized Estimate Lines'}
                    </h3>
                    <button
                      type="button"
                      onClick={handleAddLineItem}
                      className="inline-flex items-center gap-1 rounded-sm border border-[#DDD8D0] px-2 py-1 text-[11px] font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
                    >
                      <Plus className="h-3 w-3" /> Add Row
                    </button>
                  </div>
                  <div className="space-y-2">
                    {lineItems.map((item, idx) => (
                      <div key={idx} className="grid grid-cols-12 gap-1.5 rounded-sm border border-[#EEEAE2] bg-[#FAF8F5] p-2">
                        {selectedTemplateId === 'bill_of_lading' ? (
                          <>
                            <input
                              type="text"
                              value={item.container_marks || ''}
                              onChange={(e) => handleLineItemChange(idx, 'container_marks', e.target.value)}
                              placeholder="Container / Marks"
                              className="col-span-3 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.packages || ''}
                              onChange={(e) => handleLineItemChange(idx, 'packages', e.target.value)}
                              placeholder="Pkgs"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.description || ''}
                              onChange={(e) => handleLineItemChange(idx, 'description', e.target.value)}
                              placeholder="Description of Goods"
                              className="col-span-4 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.hs_code || ''}
                              onChange={(e) => handleLineItemChange(idx, 'hs_code', e.target.value)}
                              placeholder="HS"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.gross_weight || ''}
                              onChange={(e) => handleLineItemChange(idx, 'gross_weight', e.target.value)}
                              placeholder="Gross Wt"
                              className="col-span-2 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                          </>
                        ) : selectedTemplateId === 'commercial_invoice' ? (
                          <>
                            <input
                              type="text"
                              value={item.description || ''}
                              onChange={(e) => handleLineItemChange(idx, 'description', e.target.value)}
                              placeholder="Product Description*"
                              className="col-span-3 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.hs_code || ''}
                              onChange={(e) => handleLineItemChange(idx, 'hs_code', e.target.value)}
                              placeholder="HS Code"
                              className="col-span-2 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.qty || ''}
                              onChange={(e) => handleLineItemChange(idx, 'qty', e.target.value)}
                              placeholder="Qty*"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.unit || ''}
                              onChange={(e) => handleLineItemChange(idx, 'unit', e.target.value)}
                              placeholder="Unit"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.net_weight || ''}
                              onChange={(e) => handleLineItemChange(idx, 'net_weight', e.target.value)}
                              placeholder="Net Wt"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.unit_price || ''}
                              onChange={(e) => handleLineItemChange(idx, 'unit_price', e.target.value)}
                              placeholder="Unit Price*"
                              className="col-span-2 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.total_value || ''}
                              onChange={(e) => handleLineItemChange(idx, 'total_value', e.target.value)}
                              placeholder="Total"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                          </>
                        ) : (
                          <>
                            <input
                              type="text"
                              value={item.description || ''}
                              onChange={(e) => handleLineItemChange(idx, 'description', e.target.value)}
                              placeholder="Charge / Line description"
                              className="col-span-4 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.dims_cm || ''}
                              onChange={(e) => handleLineItemChange(idx, 'dims_cm', e.target.value)}
                              placeholder="Dims"
                              className="col-span-2 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.weight || ''}
                              onChange={(e) => handleLineItemChange(idx, 'weight', e.target.value)}
                              placeholder="Weight"
                              className="col-span-2 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.rate_per_kg || ''}
                              onChange={(e) => handleLineItemChange(idx, 'rate_per_kg', e.target.value)}
                              placeholder="Rate"
                              className="col-span-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                            <input
                              type="text"
                              value={item.amount || ''}
                              onChange={(e) => handleLineItemChange(idx, 'amount', e.target.value)}
                              placeholder="Amount*"
                              className="col-span-2 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                            />
                          </>
                        )}
                        <button
                          type="button"
                          onClick={() => handleRemoveLineItem(idx)}
                          className="col-span-1 flex items-center justify-center text-[#77736D] hover:text-[#B42318]"
                          title="Remove row"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                  {invoiceTotals && (
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-[11px] text-[#1A1A1A]">
                      <span>Sub-total: <strong>{invoiceTotals.subtotal.toFixed(2)}</strong></span>
                      <span>Freight: <strong>{invoiceTotals.freight.toFixed(2)}</strong></span>
                      <span>Insurance: <strong>{invoiceTotals.insurance.toFixed(2)}</strong></span>
                      <span className="text-[#D94E28]">
                        Total Invoice ({fieldValues.currency || 'USD'}): <strong>{invoiceTotals.total.toFixed(2)}</strong>
                      </span>
                    </div>
                  )}
                </div>

                {/* Partner Sharing Selector */}
                <div className="rounded-sm border border-[#DDD8D0] bg-white p-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#1A1A1A]">
                    Share with Authorized Shipment Partners
                  </h3>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {SHARE_PARTNER_OPTIONS.map((opt) => {
                      const active = sharedCategories.includes(opt.id);
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => toggleShareCategory(opt.id)}
                          className={`rounded-sm border px-2.5 py-1 text-[11px] font-medium ${
                            active
                              ? 'border-[#D94E28] bg-[#F9EAE3] text-[#D94E28]'
                              : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#4F4B45]'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </>
            )}
          </div>

          {/* Right: Live PDF Template Preview */}
          <div className="flex flex-col overflow-hidden rounded-sm border border-[#DDD8D0] bg-white lg:col-span-6">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] bg-[#FAF8F5] px-4 py-2.5">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1A1A1A]">
                <Eye className="h-3.5 w-3.5 text-[#D94E28]" /> Original Template PDF Preview
              </span>
              {selectedShipmentId && selectedTemplateId && (
                <button
                  type="button"
                  onClick={() =>
                    void refreshPreviewPdf(selectedShipmentId, selectedTemplateId, fieldValues, lineItems)
                  }
                  disabled={renderingPreview}
                  className="inline-flex items-center gap-1 rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#1A1A1A] hover:bg-[#F0EDE7] disabled:opacity-50"
                >
                  <RefreshCw className={`h-3 w-3 ${renderingPreview ? 'animate-spin' : ''}`} />
                  {renderingPreview ? 'Rendering...' : 'Refresh Preview'}
                </button>
              )}
            </div>
            <div className="flex-1 bg-[#EAE6DF]">
              {previewUrl ? (
                <iframe
                  title="Generated Document Preview"
                  src={previewUrl}
                  className="h-full min-h-[460px] w-full border-0"
                />
              ) : (
                <div className="flex h-full min-h-[460px] items-center justify-center p-6 text-xs text-[#77736D]">
                  {renderingPreview
                    ? 'Rendering official template PDF...'
                    : 'Select a shipment and permitted template to preview the PDF.'}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#DDD8D0] bg-white px-5 py-3">
          <p className="text-[11px] text-[#77736D]">
            Saved PDFs enter secure Document Storage with automatic version tracking & status history.
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-sm border border-[#DDD8D0] px-4 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#FAF8F5]"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={generating || !prefill || liveMissingMandatory.length > 0}
              onClick={handleGenerateAndSave}
              className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {generating ? (
                <>
                  <RefreshCw className="h-3.5 w-3.5 animate-spin" /> Generating PDF...
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  <Send className="h-3.5 w-3.5" /> Generate & Save PDF
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
