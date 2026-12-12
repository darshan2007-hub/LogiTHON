import React from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckCircle2, Info, AlertTriangle, XCircle, X } from 'lucide-react';
import { useApp } from '../../context/AppContext';

export const ToastNotification: React.FC = () => {
  const { toasts, dismissToast } = useApp();

  return (
    <div className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-full max-w-sm flex-col gap-2.5">
      <AnimatePresence>
        {toasts.map((toast) => {
          const icon =
            toast.variant === 'success' ? (
              <CheckCircle2 className="h-4 w-4 text-[#1E5631]" />
            ) : toast.variant === 'warning' ? (
              <AlertTriangle className="h-4 w-4 text-[#9A3412]" />
            ) : toast.variant === 'error' ? (
              <XCircle className="h-4 w-4 text-[#B42318]" />
            ) : (
              <Info className="h-4 w-4 text-[#1A1A1A]" />
            );

          return (
            <motion.div
              key={toast.id}
              initial={{ opacity: 0, y: 14, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.96 }}
              transition={{ type: 'spring', stiffness: 420, damping: 32 }}
              className="pointer-events-auto flex items-start justify-between gap-3 border border-[#DDD8D0] bg-[#FAF8F5] px-4 py-3 shadow-sm"
            >
              <div className="flex items-start gap-2.5">
                <div className="mt-0.5 shrink-0">{icon}</div>
                <div>
                  <p className="text-sm font-medium text-[#1A1A1A]">{toast.title}</p>
                  {toast.description && (
                    <p className="mt-0.5 text-xs text-[#77736D]">{toast.description}</p>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => dismissToast(toast.id)}
                className="text-[#77736D] hover:text-[#1A1A1A]"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
};
