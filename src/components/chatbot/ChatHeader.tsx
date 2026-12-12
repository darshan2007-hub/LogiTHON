import React from 'react';
import { Minimize2, RotateCcw, Ship, X } from 'lucide-react';
import { Shipment } from '../../types';

interface ChatHeaderProps {
  shipments: Shipment[];
  selectedShipmentRef: string;
  onSelectShipment: (shipmentRef: string) => void;
  onClearConversation: () => void;
  onMinimize: () => void;
  onClose: () => void;
}

export const ChatHeader: React.FC<ChatHeaderProps> = ({
  shipments,
  selectedShipmentRef,
  onSelectShipment,
  onClearConversation,
  onMinimize,
  onClose,
}) => {
  return (
    <div className="border-b border-[#DDD8D0] bg-[#1A1A1A] px-4 py-3 text-white">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-[#D94E28] text-white">
            <Ship className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold tracking-tight">
              LogiConnect Gemini Assistant
            </h2>
            <p className="text-[11px] text-stone-300 truncate">
              Authorized Logistics Tool-Calling &amp; RAG
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={onClearConversation}
            title="Start new conversation"
            aria-label="Reset conversation"
            className="rounded-sm p-1.5 text-stone-300 hover:bg-white/10 hover:text-white transition-colors"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onMinimize}
            title="Minimize assistant"
            aria-label="Minimize chatbot"
            className="rounded-sm p-1.5 text-stone-300 hover:bg-white/10 hover:text-white transition-colors"
          >
            <Minimize2 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onClose}
            title="Close assistant"
            aria-label="Close chatbot"
            className="rounded-sm p-1.5 text-stone-300 hover:bg-white/10 hover:text-white transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Authorized Shipment Context Selector */}
      <div className="mt-2.5 flex items-center gap-2">
        <label
          htmlFor="chatbot-shipment-select"
          className="text-[10px] font-medium uppercase tracking-wider text-stone-400 shrink-0"
        >
          Scope:
        </label>
        <select
          id="chatbot-shipment-select"
          value={selectedShipmentRef}
          onChange={(e) => onSelectShipment(e.target.value)}
          className="w-full truncate rounded-sm border border-stone-700 bg-stone-900 px-2 py-1 text-xs text-white focus:border-[#D94E28] focus:outline-none"
        >
          <option value="">All Authorized Shipments</option>
          {shipments.map((s) => (
            <option key={s.id} value={s.reference}>
              {s.reference} — {s.name}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
};
