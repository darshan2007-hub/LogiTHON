"""Unified stakeholder-to-stakeholder direct messaging service backed by PostgreSQL / SQLite / JSON."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select

from app.data_loader import DirectConversationORM, DirectMessageORM, LogisticsDataLoader
from app.ecosystem.ecosystem_service import (
    EcosystemAccessError,
    EcosystemNotFoundError,
    EcosystemService,
    EcosystemValidationError,
    _canonical_role,
)

# Role-based messaging matrix: every stakeholder shares one messaging system
_ALLOWED_DIRECT_PARTNERS: Dict[str, Set[str]] = {
    "exporter": {
        "freight_forwarder",
        "customs_broker",
        "transporter",
        "shipping_line",
        "warehouse",
        "airline",
        "ground_handler",
        "destination_agent",
        "admin",
    },
    "freight_forwarder": {
        "exporter",
        "customs_broker",
        "transporter",
        "shipping_line",
        "warehouse",
        "airline",
        "ground_handler",
        "destination_agent",
        "admin",
    },
    "customs_broker": {"freight_forwarder", "exporter", "admin"},
    "transporter": {"freight_forwarder", "exporter", "warehouse", "admin"},
    "shipping_line": {"freight_forwarder", "exporter", "customs_broker", "admin"},
    "warehouse": {"freight_forwarder", "exporter", "transporter", "admin"},
    "airline": {"freight_forwarder", "exporter", "ground_handler", "admin"},
    "ground_handler": {"freight_forwarder", "airline", "exporter", "admin"},
    "destination_agent": {"freight_forwarder", "exporter", "customs_broker", "admin"},
    "importer": {"freight_forwarder", "exporter", "destination_agent", "admin"},
}


class DirectMessageSendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient_user_id: str = Field(..., min_length=2, max_length=64)
    body: str = Field(..., min_length=1, max_length=4000)
    shipment_id: Optional[str] = Field(default=None, max_length=64)


class DirectMessageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str
    conversation_id: str
    sender_user_id: str
    sender_name: str
    sender_role: str
    recipient_user_id: str
    recipient_name: str
    recipient_role: str
    shipment_id: Optional[str] = None
    body: str
    is_read: bool = False
    read_at: Optional[datetime] = None
    created_at: datetime


class DirectMessageContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    name: str
    company: str
    role: str
    location: str = ""
    conversation_id: Optional[str] = None
    unread_count: int = 0
    last_message_preview: str = ""
    last_message_at: Optional[datetime] = None


class DirectConversationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    peer_user_id: str
    peer_name: str
    peer_company: str
    peer_role: str
    shipment_id: Optional[str] = None
    unread_count: int = 0
    last_message_preview: str = ""
    last_message_at: Optional[datetime] = None
    updated_at: datetime


class DirectConversationDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    peer: DirectMessageContact
    messages: List[DirectMessageRecord] = Field(default_factory=list)


class DirectMessagingService:
    """Thread-safe direct messaging backed by SQLAlchemy (PostgreSQL/SQLite) or JSON."""

    def __init__(
        self,
        *,
        data_loader: Optional[LogisticsDataLoader] = None,
        ecosystem_service: Optional[EcosystemService] = None,
    ) -> None:
        self.data_loader = data_loader or LogisticsDataLoader()
        self.ecosystem_service = ecosystem_service or EcosystemService(data_loader=self.data_loader)
        self._lock = threading.RLock()
        self._json_path: Path = self.data_loader.state_dir / "direct_messaging.json"

    def _is_sql(self) -> bool:
        return getattr(self.data_loader, "backend", "json") in {"sqlite", "postgresql"}

    def _load_json_store(self) -> Dict[str, Any]:
        if not self._json_path.exists():
            return {"conversations": [], "messages": []}
        return json.loads(self._json_path.read_text(encoding="utf-8"))

    def _save_json_store(self, data: Dict[str, Any]) -> None:
        self._json_path.parent.mkdir(parents=True, exist_ok=True)
        self._json_path.write_text(json.dumps(data, default=str, indent=2), encoding="utf-8")

    @staticmethod
    def _pair_key(user_a: str, user_b: str) -> str:
        a, b = sorted([user_a.strip(), user_b.strip()])
        return f"{a}::{b}"

    @staticmethod
    def _can_message(sender_role: str, target_role: str) -> bool:
        s = _canonical_role(sender_role)
        t = _canonical_role(target_role)
        if s == "admin" or t == "admin":
            return True
        return t in _ALLOWED_DIRECT_PARTNERS.get(s, set())

    def _users_by_id(self) -> Dict[str, Any]:
        state = self.ecosystem_service._load_state()
        return {u.user_id: u for u in state.users}

    def list_authorized_contacts(
        self,
        *,
        actor_user_id: str,
        actor_role: Optional[str],
        search: str = "",
    ) -> List[DirectMessageContact]:
        """Return actual registered users authorized for direct messaging with the actor."""
        users = self._users_by_id()
        actor = users.get(actor_user_id)
        effective_role = _canonical_role(actor.role if actor else actor_role)
        q = search.strip().lower()

        conv_map: Dict[str, Tuple[str, int, str, Optional[datetime]]] = {}
        for conv in self.list_conversations(actor_user_id=actor_user_id):
            conv_map[conv.peer_user_id] = (
                conv.conversation_id,
                conv.unread_count,
                conv.last_message_preview,
                conv.last_message_at,
            )

        contacts: List[DirectMessageContact] = []
        for u in users.values():
            if u.user_id == actor_user_id:
                continue
            if not self._can_message(effective_role, u.role):
                continue
            if q:
                haystack = f"{u.name} {u.company} {u.role} {u.location}".lower()
                if q not in haystack:
                    continue
            meta = conv_map.get(u.user_id)
            contacts.append(
                DirectMessageContact(
                    user_id=u.user_id,
                    name=u.name,
                    company=u.company,
                    role=_canonical_role(u.role),
                    location=u.location,
                    conversation_id=meta[0] if meta else None,
                    unread_count=meta[1] if meta else 0,
                    last_message_preview=meta[2] if meta else "",
                    last_message_at=meta[3] if meta else None,
                )
            )

        contacts.sort(
            key=lambda c: (
                c.unread_count > 0,
                c.last_message_at.timestamp() if c.last_message_at else 0.0,
                c.company.lower(),
            ),
            reverse=True,
        )
        return contacts

    def list_conversations(self, *, actor_user_id: str) -> List[DirectConversationSummary]:
        users = self._users_by_id()
        with self._lock:
            if self._is_sql():
                with self.data_loader._session_factory() as session:  # type: ignore[union-attr]
                    convs = session.scalars(
                        select(DirectConversationORM)
                        .where(
                            or_(
                                DirectConversationORM.participant_a_id == actor_user_id,
                                DirectConversationORM.participant_b_id == actor_user_id,
                            )
                        )
                        .order_by(DirectConversationORM.updated_at.desc())
                    ).all()
                    summaries: List[DirectConversationSummary] = []
                    for conv in convs:
                        peer_id = (
                            conv.participant_b_id
                            if conv.participant_a_id == actor_user_id
                            else conv.participant_a_id
                        )
                        peer = users.get(peer_id)
                        unread = session.scalar(
                            select(func.count(DirectMessageORM.message_id)).where(
                                and_(
                                    DirectMessageORM.conversation_id == conv.conversation_id,
                                    DirectMessageORM.recipient_user_id == actor_user_id,
                                    DirectMessageORM.is_read.is_(False),
                                )
                            )
                        ) or 0
                        last_msg = session.scalars(
                            select(DirectMessageORM)
                            .where(DirectMessageORM.conversation_id == conv.conversation_id)
                            .order_by(DirectMessageORM.created_at.desc())
                            .limit(1)
                        ).first()
                        summaries.append(
                            DirectConversationSummary(
                                conversation_id=conv.conversation_id,
                                peer_user_id=peer_id,
                                peer_name=peer.name if peer else peer_id,
                                peer_company=peer.company if peer else "",
                                peer_role=_canonical_role(peer.role) if peer else "stakeholder",
                                shipment_id=conv.shipment_id,
                                unread_count=int(unread),
                                last_message_preview=last_msg.body[:120] if last_msg else "",
                                last_message_at=last_msg.created_at if last_msg else None,
                                updated_at=conv.updated_at,
                            )
                        )
                    return summaries

            store = self._load_json_store()
            summaries = []
            for conv in store["conversations"]:
                if actor_user_id not in {conv["participant_a_id"], conv["participant_b_id"]}:
                    continue
                peer_id = (
                    conv["participant_b_id"]
                    if conv["participant_a_id"] == actor_user_id
                    else conv["participant_a_id"]
                )
                peer = users.get(peer_id)
                msgs = [m for m in store["messages"] if m["conversation_id"] == conv["conversation_id"]]
                msgs.sort(key=lambda m: m["created_at"])
                unread = sum(
                    1
                    for m in msgs
                    if m["recipient_user_id"] == actor_user_id and not m.get("is_read", False)
                )
                last_msg = msgs[-1] if msgs else None
                summaries.append(
                    DirectConversationSummary(
                        conversation_id=conv["conversation_id"],
                        peer_user_id=peer_id,
                        peer_name=peer.name if peer else peer_id,
                        peer_company=peer.company if peer else "",
                        peer_role=_canonical_role(peer.role) if peer else "stakeholder",
                        shipment_id=conv.get("shipment_id"),
                        unread_count=unread,
                        last_message_preview=last_msg["body"][:120] if last_msg else "",
                        last_message_at=datetime.fromisoformat(last_msg["created_at"]) if last_msg else None,
                        updated_at=datetime.fromisoformat(conv["updated_at"]),
                    )
                )
            summaries.sort(key=lambda s: s.updated_at.timestamp(), reverse=True)
            return summaries

    def get_conversation_messages(
        self,
        conversation_id: str,
        *,
        actor_user_id: str,
    ) -> DirectConversationDetailResponse:
        users = self._users_by_id()
        with self._lock:
            if self._is_sql():
                with self.data_loader._session_factory() as session:  # type: ignore[union-attr]
                    conv = session.get(DirectConversationORM, conversation_id)
                    if conv is None:
                        raise EcosystemNotFoundError(f"Conversation '{conversation_id}' not found.")
                    if actor_user_id not in {conv.participant_a_id, conv.participant_b_id}:
                        raise EcosystemAccessError("You are not a participant in this conversation.")
                    peer_id = (
                        conv.participant_b_id
                        if conv.participant_a_id == actor_user_id
                        else conv.participant_a_id
                    )
                    peer = users.get(peer_id)
                    rows = session.scalars(
                        select(DirectMessageORM)
                        .where(DirectMessageORM.conversation_id == conversation_id)
                        .order_by(DirectMessageORM.created_at.asc())
                    ).all()
                    messages = [
                        self._row_to_message(r, users)
                        for r in rows
                    ]
                    unread = sum(
                        1 for m in messages if m.recipient_user_id == actor_user_id and not m.is_read
                    )
                    return DirectConversationDetailResponse(
                        conversation_id=conversation_id,
                        peer=DirectMessageContact(
                            user_id=peer_id,
                            name=peer.name if peer else peer_id,
                            company=peer.company if peer else "",
                            role=_canonical_role(peer.role) if peer else "stakeholder",
                            location=peer.location if peer else "",
                            conversation_id=conversation_id,
                            unread_count=unread,
                        ),
                        messages=messages,
                    )

            store = self._load_json_store()
            conv = next((c for c in store["conversations"] if c["conversation_id"] == conversation_id), None)
            if conv is None:
                raise EcosystemNotFoundError(f"Conversation '{conversation_id}' not found.")
            if actor_user_id not in {conv["participant_a_id"], conv["participant_b_id"]}:
                raise EcosystemAccessError("You are not a participant in this conversation.")
            peer_id = (
                conv["participant_b_id"]
                if conv["participant_a_id"] == actor_user_id
                else conv["participant_a_id"]
            )
            peer = users.get(peer_id)
            msgs = [
                self._dict_to_message(m, users)
                for m in store["messages"]
                if m["conversation_id"] == conversation_id
            ]
            msgs.sort(key=lambda m: m.created_at.timestamp())
            unread = sum(1 for m in msgs if m.recipient_user_id == actor_user_id and not m.is_read)
            return DirectConversationDetailResponse(
                conversation_id=conversation_id,
                peer=DirectMessageContact(
                    user_id=peer_id,
                    name=peer.name if peer else peer_id,
                    company=peer.company if peer else "",
                    role=_canonical_role(peer.role) if peer else "stakeholder",
                    location=peer.location if peer else "",
                    conversation_id=conversation_id,
                    unread_count=unread,
                ),
                messages=msgs,
            )

    def send_message(
        self,
        payload: DirectMessageSendRequest,
        *,
        sender_user_id: str,
        sender_role: Optional[str],
    ) -> DirectMessageRecord:
        body = payload.body.strip()
        if not body:
            raise EcosystemValidationError("Message body cannot be empty.")
        if payload.recipient_user_id == sender_user_id:
            raise EcosystemValidationError("Cannot send a direct message to yourself.")

        users = self._users_by_id()
        sender = users.get(sender_user_id)
        recipient = users.get(payload.recipient_user_id)
        if sender is None:
            raise EcosystemNotFoundError(f"Sender user '{sender_user_id}' not found.")
        if recipient is None:
            raise EcosystemNotFoundError(f"Recipient user '{payload.recipient_user_id}' not found.")

        eff_sender_role = _canonical_role(sender.role or sender_role)
        eff_recipient_role = _canonical_role(recipient.role)
        if not self._can_message(eff_sender_role, eff_recipient_role):
            raise EcosystemAccessError(
                f"Role '{eff_sender_role}' is not authorized to message '{eff_recipient_role}'."
            )

        now = datetime.now(timezone.utc)
        pair_key = self._pair_key(sender_user_id, payload.recipient_user_id)
        part_a, part_b = sorted([sender_user_id, payload.recipient_user_id])
        msg_id = f"DMSG-{uuid.uuid4().hex[:12].upper()}"

        with self._lock:
            if self._is_sql():
                with self.data_loader._session_factory() as session:  # type: ignore[union-attr]
                    conv = session.scalar(
                        select(DirectConversationORM).where(DirectConversationORM.pair_key == pair_key)
                    )
                    if conv is None:
                        conv = DirectConversationORM(
                            conversation_id=f"CONV-{uuid.uuid4().hex[:10].upper()}",
                            pair_key=pair_key,
                            participant_a_id=part_a,
                            participant_b_id=part_b,
                            shipment_id=payload.shipment_id,
                            created_at=now,
                            updated_at=now,
                        )
                        session.add(conv)
                        session.flush()
                    else:
                        conv.updated_at = now
                        if payload.shipment_id:
                            conv.shipment_id = payload.shipment_id

                    row = DirectMessageORM(
                        message_id=msg_id,
                        conversation_id=conv.conversation_id,
                        sender_user_id=sender_user_id,
                        recipient_user_id=payload.recipient_user_id,
                        shipment_id=payload.shipment_id,
                        body=body,
                        is_read=False,
                        read_at=None,
                        created_at=now,
                    )
                    session.add(row)
                    session.commit()
                    session.refresh(row)
                    return self._row_to_message(row, users)

            store = self._load_json_store()
            conv = next((c for c in store["conversations"] if c["pair_key"] == pair_key), None)
            if conv is None:
                conv = {
                    "conversation_id": f"CONV-{uuid.uuid4().hex[:10].upper()}",
                    "pair_key": pair_key,
                    "participant_a_id": part_a,
                    "participant_b_id": part_b,
                    "shipment_id": payload.shipment_id,
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                }
                store["conversations"].append(conv)
            else:
                conv["updated_at"] = now.isoformat()
                if payload.shipment_id:
                    conv["shipment_id"] = payload.shipment_id

            msg_dict = {
                "message_id": msg_id,
                "conversation_id": conv["conversation_id"],
                "sender_user_id": sender_user_id,
                "recipient_user_id": payload.recipient_user_id,
                "shipment_id": payload.shipment_id,
                "body": body,
                "is_read": False,
                "read_at": None,
                "created_at": now.isoformat(),
            }
            store["messages"].append(msg_dict)
            self._save_json_store(store)
            return self._dict_to_message(msg_dict, users)

    def mark_conversation_read(
        self,
        conversation_id: str,
        *,
        actor_user_id: str,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._lock:
            if self._is_sql():
                with self.data_loader._session_factory() as session:  # type: ignore[union-attr]
                    conv = session.get(DirectConversationORM, conversation_id)
                    if conv is None:
                        raise EcosystemNotFoundError(f"Conversation '{conversation_id}' not found.")
                    if actor_user_id not in {conv.participant_a_id, conv.participant_b_id}:
                        raise EcosystemAccessError("You are not a participant in this conversation.")
                    unread_rows = session.scalars(
                        select(DirectMessageORM).where(
                            and_(
                                DirectMessageORM.conversation_id == conversation_id,
                                DirectMessageORM.recipient_user_id == actor_user_id,
                                DirectMessageORM.is_read.is_(False),
                            )
                        )
                    ).all()
                    updated_ids = [r.message_id for r in unread_rows]
                    for r in unread_rows:
                        r.is_read = True
                        r.read_at = now
                    session.commit()
                    other_user_id = (
                        conv.participant_b_id
                        if conv.participant_a_id == actor_user_id
                        else conv.participant_a_id
                    )
                    return {
                        "conversation_id": conversation_id,
                        "reader_user_id": actor_user_id,
                        "other_user_id": other_user_id,
                        "message_ids": updated_ids,
                        "read_at": now.isoformat(),
                    }

            store = self._load_json_store()
            conv = next((c for c in store["conversations"] if c["conversation_id"] == conversation_id), None)
            if conv is None:
                raise EcosystemNotFoundError(f"Conversation '{conversation_id}' not found.")
            if actor_user_id not in {conv["participant_a_id"], conv["participant_b_id"]}:
                raise EcosystemAccessError("You are not a participant in this conversation.")
            updated_ids: List[str] = []
            for m in store["messages"]:
                if (
                    m["conversation_id"] == conversation_id
                    and m["recipient_user_id"] == actor_user_id
                    and not m.get("is_read", False)
                ):
                    m["is_read"] = True
                    m["read_at"] = now.isoformat()
                    updated_ids.append(m["message_id"])
            if updated_ids:
                self._save_json_store(store)
            other_user_id = (
                conv["participant_b_id"]
                if conv["participant_a_id"] == actor_user_id
                else conv["participant_a_id"]
            )
            return {
                "conversation_id": conversation_id,
                "reader_user_id": actor_user_id,
                "other_user_id": other_user_id,
                "message_ids": updated_ids,
                "read_at": now.isoformat(),
            }

    def get_unread_count(self, *, actor_user_id: str) -> int:
        with self._lock:
            if self._is_sql():
                with self.data_loader._session_factory() as session:  # type: ignore[union-attr]
                    count = session.scalar(
                        select(func.count(DirectMessageORM.message_id)).where(
                            and_(
                                DirectMessageORM.recipient_user_id == actor_user_id,
                                DirectMessageORM.is_read.is_(False),
                            )
                        )
                    )
                    return int(count or 0)

            store = self._load_json_store()
            return sum(
                1
                for m in store["messages"]
                if m["recipient_user_id"] == actor_user_id and not m.get("is_read", False)
            )

    @staticmethod
    def _row_to_message(row: DirectMessageORM, users: Dict[str, Any]) -> DirectMessageRecord:
        sender = users.get(row.sender_user_id)
        recipient = users.get(row.recipient_user_id)
        return DirectMessageRecord(
            message_id=row.message_id,
            conversation_id=row.conversation_id,
            sender_user_id=row.sender_user_id,
            sender_name=sender.name if sender else row.sender_user_id,
            sender_role=_canonical_role(sender.role) if sender else "stakeholder",
            recipient_user_id=row.recipient_user_id,
            recipient_name=recipient.name if recipient else row.recipient_user_id,
            recipient_role=_canonical_role(recipient.role) if recipient else "stakeholder",
            shipment_id=row.shipment_id,
            body=row.body,
            is_read=bool(row.is_read),
            read_at=row.read_at,
            created_at=row.created_at,
        )

    @staticmethod
    def _dict_to_message(m: Dict[str, Any], users: Dict[str, Any]) -> DirectMessageRecord:
        sender = users.get(m["sender_user_id"])
        recipient = users.get(m["recipient_user_id"])
        return DirectMessageRecord(
            message_id=m["message_id"],
            conversation_id=m["conversation_id"],
            sender_user_id=m["sender_user_id"],
            sender_name=sender.name if sender else m["sender_user_id"],
            sender_role=_canonical_role(sender.role) if sender else "stakeholder",
            recipient_user_id=m["recipient_user_id"],
            recipient_name=recipient.name if recipient else m["recipient_user_id"],
            recipient_role=_canonical_role(recipient.role) if recipient else "stakeholder",
            shipment_id=m.get("shipment_id"),
            body=m["body"],
            is_read=bool(m.get("is_read", False)),
            read_at=datetime.fromisoformat(m["read_at"]) if m.get("read_at") else None,
            created_at=datetime.fromisoformat(m["created_at"]),
        )
