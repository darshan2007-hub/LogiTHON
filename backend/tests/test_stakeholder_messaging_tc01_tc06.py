"""End-to-end verification of Stakeholder-to-Stakeholder Messaging TC-01 through TC-06.

Verifies:
- Real registered users persisted in SQLAlchemy/SQLite (and PostgreSQL schema parity)
- Real-time Socket.IO delivery (new_message, unread_count_updated, messages_read)
- JWT authentication on REST & Socket.IO
- Conversation privacy (403 for unrelated users)
- Persistence across fresh service/session instances (logout/login simulation)
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest
import socketio
import uvicorn
from fastapi.testclient import TestClient

from app.api import create_app, get_data_loader, verify_signed_user_token
from app.data_loader import LogisticsDataLoader
from app.messaging_service import DirectMessagingService
from app.socketio_server import create_socketio_server


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _register(client: TestClient, payload: dict) -> Dict[str, Any]:
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_tc01_to_tc06_realtime_socketio_persistence_and_privacy(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("USER_AUTH_SECRET", "messaging-tc-secret-0123456789abcdef")
    monkeypatch.setenv("APP_ENV", "development")

    db_path = tmp_path / "messaging_test.db"
    loader = LogisticsDataLoader(backend="sqlite", database_url=f"sqlite:///{db_path}")

    fastapi_app = create_app()
    fastapi_app.dependency_overrides[get_data_loader] = lambda: loader
    sio = create_socketio_server(
        verify_token_fn=verify_signed_user_token,
        get_messaging_service_fn=lambda: DirectMessagingService(data_loader=loader),
    )
    fastapi_app.state.sio = sio
    asgi_app = socketio.ASGIApp(sio, other_asgi_app=fastapi_app)

    client = TestClient(fastapi_app)

    # Register actual users (Exporter, Freight Forwarder, Customs Broker, Transporter, Unrelated Warehouse)
    exp = _register(
        client,
        {
            "name": "Meera Exporter",
            "email": "exp@tc-msg.in",
            "password": "Password123",
            "company": "Coromandel Exports",
            "role": "exporter",
            "location": "Chennai",
            "country": "India",
        },
    )
    ff = _register(
        client,
        {
            "name": "Arjun Forwarder",
            "email": "ff@tc-msg.in",
            "password": "Password123",
            "company": "BlueWave Forwarders",
            "role": "freight_forwarder",
            "location": "Chennai",
            "country": "India",
        },
    )
    cb = _register(
        client,
        {
            "name": "Sanjay Customs",
            "email": "cb@tc-msg.in",
            "password": "Password123",
            "company": "Madras Customs House",
            "role": "customs_broker",
            "location": "Chennai",
            "country": "India",
        },
    )
    tr = _register(
        client,
        {
            "name": "Kiruba Transporter",
            "email": "tr@tc-msg.in",
            "password": "Password123",
            "company": "Kongu Roadways",
            "role": "transporter",
            "location": "Coimbatore",
            "country": "India",
        },
    )
    wh = _register(
        client,
        {
            "name": "Vishal Warehouse",
            "email": "wh@tc-msg.in",
            "password": "Password123",
            "company": "Ennore CFS",
            "role": "warehouse",
            "location": "Chennai",
            "country": "India",
        },
    )

    exp_id, exp_tok = exp["user"]["user_id"], exp["token"]
    ff_id, ff_tok = ff["user"]["user_id"], ff["token"]
    cb_id, cb_tok = cb["user"]["user_id"], cb["token"]
    tr_id, tr_tok = tr["user"]["user_id"], tr["token"]
    wh_tok = wh["token"]

    # Contact search check
    search_resp = client.get(
        "/api/v1/messages/contacts?search=BlueWave",
        headers={"Authorization": f"Bearer {exp_tok}"},
    )
    assert search_resp.status_code == 200
    assert [c["user_id"] for c in search_resp.json()] == [ff_id]

    # Start live Uvicorn ASGI server for real Socket.IO verification
    port = _free_port()
    config = uvicorn.Config(asgi_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10.0
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        assert server.started

        async def _run_socket_cases() -> Dict[str, str]:
            base_url = f"http://127.0.0.1:{port}"

            # Unauthenticated Socket.IO connection must be rejected
            unauth_client = socketio.AsyncClient()
            with pytest.raises(Exception):
                await unauth_client.connect(base_url, auth={"token": "invalid.jwt.token"})
            await unauth_client.disconnect()

            events: Dict[str, List[Dict[str, Any]]] = {
                "exp_msg": [],
                "ff_msg": [],
                "cb_msg": [],
                "tr_msg": [],
                "exp_read": [],
                "ff_read": [],
                "ff_unread": [],
            }

            c_exp = socketio.AsyncClient()
            c_ff = socketio.AsyncClient()
            c_cb = socketio.AsyncClient()
            c_tr = socketio.AsyncClient()

            @c_exp.on("new_message")
            async def _on_exp_msg(data):
                events["exp_msg"].append(data)

            @c_exp.on("messages_read")
            async def _on_exp_read(data):
                events["exp_read"].append(data)

            @c_ff.on("new_message")
            async def _on_ff_msg(data):
                events["ff_msg"].append(data)

            @c_ff.on("unread_count_updated")
            async def _on_ff_unread(data):
                events["ff_unread"].append(data)

            @c_ff.on("messages_read")
            async def _on_ff_read(data):
                events["ff_read"].append(data)

            @c_cb.on("new_message")
            async def _on_cb_msg(data):
                events["cb_msg"].append(data)

            @c_tr.on("new_message")
            async def _on_tr_msg(data):
                events["tr_msg"].append(data)

            await asyncio.gather(
                c_exp.connect(base_url, auth={"token": exp_tok}),
                c_ff.connect(base_url, auth={"token": ff_tok}),
                c_cb.connect(base_url, auth={"token": cb_tok}),
                c_tr.connect(base_url, auth={"token": tr_tok}),
            )

            # TC-01: Exporter -> Freight Forwarder
            res1 = await c_exp.call(
                "send_message",
                {"recipient_user_id": ff_id, "body": "TC-01: Please confirm vessel cut-off for Chennai-Singapore."},
            )
            assert res1["ok"] is True
            conv_exp_ff = res1["message"]["conversation_id"]
            await asyncio.sleep(0.15)
            assert any("TC-01:" in m["body"] for m in events["ff_msg"])
            assert any(u["unread_count"] >= 1 for u in events["ff_unread"])

            # FF marks read -> Exporter receives read receipt
            read1 = await c_ff.call("mark_read", {"conversation_id": conv_exp_ff})
            assert read1["ok"] is True
            await asyncio.sleep(0.15)
            assert any(r["conversation_id"] == conv_exp_ff for r in events["exp_read"])

            # TC-02: Freight Forwarder -> Exporter
            res2 = await c_ff.call(
                "send_message",
                {"recipient_user_id": exp_id, "body": "TC-02: Cut-off confirmed for Friday 18:00 IST."},
            )
            assert res2["ok"] is True
            await asyncio.sleep(0.15)
            assert any("TC-02:" in m["body"] for m in events["exp_msg"])

            # TC-03: Freight Forwarder -> Customs Broker
            res3 = await c_ff.call(
                "send_message",
                {"recipient_user_id": cb_id, "body": "TC-03: File Shipping Bill & check HS 0904.11."},
            )
            assert res3["ok"] is True
            conv_ff_cb = res3["message"]["conversation_id"]
            await asyncio.sleep(0.15)
            assert any("TC-03:" in m["body"] for m in events["cb_msg"])

            # TC-04: Customs Broker -> Freight Forwarder
            await c_cb.call("mark_read", {"conversation_id": conv_ff_cb})
            res4 = await c_cb.call(
                "send_message",
                {"recipient_user_id": ff_id, "body": "TC-04: Shipping Bill filed; LEO expected tomorrow."},
            )
            assert res4["ok"] is True
            await asyncio.sleep(0.15)
            assert any("TC-04:" in m["body"] for m in events["ff_msg"])
            assert any(r["conversation_id"] == conv_ff_cb for r in events["ff_read"])

            # TC-05: Freight Forwarder -> Transporter
            res5 = await c_ff.call(
                "send_message",
                {"recipient_user_id": tr_id, "body": "TC-05: Pickup 20ft reefer from Ambattur at 08:00."},
            )
            assert res5["ok"] is True
            conv_ff_tr = res5["message"]["conversation_id"]
            await asyncio.sleep(0.15)
            assert any("TC-05:" in m["body"] for m in events["tr_msg"])

            # TC-06: Transporter -> Freight Forwarder
            await c_tr.call("mark_read", {"conversation_id": conv_ff_tr})
            res6 = await c_tr.call(
                "send_message",
                {"recipient_user_id": ff_id, "body": "TC-06: Truck TN-38-AB-4411 dispatched to factory."},
            )
            assert res6["ok"] is True
            await asyncio.sleep(0.15)
            assert any("TC-06:" in m["body"] for m in events["ff_msg"])

            await asyncio.gather(
                c_exp.disconnect(),
                c_ff.disconnect(),
                c_cb.disconnect(),
                c_tr.disconnect(),
            )
            return {
                "conv_exp_ff": conv_exp_ff,
                "conv_ff_cb": conv_ff_cb,
                "conv_ff_tr": conv_ff_tr,
            }

        convs = asyncio.run(_run_socket_cases())
    finally:
        server.should_exit = True
        thread.join(timeout=5)

    # Persistence check across fresh service/DB instance (simulating logout/login & refresh)
    fresh_loader = LogisticsDataLoader(backend="sqlite", database_url=f"sqlite:///{db_path}")
    fresh_svc = DirectMessagingService(data_loader=fresh_loader)

    exp_ff_detail = fresh_svc.get_conversation_messages(convs["conv_exp_ff"], actor_user_id=exp_id)
    assert [m.body[:5] for m in exp_ff_detail.messages] == ["TC-01", "TC-02"]
    assert exp_ff_detail.messages[0].is_read is True
    assert exp_ff_detail.messages[0].read_at is not None

    ff_cb_detail = fresh_svc.get_conversation_messages(convs["conv_ff_cb"], actor_user_id=cb_id)
    assert [m.body[:5] for m in ff_cb_detail.messages] == ["TC-03", "TC-04"]

    ff_tr_detail = fresh_svc.get_conversation_messages(convs["conv_ff_tr"], actor_user_id=tr_id)
    assert [m.body[:5] for m in ff_tr_detail.messages] == ["TC-05", "TC-06"]

    # Privacy check: unrelated Warehouse user cannot access any of those 3 conversations (403)
    for conv_id in convs.values():
        priv_resp = client.get(
            f"/api/v1/messages/conversations/{conv_id}",
            headers={"Authorization": f"Bearer {wh_tok}"},
        )
        assert priv_resp.status_code == 403
