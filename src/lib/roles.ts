import type { StakeholderId } from '../data/shipmentData';
import type { StakeholderRole } from '../types';

/**
 * Backend StakeholderRole enum values (mirrors backend/app/schemas.py StakeholderRole).
 */
export type BackendStakeholderRole =
  | 'exporter'
  | 'freight_forwarder'
  | 'customs_broker'
  | 'origin_customs_broker'
  | 'destination_customs_broker'
  | 'shipping_line'
  | 'transporter'
  | 'warehouse'
  | 'importer';

export const FRONTEND_TO_BACKEND_ROLE: Record<string, BackendStakeholderRole> = {
  exporter: 'exporter',
  forwarder: 'freight_forwarder',
  freight_forwarder: 'freight_forwarder',
  customs: 'customs_broker',
  customs_broker: 'customs_broker',
  origin_customs_broker: 'origin_customs_broker',
  destination_customs_broker: 'destination_customs_broker',
  shipping_liner: 'shipping_line',
  shipping_line: 'shipping_line',
  transporter: 'transporter',
  warehouse: 'warehouse',
  importer: 'importer',
};

export const BACKEND_TO_FRONTEND_ROLE: Record<BackendStakeholderRole, StakeholderRole> = {
  exporter: 'exporter',
  freight_forwarder: 'freight_forwarder',
  customs_broker: 'customs',
  origin_customs_broker: 'customs',
  destination_customs_broker: 'customs',
  shipping_line: 'shipping_liner',
  transporter: 'transporter',
  warehouse: 'warehouse',
  importer: 'exporter',
};

export const STAKEHOLDER_ID_TO_FRONTEND_ROLE: Record<StakeholderId, StakeholderRole> = {
  exporter: 'exporter',
  forwarder: 'freight_forwarder',
  transporter: 'transporter',
  customs: 'customs',
  shipping_line: 'shipping_liner',
  warehouse: 'warehouse',
};

/**
 * Convert any frontend StakeholderRole or StakeholderId into a canonical backend StakeholderRole.
 */
export function toBackendRole(role: string): BackendStakeholderRole {
  const clean = role.trim().toLowerCase();
  return FRONTEND_TO_BACKEND_ROLE[clean] ?? 'exporter';
}

/**
 * Convert any backend StakeholderRole (or frontend alias) into a frontend StakeholderRole.
 */
export function toFrontendRole(role: string): StakeholderRole {
  const clean = role.trim().toLowerCase();
  if (clean in BACKEND_TO_FRONTEND_ROLE) {
    return BACKEND_TO_FRONTEND_ROLE[clean as BackendStakeholderRole];
  }
  if (clean === 'forwarder') return 'freight_forwarder';
  if (clean === 'customs') return 'customs';
  if (clean === 'shipping_liner') return 'shipping_liner';
  return 'exporter';
}

export function stakeholderIdToFrontendRole(roleId: StakeholderId): StakeholderRole {
  return STAKEHOLDER_ID_TO_FRONTEND_ROLE[roleId] ?? 'exporter';
}
