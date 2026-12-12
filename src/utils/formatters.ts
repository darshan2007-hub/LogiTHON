import { StakeholderRole } from '../types';

export const ROLE_LABELS: Record<StakeholderRole, string> = {
  exporter: 'Exporter',
  freight_forwarder: 'Freight Forwarder',
  transporter: 'Transporter',
  customs: 'Customs Broker',
  shipping_liner: 'Shipping Line',
  warehouse: 'Warehouse Provider',
};

export const ROLE_DESCRIPTIONS: Record<StakeholderRole, string> = {
  exporter:
    'Initiates export shipments, uploads commercial documents, and coordinates handoffs.',
  freight_forwarder:
    'Coordinates routing, freight quotations, port selection, and partner execution.',
  transporter:
    'Executes inland cargo pickup, vehicle dispatch, port gate-in, and delivery updates.',
  customs:
    'Reviews trade documentation, requests corrections, and manages customs clearance.',
  shipping_liner:
    'Manages vessel booking requests, container allocation, sailings, and Bill of Lading.',
  warehouse:
    'Handles cargo receiving, bonded/temperature-controlled storage, release orders, and CFS tally documents.',
};

export function formatWeight(kg: number): string {
  return `${kg.toLocaleString('en-US')} kg`;
}

export function formatVolume(cbm: number): string {
  return `${cbm.toFixed(1)} m³`;
}

export function formatShortDate(dateStr: string): string {
  if (!dateStr) return '—';
  const parsed = new Date(dateStr);
  if (Number.isNaN(parsed.getTime())) return dateStr;
  return parsed.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

export function downloadTextFile(filename: string, content: string): void {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
