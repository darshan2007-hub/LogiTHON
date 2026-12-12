import React, { useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  Download,
  FileText,
  Package,
  RefreshCw,
  User,
  Users,
  Workflow,
} from 'lucide-react';
import { ChatUiMessage } from '../../types/chatbot';

interface ChatMessageProps {
  message: ChatUiMessage;
  onDownloadDocument?: (downloadUrl: string, filename: string) => void;
  onConfirmVoiceExecution?: (executionId: string, customerEmail?: string, customerPhone?: string) => void;
  onRecoverExecution?: (
    executionId: string,
    decision: { approved: boolean; customer_email?: string; customer_phone?: string; note?: string }
  ) => void;
}

export const ChatMessage: React.FC<ChatMessageProps> = ({
  message,
  onDownloadDocument,
  onConfirmVoiceExecution,
  onRecoverExecution,
}) => {
  const isUser = message.role === 'user';
  const data = message.data;
  const vx = message.voiceExecution;
  const [fixEmail, setFixEmail] = useState<string>(vx?.parsed.customer_email || '');
  const [fixPhone, setFixPhone] = useState<string>(vx?.parsed.customer_phone || '');

  return (
    <div className={`flex items-start gap-2.5 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}>
      {/* Avatar */}
      <div
        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-sm border text-xs ${
          isUser
            ? 'border-[#D94E28] bg-[#D94E28] text-white'
            : message.isError
              ? 'border-[#C44835]/40 bg-[#C44835]/10 text-[#C44835]'
              : 'border-[#DDD8D0] bg-white text-[#1A1A1A]'
        }`}
      >
        {isUser ? (
          <User className="h-3.5 w-3.5" />
        ) : message.isError ? (
          <AlertCircle className="h-3.5 w-3.5" />
        ) : (
          <Bot className="h-3.5 w-3.5 text-[#D94E28]" />
        )}
      </div>

      {/* Bubble */}
      <div
        className={`max-w-[86%] space-y-2.5 rounded-sm border px-3 py-2.5 text-xs leading-relaxed ${
          isUser
            ? 'border-[#1A1A1A] bg-[#1A1A1A] text-white'
            : message.isError
              ? 'border-[#C44835]/40 bg-red-50 text-[#8B2B1E]'
              : 'border-[#DDD8D0] bg-white text-[#1A1A1A]'
        }`}
      >
        <div className="whitespace-pre-wrap break-words">{message.content}</div>

        {/* Structured Shipment Summary Card */}
        {data?.shipment && (
          <div className="rounded-sm border border-[#E5E1D9] bg-[#FAF8F5] p-2.5 space-y-1 text-[11px]">
            <div className="flex items-center justify-between gap-2 font-semibold text-[#1A1A1A]">
              <span className="inline-flex items-center gap-1">
                <Package className="h-3 w-3 text-[#D94E28]" />
                {data.shipment.shipment_id}
              </span>
              {data.shipment.planning_status && (
                <span className="rounded-sm border border-[#DDD8D0] bg-white px-1.5 py-0.5 text-[10px] uppercase">
                  {data.shipment.planning_status}
                </span>
              )}
            </div>
            {(data.shipment.origin_port || data.shipment.destination_port) && (
              <div className="text-[#57534E]">
                Route: {data.shipment.origin_port || 'Origin'} →{' '}
                {data.shipment.destination_port || 'Destination'}
              </div>
            )}
            {data.shipment.container_number && (
              <div className="text-[#57534E]">
                Container: <strong>{data.shipment.container_number}</strong>
              </div>
            )}
            {data.shipment.expected_delivery_date && (
              <div className="text-[#57534E]">
                Expected Delivery: <strong>{data.shipment.expected_delivery_date}</strong>
              </div>
            )}
          </div>
        )}

        {/* Structured Party Distinction Card */}
        {data?.parties && (
          <div className="rounded-sm border border-[#E5E1D9] bg-[#FAF8F5] p-2.5 space-y-1 text-[11px]">
            <div className="flex items-center gap-1 font-semibold text-[#1A1A1A]">
              <Users className="h-3 w-3 text-[#D94E28]" />
              <span>Verified Logistics Parties</span>
            </div>
            {Object.entries(data.parties.parties).map(([roleKey, entries]) =>
              entries.length > 0 ? (
                <div key={roleKey} className="text-[#57534E]">
                  <span className="font-medium capitalize text-[#1A1A1A]">
                    {roleKey.replace('_', ' ')}:
                  </span>{' '}
                  {entries.map((e) => `${e.value} [${e.source}]`).join('; ')}
                </div>
              ) : null
            )}
          </div>
        )}

        {/* Structured Document Cards with Secure Download */}
        {data?.documents && data.documents.length > 0 && (
          <div className="space-y-1.5 border-t border-[#EAE6DF] pt-2">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-[#77736D]">
              Documents ({data.documents.length})
            </div>
            {data.documents.map((doc) => (
              <div
                key={doc.document_id}
                className="flex items-center justify-between gap-2 rounded-sm border border-[#E5E1D9] bg-[#FAF8F5] px-2.5 py-1.5 text-[11px]"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 font-medium text-[#1A1A1A]">
                    <FileText className="h-3 w-3 shrink-0 text-[#D94E28]" />
                    <span className="truncate">{doc.filename}</span>
                    {doc.version_label && (
                      <span className="rounded-sm bg-stone-200 px-1 text-[9px] text-stone-700">
                        {doc.version_label}
                      </span>
                    )}
                  </div>
                  <div className="text-[10px] text-[#77736D]">
                    {doc.document_type} · {doc.upload_timestamp.slice(0, 10)} ·{' '}
                    {doc.processing_status}
                  </div>
                </div>
                {doc.download_url && onDownloadDocument && (
                  <button
                    type="button"
                    onClick={() => onDownloadDocument(doc.download_url!, doc.filename)}
                    title="Download authorized document"
                    className="inline-flex shrink-0 items-center gap-1 rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[10px] font-medium text-[#1A1A1A] hover:border-[#D94E28] hover:text-[#D94E28] transition-colors"
                  >
                    <Download className="h-2.5 w-2.5" />
                    <span>Open</span>
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Structured Tracking Timeline */}
        {data?.tracking?.events && data.tracking.events.length > 0 && (
          <div className="space-y-1.5 border-t border-[#EAE6DF] pt-2">
            <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-[#77736D]">
              <Clock className="h-3 w-3 text-[#D94E28]" />
              <span>Recorded Tracking Events</span>
            </div>
            {data.tracking.events.slice(0, 5).map((ev, idx) => (
              <div
                key={`${ev.timestamp}-${idx}`}
                className="rounded-sm border border-[#E5E1D9] bg-[#FAF8F5] px-2 py-1 text-[10px] text-[#57534E]"
              >
                <span className="font-mono text-[#1A1A1A]">
                  {ev.timestamp.slice(0, 16).replace('T', ' ')}
                </span>{' '}
                — {ev.description}
              </div>
            ))}
          </div>
        )}

        {/* Structured Blockers */}
        {data?.blockers && data.blockers.length > 0 && (
          <div className="space-y-1 border-t border-[#EAE6DF] pt-2">
            <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-[#C44835]">
              <AlertTriangle className="h-3 w-3" />
              <span>Blockers ({data.blockers.length})</span>
            </div>
            {data.blockers.slice(0, 4).map((b) => (
              <div
                key={b.blocker_id}
                className="rounded-sm border border-red-200 bg-red-50/70 px-2 py-1 text-[10px] text-[#8B2B1E]"
              >
                <strong>[{b.severity.toUpperCase()}]</strong> {b.title} ({b.status})
              </div>
            ))}
          </div>
        )}

        {/* Structured n8n Voice Automation & Recovery Card */}
        {vx && (
          <div className="rounded-sm border border-[#E5E1D9] bg-[#FAF8F5] p-2.5 space-y-2 text-[11px]">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 font-semibold text-[#1A1A1A]">
                <Workflow className="h-3 w-3 text-[#D94E28]" />
                {vx.execution_id}
              </span>
              <span className="rounded-sm border border-[#DDD8D0] bg-white px-1.5 py-0.5 text-[10px] font-medium uppercase">
                {vx.status.replace('_', ' ')}
              </span>
            </div>

            {vx.shipment_snapshot && (
              <div className="text-[10px] text-[#57534E]">
                Shipment: <strong>{vx.shipment_snapshot.shipment_id}</strong> (
                {vx.shipment_snapshot.planning_status}) · Blockers:{' '}
                {vx.shipment_snapshot.active_blockers ?? 0}
              </div>
            )}

            {vx.status === 'pending_approval' && onConfirmVoiceExecution && (
              <div className="space-y-1.5 border-t border-[#EAE6DF] pt-2">
                <div className="text-[10px] font-medium text-[#1A1A1A]">
                  Optional customer recipient (Gmail / WhatsApp):
                </div>
                <div className="grid grid-cols-1 gap-1.5">
                  <input
                    type="email"
                    value={fixEmail}
                    onChange={(e) => setFixEmail(e.target.value)}
                    placeholder="customer@company.com"
                    className="rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                  />
                  <input
                    type="text"
                    value={fixPhone}
                    onChange={(e) => setFixPhone(e.target.value)}
                    placeholder="+4915123456789"
                    className="rounded-sm border border-[#DDD8D0] bg-white px-2 py-1 text-[11px]"
                  />
                </div>
                <button
                  type="button"
                  onClick={() =>
                    onConfirmVoiceExecution(
                      vx.execution_id,
                      fixEmail.trim() || undefined,
                      fixPhone.trim() || undefined
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-sm bg-[#D94E28] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-[#BC3E22]"
                >
                  <CheckCircle2 className="h-3 w-3" />
                  Confirm &amp; Execute n8n Workflow
                </button>
              </div>
            )}

            {vx.error_report && (
              <div className="rounded-sm border border-red-200 bg-red-50/80 p-2 text-[10px] text-[#8B2B1E] space-y-1">
                <div>
                  <strong>[{vx.error_report.category}]</strong> {vx.error_report.summary}
                </div>
                <div>Fix: {vx.error_report.suggested_fix}</div>
                {onRecoverExecution &&
                  (vx.status === 'failed' || vx.status === 'blocked_validation') && (
                    <button
                      type="button"
                      onClick={() =>
                        onRecoverExecution(vx.execution_id, {
                          approved: true,
                          customer_email: fixEmail.trim() || undefined,
                          customer_phone: fixPhone.trim() || undefined,
                          note: 'User retried execution from chatbot.',
                        })
                      }
                      className="mt-1 inline-flex items-center gap-1 rounded-sm border border-[#8B2B1E]/30 bg-white px-2 py-0.5 text-[10px] font-medium text-[#8B2B1E] hover:bg-red-100"
                    >
                      <RefreshCw className="h-2.5 w-2.5" />
                      Retry Safely
                    </button>
                  )}
              </div>
            )}
          </div>
        )}

        {/* Retrieval Warnings */}
        {message.warnings && message.warnings.length > 0 && (
          <div className="rounded-sm border border-amber-300/60 bg-amber-50 px-2 py-1 text-[11px] text-amber-800">
            {message.warnings.map((w, idx) => (
              <div key={idx}>• {w}</div>
            ))}
          </div>
        )}

        {/* Document Citations */}
        {message.sources && message.sources.length > 0 && (
          <div className="border-t border-[#EAE6DF] pt-2">
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[#77736D]">
              Referenced Sources ({message.sources.length})
            </div>
            <div className="flex flex-wrap gap-1.5">
              {message.sources.map((src, idx) => (
                <span
                  key={`${src.document_id}-${src.page ?? 'np'}-${idx}`}
                  title={src.snippet || src.filename}
                  className="inline-flex items-center gap-1 rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2 py-0.5 text-[10px] font-medium text-[#1A1A1A]"
                >
                  <FileText className="h-2.5 w-2.5 text-[#D94E28]" />
                  <span className="truncate max-w-[150px]">{src.filename}</span>
                  {src.page ? <span className="text-[#77736D]">p.{src.page}</span> : null}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Timestamp */}
        <div
          className={`text-[10px] ${
            isUser ? 'text-stone-300 text-right' : 'text-[#77736D]'
          }`}
        >
          {message.timestamp}
        </div>
      </div>
    </div>
  );
};
