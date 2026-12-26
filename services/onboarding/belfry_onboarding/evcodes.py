"""Discount codes for an event (docs/sales.md §18, rules EV-73 and EV-75).

A host of an event (its creator or a co-host by role, EV-14; never a belfry admin who isn't
one) makes codes that take a percentage or an amount off each of the event's tickets, and off
the tickets of its child events (events whose ``a`` tag points at it and that the code's maker
hosts too). A code is a row of sales.sqlite's ``codes`` table with an ``event``; its uses are
``taken`` per order: ``held`` while the order waits for payment, ``paid`` once paid, removed
when the order is cancelled or expires. The checkout (sales._checkout) asks ``check`` and
``plan`` under its lock, and writes the use (``take``) in the transaction that makes the order:
two buyers never take the last use.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import events, sales, ticketsales
from .core import Services

log = logging.getLogger(__name__)

PREFIX = "event:"  # a code's ``product``: matches no product or ticket, so older paths refuse it
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{4,31}$")  # 5 to 32: never short enough to guess
KINDS = ("percent", "amount")
MAKES_PER_HOUR = 30  # codes made per key
PER_EVENT = 200  # codes per event, deleted ones included
REFUSALS_PER_HOUR = 10  # refused codes per key (/codes/check and the checkout)
MAX_TICKETS = 10_000
NOTE_MAX = 200
SCOPE_MAX = 100
COUNT_MAX = 51
EXPIRES_MAX = 5 * 366 * 86400
LOOKS_LIKE_A_KEY = re.compile(r"^(npub1[0-9a-z]{20,}|[0-9a-f]{32,})$")

TEXT = {
    "unknown_code": (404, "That code doesn't work for this."),
    "not_combinable": (409, "This order already has a reduction."),
    "paused": (409, "This code is paused."),
    "expired": (409, "This code has expired."),
    "not_for_ticket": (409, "This code is not for this ticket."),
    "currency": (409, "This code is in another currency."),
    "used_up": (409, "This code is used up."),
}


def refuse(why: str, **extra: Any) -> None:
    from .holder_invites import ApiError

    status, text = TEXT[why]
    exc = ApiError(status, why, text)
    exc.extra.update(extra)
    raise exc


def is_event_code(c: dict[str, Any] | None) -> bool:
    return bool(c) and bool(c.get("event"))


# ── the events a code covers ────────────────────────────────────────────────────────────────
def _parents(ev: events.Event) -> set[tuple[str, str]]:
    """(d, creator) of the events EV's ``a`` tags point at."""
    out = set()
    for t in ev.version.get("tags", []):
        if t[:1] == ["a"] and len(t) > 1:
            m = events.COORD_RE.match(str(t[1]))
            if m:
                out.add((m.group(3), m.group(2)))
    return out


def points_at(child: events.Event, parent: events.Event) -> bool:
    return (parent.d, parent.creator) in _parents(child)


class Relations:
    """How each ticket's event stands to a code's event, read once per check: ``self``,
    ``child`` (points at it, and the code's maker hosts it), ``lapsed`` (points at it, the maker
    no longer hosts it) or None (unrelated)."""

    def __init__(self, svc: Services, c: dict[str, Any]):
        self.svc, self.c = svc, c
        self._parent: events.Event | None = None
        self._loaded = False
        self._seen: dict[str, str | None] = {}

    def parent(self) -> events.Event | None:
        if not self._loaded:
            self._parent = events.load(self.svc, self.c["event"])
            self._loaded = True
        return self._parent

    def of(self, ev: events.Event) -> str | None:
        if ev.d not in self._seen:
            if ev.d == self.c["event"]:
                rel: str | None = "self"
            else:
                p = self.parent()
                if p is None or not points_at(ev, p):
                    rel = None
                else:
                    rel = "child" if self.c.get("made_by") in ev.hosts else "lapsed"
            self._seen[ev.d] = rel
        return self._seen[ev.d]

    def covers(self, w: ticketsales.Wanted) -> bool:
        scope = self.c.get("scope")
        return self.of(w.ev) in ("self", "child") and (scope is None or w.t.d in scope)


# ── what is used and what is left ───────────────────────────────────────────────────────────
def used(c: dict[str, Any], ignore: tuple[str, ...] | set[str] = ()) -> dict[str, int]:
    """The code's live uses (testers' never count): tickets, value (the price's own units,
    cents), orders, tickets held by unpaid orders."""
    out = {"tickets": 0, "value": 0, "orders": 0, "held": 0}
    for oid, u in (c.get("taken") or {}).items():
        if oid in ignore:
            continue
        out["tickets"] += int(u.get("tickets") or 0)
        out["value"] += int(u.get("value") or 0)
        out["orders"] += 1
        if u.get("state") == "held":
            out["held"] += int(u.get("tickets") or 0)
    return out


def room(c: dict[str, Any], ignore: Any = ()) -> tuple[int | None, int | None]:
    """(tickets left, value left in cents); None: no such limit."""
    u = used(c, ignore)
    tl = None if c.get("max_tickets") is None else max(0, int(c["max_tickets"]) - u["tickets"])
    vl = None if c.get("max_value") is None else max(0, int(c["max_value"]) - u["value"])
    return tl, vl


def expired(c: dict[str, Any], now: float | None = None) -> bool:
    return c.get("expires_at") is not None and int(c["expires_at"]) < (now or time.time())


def closed(c: dict[str, Any]) -> str | None:
    if c.get("state") == "deleted":
        return "deleted"
    if c.get("state") == "paused":
        return "paused"
    if expired(c):
        return "expired"
    tl, vl = room(c)
    if tl == 0 or vl == 0:
        return "used_up"
    return None


# ── the buyer's side ────────────────────────────────────────────────────────────────────────
Units = list[tuple[ticketsales.Wanted, bool]]  # (the ticket, a "day" pass), in order


def check(
    svc: Services,
    c: dict[str, Any] | None,
    units: Units,
    other: bool = False,
    grant: bool = False,
    currency: str = "",
) -> Relations:
    """Refuses the code for these units in the contract's order (§18.5), up to ``currency``;
    ``used_up`` is ``plan``'s. OTHER: the body also names an offer or an invitation; GRANT: the
    buyer holds an unused grant of their own for the ticket."""
    if not is_event_code(c) or c.get("state") == "deleted":
        refuse("unknown_code")
    rel = Relations(svc, c)
    plain = [w for w, day in units if not day]
    if not any(rel.of(w.ev) is not None for w in plain):
        refuse("unknown_code")  # a code of another event
    if other:
        refuse("not_combinable")
    if grant:
        refuse("not_combinable", grant=True)
    if c.get("state") == "paused":
        refuse("paused")
    if expired(c):
        refuse("expired", expires_at=int(c["expires_at"]))
    inside = [w for w in plain if rel.covers(w)]
    if not inside:
        refuse("not_for_ticket")
    if c["kind"] == "amount" and any(w.t.currency != c.get("currency") for w in inside):
        refuse("currency")
    if currency and c["kind"] == "amount" and c.get("currency") != currency:
        refuse("currency")
    return rel


def _off(c: dict[str, Any], amount: int) -> int:
    if c["kind"] == "percent":
        return int((Decimal(amount) * int(c["value"]) / 100).quantize(Decimal("1"), ROUND_HALF_UP))
    return int(c["value"])


def plan(c: dict[str, Any], rel: Relations, units: Units, ignore: Any = ()) -> list[int]:
    """What the code takes off each unit, in the price's own units (cents, as the 30402
    states it: before VAT, or with it when ``included``). A unit gets it while the code has
    room; the last one may get a part. Nothing for anyone: ``used_up``."""
    tl, vl = room(c, ignore)
    offs = []
    nothing = False  # a unit the code covers, with room, where it takes off nothing at all
    for w, day in units:
        off = 0
        if not day and rel.covers(w) and (tl is None or tl > 0) and (vl is None or vl > 0):
            amount = sales.cents(w.t.amount)
            off = max(0, min(_off(c, amount), amount, vl if vl is not None else amount))
            if off:
                tl = None if tl is None else tl - 1
                vl = None if vl is None else vl - off
            else:
                nothing = True  # a percent of a price so small it rounds to 0 cents
        offs.append(off)
    if not any(offs):
        refuse("not_for_ticket" if nothing else "used_up")
    return offs


def _line(
    w: ticketsales.Wanted,
    ticket: str,
    name: str,
    count: int,
    own: bool,
    off: int,
    kind: str,
    code: str,
) -> dict[str, Any]:
    full = ticketsales.unit(w, kind)
    _n, _g, rate = ticketsales.amounts(w.t)
    unit = full
    if off:
        net, gross, _r = ticketsales.amounts_at(w.t, sales.cents(w.t.amount) - off)
        unit = net if kind == "organisation" else gross
    x: dict[str, Any] = {
        "ticket": ticket,
        "d": w.t.d,
        "name": name,
        "count": count,
        "unit": full,  # the full price as the line is invoiced; ``off`` comes off it
        "vat_rate": float(rate),
        "percent_off": 0,
        "own": own,
        "total": sales.split(unit * count, rate, 0, kind),
    }
    if off:
        x.update(
            off=full - unit,
            off_value=off,
            full=sales.split(full * count, rate, 0, kind),
            code=code,
        )
    return x


def lines(
    own: ticketsales.Wanted | None,
    items: list[dict[str, Any]],
    offs: list[int],
    kind: str,
    code: str,
) -> list[dict[str, Any]]:
    """The order's lines with the code: the buyer's own ticket, then each ``items`` line, a
    line split where its units are not all priced the same (at most: full discount, a part,
    none)."""
    out: list[dict[str, Any]] = []
    i = 0
    if own is not None:
        out.append(_line(own, own.t.d, ticketsales.name(own), 1, True, offs[0], kind, code))
        i = 1
    for it in items:
        mine = offs[i : i + it["count"]]
        i += it["count"]
        runs: list[list[int]] = []
        for off in mine:
            if runs and runs[-1][0] == off:
                runs[-1][1] += 1
            else:
                runs.append([off, 1])
        for off, n in runs:
            out.append(_line(it["wanted"], it["ticket"], it["name"], n, False, off, kind, code))
    return out


def total_of(ls: list[dict[str, Any]]) -> dict[str, int]:
    from . import gifts

    return gifts.total_of(ls)


def units_of(own: ticketsales.Wanted | None, items: list[dict[str, Any]]) -> Units:
    out: Units = [(own, False)] if own is not None else []
    for it in items:
        out += [(it["wanted"], it["ticket"] == "day")] * int(it["count"])
    return out


def summary(code: str, ls: list[dict[str, Any]]) -> dict[str, Any]:
    """The order's ``discount``: tickets covered, value counted (cents of the price's own
    units) and what the buyer pays less, VAT included (cents)."""
    got = [x for x in ls if x.get("off")]
    return {
        "code": code,
        "tickets": sum(int(x["count"]) for x in got),
        "value": sum(int(x["off_value"]) * int(x["count"]) for x in got),
        "gross": sum(int(x["full"]["gross"]) - int(x["total"]["gross"]) for x in got),
    }


def take(st: sales.Store, db: Any, code: str, o: dict[str, Any], ignore: Any = ()) -> None:
    """The order's use, written in the transaction DB that writes the order. A tester's goes
    to ``test_taken`` (never counted)."""
    c = st.code(code, db)
    d = o["discount"]
    if c is None:
        refuse("unknown_code")
    test = sales.env_of(o) == "test"
    if not test:
        tl, vl = room(c, ignore)
        if (tl is not None and tl < d["tickets"]) or (vl is not None and vl < d["value"]):
            refuse("used_up")
    k = "test_taken" if test else "taken"
    c.setdefault(k, {})[o["id"]] = {
        "tickets": d["tickets"],
        "value": d["value"],
        "gross": d["gross"],
        "at": int(time.time()),
        "state": "held",
    }
    st.put_code(c, db)


def give_back(st: sales.Store, db: Any, c: dict[str, Any], oid: str) -> bool:
    changed = False
    for k in ("taken", "test_taken"):
        if oid in (c.get(k) or {}):
            del c[k][oid]
            changed = True
    if changed:
        st.put_code(c, db)
    return changed


def settle(svc: Services, o: dict[str, Any]) -> None:
    """The order is paid (or free and activated): its use is ``paid``. Idempotent."""
    st = sales.store(svc)
    with st.tx() as db:
        c = st.code(o.get("code") or "", db)
        if not is_event_code(c):
            return
        for k in ("taken", "test_taken"):
            u = (c.get(k) or {}).get(o["id"])
            if u is not None and u.get("state") != "paid":
                u["state"] = "paid"
                st.put_code(c, db)


def reopen(st: sales.Store, db: Any, c: dict[str, Any], o: dict[str, Any]) -> bool:
    """An order paid after it ended (sales._reopen): its use is written back, even past a
    limit. True when that puts the code over one (the order is flagged ``code_over``)."""
    d = o.get("discount") or {}
    k = "test_taken" if sales.env_of(o) == "test" else "taken"
    if o["id"] in (c.get(k) or {}):
        return False
    over = False
    if k == "taken":
        tl, vl = room(c)
        over = (tl is not None and tl < int(d.get("tickets") or 0)) or (
            vl is not None and vl < int(d.get("value") or 0)
        )
    c.setdefault(k, {})[o["id"]] = {
        "tickets": int(d.get("tickets") or 0),
        "value": int(d.get("value") or 0),
        "gross": int(d.get("gross") or 0),
        "at": int(time.time()),
        "state": "held",
    }
    st.put_code(c, db)
    return over


def refusals_ok(svc: Services, key: str, ip: str | None = None) -> None:
    """Refused codes count per key (REFUSALS_PER_HOUR) and, with IP, per address (IPv6 as its
    /64) on the checkout's own counter of refused tries (sales.FAILS_PER_IP_HOUR): new keys
    cost nothing, so the key alone would never stop a guesser."""
    from .holder_invites import ApiError

    st = sales.store(svc)
    if st.hits_count("evcode-refused:" + key, 3600) >= REFUSALS_PER_HOUR or (
        ip is not None
        and st.hits_count("fail-ip:" + sales.ip_tag(svc, ip), 3600) >= sales.FAILS_PER_IP_HOUR
    ):
        raise ApiError(429, "too_many", "Too many codes tried. Try again in an hour.")


def refused(svc: Services, key: str, ip: str | None = None) -> None:
    """One refused code. IP: counted on the address too (the checkout counts every refusal
    per address itself, sales.checkout, so it passes none)."""
    st = sales.store(svc)
    st.hit("evcode-refused:" + key, 10**9, 3600)
    if ip is not None:
        st.hit("fail-ip:" + sales.ip_tag(svc, ip), 10**9, 3600)


def own_grant(svc: Services, key: str, pid: str, proven: str) -> bool:
    from . import stays

    return bool(stays.own_grant(svc, key, pid, proven))


def _num(v: Any) -> int | float | None:
    if v in (None, ""):
        return None
    d = Decimal(str(v))
    return int(d) if d == d.to_integral_value() else float(d)


def _price(t: events.Ticket, amount: int) -> dict[str, Any]:
    return {"amount": sales.euros(amount), "vat": _num(t.vat), "vat_included": t.vat_included}


def check_ticket(svc: Services, key: str, data: dict[str, Any], ip: str = "?") -> dict[str, Any]:
    """``POST /codes/check`` with a ``ticket``: an event code, or an older mailed one (an
    approved offer's, a grant), in one shape. The ticket's own refusals come first, as at the
    checkout, so a page never offers a code where the checkout refuses the ticket. Only the
    code's refusals count toward the limits (per key and per IP). ``"own": false``: only passes
    to give away are bought, so nothing about the buyer is checked (as gifts.py's orders)."""
    from . import testers
    from .holder_invites import ApiError

    d = data.get("ticket")
    n = data.get("count", 1)
    if not isinstance(d, str) or isinstance(n, bool) or not isinstance(n, int):
        raise ApiError(422, "invalid", 'Send "ticket", "code" and a whole "count".')
    if not 1 <= n <= COUNT_MAX:
        raise ApiError(422, "invalid", f"count: 1 to {COUNT_MAX}.")
    own = data.get("own", True)
    if not isinstance(own, bool):
        raise ApiError(422, "invalid", "own: true or false.")
    refusals_ok(svc, key, ip)
    # the ticket first, in the checkout's order: find (over, free, not on sale, needs an
    # application…), then the switch, members only, one ticket per person
    w = ticketsales.find(svc, d)
    st = sales.store(svc)
    code = sales.norm_code(data.get("code"))
    c = st.code(code) if code else None
    acct = sales.account_of(svc, key)
    proven = acct["email"] if acct and acct["verified"] else ""
    tester = testers.tester_by_email(svc, proven) if proven else None
    env = "test" if tester is not None else "live"
    owner = acct if tester is None or (acct and acct["partner"] == tester) else None
    given = bool(
        c
        and not is_event_code(c)
        and c.get("offer")
        and int(c.get("percent") or 0) == 100
        and sales._usable(c, "ticket:" + w.t.d, key, proven) in (None, "code_used")
    )
    if not own and c is not None and not is_event_code(c):
        # as the checkout: an offer's or a grant's discount never goes with passes to give away
        raise ApiError(
            422, "items_with_code", "Passes to give away can't go with a code or a request."
        )
    ticketsales.check(svc, w, key, env, tester, owner, switch=not given, own=own)
    amount = sales.cents(w.t.amount)
    try:
        if is_event_code(c):
            units = [(w, False)] * n
            rel = check(svc, c, units, grant=own and own_grant(svc, key, "ticket:" + w.t.d, proven))
            offs = plan(c, rel, units)
            first = next(x for x in offs if x)
            tl, _vl = room(c)
            out: dict[str, Any] = {
                "kind": c["kind"],
                "value": _value(c),
                "currency": c.get("currency"),
                "price": _price(w.t, amount),
                "price_after": _price(w.t, amount - first),
                "tickets": sum(1 for x in offs if x),
                "expires_at": c.get("expires_at"),
            }
            if tl is not None:
                out["tickets_left"] = tl
            return out
        why = sales._usable(c, "ticket:" + w.t.d, key, proven)
        if why:
            raise ApiError(
                404 if why == "unknown_code" else 409,
                why,
                TEXT["unknown_code"][1] if why == "unknown_code" else "That code is used up.",
            )
        assert c is not None
        p = int(c["percent"])
        off = int((Decimal(amount) * p / 100).quantize(Decimal("1"), ROUND_HALF_UP))
        until = None
        if c.get("expires"):
            day = dt.date.fromisoformat(c["expires"])
            until = int(dt.datetime.combine(day, dt.time(23, 59, 59), dt.UTC).timestamp())
        return {
            "kind": "percent",
            "value": p,
            "currency": None,
            "price": _price(w.t, amount),
            "price_after": _price(w.t, amount - off),
            "tickets": 1,
            "expires_at": until,
        }
    except ApiError as exc:
        if exc.status in (404, 409):
            refused(svc, key, ip)
        raise


# ── the hosts' side ─────────────────────────────────────────────────────────────────────────
def _value(c: dict[str, Any]) -> int | float:
    return int(c["value"]) if c["kind"] == "percent" else sales.euros(int(c["value"]))


def row(c: dict[str, Any]) -> dict[str, Any]:
    u = used(c)
    tl, vl = room(c)
    return {
        "code": c["code"],
        "kind": c["kind"],
        "value": _value(c),
        "currency": c.get("currency"),
        "tickets": c.get("scope"),
        "max_tickets": c.get("max_tickets"),
        "max_value": None if c.get("max_value") is None else sales.euros(int(c["max_value"])),
        "expires_at": c.get("expires_at"),
        "state": c["state"],
        "note": c.get("note") or "",
        "made_at": c.get("made_at"),
        "used": {
            "tickets": u["tickets"],
            "value": sales.euros(u["value"]),
            "orders": u["orders"],
            "held": u["held"],
        },
        "left": {"tickets": tl, "value": None if vl is None else sales.euros(vl)},
        "closed": closed(c),
    }


def _who(svc: Services, o: dict[str, Any] | None) -> str:
    """A buyer as the hosts see them: their profile name, else the name given at checkout;
    never an address or a key."""
    if o is None:
        return "Somebody"
    name = ""
    pk = o.get("ticket_pubkey") or (o["key"] if o.get("account") else "")
    if pk:
        got = (events.names(svc, [pk]) or {}).get(pk) or ""
        if got and got != "Somebody":
            name = got
    name = " ".join(str(name or o.get("name") or "").split())
    if not name or "@" in name or LOOKS_LIKE_A_KEY.match(name.lower()):
        return "Somebody"
    return name[:100]


def uses(svc: Services, c: dict[str, Any]) -> list[dict[str, Any]]:
    st = sales.store(svc)
    out = []
    for oid, u in sorted((c.get("taken") or {}).items(), key=lambda kv: kv[1].get("at") or 0):
        out.append(
            {
                "name": _who(svc, st.order(oid)),
                "tickets": int(u.get("tickets") or 0),
                "off": sales.euros(int(u.get("value") or 0)),
                "state": u.get("state"),
                "at": u.get("at"),
            }
        )
    return out


def _own(svc: Services) -> None:
    from .holder_invites import ApiError

    if not sales.own(svc):
        raise ApiError(409, "unsupported", "Selling needs the belfry's own register.")


def event_of(svc: Services, link: str, caller: str) -> events.Event:
    from .holder_invites import ApiError

    _own(svc)
    ev, _current = events.resolve(svc, link)
    if ev is None:
        raise ApiError(404, "unknown_event", "No such event.")
    from . import cohost

    if not cohost.is_host(svc, ev, caller):
        raise ApiError(403, "not_host", "Only the event's hosts make its codes.")
    return ev


def _bad(field: str) -> None:
    from .holder_invites import ApiError

    exc = ApiError(422, "invalid", f"{field}: not a valid value.")
    exc.extra["field"] = field
    raise exc


def _amount(v: Any, field: str) -> int:
    try:
        got = sales.cents(v)
    except (ValueError, ArithmeticError):
        _bad(field)
    if got <= 0:
        _bad(field)
    return got


def create(svc: Services, ev: events.Event, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    from .holder_invites import ApiError

    if ev.status == "cancelled" or ev.ended():
        raise ApiError(409, "event_over", "This event is over or cancelled.")
    kind = data.get("kind")
    if kind not in KINDS:
        _bad("kind")
    v = data.get("value")
    if kind == "percent":
        if isinstance(v, str) and v.strip().isdigit():
            v = int(v.strip())
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 100:
            _bad("value")
        value = int(v)
    else:
        value = _amount(v, "value")
    mt = data.get("max_tickets")
    if mt is not None and (
        isinstance(mt, bool) or not isinstance(mt, int) or not 1 <= mt <= MAX_TICKETS
    ):
        _bad("max_tickets")
    mv = None if data.get("max_value") is None else _amount(data["max_value"], "max_value")
    exp = data.get("expires_at")
    now = int(time.time())
    if exp is not None and (
        isinstance(exp, bool) or not isinstance(exp, int) or not now < exp <= now + EXPIRES_MAX
    ):
        _bad("expires_at")
    note = data.get("note") or ""
    if not isinstance(note, str) or len(note) > NOTE_MAX:
        _bad("note")
    scope = data.get("tickets")
    if scope in (None, []):
        scope = None
    else:
        if not isinstance(scope, list) or len(scope) > SCOPE_MAX:
            _bad("tickets")
        seen: list[str] = []
        for d in scope:
            if not isinstance(d, str):
                _bad("tickets")
            w = ticketsales._load(svc, d.strip())
            ok = w is not None and (
                w.ev.d == ev.d or (points_at(w.ev, ev) and caller in w.ev.hosts)
            )
            if not ok:
                exc = ApiError(422, "unknown_ticket", "Not a ticket of this event.")
                exc.extra["ticket"] = d[:100]
                raise exc
            if w.t.d not in seen:
                seen.append(w.t.d)
        scope = seen
    raw = data.get("code")
    if raw not in (None, ""):
        code = sales.norm_code(raw)
        if not isinstance(raw, str) or not CODE_RE.match(code):
            raise ApiError(422, "invalid_code", "A code is 3 to 32 letters, digits or dashes.")
    else:
        code = ""
    st = sales.store(svc)
    if st.hits_count("evcode-make:" + caller, 3600) >= MAKES_PER_HOUR:
        raise ApiError(429, "too_many", "Too many codes made. Try again in an hour.")
    currency = sales.settings(svc)["currency"] if kind == "amount" else None
    with st.tx() as db:
        if sum(1 for c in st.codes() if c.get("event") == ev.d) >= PER_EVENT:
            raise ApiError(429, "too_many", "This event has as many codes as it can have.")
        if code:
            if st.code(code, db) is not None:
                raise ApiError(409, "code_taken", "That code is taken.")
        else:
            code = sales.new_code()
            while st.code(code, db) is not None:
                code = sales.new_code()
        c = {
            "code": code,
            "event": ev.d,
            "product": PREFIX + ev.d,
            "kind": kind,
            "value": value,
            "currency": currency,
            "scope": scope,
            "max_tickets": mt,
            "max_value": mv,
            "expires_at": exp,
            "state": "active",
            "made_by": caller,
            "made_at": now,
            "note": " ".join(note.split()),
            "taken": {},
            "test_taken": {},
            "created": sales.iso(sales.now()),  # the table's other rows sort by it
        }
        st.put_code(c, db)
    st.hit("evcode-make:" + caller, 10**9, 3600)
    log.info("evcodes: a code for event %s made", ev.d)
    return row(c)


def listed(svc: Services, ev: events.Event, deleted: bool) -> dict[str, Any]:
    rows = [
        c
        for c in sales.store(svc).codes()
        if c.get("event") == ev.d and (deleted or c.get("state") != "deleted")
    ]
    rows.sort(key=lambda c: (c.get("made_at") or 0, c["code"]), reverse=True)
    return {"codes": [row(c) for c in rows]}


def _mine(svc: Services, ev: events.Event, code: str) -> dict[str, Any]:
    from .holder_invites import ApiError

    c = sales.store(svc).code(sales.norm_code(code))
    if not is_event_code(c) or c["event"] != ev.d:
        raise ApiError(404, "unknown_code", "No such code.")
    return c


def one(svc: Services, ev: events.Event, code: str) -> dict[str, Any]:
    c = _mine(svc, ev, code)
    return {**row(c), "uses": uses(svc, c)}


def set_state(svc: Services, ev: events.Event, code: str, state: Any) -> dict[str, Any]:
    from .holder_invites import ApiError

    if state not in ("paused", "active"):
        _bad("state")
    c = _mine(svc, ev, code)
    st = sales.store(svc)
    with st.tx() as db:
        c = st.code(c["code"], db) or c
        if c["state"] == "deleted":
            raise ApiError(409, "deleted", "This code was deleted.")
        if c["state"] != state:
            c["state"] = state
            st.put_code(c, db)
    return row(c)


def delete(svc: Services, ev: events.Event, code: str) -> dict[str, Any]:
    c = _mine(svc, ev, code)
    st = sales.store(svc)
    with st.tx() as db:
        c = st.code(c["code"], db) or c
        if c["state"] != "deleted":
            c["state"] = "deleted"
            st.put_code(c, db)
    return {"deleted": True}


def has_active(svc: Services, ev: events.Event) -> bool:
    """``GET /events/<link>``'s ``codes``: whether a code works for this event's tickets now
    (one of its own, or of an event it points at made by one of its hosts). Never which."""
    try:
        if not sales.own(svc):
            return False
        parents = {d for d, _c in _parents(ev)}
        for c in sales.store(svc).codes():
            if not is_event_code(c) or c["state"] != "active" or closed(c):
                continue
            if c["event"] == ev.d or (c["event"] in parents and c.get("made_by") in ev.hosts):
                return True
    except Exception as exc:  # noqa: BLE001 — a hint on the event's page
        log.info("evcodes: codes not read: %s", type(exc).__name__)
    return False


def register(app: FastAPI) -> None:
    from . import retries

    base = events.API + "/{link}/codes"

    async def signed(request: Request, method: str, link: str, rest: str = "") -> Any:
        path = f"{events.API}/{link}/codes{rest}"
        if request.url.query:
            path += "?" + request.url.query
        s, caller, data = await events._signed(request, method, path)
        ev = await run_in_threadpool(event_of, s, link, caller)
        return s, caller, data, ev

    @app.post(base)
    async def evcodes_create(link: str, request: Request) -> JSONResponse:
        s, caller, data, ev = await signed(request, "POST", link)

        async def make() -> JSONResponse:
            out = await run_in_threadpool(create, s, ev, caller, data)
            return JSONResponse(out, status_code=201, headers=sales.NO_STORE)

        return await retries.once(request, caller, retries.client_id(data), make)

    @app.get(base)
    async def evcodes_list(link: str, request: Request) -> JSONResponse:
        s, _caller, _d, ev = await signed(request, "GET", link)
        deleted = request.query_params.get("deleted") == "1"
        out = await run_in_threadpool(listed, s, ev, deleted)
        return JSONResponse(out, headers=sales.NO_STORE)

    @app.get(base + "/{code}")
    async def evcodes_one(link: str, code: str, request: Request) -> JSONResponse:
        s, _caller, _d, ev = await signed(request, "GET", link, "/" + code)
        out = await run_in_threadpool(one, s, ev, code)
        return JSONResponse(out, headers=sales.NO_STORE)

    @app.post(base + "/{code}")
    async def evcodes_state(link: str, code: str, request: Request) -> JSONResponse:
        s, _caller, data, ev = await signed(request, "POST", link, "/" + code)
        out = await run_in_threadpool(set_state, s, ev, code, data.get("state"))
        return JSONResponse(out, headers=sales.NO_STORE)

    @app.post(base + "/{code}/delete")
    async def evcodes_delete(link: str, code: str, request: Request) -> JSONResponse:
        s, _caller, _d, ev = await signed(request, "POST", link, "/" + code + "/delete")
        out = await run_in_threadpool(delete, s, ev, code)
        return JSONResponse(out, headers=sales.NO_STORE)


__all__ = ["check", "check_ticket", "create", "has_active", "plan", "register", "settle", "take"]
