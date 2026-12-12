import { toBackendRole } from '../lib/roles';
import {
  AIPlan,
  BlockerAlert,
  PartnerOption,
  PortOption,
  RouteOption,
  Shipment,
  StakeholderRole,
} from '../types';
import { getSessionAuthToken } from './ecosystemApi';

export const USE_MOCK_DATA =
  String(import.meta.env.VITE_USE_MOCK ?? '')
    .trim()
    .toLowerCase() === 'true';

export const USE_DEV_HEADERS =
  String(import.meta.env.VITE_DEV_HEADERS ?? '')
    .trim()
    .toLowerCase() === 'true';

const SESSION_TOKEN_KEY = 'logiconnect_access_token';
let inMemoryAuthToken: string | null = null;

export function getAuthToken(): string | null {
  if (inMemoryAuthToken) {
    return inMemoryAuthToken;
  }
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      const stored = window.sessionStorage.getItem(SESSION_TOKEN_KEY);
      if (stored) {
        inMemoryAuthToken = stored;
        return stored;
      }
    }
  } catch {
    // sessionStorage unavailable
  }
  return null;
}

export function setAuthToken(token: string | null): void {
  const normalized = token?.trim() || null;
  inMemoryAuthToken = normalized;
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      if (normalized) {
        window.sessionStorage.setItem(SESSION_TOKEN_KEY, normalized);
      } else {
        window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
      }
    }
  } catch {
    // sessionStorage unavailable
  }
}

export function clearAuthToken(): void {
  setAuthToken(null);
}

export class BackendApiError extends Error {
  status: number;
  isNetworkError: boolean;

  constructor(message: string, status = 500, isNetworkError = false) {
    super(message);
    this.name = 'BackendApiError';
    this.status = status;
    this.isNetworkError = isNetworkError;
  }
}

export type ApiToastPayload = {
  title: string;
  description?: string;
  variant: 'success' | 'info' | 'warning' | 'error';
};

type ApiToastHandler = (toast: ApiToastPayload) => void;
type BackendOfflineListener = (offline: boolean, reason?: string) => void;

let apiToastHandler: ApiToastHandler | null = null;
let backendOfflineListener: BackendOfflineListener | null = null;

export function registerApiToastHandler(handler: ApiToastHandler | null): void {
  apiToastHandler = handler;
}

export function registerBackendOfflineListener(listener: BackendOfflineListener | null): void {
  backendOfflineListener = listener;
}

export function notifyBackendOffline(offline: boolean, reason?: string): void {
  backendOfflineListener?.(offline, reason);
}

export function buildAuthHeaders(
  actorId?: string,
  role?: StakeholderRole,
  extra?: Record<string, string>
): Record<string, string> {
  const headers: Record<string, string> = {};
  const token = getAuthToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (USE_DEV_HEADERS && actorId && role) {
    headers['X-Dev-Actor'] = actorId;
    headers['X-Dev-Role'] = toBackendRole(role);
  }
  if (extra) {
    Object.assign(headers, extra);
  }
  return headers;
}

export interface ApiRequestOptions extends RequestInit {
  actorId?: string;
  role?: StakeholderRole;
  timeoutMs?: number;
  suppressErrorToast?: boolean;
}

export async function apiRequest<T>(
  url: string,
  options: ApiRequestOptions = {}
): Promise<T> {
  const {
    actorId,
    role,
    timeoutMs = 30000,
    suppressErrorToast = false,
    headers: rawHeaders,
    ...fetchInit
  } = options;

  const extraHeaders: Record<string, string> = {};
  if (rawHeaders instanceof Headers) {
    rawHeaders.forEach((v, k) => {
      extraHeaders[k] = v;
    });
  } else if (Array.isArray(rawHeaders)) {
    for (const [k, v] of rawHeaders) {
      extraHeaders[k] = v;
    }
  } else if (rawHeaders) {
    Object.assign(extraHeaders, rawHeaders as Record<string, string>);
  }

  const headers = buildAuthHeaders(actorId, role, extraHeaders);
  const controller = new AbortController();
  const timer =
    typeof window !== 'undefined'
      ? window.setTimeout(() => controller.abort(), timeoutMs)
      : undefined;

  let res: Response;
  try {
    res = await fetch(url, {
      ...fetchInit,
      headers,
      signal: fetchInit.signal ?? controller.signal,
    });
  } catch (err) {
    if (timer !== undefined) window.clearTimeout(timer);
    const isTimeout = err instanceof DOMException && err.name === 'AbortError';
    const message = isTimeout
      ? `Request timed out calling ${url}.`
      : 'Backend offline - unable to reach the LogiTHON API server.';
    notifyBackendOffline(true, message);
    if (!suppressErrorToast) {
      apiToastHandler?.({
        title: 'Backend request failed',
        description: message,
        variant: 'error',
      });
    }
    throw new BackendApiError(message, isTimeout ? 504 : 0, true);
  }
  if (timer !== undefined) window.clearTimeout(timer);

  if (!res.ok) {
    let message = `API ${res.status}: ${res.statusText || 'Request failed'}`;
    try {
      const contentType = res.headers.get('content-type') || '';
      if (contentType.includes('application/json')) {
        const body = (await res.json()) as {
          message?: string;
          detail?: string;
        };
        if (body.message || body.detail) {
          message = body.message || body.detail || message;
        }
      } else {
        const errText = await res.text();
        if (errText) message = `API ${res.status}: ${errText}`;
      }
    } catch {
      // keep default status message
    }

    const isUnavailable = res.status === 502 || res.status === 503 || res.status === 504;
    if (isUnavailable) {
      notifyBackendOffline(true, message);
    }
    if (!suppressErrorToast) {
      apiToastHandler?.({
        title: `Request failed (HTTP ${res.status})`,
        description: message,
        variant: 'error',
      });
    }
    throw new BackendApiError(message, res.status, isUnavailable);
  }

  notifyBackendOffline(false);
  return (await res.json()) as T;
}

export interface DemoLoginResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  user_id: string;
  email: string;
  name: string;
  company: string;
  role: string;
  avatar_initials: string;
}

export async function demoLoginApi(
  email: string,
  password: string
): Promise<DemoLoginResponse> {
  const data = await apiRequest<DemoLoginResponse>('/auth/demo-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  setAuthToken(data.access_token);
  return data;
}

export interface BackendHealth {
  status: 'ok';
  service: string;
  version: string;
  data_backend: string;
  llm_enabled: boolean;
}

export interface BackendCoordinationResult {
  shipment_id: string | null;
  rounds_executed: number;
  coordinator_processed: number;
  documents_processed: number;
  blocker_deliveries_processed: number;
  update_deliveries_processed: number;
  remaining_pending_deliveries: Record<string, number>;
  more_work_available: boolean;
}

export interface BackendUpdateItem {
  update_id: string;
  shipment_id: string;
  event_type: string;
  category: string;
  severity: string;
  title: string;
  message: string;
  created_at: string;
}

export interface BackendBlockerItem {
  blocker_id: string;
  shipment_id: string;
  category: string;
  severity: string;
  risk_nature: string;
  status: string;
  title: string;
  description: string;
  recommended_next_action?: string;
  detected_at: string;
}

export interface BackendDocumentMetadata {
  document_id: string;
  shipment_id: string;
  original_filename: string;
  document_type?: string;
  file_format?: string;
  mime_type?: string;
  file_size?: number;
  upload_timestamp?: string;
  uploaded_by?: string;
  processing_status: string;
  validation_status: string;
  extraction_status?: string;
  review_required?: boolean;
  last_error?: string | null;
  version?: number;
  version_group_id?: string | null;
  previous_version_id?: string | null;
}

export interface BackendExtractedFieldItem {
  value: unknown;
  confidence?: number;
  review_required?: boolean;
  review_status?: string;
}

export interface BackendDocumentExtraction {
  document_id: string;
  fields?: Record<string, BackendExtractedFieldItem>;
  warnings?: string[];
}

export interface BackendValidationIssue {
  code?: string;
  severity?: string;
  field_name?: string | null;
  message: string;
}

export interface BackendDocumentValidation {
  document_id?: string;
  validation_status?: string;
  issues?: BackendValidationIssue[];
  missing_fields?: string[];
  mismatches?: string[];
  warnings?: string[];
}

export interface BackendDocumentResponse {
  metadata: BackendDocumentMetadata;
  extraction?: BackendDocumentExtraction | null;
  validation?: BackendDocumentValidation | null;
}

export interface BackendDocumentVersionHistory {
  document_id: string;
  shipment_id: string;
  versions: BackendDocumentMetadata[];
}

function buildHeaders(
  actorId: string,
  role: StakeholderRole,
  extra?: Record<string, string>
): Record<string, string> {
  const token = getSessionAuthToken();
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    'X-Dev-Actor': actorId,
    'X-Dev-Role': toBackendRole(role),
    ...extra,
  };
}

async function safeJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const errText = await res.text().catch(() => res.statusText);
    throw new Error(`API ${res.status}: ${errText}`);
  }
  return res.json() as Promise<T>;
}

export async function checkBackendHealth(): Promise<BackendHealth | null> {
  if (USE_MOCK_DATA) {
    notifyBackendOffline(false);
    return null;
  }
  try {
    const data = await apiRequest<BackendHealth>('/api/v1/health', {
      timeoutMs: 2500,
      suppressErrorToast: true,
    });
    return data;
  } catch (err) {
    const msg = err instanceof Error ? err.message : 'Health check failed.';
    notifyBackendOffline(true, msg);
    return null;
  }
}

export async function generateBackendPlan(
  shipment: Shipment,
  actorId: string,
  role: StakeholderRole
): Promise<AIPlan | null> {
  if (role !== 'exporter') {
    return null;
  }
  try {
    const mode =
      shipment.transportMode === 'Air Freight'
        ? 'air'
        : shipment.transportMode === 'Sea Freight'
          ? 'sea'
          : 'auto';

    const exporterActorId = actorId;

  const payload = {
    exporter_id: exporterActorId,
    shipment_id: shipment.reference,
    cargo_location: `${shipment.originLocation}, ${shipment.originCountry}`,
    destination: `${shipment.destinationLocation}, ${shipment.destinationCountry}`,
    product_description: `${shipment.name} — ${shipment.cargoDescription}`,
    package_count: 20,
    package_type: shipment.packagingType,
    total_weight_kg: shipment.weightKg,
    cargo_ready_date: shipment.expectedDeparture,
    shipping_mode: mode,
    urgency: shipment.status === 'Action Required' ? 'urgent' : 'standard',
    temperature_controlled: shipment.specialRequirements.some(
      (r) => r.toLowerCase().includes('temp') || r.toLowerCase().includes('cold')
    ),
    hazardous: shipment.specialRequirements.some(
      (r) => r.toLowerCase().includes('un') || r.toLowerCase().includes('danger')
    ),
    include_llm_summary: false,
  };

  interface BackendPlanResp {
    shipment_id: string;
    shipment_analysis: {
      cargo_category: string;
      recommended_mode: string;
      load_type_hint?: string;
      sea_wm_basis?: string;
      missing_information: string[];
    };
    origin_port_recommendations: Array<{
      port_id: string;
      port_name: string;
      port_code: string;
      country: string;
      match_score: number;
      reason: string;
    }>;
    destination_port_recommendations: Array<{
      port_id: string;
      port_name: string;
      port_code: string;
      country: string;
      match_score: number;
      reason: string;
    }>;
    route_recommendations: Array<{
      route_id: string;
      origin_port_code: string;
      destination_port_code: string;
      mode: string;
      route_type: string;
      transshipment_ports: string[];
      transshipment_count?: number | null;
      estimated_transit_days_min?: number | null;
      estimated_transit_days_max?: number | null;
      match_score: number;
      reason: string;
    }>;
    partner_recommendations: {
      freight_forwarders: Array<{
        partner_id: string;
        organization_name: string;
        service_areas: string[];
        match_score: number;
        reason: string;
      }>;
      origin_customs_brokers: Array<{
        partner_id: string;
        organization_name: string;
        service_areas: string[];
        match_score: number;
        reason: string;
      }>;
      transporters: Array<{
        partner_id: string;
        organization_name: string;
        service_areas: string[];
        match_score: number;
        reason: string;
      }>;
      partner_recommendations: {
        freight_forwarders: Array<{
          partner_id: string;
          organization_name: string;
          service_areas: string[];
          match_score: number;
          reason: string;
        }>;
        origin_customs_brokers: Array<{
          partner_id: string;
          organization_name: string;
          service_areas: string[];
          match_score: number;
          reason: string;
        }>;
        transporters: Array<{
          partner_id: string;
          organization_name: string;
          service_areas: string[];
          match_score: number;
          reason: string;
        }>;
      };
      summary?: string | null;
      warnings: string[];
      next_steps: string[];
    }

    const data = await safeJson<BackendPlanResp>(res);

    const ports: PortOption[] = [
      ...data.origin_port_recommendations.map((p, i) => ({
        id: p.port_id,
        name: p.port_name,
        code: p.port_code,
        country: p.country,
        role: 'Origin' as const,
        congestionLevel: 'Low' as const,
        avgDwellHours: 18 + i * 4,
        customsDigitization: 'ICEGATE / Automated EDI',
        recommended: i === 0,
        rationale: `${p.reason} (Agent Score: ${p.match_score.toFixed(1)}/100)`,
      })),
      ...data.destination_port_recommendations.map((p, i) => ({
        id: p.port_id,
        name: p.port_name,
        code: p.port_code,
        country: p.country,
        role: 'Destination' as const,
        congestionLevel: 'Low' as const,
        avgDwellHours: 16 + i * 5,
        customsDigitization: 'Automated Pre-Arrival Clearance',
        recommended: i === 0,
        rationale: `${p.reason} (Agent Score: ${p.match_score.toFixed(1)}/100)`,
      })),
    ];

    const routes: RouteOption[] = data.route_recommendations.map((r, i) => ({
      id: r.route_id,
      name: `${r.origin_port_code} → ${r.destination_port_code} (${r.route_type})`,
      mode: r.mode === 'air' ? 'Air Freight' : 'Sea Freight',
      corridor: `${r.origin_port_code} → ${
        r.transshipment_ports.length > 0 ? `${r.transshipment_ports.join(' → ')} → ` : ''
      }${r.destination_port_code}`,
      transitDays: r.estimated_transit_days_min ?? 18 + i * 4,
      reliabilityScore: Math.round(r.match_score),
      estimatedCostIndex: i === 0 ? 'Advisory Primary' : 'Alternative Option',
      transshipmentStops: r.transshipment_count ?? r.transshipment_ports.length,
      co2EstimateTons: Number((shipment.weightKg / 1000 * (0.45 + i * 0.12)).toFixed(2)),
      recommended: i === 0,
      highlights: `${r.reason} (Match ${r.match_score.toFixed(1)}/100)`,
      waypoints: [r.origin_port_code, ...r.transshipment_ports, r.destination_port_code],
    }));

    // Never expose fictional catalog partners from partners.json as real providers
    const partners: PartnerOption[] = [];

    return {
      shipmentId: shipment.id,
      generatedAt: new Date().toISOString().slice(0, 16).replace('T', ' '),
      cargoAnalysis: {
        summary:
          data.shipment_analysis.load_type_hint ??
          `${data.shipment_analysis.cargo_category} via ${data.shipment_analysis.recommended_mode}`,
        handlingClassification: data.shipment_analysis.cargo_category,
        containerRecommendation:
          data.shipment_analysis.sea_wm_basis ?? shipment.packagingType,
        planningConsiderations: data.next_steps,
      },
      ports,
      routes,
      partners,
      planningSummary: {
        headline:
          data.summary ??
          `LangGraph Planning Agent generated ${routes.length} routes & ${ports.length} ports`,
        recommendedStrategy:
          routes[0]?.highlights ?? 'Advisory plan generated by backend LogisticsPlanningAgent.',
        warnings: data.warnings,
        considerations: data.next_steps,
      },
    };
    summary?: string | null;
    warnings: string[];
    next_steps: string[];
  }

  const data = await apiRequest<BackendPlanResp>('/api/v1/planning/generate', {
    method: 'POST',
    actorId: exporterActorId,
    role: 'exporter',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });

  const ports: PortOption[] = [
    ...data.origin_port_recommendations.map((p, i) => ({
      id: p.port_id,
      name: p.port_name,
      code: p.port_code,
      country: p.country,
      role: 'Origin' as const,
      congestionLevel: 'Low' as const,
      avgDwellHours: 18 + i * 4,
      customsDigitization: 'ICEGATE / Automated EDI',
      recommended: i === 0,
      rationale: `${p.reason} (Agent Score: ${p.match_score.toFixed(1)}/100)`,
    })),
    ...data.destination_port_recommendations.map((p, i) => ({
      id: p.port_id,
      name: p.port_name,
      code: p.port_code,
      country: p.country,
      role: 'Destination' as const,
      congestionLevel: 'Low' as const,
      avgDwellHours: 16 + i * 5,
      customsDigitization: 'Automated Pre-Arrival Clearance',
      recommended: i === 0,
      rationale: `${p.reason} (Agent Score: ${p.match_score.toFixed(1)}/100)`,
    })),
  ];

  const routes: RouteOption[] = data.route_recommendations.map((r, i) => ({
    id: r.route_id,
    name: `${r.origin_port_code} → ${r.destination_port_code} (${r.route_type})`,
    mode: r.mode === 'air' ? 'Air Freight' : 'Sea Freight',
    corridor: `${r.origin_port_code} → ${
      r.transshipment_ports.length > 0 ? `${r.transshipment_ports.join(' → ')} → ` : ''
    }${r.destination_port_code}`,
    transitDays: r.estimated_transit_days_min ?? 18 + i * 4,
    reliabilityScore: Math.round(r.match_score),
    estimatedCostIndex: i === 0 ? 'Advisory Primary' : 'Alternative Option',
    transshipmentStops: r.transshipment_count ?? r.transshipment_ports.length,
    co2EstimateTons: Number(((shipment.weightKg / 1000) * (0.45 + i * 0.12)).toFixed(2)),
    recommended: i === 0,
    highlights: `${r.reason} (Match ${r.match_score.toFixed(1)}/100)`,
    waypoints: [r.origin_port_code, ...r.transshipment_ports, r.destination_port_code],
  }));

  const partners: PartnerOption[] = [
    ...data.partner_recommendations.freight_forwarders.map((pt, i) => ({
      id: pt.partner_id,
      company: pt.organization_name,
      role: 'freight_forwarder' as const,
      headquarters: pt.service_areas[0] ?? 'Chennai',
      corridorExperience: `Match ${pt.match_score.toFixed(0)}/100`,
      onTimeRate: 'Advisory Demo',
      activeCapacity: 'Demo Directory',
      recommended: i === 0,
      rationale: pt.reason,
    })),
    ...data.partner_recommendations.origin_customs_brokers.map((pt, i) => ({
      id: pt.partner_id,
      company: pt.organization_name,
      role: 'customs' as const,
      headquarters: pt.service_areas[0] ?? 'Chennai',
      corridorExperience: `Match ${pt.match_score.toFixed(0)}/100`,
      onTimeRate: 'Advisory Demo',
      activeCapacity: 'Demo Directory',
      recommended: i === 0,
      rationale: pt.reason,
    })),
    ...data.partner_recommendations.transporters.map((pt, i) => ({
      id: pt.partner_id,
      company: pt.organization_name,
      role: 'transporter' as const,
      headquarters: pt.service_areas[0] ?? 'Chennai',
      corridorExperience: `Match ${pt.match_score.toFixed(0)}/100`,
      onTimeRate: 'Advisory Demo',
      activeCapacity: 'Demo Directory',
      recommended: i === 0,
      rationale: pt.reason,
    })),
  ];

  return {
    shipmentId: shipment.id,
    generatedAt: new Date().toISOString().slice(0, 16).replace('T', ' '),
    cargoAnalysis: {
      summary:
        data.shipment_analysis.load_type_hint ??
        `${data.shipment_analysis.cargo_category} via ${data.shipment_analysis.recommended_mode}`,
      handlingClassification: data.shipment_analysis.cargo_category,
      containerRecommendation:
        data.shipment_analysis.sea_wm_basis ?? shipment.packagingType,
      planningConsiderations: data.next_steps,
    },
    ports,
    routes,
    partners,
    planningSummary: {
      headline:
        data.summary ??
        `LangGraph Planning Agent generated ${routes.length} routes & ${ports.length} ports`,
      recommendedStrategy:
        routes[0]?.highlights ?? 'Advisory plan generated by backend LogisticsPlanningAgent.',
      warnings: data.warnings,
      considerations: data.next_steps,
    },
  };
}

export async function ensureBackendShipmentSeeded(
  shipment: Shipment,
  actorId: string,
  role: StakeholderRole
): Promise<boolean> {
  if (role !== 'exporter') {
    return true;
  }
  const plan = await generateBackendPlan(shipment, actorId, role);
  return Boolean(plan);
}

export async function createBackendTask(
  shipmentRef: string,
  title: string,
  description: string,
  dueDate: string,
  priority: string,
  actorId: string,
  role: StakeholderRole
): Promise<boolean> {
  const mappedPriority = priority.toLowerCase();
  await apiRequest(`/api/v1/planning/${encodeURIComponent(shipmentRef)}/tasks`, {
    method: 'POST',
    actorId,
    role,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title,
      description,
      created_by: actorId,
      assigned_to: actorId,
      due_date: dueDate || undefined,
      priority: ['low', 'medium', 'high', 'urgent'].includes(mappedPriority)
        ? mappedPriority
        : 'medium',
    }),
  });
  return true;
}

const TERMINAL_DOC_STATUSES = new Set([
  'processed',
  'validated',
  'needs_review',
  'validation_failed',
  'processing_failed',
  'quarantined',
  'extracted',
]);

export async function pollDocumentUntilProcessed(
  documentId: string,
  actorId: string,
  role: StakeholderRole,
  options?: { maxAttempts?: number; intervalMs?: number }
): Promise<BackendDocumentResponse> {
  const maxAttempts = options?.maxAttempts ?? 15;
  const intervalMs = options?.intervalMs ?? 500;

  let metadata = await apiRequest<BackendDocumentMetadata>(
    `/api/v1/documents/${encodeURIComponent(documentId)}`,
    { actorId, role }
  );

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const statusLower = metadata.processing_status.toLowerCase();
    if (TERMINAL_DOC_STATUSES.has(statusLower)) {
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
    metadata = await apiRequest<BackendDocumentMetadata>(
      `/api/v1/documents/${encodeURIComponent(documentId)}`,
      { actorId, role }
    );
  }

  let validation: BackendDocumentValidation | null = null;
  let extraction: BackendDocumentExtraction | null = null;

  if (
    metadata.processing_status.toLowerCase() !== 'quarantined' &&
    metadata.processing_status.toLowerCase() !== 'processing_failed'
  ) {
    try {
      validation = await apiRequest<BackendDocumentValidation>(
        `/api/v1/documents/${encodeURIComponent(documentId)}/validation`,
        { actorId, role, suppressErrorToast: true }
      );
    } catch {
      // Validation may not exist if processing failed early
    }
    try {
      extraction = await apiRequest<BackendDocumentExtraction>(
        `/api/v1/documents/${encodeURIComponent(documentId)}/extraction`,
        { actorId, role, suppressErrorToast: true }
      );
    } catch {
      // Extraction may not exist if processing failed early
    }
  }

  return { metadata, validation, extraction };
}

async function uploadFileToBackendOrS3(
  shipmentRef: string,
  file: File,
  actorId: string,
  role: StakeholderRole,
  replacesDocumentId?: string
): Promise<BackendDocumentMetadata> {
  try {
    const presign = await apiRequest<{
      upload_url: string;
      object_key: string;
      method: 'PUT';
      headers: Record<string, string>;
      canonical_mime_type: string;
      safe_filename: string;
    }>(`/api/v1/shipments/${encodeURIComponent(shipmentRef)}/documents/presign`, {
      method: 'POST',
      actorId,
      role,
      suppressErrorToast: true,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        filename: file.name,
        content_type: file.type || 'application/octet-stream',
        file_size: file.size,
        ...(replacesDocumentId ? { replaces_document_id: replacesDocumentId } : {}),
      }),
    });

    const putRes = await fetch(presign.upload_url, {
      method: presign.method,
      headers: presign.headers,
      body: file,
    });
    if (!putRes.ok) {
      throw new BackendApiError(
        `Direct S3 upload failed (HTTP ${putRes.status}).`,
        putRes.status,
        false
      );
    }

    return await apiRequest<BackendDocumentMetadata>(
      `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/documents/confirm`,
      {
        method: 'POST',
        actorId,
        role,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          object_key: presign.object_key,
          filename: presign.safe_filename,
          content_type: presign.canonical_mime_type,
          file_size: file.size,
          auto_process: true,
          ...(replacesDocumentId ? { replaces_document_id: replacesDocumentId } : {}),
        }),
      }
    );
  } catch (err) {
    // Fallback to multipart backend upload when backend is running in local storage mode
    if (
      err instanceof BackendApiError &&
      err.message.toLowerCase().includes('document_storage_backend=s3')
    ) {
      const form = new FormData();
      form.append('file', file);
      const endpoint = replacesDocumentId
        ? `/api/v1/documents/${encodeURIComponent(replacesDocumentId)}/versions?auto_process=true`
        : `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/documents?auto_process=true`;
      return await apiRequest<BackendDocumentMetadata>(endpoint, {
        method: 'POST',
        actorId,
        role,
        body: form,
      });
    }
    throw err;
  }
}

export async function uploadAndProcessBackendDocument(
  shipmentRef: string,
  file: File,
  actorId: string,
  role: StakeholderRole
): Promise<BackendDocumentResponse> {
  const meta = await uploadFileToBackendOrS3(shipmentRef, file, actorId, role);

  if (meta.processing_status.toLowerCase() === 'uploaded') {
    await apiRequest(
      `/api/v1/documents/${encodeURIComponent(meta.document_id)}/process`,
      {
        method: 'POST',
        actorId,
        role,
      }
    );
  }

  return pollDocumentUntilProcessed(meta.document_id, actorId, role);
}

export async function uploadCorrectedDocumentVersionApi(
  documentId: string,
  file: File,
  actorId: string,
  role: StakeholderRole,
  shipmentRef?: string
): Promise<BackendDocumentResponse> {
  let meta: BackendDocumentMetadata;
  if (shipmentRef) {
    meta = await uploadFileToBackendOrS3(shipmentRef, file, actorId, role, documentId);
  } else {
    const form = new FormData();
    form.append('file', file);
    meta = await apiRequest<BackendDocumentMetadata>(
      `/api/v1/documents/${encodeURIComponent(documentId)}/versions?auto_process=true`,
      {
        method: 'POST',
        actorId,
        role,
        body: form,
      }
    );
  }

  return pollDocumentUntilProcessed(meta.document_id, actorId, role);
}

export async function getDocumentDownloadUrlApi(
  documentId: string,
  actorId: string,
  role: StakeholderRole
): Promise<{
  document_id: string;
  download_url: string;
  expires_in_seconds: number;
  filename: string;
  mime_type: string;
}> {
  return apiRequest(
    `/api/v1/documents/${encodeURIComponent(documentId)}/download-url`,
    { actorId, role }
  );
}

export async function fetchDocumentVersionHistoryApi(
  documentId: string,
  actorId: string,
  role: StakeholderRole
): Promise<BackendDocumentVersionHistory> {
  return apiRequest<BackendDocumentVersionHistory>(
    `/api/v1/documents/${encodeURIComponent(documentId)}/versions`,
    { actorId, role }
  );
}

export async function reviewBackendDocumentApi(
  documentId: string,
  payload: BackendDocumentReviewPayload,
  actorId: string,
  role: StakeholderRole
): Promise<BackendDocumentResponse> {
  const res = await apiRequest<{
    document: BackendDocumentMetadata;
    extraction?: BackendDocumentExtraction | null;
    validation?: BackendValidationIssue[] | BackendDocumentValidation | null;
  }>(`/api/v1/documents/${encodeURIComponent(documentId)}/review`, {
    method: 'PATCH',
    actorId,
    role,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });

  return {
    metadata: res.document,
    extraction: res.extraction ?? null,
    validation: Array.isArray(res.validation)
      ? { issues: res.validation }
      : (res.validation ?? null),
  };
}

export async function analyzeBackendBlockers(
  shipmentRef: string,
  shipmentId: string,
  actorId: string,
  role: StakeholderRole
): Promise<BlockerAlert[]> {
  const data = await apiRequest<{ blockers: BackendBlockerItem[] }>(
    `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/blockers/analyze`,
    {
      method: 'POST',
      actorId,
      role,
    }
  );

  return data.blockers.map((b) => ({
    id: b.blocker_id,
    shipmentId,
    shipmentRef,
    title: b.title,
    category: 'Shipment Blocker',
    severity:
      b.severity.toUpperCase() === 'CRITICAL'
        ? 'Critical'
        : b.severity.toUpperCase() === 'HIGH'
          ? 'High'
          : b.severity.toUpperCase() === 'MEDIUM'
            ? 'Medium'
            : 'Low',
    description: b.description,
    ownerRole: role,
    detectedAt: b.detected_at.slice(0, 16).replace('T', ' '),
    sourceMode: 'Live Workspace',
    resolved:
      b.status.toUpperCase() === 'RESOLVED' || b.status.toUpperCase() === 'DISMISSED',
    recommendedAction: b.recommended_next_action ?? 'Review in Shipment Workspace',
    targetPath: `/shipments/${shipmentId}`,
  }));
}

export async function runBackendCoordinationCycle(
  shipmentRef: string,
  actorId: string,
  role: StakeholderRole
): Promise<{
  cycle: BackendCoordinationResult;
  updates: BackendUpdateItem[];
}> {
  const cycle = await apiRequest<BackendCoordinationResult>(
    `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/coordinate`,
    {
      method: 'POST',
      actorId,
      role,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cascade: true, max_cascade_rounds: 3 }),
    }
  );

  const updData = await apiRequest<{ updates?: BackendUpdateItem[] }>(
    `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/updates`,
    {
      actorId,
      role,
    }
  );

  return { cycle, updates: updData.updates ?? [] };
}
