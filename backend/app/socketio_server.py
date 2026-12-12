"""Real-time Socket.IO server for LogiConnect stakeholder-to-stakeholder direct messaging."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

import anyio
import socketio

from app.messaging_service import DirectMessageRecord, DirectMessageSendRequest, DirectMessagingService

logger = logging.getLogger(__name__)


def user_room(user_id: str) -> str:
    return f"user:{user_id}"


def create_socketio_server(
    *,
    verify_token_fn: Callable[[str], Dict[str, Any]],
    get_messaging_service_fn: Callable[[], DirectMessagingService],
) -> socketio.AsyncServer:
    """Create and configure the Socket.IO AsyncServer using existing JWT auth."""
    sio = socketio.AsyncServer(
        async_mode="asgi",
        cors_allowed_origins="*",
        logger=False,
        engineio_logger=False,
    )

    @sio.event
    async def connect(sid: str, environ: Dict[str, Any], auth: Optional[Dict[str, Any]] = None) -> None:
        raw_token = ""
        if isinstance(auth, dict) and auth.get("token"):
            raw_token = str(auth["token"]).strip()
        if not raw_token:
            auth_header = str(environ.get("HTTP_AUTHORIZATION", "") or "").strip()
            if auth_header.lower().startswith("bearer "):
                raw_token = auth_header[7:].strip()

        if not raw_token:
            raise socketio.exceptions.ConnectionRefusedError("JWT token required for Socket.IO connection.")

        try:
            claims = verify_token_fn(raw_token)
            user_id = str(claims.get("sub") or "").strip()
            role = str(claims.get("role") or "").strip()
            if not user_id:
                raise ValueError("Missing subject claim.")
        except Exception as exc:
            logger.warning("Socket.IO auth rejected sid=%s reason=%s", sid, type(exc).__name__)
            raise socketio.exceptions.ConnectionRefusedError("Invalid or expired JWT token.") from exc

        await sio.save_session(sid, {"user_id": user_id, "role": role})
        await sio.enter_room(sid, user_room(user_id))
        await sio.emit("messaging_connected", {"user_id": user_id, "role": role}, to=sid)

    @sio.event
    async def disconnect(sid: str) -> None:
        return None

    @sio.event
    async def send_message(sid: str, data: Dict[str, Any]) -> Dict[str, Any]:
        session = await sio.get_session(sid)
        sender_id = str(session.get("user_id") or "")
        sender_role = str(session.get("role") or "")
        if not sender_id:
            return {"ok": False, "error": "Unauthenticated socket session."}

        try:
            svc = get_messaging_service_fn()
            req = DirectMessageSendRequest(
                recipient_user_id=str(data.get("recipient_user_id") or ""),
                body=str(data.get("body") or ""),
                shipment_id=data.get("shipment_id"),
            )
            msg = svc.send_message(req, sender_user_id=sender_id, sender_role=sender_role)
            msg_json = msg.model_dump(mode="json")
            await sio.emit("new_message", msg_json, room=user_room(msg.recipient_user_id))
            await sio.emit("new_message", msg_json, room=user_room(msg.sender_user_id))
            unread = svc.get_unread_count(actor_user_id=msg.recipient_user_id)
            await sio.emit(
                "unread_count_updated",
                {"user_id": msg.recipient_user_id, "unread_count": unread},
                room=user_room(msg.recipient_user_id),
            )
            return {"ok": True, "message": msg_json}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @sio.event
    async def mark_read(sid: str, data: Dict[str, Any]) -> Dict[str, Any]:
        session = await sio.get_session(sid)
        reader_id = str(session.get("user_id") or "")
        if not reader_id:
            return {"ok": False, "error": "Unauthenticated socket session."}

        conversation_id = str((data or {}).get("conversation_id") or "")
        if not conversation_id:
            return {"ok": False, "error": "conversation_id is required."}

        try:
            svc = get_messaging_service_fn()
            receipt = svc.mark_conversation_read(conversation_id, actor_user_id=reader_id)
            if receipt["message_ids"]:
                await sio.emit(
                    "messages_read",
                    {
                        "conversation_id": conversation_id,
                        "reader_user_id": reader_id,
                        "message_ids": receipt["message_ids"],
                        "read_at": receipt["read_at"],
                    },
                    room=user_room(receipt["other_user_id"]),
                )
            unread = svc.get_unread_count(actor_user_id=reader_id)
            await sio.emit(
                "unread_count_updated",
                {"user_id": reader_id, "unread_count": unread},
                room=user_room(reader_id),
            )
            return {"ok": True, **receipt}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return sio


def emit_new_message_sync(
    sio: Optional[socketio.AsyncServer],
    msg: DirectMessageRecord,
    recipient_unread_count: int,
) -> None:
    """Safely emit Socket.IO events from synchronous FastAPI threadpool endpoints."""
    if sio is None:
        return
    msg_json = msg.model_dump(mode="json")

    async def _send() -> None:
        await sio.emit("new_message", msg_json, room=user_room(msg.recipient_user_id))
        await sio.emit("new_message", msg_json, room=user_room(msg.sender_user_id))
        await sio.emit(
            "unread_count_updated",
            {"user_id": msg.recipient_user_id, "unread_count": recipient_unread_count},
            room=user_room(msg.recipient_user_id),
        )

    try:
        anyio.from_thread.run(_send)
    except Exception:
        # In pure TestClient or non-anyio sync calls without active portal, ignore cleanly
        pass


def emit_read_receipt_sync(
    sio: Optional[socketio.AsyncServer],
    receipt: Dict[str, Any],
    reader_unread_count: int,
) -> None:
    """Safely emit read receipts from synchronous FastAPI threadpool endpoints."""
    if sio is None:
        return

    async def _send() -> None:
        if receipt.get("message_ids"):
            await sio.emit(
                "messages_read",
                {
                    "conversation_id": receipt["conversation_id"],
                    "reader_user_id": receipt["reader_user_id"],
                    "message_ids": receipt["message_ids"],
                    "read_at": receipt["read_at"],
                },
                room=user_room(receipt["other_user_id"]),
            )
        await sio.emit(
            "unread_count_updated",
            {"user_id": receipt["reader_user_id"], "unread_count": reader_unread_count},
            room=user_room(receipt["reader_user_id"]),
        )

    try:
        anyio.from_thread.run(_send)
    except Exception:
        pass
