import React from 'react';

interface LoadingStateProps {
  rows?: number;
  label?: string;
}

export const LoadingState: React.FC<LoadingStateProps> = ({
  rows = 4,
  label = 'Loading operational data...',
}) => {
  return (
    <div className="space-y-3 border border-[#DDD8D0] bg-white p-5">
      <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
        <span className="text-xs font-medium uppercase tracking-wider text-[#77736D]">
          {label}
        </span>
        <span className="h-2 w-2 rounded-full bg-[#D94E28] animate-pulse" />
      </div>
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="flex items-center justify-between gap-4 py-2 border-b border-[#F0EDE7] last:border-b-0"
        >
          <div className="h-3.5 w-1/3 bg-[#F0EDE7] animate-pulse" />
          <div className="h-3.5 w-1/4 bg-[#F0EDE7] animate-pulse" />
          <div className="h-3.5 w-16 bg-[#F0EDE7] animate-pulse" />
        </div>
      ))}
    </div>
  );
};
