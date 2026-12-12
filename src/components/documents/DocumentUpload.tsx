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
    file: File;
  }) => void;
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
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const formatFileSize = (bytes: number): string => {
    const kb = Math.max(1, Math.round(bytes / 1024));
    return kb > 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`;
  };

  const handleFilePick = (file?: File) => {
    if (!file) return;
    setSelectedFile(file);
    setFileError(null);
    if (!docName.trim()) {
      setDocName(file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '));
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!shipmentId) return;
    if (!selectedFile) {
      setFileError('Please select a file before uploading.');
      return;
    }
    setFileError(null);
    onUpload({
      shipmentId,
      name: docName.trim() || `${docType} — ${selectedFile.name}`,
      type: docType,
      fileName: selectedFile.name,
      fileSize: formatFileSize(selectedFile.size),
      file: selectedFile,
    });
    setDocName('');
    setSelectedFile(null);
    if (inputRef.current) {
      inputRef.current.value = '';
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

      {fileError && (
        <p className="text-xs font-medium text-[#B42318]">{fileError}</p>
      )}

      <div className="flex items-center justify-end gap-3">
        <button
          type="submit"
          disabled={!selectedFile}
          className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F] disabled:opacity-50 disabled:cursor-not-allowed active:scale-[0.98] transition-all"
        >
          Upload to Shipment Workspace
        </button>
      </div>
    </form>
  );
};
