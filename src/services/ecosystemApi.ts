import {
  EcosystemDocumentRecord,
  EcosystemDocumentType,
  EcosystemNotificationRecord,
  EcosystemOverviewResponse,
  EcosystemShipmentRecord,
  MilestoneDocumentEligibility,
  ProviderAccount,
  ProviderCategory,
  ProviderMatchResult,
  QuotationRecord,
  ServiceCategory,
  ServiceRequestRecord,
  ShipmentCommunicationMessage,
  ShipmentMilestoneStage,
  StakeholderRole,
  WarehouseOperationRecord,
} from '../types';

export function toBackendRole(role: StakeholderRole): string {
  switch (role) {
    case 'customs':
      return 'customs_broker';
    case 'shipping_liner':
      return 'shipping_line';
    default:
      return role;
  }
}

export function resolveEmailPersonaOverride(email: string): {
  userId: string;
  company: string;
  name: string;
  avatarInitials: string;
} | null {
  const clean = email.trim().toLowerCase();
  const presets: Record<
    string,
    { userId: string; company: string; name: string; avatarInitials: string }
  > = {
    'forwarder-a@forwarder.com': {
      userId: 'USR-FF-A',
      company: 'NordicBridge Logistics Pvt. Ltd.',
      name: 'Arjun Deshmukh',
      avatarInitials: 'NB',
    },
    'forwarder-b@forwarder.com': {
      userId: 'USR-FF-B',
      company: 'Coromandel Global Freight',
      name: 'Meera Nair',
      avatarInitials: 'CG',
    },
    'forwarder-c@forwarder.com': {
      userId: 'USR-FF-C',
      company: 'Apex Meridian Shipping & Forwarding',
      name: 'Vikram Menon',
      avatarInitials: 'AM',
    },
    'customs-b@customs.com': {
      userId: 'USR-CB-2',
      company: 'Bharati Port Clearances LLP',
      name: 'Suresh Kulkarni',
      avatarInitials: 'BP',
    },
    'transporter-b@transporter.com': {
      userId: 'USR-TR-2',
      company: 'WestCoast Container Movers',
      name: 'Rohan Patwardhan',
      avatarInitials: 'WC',
    },
    'liner-b@shippingline.com': {
      userId: 'USR-SL-2',
      company: 'EuroAsia Container Express',
      name: 'Elena Varghese',
      avatarInitials: 'EA',
    },
    'warehouse-eu@warehouse.com': {
      userId: 'USR-WH-2',
      company: 'Rotterdam Maasvlakte Distribution Hub',
      name: 'Hendrik Van Der Berg',
      avatarInitials: 'RM',
    },
  };
  return presets[clean] ?? null;
}

function buildHeaders(
  actorId: string,
  role: StakeholderRole,
  extra?: Record<string, string>
): Record<string, string> {
  return {
    'Content-Type': 'application/json',
    'X-Dev-Actor': actorId,
    'X-Dev-Role': toBackendRole(role),
    ...extra,
  };
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = (await res.json()) as { message?: string; detail?: string };
      msg = body.message || body.detail || msg;
    } catch {
      // ignore parse fallback
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const MILESTONE_STAGE_LABELS: Record<ShipmentMilestoneStage, string> = {
  SHIPMENT_CREATED: '1. Shipment Created',
  REQUEST_SUBMITTED: '2. Request Submitted',
  UNDER_REVIEW: '3. Under Review',
  QUOTATION_SUBMITTED: '4. Quotation Submitted',
  QUOTATION_ACCEPTED: '5. Quotation Accepted',
  BOOKING_CONFIRMED: '6. Booking Confirmed',
  CARGO_READY: '7. Cargo Ready',
  PICKUP_SCHEDULED: '8. Pickup Scheduled',
  CARGO_PICKED_UP: '9. Cargo Picked Up',
  PORT_RECEIVED: '10. Port / CFS Received',
  CUSTOMS_CLEARED: '11. Customs Cleared',
  VESSEL_LOADED: '12. Vessel Loaded',
  BILL_OF_LADING_ISSUED: '13. Bill of Lading Issued',
  VESSEL_DEPARTED: '14. Vessel Departed',
  DESTINATION_ARRIVED: '15. Destination Arrived',
  IMPORT_CLEARED: '16. Import Cleared',
  OUT_FOR_DELIVERY: '17. Out for Delivery',
  DELIVERED: '18. Delivered',
  SHIPMENT_CLOSED: '19. Shipment Closed',
};

export const ECOSYSTEM_DOC_LABELS: Record<EcosystemDocumentType, string> = {
  proforma_invoice: 'Proforma Invoice',
  commercial_invoice: 'Commercial Invoice',
  packing_list: 'Packing List',
  purchase_order: 'Purchase Order',
  certificate_of_origin: 'Certificate of Origin',
  shipping_bill: 'Shipping Bill',
  let_export_order: 'Let Export Order (LEO)',
  vgm_declaration: 'VGM Declaration',
  shipping_instructions: 'Shipping Instructions',
  gate_in_receipt: 'Gate-in Receipt',
  bill_of_lading: 'Bill of Lading',
  arrival_notice: 'Arrival Notice',
  delivery_order: 'Delivery Order',
  proof_of_delivery: 'Proof of Delivery',
};

export async function fetchEcosystemProviders(params: {
  category?: ProviderCategory;
  search?: string;
  location?: string;
  service_type?: string;
  trade_lane?: string;
  cargo_type?: string;
  origin?: string;
  destination?: string;
}): Promise<{ total: number; providers: ProviderMatchResult[] }> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v && v.trim()) qs.set(k, v.trim());
  });
  const res = await fetch(`/api/v1/ecosystem/providers?${qs.toString()}`);
  return parseJson<{ total: number; providers: ProviderMatchResult[] }>(res);
}

export async function registerEcosystemProvider(payload: {
  user_id?: string;
  company_name: string;
  category: ProviderCategory;
  location: string;
  country?: string;
  services_offered?: string[];
  trade_lanes?: string[];
  supported_cargo_types?: string[];
  contact_name: string;
  contact_email: string;
  contact_phone?: string;
}): Promise<ProviderAccount> {
  const res = await fetch('/api/v1/ecosystem/providers/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return parseJson<ProviderAccount>(res);
}

export async function fetchEcosystemOverview(
  actorId: string,
  role: StakeholderRole
): Promise<EcosystemOverviewResponse> {
  const res = await fetch('/api/v1/ecosystem/overview', {
    headers: buildHeaders(actorId, role),
  });
  return parseJson<EcosystemOverviewResponse>(res);
}

export async function createEcosystemShipmentApi(
  actorId: string,
  role: StakeholderRole,
  payload: {
    shipment_id?: string;
    shipment_name: string;
    exporter_name?: string;
    origin: string;
    origin_port: string;
    destination: string;
    destination_port: string;
    cargo_name: string;
    cargo_type: string;
    hs_code: string;
    gross_weight_kg: number;
    container_type: string;
    required_service_date: string;
  }
): Promise<EcosystemShipmentRecord> {
  const res = await fetch('/api/v1/ecosystem/shipments', {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify(payload),
  });
  return parseJson<EcosystemShipmentRecord>(res);
}

export async function createServiceRequestApi(
  actorId: string,
  role: StakeholderRole,
  payload: {
    shipment_id: string;
    service_category: ServiceCategory;
    provider_id: string;
    required_service_date: string;
    additional_instructions: string;
  }
): Promise<ServiceRequestRecord> {
  const res = await fetch('/api/v1/ecosystem/service-requests', {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify(payload),
  });
  return parseJson<ServiceRequestRecord>(res);
}

export async function respondServiceRequestApi(
  actorId: string,
  role: StakeholderRole,
  requestId: string,
  action: 'accept' | 'reject' | 'request_info' | 'close',
  note: string
): Promise<ServiceRequestRecord> {
  const res = await fetch(`/api/v1/ecosystem/service-requests/${encodeURIComponent(requestId)}/respond`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify({ action, note }),
  });
  return parseJson<ServiceRequestRecord>(res);
}

export async function assignProviderDirectApi(
  actorId: string,
  role: StakeholderRole,
  shipmentId: string,
  category: ProviderCategory,
  providerId: string
): Promise<EcosystemShipmentRecord> {
  const res = await fetch(`/api/v1/ecosystem/shipments/${encodeURIComponent(shipmentId)}/assign`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify({ category, provider_id: providerId }),
  });
  return parseJson<EcosystemShipmentRecord>(res);
}

export async function submitQuotationApi(
  actorId: string,
  role: StakeholderRole,
  payload: {
    service_request_id: string;
    currency: string;
    total_cost: number;
    transit_time_days: number;
    service_details: string;
    included_charges: string[];
    excluded_charges: string[];
    validity_until: string;
    terms?: string;
  }
): Promise<QuotationRecord> {
  const res = await fetch('/api/v1/ecosystem/quotations', {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify(payload),
  });
  return parseJson<QuotationRecord>(res);
}

export async function acceptQuotationApi(
  actorId: string,
  role: StakeholderRole,
  quotationId: string
): Promise<EcosystemShipmentRecord> {
  const res = await fetch(`/api/v1/ecosystem/quotations/${encodeURIComponent(quotationId)}/accept`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
  });
  return parseJson<EcosystemShipmentRecord>(res);
}

export async function updateMilestoneApi(
  actorId: string,
  role: StakeholderRole,
  shipmentId: string,
  stage: ShipmentMilestoneStage,
  notes: string
): Promise<EcosystemShipmentRecord> {
  const res = await fetch(`/api/v1/ecosystem/shipments/${encodeURIComponent(shipmentId)}/milestones`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify({ stage, notes }),
  });
  return parseJson<EcosystemShipmentRecord>(res);
}

export async function fetchDocumentEligibilityApi(
  actorId: string,
  role: StakeholderRole,
  shipmentId: string
): Promise<MilestoneDocumentEligibility[]> {
  const res = await fetch(
    `/api/v1/ecosystem/shipments/${encodeURIComponent(shipmentId)}/documents/eligibility`,
    { headers: buildHeaders(actorId, role) }
  );
  return parseJson<MilestoneDocumentEligibility[]>(res);
}

export async function uploadEcosystemDocumentApi(
  actorId: string,
  role: StakeholderRole,
  shipmentId: string,
  payload: {
    document_type: EcosystemDocumentType;
    file_name: string;
    mime_type: string;
    file_size_bytes: number;
    summary: string;
    shared_categories?: ProviderCategory[];
  }
): Promise<EcosystemDocumentRecord> {
  const res = await fetch(`/api/v1/ecosystem/shipments/${encodeURIComponent(shipmentId)}/documents`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify(payload),
  });
  return parseJson<EcosystemDocumentRecord>(res);
}

export async function reviewEcosystemDocumentApi(
  actorId: string,
  role: StakeholderRole,
  documentId: string,
  status: 'UNDER_REVIEW' | 'APPROVED' | 'REJECTED',
  reviewNote: string
): Promise<EcosystemDocumentRecord> {
  const res = await fetch(`/api/v1/ecosystem/documents/${encodeURIComponent(documentId)}/review`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify({ status, review_note: reviewNote }),
  });
  return parseJson<EcosystemDocumentRecord>(res);
}

export async function recordWarehouseOperationApi(
  actorId: string,
  role: StakeholderRole,
  payload: {
    shipment_id: string;
    operation_type: 'cargo_receiving' | 'storage_update' | 'cargo_release';
    bay_location: string;
    packages_received: number;
    temperature_c?: number | null;
    humidity_pct?: number | null;
    storage_status: 'awaiting_cargo' | 'received' | 'in_storage' | 'released';
    remarks: string;
  }
): Promise<WarehouseOperationRecord> {
  const res = await fetch('/api/v1/ecosystem/warehouse/operations', {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify(payload),
  });
  return parseJson<WarehouseOperationRecord>(res);
}

export async function postCommunicationApi(
  actorId: string,
  role: StakeholderRole,
  shipmentId: string,
  payload: {
    message_type: 'chat' | 'document_query' | 'task_assignment' | 'task_acknowledgement';
    body: string;
    document_id?: string;
    target_provider_category?: ProviderCategory;
    task_title?: string;
  }
): Promise<ShipmentCommunicationMessage> {
  const res = await fetch(`/api/v1/ecosystem/shipments/${encodeURIComponent(shipmentId)}/communications`, {
    method: 'POST',
    headers: buildHeaders(actorId, role),
    body: JSON.stringify(payload),
  });
  return parseJson<ShipmentCommunicationMessage>(res);
}

export async function acknowledgeCommunicationApi(
  actorId: string,
  role: StakeholderRole,
  messageId: string
): Promise<ShipmentCommunicationMessage> {
  const res = await fetch(
    `/api/v1/ecosystem/communications/${encodeURIComponent(messageId)}/acknowledge`,
    {
      method: 'POST',
      headers: buildHeaders(actorId, role),
    }
  );
  return parseJson<ShipmentCommunicationMessage>(res);
}

export async function markEcosystemNotificationReadApi(
  actorId: string,
  role: StakeholderRole,
  notificationId: string
): Promise<EcosystemNotificationRecord> {
  const res = await fetch(
    `/api/v1/ecosystem/notifications/${encodeURIComponent(notificationId)}/read`,
    {
      method: 'POST',
      headers: buildHeaders(actorId, role),
    }
  );
  return parseJson<EcosystemNotificationRecord>(res);
}
