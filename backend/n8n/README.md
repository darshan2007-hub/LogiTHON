# n8n Cloud Workflows & Deployment Guide

This directory contains importable n8n Cloud workflow blueprints designed to work directly with the LogiConnect FastAPI backend (`backend/app/n8n/`).

## 1. Workflow Files Included
1. `workflows/01_voice_command_and_approval.json` (`/webhook/voice-command`)
2. `workflows/02_document_upload_validation_missing.json` (`/webhook/document-upload`)
3. `workflows/03_notifications_delay_monitoring.json` (`/webhook/shipment-update` + delay schedule)
4. `workflows/04_error_recovery_and_retry_logging.json` (`/webhook/error-notification`)

## 2. Import Steps in n8n Cloud
1. Sign in to your n8n Cloud workspace (`https://YOUR_INSTANCE.app.n8n.cloud`).
2. Import each JSON file under **Workflows -> Import from File**.
3. Configure Credentials & Environment Variables in n8n Cloud:
   - **Header Auth** credential: Header Name `X-N8N-Webhook-Secret`, Header Value matching `N8N_WEBHOOK_SECRET` in `backend/.env`.
   - **Gmail OAuth2** credential (for customer & ops emails).
   - **WhatsApp Business Cloud API** credential + pre-approved templates (`shipment_status_update`, `logistics_error_alert`).
   - n8n Environment Variables: `GEMINI_API_KEY`, `LOGICONNECT_BACKEND_URL` (public HTTPS URL of FastAPI backend), `N8N_WEBHOOK_SECRET`.
4. **Activate** each workflow and copy its Production Webhook URL into `backend/.env`:
   - `N8N_ENABLED=true`
   - `N8N_BASE_URL`
   - `N8N_VOICE_WEBHOOK_URL`
   - `N8N_DOCUMENT_WEBHOOK_URL`
   - `N8N_SHIPMENT_WEBHOOK_URL`
   - `N8N_ERROR_WEBHOOK_URL`
   - `N8N_WEBHOOK_SECRET`
