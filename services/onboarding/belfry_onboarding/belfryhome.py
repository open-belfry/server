"""The belfry's own homepage in the chat (UI-88, docs/branding.md §3): what the server adds.

``GET /api/belfry-home`` (belfry.<domain>/api/v1/belfry-home), signed with NIP-98 or not:

- anyone: the name, description, logo, cover, since when, a few numbers (members, public
  events this month, open channels) and the latest PUBLIC updates (the admins' announcements in
  ``general`` and in channels whose page is public now, webthreads.py);
- a member (or a member's agent): also how many were active this month, how many groups and
  channels, the announcements of every open channel, and the most active members lately
  (kinds 9 and 1111 on the groups relay in the last 30 days; never someone who switched it off);
- a steward: the same, with ``console``.

``GET`` / ``POST /api/privacy``: a member's own switches the server must read. One so far,
``most_active`` (true by default): false keeps them out of "Most active lately". Kept on their
contact (``belfry_hide_active``), next to the profile's visibility (villagers.py).

``POST /api/follow`` ``{"email", "frequency"?}``: following the public updates by e-mail
without an account, as the website's form (/follow), answered in JSON for the chat's page.

Each audience's answer is kept CACHE_SECONDS. Nothing here is a key's text for people to read:
the apps show names (UI-30); a member's answer carries the keys to open profiles.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from collections import Counter
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import domains, publictext
from .core import Services, m2o_id

log = logging.getLogger(__name__)

PATH = "/api/belfry-home"
PRIVACY = "/api/privacy"
FOLLOW = "/api/follow"
CACHE_SECONDS = 120
WINDOW = 30 * 86400  # "lately", "this month"
UPDATES_MAX = 10
UPDATES_SINCE = 90 * 86400
ACTIVE_MAX = 5
TEXT_MAX = 280
HIDE = "belfry_hide_active"  # on the contact: true = never in "Most active lately"
# channels that are not channels people talk in (the chat's Town list rule)
NOT_CHANNELS = ("ev-", "pod-", "prop-", "ws-")
NOT_CHANNEL_IDS = ("charter", "joining")
FOLLOW_PER_HOUR = 10  # per IP: each one may send a mail

_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()
_follows: dict[str, list[float]] = {}


# ── who asks ────────────────────────────────────────────────────────────────────────────────
def audience(svc: Services, caller: str | None) -> str:
    """visitor | member | steward. A guest is a visitor here: the page is the belfry's, and a
    guest reads only their own channels."""
    if not caller:
        return "visitor"
    from . import apps, whois

    if caller in apps.admin_pubkeys(svc):
        return "steward"
    kind = whois.kinds(svc).get(caller)
    return "member" if kind in ("member", "agent") else "visitor"


def partner_of_key(svc: Services, pubkey: str) -> int | None:
    rows = svc.odoo.search_read(
        "belfry.pass", [["keycast_pubkey", "=", pubkey], ["state", "=", "active"]], ["partner_id"]
    )
    return m2o_id(rows[0].get("partner_id")) if rows else None


# ── the numbers ─────────────────────────────────────────────────────────────────────────────
def _passes(svc: Services) -> list[dict[str, Any]]:
    return svc.odoo.search_read(
        "belfry.pass",
        [["state", "=", "active"], ["keycast_pubkey", "!=", False]],
        ["keycast_pubkey", "tier", "date_start", "partner_id"],
    )


def members(svc: Services) -> tuple[set[str], int, str]:
    """The members' keys (not guests nor agents), how many came in the last 30 days, and the
    month of the first membership (YYYY-MM, "" when unknown)."""
    earliest: dict[str, str] = {}
    for r in _passes(svc):
        if r.get("tier") in ("guest", "agent"):
            continue
        k = r["keycast_pubkey"]
        start = str(r.get("date_start") or "") or "9999"
        earliest[k] = min(earliest.get(k, start), start)
    since = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    keys = set(earliest)
    # someone with an older pass too is not new
    new = {k for k, start in earliest.items() if since <= start < "9999"}
    first = min((s for s in earliest.values() if s < "9999"), default="")
    return keys, len(new), first[:7]


def _hidden(svc: Services) -> set[int]:
    rows = svc.odoo.search_read("res.partner", [[HIDE, "=", True]], ["id"])
    return {int(r["id"]) for r in rows}


def _groups_relay(svc: Services):
    from .followers import _relay

    return _relay(svc)


def _tag(e: dict[str, Any], k: str) -> str:
    return next((str(t[1]) for t in e.get("tags", []) if len(t) > 1 and t[0] == k), "")


def channels_meta(relay: Any, sign: Any) -> dict[str, dict[str, Any]]:
    """id → {"name", "flags", "admins"}: every group's latest metadata on the groups relay."""
    meta: dict[str, dict[str, Any]] = {}
    at: dict[tuple[str, int], int] = {}
    for e in relay.query([{"kinds": [39000, 39001], "limit": 2000}], sign) or []:
        d = _tag(e, "d")
        if not d or at.get((d, e["kind"]), -1) > e.get("created_at", 0):
            continue
        at[(d, e["kind"])] = e.get("created_at", 0)
        m = meta.setdefault(d, {"name": d, "flags": set(), "admins": set()})
        if e["kind"] == 39000:
            m["name"] = _tag(e, "name") or d
            m["flags"] = {str(t[0]) for t in e.get("tags", []) if t}
        else:
            m["admins"] = {t[1] for t in e.get("tags", []) if len(t) > 1 and t[0] == "p"}
    return meta


def is_channel(cid: str) -> bool:
    return not cid.startswith(NOT_CHANNELS) and cid not in NOT_CHANNEL_IDS


def public_channels(svc: Services) -> set[str]:
    """general and every channel whose page is public now (webthreads.py)."""
    from . import webthreads

    now = int(time.time())
    out = {"general"}
    for site in webthreads.sites(svc).values():
        if site.get("list") == "public" and webthreads.public_at(site, now):
            out.add(site["channel"])
    return out


def _profiles(svc: Services, keys: list[str]) -> dict[str, dict[str, str]]:
    from .community import UNKNOWN, query

    out: dict[str, tuple[int, dict[str, str]]] = {}
    if keys:
        for e in query(svc, [{"kinds": [0], "authors": sorted(set(keys))[:200]}]):
            try:
                c = json.loads(e.get("content") or "{}")
            except ValueError:
                continue
            if not isinstance(c, dict) or e["created_at"] < out.get(e["pubkey"], (0, {}))[0]:
                continue
            pic = str(c.get("picture") or "")
            out[e["pubkey"]] = (
                e["created_at"],
                {
                    "name": str(c.get("display_name") or c.get("name") or "").strip()[:80],
                    "picture": pic if pic.startswith("https://") else "",
                },
            )
    found = {k: v[1] for k, v in out.items()}
    return {
        k: {
            "name": found.get(k, {}).get("name") or UNKNOWN,
            "picture": found.get(k, {}).get("picture") or "",
        }
        for k in keys
    }


def updates(
    svc: Services,
    relay: Any,
    sign: Any,
    where: set[str],
    meta: dict[str, dict[str, Any]],
    with_keys: bool,
) -> list[dict[str, Any]]:
    """The admins' announcements (followers.py: kind 9 tagged t announcement by the group's
    creator or its 39001 admins) in WHERE, newest first, without deleted ones."""
    if not where:
        return []
    since = int(time.time()) - UPDATES_SINCE
    chans = sorted(where)
    posts = (
        relay.query(
            [{"kinds": [9], "#h": chans, "#t": ["announcement"], "since": since, "limit": 200}],
            sign,
        )
        or []
    )
    posts = [p for p in posts if _tag(p, "h") in where and (p.get("content") or "").strip()]
    if not posts:
        return []
    involved = sorted({_tag(p, "h") for p in posts})
    creators: dict[str, set[str]] = {}
    for e in relay.query([{"kinds": [9007], "#h": involved}], sign) or []:
        creators.setdefault(_tag(e, "h"), set()).add(e["pubkey"])
    gone = {
        t[1]
        for e in relay.query([{"kinds": [5, 9005], "#h": involved, "since": since}], sign) or []
        for t in e.get("tags", [])
        if len(t) > 1 and t[0] == "e"
    }
    ok = []
    for p in posts:
        ch = _tag(p, "h")
        admins = creators.get(ch, set()) | meta.get(ch, {}).get("admins", set())
        if p["pubkey"] in admins and p["id"] not in gone:
            ok.append(p)
    ok.sort(key=lambda e: (e.get("created_at", 0), e["id"]), reverse=True)
    ok = ok[:UPDATES_MAX]
    who = _profiles(svc, [p["pubkey"] for p in ok])
    own = [] if with_keys else domains.names(svc.settings)
    out = []
    for p in ok:
        ch = _tag(p, "h")
        text = publictext.hide((p.get("content") or "").strip(), own)
        item: dict[str, Any] = {
            "channel": ch,
            "channel_name": meta.get(ch, {}).get("name") or ch,
            "author": dict(who[p["pubkey"]]),
            "at": int(p.get("created_at") or 0),
            "text": text[:TEXT_MAX] + ("…" if len(text) > TEXT_MAX else ""),
        }
        if with_keys:
            item["id"] = p["id"]
            item["author"]["pubkey"] = p["pubkey"]
        out.append(item)
    return out


def activity(
    svc: Services, relay: Any, sign: Any, open_ids: set[str], member_keys: set[str]
) -> tuple[int, list[dict[str, Any]]]:
    """How many members wrote, reacted or were seen in open channels in the last 30 days, and
    the most active writers (messages and replies), opted-out people left out."""
    since = int(time.time()) - WINDOW
    found = (
        relay.query(
            [
                {"kinds": [9, 1111, 7], "since": since, "limit": 5000},
                {"kinds": [30078], "since": since, "limit": 2000},
            ],
            sign,
        )
        or []
    )
    active: set[str] = set()
    writes: Counter[str] = Counter()
    for e in found:
        pk = e.get("pubkey")
        if pk not in member_keys or _tag(e, "h") not in open_ids:
            continue
        if e.get("kind") == 30078 and not _tag(e, "d").startswith("seen:"):
            continue
        active.add(pk)
        if e.get("kind") in (9, 1111):
            writes[pk] += 1
    if not writes:
        return len(active), []
    hidden = _hidden(svc)
    keep: list[tuple[str, int]] = []
    if hidden:
        partners = {r["keycast_pubkey"]: m2o_id(r.get("partner_id")) for r in _passes(svc)}
        for pk, n in writes.most_common():
            if partners.get(pk) not in hidden:
                keep.append((pk, n))
            if len(keep) == ACTIVE_MAX:
                break
    else:
        keep = writes.most_common(ACTIVE_MAX)
    who = _profiles(svc, [pk for pk, _ in keep])
    return len(active), [{**who[pk], "pubkey": pk, "messages": n} for pk, n in keep]


def _public_events_month(svc: Services) -> int:
    from . import events

    now = dt.datetime.now(dt.UTC)
    start = dt.datetime(now.year, now.month, 1, tzinfo=dt.UTC).timestamp()
    nxt = dt.datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=dt.UTC)
    try:
        evs = events.public_events(svc)
    except Exception as exc:  # noqa: BLE001 — a number, not the page
        log.info("belfry-home: events not read: %s", type(exc).__name__)
        return 0
    n = 0
    for ev in evs:
        at = events._unix(ev.start)
        if ev.status != "cancelled" and at is not None and start <= at < nxt.timestamp():
            n += 1
    return n


def build(svc: Services, level: str) -> dict[str, Any]:
    """The page's data for LEVEL (visitor | member)."""
    from . import branding, retries

    domain = svc.settings.nip05_domain
    b = branding.current(svc)
    keys, new, since = members(svc)
    out: dict[str, Any] = {
        "name": b.get("name") or svc.settings.community_name or domain,
        "description": b.get("description") or branding.DEFAULT_DESCRIPTION,
        "logo": b.get("logo") or "",
        "cover": b.get("cover") or "",
        "domain": domain,
        "since": since,
        "links": {
            "chat": f"https://chat.{domain}/",
            "apply": f"https://chat.{domain}/apply",
            "events": f"https://{domain}/events",
        },
    }
    stats: dict[str, Any] = {"members": len(keys), "members_new_month": new}
    got = _groups_relay(svc)
    meta: dict[str, dict[str, Any]] = {}
    relay = sign = None
    if got is not None:
        relay, sign = got
        try:
            meta = channels_meta(relay, sign)
        except Exception as exc:  # noqa: BLE001 — an API call answers 503 relay
            retries.soft(exc)
            log.warning("belfry-home: groups not read: %s", type(exc).__name__)
    public = public_channels(svc) & set(meta or {"general": {}})
    stats["open_channels"] = len([c for c in public if is_channel(c)])
    stats["events_month"] = _public_events_month(svc)
    open_ids = {c for c, m in meta.items() if not ({"private", "closed", "archived"} & m["flags"])}
    if level == "visitor":
        where = public
    else:
        where = {c for c in open_ids if is_channel(c)} | public
        live = {c: m for c, m in meta.items() if "private" not in m["flags"]}
        stats["groups"] = len([c for c in live if c.startswith("pod-")])
        stats["channels"] = len([c for c in live if is_channel(c)])
    out["updates"] = []
    if relay is not None:
        try:
            out["updates"] = updates(svc, relay, sign, where, meta, level != "visitor")
            if level != "visitor":
                n, top = activity(svc, relay, sign, open_ids, keys)
                stats["active_month"] = n
                out["most_active"] = top
        except Exception as exc:  # noqa: BLE001
            retries.soft(exc)
            log.warning("belfry-home: relay not read: %s", type(exc).__name__)
    if level != "visitor":
        out.setdefault("most_active", [])
    out["stats"] = stats
    return out


def answer(svc: Services, caller: str | None) -> dict[str, Any]:
    level = audience(svc, caller)
    key = "visitor" if level == "visitor" else "member"
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        data = hit[1]
    else:
        data = build(svc, key)
        with _lock:
            _cache[key] = (now, data)
    out = {**data, "audience": level}
    if level == "steward":
        console = (svc.settings.console_url or "").rstrip("/") or (
            f"https://belfry.{svc.settings.nip05_domain}"
        )
        out["links"] = {**data["links"], "console": console + "/"}
    if level != "visitor" and caller and partner_of_key(svc, caller) is not None:
        out["me"] = {"most_active": privacy(svc, caller)["most_active"]}
    return out


def forget() -> None:
    with _lock:
        _cache.clear()
        _follows.clear()


# ── privacy ─────────────────────────────────────────────────────────────────────────────────
def privacy(svc: Services, caller: str) -> dict[str, Any]:
    from .holder_invites import ApiError

    pid = partner_of_key(svc, caller)
    if pid is None:
        raise ApiError(403, "not_here", "Only people of this belfry have these settings.")
    row = svc.odoo.read_one("res.partner", pid, [HIDE]) or {}
    return {"most_active": not bool(row.get(HIDE))}


def set_privacy(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    from .holder_invites import ApiError

    if "most_active" not in data or not isinstance(data["most_active"], bool):
        raise ApiError(400, "invalid", 'Send {"most_active": true | false}.')
    pid = partner_of_key(svc, caller)
    if pid is None:
        raise ApiError(403, "not_here", "Only people of this belfry have these settings.")
    svc.odoo.write("res.partner", [pid], {HIDE: not data["most_active"]})
    forget()
    return privacy(svc, caller)


# ── following by e-mail ─────────────────────────────────────────────────────────────────────
def follow(svc: Services, ip: str, data: dict[str, Any]) -> dict[str, Any]:
    from . import formguard
    from .followers import CHOICES, DEFAULT, EMAIL, GENERAL, confirm_mail, headers, odoo
    from .holder_invites import ApiError

    email = str(data.get("email") or "").strip()
    if len(email) > 254 or not EMAIL.match(email):
        raise ApiError(422, "invalid_email", "That is not an e-mail address.")
    choice = data.get("frequency") if data.get("frequency") in CHOICES else DEFAULT
    now = time.time()
    with _lock:
        recent = [t for t in _follows.get(ip, []) if now - t < 3600]
        if len(recent) >= FOLLOW_PER_HOUR:
            raise ApiError(429, "rate_limited", "Too many in a short time: try again later.")
        _follows[ip] = [*recent, now]
    try:
        got = odoo(svc, "belfry_follow_request", email, GENERAL)
        if got.get("state") == "send":
            formguard.allow(svc, email)  # the cap a day, as for the website's form
            subject, body = confirm_mail(svc, got["token"], GENERAL, choice)
            odoo(svc, "belfry_follow_mail", got["id"], subject, body, 0, headers(svc, got["token"]))
    except formguard.DayFull:
        raise
    except (httpx.HTTPError, Exception) as exc:  # noqa: BLE001 — Odoo or the register
        log.warning("follow: not recorded: %s", type(exc).__name__)
        raise ApiError(503, "not_recorded", "The belfry could not record it just now.") from exc
    # the same answer whether the address was new, waiting or confirmed: nothing to learn
    return {"ok": True, "state": "sent"}


# ── routes ──────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import retries
    from .holder_invites import ApiError, authenticate

    @app.get(PATH)
    async def belfry_home(request: Request) -> JSONResponse:
        s = request.app.state.services
        auth = request.headers.get("authorization")
        caller = (
            authenticate(s, request.app.state.api_seen, auth, "GET", PATH, b"") if auth else None
        )
        out = await retries.run(answer, s, caller)
        return JSONResponse(out, headers={"Cache-Control": "no-store", "Vary": "Authorization"})

    @app.get(PRIVACY)
    async def get_privacy(request: Request) -> JSONResponse:
        s = request.app.state.services
        caller = authenticate(
            s,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            "GET",
            PRIVACY,
            b"",
        )
        out = await run_in_threadpool(privacy, s, caller)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(PRIVACY)
    @retries.repeatable
    async def post_privacy(request: Request) -> JSONResponse:
        s = request.app.state.services
        body = await request.body()
        caller = authenticate(
            s,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            "POST",
            PRIVACY,
            body,
        )
        data = retries.json_body(body)
        await retries.begin(request, caller, data)
        out = await run_in_threadpool(set_privacy, s, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(FOLLOW)
    async def post_follow(request: Request) -> JSONResponse:
        s = request.app.state.services
        try:
            data = json.loads(await request.body() or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", 'Send {"email": "…"}.')
        from .sales import client_ip

        ip = client_ip(request)
        out = await run_in_threadpool(follow, s, ip, data)
        return JSONResponse(out, status_code=202, headers={"Cache-Control": "no-store"})
