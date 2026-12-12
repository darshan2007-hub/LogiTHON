import React from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, X } from 'lucide-react';

interface ConfirmationModalProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export const ConfirmationModal: React.FC<ConfirmationModalProps> = ({
  open,
  title,
  description,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  destructive = false,
  onConfirm,
  onCancel,
}) => {
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onCancel}
            className="fixed inset-0 bg-[#1A1A1A]/40"
          />
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 8 }}
            transition={{ type: 'spring', stiffness: 420, damping: 32 }}
            className="relative z-10 w-full max-w-md border border-[#DDD8D0] bg-[#FAF8F5] p-6"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <div
                  className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center border ${
                    destructive
                      ? 'border-[#EBBAB0] bg-[#FDF0ED] text-[#B42318]'
                      : 'border-[#DDD8D0] bg-[#F0EDE7] text-[#1A1A1A]'
                  }`}
                >
                  <AlertTriangle className="h-4 w-4" />
                </div>
                <div>
                  <h3 className="font-serif text-lg font-semibold text-[#1A1A1A]">
                    {title}
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-[#77736D]">
                    {description}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onCancel}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-6 flex items-center justify-end gap-2.5 border-t border-[#DDD8D0] pt-4">
              <button
                type="button"
                onClick={onCancel}
                className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-sm font-medium text-[#1A1A1A] hover:bg-[#F0EDE7] transition-colors"
              >
                {cancelLabel}
              </button>
              <button
                type="button"
                onClick={onConfirm}
                className={`rounded-sm px-4 py-2 text-sm font-medium text-white transition-transform active:scale-[0.98] ${
                  destructive
                    ? 'bg-[#B42318] hover:bg-[#991B1B]'
                    : 'bg-[#D94E28] hover:bg-[#BD411F]'
                }`}
              >
                {confirmLabel}
              </button>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};
