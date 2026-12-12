export interface ChatSourceReference {
  document_id: string;
  filename: string;
  page?: number | null;
  source_type?:
    | 'document'
    | 'shipment_plan'
    | 'blocker'
    | 'update'
    | 'task'
    | 'activity'
    | 'review';
  document_type?: string | null;
  upload_timestamp?: string | null;
  processing_status?: string | null;
  validation_status?: string | null;
  download_url?: string | null;
  snippet?: string | null;
}

export interface ChatDocumentItem {
  document_id: string;
  shipment_id: string;
  filename: string;
  document_type: string;
  upload_timestamp: string;
  processing_status: string;
  validation_status: string;
  is_latest?: boolean;
  version_label?: string;
  download_url?: string;
}

export interface ChatShipmentSummary {
  shipment_id: string;
  planning_status?: string;
  origin_port?: string | null;
  destination_port?: string | null;
  cargo_type?: string;
  container_number?: string;
  expected_delivery_date?: string | null;
  active_blocker_count?: number;
}

export interface ChatTrackingData {
  shipment_id: string;
  live_carrier_tracking_integrated?: boolean;
  tracking_note?: string;
  current_recorded_status?: string;
  origin?: string | null;
  destination?: string | null;
  events?: Array<{
    timestamp: string;
    event_type: string;
    description: string;
    actor?: string;
  }>;
}

export interface ChatPartiesData {
  shipment_id: string;
  parties: Record<
    string,
    Array<{
      value: string;
      source: string;
    }>
  >;
  conflicts?: Record<string, boolean>;
}

export interface ChatBlockerItem {
  blocker_id: string;
  title: string;
  description: string;
  severity: string;
  status: string;
  recommended_action?: string | null;
}

export interface ChatUpdateItem {
  update_id: string;
  title: string;
  message: string;
  category: string;
  severity: string;
  created_at: string;
}

export interface ChatStructuredData {
  documents?: ChatDocumentItem[];
  shipment?: ChatShipmentSummary;
  tracking?: ChatTrackingData;
  parties?: ChatPartiesData;
  blockers?: ChatBlockerItem[];
  updates?: ChatUpdateItem[];
}

export interface ChatRequestPayload {
  shipment_id?: string | null;
  question: string;
  conversation_id?: string | null;
}

export interface ChatResponsePayload {
  answer: string;
  intent?: string;
  data?: ChatStructuredData;
  sources: ChatSourceReference[];
  conversation_id: string;
  shipment_id?: string | null;
  model_used?: string;
  warnings?: string[];
  timestamp?: string;
}

import { VoiceCommandResponse } from '../services/automationApi';

export interface ChatUiMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  intent?: string;
  data?: ChatStructuredData;
  voiceExecution?: VoiceCommandResponse;
  sources?: ChatSourceReference[];
  warnings?: string[];
  isError?: boolean;
}
