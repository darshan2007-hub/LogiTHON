import React, { useState, useRef, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Bell,
  ChevronDown,
  LogOut,
  Menu,
  Plus,
  Settings,
  UserCheck,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { Breadcrumbs } from '../navigation/Breadcrumbs';
import { ROLE_LABELS } from '../../utils/formatters';
import { canCreateShipment } from '../../utils/permissions';
import { StakeholderRole } from '../../types';

interface TopNavbarProps {
  onOpenMobileMenu: () => void;
}

const ROLE_ROUTES: Record<StakeholderRole, string> = {
  exporter: '/dashboard/exporter',
  freight_forwarder: '/dashboard/forwarder',
  transporter: '/dashboard/transporter',
  customs: '/dashboard/customs',
  shipping_liner: '/dashboard/liner',
  warehouse: '/dashboard/warehouse',
  airline: '/dashboard/airline',
  ground_handler: '/dashboard/ground-handler',
  destination_agent: '/dashboard/destination',
  importer: '/dashboard/destination',
  admin: '/admin/verification',
};

export const TopNavbar: React.FC<TopNavbarProps> = ({ onOpenMobileMenu }) => {
  const { user, logout, alerts, activities, backendStatus, ecosystemOverview } = useApp();
  const navigate = useNavigate();

  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const notifRef = useRef<HTMLDivElement>(null);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(event.target as Node)) {
        setNotifOpen(false);
      }
      if (profileRef.current && !profileRef.current.contains(event.target as Node)) {
        setProfileOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const unresolvedAlerts = alerts.filter((a) => !a.resolved);
  const ecoNotifications = ecosystemOverview?.notifications ?? [];
  const totalNotifBadge =
    unresolvedAlerts.length + ecoNotifications.filter((n) => !n.is_read).length;

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-[#DDD8D0] bg-[#FAF8F5]/95 px-4 backdrop-blur-sm md:px-8">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="inline-flex h-8 w-8 items-center justify-center border border-[#DDD8D0] bg-white text-[#1A1A1A] lg:hidden"
          aria-label="Open menu"
        >
          <Menu className="h-4 w-4" />
        </button>
        <div className="hidden sm:block truncate">
          <Breadcrumbs />
        </div>
      </div>

      <div className="flex items-center gap-2.5">
        {/* Live 5-Agent Backend connectivity status */}
        <div
          title={
            backendStatus.connected
              ? `Connected to LogiTHON FastAPI 5-Agent Backend (${backendStatus.backend ?? 'json'} v${backendStatus.version ?? 'dev'})`
              : 'Backend offline — running local session'
          }
          className="hidden xl:flex items-center gap-1.5 border border-[#DDD8D0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#57534E]"
        >
          <span
            className={`h-2 w-2 rounded-full ${
              backendStatus.connected ? 'bg-[#28734D]' : 'bg-[#B77924]'
            }`}
          />
          <span>{backendStatus.connected ? '5-Agent API' : 'Local Session'}</span>
        </div>

        {/* Read-only active stakeholder role badge */}
        <div className="hidden md:flex items-center border border-[#DDD8D0] bg-[#F0EDE7] px-3 py-1 text-xs">
          <span className="mr-1.5 text-[#77736D]">Role:</span>
          <span className="font-medium text-[#1A1A1A]">{ROLE_LABELS[user.role]}</span>
        </div>

        {canCreateShipment(user.role) && (
          <Link
            to="/shipments/new"
            className="hidden sm:inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#BD411F] active:scale-[0.98] transition-all"
          >
            <Plus className="h-3.5 w-3.5" />
            New Shipment
          </Link>
        )}

        {/* Notifications */}
        <div className="relative" ref={notifRef}>
          <button
            type="button"
            onClick={() => {
              setNotifOpen((prev) => !prev);
              setProfileOpen(false);
            }}
            className="relative flex h-9 w-9 items-center justify-center rounded-sm border border-[#DDD8D0] bg-white text-[#1A1A1A] hover:bg-[#F0EDE7] transition-colors"
            aria-label="Notifications"
          >
            <Bell className="h-4 w-4" />
            {totalNotifBadge > 0 && (
              <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center bg-[#D94E28] px-1 text-[10px] font-semibold text-white tabular-nums">
                {totalNotifBadge}
              </span>
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-2 w-80 sm:w-96 border border-[#DDD8D0] bg-[#FAF8F5] shadow-md z-40">
              <div className="flex items-center justify-between border-b border-[#DDD8D0] px-4 py-3">
                <span className="text-xs font-semibold uppercase tracking-wider text-[#1A1A1A]">
                  Operational Notifications
                </span>
                <Link
                  to="/alerts"
                  onClick={() => setNotifOpen(false)}
                  className="text-xs font-medium text-[#D94E28] hover:underline"
                >
                  Alert Centre ({unresolvedAlerts.length})
                </Link>
              </div>
              <div className="max-h-80 divide-y divide-[#DDD8D0] overflow-y-auto">
                {ecoNotifications.length === 0 &&
                unresolvedAlerts.length === 0 &&
                activities.length === 0 ? (
                  <p className="px-4 py-6 text-center text-xs text-[#77736D]">
                    You&apos;re all caught up. Notifications will appear when shipments or service requests update.
                  </p>
                ) : null}
                {ecoNotifications.slice(0, 4).map((ntf) => (
                  <Link
                    key={ntf.notification_id}
                    to="/service-requests"
                    onClick={() => setNotifOpen(false)}
                    className="block px-4 py-3 hover:bg-[#F0EDE7] transition-colors"
                  >
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-[#28734D] capitalize">
                        {ntf.category.replace('_', ' ')}
                      </span>
                      <span className="text-[#77736D]">{ntf.shipment_id}</span>
                    </div>
                    <p className="mt-1 text-xs font-medium text-[#1A1A1A]">{ntf.title}</p>
                    <p className="mt-0.5 text-[11px] text-[#77736D]">{ntf.message}</p>
                  </Link>
                ))}
                {unresolvedAlerts.slice(0, 3).map((alert) => (
                  <Link
                    key={alert.id}
                    to={alert.targetPath}
                    onClick={() => setNotifOpen(false)}
                    className="block px-4 py-3 hover:bg-[#F0EDE7] transition-colors"
                  >
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-[#D94E28]">{alert.severity}</span>
                      <span className="text-[#77736D]">{alert.shipmentRef}</span>
                    </div>
                    <p className="mt-1 text-xs font-medium text-[#1A1A1A]">{alert.title}</p>
                  </Link>
                ))}
                {activities.slice(0, 2).map((act) => (
                  <Link
                    key={act.id}
                    to="/timeline"
                    onClick={() => setNotifOpen(false)}
                    className="block px-4 py-3 hover:bg-[#F0EDE7] transition-colors"
                  >
                    <div className="flex items-center justify-between text-[11px] text-[#77736D]">
                      <span>{act.actorName}</span>
                      <span>{act.time}</span>
                    </div>
                    <p className="mt-1 text-xs text-[#1A1A1A]">{act.title}</p>
                  </Link>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Profile Menu */}
        <div className="relative" ref={profileRef}>
          <button
            type="button"
            onClick={() => {
              setProfileOpen((prev) => !prev);
              setNotifOpen(false);
            }}
            className="flex items-center gap-2 rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1.5 hover:bg-[#F0EDE7] transition-colors"
          >
            <div className="flex h-6 w-6 items-center justify-center bg-[#1A1A1A] text-[11px] font-semibold text-[#FAF8F5]">
              {user.avatarInitials}
            </div>
            <div className="hidden sm:block text-left leading-tight">
              <p className="text-xs font-medium text-[#1A1A1A]">{user.name}</p>
              <p className="text-[10px] text-[#77736D]">{ROLE_LABELS[user.role]}</p>
            </div>
            <ChevronDown className="h-3.5 w-3.5 text-[#77736D]" />
          </button>

          {profileOpen && (
            <div className="absolute right-0 mt-2 w-64 border border-[#DDD8D0] bg-[#FAF8F5] shadow-md z-40">
              <div className="border-b border-[#DDD8D0] px-4 py-3">
                <p className="text-sm font-medium text-[#1A1A1A]">{user.name}</p>
                <p className="text-xs text-[#77736D]">{user.email}</p>
                <p className="mt-1 text-[11px] font-medium text-[#D94E28]">
                  {ROLE_LABELS[user.role]} · {user.company}
                </p>
              </div>
              <div className="p-1.5 space-y-0.5">
                <Link
                  to="/settings"
                  onClick={() => setProfileOpen(false)}
                  className="flex items-center gap-2.5 px-3 py-2 text-xs text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  <UserCheck className="h-3.5 w-3.5 text-[#77736D]" />
                  My Profile
                </Link>
                <Link
                  to="/settings"
                  onClick={() => setProfileOpen(false)}
                  className="flex items-center gap-2.5 px-3 py-2 text-xs text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  <Settings className="h-3.5 w-3.5 text-[#77736D]" />
                  Account Settings
                </Link>
                <Link
                  to={ROLE_ROUTES[user.role]}
                  onClick={() => setProfileOpen(false)}
                  className="flex items-center gap-2.5 px-3 py-2 text-xs text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  <UserCheck className="h-3.5 w-3.5 text-[#77736D]" />
                  My Role Dashboard
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setProfileOpen(false);
                    logout();
                    navigate('/login');
                  }}
                  className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-[#B42318] hover:bg-[#FDF0ED]"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign Out
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
