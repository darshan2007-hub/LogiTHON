import React, { useEffect, useState } from 'react';
import { Download, ZoomIn, ZoomOut } from 'lucide-react';
import { DocumentItem, Shipment } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { useApp } from '../../context/AppContext';
import { fetchDocumentDownloadBlobApi } from '../../services/ecosystemApi';
import { downloadTextFile } from '../../utils/formatters';

interface DocumentPreviewProps {
  document: DocumentItem;
  shipment?: Shipment;
}

export const DocumentPreview: React.FC<DocumentPreviewProps> = ({
  document,
  shipment,
}) => {
  const { user, addToast } = useApp();
  const [zoom, setZoom] = useState(100);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [blobMime, setBlobMime] = useState<string>('');
  const [loadingBinary, setLoadingBinary] = useState(false);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    if (!user.id || !document.id) return undefined;
    setLoadingBinary(true);
    fetchDocumentDownloadBlobApi(user.id, user.role, document.id, true)
      .then(({ blob, mimeType }) => {
        if (!active) return;
        createdUrl = URL.createObjectURL(blob);
        setBlobUrl(createdUrl);
        setBlobMime(mimeType);
      })
      .catch(() => {
        if (!active) return;
        setBlobUrl(null);
        setBlobMime('');
      })
      .finally(() => {
        if (active) setLoadingBinary(false);
      });
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [document.id, user.id, user.role]);

  const handleDownload = async () => {
    try {
      const { blob, filename } = await fetchDocumentDownloadBlobApi(
        user.id,
        user.role,
        document.id,
        false
      );
      const url = URL.createObjectURL(blob);
      const link = window.document.createElement('a');
      link.href = url;
      link.download = filename || document.fileName;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      addToast({
        title: 'Binary download unavailable',
        description:
          err instanceof Error
            ? err.message
            : 'Downloading extracted text inspection sheet instead.',
        variant: 'info',
      });
      const content = [
        `LOGICONNECT DOCUMENT EXPORT`,
        `===========================`,
        `Document: ${document.name}`,
        `Type: ${document.type}`,
        `File: ${document.fileName} (${document.fileSize})`,
        `Shipment Reference: ${document.shipmentRef}`,
        `Status: ${document.reviewStatus}`,
        `Uploaded By: ${document.uploadedBy} on ${document.uploadDate}`,
        ``,
        `EXTRACTED FIELDS`,
        ...document.extractedFields.map(
          (f) => `- ${f.label}: ${f.value || '[MISSING]'} (Confidence: ${f.confidence}%)`
        ),
      ].join('\n');
      downloadTextFile(`${document.shipmentRef}_${document.type.replace(/\s+/g, '_')}.txt`, content);
    }
  };

  return (
    <div className="flex flex-col border border-[#DDD8D0] bg-white">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DDD8D0] bg-[#F0EDE7] px-4 py-2.5">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-mono font-semibold text-[#1A1A1A]">{document.fileName}</span>
          <span className="text-[#77736D]">({document.fileSize})</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(80, z - 10))}
            className="border border-[#DDD8D0] bg-white p-1.5 text-[#1A1A1A] hover:bg-[#FAF8F5]"
            aria-label="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="w-11 text-center text-xs tabular-nums text-[#57534E]">
            {zoom}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(130, z + 10))}
            className="border border-[#DDD8D0] bg-white p-1.5 text-[#1A1A1A] hover:bg-[#FAF8F5]"
            aria-label="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={handleDownload}
            className="ml-2 inline-flex items-center gap-1.5 border border-[#1A1A1A] bg-white px-2.5 py-1 text-xs font-medium text-[#1A1A1A] hover:bg-[#1A1A1A] hover:text-white transition-colors"
          >
            <Download className="h-3.5 w-3.5" />
            Download
          </button>
        </div>
      </div>

      {/* Rendered Binary File Preview + Trade Document Inspection Sheet */}
      <div className="overflow-auto bg-[#E8E3DB] p-6 space-y-5">
        {loadingBinary ? (
          <div className="mx-auto max-w-xl border border-[#C8C2B8] bg-white p-4 text-center text-xs text-[#77736D]">
            Loading authentic stored file preview...
          </div>
        ) : blobUrl && blobMime.includes('pdf') ? (
          <div className="mx-auto max-w-xl border border-[#C8C2B8] bg-white">
            <iframe
              src={blobUrl}
              title={document.fileName}
              className="h-[420px] w-full"
            />
          </div>
        ) : blobUrl && blobMime.startsWith('image/') ? (
          <div className="mx-auto max-w-xl border border-[#C8C2B8] bg-white p-3 text-center">
            <img
              src={blobUrl}
              alt={document.fileName}
              className="mx-auto max-h-[420px] object-contain"
            />
          </div>
        ) : null}
        <div
          style={{ transform: `scale(${zoom / 100})`, transformOrigin: 'top center' }}
          className="mx-auto max-w-xl border border-[#C8C2B8] bg-[#FAF8F5] p-7 shadow-sm transition-transform"
        >
          <div className="flex items-start justify-between border-b-2 border-[#1A1A1A] pb-4">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[#77736D]">
                International Trade Instrument
              </p>
              <h3 className="mt-1 font-serif text-xl font-semibold text-[#1A1A1A]">
                {document.type}
              </h3>
              <p className="mt-0.5 font-mono text-xs text-[#57534E]">
                Ref: {document.name}
              </p>
            </div>
            <StatusBadge status={document.reviewStatus} />
          </div>

          <div className="mt-5 grid grid-cols-2 gap-4 border-b border-[#DDD8D0] pb-4 text-xs">
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#77736D]">
                Shipment Corridor
              </p>
              <p className="mt-0.5 font-medium text-[#1A1A1A]">
                {shipment
                  ? `${shipment.originPort} → ${shipment.destinationPort}`
                  : document.shipmentRef}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#77736D]">
                Submitted By
              </p>
              <p className="mt-0.5 font-medium text-[#1A1A1A]">
                {document.uploadedBy} ({document.uploadDate})
              </p>
            </div>
          </div>

          <div className="mt-5 space-y-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
              Declared Line & Header Data
            </p>
            <div className="divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white">
              {document.extractedFields.map((field) => (
                <div
                  key={field.key}
                  className="flex items-center justify-between gap-4 px-3.5 py-2.5 text-xs"
                >
                  <span className="text-[#77736D]">{field.label}</span>
                  <span
                    className={`font-medium text-right ${
                      !field.value
                        ? 'font-mono text-[#B42318]'
                        : field.status === 'warning'
                          ? 'text-[#9A3412]'
                          : 'text-[#1A1A1A]'
                    }`}
                  >
                    {field.value || '[MISSING FIELD]'}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {shipment && (
            <div className="mt-5 border-t border-[#DDD8D0] pt-4 text-[11px] text-[#57534E]">
              <p className="font-semibold text-[#1A1A1A]">Cargo Description</p>
              <p className="mt-1 leading-relaxed">{shipment.cargoDescription}</p>
            </div>
          )}

          <div className="mt-6 flex items-center justify-between border-t border-[#DDD8D0] pt-3 text-[10px] text-[#77736D]">
            <span>LogiConnect Digital Inspection Sheet</span>
            <span>Doc ID: {document.id.toUpperCase()}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
