import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useApp } from '../../context/AppContext';
import { downloadAuthorizedDocument, sendChatMessage } from '../../services/chatbotApi';
import { recoverOrApproveExecution, sendVoiceCommand } from '../../services/automationApi';
import { ChatUiMessage } from '../../types/chatbot';
import { ChatHeader } from './ChatHeader';
import { ChatInput } from './ChatInput';
import { ChatMessage } from './ChatMessage';
import { SuggestedQuestions } from './SuggestedQuestions';
import { TypingIndicator } from './TypingIndicator';

interface ChatbotProps {
  onMinimize: () => void;
  onClose: () => void;
}

const DEFAULT_SUGGESTIONS = [
  'Show all documents for this shipment.',
  'Who is the exporter of this shipment?',
  'Who is receiving this shipment?',
  'Show the last five tracking updates.',
  'Which documents are missing?',
  'What blockers were detected?',
];

function formatTime(): string {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export const Chatbot: React.FC<ChatbotProps> = ({ onMinimize, onClose }) => {
  const { user, shipments, addToast } = useApp();
  const { pathname } = useLocation();

  const routeShipmentRef = useMemo(() => {
    const match = pathname.match(/\/shipments\/([^/]+)/);
    if (!match) return null;
    const found = shipments.find((s) => s.id === match[1] || s.reference === match[1]);
    return found?.reference ?? null;
  }, [pathname, shipments]);

  const [selectedRef, setSelectedRef] = useState<string>(
    routeShipmentRef ?? shipments[0]?.reference ?? ''
  );

  useEffect(() => {
    if (routeShipmentRef) {
      setSelectedRef(routeShipmentRef);
    }
  }, [routeShipmentRef]);

  const scopeKey = `${user.id}::${selectedRef || 'ALL'}`;

  const [messagesByScope, setMessagesByScope] = useState<Record<string, ChatUiMessage[]>>({});
  const [conversationIdByScope, setConversationIdByScope] = useState<Record<string, string>>({});
  const [input, setInput] = useState<string>('');
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [voiceMode, setVoiceMode] = useState<boolean>(false);

  const inFlightRef = useRef<boolean>(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const currentMessages = useMemo<ChatUiMessage[]>(() => {
    const existing = messagesByScope[scopeKey];
    if (existing && existing.length > 0) return existing;
    const scopeText = selectedRef
      ? `shipment ${selectedRef}`
      : 'your authorized shipments';
    return [
      {
        id: `welcome-${scopeKey}`,
        role: 'assistant',
        content: `Hello ${user.name.split(' ')[0]}. I am connected to Gemini & LogiConnect tools for ${scopeText}. Ask about documents, exporters, consignees, containers, customs, or tracking history.`,
        timestamp: formatTime(),
      },
    ];
  }, [messagesByScope, scopeKey, user.name, selectedRef]);

  const hasUserMessages = currentMessages.some((m) => m.role === 'user');

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [currentMessages.length, isLoading]);

  const handleSend = async (questionOverride?: string) => {
    const text = (questionOverride ?? input).trim();
    if (!text || inFlightRef.current || isLoading) return;

    inFlightRef.current = true;
    setIsLoading(true);
    if (!questionOverride) setInput('');

    const userMsg: ChatUiMessage = {
      id: `usr-${Date.now()}`,
      role: 'user',
      content: text,
      timestamp: formatTime(),
    };

    setMessagesByScope((prev) => ({
      ...prev,
      [scopeKey]: [...(prev[scopeKey] ?? currentMessages), userMsg],
    }));

    const selectedShipmentObj = selectedRef
      ? shipments.find((s) => s.reference === selectedRef)
      : undefined;

    try {
      if (voiceMode) {
        const vx = await sendVoiceCommand(
          {
            transcript: text,
            shipment_id: selectedRef || undefined,
            channels: ['in_app', 'gmail', 'whatsapp'],
          },
          user.id,
          user.role
        );
        const voiceReply: ChatUiMessage = {
          id: `vx-${Date.now()}`,
          role: 'assistant',
          content: vx.message,
          timestamp: formatTime(),
          voiceExecution: vx,
          warnings: vx.warnings,
        };
        setMessagesByScope((prev) => ({
          ...prev,
          [scopeKey]: [...(prev[scopeKey] ?? []), voiceReply],
        }));
      } else {
        const response = await sendChatMessage(
          {
            shipment_id: selectedRef || undefined,
            question: text,
            conversation_id: conversationIdByScope[scopeKey],
          },
          user.id,
          user.role,
          selectedShipmentObj
        );

        setConversationIdByScope((prev) => ({
          ...prev,
          [scopeKey]: response.conversation_id,
        }));

        const assistantMsg: ChatUiMessage = {
          id: `ast-${Date.now()}`,
          role: 'assistant',
          content: response.answer,
          timestamp: formatTime(),
          intent: response.intent,
          data: response.data,
          sources: response.sources,
          warnings: response.warnings,
        };

        setMessagesByScope((prev) => ({
          ...prev,
          [scopeKey]: [...(prev[scopeKey] ?? []), assistantMsg],
        }));
      }
    } catch (err) {
      const friendly =
        err instanceof Error
          ? err.message
          : 'Unable to process your question right now. Please try again.';

      const errorMsg: ChatUiMessage = {
        id: `err-${Date.now()}`,
        role: 'assistant',
        content: friendly,
        timestamp: formatTime(),
        isError: true,
      };

      setMessagesByScope((prev) => ({
        ...prev,
        [scopeKey]: [...(prev[scopeKey] ?? []), errorMsg],
      }));
    } finally {
      inFlightRef.current = false;
      setIsLoading(false);
    }
  };

  const handleDownloadDocument = async (downloadUrl: string, filename: string) => {
    try {
      await downloadAuthorizedDocument(downloadUrl, filename, user.id, user.role);
    } catch (err) {
      addToast({
        title: 'Document download failed',
        description: err instanceof Error ? err.message : 'Unable to retrieve document.',
        variant: 'error',
      });
    }
  };

  const handleConfirmVoiceExecution = async (
    executionId: string,
    customerEmail?: string,
    customerPhone?: string
  ) => {
    setIsLoading(true);
    try {
      const vx = await sendVoiceCommand(
        {
          transcript: 'Confirm execution',
          execution_id: executionId,
          confirmed: true,
          customer_email: customerEmail,
          customer_phone: customerPhone,
          channels: ['in_app', 'gmail', 'whatsapp'],
        },
        user.id,
        user.role
      );
      setMessagesByScope((prev) => ({
        ...prev,
        [scopeKey]: [
          ...(prev[scopeKey] ?? []),
          {
            id: `vx-ok-${Date.now()}`,
            role: 'assistant',
            content: vx.message,
            timestamp: formatTime(),
            voiceExecution: vx,
          },
        ],
      }));
    } catch (err) {
      addToast({
        title: 'Voice confirmation failed',
        description: err instanceof Error ? err.message : 'Unable to execute workflow.',
        variant: 'error',
      });
    } finally {
      setIsLoading(false);
    }
  };

  const handleRecoverExecution = async (
    executionId: string,
    decision: { approved: boolean; customer_email?: string; customer_phone?: string; note?: string }
  ) => {
    setIsLoading(true);
    try {
      const rec = await recoverOrApproveExecution(executionId, decision, user.id, user.role);
      setMessagesByScope((prev) => ({
        ...prev,
        [scopeKey]: [
          ...(prev[scopeKey] ?? []),
          {
            id: `rec-${Date.now()}`,
            role: 'assistant',
            content: `Execution ${rec.execution_id} status: ${rec.status} (attempt ${rec.attempt_count}/${rec.max_attempts}).`,
            timestamp: formatTime(),
          },
        ],
      }));
    } catch (err) {
      addToast({
        title: 'Recovery retry failed',
        description: err instanceof Error ? err.message : 'Unable to retry execution.',
        variant: 'error',
      });
    } finally {
      setIsLoading(false);
    }
  };

  const handleClearConversation = () => {
    setMessagesByScope((prev) => {
      const copy = { ...prev };
      delete copy[scopeKey];
      return copy;
    });
    setConversationIdByScope((prev) => {
      const copy = { ...prev };
      delete copy[scopeKey];
      return copy;
    });
  };

  return (
    <div className="flex h-[580px] max-h-[82vh] w-full flex-col overflow-hidden rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] shadow-2xl sm:w-[430px]">
      <ChatHeader
        shipments={shipments}
        selectedShipmentRef={selectedRef}
        onSelectShipment={(ref) => setSelectedRef(ref)}
        onClearConversation={handleClearConversation}
        onMinimize={onMinimize}
        onClose={onClose}
      />

      {/* Scrollable Message Thread */}
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {currentMessages.map((msg) => (
          <ChatMessage
            key={msg.id}
            message={msg}
            onDownloadDocument={handleDownloadDocument}
            onConfirmVoiceExecution={handleConfirmVoiceExecution}
            onRecoverExecution={handleRecoverExecution}
          />
        ))}

        {!hasUserMessages && (
          <SuggestedQuestions
            questions={DEFAULT_SUGGESTIONS}
            disabled={isLoading}
            onSelect={(q) => handleSend(q)}
          />
        )}

        {isLoading && <TypingIndicator />}
        <div ref={bottomRef} />
      </div>

      <ChatInput
        value={input}
        onChange={setInput}
        onSend={() => handleSend()}
        voiceMode={voiceMode}
        onToggleVoiceMode={() => setVoiceMode((v) => !v)}
        onVoiceTranscriptSubmit={(spoken) => {
          setVoiceMode(true);
          handleSend(spoken);
        }}
        disabled={isLoading}
      />
    </div>
  );
};
