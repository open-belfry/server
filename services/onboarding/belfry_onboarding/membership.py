"""Membership of the belfry: who may invite members, how requests to join are accepted, and the
requests themselves (Xavier, 2026-11-14).

Belfry membership and joining a group are two different things. A group (a channel with a
parent, ``pod-…`` ids) is made by any member, who is its admin and brings people into it
(members directly, anyone else as a guest of that group: guests.py). Membership of the belfry is
the admins' business unless they open it up here:

- **Who can invite members** (``invite``): ``admins`` (default) or ``members``. With ``members``
  any member (not a guest, not an agent) may make a member link (``POST /channel-invites``
  ``{"as": "member"}``, guests.py), for the default role only.
- **How requests to join are accepted** (``accept``): ``admins`` (default: an admin accepts or
  declines) or ``vouches``: once ``vouches`` (1–5) different members vouched for a request, it is
  accepted as an admin's acceptance would be (an invite mailed to the applicant: the invite page,
  name + e-mail, then the membership and its welcome mail). Admins can still accept or decline
  any request at any time.

Requests to join the belfry are the applications of ``/apply`` (apply.py; register model
``belfry.application``: name, e-mail, motivation, state ``new`` → ``invited`` | ``declined``).
A vouch is kept on the application (``vouched_by``: member keys); only the keys that are members
now count (not guests, not agents), so a vouch from someone who left stops counting.

Since 2026-12-05 a waiting request is also a message in the members' group ``joining``
(joinrequests.py, docs/join-requests.md): a 👍 on it by a member is a vouch, counted with the
kept ones; ``vouch`` publishes or deletes that 👍 as the member (kept on the application only
when it can't); list rows carry ``event``, the message's id; the outcome is a label on it.

Stored in the register param ``belfry.membership`` (JSON ``{"invite", "accept", "vouches"}``).
Needs the belfry's own register (REGISTER=belfry); with Odoo the read answers the defaults and
every change or request call answers 409 ``unsupported`` (OSV answers applications on its
steward pages).

API (belfry.<domain>/api/v1/…, NIP-98):

- ``GET /membership`` (anyone with an active pass) → ``{"invite": "admins"|"members", "accept":
  "admins"|"vouches", "vouches": 1..5, "may_invite_members": bool, "admin": bool}``.
- ``POST /membership`` ``{"invite"?, "accept"?, "vouches"?}`` (admins) → the same. Turning
  vouching on (or lowering the number) accepts the requests that have enough vouches already.
- ``POST /applications``:
  - ``{"list": true, "state"?: "new"|"all"}`` → ``{"applications": [{"id", "name",
    "motivation", "kind", "state", "created", "vouches", "vouched", "vouches_by": [{"pubkey",
    "name", "at"}]}], "accept", "needed"}``.
    A verified request also has ``username``: the one they asked for (applyverified.py).
    Admins see every request (with ``email``); members see the ones waiting, without e-mail
    (#issues 2026-11-15: any member can vouch, whatever the setting).
  - ``{"decide": <id>, "approve": true|false}`` (admins) → ``{"application"}``. The answer
    comes at once (2026-12-04): the decision is written down and the work it starts (the
    account, the membership, the mails) runs behind it, tried again on its own when a part
    fails. Meanwhile the row is out of the waiting list and reads ``"state": "accepted"`` or
    ``"declined"`` with ``"working": true``; the person themselves stays "pending" until it is
    done. After DECIDE_TRIES failures it is back in the list with ``"failed": true``, to be
    answered again. The same decision sent twice is answered the same way; the other one
    while it is being worked on is 409 ``decided``.
  - ``{"vouch": <id>, "on"?: true|false}`` (any member, #issues 2026-11-15; the vouches accept
    the request only while vouching is on) → ``{"application", "accepted": bool}``.
    A request from the chat's own form with a proven address (applyverified.py, 2026-11-19)
    carries ``"verified": true``: accepting it makes the person a member at once (state
    ``accepted``, the welcome mail, no invite).
  - ``{"apply": {...}}`` / ``{"apply": "status"}`` (a guest, 2026-11-16): a guest asks to become
    a member from the app, on their own key (guestapply.py has the contract). List rows carry
    ``channels``, ``inviter`` (name) and, for a guest's request, ``pubkey`` and ``since``;
    accepting one makes the guest a member at once (state ``accepted``, no invite mail).

Errors (``{"error", "message"}``; clients show fixed words per code): 403 ``not_admin``, 403
``not_here``, 403 ``not_vouching``, 404 ``not_found``, 409 ``decided``, 422 ``invalid``, 409
``unsupported``; for ``apply``: 403 ``not_guest``, 409 ``guest_not_saved``, 409 ``pending``; on
accepting a guest's request: 409 ``gone``.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .clients.odoo import OdooError
from .core import Services

log = logging.getLogger(__name__)

PARAM = "belfry.membership"
INVITE = ("admins", "members")
ACCEPT = ("admins", "vouches")
VOUCHES_MIN, VOUCHES_MAX = 1, 5
DEFAULTS: dict[str, Any] = {"invite": "admins", "accept": "admins", "vouches": 2}
BY_VOUCHES = "vouches"  # handled_by of an application accepted by its vouches
NO_STORE = {"Cache-Control": "no-store"}

# A decision is written down first and worked on behind the answer (decide, work)
DECIDE_TRIES = 5
DECIDE_AFTER = (15, 60, 240, 900)  # seconds before the 2nd, 3rd… try
DECIDE_WAIT = 0.0  # how long the answer waits for the work (tests wait for it)

_lock = threading.RLock()
_working = threading.Lock()  # one worker at a time


def own(svc: Services) -> bool:
    from . import invite

    return invite.own(svc)


# ── the settings ────────────────────────────────────────────────────────────────────────────
def settings(svc: Services) -> dict[str, Any]:
    out = dict(DEFAULTS)
    if not own(svc):
        return out
    try:
        data = json.loads(svc.odoo.param(PARAM, "{}") or "{}")
    except ValueError:
        data = {}
    if isinstance(data, dict):
        if data.get("invite") in INVITE:
            out["invite"] = data["invite"]
        if data.get("accept") in ACCEPT:
            out["accept"] = data["accept"]
        n = data.get("vouches")
        if isinstance(n, int) and not isinstance(n, bool) and VOUCHES_MIN <= n <= VOUCHES_MAX:
            out["vouches"] = n
    return out


def change(svc: Services, data: dict[str, Any]) -> dict[str, Any]:
    from .holder_invites import ApiError

    if not own(svc):
        raise ApiError(409, "unsupported", "Membership settings need the belfry's own register.")
    with _lock:
        cur = settings(svc)
        if "invite" in data:
            if data["invite"] not in INVITE:
                raise ApiError(422, "invalid", 'invite: "admins" or "members".')
            cur["invite"] = data["invite"]
        if "accept" in data:
            if data["accept"] not in ACCEPT:
                raise ApiError(422, "invalid", 'accept: "admins" or "vouches".')
            cur["accept"] = data["accept"]
        if "vouches" in data:
            n = data["vouches"]
            if isinstance(n, bool) or not isinstance(n, int) or not VOUCHES_MIN <= n <= VOUCHES_MAX:
                raise ApiError(422, "invalid", f"vouches: {VOUCHES_MIN} to {VOUCHES_MAX}.")
            cur["vouches"] = n
        svc.odoo.set_param(PARAM, json.dumps(cur, sort_keys=True))
    log.info("membership: %s", cur)
    if cur["accept"] == "vouches":
        settle(svc)
    return cur


def is_admin(svc: Services, pubkey: str) -> bool:
    from . import apps

    return pubkey in apps.admin_pubkeys(svc)


def is_member(svc: Services, pubkey: str) -> bool:
    """A member of the belfry: an active pass that is neither a guest's nor an agent's."""
    from . import whois

    return whois.kinds(svc).get(pubkey) == "member"


def may_invite_members(svc: Services, pubkey: str, steward: bool = False) -> bool:
    if steward or is_admin(svc, pubkey):
        return True
    return settings(svc)["invite"] == "members" and is_member(svc, pubkey)


def read(svc: Services, caller: str) -> dict[str, Any]:
    from . import whois
    from .holder_invites import ApiError

    if caller not in whois.kinds(svc):
        raise ApiError(403, "not_here", "Only people of this belfry can ask.")
    return {
        **settings(svc),
        "may_invite_members": may_invite_members(svc, caller),
        "admin": is_admin(svc, caller),
    }


# ── requests to join the belfry (applications) ─────────────────────────────────────────────
FIELDS = [
    "deciding",  # an admin's decision that is being worked on (decide, work)
    "name",
    "email",
    "motivation",
    "kind",
    "state",
    "create_date",
    "vouched_by",
    "vouched_at",  # {member key: unix time of their vouch} (2026-12-05; older vouches have none)
    # a guest's request from the app (guestapply.py)
    "pubkey",
    "guest_partner",
    "channels",
    "inviter",
    "since",
    "agreed",
    # a request from the chat with a proven address and a browser key (applyverified.py)
    "verified",
    "client",
    "member_partner",
    "username",  # the one they asked for; after the acceptance, the one they got
    # the request as a message in the group ``joining`` (joinrequests.py)
    "request_event",
    "request_author",
    "applicant_partner",
    "handled_at",
]


def _counted(svc: Services, keys: Any) -> list[str]:
    """The keys among KEYS that are members now (vouches of people who left stop counting)."""
    from . import whois

    kinds = whois.kinds(svc)
    seen: list[str] = []
    for k in keys if isinstance(keys, list) else []:
        if isinstance(k, str) and kinds.get(k) == "member" and k not in seen:
            seen.append(k)
    return seen


def _vouches_by(svc: Services, vouches: list[tuple[str, int]]) -> list[dict[str, Any]]:
    from . import guestapply

    if not vouches:
        return []
    who = guestapply.names(svc, [k for k, _ in vouches])
    return [{"pubkey": k, "name": who.get(k, ""), "at": at} for k, at in vouches]


def _row(svc: Services, r: dict[str, Any], caller: str, admin: bool) -> dict[str, Any]:
    from . import joinrequests

    # the vouches kept on the row and the 👍 on the request's message (one read of the relay
    # for every row, kept a moment; without the relay, the kept ones)
    vouches = joinrequests.vouches(svc, r)
    vouched = [k for k, _ in vouches]
    out = {
        "id": r["id"],
        "name": r.get("name") or "",
        "motivation": r.get("motivation") or "",
        "kind": r.get("kind") or "",
        "state": r.get("state") or "",
        "created": r.get("create_date") or "",
        "vouches": len(vouched),
        "vouched": caller in vouched,
        # who vouched and when, for the 👍 chip's "who reacted" (ONB-84); `at` is 0 for a vouch
        # made before the times were kept
        "vouches_by": _vouches_by(svc, vouches),
        # the stewards' card: "Guest in #garden since …, invited by Ana" (guestapply.py)
        "channels": [c for c in r.get("channels") or [] if isinstance(c, str)],
        "inviter": _inviter_name(svc, r.get("inviter")),
        # the address is proven: accepting makes them a member at once (applyverified.py)
        "verified": bool(r.get("verified")),
    }
    d = _deciding(r)
    if d and r.get("state") == "new":
        if d.get("failed"):
            out["failed"] = True  # the decision could not be carried out: answer it again
        else:  # decided; the work behind it is still running
            out["state"] = "accepted" if d.get("approve") else "declined"
            out["working"] = True
    if r.get("request_event"):  # the request's message in the group ``joining``
        out["event"] = r["request_event"]
    if r.get("verified"):
        out["username"] = r.get("username") or ""
    if r.get("kind") == "guest":
        out["pubkey"] = r.get("pubkey") or ""
        out["since"] = r.get("since") or ""
    if admin:
        out["email"] = r.get("email") or ""
    return out


def _inviter_name(svc: Services, key: Any) -> str:
    from . import guestapply

    if not isinstance(key, str) or not key:
        return ""
    return guestapply.names(svc, [key]).get(key, "")


def _get(svc: Services, aid: Any) -> dict[str, Any]:
    from .holder_invites import ApiError

    if isinstance(aid, bool) or not isinstance(aid, int):
        raise ApiError(422, "invalid", "id: a number.")
    rows = svc.odoo.search_read("belfry.application", [["id", "=", aid]], FIELDS)
    if not rows:
        raise ApiError(404, "not_found", "No such request.")
    return rows[0]


def _admin_email(svc: Services, caller: str) -> tuple[str, str]:
    from .core import m2o_id
    from .places import member_key

    row = member_key(svc, caller) or {}
    pid = m2o_id(row.get("partner_id"))
    partner = (svc.odoo.read("res.partner", [pid], ["email", "name"]) or [{}])[0] if pid else {}
    return (partner.get("email") or "admin").lower(), partner.get("name") or ""


def accept(svc: Services, aid: int, by_email: str, by_name: str = "") -> None:
    """Accept an application as an admin would: an invite mailed to the applicant; a guest's
    request (guestapply.py) makes them a member on their own key instead, no mail; a request
    from the chat with a proven address (applyverified.py) makes them a member at once, with
    the welcome mail."""
    from . import applyverified, guestapply
    from .holder_invites import ApiError

    with _lock:
        row = _get(svc, aid)
        if row.get("kind") == guestapply.KIND:
            if row.get("state") != "new":
                raise ApiError(409, "decided", "This request was answered already.")
            guestapply.accept(svc, row, by_email)
            return
        if applyverified.direct(row) and own(svc):
            # a proven address and a browser key: a member at once, no invite
            if row.get("state") != "new":
                raise ApiError(409, "decided", "This request was answered already.")
            applyverified.accept(svc, row, by_email)
            return
    try:
        svc.odoo.call(
            "belfry.application",
            "belfry_application_invite",
            [[aid], by_email, by_name or False],
        )
    except OdooError as exc:
        raise ApiError(409, "decided", "This request was answered already.") from exc


def decline(svc: Services, aid: int, by_email: str) -> None:
    from . import guestapply
    from .holder_invites import ApiError

    try:
        svc.odoo.call("belfry.application", "belfry_application_decline", [[aid], by_email])
    except OdooError as exc:
        raise ApiError(409, "decided", "This request was answered already.") from exc
    row = _get(svc, aid)
    if row.get("kind") == guestapply.KIND:  # they stay a guest, their days run again
        guestapply.declined(svc, row)


def _deciding(r: dict[str, Any]) -> dict[str, Any] | None:
    d = r.get("deciding")
    return d if isinstance(d, dict) and d else None


def decide(
    svc: Services, aid: int, approve: bool, by_email: str, by_name: str = "", by_key: str = ""
) -> None:
    """Write an admin's decision down; `work` carries it out. Raises 409 ``decided`` when the
    request has another answer already."""
    from .holder_invites import ApiError

    with _lock:
        r = _get(svc, aid)
        d = _deciding(r)
        if r.get("state") != "new" or (
            d and not d.get("failed") and bool(d.get("approve")) != approve
        ):
            raise ApiError(409, "decided", "This request was answered already.")
        if d and not d.get("failed"):
            return  # the same decision again: it is being worked on
        svc.odoo.write(
            "belfry.application",
            [aid],
            {
                "deciding": {
                    "approve": approve,
                    "by": by_email,
                    "name": by_name,
                    "key": by_key,  # for the outcome written on the request's message
                    "at": int(time.time()),
                    "tries": 0,
                    "next": 0,
                    "failed": False,
                }
            },
        )


def work(svc: Services, only: int | None = None) -> list[int]:
    """Carry out the decisions that wait: ONLY at once, the others when their next try is due.
    A failure is tried again (DECIDE_AFTER); after DECIDE_TRIES the request is back with the
    admins, marked failed. Returns the requests that are done."""
    from . import joinrequests
    from .holder_invites import ApiError

    done: list[int] = []
    if not own(svc):
        return done
    with _working:
        rows = svc.odoo.search_read("belfry.application", [["state", "=", "new"]], FIELDS)
        now = time.time()
        for r in rows:
            d = _deciding(r)
            if not d or d.get("failed"):
                continue
            if r["id"] != only and float(d.get("next") or 0) > now:
                continue
            why = ""
            try:
                if d.get("approve"):
                    accept(svc, r["id"], str(d.get("by") or "admin"), str(d.get("name") or ""))
                else:
                    decline(svc, r["id"], str(d.get("by") or "admin"))
            except ApiError as exc:
                why = exc.error
            except Exception as exc:  # noqa: BLE001 — tried again
                why = type(exc).__name__
                log.exception("membership: request %s: the decision did not go through", r["id"])
            state = _get(svc, r["id"]).get("state")
            if state != "new":  # done (or answered another way meanwhile)
                svc.odoo.write("belfry.application", [r["id"]], {"deciding": False})
                done.append(r["id"])
                # the outcome, on the request's message (best effort; the round tries again)
                joinrequests.decided(svc, r["id"], str(d.get("key") or ""))
                continue
            tries = int(d.get("tries") or 0) + 1
            failed = tries >= DECIDE_TRIES
            wait = DECIDE_AFTER[min(tries, len(DECIDE_AFTER)) - 1]
            svc.odoo.write(
                "belfry.application",
                [r["id"]],
                {
                    "deciding": {
                        **d,
                        "tries": tries,
                        "next": int(time.time()) + wait,
                        "failed": failed,
                        "error": why or "not_done",
                    }
                },
            )
            log.warning(
                "membership: request %s not %s (%s), try %d%s",
                r["id"],
                "accepted" if d.get("approve") else "declined",
                why or "not done",
                tries,
                ": back with the admins" if failed else "",
            )
    return done


def settle(svc: Services) -> list[int]:
    """While vouching is on: accept every waiting request with enough vouches. Idempotent (an
    accepted one is no longer ``new``); called after a vouch, a settings change and by the
    service's round (followers.tick)."""
    if not own(svc):
        return []
    s = settings(svc)
    if s["accept"] != "vouches":
        return []
    from . import joinrequests

    done: list[int] = []
    with _lock:
        for r in svc.odoo.search_read("belfry.application", [["state", "=", "new"]], FIELDS):
            if _deciding(r):  # an admin answered it (decide)
                continue
            n = len(joinrequests.vouches(svc, r))  # kept ones and the 👍 on its message
            if n < s["vouches"]:
                continue
            try:
                accept(svc, r["id"], BY_VOUCHES, f"{n} members")
            except Exception as exc:  # noqa: BLE001 — logged; tried again on the next round
                log.warning("membership: request %s not accepted: %s", r["id"], exc)
                continue
            log.info("membership: request %s accepted by %d vouches", r["id"], n)
            done.append(r["id"])
            joinrequests.decided(svc, r["id"], BY_VOUCHES)
    return done


def _work_quietly(svc: Services, only: int | None = None) -> None:
    try:
        work(svc, only)
    except Exception:  # noqa: BLE001 — the service's round tries again
        log.exception("membership: the decisions could not be worked on")


def applications(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    from .holder_invites import ApiError

    if "apply" in data:  # a guest asks to become a member (guestapply.py)
        from . import guestapply

        return guestapply.apply(svc, caller, data["apply"])
    if not own(svc):
        raise ApiError(409, "unsupported", "Requests need the belfry's own register.")
    admin = is_admin(svc, caller)
    member = admin or is_member(svc, caller)
    if not member:
        raise ApiError(403, "not_here", "Only members of this belfry can see its requests.")
    s = settings(svc)

    if "decide" in data:
        if not admin:
            raise ApiError(403, "not_admin", "Only the belfry's admins answer requests.")
        if not isinstance(data.get("approve"), bool):
            raise ApiError(422, "invalid", 'Send {"decide": <id>, "approve": true|false}.')
        r = _get(svc, data["decide"])
        email, name = _admin_email(svc, caller)
        decide(svc, r["id"], data["approve"], email, name, caller)
        log.info("membership: request %s %s by %s…", r["id"], data["approve"], caller[:8])
        # the work behind the answer; what fails is tried again by the service's round
        t = threading.Thread(target=_work_quietly, args=(svc, r["id"]), daemon=True)
        t.start()
        if DECIDE_WAIT:
            t.join(DECIDE_WAIT)
        return {"application": _row(svc, _get(svc, r["id"]), caller, True)}

    if "vouch" in data:
        # any member vouches (#issues 2026-11-15); the vouches accept a request only while the
        # belfry accepts by vouches, else they tell the admins who stands for whom
        on = data.get("on", True)
        if not isinstance(on, bool):
            raise ApiError(422, "invalid", "on: true or false.")
        if not is_member(svc, caller):  # an admin without a member's pass can't vouch
            raise ApiError(403, "not_here", "Only members vouch.")
        with _lock:
            r = _get(svc, data["vouch"])
            if r.get("state") != "new" or (_deciding(r) and not _deciding(r).get("failed")):
                raise ApiError(409, "decided", "This request was answered already.")
            keys = [k for k in (r.get("vouched_by") or []) if isinstance(k, str)]
            # the vouch is a 👍 on the request's message, signed as the member; kept on the
            # row instead when it can't be (no message, their own key, the relay or signer down)
            from . import joinrequests

            if on and caller not in keys and not joinrequests.react(svc, caller, r):
                keys.append(caller)
            elif not on:
                joinrequests.unreact(svc, caller, r)
                keys = [k for k in keys if k != caller]
            at = dict(r.get("vouched_at") or {}) if isinstance(r.get("vouched_at"), dict) else {}
            if on and caller in keys:
                at.setdefault(caller, int(time.time()))
            else:
                at.pop(caller, None)
            at = {k: v for k, v in at.items() if k in keys}
            svc.odoo.write("belfry.application", [r["id"]], {"vouched_by": keys, "vouched_at": at})
        log.info(
            "membership: %s… %s request %s",
            caller[:8],
            "vouches for" if on else "unvouches",
            r["id"],
        )
        accepted = r["id"] in settle(svc)
        return {"application": _row(svc, _get(svc, r["id"]), caller, admin), "accepted": accepted}

    # every member sees who asks (to vouch); the e-mail stays the admins' (_row)
    domain = [] if data.get("state") == "all" and admin else [["state", "=", "new"]]
    rows = svc.odoo.search_read("belfry.application", domain, FIELDS, limit=100, order="id desc")
    if domain:  # waiting = not answered; a decision being worked on is an answer
        rows = [r for r in rows if not (_deciding(r) and not _deciding(r).get("failed"))]
    return {
        "applications": [_row(svc, r, caller, admin) for r in rows],
        "accept": s["accept"],
        "needed": s["vouches"],
    }


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import retries
    from .holder_invites import ApiError, authenticate

    def caller_of(request: Request, method: str, path: str, body: bytes) -> str:
        s = request.app.state.services
        return authenticate(
            s, request.app.state.api_seen, request.headers.get("authorization"), method, path, body
        )

    def body_of(body: bytes) -> dict[str, Any]:
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")
        return data

    @app.get("/api/membership")
    async def membership_get(request: Request) -> JSONResponse:
        s = request.app.state.services
        caller = caller_of(request, "GET", "/api/membership", b"")
        return JSONResponse(await run_in_threadpool(read, s, caller), headers=NO_STORE)

    @app.post("/api/membership")
    async def membership_set(request: Request) -> JSONResponse:
        s = request.app.state.services
        body = await request.body()
        caller = caller_of(request, "POST", "/api/membership", body)
        data = body_of(body)

        def run() -> dict[str, Any]:
            if not is_admin(s, caller):
                raise ApiError(403, "not_admin", "Only the belfry's admins change this.")
            change(s, data)
            return read(s, caller)

        return JSONResponse(await run_in_threadpool(run), headers=NO_STORE)

    @app.post("/api/applications")
    @retries.repeatable
    async def applications_api(request: Request) -> JSONResponse:
        s = request.app.state.services
        body = await request.body()
        caller = caller_of(request, "POST", "/api/applications", body)
        data = body_of(body)
        await retries.begin(request, caller, data)  # a repeat is answered (docs/retries.md)
        from .guestapply import Pending

        try:
            out = await run_in_threadpool(applications, s, caller, data)
        except Pending as exc:  # one open request per guest: the one that waits
            return JSONResponse(
                {"error": "pending", "message": "Your request is waiting.", **exc.body},
                status_code=409,
                headers=NO_STORE,
            )
        return JSONResponse(out, headers=NO_STORE)
