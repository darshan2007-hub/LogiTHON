export type StakeholderRole =
  | 'exporter'
  | 'freight_forwarder'
  | 'transporter'
  | 'customs'
  | 'shipping_liner'
  | 'warehouse';

export type TransportMode = 'Sea Freight' | 'Air Freight' | 'Multimodal' | 'Rail Freight';

export type ShipmentStatus =
  | 'Draft'
  | 'Planning'
  | 'Documentation'
  | 'Customs Review'
  | 'Booking Confirmed'
  | 'In Transit'
  | 'Cleared'
  | 'Action Required';

export type DocumentStatus =
  | 'Uploaded'
  | 'Processing'
  | 'Extracted'
  | 'Validated'
  | 'Needs Review'
  | 'Approved'
  | 'Rejected';

export type TaskPriority = 'Urgent' | 'High' | 'Medium' | 'Low';
export type TaskStatus = 'Pending' | 'In Progress' | 'Under Review' | 'Completed' | 'Blocked';

export type InvitationStatus = 'Accepted' | 'Pending' | 'Declined';
export type AlertSeverity = 'Critical' | 'High' | 'Medium' | 'Low';

export type ActivityType =
  | 'shipment_created'
  | 'planning_generated'
  | 'document_uploaded'
  | 'document_processed'
  | 'task_created'
  | 'task_updated'
  | 'stakeholder_invited'
  | 'collaboration_response'
  | 'transport_updated'
  | 'clearance_updated'
  | 'booking_updated'
  | 'container_allocated'
  | 'bl_updated';

export interface UserProfile {
  id: string;
  name: string;
  email: string;
  role: StakeholderRole;
  company: string;
  title: string;
  phone: string;
  location: string;
  avatarInitials: string;
  avatarUrl?: string;
  timezone: string;
  dateFormat: 'DD MMM YYYY' | 'YYYY-MM-DD' | 'MM/DD/YYYY';
  notifications: {
    documentAlerts: boolean;
    taskAssignments: boolean;
    stakeholderInvites: boolean;
    customsUpdates: boolean;
    dailyDigest: boolean;
  };
}

export interface ShipmentStakeholder {
  id: string;
  shipmentId: string;
  name: string;
  company: string;
  role: StakeholderRole;
  email: string;
  phone: string;
  invitationStatus: InvitationStatus;
  invitedAt: string;
  respondedAt?: string;
  responsibilities: string;
}

export interface Shipment {
  id: string;
  reference: string;
  name: string;
  cargoDescription: string;
  cargoCategory: string;
  quantity: string;
  weightKg: number;
  volumeCbm: number;
  packagingType: string;
  specialRequirements: string[];
  originCountry: string;
  originLocation: string;
  originPort: string;
  destinationCountry: string;
  destinationLocation: string;
  destinationPort: string;
  preferredPorts: string;
  transportMode: TransportMode;
  expectedDeparture: string;
  expectedArrival: string;
  specialInstructions: string;
  notes: string;
  status: ShipmentStatus;
  lastUpdated: string;
  createdAt: string;
  incoterms: string;
  hsCode: string;
  vesselName?: string;
  bookingReference?: string;
  containerAllocation?: string;
  customsDeclarationNo?: string;
  exporterCompany?: string;
  forwarderCompany?: string;
  invoiceNumber?: string;
  invoiceValue?: string;
  currency?: string;
  paymentTerms?: string;
}

export interface ExtractedField {
  key: string;
  label: string;
  value: string;
  confidence: number;
  status: 'matched' | 'warning' | 'missing';
  note?: string;
}

export interface DocumentItem {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  name: string;
  type:
    | 'Commercial Invoice'
    | 'Packing List'
    | 'Bill of Lading'
    | 'Certificate of Origin'
    | 'Customs Declaration'
    | 'Phytosanitary Certificate'
    | 'Insurance Policy'
    | 'VGM Declaration'
    | 'Transport Receipt'
    | 'Proof of Delivery'
    | 'Shipping Instructions'
    | 'Cargo Manifest';
  fileName: string;
  fileSize: string;
  uploadDate: string;
  uploadedBy: string;
  uploadedByRole: StakeholderRole;
  processingStatus: 'Queued' | 'Completed' | 'Flagged';
  validationStatus: 'Passed' | 'Issues Found' | 'Pending';
  reviewStatus: DocumentStatus;
  missingFields: string[];
  errors: string[];
  extractedFields: ExtractedField[];
  reviewerNotes?: string;
  backendDocumentId?: string;
  version?: number;
  versionGroupId?: string;
  previousVersionId?: string;
}

export interface ChecklistItem {
  id: string;
  shipmentId: string;
  documentType: DocumentItem['type'];
  requiredBy: StakeholderRole;
  mandatory: boolean;
  status: 'Missing' | 'Uploaded' | 'Verified';
  documentId?: string;
}

export interface LogisticsTask {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  title: string;
  description: string;
  assignedStakeholder: string;
  assignedRole: StakeholderRole;
  dueDate: string;
  priority: TaskPriority;
  status: TaskStatus;
  createdAt: string;
}

export interface ActivityEvent {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  type: ActivityType;
  title: string;
  description: string;
  date: string;
  time: string;
  actorName: string;
  actorRole: StakeholderRole | 'ai_planner';
  actorCompany: string;
}

export interface PortOption {
  id: string;
  name: string;
  code: string;
  country: string;
  role: 'Origin' | 'Transshipment' | 'Destination';
  congestionLevel: 'Low' | 'Moderate' | 'Elevated';
  avgDwellHours: number;
  customsDigitization: string;
  recommended: boolean;
  rationale: string;
}

export interface RouteOption {
  id: string;
  name: string;
  mode: TransportMode;
  corridor: string;
  transitDays: number;
  reliabilityScore: number;
  estimatedCostIndex: string;
  transshipmentStops: number;
  co2EstimateTons: number;
  recommended: boolean;
  highlights: string;
  waypoints: string[];
}

export interface PartnerOption {
  id: string;
  company: string;
  role: StakeholderRole;
  headquarters: string;
  corridorExperience: string;
  onTimeRate: string;
  activeCapacity: string;
  recommended: boolean;
  rationale: string;
}

export interface AIPlan {
  shipmentId: string;
  generatedAt: string;
  cargoAnalysis: {
    summary: string;
    handlingClassification: string;
    containerRecommendation: string;
    planningConsiderations: string[];
  };
  ports: PortOption[];
  routes: RouteOption[];
  partners: PartnerOption[];
  planningSummary: {
    headline: string;
    recommendedStrategy: string;
    warnings: string[];
    considerations: string[];
  };
}

export interface BlockerAlert {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  title: string;
  category:
    | 'Missing Document'
    | 'Delayed Task'
    | 'Validation Issue'
    | 'Pending Stakeholder'
    | 'Shipment Blocker';
  severity: AlertSeverity;
  description: string;
  ownerRole: StakeholderRole;
  detectedAt: string;
  sourceMode: 'Live Workspace' | 'Simulated Scenario';
  resolved: boolean;
  recommendedAction: string;
  targetPath: string;
}

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant: 'success' | 'info' | 'warning' | 'error';
}

/* ============================================================================
   FIVE-ROLE DOMAIN MODELS (TRANSPORTER, FORWARDER QUOTES, CUSTOMS, LINER)
============================================================================ */

export type TransportStage =
  | 'Assignment Received'
  | 'Assignment Accepted'
  | 'Vehicle Dispatched'
  | 'Cargo Picked Up'
  | 'In Transit'
  | 'Reached Port'
  | 'Cargo Delivered';

export interface TransportUpdateLog {
  id: string;
  stage: TransportStage;
  timestamp: string;
  location: string;
  remarks: string;
  documentAttached?: string;
}

export interface TransportAssignment {
  id: string;
  assignmentCode: string;
  shipmentId: string;
  shipmentRef: string;
  exporter: string;
  cargoDescription: string;
  weightKg: number;
  packages: string;
  pickupLocation: string;
  deliveryLocation: string;
  pickupDate: string;
  deliveryDeadline: string;
  priority: TaskPriority;
  decision: 'Pending' | 'Accepted' | 'Rejected';
  rejectionReason?: string;
  stage: TransportStage;
  vehicleNumber: string;
  vehicleType: string;
  containerCapacity: string;
  driverName: string;
  driverPhone: string;
  specialInstructions: string;
  scheduleTime: string;
  updates: TransportUpdateLog[];
}

export interface FreightQuotation {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  exporterName: string;
  cargoType: string;
  origin: string;
  destination: string;
  weightKg: number;
  requiredDelivery: string;
  estimatedCost: string;
  transitDays: number;
  status: 'Pending' | 'Prepared' | 'Sent';
  notes: string;
}

export type ClearanceStatus =
  | 'Documents Pending'
  | 'Under Verification'
  | 'Declaration Prepared'
  | 'Submitted'
  | 'Examination Required'
  | 'Clearance Approved'
  | 'Clearance Rejected';

export interface ClearanceRecord {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  exporter: string;
  cargo: string;
  hsCode: string;
  commercialValue: string;
  destination: string;
  declarationRef: string;
  submissionDate: string;
  status: ClearanceStatus;
  pendingRequirement: string;
  clearanceDate: string;
  notes: string;
}

export type ContainerSizeType =
  | '20FT Standard'
  | '40FT Standard'
  | '40FT High Cube'
  | 'Refrigerated Container';

export interface BookingRequest {
  id: string;
  bookingRef: string;
  shipmentId: string;
  shipmentRef: string;
  exporter: string;
  forwarder: string;
  cargoDescription: string;
  weightKg: number;
  packages: string;
  originPort: string;
  destinationPort: string;
  preferredSailingDate: string;
  containerType: ContainerSizeType;
  specialInstructions: string;
  status: 'Pending' | 'Confirmed' | 'Rejected' | 'Info Requested';
  remarks?: string;
}

export interface ContainerAllocation {
  id: string;
  shipmentId: string;
  shipmentRef: string;
  bookingRef: string;
  containerNumber: string;
  containerType: ContainerSizeType;
  capacity: string;
  allocationStatus: 'Pending' | 'Allocated';
  gateInStatus: 'Not Arrived' | 'Gate-In Scheduled' | 'Gate-In Confirmed';
  allocationDate: string;
  gateInDeadline: string;
  remarks: string;
}

export type SailingStatus =
  | 'Scheduled'
  | 'Booking Open'
  | 'Booking Confirmed'
  | 'Departed'
  | 'In Transit'
  | 'Arrived'
  | 'Delayed';

export interface VesselSailing {
  id: string;
  vesselName: string;
  voyageNumber: string;
  originPort: string;
  destinationPort: string;
  etd: string;
  eta: string;
  atd: string;
  ata: string;
  status: SailingStatus;
  shipmentRefs: string[];
}

export type BillOfLadingStatus = 'Draft B/L' | 'B/L Under Review' | 'Final B/L Issued';

export interface BillOfLadingRecord {
  id: string;
  blNumber: string;
  shipmentId: string;
  shipmentRef: string;
  status: BillOfLadingStatus;
  shipper: string;
  consignee: string;
  notifyParty: string;
  vesselName: string;
  voyageNumber: string;
  portOfLoading: string;
  portOfDischarge: string;
  cargoDescription: string;
  packages: string;
  grossWeight: string;
  containerNumber: string;
  freightTerms: string;
  issueDate: string;
}

// =========================================================================
// Multi-Provider Logistics Ecosystem Types
// =========================================================================

export type ProviderCategory =
  | 'freight_forwarder'
  | 'customs_broker'
  | 'transporter'
  | 'shipping_line'
  | 'warehouse';

export type ServiceCategory =
  | 'freight_quotation'
  | 'customs_clearance'
  | 'cargo_transportation'
  | 'warehousing'
  | 'shipping_line_booking';

export type VerificationStatusType = 'verified' | 'pending_verification' | 'unverified';

export interface ProviderReview {
  review_id: string;
  author_name: string;
  rating: number;
  comment: string;
  created_at: string;
}

export interface ProviderAccount {
  provider_id: string;
  user_id: string;
  role: string;
  company_name: string;
  logo_initials: string;
  category: ProviderCategory;
  location: string;
  country: string;
  latitude: number;
  longitude: number;
  services_offered: string[];
  operating_regions: string[];
  trade_lanes: string[];
  supported_cargo_types: string[];
  contact_name: string;
  contact_email: string;
  contact_phone: string;
  verification_status: VerificationStatusType;
  rating: number | null;
  review_count: number;
  reviews: ProviderReview[];
  estimated_base_rate_inr?: number | null;
  avg_transit_days?: number | null;
  created_at: string;
}

export interface ProviderMatchResult {
  provider: ProviderAccount;
  is_recommended: boolean;
  match_score: number;
  match_reasons: string[];
}

export const SHIPMENT_MILESTONE_STAGES = [
  'SHIPMENT_CREATED',
  'REQUEST_SUBMITTED',
  'UNDER_REVIEW',
  'QUOTATION_SUBMITTED',
  'QUOTATION_ACCEPTED',
  'BOOKING_CONFIRMED',
  'CARGO_READY',
  'PICKUP_SCHEDULED',
  'CARGO_PICKED_UP',
  'PORT_RECEIVED',
  'CUSTOMS_CLEARED',
  'VESSEL_LOADED',
  'BILL_OF_LADING_ISSUED',
  'VESSEL_DEPARTED',
  'DESTINATION_ARRIVED',
  'IMPORT_CLEARED',
  'OUT_FOR_DELIVERY',
  'DELIVERED',
  'SHIPMENT_CLOSED',
] as const;

export type ShipmentMilestoneStage = (typeof SHIPMENT_MILESTONE_STAGES)[number];

export interface AssignedProviderSlot {
  category: ProviderCategory;
  provider_id: string;
  provider_user_id: string;
  company_name: string;
  assigned_by: string;
  assigned_at: string;
  quotation_id?: string | null;
  status: 'assigned' | 'completed';
}

export interface MilestoneHistoryEntry {
  stage: ShipmentMilestoneStage;
  responsible_provider_id?: string | null;
  responsible_provider_name: string;
  responsible_role: string;
  updated_by_user_id: string;
  notes: string;
  updated_at: string;
}

export interface EcosystemShipmentRecord {
  shipment_id: string;
  shipment_name: string;
  exporter_id: string;
  exporter_name: string;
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
  current_milestone: ShipmentMilestoneStage;
  milestone_history: MilestoneHistoryEntry[];
  assigned_providers: Partial<Record<ProviderCategory, AssignedProviderSlot>>;
  created_at: string;
  updated_at: string;
}

export type ServiceRequestStatus =
  | 'pending'
  | 'accepted'
  | 'rejected'
  | 'info_requested'
  | 'quotation_submitted'
  | 'selected'
  | 'closed';

export interface ServiceRequestRecord {
  request_id: string;
  shipment_id: string;
  shipment_name: string;
  exporter_id: string;
  exporter_name: string;
  service_category: ServiceCategory;
  provider_id: string;
  provider_user_id: string;
  provider_name: string;
  origin: string;
  destination: string;
  cargo_summary: string;
  required_service_date: string;
  additional_instructions: string;
  status: ServiceRequestStatus;
  provider_response_note: string;
  created_at: string;
  updated_at: string;
}

export type QuotationStatus = 'submitted' | 'accepted' | 'unselected' | 'withdrawn';

export interface QuotationRecord {
  quotation_id: string;
  service_request_id: string;
  shipment_id: string;
  provider_id: string;
  provider_user_id: string;
  provider_name: string;
  currency: string;
  total_cost: number;
  transit_time_days: number;
  service_details: string;
  included_charges: string[];
  excluded_charges: string[];
  validity_until: string;
  terms: string;
  status: QuotationStatus;
  created_at: string;
  decided_at?: string | null;
}

export type EcosystemDocumentType =
  | 'proforma_invoice'
  | 'commercial_invoice'
  | 'packing_list'
  | 'purchase_order'
  | 'certificate_of_origin'
  | 'shipping_bill'
  | 'let_export_order'
  | 'vgm_declaration'
  | 'shipping_instructions'
  | 'gate_in_receipt'
  | 'bill_of_lading'
  | 'arrival_notice'
  | 'delivery_order'
  | 'proof_of_delivery';

export type EcosystemDocumentStatus =
  | 'PENDING'
  | 'UPLOADED'
  | 'UNDER_REVIEW'
  | 'APPROVED'
  | 'REJECTED'
  | 'SUPERSEDED';

export interface EcosystemDocumentRecord {
  document_id: string;
  shipment_id: string;
  document_type: EcosystemDocumentType;
  file_name: string;
  mime_type: string;
  file_size_bytes: number;
  version: number;
  previous_document_id?: string | null;
  status: EcosystemDocumentStatus;
  uploaded_by_user_id: string;
  uploaded_by_name: string;
  uploaded_by_role: string;
  uploaded_at: string;
  summary: string;
  review_note: string;
  allowed_categories: ProviderCategory[];
  requires_authorized_external_issuance: boolean;
  issuance_notice?: string | null;
}

export interface MilestoneDocumentEligibility {
  document_type: EcosystemDocumentType;
  label: string;
  eligible: boolean;
  required_stage: ShipmentMilestoneStage;
  reason: string;
  external_issuer_note?: string | null;
}

export interface WarehouseOperationRecord {
  operation_id: string;
  shipment_id: string;
  provider_id: string;
  provider_name: string;
  operation_type: 'cargo_receiving' | 'storage_update' | 'cargo_release';
  bay_location: string;
  packages_received: number;
  temperature_c?: number | null;
  humidity_pct?: number | null;
  storage_status: 'awaiting_cargo' | 'received' | 'in_storage' | 'released';
  remarks: string;
  recorded_by_user_id: string;
  recorded_at: string;
}

export interface ShipmentCommunicationMessage {
  message_id: string;
  shipment_id: string;
  sender_user_id: string;
  sender_name: string;
  sender_role: string;
  message_type: 'chat' | 'document_query' | 'task_assignment' | 'task_acknowledgement';
  body: string;
  document_id?: string | null;
  target_provider_category?: ProviderCategory | null;
  task_title?: string | null;
  acknowledged: boolean;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  created_at: string;
}

export interface EcosystemNotificationRecord {
  notification_id: string;
  recipient_user_id: string;
  recipient_role: string;
  shipment_id: string;
  category: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface ShipmentActivityEntry {
  activity_id: string;
  shipment_id: string;
  actor_user_id: string;
  actor_name: string;
  actor_role: string;
  action: string;
  description: string;
  created_at: string;
}

export interface EcosystemOverviewResponse {
  shipments: EcosystemShipmentRecord[];
  service_requests: ServiceRequestRecord[];
  quotations: QuotationRecord[];
  documents: EcosystemDocumentRecord[];
  warehouse_operations: WarehouseOperationRecord[];
  messages: ShipmentCommunicationMessage[];
  notifications: EcosystemNotificationRecord[];
  activity: ShipmentActivityEntry[];
}
