"""What an app needs to connect to this Belfry: ``/.well-known/belfry.json``, ``/api/me`` and
CORS for the JSON APIs.

``/.well-known/belfry.json`` (on the apex and on pass.<domain>) names the community, its relays,
file server, mint, sign-in, APIs, apps and agent skills, so an app asks for the domain only.

``GET /api/me`` answers for the key that signed the request (NIP-98, as ``/api/invites``):
whether it holds an active pass, its passes (also one ordered with this key and not yet paid),
its NIP-05 name, whether its holder is a steward and the e-mail address behind it (also one the
key proved with ``/api/email-code``). Unlike ``/api/invites`` it answers keys
without a pass too, so an app can show a visitor where they stand.

``API_CORS_ORIGINS`` lets pages on other origins (a local app, another community's site) call
``/api/*``; the discovery document answers every origin. No cookies are involved: the APIs
authenticate the NIP-98 header, so a page can only act with a key it signs with.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import device, pages, stewards
from .core import Services, m2o_id
from .holder_invites import ApiError, authenticate
from .nostr import hex_to_npub

log = logging.getLogger(__name__)

WELL_KNOWN = "/.well-known/belfry.json"
ME = "/api/me"
SESSIONS = "/api/me/sessions"
VERSION = 1
# skills/ in the repo, served at /skills/<name>.md (pages.py); the visitor's also at /skill.md
SKILLS = {
    "visitor": "belfry-visitor",
    "steward": "belfry-steward",
    "website": "belfry-homepage",
    "theme": "belfry-theme",
    "app": "belfry-app",
    "todos": "belfry-todos",
    "expenses": "belfry-expenses",
    "notes": "belfry-notes",
    "watch": "belfry-watch",
    "messages": "belfry-messages",
    "tests": "belfry-tests",
    "forms": "belfry-forms",
    "members_site": "belfry-members-site",
}


def _url(value: str) -> str:
    return (value or "").strip().rstrip("/")


def _belfry_key(settings: Any) -> dict[str, str]:
    from .homepage import belfry_pubkey

    pk = belfry_pubkey(settings)
    return {"pubkey": pk, "npub": hex_to_npub(pk)} if pk else {}


def _groups_key(settings: Any) -> dict[str, str]:
    from .groups_members import api_pubkey

    pk = api_pubkey(getattr(settings, "groups_api_nsec", "") or "")
    return {"pubkey": pk, "npub": hex_to_npub(pk)} if pk else {}


_relay_self: dict[str, Any] = {"at": 0.0, "key": ""}


def groups_relay_self(settings: Any) -> str:
    """The key the groups relay signs its group metadata (39000–39003) with: `self` of its own
    NIP-11, read over the internal address and kept an hour ("" when it can't be read: tried
    again a minute later). In belfry.json because a website can't read the relay's NIP-11 from
    a browser (no CORS there), and its threads library checks member lists against this key."""
    import re
    import time

    import httpx

    now = time.monotonic()
    if _relay_self["at"] and now - _relay_self["at"] < (3600 if _relay_self["key"] else 60):
        return str(_relay_self["key"])
    key = ""
    url = (getattr(settings, "groups_api_url", "") or "").rstrip("/")
    if url:
        try:
            # the relay answers only under its public name
            public = getattr(settings, "groups_relay_public_url", "") or ""
            host = public.split("//", 1)[-1].strip("/")
            headers = {"Accept": "application/nostr+json", **({"Host": host} if host else {})}
            r = httpx.get(url, headers=headers, timeout=3.0)
            got = r.json().get("self") if r.status_code == 200 else None
            if isinstance(got, str) and re.fullmatch(r"[0-9a-f]{64}", got):
                key = got
        except Exception as exc:  # noqa: BLE001 — left out; apps read the relay themselves
            log.info("belfry.json: groups relay self not read: %s", type(exc).__name__)
    _relay_self.update(at=now, key=key)
    return key


def _redirects(settings: Any) -> list[str]:
    from . import domains

    return domains.redirects(settings)


def _also(settings: Any) -> list[str]:
    from . import domains

    return domains.also(settings)


def moved(settings: Any, headers: Any) -> dict[str, str] | None:
    """``{"from", "to"}`` for a document asked through an older name of this belfry (the proxy
    passes the host that was asked): an app that fetched belfry.json there learns where the
    belfry is now. None for the primary and for any name that is not this belfry's own."""
    from . import domains

    old = domains.arrived(settings, headers)
    to = domains.primary(settings)
    return {"from": old, "to": to} if old and to else None


def _mail_from(settings: Any) -> str:
    from . import mailer

    return mailer.shown_sender(settings)


def _imap(settings: Any) -> dict[str, Any] | None:
    from . import imap

    return imap.document(settings)


def _outside(settings: Any) -> dict[str, Any] | None:
    from . import outside

    return outside.document(settings)


def _bunker_links(settings: Any) -> bool:
    """Whether POST /remote-apps/bunker can work here: the belfry's own register (the endpoint
    and the Hub exist only there) and a bunker relay to name in the link."""
    from . import remoteapps
    from .settings import uses_register

    try:
        return bool(uses_register(settings) and remoteapps.bunker_relay(settings))
    except Exception:  # noqa: BLE001 — a document without it rather than none
        return False


def _has_shop(settings: Any) -> bool:
    """The shop is Odoo's: a belfry that keeps its own register runs none."""
    mode = str(getattr(settings, "register_mode", "") or "").strip().lower()
    own = mode == "belfry" or (mode != "odoo" and not getattr(settings, "odoo_api_key", ""))
    return not own


def _has_wallet(settings: Any) -> bool:
    """The token mint and the pass for a digital wallet belong to the wallet app: the first
    deployment's suite (OSV_APPS=1), or the wallet added from the apps page."""
    extras = str(getattr(settings, "extra_apps", "") or "").replace(",", " ").split()
    return bool(getattr(settings, "osv_apps", False)) or "wallet" in extras


def _login_page(settings: Any) -> str:
    from . import console

    if console.signs_in_here(settings):
        return console.console_url(settings) + "/me/login"
    if not stewards.own_mode(settings):
        return _url(settings.authentik_public_url)
    return _url(settings.public_url) + "/me/login" if settings.public_url else ""


def document(settings: Any) -> dict[str, Any]:
    """The discovery document. Addresses not configured here are left out."""
    from . import drops, membersite

    public = _url(settings.public_url)
    site = _url(settings.site_url) or public
    # what only the first deployment's set-up has is announced only where it runs: the shop
    # (Odoo), the token mint and the wallet pass (the wallet app), the old signer's address
    shop = _url(settings.odoo_public_url) if _has_shop(settings) else ""
    wallet = _has_wallet(settings)
    domain = pages.site_domain(settings) or settings.nip05_domain
    relays = {
        "community": _url(settings.community_relay_public_url),
        "groups": _url(settings.groups_relay_public_url),
        "signer": [_url(r) for r in settings.bunker_relays.split(",") if r.strip()],
    }
    # the belfry's API lives on belfry.<domain>/api/v1 (pass.<domain>/api still answers)
    console = _url(getattr(settings, "console_url", ""))
    base = (console + "/api/v1") if console else (public + "/api" if public else "")
    api = {
        "base": base,
        "me": base + ME.removeprefix("/api"),
        "invites": base + "/invites",
        "email_code": base + "/email-code",
        "session": base + "/session",
        "channel_invites": base + "/channel-invites",
        "cards": base + "/cards",
        "follows": base + "/me/follows",
        "apply": site + "/apply",
        "invite_offer": shop + "/belfry/api/invites/{token}" if shop else "",
        "wallet_pass_tokens": public + "/wallet/pass-tokens" if wallet else "",
    }
    doc = {
        "belfry": VERSION,
        "code": _code(settings),
        "name": settings.community_name,
        "domain": domain,
        # docs/domains.md: the one name in links and addresses, and the belfry's other domains
        # whose pages redirect to it
        "domains": {"primary": domain, "redirects": _redirects(settings), "also": _also(settings)},
        "nip05_domain": settings.nip05_domain,
        "site": site,
        "pass": public,
        "shop": shop,
        "api": {k: v for k, v in api.items() if v},
        "relays": {k: v for k, v in relays.items() if v},
        "blossom": _url(settings.blossom_public_url),
        # the git server (ngit-grasp, GRASP-08): its relay and git HTTP share this address
        "git": _url(settings.git_public_url),
        "console": _url(getattr(settings, "console_url", "")),
        # docs/dropbox.md: a drop box's link is <dropbox>/<token>; left out when the belfry has
        # no such host, and the link is then https://<domain>/drop/<token>
        **({"dropbox": drops.home(settings)} if drops.home(settings) else {}),
        # docs/members-site.md: the members-only part of the website; left out when off
        **({"members": membersite.home(settings)} if membersite.home(settings) else {}),
        # the belfry's own key: signs its website (nsite) and receives proposals
        "nostr": _belfry_key(settings),
        # the groups relay's owner key: posts the belfry's lines in channels and answers presses
        # on belfry: buttons (docs/actions.md §3); clients trust answers from it or from `nostr`
        "groups_key": _groups_key(settings),
        # docs/sealed.md §5.7: whether a device that signed in may add itself (apps read the
        # rosters of such joins whatever this says; they WRITE one only when it is true)
        "sealed": {"self_join": bool(getattr(settings, "sealed_self_join", False))},
        # docs/encrypted.md §12: the format apps write in encrypted conversations (1 = the
        # letterbox keys of docs/sealed.md, 3 = a key per conversation); they read both
        "encrypted": {"format": 3 if getattr(settings, "encrypted_format", 1) == 3 else 1},
        # docs/expenses.md §5: apps offer to turn expenses on only where this is true
        **({"expenses": True} if getattr(settings, "expenses", False) else {}),
        # docs/outside-messages.md: members are reachable from any Nostr client (NIP-17,
        # NIP-04) on these relays; left out when the belfry has it off
        "outside": _outside(settings),
        # UI-91: the address the belfry's own mails (sign-in codes) come from, so a screen
        # that asks for a code can say where it comes from; left out while mail is not set up
        **({"mail": {"from": _mail_from(settings)}} if _mail_from(settings) else {}),
        # docs/imap.md: where mail apps connect; only when the belfry has mail apps on
        **({"imap": _imap(settings)} if _imap(settings) else {}),
        # docs/remote-apps.md: members use other Nostr apps with the belfry as their remote
        # signer; `bunker`: it also makes bunker links (POST /api/v1/remote-apps/bunker)
        "remote_apps": {"bunker": _bunker_links(settings)},
        "mint": {"url": _url(settings.mint_public_url), "unit": settings.mint_unit}
        if settings.mint_url and wallet
        else None,
        "sign_in": {
            # where a person signs in with a browser: Authentik's page, or on a belfry without
            # Authentik the belfry's own e-mail and code page, on belfry.<domain> (on
            # pass.<domain> for one without that host). The field stays (the phone apps decode
            # this document; whether strictly was not checked) and always names a page that
            # exists.
            "login": _login_page(settings),
            **({} if stewards.own_mode(settings) else {"keycast": _url(settings.apps_public_url)}),
            # Sign in with <domain> for web apps: OAuth code + PKCE, approved apps only (connect.py)
            "connect": {
                "authorize": _url(getattr(settings, "console_url", "")) + "/connect/authorize",
                "token": _url(getattr(settings, "console_url", "")) + "/connect/token",
                "logout": _url(getattr(settings, "console_url", "")) + "/connect/logout",
            }
            if getattr(settings, "console_url", "")
            else None,
            # name@domain sign-in for any app (sessions.py, skills/belfry-app): DM the belfry's
            # key from the app's session key on these relays (NIP-17), or use the HTTP API
            "sessions": {
                **_belfry_key(settings),
                "relays": [_url(r) for r in settings.bunker_relays.split(",") if r.strip()],
                "api": (
                    (_url(getattr(settings, "console_url", "")) + "/api/v1")
                    if getattr(settings, "console_url", "")
                    else public + "/api"
                )
                + "/session",
                "skill": f"{pages.skills_base(settings)}/skills/app.md",
            }
            if _belfry_key(settings)
            else None,
        },
        "credential": {"vct": settings.vct, "issuer": settings.credential_issuer}
        if settings.issuer_url and wallet
        else None,
        "apps": [
            {"name": name, "url": url, "description": text}
            for name, url, text in pages.listed_apps(settings)
        ],
        "skills": {
            **{
                role: f"{pages.skills_base(settings)}/skills/{pages.skill_name(name)}.md"
                for role, name in SKILLS.items()
                # docs/expenses.md §9: an agent hears of expenses only where the belfry has them
                if role != "expenses" or getattr(settings, "expenses", False)
            },
            # an agent asking to join by itself (agentrequests.py): Markdown on belfry.<domain>
            **({"join_as_agent": f"{console}/agents.md"} if console else {}),
        },
        # how an agent asks to join (agentrequests.py): the instructions and the endpoint
        "agents_join": {"instructions": f"{console}/agents.md", "api": base + "/agent-requests"}
        if console
        else None,
    }
    return {k: v for k, v in doc.items() if v not in ("", None)}


def me(svc: Services, pubkey: str) -> dict[str, Any]:
    """Where the key stands: its passes (Keycast's key or one of the holder's own) and holder."""
    fields = [
        "id",
        "state",
        "tier",
        "date_start",
        "date_end",
        "partner_id",
        "payment_state",
        "cashu_amount",
    ]
    found: dict[int, dict[str, Any]] = {}
    # keycast_pubkey is set at activation; own_pubkey already when ordering with one's own key
    for field in ("keycast_pubkey", "own_pubkey"):
        for row in svc.odoo.search_read("belfry.pass", [[field, "=", pubkey]], fields):
            found[row["id"]] = row
    rows = sorted(found.values(), key=lambda r: r["id"], reverse=True)
    passes = [
        {
            "id": r["id"],
            "state": r["state"],
            "tier": r.get("tier") or None,
            "date_start": r.get("date_start") or None,
            "date_end": r.get("date_end") or None,
            "payment": r.get("payment_state") or None,
            # the village tokens minted onto the pass at activation (in a wallet once collected)
            "tokens": r.get("cashu_amount") or 0,
        }
        for r in rows
    ]
    active = next((r for r in rows if r["state"] == "active"), None)
    partner_id = m2o_id((active or (rows[0] if rows else {})).get("partner_id"))
    partner_fields = ["id", "email", "belfry_member_number", "belfry_authentik_user_id"]
    partner: dict[str, Any] = {}
    if partner_id:
        partner = svc.odoo.read_one("res.partner", partner_id, partner_fields) or {}
    else:
        # no pass yet: the contact whose address this key proved (/api/email-code)
        found_partners = svc.odoo.search_read(
            "res.partner", [["belfry_verified_pubkey", "=", pubkey]], partner_fields, limit=1
        )
        partner = found_partners[0] if found_partners else {}
    number = partner.get("belfry_member_number") or ""
    user_pk = partner.get("belfry_authentik_user_id")
    steward = bool(active) and stewards.is_steward(svc, partner.get("id") or partner_id, user_pk)
    return {
        "pubkey": pubkey,
        "npub": hex_to_npub(pubkey),
        "member": active is not None,
        "steward": steward,
        "nip05": member_nip05(svc, partner_id, number, pubkey) if active else None,
        # the address of the contact behind the passes or the one this key proved by e-mail
        "email": partner.get("email") or None,
        "passes": passes,
    }


def member_nip05(
    svc: Services, partner_id: int | None, number: str = "", pubkey: str = ""
) -> str | None:
    """The member's address: their username in the signer (``<username>@<domain>``), else the
    member number (the username the signer gives a new account)."""
    if partner_id:
        try:
            from . import community

            found = community.member_token(svc, int(partner_id))
            if found and (not pubkey or found[0] == pubkey):
                name = (svc.keycast.get_profile(found[1]) or {}).get("username")
                if name:
                    return f"{name}@{svc.settings.nip05_domain}"
        except Exception as exc:  # noqa: BLE001 — the signer not answering: the member number
            log.info("discovery: no username for partner %s: %s", partner_id, exc)
    return f"{number.lower()}@{svc.settings.nip05_domain}" if number else None


def allowed_origin(settings: Any, origin: str | None, svc: Services | None = None) -> str | None:
    """The app for all communities while it is on (multiapp.py), API_CORS_ORIGINS, the
    community's own domain (the apps the belfry installs live at
    https://<domain>/<name>/), plus the origin of every app an admin approved (apps.py)."""
    if not origin:
        return None
    from . import multiapp

    if multiapp.is_it(settings, origin.rstrip("/")):
        # the app for all of a person's communities: only the admins' switch decides, never the
        # configured origins, a wildcard or an app approval; and only its exact text
        ok = svc is not None and multiapp.is_it(settings, origin) and multiapp.enabled(svc)
        return origin if ok else None
    allowed = [o.strip().rstrip("/") for o in settings.api_cors_origins.split(",") if o.strip()]
    domain = getattr(settings, "nip05_domain", "") or ""
    if "." in domain:
        from .appshome import OWN_HOST

        allowed.append(f"https://{domain}")
        allowed += [f"https://{name}.{domain}" for name in OWN_HOST]  # chat.<domain>
        # the chat of an older name of the belfry keeps being served there (docs/domains.md)
        allowed += [f"https://{name}.{old}" for old in _also(settings) for name in OWN_HOST]
    if "*" in allowed:
        return "*"
    if origin.rstrip("/") in allowed:
        return origin
    if svc is not None:
        from . import apps

        try:
            for uri, a in apps.state(svc).items():
                u = httpx.URL(uri)
                if a["approved"] and origin.rstrip("/") == f"{u.scheme}://{u.netloc.decode()}":
                    return origin
        except Exception as exc:  # noqa: BLE001 — no relay: only the configured origins
            log.info("discovery: approved apps not readable: %s", exc)
    return None


# The website's previews (preview.<domain>, website.py) show anyone's draft site: untrusted
# content. They may call the sales API only (a draft shop page tries the checkout): those calls
# are signed per request (NIP-98) by a key made in the page, never by a cookie, and the answer
# never allows credentials. Paths as the app sees them: belfry.<domain>/api/v1/<name> is
# /api/<name> by then (console.map_host runs first).
PREVIEW_PATHS = re.compile(
    r"^/api/(?:products|codes/check|checkout|checkout/[^/]+|checkout/[^/]+/pay"
    # a pass someone gave away (gifts.py): read by its link's page
    r"|checkout/invite/[^/]+"
    # who bought passes to give away for an event (patrons.py): public
    r"|patrons"
    # a public form's proof of work (formguard.py)
    r"|form-challenge"
    # the belfry's charter (public, read only): an application form shows it (votc, 2026-12-15)
    r"|charter"
    r"|billing|offers|offers/[^/]+|events|events/[^/]+"
    # reading the public requests and an event's activity (webrequests.py); a comment is the
    # author's own, from the real site only: /requests/<id>/comments never matches
    r"|requests|requests/[^/]+|events/[^/]+/activity"
    # the website's own accounts (sitesessions.py): logging in with a code, the account's own
    # page, its profile, logging out. A preview's key is its own (another origin's storage): a
    # session made there is not the real site's. Still never a comment, an edit or a join
    r"|login/start|login/verify|site/me|site/profile|site/logout|site/notifications"
    # the session's own applications (eventthreads.py, read only): "My application" on a preview
    r"|me/applications|events/[^/]+/application"
    # people's profile pages (villagers.py): the public list and one profile (read only)
    r"|villagers|villagers/[^/]+)$"
)


def preview_origin(settings: Any, origin: str | None, path: str) -> str | None:
    """A preview's origin (preview.<domain>, <code>.preview.<domain>) for the sales endpoints
    and for reading events (the list and one event, whose tickets a checkout page shows): PREVIEW_PATHS; else None."""
    domain = getattr(settings, "nip05_domain", "") or ""
    if not origin or "." not in domain or not PREVIEW_PATHS.match(path):
        return None
    # one segment per [^/]+: /offers/<id>/decide (an admin's) and /codes never match
    from .website import is_preview_origin

    return origin if is_preview_origin(domain, origin) else None


def _chat_only(settings: Any, origin: str, path: str) -> bool:
    """Writes the chat makes and the community's website never does (inviting to co-host,
    cohost.py): no CORS for the apex (published sites run there) nor the previews."""
    from . import cards
    from .cohost import CHAT_ONLY

    domain = getattr(settings, "nip05_domain", "") or ""
    # printed cards too (cards.py): starting a group from one hands out a session
    from .website import is_preview_origin

    return bool(CHAT_ONLY.match(path) or cards.CHAT_ONLY.match(path)) and (
        origin.rstrip("/") == f"https://{domain}" or is_preview_origin(domain, origin)
    )


def cors_headers(origin: str) -> dict[str, str]:
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, PUT",
        "Access-Control-Allow-Headers": "Authorization, Content-Type, X-Thread-Key",
        # what a page's script may read of an answer: a replayed write (retries.py), and when
        # to ask again after a 503
        "Access-Control-Expose-Headers": "X-Belfry-Replayed, Retry-After",
        "Access-Control-Max-Age": "600",
        "Vary": "Origin",
    }


def _app_off(request: Request, origin: str) -> Response:
    """The app for all communities, on a belfry that does not accept it (docs/multi-app.md §2):
    nothing of the endpoint runs; the page may read why."""
    from . import multiapp

    if request.method == "OPTIONS" and request.headers.get("access-control-request-method"):
        # not kept: turning the app on works at once
        headers = {**cors_headers(origin), "Access-Control-Max-Age": "0"}
        return Response(status_code=204, headers=headers)
    name = request.app.state.services.settings.community_name or "This community"
    return JSONResponse(
        {
            "error": multiapp.OFF_ERROR,
            "message": f"{name} doesn't accept this app yet. Open its own chat.",
        },
        status_code=403,
        headers={**cors_headers(origin), "Cache-Control": "no-store"},
    )


def chat_session(svc: Any, r: dict[str, Any], names: set[str] | None = None) -> bool:
    """Whether a signer session is one of the belfry's own chat clients (docs/sealed.md §6): the
    web chat on chat.<domain> or one of the phone apps. The signer keeps no client id: what
    tells is the name the belfry gave the connection when it made it (apps.chat_names; no other
    app's session is ever given one of them, apps.session_label) and, when the signer recorded
    where the session was opened from, that it is the chat's own address."""
    from . import apps
    from .appshome import app_url

    name, _ = device.split(r.get("application_name"))
    if name not in (apps.chat_names(svc) if names is None else names):
        return False
    # "" for a session made without an origin (the guests' and the buyers' chat sessions, and
    # every session of a signer that keeps none); else the chat's own address, or the phone
    # apps' (apps.origin_of)
    origin = apps.home_uri(svc, str(r.get("redirect_origin") or "").rstrip("/"))
    return origin in ("", app_url(svc.settings, "chat").rstrip("/"), *apps.NATIVE_APPS)


def _session_rows(svc: Any, rows: list[dict[str, Any]], keep: tuple[str, ...]) -> list[dict]:
    """The signer's sessions as /api/me/sessions gives them: the kept fields, ``device`` split
    off the name, and ``chat`` (the phone apps decode this list strictly: fields are only
    ever added). A chat session that named its device itself (sessionnames.py) shows that one;
    ``chat`` is decided on the signer's name and origin alone."""
    from . import apps, sessionnames

    names = apps.chat_names(svc) if rows else set()
    kept = sessionnames.stored(
        svc, [str(r.get("client_pubkey") or "").lower() for r in rows if r.get("client_pubkey")]
    )
    out = []
    for r in rows:
        row = {**_session_row(r, keep), "chat": chat_session(svc, r, names)}
        named = kept.get(str(r.get("client_pubkey") or "").lower())
        if named and row["chat"]:
            row["device"] = named
        out.append(row)
    return out


def _revoked_and_by(
    svc: Any, token: str, bunker: str, by: str | None
) -> tuple[str | None, str | None]:
    """(the client key of the session BUNKER, the name of the caller's own session BY), from
    the account's sessions before the revoke; either None when not known."""
    try:
        rows = list(svc.keycast.list_sessions(token))
    except Exception as exc:  # noqa: BLE001 — the revoke goes on
        log.info("sessions: not read before a revoke: %r", exc)
        return None, None
    client, name = "", ""
    for r in rows:
        key = str(r.get("client_pubkey") or "").lower()
        if r.get("bunker_pubkey") == bunker:
            client = key
        elif by and key == by and not name:
            from . import sessionnames

            name = device.join(*sessionnames.shown(svc, r))
    return (client if re.fullmatch(r"[0-9a-f]{64}", client) else None), (name or None)


def _website_rows(svc: Any, partner: int) -> list[dict[str, Any]]:
    """The member's sign-ins on the community's website (sitesessions.py), for their owner only:
    their keys can stand on the published device list (docs/event-applications.md §10), where
    an app can't tell what they are. Beside ``sessions``, never in it: they have no connection
    in the signer, and the phone apps decode that list strictly."""
    site_list = getattr(svc.odoo, "site_list", None)
    if not callable(site_list):
        return []
    from . import sitesessions

    domain = getattr(svc.settings, "nip05_domain", "") or ""
    live = time.time() - sitesessions.IDLE_DAYS * 86400
    return [
        {
            "client_pubkey": r["key"],
            "website": domain,
            "device": r.get("label") or "",
            "created_at": int(r["created"]),
            "last_activity": int(r.get("used") or r["created"]),
        }
        for r in site_list(partner)
        if (r.get("used") or 0) >= live
    ]


def _website_ended(svc: Any, partner: int, key: str) -> bool:
    """End one website sign-in of this member; False when KEY is none of theirs."""
    site_get = getattr(svc.odoo, "site_get", None)
    found = site_get(key) if callable(site_get) else None
    if not found or found["partner_id"] != partner:
        return False
    svc.odoo.site_drop(key=key)
    return True


def _session_row(r: dict[str, Any], keep: tuple[str, ...]) -> dict[str, Any]:
    row = {k: r.get(k) for k in keep}
    row["application_name"], row["device"] = device.split(r.get("application_name"))
    return row


def register(app: FastAPI) -> None:
    """Mount /.well-known/belfry.json, /api/me and the CORS of /api/* (create_app calls this)."""

    @app.middleware("http")
    async def api_cors(request: Request, call_next):
        from . import multiapp

        path = request.url.path
        sent = request.headers.get("origin")
        multi = False
        if path == WELL_KNOWN:
            origin: str | None = "*"
        elif path.startswith("/api/"):
            settings = request.app.state.services.settings
            origin = await run_in_threadpool(
                allowed_origin, settings, sent, request.app.state.services
            )
            multi = multiapp.is_it(settings, sent)
            if multi and not origin:
                return _app_off(request, str(sent))
            origin = origin or preview_origin(settings, sent, path)
            if origin and _chat_only(settings, origin, path):
                origin = None
        else:
            return await call_next(request)
        if request.method == "OPTIONS" and request.headers.get("access-control-request-method"):
            if not origin:
                return Response(status_code=403)
            return Response(status_code=204, headers=cors_headers(origin))
        with multiapp.speaking_for(multi):  # what a session made by this request is called
            response = await call_next(request)
        if origin:
            had = [v.strip() for v in response.headers.get("vary", "").split(",") if v.strip()]
            response.headers.update(cors_headers(origin))
            if had:  # what the answer varies on already stays (villagers.py: Authorization)
                vary = list(dict.fromkeys(had + ["Origin"]))
                response.headers["Vary"] = ", ".join(vary)
        return response

    @app.get(WELL_KNOWN)
    async def well_known(request: Request) -> JSONResponse:
        services = request.app.state.services
        doc = document(services.settings)
        # asked through an older name (docs/domains.md): everything above is the primary's
        if was := moved(services.settings, request.headers):
            doc["moved"] = was
        # docs/multi-app.md: the app for all of a person's communities, when an admin accepts it
        try:
            from . import multiapp

            if await run_in_threadpool(multiapp.enabled, services):
                doc["multi_app"] = multiapp.origin(services.settings)
        except Exception as exc:  # noqa: BLE001
            log.warning("belfry.json: multi_app unknown: %s", exc)
        # the community's admins (keys): they administer every channel too (zooid patch 0003)
        try:
            from . import apps

            admins = sorted(await run_in_threadpool(apps.admin_pubkeys, services))
            if admins:
                doc["admins"] = admins
        except Exception as exc:  # noqa: BLE001 — the document must answer anyway
            log.warning("belfry.json: admins unknown: %s", exc)
        # the branding admins set (branding.py): logo, cover, colours
        try:
            from . import branding

            brand = {
                k: v
                for k, v in (await run_in_threadpool(branding.current, services)).items()
                if v and k != "name"
            }
            if brand:
                doc["branding"] = brand
        except Exception as exc:  # noqa: BLE001
            log.warning("belfry.json: branding unknown: %s", exc)
        # the charter (charter.py): whether it has agreements, so a phone that can't read the
        # group knows whether joining has that step; left out while the relay can't say
        try:
            from . import charter

            has = await run_in_threadpool(charter.known, services)
            if has is not None:
                doc["charter"] = has
        except Exception as exc:  # noqa: BLE001
            log.warning("belfry.json: charter unknown: %s", exc)
        # members' own agents (agents.py): agent key → its member's key
        owners = getattr(services.odoo, "agent_owners", None)
        if owners is not None:
            try:
                found = await run_in_threadpool(owners)
                if found:
                    doc["agents"] = found
            except Exception as exc:  # noqa: BLE001
                log.warning("belfry.json: agents unknown: %s", exc)
            # the names members gave their agents (agents.py); "agents" stays as it was
            try:
                from . import agents as agents_mod

                named = await run_in_threadpool(agents_mod.given_names, services)
                live = doc.get("agents") or {}
                named = {a: n for a, n in named.items() if a in live}
                if named:
                    doc["agent_names"] = named
                # and the pictures (agentcare.py): lists draw them. Descriptions are for a
                # profile, longer, and members' business: whois has them, not this public file
                from . import agentcare

                faces = await run_in_threadpool(agentcare.pictures, services)
                faces = {a: p for a, p in faces.items() if a in live}
                if faces:
                    doc["agent_pictures"] = faces
            except Exception as exc:  # noqa: BLE001
                log.warning("belfry.json: agent names unknown: %s", exc)
        # the agents this belfry runs (docs/belfry-agents.md §13): a private conversation with
        # one goes through the belfry, and apps show the single lock
        try:
            from . import belfryagents

            run = await run_in_threadpool(belfryagents.run_keys, services)
            if run:
                doc["agents_run"] = run
                # what each runs on (MSG-110): the lock sheet names it under the agent's name
                held = await run_in_threadpool(belfryagents.run_models, services)
                doc["agents_run_models"] = {k: held[k] for k in run if k in held}
        except Exception as exc:  # noqa: BLE001
            log.warning("belfry.json: agents_run unknown: %s", exc)
        # /apply/status takes "peek": an older belfry would hand out the session instead
        # (docs/membership.md)
        doc["apply_peek"] = True
        # applications to an event are records with an encrypted thread here
        # (docs/event-applications.md §14): apps apply the thread way, never with a 9021
        try:
            from . import events as events_mod

            if events_mod.threads_here(services):
                doc["event_applications"] = "thread"
                me = await run_in_threadpool(groups_relay_self, services.settings)
                if me:
                    doc["groups_relay_self"] = me
        except Exception as exc:  # noqa: BLE001
            log.warning("belfry.json: event applications unknown: %s", exc)
        # personas (ONB-98): apps leave these keys out unless a steward turned Show personas on
        try:
            from . import personas

            ghosts = await run_in_threadpool(personas.keys, services)
            if ghosts:
                doc["personas"] = sorted(ghosts)
        except Exception as exc:  # noqa: BLE001
            log.warning("belfry.json: personas unknown: %s", exc)
        # admins and agents change at once when someone changes them: clients revalidate every
        # time (cheap: 304 when nothing changed) instead of keeping a copy for 5 minutes
        body = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
        etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
        headers = {"Cache-Control": "no-cache", "ETag": etag}
        if etag in (request.headers.get("if-none-match") or ""):
            return Response(status_code=304, headers=headers)
        return Response(body, media_type="application/json", headers=headers)

    async def session_owner(
        request: Request, method: str, path: str, body: bytes
    ) -> tuple[int, str]:
        services: Services = request.app.state.services
        pubkey = authenticate(
            services,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            method,
            path,
            body,
        )
        from . import community
        from .holder_invites import holder

        partner = (await run_in_threadpool(holder, services, pubkey))["partner_id"]
        found = await run_in_threadpool(community.member_token, services, partner)
        if found is None or found[0] != pubkey:
            raise ApiError(409, "own_key", "This key is your own: its sessions are not here.")
        return partner, found[1], pubkey

    @app.get(SESSIONS)
    async def api_sessions(request: Request) -> JSONResponse:
        """The signed-in member's sessions (NIP-46 connections in the signer), NIP-98."""
        services: Services = request.app.state.services
        partner, token, _ = await session_owner(request, "GET", SESSIONS, b"")
        rows = await run_in_threadpool(services.keycast.list_sessions, token)
        from . import appsignin

        # the sign-ins of apps that sign over HTTP only (no connection in the signer)
        rows = await run_in_threadpool(appsignin.with_grants, services, partner, rows)
        keep = (
            "application_name",
            "redirect_origin",
            "bunker_pubkey",
            "client_pubkey",
            "created_at",
            "last_activity",
            "activity_count",
        )
        shown = await run_in_threadpool(_session_rows, services, rows, keep)
        return JSONResponse(
            {
                "sessions": shown,
                "website": await run_in_threadpool(_website_rows, services, partner),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post(SESSIONS + "/revoke")
    async def api_sessions_revoke(request: Request) -> JSONResponse:
        services: Services = request.app.state.services
        body = await request.body()
        partner, token, account = await session_owner(request, "POST", SESSIONS + "/revoke", body)
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        bunker = str(data.get("bunker_pubkey", ""))
        site = data.get("client_pubkey")
        if not bunker and isinstance(site, str) and re.fullmatch(r"[0-9a-f]{64}", site):
            # a sign-in on the website: no connection in the signer, only its key
            if not await run_in_threadpool(_website_ended, services, partner, site):
                raise ApiError(404, "unknown", "You have no such sign-in on the website.")
            from . import devices

            try:
                await run_in_threadpool(
                    devices.ended, services, token, site, None, account, devices.YOU
                )
            except Exception as exc:  # noqa: BLE001 — the sign-out itself is done
                log.warning("sessions: the removed website sign-in not recorded: %r", exc)
            return JSONResponse({"state": "revoked"})
        if not re.fullmatch(r"[0-9a-f]{64}", bunker):
            raise ApiError(422, "invalid", "bunker_pubkey: 64 hex characters")
        # docs/encrypted.md §16.6: the caller's own device (its session's client key), so the
        # removed device can be told which device removed it
        by = data.get("by")
        if by is not None and not (isinstance(by, str) and re.fullmatch(r"[0-9a-f]{64}", by)):
            raise ApiError(422, "invalid", "by: the client key of one of your sessions, 64 hex")
        from . import devices

        client, by_name = await run_in_threadpool(_revoked_and_by, services, token, bunker, by)
        from . import appsignin

        # the app's sign-in first: it ends even when the signer does not answer; and its
        # store failing never stops the sign-out itself
        try:
            await run_in_threadpool(appsignin.session_revoked, services, partner, bunker)
        except Exception as exc:  # noqa: BLE001 — the signer's revoke below is what counts
            log.warning("sessions: the apps' sign-ins of a signed-out session not ended: %s", exc)
        await run_in_threadpool(services.keycast.revoke_session, token, bunker)
        try:
            await run_in_threadpool(
                devices.ended, services, token, client, by_name, account, devices.YOU
            )
        except Exception as exc:  # noqa: BLE001 — the sign-out itself is done
            log.warning("sessions: the removed device not recorded: %r", exc)
        return JSONResponse({"state": "revoked"})

    @app.get(ME)
    async def api_me(request: Request) -> JSONResponse:
        services: Services = request.app.state.services
        pubkey = authenticate(
            services,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            "GET",
            ME,
            b"",
        )
        data = await run_in_threadpool(me, services, pubkey)
        return JSONResponse(data, headers={"Cache-Control": "no-store"})


def _code(settings: Any) -> dict[str, str]:
    """The code this belfry runs (version.json, written by the host's belfry command)."""
    from .setup import read_json, setup_dir

    folder = setup_dir(settings)
    v = read_json(folder / "version.json") if folder else {}
    return {k: str(v[k]) for k in ("short", "commit", "branch", "date") if v.get(k)}
