"""Dedicated Google Gemini API service with controlled backend tool calling."""

from __future__ import annotations

import logging
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.chatbot.logistics_tools import AuthorizedLogisticsToolkit
from app.chatbot.prompt_templates import GEMINI_SYSTEM_INSTRUCTION

logger = logging.getLogger(__name__)


class ChatbotLLMError(RuntimeError):
    """Raised when the upstream Gemini/LLM call fails (never exposes raw API keys)."""


class GeminiAuthError(ChatbotLLMError):
    """Raised when GEMINI_API_KEY is rejected by Google Gemini API."""


class GeminiQuotaError(ChatbotLLMError):
    """Raised when Google Gemini API quota or rate limits are exceeded."""


def _str_prop(desc: str) -> Dict[str, Any]:
    return {"type": "STRING", "description": desc}


def _int_prop(desc: str) -> Dict[str, Any]:
    return {"type": "INTEGER", "description": desc}


def _bool_prop(desc: str) -> Dict[str, Any]:
    return {"type": "BOOLEAN", "description": desc}


TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "name": "get_shipment_details",
        "description": "Retrieve full shipment details (origin, destination, cargo, mode, weight, container if extracted, status) for an authorized shipment_id.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment reference ID (e.g., EXP-2026-0418 or SHP001).")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "search_shipments",
        "description": "Search shipments authorized for the current user by keyword, 'delayed' filter, or retrieve chronological previous/latest shipments.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": _str_prop("Optional search text, cargo keyword, 'latest', or 'previous'."),
                "filter_status": _str_prop("Optional filter such as 'delayed'."),
                "include_previous": _bool_prop("Set true when the user asks for the previous shipment."),
            },
        },
    },
    {
        "name": "get_shipment_status",
        "description": "Get the current planning status, coordination readiness, and active blocker count of a shipment.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_shipment_tracking",
        "description": "Retrieve latest recorded shipment tracking events, workflow updates, and location milestones (notes clearly when live external AIS/GPS tracking is not connected).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "shipment_id": _str_prop("The shipment ID."),
                "limit": _int_prop("Maximum tracking events to return (default 10)."),
            },
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_container_details",
        "description": "Search authorized shipments and documents for a container number (e.g. ABCD1234567) and retrieve its tracking status.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "container_number": _str_prop("The container number to look up."),
                "shipment_id": _str_prop("Optional specific shipment ID to restrict search."),
            },
            "required": ["container_number"],
        },
    },
    {
        "name": "get_shipment_history",
        "description": "Retrieve chronological shipment activity history events.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_exporter_details",
        "description": "Retrieve verified exporter details from shipment plan and extracted documents (separating exporter from consignee/importer/shipper).",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_importer_details",
        "description": "Retrieve importer details from shipment documents without confusing with exporter or shipper.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_consignee_details",
        "description": "Retrieve consignee (receiver) and notify party details from shipment documents with conflict detection across documents.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_shipper_details",
        "description": "Retrieve shipper details named on shipping instructions / B/L separately from exporter and consignee.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "list_shipment_documents",
        "description": "List uploaded documents for a shipment, with optional date-range filter (e.g., days_back=7 for last week).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "shipment_id": _str_prop("The shipment ID."),
                "days_back": _int_prop("Optional number of days back from today (e.g. 7 for last week)."),
                "date_from": _str_prop("Optional ISO start date YYYY-MM-DD."),
                "date_to": _str_prop("Optional ISO end date YYYY-MM-DD."),
            },
            "required": ["shipment_id"],
        },
    },
    {
        "name": "search_documents",
        "description": "Search uploaded documents across authorized shipments by filename, document type, or content.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": _str_prop("Search query keyword."),
                "shipment_id": _str_prop("Optional shipment ID filter."),
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_document_details",
        "description": "Get metadata, upload date, processing status, and validation errors/warnings for a specific document_id.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"document_id": _str_prop("The document ID (e.g. DOC-...).")},
            "required": ["document_id"],
        },
    },
    {
        "name": "get_document_history",
        "description": "Retrieve chronological document upload history and human review audit trail, distinguishing historical snapshots from the latest active document.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "shipment_id": _str_prop("Optional shipment ID."),
                "document_id": _str_prop("Optional document ID."),
            },
        },
    },
    {
        "name": "get_document_extracted_content",
        "description": "Retrieve extracted fields and text content of an uploaded document (to answer invoice amounts, dates, summaries, or field values).",
        "parameters": {
            "type": "OBJECT",
            "properties": {"document_id": _str_prop("The document ID.")},
            "required": ["document_id"],
        },
    },
    {
        "name": "get_missing_documents",
        "description": "Check required document checklist for a shipment and return missing document types.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_shipment_blockers",
        "description": "Retrieve detected blockers, severity, status, and recommended actions for a shipment.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_workflow_updates",
        "description": "Retrieve recent workflow/stakeholder updates for a shipment (defaults to last 5).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "shipment_id": _str_prop("The shipment ID."),
                "limit": _int_prop("Max updates to return (default 5)."),
            },
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_customs_clearance_status",
        "description": "Retrieve customs readiness status, documents summary, and customs/compliance blockers.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "get_shipment_collaborators",
        "description": "Retrieve logistics partners and collaboration statuses for a shipment.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"shipment_id": _str_prop("The shipment ID.")},
            "required": ["shipment_id"],
        },
    },
]


def _classify_gemini_error(exc: Exception) -> ChatbotLLMError:
    """Convert raw Gemini SDK/network exceptions into sanitized key-free ChatbotLLMError."""
    msg = str(exc)
    lowered = msg.lower()
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)

    if (
        status_code in (401, 403)
        or "api_key_invalid" in lowered
        or "api key not valid" in lowered
        or "permission_denied" in lowered
    ):
        logger.error("Gemini authentication failure (status=%s)", status_code)
        return GeminiAuthError(
            "Gemini API key was rejected. Verify GEMINI_API_KEY in the backend .env configuration."
        )

    if status_code == 429 or "resource_exhausted" in lowered or "quota" in lowered or "rate limit" in lowered:
        logger.warning("Gemini quota/rate-limit error (status=%s)", status_code)
        return GeminiQuotaError(
            "Gemini API quota or rate limit exceeded. Please wait a moment and try again."
        )

    logger.error("Gemini API error (%s, status=%s)", type(exc).__name__, status_code)
    return ChatbotLLMError(
        "The Gemini AI service encountered a temporary error processing your request."
    )


class GeminiLogisticsService:
    """Orchestrates Google Gemini function calling over AuthorizedLogisticsToolkit."""

    def __init__(
        self,
        *,
        client_factory: Optional[Callable[[str], Any]] = None,
        mock_runner: Optional[
            Callable[[str, AuthorizedLogisticsToolkit, List[str], Optional[str]], str]
        ] = None,
    ) -> None:
        self._client_factory = client_factory
        self._mock_runner = mock_runner

    @staticmethod
    def resolve_config() -> Tuple[str, str]:
        """Return (api_key, model_name) from environment without ever logging secrets."""
        api_key = os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip()
        model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
        return api_key, model_name

    def is_configured(self) -> bool:
        api_key, _ = self.resolve_config()
        return bool(api_key or self._mock_runner is not None)

    def run_conversation(
        self,
        *,
        question: str,
        toolkit: AuthorizedLogisticsToolkit,
        history_lines: List[str],
        active_shipment_id: Optional[str] = None,
        max_tool_rounds: int = 6,
    ) -> Tuple[str, str]:
        """Execute Gemini intent detection + controlled backend tool calls, returning (answer, model_used)."""
        api_key, model_name = self.resolve_config()

        if self._mock_runner is not None:
            answer = self._mock_runner(question, toolkit, history_lines, active_shipment_id)
            return answer, model_name

        if not api_key:
            raise ChatbotLLMError("GEMINI_API_KEY is not configured.")

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ChatbotLLMError("google-genai package is not installed on the server.") from exc

        try:
            client = self._client_factory(api_key) if self._client_factory else genai.Client(api_key=api_key)
        except Exception as exc:
            raise _classify_gemini_error(exc) from exc

        declarations = [types.FunctionDeclaration(**schema) for schema in TOOL_SCHEMAS]
        config = types.GenerateContentConfig(
            system_instruction=GEMINI_SYSTEM_INSTRUCTION,
            tools=[types.Tool(function_declarations=declarations)],
            temperature=0.1,
            max_output_tokens=900,
        )

        context_prefix_parts: List[str] = []
        if active_shipment_id:
            context_prefix_parts.append(f"ACTIVE SHIPMENT ID IN THIS SESSION: {active_shipment_id}")
        else:
            context_prefix_parts.append(
                "ACTIVE SHIPMENT ID: Not explicitly selected yet (if needed, inspect authorized shipments using search_shipments or ask for clarification)."
            )
        if history_lines:
            context_prefix_parts.append(
                "RECENT SESSION TURNS (SAME AUTHENTICATED USER ONLY):\n" + "\n".join(history_lines)
            )
        context_prefix_parts.append(f"USER REQUEST:\n{question}")

        contents: List[Any] = ["\n\n".join(context_prefix_parts)]

        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )

            rounds = 0
            while getattr(response, "function_calls", None) and rounds < max_tool_rounds:
                rounds += 1
                if response.candidates and response.candidates[0].content:
                    contents.append(response.candidates[0].content)

                fn_parts: List[Any] = []
                for fc in response.function_calls:
                    fn_name = getattr(fc, "name", "")
                    fn_args = dict(getattr(fc, "args", None) or {})
                    tool_output = toolkit.dispatch(fn_name, fn_args)
                    fn_parts.append(
                        types.Part.from_function_response(
                            name=fn_name,
                            response={"result": tool_output},
                        )
                    )

                contents.append(types.Content(role="user", parts=fn_parts))
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )

            final_text = (getattr(response, "text", None) or "").strip()
            if not final_text:
                # Fallback summary if model exited tool loop cleanly without trailing text
                final_text = (
                    "Retrieved authorized records for your request."
                    if toolkit.called_tools
                    else "I could not generate a response from the retrieved shipment records."
                )
            return final_text, model_name
        except ChatbotLLMError:
            raise
        except Exception as exc:
            raise _classify_gemini_error(exc) from exc
