import React, { useState, useRef } from 'react';
import { UploadCloud, FileText } from 'lucide-react';
import { DocumentItem, Shipment } from '../../types';

interface DocumentUploadProps {
  shipments: Shipment[];
  defaultShipmentId?: string;
  onUpload: (payload: {
    shipmentId: string;
    name: string;
    type: DocumentItem['type'];
    fileName: string;
    fileSize: string;
    file?: File;
  }) => Promise<unknown> | unknown;
}

const DOC_TYPES: DocumentItem['type'][] = [
  'Commercial Invoice',
  'Packing List',
  'Bill of Lading',
  'Certificate of Origin',
  'Customs Declaration',
  'Phytosanitary Certificate',
  'Insurance Policy',
  'VGM Declaration',
  'Transport Receipt',
  'Proof of Delivery',
  'Shipping Instructions',
  'Cargo Manifest',
  'Air Waybill (AWB)',
  'Master Air Waybill (MAWB)',
  'House Air Waybill (HAWB)',
  'Dangerous Goods Declaration',
  'Security Screening Certificate',
  'Air Cargo Acceptance Receipt',
  'Flight Booking Confirmation',
  'Cargo Loading Confirmation',
];

export const DocumentUpload: React.FC<DocumentUploadProps> = ({
  shipments,
  defaultShipmentId,
  onUpload,
}) => {
  const [shipmentId, setShipmentId] = useState(
    defaultShipmentId ?? shipments[0]?.id ?? ''
  );
  const [docType, setDocType] = useState<DocumentItem['type']>('Packing List');
  const [docName, setDocName] = useState('');
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<{
    name: string;
    size: string;
    raw: File;
  } | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const formatFileSize = (bytes: number): string => {
    const kb = Math.max(1, Math.round(bytes / 1024));
    return kb > 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`;
  };

  const handleFilePick = (file?: File) => {
    setUploadError(null);
    if (!file) return;
    const kb = Math.max(1, Math.round(file.size / 1024));
    setSelectedFile({
      name: file.name,
      size: kb > 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`,
      raw: file,
    });
    if (!docName.trim()) {
      setDocName(file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setUploadError(null);
    if (!shipmentId) {
      setUploadError('Select a target shipment before uploading.');
      return;
    }
    if (!selectedFile?.raw) {
      setUploadError('Choose a real file (PDF, DOCX, XLSX, PNG, JPG, or TXT) to upload.');
      return;
    }
    setSubmitting(true);
    try {
      await onUpload({
        shipmentId,
        name: docName.trim() || `${docType} — Uploaded`,
        type: docType,
        fileName: selectedFile.name,
        fileSize: selectedFile.size,
        file: selectedFile.raw,
      });
      setDocName('');
      setSelectedFile(null);
      if (inputRef.current) inputRef.current.value = '';
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Document upload failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="border border-[#DDD8D0] bg-white p-5 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DDD8D0] pb-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#77736D]">
            Upload & Extraction Intake
          </p>
          <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
            Add Shipping Document
          </h3>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div>
          <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
            Shipment
          </label>
          <select
            value={shipmentId}
            onChange={(e) => setShipmentId(e.target.value)}
            className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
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
            Document Type
          </label>
          <select
            value={docType}
            onChange={(e) => setDocType(e.target.value as DocumentItem['type'])}
            className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
          >
            {DOC_TYPES.map((dt) => (
              <option key={dt} value={dt}>
                {dt}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
            Document Title / Reference
          </label>
          <input
            type="text"
            value={docName}
            onChange={(e) => setDocName(e.target.value)}
            placeholder={`e.g. ${docType} #2026-01`}
            className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-sm text-[#1A1A1A] placeholder:text-[#77736D] focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
          />
        </div>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          handleFilePick(e.dataTransfer.files?.[0]);
        }}
        onClick={() => inputRef.current?.click()}
        className={`flex cursor-pointer flex-col items-center justify-center border border-dashed px-6 py-7 text-center transition-colors ${
          dragActive
            ? 'border-[#D94E28] bg-[#FDF4ED]'
            : 'border-[#C8C2B8] bg-[#FAF8F5] hover:border-[#1A1A1A]'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,.txt,.xlsx,.docx"
          className="hidden"
          onChange={(e) => handleFilePick(e.target.files?.[0])}
        />
        {selectedFile ? (
          <div className="flex items-center gap-2.5 text-sm text-[#1A1A1A]">
            <FileText className="h-5 w-5 text-[#D94E28]" />
            <span className="font-medium">{selectedFile.name}</span>
            <span className="text-xs text-[#77736D]">({formatFileSize(selectedFile.size)})</span>
          </div>
        ) : (
          <>
            <UploadCloud className="h-6 w-6 text-[#77736D]" />
            <p className="mt-2 text-sm font-medium text-[#1A1A1A]">
              Drop PDF, scan, or spreadsheet here, or click to browse
            </p>
            <p className="mt-0.5 text-xs text-[#77736D]">
              Supports Commercial Invoices, Packing Lists, B/L, Certificates of Origin, and VGM files
            </p>
          </>
        )}
      </div>

      {uploadError && (
        <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-2 text-xs text-[#B42318]">
          {uploadError}
        </div>
      )}

      <div className="flex items-center justify-end gap-3">
        <button
          type="submit"
          disabled={submitting}
          className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F] active:scale-[0.98] disabled:opacity-50 transition-all"
        >
          {submitting ? 'Uploading binary file...' : 'Upload to Shipment Workspace'}
        </button>
      </div>
    </form>
  );
};
