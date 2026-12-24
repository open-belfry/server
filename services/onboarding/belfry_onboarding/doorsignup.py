"""At the door with a ticket of the parent event (EV-118, docs/checkin.md §3).

The owner: "when checking in somebody, it should accept a ticket from a parent event (in that
case, it should show clearly what ticket it is and confirm to sign up that person and check them
in for this event)."

``POST /events/<d>/checkin {"code"}`` (checkin.py) comes here with a code that is nobody's at
this event. ``find``: whose it is at an event this one is part of (its ``a`` tag) or one a ticket
of this event ``requires``. ``question``: what the scanner asks. ``sign_up``: after the yes, the
person gets a ticket of this event, as a host admitting them by hand would give it.
"""

from __future__ import annotations

import datetime as dt
import hmac
import logging
from dataclasses import dataclass
from typing import Any

from . import events
from .core import Services

log = logging.getLogger(__name__)

PARENTS_MAX = 5  # how many events one scan may look at (an event has one parent)


@dataclass
class Found:
    """Whose code it is, and the ticket of the other event (PARENT) it stands for."""

    parent: events.Event
    pubkey: str
    ticket: str  # its d
    title: str
    rsvp: bool  # no ticket type behind it: they said Going to an event without tickets
    test: bool


@dataclass
class Plan:
    """The ticket of this event they would get."""

    ticket: events.Ticket
    full: bool
    limit: int | None = None  # a pass that opens N tickets: N, and the ones it opened
    days: list[dict[str, Any]] | None = None
    used_up: bool = False  # it opened all it opens: nobody is signed up on it

    def pass_fields(self) -> dict[str, Any]:
        if self.limit is None or self.days is None:
            return {}
        return {
            "limit": self.limit,
            "used": len(self.days),
            "days": [{k: v[k] for k in ("event_link", "event_title", "start")} for v in self.days],
        }


def parents(ev: events.Event, tks: list[events.Ticket]) -> list[tuple[str, str | None]]:
    """The events whose tickets are taken at EV's door, one level up: (d, coordinate when the tag
    gave one). The event it is part of (the ``a`` tag marked ``parent``, else a plain one to a
    calendar event), then those its tickets require."""
    marked: list[tuple[str, str | None]] = []
    plain: list[tuple[str, str | None]] = []
    for t in ev.version.get("tags", []):
        m = events.COORD_RE.match(str(t[1])) if t[:1] == ["a"] and len(t) > 1 else None
        if m:
            (marked if len(t) > 3 and t[3] == "parent" else plain).append((m.group(3), m.group(0)))
    out = marked[:1] or plain
    for tk in tks:
        if tk.requires and tk.requires["ok"]:
            out.append((tk.requires["event"], tk.requires["coord"]))
    return [x for x in dict.fromkeys(out) if x[0] != ev.d][:PARENTS_MAX]


def find(svc: Services, ev: events.Event, tks: list[events.Ticket], code: str) -> Found | None:
    """Whose ticket of a parent CODE is. Each parent's people are read once."""
    from . import checkin, testers

    seen: set[str] = set()
    for d, coord in parents(ev, tks):
        if d in seen:
            continue
        parent = events.load(svc, d)
        if parent is None or (coord and coord != parent.coord):
            continue
        seen.add(d)
        ppl = events.people(svc, parent)
        ptks = events.tickets(svc, parent)
        have = checkin.holders(parent, ppl, ptks)
        who = next(
            (p for p in have if hmac.compare_digest(checkin.ticket_code(svc, d, p), code)), None
        )
        if who is None:
            continue
        test = who in ppl.tests
        if test and not testers.is_tester_key(svc, who):
            return None  # a test order counts only while its holder is a tester
        t = next((t for t in ptks if t.d == have[who]), None)
        rsvp = have[who] == f"{d}:{events.FREE}" and (t is None or t.implicit)
        return Found(parent, who, have[who], t.title if t else "", rsvp, test)
    return None


def _opens(t: events.Ticket, found: Found) -> bool:
    """Whether the ticket T is there for people with the ticket they showed."""
    r = t.requires
    return bool(
        r
        and r["ok"]
        and r["event"] == found.parent.d
        and r["coord"] in (None, found.parent.coord)
        and (r["ticket"] == found.ticket if r["ticket"] else not found.rsvp)
    )


def plan(
    svc: Services,
    ev: events.Event,
    tks: list[events.Ticket],
    ppl: events.People,
    found: Found,
) -> Plan:
    """Which ticket of EV they get: the free one that needs the ticket they showed; else a free
    one that needs no other ticket (an open one first); else, with only priced ones or ones for
    other passes, the plain ``<d>:free`` of an event without ticket types: nobody is written down
    as having bought what they did not. ``used_up``: the ticket is for their pass, which opened
    all it opens. A full ticket is said (``full``), not refused: the host at the door decides."""

    def full(t: events.Ticket) -> bool:
        return t.quantity is not None and ppl.taken(t.d) >= t.quantity

    free = [t for t in tks if not t.priced]
    mine = [t for t in free if _opens(t, found)]
    spent: Plan | None = None
    for t in sorted(mine, key=full):
        limit = (t.requires or {}).get("limit")
        if not limit:
            return Plan(t, full(t))
        days = list(events.picked(svc, found.ticket, found.pubkey).values())
        got = Plan(t, full(t), limit, days, len(days) >= limit)
        if not got.used_up:
            return got
        spent = spent or got
    if spent:
        return spent
    member = events.is_member(svc, found.pubkey)
    others = [t for t in free if t.requires is None]
    if others:
        t = min(others, key=lambda t: (t.closed or (t.members and not member), full(t)))
        return Plan(t, full(t))
    plain = events.Ticket(d=f"{ev.d}:{events.FREE}", id=events.FREE, title="RSVP", implicit=True)
    return Plan(plain, bool(tks) and all(full(t) for t in tks))


def _a(what: str) -> str:
    return ("an " if what[:1].lower() in "aeio8" and what else "a ") + what


def _dates(days: list[dict[str, Any]]) -> str:
    """ "Mon 25, Tue 26, Fri 29 Jan": each day where its event is, the month once per month."""
    at = []
    for x in days:
        raw = str(x.get("start") or "")
        if len(raw) == 10:
            at.append(dt.date.fromisoformat(raw))
        elif raw:
            at.append(dt.datetime.fromisoformat(raw).astimezone(events._zone(x.get("tz") or "")))
    out = []
    for i, d in enumerate(at):
        last = i + 1 == len(at) or (at[i + 1].year, at[i + 1].month) != (d.year, d.month)
        out.append(d.strftime("%a %-d %b" if last else "%a %-d"))
    return ", ".join(out)


def _refuse_used_up(svc: Services, p: Plan, found: Found, person: dict[str, Any]) -> None:
    """409 ``requires_used_up``: a yes at the door does not change it."""
    from .holder_invites import ApiError

    if not p.used_up:
        return
    title, n = found.title or "Ticket", p.limit
    text = f"{title}: its day is used" if n == 1 else f"{title}: its {n} days are used"
    dates = _dates(p.days or [])
    exc = ApiError(409, "requires_used_up", f"{text}: {dates}." if dates else text + ".")
    exc.extra = {"person": person, **_from(svc, p, found)}
    raise exc


def _from(svc: Services, p: Plan, found: Found) -> dict[str, Any]:
    out = {
        "event_link": events.link_of(svc, found.parent),
        "event_title": found.parent.title,
        "ticket_title": found.title or ("RSVP" if found.rsvp else "Ticket"),
        **p.pass_fields(),
    }
    if found.test:
        out["test"] = True
    return out


def refuse_cancelled(ev: events.Event, found: Found) -> None:
    from .holder_invites import ApiError

    if ev.status == "cancelled":
        raise ApiError(409, "cancelled", "This event is cancelled.")
    if found.parent.status == "cancelled":
        # the code every scanner knows: no ticket for this event
        raise ApiError(
            404, "no_ticket", f"{found.parent.title} is cancelled: its tickets don't count here."
        )


def question(
    svc: Services,
    ev: events.Event,
    tks: list[events.Ticket],
    ppl: events.People,
    found: Found,
    role: str,
) -> dict[str, Any]:
    """Who it is, the ticket they showed, and the sentence that says so. Nothing is recorded.
    ``person`` has no ticket here yet: ``ticket`` and ``ticket_title`` are empty."""
    refuse_cancelled(ev, found)
    p = plan(svc, ev, tks, ppl, found)
    person = _person(svc, ppl, found, role)
    _refuse_used_up(svc, p, found, person)
    name = person["name"]
    where = found.parent.title
    has = f"is going to {where}" if found.rsvp else f"has {_a(found.title or 'ticket')} of {where}"
    text = f"{name or 'This person'} {has} and is not signed up for this event."
    if found.test:
        text += " It is a test ticket."
    if p.full:
        text += " This event is full."
    return {
        "person": person,
        "from": _from(svc, p, found),
        "full": p.full,
        "message": text,
    }


def _person(svc: Services, ppl: events.People, found: Found, role: str) -> dict[str, Any]:
    return {
        "pubkey": found.pubkey,
        "name": events.names(svc, [found.pubkey]).get(found.pubkey, ""),
        "ticket": "",
        "ticket_title": "",
        "rsvp": ppl.rsvps.get(found.pubkey),
        "checked_in": None,
        "role": role,
    }


def sign_up(
    svc: Services,
    ev: events.Event,
    tks: list[events.Ticket],
    found: Found,
    caller: str,
    role: str,
) -> tuple[events.Ticket | None, events.People, bool]:
    """They get their ticket of EV: (the ticket, None when they had one by now; the event's
    people; whether it was full). The same admission as a host's own (``by`` CALLER), one person
    at a time with every other ticket handed out, so a pass's last day is given once."""
    from .holder_invites import ApiError

    refuse_cancelled(ev, found)
    who = found.pubkey
    with events._issue_lock:
        ppl = events.people(svc, ev)
        if who in ppl.holders or ev.d in events.held_by(svc, who):
            return None, ppl, False
        p = plan(svc, ev, tks, ppl, found)
        if p.used_up:
            _refuse_used_up(svc, p, found, _person(svc, ppl, found, role))
        if not events.is_member(svc, who):
            # a guest: one more guest pass, this group's, as when they take a ticket themselves
            svc.odoo.event_guest_pass(who, ev.group, ev.guest_until(), "active")
        app = ppl.applications.get(who)
        extra = [["by", caller]] + ([["e", app["id"]]] if app else [])
        if found.test:
            extra.append(["test", "1"])  # stays a test ticket: no place taken
        events.store(svc).once(events.door_key(ev.d, who))  # no "You're going" mail
        tags = events._ticket_tags(ev, who, p.ticket, extra)
        if not events.admit(svc, ev, p.ticket, who, tags, ppl):
            raise ApiError(503, "relay", "The event could not be reached. Try again.")
    log.info("events %s: someone with a ticket of %s signed up at the door", ev.d, found.parent.d)
    return p.ticket, ppl, p.full


def thread_later(svc: Services, ev: events.Event, pubkey: str, ticket: str) -> None:
    """EV-74: their thread with the hosts when the event asks questions, made behind the answer:
    the door never waits for it (the round makes it when this fails)."""
    from . import eventthreads

    def make(s: Services, e: events.Event) -> None:
        eventthreads.for_holder(s, e, pubkey, ticket)

    events._behind(svc, ev, make)
