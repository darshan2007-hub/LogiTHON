"""Pydantic request/response schemas for the LogiTHON Gemini Logistics Chatbot."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    """Inbound natural-language question optionally scoped to an explicit shipment_id."""

    model_config = ConfigDict(extra="forbid")

    shipment_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    question: str = Field(..., min_length=1, max_length=1500)
    conversation_id: Optional[str] = Field(default=None, min_length=1, max_length=128)

    @field_validator("shipment_id", "question", "conversation_id", mode="before")
    @classmethod
    def strip_inputs(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value


class ChatSourceReference(BaseModel):
    """Citation referencing a document or shipment record used to ground the answer."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    filename: str
    page: Optional[int] = Field(default=None, ge=1)
    source_type: Literal[
        "document",
        "shipment_plan",
        "blocker",
        "update",
        "task",
        "activity",
        "review",
    ] = "document"
    document_type: Optional[str] = None
    upload_timestamp: Optional[str] = None
    processing_status: Optional[str] = None
    validation_status: Optional[str] = None
    download_url: Optional[str] = None
    snippet: Optional[str] = None


class ChatHistoryTurn(BaseModel):
    """Single bounded turn stored inside a user- and shipment-scoped conversation."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str
    active_shipment_id: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatResponse(BaseModel):
    """Structured grounded chatbot response returned by POST /api/v1/chat."""

    model_config = ConfigDict(extra="forbid")

    answer: str
    intent: str = "general_logistics_query"
    data: Dict[str, Any] = Field(default_factory=dict)
    sources: List[ChatSourceReference] = Field(default_factory=list)
    conversation_id: str
    shipment_id: Optional[str] = None
    model_used: str = "gemini-3.5-flash-lite"
    warnings: List[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
