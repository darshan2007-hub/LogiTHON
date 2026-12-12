# LogiConnect — Clean Start & Demo Data Removal Report

**Date:** 2026-12-12  
**Status:** Complete (Frontend, Backend Runtime State, Authentication & Analytics Cleaned)

---

## 1. Demo Data Sources Identified

Inspection across the frontend (`src/`) and backend (`backend/`) identified the following pre-populated and hardcoded demonstration data sources:

### Backend Sources
- **Multi-provider ecosystem runtime state (`backend/data/state/ecosystem_state.json`, 46,879 bytes):** Pre-seeded 12 fictional providers (`PRV-FF-A/B/C`, `PRV-CB-1/2`, `PRV-TR-1/2`, `PRV-SL-1/2`, `PRV-WH-1/2`, `PRV-AL-1/2`, `PRV-GH-1`, `PRV-DA-1`, `PRV-IM-1`), 3 demo shipments (`EXP-2026-0418`, `EXP-2026-0419`, `EXP-2026-0429`), 4 service requests (`SRQ-SEED-*`), 4 quotations (`QT-SEED-*`), 3 documents (`EDOC-SEED-*`), 1 warehouse record (`WOP-SEED-01`), 1 air booking (`ABK-SEED-0429`), 1 chat message (`MSG-SEED-01`), and 1 activity entry (`ACT-SEED-01`).
- **Auto-seeding on load (`backend/app/ecosystem/ecosystem_service.py`):** `_load_state()` called `_seed_initial_state()` automatically whenever state was missing and re-merged seed providers, shipments, and air bookings on every read. `_resolve_actor_name()` also hardcoded `"Southern Spice & Herb Exports Pvt. Ltd."` for `USR-EXPORTER-01`.
- **Agent runtime state files (`backend/data/state/`):** Pre-existing runtime data across `activities.json`, `blockers.json`, `coordination_states.json`, `coordinator_processed_events.json`, `events.json`, `event_deliveries.json`, `n8n_executions.json`, `notifications.json`, `plans.json`, `updates.json`, and `workflow_outbox.json`.
- **Synthetic 10-year historical generator (`backend/app/workflow_analytics.py`):** Module-level `HISTORICAL_SHIPMENTS_CACHE = _generate_historical_shipments()` generated ~440 deterministic fake historical shipments (2017–2026) and defaulted `workflowAnalysis` to a hardcoded `"EXP-2026-0418"` scenario.
- **Stage 1–3 catalog dataset (`backend/data/partners.json`):** Contained 9 fictional demo partner records flagged `is_fictional_demo: true`.

### Frontend Sources
- **Workspace seed arrays (`src/data/mockData.ts`, `src/data/roleOperationsData.ts`):** Contained `DEMO_PROFILES`, `INITIAL_SHIPMENTS`, `INITIAL_STAKEHOLDERS`, `INITIAL_DOCUMENTS`, `INITIAL_CHECKLISTS`, `INITIAL_TASKS`, `INITIAL_ACTIVITIES`, `AI_PLANS`, `INITIAL_ALERTS`, `INITIAL_TRANSPORT_ASSIGNMENTS`, `INITIAL_QUOTATIONS`, `INITIAL_CLEARANCES`, `INITIAL_BOOKINGS`, `INITIAL_CONTAINERS`, `INITIAL_VESSELS`, and `INITIAL_BL_RECORDS`.
- **Authentication & Demo Quick-Login (`src/components/LoginPage.tsx`, `src/pages/auth/LoginPage.tsx`, `src/context/AppContext.tsx`, `src/services/ecosystemApi.ts`):** Hardcoded `DEMO_ACCOUNTS` (`demo@exporter.com`, password `demo1234`), domain-only auto-login, `ananya@kaverispices.in` / Instant Role Inspection buttons, and `resolveEmailPersonaOverride()`.
- **Partner Management (`src/pages/forwarder/PartnerManagementPage.tsx`):** Hardcoded `PARTNER_DIRECTORY` with 6 fictional partner companies.
- **Analytics & Maps (`src/services/workflowAnalyticsClient.ts`, `src/pages/analytics/AnalyticsDashboardPage.tsx`, `src/data/mapLocations.ts`):** Client-side deterministic 10-year fake shipment generator, default `EXP-2026-0418` live sandbox state, non-zero fallback funnel counts, and simulated GPS vehicle/vessel markers (`Vehicle ... (Demo GPS)`, `Simulated Vessel Position`).
- **Hardcoded page/form defaults:** `CustomsDashboard.tsx` (`EXP-2026-0418` pipeline), `ExporterDashboard.tsx` (`'shp-101'` link & static `'done'` tracker steps), `ForwarderDashboard.tsx` (`Next cut-off Dec 13`), `CreateShipmentPage.tsx` (`Southern Spice & Herb Exports Pvt. Ltd., Chennai`), `QuotationComparisonPage.tsx` (`EXP-2026-0419`), `ServiceRequestsPage.tsx` (quote defaults), `AirlineBookingsPage.tsx` (`EXP-2026-0429`, `EK-545`, `PRV-AL-1`), `GroundHandlingOpsPage.tsx` (`EXP-2026-0429`, `AAICLAS MAA Export Shed 2`), `WarehouseOperationsPage.tsx` (`EXP-2026-0418`, `Ennore Cold-Bay C2`), `ContainerManagementPage.tsx` (`PCCL-884120-IN`), `TopNavbar.tsx` (`Demo Local`), and `backendApi.ts` (`WORKSPACE_EXPORTER_ID`, `ROLE_TO_DEMO_PARTNER`, fictional catalog partner mapping).

---

## 2. Demo Records Removed

- Cleared all runtime JSON state stores in `backend/data/state/*.json`:
  - `activities.json`, `blockers.json`, `coordination_states.json`, `coordinator_processed_events.json`, `events.json`, `event_deliveries.json`, `n8n_executions.json`, `notifications.json`, `plans.json`, `updates.json`, `workflow_outbox.json` reset to `{}`.
  - `ecosystem_state.json` reset to empty `EcosystemPersistedState` (`users=0, providers=0, shipments=0`, zero requests, quotations, documents, bookings, warehouse ops, messages, notifications, or activity).
- Verified `backend/storage/documents/` holds zero leftover demo files.
- Removed automatic demo seeding in `EcosystemService._load_state()` so empty files/starts always boot with `0` users, `0` providers, and `0` shipments.
- Replaced synthetic runtime `HISTORICAL_SHIPMENTS_CACHE` in `backend/app/workflow_analytics.py` and `getLocalHistoricalShipments()` in `src/services/workflowAnalyticsClient.ts` with empty lists.

---

## 3. Data Preserved

- **Database Schema & Alembic Migrations:** Preserved all 20 SQLAlchemy ORM tables (`backend/app/data_loader.py`) and Alembic baseline migration `17ace97e04ca_baseline_schema.py` (`backend/alembic/`). No tables or schemas were dropped.
- **Geographic Reference Catalogs:** Preserved `backend/data/ports.json` (10 reference sea/air ports including Chennai `INMAA`/`MAA`, Ennore `INENR`, Kattupalli `INKAT`, Nhava Sheva `INNSA`, Tuticorin `INTUT`, Singapore `SGSIN`/`SIN`, Port Klang `MYPKG`, Jebel Ali `AEJEA`, Dubai Air `DXB`) and `backend/data/routes.json` (7 reference sea/air corridors) used for shipment creation and route validation.
- **Authentication Security & Secrets:** Preserved `.env` configuration (untouched), HMAC-SHA256 `create_signed_user_token` / `verify_signed_user_token`, S3/storage interfaces, Gemini RAG chatbot, n8n integration, and all 5 backend agent engines.
- **User Account Preservation:** `backend/scripts/clean_start.py` (`clear_demo_state()`) is explicitly designed to preserve genuine registered user/provider accounts while clearing demo operational data.

---

## 4. Hardcoded Sample Data Removed

- **`src/data/mockData.ts` & `src/data/roleOperationsData.ts`:** Replaced populated arrays/maps with empty arrays/maps (`[]`, `{}`) and replaced `DEMO_PROFILES` company/person identities with neutral `createBlankProfile(role)`.
- **`src/context/AppContext.tsx`:** Removed `DEMO_PROFILES` persona assignment on login/register/role-switch, removed `resolveEmailPersonaOverride`, removed hardcoded `'NordicBridge Freight Partners'` inside `regeneratePlan`, and synchronized workspace state (`shipments`, `documents`, `activities`, `quotations`) cleanly from backend `/api/v1/ecosystem/overview`. Implemented real `/api/v1/auth/register`, `/api/v1/auth/login`, and `/api/v1/auth/profile` flows with PBKDF2-HMAC-SHA256 salted password verification on the backend (`backend/app/ecosystem/ecosystem_service.py` & `backend/app/api.py`).
- **`src/components/LoginPage.tsx` & `src/pages/auth/LoginPage.tsx`:** Removed `DEMO_ACCOUNTS`, `demo1234`, `demo@exporter.com`, `ananya@kaverispices.in`, and Instant Role Inspection demo buttons; added clean link to `/register`.
- **`src/pages/forwarder/PartnerManagementPage.tsx`:** Removed hardcoded 6-company `PARTNER_DIRECTORY`; now queries real registered providers via `fetchEcosystemProviders({})`.
- **`src/services/backendApi.ts`:** Removed `WORKSPACE_EXPORTER_ID`, `ROLE_TO_DEMO_PARTNER`, and suppressed `partners.json` demo catalog companies from UI `AIPlan.partners`.
- **`src/data/mapLocations.ts`:** Removed simulated GPS vehicle marker (`Vehicle ... (Demo GPS)`) and simulated vessel marker (`Simulated Vessel Position`) from transporter/vessel maps; maps plot actual pickup/port/destination coordinates and corridor routes only.
- **Operational Pages:** Removed hardcoded sample IDs/values from `CreateShipmentPage.tsx`, `QuotationComparisonPage.tsx`, `ServiceRequestsPage.tsx`, `AirlineBookingsPage.tsx`, `GroundHandlingOpsPage.tsx`, `WarehouseOperationsPage.tsx`, `ContainerManagementPage.tsx`, `AnalyticsDashboardPage.tsx`, `CustomsDashboard.tsx`, `ExporterDashboard.tsx`, `ForwarderDashboard.tsx`, `TopNavbar.tsx`, and `ChatInput.tsx`.

---

## 5. Seed Scripts Changed

- **`backend/app/ecosystem/ecosystem_service.py`:** Renamed `_seed_initial_state()` to `build_demo_seed_state()` (never auto-executed during normal startup or `_load_state()`). Added explicit opt-in `seed_demo_state(overwrite=False)` and `clear_demo_state()`.
- **`backend/scripts/seed_demo.py` (New):** Separated development demo seeding into an explicit standalone CLI script (`python scripts/seed_demo.py`) decoupled from app startup.
- **`backend/scripts/clean_start.py` (New):** Added safe cleanup script to clear demo runtime JSON files (`backend/data/state/*.json`) and optionally (`--with-db`) remove known demo rows (`EXP-2026-0418/0419/0429`, `PTR-%` fictional catalog rows) from SQL databases without dropping schemas or deleting genuine users.
- **`backend/tests/test_ecosystem_workflow.py` & `backend/tests/test_air_cargo_workflow.py`:** Updated test fixture setup (`_build_client`) to invoke `EcosystemService(data_loader=loader).seed_demo_state()` explicitly in isolated `tmp_path` test directories so multi-provider E2E tests stay deterministic without polluting production/runtime startup.

---

## 6. Empty States Implemented

- **Shipments (`ExporterDashboard.tsx`, `ShipmentTable.tsx`, `AllShipmentsPage.tsx`):** `"No shipments yet"` with working `+ Create Shipment` link (`/shipments/new`).
- **Service Provider Directory & Partner Management (`ServiceProviderDirectoryPage.tsx`, `PartnerManagementPage.tsx`):** `"No service providers available yet. Registered logistics partners will appear here."`
- **Service Requests & Quotations (`ServiceRequestsPage.tsx`, `QuotationComparisonPage.tsx`):** `"No quotation requests yet."` / `"No quotations submitted for this shipment yet"` with navigation links between Directory and Quotations.
- **Documents (`DocumentCentrePage.tsx`, `ExporterDashboard.tsx`, `ForwarderDashboard.tsx`):** `"No documents uploaded yet. Documents related to your shipments will appear here."`
- **Notifications & Alerts (`TopNavbar.tsx`, `AlertsCentrePage.tsx`):** `"You're all caught up."`
- **Operational Activity (`ExporterDashboard.tsx`, `ForwarderDashboard.tsx`, `TimelinePage.tsx`):** Clean empty state notices when zero events exist.
- **Analytics (`AnalyticsDashboardPage.tsx`):** Zeroed KPIs (`0`, `0%`, `0h`) and `"No completed shipments recorded yet."` empty state in the Completed Process Details Ledger.

---

## 7. Dashboard Cleanup Completed

All stakeholder dashboards now start at `0` metrics and show contextual empty states until real consignments, requests, quotations, documents, or milestones exist:
- **Exporter (`ExporterDashboard.tsx`):** 0 Active Shipments, 0 Open Tasks, 0/0 Docs, 0 Connected Partners, no fake milestone tracker box when shipments = 0.
- **Freight Forwarder (`ForwarderDashboard.tsx`):** 0 Assigned Shipments, 0.0t Gross Cargo Load, 0 Plans, 0 Tasks, empty quotation/shipment/document sections.
- **Customs Broker (`CustomsDashboard.tsx`):** 0 Assigned Shipments, 0 Submitted Docs, dynamic pipeline replaced with `"No assigned clearance requests yet."`
- **Transporter (`TransporterDashboard.tsx`):** 0 Assignments, 0 Pickups, 0 In Transit, 0 Completed Deliveries, empty table message.
- **Shipping Line (`LinerDashboard.tsx`):** 0 Pending/Confirmed Bookings, 0 Allocated Containers, 0 B/L Pending, empty table states.
- **Warehouse (`WarehouseDashboard.tsx`), Airline (`AirlineDashboard.tsx`), Ground Handler (`GroundHandlerDashboard.tsx`), Destination / Importer (`DestinationConsigneeDashboard.tsx`):** All start with `0` counts and empty consignment/booking/terminal lists.

---

## 8. Database Cleanup Results

- **JSON Runtime Store (`backend/data/state/`):** Executed `python scripts/clean_start.py` -> verified `users=0, providers=0, shipments=0` across `ecosystem_state.json` and empty `{}` across all 11 agent state JSON files.
- **PostgreSQL / SQL Database (`--with-db`):** Executed `python scripts/clean_start.py --with-db`. JSON state was cleaned (`0` records); database SQL cleanup was safely skipped with a sanitized message because the configured Supabase host (`db.sbcsdtpcwerfsufthciy.supabase.co`) did not resolve via DNS (`[Errno 11001] getaddrinfo failed`). No schema or tables were altered or dropped. Once IPv4/pooler database connectivity is active, run `.\.venv\Scripts\python.exe scripts\clean_start.py --with-db` from `backend/`.

---

## 9. Features Tested

1. **Backend Test Suite (`pytest -p no:cacheprovider`):**
   - Executed all tests including new [`test_clean_start.py`](file:///c:/Users/darshan.s/OneDrive/Desktop/intro/backend/tests/test_clean_start.py): **187 passed, 1 warning**.
   - Verified zero demo records on fresh startup (`total == 0` providers, `completedShipments == 0` analytics), real user registration (`exporter`, `freight_forwarder`, `customs_broker`, `transporter`, `airline`), password verification/rejection, empty exporter overview, real shipment creation, service request, quotation submission & acceptance, document upload, milestone update, and notification delivery.
2. **Frontend Production Build (`npm run build`):**
   - `tsc -b && vite build` passed with exit code `0` (`dist/index.html`, CSS, and JS bundles generated cleanly).
3. **Live Server Clean-Start HTTP E2E Test (`uvicorn` + `vite`):**
   - Verified live server started with `INITIAL_PROVIDERS=0` and `INITIAL_HISTORY_SHIPMENTS=0`.
   - Executed full registration across 6 roles (Exporter, Freight Forwarder, Customs Broker, Transporter, Airline, Shipping Line), sign-in via `/api/v1/auth/login`, empty initial Exporter overview (`0` shipments), shipment creation (`EXP-LIVE-001`), RFQ, quotation submission & acceptance, document upload, milestone update (`BOOKING_CONFIRMED`), notification creation (`notifs=3`), and frontend HTTP `200` on `http://localhost:5173/`.
   - Reset runtime state immediately afterward via `clean_start.py` and confirmed `POST_RESET_PROVIDERS=0` (`users=0, providers=0, shipments=0`).
4. **Browser Subagent Note:** Automated Chrome UI driving could not attach because local Chrome remote debugging (`DevToolsActivePort`) is not enabled on this machine; UI cleanliness and build safety were verified via `tsc -b && vite build`, static demo-string scans, and live Vite+FastAPI HTTP testing.

---

## 10. Remaining Demo Data (If Any)

- **`src/data/shipmentData.ts` & `src/components/LogisticsJourney.tsx` (Public Intro Animation Only):** Retains illustrative label copy used exclusively for the unauthenticated `/` landing-page scroll journey animation before `/login`. None of this data enters authenticated dashboards, APIs, or workspaces.
- **`backend/data/partners.json`:** Retained on disk strictly because existing Stage 1–3 backend unit/API tests (`test_data_loader.py`, `test_partner_matcher.py`, `test_planning_agent.py`, `test_api.py`, `test_stage9_4_audit.py`) assert against that catalog file (`is_fictional_demo: true`). Live frontend partner recommendations in `src/services/backendApi.ts` and `ServiceProviderDirectoryPage.tsx` ignore it completely and display only genuinely registered providers from `EcosystemService`.
