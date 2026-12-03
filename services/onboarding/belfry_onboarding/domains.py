"""A belfry's other domains (docs/domains.md): the admins' list, and adding or removing one.

A belfry has one **primary** domain (BELFRY_DOMAIN): the name in links, addresses and mail. This
is step 1 of holding more than one: other domains that **redirect**. Every page of such a domain
(the domain itself, www., chat. and belfry.) goes to the same place on the primary, with a
temporary redirect; nothing else answers there. The names are the setting REDIRECT_DOMAINS
(infra/.env); the host's ``belfry apply`` writes the proxy's file from it (domainrules.py, the
same rules as here).

A domain is accepted only when its DNS points at the belfry: every address it has is one of the
primary's, and it has at least one.

A change made here travels like an added app: it is written to the setup folder's pending.env
(setup.write_pending, ``BELFRY_REDIRECT_DOMAINS``), the host applies it (``belfry setup-apply``),
and the service starts again with the new setting. Until then the list shows the name as
``"pending": "add" | "remove"`` (what was asked is kept in ``domains-wanted.json`` next to
pending.env, for an hour at most: an apply that failed is not "pending" for ever).

API (belfry.<domain>/api/v1/…, NIP-98, the belfry's admins only):

- ``GET /domains`` → ``{"primary": "<domain>", "domains": [{"name", "role": "primary" |
  "also" (an older name that also answers; set on the server: ``belfry domains``) |
  "redirect", "dns": "points_here" | "not_yet" | "unknown", "wildcard": bool, "records": [{"type":
  "A" | "AAAA", "name": "@" | "*", "value"}] (only when not_yet), "ready": bool, "pending"?}]}``.
  ``ready``: the name is in the applied setting and https://<name>/ answers a redirect to the
  primary (asked from here, kept 60 s).
- ``POST /domains`` ``{"add": "<name>", "role": "redirect"}`` → 202 ``{"queued": true, …the
  list}``. 422 ``invalid`` with ``reason`` (``format``, ``primary``, ``under_primary``,
  ``overlap``, ``role``), 409 ``exists``, 409 ``limit``, 409 ``dns`` with ``records`` (the DNS
  does not point here yet), 503 ``dns_unknown`` (DNS could not be asked), 409 ``unsupported``
  (this belfry has no setup folder: ``belfry domains add`` over SSH).
- ``POST /domains`` ``{"remove": "<name>"}`` → 202 the same. 409 ``primary`` for the primary,
  404 ``not_found``.
- ``POST /domains`` ``{"check": "<name>"}`` → ``{"name", "dns", "wildcard", "records"?}``: the
  DNS state only; changes nothing.

Other errors: 403 ``not_admin``, 400 ``invalid_json``, 422 ``invalid`` ``reason: body`` (not
exactly one of add / remove / check).

The console page (domainsconsole.py, belfry.<domain>/domains) calls the same functions. It also
keeps the names an admin asked for whose DNS does not point here yet (``ask``, ``waiting``:
``domains-waiting.json`` in the setup folder), so the page can show the records to set and check
again; such a name is in no setting and nothing answers for it. Who added a domain and when is
kept in ``domains-added.json``.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import domainrules, pages
from .core import Services

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
KEY = "BELFRY_REDIRECT_DOMAINS"
WANTED_FILE = "domains-wanted.json"
WANTED_SECONDS = 3600
READY_SECONDS = 60.0
READY_TIMEOUT = 4.0


def primary(settings: Any) -> str:
    return domainrules.normal(pages.site_domain(settings) or settings.nip05_domain or "")


def _plan(settings: Any) -> tuple[list[str], list[str]]:
    return domainrules.plan(
        primary(settings),
        getattr(settings, "also_domains", "") or "",
        getattr(settings, "redirect_domains", "") or "",
    )


def redirects(settings: Any) -> list[str]:
    """The redirect domains of the applied setting (what the proxy answers for)."""
    return _plan(settings)[1]


# ── domains that also answer (older names of this belfry) ───────────────────────────────────
def also(settings: Any) -> list[str]:
    """The domains that also answer (ALSO_DOMAINS, checked): everything an app, an agent or a
    mail server knew under such a name still works there."""
    return _plan(settings)[0]


def names(settings: Any) -> list[str]:
    """The primary, then the domains that also answer: the names this belfry is reached at."""
    p = primary(settings)
    return [*([p] if p else []), *also(settings)]


def home(settings: Any, domain: str) -> str:
    """DOMAIN as the belfry's own: the primary for a domain that also answers (and for the
    primary itself, any case), else DOMAIN unchanged (lower case)."""
    domain = domainrules.normal(domain)
    p = primary(settings)
    nip05 = domainrules.normal(getattr(settings, "nip05_domain", "") or "")
    if domain in also(settings):
        return nip05 or p
    return domain


def same(settings: Any, url: str) -> list[str]:
    """URL (one of the belfry's own, on the primary) and the same address on each domain that
    also answers: ``https://belfry.<primary>/x`` → that, then ``https://belfry.<also>/x``.
    A URL that is not under the primary comes back alone."""
    out = [url]
    p = primary(settings)
    m = re.match(r"^([a-z][a-z0-9+.-]*://)([^/:?#]+)(.*)$", url or "", re.I | re.S)
    if not (p and m):
        return out
    host = m.group(2).lower()
    if not domainrules.under(host, p):
        return out
    prefix = host[: len(host) - len(p)]  # "" or "belfry."
    out += [f"{m.group(1)}{prefix}{o}{m.group(3)}" for o in also(settings)]
    return out


def own_name(settings: Any, host: str) -> str:
    """Which of the belfry's names HOST (a host, maybe with a port) is or sits under: the
    primary, an also-domain, or "" for anything else. The only use an ``X-Forwarded-Host``
    header is ever put to: picking among the belfry's own configured names."""
    host = (host or "").strip().lower().rstrip(".")
    if host.startswith("["):
        return ""
    host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    for n in names(settings):
        if domainrules.under(host, n):
            return n
    return ""


def arrived(settings: Any, headers: Any) -> str:
    """The domain that also answers through which a request came in (the proxy's shim passes the
    host that was asked as ``X-Forwarded-Host``), else "". Never the primary, never a name that
    is not configured here."""
    try:
        asked = headers.get("x-forwarded-host") or ""
    except AttributeError:
        return ""
    name = own_name(settings, asked.split(",")[0])
    return name if name and name != primary(settings) else ""


# ── who still uses an older name ────────────────────────────────────────────────────────────
# The domain that also answers a request came in through, for the length of that request (set
# by ArrivedMiddleware from X-Forwarded-Host, read where a signed call is accepted).
ARRIVED: contextvars.ContextVar[str] = contextvars.ContextVar("belfry_arrived_domain", default="")
USE_DAYS = 30
_noted: dict[tuple[str, str], int] = {}
_noted_lock = threading.Lock()


class ArrivedMiddleware:
    """Plain ASGI (the same task as the endpoint, so the context variable reaches it and the
    threads it starts)."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        asked = ""
        for k, v in scope.get("headers") or []:
            if k == b"x-forwarded-host":
                asked = v.decode("latin1")
                break
        services = getattr(getattr(scope.get("app"), "state", None), "services", None)
        settings = getattr(services, "settings", None)
        name = arrived(settings, {"x-forwarded-host": asked}) if asked and settings else ""
        token = ARRIVED.set(name)
        try:
            await self.app(scope, receive, send)
        finally:
            ARRIVED.reset(token)


def _today() -> int:
    return int(time.time() // 86400)


def note_use(svc: Any, key: str) -> None:
    """A signed call by KEY was accepted; when it came in through a domain that also answers,
    remember that (one row per key and domain, written at most once a day). Never raises."""
    domain = ARRIVED.get()
    if not domain or not key:
        return
    day = _today()
    with _noted_lock:
        if _noted.get((key, domain)) == day:
            return
        if len(_noted) > 20000:
            _noted.clear()
        _noted[(key, domain)] = day
    note = getattr(svc.odoo, "domain_seen_note", None)
    if note is None:  # the Odoo register keeps no such table
        return
    try:
        note(key, domain, day)
    except Exception as exc:  # noqa: BLE001 — a count, never an error for the caller
        log.info("domains: use of %s not noted: %s", domain, type(exc).__name__)


def still_using(svc: Any, domain: str) -> int | None:
    """How many signing keys called the API through DOMAIN in the last USE_DAYS days; None when
    this belfry keeps no count (the Odoo register)."""
    count = getattr(svc.odoo, "domain_seen_count", None)
    if count is None:
        return None
    try:
        return int(count(domain, _today() - USE_DAYS))
    except Exception as exc:  # noqa: BLE001
        log.info("domains: no count for %s: %s", domain, type(exc).__name__)
        return None


# ── DNS ─────────────────────────────────────────────────────────────────────────────────────
def check(settings: Any, name: str) -> dict[str, Any]:
    """Where NAME points (domainrules.check). Blocking, at most DNS_SECONDS: call it off the
    event loop."""
    name = domainrules.normal(name)
    got = domainrules.check(name, primary(settings), domainrules.RESOLVE)
    if got["dns"] != "not_yet":
        got.pop("records", None)
    return {"name": name, **got}


# ── ready: the name answers a redirect to the primary ───────────────────────────────────────
def _head(name: str) -> tuple[int, str]:
    """(status, Location) of https://NAME/, not following it."""
    with httpx.Client(timeout=READY_TIMEOUT, follow_redirects=False) as c:
        r = c.get(f"https://{name}/")
    return r.status_code, r.headers.get("location", "")


FETCH: Callable[[str], tuple[int, str]] = _head  # tests: no network
_ready: dict[tuple[str, str], tuple[float, bool]] = {}
_ready_lock = threading.Lock()


def forget() -> None:
    with _ready_lock:
        _ready.clear()


def answers(name: str, to: str) -> bool:
    """https://NAME/ redirects to https://TO/…; asked at most once a minute; never raises."""
    now = time.monotonic()
    with _ready_lock:
        hit = _ready.get((name, to))
        if hit and now - hit[0] < READY_SECONDS:
            return hit[1]
    try:
        status, location = FETCH(name)
        ok = status in (301, 302, 303, 307, 308) and (
            location == f"https://{to}" or location.startswith(f"https://{to}/")
        )
    except Exception as exc:  # noqa: BLE001 — a check, never an error
        log.info("domains: https://%s/ did not answer: %s", name, type(exc).__name__)
        ok = False
    with _ready_lock:
        _ready[(name, to)] = (now, ok)
    return ok


# ── what was asked and is not applied yet ───────────────────────────────────────────────────
def _folder(settings: Any):
    from . import setup

    return setup.setup_dir(settings)


def wanted(settings: Any) -> list[str]:
    """The list an admin last asked for while the host has not applied it; else the applied
    one."""
    applied = redirects(settings)
    folder = _folder(settings)
    if folder is None:
        return applied
    try:
        data = json.loads((folder / WANTED_FILE).read_text())
        names, at = data["domains"], float(data["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return applied
    if not isinstance(names, list) or time.time() - at > WANTED_SECONDS:
        return applied
    return domainrules.accepted(" ".join(str(n) for n in names), primary(settings))


def _queue(settings: Any, names: list[str], by: str) -> None:
    """Hand the new list to the host (pending.env) and remember it was asked."""
    from . import setup

    try:
        setup.write_pending(settings, {KEY: " ".join(names)}, by or "an admin")
    except (ValueError, OSError) as exc:
        log.warning("domains: could not queue the change: %s", exc)
        raise Refusal(
            409, "unsupported", "This belfry can't change its domains from here."
        ) from exc
    _write(settings, WANTED_FILE, {"domains": names, "at": int(time.time())})


def _write(settings: Any, name: str, data: Any) -> None:
    folder = _folder(settings)
    if folder is None:
        return
    tmp = folder / f".{name}.{secrets.token_hex(4)}"
    with contextlib.suppress(OSError):
        tmp.write_text(json.dumps(data))
        os.replace(tmp, folder / name)


def _read(settings: Any, name: str) -> dict[str, Any]:
    folder = _folder(settings)
    if folder is None:
        return {}
    try:
        data = json.loads((folder / name).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# ── names that wait for their DNS, and who added what ───────────────────────────────────────
WAITING_FILE = "domains-waiting.json"
ADDED_FILE = "domains-added.json"


def waiting(settings: Any) -> dict[str, dict[str, Any]]:
    """Names an admin asked for whose DNS did not point here at the last check: ``{name: {"at",
    "by", "checked"}}``. Only names that are still acceptable next to the list."""
    want = wanted(settings)
    out: dict[str, dict[str, Any]] = {}
    for name, rec in _read(settings, WAITING_FILE).items():
        if not isinstance(rec, dict) or name in want:
            continue
        try:
            domainrules.validate(name, primary(settings), [*want, *out])
        except domainrules.Refused:
            continue
        out[name] = rec
    return out


def added(settings: Any, name: str) -> dict[str, Any]:
    """``{"at", "by"}`` of a domain added from here; {} when not known."""
    rec = _read(settings, ADDED_FILE).get(name)
    return rec if isinstance(rec, dict) else {}


def _note_added(settings: Any, name: str, by: str, at: int | None = None) -> None:
    data = _read(settings, ADDED_FILE)
    data[name] = {"at": int(at or time.time()), "by": by}
    _write(settings, ADDED_FILE, data)


def stop_waiting(settings: Any, name: str) -> bool:
    data = _read(settings, WAITING_FILE)
    if name not in data:
        return False
    del data[name]
    _write(settings, WAITING_FILE, data)
    return True


def ask(settings: Any, name: str, role: str = "redirect", by: str = "") -> str:
    """Add NAME, or keep it waiting when its DNS does not point here yet (or can't be read):
    ``"queued"`` or ``"waiting"``. Any other refusal is raised, as ``add`` does. Blocking."""
    try:
        add(settings, name, role, by)
    except Refusal as exc:
        if exc.error not in ("dns", "dns_unknown"):
            raise
        name = domainrules.normal(name)
        data = _read(settings, WAITING_FILE)
        if name not in data and len(data) >= domainrules.MAX:
            raise Refusal(409, "limit", "A belfry holds at most ten other domains.") from exc
        rec = data.get(name) if isinstance(data.get(name), dict) else {}
        now = int(time.time())
        data[name] = {"at": rec.get("at") or now, "by": rec.get("by") or by, "checked": now}
        if _folder(settings) is None:
            raise Refusal(
                409, "unsupported", "This belfry can't change its domains from here."
            ) from exc
        _write(settings, WAITING_FILE, data)
        return "waiting"
    stop_waiting(settings, domainrules.normal(name))
    return "queued"


class Refusal(Exception):
    """A change that is not made: ``error`` is a fixed key, ``extra`` more fields of the answer."""

    def __init__(self, status: int, error: str, message: str, **extra: Any):
        super().__init__(message)
        self.status, self.error, self.message, self.extra = status, error, message, extra


# ── the list ────────────────────────────────────────────────────────────────────────────────
def _row(settings: Any, name: str, applied: bool, pending: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {"role": "redirect", **check(settings, name)}
    row["ready"] = applied and answers(name, primary(settings))
    if pending:
        row["pending"] = pending
    return row


def listing(settings: Any) -> dict[str, Any]:
    """The belfry's domains, the primary first. Blocking (DNS, HTTPS)."""
    p = primary(settings)
    applied, want = redirects(settings), wanted(settings)
    rows: list[dict[str, Any]] = [
        {"name": p, "role": "primary", "dns": "points_here", "wildcard": True, "ready": True}
    ]
    jobs = [(n, True, "" if n in want else "remove") for n in applied]
    jobs += [(n, False, "add") for n in want if n not in applied]
    older = also(settings)  # the names that also answer come first, as the boards list them
    if jobs or older:  # each row asks DNS and the name itself: together, not one after the other
        workers = len(jobs) + len(older)
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="domains") as pool:
            first = pool.map(lambda n: {**_row(settings, n, True), "role": "also"}, older)
            rest = pool.map(lambda j: _row(settings, *j), jobs)
            rows += [*first, *rest]
    return {"primary": p, "domains": rows}


def check_name(settings: Any, name: Any) -> dict[str, Any]:
    """The DNS state of a name someone typed: only a plain domain name is ever looked up."""
    name = domainrules.normal(name) if isinstance(name, str) else ""
    try:
        domainrules.validate(name, primary(settings), [])
    except domainrules.Refused as exc:
        raise Refusal(422, "invalid", "This domain can't be added.", reason=exc.reason) from exc
    return check(settings, name)


def add(settings: Any, name: str, role: str = "redirect", by: str = "") -> dict[str, Any]:
    """Queue NAME as a redirect domain, or Refusal. Blocking (DNS)."""
    if role != "redirect":
        raise Refusal(422, "invalid", "A domain is added as a redirect.", reason="role")
    if not isinstance(name, str):
        raise Refusal(422, "invalid", "That is not a domain name.", reason="format")
    name = domainrules.normal(name)
    want = wanted(settings)
    try:
        older = also(settings)
        if name in older:
            raise domainrules.Refused("duplicate", name)
        if any(domainrules.under(name, o) or domainrules.under(o, name) for o in older):
            raise domainrules.Refused("overlap", name)
        domainrules.validate(name, primary(settings), want)
    except domainrules.Refused as exc:
        if exc.reason == "duplicate":
            raise Refusal(409, "exists", "This domain is on the list already.") from exc
        if exc.reason == "limit":
            raise Refusal(409, "limit", "A belfry holds at most ten other domains.") from exc
        raise Refusal(422, "invalid", "This domain can't be added.", reason=exc.reason) from exc
    dns = check(settings, name)
    if dns["dns"] == "unknown":
        raise Refusal(503, "dns_unknown", "The domain's DNS could not be read. Try again.")
    if dns["dns"] != "points_here":
        raise Refusal(
            409,
            "dns",
            "This domain does not point at the belfry yet.",
            records=dns.get("records") or [],
        )
    _queue(settings, [*want, name], by)
    _note_added(settings, name, by)
    log.info("domains: %s queued as a redirect", name)
    return {"queued": True, **listing(settings)}


def remove(settings: Any, name: str, by: str = "") -> dict[str, Any]:
    """Queue NAME's removal, or Refusal."""
    name = domainrules.normal(name) if isinstance(name, str) else ""
    if name and name == primary(settings):
        raise Refusal(409, "primary", "The belfry's own domain can't be removed.")
    if name and name in also(settings):
        raise Refusal(
            409, "also", "An older name of the belfry is changed on the server (belfry domains)."
        )
    want = wanted(settings)
    if name not in want:
        raise Refusal(404, "not_found", "This domain is not on the list.")
    _queue(settings, [n for n in want if n != name], by)
    data = _read(settings, ADDED_FILE)
    if data.pop(name, None) is not None:
        _write(settings, ADDED_FILE, data)
    log.info("domains: %s queued for removal", name)
    return {"queued": True, **listing(settings)}


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import membership
    from .holder_invites import ApiError, authenticate

    def admin_of(request: Request, method: str, body: bytes) -> str:
        s: Services = request.app.state.services
        caller = authenticate(
            s,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            method,
            "/api/domains",
            body,
        )
        return caller

    def refuse(exc: Refusal) -> JSONResponse:
        return JSONResponse(
            {"error": exc.error, "message": exc.message, **exc.extra},
            status_code=exc.status,
            headers=NO_STORE,
        )

    def only_admins(s: Services, caller: str) -> None:
        if not membership.is_admin(s, caller):
            raise ApiError(403, "not_admin", "Only the belfry's admins manage its domains.")

    @app.get("/api/domains")
    async def domains_get(request: Request) -> JSONResponse:
        s: Services = request.app.state.services
        caller = admin_of(request, "GET", b"")

        def run() -> dict[str, Any]:
            only_admins(s, caller)
            return listing(s.settings)

        return JSONResponse(await run_in_threadpool(run), headers=NO_STORE)

    @app.post("/api/domains")
    async def domains_post(request: Request) -> JSONResponse:
        s: Services = request.app.state.services
        body = await request.body()
        caller = admin_of(request, "POST", body)
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")

        def run() -> tuple[int, dict[str, Any]]:
            only_admins(s, caller)
            asked = [k for k in ("add", "remove", "check") if k in data]
            if len(asked) != 1 or not isinstance(data[asked[0]], str):
                raise Refusal(422, "invalid", "Send one of add, remove or check.", reason="body")
            if asked[0] == "check":
                return 200, check_name(s.settings, data["check"])
            by = membership._admin_email(s, caller)[1]
            if asked[0] == "add":
                return 202, add(s.settings, data["add"], data.get("role", "redirect"), by)
            return 202, remove(s.settings, data["remove"], by)

        try:
            status, out = await run_in_threadpool(run)
        except Refusal as exc:
            return refuse(exc)
        return JSONResponse(out, status_code=status, headers=NO_STORE)
