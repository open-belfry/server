"""Publish and query events on a Nostr relay, answering NIP-42 AUTH via a signer callback.

The community relay requires AUTH for both reading and writing, so the publisher signs the
kind-22242 challenge event with the caller's signer callback.

Connection pooling: callers with a stable identity (such as the belfry's own key or the groups
key) attach ``_pool_key`` to their signer callback. Connections authenticated under a pool key
are reused across queries/publishes (sending ``["CLOSE", sub_id]`` after each EOSE), avoiding
per-query TCP/TLS/AUTH handshakes and ``rnostr``'s ~1 s WebSocket close-frame delay. Callers
without ``_pool_key`` (e.g. per-member signers) always use a fresh, unpooled connection so
authenticated identities are never shared.

A pooled connection that sat idle longer than ``IDLE_TTL`` is never used again. Closing one
waits for the relay's close frame (about a second with rnostr, ``close_timeout`` at most), so
it is never done on the thread that serves a request: stale connections are handed to one
closer thread, and one reaper thread takes idle ones out of the pool every ``REAP_EVERY``
seconds, so they do not linger with their reader and keepalive threads. Both are daemon threads
started with the first pooled connection. Every close is the connection's own ``close()``
(wsync's: shutdown before close); no socket is dropped unclosed.
"""

from __future__ import annotations

import json
import logging
import queue
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from websockets.exceptions import WebSocketException

from .wsync import connect

log = logging.getLogger(__name__)

# Signs an unsigned event (without ``pubkey``/``id``/``sig``) and returns the signed event.
Signer = Callable[[dict[str, Any]], dict[str, Any]]

AUTH_KIND = 22242

# Called on every publish through a Relay (events.py's shared reads register here).
PUBLISHED: list[Any] = []

# Per-(url, internal_addr, pool_key) pool of idle authenticated connections.
MAX_POOL_PER_KEY = 8
IDLE_TTL = 45.0
REAP_EVERY = 5.0  # how often idle connections older than IDLE_TTL are taken out and closed


class RelayError(RuntimeError):
    pass


def _told() -> None:
    for told in PUBLISHED:
        told()


@dataclass
class _PooledConn:
    ws: Any
    last_used: float = 0.0
    seq: int = 0


_pool_lock = threading.Lock()
_pools: dict[tuple[str, tuple[str, int] | None, str], list[_PooledConn]] = {}


# Connections to close, closed one after another by the closer thread (never by a request).
_closing: queue.Queue[Any] = queue.Queue()
_workers_lock = threading.Lock()
_workers_started = False


def close_pools() -> None:
    """Close and drop all pooled relay connections (tests / shutdown)."""
    with _pool_lock:
        conns = [c for bucket in _pools.values() for c in bucket]
        _pools.clear()
    for c in conns:
        _safe_close(c.ws)


def _close_later(ws: Any) -> None:
    """Hand WS to the closer thread: the caller does not wait for the relay's close frame."""
    _start_workers()
    _closing.put(ws)


def _closer() -> None:
    while True:
        ws = _closing.get()
        try:
            _safe_close(ws)
        finally:
            _closing.task_done()


def reap(now: float | None = None) -> int:
    """Take every pooled connection idle for longer than ``IDLE_TTL`` out of the pool and hand
    it to the closer; how many. The reaper thread calls this every ``REAP_EVERY`` seconds."""
    now = time.monotonic() if now is None else now
    stale: list[_PooledConn] = []
    with _pool_lock:
        for key in list(_pools):
            bucket = _pools[key]
            keep = [c for c in bucket if now - c.last_used <= IDLE_TTL]
            stale += [c for c in bucket if now - c.last_used > IDLE_TTL]
            if keep:
                bucket[:] = keep
            else:
                del _pools[key]
    for c in stale:
        _close_later(c.ws)
    return len(stale)


def _reaper() -> None:
    while True:
        time.sleep(REAP_EVERY)
        try:
            reap()
        except Exception:  # noqa: BLE001 — the reaper never dies
            log.exception("relay: reaping idle connections failed")


def _start_workers() -> None:
    """The closer and the reaper: two daemon threads for the whole process, started once."""
    global _workers_started
    if _workers_started:
        return
    with _workers_lock:
        if _workers_started:
            return
        threading.Thread(target=_closer, name="relay-closer", daemon=True).start()
        threading.Thread(target=_reaper, name="relay-reaper", daemon=True).start()
        _workers_started = True


def closing_done(timeout: float = 5.0) -> bool:
    """Wait until the closer has closed everything handed to it (tests); False on timeout."""
    deadline = time.monotonic() + timeout
    while _closing.unfinished_tasks:
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)
    return True


def _safe_close(ws: Any) -> None:
    try:
        ws.close()
    except Exception:  # noqa: BLE001
        pass


def internal_addr_of(internal_url: str | None) -> tuple[str, int] | None:
    """Parse an internal service URL like ``http://groups-relay:3334`` into ``(host, port)``."""
    if not internal_url:
        return None
    p = urlparse(internal_url)
    if not p.hostname:
        return None
    port = p.port or (443 if p.scheme in ("https", "wss") else 80)
    return (p.hostname, port)


class RelayPublisher:
    def __init__(
        self,
        url: str,
        timeout: float = 10.0,
        *,
        internal_addr: tuple[str, int] | None = None,
    ):
        self.url = url
        self.timeout = timeout
        self.internal_addr = internal_addr

    def _open_ws(self) -> Any:
        if self.internal_addr is not None:
            parsed = urlparse(self.url)
            host = parsed.hostname
            if host:
                path = parsed.path or ""
                ws_uri = f"ws://{host}{path}"
                sock = socket.create_connection(self.internal_addr, timeout=self.timeout)
                try:
                    return connect(
                        ws_uri,
                        sock=sock,
                        open_timeout=self.timeout,
                        close_timeout=min(self.timeout, 2.0),
                    )
                except BaseException:
                    try:
                        sock.close()
                    except OSError:
                        pass
                    raise
        return connect(
            self.url,
            open_timeout=self.timeout,
            close_timeout=min(self.timeout, 2.0),
        )

    def _acquire(self, pool_key: str | None) -> tuple[_PooledConn, bool]:
        """Return ``(conn, reused)``; ``reused=True`` only when popped from the pool."""
        if pool_key:
            key = (self.url, self.internal_addr, pool_key)
            now = time.monotonic()
            stale: list[_PooledConn] = []
            picked: _PooledConn | None = None
            with _pool_lock:
                bucket = _pools.get(key)
                while bucket:
                    cand = bucket.pop()
                    if now - cand.last_used <= IDLE_TTL:
                        picked = cand
                        break
                    stale.append(cand)
            # closing waits for the relay's close frame: never on this (a request's) thread
            for c in stale:
                _close_later(c.ws)
            if picked is not None:
                return picked, True
        return _PooledConn(ws=self._open_ws()), False

    def _release(self, pool_key: str | None, conn: _PooledConn) -> None:
        if not pool_key:
            _safe_close(conn.ws)
            return
        conn.last_used = time.monotonic()
        key = (self.url, self.internal_addr, pool_key)
        drop: _PooledConn | None = None
        with _pool_lock:
            bucket = _pools.setdefault(key, [])
            if len(bucket) < MAX_POOL_PER_KEY:
                bucket.append(conn)
            else:
                drop = conn
        _start_workers()  # the reaper closes it when it has sat idle too long
        if drop is not None:
            _close_later(drop.ws)

    def _run_publish(self, conn: _PooledConn, event: dict[str, Any], sign: Signer) -> None:
        ws = conn.ws
        ws.send(json.dumps(["EVENT", event]))
        auth_id: str | None = None
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            msg = json.loads(ws.recv(timeout=max(0.1, deadline - time.monotonic())))
            kind = msg[0]
            if kind == "AUTH" and auth_id is None:
                auth = sign(
                    {
                        "kind": AUTH_KIND,
                        "created_at": int(time.time()),
                        "tags": [["relay", self.url], ["challenge", msg[1]]],
                        "content": "",
                    }
                )
                auth_id = auth["id"]
                ws.send(json.dumps(["AUTH", auth]))
            elif kind == "OK" and auth_id is not None and msg[1] == auth_id:
                if not msg[2]:
                    raise RelayError(f"AUTH rejected: {msg[3] if len(msg) > 3 else ''}")
                ws.send(json.dumps(["EVENT", event]))
            elif kind == "OK" and msg[1] == event["id"]:
                reason = msg[3] if len(msg) > 3 else ""
                if msg[2]:
                    return
                if reason.startswith("auth-required"):
                    # The challenge arrives separately; keep waiting for it or for the resend.
                    continue
                raise RelayError(f"event rejected: {reason}")
            elif kind == "NOTICE":
                log.info("relay notice: %s", msg[1] if len(msg) > 1 else "")
        raise RelayError("timed out waiting for the relay's OK")

    def _run_query(
        self, conn: _PooledConn, filters: list[dict[str, Any]], sign: Signer, pooled: bool
    ) -> list[dict[str, Any]]:
        ws = conn.ws
        conn.seq += 1
        sub_id = f"b{conn.seq}" if pooled else "belfry"
        req = json.dumps(["REQ", sub_id, *filters])
        events: list[dict[str, Any]] = []
        ws.send(req)
        auth_id: str | None = None
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            msg = json.loads(ws.recv(timeout=max(0.1, deadline - time.monotonic())))
            kind = msg[0]
            if kind == "AUTH" and auth_id is None:
                auth = sign(
                    {
                        "kind": AUTH_KIND,
                        "created_at": int(time.time()),
                        "tags": [["relay", self.url], ["challenge", msg[1]]],
                        "content": "",
                    }
                )
                auth_id = auth["id"]
                ws.send(json.dumps(["AUTH", auth]))
            elif kind == "OK" and auth_id is not None and msg[1] == auth_id:
                if not msg[2]:
                    raise RelayError(f"AUTH rejected: {msg[3] if len(msg) > 3 else ''}")
                events.clear()
                ws.send(req)
            elif kind == "EVENT" and msg[1] == sub_id:
                events.append(msg[2])
            elif kind == "EOSE" and msg[1] == sub_id:
                if pooled:
                    ws.send(json.dumps(["CLOSE", sub_id]))
                return events
            elif kind == "CLOSED" and msg[1] == sub_id:
                reason = msg[2] if len(msg) > 2 else ""
                if reason.startswith("auth-required"):
                    continue
                raise RelayError(f"query closed: {reason}")
            elif kind == "NOTICE":
                log.info("relay notice: %s", msg[1] if len(msg) > 1 else "")
        raise RelayError("timed out waiting for the relay's EOSE")

    def publish(self, event: dict[str, Any], sign: Signer) -> None:
        """Send ``event`` and wait for its OK; answer an AUTH challenge once if the relay asks."""
        _told()  # readers that share answers for a moment drop them
        try:
            self._publish(event, sign)
        finally:
            # again once the relay has it (or may have it: an OK that never came): a read that
            # began after the first call and before the relay stored the event is not kept
            _told()

    def _publish(self, event: dict[str, Any], sign: Signer) -> None:
        pool_key = getattr(sign, "_pool_key", None)
        conn, reused = self._acquire(pool_key)
        try:
            self._run_publish(conn, event, sign)
        except (OSError, TimeoutError, WebSocketException, ValueError):
            _safe_close(conn.ws)
            if not reused:
                raise
            # Pooled socket went stale while idle: retry once on a fresh connection.
            conn = _PooledConn(ws=self._open_ws())
            try:
                self._run_publish(conn, event, sign)
            except BaseException:
                _safe_close(conn.ws)
                raise
        except BaseException:
            _safe_close(conn.ws)
            raise
        self._release(pool_key, conn)

    def query(self, filters: list[dict[str, Any]], sign: Signer) -> list[dict[str, Any]]:
        """Events matching ``filters`` up to EOSE; answers an AUTH challenge once (the community
        relay serves reads only to whitelisted, authenticated pubkeys)."""
        pool_key = getattr(sign, "_pool_key", None)
        conn, reused = self._acquire(pool_key)
        try:
            events = self._run_query(conn, filters, sign, pooled=bool(pool_key))
        except (OSError, TimeoutError, WebSocketException, ValueError):
            _safe_close(conn.ws)
            if not reused:
                raise
            # Pooled socket went stale while idle: retry once on a fresh connection.
            conn = _PooledConn(ws=self._open_ws())
            try:
                events = self._run_query(conn, filters, sign, pooled=bool(pool_key))
            except BaseException:
                _safe_close(conn.ws)
                raise
        except BaseException:
            _safe_close(conn.ws)
            raise
        self._release(pool_key, conn)
        return events


# The community relay answers at most this many events per filter (rnostr `max_limit`).
PAGE_LIMIT = 300


def query_all(
    relay: Any, flt: dict[str, Any], sign: Signer, page: int = PAGE_LIMIT, max_pages: int = 100
) -> list[dict[str, Any]]:
    """Every event matching one filter, newest first, page by page with ``until``. The relay caps
    each answer (``PAGE_LIMIT``), so a single REQ silently drops the oldest events. ``until`` is
    inclusive, so pages overlap at their oldest second; paging ends when a page brings nothing
    new (also when more than a page shares one second, which the caller avoids by spreading
    ``created_at``)."""
    seen: dict[str, dict[str, Any]] = {}
    until: int | None = None
    for _ in range(max_pages):
        q = {**flt, "limit": page} | ({"until": until} if until is not None else {})
        events = relay.query([q], sign)
        new = [e for e in events if e["id"] not in seen]
        if not new:
            break
        for e in new:
            seen[e["id"]] = e
        until = min(e["created_at"] for e in events)
    return sorted(seen.values(), key=lambda e: e["created_at"], reverse=True)
