"""``belfry.<domain>``: the belfry's own page. What runs, who is in, and the website.

- ``/``: a summary: how many services answer and the code's version (→ ``/status``), how many
  members and admins (→ ``/members``), and what the homepage shows (→ ``/website``).
- ``/status`` (public, also ``/status.json``): every service checked from inside the stack, with
  its answer time; the deployed code and the last change (the changelog).
- ``/members``: the members (people with an active pass) with their role. Members see names; the
  belfry's admins (the stewards group) also see e-mail addresses and add, edit and remove members
  by e-mail: adding gives a free pass (activated at once, so the welcome mail goes out), the admin role is the stewards group, removing revokes the pass.
- ``/website``: what the apex shows, and the website versions members proposed: a member publishes
  their version as an nsite with their own key (NIP-5A, named site ``website`` or a root site) on
  this belfry's relay and Blossom server, and proposes it (a ``/proposals`` note tagged
  ``t=website`` with an ``a`` tag naming the site). An admin approves: the belfry copies that
  manifest as its own root site (NIP-5A copy, ``a``/``A`` tags) and records a snapshot (kind 5128)
  naming who proposed and who approved, which the changelog shows.

The host is CONSOLE_URL; this service answers it under ``/console`` (the middleware maps the
host's paths there). Signing in happens on this host (``signs_in_here``): ``/login`` leads to its
own ``/me/login`` (passlogin.py: e-mail and code, or a passkey), which sets this host's cookie.
A belfry on Authentik signs in through the pass page instead (``/me`` on PUBLIC_URL, which owns
the OIDC client): ``/me/console`` there hands a short ticket to ``belfry.<domain>/session``,
which sets the cookie. Either way no session cookie is ever shared between hosts. Unlike
``/steward``, these pages are not limited to the admin network: an admin is someone in the
stewards group who signed in.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import secrets
import time
import urllib.parse
from typing import Any

import httpx
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from . import community, consoleui, core, flash, homepage, mypass, pages, steward, stewards
from .core import Services
from .nip46check import sign_event

log = logging.getLogger(__name__)
E = html.escape

COOKIE = "belfry_console"
NEXT_COOKIE = "belfry_pass_next"
TICKET_SECONDS = 120
STATUS_SECONDS = 30.0
ADMINS_SECONDS = 60.0
WEBSITE_TAG = "website"
SNAPSHOT_KIND = 5128
# the belfry's reply on a website proposal it published (approve_website)
APPROVED_RE = re.compile(r"^Approved by (.+?) and published as the website\.")


# ── hosts ───────────────────────────────────────────────────────────────────────────────────
def console_url(settings: Any) -> str:
    return (getattr(settings, "console_url", "") or "").rstrip("/")


def console_host(settings: Any) -> str:
    url = console_url(settings)
    return httpx.URL(url).netloc.decode() if url else ""


def on_host(request: Request) -> bool:
    """This request came in on belfry.<domain>."""
    host = console_host(request.app.state.services.settings)
    return bool(host) and request.headers.get("host", "").lower() == host


def signs_in_here(settings: Any) -> bool:
    """People sign in to belfry.<domain> on belfry.<domain> itself (its ``/me/login``, the
    e-mail and code page of passlogin.py), with no visit to pass.<domain>: a belfry with its own
    sign-in page (PASS_SIGNIN=belfry) and this host. One on Authentik signs in through the pass
    page, which holds Authentik's client (``/me/console`` there hands the session over)."""
    own = (getattr(settings, "pass_signin", "") or "belfry").strip().lower() != "authentik"
    return own and bool(console_url(settings))


def safe_to(to: str | None) -> str:
    """A path of this host to go on to after a sign-in, else its front page."""
    to = to or ""
    return to if to.startswith("/") and not to.startswith("//") and "\\" not in to else "/"


def after_sign_in(request: Request) -> str:
    """Where a sign-in on this host goes on to: what ``/login?to=`` kept in the cookie."""
    after = request.cookies.get(NEXT_COOKIE) or ""
    if not after.startswith("/me/console?"):
        return "/"
    to = urllib.parse.parse_qs(after.partition("?")[2]).get("to", ["/"])[0]
    return safe_to(to)


def start_session(request: Request, response: Response, partner: int) -> None:
    """This browser is signed in to belfry.<domain> as PARTNER: the session cookie."""
    services = request.app.state.services
    seconds = services.settings.pass_page_session_days * 86400
    response.set_cookie(
        COOKIE,
        mypass._sign(services, session_claims(services, partner), seconds),
        max_age=seconds,
        httponly=True,
        secure=console_url(services.settings).startswith("https://"),
        samesite="lax",
        path="/",
    )


# ── sessions ────────────────────────────────────────────────────────────────────────────────
def read_session(svc: Services, cookie: str | None) -> dict[str, Any] | None:
    claims = mypass._verify(svc, cookie, "console") if mypass.enabled(svc) else None
    if claims and claims.get("sid"):
        from . import appsignin

        if appsignin.session_ended(svc, claims):  # signed out: the cookie is worth nothing
            return None
    return claims


def session_claims(svc: Services, partner: int, csrf: str | None = None) -> dict[str, Any]:
    """The claims of a new session of belfry.<domain>. On a belfry with its own signer the
    session has an id, so a logout ends it on the server too (appsignin.end_session)."""
    from . import appsignin

    claims = {"kind": "console", "partner": partner, "csrf": csrf or secrets.token_urlsafe(24)}
    sid = appsignin.new_sid(svc)
    return {**claims, "sid": sid} if sid else claims


_admins: dict[str, Any] = {"at": 0.0, "emails": set()}


def admin_emails(svc: Services) -> set[str]:
    now = time.monotonic()
    if now - _admins["at"] > ADMINS_SECONDS:
        try:
            emails = stewards.emails(svc)
            _admins.update(at=now, emails={e.lower() for e in emails if e})
        except Exception as exc:
            # keep the last known admins and ask again after the same pause, not on every page
            _admins["at"] = now
            log.warning("console: stewards group not readable: %s", exc)
    return _admins["emails"]


def viewer(svc: Services, sess: dict[str, Any] | None) -> dict[str, Any] | None:
    """The signed-in member: partner id, name, e-mail, admin; None without an active pass."""
    if not sess:
        return None
    pid = sess["partner"]
    row = mypass.partner_pass(svc, pid)
    member = bool(row) and row.get("state") == "active" and row.get("tier") != "guest"
    # on its own signer an admin of the register is one whatever their pass (apps.signin_member:
    # a lapsed pass must not lock the belfry's admins out of their console)
    if not member and not stewards.own(svc):
        return None  # a channel's guest (guests.py) is no member of the belfry
    partner = (svc.odoo.read("res.partner", [pid], ["name", "email"]) or [{}])[0]
    email = (partner.get("email") or "").lower()
    admin = bool(email) and email in admin_emails(svc)
    if not member and not (admin and apps_steward(svc, email, pid)):
        return None
    from . import features

    features.enabled(svc)  # the menu reads what this finds (Airtable is for members too)
    return {
        "partner": pid,
        "name": partner.get("name") or "",
        "email": email,
        "admin": admin,
        "csrf": sess.get("csrf", ""),
        "agents_waiting": agents_waiting(svc) if admin else 0,
    }


def apps_steward(svc: Services, email: str, partner: int) -> bool:
    """EMAIL is an admin of the register with a key, on this very contact (apps.steward_member)."""
    from . import apps

    found = apps.steward_member(svc, email)
    return bool(found) and found["partner"] == partner


def agents_waiting(svc: Services) -> int:
    """How many agents ask to join (the badge on Agents in the menu); 0 when unknown."""
    from . import agentrequests

    try:
        if not agentrequests.own(svc):
            return 0
        return len(svc.odoo.agent_requests("pending"))
    except Exception:  # noqa: BLE001 — a badge is not worth a failed page
        return 0


# ── status ──────────────────────────────────────────────────────────────────────────────────
def checks(settings: Any) -> list[tuple[str, str, dict[str, str]]]:
    """(name, internal URL, headers) of every service worth checking."""
    nostr = {"Accept": "application/nostr+json"}
    out = []
    from .settings import uses_register

    if not uses_register(settings):
        out.append(
            ("Registry and billing (Odoo)", settings.odoo_url.rstrip("/") + "/web/health", {})
        )
    if stewards.own_mode(settings):  # Belfry's own signer; no Authentik to ask
        out.append(("Signer", settings.signer_url.rstrip("/") + "/health", {}))
    else:
        out += [
            ("Sign-in (Authentik)", settings.authentik_url.rstrip("/") + "/-/health/live/", {}),
            ("Signer (Keycast)", settings.keycast_url.rstrip("/") + "/", {}),
        ]
    if settings.relay_url:
        out.append(("Community relay", settings.relay_url.replace("ws", "http", 1), nostr))
    out.append(("Files (Blossom)", settings.homepage_blossom_url.rstrip("/") + "/", {}))
    if settings.mint_url:
        out.append(("Tokens (mint)", settings.mint_url.rstrip("/") + "/v1/info", {}))
    if settings.issuer_url:
        out.append(("Pass issuer", settings.issuer_url, {}))
    if settings.verifier_url:
        out.append(("Pass verifier", settings.verifier_url, {}))
    if settings.groups_api_url:
        out.append(("Groups relay", settings.groups_api_url, nostr))
    if getattr(settings, "git_public_url", ""):
        out.append(("Git server", "http://git:7334/", nostr))
    return out


_status: dict[str, Any] = {"at": 0.0, "data": None}


async def check_all(settings: Any) -> list[dict[str, Any]]:
    async def one(client: httpx.AsyncClient, name: str, url: str, headers: dict[str, str]):
        start = time.monotonic()
        try:
            r = await client.get(url, headers=headers)
            up = r.status_code < 500
            detail = f"HTTP {r.status_code}"
        except httpx.HTTPError as exc:
            up, detail = False, type(exc).__name__
        return {
            "name": name,
            "up": up,
            "ms": int((time.monotonic() - start) * 1000),
            "detail": detail,
        }

    async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
        return list(await asyncio.gather(*(one(client, *c) for c in checks(settings))))


async def status_data(svc: Services) -> dict[str, Any]:
    now = time.monotonic()
    if _status["data"] is not None and now - _status["at"] < STATUS_SECONDS:
        return _status["data"]
    services = await check_all(svc.settings)
    from . import dbcheck, mailcheck, seedcheck

    # "Mail in (IPv4 / IPv6)": the last 5-minute check of port 25 from outside (mailcheck.py)
    services += await run_in_threadpool(mailcheck.status_rows, svc)
    # a database file that no longer opens (dbcheck.py); no row while they are all sound
    services += await run_in_threadpool(dbcheck.status_rows, svc)
    # "New members": the signer cannot read the custody seed (seedcheck.py); no row otherwise
    services += seedcheck.status_rows(svc)
    # "Tests": the belfry's tests fail on the code applied last (selftests.after); else no row
    from . import selftests

    services += await run_in_threadpool(selftests.status_rows, svc)
    # "Outside messages": listening on N relays, or off (outside.py); never any content
    from . import outside

    services += outside.status_rows(svc)
    log_data = await run_in_threadpool(community.read_changelog, svc.settings.changelog_path) or {}
    entries = log_data.get("entries") or []
    code = next((e for e in entries if e.get("type") == "code"), None)
    data = {
        "services": services,
        "up": sum(1 for s in services if s["up"] is True),
        "total": sum(1 for s in services if s["up"] is not None),
        "version": (code or {}).get("ref", "")[:12],
        "version_summary": (code or {}).get("summary", ""),
        "last_change": entries[0] if entries else None,
        "checked": int(time.time()),
    }
    _status.update(at=now, data=data)
    return data


# ── the code: version and updates (version.json / update.json from the host's belfry command) ─
def code_info(settings: Any) -> dict[str, Any]:
    """What the belfry runs and whether newer code is out (``belfry version`` / ``belfry apply``
    write version.json), and the last update asked for here (update.json, update.request)."""
    from .setup import read_json, setup_dir

    folder = setup_dir(settings)
    if folder is None:
        return {"available": False}
    return {
        "available": True,
        "version": read_json(folder / "version.json"),
        "update": read_json(folder / "update.json"),
        "requested": (folder / "update.request").is_file(),
    }


def request_update(settings: Any, by: str) -> bool:
    from .setup import setup_dir

    folder = setup_dir(settings)
    if folder is None:
        return False
    tmp = folder / "update.request.tmp"
    tmp.write_text(json.dumps({"by": by, "at": int(time.time())}))
    tmp.replace(folder / "update.request")
    return True


def code_html(info: dict[str, Any], who: dict[str, Any] | None, msg: str, err: str) -> str:
    v, up = info.get("version") or {}, info.get("update") or {}
    if not info.get("available") and not v:
        return '<h2>Code</h2><p class="muted">This belfry does not report its version.</p>'
    running = info.get("requested") or up.get("state") == "running"
    line = (
        f"Version <code>{E(v.get('short', '?'))}</code> ({E(v.get('branch', ''))}, "
        f"{E((v.get('date') or '')[:10])}): {E(v.get('subject', ''))}"
        if v
        else "Version unknown (run <code>belfry version</code> on the server)."
    )
    newer = ""
    if v.get("behind"):
        items = "".join(f"<li>{E(x)}</li>" for x in v.get("newer") or [])
        more = v["behind"] - len(v.get("newer") or [])
        newer = (
            f"<p><strong>{v['behind']} update{'s' if v['behind'] > 1 else ''} available</strong> "
            f"(latest <code>{E(v.get('latest', ''))}</code>):</p><ul>{items}"
            f"{f'<li>and {more} more</li>' if more > 0 else ''}</ul>"
        )
    elif v:
        newer = f'<p class="up">Up to date (checked {E((v.get("checked_at") or "")[:16].replace("T", " "))} UTC).</p>'
    last = ""
    if running:
        last = (
            '<p role="status"><strong>Updating…</strong> The belfry fetches the new code and restarts '
            "its services; this page may stop answering for a few minutes.</p>"
            '<meta http-equiv="refresh" content="20">'
        )
    elif up.get("state") == "ok":
        last = (
            f'<p class="meta">Last update: from <code>{E(up.get("from", ""))}</code> to '
            f"<code>{E(up.get('to', ''))}</code>, {E((up.get('at') or '')[:16].replace('T', ' '))} UTC.</p>"
        )
    elif up.get("state") == "failed":
        last = (
            f'<p class="error">The last update failed ({E((up.get("at") or "")[:16].replace("T", " "))} UTC): '
            f"{E(up.get('message', ''))}</p>"
        )
    button = ""
    if who and who["admin"] and not running and info.get("available"):
        label = "Update now" if v.get("behind") else "Check again and update"
        button = (
            '<form method="post" action="/update"><input type="hidden" name="csrf" '
            f'value="{E(who["csrf"])}"><button class="btn" type="submit">{label}</button></form>'
        )
    note = (f'<p class="up">{E(msg)}</p>' if msg else "") + (
        f'<p class="error">{E(err)}</p>' if err else ""
    )
    return f"<h2>Code</h2>{note}<p>{line}</p>{newer}{last}{button}"


# ── members ─────────────────────────────────────────────────────────────────────────────────
def members(svc: Services) -> list[dict[str, Any]]:
    passes = svc.odoo.search_read(
        "belfry.pass",
        [["state", "=", "active"]],
        ["partner_id", "tier", "date_start", "state"],
        order="id desc",
        limit=2000,
    )
    from . import testers

    ids = sorted({core.m2o_id(p["partner_id"]) for p in passes if p.get("partner_id")})
    fields = ["name", "email", "belfry_member_number"]
    if testers.own(svc):  # the flag exists only in the belfry's own register
        fields.append(testers.FIELD)
    partners = {r["id"]: r for r in svc.odoo.read("res.partner", ids, fields)} if ids else {}
    admins = admin_emails(svc)
    out, seen = [], set()
    for p in passes:
        pid = core.m2o_id(p["partner_id"]) if p.get("partner_id") else None
        if pid is None or pid in seen:
            continue
        seen.add(pid)
        r = partners.get(pid, {})
        email = (r.get("email") or "").lower()
        out.append(
            {
                "partner": pid,
                "pass": p["id"],
                "name": r.get("name") or "",
                "email": email,
                "number": r.get("belfry_member_number") or "",
                "since": str(p.get("date_start") or "")[:10],
                "tier": p.get("tier") or "member",
                "admin": bool(email) and email in admins,
                "tester": bool(r.get(testers.FIELD)),
            }
        )
    return sorted(out, key=lambda m: (not m["admin"], m["name"].lower()))


def add_member(
    svc: Services,
    email: str,
    name: str,
    admin: bool,
    tester: bool = False,
    *,
    by: str = "",
    client: str = "",
) -> str:
    """Add by e-mail (the Add people modal). TESTER: a new person only (testers.add_tester),
    never an admin."""
    from . import adminlog, testers

    email = email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise ValueError("That is not an e-mail address.")
    if tester:
        if admin:
            raise ValueError("A tester can't be an admin.")
        return testers.add_tester(svc, email, name)
    if admin:
        was = email in {e.strip().lower() for e in admin_emails(svc)}
        steward.add_steward(svc, email, name.strip())
        if not was:
            adminlog.record(
                svc,
                made_admin=True,
                actor=by,
                target=adminlog.person_ref(svc, email),
                client=client,
                via="console",
            )
    else:
        steward.steward_pass(svc, email, name.strip())
    _admins["at"] = 0.0
    return email


def set_admin(
    svc: Services, email: str, admin: bool, *, by: str = "", client: str = "", via: str = ""
) -> None:
    from . import adminlog, testers

    email = email.strip()
    was = email.lower() in {e.strip().lower() for e in admin_emails(svc)}
    if admin and testers.own(svc):
        rows = svc.odoo.search_read(
            "res.partner", [["email", "=ilike", email]], [testers.FIELD], limit=5
        )
        if any(r.get(testers.FIELD) for r in rows):
            raise ValueError("A tester can't be an admin.")
    if admin:
        steward.add_steward(svc, email)
    else:
        stewards.remove(svc, email)
    _admins["at"] = 0.0
    if was != bool(admin):
        adminlog.record(
            svc,
            made_admin=bool(admin),
            actor=by,
            target=adminlog.person_ref(svc, email),
            client=client,
            via=via or "console",
        )


def edit_member(
    svc: Services,
    partner: int,
    name: str,
    admin: bool,
    *,
    by: str = "",
    client: str = "",
) -> None:
    row = (svc.odoo.read("res.partner", [partner], ["name", "email"]) or [None])[0]
    if row is None:
        raise ValueError("No such member.")
    if name.strip() and name.strip() != row.get("name"):
        svc.odoo.write("res.partner", [partner], {"name": name.strip()})
    email = (row.get("email") or "").lower()
    if email and admin != (email in admin_emails(svc)):
        from . import testers

        if admin and testers.is_tester(svc, partner):
            raise ValueError("A tester can't be an admin.")
        set_admin(svc, email, admin, by=by, client=client, via="console")


def remove_member(svc: Services, partner: int, *, by: str = "", client: str = "") -> None:
    row = (svc.odoo.read("res.partner", [partner], ["email"]) or [None])[0]
    if row is None:
        raise ValueError("No such member.")
    for p in svc.odoo.search_read(
        "belfry.pass", [["partner_id", "=", partner], ["state", "=", "active"]], ["id"]
    ):
        core.revoke_pass(svc, p["id"], "removed by an admin")
    email = (row.get("email") or "").lower()
    if email and email in admin_emails(svc):
        set_admin(svc, email, False, by=by, client=client, via="console")


def my_devices(svc: Services, partner: int) -> list[dict[str, Any]] | None:
    """The member's sessions in the signer (discovery.py's /api/me/sessions, read server side);
    None when their key is their own (no sessions here), [] when unknown."""
    found = community.member_token(svc, partner)
    if found is None:
        return None
    try:
        from . import appsignin

        return appsignin.with_grants(svc, partner, list(svc.keycast.list_sessions(found[1])))
    except Exception as exc:  # noqa: BLE001 — the page still opens
        log.warning("console: sessions of partner %s unknown: %s", partner, exc)
        return []


def revoke_device(svc: Services, partner: int, bunker: str) -> None:
    import re

    if not re.fullmatch(r"[0-9a-f]{64}", bunker or ""):
        raise ValueError("That device is not known.")
    found = community.member_token(svc, partner)
    if found is None:
        raise ValueError("Your key is your own: sign devices out in your signer.")
    from . import appsignin, devices

    appsignin.session_revoked(svc, partner, bunker)
    with devices.because(devices.YOU):
        svc.keycast.revoke_session(found[1], bunker)


def invite_link(svc: Services, partner: int, kind: str, days: int) -> str:
    """See _invite_link. ``tester``: a member link whose NEW person becomes a tester
    (testers.py); the flag is set on the invite here, never through the API."""
    from . import testers

    if kind != "tester":
        return _invite_link(svc, partner, kind, days)
    if not testers.own(svc):
        raise ValueError("Testers need the belfry's own register.")
    url = _invite_link(svc, partner, "member", days)
    token = url.rstrip("/").rsplit("/", 1)[-1]
    inv = svc.odoo.invite_by_token(token)
    if not inv or not inv.get("id"):
        raise ValueError("The link could not be made. Try again.")
    svc.odoo.write("belfry.invite", [int(inv["id"])], {"member_tester": True})
    return url


def partner_pubkey(svc: Services, partner: int) -> str:
    """The key on PARTNER's active pass ("" when there is none): who they act as."""
    rows = svc.odoo.search_read(
        "belfry.pass",
        [["state", "=", "active"], ["partner_id", "=", partner]],
        ["keycast_pubkey"],
        limit=1,
    )
    return str((rows[0].get("keycast_pubkey") or "") if rows else "")


def _invite_link(svc: Services, partner: int, kind: str, days: int) -> str:
    """A link that brings one person into the belfry, made by PARTNER (an admin) as the chat's
    invite sheet makes it (guests.make_channel_invite, #general): an admin or a member (the
    default role, for good), or a guest of #general for a day, a week or a month. It can be
    opened for a week."""
    from . import guests, roles
    from .holder_invites import holder

    pubkey = partner_pubkey(svc, partner)
    if not pubkey:
        raise ValueError("Your pass has no key yet: sign in to the chat once, then try again.")
    data: dict[str, Any] = {"channel": "general", "people": 1, "link_days": 7}
    if kind == "guest":
        if days not in guests.GUEST_DAYS:
            raise ValueError("A guest comes for a day, a week or a month.")
        data["guest_days"] = days
    elif kind in ("admin", "member"):
        role = roles.ADMIN if kind == "admin" else roles.default_role(svc)
        data.update({"as": "member", "role": role, "membership": "permanent"})
    else:
        raise ValueError("Pick admin, member or guest.")
    return str(guests.make_channel_invite(svc, pubkey, holder(svc, pubkey), data)["url"])


# ── website ─────────────────────────────────────────────────────────────────────────────────
def site_ref(e: dict[str, Any]) -> tuple[str, str, str] | None:
    """(kind, pubkey, d) of the nsite a website proposal names."""
    for t in e.get("tags", []):
        if len(t) > 1 and t[0] == "a":
            parts = t[1].split(":", 2)
            if len(parts) == 3 and parts[0] in ("15128", "35128") and len(parts[1]) == 64:
                return parts[0], parts[1], parts[2]
    return None


def website_data(svc: Services) -> dict[str, Any]:
    belfry = homepage.belfry_pubkey(svc.settings)
    data: dict[str, Any] = {
        "mode": homepage.parse_config(svc.settings).mode,
        "current": None,
        "proposals": [],
        "names": {},
    }
    if not belfry or svc.relay is None:
        return data
    events = community.query(
        svc,
        [
            {"kinds": [homepage.ROOT_KIND], "authors": [belfry], "limit": 1},
            {"kinds": [1], "#t": [WEBSITE_TAG], "#p": [belfry], "limit": 100},
            {"kinds": [SNAPSHOT_KIND], "authors": [belfry], "limit": 1},
        ],
    )
    roots = [e for e in events if e["kind"] == homepage.ROOT_KIND]
    snaps = [e for e in events if e["kind"] == SNAPSHOT_KIND]
    if roots:
        cur = max(roots, key=lambda e: e["created_at"])
        snap = max(snaps, key=lambda e: e["created_at"]) if snaps else None
        data["current"] = {
            "at": cur["created_at"],
            "files": len(homepage.manifest_paths(cur)),
            "note": (snap or {}).get("content", ""),
            "from": next((t[1] for t in cur["tags"] if t[0] == "a"), ""),
        }
    props = [e for e in events if e["kind"] == 1 and site_ref(e)]
    data["proposals"] = sorted(props, key=lambda e: e["created_at"], reverse=True)
    if props:
        data["names"] = community.names_for(svc, [e["pubkey"] for e in props])
        # approved and published (approve_website): the belfry's reply on the proposal
        replies = community.query(
            svc, [{"kinds": [1], "authors": [belfry], "#e": [e["id"] for e in props], "limit": 200}]
        )
        approved: dict[str, dict[str, Any]] = {}
        for r in sorted(replies, key=lambda e: e["created_at"]):
            m = APPROVED_RE.match(r.get("content") or "")
            root = next((t[1] for t in r["tags"] if t[0] == "e" and len(t) > 1), "")
            if m and r["pubkey"] == belfry and root:
                approved[root] = {"by": m.group(1), "at": r["created_at"]}
        data["approved"] = approved
    return data


def approve_website(
    svc: Services, proposal_id: str, approver: str, expect: str = ""
) -> dict[str, Any]:
    """Copy the proposed nsite as the belfry's root site (NIP-5A copying) and snapshot it. EXPECT
    (homepage.aggregate_hash): the files the admin was shown; ValueError when they are others by
    now."""
    key = homepage.belfry_key(svc.settings)
    if key is None or svc.relay is None:
        raise RuntimeError("no belfry key or relay")
    found = community.query(svc, [{"ids": [proposal_id]}])
    prop = next((e for e in found if e["id"] == proposal_id and e["kind"] == 1), None)
    ref = site_ref(prop) if prop else None
    if ref is None:
        raise ValueError("No such website proposal.")
    kind, pubkey, d = ref
    flt: dict[str, Any] = {"kinds": [int(kind)], "authors": [pubkey]}
    if kind == "35128":
        flt["#d"] = [d]
    manifests = [e for e in community.query(svc, [flt]) if e["pubkey"] == pubkey]
    if not manifests:
        raise ValueError("The proposed site's manifest is not on this belfry's relay.")
    src = max(manifests, key=lambda e: e["created_at"])
    paths = homepage.manifest_paths(src)
    if "/index.html" not in paths:
        raise ValueError("The proposed site has no /index.html.")
    if expect and expect != homepage.aggregate_hash(paths):
        raise ValueError("That version changed since this page was opened. Look at it again.")
    # every file onto the belfry's own server first (hash checked), so this version can still be
    # shown and gone back to when its author's servers are gone (docs/website-versions.md)
    from . import website

    lists = community.query(svc, [{"kinds": [homepage.SERVERS_KIND], "authors": [pubkey]}])
    lists = sorted((e for e in lists if e["pubkey"] == pubkey), key=lambda e: e["created_at"])
    servers = [
        t[1]
        for t in [*src["tags"], *(lists[-1]["tags"] if lists else [])]
        if len(t) > 1 and t[0] == "server"
    ]
    try:
        homepage.copy_blobs(svc.settings, paths, servers, website.MAX_FILES, website.MAX_TOTAL)
    except (homepage.HomepageError, httpx.HTTPError) as exc:
        words = str(exc) if isinstance(exc, homepage.HomepageError) else "the file server is down"
        raise ValueError(f"Not published: {words}") from exc
    a = f"{kind}:{pubkey}:{d}"
    origin = next((t for t in src["tags"] if t[0] == "A"), ["A", a])
    keep = [
        t for t in src["tags"] if t and t[0] in ("path", "server", "title", "description", "source")
    ]
    agg = homepage.aggregate_hash(paths)
    now = int(time.time())
    root = sign_event(
        key.secret,
        {
            "kind": homepage.ROOT_KIND,
            "created_at": now,
            "content": "",
            "tags": [*keep, ["x", agg, "aggregate"], ["a", a], origin, ["e", proposal_id]],
        },
    )
    names = community.names_for(svc, [pubkey])
    belfry = root["pubkey"]
    snapshot = sign_event(
        key.secret,
        {
            "kind": SNAPSHOT_KIND,
            "created_at": now,
            "content": f"Website updated: proposed by {names.get(pubkey) or community.UNKNOWN}, approved by {approver}.",
            "tags": [
                *[t for t in keep if t[0] == "path"],
                ["x", agg, "aggregate"],
                ["a", f"{homepage.ROOT_KIND}:{belfry}:"],
                origin,
                ["e", proposal_id],
                ["p", pubkey],
            ],
        },
    )
    sign = lambda e: sign_event(key.secret, e)  # noqa: E731
    svc.relay.publish(root, sign)
    svc.relay.publish(snapshot, sign)
    reply = sign(
        {
            "kind": 1,
            "created_at": now,
            "content": f"Approved by {approver} and published as the website.",
            "tags": [["e", proposal_id, "", "root"], ["p", prop["pubkey"]]],
        }
    )
    svc.relay.publish(reply, sign)
    from . import siteversions

    summary, shots = website.summary_of(prop, svc, d), website.screenshots_of(svc, prop)
    siteversions.record(
        svc,
        snapshot["id"],
        by=approver,
        author=names.get(pubkey) or community.UNKNOWN,
        summary=summary or "",
        shots=shots,
    )
    text, tags = website.folded(
        f"**Website updated** by {approver}",
        summary,
        shots,
        [
            siteversions.told(svc, snapshot["id"]),
            f"{website._files(len(paths))}, the whole site. "
            f"Version by {names.get(pubkey) or community.UNKNOWN}.",
            f"Live: https://{svc.settings.nip05_domain} · Preview: "
            + website.preview_url(svc, pubkey, d if kind == "35128" else ""),
        ],
    )
    website.changelog(svc, text, tags=tags)
    return {"files": len(paths), "manifest": root["id"]}


# ── pages ───────────────────────────────────────────────────────────────────────────────────
STYLE = (
    community.STYLE
    + """<style>
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.tile{border:1px solid var(--border);border-radius:10px;padding:14px;text-decoration:none;color:inherit;display:block}
.tile:hover{border-color:var(--accent)} .big{font-size:1.6rem;font-weight:600}
table{width:100%;border-collapse:collapse;font-size:.92rem} td,th{text-align:left;padding:6px 4px;border-bottom:1px solid var(--border)}
.up{color:var(--accent)} .down{color:var(--accent-2)} form.inline{display:inline}
details summary{cursor:pointer}
</style>"""
)


HOME_STYLE = """<style>
main{max-width:1040px} header.site{display:none}
.bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 20px}
.bar .brand{display:inline-flex;align-items:center;gap:10px;text-decoration:none;color:var(--fg);font:700 1.15rem/1 var(--font-title)}
.bar .brand img{height:28px;width:auto;display:block}
.bar .right{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.who{display:inline-flex;align-items:center;gap:8px;color:var(--fg-muted);font-size:.92rem}
.btn2{display:inline-block;padding:9px 14px;border-radius:10px;border:1px solid var(--border-strong,var(--border));
background:var(--surface);color:var(--fg);text-decoration:none;font-weight:600;font-size:.92rem}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:22px}
.eyebrow{margin:0;font-size:.8rem;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--fg-faint)}
.hero{display:flex;flex-direction:column;gap:14px;max-width:640px;padding:40px 0 32px}
.hero h1{font-size:3rem;line-height:1.05;margin:0}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.apps{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px;margin:0 0 28px}
.app{display:flex;align-items:center;gap:14px;padding:16px;background:var(--surface);border:1px solid var(--border);
border-radius:14px;text-decoration:none;color:var(--fg)} .app:hover{border-color:var(--fg-faint)}
.app .ic{width:44px;height:44px;border-radius:12px;background:var(--surface-deep);display:grid;place-items:center;flex:none;overflow:hidden}
.app .ic img{width:44px;height:44px} .app b{display:block} .app small{color:var(--fg-faint);font-size:.85rem}
.strip{background:var(--surface);border:1px solid var(--border);border-radius:16px;overflow:hidden;margin:0 0 28px}
.strip .head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 20px;border-bottom:1px solid var(--border);flex-wrap:wrap}
.strip h2{margin:0;font-size:1rem}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr))}
.stat{padding:16px 20px;text-decoration:none;color:var(--fg);border-right:1px solid var(--border);display:flex;flex-direction:column;gap:2px}
.stat:last-child{border-right:0} .stat:hover{background:var(--surface-deep)}
.stat .k{font-size:.8rem;color:var(--fg-faint)} .stat b{font-size:1.4rem} .stat .s{font-size:.82rem;color:var(--fg-muted)}
.steps{padding:14px 20px;border-top:1px solid var(--border);background:var(--surface-deep);display:flex;flex-direction:column;gap:10px}
.steps h3{margin:0;font-size:.85rem} .step{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.dot{display:inline-block;width:8px;height:8px;border-radius:99px;background:var(--ok)} .dot.bad{background:var(--accent-2)}
.cols{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}
.cols > *{flex:1 1 300px}
.foot{margin-top:32px;padding-top:16px;border-top:1px solid var(--border);display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:.85rem;color:var(--fg-faint)}
.foot a{color:var(--fg-muted)}
.chip{display:inline-block;padding:5px 10px;border-radius:99px;background:var(--surface-deep);font-size:.85rem}
</style>"""

# ── the frame: a side menu (Xavier, 2026-11-14: "The admin side needs a redesign to be more
# usable on mobile. Make use of a left side menu bar.") ─────────────────────────────────────────
# Wide screens (≥900px): the menu stays on the left. Phones: a top bar with ☰ opens the same menu
# as a drawer. The drawer is a checkbox and labels, so it works without script; a small inline
# script adds Esc, keyboard opening, focus moving in and back, and makes the page behind inert.
# Grouped like the settings design (canvas Settings-Wide): Community, People, Belfry.
ICONS = {
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
    "website": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/>',
    "members": '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M17 11a3 3 0 1 0 0-6M22 21a6 6 0 0 0-4-5.6"/>',
    "agents": '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 4v4M9 13h.01M15 13h.01M9.5 17h5"/>',
    "status": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "tests": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7.5 15h9"/>',
    "monitor": '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    "apps": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "setup": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "plugins": '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>',
    "sales": '<path d="M3 9V6a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v3a3 3 0 0 0 0 6v3a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-3a3 3 0 0 0 0-6zM14 5v14"/>',
    "cards": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v.01M14 20v.01M20 20v.01M17 20h.01M20 17h.01"/>',
    "airtable": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 10v10"/>',
    "close": '<path d="M18 6 6 18M6 6l12 12"/>',
    "fold": '<rect x="3.500" y="4.500" width="17" height="15" rx="2.500"/><path d="M9.500 4.500v15"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
    "signout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
}

# (section, [(path, label, icon, who may see it: "admin" | "member")])
SECTIONS: list[tuple[str, list[tuple[str, str, str, str]]]] = [
    (
        "Community",
        [
            ("/", "Home", "home", "member"),
            ("/website", "Website", "website", "admin"),
            ("/sales", "Sales", "sales", "admin"),
            ("/cards", "Printed cards", "cards", "admin"),
        ],
    ),
    (
        "People",
        [("/members", "Members", "members", "member"), ("/agents", "Agents", "agents", "admin")],
    ),
    (
        "Belfry",
        [
            ("/status", "Status", "status", "member"),
            ("/monitor", "Monitor", "monitor", "member"),
            ("/mail", "Mail", "mail", "admin"),
            ("/tests", "Tests", "tests", "admin"),
            ("/apps", "Apps", "apps", "admin"),
            ("/plugins", "Plugins", "plugins", "admin"),
            ("/setup", "Setup", "setup", "admin"),
        ],
    ),
]


def icon(name: str, size: int = 20) -> str:
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
        f'focusable="false">{ICONS[name]}</svg>'
    )


def menu_items(who: dict[str, Any]) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """The sections and pages this person may open: admins everything, members Home, Members,
    Status and Monitor (the pages they could open before, behind the Manage row)."""
    from . import features

    on = features.cached()
    out = []
    for section, items in SECTIONS:
        mine = [
            (h, t, i)
            for h, t, i, need in items
            # Plugins: the admins', and every member's once a plugin of their own (Airtable) is on
            if (need == "member" or who.get("admin") or (h == "/plugins" and "airtable" in on))
            and (i not in features.FEATURES or i in on)
        ]
        if mine:
            out.append((section, mine))
    return out


def initial(name: str) -> str:
    return (name.strip()[:1] or "?").upper()


def brand_mark() -> tuple[str, str]:
    """(logo URL, name): the branding's uploaded logo wins over the theme's mark (which is drawn
    in the branding's colours, theme.mark_svg)."""
    from . import branding, theme

    t = theme.current()
    logo = branding.cached().get("logo") or t.logo
    return logo, t.name


def logo_img(alt: str = "", cls: str = "") -> str:
    """The belfry's logo; an uploaded one that does not load (another host blocked, gone) falls
    back to the theme's mark."""
    from . import theme

    logo, _name = brand_mark()
    mark = theme.current().logo
    fallback = (
        f" onerror=\"this.onerror=null;this.src='{E(mark)}'\""
        if logo != mark and "'" not in mark
        else ""
    )
    klass = f' class="{cls}"' if cls else ""
    return f'<img{klass} src="{E(logo)}" alt="{E(alt)}"{fallback}>'


def topbar(who: dict[str, Any] | None) -> str:
    """The bar for visitors (not signed in): the belfry's name and Sign in; no menu."""
    from . import theme

    t = theme.current()
    logo, name = brand_mark()
    brand = (
        logo_img(name)
        if t.logo_is_wordmark and logo == t.logo
        else f"{logo_img()}<span>{E(name)}</span>"
    )
    if who:
        right = '<a href="/logout" class="who">Sign out</a>'
    else:
        right = '<a class="btn" href="/login">Sign in</a>'
    return f'<div class="bar"><a class="brand" href="/">{brand}</a><span class="right">{right}</span></div>'


def side_menu(current: str, who: dict[str, Any]) -> str:
    _logo, name = brand_mark()
    groups = ""
    for section, items in menu_items(who):
        links = ""
        for h, t, i in items:
            on = ' aria-current="page"' if h == current else ""
            badge = ""
            if h == "/agents" and int(who.get("agents_waiting") or 0):
                n = int(who["agents_waiting"])
                badge = f'<span class="badge" aria-label="{n} waiting">{n}</span>'
            links += f'<a href="{h}"{on}>{icon(i)}<span class="lbl">{t}</span>{badge}</a>'
        groups += f'<p class="sec">{section}</p>{links}'
    role = "Admin · " if who.get("admin") else ""
    return f"""<aside class="side" id="side" aria-label="Menu">
<div class="side-top"><button type="button" class="icon-btn fold" aria-label="Fold the menu" hidden>{icon("fold")}</button><a class="side-brand" href="/">{logo_img()}<span>{E(name)}</span></a>
<label for="nav-open" class="icon-btn close" aria-label="Close the menu" tabindex="0" role="button">{icon("close")}</label></div>
<nav class="side-nav" aria-label="Manage">{groups}</nav>
<a class="side-me" href="/profile"{' aria-current="page"' if current == "/profile" else ""} aria-label="Your profile"><span class="av" aria-hidden="true">{E(initial(who.get("name", "")))}</span>
<span class="me-name"><b>{E(who.get("name", ""))}</b><small title="{E(who.get("email", ""))}">{role}{E(who.get("email", ""))}</small></span></a>
</aside>"""


SHELL_STYLE = """<style>
main{max-width:none;padding:0;margin:0} header.site{display:none}
input,select,textarea{font-size:16px}
.shell{min-height:100vh;min-height:100dvh}
.nav-toggle{position:fixed;opacity:0;pointer-events:none;width:1px;height:1px;left:-99px}
.side{background:var(--surface);border-right:1px solid var(--border);display:flex;flex-direction:column;
gap:2px;padding:20px 16px 12px;box-sizing:border-box}
.side-top{display:flex;align-items:center;gap:8px;padding:0 6px 14px}
.side-brand{display:flex;align-items:center;gap:10px;flex:1;min-width:0;text-decoration:none;color:var(--fg);
font:700 1.05rem/1.2 var(--font-title)}
.side-brand img{width:32px;height:32px;object-fit:contain;border-radius:8px;flex:none}
.side-brand span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.side-nav{display:flex;flex-direction:column;gap:2px;flex:1}
.side .sec{margin:0;padding:14px 10px 4px;font-size:.75rem;font-weight:600;letter-spacing:.04em;
text-transform:uppercase;color:var(--fg-faint)}
.side .sec:first-child{padding-top:4px}
.side-nav a{display:flex;align-items:center;gap:12px;padding:9px 10px;border-radius:8px;text-decoration:none;
color:var(--fg-muted);font-size:.95rem;min-height:24px}
.side-nav a:hover{background:var(--surface-deep);color:var(--fg)}
.side-nav a[aria-current=page]{background:var(--surface-deep);color:var(--fg);font-weight:600;
box-shadow:inset 3px 0 0 var(--accent)}
.side-nav .lbl{flex:1}
.badge{font-size:.75rem;font-weight:600;color:#fff;background:var(--accent-2,#b91c1c);border-radius:99px;
padding:1px 7px;line-height:1.4}
.side-me{display:flex;align-items:center;gap:10px;padding:12px 6px 8px;margin-top:12px;border-top:1px solid var(--border);
text-decoration:none;color:var(--fg);border-radius:0 0 8px 8px}
.side-me:hover,.side-me[aria-current=page]{background:var(--surface-deep)}
.side-me .me-name{flex:1;min-width:0;display:flex;flex-direction:column;line-height:1.25}
.side-me b{font-size:.92rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.side-me small{font-size:.8rem;color:var(--fg-faint);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.av{width:32px;height:32px;border-radius:99px;background:var(--surface-deep);border:1px solid var(--border);
display:inline-grid;place-items:center;font-weight:600;color:var(--fg);flex:none}
.icon-btn{width:40px;height:40px;display:inline-grid;place-items:center;border-radius:10px;color:var(--fg-muted);
cursor:pointer;flex:none;text-decoration:none}
.icon-btn:hover{background:var(--surface-deep);color:var(--fg)}
.icon-btn:focus-visible,.side-nav a:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
button.icon-btn{border:0;background:none;padding:0;margin:0;font:inherit;box-shadow:none;-webkit-appearance:none;appearance:none}
dialog .icon-btn{width:44px;height:44px;border-radius:99px;color:var(--fg-muted)}
dialog .icon-btn:hover,dialog .icon-btn:focus-visible{background:var(--surface-deep);color:var(--fg)}
dialog .icon-btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.mbar{display:none}
.content{min-width:0;display:flex;flex-direction:column}
.page{flex:1;width:100%;max-width:1040px;box-sizing:border-box;margin:0 auto;padding:32px 32px 24px}
.content > footer{max-width:1040px;width:100%;box-sizing:border-box;margin:0 auto;padding:0 32px 32px}
.tscroll{max-width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch}
.tscroll table{min-width:520px} .ph-only{display:none}
@media (max-width:640px){
.tscroll table.list{min-width:0} table.list tr:first-child:has(th){display:none}
table.list,table.list tbody,table.list tr,table.list td{display:block;width:auto}
table.list tr{border-bottom:1px solid var(--border);padding:10px 0}
table.list td{border:0;padding:2px 0} table.list td:empty{display:none} .ph-only{display:inline}
}
.panel{overflow-wrap:anywhere}
@media (min-width:900px){
.shell{display:grid;grid-template-columns:260px minmax(0,1fr)}
.shell.anon{display:block}
.side{position:sticky;top:0;height:100vh;height:100dvh;overflow-y:auto}
.side .close,.shade{display:none}
}
@media (max-width:899.98px){
.mbar{display:flex;align-items:center;gap:6px;position:sticky;top:0;z-index:20;padding:8px 10px;
background:var(--bg);border-bottom:1px solid var(--border)}
.mbar b{flex:1;min-width:0;font-size:1.05rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mbar .mlogo{width:28px;height:28px;object-fit:contain;border-radius:6px}
.side{position:fixed;z-index:40;top:0;bottom:0;left:0;width:min(300px,86vw);overflow-y:auto;
padding:16px 16px calc(12px + env(safe-area-inset-bottom)) calc(16px + env(safe-area-inset-left));
transform:translateX(-102%);transition:transform .25s cubic-bezier(.2,0,0,1),visibility 0s .25s;visibility:hidden;
box-shadow:0 0 40px rgba(0,0,0,.25)}
.shade{position:fixed;inset:0;z-index:30;background:rgba(0,0,0,.45);opacity:0;pointer-events:none;
transition:opacity .2s}
.nav-toggle:checked ~ .side{transform:none;visibility:visible;transition:transform .25s cubic-bezier(.2,0,0,1)}
.nav-toggle:checked ~ .shade{opacity:1;pointer-events:auto}
body:has(.nav-toggle:checked){overflow:hidden}
.page{padding:20px 16px 16px} .content > footer{padding:0 16px 24px}
.panel{padding:18px 16px;border-radius:12px}
.hero{padding:16px 0 20px} .hero h1{font-size:2.2rem}
.stats{grid-template-columns:1fr 1fr} .stat{border-right:0;border-bottom:1px solid var(--border);padding:14px 16px}
.stat:nth-child(odd){border-right:1px solid var(--border)} .stat b{font-size:1.2rem}
.strip .head{padding:12px 16px} .steps{padding:12px 16px}
}
@media (prefers-reduced-motion:reduce){.side,.shade{transition:none!important}}
</style>"""

# the drawer without script is the checkbox; this adds Esc, Enter/Space on the labels, focus into
# the menu and back to ☰, and keeps the page behind out of reach while it is open
SHELL_SCRIPT = """<script>
(function(){var t=document.getElementById('nav-open');if(!t)return;
var side=document.getElementById('side'),content=document.querySelector('.content'),
btn=document.querySelector('.mbar .menu-btn');
function sync(move){var open=t.checked&&getComputedStyle(side).position==='fixed';
if(btn)btn.setAttribute('aria-expanded',open?'true':'false');
if(content){if(open)content.setAttribute('inert','');else content.removeAttribute('inert');}
if(open&&move){var f=side.querySelector('[aria-current=page]')||side.querySelector('a');if(f)f.focus();}}
t.addEventListener('change',function(){sync(true);if(!t.checked&&btn)btn.focus();});
document.querySelectorAll('label[for=nav-open][role=button]').forEach(function(l){
l.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();l.click();}});});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&t.checked){t.checked=false;
t.dispatchEvent(new Event('change'));}});
window.addEventListener('pageshow',function(e){if(e.persisted&&t.checked){t.checked=false;sync();}});
sync();
})();
</script>"""


def _scroll_tables(body: str) -> str:
    """Wide tables scroll inside their own box, never the page (375px phones)."""
    return body.replace("<table", '<div class="tscroll"><table').replace(
        "</table>", "</table></div>"
    )


def frame(
    title: str,
    current: str,
    who: dict[str, Any] | None,
    body: str,
    panels: bool = False,
    layout: str = "",
) -> str:
    """A console page. Signed-in people get the side menu (a drawer on phones); visitors the bar
    with Sign in. Fixed text, the settings and the viewer only: nothing from the URL. PANELS: the
    page draws its own panels (cardsconsole.py), so it is not put inside one. LAYOUT ``cols``:
    a list column and the column opened to its right (consoleui.cols), over the drawing."""
    from . import consoleui, theme
    from .claim import TEST_NOTICE

    inner = (
        body
        if current == "/" or panels or layout == "cols"
        else f'<div class="panel">{_scroll_tables(body)}</div>'
    )
    page_cls = "page"
    if layout == "cols":
        page_cls = "page kcols" + (" open" if 'class="rcol"' in body else "")
    elif panels and 'class="lscroll"' in body:
        page_cls = "page klist"  # its header stays, the rest scrolls (UI-96, UI-105)
    style = STYLE + HOME_STYLE + SHELL_STYLE + consoleui.STYLE + consoleui.brand_style()
    t = theme.current()
    links = "".join(f'<a href="{E(h)}">{E(text)}</a>' for h, text in t.links)
    # the console has no footer on a belfry of its own; a community's theme folder may bring one
    foot = (
        f"<footer>{theme.footer_html(t.footer)}<nav>{links}</nav></footer>"
        if t.custom
        else ""
    )
    if who is None:
        page_ = f'<div class="shell anon"><div class="content"><div class="page">{topbar(None)}{inner}</div>{foot}</div></div>'
        return theme.frame(title, style + page_, TEST_NOTICE, bare=True)
    shown = title if current != "/" else "Home"
    page_ = f"""<div class="shell">
<input type="checkbox" id="nav-open" class="nav-toggle" tabindex="-1" aria-hidden="true">
<label for="nav-open" class="shade" aria-hidden="true"></label>
{side_menu(current, who)}
<div class="content">
<header class="mbar"><label for="nav-open" class="icon-btn menu-btn" role="button" tabindex="0"
aria-label="Open the menu" aria-controls="side" aria-expanded="false">{icon("menu")}</label>
{logo_img(cls="mlogo")}<b>{E(shown)}</b></header>
<div class="{page_cls}">{inner}</div>{"" if layout == "cols" else foot}</div></div>{SHELL_SCRIPT}{consoleui.SCRIPT}
<link rel="stylesheet" href="/static/panes.css"><script src="/static/panes.js"></script>"""
    return theme.frame(title, style + page_, TEST_NOTICE, bare=True)


def mail_state(s: Any) -> tuple[str, str]:
    from . import mailer

    host = (getattr(s, "smtp_host", "") or "").strip().lower()
    name = {"smtp.lettermint.co": "Lettermint", "smtp.resend.com": "Resend"}.get(host)
    if not mailer.ready(s):
        return "", "Not set up: nobody can sign in"
    return (name or host), mailer.from_address(s)


def _utc(at: Any) -> str:
    """A kept row's time, always in UTC (what is stored is seconds since the epoch)."""
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(int(at or 0)))
    except (TypeError, ValueError, OverflowError):
        return ""


MAIL_SCRIPT = """<script>
(function(){
var body=document.getElementById('mail-rows'),btn=document.getElementById('mail-refresh'),
src=document.getElementById('mail-data');
if(!body||!btn||!src)return;
function cell(tr,text,cls){var td=document.createElement('td');if(cls)td.className=cls;
td.textContent=text==null?'':String(text);tr.appendChild(td);return td;}
function when(at){var d=new Date(Number(at)*1000);
return isNaN(d)?'':d.toISOString().slice(0,19).replace('T',' ')+' UTC';}
function show(rows){
body.replaceChildren();
if(!rows.length){var tr=document.createElement('tr'),td=cell(tr,'Nothing matches these filters.','muted');
td.colSpan=6;body.appendChild(tr);return;}
rows.forEach(function(r){var tr=document.createElement('tr');
cell(tr,when(r.at),'meta');cell(tr,r.recipient);cell(tr,r.kind);cell(tr,r.provider);
cell(tr,r.state);
var answer=r.reply||r.error||'';
if(r.delivery)answer+=(answer?' · ':'')+'Delivery: '+r.delivery;
cell(tr,answer);body.appendChild(tr);});}
btn.addEventListener('click',function(){btn.disabled=true;
fetch(src.getAttribute('data-url')+(location.search||''),{credentials:'same-origin',cache:'no-store'})
.then(function(r){return r.ok?r.json():null}).then(function(d){if(d)show(d.entries||[]);})
.finally(function(){btn.disabled=false;});});
})();
</script>"""


def mail_html(rows: list[dict[str, Any]], filtered: bool) -> str:
    """SRV-70: what the belfry sent, newest first. The provider's answer is set as text (here
    escaped, and by MAIL_SCRIPT with textContent), never as markup."""
    marks = {"accepted": "ok", "refused": "bad", "unreachable": "wait"}
    trs = []
    for r in rows:
        answer = str(r.get("reply") or r.get("error") or "")
        delivery = (
            f'<small class="muted">Delivery: {E(str(r["delivery"]))}</small>'
            if r.get("delivery")
            else ""
        )
        state = str(r.get("state") or "")
        trs.append(
            f'<tr><td class="meta">{E(_utc(r.get("at")))}</td>'
            f'<td>{E(str(r.get("recipient") or ""))}</td>'
            f'<td>{E(str(r.get("kind") or ""))}</td>'
            f'<td>{E(str(r.get("provider") or ""))}</td>'
            f"<td>{consoleui.chip(state, marks.get(state, ''))}</td>"
            f"<td>{E(answer)}{delivery}</td></tr>"
        )
    empty = "Nothing matches these filters." if filtered else "No mail has been sent yet."
    body_rows = "".join(trs) or f'<tr><td colspan="6" class="muted">{empty}</td></tr>'
    table = (
        '<div class="tscroll"><table class="list"><thead><tr><th>Time (UTC)</th>'
        "<th>Recipient</th><th>Kind</th><th>Provider</th><th>State</th>"
        "<th>Provider's answer</th></tr></thead>"
        f'<tbody id="mail-rows">{body_rows}</tbody></table></div>'
    )
    note = (
        '<p class="muted">Showing only what matches your filters. '
        '<a href="/mail">Clear</a></p>'
        if filtered
        else ""
    )
    form = """<form method="get" action="/mail" class="mail-filter">
<div class="row">
<label class="fl" for="mail-to">Recipient</label>
<input id="mail-to" type="search" name="recipient" placeholder="someone@example.org" autocomplete="off">
<label class="fl" for="mail-kind">Kind</label>
<input id="mail-kind" type="search" name="kind" placeholder="code, system, digest" autocomplete="off">
<label class="fl" for="mail-state">State</label>
<select id="mail-state" name="state"><option value="">Any state</option>
<option value="accepted">Accepted</option><option value="refused">Refused</option>
<option value="unreachable">Unreachable</option></select>
</div>
<div class="row" style="margin-top:12px"><button class="btn small" type="submit">Filter</button>
<a class="btn2" href="/mail">Clear</a>
<button class="btn2" type="button" id="mail-refresh">Refresh</button></div></form>"""
    data = '<span id="mail-data" data-url="/mail.json" hidden></span>'
    # UI-96, UI-105: the title, the lead and the filters stay; only the list scrolls
    return (
        '<div><div class="khead"><h1>Mail</h1>'
        '<p class="muted">Every mail the belfry sent, with what its provider answered. '
        "Kept a month, at most 500 rows; never a subject, a body, a code or a link. "
        "Accepted means the provider took it, not that it was delivered.</p>"
        f'{form}{note}</div><div class="lscroll">{table}</div></div>{data}{MAIL_SCRIPT}'
    )


def app_tiles(svc: Services) -> str:
    from . import appshome

    tiles = ""
    for a in appshome.installed(svc.settings.apps_dir):
        src = appshome.icon_url(svc.settings, a)
        icon = f'<img src="{E(src)}" alt="">' if src else f"<b>{E(a['title'][:1])}</b>"
        tiles += (
            f'<a class="app" href="{E(appshome.app_url(svc.settings, a["name"]))}"><span class="ic">{icon}</span>'
            f"<span><b>{E(a['title'])}</b><small>{E(a['about'])}</small></span></a>"
        )
    pass_url = svc.settings.public_url.rstrip("/")
    # the pass page belongs to the first deployment's set-up; a belfry on its own signer has none
    if not stewards.own_mode(svc.settings):
        tiles += (
            f'<a class="app" href="{E(pass_url)}/me"><span class="ic"><b>✓</b></span>'
            "<span><b>Your pass</b><small>Your membership, invites and devices</small></span></a>"
        )
    return f'<section class="apps" aria-label="Apps">{tiles}</section>'


def overview_html(
    svc: Services,
    status: dict[str, Any],
    mem: list[dict[str, Any]] | None,
    counts: dict[str, int],
    site: dict[str, Any],
    who: dict[str, Any] | None,
    code: dict[str, Any] | None = None,
    no_admin: bool = False,
    agents_waiting: int = 0,
) -> str:
    s = svc.settings
    name = s.community_name or "This community"
    healthy = status["up"] == status["total"]
    foot = (
        f'<div class="foot"><span><span class="dot{"" if healthy else " bad"}"></span> '
        + (
            "All services working"
            if healthy
            else f"{status['up']} of {status['total']} services answering"
        )
        + ' · <a href="/status">status</a></span></div>'
    )
    if who is None and no_admin:
        body = f"""<section class="hero"><p class="eyebrow">A new belfry</p>
<h1>{E(name)}</h1>
<p class="muted" style="margin:0">This belfry has no admin yet. The first person to open the setup
becomes its admin, then invites the others.</p>
<div class="row"><a class="btn" href="/setup">Set up this belfry</a></div></section>
<div class="panel"><h2 style="margin:0 0 8px;font-size:1rem">Or let your agent help</h2>
<p class="muted" style="margin:0">An agent can ask to join now and set up the channels once you
let it in: give it <a href="/agents.md">{E(console_url(s))}/agents.md</a>.</p></div>
{foot}"""
        return frame(name, "/", None, body)
    if who is None:
        from . import appshome

        chips = "".join(
            f'<span class="chip">{E(a["title"])}</span>' for a in appshome.installed(s.apps_dir)
        )
        pass_chip = "" if stewards.own_mode(s) else '<span class="chip">Your pass</span>'
        body = f"""<section class="hero"><p class="eyebrow">A community on its own server</p>
<h1>{E(name)}</h1>
<div class="row"><a class="btn" href="/login">Sign in with your e-mail</a></div>
<p class="muted" style="margin:0;font-size:.9rem">No password: we send you a 6-digit code.</p></section>
<div class="cols"><div class="panel"><h2 style="margin:0 0 8px;font-size:1rem">Inside, for members</h2>
<p class="muted" style="margin:0 0 12px">Everything is kept on {E(name)}'s own server, and your account is yours to take with you.</p>
<div class="row">{chips or '<span class="chip">Chat</span>'}{pass_chip}</div></div>
<div class="panel"><h2 style="margin:0 0 8px;font-size:1rem">How to join</h2>
<p class="muted" style="margin:0">Members invite new members: ask someone you know in {E(name)} for an invite link.</p></div></div>
{foot}"""
        return frame(name, "/", None, body)

    first = who["name"].split()[0] if who["name"].strip() else ""
    admin = ""
    if who["admin"]:
        prov, sender = mail_state(s)
        current = site.get("current")
        v = (code or {}).get("version") or {}
        behind = int(v.get("behind") or 0)
        ver = (
            f"{behind} update{'s' if behind > 1 else ''}"
            if behind
            else ("Up to date" if v else "Unknown")
        )
        steps = []
        if not prov:
            steps.append(("Set up e-mail: nobody can sign in until it works.", "/setup", "Set up"))
        if counts["members"] <= 1:
            steps.append(
                (f"Invite your first members: {E(name)} has only you.", "/members", "Invite people")
            )
        if not current and site.get("mode") == "nsite":
            steps.append(
                ("Publish a website: the homepage is a placeholder.", "/website", "Website")
            )
        if agents_waiting:
            steps.append(
                (
                    f"{agents_waiting} agent{'s' if agents_waiting > 1 else ''} asking to join.",
                    "/agents",
                    "Review",
                )
            )
        if behind:
            steps.append(
                (f"A newer version of Belfry is out ({behind} changes).", "/status", "Update")
            )
        steps_html = (
            '<div class="steps"><h3>Next steps</h3>'
            + "".join(
                f'<div class="step"><span>{t}</span><a class="btn" href="{h}">{E(label)}</a></div>'
                for t, h, label in steps
            )
            + "</div>"
            if steps
            else ""
        )
        n = counts["members"]
        admin = f"""<section class="strip" aria-label="Your belfry"><div class="head"><h2>Your belfry</h2>
<span><span class="dot{"" if healthy else " bad"}"></span> {"All" if healthy else status["up"]} of {status["total"]} services working</span></div>
<div class="stats">
<a class="stat" href="/members"><span class="k">Members</span><b>{n}</b><span class="s">{counts["admins"]} admin{"" if counts["admins"] == 1 else "s"}</span></a>
<a class="stat" href="/setup#mail"><span class="k">E-mail</span><b>{"Working" if prov else "Not set"}</b><span class="s">{E(prov + " · " + sender if prov else sender)}</span></a>
<a class="stat" href="/website"><span class="k">Website</span><b>{"Live" if current else "Placeholder"}</b><span class="s">{E("Published " + community.when(current["at"]) if current else "Nothing published yet")}</span></a>
<a class="stat" href="/status"><span class="k">Version</span><b>{E(ver)}</b><span class="s">{E(v.get("short", status.get("version") or "?"))}{E(" · " + (v.get("date") or "")[:10]) if v.get("date") else ""}</span></a>
</div>{steps_html}</section>"""
    me = next((m for m in mem or [] if m["partner"] == who["partner"]), None)
    since = f"Member since {me['since']}" if me and me.get("since") else "Member"
    num = f" · number {me['number']}" if me and me.get("number") else ""
    pass_links = (
        ""
        if stewards.own_mode(s)
        else f'<div class="row" style="gap:16px"><a href="{E(s.public_url)}/me">Invite someone</a>'
        f'<a href="{E(s.public_url)}/me">Your pass and devices</a></div>'
    )
    you = f"""<div class="panel"><h2 style="margin:0 0 8px;font-size:1rem">You</h2>
<p class="muted" style="margin:0 0 10px;font-size:.92rem">{E(since + num)} · {E(who["email"])}</p>
{pass_links}</div>"""
    others = ""
    if mem is not None and len(mem) > 1:
        names = ", ".join(E(m["name"]) for m in mem[:12]) + ("…" if len(mem) > 12 else "")
        others = f"""<div class="panel"><h2 style="margin:0 0 8px;font-size:1rem">{len(mem)} members</h2>
<p class="muted" style="margin:0 0 10px;font-size:.92rem">{names}</p><a href="/members">Everyone</a></div>"""
    body = f"""<h1 style="font-size:1.9rem;margin:8px 0 24px">Welcome{", " + E(first) if first else ""}</h1>
{admin}{app_tiles(svc)}<div class="cols">{you}{others}</div>{foot}"""
    return frame(name, "/", who, body)


def status_html(status: dict[str, Any], who: dict[str, Any] | None, code: str = "") -> str:
    def state(up: Any) -> tuple[str, str]:
        return ("meta", "not checked") if up is None else (("up", "up") if up else ("down", "down"))

    rows = "".join(
        f'<tr><td>{E(x["name"])}</td><td class="{state(x["up"])[0]}">{state(x["up"])[1]}</td>'
        f'<td class="meta">{str(x["ms"]) + " ms · " if x["ms"] else ""}{E(x["detail"])}</td></tr>'
        for x in status["services"]
    )
    last = status.get("last_change") or {}
    return frame(
        "Status",
        "/status",
        who,
        f"""<h1>Status</h1><p class="muted">{status["up"]} of {status["total"]} services answer, checked from inside the belfry at
{community.when(status["checked"])}.</p>
<table><tr><th>Service</th><th>State</th><th>Answer</th></tr>{rows}</table>
{code}
<p class="meta">Last change: {E(last.get("summary", "—"))} · started by {E(", ".join(last.get("by") or []) or "—")}.
All changes: <a href="/changelog">changelog</a>. Machine-readable: <a href="/status.json">status.json</a>.</p>""",
    )


def _ago(value: Any) -> str:
    """A signer timestamp (ISO text or seconds) as a date, or ""."""
    import datetime as dt

    try:
        if isinstance(value, int | float):
            t = dt.datetime.fromtimestamp(float(value), dt.UTC)
        else:
            t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t.strftime("%-d %b %Y")
    except (TypeError, ValueError, OverflowError):
        return ""


def profile_html(
    who: dict[str, Any], devices: list[dict[str, Any]] | None, msg: str, err: str
) -> str:
    """My profile (Xavier, 2026-11-17: the name at the bottom left opens it): my name to edit,
    my devices behind a menu (the signer's sessions, as the chat's /api/me/sessions lists them,
    each with Sign out) and, last, a red Log out."""
    csrf = E(who["csrf"])
    note = (f'<p class="ok">{E(msg)}</p>' if msg else "") + (
        f'<p class="bad">{E(err)}</p>' if err else ""
    )
    if devices is None:
        listing = '<p class="meta">Your key is your own: your devices are in your own signer.</p>'
        count = ""
    elif not devices:
        listing = '<p class="meta">No device is signed in.</p>'
        count = " · 0"
    else:
        rows = ""
        for d in devices:
            seen = _ago(d.get("last_activity") or d.get("created_at"))
            rows += f"""<li><span class="dv"><b>{E(d.get("application_name") or "An app")}</b>
<small>{E(d.get("redirect_origin") or "")}{" · last used " + E(seen) if seen else ""}</small></span>
<form method="post" action="/profile/devices/revoke"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="bunker" value="{E(d.get("bunker_pubkey") or "")}"><button type="submit" class="btn ghost small">Sign out</button></form></li>"""
        listing = f'<ul class="devices">{rows}</ul>'
        count = f" · {len(devices)}"
    role = "Admin" if who.get("admin") else "Member"
    return frame(
        "Profile",
        "/profile",
        who,
        f"""<style>
.prof-head{{display:flex;align-items:center;gap:14px;margin-bottom:8px}}
.prof-head .av{{width:56px;height:56px;font-size:1.4rem}}
.prof-head h1{{margin:0}}
details.menu{{border:1px solid var(--border);border-radius:10px;margin:18px 0}}
details.menu>summary{{padding:12px 14px;cursor:pointer;font-weight:600;list-style:none;display:flex;justify-content:space-between}}
details.menu>summary::after{{content:"›";transition:transform .15s}}
details.menu[open]>summary::after{{transform:rotate(90deg)}}
details.menu>div{{padding:0 14px 12px}}
ul.devices{{list-style:none;margin:0;padding:0}}
ul.devices li{{display:flex;align-items:center;gap:10px;padding:10px 0;border-top:1px solid var(--border)}}
ul.devices .dv{{flex:1;min-width:0;display:flex;flex-direction:column}}
ul.devices small{{color:var(--fg-faint);overflow-wrap:anywhere}}
a.logout{{display:inline-block;margin-top:28px;color:#c62828;font-weight:600}}
</style>
<div class="prof-head"><span class="av" aria-hidden="true">{E(initial(who.get("name", "")))}</span>
<div><h1>{E(who.get("name", "") or "Your profile")}</h1><p class="muted" style="margin:2px 0 0">{role} · {E(who.get("email", ""))}</p></div></div>{note}
<form method="post" action="/profile"><input type="hidden" name="csrf" value="{csrf}">
<p><label>Name<br><input type="text" name="name" value="{E(who.get("name", ""))}" required maxlength="80"></label></p>
<p><button class="btn" type="submit">Save</button></p></form>
<details class="menu"><summary>Devices{count}</summary><div>
<p class="meta">Where you are signed in. Signing a device out ends its session at once.</p>{listing}</div></details>
<a class="logout" href="/logout">Log out</a>""",
    )


TESTER_WHY = (
    "A tester is for trying payments. What a tester buys goes through Stripe's test mode and "
    "your test Odoo, with test cards and no real money. Make a separate person for this: it "
    "can't be given to someone who is already a member."
)

MEMBERS_STYLE = """<style>
.mb-who{display:flex;align-items:center;gap:14px;margin:0 0 8px}
.mb-who .ltile{width:56px;height:56px;font-size:22px}
.mb-who b{display:block;font-size:20px;font-weight:700}
.mb-who small{display:block;font-size:15px;color:var(--k-mut)}
.mb-pass{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:11px 14px;border:1px solid var(--k-fb);
border-radius:10px;background:var(--k-field);font-size:16px}
.mb-leave{display:flex;align-items:center;justify-content:space-between;gap:16px}
.mb-leave b{display:block;font-size:15px}.mb-leave small{display:block;font-size:13px;color:var(--k-mut);margin-top:2px}
.mb-leave form{margin:0}
.mb-link .guest-days,.mb-link .tester-why,.mb-add .tester-why,.mb-add .role-admin{display:none}
.mb-link:has(input[value=guest]:checked) .guest-days,.mb-link:has(input[value=tester]:checked) .tester-why,
.mb-add:has(input[value=tester]:checked) .tester-why,.mb-add:has(input[value=admin]:checked) .role-admin{display:block}
.mb-link .link-out{display:flex;gap:8px;margin-top:12px}.mb-link .link-out[hidden]{display:none}
.mb-link .link-out input{flex:1;min-width:0}
.choice.two{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.choice.two .opt-card{padding:11px 14px}.choice.two .opt-card:has(input:checked){padding:10px 13px}
</style>"""

MEMBERS_SCRIPT = """<script>
(function(){var f=document.getElementById('link-form');if(!f)return;
var out=f.querySelector('.link-out'),inp=out.querySelector('input'),err=f.querySelector('.link-err'),
btn=f.querySelector('button[type=submit]');
f.addEventListener('change',function(){out.hidden=true;});
f.addEventListener('submit',function(e){e.preventDefault();if(btn.disabled)return;btn.disabled=true;
var t=btn.textContent;btn.textContent='Making the link\\u2026';err.hidden=true;
fetch(f.action,{method:'POST',body:new FormData(f),headers:{'Accept':'application/json'}})
.then(function(r){return r.json().catch(function(){return {};});})
.then(function(j){if(j.url){inp.value=j.url;out.hidden=false;inp.select();}
else{err.querySelector('span').textContent=j.message||'The link could not be made. Try again.';err.hidden=false;}})
.catch(function(){err.querySelector('span').textContent='No connection. Try again.';err.hidden=false;})
.finally(function(){btn.disabled=false;btn.textContent=t;});});
document.getElementById('link-copy').addEventListener('click',function(){var b=this;
navigator.clipboard.writeText(inp.value).then(function(){b.textContent='Copied';setTimeout(function(){b.textContent='Copy';},1500);});});
})();
document.querySelectorAll('form[data-confirm]').forEach(function(f){f.addEventListener('submit',function(e){
if(!confirm(f.getAttribute('data-confirm'))){e.preventDefault();e.stopImmediatePropagation();}},true);});
</script>"""

ROLE_TEXT = {
    "member": ("Member", "Reads and writes in the community"),
    "admin": ("Steward", "Runs the belfry: members, agents, setup"),
    "guest": ("Guest", "One channel, for a day, a week or a month"),
    "tester": ("Tester", "Buys with test cards; no real money"),
}


def _month(day: str, year: bool = False) -> str:
    try:
        t = time.strptime((day or "")[:10], "%Y-%m-%d")
    except ValueError:
        return ""
    return time.strftime("%-d %b %Y" if year else "%b", t)


def _role_cards(name: str, picked: str, keys: tuple[str, ...], disabled: bool = False, cls: str = "") -> str:
    cards = "".join(
        f'<label class="opt-card"><input type="radio" name="{name}" value="{"1" if k == "admin" and name == "admin" else k}"'
        f'{" checked" if k == picked else ""}{" disabled" if disabled else ""}><span class="dot"></span>'
        f"<span><b>{ROLE_TEXT[k][0]}</b><small>{ROLE_TEXT[k][1]}</small></span></label>"
        for k in keys
    )
    return f'<div class="choice{" " + cls if cls else ""}" role="radiogroup">{cards}</div>'


def member_column(m: dict[str, Any], who: dict[str, Any], community: str) -> str:
    """One member, for admins (board console_new-members): the role, the pass, remove."""
    csrf = E(who["csrf"])
    me_row = m["partner"] == who["partner"]
    pid = int(m["partner"])
    head = (
        f'<div class="mb-who"><span class="ltile round {consoleui.tone(m["name"])}" aria-hidden="true">'
        f'{consoleui.initial(m["name"])}</span><span><b>{E(m["name"])}</b>'
        f'<small>{E(m["email"])}</small></span></div>'
    )
    if m.get("tester"):
        # a tester's role never changes (testers.py): what it is, nothing to pick
        role = (
            consoleui.cap("Role")
            + '<div class="choice"><div class="opt-card"><span><b>Tester</b><small>Buys through the '
            "test environment: test cards, no real money. A tester can't become a steward."
            "</small></span></div></div>"
        )
        form = ""
    else:
        note = consoleui.help_("Ask another steward to change your role.") if me_row else ""
        form = (
            f'<form id="mb-form" method="post" action="/members/{pid}/edit" data-track>'
            f'<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="name" value="{E(m["name"])}">'
            + consoleui.cap("Role")
            + _role_cards("admin", "admin" if m["admin"] else "member", ("member", "admin"), me_row)
            + f"{note}</form>"
        )
        role = ""
    tier = str(m.get("tier") or "member").replace("_", " ")
    pass_ = (
        consoleui.cap("Pass")
        + f'<div class="mb-pass"><span>{E(tier.capitalize())} pass</span>{consoleui.chip("Active", "ok")}</div>'
    )
    leave = ""
    if not me_row:
        leave = (
            consoleui.cap("Leave")
            + f'<div class="mb-leave"><span><b>Remove from {E(community)}</b><small>Ends their pass. '
            "Their key stays theirs.</small></span>"
            f'<form method="post" action="/members/{pid}/remove" data-confirm="Remove {E(m["name"])}? '
            f'Their pass ends now; their key stays theirs."><input type="hidden" name="csrf" value="{csrf}">'
            f'<button type="submit" class="btn danger" aria-label="Remove {E(m["name"])}">Remove</button></form></div>'
        )
    since = _month(m.get("since") or "", True)
    foot = consoleui.save_foot("mb-form") if form and not me_row else ""
    return consoleui.column(
        m["name"],
        f"Member since {since}" if since else "Member",
        head + role + form + pass_ + leave,
        close="/members",
        foot=foot,
    )


def add_column(who: dict[str, Any]) -> str:
    """Add people (was a modal): an invite link to copy, or add by e-mail."""
    csrf = E(who["csrf"])
    link = f"""<form id="link-form" class="mb-link" method="post" action="/members/link">
<input type="hidden" name="csrf" value="{csrf}">{consoleui.cap("Invite link")}
<p class="help" style="margin:0 0 12px">A link to send. It works once, for a week.</p>
{_role_cards("as", "member", ("member", "admin", "guest", "tester"), cls="two")}
<p class="help tester-why">{E(TESTER_WHY)}</p>
<div class="guest-days">{consoleui.label("For", "mb-days")}<select id="mb-days" name="days"><option value="1">a day</option><option value="7">a week</option><option value="30">a month</option></select></div>
<p style="margin:14px 0 0"><button class="btn ghost" type="submit">Make the link</button></p>
<div class="link-out" hidden><input type="text" readonly aria-label="The invite link"><button type="button" class="btn ghost" id="link-copy">Copy</button></div>
<p class="ferr link-err" role="alert" hidden>{consoleui.ERR_ICON}<span></span></p></form>"""
    add = f"""<form id="add-form" class="mb-add cform" method="post" action="/members/add">
<input type="hidden" name="csrf" value="{csrf}">{consoleui.cap("Add by e-mail")}
{consoleui.label("E-mail address", "mb-email")}<input id="mb-email" type="text" inputmode="email" autocomplete="email" name="email" required>
{consoleui.label("Name", "mb-name", optional=True)}<input id="mb-name" type="text" name="name">
{consoleui.label("Role")}{_role_cards("role", "member", ("member", "admin", "tester"))}
<p class="help role-admin">A steward can add and remove members and approve the website.</p>
<p class="help tester-why">{E(TESTER_WHY)}</p>
{consoleui.help_("They get a pass at once and a welcome e-mail. Removing someone ends their pass; their Nostr key stays theirs.")}</form>"""
    foot = (
        '<a class="btn ghost" href="/members">Cancel</a><span class="end"><button class="btn" '
        'type="submit" form="add-form" data-busy-label="Adding…">Add</button></span>'
    )
    return consoleui.column(
        "Add people", "Invite or add by e-mail", link + add, close="/members", foot=foot
    )


def members_html(
    mem: list[dict[str, Any]],
    who: dict[str, Any] | None,
    msg: str,
    err: str,
    open_: str = "",
    community: str = "",
) -> str:
    """Members (board console_new-members): the list column; for admins a person (OPEN_ = their
    partner id) or Add people (``new``) opens in the column to its right."""
    if who is None:
        return frame(
            "Members",
            "/members",
            None,
            f"""<h1>Members</h1><p class="muted">{len(mem)} members. The list is for members:
<a class="btn" href="/login?to=/members">Sign in</a></p>""",
        )
    admin = who["admin"]
    rows = []
    for m in mem:
        role = (
            "Tester"
            if m.get("tester")
            else "Steward"
            if m["admin"]
            else "Agent"
            if m.get("tier") == "agent"
            else "Member"
        )
        kind = "wait" if m.get("tester") else ""
        since = _month(m.get("since") or "")
        href = f"/members/{m['partner']}" if admin else ""
        rows.append(
            consoleui.lrow(
                href,
                f'<span class="ltile round {consoleui.tone(m["name"])}" aria-hidden="true">{consoleui.initial(m["name"])}</span>',
                m["name"] or "Somebody",
                f"Since {since}" if since else "",
                consoleui.chip(role, kind),
                current=open_ == str(m["partner"]),
                name=f"{m['name']} {m['email'] if admin else ''}",
            )
        )
    add = consoleui.plus_button("/members/new", "Add people") if admin else ""
    search = (
        f'<div class="lsearch">{consoleui.svg(consoleui.SEARCH, 18)}<input type="search" '
        'data-filter="mb-rows" aria-label="Search members" placeholder="Search members"></div>'
    )
    lst = (
        consoleui.list_head("Members", f"{len(mem)} members with an active pass.", add)
        + search
        + f'<div class="lscroll"><div class="lrows" id="mb-rows">{"".join(rows)}</div></div>'
    )
    column = ""
    if admin and open_ == "new":
        column = add_column(who)
    elif admin and open_:
        m = next((x for x in mem if str(x["partner"]) == open_), None)
        if m is not None:
            column = member_column(m, who, community or "this belfry")
    note = consoleui.notes(msg, err)
    if column:
        column = column.replace('<div class="cbody">', f'<div class="cbody">{note}', 1)
        note = ""
    return frame(
        "Members",
        "/members",
        who,
        MEMBERS_STYLE + consoleui.cols(note + lst, column) + MEMBERS_SCRIPT,
        layout="cols",
    )


def website_html(
    svc: Services, site: dict[str, Any], who: dict[str, Any] | None, msg: str, err: str
) -> str:
    s = svc.settings
    domain = httpx.URL(s.site_url).host if s.site_url else "<domain>"
    current = site.get("current")
    if current:
        now = f"Published {community.when(current['at'])}, {current['files']} files. {E(current['note'])}"
    elif site["mode"] == "nsite":
        now = "Nothing published yet: the address shows a placeholder."
    else:
        now = f"The address shows {'the join page' if site['mode'] == 'start' else 'another website (proxy)'}."
    items = []
    for e in site.get("proposals") or []:
        kind, pk, d = site_ref(e)
        approve = ""
        done = (site.get("approved") or {}).get(e["id"])
        if done:  # approved and published: who did it and when, not the button again
            approve = f"""<p class="meta ok-line">✓ Approved and published by {E(done.get("by") or "an admin")}
{"· " + community.when(done["at"]) if done.get("at") else ""}</p>"""
        elif who and who["admin"]:
            approve = f"""<form method="post" action="/website/{e["id"]}/approve" class="inline">
<input type="hidden" name="csrf" value="{E(who["csrf"])}"><button class="btn" type="submit">Approve and publish</button></form>"""
        items.append(
            f"""<div class="item"><strong>{E(community.subject(e))}</strong>
<div class="meta">by {E(site["names"].get(e["pubkey"], ""))} · {community.when(e["created_at"])} ·
<code>{E(kind)}:{E(pk[:8])}…:{E(d)}</code></div>{approve}</div>"""
        )
    note = (f'<p class="ok">{E(msg)}</p>' if msg else "") + (
        f'<p class="bad">{E(err)}</p>' if err else ""
    )
    skill = f"{pages.skills_base(s)}/skills/homepage.md"
    return frame(
        "Website",
        "/website",
        who,
        f"""<h1>Website</h1><p>https://{E(domain)}: {now}</p>{note}
<h2>How it gets updated</h2>
<ol><li><strong>Ask your agent</strong>: “Build the website of {E(s.community_name)} and publish it on {E(domain)}. Follow {E(skill)}.”</li>
<li><strong>A member's agent</strong> publishes the site as an nsite with the member's key on this belfry, and proposes it (it appears below).</li>
<li><strong>An admin approves</strong> it here; the belfry then publishes it under its own key. Admins can also publish directly from the server (<code>belfry homepage publish</code>).</li></ol>
<h2>Proposed versions</h2>{"".join(items) or '<p class="muted">None yet.</p>'}""",
    )


PLACEHOLDER_STYLE = """<style>
main{max-width:680px;padding-top:56px}
.ph .logo{width:120px;height:120px;object-fit:contain;border-radius:24px;margin:0 0 24px;display:block}
header.site{margin:0 0 20px}
header.site img{height:44px}
header.site span{font-size:2rem}
.ph h1{font-size:2.6rem;line-height:1.1;margin:0 0 12px}
.ph .qr{margin:12px 0 0;padding:16px;background:#fff;border-radius:12px;display:inline-block}
.ph .qr svg{display:block;width:200px;height:200px}
.ph .linkish{font:inherit;color:inherit;background:none;border:1px solid var(--border,currentColor);
border-radius:8px;padding:1px 8px;margin-left:4px;cursor:pointer;white-space:nowrap}
main>footer a{color:inherit}
.ph .lead{font-size:1.15rem;margin:0 0 36px;color:var(--fg-muted);max-width:34rem}
.ph .row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0 8px}
.ph .card{margin:32px 0 0;text-align:left}
.ph section{margin:0 0 32px}
.ph h2{font-size:1.15rem;margin:0 0 8px}
.ph ul{margin:0;padding-left:1.2rem}
.ph li{margin:6px 0}
.ph code{background:var(--surface-deep);border-radius:6px;padding:1px 6px}
.ph blockquote{margin:12px 0;padding:12px 14px;border-left:3px solid var(--accent);
background:var(--surface-deep);border-radius:0 8px 8px 0;word-break:break-word}
.ph .small{font-size:.9rem}
</style>"""

# The homepage asks the console who is looking (console /home/role, the console's own cookie):
# fixed parts of the page show or hide, nothing from the answer is written into it.
PLACEHOLDER_SCRIPT = """<script>(function(){
var b=document.getElementById('ph-web');
if(b)fetch(b.dataset.role,{credentials:'include'}).then(function(r){return r.ok?r.json():{}})
.then(function(d){if(d.member){document.getElementById('ph-out').hidden=true;
document.getElementById('ph-in').hidden=false}}).catch(function(){});
var q=document.getElementById('ph-qr-btn'),x=document.getElementById('ph-qr');
if(q&&x)q.addEventListener('click',function(){x.hidden=!x.hidden;
q.textContent=x.hidden?'Show QR code':'Hide QR code';q.setAttribute('aria-expanded',String(!x.hidden))});
var c=document.getElementById('ph-copy');if(c)c.addEventListener('click',function(){
navigator.clipboard.writeText(document.getElementById('ph-prompt').textContent).then(function(){
c.textContent='Copied';setTimeout(function(){c.textContent='Copy'},1500)})});
})();</script>"""


def agent_prompt(settings: Any) -> str:
    """What a member gives their agent so it asks to join as theirs: fixed words, the belfry's
    own addresses."""
    from . import agentrequests

    domain = httpx.URL(settings.site_url).host if settings.site_url else "this domain"
    console = console_url(settings) or settings.public_url
    agents_md = agentrequests.instructions_url(settings) or f"{console}/agents.md"
    return f"Join the belfry at {domain} as my agent: follow {agents_md}"


def webmaster_prompt(settings: Any) -> str:
    """What a member gives their agent so it becomes the website's webmaster: fixed words, the
    belfry's own addresses."""
    from . import pages

    name = settings.community_name or "this community"
    domain = httpx.URL(settings.site_url).host if settings.site_url else "this domain"
    console = console_url(settings) or settings.public_url
    skills = (pages.skills_base(settings) or console) + "/skills"
    return (
        f"{agent_prompt(settings)} . Then become the "
        f"webmaster of {name}: read {skills}/homepage.md and propose a website for "
        f"https://{domain} in the #website channel, with screenshots, for me to approve."
    )


def placeholder_html(settings: Any, svc: Services | None = None) -> str:
    """What the apex shows before a website is published (HOMEPAGE=nsite, no manifest yet), in
    the belfry's look (theme.frame): the community's name and description (the branding's
    ``description``, else a default line), how to enter the chat (the web chat, the phone apps)
    and how to update this website (sign in; a signed-in member gets the prompt that makes
    their agent the webmaster). The branding's own logo in big when there is one: Belfry's
    default mark is in the page's header already. With no admin yet, a "Set up this belfry"
    button and the agent route instead. Fixed text plus the settings and branding; nothing from
    the request."""
    from . import agentrequests, appshome, branding, setup
    from . import register as reg

    name = settings.community_name or "This community"
    domain = httpx.URL(settings.site_url).host if settings.site_url else "this domain"
    console = console_url(settings) or settings.public_url
    agents_md = agentrequests.instructions_url(settings) or f"{console}/agents.md"
    brand: dict[str, str] = {}
    no_admin = False
    if svc is not None:
        try:
            brand = branding.current(svc)
        except Exception:  # noqa: BLE001 — the defaults then
            brand = {}
        try:
            no_admin = not setup.admin_known(svc)
        except Exception:  # noqa: BLE001 — unsure: show the ordinary placeholder
            no_admin = False
    # the branding's https logo; the default mark is not shown twice (it is in the header)
    logo = f'<img class="logo" src="{E(brand["logo"])}" alt="">\n' if brand.get("logo") else ""
    about = brand.get("description") or branding.DEFAULT_DESCRIPTION
    # the name is in the page's header (theme.frame): not a second time here
    head = f"""{logo}<p class="lead">{E(about)}</p>"""
    foot = (
        '<footer>Run by <a href="https://openbelfry.org">Open Belfry</a>'
        f'<nav><a href="{E(console)}">Configure</a></nav></footer>'
    )
    if no_admin:
        body = f"""<div class="ph">{head}
<div class="row"><a class="btn" href="{E(console)}/setup">Set up this belfry</a></div>
<p class="muted small">This belfry has no admin yet. The first person to open the setup becomes
its admin, then invites the others. No code needed.</p>
<div class="card"><h2>Or let your agent do it</h2>
<p class="muted">An agent can ask to join now, and set up the channels once you let it in. Give
it this:</p>
<blockquote>Join the belfry at {E(domain)} as my agent: follow {E(agents_md)}</blockquote>
<p class="muted small">Then open the setup yourself: its request waits for you.</p></div></div>"""
        return theme_frame(name, PLACEHOLDER_STYLE + body + foot)
    chat = appshome.app_url(settings, "chat")
    chat_host = httpx.URL(chat).host if chat else ""
    # what the QR code says: the phone apps open this community's welcome from it, a camera
    # the web chat (the proxy sends /start to the chat)
    start = chat.rstrip("/") + "/start" if chat else ""
    body = f"""<div class="ph">{head}
<section><h2>How to enter the community chat?</h2>
<ul><li>Use the webapp on <a href="{E(chat)}">{E(chat_host)}</a></li>
<li>Download the <a href="{E(reg.IOS_APP)}">iOS app</a> or
<a href="{E(reg.ANDROID_APP)}">Android app</a> and request to join the <code>{E(domain)}</code>
community. <button class="linkish" type="button" id="ph-qr-btn" aria-expanded="false"
aria-controls="ph-qr">Show QR code</button>
<div id="ph-qr" hidden><div class="qr">{join_qr(start)}</div>
<p class="muted small">Scan it with your phone to join {E(name)}.</p></div></li>
<li>Not a member yet? <a href="/apply">Apply to join</a></li></ul></section>
<section id="ph-web" data-role="{E(console)}/home/role"><h2>How to update this website?</h2>
<div id="ph-out"><p>Login and get the prompt to invite your agent to become your webmaster.</p>
<div class="row"><a class="btn" href="{E(console)}/login?to=/home">Login to update this
website</a></div></div>
<div id="ph-in" hidden><p>Get your agent to update the website. Copy this prompt:</p>
<blockquote id="ph-prompt">{E(webmaster_prompt(settings))}</blockquote>
<div class="row"><button class="btn" type="button" id="ph-copy">Copy</button></div></div>
</section></div>"""
    return theme_frame(name, PLACEHOLDER_STYLE + body + foot + PLACEHOLDER_SCRIPT)


def join_qr(url: str) -> str:
    """The community's start address as a QR code (inline SVG, black on white)."""
    import segno

    if not url:
        return ""
    return segno.make(url, error="m").svg_inline(scale=4, border=0, omitsize=True)


def theme_frame(name: str, body: str) -> str:
    """The belfry's look without the shared footer: this page has its own."""
    from . import theme

    return theme.frame(name, body, bare=True)


# ── routes ──────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    def svc(request: Request) -> Services:
        return request.app.state.services

    async def who(request: Request) -> dict[str, Any] | None:
        services = svc(request)
        sess = read_session(services, request.cookies.get(COOKIE))
        return await run_in_threadpool(viewer, services, sess) if sess else None

    def secure(request: Request) -> bool:
        return console_url(svc(request).settings).startswith("https://")

    async def admin_form(request: Request, csrf: str) -> dict[str, Any] | None:
        me = await who(request)
        if me is None or not me["admin"] or not secrets.compare_digest(csrf or "", me["csrf"]):
            return None
        return me

    def back(path: str, msg: str = "", err: str = "") -> RedirectResponse:
        # the message rides in a signed cookie, never in the URL (flash.py)
        return flash.redirect(app.state.services, path, msg, err)

    # the default homepage (placeholder_html): who is looking, and the way back after sign-in
    @app.get("/console/home/role", include_in_schema=False)
    async def home_role(request: Request):
        """For the apex's default homepage (same site, so the console's lax cookie comes
        along): is this browser a signed-in member? Only a yes or no, only to the apex."""
        services = svc(request)
        me = await who(request)
        origin = mypass._origin(services.settings.site_url or "")
        return JSONResponse(
            {"member": bool(me)},
            headers={
                "Cache-Control": "no-store",
                "Access-Control-Allow-Origin": origin or "null",
                "Access-Control-Allow-Credentials": "true",
                "Vary": "Origin, Cookie",
            },
        )

    @app.get("/console/home", include_in_schema=False)
    async def home(request: Request):
        site = svc(request).settings.site_url
        return RedirectResponse(site or "/", status_code=303)

    def keep_next(response: Response, services: Services, to: str) -> None:
        response.set_cookie(
            NEXT_COOKIE,
            "/me/console?" + urllib.parse.urlencode({"to": to}),
            max_age=600,
            httponly=True,
            secure=mypass._secure(services),
            samesite="lax",
            path="/me",
        )

    # sign-in. A belfry with its own sign-in page: belfry.<domain>/login → its own /me/login
    # (passlogin.py) → the session, all on this host. One on Authentik: belfry.<domain>/login →
    # pass.<domain>/me/console → belfry.<domain>/session.
    @app.get("/console/login")
    async def login(request: Request, to: str = "/"):
        services = svc(request)
        to = safe_to(to)
        if signs_in_here(services.settings):
            if await who(request) is not None:  # signed in already: straight on
                return RedirectResponse(to, status_code=303)
            response = RedirectResponse("/me/login", status_code=303)
            keep_next(response, services, to)
            return response
        base = services.settings.public_url.rstrip("/")
        return RedirectResponse(
            f"{base}/me/console?{urllib.parse.urlencode({'to': to})}", status_code=303
        )

    @app.get("/me/console")
    async def handoff(request: Request, to: str = "/"):
        services = svc(request)
        to = safe_to(to)
        sess = mypass._verify(services, request.cookies.get(mypass.SESSION_COOKIE), "session")
        here = signs_in_here(services.settings)
        if here and (sess is None or on_host(request)):
            # the sign-in is belfry.<domain>'s own now: links and bookmarks of the older way
            # start it there. Somebody who holds a session of pass.<domain> is still handed
            # over (below): nobody signs in twice because the belfry was updated.
            return RedirectResponse(
                console_url(services.settings) + "/login?" + urllib.parse.urlencode({"to": to}),
                status_code=302,
            )
        if sess is None:
            response = RedirectResponse("/me/login", status_code=303)
            response.set_cookie(
                NEXT_COOKIE,
                "/me/console?" + urllib.parse.urlencode({"to": to}),
                max_age=600,
                httponly=True,
                secure=mypass._secure(services),
                samesite="lax",
                path="/me",
            )
            return response
        ticket = mypass._sign(
            services, {"kind": "ticket", "partner": sess["partner"]}, TICKET_SECONDS
        )
        target = (
            console_url(services.settings)
            + "/session?"
            + urllib.parse.urlencode({"t": ticket, "to": to})
        )
        return RedirectResponse(target, status_code=303)

    @app.get("/console/session")
    async def session(request: Request, t: str = "", to: str = "/"):
        services = svc(request)
        claims = mypass._verify(services, t, "ticket")
        if claims is None:
            return RedirectResponse("/login", status_code=303)
        cookie = mypass._sign(
            services,
            session_claims(services, claims["partner"]),
            services.settings.pass_page_session_days * 86400,
        )
        to = safe_to(to)
        response = RedirectResponse(to, status_code=303)
        response.set_cookie(
            COOKIE,
            cookie,
            max_age=services.settings.pass_page_session_days * 86400,
            httponly=True,
            secure=secure(request),
            samesite="lax",
            path="/",
        )
        return response

    @app.get("/console/logout")
    async def logout(request: Request):
        from . import appsignin

        services = svc(request)
        await run_in_threadpool(
            appsignin.end_session, services, read_session(services, request.cookies.get(COOKIE))
        )
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(COOKIE, path="/")
        return response

    @app.get("/console", response_class=HTMLResponse)
    @app.get("/console/", response_class=HTMLResponse, include_in_schema=False)
    async def overview(request: Request):
        services = svc(request)
        me = await who(request)
        status = await status_data(services)
        mem = await run_in_threadpool(members, services)
        site = await run_in_threadpool(website_data, services)
        counts = {"members": len(mem), "admins": sum(1 for m in mem if m["admin"])}
        info = await run_in_threadpool(code_info, services.settings) if me and me["admin"] else {}
        from . import agentrequests, setup

        no_admin = me is None and not await run_in_threadpool(setup.admin_known, services)
        waiting = 0
        if me and me["admin"] and agentrequests.own(services):
            waiting = len(await run_in_threadpool(services.odoo.agent_requests, "pending"))
        return HTMLResponse(
            overview_html(
                services,
                status,
                mem if me else None,
                counts,
                site,
                me,
                info,
                no_admin=no_admin,
                agents_waiting=waiting,
            ),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/console/status", response_class=HTMLResponse)
    async def status(request: Request):
        services = svc(request)
        me = await who(request)
        msg, err = flash.peek(request, services)
        data = await status_data(services)
        info = await run_in_threadpool(code_info, services.settings)
        if not (info.get("version") or {}) and data["version"]:
            # no version.json (an older host command): the changelog's last code entry
            info["version"] = {"short": data["version"], "subject": data["version_summary"]}
        code = code_html(info, me, msg, err)
        from . import sales

        if sales.own(services):
            code += f'<p class="meta">{E(sales.status_line(services))}</p>'
        page_ = HTMLResponse(status_html(data, me, code), headers={"Cache-Control": "no-store"})
        return flash.clear(page_, request)

    @app.get("/console/monitor", response_class=HTMLResponse)
    async def monitor(request: Request, author: str = "", kind: str = "", tab: str = ""):
        me = await who(request)
        if me is None:
            body = (
                "<h1>Monitor</h1><p>The community relay, live. For members: "
                '<a href="/login?to=/monitor">sign in</a>.</p>'
            )
        else:
            # the address may carry a filter: checked there, looked up, never printed (monitor.py)
            body = community.monitor_body(svc(request), author, kind, tab)
        return HTMLResponse(
            frame("Monitor", "/monitor", me, body, panels=me is not None),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/console/monitor/stream")
    async def monitor_stream(request: Request, author: str = "", kind: str = ""):
        me = await who(request)
        if me is None:
            return JSONResponse({"detail": "members only"}, status_code=401)
        from fastapi.responses import StreamingResponse

        from . import monitor as mon
        from . import personas

        show = bool(me["admin"]) and await run_in_threadpool(
            personas.steward_shows, svc(request), me["partner"]
        )
        return StreamingResponse(
            community.relay_stream(svc(request), mon.filters(author, kind), request, show),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/console/monitor/names")
    async def monitor_names(request: Request, p: str = ""):
        if await who(request) is None:
            return JSONResponse({"detail": "members only"}, status_code=401)
        keys = community.hex_keys(p)[:50]
        return JSONResponse(await run_in_threadpool(community.names_for, svc(request), keys))

    @app.get("/console/monitor/people")
    async def monitor_people(request: Request, p: str = ""):
        if await who(request) is None:
            return JSONResponse({"detail": "members only"}, status_code=401)
        from . import monitor as mon

        return JSONResponse(
            await run_in_threadpool(mon.people, svc(request), community.hex_keys(p)[:50]),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/console/mail", response_class=HTMLResponse)
    async def mail_page(request: Request, recipient: str = "", kind: str = "", state: str = ""):
        """SRV-70: the belfry's own mails, for its admins only."""
        me = await who(request)
        if me is None:
            return RedirectResponse("/login?to=/mail", status_code=303)
        if not me["admin"]:
            body = "<h1>Mail</h1><p>Only the belfry's admins see this page.</p>"
            return HTMLResponse(
                frame("Mail", "/mail", me, body),
                status_code=403,
                headers={"Cache-Control": "no-store"},
            )
        from . import mailmonitor

        rows = await run_in_threadpool(
            mailmonitor.entries, svc(request).settings, recipient, kind, state
        )
        filtered = bool(recipient.strip() or kind.strip() or state.strip())
        return HTMLResponse(
            frame("Mail", "/mail", me, mail_html(rows, filtered), panels=True),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/console/mail.json")
    async def mail_json(request: Request, recipient: str = "", kind: str = "", state: str = ""):
        me = await who(request)
        if me is None or not me["admin"]:
            return JSONResponse({"detail": "admins only"}, status_code=403)
        from . import mailmonitor

        rows = await run_in_threadpool(
            mailmonitor.entries, svc(request).settings, recipient, kind, state
        )
        return JSONResponse({"entries": rows}, headers={"Cache-Control": "no-store"})

    @app.get("/console/status.json")
    async def status_json(request: Request):
        services = svc(request)
        info = await run_in_threadpool(code_info, services.settings)
        return JSONResponse({**await status_data(services), "code": info.get("version") or {}})

    @app.post("/console/update")
    async def update(request: Request, csrf: str = Form("")):
        me = await admin_form(request, csrf)
        if me is None:
            return back("/status", err="Only admins can update the belfry. Sign in again.")
        services = svc(request)
        if not await run_in_threadpool(request_update, services.settings, me.get("email", "")):
            return back("/status", err="This belfry cannot update from here: run belfry update.")
        log.info("console: update asked for by %s", me.get("email"))
        return back("/status", msg="Update asked for. It starts within a few seconds.")

    @app.get("/console/changelog")
    async def changelog(request: Request):
        """What changed on this belfry. Its page is here on a belfry that signs in here; one on
        Authentik keeps it on pass.<domain>."""
        services = svc(request)
        if not signs_in_here(services.settings):
            return RedirectResponse(
                services.settings.public_url.rstrip("/") + "/changelog", status_code=302
            )
        data = await run_in_threadpool(community.full_changelog, services)
        return HTMLResponse(community.changelog_page(data))

    @app.get("/console/changelog.json")
    async def changelog_json(request: Request):
        data = await run_in_threadpool(community.full_changelog, svc(request))
        return JSONResponse(data or {"entries": []})

    @app.get("/console/profile", response_class=HTMLResponse)
    async def profile_page(request: Request):
        services = svc(request)
        me = await who(request)
        if me is None:
            return RedirectResponse("/login?to=/profile", status_code=303)
        msg, err = flash.peek(request, services)
        devices = await run_in_threadpool(my_devices, services, me["partner"])
        return flash.clear(
            HTMLResponse(
                profile_html(me, devices, msg, err), headers={"Cache-Control": "no-store"}
            ),
            request,
        )

    @app.post("/console/profile")
    async def profile_save(request: Request, csrf: str = Form(""), name: str = Form("")):
        me = await who(request)
        if me is None or not secrets.compare_digest(csrf or "", me["csrf"]):
            return back("/profile", err="Sign in again, then save.")
        if not name.strip():
            return back("/profile", err="Your name can't be empty.")
        await run_in_threadpool(
            edit_member,
            svc(request),
            me["partner"],
            name.strip()[:80],
            me["admin"],
            by=f"console:{me['partner']}",
            client=request.headers.get("user-agent", ""),
        )
        return back("/profile", msg="Saved.")

    @app.post("/console/profile/devices/revoke")
    async def profile_revoke(request: Request, csrf: str = Form(""), bunker: str = Form("")):
        me = await who(request)
        if me is None or not secrets.compare_digest(csrf or "", me["csrf"]):
            return back("/profile", err="Sign in again, then try.")
        try:
            await run_in_threadpool(revoke_device, svc(request), me["partner"], bunker)
        except ValueError as exc:
            return back("/profile", err=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.warning("console: revoke a device of %s failed: %s", me["email"], exc)
            return back("/profile", err="The signer did not answer. Try again.")
        return back("/profile", msg="That device is signed out.")

    async def members_view(request: Request, open_: str = "", status: int = 200) -> Response:
        services = svc(request)
        msg, err = flash.peek(request, services)
        me = await who(request)
        mem = await run_in_threadpool(members, services)
        name = services.settings.community_name or ""
        return flash.clear(
            HTMLResponse(
                members_html(mem, me, msg, err, open_, name),
                status_code=status,
                headers={"Cache-Control": "no-store"},
            ),
            request,
        )

    @app.get("/console/members", response_class=HTMLResponse)
    async def members_page(request: Request):
        return await members_view(request)

    @app.get("/console/members/new", response_class=HTMLResponse)
    async def members_new(request: Request):
        """Add people, in the column to the right of the list (it was a modal)."""
        me = await who(request)
        if me is None or not me["admin"]:
            return back("/members")
        return await members_view(request, "new")

    @app.get("/console/members/{partner}", response_class=HTMLResponse)
    async def members_one(partner: int, request: Request):
        """One member, in the column to the right of the list (admins)."""
        me = await who(request)
        if me is None or not me["admin"]:
            return back("/members")
        mem = await run_in_threadpool(members, svc(request))
        if not any(m["partner"] == partner for m in mem):
            return back("/members", err="That person has no active pass.")
        return await members_view(request, str(int(partner)))

    @app.post("/console/members/add")
    async def members_add(
        request: Request,
        csrf: str = Form(""),
        email: str = Form(""),
        name: str = Form(""),
        admin: str = Form(""),
        role: str = Form(""),
    ):
        me = await admin_form(request, csrf)
        if me is None:
            return back(
                "/members", err="Only admins can add members. Sign in again if you are one."
            )
        # the role choice (Member · Admin · Tester); the old checkbox "admin=1" still works
        if role not in ("", "member", "admin", "tester"):
            return back("/members/new", err="Pick member, admin or tester.")
        as_admin = role == "admin" or (admin == "1" and role != "tester")
        if role == "tester" and admin == "1":
            return back("/members/new", err="A tester can't be an admin.")
        try:
            added = await run_in_threadpool(
                add_member,
                svc(request),
                email,
                name,
                as_admin,
                role == "tester",
                by=f"console:{me['partner']}",
                client=request.headers.get("user-agent", ""),
            )
        except Exception as exc:
            log.warning("console: add %s by %s failed: %s", email, me["email"], exc)
            return back(
                "/members/new",
                err=str(exc)[:200]
                if isinstance(exc, ValueError)
                else "Adding failed; see the logs.",
            )
        log.info("console: an admin added a member (role %s)", role or "member")
        if role == "tester":
            return back("/members", msg=f"{added} is a tester now and got a welcome e-mail.")
        return back("/members", msg=f"{added} is a member now and got a welcome e-mail.")

    @app.post("/console/members/link")
    async def members_link(
        request: Request,
        csrf: str = Form(""),
        as_: str = Form("member", alias="as"),
        days: int = Form(7),
    ):
        """An invite link to copy (the Add people modal): JSON ``{"url"}`` or ``{"message"}``."""
        me = await admin_form(request, csrf)
        if me is None:
            return JSONResponse(
                {"message": "Only admins make invite links here. Sign in again if you are one."},
                status_code=403,
            )
        try:
            url = await run_in_threadpool(invite_link, svc(request), me["partner"], as_, days)
        except Exception as exc:  # noqa: BLE001 — the modal says why
            message = getattr(exc, "message", "") or (
                str(exc)
                if isinstance(exc, ValueError)
                else "The link could not be made. Try again."
            )
            log.warning("console: link (%s) by %s failed: %s", as_, me["email"], exc)
            return JSONResponse({"message": str(message)[:200]}, status_code=409)
        log.info("console: %s made a %s invite link", me["email"], as_)
        return JSONResponse({"url": url}, headers={"Cache-Control": "no-store"})

    @app.post("/console/members/{partner}/edit")
    async def members_edit(
        partner: int,
        request: Request,
        csrf: str = Form(""),
        name: str = Form(""),
        admin: str = Form(""),
    ):
        me = await admin_form(request, csrf)
        if me is None:
            return back("/members", err="Only admins can edit members.")
        if partner == me["partner"] and admin != "1":
            return back(f"/members/{partner}", err="You can't remove your own admin role; ask another admin.")
        try:
            await run_in_threadpool(
                edit_member,
                svc(request),
                partner,
                name,
                admin == "1",
                by=f"console:{me['partner']}",
                client=request.headers.get("user-agent", ""),
            )
        except ValueError as exc:
            return back(f"/members/{partner}", err=str(exc))
        log.info("console: %s edited partner %s", me["email"], partner)
        return back(f"/members/{partner}", msg="Saved.")

    @app.post("/console/members/{partner}/remove")
    async def members_remove(partner: int, request: Request, csrf: str = Form("")):
        me = await admin_form(request, csrf)
        if me is None:
            return back("/members", err="Only admins can remove members.")
        if partner == me["partner"]:
            return back("/members", err="You can't remove yourself; ask another admin.")
        try:
            await run_in_threadpool(
                remove_member,
                svc(request),
                partner,
                by=f"console:{me['partner']}",
                client=request.headers.get("user-agent", ""),
            )
        except ValueError as exc:
            return back(f"/members/{partner}", err=str(exc))
        log.info("console: %s removed partner %s", me["email"], partner)
        return back("/members", msg="Removed: their pass ended.")

    from . import siteversions, websitepage

    websitepage.register(app, admin_form, who, back)

    @app.get("/console/website", response_class=HTMLResponse)
    async def website(request: Request):
        services = svc(request)
        me = await who(request)
        if me and me["admin"] and siteversions.on(services.settings):
            return await websitepage.page(request, me)  # the versions (docs/website-versions.md)
        msg, err = flash.peek(request, services)
        site = await run_in_threadpool(website_data, services)
        return flash.clear(
            HTMLResponse(website_html(services, site, me, msg, err)), request
        )

    @app.post("/console/website/{event}/approve")
    async def website_approve(
        event: str, request: Request, csrf: str = Form(""), files: str = Form("")
    ):
        me = await admin_form(request, csrf)
        if me is None:
            return back("/website", err="Only admins can approve the website.")
        try:
            result = await run_in_threadpool(
                approve_website, svc(request), event, me["name"] or me["email"], files
            )
        except ValueError as exc:
            return back("/website", err=str(exc))
        hp = getattr(request.app.state, "homepage", None)
        if hp is not None:
            hp._site = None  # show it now, not after the manifest cache expires
        log.info("console: %s approved website %s", me["email"], event)
        return back("/website", msg=f"Published: {result['files']} files.")


API_V1 = "/api/v1"  # the belfry's API, on belfry.<domain> (pass.<domain>/api/… still answers)


def map_host(request: Request) -> Response | None:
    """On the console host, its paths live under /console; elsewhere /console/* moves there."""
    settings = request.app.state.services.settings
    host = console_host(settings)
    if not host:
        return None
    path = request.scope["path"]
    if request.headers.get("host", "").lower() == host:
        # the belfry's API: belfry.<domain>/api/v1/<name> is the endpoint /api/<name>
        if path.startswith(API_V1 + "/"):
            request.scope["path"] = "/api/" + path.removeprefix(API_V1 + "/")
            request.scope["raw_path"] = request.scope["path"].encode()
            return None
        # invites and the mention-mail page are links people get: they live here, not on pass.
        if (
            not path.startswith(
                (
                    "/console",
                    "/brand/",
                    "/me/",
                    "/theme/",
                    "/static/",
                    "/invite/",
                    "/mentions/",
                    "/notifications/",
                    "/mail-forward/",
                    "/skills/",
                    "/o/",  # the picture in outgoing e-mail (mailopened.py)
                    "/avatar/",  # members' default pictures (avatar.py)
                    # what apps read to find this belfry and its people: also here, so a
                    # belfry works before its root domain points to it (SRV-129)
                    "/.well-known/belfry.json",
                    "/.well-known/nostr.json",
                )
            )
            and path not in ("/skill.md", "/feedback")  # feedback.py: its form lives here
        ):
            request.scope["path"] = "/console" + (path if path != "/" else "")
        return None
    # the skills live on belfry.<domain>: old links to pass.<domain>/skills/… move there
    if path.startswith("/skills/") or path == "/skill.md":
        return RedirectResponse(console_url(settings) + path, status_code=301)
    if path.startswith("/console"):
        rest = path.removeprefix("/console") or "/"
        query = ("?" + request.url.query) if request.url.query else ""
        return RedirectResponse(console_url(settings) + rest + query, status_code=302)
    return None


__all__ = ["register", "map_host", "placeholder_html", "console_url", "json"]
