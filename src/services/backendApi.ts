import {
  AIPlan,
  BlockerAlert,
  PartnerOption,
  PortOption,
  RouteOption,
  Shipment,
  StakeholderRole,
} from '../types';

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

export interface BackendDocumentResponse {
  metadata: {
    document_id: string;
    shipment_id: string;
    original_filename: string;
    detected_document_type?: string;
    processing_status: string;
    validation_status: string;
  };
  extraction?: {
    extracted_fields?: Record<string, unknown>;
  };
  validation?: {
    issues?: Array<{ message: string }>;
    missing_fields?: string[];
  };
}

function toBackendRole(role: StakeholderRole): string {
  switch (role) {
    case 'customs':
      return 'customs_broker';
    case 'shipping_liner':
      return 'shipping_line';
    default:
      return role;
  }
}

function buildHeaders(
  actorId: string,
  role: StakeholderRole,
  extra?: Record<string, string>
): Record<string, string> {
  return {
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
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 2500);
    const res = await fetch('/api/v1/health', { signal: controller.signal });
    window.clearTimeout(timer);
    if (!res.ok) return null;
    return (await res.json()) as BackendHealth;
  } catch {
    return null;
  }
}

const WORKSPACE_EXPORTER_ID = 'USR-EXPORTER-01';

const ROLE_TO_DEMO_PARTNER: Partial<
  Record<StakeholderRole, { partnerId: string; serviceType: string }>
> = {
  freight_forwarder: { partnerId: 'PTR-FF-001', serviceType: 'freight_forwarder' },
  customs: { partnerId: 'PTR-OCB-001', serviceType: 'origin_customs_broker' },
  transporter: { partnerId: 'PTR-TRN-001', serviceType: 'transporter' },
};

export async function generateBackendPlan(
  shipment: Shipment,
  actorId: string,
  role: StakeholderRole
): Promise<AIPlan | null> {
  try {
    const mode =
      shipment.transportMode === 'Air Freight'
        ? 'air'
        : shipment.transportMode === 'Sea Freight'
          ? 'sea'
          : 'auto';

    // Backend /planning/generate enforces exporter ownership; seed under canonical exporter ID
    const exporterActorId = role === 'exporter' ? actorId : WORKSPACE_EXPORTER_ID;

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
      temperature_controlled: shipment.specialRequirements.some((r) =>
        r.toLowerCase().includes('temp') || r.toLowerCase().includes('cold')
      ),
      hazardous: shipment.specialRequirements.some((r) =>
        r.toLowerCase().includes('un') || r.toLowerCase().includes('danger')
      ),
      include_llm_summary: false,
    };

    const res = await fetch('/api/v1/planning/generate', {
      method: 'POST',
      headers: buildHeaders(exporterActorId, 'exporter', { 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    });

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
  } catch {
    return null;
  }
}

export async function ensureBackendShipmentSeeded(
  shipment: Shipment,
  actorId: string,
  role: StakeholderRole
): Promise<boolean> {
  const plan = await generateBackendPlan(shipment, actorId, role);
  if (!plan) return false;

  // If acting as a collaborating partner, ensure an accepted collaboration exists on the backend
  const partnerSpec = ROLE_TO_DEMO_PARTNER[role];
  if (role !== 'exporter' && partnerSpec) {
    try {
      const inviteRes = await fetch('/api/v1/planning/collaborations/invite', {
        method: 'POST',
        headers: buildHeaders(WORKSPACE_EXPORTER_ID, 'exporter', {
          'Content-Type': 'application/json',
        }),
        body: JSON.stringify({
          shipment_id: shipment.reference,
          partner_id: partnerSpec.partnerId,
          partner_service_type: partnerSpec.serviceType,
          partner_user_id: actorId,
          invited_by: WORKSPACE_EXPORTER_ID,
          requested_responsibility: `Workspace coordination for ${shipment.reference}`,
        }),
      });
      if (inviteRes.ok) {
        const inviteData = (await inviteRes.json()) as {
          collaboration_id: string;
          status?: string;
        };
        if (inviteData.collaboration_id && inviteData.status !== 'accepted') {
          await fetch('/api/v1/planning/collaborations/respond', {
            method: 'POST',
            headers: buildHeaders(actorId, role, { 'Content-Type': 'application/json' }),
            body: JSON.stringify({
              collaboration_id: inviteData.collaboration_id,
              partner_id: partnerSpec.partnerId,
              partner_user_id: actorId,
              response: 'accepted',
            }),
          });
        }
      }
    } catch {
      // Non-fatal: collaboration may already exist or backend RBAC handles it
    }
  }
  return true;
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
  try {
    const mappedPriority = priority.toLowerCase();
    const res = await fetch(`/api/v1/planning/${encodeURIComponent(shipmentRef)}/tasks`, {
      method: 'POST',
      headers: buildHeaders(actorId, role, { 'Content-Type': 'application/json' }),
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
    return res.ok;
  } catch {
    return false;
  }
}

export async function uploadAndProcessBackendDocument(
  shipmentRef: string,
  docName: string,
  docType: string,
  fileName: string,
  actorId: string,
  role: StakeholderRole
): Promise<BackendDocumentResponse | null> {
  try {
    const content = [
      `DOCUMENT TYPE: ${docType}`,
      `DOCUMENT TITLE: ${docName}`,
      `SHIPMENT REF: ${shipmentRef}`,
      `UPLOADED BY: ${actorId} (${role})`,
      `DATE: ${new Date().toISOString().slice(0, 10)}`,
    ].join('\n');
    const safeTxtName = `${fileName.replace(/\.[^.]+$/, '')}.txt`;
    const form = new FormData();
    form.append('file', new Blob([content], { type: 'text/plain' }), safeTxtName);

    const uploadRes = await fetch(
      `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/documents?auto_process=true`,
      {
        method: 'POST',
        headers: buildHeaders(actorId, role),
        body: form,
      }
    );
    if (!uploadRes.ok) return null;
    const meta = (await uploadRes.json()) as BackendDocumentResponse['metadata'];
    const procRes = await fetch(
      `/api/v1/documents/${encodeURIComponent(meta.document_id)}/process`,
      {
        method: 'POST',
        headers: buildHeaders(actorId, role),
      }
    );
    if (procRes.ok) {
      return (await procRes.json()) as BackendDocumentResponse;
    }
    return { metadata: meta };
  } catch {
    return null;
  }
}

export async function analyzeBackendBlockers(
  shipmentRef: string,
  shipmentId: string,
  actorId: string,
  role: StakeholderRole
): Promise<BlockerAlert[] | null> {
  try {
    const res = await fetch(
      `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/blockers/analyze`,
      {
        method: 'POST',
        headers: buildHeaders(actorId, role),
      }
    );
    if (!res.ok) return null;
    const data = (await res.json()) as { blockers: BackendBlockerItem[] };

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
      resolved: b.status.toUpperCase() === 'RESOLVED' || b.status.toUpperCase() === 'DISMISSED',
      recommendedAction: b.recommended_next_action ?? 'Review in Shipment Workspace',
      targetPath: `/shipments/${shipmentId}`,
    }));
  } catch {
    return null;
  }
}

export async function runBackendCoordinationCycle(
  shipmentRef: string,
  actorId: string,
  role: StakeholderRole
): Promise<{
  cycle: BackendCoordinationResult;
  updates: BackendUpdateItem[];
} | null> {
  try {
    const res = await fetch(
      `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/coordinate`,
      {
        method: 'POST',
        headers: buildHeaders(actorId, role, { 'Content-Type': 'application/json' }),
        body: JSON.stringify({ cascade: true, max_cascade_rounds: 3 }),
      }
    );
    if (!res.ok) return null;
    const cycle = (await res.json()) as BackendCoordinationResult;

    const updRes = await fetch(
      `/api/v1/shipments/${encodeURIComponent(shipmentRef)}/updates`,
      {
        headers: buildHeaders(actorId, role),
      }
    );
    let updates: BackendUpdateItem[] = [];
    if (updRes.ok) {
      const updData = (await updRes.json()) as { updates?: BackendUpdateItem[] };
      updates = updData.updates ?? [];
    }
    return { cycle, updates };
  } catch {
    return null;
  }
}
