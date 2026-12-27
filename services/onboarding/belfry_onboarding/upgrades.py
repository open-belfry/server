"""Upgrading a ticket and paying the difference (docs/sales.md §22, rule EV-101).

``POST /checkout {"ticket": T, "upgrade": true}`` by the account that holds a cheaper priced
ticket: another ticket of T's event (a 3-day pass → the 2-week pass), or a ticket of an event
with a free ticket that ``requires`` T (a day pass of a day T opens → T). What was really paid
for those, before VAT, comes off T's price; the rest is an ordinary order (sales.py): the same
hold, card or invoice, receipt.

Once paid, the buyer is admitted to T's event with T, and each day they had is kept: they get
that day's own ticket that needs T, so a pass of N days counts it. Nothing is ever paid back.
A refund around an upgrade is flagged for the admins, nothing else.

No tag and no kind of its own: what leads where follows from the tickets' ``requires`` tags.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from . import events, sales, ticketsales
from .core import Services

log = logging.getLogger(__name__)

DONE = ("paid", "active")
# an order the money of which went back: nothing of it is credited
BACK = ("refunded", "refunded_admitted", "mollie_refunded", "charged_back")


@dataclass
class Source:
    """A ticket the upgrade starts from. DAY: it is of another event, a day the new ticket
    opens; else of the same event."""

    ev: events.Event
    t: events.Ticket
    day: bool
    order: dict[str, Any] | None = None  # what paid for it (``Books.order_of``)


@dataclass
class Plan:
    w: ticketsales.Wanted
    who: str
    env: str
    sources: list[Source]
    days: dict[str, dict[str, Any]] = field(default_factory=dict)  # the days the pass will hold
    limit: int | None = None  # how many it may hold

    @property
    def too_many(self) -> bool:
        return self.limit is not None and len(self.days) > self.limit


# ── what leads to a ticket ──────────────────────────────────────────────────────────────────
def opened_by(svc: Services, ev: events.Event, w: ticketsales.Wanted) -> events.Ticket | None:
    """The free ticket of EV that needs the ticket W by name (an open one before one that takes
    an application); None when W opens nothing there."""
    got = []
    for t in events.tickets(svc, ev):
        req = t.requires or {}
        if t.priced or not req.get("ok") or req.get("ticket") != w.t.d:
            continue
        if req.get("coord") and req["coord"] != w.ev.coord:
            continue
        got.append(t)
    return min(got, key=lambda t: (t.closed, t.position)) if got else None


def cheaper(p: events.Ticket, t: events.Ticket) -> bool:
    """Whether P costs less than T: list prices before VAT, in the same currency and with the
    VAT stated the same way."""
    a, b = ticketsales.list_net(p, t), ticketsales.list_net(t, t)
    if a is None or b is None or a[0] != b[0]:
        return False
    # a ticket that is not on sale has no VAT read (it goes with the current price)
    if p.amount and (p.vat, p.vat_included) != (t.vat, t.vat_included):
        return False
    return a[1] < b[1]


class Books:
    """The orders an upgrade looks at, read once: everything open or active."""

    def __init__(self, svc: Services):
        self.svc = svc
        self.orders = sales.store(svc).orders((*sales.OPEN, "active"))
        self.by_id = {o["id"]: o for o in self.orders}
        self.upgrades = [o for o in self.orders if o.get("upgrade")]

    def get(self, oid: str | None) -> dict[str, Any] | None:
        if not oid:
            return None
        return self.by_id.get(oid) or sales.store(self.svc).order(oid)

    def order_of(self, ticket: str, who: str, env: str) -> dict[str, Any] | None:
        """The order that admitted WHO with TICKET (the newest whose money stands); None when a
        host admitted them by hand."""
        mine = [
            o
            for o in self.orders
            if o["state"] == "active"
            and o.get("ticket") == ticket
            and o.get("ticket_pubkey") == who
            and sales.env_of(o) == env
            and not sales.gifts_only(o)
        ]
        return next((o for o in mine if not void(o)), mine[0] if mine else None)

    def credited(self, item: dict[str, Any], who: str, but: str = "") -> dict | None:
        """The upgrade order that credits this ticket already: open, or paid and its money
        stands. A ticket with an order is known by that order, whoever's key holds it now (an
        account may have moved); one a host gave, by its holder."""
        for o in self.upgrades:
            if o["id"] == but or (o["state"] in DONE and void(o)):
                continue
            for x in o["upgrade"]["from"]:
                if item["order"]:
                    if x["order"] == item["order"]:
                        return o
                elif (
                    not x["order"]
                    and x["ticket"] == item["ticket"]
                    and o["upgrade"]["pubkey"] == who
                    and o["state"] not in DONE
                ):
                    return o
        return None


class Holdings:
    """The tickets one person holds, and the orders, read once for several tickets asked about.
    FOR_: only what can lead to one of these tickets of one event is looked at (a page that
    shows them): a held ticket without a price leads nowhere, nor does a day none of them opens."""

    def __init__(self, svc: Services, who: str, for_: list[events.Ticket] | None = None):
        self.svc, self.who = svc, who
        self.held = {d: x[0] for d, x in events.held_by(svc, who).items()}
        self._seen: dict[str, tuple[events.Event, list[events.Ticket], bool] | None] = {}
        self._picked: dict[str, dict[str, dict[str, Any]]] = {}
        self._books: Books | None = None
        self.leads = set(self.held) if for_ is None else self._leads(for_)

    def _leads(self, wanted: list[events.Ticket]) -> set[str]:
        """Two questions to the relay for all of it, instead of several per event held. What
        comes back is only a hint: ``plan`` reads the events that are left as they stand."""
        if not wanted or not self.held:
            return set()
        here = wanted[0].d.partition(":")[0]
        mine = events.community(
            self.svc, [{"kinds": [events.TICKET_KIND], "#d": sorted(set(self.held.values()))}]
        )
        coords = {
            str(events.tag(e, "a") or "")
            for e in mine
            if events.has(e, "price") or events.has(e, "price_at")
        } - {""}
        if not coords:
            return set()
        names = {t.d for t in wanted}
        found = events.community(self.svc, [{"kinds": [events.TICKET_KIND], "#a": sorted(coords)}])
        out = {
            str(events.tag(e, "d") or "").partition(":")[0]
            for e in found
            if (events.requires_of(e) or {}).get("ticket") in names
        }
        return {d for d in self.held if d in out or d == here}

    @property
    def books(self) -> Books:
        if self._books is None:
            self._books = Books(self.svc)
        return self._books

    def picked(self, ticket: str) -> dict[str, dict[str, Any]]:
        if ticket not in self._picked:
            self._picked[ticket] = events.picked(self.svc, ticket, self.who)
        return self._picked[ticket]

    def of(self, d: str) -> tuple[events.Event, list[events.Ticket], bool] | None:
        """(the event, its tickets, whether they were admitted by a test order); None when it is
        gone or cancelled."""
        if d not in self._seen:
            ev = events.load(self.svc, d)
            if ev is None or ev.status == "cancelled":
                self._seen[d] = None
            else:
                test = self.who in events.people(self.svc, ev).tests
                self._seen[d] = (ev, events.tickets(self.svc, ev), test)
        return self._seen[d]


def plan(svc: Services, w: ticketsales.Wanted, who: str, env: str, h: Holdings) -> Plan | None:
    """What WHO could upgrade to W from, or None."""
    if not who or not w.t.priced or h.held.get(w.ev.d) == w.t.d:
        return None
    out = Plan(w, who, env, [])
    limits: list[int] = []

    def opens(ev: events.Event) -> bool:
        into = opened_by(svc, ev, w)
        if into is None:
            return False
        out.days[ev.d] = {
            "event_link": events.link_of(svc, ev),
            "event_title": ev.title,
            "start": events._iso(ev.start),
        }
        if n := (into.requires or {}).get("limit"):
            limits.append(int(n))
        return True

    for d, held in h.held.items():
        if d not in h.leads:
            continue
        got = h.of(d)
        if got is None:
            continue
        ev, tks, test = got
        t = next((t for t in tks if t.d == held), None)
        if t is None or not t.priced or test != (env == "test") or not cheaper(t, w.t):
            if d == w.ev.d:
                return None  # their ticket of this event is not one that is upgraded to W
            continue
        if d == w.ev.d:
            out.sources.append(Source(ev, t, day=False))
            for day in h.picked(t.d):  # the days they picked with it
                if (seen := h.of(day)) is not None:
                    opens(seen[0])
        elif opens(ev):
            out.sources.append(Source(ev, t, day=True))
    if not out.sources:
        return None
    for s in out.sources:
        s.order = h.books.order_of(s.t.d, who, env)
    out.sources.sort(key=lambda s: (s.day, events._iso(s.ev.start) or "", s.ev.d))
    out.days = dict(sorted(out.days.items(), key=lambda x: (x[1]["start"] or "", x[0])))
    out.limit = min(limits) if limits else None
    return out


def wanted(svc: Services, w: ticketsales.Wanted, who: str, env: str) -> Plan:
    """The plan of an order: 409 ``no_upgrade`` / ``too_many_days`` when there is none."""
    from .holder_invites import ApiError

    got = plan(svc, w, who, env, Holdings(svc, who)) if who else None
    if got is None:
        raise ApiError(409, "no_upgrade", "You have no ticket that can be upgraded to this one.")
    if got.too_many:
        n = got.limit
        exc = ApiError(
            409,
            "too_many_days",
            f"This ticket opens {n} {'day' if n == 1 else 'days'} and you have "
            f"{len(got.days)}. Pick a ticket for more days.",
        )
        exc.extra.update(limit=n, used=len(got.days), days=list(got.days.values()))
        raise exc
    return got


# ── what was paid ───────────────────────────────────────────────────────────────────────────
def void(o: dict[str, Any] | None) -> bool:
    """Not an order whose money stands: none, not active, or refunded."""
    if o is None or o["state"] not in DONE or o.get("closed") or o.get("refunded"):
        return True
    return any(f in BACK for f in o.get("flags") or [])


def paid(books: Books, o: dict[str, Any] | None) -> tuple[int, int]:
    """What was really paid for the buyer's own ticket of an order, in cents, (before VAT, with
    VAT): after codes and what a contribution covered; for a pass someone gave away, what the
    giver paid for it; for an upgrade, the difference and what it credited, as far as that money
    still stands."""
    if o is None or void(o):
        return 0, 0
    if o.get("gift_of"):
        src, row = books.get(o.get("gift_from")), sales.store(books.svc).invite(o["gift_of"])
        if src is None or void(src) or row is None:
            return 0, 0
        n = 0
        for x in src.get("lines") or []:
            if x.get("own"):
                continue
            n += int(x["count"])
            if int(row["n"]) < n:
                tot = x["total"]
                return int(tot["net"]) // int(x["count"]), int(tot["gross"]) // int(x["count"])
        return 0, 0
    own = next((x for x in sales.lines_of(o) if x.get("own")), None)
    net, gross = (int(own["total"]["net"]), int(own["total"]["gross"])) if own else (0, 0)
    if up := o.get("upgrade"):
        was = [
            (min(n, x["credit"]), min(g, x["credit_gross"]))
            for x in up["from"]
            for n, g in [paid(books, books.get(x["order"]))]
        ]
        net += min(sum(n for n, _g in was), up["credit"])
        gross += min(sum(g for _n, g in was), up["credit_gross"])
    return net, gross


def items(p: Plan, books: Books) -> list[dict[str, Any]]:
    """The sources as an order keeps them, each with its credit (cents, before and with VAT)."""
    out = []
    for s in p.sources:
        # the order as it is now: BOOKS may be read later than the plan
        o = books.order_of(s.t.d, p.who, p.env)
        net, gross = paid(books, o)
        item = {
            "ticket": s.t.d,
            "event": s.ev.d,
            "event_title": s.ev.title,
            "ticket_title": s.t.title,
            "day": s.day,
            "order": o["id"] if o else None,
            "credit": net,
            "credit_gross": gross,
        }
        other = books.credited(item, p.who) if net else None
        if other is not None and other["state"] in DONE:
            item.update(credit=0, credit_gross=0)  # counted once
        out.append(item)
    return out


def still(svc: Services, o: dict[str, Any], w: ticketsales.Wanted) -> bool:
    """Whether an open upgrade order still says what its buyer would get now: started from the
    same tickets, paid by the same orders, for the same credit. Another day bought since, or a
    refund: it does not."""
    up = o["upgrade"]
    h = Holdings(svc, up["pubkey"])
    p = plan(svc, w, up["pubkey"], sales.env_of(o), h)
    if p is None:
        return False

    def key(rows: list[dict[str, Any]]) -> list[tuple]:
        return sorted((x["ticket"], x["order"] or "", x["credit"]) for x in rows)

    return key(items(p, h.books)) == key(up["from"])


def open_orders(svc: Services, who: str) -> list[dict[str, Any]]:
    """WHO's upgrade orders that wait: to be paid, or paid and not admitted yet."""
    return [
        o
        for o in sales.store(svc).orders(sales.OPEN)
        if o.get("upgrade") and o["upgrade"]["pubkey"] == who
    ]


def gives_way(o: dict[str, Any]) -> bool:
    """Whether an open upgrade order may be replaced by a new one: unpaid, by card, and nothing
    invoiced. An invoice (or a transfer's reference, mailed) stands until it is paid or ends."""
    return (
        o["state"] in ("confirm", "pending", "invoiced")
        and o.get("pay") == "card"
        and not (o.get("invoice") or {}).get("move_id")
        and not (o.get("pdf_invoice") or {}).get("number")
    )


def pending(o: dict[str, Any]) -> Exception:
    """409 ``upgrade_pending`` with the order that stands."""
    from .holder_invites import ApiError

    exc = ApiError(409, "upgrade_pending", "An upgrade of your ticket is waiting to be paid.")
    exc.extra["order"] = o["id"]
    return exc


def to_replace(svc: Services, p: Plan) -> list[dict[str, Any]]:
    """The open upgrade orders that credit one of these tickets and give way to a new one
    (``gives_way``); ``pending`` when one of them stands. Asked under the checkout's lock: two
    open orders never credit one ticket."""
    mine = {s.t.d for s in p.sources}
    paid_by = {s.order["id"] for s in p.sources if s.order}
    found = [
        o
        for o in sales.store(svc).orders(sales.OPEN)
        if o.get("upgrade")
        and any(
            x["order"] in paid_by or (x["ticket"] in mine and o["upgrade"]["pubkey"] == p.who)
            for x in o["upgrade"]["from"]
        )
    ]
    for o in found:
        if not gives_way(o):
            raise pending(o)
    return found


# ── the price ───────────────────────────────────────────────────────────────────────────────
def _from(rows: list[str]) -> str:
    names = [f"{n} × {t}" if n > 1 else t for t, n in Counter(rows).items()]
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]


def title(p: Plan) -> str:
    """The order's name: "2-week pass, upgrade from 3-day pass · <event>"."""
    what = f"{p.w.t.title}, upgrade from {_from([s.t.title for s in p.sources])}"
    return f"{what} · {p.w.ev.title}"[:200] if p.w.ev.title else what[:200]


def record(
    svc: Services,
    p: Plan,
    books: Books,
    after: tuple[int, int] | None = None,
    note: str = "",
    kind: str = "person",
) -> dict[str, Any]:
    """The order's ``upgrade``: its sources and the sums, in cents before VAT, and ``unit``, the
    difference as the order's price (``sales.split``: with VAT for a person, before it for an
    organisation). AFTER: the ticket's price less a code, (before VAT, with VAT); NOTE: what
    took that off, for the invoice's line."""
    price, full, rate = ticketsales.amounts(p.w.t)
    net, gross = after or (price, full)
    rows = items(p, books)
    credit = min(sum(x["credit"] for x in rows), net)
    credit_gross = min(sum(x["credit_gross"] for x in rows), gross)
    if kind != "organisation" and p.w.t.vat_included:
        # prices that include their VAT are subtracted as they are said: 200 − 100 = 100
        unit = gross - credit_gross
    else:
        unit = net - credit
        if kind != "organisation":
            unit += sales._round(Decimal(unit) * rate / 100)
    return {
        "from": rows,
        "pubkey": p.who,
        "price": price,
        "off": price - net,
        "code": note,
        "credit": credit,
        "credit_gross": credit_gross,
        "unit": unit,
        "to_pay": sales.split(unit, rate, 0, kind)["net"],
    }


def line(p: Plan, rec: dict[str, Any], kind: str) -> dict[str, Any]:
    """The order's one line, on the invoice and the receipt: the difference, and what it is."""
    rate = ticketsales.amounts(p.w.t)[2]
    said = []
    if rec["credit"]:
        said.append(f"already paid: {_money(rec['credit'])} before VAT")
    if rec["off"]:
        said.append(f"{rec['code']}: −{_money(rec['off'])}")
    return {
        "ticket": p.w.t.d,
        "d": p.w.t.d,
        "name": title(p) + (f" ({'; '.join(said)})" if said else ""),
        "count": 1,
        "unit": rec["unit"],
        "vat_rate": float(rate),
        "percent_off": 0,
        "own": True,
        "total": sales.split(rec["unit"], rate, 0, kind),
    }


def _money(cents: int) -> str:
    return f"€{cents / 100:,.2f}"


def shown(
    svc: Services, rec: dict[str, Any], currency: str, vat: float | Decimal | str
) -> dict[str, Any]:
    """An upgrade as the API says it, sums before VAT."""
    rate = Decimal(str(vat or 0))
    return {
        "from": [
            {
                "event_link": ticketsales.link(svc, x["event"]),
                "event_title": x["event_title"],
                "ticket_title": x["ticket_title"],
            }
            for x in rec["from"]
        ],
        "price": sales.euros(rec["price"]),
        "credit": sales.euros(rec["credit"]),
        "to_pay": sales.euros(rec["to_pay"]),
        "currency": currency,
        "vat": f"{rate.normalize():f}" if rate else None,
    }


def offered(
    svc: Services, w: ticketsales.Wanted, viewer: str, env: str, h: Holdings
) -> dict[str, Any] | None:
    """``upgrade`` of a ticket in ``GET /events/<link>``: null when there is none to order."""
    p = plan(svc, w, viewer, env, h)
    if p is None or p.too_many:
        return None
    return shown(svc, record(svc, p, h.books), w.t.currency, w.t.vat)


# ── a paid upgrade ──────────────────────────────────────────────────────────────────────────
def changed(svc: Services, o: dict[str, Any], who: str) -> bool:
    """Whether what the order credited is no longer so when it is paid: a ticket they no longer
    hold, money that went back, or that another upgrade used. They paid: they get in, the
    admins look (flag ``upgrade_changed``)."""
    held = {d: x[0] for d, x in events.held_by(svc, who).items()}
    books = Books(svc)
    if held.get(o["event"]) in (o["upgrade"].get("instead_of") or []):
        return True  # let in by an order this one replaced: both were paid
    for x in o["upgrade"]["from"]:
        if held.get(x["event"]) != x["ticket"]:
            return True
        if paid(books, books.get(x["order"]))[0] < x["credit"]:
            return True
        if x["credit"] and books.credited(x, who, but=o["id"]) is not None:
            return True
    return False


def replaces(o: dict[str, Any], ticket: str) -> bool:
    """Whether the order's ticket takes the place of TICKET, the one its buyer holds: one it
    started from, or the cheaper one of an order it replaced (paid after all)."""
    up = o.get("upgrade") or {}
    return ticket in (up.get("instead_of") or []) or any(
        x["ticket"] == ticket for x in up.get("from") or []
    )


def instead_of(rec: dict[str, Any], replaced: list[dict[str, Any]]) -> list[str]:
    """The tickets of the orders this one replaced, when they cost less than its own: if one is
    paid after all and lets the person in first, this better ticket still takes its place."""
    return [o["ticket"] for o in replaced if o["upgrade"]["price"] < rec["price"]]


def keep_days(svc: Services, o: dict[str, Any], who: str) -> None:
    """After the admission: each day they had stays theirs, as a day of the new pass: admitted
    again on that event with its own ticket that needs the new one. The days bought alone, and
    the ones picked with the pass they had. A day that has no such ticket is left as it is.
    Done again (a step tried twice), it changes nothing."""
    w = ticketsales._load(svc, o["ticket"])
    held = {d: x[0] for d, x in events.held_by(svc, who).items()}
    if w is None or held.get(o["event"]) != o["ticket"]:
        return
    todo = {x["event"]: x["ticket"] for x in o["upgrade"]["from"] if x["day"]}
    for x in o["upgrade"]["from"]:
        if not x["day"]:
            todo.update({d: v["ticket"] for d, v in events.picked(svc, x["ticket"], who).items()})
    for ticket in o["upgrade"].get("instead_of") or []:
        todo.update({d: v["ticket"] for d, v in events.picked(svc, ticket, who).items()})
    test = [["test", "1"]] if sales.env_of(o) == "test" else []
    for d, ticket in todo.items():
        if held.get(d) != ticket:
            continue  # taken out of it since, or moved already
        ev = events.load(svc, d)
        if ev is None or ev.status == "cancelled":
            continue
        into = opened_by(svc, ev, w)
        if into is None:
            continue
        with events._issue_lock:
            ppl = events.people(svc, ev)
            tags = events._ticket_tags(ev, who, into, [["by", "checkout"], *test])
            if not events.admit(svc, ev, into, who, tags, ppl):
                raise RuntimeError("a day's group could not be reached")


def money_back(svc: Services, o: dict[str, Any]) -> None:
    """The money of order O went back (ticketsales.refunded, Mollie): when an upgrade credited it,
    or an upgrade of that upgrade, all of them say so. Nothing else changes."""
    st = sales.store(svc)
    done = [u for u in st.orders(DONE) if u.get("upgrade")]
    back = {o["id"]}
    more = True
    while more:
        more = False
        for up in done:
            if up["id"] in back:
                continue
            for x in up["upgrade"]["from"]:
                src = st.order(x["order"]) if x["order"] else None
                if x["credit"] and src and {src["id"], src.get("gift_from")} & back:
                    back.add(up["id"])
                    more = True
                    now = st.order(up["id"]) or up
                    st.update(up["id"], flags=sales._flag(now, "upgrade_source_refunded"))
                    log.warning("sales: order %s: refunded, credited by %s", o["id"], up["id"])
                    break
    if len(back) > 1:
        now = st.order(o["id"]) or o
        st.update(o["id"], flags=sales._flag(now, "refunded_upgraded"))


__all__ = ["Books", "Holdings", "changed", "keep_days", "money_back", "offered", "plan", "wanted"]
