import asyncio
import socket
import threading
import time
from contextlib import contextmanager

import pytest
import uvicorn

from neko_visit.client import VisitConnection
from neko_visit.crypto import Invitation
from neko_visit.service import create_app


@contextmanager
def running_service(stun_url=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(stun_url=stun_url), host="127.0.0.1", port=port, log_level="error", lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.01)
    if not server.started:
        raise RuntimeError("拜訪服務沒有啟動")
    try:
        yield f"ws://127.0.0.1:{port}/visit"
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_clients_exchange_encrypted_message_and_end_once():
    async def scenario(url):
        invitation = Invitation.create()
        owner = await VisitConnection.open(url, invitation, "owner", direct=False)
        try:
            assert (await owner.next_event())["type"] == "created"
            assert owner.stun_url == "stun:visit.example.org:3478"
            host = await VisitConnection.open(url, Invitation.from_code(invitation.code()), "host", direct=False)
            try:
                assert (await owner.next_event())["type"] == "join_request"
                assert (await host.next_event())["type"] == "pending"
                assert host.stun_url == "stun:visit.example.org:3478"
                await owner.confirm()
                assert (await owner.next_event())["type"] == "waiting"
                await host.confirm()
                assert (await owner.next_event())["type"] == "active"
                assert (await host.next_event())["type"] == "active"
                assert (await owner.next_event())["type"] == "ready"
                assert (await host.next_event())["type"] == "ready"
                await owner.send({"type": "cat", "name": "小黑"})
                assert (await host.next_event())["data"] == {"type": "cat", "name": "小黑"}
            finally:
                await host.close()
            assert (await owner.next_event())["type"] == "ended"
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(owner.next_event(), 0.1)
        finally:
            await owner.close()

    with running_service(stun_url="stun:visit.example.org:3478") as url:
        asyncio.run(scenario(url))


def test_clients_use_direct_channel_on_local_network():
    async def await_type(connection, wanted):
        while True:
            event = await asyncio.wait_for(connection.next_event(), 8)
            if event.get("type") == wanted:
                return event

    async def await_ready_and_direct(connection):
        seen_ready = seen_direct = False
        seen_events = []
        while not (seen_ready and seen_direct):
            try:
                event = await asyncio.wait_for(connection.next_event(), 8)
            except asyncio.TimeoutError as exc:
                raise AssertionError(f"連線未升級，事件：{seen_events}") from exc
            seen_events.append(event)
            seen_ready |= event["type"] == "ready"
            seen_direct |= event["type"] == "transport" and event.get("mode") == "direct"

    async def scenario(url):
        invitation = Invitation.create()
        owner = await VisitConnection.open(url, invitation, "owner")
        host = None
        try:
            await await_type(owner, "created")
            host = await VisitConnection.open(url, Invitation.from_code(invitation.code()), "host")
            await await_type(owner, "join_request")
            await await_type(host, "pending")
            await owner.confirm()
            await host.confirm()
            await await_ready_and_direct(owner)
            await await_ready_and_direct(host)
            await owner.send({"type": "cat", "name": "小黑"})
            assert (await await_type(host, "message"))["data"]["name"] == "小黑"
        finally:
            if host is not None:
                await host.close()
            await owner.close()

    with running_service() as url:
        asyncio.run(scenario(url))


def test_late_relay_frame_after_direct_frame_does_not_report_decryption_failure():
    async def scenario():
        invitation = Invitation.create()
        owner = VisitConnection(None, invitation, "owner", None, True)
        host = VisitConnection(None, invitation, "host", None, True)
        owner.secure.accept_hello(host.secure.hello())
        host.secure.accept_hello(owner.secure.hello())
        delayed = owner.secure.seal({"type": "cat", "x": 1})
        current = owner.secure.seal({"type": "cat", "x": 2})
        await host._receive_packet(current)
        await host._receive_packet(delayed)
        assert (await host.next_event())["data"]["x"] == 2
        assert host.events.empty()
        # A damaged packet with the same old sequence must still surface an error.
        replacement = "A" if delayed[20] != "A" else "B"
        await host._receive_packet(delayed[:20] + replacement + delayed[21:])
        assert (await host.next_event()) == {"type": "error", "message": "無法解讀加密訊息"}

    asyncio.run(scenario())
