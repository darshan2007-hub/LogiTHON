import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import { useApp } from '../../context/AppContext';

const SEGMENT_LABELS: Record<string, string> = {
  dashboard: 'Dashboard',
  exporter: 'Exporter',
  forwarder: 'Freight Forwarder',
  customs: 'Customs',
  liner: 'Shipping Liner',
  warehouse: 'Warehouse Provider',
  airline: 'Airline Carrier',
  bookings: 'Bookings & Schedules',
  'ground-handler': 'Air Terminal / GHA',
  'ground-handling': 'Airport Ground Handling',
  destination: 'Destination & Consignee',
  operations: 'Operations',
  providers: 'Service Provider Directory',
  'service-requests': 'Digital Service Requests',
  quotations: 'Quotation Comparison',
  shipments: 'Shipments',
  new: 'Create Shipment',
  planning: 'AI Logistics Planning',
  documents: 'Document Centre',
  tasks: 'Tasks Management',
  collaboration: 'Stakeholder Collaboration',
  timeline: 'Activity Timeline',
  alerts: 'Blocker & Alert Centre',
  analytics: 'Workflow & Historical Analytics',
  settings: 'Profile & Settings',
};

export const Breadcrumbs: React.FC = () => {
  const { pathname } = useLocation();
  const { shipments, documents } = useApp();

  const segments = pathname.split('/').filter(Boolean);
  if (segments.length === 0) return null;

  const crumbs = segments.map((seg, idx) => {
    const path = `/${segments.slice(0, idx + 1).join('/')}`;
    let label = SEGMENT_LABELS[seg];

    if (!label && seg.startsWith('shp-')) {
      const shp = shipments.find((s) => s.id === seg);
      label = shp ? shp.reference : seg;
    } else if (!label && seg.startsWith('doc-')) {
      const doc = documents.find((d) => d.id === seg);
      label = doc ? doc.name : seg;
    } else if (!label) {
      label = seg.replace(/[-_]/g, ' ');
    }

    return { label, path, isLast: idx === segments.length - 1 };
  });

  return (
    <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-[#77736D]">
      <Link to="/dashboard" className="hover:text-[#1A1A1A] transition-colors">
        Workspace
      </Link>
      {crumbs.map((c) => (
        <React.Fragment key={c.path}>
          <ChevronRight className="h-3.5 w-3.5 text-[#C8C2B8]" />
          {c.isLast ? (
            <span className="font-medium text-[#1A1A1A] truncate max-w-[220px]">
              {c.label}
            </span>
          ) : (
            <Link to={c.path} className="hover:text-[#1A1A1A] transition-colors">
              {c.label}
            </Link>
          )}
        </React.Fragment>
      ))}
    </nav>
  );
};
