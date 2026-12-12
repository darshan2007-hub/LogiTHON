import React, { useEffect, useState } from 'react';

export const ScrollProgress: React.FC = () => {
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    const updateProgress = () => {
      const scrollTop = window.scrollY;
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      if (docHeight <= 0) {
        setProgress(0);
        return;
      }
      setProgress(Math.min(1, Math.max(0, scrollTop / docHeight)));
    };

    updateProgress();
    window.addEventListener('scroll', updateProgress, { passive: true });
    return () => window.removeEventListener('scroll', updateProgress);
  }, []);

  const radius = 16;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference * (1 - progress);
  const percent = Math.round(progress * 100);

  return (
    <div
      className="fixed bottom-5 left-5 sm:bottom-7 sm:left-7 z-40 flex items-center gap-2.5 pointer-events-none select-none mix-blend-difference"
      aria-hidden="true"
    >
      <div className="relative w-10 h-10 flex items-center justify-center">
        <svg className="w-10 h-10 -rotate-90" viewBox="0 0 40 40">
          <circle
            cx="20"
            cy="20"
            r={radius}
            fill="none"
            stroke="rgba(245, 244, 240, 0.25)"
            strokeWidth="2"
          />
          <circle
            cx="20"
            cy="20"
            r={radius}
            fill="none"
            stroke="#F5F4F0"
            strokeWidth="2.2"
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="square"
          />
        </svg>
        <span className="absolute font-mono-tech text-[9px] font-semibold text-[#F5F4F0]">
          {percent}
        </span>
      </div>
    </div>
  );
};
