import React from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, CircleAlert, Clock } from 'lucide-react';
import { ChecklistItem } from '../../types';
import { ROLE_LABELS } from '../../utils/formatters';
import { StatusBadge } from '../common/StatusBadge';

interface DocumentChecklistProps {
  items: ChecklistItem[];
}

export const DocumentChecklist: React.FC<DocumentChecklistProps> = ({ items }) => {
  return (
    <div className="divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white">
      {items.map((item) => (
        <div
          key={item.id}
          className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm hover:bg-[#FAF8F5] transition-colors"
        >
          <div className="flex items-center gap-3">
            {item.status === 'Verified' ? (
              <CheckCircle2 className="h-4 w-4 text-[#1E5631]" />
            ) : item.status === 'Uploaded' ? (
              <Clock className="h-4 w-4 text-[#9A3412]" />
            ) : (
              <CircleAlert className="h-4 w-4 text-[#B42318]" />
            )}
            <div>
              <p className="font-medium text-[#1A1A1A]">
                {item.documentType}
                {item.mandatory && (
                  <span className="ml-2 text-[10px] font-semibold uppercase tracking-wider text-[#D94E28]">
                    Mandatory
                  </span>
                )}
              </p>
              <p className="text-xs text-[#77736D]">
                Required by {ROLE_LABELS[item.requiredBy]}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <StatusBadge status={item.status} />
            {item.documentId && (
              <Link
                to={`/documents/${item.documentId}`}
                className="text-xs font-medium text-[#1A1A1A] hover:text-[#D94E28] underline underline-offset-2"
              >
                Inspect
              </Link>
            )}
          </div>
        </div>
      ))}
    </div>
  );
};
