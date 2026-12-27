"""One web app for all of a person's communities (app.openbelfry.org): a belfry accepts it, or
not (docs/multi-app.md).

The app is a static page on one origin that is not this belfry's. Every belfry accepts
https://app.openbelfry.org until one of its admins removes it on the console's Apps page (the
owner, 2026-12-27); the choice is the register parameter ``belfry.multi_app``: the exact origin,
:data:`OFF`, or nothing while nobody chose. The only origin that can be accepted is the setting
``MULTI_APP_ORIGIN`` (settings.py), so nothing a page or a request says can put another one there;
another address than the project's own is accepted only when an admin adds it.

On: that origin may read the answers of ``/api/*`` as the belfry's own chat does (discovery.py),
never with cookies, and a chat session made from it is named :data:`NAME`. Off: every API request
from it is answered ``403 app_off``, and the sessions that carry the name are ended.

What this can and can't do: the ``Origin`` header is a browser's word. It keeps *pages* apart; a
program can send any. It therefore never proves anything here: every call is still signed, and the
header only decides which pages may read an answer and what a session is called.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

from starlette.concurrency import run_in_threadpool

from .settings import MULTI_APP_ORIGIN

log = logging.getLogger(__name__)

PARAM = "belfry.multi_app"
OFF = "off"  # an admin removed it: that stays, whatever the default
# while sessions are left to end: when the switch was turned off (unix seconds), else ""
ENDING = "belfry.multi_app.ending"
TITLE = "All communities in one app"
NAME = "All communities"  # the session's name, before " · <browser> on <system>" (device.py)
APP = "multi"  # its folder in infra/shipped-apps, on the belfry that serves it
OFF_ERROR = "app_off"
TTL = 15.0
ROUND_SECONDS = 60.0
ROUND_MAX = 3600.0
# a sign-in that was under way when the switch was turned off may still make its session: the
# sessions count as ended after a clean look that began this long after it
SETTLE_SECONDS = 60
COUNT_SECONDS = 8.0  # how long the console waits to say how many sessions there are

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "register": None, "stored": None}
_ending = threading.Lock()  # one look at a time


# ── the switch ──────────────────────────────────────────────────────────────────────────────
def origin(settings: Any) -> str:
    """The one origin a belfry can accept ("" when the setting is no origin)."""
    return str(getattr(settings, "multi_app_origin", "") or "")


def host(settings: Any) -> str:
    return origin(settings).removeprefix("https://")


def _stored(svc: Any) -> str:
    """The parameter, kept a few seconds; when the register can't be read, the last known, or
    off: that nobody chose is known only from an answer."""
    reg = svc.odoo
    with _lock:
        same = _cache["register"] is reg and _cache["stored"] is not None
        if same and time.monotonic() - _cache["at"] < TTL:
            return str(_cache["stored"])
        last = str(_cache["stored"]) if same else OFF
    try:
        found = str(reg.param(PARAM, "") or "").strip()
    except Exception as exc:  # noqa: BLE001 — off unless it was known to be on
        log.info("multi-app: the switch can't be read: %r", exc)
        return last
    _remember(reg, found)
    return found


def _remember(reg: Any, stored: str) -> None:
    with _lock:
        _cache.update(at=time.monotonic(), register=reg, stored=stored)


def enabled(svc: Any) -> bool:
    """Whether this belfry accepts the app: the stored origin is exactly the setting's, or
    nobody chose and the setting is the project's own address."""
    o = origin(svc.settings)
    return bool(o) and (_stored(svc) or MULTI_APP_ORIGIN) == o


def is_it(settings: Any, sent: str | None) -> bool:
    """SENT (an ``Origin`` header) is the app's, switched on or not: the exact text a browser
    sends, never a prefix, another port, http or a trailing slash."""
    o = origin(settings)
    return bool(o) and sent == o


def turn(svc: Any, on: bool) -> int | None:
    """Turn it on or off (the console, an admin). Off: its sessions start ending in the
    background; returns how many there are, None when that isn't known (yet)."""
    o = origin(svc.settings)
    if on:
        if not o:
            raise ValueError("no app address is set (MULTI_APP_ORIGIN)")
        svc.odoo.set_param(PARAM, o)
        svc.odoo.set_param(ENDING, "")
        _remember(svc.odoo, o)
        log.info("multi-app: %s accepted", o)
        return 0
    # what is left to do first: a restart between the two finds it
    svc.odoo.set_param(ENDING, str(int(time.time())))
    svc.odoo.set_param(PARAM, OFF)
    _remember(svc.odoo, OFF)
    log.info("multi-app: turned off")
    counted: dict[str, int | None] = {"n": None}
    done = threading.Event()

    def tell(n: int, sure: bool) -> None:
        counted["n"] = n if sure else None
        done.set()

    def work() -> None:
        try:
            end_sessions(svc, tell)
        except Exception as exc:  # noqa: BLE001 — the round tries again
            log.warning("multi-app: ending its sessions failed: %r", exc)
        finally:
            done.set()

    threading.Thread(target=work, name="multi-app-off", daemon=True).start()
    done.wait(COUNT_SECONDS)
    return counted["n"]


# ── the request at hand ─────────────────────────────────────────────────────────────────────
_from: contextvars.ContextVar[bool] = contextvars.ContextVar("multi_app", default=False)


@contextmanager
def speaking_for(yes: Any) -> Iterator[None]:
    """What runs inside is asked by the app (YES) or by something else. Set by the API's
    middleware from the request's origin while the switch is on (discovery.api_cors), and by
    what makes a session for a page that asked earlier (a printed card's Confirm button,
    cards.py). Kept for this request only, its worker threads included, as device.heard."""
    token = _from.set(bool(yes))
    try:
        yield
    finally:
        _from.reset(token)


def here() -> bool:
    return _from.get()


# ── its sessions ────────────────────────────────────────────────────────────────────────────
def is_session(svc: Any, row: dict[str, Any], names: set[str] | None = None) -> bool:
    """A signer session made by the app: one of the belfry's chat sessions, with its name."""
    from . import device, discovery

    name, _ = device.split(row.get("application_name"))
    return name == NAME and discovery.chat_session(svc, row, names)


def sessions(svc: Any) -> tuple[list[tuple[int, str, dict[str, Any]]], bool]:
    """(every live session of the app as (partner, signer token, row), whether everybody's
    sessions could be read)."""
    from . import apps, community, devices
    from .core import m2o_id

    rows = svc.odoo.search_read(
        "belfry.pass", [["keycast_pubkey", "!=", False]], ["partner_id", "keycast_pubkey"]
    )
    people = sorted({p for r in rows if (p := m2o_id(r.get("partner_id")))})
    names = apps.chat_names(svc)
    found, sure = [], True
    for partner in people:
        try:
            try:
                devices._never_new(svc, partner)
            except devices.Unknown:
                continue  # the signer has no account for them: no sessions
            member = community.member_token(svc, partner)
            if member is None:
                continue  # they hold their own key
            for r in svc.keycast.list_sessions(member[1]):
                if is_session(svc, r, names):
                    found.append((partner, member[1], r))
        except Exception as exc:  # noqa: BLE001 — the others go on; the round looks again
            log.info("multi-app: sessions of partner %s not read: %r", partner, exc)
            sure = False
    return found, sure


def end_sessions(svc: Any, tell: Any = None) -> bool:
    """End every session of the app, unless it was turned on again meanwhile. TELL(count, sure)
    is called before the first ends. True when none is left as far as can be told."""
    from . import appsignin, devices

    with _ending:
        found, sure = sessions(svc)
        if tell is not None:
            tell(len(found), sure)
        ended = 0
        for partner, token, r in found:
            if enabled(svc):
                return False
            bunker = str(r.get("bunker_pubkey") or "")
            try:
                appsignin.session_revoked(svc, partner, bunker)
                # devices.install wraps this: the device list and the kept name follow
                with devices.because(devices.APP_OFF):  # their devices close, never clear (§16.6)
                    svc.keycast.revoke_session(token, bunker)
                ended += 1
            except Exception as exc:  # noqa: BLE001 — the round tries again
                log.warning("multi-app: a session of partner %s not ended: %r", partner, exc)
                sure = False
        if ended:
            log.info("multi-app: %d session(s) ended", ended)
        return sure


def round_(svc: Any) -> str:
    """What is left after turning it off, also over a restart; and a belfry that had accepted
    an address the setting no longer names has not accepted the new one. Returns the mark of
    the switch-off that is still unfinished, "" when nothing is."""
    stored, o = _stored(svc), origin(svc.settings)
    if stored not in ("", OFF, o):
        svc.odoo.set_param(ENDING, str(int(time.time())))
        svc.odoo.set_param(PARAM, OFF)
        _remember(svc.odoo, OFF)
        log.info("multi-app: %s is no longer the app's address: turned off", stored)
    if enabled(svc):
        return ""
    since = str(svc.odoo.param(ENDING, "") or "")
    if not since:
        return ""
    began = time.time()
    clean = end_sessions(svc)
    settled = not since.isdigit() or began >= int(since) + SETTLE_SECONDS
    # turned off again meanwhile: a newer mark stays
    if clean and settled and str(svc.odoo.param(ENDING, "") or "") == since:
        svc.odoo.set_param(ENDING, "")
        return ""
    return since


def next_wait(wait: float, left: str, before: str) -> float:
    """How long until the next round: LEFT is the switch-off it found unfinished, BEFORE the one
    the round before did ("": none)."""
    return min(wait * 2, ROUND_MAX) if left and left == before else ROUND_SECONDS


@asynccontextmanager
async def running(app: Any):
    import asyncio

    async def loop() -> None:
        wait, since = ROUND_SECONDS, ""
        while True:
            await asyncio.sleep(wait)
            left = since
            try:
                left = await run_in_threadpool(round_, app.state.services)
            except Exception as exc:  # noqa: BLE001
                log.warning("multi-app: round failed: %r", exc)
            # every minute; the same switch-off still unfinished: less and less often, so a
            # person whose sessions can never be read does not cost a look at everybody each time
            wait = next_wait(wait, left, since)
            since = left

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()


__all__ = [
    "NAME",
    "TITLE",
    "enabled",
    "end_sessions",
    "here",
    "is_it",
    "is_session",
    "origin",
    "round_",
    "running",
    "speaking_for",
    "turn",
]
