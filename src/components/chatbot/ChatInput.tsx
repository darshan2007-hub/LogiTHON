import React, { useEffect, useRef, useState } from 'react';
import { Mic, MicOff, SendHorizontal, Workflow } from 'lucide-react';

interface ChatInputProps {
  value: string;
  onChange: (val: string) => void;
  onSend: () => void;
  onVoiceTranscriptSubmit?: (transcript: string) => void;
  voiceMode: boolean;
  onToggleVoiceMode: () => void;
  disabled?: boolean;
  placeholder?: string;
}

interface BrowserSpeechRecognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export const ChatInput: React.FC<ChatInputProps> = ({
  value,
  onChange,
  onSend,
  onVoiceTranscriptSubmit,
  voiceMode,
  onToggleVoiceMode,
  disabled = false,
  placeholder,
}) => {
  const [listening, setListening] = useState(false);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);

  const SpeechRecConstructor =
    typeof window !== 'undefined'
      ? ((window as unknown as Record<string, unknown>).SpeechRecognition ||
          (window as unknown as Record<string, unknown>).webkitSpeechRecognition)
      : undefined;

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
    };
  }, []);

  const handleToggleMic = () => {
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }

    if (!SpeechRecConstructor) {
      // Switch cleanly to voice command mode so user can type or paste speech command
      if (!voiceMode) onToggleVoiceMode();
      return;
    }

    const rec = new (SpeechRecConstructor as new () => BrowserSpeechRecognition)();
    rec.lang = 'en-US';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (event) => {
      const spoken = event.results?.[0]?.[0]?.transcript?.trim();
      setListening(false);
      if (spoken) {
        onChange(spoken);
        onVoiceTranscriptSubmit?.(spoken);
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!disabled && value.trim()) {
        onSend();
      }
    }
  };

  return (
    <div className="border-t border-[#DDD8D0] bg-white p-3">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={onToggleVoiceMode}
          className={`inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-[10px] font-medium transition-colors ${
            voiceMode
              ? 'border-[#D94E28] bg-[#F9EAE3] text-[#D94E28]'
              : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#77736D] hover:text-[#1A1A1A]'
          }`}
          title="Toggle n8n Cloud Voice Command Automation mode"
        >
          <Workflow className="h-3 w-3" />
          <span>{voiceMode ? 'n8n Voice Automation: ON' : 'Gemini Q&A Mode'}</span>
        </button>

        {listening && (
          <span className="text-[10px] font-medium text-[#D94E28] animate-pulse">
            Listening for command...
          </span>
        )}
      </div>

      <div className="flex items-end gap-1.5">
        <button
          type="button"
          disabled={disabled}
          onClick={handleToggleMic}
          title={
            SpeechRecConstructor
              ? listening
                ? 'Stop voice capture'
                : 'Speak logistics voice command'
              : 'Microphone unavailable in this browser — switches to n8n Voice text input'
          }
          aria-label="Voice command microphone"
          className={`inline-flex h-[54px] shrink-0 items-center justify-center rounded-sm border px-3 transition-colors ${
            listening
              ? 'border-[#D94E28] bg-[#D94E28] text-white'
              : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#1A1A1A] hover:border-[#D94E28] hover:text-[#D94E28]'
          }`}
        >
          {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
        </button>

        <textarea
          rows={2}
          maxLength={1500}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            placeholder ??
            (voiceMode
              ? 'Speak or type command: "Check shipment EXP-2026-0418 and notify customer"...'
              : 'Ask about documents, consignees, containers, customs...')
          }
          aria-label="Ask shipment question"
          className="flex-1 resize-none rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1A1A1A] placeholder:text-[#77736D] focus:border-[#D94E28] focus:bg-white focus:outline-none disabled:opacity-60"
        />

        <button
          type="button"
          disabled={disabled || !value.trim()}
          onClick={onSend}
          aria-label="Send message"
          className="inline-flex h-[54px] shrink-0 items-center justify-center rounded-sm bg-[#D94E28] px-3.5 text-white hover:bg-[#BC3E22] disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
        >
          <SendHorizontal className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-1.5 flex items-center justify-between text-[10px] text-[#77736D]">
        <span>Enter to send · Shift+Enter for new line</span>
        <span>{value.length}/1500</span>
      </div>
    </div>
  );
};
