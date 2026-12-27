"""EV-118: at an event's door, the ticket of its parent event (docs/checkin.md §3)."""

# ruff: noqa: F811
from __future__ import annotations

import datetime as dt
import logging
import threading
import time

import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import checkin, doorsignup, events, eventthreads, mailer, sitesessions
from belfry_onboarding.app import create_app
from belfry_onboarding.holder_invites import ApiError

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_passes import DAYS, THREE, a_ticket, an_event, fortnight
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_site_sessions import VILLAGE, admit, guest, passes, site  # noqa: F401 — fixtures
from .test_testers import envs, make_tester  # noqa: F401 — fixtures
from .test_ticket_sales import fair  # noqa: F401 — fixtures

TWO = f"{VILLAGE}:two"
TALK = "talk01"
GROUPS = events.groups  # the real one: the fixtures read the fake relay directly


@pytest.fixture
def door(site, monkeypatch):
    """The village with its passes and days, and a talk that is part of it by its ``a`` tag."""
    rsvc, w, ada = site
    monkeypatch.setattr(checkin, "groups_pubkey", lambda svc: pk(w.gkey))
    known: dict[str, str] = {}
    monkeypatch.setattr(events, "names", lambda svc, ks: {k: known[k] for k in ks if k in known})
    fortnight(w, ada)
    talk(w, ada)
    return rsvc, w, ada, known


def talk(w, host, *more):
    parent = ["a", f"31923:{pk(host)}:{VILLAGE}", "", "parent"]
    return an_event(w, host, TALK, "The talk", int(time.time()) + 20 * 86400, parent, *more)


def holder(rsvc, w, known, ticket=TWO, name="Lina Moreau", *more):
    key, _ = person(rsvc, f"{name.split()[0].lower()}@example.org", name)
    known[pk(key)] = name
    admit(w, pk(key), ticket, *more)
    return key


def code_of(rsvc, key, d=VILLAGE) -> str:
    return checkin.ticket_code(rsvc, d, key if isinstance(key, str) else pk(key))


def at(rsvc, who, d, code, **more):
    """The check-in itself, as the route runs it."""
    return checkin.checkin(rsvc, events.load(rsvc, d), pk(who), {"code": code, **more})


def refused(rsvc, who, d, code, **more) -> ApiError:
    with pytest.raises(ApiError) as e:
        at(rsvc, who, d, code, **more)
    return e.value


def admissions(w, d, who) -> list[dict]:
    return [
        e
        for e in w.grp.events
        if e["kind"] == 9000 and ["h", "ev-" + d] in e["tags"] and events.tag(e, "p") == who
    ]


def test_the_question_the_yes_and_the_second_scan(door):
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known)
    code = code_of(rsvc, lina)
    with TestClient(create_app(rsvc)) as c:
        path = f"/events/{TALK}/checkin"
        r = call(c, ada, path, {"code": code})
        want = {
            "pubkey": pk(lina),
            "name": "Lina Moreau",
            "ticket": "",
            "ticket_title": "",
            "rsvp": None,
            "checked_in": None,
            "role": "member",
        }
        source = {
            "event_link": VILLAGE,
            "event_title": "The village",
            "ticket_title": "2-week pass",
        }
        text = "Lina Moreau has a 2-week pass of The village and is not signed up for this event."
        assert r.status_code == 409
        assert r.json() == {
            "error": "sign_up",
            "message": text,
            "person": want,
            "from": source,
            "full": False,
        }
        r = call(c, ada, path, {"code": code, "peek": True, "sign_up": True})
        assert r.status_code == 200 and r.json() == {
            "person": want,
            "already": False,
            "sign_up": True,
            "from": source,
            "full": False,
            "message": text,
        }
        here = [e["kind"] for e in w.grp.events if ["h", "ev-" + TALK] in e["tags"]]
        assert here == [9007], "a question records nothing"
        # what an older app does after a peek: the person's key, which has no ticket here
        assert call(c, ada, path, {"pubkey": pk(lina)}).json()["error"] == "no_ticket"
        yes = {"code": code, "sign_up": True, "client_id": "scan-0001"}
        r = call(c, ada, path, yes)
        assert r.status_code == 200, r.text
        got = r.json()
        assert got["signed_up"] is True and got["already"] is False and got["full"] is False
        assert got["person"]["checked_in"] and got["person"]["ticket"] == f"{TALK}:free"
        (put,) = admissions(w, TALK, pk(lina))
        assert put["tags"] == [
            ["h", "ev-" + TALK],
            ["p", pk(lina), "member"],
            ["ticket", f"{TALK}:free"],
            ["paid", "free"],
            ["a", f"31923:{pk(ada)}:{TALK}"],
            ["by", pk(ada)],
        ]
        # the answer that got lost, and the next scan
        assert call(c, ada, path, yes).json() == got
        r = call(c, ada, path, {"code": code, "sign_up": True})
        assert r.json()["already"] is True and "signed_up" not in r.json()
        assert call(c, ada, path, {"code": code}).json()["already"] is True
        assert len(admissions(w, TALK, pk(lina))) == 1
        # the lists and their own page have them
        assert call(c, ada, f"/events/{TALK}/attendees", {}).json()["checked_in"] == 1
        # undone: still signed up, and no question the next time
        r = call(c, ada, path, {"code": code, "undo": True})
        assert r.json()["person"]["checked_in"] is None
        assert call(c, ada, path, {"code": code}).json()["person"]["checked_in"]


def test_undo_with_a_parents_ticket_signs_nobody_up(door):
    rsvc, w, ada, known = door
    code = code_of(rsvc, holder(rsvc, w, known))
    e = refused(rsvc, ada, TALK, code, undo=True, sign_up=True)
    assert (e.status, e.error) == (404, "no_ticket")


def test_which_ticket_they_get(door):
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known)
    ev = events.load(rsvc, TALK)

    def chosen():
        tks = events.tickets(rsvc, ev)
        found = doorsignup.find(rsvc, ev, tks, code_of(rsvc, lina))
        p = doorsignup.plan(rsvc, ev, tks, events.people(rsvc, ev), found)
        return p.ticket.id, p.full

    assert chosen() == ("free", False)
    a_ticket(w, ada, f"{TALK}:vip", "VIP", ["price", "50", "EUR"], ["quantity", "0"])
    assert chosen() == ("free", True), "only priced ones: the plain ticket"
    a_ticket(w, ada, f"{TALK}:three", "3-day people", ["requires", VILLAGE, THREE])
    assert chosen() == ("free", False), "never a ticket for another pass"
    a_ticket(w, ada, f"{TALK}:ask", "On request", ["closed"], ["prompt", "Why?"])
    assert chosen()[0] == "ask", "a host's yes at the door is the approval"
    a_ticket(w, ada, f"{TALK}:open", "Everyone", ["quantity", "0"])
    assert chosen() == ("open", True)
    a_ticket(w, ada, f"{TALK}:pass", "Pass holders", ["requires", VILLAGE, TWO])
    assert chosen() == ("pass", False)


def test_only_priced_tickets(door):
    """No ticket type is given that nobody bought; lists, places and leaving work."""
    rsvc, w, ada, known = door
    a_ticket(w, ada, f"{TALK}:vip", "VIP", ["price", "50", "EUR"], ["quantity", "3"])
    lina = holder(rsvc, w, known)
    got = at(rsvc, ada, TALK, code_of(rsvc, lina), sign_up=True)
    assert got["person"]["ticket_title"] == "RSVP"
    ev = events.load(rsvc, TALK)
    ppl = events.people(rsvc, ev)
    assert ppl.going() == 1 and ppl.taken(f"{TALK}:vip") == 0
    rows = sitesessions.tickets(rsvc, {"pubkey": pk(lina)})
    assert {r["event_link"] for r in rows} == {VILLAGE, TALK}
    assert next(r for r in rows if r["event_link"] == TALK)["checked_in"]
    for e in w.grp.events:
        e["created_at"] -= 5  # the undo comes later than the check-in
    at(rsvc, ada, TALK, code_of(rsvc, lina), undo=True)
    assert events.leave(rsvc, ev, pk(lina))["left"] is True


def test_full_is_said_and_the_host_decides(door):
    rsvc, w, ada, known = door
    a_ticket(w, ada, f"{TALK}:open", "Everyone", ["quantity", "1"])
    bob = holder(rsvc, w, known, name="Bob Baker")
    events.join(rsvc, events.load(rsvc, TALK), pk(bob), {"ticket": "open"})
    lina = holder(rsvc, w, known)
    e = refused(rsvc, ada, TALK, code_of(rsvc, lina))
    assert e.error == "sign_up" and e.extra["full"] is True
    assert e.message.endswith("not signed up for this event. This event is full.")
    got = at(rsvc, ada, TALK, code_of(rsvc, lina), sign_up=True)
    assert got["signed_up"] and got["full"] and got["person"]["checked_in"]


def test_a_day_more_of_the_pass_and_none_left(door):
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known, THREE)
    code = code_of(rsvc, lina)
    # the days are dated for the sentence: where the event is, not UTC
    zone = dt.timezone(dt.timedelta(hours=1))
    for d, day in zip(DAYS, (25, 26, 29, 30, 31), strict=True):
        start = int(dt.datetime(2027, 1, day, 0, 30, tzinfo=zone).timestamp())
        an_event(w, ada, d, f"Day {day}", start, ["start_tzid", "Europe/Brussels"])
        w.comm.events[-1]["created_at"] += 5
    for i, d in enumerate(DAYS[:3]):
        e = refused(rsvc, ada, d, code)
        assert e.error == "sign_up"
        assert (e.extra["from"]["limit"], e.extra["from"]["used"]) == (3, i)
        assert len(e.extra["from"]["days"]) == i
        assert at(rsvc, ada, d, code, sign_up=True)["person"]["ticket"] == f"{d}:three"
    for more in ({}, {"sign_up": True}, {"peek": True}):
        e = refused(rsvc, ada, DAYS[3], code, **more)
        assert (e.status, e.error) == (409, "requires_used_up")
        assert e.message == "3-day pass: its 3 days are used: Mon 25, Tue 26, Fri 29 Jan."
        assert (e.extra["limit"], e.extra["used"]) == (3, 3)
        assert [x["event_title"] for x in e.extra["days"]] == ["Day 25", "Day 26", "Day 29"]
        assert set(e.extra["days"][0]) == {"event_link", "event_title", "start"}
        assert e.extra["ticket_title"] == "3-day pass" and e.extra["event_link"] == VILLAGE
        assert e.extra["person"]["name"] == "Lina Moreau"
    assert not admissions(w, DAYS[3], pk(lina))
    # a day they have already still opens at once
    assert at(rsvc, ada, DAYS[0], code)["already"] is True


def test_two_scanners_at_once(door):
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known, THREE)
    code, got = code_of(rsvc, lina), []

    def scan(d):
        try:
            got.append((d, at(rsvc, ada, d, code, sign_up=True).get("signed_up", "in")))
        except ApiError as exc:
            got.append((d, exc.error))

    threads = [threading.Thread(target=scan, args=(d,)) for d in (*DAYS, DAYS[0], DAYS[1])]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(1 for _, x in got if x is True) == 3, got
    assert sum(len(admissions(w, d, pk(lina))) for d in DAYS) == 3


def test_who_may(door):
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known)
    bea, _ = person(rsvc, "bea@example.org", "Bea")
    # a steward of the door here; a host of the parent alone is nobody here
    w.put(
        w.gkey,
        1985,
        [
            ["L", checkin.ROLE_NS],
            ["l", "steward", checkin.ROLE_NS],
            ["p", pk(bea)],
            ["h", "ev-" + TALK],
        ],
    )
    code = code_of(rsvc, lina)
    assert refused(rsvc, lina, TALK, code, sign_up=True).error == "not_allowed"
    assert refused(rsvc, bea, DAYS[0], code, sign_up=True).error == "not_allowed"
    assert at(rsvc, bea, TALK, code, sign_up=True)["signed_up"] is True
    assert ["by", pk(bea)] in admissions(w, TALK, pk(lina))[0]["tags"]


def test_a_test_ticket_stays_one(door):
    rsvc, w, ada, known = door
    a_ticket(w, ada, f"{TALK}:open", "Everyone", ["quantity", "1"])
    tess, _pid = make_tester(rsvc)
    known[pk(tess)] = "Tess Tester"
    admit(w, pk(tess), TWO, ["test", "1"])
    e = refused(rsvc, ada, TALK, code_of(rsvc, tess))
    assert e.extra["from"]["test"] is True and "It is a test ticket." in e.message
    assert at(rsvc, ada, TALK, code_of(rsvc, tess), sign_up=True)["signed_up"]
    ppl = events.people(rsvc, events.load(rsvc, TALK))
    assert pk(tess) in ppl.tests and ppl.taken(f"{TALK}:open") == 0
    # the test ticket of someone who is no tester (any more) is no ticket
    lina = holder(rsvc, w, known, TWO, "Lina Moreau", ["test", "1"])
    assert refused(rsvc, ada, TALK, code_of(rsvc, lina)).error == "no_ticket"


def test_cancelled_over_and_one_level(door):
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known)
    code = code_of(rsvc, lina)
    # a child of the talk: the village is two levels up
    inner = ["a", f"31923:{pk(ada)}:{TALK}", "", "parent"]
    an_event(w, ada, "inner1", "A corner of it", int(time.time()) + 86400, inner)
    assert refused(rsvc, ada, "inner1", code).error == "no_ticket"
    # and not downwards: the talk's code at the village
    events.join(rsvc, events.load(rsvc, TALK), pk(lina), {})
    assert refused(rsvc, ada, VILLAGE, code_of(rsvc, lina, TALK)).error == "no_ticket"
    # a parent that is over is fine
    bob = holder(rsvc, w, known, name="Bob Baker")
    past = int(time.time()) - 9 * 86400
    an_event(w, ada, VILLAGE, "The village", past)
    w.comm.events[-1]["created_at"] += 5
    assert events.load(rsvc, VILLAGE).ended()
    assert refused(rsvc, ada, TALK, code_of(rsvc, bob)).error == "sign_up"
    # a cancelled one is not, whatever the answer
    an_event(w, ada, VILLAGE, "The village", past, ["status", "cancelled"])
    w.comm.events[-1]["created_at"] += 10
    for more in ({}, {"peek": True}, {"sign_up": True}):
        e = refused(rsvc, ada, TALK, code_of(rsvc, bob), **more)
        assert (e.status, e.error) == (404, "no_ticket") and "cancelled" in e.message
    assert at(rsvc, ada, TALK, code)["person"]["checked_in"], "who is signed up here still is"


def test_this_event_cancelled(door):
    rsvc, w, ada, known = door
    code = code_of(rsvc, holder(rsvc, w, known))
    talk(w, ada, ["status", "cancelled"])
    w.comm.events[-1]["created_at"] += 5
    assert refused(rsvc, ada, TALK, code, sign_up=True).error == "cancelled"


def test_a_parent_must_be_the_one_named(door):
    """An ``a`` tag with somebody else's key is not the event; an unknown code is nobody's."""
    rsvc, w, ada, known = door
    code = code_of(rsvc, holder(rsvc, w, known))
    an_event(
        w, ada, "other1", "Other", int(time.time()) + 86400, ["a", f"31923:{'9' * 64}:{VILLAGE}"]
    )
    assert refused(rsvc, ada, "other1", code).error == "no_ticket"
    an_event(
        w, ada, "other2", "Other", int(time.time()) + 86400, ["a", f"31923:{pk(ada)}:{VILLAGE}"]
    )
    assert refused(rsvc, ada, "other2", code).error == "sign_up"
    for bad in ("a" * 16, "nope", ""):
        assert refused(rsvc, ada, TALK, bad, sign_up=True).error == "no_ticket"


def test_someone_going_to_a_parent_without_tickets(door):
    rsvc, w, ada, known = door
    an_event(w, ada, "open01", "Open house", int(time.time()) + 86400)
    a = ["a", f"31923:{pk(ada)}:open01", "", "parent"]
    an_event(w, ada, "sub001", "The tour", int(time.time()) + 86400, a)
    kim, _ = person(rsvc, "kim@example.org", "Kim")
    known[pk(kim)] = "Kim"
    w.put(kim, 31925, [["a", a[1]], ["d", "x"], ["status", "accepted"]])
    e = refused(rsvc, ada, "sub001", code_of(rsvc, kim, "open01"))
    assert e.message == "Kim is going to Open house and is not signed up for this event."
    assert e.extra["from"]["ticket_title"] == "RSVP"


def test_a_guest_gets_the_groups_pass_and_no_mail(door, monkeypatch):
    rsvc, w, ada, known = door
    monkeypatch.setattr(events, "watch", lambda svc: {})  # the app's own round: called below
    with TestClient(create_app(rsvc)) as c:
        me = sitesessions.site_account(rsvc, pk(guest(c)))["pubkey"]
    admit(w, me, TWO)
    at(rsvc, ada, TALK, code_of(rsvc, me), sign_up=True)
    mine = [p for p in passes(rsvc, me) if p["guest_channel"] == "ev-" + TALK]
    ev = events.load(rsvc, TALK)
    assert [(p["state"], p["date_end"]) for p in mine] == [("active", ev.guest_until())]
    mailer.SENT.clear()
    events._ticket_issued(rsvc, ev, me, mailer.Mailer(rsvc.settings))
    assert [str(m["Subject"]) for m in mailer.SENT] == [], "they are standing at the door"
    # a ticket taken later, by themselves, is told as always
    events._ticket_issued(rsvc, ev, me, mailer.Mailer(rsvc.settings))
    assert len(mailer.SENT) == 1


def test_the_hosts_thread_never_blocks_the_door(door, monkeypatch):
    rsvc, w, ada, known = door
    asked = []

    def for_holder(svc, ev, pubkey, ticket):
        asked.append((ev.d, pubkey, ticket))
        raise RuntimeError("no relay")

    monkeypatch.setattr(eventthreads, "for_holder", for_holder)
    lina = holder(rsvc, w, known)
    assert at(rsvc, ada, TALK, code_of(rsvc, lina), sign_up=True)["signed_up"]
    at(rsvc, ada, TALK, code_of(rsvc, lina), sign_up=True)
    assert asked == [(TALK, pk(lina), f"{TALK}:free")]


def test_the_relay_that_shows_it_late(door):
    """The belfry's own note of the ticket counts: no second question, no second ticket."""
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known)
    code = code_of(rsvc, lina)
    at(rsvc, ada, TALK, code, sign_up=True)
    late = [e for e in w.grp.events if ["h", "ev-" + TALK] in e["tags"] and e["kind"] != 9007]
    w.grp.events = [e for e in w.grp.events if e not in late]
    for more in ({}, {"sign_up": True}):
        got = at(rsvc, ada, TALK, code, **more)
        assert got["person"]["ticket"] == f"{TALK}:free" and "signed_up" not in got
    assert not admissions(w, TALK, pk(lina))


def test_the_parents_holders_are_read_once_and_the_code_never_logged(door, monkeypatch, caplog):
    """As in production: reads shared for a moment, counted where they reach the relay."""
    rsvc, w, ada, known = door
    lina = holder(rsvc, w, known, THREE)
    code, read, ask = code_of(rsvc, lina), [], w.grp.query

    def query(filters, sign):
        read.extend(f["#h"][0] for f in filters if 9000 in f.get("kinds", []) and "#h" in f)
        return ask(filters, sign)

    monkeypatch.setattr(events, "groups", GROUPS)
    monkeypatch.setattr(events, "READ_SHORT", 2.0)
    monkeypatch.setattr(w.grp, "query", query)

    def reads(run) -> int:
        events.forget_reads()
        read.clear()
        run()
        return read.count("ev-" + VILLAGE)

    with caplog.at_level(logging.DEBUG):
        assert reads(lambda: refused(rsvc, ada, DAYS[0], code)) == 1
        assert reads(lambda: at(rsvc, ada, DAYS[0], code, sign_up=True)) == 1
        assert reads(lambda: at(rsvc, ada, DAYS[0], code)) == 0, "signed up already"
    assert code not in caplog.text
