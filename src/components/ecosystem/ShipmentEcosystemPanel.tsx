import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  FileCheck2,
  Lock,
  MessageSquare,
  Send,
  ShieldAlert,
  Unlock,
  Upload,
  Users,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import {
  acknowledgeCommunicationApi,
  ECOSYSTEM_DOC_LABELS,
  fetchDocumentEligibilityApi,
  MILESTONE_STAGE_LABELS,
  postCommunicationApi,
  reviewEcosystemDocumentApi,
  updateMilestoneApi,
  uploadEcosystemDocumentApi,
} from '../../services/ecosystemApi';
import {
  EcosystemDocumentType,
  EcosystemShipmentRecord,
  MilestoneDocumentEligibility,
  ProviderCategory,
  SHIPMENT_MILESTONE_STAGES,
  ShipmentMilestoneStage,
} from '../../types';

const PROVIDER_CATEGORY_LABELS: Record<ProviderCategory, string> = {
  freight_forwarder: 'Primary Freight Forwarder',
  customs_broker: 'Customs Broker',
  transporter: 'Transporter',
  shipping_line: 'Shipping Line',
  warehouse: 'Warehouse Provider',
};

interface Props {
  shipmentRef: string;
}

export const ShipmentEcosystemPanel: React.FC<Props> = ({ shipmentRef }) => {
  const { user, ecosystemOverview, refreshEcosystem, addToast } = useApp();
  const [activeTab, setActiveTab] = useState<'milestones' | 'documents' | 'communication'>('milestones');
  const [eligibility, setEligibility] = useState<MilestoneDocumentEligibility[]>([]);
  const [selectedStage, setSelectedStage] = useState<ShipmentMilestoneStage>('BOOKING_CONFIRMED');
  const [milestoneNotes, setMilestoneNotes] = useState('');

  const [uploadDocType, setUploadDocType] = useState<EcosystemDocumentType>('commercial_invoice');
  const [uploadFileName, setUploadFileName] = useState('');
  const [uploadSummary, setUploadSummary] = useState('');

  const [msgType, setMsgType] = useState<'chat' | 'document_query' | 'task_assignment'>('chat');
  const [msgBody, setMsgBody] = useState('');
  const [msgTargetCat, setMsgTargetCat] = useState<ProviderCategory>('freight_forwarder');
  const [busy, setBusy] = useState(false);

  const ecoShipment: EcosystemShipmentRecord | undefined = useMemo(() => {
    const list = ecosystemOverview?.shipments ?? [];
    return list.find((s) => s.shipment_id === shipmentRef) || list[0];
  }, [ecosystemOverview, shipmentRef]);

  const effectiveId = ecoShipment?.shipment_id || shipmentRef;

  const docs = useMemo(
    () => (ecosystemOverview?.documents ?? []).filter((d) => d.shipment_id === effectiveId),
    [ecosystemOverview, effectiveId]
  );

  const messages = useMemo(
    () => (ecosystemOverview?.messages ?? []).filter((m) => m.shipment_id === effectiveId),
    [ecosystemOverview, effectiveId]
  );

  const loadEligibility = useCallback(async () => {
    if (!ecoShipment) return;
    try {
      const items = await fetchDocumentEligibilityApi(user.id, user.role, ecoShipment.shipment_id);
      setEligibility(items);
    } catch {
      setEligibility([]);
    }
  }, [ecoShipment, user.id, user.role]);

  useEffect(() => {
    void loadEligibility();
  }, [loadEligibility]);

  if (!ecoShipment) {
    return null;
  }

  const currentStageIdx = SHIPMENT_MILESTONE_STAGES.indexOf(ecoShipment.current_milestone);

  const handleAdvanceMilestone = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await updateMilestoneApi(user.id, user.role, ecoShipment.shipment_id, selectedStage, milestoneNotes);
      await refreshEcosystem();
      await loadEligibility();
      setMilestoneNotes('');
      addToast({
        title: `Milestone updated to ${selectedStage}`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Milestone update denied',
        description: err instanceof Error ? err.message : 'Your role is not authorized for this stage.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleUploadDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await uploadEcosystemDocumentApi(user.id, user.role, ecoShipment.shipment_id, {
        document_type: uploadDocType,
        file_name: uploadFileName.trim() || `${uploadDocType}_${ecoShipment.shipment_id}.pdf`,
        mime_type: 'application/pdf',
        file_size_bytes: 48200,
        summary: uploadSummary.trim() || `${ECOSYSTEM_DOC_LABELS[uploadDocType]} uploaded`,
      });
      await refreshEcosystem();
      setUploadFileName('');
      setUploadSummary('');
      addToast({
        title: `${ECOSYSTEM_DOC_LABELS[uploadDocType]} uploaded`,
        variant: 'success',
      });
    } catch (err) {
      addToast({
        title: 'Document upload blocked',
        description: err instanceof Error ? err.message : 'Check milestone eligibility.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleReviewDoc = async (docId: string, status: 'APPROVED' | 'REJECTED') => {
    setBusy(true);
    try {
      await reviewEcosystemDocumentApi(
        user.id,
        user.role,
        docId,
        status,
        status === 'APPROVED' ? 'Verified in workspace' : 'Correction requested'
      );
      await refreshEcosystem();
      addToast({ title: `Document marked ${status}`, variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Review update failed',
        description: err instanceof Error ? err.message : 'Permission check failed.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!msgBody.trim()) return;
    setBusy(true);
    try {
      await postCommunicationApi(user.id, user.role, ecoShipment.shipment_id, {
        message_type: msgType,
        body: msgBody.trim(),
        target_provider_category: msgTargetCat,
        task_title: msgType === 'task_assignment' ? 'Assigned Workspace Action' : undefined,
      });
      await refreshEcosystem();
      setMsgBody('');
      addToast({ title: 'Message posted to shipment workspace', variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Failed to post message',
        description: err instanceof Error ? err.message : 'Try again.',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleAcknowledge = async (messageId: string) => {
    setBusy(true);
    try {
      await acknowledgeCommunicationApi(user.id, user.role, messageId);
      await refreshEcosystem();
      addToast({ title: 'Task / query acknowledged', variant: 'success' });
    } catch (err) {
      addToast({
        title: 'Acknowledgement failed',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-sm border border-[#DDD8D0] bg-white p-5 space-y-5">
      <div className="flex flex-col gap-3 border-b border-[#EEEAE2] pb-4 md:flex-row md:items-center md:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
            Multi-Provider Collaboration · {ecoShipment.shipment_id}
          </p>
          <h2 className="mt-1 font-serif text-xl font-semibold text-[#1A1A1A]">
            Assigned Providers, 19 Milestones & Document Connectivity
          </h2>
        </div>

        <div className="flex flex-wrap gap-2">
          {(
            [
              { id: 'milestones', label: '19 Milestones & Providers' },
              { id: 'documents', label: '14 Doc Types & Eligibility' },
              { id: 'communication', label: `Shipment Chat (${messages.length})` },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id)}
              className={`rounded-sm border px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === t.id
                  ? 'border-[#1A1A1A] bg-[#1A1A1A] text-white'
                  : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#4F4B45]'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* Assigned Providers Strip */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
        {(Object.keys(PROVIDER_CATEGORY_LABELS) as ProviderCategory[]).map((cat) => {
          const slot = ecoShipment.assigned_providers?.[cat];
          return (
            <div key={cat} className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3 text-xs">
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
                {PROVIDER_CATEGORY_LABELS[cat]}
              </p>
              {slot ? (
                <p className="mt-1 font-medium text-[#1A1A1A]">{slot.company_name}</p>
              ) : (
                <div className="mt-1 flex items-center justify-between">
                  <span className="text-[#77736D]">Unassigned</span>
                  {user.role === 'exporter' && (
                    <Link to="/providers" className="text-[11px] font-medium text-[#D94E28] hover:underline">
                      Assign →
                    </Link>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {activeTab === 'milestones' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8 space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {SHIPMENT_MILESTONE_STAGES.map((stage, idx) => {
                const done = idx < currentStageIdx;
                const active = idx === currentStageIdx;
                return (
                  <span
                    key={stage}
                    className={`rounded-sm border px-2 py-1 text-[11px] ${
                      active
                        ? 'border-[#D94E28] bg-[#F9EAE3] font-semibold text-[#9A3316]'
                        : done
                          ? 'border-[#B7DBC6] bg-[#EBF5EF] text-[#28734D]'
                          : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#77736D]'
                    }`}
                  >
                    {MILESTONE_STAGE_LABELS[stage]}
                  </span>
                );
              })}
            </div>

            <div className="mt-4 space-y-2">
              <p className="text-xs font-semibold text-[#1A1A1A]">Milestone Attribution History</p>
              {ecoShipment.milestone_history.map((m, idx) => (
                <div key={`${m.stage}-${idx}`} className="flex items-start justify-between border-b border-[#EEEAE2] py-2 text-xs">
                  <div>
                    <span className="font-semibold text-[#1A1A1A]">{m.stage}</span>
                    <span className="text-[#77736D]"> · {m.responsible_provider_name} ({m.responsible_role})</span>
                    {m.notes && <p className="text-[#4F4B45] mt-0.5">{m.notes}</p>}
                  </div>
                  <span className="text-[11px] text-[#77736D] shrink-0">
                    {m.updated_at.slice(0, 16).replace('T', ' ')}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <form onSubmit={handleAdvanceMilestone} className="lg:col-span-4 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-4 space-y-3 h-fit">
            <div className="flex items-center gap-2 text-xs font-semibold text-[#1A1A1A]">
              <Users className="h-4 w-4 text-[#D94E28]" />
              Update Authorized Milestone
            </div>
            <select
              value={selectedStage}
              onChange={(e) => setSelectedStage(e.target.value as ShipmentMilestoneStage)}
              className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-2 text-xs"
            >
              {SHIPMENT_MILESTONE_STAGES.map((st) => (
                <option key={st} value={st}>
                  {MILESTONE_STAGE_LABELS[st]}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={milestoneNotes}
              onChange={(e) => setMilestoneNotes(e.target.value)}
              placeholder="Milestone update note..."
              className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-sm bg-[#D94E28] px-3 py-2 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
            >
              Update Shipment Milestone
            </button>
            <p className="text-[11px] text-[#77736D]">
              Enforces server-side RBAC: only the stakeholder responsible for each stage can transition it.
            </p>
          </form>
        </div>
      )}

      {activeTab === 'documents' && (
        <div className="space-y-5">
          <div className="rounded-sm border border-[#F2CFC4] bg-[#F9EAE3]/60 px-3.5 py-2.5 text-xs text-[#7A2A12] flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 text-[#D94E28]" />
            <span>
              Official government & carrier filings (Shipping Bill, LEO, Bill of Lading, Certificate of Origin) are issued by authorized authorities and carriers. LogiConnect securely stores, tracks status, and shares authorized uploads.
            </span>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-7 space-y-2">
              <p className="text-xs font-semibold text-[#1A1A1A]">
                Private Role-Isolated Documents ({docs.length})
              </p>
              {docs.map((doc) => (
                <div key={doc.document_id} className="rounded-sm border border-[#DDD8D0] p-3 text-xs flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <FileCheck2 className="h-3.5 w-3.5 text-[#D94E28]" />
                      <span className="font-semibold text-[#1A1A1A]">{doc.file_name}</span>
                      <span className="rounded-sm bg-[#F0EDE7] px-1.5 py-0.5 text-[10px]">
                        v{doc.version}
                      </span>
                      <span className="rounded-sm bg-[#EDF3FC] px-1.5 py-0.5 text-[10px] font-medium text-[#1D4ED8]">
                        {doc.status}
                      </span>
                    </div>
                    <p className="mt-1 text-[#4F4B45]">{doc.summary}</p>
                    <p className="mt-0.5 text-[11px] text-[#77736D]">
                      Uploaded by {doc.uploaded_by_name} ({doc.uploaded_by_role})
                    </p>
                  </div>

                  {user.role !== 'transporter' && user.role !== 'warehouse' && doc.status !== 'SUPERSEDED' && (
                    <div className="flex gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => void handleReviewDoc(doc.document_id, 'APPROVED')}
                        className="rounded-sm border border-[#28734D] px-2 py-1 text-[11px] text-[#28734D] hover:bg-[#EBF5EF]"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleReviewDoc(doc.document_id, 'REJECTED')}
                        className="rounded-sm border border-[#C44835] px-2 py-1 text-[11px] text-[#C44835] hover:bg-[#FDF0ED]"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>

            <div className="lg:col-span-5 space-y-4">
              <form onSubmit={handleUploadDoc} className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-4 space-y-3">
                <p className="text-xs font-semibold text-[#1A1A1A] flex items-center gap-1.5">
                  <Upload className="h-3.5 w-3.5 text-[#D94E28]" />
                  Upload Milestone-Eligible Document
                </p>
                <select
                  value={uploadDocType}
                  onChange={(e) => setUploadDocType(e.target.value as EcosystemDocumentType)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-2 text-xs"
                >
                  {(Object.keys(ECOSYSTEM_DOC_LABELS) as EcosystemDocumentType[]).map((dt) => (
                    <option key={dt} value={dt}>
                      {ECOSYSTEM_DOC_LABELS[dt]}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={uploadFileName}
                  onChange={(e) => setUploadFileName(e.target.value)}
                  placeholder="Filename (e.g. VGM_0418_signed.pdf)"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-2 text-xs"
                />
                <input
                  type="text"
                  value={uploadSummary}
                  onChange={(e) => setUploadSummary(e.target.value)}
                  placeholder="Summary or reference number"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-2 text-xs"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full rounded-sm bg-[#D94E28] px-3 py-2 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
                >
                  Upload Version
                </button>
              </form>

              <div className="max-h-56 overflow-y-auto rounded-sm border border-[#DDD8D0] p-3 space-y-1.5">
                <p className="text-xs font-semibold text-[#1A1A1A]">Milestone Document Eligibility</p>
                {eligibility.map((item) => (
                  <div key={item.document_type} className="flex items-center justify-between text-[11px] py-1 border-b border-[#EEEAE2] last:border-none">
                    <span className="flex items-center gap-1.5">
                      {item.eligible ? (
                        <Unlock className="h-3 w-3 text-[#28734D]" />
                      ) : (
                        <Lock className="h-3 w-3 text-[#77736D]" />
                      )}
                      {item.label}
                    </span>
                    <span className={item.eligible ? 'text-[#28734D] font-medium' : 'text-[#77736D]'}>
                      {item.eligible ? 'Unlocked' : item.required_stage}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'communication' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7 space-y-2.5 max-h-80 overflow-y-auto pr-1">
            {messages.length === 0 ? (
              <p className="text-xs text-[#77736D] py-6 text-center">
                No shipment communication messages yet.
              </p>
            ) : (
              messages.map((m) => (
                <div key={m.message_id} className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#1A1A1A]">
                      {m.sender_name} ({m.sender_role})
                    </span>
                    <span className="rounded-sm bg-white border border-[#DDD8D0] px-1.5 py-0.5 text-[10px] capitalize">
                      {m.message_type.replace('_', ' ')}
                    </span>
                  </div>
                  <p className="mt-1.5 text-[#4F4B45]">{m.body}</p>
                  <div className="mt-2 flex items-center justify-between">
                    <span className="text-[11px] text-[#77736D]">
                      {m.created_at.slice(0, 16).replace('T', ' ')}
                    </span>
                    {m.acknowledged ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#28734D]">
                        <CheckCircle2 className="h-3 w-3" /> Acknowledged
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => void handleAcknowledge(m.message_id)}
                        className="rounded-sm border border-[#DDD8D0] bg-white px-2 py-0.5 text-[11px] hover:bg-[#F0EDE7]"
                      >
                        Acknowledge
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleSendMessage} className="lg:col-span-5 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] p-4 space-y-3 h-fit">
            <div className="flex items-center gap-2 text-xs font-semibold text-[#1A1A1A]">
              <MessageSquare className="h-4 w-4 text-[#D94E28]" />
              Post Query or Task Assignment
            </div>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={msgType}
                onChange={(e) =>
                  setMsgType(e.target.value as 'chat' | 'document_query' | 'task_assignment')
                }
                className="rounded-sm border border-[#DDD8D0] bg-white px-2 py-1.5 text-xs"
              >
                <option value="chat">Shipment Chat</option>
                <option value="document_query">Document Query</option>
                <option value="task_assignment">Assign Task</option>
              </select>
              <select
                value={msgTargetCat}
                onChange={(e) => setMsgTargetCat(e.target.value as ProviderCategory)}
                className="rounded-sm border border-[#DDD8D0] bg-white px-2 py-1.5 text-xs"
              >
                <option value="freight_forwarder">To Forwarder</option>
                <option value="customs_broker">To Customs Broker</option>
                <option value="transporter">To Transporter</option>
                <option value="shipping_line">To Shipping Line</option>
                <option value="warehouse">To Warehouse</option>
              </select>
            </div>
            <textarea
              rows={3}
              required
              value={msgBody}
              onChange={(e) => setMsgBody(e.target.value)}
              placeholder="Write a shipment message, document query, or handoff instruction..."
              className="w-full rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-[#D94E28] px-3 py-2 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              Send Message
            </button>
          </form>
        </div>
      )}
    </section>
  );
};
