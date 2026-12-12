import React from 'react';
import { Sparkles } from 'lucide-react';

interface SuggestedQuestionsProps {
  questions: string[];
  disabled?: boolean;
  onSelect: (question: string) => void;
}

export const SuggestedQuestions: React.FC<SuggestedQuestionsProps> = ({
  questions,
  disabled = false,
  onSelect,
}) => {
  return (
    <div className="space-y-2 pt-1">
      <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-[#77736D]">
        <Sparkles className="h-3 w-3 text-[#D94E28]" />
        <span>Suggested Questions</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {questions.map((q) => (
          <button
            key={q}
            type="button"
            disabled={disabled}
            onClick={() => onSelect(q)}
            className="rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1.5 text-left text-xs text-[#1A1A1A] hover:border-[#D94E28] hover:bg-[#FAF8F5] disabled:opacity-50 transition-colors"
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  );
};
