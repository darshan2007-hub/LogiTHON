import React from 'react';
import { Bot } from 'lucide-react';

export const TypingIndicator: React.FC = () => {
  return (
    <div className="flex items-start gap-2.5">
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm border border-[#DDD8D0] bg-white text-[#D94E28]">
        <Bot className="h-3.5 w-3.5" />
      </div>
      <div className="rounded-sm border border-[#DDD8D0] bg-white px-3.5 py-2.5 shadow-2xs">
        <div className="flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#D94E28] [animation-delay:-0.3s]" />
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#D94E28] [animation-delay:-0.15s]" />
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#D94E28]" />
          <span className="ml-1.5 text-[11px] text-[#77736D]">
            Retrieving authorized shipment documents...
          </span>
        </div>
      </div>
    </div>
  );
};
