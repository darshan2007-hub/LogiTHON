import React, { useState, useEffect, useRef } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Download,
  History,
  Save,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { DocumentPreview } from '../../components/documents/DocumentPreview';
import { StatusBadge } from '../../components/common/StatusBadge';
import { ConfirmationModal } from '../../components/common/ConfirmationModal';
import { EmptyState } from '../../components/common/EmptyState';
import {
  BackendDocumentMetadata,
  fetchDocumentVersionHistoryApi,
  getDocumentDownloadUrlApi,
  USE_MOCK_DATA,
} from '../../services/backendApi';
import { DocumentStatus, ExtractedField } from '../../types';
import { fetchDocumentDownloadBlobApi } from '../../services/ecosystemApi';
import { downloadTextFile } from '../../utils/formatters';
import { canReviewDocuments } from '../../utils/permissions';

const ALL_DOC_STATUSES: DocumentStatus[] = [
  'Uploaded',
  'Processing',
  'Extracted',
  'Validated',
  'Needs Review',
  'Approved',
  'Rejected',
];

export const DocumentReviewPage: React.FC = () => {
  const { docId } = useParams<{ docId: string }>();
  const navigate = useNavigate();
  const {
    user,
    documents,
    shipments,
    updateDocumentFields,
    updateDocumentStatus,
    uploadCorrectedDocumentVersion,
  } = useApp();
  const canApproveOrReject = canReviewDocuments(user.role);

  const doc = documents.find((d) => d.id === docId) ?? documents[0];
  const shipment = doc
    ? shipments.find((s) => s.id === doc.shipmentId)
    : undefined;

  const [editableFields, setEditableFields] = useState<ExtractedField[]>(
    doc?.extractedFields ?? []
  );
  const [reviewerNotes, setReviewerNotes] = useState(doc?.reviewerNotes ?? '');
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [correctionModalOpen, setCorrectionModalOpen] = useState(false);
  const [correctionReason, setCorrectionReason] = useState('');
  const [missingInfo, setMissingInfo] = useState('');
  const [correctionInstructions, setCorrectionInstructions] = useState('');
  const [uploadingVersion, setUploadingVersion] = useState(false);
  const [backendVersions, setBackendVersions] = useState<BackendDocumentMetadata[]>([]);
  const versionInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (doc) {
      setEditableFields(doc.extractedFields);
      setReviewerNotes(doc.reviewerNotes ?? '');
    }
  }, [doc]);

  useEffect(() => {
    let active = true;
    if (!USE_MOCK_DATA && doc?.backendDocumentId) {
      fetchDocumentVersionHistoryApi(doc.backendDocumentId, user.id, user.role)
        .then((res) => {
          if (active) setBackendVersions(res.versions);
        })
        .catch(() => {
          if (active) setBackendVersions([]);
        });
    } else {
      setBackendVersions([]);
    }
    return () => {
      active = false;
    };
  }, [doc?.backendDocumentId, user.id, user.role]);

  if (!doc) {
    return (
      <EmptyState
        title="Document not found"
        description="Select a document from the Document Centre to inspect document details."
        action={
          <Link
            to="/documents"
            className="rounded-sm bg-[#1A1A1A] px-4 py-2 text-xs font-medium text-white"
          >
            Back to Document Centre
          </Link>
        }
      />
    );
  }

  const handleFieldChange = (index: number, value: string) => {
    setEditableFields((prev) =>
      prev.map((item, idx) =>
        idx === index
          ? {
              ...item,
              value,
              status: value.trim() ? 'matched' : 'missing',
            }
          : item
      )
    );
  };

  const handleDownload = async () => {
    try {
      const { blob, filename } = await fetchDocumentDownloadBlobApi(
        user.id,
        user.role,
        doc.id,
        false
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename || doc.fileName;
      link.click();
      URL.revokeObjectURL(url);
    } catch {
      const content = [
        `Document: ${doc.name} (${doc.type})`,
        `Shipment: ${doc.shipmentRef}`,
        `Status: ${doc.reviewStatus}`,
        `Reviewer Notes: ${reviewerNotes}`,
        '',
        ...editableFields.map((f) => `${f.label}: ${f.value || '[MISSING]'}`),
      ].join('\n');
      downloadTextFile(`${doc.shipmentRef}_${doc.type.replace(/\s+/g, '_')}_verified.txt`, content);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link
          to="/documents"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#77736D] hover:text-[#1A1A1A]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Document Centre
        </Link>
      </div>

      <PageHeader
        eyebrow={`${doc.shipmentRef} · ${doc.type}`}
        title={doc.name}
        description={`Uploaded by ${doc.uploadedBy} on ${doc.uploadDate} · File ${doc.fileName} (${doc.fileSize})`}
        actions={
          <>
            <StatusBadge status={doc.reviewStatus} size="md" />
            <input
              ref={versionInputRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt,.xlsx,.docx"
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                setUploadingVersion(true);
                try {
                  const created = await uploadCorrectedDocumentVersion(doc.id, file);
                  if (created) {
                    navigate(`/documents/${created.id}`);
                  }
                } finally {
                  setUploadingVersion(false);
                  if (versionInputRef.current) versionInputRef.current.value = '';
                }
              }}
            />
            <button
              type="button"
              disabled={uploadingVersion}
              onClick={() => versionInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#BD411F] disabled:opacity-60"
            >
              <UploadCloud className="h-3.5 w-3.5" />
              {uploadingVersion ? 'Uploading Version...' : 'Upload corrected version'}
            </button>
            <button
              type="button"
              onClick={handleDownload}
              className="inline-flex items-center gap-1.5 rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
            >
              <Download className="h-3.5 w-3.5" />
              Download
            </button>
          </>
        }
      />

      {/* Split Layout: Left Preview, Right Extracted & Validation Review */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-6">
          <DocumentPreview document={{ ...doc, extractedFields: editableFields }} shipment={shipment} />
        </div>

        <div className="xl:col-span-6 space-y-5">
          {/* Validation & Missing Field Banner */}
          {(doc.errors.length > 0 || doc.missingFields.length > 0) && (
            <div className="border border-[#EBBAB0] bg-[#FDF0ED] p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#B42318]">
                <AlertTriangle className="h-4 w-4" />
                Validation Indicators
              </div>
              {doc.errors.map((err) => (
                <p key={err} className="text-xs text-[#991B1B]">
                  • Error: {err}
                </p>
              ))}
              {doc.missingFields.map((m) => (
                <p key={m} className="text-xs text-[#9A3412]">
                  • Missing field: {m}
                </p>
              ))}
            </div>
          )}

          {/* Editable Document Details */}
          <section className="border border-[#DDD8D0] bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DDD8D0] pb-3">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
                  Document Details · v{doc.version ?? 1}
                </p>
                <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                  Verify & Edit Document Details
                </h2>
              </div>
              {canApproveOrReject ? (
                <select
                  aria-label="Document status"
                  value={doc.reviewStatus}
                  onChange={(e) =>
                    updateDocumentStatus(
                      doc.id,
                      e.target.value as DocumentStatus,
                      reviewerNotes
                    )
                  }
                  className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-1.5 text-xs font-medium text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                >
                  {ALL_DOC_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      Status: {st}
                    </option>
                  ))}
                </select>
              ) : (
                <StatusBadge status={doc.reviewStatus} />
              )}
            </div>

            <div className="space-y-3">
              {editableFields.map((field, index) => (
                <div
                  key={field.key}
                  className={`border p-3 ${
                    field.status === 'missing'
                      ? 'border-[#EBBAB0] bg-[#FDF0ED]/50'
                      : field.status === 'warning'
                        ? 'border-[#E7D39F] bg-[#FEF9EC]/60'
                        : 'border-[#DDD8D0] bg-[#FAF8F5]'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-xs font-medium text-[#1A1A1A]">
                      {field.label}
                    </label>
                    <span className="text-[10px] tabular-nums text-[#77736D]">
                      {field.confidence > 0
                        ? `Confidence ${field.confidence}%`
                        : 'Missing in source'}
                    </span>
                  </div>
                  <input
                    type="text"
                    value={field.value}
                    onChange={(e) => handleFieldChange(index, e.target.value)}
                    placeholder={`Enter ${field.label}`}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                  {field.note && (
                    <p className="mt-1 text-[11px] text-[#9A3412]">{field.note}</p>
                  )}
                </div>
              ))}
            </div>

            <div>
              <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                Reviewer Notes & Compliance Remarks
              </label>
              <textarea
                rows={2}
                value={reviewerNotes}
                onChange={(e) => setReviewerNotes(e.target.value)}
                placeholder="Record discrepancy notes or customs clearance conditions..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>

            {/* Review & Correction Actions */}
            <div className="flex flex-wrap items-center justify-between gap-2.5 border-t border-[#DDD8D0] pt-4">
              <button
                type="button"
                onClick={() =>
                  updateDocumentFields(doc.id, editableFields, reviewerNotes)
                }
                className="inline-flex items-center gap-1.5 rounded-sm border border-[#1A1A1A] bg-white px-3.5 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
              >
                <Save className="h-3.5 w-3.5" />
                Save Corrections
              </button>

              {canApproveOrReject && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setRejectModalOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3.5 py-2 text-xs font-medium text-[#B42318] hover:bg-[#f9e1dc]"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Reject
                  </button>
                  <button
                    type="button"
                    onClick={() => setCorrectionModalOpen(true)}
                    className="rounded-sm border border-[#E7D39F] bg-[#FEF9EC] px-3.5 py-2 text-xs font-medium text-[#92400E] hover:bg-[#faefc9]"
                  >
                    Request Correction
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      updateDocumentFields(doc.id, editableFields, reviewerNotes);
                      updateDocumentStatus(doc.id, 'Approved', reviewerNotes);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-sm bg-[#1E5631] px-4 py-2 text-xs font-medium text-white hover:bg-[#174427]"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Approve Document
                  </button>
                </div>
              )}
            </div>
          </section>

          {/* Version History */}
          <section className="border border-[#DDD8D0] bg-white p-5 space-y-3">
            <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-2.5">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-[#77736D]" />
                <h3 className="font-serif text-base font-semibold text-[#1A1A1A]">
                  Version History
                </h3>
              </div>
              <span className="text-xs text-[#77736D] tabular-nums">
                Current: v{doc.version ?? 1}
              </span>
            </div>
            <div className="divide-y divide-[#DDD8D0]">
              {(backendVersions.length > 0
                ? backendVersions.map((v) => ({
                    id: v.document_id,
                    version: v.version ?? 1,
                    fileName: v.original_filename,
                    uploadedBy: v.uploaded_by ?? doc.uploadedBy,
                    uploadDate: (v.upload_timestamp ?? '').slice(0, 10) || doc.uploadDate,
                    status: v.processing_status,
                    linkedDocId: documents.find((d) => d.backendDocumentId === v.document_id)?.id,
                  }))
                : documents
                    .filter((d) => {
                      const group = doc.versionGroupId ?? doc.id;
                      return (d.versionGroupId ?? d.id) === group || d.id === doc.id;
                    })
                    .sort((a, b) => (b.version ?? 1) - (a.version ?? 1))
                    .map((d) => ({
                      id: d.id,
                      version: d.version ?? 1,
                      fileName: d.fileName,
                      uploadedBy: d.uploadedBy,
                      uploadDate: d.uploadDate,
                      status: d.reviewStatus,
                      linkedDocId: d.id,
                    }))
              ).map((ver) => (
                <div
                  key={ver.id}
                  className="flex items-center justify-between gap-3 py-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <p className="font-medium text-[#1A1A1A] truncate">
                      v{ver.version} · {ver.fileName}
                    </p>
                    <p className="text-[11px] text-[#77736D]">
                      {ver.uploadedBy} · {ver.uploadDate}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <StatusBadge status={ver.status} />
                    {ver.linkedDocId && ver.linkedDocId !== doc.id && (
                      <Link
                        to={`/documents/${ver.linkedDocId}`}
                        className="text-[11px] font-medium text-[#D94E28] hover:underline"
                      >
                        View
                      </Link>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>

      <ConfirmationModal
        open={rejectModalOpen}
        title="Reject Shipping Document?"
        description={`Rejecting ${doc.name} will flag ${doc.shipmentRef}, persist your rejection reason, and notify the document owner for re-submission.`}
        confirmLabel="Confirm Rejection"
        destructive
        onCancel={() => setRejectModalOpen(false)}
        onConfirm={() => {
          void updateDocumentStatus(
            doc.id,
            'Rejected',
            reviewerNotes.trim() || 'Document rejected during compliance review — please re-upload corrected version.'
          );
          setRejectModalOpen(false);
        }}
      />

      {correctionModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-[#1A1A1A]/45"
            onClick={() => setCorrectionModalOpen(false)}
          />
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const combinedNote = [
                `Correction Reason: ${correctionReason}`,
                missingInfo ? `Missing Info: ${missingInfo}` : '',
                correctionInstructions ? `Instructions: ${correctionInstructions}` : '',
              ]
                .filter(Boolean)
                .join(' | ');
              setReviewerNotes(combinedNote);
              updateDocumentStatus(doc.id, 'Needs Review', combinedNote);
              setCorrectionReason('');
              setMissingInfo('');
              setCorrectionInstructions('');
              setCorrectionModalOpen(false);
            }}
            className="relative z-10 w-full max-w-md border border-[#DDD8D0] bg-[#FAF8F5] p-6 space-y-4"
          >
            <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Request Document Correction
            </h3>
            <div>
              <label className="block text-xs font-medium mb-1">Correction Reason</label>
              <input
                type="text"
                required
                value={correctionReason}
                onChange={(e) => setCorrectionReason(e.target.value)}
                placeholder="e.g., HS code or certificate date mismatch"
                className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Missing Information</label>
              <input
                type="text"
                value={missingInfo}
                onChange={(e) => setMissingInfo(e.target.value)}
                placeholder="e.g., Authorized chamber stamp & net weight"
                className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Instructions for Exporter</label>
              <textarea
                rows={3}
                required
                value={correctionInstructions}
                onChange={(e) => setCorrectionInstructions(e.target.value)}
                placeholder="Specify exact corrective steps required prior to clearance..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-white p-2.5 text-xs"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCorrectionModalOpen(false)}
                className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white"
              >
                Submit Request
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
