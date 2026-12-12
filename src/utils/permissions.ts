import { ShipmentStatus, StakeholderRole } from '../types';

export function canCreateShipment(role: StakeholderRole): boolean {
  return role === 'exporter';
}

export function canAccessPlanning(role: StakeholderRole): boolean {
  return role === 'exporter' || role === 'freight_forwarder';
}

export function canEditPlanning(role: StakeholderRole): boolean {
  return role === 'freight_forwarder';
}

export function canManagePartners(role: StakeholderRole): boolean {
  return role === 'freight_forwarder';
}

export function canInviteStakeholders(role: StakeholderRole): boolean {
  return role === 'exporter' || role === 'freight_forwarder';
}

export function canManageTasks(role: StakeholderRole): boolean {
  return role === 'exporter' || role === 'freight_forwarder';
}

export function canReviewDocuments(role: StakeholderRole): boolean {
  return role === 'customs' || role === 'freight_forwarder';
}

export function canManageTransport(role: StakeholderRole): boolean {
  return role === 'transporter';
}

export function canManageClearance(role: StakeholderRole): boolean {
  return role === 'customs';
}

export function canManageShippingLine(role: StakeholderRole): boolean {
  return role === 'shipping_liner';
}

export function canManageWarehouse(role: StakeholderRole): boolean {
  return role === 'warehouse';
}

export function canManageAirline(role: StakeholderRole): boolean {
  return role === 'airline';
}

export function canManageGroundHandling(role: StakeholderRole): boolean {
  return role === 'ground_handler';
}

export function canManageDestination(role: StakeholderRole): boolean {
  return role === 'destination_agent' || role === 'importer';
}

export function getAllowedShipmentStatuses(role: StakeholderRole): ShipmentStatus[] {
  switch (role) {
    case 'freight_forwarder':
      return [
        'Draft',
        'Planning',
        'Documentation',
        'Customs Review',
        'Booking Confirmed',
        'In Transit',
        'Cleared',
        'Action Required',
      ];
    case 'exporter':
      return ['Draft', 'Planning', 'Documentation', 'Action Required'];
    case 'transporter':
      return ['In Transit', 'Action Required'];
    case 'customs':
      return ['Customs Review', 'Cleared', 'Action Required'];
    case 'shipping_liner':
      return ['Booking Confirmed', 'In Transit', 'Action Required'];
    case 'warehouse':
      return ['Documentation', 'Booking Confirmed', 'In Transit', 'Cleared', 'Action Required'];
    case 'airline':
      return ['Booking Confirmed', 'In Transit', 'Action Required'];
    case 'ground_handler':
      return ['Documentation', 'Booking Confirmed', 'Cleared', 'Action Required'];
    case 'destination_agent':
    case 'importer':
      return ['In Transit', 'Cleared', 'Action Required'];
    case 'admin':
    default:
      return [];
  }
}
