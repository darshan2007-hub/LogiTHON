import React from 'react';
import { PackageOpen } from 'lucide-react';

interface EmptyStateProps {
  title: string;
  description: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title,
  description,
  action,
  icon,
}) => {
  return (
    <div className="flex flex-col items-center justify-center border border-dashed border-[#DDD8D0] bg-[#FAF8F5] px-6 py-12 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center border border-[#DDD8D0] bg-[#F0EDE7] text-[#77736D]">
        {icon ?? <PackageOpen className="h-5 w-5" />}
      </div>
      <h3 className="font-serif text-lg font-medium text-[#1A1A1A]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[#77736D]">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
};
