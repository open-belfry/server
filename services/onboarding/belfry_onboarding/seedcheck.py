"""New members need the custody seed: say so when the signer cannot read it.

Belfry's own signer derives every new account's key from the custody seed and refuses to make
one while it cannot read it (503 ``seed_locked``). Existing members notice nothing, so on
2026-12-03 a belfry went a day and a half without anyone being able to join (a domain move had
pointed the signer at an empty folder). This check asks the signer every five minutes; a seed
seen locked twice in a row is

- a row on the console's status page ("New members"), and
- one e-mail to the belfry's admins per time it locks (fixed texts).

A signer that does not answer is not "locked": that is the Signer row's business. Keycast has
no such state to ask for; the check does nothing there.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

log = logging.getLogger("belfry_onboarding.seedcheck")

FIRST_CHECK_SECONDS = 90
CHECK_SECONDS = 300
NEEDED = 2  # checks in a row before anyone is told

_lock = threading.Lock()
_state: dict[str, Any] = {"seen": 0, "since": 0.0, "what": "", "told": False}


def reset() -> None:
    with _lock:
        _state.update(seen=0, since=0.0, what="", told=False)


def read(svc: Any) -> str | None:
    """The seed as the signer sees it (unlocked, locked, malformed); None when not known."""
    health = getattr(getattr(svc, "keycast", None), "health", None)
    if getattr(svc.settings, "signer", "") != "belfry" or health is None:
        return None
    try:
        seed = (health() or {}).get("seed")
    except Exception as exc:  # noqa: BLE001 — not answering is not "locked"
        log.info("seedcheck: the signer did not answer: %s", type(exc).__name__)
        return None
    if seed is True:
        return "unlocked"
    return seed if seed in ("unlocked", "locked", "malformed") else None


def check(svc: Any, now: float | None = None) -> str | None:
    """One round. Returns what is wrong once it was seen NEEDED times in a row, else None."""
    seed = read(svc)
    now = time.time() if now is None else now
    tell = False
    with _lock:
        if seed is None:
            return _state["what"] if _state["seen"] >= NEEDED else None
        if seed == "unlocked":
            if _state["seen"] >= NEEDED:
                log.info("seedcheck: the custody seed can be read again")
            _state.update(seen=0, since=0.0, what="", told=False)
            return None
        if not _state["seen"]:
            _state["since"] = now
        _state["seen"] += 1
        _state["what"] = seed
        if _state["seen"] < NEEDED:
            return None
        if not _state["told"]:
            _state["told"] = tell = True
    if tell:
        log.error("seedcheck: the custody seed is %s: no new account can be made", seed)
        _tell(svc, seed)
    return seed


def status_rows(svc: Any) -> list[dict[str, Any]]:
    """A row for the console's status page while the seed cannot be read, none otherwise."""
    with _lock:
        if _state["seen"] < NEEDED:
            return []
        since, what = _state["since"], _state["what"]
    return [
        {
            "name": "New members",
            "up": False,
            "ms": 0,
            "detail": "nobody can join since "
            + time.strftime("%d %b %H:%M UTC", time.gmtime(since))
            + (
                ": the custody seed is locked"
                if what == "locked"
                else ": the custody seed cannot be read"
            ),
        }
    ]


def _tell(svc: Any, what: str) -> None:
    from . import agentrequests, mailer

    try:
        people = agentrequests.admins(svc)
    except Exception as exc:  # noqa: BLE001
        log.warning("seedcheck: admins not readable: %s", exc)
        return
    to = [a["email"] for a in people if a.get("email")]
    if not to:
        return
    community = getattr(svc.settings, "community_name", "") or "your belfry"
    try:
        m = getattr(svc.odoo, "mailer", None) or mailer.Mailer(svc.settings)
        m.send(
            to,
            f"{community}: nobody can join until the custody seed is unlocked",
            [
                "The belfry's signer cannot read the custody seed, the secret every new "
                "member's key is made from. People who are members already notice nothing, "
                "but accepting a request, a new guest and a new sign-up all fail until this "
                "is put right.",
                "When the seed is kept under the stewards' keys: a steward unlocks it "
                "(infra/scripts/custody-seed.sh unlock), as after every restart of the server.",
                "When the seed is kept on the server's disk: on the server, 'belfry status' "
                "says where the signer looks for it. CUSTODY_SEED_DIR in infra/.env must be "
                "empty in that case; then run 'belfry apply'.",
            ],
            footer="You get this because you are an admin of " + community + ".",
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("seedcheck: the e-mail to the admins failed: %s", type(exc).__name__)


@asynccontextmanager
async def running(app: FastAPI) -> AsyncIterator[None]:
    import asyncio

    async def loop() -> None:
        await asyncio.sleep(FIRST_CHECK_SECONDS)
        while True:
            try:
                await run_in_threadpool(check, app.state.services)
            except Exception as exc:  # noqa: BLE001
                log.warning("seedcheck: check failed: %r", exc)
            await asyncio.sleep(CHECK_SECONDS)

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
