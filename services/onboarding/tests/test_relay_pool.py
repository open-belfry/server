"""RelayPublisher connection pooling, stale-socket retry, and internal direct routing."""

from __future__ import annotations

import json
from typing import Any

import pytest

from belfry_onboarding import relay


class FakeWS:
    def __init__(self, *, require_auth: bool = True, fail_on_send_call: int | None = None):
        self.require_auth = require_auth
        self.fail_on_send_call = fail_on_send_call
        self.authed = False
        self.sent: list[list[Any]] = []
        self.inbox: list[str] = []
        self.closed = False
        self.send_count = 0

    def send(self, raw: str) -> None:
        self.send_count += 1
        if self.fail_on_send_call is not None and self.send_count == self.fail_on_send_call:
            raise ConnectionResetError("peer closed idle socket")
        msg = json.loads(raw)
        self.sent.append(msg)
        kind = msg[0]
        if kind == "REQ":
            sub_id = msg[1]
            if self.require_auth and not self.authed:
                self.inbox.append(json.dumps(["AUTH", "chal-1"]))
                self.inbox.append(json.dumps(["CLOSED", sub_id, "auth-required: auth"]))
            else:
                self.inbox.append(
                    json.dumps(
                        [
                            "EVENT",
                            sub_id,
                            {"id": f"ev-{sub_id}", "kind": 0, "created_at": 1, "tags": []},
                        ]
                    )
                )
                self.inbox.append(json.dumps(["EOSE", sub_id]))
        elif kind == "AUTH":
            self.authed = True
            self.inbox.append(json.dumps(["OK", msg[1]["id"], True, ""]))
        elif kind == "EVENT":
            ev = msg[1]
            if self.require_auth and not self.authed:
                self.inbox.append(json.dumps(["AUTH", "chal-1"]))
                self.inbox.append(json.dumps(["OK", ev["id"], False, "auth-required: auth"]))
            else:
                self.inbox.append(json.dumps(["OK", ev["id"], True, ""]))

    def recv(self, timeout: float | None = None) -> str:
        if not self.inbox:
            raise TimeoutError("empty inbox")
        return self.inbox.pop(0)

    def close(self) -> None:
        self.closed = True


def _make_signer(pool_key: str | None = None):
    def _sign(tpl: dict[str, Any]) -> dict[str, Any]:
        return {**tpl, "id": "auth-ev-1", "pubkey": pool_key or "ephemeral", "sig": "0" * 128}

    if pool_key is not None:
        _sign._pool_key = pool_key  # type: ignore[attr-defined]
    return _sign


@pytest.fixture(autouse=True)
def _clean_pools():
    relay.close_pools()
    yield
    relay.close_pools()


def test_pooled_queries_reuse_authenticated_socket_and_close_subscriptions(monkeypatch):
    opened: list[FakeWS] = []

    def fake_connect(uri: str, **kwargs: Any) -> FakeWS:
        ws = FakeWS(require_auth=True)
        opened.append(ws)
        return ws

    monkeypatch.setattr(relay, "connect", fake_connect)
    pub = relay.RelayPublisher("ws://relay:8080")
    sign = _make_signer("belfry:pk1")

    r1 = pub.query([{"kinds": [0]}], sign)
    r2 = pub.query([{"kinds": [0]}], sign)
    r3 = pub.query([{"kinds": [0]}], sign)

    assert len(opened) == 1
    assert len(r1) == 1 and len(r2) == 1 and len(r3) == 1
    # AUTH happened only once across 3 queries, and each query sent CLOSE for its sub_id
    auths = [m for m in opened[0].sent if m[0] == "AUTH"]
    closes = [m for m in opened[0].sent if m[0] == "CLOSE"]
    assert len(auths) == 1
    assert len(closes) == 3
    assert not opened[0].closed


def test_stale_pooled_socket_retries_once_on_fresh_connection(monkeypatch):
    opened: list[FakeWS] = []

    def fake_connect(uri: str, **kwargs: Any) -> FakeWS:
        # First socket works for query 1 (REQ + AUTH + REQ + CLOSE = 4 sends), fails on 5th send
        ws = FakeWS(require_auth=True, fail_on_send_call=5 if len(opened) == 0 else None)
        opened.append(ws)
        return ws

    monkeypatch.setattr(relay, "connect", fake_connect)
    pub = relay.RelayPublisher("ws://relay:8080")
    sign = _make_signer("belfry:pk1")

    assert len(pub.query([{"kinds": [0]}], sign)) == 1
    assert len(pub.query([{"kinds": [0]}], sign)) == 1
    assert len(opened) == 2
    assert opened[0].closed
    assert not opened[1].closed


def test_unpooled_and_distinct_pool_keys_never_share_sockets(monkeypatch):
    opened: list[FakeWS] = []

    def fake_connect(uri: str, **kwargs: Any) -> FakeWS:
        ws = FakeWS(require_auth=True)
        opened.append(ws)
        return ws

    monkeypatch.setattr(relay, "connect", fake_connect)
    pub = relay.RelayPublisher("ws://relay:8080")

    # Unpooled signers always open and close their own socket
    pub.query([{"kinds": [0]}], _make_signer(None))
    pub.query([{"kinds": [0]}], _make_signer(None))
    assert len(opened) == 2
    assert opened[0].closed and opened[1].closed

    # Distinct pool keys use separate sockets
    pub.query([{"kinds": [0]}], _make_signer("key-a"))
    pub.query([{"kinds": [0]}], _make_signer("key-b"))
    assert len(opened) == 4


def test_internal_addr_uses_direct_tcp_and_preserves_public_auth_url(monkeypatch):
    connect_calls: list[tuple[str, Any]] = []
    tcp_calls: list[tuple[str, int]] = []
    opened: list[FakeWS] = []

    class DummySock:
        def close(self) -> None:
            pass

    def fake_create_conn(addr: tuple[str, int], timeout: float | None = None):
        tcp_calls.append(addr)
        return DummySock()

    def fake_connect(uri: str, **kwargs: Any) -> FakeWS:
        connect_calls.append((uri, kwargs.get("sock")))
        ws = FakeWS(require_auth=True)
        opened.append(ws)
        return ws

    monkeypatch.setattr(relay.socket, "create_connection", fake_create_conn)
    monkeypatch.setattr(relay, "connect", fake_connect)

    pub = relay.RelayPublisher(
        "wss://groups-relay.opensourcevillage.org",
        internal_addr=relay.internal_addr_of("http://groups-relay:3334"),
    )
    pub.query([{"kinds": [39000]}], _make_signer("groups:pk1"))

    assert tcp_calls == [("groups-relay", 3334)]
    assert connect_calls[0][0] == "ws://groups-relay.opensourcevillage.org"
    assert connect_calls[0][1] is not None
    auth_ev = [m[1] for m in opened[0].sent if m[0] == "AUTH"][0]
    assert ["relay", "wss://groups-relay.opensourcevillage.org"] in auth_ev["tags"]


def test_belfry_and_groups_signers_set_pool_key_with_real_private_key():
    from types import SimpleNamespace

    from coincurve import PrivateKey

    from belfry_onboarding import community, followers

    k = PrivateKey()
    pk = k.public_key_xonly.format().hex()
    svc = SimpleNamespace(
        settings=SimpleNamespace(
            groups_relay_public_url="wss://groups-relay.example",
            groups_api_url="http://groups-relay:3334",
        ),
        groups=SimpleNamespace(key=k),
    )
    rel, gsign = followers._relay(svc)  # type: ignore[arg-type,misc]
    assert rel.internal_addr == ("groups-relay", 3334)
    assert getattr(gsign, "_pool_key") == f"groups:{pk}"

    monkey_orig = community.belfry_key
    try:
        community.belfry_key = lambda _s: k  # type: ignore[assignment]
        bsign = community.belfry_signer(svc)  # type: ignore[arg-type]
        assert getattr(bsign, "_pool_key") == f"belfry:{pk}"
    finally:
        community.belfry_key = monkey_orig
