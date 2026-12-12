import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, Eye, Play, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { DocumentUpload } from '../../components/documents/DocumentUpload';
import { DocumentChecklist } from '../../components/documents/DocumentChecklist';
import { DocumentPreview } from '../../components/documents/DocumentPreview';
import { SearchInput } from '../../components/common/SearchInput';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { DocumentItem } from '../../types';
import { getDocumentDownloadUrlApi, USE_MOCK_DATA } from '../../services/backendApi';
import { downloadTextFile } from '../../utils/formatters';

export const DocumentCentrePage: React.FC = () => {
  const {
    user,
    shipments,
    documents,
    checklists,
    uploadDocument,
    processDocument,
  } = useApp();

  const [search, setSearch] = useState('');
  const [shipmentFilter, setShipmentFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [previewDoc, setPreviewDoc] = useState<DocumentItem | null>(null);

  const filteredDocs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return documents.filter((d) => {
      if (shipmentFilter !== 'all' && d.shipmentId !== shipmentFilter) return false;
      if (statusFilter !== 'all' && d.reviewStatus !== statusFilter) return false;
      if (!q) return true;
      return (
        d.name.toLowerCase().includes(q) ||
        d.type.toLowerCase().includes(q) ||
        d.shipmentRef.toLowerCase().includes(q) ||
        d.uploadedBy.toLowerCase().includes(q)
      );
    });
  }, [documents, search, shipmentFilter, statusFilter]);

  const filteredChecklist = useMemo(() => {
    if (shipmentFilter === 'all') return checklists;
    return checklists.filter((c) => c.shipmentId === shipmentFilter);
  }, [checklists, shipmentFilter]);

  const handleDownload = async (doc: DocumentItem) => {
    if (!USE_MOCK_DATA && doc.backendDocumentId) {
      try {
        const res = await getDocumentDownloadUrlApi(
          doc.backendDocumentId,
          user.id,
          user.role
        );
        window.open(res.download_url, '_blank', 'noopener,noreferrer');
        return;
      } catch {
        // Error toast already surfaced by apiRequest
        return;
      }
    }
    const text = [
      `Document: ${doc.name}`,
      `Type: ${doc.type}`,
      `Shipment: ${doc.shipmentRef}`,
      `Status: ${doc.reviewStatus}`,
      `Uploaded by: ${doc.uploadedBy} (${doc.uploadDate})`,
      '',
      ...doc.extractedFields.map((f) => `${f.label}: ${f.value || '[MISSING]'}`),
    ].join('\n');
    downloadTextFile(`${doc.shipmentRef}_${doc.fileName}.txt`, text);
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Trade Documentation & Verification"
        title="Document Centre"
        description="Upload shipping instruments, verify mandatory checklists, run field extraction, and inspect review status."
      />

      <DocumentUpload shipments={shipments} onUpload={uploadDocument} />

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-12">
        {/* Left: Checklist */}
        <section className="xl:col-span-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-serif text-lg font-semibold text-[#1A1A1A]">
              Document Checklist
            </h2>
            <span className="text-xs text-[#77736D] tabular-nums">
              {filteredChecklist.filter((c) => c.status === 'Verified').length}/
              {filteredChecklist.length} verified
            </span>
          </div>
          {filteredChecklist.length > 0 ? (
            <DocumentChecklist items={filteredChecklist} />
          ) : (
            <EmptyState
              title="No checklist items"
              description="Select another shipment filter to view checklist rules."
            />
          )}
        </section>

        {/* Right: Uploaded Documents Register */}
        <section className="xl:col-span-8 space-y-4">
          <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
            <SearchInput
              value={search}
              onChange={setSearch}
              placeholder="Search document name, type, or uploader..."
              className="w-full sm:max-w-xs"
            />
            <div className="flex flex-wrap items-center gap-2">
              <FilterDropdown
                label="Shipment"
                value={shipmentFilter}
                onChange={setShipmentFilter}
                options={[
                  { label: 'All Shipments', value: 'all' },
                  ...shipments.map((s) => ({ label: s.reference, value: s.id })),
                ]}
              />
              <FilterDropdown
                label="Review"
                value={statusFilter}
                onChange={setStatusFilter}
                options={[
                  { label: 'All', value: 'all' },
                  { label: 'Uploaded', value: 'Uploaded' },
                  { label: 'Extracted', value: 'Extracted' },
                  { label: 'Validated', value: 'Validated' },
                  { label: 'Needs Review', value: 'Needs Review' },
                  { label: 'Approved', value: 'Approved' },
                  { label: 'Rejected', value: 'Rejected' },
                ]}
              />
            </div>
          </div>

          {filteredDocs.length === 0 ? (
            <EmptyState
              title="No documents match"
              description="Adjust your filters or upload a new shipping document above."
            />
          ) : (
            <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
              <table className="w-full min-w-[780px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
                    <th className="px-4 py-3">Document & Type</th>
                    <th className="px-4 py-3">Shipment</th>
                    <th className="px-4 py-3">Uploaded</th>
                    <th className="px-4 py-3">Processing</th>
                    <th className="px-4 py-3">Validation</th>
                    <th className="px-4 py-3">Review Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DDD8D0]">
                  {filteredDocs.map((doc) => (
                    <tr key={doc.id} className="hover:bg-[#FAF8F5] transition-colors">
                      <td className="px-4 py-3.5 max-w-[220px]">
                        <Link
                          to={`/documents/${doc.id}`}
                          className="block font-medium text-[#1A1A1A] hover:text-[#D94E28] truncate"
                        >
                          {doc.name}
                        </Link>
                        <span className="text-xs text-[#77736D]">{doc.type}</span>
                        {(doc.errors.length > 0 || doc.missingFields.length > 0) && (
                          <p className="mt-1 text-[11px] text-[#B42318] truncate">
                            {doc.errors[0] || `Missing: ${doc.missingFields.join(', ')}`}
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-3.5 font-mono text-xs font-medium text-[#1A1A1A]">
                        {doc.shipmentRef}
                      </td>
                      <td className="px-4 py-3.5 text-xs">
                        <p className="text-[#1A1A1A]">{doc.uploadedBy}</p>
                        <p className="text-[11px] text-[#77736D] tabular-nums">
                          {doc.uploadDate}
                        </p>
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={doc.processingStatus} />
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={doc.validationStatus} />
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={doc.reviewStatus} />
                      </td>
                      <td className="px-4 py-3.5 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setPreviewDoc(doc)}
                            title="Preview"
                            className="border border-[#DDD8D0] bg-white p-1.5 text-[#1A1A1A] hover:bg-[#F0EDE7]"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => processDocument(doc.id)}
                            title="Run extraction & validation"
                            className="border border-[#DDD8D0] bg-white p-1.5 text-[#1E5631] hover:bg-[#EEF5F0]"
                          >
                            <Play className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDownload(doc)}
                            title="Download"
                            className="border border-[#DDD8D0] bg-white p-1.5 text-[#1A1A1A] hover:bg-[#F0EDE7]"
                          >
                            <Download className="h-3.5 w-3.5" />
                          </button>
                          <Link
                            to={`/documents/${doc.id}`}
                            className="border border-[#1A1A1A] bg-white px-2.5 py-1 text-xs font-medium text-[#1A1A1A] hover:bg-[#1A1A1A] hover:text-white transition-colors"
                          >
                            Details
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* Inline Preview Modal */}
      {previewDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            onClick={() => setPreviewDoc(null)}
            className="fixed inset-0 bg-[#1A1A1A]/45"
          />
          <div className="relative z-10 max-h-[90vh] w-full max-w-3xl overflow-y-auto border border-[#DDD8D0] bg-[#FAF8F5] p-4">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                Quick Preview — {previewDoc.name}
              </h3>
              <div className="flex items-center gap-3">
                <Link
                  to={`/documents/${previewDoc.id}`}
                  className="text-xs font-medium text-[#D94E28] hover:underline"
                >
                  Open Full Review
                </Link>
                <button
                  type="button"
                  onClick={() => setPreviewDoc(null)}
                  className="text-[#77736D] hover:text-[#1A1A1A]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
            <DocumentPreview
              document={previewDoc}
              shipment={shipments.find((s) => s.id === previewDoc.shipmentId)}
            />
          </div>
        </div>
      )}
    </div>
  );
};
