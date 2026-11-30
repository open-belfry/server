"""The device a chat session names for itself (docs/encrypted.md §29).

A signer session is named when it is made ("Chat · Chrome on Mac", "Belfry for Android · Pixel
8": device.py, apps.session_name) and the signer has no way to rename one. So what a session says
about its device afterwards (``POST /api/sessions/device``, signed by the session's own client
key) is kept here, in the register, by that client key: one small table, ``session_names``.
``GET /api/me/sessions`` shows it as the row's ``device`` (discovery._session_rows), before the
device in the signer's name.

It is a label for the account's owner only. It never decides anything: whether a session is one
of the belfry's chat clients is read from the signer's name and origin alone
(discovery.chat_session), and the published device lists (devices.py, kind 8570) carry keys,
never a name.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import device

log = logging.getLogger(__name__)

PATH = "/api/sessions/device"
KEY = re.compile(r"[0-9a-f]{64}")


def _table(svc: Any) -> Any | None:
    """The register when it is the belfry's own (the table lives there); None with Odoo."""
    reg = getattr(svc, "odoo", None)
    return reg if callable(getattr(reg, "session_name_set", None)) else None


def keep(svc: Any, client: str | None, name: str) -> None:
    """The session of CLIENT (its client key) runs on NAME. Never in the way of a sign-in."""
    client = str(client or "").lower()
    name = device.clean(name)
    reg = _table(svc)
    if reg is None or not name or not KEY.fullmatch(client):
        return
    try:
        reg.session_name_set(client, name)
    except Exception as exc:  # noqa: BLE001
        log.warning("sessions: a device's name not kept: %r", exc)


def stored(svc: Any, clients: list[str]) -> dict[str, str]:
    """{client key: device} for the keys that named one."""
    reg = _table(svc)
    if reg is None:
        return {}
    try:
        return reg.session_names([c for c in clients if KEY.fullmatch(c)])
    except Exception as exc:  # noqa: BLE001 — the list is shown without them
        log.warning("sessions: devices' names not read: %r", exc)
        return {}


def forget(svc: Any, client: str | None) -> None:
    """The session of CLIENT ended."""
    client = str(client or "").lower()
    reg = _table(svc)
    if reg is None or not KEY.fullmatch(client):
        return
    try:
        reg.session_name_forget(client)
    except Exception as exc:  # noqa: BLE001
        log.info("sessions: a device's name not dropped: %r", exc)


def shown(svc: Any, row: dict[str, Any], kept: dict[str, str] | None = None) -> tuple[str, str]:
    """(app, device) of a signer session ROW as its owner sees it: the app from the signer's
    name, the device the session named for itself, else the one in the name."""
    app, named = device.split(row.get("application_name"))
    client = str(row.get("client_pubkey") or "").lower()
    if kept is None:
        kept = stored(svc, [client]) if client else {}
    return app, kept.get(client) or named


# ── POST /api/sessions/device ───────────────────────────────────────────────────────────────
def _account_of(svc: Any, client: str, claimed: Any) -> str | None:
    """The account whose session CLIENT may be: the one the device lists saw it on, else the
    one the caller names (``pubkey``). Only a guess until the signer's list confirms it."""
    from . import devices

    try:
        seen = devices.store(svc).owner(client)
    except Exception as exc:  # noqa: BLE001
        log.info("sessions: the device's account not looked up: %r", exc)
        seen = None
    if isinstance(claimed, str) and KEY.fullmatch(claimed.lower()):
        return claimed.lower()
    return seen


def rename(svc: Any, client: str, body: dict[str, Any], agent: str) -> tuple[int, dict[str, Any]]:
    """The session whose client key is CLIENT (it signed the request) says what device it is."""
    from . import community, devices
    from .discovery import chat_session

    def no(status: int, error: str, message: str) -> tuple[int, dict[str, Any]]:
        return status, {"error": error, "message": message}

    no_session = no(404, "no_session", "This key has no session here.")
    if "device" in body and body.get("device") is not None:
        name = device.clean(body.get("device"))
        if not name:
            return no(422, "invalid", "device: 1 to 40 characters of plain text.")
    else:
        name = device.label(agent)
    if _table(svc) is None:
        return no(409, "unsupported", "Naming a device needs the belfry's own register.")
    account = _account_of(svc, client, body.get("pubkey"))
    if account is None:
        return no_session
    try:
        partner = devices._partner_of(svc, account)
        if not partner:
            return no_session
        try:
            devices._never_new(svc, partner)
        except devices.Unknown:
            return no_session
        found = community.member_token(svc, partner)
        if found is None or found[0] != account:
            return no_session  # it holds its own key: no sessions here
        rows = list(svc.keycast.list_sessions(found[1]))
    except Exception as exc:  # noqa: BLE001
        log.warning("sessions: naming a device: the signer did not answer: %r", exc)
        return no(503, "signer", "The signer isn't answering: try again in a moment.")
    row = next((r for r in rows if str(r.get("client_pubkey") or "").lower() == client), None)
    if row is None:
        return no_session
    if not chat_session(svc, row):
        return no(409, "not_chat", "Only the belfry's own chat apps name their device.")
    if not name:
        return no(422, "invalid", "device: say what this device is.")
    try:
        svc.odoo.session_name_set(client, name)
    except Exception as exc:  # noqa: BLE001
        log.warning("sessions: a device's name not kept: %r", exc)
        return no(503, "signer", "That could not be saved: try again in a moment.")
    app, shown_as = shown(svc, row, {client: name})
    return 200, {"application_name": app, "device": shown_as}


def register(app: FastAPI) -> None:
    from .events import Limiter
    from .holder_invites import ApiError, authenticate
    from .sales import client_ip

    writes = Limiter(30, 60)

    @app.post(PATH)
    async def sessions_device(request: Request) -> JSONResponse:
        """NIP-98 by the session's own client key: what device this session runs on."""
        s = request.app.state.services
        if not writes.allow("ip:" + client_ip(request)):
            raise ApiError(429, "slow_down", "Too many requests; try again in a minute.")
        raw = await request.body()
        client = authenticate(
            s, request.app.state.api_seen, request.headers.get("authorization"), "POST", PATH, raw
        )
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")
        agent = request.headers.get("user-agent") or ""
        code, out = await run_in_threadpool(rename, s, client.lower(), body, agent)
        return JSONResponse(out, status_code=code, headers={"Cache-Control": "no-store"})
