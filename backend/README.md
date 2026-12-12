# LogiTHON – Logistics Planning Agent

An intelligent, modular **Logistics Planning Agent** built for **LogiTHON 3.0 (Digital Logistics Connectivity & Collaboration)** to help first-time exporters analyze shipment requirements, discover candidate origin/destination ports and routes, and match suitable logistics partners without requiring prior logistics expertise.

---

## Project Purpose

First-time exporters often do not know which ports, shipping corridors, freight forwarders, customs brokers, or transporters fit their cargo. This service accepts basic shipment details and produces an advisory, transparent logistics plan with explicit data provenance (`demo` vs `verified`), strict anti-hallucination guardrails, and clear collaboration boundaries (no automatic booking confirmation).

---

## Architecture

```text
FastAPI Layer (app/api.py)
  GET  /api/v1/health
  POST /api/v1/planning/generate
  GET  /api/v1/ports
  GET  /api/v1/partners
  GET  /api/v1/routes
         │
         ▼
LangGraph Orchestrator (app/planning_agent.py :: LogisticsPlanningAgent)
  ├──► app/shipment_analyzer.py       (Cargo classification, volume/weight & W/M, sea/air mode, missing fields)
  ├──► app/port_recommender.py        (Origin & destination ports by distance, mode, cargo, services)
  ├──► app/route_recommender.py       (Direct & transshipment corridors; preserves null unverified schedules)
  ├──► app/partner_matcher.py         (Forwarders, origin/dest customs brokers, transporters)
  └──► app/recommendation_scorer.py   (Normalized 0-100 advisory scoring & transparent ScoreBreakdown)
         │
         ▼
Data Access Layer (app/data_loader.py :: LogisticsDataLoader)
  ├── Demo JSON + Pandas DataFrames (data/ports.json, data/routes.json, data/partners.json)
  └── SQLAlchemy 2.0 (SQLite / PostgreSQL)
         │
         ▼
Shared Contracts (app/schemas.py :: Pydantic v2)
```

---

## Folder Structure

```text
planning-agent/
├── app/
│   ├── __init__.py
│   ├── api.py                    # FastAPI app, endpoints, CORS, DI, error handlers
│   ├── blocker_agent.py          # Stage 6.1 event consumer & loop-safe blocker orchestration
│   ├── blocker_analyzer.py       # Deterministic & evidence-validated LLM resolution guidance
│   ├── blocker_classifier.py     # Evidence-based severity & risk-nature classifier
│   ├── blocker_detector.py       # Deterministic rule engine (docs, tasks, collabs, shipment)
│   ├── blocker_service.py        # Deduplicated lifecycle, task creation & blocker events
│   ├── collaboration_service.py  # Collaboration invitations, responses, tasks & atomic outbox
│   ├── coordinator_agent.py      # Stage 9.3 Coordinator Agent, bounded cascades & lease checks
│   ├── coordinator_planner.py    # Deterministic coordination phase & delegation rules
│   ├── coordinator_service.py    # Shipment coordination context, atomic dedup & snapshots
│   ├── data_loader.py            # JSON / WAL journal / Pandas / SQLite / PostgreSQL repository
│   ├── document_agent.py         # Document Agent orchestrator (classify->extract->validate->events)
│   ├── document_classifier.py    # Keyword, filename & safe optional LLM document classifier
│   ├── document_extractor.py     # PyMuPDF, python-docx, openpyxl, TXT & OCR adapters
│   ├── document_service.py       # Upload, retrieval, download, checklist & human review service
│   ├── document_storage.py       # Signature validation, malware hook & storage abstraction
│   ├── document_validator.py     # Field rules, shipment cross-checks & checklist evaluator
│   ├── event_delivery_service.py # Per-recipient deliveries, atomic claims, leases & retries
│   ├── event_service.py          # Validated, idempotent shared inter-agent event service
│   ├── notification_adapters.py  # In-app + mock email/SMS adapters (no live external send)
│   ├── partner_matcher.py        # Role-based logistics partner discovery
│   ├── planning_agent.py         # LangGraph pipeline orchestrator
│   ├── port_recommender.py       # Origin & destination port filtering and ranking
│   ├── recommendation_scorer.py  # Transparent weighted advisory scoring engine
│   ├── route_recommender.py      # Route matching & port-reference validation
│   ├── schemas.py                # Pydantic v2 domain and API schemas
│   ├── shipment_analyzer.py      # Cargo, volume/weight, mode & missing-info rules
│   ├── update_agent.py           # Update Agent consuming UPDATE_AGENT Stage 6.1 deliveries
│   ├── update_event_handler.py   # Verified stakeholder resolution & update orchestration
│   ├── update_message_builder.py # Sanitized role messages + hallucination-guarded LLM polish
│   ├── update_service.py         # Idempotent update/notification storage & inbox read state
│   ├── update_templates.py       # Deterministic templates for all 24 AgentEventType values
│   └── workflow_outbox.py        # Transactional workflow outbox builders & bounded retry dispatcher
├── data/
│   ├── partners.json             # Fictional demo logistics partner directory
│   ├── ports.json                # Demo seaports & air-cargo hubs
│   └── routes.json               # Demo shipping corridors (unverified schedules = null)
├── tests/
│   ├── __init__.py
│   ├── test_api.py
│   ├── test_blocker_agent.py
│   ├── test_blocker_analyzer.py
│   ├── test_blocker_api.py
│   ├── test_blocker_classifier.py
│   ├── test_blocker_detector.py
│   ├── test_blocker_events.py
│   ├── test_blocker_service.py
│   ├── test_collaboration.py
│   ├── test_coordinator_agent.py
│   ├── test_coordinator_api.py
│   ├── test_coordinator_events.py
│   ├── test_coordinator_persistence.py
│   ├── test_coordinator_planner.py
│   ├── test_coordinator_service.py
│   ├── test_data_loader.py
│   ├── test_document_agent.py
│   ├── test_document_api.py
│   ├── test_document_classifier.py
│   ├── test_document_events.py
│   ├── test_document_extractor.py
│   ├── test_document_storage.py
│   ├── test_document_validator.py
│   ├── test_event_delivery.py
│   ├── test_event_service.py
│   ├── test_partner_matcher.py
│   ├── test_planning_agent.py
│   ├── test_port_recommender.py
│   ├── test_recommendation_scorer.py
│   ├── test_route_recommender.py
│   ├── test_schemas.py
│   ├── test_shipment_analyzer.py
│   ├── test_stage9_integration.py
│   ├── test_tasks.py
│   ├── test_update_agent.py
│   ├── test_update_api.py
│   ├── test_update_event_handler.py
│   ├── test_update_events.py
│   ├── test_update_message_builder.py
│   └── test_update_service.py
├── .env.example
├── README.md
└── requirements.txt
```

---

## Technology Stack

- **Python 3.11+**
- **FastAPI** & **Uvicorn** (REST API & OpenAPI docs)
- **Pydantic v2** (strict input/output validation)
- **LangGraph** (stateful planning pipeline orchestration)
- **Pandas** (structured dataset inspection and tabular access)
- **SQLAlchemy 2.0 + psycopg** (SQLite demo DB & PostgreSQL production persistence)
- **OpenAI-compatible LLM (optional)** (used strictly for ambiguous cargo classification or rewriting deterministic summaries when `LLM_ENABLED=true`, never to invent factual logistics data)
- **Pytest + HTTPX** (unit & API integration testing)

---

## Installation

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

---

## Environment Configuration

Copy `.env.example` to `.env` and adjust as needed:

```env
APP_ENV=development
LOG_LEVEL=INFO
DATA_BACKEND=json
DATA_DIR=data
STATE_DIR=data/state
ALLOW_DEMO_COLLABORATIONS=true

# Optional SQLite or PostgreSQL backend
# DATABASE_URL=sqlite:///data/logithon.db
# DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/logithon_planning

# Optional OpenAI-compatible LLM (off by default)
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=
LLM_MODEL=gpt-4o-mini
LLM_ENABLED=false

# FastAPI CORS allowed origins
CORS_ORIGINS=http://localhost:3000,http://localhost:5173

# Auth secrets for local testing (override with vault-managed secrets outside local dev)
# INTERNAL_AGENT_AUTH_TOKEN=<set-local-agent-token>
# USER_AUTH_SECRET=<set-local-user-jwt-secret>

# Coordinator & Workflow Outbox (Stage 9.3 - off by default for backwards compatibility)
EMIT_WORKFLOW_EVENTS=false
WORKFLOW_OUTBOX_MAX_ATTEMPTS=5
COORDINATOR_MAX_CASCADE_ROUNDS=3
```

To mint a temporary local demo Bearer token without committing secrets, set `USER_AUTH_SECRET` in your local `.env` and call `app.api.create_signed_user_token("EXP001")` from a local shell session. Internal agent routes require `X-Internal-Agent-Token` + `X-Authenticated-Agent`.

---

## Running the API

```bash
uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI documentation is available at:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

---

## API Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Service health, version, `data_backend`, and `llm_enabled` status |
| `POST` | `/api/v1/planning/generate` | Accepts `ShipmentRequest`, persists & returns `LogisticsPlanResponse` |
| `GET` | `/api/v1/ports` | Lists port records (optional `?port_type=sea\|air\|multimodal`) |
| `GET` | `/api/v1/partners` | Lists partner records with `contains_fictional_demo_records` & disclaimer |
| `GET` | `/api/v1/routes` | Lists route corridors with `has_verified_schedules` & disclaimer |
| `POST` | `/api/v1/planning/collaborations/invite` | Creates a partner invitation with `status="invited"` (no auto-booking) |
| `POST` | `/api/v1/planning/collaborations/respond` | Records a partner's `accepted` or `rejected` response |
| `GET` | `/api/v1/planning/{shipment_id}/collaborations` | Retrieves all collaboration invitations and responses for a shipment |
| `GET` | `/api/v1/planning/{shipment_id}/activities` | Retrieves stored chronological activity history for a shipment |
| `POST` | `/api/v1/planning/{shipment_id}/tasks` | Creates a shipment preparation task |
| `GET` | `/api/v1/planning/{shipment_id}/tasks` | Lists tasks associated with a shipment |
| `PATCH` | `/api/v1/planning/{shipment_id}/tasks/{task_id}` | Updates task status or details and logs activity events |
| `POST` | `/api/v1/events` | Publishes a validated, idempotent `AgentEvent` (`201` new, `200` exact replay) |
| `GET` | `/api/v1/events/{event_id}` | Retrieves a single persisted `AgentEvent` |
| `GET` | `/api/v1/shipments/{shipment_id}/events` | Lists chronological events for a shipment |
| `GET` | `/api/v1/agents/{agent_name}/events` | Lists targeted and broadcast events for a specific agent |
| `PATCH` | `/api/v1/events/{event_id}/status` | *(Deprecated)* Legacy global event status update (use delivery endpoints) |
| `GET` | `/api/v1/events/{event_id}/deliveries` | Lists independent per-recipient `EventDelivery` records for an event |
| `GET` | `/api/v1/agents/{agent_name}/deliveries` | Lists deliveries for the authenticated agent (`?pending_only=true`) |
| `POST` | `/api/v1/deliveries/{delivery_id}/claim` | Atomically claims a delivery with a processing lease for the authenticated agent |
| `PATCH` | `/api/v1/deliveries/{delivery_id}` | Marks a claimed delivery `processed` or `failed` (retryable or terminal) |
| `POST` | `/api/v1/deliveries/recover-leases` | Recovers expired `processing` leases for retry or marks max-attempts `failed` |
| `POST` | `/api/v1/shipments/{shipment_id}/documents` | Uploads & validates a shipment document (`pdf`, `docx`, `xlsx`, `png`, `jpg`, `txt`) |
| `GET` | `/api/v1/shipments/{shipment_id}/documents` | Lists metadata for all documents attached to a shipment |
| `GET` | `/api/v1/documents/{document_id}` | Retrieves document metadata and processing/validation status |
| `GET` | `/api/v1/documents/{document_id}/extraction` | Retrieves normalized extracted fields, confidence & source references |
| `GET` | `/api/v1/documents/{document_id}/validation` | Retrieves validation issues, evidence & disclaimer |
| `POST` | `/api/v1/documents/{document_id}/process` | Runs or safely retries Document Agent processing |
| `GET` | `/api/v1/documents/{document_id}/download` | Securely downloads the original file after shipment authorization |
| `POST` | `/api/v1/shipments/{shipment_id}/document-requirements` | Configures an explicit expected-document checklist for a shipment |
| `GET` | `/api/v1/shipments/{shipment_id}/document-requirements` | Retrieves the checklist and dynamically computed missing document types |
| `PATCH` | `/api/v1/documents/{document_id}/review` | Confirms/corrects extracted fields and logs reviewer audit history |

---

## Example Shipment Request

`POST /api/v1/planning/generate`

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
  "dimensions": {
    "length_cm": 60,
    "width_cm": 40,
    "height_cm": 30
  },
  "cargo_ready_date": "2026-12-20",
  "shipping_mode": "sea"
}
```

## Example Planning Response (Excerpt)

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
    "total_weight_tonnes": 5.0,
    "total_volume_cbm": 7.2,
    "air_volumetric_weight_kg": 1200.02,
    "air_chargeable_weight_kg": 5000.0,
    "sea_revenue_tonnes": 7.2,
    "sea_wm_basis": "Measurement-governed (7.20 CBM vs 5.00 MT; 1 CBM = 1 MT W/M convention)",
    "load_type_hint": "Advisory only: LCL (Less than Container Load) candidate (~7.20 CBM); confirm consolidation vs dedicated container suitability with forwarder.",
    "missing_information": [],
    "is_complete_for_planning": true
  },
  "origin_port_recommendations": [
    {
      "port_id": "PORT-INMAA",
      "port_code": "INMAA",
      "port_name": "Chennai Port",
      "match_score": 88.65,
      "verified": false,
      "data_source": "demo"
    }
  ],
  "destination_port_recommendations": [
    {
      "port_id": "PORT-SGSIN",
      "port_code": "SGSIN",
      "port_name": "Port of Singapore",
      "match_score": 88.34,
      "verified": false,
      "data_source": "demo"
    }
  ],
  "route_recommendations": [
    {
      "route_id": "RTE-INMAA-SGSIN-01",
      "origin_port_code": "INMAA",
      "destination_port_code": "SGSIN",
      "route_type": "direct",
      "estimated_transit_days_min": null,
      "estimated_transit_days_max": null,
      "service_frequency": null,
      "match_score": 76.75,
      "verified": false,
      "data_source": "demo"
    }
  ],
  "data_source": "demo"
}
```

---

## Collaboration & Task Workflow Examples

### 1. Invite a Recommended Partner (`POST /api/v1/planning/collaborations/invite`)

```json
{
  "shipment_id": "SHP001",
  "partner_id": "PTR-FF-001",
  "partner_service_type": "freight_forwarder",
  "invited_by": "EXP001",
  "message": "Please share LCL consolidation options from Chennai to Singapore."
}
```

Response (`201 Created`):

```json
{
  "collaboration_id": "COL-A1B2C3D4E5F6",
  "shipment_id": "SHP001",
  "exporter_id": "EXP001",
  "invited_by": "EXP001",
  "partner_id": "PTR-FF-001",
  "partner_name": "Coromandel Global Freight Solutions (Fictional Demo)",
  "partner_service_type": "freight_forwarder",
  "status": "invited",
  "is_fictional_demo": true,
  "data_source": "demo"
}
```

### 2. Partner Responds (`POST /api/v1/planning/collaborations/respond`)

```json
{
  "collaboration_id": "COL-A1B2C3D4E5F6",
  "partner_id": "PTR-FF-001",
  "response": "accepted",
  "response_message": "Available to review packing list and quote LCL rates."
}
```

### 3. Create & Complete a Shipment Task (`POST` / `PATCH /api/v1/planning/{shipment_id}/tasks`)

```json
{
  "title": "Upload commercial invoice and packing list",
  "description": "Required before origin customs filing",
  "assigned_to": "EXP001",
  "created_by": "EXP001",
  "due_date": "2026-12-18"
}
```

---

## Shared Event & Delivery System (Stages 6 & 6.1)

### Event vs. Delivery Architecture

- **Immutable `AgentEvent` (`app/event_service.py`):** Represents the published domain fact (`SHIPMENT_CREATED`, `PLAN_GENERATED`, `BLOCKER_DETECTED`, etc.). Each event is keyed by `idempotency_key` and never mutated by recipient workers.
- **Per-Recipient `EventDelivery` (`app/event_delivery_service.py`):** When an event is published, `EventService` atomically creates one `EventDelivery` record per intended recipient inside the same transaction. Each delivery tracks independent `delivery_status` (`pending`, `processing`, `processed`, `retry_scheduled`, `failed`), `attempt_count`, `max_attempts`, `lease_expires_at`, `next_retry_at`, `version`, and `consumer_idempotency_key` (`{event_id}:{recipient_agent}`).

### Broadcast Semantics

- **Targeted Events (`target_agent` set):** Creates 1 `EventDelivery` for that target agent.
- **Broadcast Events (`target_agent: null`):** Creates independent `EventDelivery` records for all known `AgentName` roles **except `source_agent`** (preventing self-delivery loops unless `broadcast_recipients` explicitly includes it). One agent processing or failing its delivery never affects any other recipient's delivery status.

### Authentication Model

- Unauthenticated `POST /api/v1/events` and delivery mutation requests are rejected with `401 UNAUTHENTICATED_AGENT`.
- `get_authenticated_source_agent` derives agent identity from trusted backend middleware (`dependency_overrides`) or a verified `INTERNAL_AGENT_AUTH_TOKEN` (`X-Internal-Agent-Token` + `X-Authenticated-Agent`).
- A mismatch between authenticated identity and `source_agent` or `delivery.recipient_agent` is rejected with `403`.
- Development-only simulation (`X-Dev-Agent`) is disabled by default (`ALLOW_DEV_AGENT_IMPERSONATION=false`) and is **ignored** whenever `APP_ENV != "development"`.

### Retry Behavior, Lease Recovery & At-Least-Once Guarantee

- **Atomic Claiming & Optimistic Concurrency:** Workers claim pending or due `retry_scheduled` deliveries atomically via `claim_delivery` (using conditional versioned SQL `UPDATE` in SQLite/PostgreSQL and `threading.RLock()` in JSON). Two workers cannot claim the same active delivery concurrently.
- **Lease Expiration & Crash Recovery:** Each claim sets `lease_expires_at = now + EVENT_LEASE_SECONDS`. If a worker crashes while `processing`, `recover_expired_leases` transitions expired leases to `retry_scheduled` (if `attempt_count < max_attempts`) or terminal `failed`.
- **Retry Backoff:** Retryable failures transition to `retry_scheduled` with exponential backoff (`min(EVENT_RETRY_MAX_SECONDS, EVENT_RETRY_BASE_SECONDS * 2^(attempt_count - 1))`) up to `EVENT_MAX_ATTEMPTS`. Non-retryable failures transition directly to `failed`.
- **Delivery Guarantee:** The platform provides **at-least-once** delivery (not exactly-once). Consumers must guard downstream side effects using `delivery.consumer_idempotency_key` (`{event_id}:{recipient_agent}`).

### Persistence & Production Recommendations

- **JSON Backend (`DATA_BACKEND=json`):** Uses an in-process `threading.RLock` and unique temporary-file replacement (`os.replace`) for crash-safe **single-process demo use only**. Do not run JSON persistence across multiple Uvicorn/Gunicorn worker processes.
- **Production Database (`DATA_BACKEND=postgresql`):** Use PostgreSQL with connection pooling (`DATABASE_URL=postgresql+psycopg://...`) for safe multi-worker concurrent transactions, unique constraint enforcement, and conditional atomic delivery updates.

### Example Event Request (`POST /api/v1/events`)

```json
{
  "shipment_id": "SHP001",
  "event_type": "PLAN_GENERATED",
  "source_agent": "logistics_planning_agent",
  "target_agent": "coordinator_agent",
  "idempotency_key": "shp001-plan-generated-v1",
  "correlation_id": "COR-SHP001-001",
  "schema_version": "1.0",
  "payload": {
    "summary": "Sea LCL planning recommendations generated for Chennai -> Singapore.",
    "data_source": "demo",
    "is_fictional_demo": true,
    "related_record_id": "SHP001",
    "status": "recommendations_generated",
    "details": {
      "recommended_mode": "sea",
      "origin_ports": ["INMAA", "INKAT", "INENR"]
    }
  }
}
```

---

## Document Agent (Stage 7)

### Architecture & Upload Workflow

1. **Upload & Security Validation (`app/document_storage.py`):** Validates filename (blocks `..`, `/`, `\`, null bytes), extension (`ALLOWED_DOCUMENT_TYPES`), file size (`MAX_DOCUMENT_SIZE_MB`), MIME type, and actual magic-byte / OOXML Zip signatures. Stores binary payloads outside static web directories using UUID keys via `DocumentStorageBackend` (`LocalFilesystemDocumentStorage` for demo; S3/MinIO-ready). Never stores raw binary content in JSON/DB or exposes internal storage paths via API.
2. **Malware Scan Hook:** Invokes `MalwareScanner`; the default `NoOpMalwareScanner` records `malware_scan_status="not_performed"` rather than falsely claiming files are clean.
3. **Orchestration (`app/document_agent.py`):** `uploaded` → `processing` → `classify` → `extract` → `validate` → `persist` → `publish event` (`source_agent="document_agent"`).
4. **Supported Document Types:** `COMMERCIAL_INVOICE`, `PACKING_LIST`, `SHIPPING_INSTRUCTIONS`, `BILL_OF_LADING`, `CERTIFICATE_OF_ORIGIN`, and `OTHER` (extensible).
5. **Format Readers & OCR Capabilities (`app/document_extractor.py`):**
   - **Implemented:** `TXT` (direct UTF-8/Latin-1), `PDF` (PyMuPDF page-by-page text + `find_tables()`, encrypted/corrupted detection, automatic routing of image-only pages to OCR), `DOCX` (`python-docx` paragraphs & tables), `XLSX` (`openpyxl` multi-sheet cells).
   - **Optional / Mocked:** `TesseractOCRAdapter` runs only if both `pytesseract` and the `tesseract` binary are installed; otherwise `UnavailableOCRAdapter` reports `ocr_status="unavailable"` and flags manual review (tests use `MockOCRAdapter`). Legacy `.doc` (LibreOffice `soffice`) and `.xls` (`xlrd`) are optional and report unsupported when their dependencies are absent.
   - **Prompt-Injection Guard:** Document text is treated strictly as untrusted data (`<untrusted_document_content>`) and never executed or permitted to override system rules.

### Document Environment Variables

- `DOCUMENT_STORAGE_DIR=storage/documents`
- `MAX_DOCUMENT_SIZE_MB=10`
- `ALLOWED_DOCUMENT_TYPES=pdf,docx,png,jpg,jpeg,txt,xlsx`
- `MAX_ARCHIVE_ENTRIES=1000`
- `MAX_ARCHIVE_UNCOMPRESSED_MB=50`
- `MAX_ARCHIVE_COMPRESSION_RATIO=100`
- `MAX_IMAGE_PIXELS=25000000`
- `MAX_PDF_PAGES=100`
- `MAX_PDF_EXTRACTION_SECONDS=15`
- `MAX_PDF_TEXT_CHARS=500000`
- `MAX_OCR_PAGES=20`
- `USER_AUTH_SECRET=<signing-secret>` (separate from server-to-server `INTERNAL_AGENT_AUTH_TOKEN`)

### Example Document Upload & Processing

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/shipments/SHP001/documents?auto_process=true" \
  -H "Authorization: Bearer <user-session-jwt>" \
  -F "file=@commercial_invoice.pdf;type=application/pdf"
```

### Event Integration & Security (Stage 7 / 7.1)

- Emits `DOCUMENT_UPLOADED`, `DOCUMENT_VALIDATION_PASSED`, `DOCUMENT_NEEDS_REVIEW`, `DOCUMENT_VALIDATION_FAILED`, `DOCUMENT_PROCESSING_FAILED`, and `DOCUMENT_MISSING` via `EventService` with deterministic `idempotency_key` values so retries never create duplicate logical events.
- `DOCUMENT_MISSING` is **only** emitted when an explicit checklist is configured via `POST /api/v1/shipments/{shipment_id}/document-requirements`.
- Event payloads never contain raw document text, full addresses, credentials, or internal filesystem paths.
- End-user document authentication uses server-side auth dependency overrides or HMAC-signed Bearer tokens (`USER_AUTH_SECRET`), strictly separated from server-to-server `INTERNAL_AGENT_AUTH_TOKEN`. Client-supplied `X-Authenticated-Actor` headers cannot impersonate another exporter (`403` on mismatch), and accepted partners or shipment owners only access their authorized `shipment_id`.
- OOXML archives (`docx`/`xlsx`) enforce entry counts, bounded decompression, compression-ratio limits, and XXE-safe XML checks; images enforce `MAX_IMAGE_PIXELS`; PDFs enforce page, text-length, OCR-page, and extraction timeout bounds; downloads emit safe `Content-Disposition` with `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, and `Content-Security-Policy: sandbox`.

---

## Blocker Agent (Stage 8)

### Architecture

1. **`BlockerDetector` (`app/blocker_detector.py`):** Evaluates persisted documents, document validation results, explicit missing-document checklists, tasks (overdue via injectable UTC clock, blocked, failed, high-priority pending), collaborations (rejected, pending past `BLOCKER_PENDING_INVITATION_HOURS`, or explicitly configured `BLOCKER_REQUIRED_PARTNER_ROLES`), and shipment analysis/planning completeness (`LogisticsPlanResponse`). Never invents shipment facts.
2. **`BlockerClassifier` (`app/blocker_classifier.py`):** Assigns transparent `BlockerSeverity` (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `INFO`) and distinguishes **`confirmed_blocker`**, **`potential_risk`**, and **`informational_warning`**. `DOC_NEEDS_REVIEW` is treated as a `potential_risk` (`LOW`), not a confirmed shipment failure; `CRITICAL` is only assigned by deterministic imminent-milestone / quarantined-file rules (never by an LLM).
3. **`BlockerAnalyzer` (`app/blocker_analyzer.py`):** Generates actionable `BlockerResolutionRecommendation` steps deterministically first, with optional structured LLM enrichment (`LLM_ENABLED=true`) strictly validated against detected `BlockerEvidence` and allowed stakeholder roles.
4. **`BlockerService` (`app/blocker_service.py`):** Upserts blockers using canonical fingerprints (`shipment_id:category:source_type:source_id:detection_rule_id`) enforced by a unique constraint (`uq_blocker_shipment_fingerprint`) on SQLite/PostgreSQL and `_json_lock` on JSON. Active blockers update evidence without duplicates; `RESOLVED` blockers reopen (`REOPENED`, incrementing `recurrence_count`) if still failing; `DISMISSED` blockers preserve manual dismissal and are not overwritten. Explicit resolution tasks are created idempotently via `POST /api/v1/blockers/{blocker_id}/tasks` (`blocker-task:{blocker_id}`).
5. **`BlockerAgent` (`app/blocker_agent.py`):** Consumes deliveries assigned exclusively to `AgentName.BLOCKER_AGENT` via Stage 6.1 `EventDeliveryService` (`claim_delivery`, `mark_delivery_processed`, retryable vs. terminal failures, `recover_expired_leases`), emits `BLOCKER_DETECTED`, `BLOCKER_UPDATED`, `BLOCKER_ACKNOWLEDGED`, `BLOCKER_RESOLVED`, `BLOCKER_DISMISSED`, `BLOCKER_ESCALATED`, and `BLOCKER_REOPENED` without raw document content, addresses, or paths, and ignores blocker lifecycle events to prevent event loops.

### Blocker API Endpoints & Security

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/v1/shipments/{shipment_id}/blockers/analyze` | Run on-demand blocker detection & persistence |
| `GET` | `/api/v1/shipments/{shipment_id}/blockers` | List shipment blockers (filter by status, severity, category) |
| `GET` | `/api/v1/shipments/{shipment_id}/blockers/summary` | Summary counts by severity, status, and risk nature |
| `GET` | `/api/v1/blockers/{blocker_id}` | Retrieve single blocker details & audit history |
| `PATCH` | `/api/v1/blockers/{blocker_id}/status` | Transition lifecycle status (acknowledge, resolve, dismiss, reopen, escalate) |
| `PATCH` | `/api/v1/blockers/{blocker_id}/assign` | Assign stakeholder role or user ID |
| `POST` | `/api/v1/blockers/{blocker_id}/tasks` | Idempotently create a linked resolution task |

All blocker endpoints enforce end-user Bearer authentication or server-side auth dependency overrides (`get_authenticated_shipment_actor`) plus shipment-level authorization (`_authorize_shipment_access`), without exposing internal agent tokens.

### Blocker Environment Variables

- `BLOCKER_PENDING_INVITATION_HOURS=48`
- `BLOCKER_STAKEHOLDER_THRESHOLD_HOURS=48`
- `BLOCKER_IMMINENT_DAYS=3`
- `BLOCKER_REQUIRED_PARTNER_ROLES=` (comma-separated `PartnerServiceType` values; empty by default)

---

## Update Agent (Stage 9.1)

### Architecture

1. **`update_templates.py` & `UpdateMessageBuilder` (`app/update_message_builder.py`):** Renders deterministic category, severity, and stakeholder-specific copy across all 23 `AgentEventType` values using verified event payloads only. Optional LLM polish (`LLM_ENABLED=true`) is strictly schema- and fact-validated to reject fabricated vessel names, dates, customs clearances, approvals, or task completions.
2. **`NotificationAdapter` (`app/notification_adapters.py`):** Provides `InAppNotificationAdapter` (records `sent` when persisted in the workspace inbox) plus `MockEmailNotificationAdapter` and `MockSMSNotificationAdapter` (record `prepared`, or `failed` safely on transport failure without impacting in-app notifications). No live emails/SMS/WhatsApp are dispatched.
3. **`UpdateService` (`app/update_service.py`):** Persists `ShipmentUpdate` (`shipment_updates`) and `NotificationRecord` (`notifications`) records idempotently using unique keys (`upd:...`, `ntf:...`), preventing duplicate records under at-least-once delivery.
4. **`UpdateEventHandler` (`app/update_event_handler.py`) & `UpdateAgent` (`app/update_agent.py`):** Consumes `EventDelivery` items assigned strictly to `AgentName.UPDATE_AGENT`, resolves concrete targets from shipment ownership and `CollaborationStatus.ACCEPTED` records only, and applies Stage 6.1 atomic claiming, retries, and lease recovery.

### Update & Notification API Endpoints & Privacy Controls

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/shipments/{shipment_id}/updates` | List shipment updates (requires shipment access) |
| `GET` | `/api/v1/updates/{update_id}` | Get single update (enforces shipment access) |
| `GET` | `/api/v1/shipments/{shipment_id}/notifications` | List notifications strictly scoped to authenticated actor |
| `PATCH` | `/api/v1/notifications/{notification_id}/read` | Mark caller's own notification read (`403` otherwise) |
| `POST` | `/api/v1/agents/update_agent/deliveries/process` | Internal `UPDATE_AGENT`-only delivery trigger (`401`/`403` to users) |

---

## Coordinator Agent & 5-Agent Orchestration (Stage 9.3)

### End-to-End 5-Agent Workflow

1. **Logistics Planning Agent (`app/planning_agent.py`):** Analyzes cargo specs, scores ports/routes/partners, persists `LogisticsPlanResponse`, and (when `EMIT_WORKFLOW_EVENTS=true`) records transactional `SHIPMENT_CREATED` (`platform_service`) + `PLAN_GENERATED` (`logistics_planning_agent`) outbox events.
2. **Collaboration & Tasks (`app/collaboration_service.py`):** Invites/responds to partners and manages tasks, atomically saving `WorkflowEventOutboxRecord` entries attributed to `AgentName.PLATFORM_SERVICE`.
3. **Document Agent (`app/document_agent.py`, `app/document_service.py`):** Classifies, extracts, validates (`pdf`, `docx`, `xlsx`, `png`, `jpg`, `txt`), and emits `DOCUMENT_*` events under `AgentName.DOCUMENT_AGENT`.
4. **Blocker Agent (`app/blocker_agent.py`, `app/blocker_service.py`):** Consumes `BLOCKER_AGENT` deliveries, detects document/task/collaboration blockers deterministically, and publishes `BLOCKER_*` lifecycle events without self-looping.
5. **Update Agent (`app/update_agent.py`, `app/update_service.py`):** Consumes `UPDATE_AGENT` deliveries and generates sanitized `ShipmentUpdate` records + private `NotificationRecord` inbox items (`IN_APP` `sent`, `EMAIL_MOCK`/`SMS_MOCK` `prepared`).
6. **Coordinator Agent (`app/coordinator_planner.py`, `app/coordinator_service.py`, `app/coordinator_agent.py`):**
   - Consumes strictly `AgentName.COORDINATOR_AGENT` deliveries (`coordinator_processed_events` table with `UniqueConstraint("shipment_id", "consumer_idempotency_key")` committed atomically alongside `ShipmentCoordinationState`; crash-recoverable `_tx_journal.json` WAL for JSON demo mode).
   - Runs **bounded multi-round cascades** in deterministic order: **Document Agent → Blocker Agent → Coordinator Reevaluation → Update Agent**, capped by `max_cascade_rounds` (default `3`), returning `remaining_pending_deliveries`, `remaining_unprocessed_documents`, and `more_work_available`.
   - Keeps `coordination_phase` (`initialized`, `planning_ready`, `awaiting_action`, `attention_required`, `coordination_active`) strictly separate from physical shipment status and never claims bookings, customs clearance, or delivery completion.
   - Retries failed `WorkflowEventOutboxRecord` items idempotently (`WorkflowOutboxService`) without creating duplicate events.

### Coordinator API Endpoints & Access Boundaries

| Method | Path | Auth Boundary | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/agents/coordinator_agent/deliveries/process` | Internal `COORDINATOR_AGENT` only (`401`/`403` to users & other agents) | Recover expired leases (`recover_leases=true`), retry failed workflow outbox items, drain `COORDINATOR_AGENT` deliveries, and run bounded cascade |
| `POST` | `/api/v1/shipments/{shipment_id}/coordinate` | End-user Bearer + `_authorize_shipment_access` (`403` if `recover_leases=true`) | Shipment-scoped 4-step coordination run for authorized exporter or `ACCEPTED` collaborator `partner_user_id` |
| `GET` | `/api/v1/shipments/{shipment_id}/coordination` | End-user Bearer + `_authorize_shipment_access` | Inspect current `coordination_phase`, counts, and pending delivery backlog |

### Coordinator Configuration Flags

- `EMIT_WORKFLOW_EVENTS=false` *(disabled by default for Stage 1–9.2 backward compatibility; set `true` in integrated workflows)*
- `WORKFLOW_OUTBOX_MAX_ATTEMPTS=5`
- `COORDINATOR_MAX_CASCADE_ROUNDS=3`

---

## Demo Data, Stage 5–9.1 Limitations

- **Fictional partners:** All records in `data/partners.json` are labelled `(Fictional Demo)` with `is_fictional_demo: true`, `verification_status: "demo_unverified"`, and `availability_status: "unverified"`. Set `ALLOW_DEMO_COLLABORATIONS=false` to reject invitations to fictional demo partners.
- **Unverified schedules and rates:** Demo routes in `data/routes.json` do not include carrier schedules, transit times (`null`), or freight rates.
- **Reference city coordinates:** Distance calculations automatically resolve 9 built-in reference cities (`REFERENCE_CITY_COORDINATES`); other cities require caller-supplied coordinates or fall back to text matching with `distance_km: null`.
- **Advisory scoring only:** All `match_score` values are heuristic suitability scores (`ScoreBreakdown.is_advisory = true`), never guarantees of capacity, pricing, or sailing schedules.
- **Stakeholder identity separation (Stage 9.2):** Business directory IDs (`partner_id`, e.g., `PTR-FF-001`) represent partner organizations rather than login accounts. Collaborator access to shipment resources and stakeholder notifications requires an `ACCEPTED` `CollaborationRecord` bound to the authenticated user identity via `partner_user_id`.
- **Single-process JSON vs. SQLite/PostgreSQL concurrency:** JSON persistence uses an in-process `threading.RLock()` and `_tx_journal.json` WAL recovery for single-process demo use only. Multi-process / multi-worker deployments must use `DATA_BACKEND=sqlite` (WAL mode) or `DATA_BACKEND=postgresql`.
- **On-demand agent & outbox execution (Stage 9.2–9.3):** Pending deliveries and workflow outbox retries execute on demand via `POST /api/v1/agents/coordinator_agent/deliveries/process` or `POST /api/v1/shipments/{shipment_id}/coordinate` (or an external cron/supervisor polling the Coordinator endpoint) without Redis, Kafka, or Celery.
- **No live messaging, async broker, or auto-booking:** Invitations are stored as `"invited"` and require explicit partner response (`"accepted"` or `"rejected"`); events and deliveries persist synchronously in JSON/SQLite/PostgreSQL without Redis, Kafka, or Celery yet. Authentication/authorization integrates with the main backend via `get_authenticated_source_agent` and `get_authenticated_shipment_actor`.
- **OCR & Malware Scanning:** Local OCR requires an external Tesseract binary (`tesseract` on PATH) and defaults to reporting `ocr_unavailable` when absent; malware scanning defaults to `not_performed` until an external AV integration is plugged in. Validation does not certify legal or customs compliance.

---

## Running Tests

```bash
python -m pytest -v
```
