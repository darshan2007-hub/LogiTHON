import React, { useState } from 'react';
import { Maximize2, MessageSquare, X } from 'lucide-react';
import { Chatbot } from './Chatbot';

export const ChatbotWidget: React.FC = () => {
  const [panelState, setPanelState] = useState<'closed' | 'open' | 'minimized'>('closed');

  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col items-end sm:bottom-6 sm:right-6">
      {panelState === 'open' && (
        <div className="w-[calc(100vw-2rem)] sm:w-auto">
          <Chatbot
            onMinimize={() => setPanelState('minimized')}
            onClose={() => setPanelState('closed')}
          />
        </div>
      )}

      {panelState === 'minimized' && (
        <div className="flex items-center gap-2 rounded-sm border border-[#DDD8D0] bg-[#1A1A1A] px-3.5 py-2 text-xs font-medium text-white shadow-xl">
          <MessageSquare className="h-3.5 w-3.5 text-[#D94E28]" />
          <span>LogiConnect AI Assistant</span>
          <button
            type="button"
            onClick={() => setPanelState('open')}
            aria-label="Restore chatbot"
            className="ml-2 rounded-sm p-1 text-stone-300 hover:bg-white/10 hover:text-white"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setPanelState('closed')}
            aria-label="Close minimized chatbot"
            className="rounded-sm p-1 text-stone-300 hover:bg-white/10 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {panelState === 'closed' && (
        <button
          type="button"
          onClick={() => setPanelState('open')}
          aria-label="Open LogiConnect AI Assistant"
          className="group inline-flex items-center gap-2 rounded-sm border border-[#1A1A1A] bg-[#1A1A1A] px-4 py-2.5 text-xs font-medium text-white shadow-lg hover:bg-[#D94E28] hover:border-[#D94E28] transition-all"
        >
          <MessageSquare className="h-4 w-4 text-[#D94E28] group-hover:text-white transition-colors" />
          <span>AI Shipment Assistant</span>
        </button>
      )}
    </div>
  );
};
