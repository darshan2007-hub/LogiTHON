import {
  ActivityEvent,
  AIPlan,
  BlockerAlert,
  ChecklistItem,
  DocumentItem,
  LogisticsTask,
  Shipment,
  ShipmentStakeholder,
  StakeholderRole,
  UserProfile,
} from '../types';

export function createBlankProfile(role: StakeholderRole): UserProfile {
  return {
    id: '',
    name: '',
    email: '',
    role,
    company: '',
    title: 'Operations Lead',
    phone: '',
    location: '',
    avatarInitials: 'LC',
    timezone: 'Asia/Kolkata (IST)',
    dateFormat: 'DD MMM YYYY',
    notifications: {
      documentAlerts: true,
      taskAssignments: true,
      stakeholderInvites: true,
      customsUpdates: true,
      dailyDigest: false,
    },
  };
}

export const DEMO_PROFILES: Record<StakeholderRole, UserProfile> = {
  exporter: createBlankProfile('exporter'),
  freight_forwarder: createBlankProfile('freight_forwarder'),
  transporter: createBlankProfile('transporter'),
  customs: createBlankProfile('customs'),
  shipping_liner: createBlankProfile('shipping_liner'),
  warehouse: createBlankProfile('warehouse'),
  airline: createBlankProfile('airline'),
  ground_handler: createBlankProfile('ground_handler'),
  destination_agent: createBlankProfile('destination_agent'),
  importer: createBlankProfile('importer'),
  admin: createBlankProfile('admin'),
};

export const INITIAL_SHIPMENTS: Shipment[] = [];

export const INITIAL_STAKEHOLDERS: ShipmentStakeholder[] = [];

export const INITIAL_DOCUMENTS: DocumentItem[] = [];

export const INITIAL_CHECKLISTS: ChecklistItem[] = [];

export const INITIAL_TASKS: LogisticsTask[] = [];

export const INITIAL_ACTIVITIES: ActivityEvent[] = [];

export const AI_PLANS: Record<string, AIPlan> = {};

export const INITIAL_ALERTS: BlockerAlert[] = [];
