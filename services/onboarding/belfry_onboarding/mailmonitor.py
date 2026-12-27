"""SRV-70: every system mail the belfry hands to its provider, kept for its admins.

``mailer.py`` records one row per attempt and recipient here: the time (UTC, as seconds since
the epoch like the rest of the service), the recipient, the kind of mail, the provider, the
provider's answer (``mailer.clean_reply``) or why it could not be reached, and the state:
``accepted``, ``refused`` or ``unreachable`` (plus the delivery state when a provider gives
one). Never the subject, the body, a code, a link or a token: only what the envelope and the
provider's answer say.

The rows live in ``mail-monitor.json`` in SETUP_DIR (the folder the setup and the mail check
already keep their state in), written whole and replaced at once like the other files there, so
they survive a restart. They are bounded: the last KEEP rows, none older than MAX_AGE. Without
a SETUP_DIR (tests, a bare development run) they are kept in memory only.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

FILE = "mail-monitor.json"
KEEP = 500  # rows kept, at most
MAX_AGE = 30 * 86400  # seconds: a month of mail, then forgotten
STATES = ("accepted", "refused", "unreachable")  # the state of an attempt, as shown
STATE_OF = {"sent": "accepted", "refused": "refused", "failed": "unreachable"}

_lock = threading.Lock()
_memory: list[dict[str, Any]] = []
_fallback = False  # the file could not be written: what this run has is in _memory


def forget() -> None:
    """Drop what is kept in memory (tests: a restart, or nothing carried over)."""
    global _fallback
    with _lock:
        _memory.clear()
        _fallback = False


def _path(settings: Any) -> Path | None:
    from .setup import setup_dir

    folder = setup_dir(settings)
    return folder / FILE if folder is not None else None


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    rows = data.get("entries") if isinstance(data, dict) else data
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    """The whole file, replaced at once: a random temporary name (two writers never share
    one) with the mode of the setup's own files, since a row holds an address."""
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    text = json.dumps({"entries": rows}, ensure_ascii=False, separators=(",", ":"))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
    try:
        os.fchmod(fd, 0o660)  # the umask would otherwise take the group's write bit away
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def _row(recipient: str, outcome: dict[str, Any], at: int) -> dict[str, Any]:
    state = STATE_OF.get(str(outcome.get("result") or ""), "unreachable")
    text = str(outcome.get("text") or "")
    row: dict[str, Any] = {
        "at": int(at),
        "recipient": str(recipient),
        "kind": str(outcome.get("kind") or "system"),
        "provider": str(outcome.get("host") or ""),
        "state": state,
        "stage": str(outcome.get("stage") or ""),
        "code": int(outcome.get("code") or 0),  # the provider's SMTP code, never a mail's code
        "reply": text if state != "unreachable" else "",
        "error": text if state == "unreachable" else "",
    }
    delivery = outcome.get("delivery") or outcome.get("delivery_state")
    if delivery:
        row["delivery"] = str(delivery)[:80]
    return row


def _fresh(rows: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    kept = [r for r in rows if int(r.get("at") or 0) >= now - MAX_AGE]
    return kept[-KEEP:]


def record(settings: Any, rcpts: list[str], outcome: dict[str, Any]) -> None:
    """Keep OUTCOME for each of RCPTS, one row each (the mailer calls this per attempt)."""
    global _fallback
    now = time.time()
    new = [_row(r, outcome, int(now)) for r in rcpts if r]
    if not new:
        return
    path = _path(settings)
    with _lock:
        rows = _read(path) if path is not None and not _fallback else list(_memory)
        rows = _fresh(rows + new, now)
        if path is not None:
            try:
                _write(path, rows)
                _fallback = False
                _memory[:] = rows
                return
            except OSError:
                pass  # a read-only or missing folder: the rows stay for this run
            _fallback = True
        _memory[:] = rows


def entries(
    settings: Any, recipient: str = "", kind: str = "", state: str = ""
) -> list[dict[str, Any]]:
    """The kept rows, newest first, narrowed by RECIPIENT (part of the address, any case),
    KIND and STATE (exact, any case). Nothing from a URL is put in a row: only compared."""
    path = _path(settings)
    with _lock:
        rows = _read(path) if path is not None and not _fallback else list(_memory)
    rows = _fresh(rows, time.time())
    out = list(reversed(rows))
    if recipient.strip():
        q = recipient.strip().lower()
        out = [r for r in out if q in str(r.get("recipient") or "").lower()]
    if kind.strip():
        q = kind.strip().lower()
        out = [r for r in out if str(r.get("kind") or "").lower() == q]
    if state.strip():
        q = state.strip().lower()
        out = [r for r in out if str(r.get("state") or "").lower() == q]
    return out


__all__ = ["FILE", "KEEP", "MAX_AGE", "STATES", "entries", "forget", "record"]
