import React, { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { WifiOff } from 'lucide-react';
import { AppSidebar } from './AppSidebar';
import { TopNavbar } from './TopNavbar';
import { ChatbotWidget } from '../chatbot/ChatbotWidget';
import { useApp } from '../../context/AppContext';
import { USE_MOCK_DATA } from '../../services/backendApi';

export const AppShell: React.FC = () => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const { backendOffline } = useApp();

  return (
    <div className="designer-workspace flex min-h-screen bg-[#FAF8F5] text-[#1A1A1A]">
      <AppSidebar
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopNavbar onOpenMobileMenu={() => setMobileMenuOpen(true)} />
        {backendOffline && !USE_MOCK_DATA && (
          <div
            role="status"
            className="flex items-center justify-center gap-2 border-b border-[#E7D39F] bg-[#FEF9EC] px-4 py-2 text-xs font-medium text-[#92400E]"
          >
            <WifiOff className="h-3.5 w-3.5 shrink-0" />
            <span>Backend offline - showing demo data</span>
          </div>
        )}
        <main className="flex-1 px-4 py-6 md:px-8 md:py-8">
          <div className="mx-auto max-w-[1380px]">
            <Outlet />
          </div>
        </main>
      </div>
      <ChatbotWidget />
    </div>
  );
};
