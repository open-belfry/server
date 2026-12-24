"""The members' pages: ``https://members.<domain>`` (MEMBERS_URL, docs/members-site.md, SRV-133…).

The owner, 2026-12-21: "Make sure there is a default members only website on members.domain
that requires you to connect as a member of the belfry, a member being defined as someone that
has ever been accepted / invited by someone else already a member of the belfry."

A host of its own, like the drop boxes' (drops.py). It answers three things and nothing else:

- its own sign-in (``/me/login``, the e-mail and 6-digit code page of passlogin.py), which makes
  a session of this host only (the claim ``host``: taken here, and nowhere else);
- to someone signed in who may enter (``may_enter``): the files an admin published, kept on
  the box (MEMBERS_SITE_DIR, ``current/``), or the default page while there are none;
- to someone signed in who may not: one fixed page.

A key may sign the request itself instead of a browser session (NIP-98, ``_signed_key``): an
agent's own key reads the same pages, with no session made. Signed out, every path leads to
the sign-in page; no content, and nothing of the address asked for, is ever shown. The pages
carry no API of the belfry, no pass, no console.

Publishing (``publish``): the whole content, or only some folders of it (``paths``), replaced
from a set of checked files; the version before is kept as one folder (``previous/``). By the
server's command (``belfry members-site publish DIR``) or by a belfry admin over the API
(``POST /api/members-site/publish``, a zip).

Off (no MEMBERS_URL, or a belfry that signs in with Authentik): no host, no belfry.json entry,
the API answers 404, and nothing here touches a request.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import fcntl
import html
import io
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import threading
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from .core import Services, m2o_id

log = logging.getLogger(__name__)

HOST_CLAIM = "members"  # a session made on this host says so, and is no session anywhere else
ON_HOST = "belfry_members"  # the request's scope: this request came in on the members' host
API = "/api/members-site/publish"
SIGN_IN_NOTE = "This part of the website is for members."

_SIGN_IN = {  # the sign-in of this host (passlogin.py): its page and the steps the page posts
    "/me/login",
    "/me/login/send",
    "/me/login/verify",
}  # no passkey here: the host serves scripts an admin published (passkeys.origins)
LOGOUT = "/me/logout"
_LOOK = ("/theme/", "/static/", "/brand/")  # the pages' stylesheets, scripts and logo
# The names at the top of the host that are the service's own (the sign-in, the look) or kept
# for it: no published file can live under them.
RESERVED = frozenset({"me", "static", "theme", "brand", "api"})

# One part of a path: letters, digits, ``.``, ``_`` and ``-``; never empty, never starting with a
# dot (so no ``.``, ``..``, ``.git``, ``.env``).
SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
MAX_PATH = 200
# After a sign-in here: a path of this host and nothing else (no query, no other host).
AFTER = re.compile(r"^/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/?)*$")

# What may be published, and how it is served. Text, Markdown, HTML, styles, scripts, images, PDF.
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".pdf": "application/pdf",
}
MAX_FILES = 2000
MAX_ZIP = 20 * 1024 * 1024  # the API's upload
MAX_TOTAL = 60 * 1024 * 1024  # the files of one version, unpacked (also the server's command)
MAX_FILE = 25 * 1024 * 1024
MAX_SCOPES = 10
# The API's whole request: the zip in base64 inside a little JSON. Refused from its
# Content-Length before a byte is read, and the read itself stops there.
MAX_BODY = MAX_ZIP * 4 // 3 + 64 * 1024
# The server's command: a tar of the folder (a header and padding per file on top of the files)
MAX_TAR = MAX_TOTAL + MAX_FILES * 2048 + 1024 * 1024

# As strict as the console's (infra/proxy/Caddyfile), and stricter on scripts: a published page
# runs scripts from files of this host only, never inline ones.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'self'; "
    "base-uri 'self'; object-src 'none'; frame-ancestors 'none'"
)
HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Robots-Tag": "noindex",
    "Content-Security-Policy": CSP,
    "Referrer-Policy": "no-referrer",
}


# ── the host ────────────────────────────────────────────────────────────────────────────────
def home(settings: Any) -> str:
    """``https://members.<domain>`` when the belfry has the members' pages, else "": no
    MEMBERS_URL (or one that is no http(s) address), or a belfry that signs in with Authentik
    (the sign-in page here is the belfry's own)."""
    url = (getattr(settings, "members_url", "") or "").strip().rstrip("/")
    own = (getattr(settings, "pass_signin", "") or "belfry").strip().lower() != "authentik"
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    if not own or parts.scheme not in ("https", "http") or not parts.netloc or "@" in parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def on_host(request: Request) -> bool:
    """This request came in on the members' host (``handle`` marked it)."""
    return bool(request.scope.get(ON_HOST))


def after(request: Request) -> str:
    """Where a sign-in on this host goes on to: the page asked for before it, kept in the
    sign-in's cookie; anything that is not a plain path of this host is the front page."""
    from . import passlogin

    to = request.cookies.get(passlogin.NEXT) or ""
    return to if _plain_path(to) else "/"


def _plain_path(path: str) -> bool:
    return (
        len(path) <= MAX_PATH
        and bool(AFTER.match(path))
        and "//" not in path
        and not path.startswith("/me/")
    )


# ── who gets in ─────────────────────────────────────────────────────────────────────────────
# A pass that ended without anybody taking the person out still says "was accepted once": it
# expired, or the register closed it for its own bookkeeping.
ENDED_QUIETLY = frozenset(
    {
        "became a member",  # guests.became_member: the guest passes of someone now a member
        "signed in with their own account",  # guests: the placeholder of a guest who had one
        "moved to the account of the same address",  # sales: two contacts of one person
    }
)
# A pass an admin, a steward or (for an agent) its member closed: the person was taken out.
REMOVED = frozenset(
    {
        "removed by an admin",  # console.remove_member
        "steward",  # the steward's page and POST /admin/passes/<id>/revoke
        "agent removed by a steward",  # belfryagents
        "removed by its member",  # agents: a member took their own agent out
    }
)
# A pass closed because its money went back.
MONEY = frozenset({"refund", "refunded", "chargeback", "credit note"})
APPROVED = ("approved", "paid", "in")  # an application to an event a host said yes to
_PASS_FIELDS = (
    "partner_id",
    "state",
    "tier",
    "keycast_pubkey",
    "own_pubkey",
    "revoke_reason",
    "guest_inviter",
    "guest_agent",
)
DEPTH = 6  # how far "invited by someone who was invited by…" is followed
CACHE_SECONDS = 30.0
_cache: dict[int, tuple[float, bool]] = {}
_cache_lock = threading.Lock()


def forget() -> None:
    """Nothing kept from before (tests; and after a change that must show at once)."""
    with _cache_lock:
        _cache.clear()
    with _out_lock:
        _out.clear()


def is_admin(svc: Services, partner_id: int) -> bool:
    """PARTNER, this very contact, is one of the belfry's admins today: the check the console
    makes (console.viewer). On a belfry with its own signer the register's flag on the contact
    (stewards.is_steward); with Authentik a member (an active pass) whose address is in the
    stewards group. Never "any contact that carries an admin's address"."""
    from . import console, mypass, stewards

    try:
        if stewards.own(svc):
            return stewards.is_steward(svc, int(partner_id))
        row = mypass.partner_pass(svc, int(partner_id))
        if not row or row.get("state") != "active" or row.get("tier") == "guest":
            return False
        contact = svc.odoo.read_one("res.partner", int(partner_id), ["email"]) or {}
    except Exception as exc:  # noqa: BLE001 — unreadable: not an admin here
        log.warning("members' pages: contact not readable: %s", type(exc).__name__)
        return False
    email = (contact.get("email") or "").strip().lower()
    return bool(email) and email in console.admin_emails(svc)


def may_enter(svc: Services, partner_id: int | None) -> bool:
    """Whether this person reads the members' pages.

    The rule (the owner, 2026-12-21): a member is "someone that has ever been accepted /
    invited by someone else already a member of the belfry". Read from the register:

    IN
    - an admin of the belfry (``res.partner.belfry_steward``, or the stewards list): the first
      admin was accepted by nobody, and is where every chain of invitations starts;
    - anyone who holds or has held a pass of a member tier (any ``belfry.pass.tier`` but
      ``guest``): a member (invited by a member's link, added by an admin, an application an
      admin accepted, a printed card that brings people in as members, a membership sold by the
      belfry), an admin, a member's own agent (tier ``agent``);
    - a guest a member invited: a guest pass whose ``guest_inviter`` is the key of a person
      who is or ever was a member in this sense (a channel's guest link, "add to this channel",
      a meeting's guest held by a member, an agent invited as a guest, a printed card's guests
      when the person who started the card counts);
    - someone whose address came from an earlier contact of theirs (``belfry_email_moved_to``,
      sales.confirm) that may enter;
    - a guest a host accepted: an application to an event recorded at the belfry (the
      ``applications`` table of events.sqlite) for one of the person's keys, in state approved,
      paid or in, with the host who decided (``decided_by``) someone who is or ever was a
      member in this sense.

    "Ever": what happens to the inviter (or the host) afterwards changes nothing for the people
    they brought in. An inviter an admin removed later is out themselves; their guests stay.
    Only a person's OWN removal puts that person out.

    An agent (a member's own, or one invited as a guest) is in only while its pass is active.

    A pass counts while it is ``active``, and still once it is ``expired`` or was closed by the
    register's own bookkeeping (ENDED_QUIETLY): "ever" accepted. A ``pending`` pass (nobody
    accepted yet, or the address is not confirmed) never counts.

    OUT
    - accounts nobody accepted: someone who wrote on a public page of the website or opened a
      request (``web_guest``: a guest pass with no inviter), the reader of a printed card's
      topic, an applicant to the belfry not yet accepted (no pass at all), an applicant to an
      event not yet accepted (a pending pass);
    - a ticket taken or bought without a host's decision (a guest pass of an event with no
      inviter and no approved application), a pass given away by a buyer's link;
    - someone taken out: once any of their passes was closed by an admin, a steward or, for an
      agent, its member (REMOVED), what they held before no longer counts. Only a pass that is
      active today (they were let in again) brings them back;
    - a pass closed for money (refund, chargeback, credit note) or for any reason this module
      does not know: it does not count.

    Could not be decided from the register, so read strictly (OUT):
    - a host's yes to an old-style join request (a 9021 on the groups relay, answered by a
      9000): it leaves no record at the belfry, and looks the same as a free ticket taken by
      oneself;
    - being let into a channel or a group by its steward (a 9000 on the relay): no pass is made
      for it; the person already has whatever standing their own passes give;
    - being removed from one channel or group (a 9001 on the relay): the register does not
      know, so it changes nothing here;
    - a person whose passes had all ended before an admin "removed" them in the console: that
      removal closes active passes only and leaves no mark, so they still count as accepted
      once.

    The answer is kept for CACHE_SECONDS per person."""
    if not partner_id:
        return False
    pid = int(partner_id)
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(pid)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        allowed = _enters(svc, pid, set(), DEPTH)
    except Exception as exc:  # noqa: BLE001 — the register can't be read: nobody is let in
        log.warning("members' pages: the register could not be read: %s", type(exc).__name__)
        return False
    with _cache_lock:
        if len(_cache) > 5000:
            _cache.clear()
        _cache[pid] = (now, allowed)
    return allowed


def _passes(svc: Services, domain: list[list[Any]]) -> list[dict[str, Any]]:
    from . import core

    return svc.odoo.search_read("belfry.pass", domain, core.pass_fields(svc, *_PASS_FIELDS))


def _counts(p: dict[str, Any]) -> bool:
    """This pass says "accepted", today or once (see may_enter). An agent's says it only while
    it is active: an agent reads for its member, so it is out when the member leaves."""
    state = p.get("state")
    if p.get("tier") == "agent" or p.get("guest_agent"):
        return state == "active"
    if state in ("active", "expired"):
        return True
    return state == "revoked" and (p.get("revoke_reason") or "") in ENDED_QUIETLY


def _was_removed(p: dict[str, Any]) -> bool:
    return p.get("state") == "revoked" and (p.get("revoke_reason") or "") in REMOVED


def _enters(svc: Services, pid: int, seen: set[int], depth: int, ever: bool = False) -> bool:
    """PID may enter today; with EVER: PID is or ever was a member in the owner's sense (asked
    of an inviter or a host: their own later removal does not undo whom they brought in)."""
    if pid in seen or depth < 0:
        return False  # a circle of invitations lets nobody in by itself
    seen = seen | {pid}
    if is_admin(svc, pid):
        return True
    rows = [
        p for p in _passes(svc, [["partner_id", "=", pid]]) if m2o_id(p.get("partner_id")) == pid
    ]
    accepted: list[dict[str, Any]] = []
    asked: dict[str, bool] = {}

    def invited(key: str) -> bool:
        if key not in asked:
            asked[key] = _key_enters(svc, key, seen, depth - 1)
        return asked[key]

    keys = {k for p in rows for k in (p.get("keycast_pubkey"), p.get("own_pubkey")) if k}
    hosted = _approved_by(svc, keys)
    for p in rows:
        # a pass an admin closed had been a pass before: it still says "was accepted once"
        # when the question is about an inviter, never about the person themselves
        if not (_counts(p) or (ever and _was_removed(p))):
            continue
        if (p.get("tier") or "member") != "guest":
            accepted.append(p)
        elif (p.get("guest_inviter") and invited(str(p["guest_inviter"]))) or any(
            invited(h) for h in hosted
        ):
            accepted.append(p)
    if ever:
        return bool(accepted) or _before_moving(svc, pid, seen, depth)
    if any(p.get("state") == "active" for p in accepted):
        return True
    if any(_was_removed(p) for p in rows):
        return False
    return bool(accepted) or _before_moving(svc, pid, seen, depth)


def _before_moving(svc: Services, pid: int, seen: set[int], depth: int) -> bool:
    """The contact whose address became this one's (sales.confirm: they held their own key then,
    and bought from a new browser) is the same person: what they were still counts, by the same
    rules, so not when they were taken out."""
    from . import invite

    if not invite.own(svc):
        return False
    old = svc.odoo.search_read("res.partner", [["belfry_email_moved_to", "=", pid]], ["id"])
    return any(_enters(svc, int(r["id"]), seen, depth - 1) for r in old)


def _key_enters(svc: Services, pubkey: str, seen: set[int], depth: int) -> bool:
    """The person who holds (or held) PUBKEY is or ever was a member: an inviter, a host."""
    if not re.fullmatch(r"[0-9a-f]{64}", pubkey or "") or depth < 0:
        return False
    partners = {
        m2o_id(p.get("partner_id"))
        for field in ("keycast_pubkey", "own_pubkey")
        for p in _passes(svc, [[field, "=", pubkey]])
    }
    return any(_enters(svc, int(p), seen, depth, ever=True) for p in partners if p)


def _approved_by(svc: Services, keys: set[str]) -> set[str]:
    """The hosts who said yes to an application to an event by one of KEYS (events.sqlite)."""
    from . import invite

    if not keys or not invite.own(svc):
        return set()
    try:
        from . import events

        marks = ",".join("?" for _ in keys)
        rows = events.store(svc).rows(
            f"SELECT state, decided_by FROM applications WHERE pubkey IN ({marks})",  # noqa: S608
            tuple(sorted(keys)),
        )
    except Exception as exc:  # noqa: BLE001 — no events here: nobody was accepted by a host
        log.warning("members' pages: applications not readable: %s", type(exc).__name__)
        return set()
    return {str(r["decided_by"]) for r in rows if r["state"] in APPROVED and r["decided_by"]}


def signin_member(svc: Services, email: str) -> dict[str, Any] | None:
    """Who may start a sign-in on this host with EMAIL: whoever signs in anywhere else (an
    active pass, an admin), and someone whose passes have all ended but who may enter: the same
    shape as apps.member_by_email. The key is the contact's (``belfry_npub``): the code step
    answers with it. Someone who may not enter and holds no active pass gets no code."""
    from . import apps, nostr

    member = apps.signin_member(svc, email)
    if member is not None:
        return member
    email = (email or "").strip().lower()
    if "@" not in email:
        return None
    for p in svc.odoo.search_read(
        "res.partner", [["email", "=ilike", email]], ["name", "email", "belfry_npub"], limit=5
    ):
        if (p.get("email") or "").strip().lower() != email:  # =ilike's wildcards
            continue
        try:
            pubkey = nostr.to_hex_pubkey(p.get("belfry_npub") or "")
        except ValueError:
            continue
        if pubkey and may_enter(svc, p["id"]):
            return {
                "partner": p["id"],
                "pubkey": pubkey,
                "name": p.get("name") or email.split("@")[0],
                "email": email,
            }
    return None


# ── the sign-in of this host: one answer, whoever asks ──────────────────────────────────────
# The send step says the same thing, at once, for an address nobody has, for somebody who was
# never accepted and for a former member: who the address belongs to is looked up, and the code
# mailed, behind the answer. The code step then counts wrong tries the way the register does
# for a code that was really sent.
SEND_IN_BACKGROUND = True  # tests look at the mail right after the answer
SEND_WAIT = 15.0  # how long the code step waits for a send that is still on its way
_TRIES, _MINUTES = 5, 10  # register.CODE_TRIES, CODE_MINUTES


def send_code(svc: Services, f: dict[str, Any], email: str) -> dict[str, Any]:
    """The send step of the sign-in on this host. Always the same answer."""
    email = (email or "").strip().lower()[:254]
    f.pop("pending", None)
    f["asked"] = {"email": email, "tries": 0, "at": time.time()}

    def work() -> None:
        from . import sales

        try:
            member = signin_member(svc, email) or sales.pending_member(svc, email)
            if member is None:
                return
            f["pending"] = member
            try:
                svc.odoo.call(
                    "belfry.key.code",
                    "belfry_key_code_send",
                    [member["email"], f["session"], False],
                )
            except Exception as exc:  # noqa: BLE001 — not sent: the code step says "expired"
                log.warning("members' pages: a code was not sent: %s", type(exc).__name__)
        except Exception as exc:  # noqa: BLE001 — never a different answer for it
            log.warning("members' pages: sign-in lookup failed: %s", type(exc).__name__)

    if SEND_IN_BACKGROUND:
        t = threading.Thread(target=work, name="members-code", daemon=True)
        f["sending"] = t
        t.start()
    else:
        work()
    return {"to": email}


def verify_code(svc: Services, f: dict[str, Any], code: str) -> dict[str, Any]:
    """The code step on this host: the member the right code signs in, or ConnectError with the
    words the register's own answers get (connect.verify_code), also when no code was ever
    sent to the address."""
    from . import connect

    t = f.get("sending")
    if isinstance(t, threading.Thread):
        t.join(SEND_WAIT)
    asked = f.get("asked")
    if not asked:
        raise connect.ConnectError(409, "Type your e-mail address first.")
    if f.get("pending"):
        return connect.verify_code(svc, f, code)
    if asked["tries"] >= _TRIES or time.time() - asked["at"] > _MINUTES * 60:
        raise connect.ConnectError(410, "That code expired. Send a new one.")
    asked["tries"] += 1
    left = _TRIES - asked["tries"]
    raise connect.ConnectError(
        422, f"That code is not right ({left} {'try' if left == 1 else 'tries'} left)."
    )


# Sessions of this host that signed out: their ids, until they would have ended anyway. Kept in
# the pages' folder too, so a restart does not bring a signed-out cookie back.
_OUT_FILE = ".signed-out.json"
_out_lock = threading.Lock()
_out: dict[str, dict[str, int]] = {}  # the folder ("" without one) → {session id: its end}


def _signed_out(settings: Any) -> dict[str, int]:
    base = folder(settings)
    key = str(base or "")
    if key not in _out:
        held: dict[str, int] = {}
        if base is not None:
            try:
                raw = json.loads((base / _OUT_FILE).read_text())
                held = {str(k): int(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
            except (OSError, ValueError, TypeError):
                held = {}
        _out[key] = held
    return _out[key]


def end_session(settings: Any, claims: dict[str, Any] | None) -> None:
    """This session of the host is over (signed out): its cookie is worth nothing from now."""
    sid = str((claims or {}).get("sid") or "")
    if not sid:
        return
    now = int(time.time())
    with _out_lock:
        held = _signed_out(settings)
        for k in [k for k, end in held.items() if end < now]:
            del held[k]
        held[sid] = int((claims or {}).get("exp") or now + 400 * 86400)
        base = folder(settings)
        if base is not None:
            try:
                base.mkdir(parents=True, exist_ok=True)
                tmp = base / f"{_OUT_FILE}.{secrets.token_hex(4)}"
                tmp.write_text(json.dumps(held))
                os.replace(tmp, base / _OUT_FILE)
            except OSError as exc:  # still ended for as long as this process runs
                log.error("members' pages: a sign-out was not written: %s", type(exc).__name__)


def session_ended(settings: Any, claims: dict[str, Any]) -> bool:
    """A session without an id is none; one that signed out is over."""
    sid = str(claims.get("sid") or "")
    if not sid:
        return True
    with _out_lock:
        return sid in _signed_out(settings)


def new_session_id() -> str:
    return secrets.token_urlsafe(12)


# ── the content ─────────────────────────────────────────────────────────────────────────────
class PublishError(Exception):
    """A version that is not published: a fixed code and words for whoever sent it."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def folder(settings: Any) -> Path | None:
    """Where the members' pages are kept (MEMBERS_SITE_DIR), or None when nowhere."""
    raw = (getattr(settings, "members_site_dir", "") or "").strip()
    return Path(raw) if raw else None


VERSIONS = "versions"  # every published version is a folder of its own in there


def _current(settings: Any) -> Path | None:
    """The folder of the version that is live, resolved ONCE: ``current`` is a link to a
    folder under ``versions/``, switched in one step by a publish, so whoever reads through the
    answer of this function sees one whole version, never half of two. None when nothing was
    published (or the link leads anywhere else)."""
    base = folder(settings)
    if base is None:
        return None
    link = base / "current"
    try:
        if not link.is_symlink():
            return link if link.is_dir() else None  # a folder from before versions: as it is
        real = Path(os.path.realpath(link))
        if real.parent == Path(os.path.realpath(base / VERSIONS)) and real.is_dir():
            return real
    except OSError:
        pass
    return None


def clean_path(name: str) -> str:
    """A file's path in the site (``/handbook/index.md``) from the name it came with, or raises
    PublishError ``invalid_path``: every part of SEGMENT, a known kind of file, not too long."""
    raw = str(name or "")
    if raw.startswith("./"):
        raw = raw[2:]
    bad = PublishError(
        422,
        "invalid_path",
        "A file's path is made of letters, digits, '.', '_' and '-', with no part starting "
        "with a dot, and ends in a kind of file the members' pages take.",
    )
    if not raw or raw.startswith("/") or "\\" in raw or "\x00" in raw or len(raw) > MAX_PATH:
        raise bad
    parts = raw.split("/")
    if not all(SEGMENT.fullmatch(p) for p in parts):
        raise bad
    if os.path.splitext(parts[-1])[1].lower() not in TYPES:
        raise PublishError(
            422,
            "invalid_type",
            "The members' pages take text, Markdown, HTML, CSS, JavaScript, images and PDF.",
        )
    if parts[0].lower() in RESERVED:  # the host hands these to the service itself
        raise PublishError(
            422,
            "invalid_path",
            "The names /me, /static, /theme, /brand and /api are the belfry's own on this "
            "host: no page can live there.",
        )
    return "/" + "/".join(parts)


def clean_scope(values: Any) -> list[str] | None:
    """``paths`` of a publish: folders (``/handbook/``) or single files (``/rules.md``) that are
    replaced; None for the whole site. Raises PublishError ``invalid_paths``."""
    from . import website

    try:
        scope = website.parse_paths(values)
    except website.PathsError as exc:
        raise PublishError(
            422,
            "invalid_paths",
            "paths: up to 10 folders ending with / (like /handbook/) or single files "
            "(like /rules.md).",
        ) from exc
    return scope


def files_from_zip(data: bytes) -> dict[str, bytes]:
    """The checked files of a zip (path → content). PublishError for one that is too big, has
    too many files, or holds a path or a kind of file that is not taken. Folders' own entries
    are skipped; nothing is ever written from here."""
    if len(data) > MAX_ZIP:
        raise PublishError(413, "too_large", "The zip is at most 20 MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, EOFError) as exc:
        raise PublishError(422, "invalid_zip", "That is not a zip file.") from exc
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise PublishError(413, "too_many", f"At most {MAX_FILES} files.")
        if not infos:
            raise PublishError(422, "empty", "The zip holds no file.")
        files: dict[str, bytes] = {}
        total = 0
        for info in infos:
            # a link in a zip (Unix mode S_IFLNK) is not a file of the site
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise PublishError(422, "invalid_path", "Links are not taken, only files.")
            path = clean_path(info.filename)
            total += info.file_size
            if info.file_size > MAX_FILE or total > MAX_TOTAL:
                raise PublishError(413, "too_large", "The files are too big once unpacked.")
            try:
                with archive.open(info) as f:
                    content = f.read(MAX_FILE + 1)
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as exc:
                raise PublishError(422, "invalid_zip", "A file of the zip can't be read.") from exc
            if len(content) > MAX_FILE:  # what the entry said about its size was not true
                raise PublishError(413, "too_large", "The files are too big once unpacked.")
            if path in files:
                raise PublishError(422, "invalid_path", "Two files of the zip have one path.")
            files[path] = content
    return files


def files_from_tar(data: bytes) -> dict[str, bytes]:
    """The checked files of a tar archive (the server's command pipes a folder in): as
    ``files_from_zip``, with dotfiles and whatever is no regular file left out silently, as the
    homepage's command does."""
    import tarfile

    if len(data) > MAX_TAR:
        raise PublishError(413, "too_large", "The files are too big.")
    files: dict[str, bytes] = {}
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                parts = [p for p in member.name.split("/") if p not in ("", ".")]
                if not parts or any(p.startswith(".") for p in parts):
                    continue
                path = clean_path("/".join(parts))
                total += member.size
                if member.size > MAX_FILE or total > MAX_TOTAL:
                    raise PublishError(413, "too_large", "The files are too big.")
                f = tar.extractfile(member)
                if f is not None:
                    content = f.read(MAX_FILE + 1)
                    if len(content) > MAX_FILE:
                        raise PublishError(413, "too_large", "The files are too big.")
                    files[path] = content
    except tarfile.TarError as exc:
        raise PublishError(422, "invalid_zip", "That is not an archive.") from exc
    if len(files) > MAX_FILES:
        raise PublishError(413, "too_many", f"At most {MAX_FILES} files.")
    if not files:
        raise PublishError(422, "empty", "No file to publish.")
    return files


def _in_scope(path: str, scope: list[str] | None) -> bool:
    from . import website

    return website.in_scope(path, scope)


def _tree(root: Path) -> dict[str, Path]:
    """Every file under ROOT by its path in the site."""
    out: dict[str, Path] = {}
    if not root.is_dir():
        return out
    for here, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if SEGMENT.fullmatch(d)]
        for n in names:
            full = Path(here) / n
            if SEGMENT.fullmatch(n) and full.is_file() and not full.is_symlink():
                out["/" + full.relative_to(root).as_posix()] = full
    return out


_publish_lock = threading.Lock()


@contextlib.contextmanager
def _locked(base: Path) -> Any:
    """One publish at a time, also between the service and the server's command (another
    process): a lock on a file of the folder."""
    with _publish_lock, open(base / ".lock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _clash(paths: set[str]) -> bool:
    """One of PATHS would have to be a file and a folder at once (``/a`` and ``/a/b.md``)."""
    for path in paths:
        parts = path.strip("/").split("/")
        if any("/" + "/".join(parts[:i]) in paths for i in range(1, len(parts))):
            return True
    return False


def _point(base: Path, name: str, target: Path) -> None:
    """``base/name`` is a link to TARGET from now, switched in one step."""
    tmp = base / f".link-{secrets.token_hex(6)}"
    os.symlink(os.path.relpath(target, base), tmp)
    os.replace(tmp, base / name)


def _moved() -> PublishError:
    return PublishError(
        409,
        "changed",
        "The members' pages changed since this page was opened. Look again, then decide.",
    )


def live_id(settings: Any) -> str:
    """The name of the version that is live, "" when there is none (``expect`` below)."""
    current = _current(settings)
    return current.name if current else ""


def kept_versions(settings: Any) -> list[dict[str, Any]]:
    """The live version and the one kept from before it: [{at, files, previous}] (``at`` None
    when its folder's name does not say)."""
    base = folder(settings)
    current = _current(settings)
    if base is None or current is None:
        return []
    found = [(current, False)]
    link = base / "previous"
    if link.is_symlink():
        real = Path(os.path.realpath(link))
        if real.is_dir() and real.parent == current.parent and real != current:
            found.append((real, True))
    out = []
    for root, previous in found:
        m = re.match(r"v-(\d{9,11})-", root.name)
        out.append(
            {"at": int(m.group(1)) if m else None, "files": len(_tree(root)), "previous": previous}
        )
    return out


def go_back(settings: Any, expect: str) -> dict[str, Any]:
    """The version kept from before is the live one again, and the live one is kept in its
    place (so going back can be undone). EXPECT: the live version the person was looking at."""
    base = folder(settings)
    if base is None:
        raise PublishError(409, "no_storage", "This belfry has no folder for members' pages.")
    try:
        with _locked(base):
            current = _current(settings)
            if current is None or current.name != expect:
                raise _moved()
            if len(kept_versions(settings)) < 2:
                raise PublishError(409, "no_previous", "There is no version kept from before.")
            before = Path(os.path.realpath(base / "previous"))
            _point(base, "current", before)  # what every reader sees, in one step
            _point(base, "previous", current)
            files = len(_tree(before))
            tmp = base / f".published-{secrets.token_hex(4)}"
            tmp.write_text(json.dumps({"at": int(time.time()), "files": files}))
            os.replace(tmp, base / "published.json")
    except OSError as exc:
        log.error("members' pages: not written: %s", type(exc).__name__)
        raise PublishError(500, "not_written", "The files could not be written.") from exc
    return {"files": files}


def publish(
    settings: Any, files: dict[str, bytes], scope: list[str] | None = None
) -> dict[str, Any]:
    """FILES (checked: files_from_zip / files_from_tar) become the members' pages. With SCOPE
    only those folders and files change: there, the new files replace what was (a file that is
    no longer sent goes away); everything else stays. The version before is kept (``previous``),
    the one before that is dropped. Returns {files, added, changed, removed, paths}.

    The new version is written whole into a folder of its own under ``versions/``; then the
    link ``current`` is switched to it in one step (os.replace), so a reader sees the old
    version or the new one, never a mix and never nothing. PublishError ``no_storage`` when the
    belfry has no folder for them, ``path_clash`` when a file would sit where a folder is."""
    base = folder(settings)
    if base is None:
        raise PublishError(409, "no_storage", "This belfry has no folder for members' pages.")
    for path in files:  # checked again where they are written: never trust the caller alone
        if clean_path(path.lstrip("/")) != path:
            raise PublishError(422, "invalid_path", "A file's path is not valid.")
    new = {p: c for p, c in files.items() if _in_scope(p, scope)}
    try:
        base.mkdir(parents=True, exist_ok=True)
        with _locked(base):
            versions = base / VERSIONS
            versions.mkdir(exist_ok=True)
            link = base / "current"
            if link.is_dir() and not link.is_symlink():  # a folder from before versions
                legacy = versions / f"v-{int(time.time())}-{secrets.token_hex(4)}-before"
                link.rename(legacy)
                _point(base, "current", legacy)
            current = _current(settings)
            live = _tree(current) if current else {}
            kept = (
                {} if scope is None else {p: f for p, f in live.items() if not _in_scope(p, scope)}
            )
            if len(kept) + len(new) > MAX_FILES:
                raise PublishError(413, "too_many", f"At most {MAX_FILES} files.")
            if _clash(set(kept) | set(new)):
                raise PublishError(
                    422,
                    "path_clash",
                    "A file and a folder would have the same name. Rename one of them, or "
                    "publish the whole site.",
                )
            old = {p: f for p, f in live.items() if _in_scope(p, scope)}
            added = sorted(set(new) - set(old))
            removed = sorted(set(old) - set(new))
            changed = sorted(p for p in new if p in old and old[p].read_bytes() != new[p])
            for stale in versions.glob(".new-*"):  # a publish that was cut short
                shutil.rmtree(stale, ignore_errors=True)
            fresh = versions / f".new-{secrets.token_hex(6)}"
            fresh.mkdir()
            for path, src in kept.items():
                dest = fresh / path.lstrip("/")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
            for path, content in new.items():
                dest = fresh / path.lstrip("/")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
            final = versions / f"v-{int(time.time())}-{secrets.token_hex(6)}"
            fresh.rename(final)
            if current is not None:
                _point(base, "previous", current)
            _point(base, "current", final)  # the one step every reader sees
            keep = {final.name, current.name if current is not None else ""}
            for other in versions.iterdir():  # one version back, no more
                if other.name not in keep:
                    shutil.rmtree(other, ignore_errors=True)
            tmp = base / f".published-{secrets.token_hex(4)}"
            tmp.write_text(json.dumps({"at": int(time.time()), "files": len(kept) + len(new)}))
            os.replace(tmp, base / "published.json")
    except OSError as exc:
        log.error("members' pages: not written: %s", type(exc).__name__)
        raise PublishError(500, "not_written", "The files could not be written.") from exc
    return {
        "files": len(kept) + len(new),
        "added": len(added),
        "changed": len(changed),
        "removed": len(removed),
        "paths": scope or [],
    }


def status(settings: Any) -> dict[str, Any]:
    """What the host serves: for ``belfry members-site status``."""
    base = folder(settings)
    current = _current(settings)
    files = _tree(current) if current else {}
    at = None
    if base is not None:
        try:
            at = int(json.loads((base / "published.json").read_text()).get("at") or 0) or None
        except (OSError, ValueError, AttributeError):
            at = None
    return {
        "url": home(settings),
        "folder": str(base) if base else "",
        "files": len(files),
        "published_at": at,
        "previous": bool(base and (base / "previous").is_dir()),
    }


def find(settings: Any, path: str) -> tuple[str, Path | str | None]:
    """What PATH of the host is: ("file", its Path) served as it is, ("markdown", its Path)
    rendered in the belfry's page, ("folder", the path with its /) to go to, ("empty", None)
    the front page of a site with nothing published, or ("none", None)."""
    root = _current(settings)  # resolved once: one whole version for this request
    # the parts as they were asked: no empty one (``//x``, ``/a//b``), so nothing built from
    # them can ever be read as another host's address
    if not path.startswith("/") or len(path) > MAX_PATH or "\\" in path:
        return "none", None
    parts = path[1:].split("/")
    if parts and parts[-1] == "":  # ``/`` and ``/folder/``
        parts = parts[:-1]
    if not all(SEGMENT.fullmatch(p) for p in parts):
        return "none", None
    has_files = bool(root) and root.is_dir() and any(root.iterdir())
    if not has_files:
        return ("empty", None) if not parts else ("none", None)
    assert root is not None
    top = root.resolve()
    target = root.joinpath(*parts)

    def inside(p: Path) -> bool:
        try:
            return p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(top)
        except OSError:
            return False

    if not parts or path.endswith("/"):
        for index, kind in (("index.html", "file"), ("index.md", "markdown")):
            if inside(target / index):
                return kind, target / index
        return "none", None
    if inside(target):
        ext = target.suffix.lower()
        if ext not in TYPES:
            return "none", None
        return ("markdown" if ext == ".md" else "file"), target
    if target.is_dir() and not target.is_symlink():
        return "folder", "/" + "/".join(parts) + "/"
    md = target.with_name(target.name + ".md")
    if inside(md):
        return "markdown", md
    return "none", None


# ── the pages ───────────────────────────────────────────────────────────────────────────────
def _name() -> str:
    from . import theme

    return theme.current().name


_SIGN_OUT = (
    '<form method="post" action="/me/logout" style="margin-top:28px">'
    '<button class="quiet" type="submit" style="background:none;border:0;padding:0;'
    'color:inherit;opacity:.7;text-decoration:underline;cursor:pointer;font:inherit">'
    "Sign out</button></form>"
)


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    """TITLE (plain words) and BODY (HTML) in the belfry's own page. Both are put in after the
    frame is made: the frame's renaming of the first belfry's name (theme.renamed) is for the
    service's own texts, and never runs over what somebody published."""
    from . import pages, theme

    t_mark, b_mark = f"belfrytitle{secrets.token_hex(8)}", f"belfrybody{secrets.token_hex(8)}"
    page = theme.frame(
        t_mark, f'<div class="card prose">{b_mark}</div>{pages.PAGE_STYLE}{_SIGN_OUT}'
    )
    page = page.replace(t_mark, html.escape(title)).replace(b_mark, body)
    return HTMLResponse(page, status_code=status, headers=HEADERS)


def default_page(svc: Services, admin: bool) -> HTMLResponse:
    name = html.escape(_name())
    how = ""
    if admin:
        from . import pages

        skill = f"{pages.skills_base(svc.settings)}/skills/members-site.md"
        how = (
            "<h2>How to publish</h2>"
            "<p>You are an admin of this belfry. Put the pages in a folder (Markdown or HTML, "
            "with an <code>index.md</code> or <code>index.html</code>), then on the server:</p>"
            "<p><code>belfry members-site publish FOLDER</code></p>"
            "<p>Or ask your agent to do it: "
            f'<a href="{html.escape(skill)}">the skill for members\' pages</a>.</p>'
        )
    return _page(
        "Members' pages",
        f"<h1>Members' pages</h1><p><strong>{name}</strong></p>"
        "<p>This is the members-only part of the website: only members who are signed in "
        "can read it. Nothing has been published here yet.</p>" + how,
    )


def not_member_page(svc: Services) -> HTMLResponse:
    domain = svc.settings.nip05_domain
    return _page(
        "For members",
        f"<h1>For members</h1><p>This part is for members of {html.escape(_name())}.</p>"
        f'<p><a class="btn" href="https://chat.{html.escape(domain)}/apply">Ask to join</a></p>',
        403,
    )


def not_found_page() -> HTMLResponse:
    return _page(
        "Not found",
        "<h1>Not found</h1><p>There is no such page here.</p>"
        '<p><a href="/">Members\' pages</a></p>',
        404,
    )


# A link of a published page that becomes a link: another page or file of this site, written
# relative (``rules.md``, ``../tech/vendors``, ``/handbook/``, ``#part``), or an https:// address.
# Nothing with a scheme of its own (javascript:, data:, mailto:), no other host without https.
_SITE_LINK = re.compile(r"^(?!//)[A-Za-z0-9._~/%-]*(#[A-Za-z0-9._~%-]*)?$")
_WEB_LINK = re.compile(r"^https://[^\s<>\"'\\]+$")


def page_link(url: str) -> str | None:
    """What a Markdown link's address becomes (pages.render ``links``): itself, or None."""
    if not url or len(url) > 2000:
        return None
    return url if _SITE_LINK.match(url) or _WEB_LINK.match(url) else None


def _markdown(file: Path) -> HTMLResponse:
    from . import pages

    title, body = pages.render(
        file.read_text(encoding="utf-8", errors="replace"), links=page_link, published=True
    )
    return _page(title or "Members' pages", body)


def _file(file: Path) -> Response:
    """The file, sent in pieces as it is read: never a whole file in memory."""
    kind = TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0]
    return FileResponse(file, media_type=kind or "application/octet-stream", headers=HEADERS)


def _session(request: Request) -> dict[str, Any] | None:
    """The session of this host on this request: one made here (HOST_CLAIM), else None."""
    from .mypass import SESSION_COOKIE, _verify

    services = request.app.state.services
    claims = _verify(services, request.cookies.get(SESSION_COOKIE), "session")
    if not claims or claims.get("host") != HOST_CLAIM:
        return None
    return None if session_ended(services.settings, claims) else claims


def partner_of_key(svc: Services, pubkey: str) -> int:
    """The contact of PUBKEY when that person may enter the pages, else 0. A key rides the pass
    that carries it (a member's, an agent's own key on its agent pass, a guest's), and only a
    pass that still counts (``_counts``): the key of a pass someone closed reads nothing, even
    when its person may still enter with another key or by signing in."""
    from . import core

    ids: set[int] = set()
    for field in ("keycast_pubkey", "own_pubkey"):
        try:
            rows = svc.odoo.search_read(
                "belfry.pass", [[field, "=", pubkey]], core.pass_fields(svc, *_PASS_FIELDS)
            )
        except Exception as exc:  # noqa: BLE001 — the register can't be read: nobody is let in
            log.warning("members' pages: the register could not be read: %s", type(exc).__name__)
            return 0
        ids |= {int(pid) for r in rows if _counts(r) and (pid := m2o_id(r.get("partner_id")))}
    return next((pid for pid in sorted(ids) if may_enter(svc, pid)), 0)


def _signed_key(svc: Services, request: Request) -> str:
    """The key that signed this request with NIP-98, or "" when it is not valid for this method
    and page. It makes no session: the page is served for that one request."""
    from .blossom import BlossomAuthError, parse_authorization
    from .wallet_tokens import AuthError, check_nip98

    base = home(svc.settings)
    path = request.scope.get("path") or "/"
    urls = [base + path]
    if path.endswith("/"):  # a client may sign a folder's address without its ending /
        urls.append((base + path).rstrip("/"))
    if path == "/":  # the front page is also the host's address itself
        urls.append(base)
    if request.url.query:
        urls += [u + "?" + request.url.query for u in list(urls)]
    try:
        event = parse_authorization(request.headers.get("authorization"))
        return check_nip98(event, request.method, urls)
    except (AuthError, BlossomAuthError) as exc:
        log.info("members' pages: NIP-98 refused: %s", exc)
        return ""


def _serve(svc: Services, partner: int, path: str) -> Response:
    if not may_enter(svc, partner):
        return not_member_page(svc)
    kind, what = find(svc.settings, path)
    if kind == "file":
        return _file(what)  # type: ignore[arg-type]
    if kind == "markdown":
        return _markdown(what)  # type: ignore[arg-type]
    if kind == "folder":
        return RedirectResponse(str(what), status_code=302, headers=HEADERS)
    if kind == "empty":
        return default_page(svc, is_admin(svc, partner))
    from . import notes

    # a member's note (docs/notes.md), where nothing is published; checked above: may enter
    return notes.members_page(svc, partner, path) or not_found_page()


def named(settings: Any, request: Request, label: str) -> bool:
    """The request asked for ``<label>.<one of the belfry's domains>`` (the name the proxy
    serves whatever the settings say): by its Host, or by the host the proxy's shim for an
    older domain passed on (X-Forwarded-Host)."""
    from . import domains

    try:
        own = {d for d in domains.names(settings) if d}
    except Exception:  # noqa: BLE001 — the domains can't be read: the domain of the names
        own = set()
    own.add(str(getattr(settings, "nip05_domain", "") or "").strip().lower())
    own.discard("")
    asked = [
        request.headers.get("host", ""),
        (request.headers.get("x-forwarded-host") or "").split(",")[0],
    ]
    for host in asked:
        host = host.strip().lower().rstrip(".")
        if host.count(":") == 1:
            host = host.rsplit(":", 1)[0]
        if any(host == f"{label}.{d}" for d in own):
            return True
    return False


async def handle(request: Request) -> Response | None:
    """The first thing every request meets (app.py). On the members' host: the answer, or None
    for what the routes serve there (the sign-in and the look). On every other host: None, after
    a session of this host was taken off the request (it is one here only), as a session of
    another host is taken off here."""
    from . import drops, passlogin
    from .mypass import SESSION_COOKIE, _secure, _verify

    services: Services = request.app.state.services
    base = home(services.settings)
    here = bool(base) and (
        request.headers.get("host", "").lower() == urllib.parse.urlsplit(base).netloc.lower()
    )
    if not base and named(services.settings, request, "members"):
        # the feature is off and the proxy still knows the name: the host answers nothing,
        # before any route of the service (it must never be one more door to them)
        return PlainTextResponse("Not found", status_code=404)
    raw = request.cookies.get(SESSION_COOKIE)
    if raw:
        claims = _verify(services, raw, "session")
        made_here = bool(claims) and claims.get("host") == HOST_CLAIM
        if made_here != here:
            drops._without_cookie(request.scope, SESSION_COOKIE)
            raw = None
    if not here:
        return None
    request.scope[ON_HOST] = True
    path = request.scope["path"]
    if path.startswith(_LOOK) or path in _SIGN_IN:
        return None
    if path == LOGOUT and request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != base:
            return PlainTextResponse("Wrong origin.", status_code=403, headers=HEADERS)
        if raw:  # over on the server as well: the cookie is worth nothing from now
            claims = _verify(services, raw, "session")
            await run_in_threadpool(end_session, services.settings, claims)
        out = RedirectResponse("/", status_code=303, headers=HEADERS)
        out.delete_cookie(SESSION_COOKIE, path="/")
        return out
    top = path.split("/", 2)[1] if path.startswith("/") else ""
    if request.method not in ("GET", "HEAD") or top.lower() in RESERVED:
        # nothing else of the service answers on this host: no API, no pass, no console
        return PlainTextResponse("Not found", status_code=404, headers=HEADERS)
    auth = request.headers.get("authorization") or ""
    if auth[:6].lower() == "nostr ":
        # an agent (or any key that may enter) instead of a browser session: NIP-98, no session
        key = await run_in_threadpool(_signed_key, services, request)
        if not key:
            return _page(
                "Sign in",
                "<h1>Sign in</h1><p>This key may not read this page.</p>",
                401,
            )
        partner = await run_in_threadpool(partner_of_key, services, key)
        return await run_in_threadpool(_serve, services, partner, path)
    sess = _session(request) if raw else None
    if sess is None:
        # signed out: the sign-in page, whatever was asked for; the path is kept for after it
        # (only a plain path of this host; never shown)
        out = RedirectResponse("/me/login", status_code=303, headers=HEADERS)
        if _plain_path(path) and path != "/":
            out.set_cookie(
                passlogin.NEXT,
                path,
                max_age=passlogin.SECONDS,
                httponly=True,
                secure=_secure(services),
                samesite="lax",
                path="/me",
            )
        else:
            out.delete_cookie(passlogin.NEXT, path="/me")
        return out
    return await run_in_threadpool(_serve, services, int(sess["partner"]), path)


# ── publishing over the API ─────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import retries
    from .holder_invites import ApiError, authenticate

    @app.post(API)
    @retries.repeatable
    async def api_publish(request: Request) -> JSONResponse:
        """A belfry admin publishes the members' pages: ``{"zip": "<base64>", "paths"?: […],
        "client_id"?}`` (NIP-98). docs/members-site.md."""
        from . import apps

        s: Services = request.app.state.services
        if not home(s.settings) or on_host(request):
            raise ApiError(404, "not_found", "This belfry has no members' pages.")
        # the size first, from what the request says about itself, before a byte is read and
        # before any work on who sent it; then the read itself stops at the same line
        declared = request.headers.get("content-length") or ""
        if declared and (not declared.isdigit() or int(declared) > MAX_BODY):
            raise ApiError(413, "too_large", "The zip is at most 20 MB.")
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_BODY:
                raise ApiError(413, "too_large", "The zip is at most 20 MB.")
            chunks.append(chunk)
        body = b"".join(chunks)
        del chunks
        caller = await run_in_threadpool(
            authenticate,
            s,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            "POST",
            API,
            body,
        )
        admins = await run_in_threadpool(apps.admin_pubkeys, s)
        if caller not in admins:
            raise ApiError(403, "not_admin", "Only the belfry's admins publish members' pages.")

        def parse() -> Any:
            try:
                return json.loads(body or b"{}")
            except ValueError:
                return None

        data = await run_in_threadpool(parse)  # 27 MB of JSON: never on the event loop
        await retries.begin(request, caller, data)  # a repeat is answered (docs/retries.md)
        if not isinstance(data, dict) or not isinstance(data.get("zip"), str):
            raise ApiError(400, "invalid_json", 'Send {"zip": "<base64 of a zip file>"}.')
        if len(data["zip"]) > MAX_ZIP * 4 // 3 + 1024:
            raise ApiError(413, "too_large", "The zip is at most 20 MB.")

        def work() -> dict[str, Any]:
            try:
                raw = base64.b64decode(data["zip"], validate=True)
            except (binascii.Error, ValueError) as exc:
                raise PublishError(422, "invalid_zip", "zip: the file in base64.") from exc
            scope = clean_scope(data.get("paths"))
            return publish(s.settings, files_from_zip(raw), scope)

        try:
            out = await run_in_threadpool(work)
        except PublishError as exc:
            raise ApiError(exc.status, exc.code, exc.message) from exc
        log.info("members' pages: published, %s files", out["files"])
        return JSONResponse(
            {"ok": True, **out, "url": home(s.settings)}, headers={"Cache-Control": "no-store"}
        )


def cli(settings: Any, command: str, data: bytes = b"") -> int:
    """``python -m belfry_onboarding members-site-publish | members-site-status`` (the
    server's ``belfry members-site …``): the folder comes as a tar archive on stdin."""
    import sys

    if command == "members-site-status":
        st = status(settings)
        print(f"Members' pages: {st['url'] or 'off (no MEMBERS_URL)'}")
        if st["folder"]:
            when = (
                time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(st["published_at"]))
                if st["published_at"]
                else "never"
            )
            print(f"Published: {st['files']} files, last {when}")
            print(f"Previous version kept: {'yes' if st['previous'] else 'no'}")
        else:
            print("No folder for them (MEMBERS_SITE_DIR)")
        return 0
    try:
        out = publish(settings, files_from_tar(data))
    except PublishError as exc:
        print(f"Not published: {exc.message}", file=sys.stderr)
        return 2
    print(
        f"Members' pages published: {out['files']} files ({out['added']} new, "
        f"{out['changed']} changed, {out['removed']} removed). "
        f"{home(settings) or 'The host is off (MEMBERS_URL is empty).'}"
    )
    return 0


__all__ = [
    "API",
    "HOST_CLAIM",
    "SIGN_IN_NOTE",
    "PublishError",
    "after",
    "clean_path",
    "cli",
    "files_from_tar",
    "files_from_zip",
    "find",
    "folder",
    "forget",
    "handle",
    "home",
    "is_admin",
    "may_enter",
    "named",
    "on_host",
    "page_link",
    "publish",
    "register",
    "send_code",
    "signin_member",
    "status",
    "verify_code",
]
