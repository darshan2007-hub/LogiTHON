import React, { useEffect, useState } from 'react';
import { NavLink, Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  AlertOctagon,
  Anchor,
  BarChart3,
  Boxes,
  Building2,
  CheckSquare,
  ClipboardList,
  Clock,
  Compass,
  Container,
  FileCheck2,
  FileText,
  LayoutDashboard,
  MessageSquare,
  Package,
  PanelLeftClose,
  PanelLeftOpen,
  PlusSquare,
  Scale,
  Settings,
  ShieldCheck,
  Ship,
  Plane,
  Store,
  Truck,
  Users,
  Warehouse,
  X,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { createMessagingSocket, fetchUnreadMessagesCountApi } from '../../services/messagingApi';
import { ROLE_LABELS } from '../../utils/formatters';
import { StakeholderRole } from '../../types';

interface NavItem {
  label: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number;
  accentBadge?: boolean;
}

interface NavGroup {
  heading: string;
  items: NavItem[];
}

interface AppSidebarProps {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const ROLE_DASHBOARD_PATH: Record<StakeholderRole, string> = {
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

export const AppSidebar: React.FC<AppSidebarProps> = ({
  mobileOpen,
  onCloseMobile,
}) => {
  const {
    user,
    sidebarCollapsed,
    setSidebarCollapsed,
    alerts,
    tasks,
    bookings,
    transportAssignments,
    clearances,
  } = useApp();

  const openAlertsCount = alerts.filter((a) => !a.resolved).length;
  const openTasksCount = tasks.filter((t) => t.status !== 'Completed').length;
  const pendingBookingsCount = bookings.filter((b) => b.status === 'Pending').length;
  const pendingAssignmentsCount = transportAssignments.filter(
    (a) => a.decision === 'Pending'
  ).length;
  const pendingClearancesCount = clearances.filter(
    (c) => c.status !== 'Clearance Approved'
  ).length;
  const [unreadMessagesCount, setUnreadMessagesCount] = useState(0);

  useEffect(() => {
    let active = true;
    fetchUnreadMessagesCountApi(user.id, user.role)
      .then((count) => {
        if (active) setUnreadMessagesCount(count);
      })
      .catch(() => {
        // ignore if unauthenticated
      });

    const socket = createMessagingSocket();
    if (socket) {
      socket.on('unread_count_updated', (payload: { unread_count: number }) => {
        if (active && typeof payload?.unread_count === 'number') {
          setUnreadMessagesCount(payload.unread_count);
        }
      });
    }
    return () => {
      active = false;
      socket?.disconnect();
    };
  }, [user.id, user.role]);

  const getRolePrimaryItems = (): NavItem[] => {
    switch (user.role) {
      case 'exporter':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/exporter',
            icon: LayoutDashboard,
          },
          {
            label: 'My Shipments',
            to: '/shipments',
            icon: Package,
          },
          {
            label: 'Create Shipment',
            to: '/shipments/new',
            icon: PlusSquare,
          },
        ];
      case 'freight_forwarder':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/forwarder',
            icon: LayoutDashboard,
          },
          {
            label: 'Assigned Shipments',
            to: '/shipments',
            icon: Package,
          },
          {
            label: 'AI Logistics Planning',
            to: '/planning',
            icon: Compass,
          },
          {
            label: 'Partner Management',
            to: '/partners',
            icon: Building2,
          },
          {
            label: 'Airline Bookings',
            to: '/airline/bookings',
            icon: Plane,
          },
        ];
      case 'transporter':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/transporter',
            icon: LayoutDashboard,
          },
          {
            label: 'My Assignments',
            to: '/assignments',
            icon: Truck,
            badge: pendingAssignmentsCount > 0 ? pendingAssignmentsCount : undefined,
          },
          {
            label: 'Transport Updates',
            to: '/transport-updates',
            icon: Clock,
          },
        ];
      case 'customs':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/customs',
            icon: LayoutDashboard,
          },
          {
            label: 'Assigned Shipments',
            to: '/shipments',
            icon: Package,
          },
          {
            label: 'Document Review',
            to: '/documents',
            icon: FileCheck2,
          },
          {
            label: 'Clearance Management',
            to: '/clearance',
            icon: ShieldCheck,
            badge: pendingClearancesCount > 0 ? pendingClearancesCount : undefined,
          },
        ];
      case 'shipping_liner':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/liner',
            icon: LayoutDashboard,
          },
          {
            label: 'Booking Requests',
            to: '/bookings',
            icon: Anchor,
            badge: pendingBookingsCount > 0 ? pendingBookingsCount : undefined,
          },
          {
            label: 'Container Management',
            to: '/containers',
            icon: Container,
          },
          {
            label: 'Vessel & Sailing Details',
            to: '/vessels',
            icon: Ship,
          },
        ];
      case 'warehouse':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/warehouse',
            icon: Warehouse,
          },
          {
            label: 'Receiving & Storage',
            to: '/warehouse/operations',
            icon: Boxes,
          },
          {
            label: 'Assigned Shipments',
            to: '/shipments',
            icon: Package,
          },
        ];
      case 'airline':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/airline',
            icon: LayoutDashboard,
          },
          {
            label: 'Flight Bookings & MAWB',
            to: '/airline/bookings',
            icon: Plane,
          },
          {
            label: 'Air Shipments',
            to: '/shipments',
            icon: Package,
          },
        ];
      case 'ground_handler':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/ground-handler',
            icon: LayoutDashboard,
          },
          {
            label: 'Terminal Acceptance & Security',
            to: '/ground-handling/operations',
            icon: ShieldCheck,
          },
          {
            label: 'Air Shipments',
            to: '/shipments',
            icon: Package,
          },
        ];
      case 'destination_agent':
      case 'importer':
        return [
          {
            label: 'Dashboard',
            to: '/dashboard/destination',
            icon: LayoutDashboard,
          },
          {
            label: 'Inbound Shipments',
            to: '/shipments',
            icon: Package,
          },
        ];
      case 'admin':
        return [
          {
            label: 'Provider Verification',
            to: '/admin/verification',
            icon: ShieldCheck,
          },
          {
            label: 'Analytics Overview',
            to: '/analytics',
            icon: BarChart3,
          },
        ];
    }
  };

  const navGroups: NavGroup[] = [
    {
      heading: 'Operations',
      items: getRolePrimaryItems(),
    },
    {
      heading: 'Multi-Provider Network',
      items: [
        {
          label: 'Provider Directory',
          to: '/providers',
          icon: Store,
        },
        {
          label: 'Service Requests',
          to: '/service-requests',
          icon: ClipboardList,
        },
        ...(user.role === 'exporter' || user.role === 'freight_forwarder'
          ? [
              {
                label: 'Quotation Comparison',
                to: '/quotations',
                icon: Scale,
              },
            ]
          : []),
      ],
    },
    {
      heading: 'Compliance & Execution',
      items: [
        ...(user.role !== 'customs'
          ? [
              {
                label: 'Document Centre',
                to: '/documents',
                icon: FileText,
              },
            ]
          : []),
        {
          label: 'Tasks',
          to: '/tasks',
          icon: CheckSquare,
          badge: openTasksCount,
        },
        {
          label: 'Messages',
          to: '/messages',
          icon: MessageSquare,
          badge: unreadMessagesCount,
          accentBadge: unreadMessagesCount > 0,
        },
        {
          label: 'Stakeholders',
          to: '/collaboration',
          icon: Users,
        },
      ],
    },
    {
      heading: 'Monitoring',
      items: [
        {
          label: 'Activity Timeline',
          to: '/timeline',
          icon: Clock,
        },
        {
          label: 'Blockers & Alerts',
          to: '/alerts',
          icon: AlertOctagon,
          badge: openAlertsCount,
          accentBadge: true,
        },
        {
          label: 'Workflow Analytics',
          to: '/analytics',
          icon: BarChart3,
        },
      ],
    },
  ];

  const sidebarContent = (
    <div className="flex h-full flex-col border-r border-[#DDD8D0] bg-[#FAF8F5] text-[#1A1A1A]">
      {/* Brand Header */}
      <div className="flex h-16 items-center justify-between border-b border-[#DDD8D0] px-4">
        <Link
          to={ROLE_DASHBOARD_PATH[user.role]}
          onClick={onCloseMobile}
          className="flex items-center gap-2.5 overflow-hidden"
        >
          <div className="flex h-7 w-7 shrink-0 items-center justify-center border border-[#1A1A1A] bg-[#1A1A1A] text-xs font-semibold tracking-wider text-[#FAF8F5]">
            LC
          </div>
          {!sidebarCollapsed && (
            <div className="min-w-0">
              <div className="font-serif text-base font-semibold tracking-tight leading-none">
                LogiConnect
              </div>
              <div className="mt-0.5 text-[10px] uppercase tracking-[0.14em] text-[#77736D]">
                {ROLE_LABELS[user.role]} Desk
              </div>
            </div>
          )}
        </Link>

        <button
          type="button"
          onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
          className="hidden lg:inline-flex h-7 w-7 items-center justify-center rounded-sm text-[#77736D] hover:bg-[#F0EDE7] hover:text-[#1A1A1A] transition-colors"
          aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </button>

        <button
          type="button"
          onClick={onCloseMobile}
          className="lg:hidden inline-flex h-7 w-7 items-center justify-center text-[#77736D] hover:text-[#1A1A1A]"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Navigation Sections */}
      <nav className="flex-1 overflow-y-auto px-2.5 py-4 space-y-6">
        {navGroups.map((group) => (
          <div key={group.heading}>
            {!sidebarCollapsed && (
              <p className="px-2.5 pb-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#77736D]">
                {group.heading}
              </p>
            )}
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      onClick={onCloseMobile}
                      title={sidebarCollapsed ? item.label : undefined}
                      className={({ isActive }) =>
                        `group relative flex items-center justify-between rounded-sm px-2.5 py-2 text-[13px] transition-colors ${
                          isActive
                            ? 'bg-[#F9EAE3] font-medium text-[#1A1A1A]'
                            : 'text-[#4F4B45] hover:bg-[#F0EDE7]/70 hover:text-[#1A1A1A]'
                        }`
                      }
                    >
                      {({ isActive }) => (
                        <>
                          {isActive && (
                            <span
                              className="absolute left-0 top-1.5 bottom-1.5 w-[3px] bg-[#D94E28]"
                              aria-hidden="true"
                            />
                          )}
                          <span className="flex items-center gap-2.5 min-w-0">
                            <Icon
                              className={`h-4 w-4 shrink-0 ${
                                isActive
                                  ? 'text-[#D94E28]'
                                  : 'text-[#77736D] group-hover:text-[#1A1A1A]'
                              }`}
                            />
                            {!sidebarCollapsed && (
                              <span className="truncate">{item.label}</span>
                            )}
                          </span>
                          {!sidebarCollapsed &&
                            item.badge !== undefined &&
                            item.badge > 0 && (
                              <span
                                className={`ml-2 px-1.5 py-0.5 text-[10px] font-semibold tabular-nums rounded-sm ${
                                  item.accentBadge
                                    ? 'bg-[#D94E28] text-white'
                                    : 'bg-[#E5E0D8] text-[#1A1A1A]'
                                }`}
                              >
                                {item.badge}
                              </span>
                            )}
                        </>
                      )}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      {/* Bottom Profile & Settings Link */}
      <div className="border-t border-[#DDD8D0] p-2.5">
        <NavLink
          to="/settings"
          onClick={onCloseMobile}
          title={sidebarCollapsed ? 'Profile & Settings' : undefined}
          className={({ isActive }) =>
            `relative flex items-center gap-2.5 rounded-sm px-2.5 py-2 text-[13px] transition-colors ${
              isActive
                ? 'bg-[#F9EAE3] font-medium text-[#1A1A1A]'
                : 'text-[#4F4B45] hover:bg-[#F0EDE7]/70 hover:text-[#1A1A1A]'
            }`
          }
        >
          <Settings className="h-4 w-4 shrink-0 text-[#77736D]" />
          {!sidebarCollapsed && <span>Profile &amp; Settings</span>}
        </NavLink>
      </div>
    </div>
  );

  return (
    <>
      <aside
        className={`hidden lg:block shrink-0 transition-all duration-200 ${
          sidebarCollapsed ? 'w-16' : 'w-60'
        }`}
      >
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="fixed inset-0 bg-[#1A1A1A]/40"
            onClick={onCloseMobile}
          />
          <motion.aside
            initial={{ x: -260 }}
            animate={{ x: 0 }}
            transition={{ duration: 0.2 }}
            className="relative z-10 h-full w-64"
          >
            {sidebarContent}
          </motion.aside>
        </div>
      )}
    </>
  );
};
