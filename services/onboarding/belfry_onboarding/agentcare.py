"""What a member keeps at the belfry for an agent of theirs that runs elsewhere (SRV-142): a
description, a picture and its instructions, beside the name they gave it (agents.py). The
belfry's own record: the agent's profile (kind 0) is signed by its own key and stays as it is.
docs/agents.md "Description, picture and instructions" has the contract.

- Description and picture: ``POST /api/agents {"pubkey", "description"?, "picture"?}`` (with
  ``"name"`` or without), by the agent's own member; ``null`` or ``""`` clears one. Shown in
  whois (both) and belfry.json (``agent_pictures`` only).
- Instructions: ``GET /api/agents/<pubkey>/instructions`` by the agent itself, its member, or a
  steward → ``{"instructions", "updated_at", "max", "may_edit"}`` with an ``ETag``
  (``If-None-Match`` → 304); ``POST`` the same path ``{"instructions": text | null}`` by its
  member → ``{"pubkey", "updated_at"}``. Read by nobody else, in no list, never logged.

An agent the belfry runs has its own (agentprofile.py, agentprompt.py): 409 ``run_here`` here.
Everything goes when the agent's pass closes (``forget``): the next owner starts empty.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import unicodedata
from typing import Any

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from . import agents
from .core import Services

log = logging.getLogger("belfry.agentcare")

PATH = "/api/agents/{pubkey}/instructions"
DESCRIPTION_PARAM = "belfry.agent_description."  # + agent pubkey
PICTURE_PARAM = "belfry.agent_picture."  # + agent pubkey
INSTRUCTIONS_PARAM = "belfry.agent_instructions."  # + agent pubkey: {"text", "at"}
DESCRIPTION_MAX = 500
INSTRUCTIONS_MAX = 20_000


# ── description and picture ─────────────────────────────────────────────────────────────────
def descriptions(svc: Services) -> dict[str, str]:
    """Every agent → the description its member gave it (only those that are set)."""
    return agents.kept(svc, DESCRIPTION_PARAM)


def pictures(svc: Services) -> dict[str, str]:
    """Every agent → the picture its member gave it (only those that are set)."""
    return agents.kept(svc, PICTURE_PARAM)


def clean_description(raw: Any) -> str:
    """One paragraph (line breaks and runs of spaces are one space); None or "" clears it."""
    from .holder_invites import ApiError

    text = "" if raw is None else raw
    if isinstance(text, str):
        text = " ".join(text.split())
        if len(text) <= DESCRIPTION_MAX and not agents.bad_text(text):
            return text
    raise ApiError(
        422, "invalid_description", f"description: a text of at most {DESCRIPTION_MAX} characters."
    )


def clean_picture(svc: Services, raw: Any) -> str:
    """The address of a picture on this belfry's own file server; None or "" clears it."""
    from . import notes
    from .holder_invites import ApiError

    if raw is None or raw == "":
        return ""
    found = notes._picture(svc, raw.strip()) if isinstance(raw, str) else None
    if found is None:
        raise ApiError(
            422, "invalid_picture", "picture: a picture on this belfry's own file server."
        )
    return found


def refuse_run_here(svc: Services, target: str) -> None:
    from . import belfryagents
    from .holder_invites import ApiError

    if belfryagents.get(svc, target) is not None:
        raise ApiError(409, "run_here", "This belfry runs this agent: change it on its own page.")


def forget(svc: Services, target: str) -> None:
    """The agent left, or is about to be someone else's: nothing its member kept for it stays."""
    from . import devices

    for param in (
        agents.NAME_PARAM,
        devices.READS_PARAM,  # never back by itself (docs/encrypted.md §11)
        DESCRIPTION_PARAM,
        PICTURE_PARAM,
        INSTRUCTIONS_PARAM,
    ):
        svc.odoo.drop_param(param + target)


# ── instructions ────────────────────────────────────────────────────────────────────────────
def _kept(svc: Services, target: str) -> tuple[str, int | None]:
    try:
        got = json.loads(svc.odoo.param(INSTRUCTIONS_PARAM + target, "") or "{}")
        return str(got.get("text") or ""), int(got["at"]) if got.get("at") else None
    except (ValueError, AttributeError, TypeError):
        return "", None


def clean_instructions(raw: Any) -> str:
    """Markdown as it was written, less the spaces around it; None or "" clears it."""
    from .holder_invites import ApiError

    text = "" if raw is None else raw
    if not isinstance(text, str):
        raise ApiError(422, "invalid", "instructions: a text, or null.")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) > INSTRUCTIONS_MAX:
        err = ApiError(422, "too_long", f"Instructions: at most {INSTRUCTIONS_MAX} characters.")
        err.extra = {"max": INSTRUCTIONS_MAX}
        raise err
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t" for ch in text):
        raise ApiError(422, "invalid", "instructions: a text without control characters.")
    return text


def read(svc: Services, caller: str, target: str) -> dict[str, Any]:
    """The agent itself, its member, or a steward (who reads the prompt of an agent the belfry
    runs too, docs/belfry-agents.md §14)."""
    from . import agentprofile
    from .holder_invites import ApiError

    owner = agents.owner_of(svc, target)
    mine = caller != target and owner is not None and owner == agents.partner_of(svc, caller)
    if caller != target and not mine and not agentprofile._steward(svc, caller):
        raise ApiError(403, "not_owner", "Only the agent and its member read its instructions.")
    refuse_run_here(svc, target)
    text, at = _kept(svc, target)
    return {
        "instructions": text or None,
        "updated_at": at,
        "max": INSTRUCTIONS_MAX,
        "may_edit": mine,
    }


def save(svc: Services, caller: str, target: str, raw: Any) -> dict[str, Any]:
    text = clean_instructions(raw)
    agents._own_agent(svc, caller, target, "Only its member writes their agent's instructions.")
    refuse_run_here(svc, target)
    before, at = _kept(svc, target)
    if text != before:  # the same text again keeps its date: the agent sees no change
        at = max(int(time.time()), (at or 0) + 1)
        svc.odoo.set_param(INSTRUCTIONS_PARAM + target, json.dumps({"text": text, "at": at}))
        log.info("agents: instructions of %s changed by its member", target[:12])
    return {"pubkey": target, "updated_at": at}


def etag(body: dict[str, Any]) -> str:
    raw = json.dumps(body, sort_keys=True).encode()
    return '"' + hashlib.sha256(raw).hexdigest()[:32] + '"'


def register(app: FastAPI) -> None:
    from . import invite, retries
    from .holder_invites import ApiError, authenticate

    def caller_of(request: Request, method: str, pubkey: str, body: bytes) -> str:
        s = request.app.state.services
        caller = authenticate(
            s,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            method,
            PATH.format(pubkey=pubkey),
            body,
        )
        if not invite.own(s):
            raise ApiError(409, "unsupported", "Agents need the belfry's own register.")
        if not agents.HEX.match(pubkey):
            raise ApiError(400, "invalid", "An agent is named by its key.")
        return caller

    @app.get(PATH)
    async def agent_instructions(request: Request, pubkey: str) -> Response:
        s = request.app.state.services
        caller = caller_of(request, "GET", pubkey, b"")
        out = await run_in_threadpool(read, s, caller, pubkey)
        tag = etag(out)
        headers = {"Cache-Control": "private, no-cache", "ETag": tag, "Vary": "Authorization"}
        had = [
            t.strip().removeprefix("W/")
            for t in request.headers.get("if-none-match", "").split(",")
        ]
        if tag in had:
            return Response(status_code=304, headers=headers)
        return JSONResponse(out, headers=headers)

    @app.post(PATH)
    @retries.repeatable
    async def agent_instructions_save(request: Request, pubkey: str) -> Response:
        s = request.app.state.services
        body = await request.body()
        caller = caller_of(request, "POST", pubkey, body)
        data = retries.json_body(body)
        await retries.begin(request, caller, data)  # a repeat is answered (docs/retries.md)
        if "instructions" not in data:
            raise ApiError(400, "invalid", 'Send {"instructions": "…" or null}.')
        out = await run_in_threadpool(save, s, caller, pubkey, data["instructions"])
        return JSONResponse(out, headers={"Cache-Control": "no-store"})


__all__ = ["register", "read", "save", "forget", "descriptions", "pictures"]
