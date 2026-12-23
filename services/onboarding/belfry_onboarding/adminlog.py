"""A kept record of the belfry's admin changes (PRIV-40).

Who gave or took the admin role, when, and from which client: one row per change in
``admin-changes.sqlite`` next to the register, so it outlives a restart. The person is named by
their partner id (never an address); the actor is a member's key, a console session's person,
setup or the CLI; the client is the user agent it came from, shortened.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .core import Services

_lock = threading.Lock()
_stores: dict[str, sqlite3.Connection] = {}


def _path(svc: Services) -> str:
    given = getattr(svc.settings, "register_path", "") or ":memory:"
    if given == ":memory:":
        return ":memory:"
    return str(Path(given).with_name("admin-changes.sqlite"))


def store(svc: Services) -> sqlite3.Connection:
    """This process's one connection to admin-changes.sqlite (opened at start by dbcheck)."""
    path = _path(svc)
    with _lock:
        if path not in _stores:
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    at INTEGER NOT NULL,
                    made_admin INTEGER NOT NULL,
                    actor TEXT NOT NULL,
                    target TEXT NOT NULL,
                    client TEXT NOT NULL,
                    via TEXT NOT NULL)
                """
            )
            db.execute("CREATE INDEX IF NOT EXISTS changes_at ON changes (at)")
            _stores[path] = db
        return _stores[path]


def forget() -> None:
    """Drop this process's connections: the next read opens the file afresh (tests)."""
    with _lock:
        for db in _stores.values():
            db.close()
        _stores.clear()


def person_ref(svc: Services, email: str) -> str:
    """How a record names the person an address belongs to: their partner id, never the
    address; a hash of it when no person has that address."""
    email = (email or "").strip().lower()
    try:
        rows = svc.odoo.search_read("res.partner", [["email", "=ilike", email]], ["email"])
    except Exception:  # noqa: BLE001 — the record is still written
        rows = []
    hit = next((r for r in rows if (r.get("email") or "").strip().lower() == email), None)
    if hit:
        return f"partner:{int(hit['id'])}"
    return "email:" + hashlib.sha256(email.encode()).hexdigest()[:16]


def record(
    svc: Services,
    *,
    made_admin: bool,
    actor: str,
    target: str,
    client: str = "",
    via: str = "",
    at: int | None = None,
) -> None:
    """Keep one row: the admin role was given (MADE_ADMIN) or taken, by ACTOR, for TARGET."""
    db = store(svc)
    with _lock:
        db.execute(
            "INSERT INTO changes (at, made_admin, actor, target, client, via) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                int(at if at is not None else time.time()),
                1 if made_admin else 0,
                (actor or "unknown")[:200],
                (target or "unknown")[:200],
                (client or "")[:300],
                (via or "")[:60],
            ),
        )


def changes(svc: Services, limit: int = 100) -> list[dict[str, Any]]:
    """The kept rows, newest first."""
    db = store(svc)
    with _lock:
        rows = db.execute(
            "SELECT id, at, made_admin, actor, target, client, via FROM changes "
            "ORDER BY id DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
    return [
        {
            "id": r[0],
            "at": r[1],
            "made_admin": bool(r[2]),
            "actor": r[3],
            "target": r[4],
            "client": r[5],
            "via": r[6],
        }
        for r in rows
    ]
