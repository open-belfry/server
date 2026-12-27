"""An event ticket in Apple Wallet or Google Wallet (docs/wallet.md; EV-111…).

The owner, 2026-12-24: "add the ability to add the ticket for an event to Apple Wallet or Google
Wallet, so that it's easy for the user to show their QR code for easy check-in."

The QR in the wallet is the ticket's own link (``checkin.ticket_url``), so scanning and checking
in work as they do from the apps. A pass needs the publisher's Apple certificate or Google issuer
account: the gateway that sends the push notifications (PUSH_GATEWAY_URL) signs it, asked with
the belfry's own key. For Apple the belfry builds the whole pass here and the gateway sees only
its files' names and hashes; for Google the gateway builds the link from the ticket's fields.

Addresses, opened by a plain tap, so on the ticket's secret code instead of a signature:

- ``GET /api/events/<d>/t/<code>/ticket.pkpass``: the pass, made at that moment;
- ``GET /api/events/<d>/t/<code>/google``: 303 to Google's save link;
- ``GET /api/wallet/logo.png``: the community's logo as Google Wallet shows it (public).

``links`` gives the two addresses to whatever answers with a ``ticket_url``; it reads what the
gateway offers from memory (``offers``) and never waits for it.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import hmac
import html
import io
import json
import logging
import re
import threading
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from . import branding, checkin, events
from .core import Services

log = logging.getLogger(__name__)

PKPASS = "application/vnd.apple.pkpass"
GOOGLE_SAVE = "https://pay.google.com/gp/v/save/"
NOTE = "The latest details are on the event's page."
DOOR = "Show this QR code at the door."
EVERY_DAY = "This code works on every day you picked."
TEXT = {
    "gone": "This ticket can't be added to a wallet. The link is not a ticket's, or the ticket "
    "was given back, or the event is over or cancelled.",
    "off": "Tickets can't be added to this wallet here. Your ticket's QR code is in the event.",
    "later": "The ticket could not be made just now. Try again in a moment.",
    "slow": "Too many tries for now. Try again in a minute.",
}
PER_IP = events.Limiter(40, 60)


# ── what the gateway can make ───────────────────────────────────────────────────────────────
FRESH = 900  # seconds the gateway's answer is used before it is asked again, behind
AGAIN = 60  # seconds before it is asked again after it did not answer
STALE = 86400  # and how long the last answer counts meanwhile
NOTHING: dict[str, Any] = {"apple": None, "google": None}

_lock = threading.Lock()
_state: dict[str, Any] = {"url": None, "at": 0.0, "tried": 0.0, "offers": NOTHING, "busy": False}


def forget() -> None:
    """As at the start (tests)."""
    with _lock:
        _state.update(url=None, at=0.0, tried=0.0, offers=NOTHING, busy=False)
    _pictures.clear()


def gateway_url(svc: Services) -> str:
    """The gateway's address, "" when this belfry uses none (or has no key to ask it with)."""
    from .homepage import belfry_pubkey

    url = (svc.settings.push_gateway_url or "").strip().rstrip("/")
    return url if url and belfry_pubkey(svc.settings) else ""


def _fetch(url: str) -> dict[str, Any]:
    """``GET /v1/wallet`` (tests replace this)."""
    r = httpx.get(url + "/v1/wallet", timeout=httpx.Timeout(8.0, connect=4.0))
    r.raise_for_status()
    return r.json()


def _clean_offers(raw: Any) -> dict[str, Any]:
    out = dict(NOTHING)
    a = raw.get("apple") if isinstance(raw, dict) else None
    if isinstance(a, dict) and all(
        isinstance(a.get(k), str) and re.fullmatch(r"[A-Za-z0-9.-]{3,100}", a[k])
        for k in ("pass_type", "team")
    ):
        out["apple"] = {"pass_type": a["pass_type"], "team": a["team"]}
    g = raw.get("google") if isinstance(raw, dict) else None
    if isinstance(g, dict) and g.get("issuer"):
        out["google"] = {"issuer": str(g["issuer"])[:40]}
    return out


def _refresh(url: str) -> None:
    try:
        got = _clean_offers(_fetch(url))
        with _lock:
            if _state["url"] == url:
                _state.update(at=time.monotonic(), offers=got)
    except Exception as exc:  # noqa: BLE001 — an older gateway answers 404: nothing is offered
        log.info("wallet: the gateway's offers not read: %s", type(exc).__name__)
    finally:
        with _lock:
            _state["busy"] = False


def offers(svc: Services, wait: bool = False) -> dict[str, Any]:
    """``{"apple": {"pass_type", "team"} | None, "google": {"issuer"} | None}`` as last read; an
    old answer is refreshed in the background. WAIT: when nothing was read yet, read it now."""
    url = gateway_url(svc)
    if not url:
        return NOTHING
    now = time.monotonic()
    with _lock:
        if _state["url"] != url:
            _state.update(url=url, at=0.0, tried=0.0, offers=NOTHING, busy=False)
        known = _state["at"] > 0
        due = (not known or now - _state["at"] > FRESH) and not _state["busy"]
        due = due and (not _state["tried"] or now - _state["tried"] > AGAIN)
        if due:
            _state.update(tried=now, busy=True)
    if due and wait and not known:
        _refresh(url)
    elif due:
        threading.Thread(target=_refresh, args=(url,), name="wallet-offers", daemon=True).start()
    with _lock:
        fresh = _state["at"] > 0 and time.monotonic() - _state["at"] < STALE
        return _state["offers"] if fresh else NOTHING


def _ask(svc: Services, path: str, data: dict[str, Any]) -> dict[str, Any] | None:
    """The gateway's answer to a request signed with the belfry key; None when it gives none."""
    from .push import Gateway

    body = json.dumps(data, ensure_ascii=False).encode()
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0)) as http:
            gw = Gateway(svc, http, path)
            r = http.post(
                gw.url,
                content=body,
                headers={"Authorization": gw.header(body), "Content-Type": "application/json"},
            )
        got = r.json()
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        log.warning("wallet: the gateway did not answer: %s", type(exc).__name__)
        return None
    if r.status_code != 200 or not isinstance(got, dict):
        why = got.get("error") if isinstance(got, dict) else ""
        log.warning("wallet: the gateway answered %s %s", r.status_code, str(why)[:40])
        return None
    return got


# ── the two addresses ───────────────────────────────────────────────────────────────────────
def links(
    svc: Services, ev: events.Event, code: str | None, wait: bool = False
) -> dict[str, str | None]:
    """``{"apple": url | None, "google": url | None}`` for a ticket's CODE: None for a wallet the
    gateway can't make, without a ticket, and once the event is over or cancelled."""
    from .mailopened import base

    out: dict[str, str | None] = {"apple": None, "google": None}
    home = base(svc)
    if not code or not home or ev.status == "cancelled" or ev.ended():
        return out
    can = offers(svc, wait)
    at = f"{home}/api/v1/events/{ev.d}/t/{code}"
    if can["apple"]:
        out["apple"] = at + "/ticket.pkpass"
    if can["google"]:
        out["google"] = at + "/google"
    return out


def mine(svc: Services, d: str, pubkey: str) -> dict[str, Any]:
    """``{"ticket_url", "wallet"}`` of the ticket PUBKEY holds of event D: both empty when they
    hold none, or when the relay can't say. For answers that are about something else (an
    order, a request) and must not fail for it."""
    none: dict[str, Any] = {"ticket_url": None, "wallet": {"apple": None, "google": None}}
    try:
        ev = events.load(svc, d) if d and pubkey else None
        if ev is None or pubkey not in checkin.holders(
            ev, events.people(svc, ev), events.tickets(svc, ev)
        ):
            return none
        code = checkin.ticket_code(svc, ev.d, pubkey)
        return {"ticket_url": checkin.ticket_url(svc, ev, code), "wallet": links(svc, ev, code)}
    except Exception as exc:  # noqa: BLE001
        log.info("wallet: a ticket not read: %s", type(exc).__name__)
        return none


def of_order(svc: Services, o: dict[str, Any]) -> dict[str, Any]:
    """The buyer's own ticket in ``GET /checkout/<order>``, once the order admitted them; {}
    for an order that is not (yet) that. Never the passes to give away."""
    from . import sales

    if not o.get("ticket") or sales.gifts_only(o) or not o.get("ticket_pubkey"):
        return {}
    return mine(svc, str(o.get("event") or ""), str(o["ticket_pubkey"]))


def of_offer(svc: Services, f: dict[str, Any]) -> dict[str, Any] | None:
    """The wallet links of the ticket an approved request's author took with it; None before."""
    from . import sales

    for o in sales.store(svc).orders(("active",)):
        if o.get("offer") == f["id"] and (got := of_order(svc, o)) and got["ticket_url"]:
            return got["wallet"]
    return None


def mail_line(svc: Services, ev: events.Event, pubkey: str) -> list[list[Any]]:
    """The line of a mail that says someone has a ticket (mailer parts); [] when no wallet can
    be offered, or PUBKEY holds no ticket. Never in the way of the mail."""
    try:
        if not any(offers(svc, wait=True).values()):
            return []
        held = checkin.holders(ev, events.people(svc, ev), events.tickets(svc, ev))
        if pubkey not in held:
            return []
        got = links(svc, ev, checkin.ticket_code(svc, ev.d, pubkey))
    except Exception as exc:  # noqa: BLE001
        log.info("wallet: no links in the mail: %s", type(exc).__name__)
        return []
    parts: list[Any] = []
    for name, url in (("Apple Wallet", got["apple"]), ("Google Wallet", got["google"])):
        if url:
            parts += [" · "] if parts else []
            parts.append((f"Add to {name}", url))
    return [parts] if parts else []


# ── what a ticket says ──────────────────────────────────────────────────────────────────────
def plain(text: Any, most: int) -> str:
    """One line of plain text: no control or direction characters, at most MOST long."""
    out = "".join(
        c if unicodedata.category(c)[0] != "C" or c == "‍" else " " for c in str(text or "")
    )
    out = " ".join(out.split())
    return out if len(out) <= most else out[: most - 1].rstrip() + "…"


def _day(x: dt.date) -> str:
    return x.strftime("%a %-d %b %Y")


def when(ev: events.Event) -> str:
    """The date and time where the event is, as the approved boards say it: "Sat 9 Jan 2027,
    18:00" (the start: there is no room for more), "Mon 25 Jan 2027", "25 Jan – 5 Feb 2027"."""
    if ev.start is None:
        return ""
    if not isinstance(ev.start, dt.datetime):
        last = ev.last_day()
        if last <= ev.start:
            return _day(ev.start)
        first = ev.start.strftime("%-d %b" if ev.start.year == last.year else "%-d %b %Y")
        return f"{first} – {last.strftime('%-d %b %Y')}"
    s = ev.start.astimezone(events._zone(ev.tz))
    return f"{_day(s)}, {s:%H:%M}" + ("" if ev.tz else " UTC")


def _iso(x: dt.datetime) -> str:
    return x.isoformat(timespec="seconds")


def moments(ev: events.Event) -> dict[str, str | None]:
    """``start`` and ``end`` (None for whole days), ``relevant`` (when a phone brings the ticket
    up) and ``expires`` (well after the end: half a day), with the event's own offset."""
    tz = events._zone(ev.tz)
    out: dict[str, str | None] = {"start": None, "end": None, "relevant": None}
    late = dt.timedelta(hours=12)
    if isinstance(ev.start, dt.datetime):
        s = ev.start.astimezone(tz)
        e = ev.end.astimezone(tz) if isinstance(ev.end, dt.datetime) else None
        out.update(start=_iso(s), end=_iso(e) if e else None, relevant=_iso(s))
        out["expires"] = _iso((e or s + dt.timedelta(hours=1)) + late)
        return out
    if ev.start is not None:  # whole days: the morning of the first
        out["relevant"] = _iso(dt.datetime.combine(ev.start, dt.time(8), tz))
    after = dt.datetime.combine(ev.last_day() + dt.timedelta(days=1), dt.time(0), tz)
    out["expires"] = _iso(after + late)
    return out


_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def place_of(ev: events.Event) -> tuple[float, float] | None:
    """(latitude, longitude) from the event's own ``g`` tag (NIP-52's geohash), when it is exact
    enough for a phone to know it is there (7 characters: about 150 m)."""
    found = [str(t[1]).lower() for t in ev.version.get("tags", []) if t[:1] == ["g"] and len(t) > 1]
    g = max(found, key=len, default="")[:12]
    if len(g) < 7 or any(c not in _BASE32 for c in g):
        return None
    spans = [[-180.0, 180.0], [-90.0, 90.0]]
    which = 0
    for c in g:
        n = _BASE32.index(c)
        for bit in (16, 8, 4, 2, 1):
            span = spans[which]
            span[0 if n & bit else 1] = (span[0] + span[1]) / 2
            which ^= 1
    return round(sum(spans[1]) / 2, 6), round(sum(spans[0]) / 2, 6)


def group_of(svc: Services, ev: events.Event, t: events.Ticket | None) -> str:
    """What a ticket is stacked with in the wallet: its event's parent (the village its day is
    part of), else the event its ticket needs a pass of, else its own event."""
    from .evcodes import _parents

    parents = sorted(d for d, _ in _parents(ev) if d != ev.d)
    needs = (t.requires or {}).get("event") if t and t.requires else None
    return f"{events.domain(svc)}:{parents[0] if parents else needs or ev.d}"


def serial(svc: Services, d: str, pubkey: str) -> str:
    """The pass's own number: the same each time it is made (adding it again replaces it), and
    neither the ticket's code nor a way to it."""
    secret = (svc.settings.pass_page_secret or svc.settings.hook_token or "").encode()
    text = f"belfry-wallet:{d}:{pubkey}".encode()
    return hmac.new(secret, text, hashlib.sha256).hexdigest()[:40]


def _community(svc: Services) -> str:
    name = (svc.settings.community_name or "").strip() or branding.cached().get("name")
    return plain(name or events.domain(svc), 80)


def ticket(svc: Services, ev: events.Event, code: str) -> dict[str, Any] | None:
    """What the ticket behind CODE says, for either wallet; None when nobody holds it now."""
    ppl = events.people(svc, ev)
    tks = events.tickets(svc, ev)
    have = checkin.holders(ev, ppl, tks)
    who = checkin.holder_of(svc, ev, have, code)
    if who is None:
        return None
    t = next((t for t in tks if t.d == have[who]), None)
    kind = "Ticket" if t is None or t.implicit else t.title
    if who in ppl.tests:
        kind += " (test)"
    from .eventmails import page_button

    name = events._known(events.names(svc, [who]), who)
    where = ev.location or ("Online" if ev.links else "")
    color = branding.colors(branding.cached()["primary"], "")["light"]
    return {
        "organisation": _community(svc),
        "title": plain(ev.title, 200),
        "when": when(ev) or "Date to come",
        "place": plain(where, 300),
        "hosts": _hosts(svc, ev),
        "door": DOOR + (f" {EVERY_DAY}" if opens_days(svc, ev, have[who]) else ""),
        "type": plain(kind, 120),
        "name": plain(name, 120),
        "qr": checkin.ticket_url(svc, ev, code),
        "page": page_button(svc, ev)[0],
        "event": ev.d,
        "serial": serial(svc, ev.d, who),
        "group": group_of(svc, ev, t),
        "color": color["accent"],
        "on_color": color["on_accent"],
        "short": _short(ev),
        "whole_day": not isinstance(ev.start, dt.datetime),
        "at": place_of(ev),
        **moments(ev),
    }


def _short(ev: events.Event) -> str:
    if ev.start is None:
        return ""
    s = ev.start.astimezone(events._zone(ev.tz)) if isinstance(ev.start, dt.datetime) else ev.start
    return s.strftime("%a %-d %b")


def _hosts(svc: Services, ev: events.Event) -> str:
    """Who hosts it, by name: "Ana Silva and Ben Okafor"; whoever has no name is left out."""
    from . import personas

    keys = personas.hide(svc, events.shown_hosts(svc, ev), False)
    found = events.names(svc, keys)
    named = [n for n in (plain(events._known(found, k), 60) for k in keys) if n]
    return plain(" and ".join(x for x in (", ".join(named[:-1]), *named[-1:]) if x), 200)


def opens_days(svc: Services, ev: events.Event, ticket_d: str) -> bool:
    """Whether a ticket is a pass: tickets of other events (the days that are part of this one)
    need it, so its own code checks its holder in there too (EV-109)."""
    days = {
        f"{e['kind']}:{e['pubkey']}:{events.tag(e, 'd')}"
        for e in events.community(svc, [{"kinds": list(events.KINDS), "#a": [ev.coord]}])
        if e.get("kind") in events.KINDS and events.tag(e, "d") != ev.d
    }
    if not days:
        return False
    found = events.community(svc, [{"kinds": [events.TICKET_KIND], "#a": sorted(days)[:100]}])
    needs = [events.requires_of(e) for e in found if e.get("kind") == events.TICKET_KIND]
    return any(
        n and n["ok"] and n["event"] == ev.d and n["ticket"] in (None, ticket_d) for n in needs
    )


# ── the pictures ────────────────────────────────────────────────────────────────────────────
FONT = Path(__file__).parent / "fonts" / "Inter-Bold.ttf"
LOGO_BYTES = 6_000_000
LOGO_PIXELS = 40_000_000
_pictures: dict[str, tuple[float, dict[str, bytes]]] = {}
_drawing = threading.Lock()


def _logo_bytes(svc: Services, url: str) -> bytes | None:
    """The community's logo: from the belfry's own Blossom, else from the web as link previews
    are read (public addresses only)."""
    from . import domains, linkpreview

    try:
        for old in domains.also(svc.settings):  # an address from before the belfry moved
            if url.startswith(f"https://blossom.{old}/"):
                url = f"https://blossom.{events.domain(svc)}/" + url.split("/", 3)[3]
        inside = events.blob_source(svc, url)
        if inside:
            with httpx.stream("GET", inside, timeout=8.0) as r:
                if r.status_code != 200:
                    return None
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > LOGO_BYTES:
                        return None
                return body
        _, _, body, cut = linkpreview.fetch(svc, url, "image/png,image/webp,image/jpeg", LOGO_BYTES)
        return None if cut else body
    except Exception as exc:  # noqa: BLE001 — the community's initial then
        log.info("wallet: the logo was not read: %s", type(exc).__name__)
        return None


def _tile(raw: bytes | None, name: str, color: str) -> Any:
    """The logo on a white square (a transparent one would vanish on the pass's colour), 660
    pixels; the community's initial in its COLOR, as in its mails, when RAW is not a PNG, JPEG
    or WebP picture."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    size = 660
    if raw:
        try:
            with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as im:
                if im.width * im.height > LOGO_PIXELS or min(im.size) < 16:
                    raise ValueError("size")
                im = (ImageOps.exif_transpose(im) or im).convert("RGBA")
            opaque = im.getextrema()[3][0] == 255
            room = size if opaque and im.width == im.height else int(size * 0.84)
            im = ImageOps.contain(im, (room, room), Image.Resampling.LANCZOS)
            out = Image.new("RGBA", (size, size), "white")
            out.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
            return out.convert("RGB")
        except Exception as exc:  # noqa: BLE001 — whatever a broken picture raises
            log.info("wallet: the logo can't be used: %s", type(exc).__name__)
    out = Image.new("RGB", (size, size), "white")
    initial = next((c for c in name if c.isalnum() and ord(c) < 0x500), "B").upper()
    font = ImageFont.truetype(str(FONT), 420)
    ImageDraw.Draw(out).text((size / 2, size / 2 + 8), initial, color, font=font, anchor="mm")
    return out


def _draw(raw: bytes | None, name: str = "", color: str = "#111111") -> dict[str, bytes]:
    from PIL import Image, ImageDraw

    tile = _tile(raw, name, color)

    def png(im: Any) -> bytes:
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        return buf.getvalue()

    out = {"google": png(tile)}
    mask = Image.new("L", tile.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 659, 659), 132, fill=255)
    rounded = tile.convert("RGBA")
    rounded.putalpha(mask)
    for n, suffix in ((1, ""), (2, "@2x"), (3, "@3x")):
        lanczos = Image.Resampling.LANCZOS
        out[f"icon{suffix}.png"] = png(tile.resize((38 * n, 38 * n), lanczos))
        out[f"logo{suffix}.png"] = png(rounded.resize((40 * n, 40 * n), lanczos))
    return out


def pictures(svc: Services) -> dict[str, bytes]:
    """The pass's icon and logo at each size and Google's logo, drawn once an hour at most."""
    look = branding.current(svc)
    url = str(look.get("logo") or "")
    name, color = _community(svc), branding.colors(look["primary"], "")["light"]["accent"]
    key = "\n".join((url, name, color))
    with _drawing:
        at, got = _pictures.get(key, (0.0, {}))
        if got and time.monotonic() - at < 3600:
            return got
        raw = _logo_bytes(svc, url) if url.startswith("https://") else None
        got = _draw(raw, name, color)
        _pictures.clear()
        # a logo that could not be read is tried again after five minutes
        early = 3300 if url and raw is None else 0
        _pictures[key] = (time.monotonic() - early, got)
        return got


# ── Apple ───────────────────────────────────────────────────────────────────────────────────
def _rgb(color: str) -> str:
    return "rgb({}, {}, {})".format(*branding._rgb(color))


RIGHT = "PKTextAlignmentRight"


def _near(place: str) -> str:
    """The first two parts of an address: what the front has room for."""
    return ", ".join(p.strip() for p in place.split(",")[:2])


def pass_json(t: dict[str, Any], apple: dict[str, str]) -> dict[str, Any]:
    """Apple's description of the pass: the classic event ticket, laid out as the approved
    boards (wallet/pass-front, -day, -back)."""

    def field(key: str, label: str, value: str, **more: Any) -> dict[str, Any]:
        return {"key": key, "label": label, "value": value, **more}

    def some(*fields: dict[str, Any]) -> list[dict[str, Any]]:
        return [f for f in fields if f["value"]]

    page = html.escape(t["page"], quote=True)
    out: dict[str, Any] = {
        "formatVersion": 1,
        "passTypeIdentifier": apple["pass_type"],
        "teamIdentifier": apple["team"],
        "serialNumber": t["serial"],
        "organizationName": t["organisation"],
        "description": f"Ticket for {t['title']}",
        "logoText": t["organisation"],
        "groupingIdentifier": t["group"],
        "sharingProhibited": True,
        "backgroundColor": _rgb(t["color"]),
        "foregroundColor": _rgb(t["on_color"]),
        "labelColor": _rgb(t["on_color"]),
        "expirationDate": t["expires"],
        "barcodes": [
            {"format": "PKBarcodeFormatQR", "message": t["qr"], "messageEncoding": "iso-8859-1"}
        ],
        "eventTicket": {
            "headerFields": some(field("date", "DAY" if t["whole_day"] else "DATE", t["short"])),
            "primaryFields": some(field("event", "EVENT", t["title"])),
            "secondaryFields": some(
                field("when", "WHEN", t["when"]),
                field("place", "PLACE", _near(t["place"]), textAlignment=RIGHT),
            ),
            "auxiliaryFields": some(
                field("ticket", "TICKET", t["type"]),
                field("holder", "HOLDER", t["name"], textAlignment=RIGHT),
            ),
            "backFields": some(
                field(
                    "page",
                    "Event page",
                    t["page"],
                    attributedValue=f'<a href="{page}">{page.removeprefix("https://")}</a>',
                ),
                field("note", "", NOTE),
                field("address", "Address", t["place"]),
                field("hosts", "Hosted by", t["hosts"]),
                field("door", "At the door", t["door"]),
                field("type", "Ticket", t["type"]),
                field("community", "Community", f"{t['organisation']} on Belfry"),
            ),
        },
    }
    if t["name"]:
        out["barcodes"][0]["altText"] = t["name"]
    if t["relevant"]:
        out["relevantDate"] = t["relevant"]  # iOS 17 and older
        out["relevantDates"] = [{"date": t["relevant"]}]
    if t["at"]:
        lat, lon = t["at"]
        out["locations"] = [{"latitude": lat, "longitude": lon}]
    return out


def manifest(files: dict[str, bytes]) -> str:
    """Each file's SHA-1: the hash Apple's format asks for (developer.apple.com, "Building a
    Pass"); the signature over this text is made with SHA-256."""
    return json.dumps(
        {name: hashlib.sha1(raw, usedforsecurity=False).hexdigest() for name, raw in files.items()}
    )


def pkpass(svc: Services, t: dict[str, Any], apple: dict[str, str]) -> bytes | None:
    """The signed pass; None when the gateway gives no signature."""
    files = {"pass.json": json.dumps(pass_json(t, apple), ensure_ascii=False).encode()}
    files |= {k: v for k, v in pictures(svc).items() if k.endswith(".png")}
    listed = manifest(files)
    got = _ask(svc, "/v1/wallet/apple", {"domain": events.domain(svc), "manifest": listed})
    try:
        signature = base64.b64decode(str((got or {}).get("signature") or ""), validate=True)
    except (binascii.Error, ValueError):
        signature = b""
    if not signature:
        return None
    files |= {"manifest.json": listed.encode(), "signature": signature}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return buf.getvalue()


# ── Google ──────────────────────────────────────────────────────────────────────────────────
def google_ticket(svc: Services, t: dict[str, Any]) -> dict[str, Any]:
    """The fields the gateway makes Google's link from (docs/wallet.md §2)."""
    keys = ("organisation", "title", "when", "place", "hosts", "door", "type", "name")
    keys += ("serial", "event", "group", "start", "end", "expires", "color", "qr", "page")
    out = {k: t[k] for k in keys}
    host, domain = urlsplit(t["page"]).netloc, events.domain(svc)
    if (host != domain and not host.endswith("." + domain)) or len(t["page"]) > 200:
        out["page"] = ""  # the website lives elsewhere: the gateway takes the belfry's own only
    from .mailopened import base

    home = base(svc)
    own = urlsplit(home).netloc.endswith("." + domain)
    out["logo"] = f"{home}/api/v1/wallet/logo.png" if own else ""
    return out


def google_url(svc: Services, t: dict[str, Any]) -> str | None:
    data = {"domain": events.domain(svc), "ticket": google_ticket(svc, t)}
    url = str((_ask(svc, "/v1/wallet/google", data) or {}).get("url") or "")
    ok = re.fullmatch(re.escape(GOOGLE_SAVE) + r"[A-Za-z0-9_.-]{100,4000}", url)
    return url if ok else None


# ── routes ──────────────────────────────────────────────────────────────────────────────────
_TICKET_PATH = re.compile(r"/events/[^/]+/t/")


class NoTicketLines(logging.Filter):
    """The server's access log names each request's path: a ticket's path holds its code."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        return not (isinstance(args, tuple) and len(args) > 2 and _TICKET_PATH.search(str(args[2])))


HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
}


def register(app: FastAPI) -> None:
    from . import retries
    from .sales import client_ip

    logging.getLogger("uvicorn.access").addFilter(NoTicketLines())

    def said(key: str, status: int) -> HTMLResponse:
        page = events._page(
            "Your ticket",
            f'<div class="ev"><p>{html.escape(TEXT[key])}</p></div>',
            '<meta name="robots" content="noindex">',
        )
        return HTMLResponse(page, status_code=status, headers=HEADERS)

    def make(s: Services, d: str, code: str, which: str) -> Response:
        ev = events.load(s, d) if checkin.CODE_RE.fullmatch(code) else None
        if ev is None or ev.status == "cancelled" or ev.ended():
            return said("gone", 404)
        t = ticket(s, ev, code)
        if t is None:
            return said("gone", 404)
        can = offers(s, wait=True)[which]
        if not can:
            return said("off", 404)
        if which == "google":
            url = google_url(s, t)
            log.info("wallet: google ticket %s", "made" if url else "not made")
            if url is None:
                return said("later", 503)
            return RedirectResponse(url, status_code=303, headers=HEADERS)
        raw = pkpass(s, t, can)
        log.info("wallet: apple ticket %s", "made" if raw else "not made")
        if raw is None:
            return said("later", 503)
        named = {"Content-Disposition": 'attachment; filename="ticket.pkpass"'}
        return Response(raw, media_type=PKPASS, headers={**HEADERS, **named})

    async def answer(request: Request, d: str, code: str, which: str) -> Response:
        if not PER_IP.allow("ip:" + client_ip(request)):
            return said("slow", 429)
        try:
            return await retries.run(make, request.app.state.services, d, code, which)
        except Exception as exc:  # noqa: BLE001 — a page for a person, whatever failed
            log.warning("wallet: a ticket could not be made: %s", type(exc).__name__)
            return said("later", 503)

    @app.get(events.API + "/{d}/t/{code}/ticket.pkpass", include_in_schema=False)
    async def apple(request: Request, d: str, code: str) -> Response:
        return await answer(request, d, code, "apple")

    @app.get(events.API + "/{d}/t/{code}/google", include_in_schema=False)
    async def google(request: Request, d: str, code: str) -> Response:
        return await answer(request, d, code, "google")

    @app.get("/api/wallet/logo.png", include_in_schema=False)
    async def logo(request: Request) -> Response:
        """The community's logo on a white square, 660 pixels: Google fetches it."""
        got = await run_in_threadpool(pictures, request.app.state.services)
        return Response(
            got["google"], media_type="image/png", headers={"Cache-Control": "public, max-age=3600"}
        )


__all__ = ["links", "mail_line", "offers", "register", "ticket", "pass_json", "pkpass"]
