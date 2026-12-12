# LogiTHON 3.0 – Frontend API Integration Guide

> **Scope & Status:** Authoritative REST API contract between the **LogiTHON 3.0 Logistics Planning & Collaboration Backend** (`app.api:app`, `v0.1.0`) and the standalone frontend application.  
> **Non-Goals / Real-World Boundaries:** All partner records in `data/partners.json` and route catalogs in `data/routes.json` are demo data (`is_fictional_demo: true`, `estimated_transit_days_min: null`). Collaboration acceptance never auto-confirms a carrier booking. Notification external adapters (`email_mock`, `sms_mock`) only prepare payloads (`status: "prepared"`), while in-app notifications persist (`status: "sent"`).

---

## 1. Backend Base URL Configuration

Configure the frontend API client via an environment variable so development, staging, and production targets can be swapped without changing code:

| Environment | Suggested `VITE_API_BASE_URL` / `NEXT_PUBLIC_API_BASE_URL` | API Prefix | OpenAPI Docs |
|---|---|---|---|
| Local Uvicorn | `http://127.0.0.1:8000` | `/api/v1` | `/docs`, `/redoc`, `/openapi.json` |
| Staging / Production | Upstream backend URL | `/api/v1` | `/openapi.json` (disabled/protected behind gateway if desired) |

Run the backend locally:

```bash
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

---

## 2. Authentication Flow & Bearer-Token Usage

### End-User Authentication (Frontend Clients)
In `APP_ENV=production` (or staging), every protected stakeholder endpoint requires an **HMAC-SHA256 signed JWT Bearer token** signed with `USER_AUTH_SECRET` by your main backend auth service (or `create_signed_user_token()` during integration setup):

```http
Authorization: Bearer <header_b64>.<payload_b64>.<signature_b64>
```

**Expected JWT Claims:**
- `sub` *(string, non-empty)*: Authenticated user account ID (e.g. `"EXP001"`, `"USR-FF-001"`). Note: this is a user account ID, **not** a directory business `partner_id` like `"PTR-FF-001"`.
- `role` *(StakeholderRole string)*: One of the validated stakeholder roles listed in Section 3.
- `iat` *(int epoch seconds)*: Issued-at timestamp.
- `exp` *(int epoch seconds)*: Expiration timestamp.

**Security Guarantees:**
- Client-supplied `X-Authenticated-Actor` headers are **never trusted**; if supplied and mismatched against JWT `sub`, the API immediately returns `403 UNAUTHORIZED_SHIPMENT_ACCESS`.
- Expired, malformed, or invalidly signed tokens return `401 UNAUTHENTICATED_AGENT`.
- **NEVER** store or embed `INTERNAL_AGENT_AUTH_TOKEN`, `USER_AUTH_SECRET`, or `X-Internal-Agent-Token` in frontend JavaScript or browser bundles.

### Missing Dependency Note (Upstream Login / Directory)
This microservice does **not** store user passwords or expose a `/login` endpoint. Upstream user login, session issuance, `partner_user_id` directory lookup, and buyer/importer ID assignment belong to the main LogiTHON auth backend, which shares `USER_AUTH_SECRET` to mint the Bearer tokens accepted here.

---

## 3. Stakeholder Roles (`StakeholderRole`)

All seven core platform roles are defined in `StakeholderRole` (`app/schemas.py`):

| Role Enum Value | Intended Actor | Allowed Shipment Actions | Restricted Actions (`403 UNAUTHORIZED_ROLE`) |
|---|---|---|---|
| `exporter` | Shipment owner (`plan.exporter_id`) | Full planning (`generate`), invite partners (`invite`), create/update tasks, upload/process/review docs, configure checklists, manage blockers, trigger `/coordinate`, read updates & own notifications | Cannot accept/reject their own partner invitations |
| `freight_forwarder` | Accepted freight forwarder (`partner_user_id`) | View collaborations/activities/updates/coordination/own notifications; create/update tasks; upload/process/review docs; configure checklists; analyze/manage blockers; trigger `/coordinate` | Cannot create/overwrite exporter plans (`generate`) or invite partners (`invite`) |
| `origin_customs_broker` | Accepted origin customs broker | View workspace & own notifications; create/update tasks; upload/process/review docs; analyze/manage blockers; trigger `/coordinate` | Cannot `generate`, `invite`, or configure checklists |
| `destination_customs_broker` | Accepted destination customs broker | Same operational & customs review rights as `origin_customs_broker` | Cannot `generate`, `invite`, or configure checklists |
| `shipping_line` | Accepted carrier / shipping line | View workspace & own notifications; upload/process docs; update tasks (`PATCH`); analyze/manage blockers | Cannot `generate`, `invite`, create tasks, configure checklists, review docs, or trigger `/coordinate` |
| `transporter` | Accepted inland transporter | View workspace & own notifications; upload/process docs; update tasks (`PATCH`); analyze/manage blockers | Cannot `generate`, `invite`, create tasks, configure checklists, review docs, or trigger `/coordinate` |
| `importer` | Read-only accepted consignee/buyer | Read collaborations, activities, tasks, docs/extractions/validations/downloads, blockers, updates, coordination, and read/mark-read own notifications | Cannot mutate plans, invite partners, create/update tasks, upload/process/review docs, mutate blockers, or trigger `/coordinate` |

*(Note: `PartnerServiceType` in demo catalogs currently covers `freight_forwarder`, `origin_customs_broker`, `destination_customs_broker`, and `transporter`. Assigning an `importer` or `shipping_line` user onto a shipment requires linking `partner_user_id` or extending `ShipmentRequest` in a future stage.)*

---

## 4. Shipment Access Rules

Every shipment-scoped request passes `_authorize_shipment_access`:
1. If the shipment does not exist -> `404 RECORD_NOT_FOUND`.
2. **Exporter Owner:** `actor_id == plan.exporter_id` -> allowed (with exporter role checks).
3. **Accepted Collaborator:** Any `CollaborationRecord` on `shipment_id` where `status == "accepted"` AND `partner_user_id == actor_id` -> allowed within role bounds.
4. **Denied (`403`):**
   - Wrong exporter (`EXP002` accessing `EXP001`'s shipment).
   - Collaborator whose invitation is still `invited` or was `rejected` or `cancelled`.
   - Directory `partner_id` (e.g., `"PTR-FF-001"`) masquerading instead of bound `partner_user_id`.
   - User accessing `/documents/{document_id}*`, `/blockers/{blocker_id}*`, `/updates/{update_id}`, or `/notifications/{notification_id}/read` belonging to another shipment -> `403 UNAUTHORIZED_SHIPMENT_ACCESS`.
5. **Private Notifications:** `GET /api/v1/shipments/{shipment_id}/notifications` returns **only** records where `recipient_user_id == actor_id`. Reading or marking another user's notification read fails with `403 UNAUTHORIZED_NOTIFICATION_ACCESS`.

---

## 5. Complete Backend API Inventory

### A. Frontend-Consumable Endpoints

| Method | Path | Purpose | Production Auth | Required Roles | Shipment Access Check | Request Model | Response Model | Error Codes |
|---|---|---|---|---|---|---|---|---|
| `GET` | `/api/v1/health` | Health & backend mode | Public | Any | None | — | `HealthResponse` | `500` |
| `GET` | `/api/v1/ports` | Port / air hub catalog | Public | Any | None | Query: `port_type` | `PortsListResponse` | `422`, `503` |
| `GET` | `/api/v1/partners` | Partner directory (`is_fictional_demo` flagged) | Public | Any | None | Query: `service_type` | `PartnersListResponse` | `422`, `503` |
| `GET` | `/api/v1/routes` | Route corridor catalog (`verified` & null schedule flags) | Public | Any | None | Query: `mode` | `RoutesListResponse` | `422`, `503` |
| `POST` | `/api/v1/planning/generate` | Generate advisory shipment plan + atomic outbox | Bearer Required* | `exporter` (`sub == exporter_id`) | Owner check if `shipment_id` exists | `ShipmentRequest` | `LogisticsPlanResponse` | `400`, `401`, `403`, `422`, `500`, `503` |
| `POST` | `/api/v1/planning/collaborations/invite` | Invite partner (`status="invited"`) | Bearer Required* | `exporter` | Shipment Owner | `CollaborationInviteRequest` | `CollaborationRecord` | `400`, `401`, `403`, `404`, `409`, `422` |
| `POST` | `/api/v1/planning/collaborations/respond` | Partner accepts/rejects pending invitation | Bearer Required in Prod | Matching invited partner role (not owner) | `partner_user_id == sub` | `CollaborationRespondRequest` | `CollaborationRecord` | `401`, `403`, `404`, `409`, `422` |
| `GET` | `/api/v1/planning/{shipment_id}/collaborations` | List shipment invitations & statuses | Bearer Required* | All 7 roles | Owner or Accepted Collaborator | — | `ShipmentCollaborationsResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/planning/{shipment_id}/activities` | Chronological audit log for shipment | Bearer Required* | All 7 roles | Owner or Accepted Collaborator | — | `ActivityListResponse` | `401`, `403`, `404` |
| `POST` | `/api/v1/planning/{shipment_id}/tasks` | Create shipment task (`created_by` bound to `sub` in auth mode) | Bearer Required* | `exporter`, `freight_forwarder`, `*_customs_broker` | Owner or Accepted Collaborator | `ShipmentTaskCreateRequest` | `ShipmentTaskRecord` | `401`, `403`, `404`, `422` |
| `GET` | `/api/v1/planning/{shipment_id}/tasks` | List shipment tasks | Bearer Required* | All 7 roles | Owner or Accepted Collaborator | — | `ShipmentTasksListResponse` | `401`, `403`, `404` |
| `PATCH` | `/api/v1/planning/{shipment_id}/tasks/{task_id}` | Update task status/fields (`updated_by` bound to `sub`) | Bearer Required* | Operational roles (not `importer`) | Owner or Accepted Collaborator | `ShipmentTaskUpdateRequest` | `ShipmentTaskRecord` | `401`, `403`, `404`, `409`, `422` |
| `POST` | `/api/v1/shipments/{shipment_id}/documents` | Upload shipment document (`multipart/form-data`) | Bearer Required | Operational roles (not `importer`) | Owner or Accepted Collaborator | Multipart `file`, Query: `auto_process` | `DocumentMetadata` (`201`) | `400`, `401`, `403`, `404`, `413` |
| `GET` | `/api/v1/shipments/{shipment_id}/documents` | List documents uploaded for shipment | Bearer Required | All 7 roles | Owner or Accepted Collaborator | — | `DocumentListResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/documents/{document_id}` | Get document metadata & status | Bearer Required | All 7 roles | Resolves `doc.shipment_id` access | — | `DocumentMetadata` | `401`, `403`, `404` |
| `GET` | `/api/v1/documents/{document_id}/extraction` | Get extracted fields & evidence | Bearer Required | All 7 roles | Resolves `doc.shipment_id` access | — | `DocumentExtractionResult` | `401`, `403`, `404` |
| `GET` | `/api/v1/documents/{document_id}/validation` | Get field validation errors & warnings | Bearer Required | All 7 roles | Resolves `doc.shipment_id` access | — | `DocumentValidationResult` | `401`, `403`, `404` |
| `POST` | `/api/v1/documents/{document_id}/process` | Trigger or safely retry Document Agent | Bearer Required | Operational roles (not `importer`) | Resolves `doc.shipment_id` access | Query: `force_reprocess` | `DocumentProcessResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/documents/{document_id}/download` | Download raw file attachment safely | Bearer Required | All 7 roles | Resolves `doc.shipment_id` access | — | Binary File Stream (`application/octet-stream`) | `401`, `403`, `404`, `500` |
| `POST` | `/api/v1/shipments/{shipment_id}/document-requirements` | Configure expected document checklist | Bearer Required | `exporter`, `freight_forwarder` | Owner or Accepted Collaborator | `ShipmentDocumentRequirementsRequest` | `ShipmentDocumentRequirementsRecord` | `401`, `403`, `404` |
| `GET` | `/api/v1/shipments/{shipment_id}/document-requirements` | Retrieve checklist & missing document types | Bearer Required | All 7 roles | Owner or Accepted Collaborator | — | `ShipmentDocumentRequirementsRecord` | `401`, `403`, `404` |
| `PATCH` | `/api/v1/documents/{document_id}/review` | Confirm/correct extracted fields or approve/reject | Bearer Required | `exporter`, `freight_forwarder`, `*_customs_broker` | Resolves `doc.shipment_id` access | `DocumentReviewRequest` | `DocumentProcessResponse` | `400`, `401`, `403`, `404` |
| `POST` | `/api/v1/shipments/{shipment_id}/blockers/analyze` | Run deterministic Blocker Agent analysis | Bearer Required | Operational roles (not `importer`) | Owner or Accepted Collaborator | — | `BlockerAnalysisResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/shipments/{shipment_id}/blockers` | List blockers (`status`, `severity`, `category` filters) | Bearer Required | All 7 roles | Owner or Accepted Collaborator | Query: `status`, `severity`, `category` | `BlockerListResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/shipments/{shipment_id}/blockers/summary` | Summary counts by severity & status | Bearer Required | All 7 roles | Owner or Accepted Collaborator | — | `BlockerSummaryResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/blockers/{blocker_id}` | Single blocker & status history | Bearer Required | All 7 roles | Resolves `blocker.shipment_id` access | — | `BlockerRecord` | `401`, `403`, `404` |
| `PATCH` | `/api/v1/blockers/{blocker_id}/status` | Transition status (`OPEN`/`RESOLVED`/`DISMISSED`/etc.) | Bearer Required | Operational roles (not `importer`) | Resolves `blocker.shipment_id` access | `BlockerStatusUpdateRequest` | `BlockerRecord` | `400`, `401`, `403`, `404`, `409` |
| `PATCH` | `/api/v1/blockers/{blocker_id}/assign` | Assign blocker stakeholder role/user | Bearer Required | Operational roles (not `importer`) | Resolves `blocker.shipment_id` access | `BlockerAssignRequest` | `BlockerRecord` | `400`, `401`, `403`, `404` |
| `POST` | `/api/v1/blockers/{blocker_id}/tasks` | Idempotently create linked resolution task | Bearer Required | `exporter`, `freight_forwarder`, `*_customs_broker` | Resolves `blocker.shipment_id` access | `BlockerTaskCreateRequest` (optional) | `ShipmentTaskRecord` (`201`/`200`) | `401`, `403`, `404`, `409` |
| `GET` | `/api/v1/shipments/{shipment_id}/updates` | List sanitized human-readable updates | Bearer Required | All 7 roles | Owner or Accepted Collaborator | Query: `category` | `ShipmentUpdateListResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/updates/{update_id}` | Retrieve single `ShipmentUpdate` | Bearer Required | All 7 roles | Resolves `update.shipment_id` access | — | `ShipmentUpdate` | `401`, `403`, `404` |
| `GET` | `/api/v1/shipments/{shipment_id}/notifications` | List private notifications for `sub` only | Bearer Required | All 7 roles | Owner/Collaborator + `recipient_user_id == sub` | Query: `unread_only` | `NotificationListResponse` | `401`, `403`, `404` |
| `PATCH` | `/api/v1/notifications/{notification_id}/read` | Mark caller's own notification read | Bearer Required | All 7 roles | `recipient_user_id == sub` | — | `NotificationRecord` | `401`, `403`, `404` |
| `POST` | `/api/v1/shipments/{shipment_id}/coordinate` | Trigger shipment-scoped bounded cascade (`recover_leases` forbidden) | Bearer Required | `exporter`, `freight_forwarder`, `*_customs_broker` | Owner or Accepted Collaborator | `UserCoordinationRunRequest` (optional) | `CoordinatorCycleResponse` | `400`, `401`, `403`, `404`, `422` |
| `GET` | `/api/v1/shipments/{shipment_id}/coordination` | Live coordination phase & counts | Bearer Required | All 7 roles | Owner or Accepted Collaborator | — | `ShipmentCoordinationState` | `401`, `403`, `404` |

*\*Note: Legacy Stage 4/5 routes require Bearer auth in `APP_ENV != "development"`, and can run unauthenticated only in `APP_ENV=development` with `ALLOW_LEGACY_PUBLIC_ROUTES=true`.*

### B. Internal-Only Agent & System Endpoints (**NEVER CALL FROM FRONTEND**)

All endpoints below require `X-Internal-Agent-Token` + `X-Authenticated-Agent`. Requests using frontend `Authorization: Bearer` tokens or no internal token receive `401 UNAUTHENTICATED_AGENT` (or `403 UNAUTHORIZED_AGENT_ACTION` for mismatched agent identities).

| Method | Path | Purpose | Required Internal Agent Identity |
|---|---|---|---|
| `POST` | `/api/v1/events` | Publish inter-agent `AgentEvent` | Matching `source_agent` |
| `GET` | `/api/v1/events/{event_id}` | Inspect raw internal `AgentEvent` | Any valid `AgentName` |
| `GET` | `/api/v1/shipments/{shipment_id}/events` | Inspect raw event stream (contains internal correlation/keys) | Any valid `AgentName` |
| `GET` | `/api/v1/agents/{agent_name}/events` | Inspect events targeted to an agent | `agent_name` or `coordinator_agent` (in prod) |
| `PATCH` | `/api/v1/events/{event_id}/status` | *(Deprecated)* legacy event status mutation | Any valid `AgentName` |
| `GET` | `/api/v1/events/{event_id}/deliveries` | Inspect per-recipient `EventDelivery` lease/retry records | Any valid `AgentName` |
| `GET` | `/api/v1/agents/{agent_name}/deliveries` | List `agent_name` delivery queue | Strictly `agent_name` |
| `POST` | `/api/v1/deliveries/{delivery_id}/claim` | Acquire lease on delivery | Matching `recipient_agent` |
| `PATCH` | `/api/v1/deliveries/{delivery_id}` | Ack processed / failed delivery | Matching `recipient_agent` |
| `POST` | `/api/v1/deliveries/recover-leases` | Global expired-lease recovery | Strictly `coordinator_agent` |
| `POST` | `/api/v1/agents/update_agent/deliveries/process` | Internal `UpdateAgent` batch worker | Strictly `update_agent` |
| `POST` | `/api/v1/agents/coordinator_agent/deliveries/process` | Internal `CoordinatorAgent` batch worker | Strictly `coordinator_agent` |

*(Frontend equivalents for `/shipments/{shipment_id}/events`: use `/api/v1/planning/{shipment_id}/activities`, `/api/v1/shipments/{shipment_id}/updates`, `/api/v1/shipments/{shipment_id}/notifications`, and `/api/v1/shipments/{shipment_id}/coordination`.)*

---

## 6. End-to-End Frontend Integration Walkthrough & Real Schema Examples

Below is the canonical Chennai (`INMAA`) -> Singapore (`SGSIN`) flow showing real request/response JSON matching `app/schemas.py`.

### Step 1: Exporter Creates Shipment & Plan (`POST /api/v1/planning/generate`)
```json
{
  "exporter_id": "EXP001",
  "shipment_id": "SHP001",
  "cargo_location": "Chennai, India",
  "destination": "Singapore",
  "product_description": "Electronic components",
  "package_count": 100,
  "package_type": "Cartons",
  "total_weight_kg": 5000,
  "dimensions": { "length_cm": 60, "width_cm": 40, "height_cm": 30, "scope": "per_package" },
  "cargo_ready_date": "2026-12-20",
  "shipping_mode": "sea"
}
```
Response (`200 OK`, truncated):
```json
{
  "shipment_id": "SHP001",
  "exporter_id": "EXP001",
  "planning_status": "recommendations_generated",
  "shipment_analysis": {
    "cargo_type": "Electronic components",
    "cargo_category": "electronics",
    "recommended_mode": "sea",
    "total_weight_kg": 5000.0,
    "total_volume_cbm": 7.2,
    "sea_revenue_tonnes": 7.2,
    "sea_wm_governed_by": "volume",
    "load_type_hint": "LCL"
  },
  "data_source": "demo"
}
```

### Step 2: Exporter Invites Freight Forwarder (`POST /api/v1/planning/collaborations/invite`)
Use a partner selected from `GET /api/v1/partners?service_type=freight_forwarder` and supply `partner_user_id` linking the partner org to an authenticated user account:
```json
{
  "shipment_id": "SHP001",
  "partner_id": "PTR-FF-001",
  "partner_user_id": "USR-FF-001",
  "partner_service_type": "freight_forwarder",
  "invited_by": "EXP001",
  "message": "Please handle LCL consolidation INMAA -> SGSIN."
}
```
Returns `201 Created` (`CollaborationRecord` with `"status": "invited"`, `"is_fictional_demo": true`).

### Step 3: Freight Forwarder Accepts (`POST /api/v1/planning/collaborations/respond`)
Called with Bearer token where `sub="USR-FF-001"`, `role="freight_forwarder"`:
```json
{
  "collaboration_id": "COL-...",
  "partner_id": "PTR-FF-001",
  "response": "accepted",
  "response_message": "Accepted LCL handling."
}
```

### Step 4: Upload & Process Documents (`POST /api/v1/shipments/SHP001/documents`)
Send `multipart/form-data` with field `file` (`application/pdf`, `image/png`, `image/jpeg`, `text/plain`, `.docx`, `.xlsx`; default max `10 MB` via `MAX_DOCUMENT_SIZE_MB`):
- Response (`201 Created`, `DocumentMetadata`): check `processing_status`, `validation_status`, `document_type`, `review_required`.
- Trigger processing immediately via `?auto_process=true`, `POST /api/v1/documents/{document_id}/process`, or multi-agent cascade `POST /api/v1/shipments/SHP001/coordinate`.
- Fetch `GET /api/v1/documents/{document_id}/extraction` and `/validation` to render extracted fields (`fields`, `source_reference`, `confidence`) and validation issues (`errors`, `warnings`).
- Human review/correction via `PATCH /api/v1/documents/{document_id}/review`:
```json
{
  "decisions": [
    { "field_name": "gross_weight", "action": "corrected", "corrected_value": 5000.0, "note": "Matches packing list" }
  ],
  "overall_approval": "approved"
}
```
- Download securely via `GET /api/v1/documents/{document_id}/download` with `Authorization: Bearer ...` (browser blob fetch + `objectURL`, never unauthenticated direct `<a href>`).

### Step 5: Task Creation & Updates (`POST` & `PATCH /api/v1/planning/SHP001/tasks`)
```json
{
  "title": "Verify Commercial Invoice & Packing List",
  "assigned_to": "EXP001",
  "created_by": "EXP001",
  "due_date": "2026-12-18",
  "priority": "high"
}
```
Update via `PATCH /api/v1/planning/SHP001/tasks/{task_id}` (`"status": "completed"`, `"updated_by": "EXP001"`).

### Step 6: Blocker Detection & Lifecycle (`/blockers*`)
Run `POST /api/v1/shipments/SHP001/blockers/analyze` (or `/coordinate` cascade). Query `GET /api/v1/shipments/SHP001/blockers` & `/summary`. Transition lifecycle via `PATCH /api/v1/blockers/{blocker_id}/status`:
```json
{
  "status": "RESOLVED",
  "note": "Commercial invoice weight corrected to 5000 kg"
}
```
(Valid statuses: `OPEN`, `ACKNOWLEDGED`, `IN_PROGRESS`, `RESOLVED`, `DISMISSED` [requires `dismissal_reason`], `ESCALATED`, `REOPENED`.) Create linked task via `POST /api/v1/blockers/{blocker_id}/tasks`.

### Step 7: Stakeholder Updates & Private Notifications (`/updates` & `/notifications`)
- Fetch feed: `GET /api/v1/shipments/SHP001/updates`
- Fetch caller's private inbox: `GET /api/v1/shipments/SHP001/notifications?unread_only=true`
  - `channel: "in_app"` has `status: "sent"` once persisted.
  - `channel: "email_mock"` and `"sms_mock"` have `status: "prepared"` (real SMTP/SMS gateways are **not** connected yet).
- Acknowledge read: `PATCH /api/v1/notifications/{notification_id}/read`.

### Step 8: Shipment Coordination (`POST .../coordinate` & `GET .../coordination`)
Trigger `POST /api/v1/shipments/SHP001/coordinate`:
```json
{
  "cascade": true,
  "max_cascade_rounds": 4,
  "max_items_per_step": 50,
  "recover_leases": false
}
```
*(Setting `recover_leases: true` returns `403 UNAUTHORIZED_COORDINATION_ACTION` for frontend users.)*  
Inspect `GET /api/v1/shipments/SHP001/coordination` (`ShipmentCoordinationState`) to render `coordination_phase` (`"initial_planning"`, `"coordination_active"`, `"awaiting_action"`, `"attention_required"`, `"escalated"`), open blocker/task/document counters, and pending delivery counts. Note: `coordination_phase` is **planning readiness**, never legal customs clearance or physical shipment delivery confirmation.

---

## 7. Standard Error Response Envelope (`ErrorResponse`)

Every `4xx`/`5xx` error returns:

```json
{
  "error_code": "UNAUTHORIZED_SHIPMENT_ACCESS",
  "message": "Actor 'EXP002' is not authorized to access shipment 'SHP001'.",
  "details": null
}
```

Key codes for frontend handling:
- `401 UNAUTHENTICATED_AGENT`: Missing/expired/invalid Bearer token (redirect to re-auth).
- `403 UNAUTHORIZED_ROLE`: Signed-in stakeholder role not allowed for this operation.
- `403 UNAUTHORIZED_SHIPMENT_ACCESS` / `UNAUTHORIZED_NOTIFICATION_ACCESS`: Not owner or accepted collaborator / accessing another user's notification.
- `404 RECORD_NOT_FOUND`: Unknown shipment/document/blocker/task/notification ID.
- `409 INVALID_STATE_TRANSITION` / `DUPLICATE_INVITATION`: Business state rule conflict.
- `413 DOCUMENT_TOO_LARGE`: File exceeds `MAX_DOCUMENT_SIZE_MB`.
- `422 VALIDATION_ERROR`: Schema validation errors in `details`.

---

## 8. CORS & Demo-Mode Configuration

Backend `.env` variables governing frontend integration:
```ini
APP_ENV=development
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
USER_AUTH_SECRET=<set-strong-secret-shared-with-auth-backend>
DATA_BACKEND=sqlite
DATABASE_URL=sqlite:///data/logithon.db
EMIT_WORKFLOW_EVENTS=true
ALLOW_DEMO_COLLABORATIONS=true
# Production ignores both dev flags below automatically:
ALLOW_DEV_USER_IMPERSONATION=false
ALLOW_LEGACY_PUBLIC_ROUTES=true
```
- **Production Mode (`APP_ENV=production`):** Legacy Stage 4/5 routes enforce Bearer auth + role/shipment checks automatically; `X-Dev-Actor`/`X-Dev-Role`/`X-Dev-Agent` are strictly ignored.
- **CORS:** Allows configured `CORS_ORIGINS` with `allow_credentials=true` and methods `GET`, `POST`, `PATCH`, `OPTIONS`.
- **Single-Write Outbox Consistency:** Under `EMIT_WORKFLOW_EVENTS=true`, `POST /api/v1/planning/generate` runs `LogisticsPlanningAgent` (`persist_plan=False`) and commits `plan + activity + PENDING outbox` in **one** transaction (`save_plan_with_outbox`) before dispatching to the event bus. On SQLite/PostgreSQL this uses a single DB transaction; on single-process JSON this uses the crash-recoverable WAL journal `_tx_journal.json`. Live PostgreSQL concurrency has not been runtime-tested against a live PostgreSQL server in this demo workspace.
