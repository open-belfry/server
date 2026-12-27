"""A pass that opens N tickets of other events (docs/checkin.md "Tickets that need another
ticket"), and giving a free ticket back (``POST /events/<link>/leave``)."""

# ruff: noqa: F811
from __future__ import annotations

import datetime as dt
import json
import threading
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import checkin, events, sales, sitesessions
from belfry_onboarding.app import create_app
from belfry_onboarding.holder_invites import ApiError

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_site_sessions import VILLAGE, admit, guest, site  # noqa: F401 — fixtures
from .test_testers import envs  # noqa: F401 — fixtures
from .test_ticket_sales import fair  # noqa: F401 — fixtures

DAYS = ("day001", "day002", "day003", "day004", "day005")
THREE = f"{VILLAGE}:three"


def an_event(w, host, d: str, title: str, start: int, *more, visibility="public"):
    if not any(e["kind"] == 9007 and ["h", "ev-" + d] in e["tags"] for e in w.grp.events):
        w.put(host, 9007, [["h", "ev-" + d]], at=int(time.time()) - 1000)
        w.admins("ev-" + d, [pk(host)])
    return w.put(
        host,
        31923,
        [
            ["d", d],
            ["title", title],
            ["start", str(start)],
            ["end", str(start + 8 * 3600)],
            ["visibility", visibility],
            *more,
        ],
    )


def a_ticket(w, host, d: str, title: str, *tags):
    return w.put(
        host,
        30402,
        [["d", d], ["a", f"31923:{pk(host)}:{d.partition(':')[0]}"], ["title", title], *tags],
    )


def fortnight(w, host, limit: str | None = "3"):
    """The village with a 3-day pass, and five days, each with a free ticket that needs it."""
    first = int(time.time()) + 20 * 86400
    an_event(w, host, VILLAGE, "The village", first)
    a_ticket(w, host, THREE, "3-day pass", ["price", "100", "EUR"], ["vat", "21"])
    a_ticket(w, host, f"{VILLAGE}:two", "2-week pass", ["price", "200", "EUR"], ["vat", "21"])
    need = ["requires", f"31923:{pk(host)}:{VILLAGE}", THREE]
    for i, d in enumerate(DAYS):
        an_event(w, host, d, f"Day {i + 1}", first + i * 86400)
        a_ticket(w, host, f"{d}:three", "Day RSVP", [*need, limit] if limit else need)


def names(days) -> list[str]:
    return [x["event_title"] for x in days]


def ticket_of(c, key, d: str, tid: str = "three") -> dict:
    got = call(c, key, f"/events/{d}", method="GET").json()
    return next(t for t in got["tickets"] if t["id"] == tid)


def test_the_number_is_read_strictly():
    def read(*tags):
        return events.requires_of({"tags": [list(t) for t in tags]})

    got = read(["requires", "k7p2xq", "three", "3"])
    assert got == {
        "ok": True,
        "event": "k7p2xq",
        "coord": None,
        "ticket": "k7p2xq:three",
        "limit": 3,
    }
    assert read(["requires", "k7p2xq", "three", "99"])["limit"] == 99
    assert read(["requires", "k7p2xq", "three"])["limit"] is None
    for n in ("0", "03", "100", "-1", "3.0", " 3", "three", "", "３"):
        assert read(["requires", "k7p2xq", "three", n])["ok"] is False, n
    # the number goes with a ticket, and nothing comes after it
    assert read(["requires", "k7p2xq", "", "3"])["ok"] is False
    assert read(["requires", "k7p2xq", "three", "3", "x"])["ok"] is False


def test_three_days_and_no_fourth(site):
    rsvc, w, ada = site
    fortnight(w, ada)
    with TestClient(create_app(rsvc)) as c:
        kim = guest(c)
        me = sitesessions.site_account(rsvc, pk(kim))["pubkey"]
        # without the pass: the refusal of before; unsigned: the number only
        r = call(c, kim, f"/events/{DAYS[0]}/join", {"ticket": "three"})
        assert r.status_code == 409 and r.json()["error"] == "requires"
        assert "limit" not in r.json()
        pub = c.get(f"/api/v1/events/{DAYS[0]}", headers={"Host": "belfry.belfry.test"}).json()
        need = pub["tickets"][0]["requires"]
        assert need == {
            "event_link": VILLAGE,
            "event_title": "The village",
            "ticket": THREE,
            "ticket_title": "3-day pass",
            "limit": 3,
        }
        t = ticket_of(c, kim, DAYS[0])
        assert t["requires"] == {**need, "used": 0, "days": []} and t["eligible"] is False
        admit(w, me, THREE)
        for i, d in enumerate(DAYS[:3]):
            t = ticket_of(c, kim, d)
            assert t["eligible"] is True and t["requires"]["used"] == i
            r = call(c, kim, f"/events/{d}/join", {"ticket": "three"})
            assert r.status_code == 200, r.text
            # once more: theirs already
            r = call(c, kim, f"/events/{d}/join", {"ticket": "three"})
            assert r.status_code == 200 and r.json()["already"] is True
        t = ticket_of(c, kim, DAYS[3])
        assert t["eligible"] is False and "used_up" not in t["requires"]
        assert t["requires"]["limit"] == 3 and t["requires"]["used"] == 3
        assert names(t["requires"]["days"]) == ["Day 1", "Day 2", "Day 3"]
        assert set(t["requires"]["days"][0]) == {"event_link", "event_title", "start"}
        # the ticket they hold stays theirs
        assert ticket_of(c, kim, DAYS[0])["eligible"] is True
        for what in ("join", "apply"):
            r = call(c, kim, f"/events/{DAYS[3]}/{what}", {"ticket": "three"})
            assert r.status_code == 409 and r.json()["error"] == "requires_used_up", r.text
            assert r.json()["limit"] == 3 and r.json()["used"] == 3
            assert names(r.json()["days"]) == ["Day 1", "Day 2", "Day 3"]
            assert r.json()["ticket_title"] == "3-day pass"
        # someone else's days are their own
        bob, _ = person(rsvc, "bob@example.org", "Bob")
        admit(w, pk(bob), THREE)
        assert call(c, bob, f"/events/{DAYS[3]}/join", {"ticket": "three"}).status_code == 200
        # their page lists the pass and each day; the door's list has them
        mine = call(c, kim, "/site/me", method="GET").json()["tickets"]
        assert {(x["event_link"], x["ticket"]) for x in mine} == {
            (VILLAGE, THREE),
            *((d, f"{d}:three") for d in DAYS[:3]),
        }
        got = call(c, ada, f"/events/{DAYS[1]}/attendees", {}).json()["people"]
        assert [(p["pubkey"], p["ticket"], p["ticket_title"]) for p in got] == [
            (me, f"{DAYS[1]}:three", "Day RSVP")
        ]
        # a host may still let them in: that is the host's word, and it counts
        r = call(
            c,
            ada,
            f"/events/{DAYS[3]}/decide",
            {"pubkey": me, "action": "approve", "ticket": "three"},
        )
        assert r.status_code == 200 and r.json()["approved"], r.text
        assert ticket_of(c, kim, DAYS[4])["requires"]["used"] == 4


def test_a_pass_bought_before_the_numbers_counts_from_zero(site):
    """3-day passes were sold before the belfry counted: no note of them, a file without the
    table, an old admission on the relay. Nothing to migrate."""
    rsvc, w, ada = site
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    an_event(w, ada, VILLAGE, "The village", int(time.time()) + 20 * 86400)
    a_ticket(w, ada, THREE, "3-day pass", ["price", "100", "EUR"])
    old = int(time.time()) - 5 * 86400
    tags = [["h", "ev-" + VILLAGE], ["p", pk(bob), "member"], ["ticket", THREE], ["paid", "paid"]]
    w.put(w.gkey, 9000, [*tags, ["by", "checkout"]], at=old)
    events.store(rsvc).run("DROP TABLE picks")
    events._stores.clear()
    fortnight(w, ada)  # the days' tickets come after
    with TestClient(create_app(rsvc)) as c:
        need = ticket_of(c, bob, DAYS[0])
        assert need["eligible"] is True and need["requires"]["used"] == 0
        for d in DAYS[:3]:
            assert call(c, bob, f"/events/{d}/join", {"ticket": "three"}).status_code == 200
        r = call(c, bob, f"/events/{DAYS[3]}/join", {"ticket": "three"})
        assert r.json()["error"] == "requires_used_up"
        r = call(c, bob, f"/events/{DAYS[2]}/leave")
        assert r.json() == {"left": True, "ticket": f"{DAYS[2]}:three", "days_left": 1}


def test_a_prices_last_day_is_the_events_own():
    """EV-110: ``until`` is the midnight after the last day, in the event's time zone."""
    until = int(dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.UTC).timestamp())  # Brussels: 1 Jan 0:00
    t = events.Ticket(d="x:a", id="a", title="A", priced=True, amount="200", currency="EUR")
    t.until = until
    assert t.price_text("Europe/Brussels") == "€200 · until 31 December 2026"
    t.until = int(dt.datetime(2026, 6, 30, 22, 0, tzinfo=dt.UTC).timestamp())
    assert t.price_text("Europe/Brussels") == "€200 · until 30 June 2026"
    t.until = int(dt.datetime(2026, 7, 1, tzinfo=dt.UTC).timestamp())
    assert t.price_text() == "€200 · until 30 June 2026"


def test_without_a_number_every_day_as_before(site):
    rsvc, w, ada = site
    fortnight(w, ada, limit=None)
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    for d in DAYS:
        out = events.join(rsvc, events.load(rsvc, d), pk(bob), {"ticket": "three"})
        assert out["ticket"] == f"{d}:three"
    info, ok = events.required(rsvc, events.tickets(rsvc, events.load(rsvc, DAYS[0]))[0], pk(bob))
    assert ok and "limit" not in info and "used" not in info


def test_two_joins_at_once_take_one_day(site):
    rsvc, w, ada = site
    fortnight(w, ada, limit="1")
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    evs = [events.load(rsvc, d) for d in DAYS]
    gate = threading.Barrier(len(evs))
    got: list[str] = []

    def take(ev):
        gate.wait()
        try:
            got.append(events.join(rsvc, ev, pk(bob), {"ticket": "three"})["ticket"])
        except ApiError as exc:
            got.append(exc.error)

    ts = [threading.Thread(target=take, args=(ev,)) for ev in evs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(got)[1:] == ["requires_used_up"] * 4 and got.count("requires_used_up") == 4
    assert len(events.picked(rsvc, THREE, pk(bob))) == 1


def test_a_relay_that_shows_the_days_late(site, monkeypatch):
    rsvc, w, ada = site
    fortnight(w, ada, limit="2")
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    late = {"from": len(w.grp.events)}

    def groups(svc, f, seconds=None):
        seen = [e["id"] for e in w.grp.events[: late["from"]]]
        return [e for e in w.grp.query(f, None) if e["id"] in seen]

    monkeypatch.setattr(events, "groups", groups)

    def take(i):
        return events.join(rsvc, events.load(rsvc, DAYS[i]), pk(bob), {"ticket": "three"})

    take(0)
    take(1)
    assert events.people(rsvc, events.load(rsvc, DAYS[0])).holders == {}  # not shown yet
    with pytest.raises(ApiError) as e:
        take(2)
    assert e.value.error == "requires_used_up" and names(e.value.extra["days"]) == [
        "Day 1",
        "Day 2",
    ]
    late["from"] = 10**6
    assert len(events.picked(rsvc, THREE, pk(bob))) == 2  # the same days, not twice
    # a host takes them out of one: the relay says so, the note goes
    w.put(ada, 9001, [["h", "ev-" + DAYS[0]], ["p", pk(bob)]], at=int(time.time()) + 1)
    assert names(events.picked(rsvc, THREE, pk(bob)).values()) == ["Day 2"]
    take(2)
    # given back, and the relay does not show that yet: the day is free all the same
    late["from"] = len(w.grp.events)
    events.leave(rsvc, events.load(rsvc, DAYS[1]), pk(bob))
    assert names(events.picked(rsvc, THREE, pk(bob)).values()) == ["Day 3"]
    # a note alone is believed for an hour
    events.store(rsvc).run("UPDATE picks SET at = at - 4000")
    assert len(events.picked(rsvc, THREE, pk(bob))) == 1  # shown by the relay as well
    w.grp.events = [e for e in w.grp.events if ["h", "ev-" + DAYS[2]] not in e["tags"]]
    assert events.picked(rsvc, THREE, pk(bob)) == {}


def test_a_cancelled_day_does_not_count_and_a_past_one_does(site):
    rsvc, w, ada = site
    fortnight(w, ada, limit="1")
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    events.join(rsvc, events.load(rsvc, DAYS[0]), pk(bob), {"ticket": "three"})
    # over: it was used
    now = int(time.time())
    an_event(w, ada, DAYS[0], "Day 1", now - 3 * 86400)
    w.comm.events[-1]["created_at"] += 1
    assert events.load(rsvc, DAYS[0]).ended()
    assert names(events.picked(rsvc, THREE, pk(bob)).values()) == ["Day 1"]
    # cancelled: the day comes back
    an_event(w, ada, DAYS[0], "Day 1", now + 86400, ["status", "cancelled"])
    w.comm.events[-1]["created_at"] += 2
    assert events.picked(rsvc, THREE, pk(bob)) == {}
    events.join(rsvc, events.load(rsvc, DAYS[1]), pk(bob), {"ticket": "three"})


def test_giving_a_day_back_and_picking_another(site, monkeypatch):
    rsvc, w, ada = site
    fortnight(w, ada, limit="1")
    a_ticket(
        w, ada, f"{DAYS[0]}:three", "Day RSVP", ["quantity", "1"], ["requires", VILLAGE, THREE, "1"]
    )
    w.comm.events[-1]["created_at"] += 1
    with TestClient(create_app(rsvc)) as c:
        kim = guest(c)
        me = sitesessions.site_account(rsvc, pk(kim))["pubkey"]
        admit(w, me, THREE)
        r = call(c, kim, f"/events/{DAYS[0]}/leave")
        assert r.status_code == 409 and r.json()["error"] == "not_in"
        assert call(c, kim, "/events/nothere/leave").status_code == 404
        assert call(c, kim, f"/events/{DAYS[0]}/join", {"ticket": "three"}).status_code == 200
        assert ticket_of(c, kim, DAYS[0])["left"] == 0
        # they said they were going, too
        w.grp.events.append(
            {
                "id": "ab" * 32,
                "kind": 31925,
                "pubkey": me,
                "created_at": int(time.time()),
                "tags": [
                    ["a", f"31923:{pk(ada)}:{DAYS[0]}"],
                    ["h", "ev-" + DAYS[0]],
                    ["status", "accepted"],
                ],
                "content": "",
                "sig": "",
            }
        )
        body = {"client_id": "leave-0001"}
        r = call(c, kim, f"/events/{DAYS[0]}/leave", body)
        assert r.status_code == 200 and r.json() == {
            "left": True,
            "ticket": f"{DAYS[0]}:three",
            "days_left": 1,
        }
        again = call(c, kim, f"/events/{DAYS[0]}/leave", body)
        assert again.json() == r.json() and again.headers["X-Belfry-Replayed"] == "1"
        assert call(c, kim, f"/events/{DAYS[0]}/leave").json()["error"] == "not_in"
        # out of the group as anyone taken out of it, by themselves; not "declined"
        e = next(e for e in reversed(w.grp.events) if e["kind"] == 9001)
        assert ["h", "ev-" + DAYS[0]] in e["tags"] and ["p", me] in e["tags"]
        assert ["by", me] in e["tags"] and e["pubkey"] == pk(w.gkey)
        got = call(c, kim, f"/events/{DAYS[0]}", method="GET").json()
        assert got["me"]["ticket"] is None and got["me"]["declined"] is False
        assert got["me"]["ticket_code"] is None and got["going"] == 0
        assert next(t for t in got["tickets"] if t["id"] == "three")["left"] == 1
        # another day with it, and back again within the same second
        assert call(c, kim, f"/events/{DAYS[1]}/join", {"ticket": "three"}).status_code == 200
        r = call(c, kim, f"/events/{DAYS[0]}/join", {"ticket": "three"})
        assert r.json()["error"] == "requires_used_up"
        for _ in range(3):
            assert call(c, kim, f"/events/{DAYS[1]}/leave").status_code == 200
            assert me not in events.people(rsvc, events.load(rsvc, DAYS[1])).holders
            assert call(c, kim, f"/events/{DAYS[1]}/join", {"ticket": "three"}).status_code == 200
            assert me in events.people(rsvc, events.load(rsvc, DAYS[1])).holders
        assert names(events.picked(rsvc, THREE, me).values()) == ["Day 2"]
        # checked in at the door: not any more
        monkeypatch.setattr(checkin, "groups_pubkey", lambda svc: pk(w.gkey))
        person_ = {"pubkey": me}
        r = call(c, ada, f"/events/{DAYS[1]}/checkin", person_)
        assert r.status_code == 200 and r.json()["person"]["ticket"] == f"{DAYS[1]}:three"
        assert call(c, kim, f"/events/{DAYS[1]}/leave").json()["error"] == "checked_in"
        call(c, ada, f"/events/{DAYS[1]}/checkin", {**person_, "undo": True})
        w.grp.events[-1]["created_at"] += 1
        # once it has begun: not any more
        an_event(w, ada, DAYS[1], "Day 2", int(time.time()) - 60)
        w.comm.events[-1]["created_at"] += 1
        assert call(c, kim, f"/events/{DAYS[1]}/leave").json()["error"] == "started"
        # what was paid for is not given back here
        assert call(c, kim, f"/events/{VILLAGE}/leave").json()["error"] == "priced"
        # the website itself may ask, never a preview of it
        ask = {"Host": "belfry.belfry.test", "Access-Control-Request-Method": "POST"}
        for origin, ok in (("https://belfry.test", True), ("https://preview.belfry.test", False)):
            r = c.options(f"/api/v1/events/{DAYS[1]}/leave", headers={**ask, "Origin": origin})
            assert (r.headers.get("access-control-allow-origin") == origin) is ok


def test_a_co_host_who_gives_their_ticket_back_stays_co_host(site):
    rsvc, w, ada = site
    fortnight(w, ada)
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    g = "ev-" + DAYS[0]
    w.put(
        w.gkey,
        9000,
        [["h", g], ["p", pk(bob), "admin"], ["role", "admin"]],
        at=int(time.time()) - 5,
    )
    ev = events.load(rsvc, DAYS[0])
    events.join(rsvc, ev, pk(bob), {"ticket": "three"})
    assert events.leave(rsvc, ev, pk(bob))["left"]
    ev = events.load(rsvc, DAYS[0])
    assert pk(bob) in ev.hosts and pk(bob) in checkin.group_state(rsvc, g).members
    assert pk(bob) not in events.people(rsvc, ev).holders


def test_a_paid_ticket_of_a_used_up_pass_is_not_lost(site, monkeypatch):
    """A priced ticket that needs the pass: refused at the order when the pass is used up; when
    it is used up between the order and the payment, they get in and the admins are told."""
    from .test_ticket_sales import pay_card

    rsvc, w, ada = site
    fortnight(w, ada, limit="1")
    a_ticket(
        w,
        ada,
        f"{DAYS[1]}:dinner",
        "Day with dinner",
        ["price", "10", "EUR"],
        ["requires", VILLAGE, THREE, "1"],
    )
    sales.save_settings(rsvc, {"tickets": True})
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    body = {"ticket": f"{DAYS[1]}:dinner", "email": "bob@example.org", "name": "Bob"}
    with TestClient(create_app(rsvc)) as c:
        o = call(c, bob, "/checkout", body).json()
        assert o["state"] == "pending"
        assert call(c, bob, f"/events/{DAYS[0]}/join", {"ticket": "three"}).status_code == 200
        assert ticket_of(c, bob, DAYS[1], "dinner")["can_pay"] is False
        r = call(c, PrivateKey(), "/checkout", {**body, "email": "x@example.org"})
        assert r.json()["error"] == "requires"
        assert pay_card(c, o, 1000, "evt_dinner").status_code == 200
        got = sales.store(rsvc).order(o["order"])
        assert got["state"] == "active" and got["flags"] == ["pass_used_up"]
        assert pk(bob) in events.people(rsvc, events.load(rsvc, DAYS[1])).holders
        r = call(
            c, bob, "/checkout", {**body, "ticket": f"{DAYS[1]}:dinner", "email": "bob@example.org"}
        )
        assert r.status_code == 200  # the same order again
    assert json.dumps(got)  # stored as it is


def test_whole_days_start_where_they_are():
    ev = events.Event(d="day001", kind=31922, creator="", version={}, hosts=set())
    ev.start, ev.tz = dt.date(2027, 1, 25), "Europe/Brussels"
    assert not events.started(ev, dt.datetime(2027, 1, 24, 22, 59, tzinfo=dt.UTC))
    assert events.started(ev, dt.datetime(2027, 1, 24, 23, 0, tzinfo=dt.UTC))


def test_a_ticket_given_back_at_once_sends_no_mail(site, monkeypatch):
    rsvc, w, ada = site
    fortnight(w, ada)
    told: list[str] = []
    monkeypatch.setattr(events, "_ticket_issued", lambda svc, ev, p, m: told.append(ev.d))
    monkeypatch.setattr(events, "remind", lambda *a, **k: 0)
    bob, _ = person(rsvc, "bob@example.org", "Bob")
    admit(w, pk(bob), THREE)
    for d in DAYS[:2]:
        events.join(rsvc, events.load(rsvc, d), pk(bob), {"ticket": "three"})
    events.leave(rsvc, events.load(rsvc, DAYS[0]), pk(bob))
    events.watch(rsvc)
    assert sorted(told) == sorted([VILLAGE, DAYS[1]])


def test_the_passs_own_code_at_a_days_door(site, monkeypatch):
    """EV-109: one card for all the days, but only on a day that was picked."""
    rsvc, w, ada = site
    fortnight(w, ada)
    monkeypatch.setattr(checkin, "groups_pubkey", lambda svc: pk(w.gkey))
    with TestClient(create_app(rsvc)) as c:
        kim = guest(c)
        me = sitesessions.site_account(rsvc, pk(kim))["pubkey"]
        admit(w, me, THREE)
        assert call(c, kim, f"/events/{DAYS[0]}/join", {"ticket": "three"}).status_code == 200
        code = {"code": checkin.ticket_code(rsvc, VILLAGE, me)}
        r = call(c, ada, f"/events/{DAYS[0]}/checkin", {**code, "peek": True})
        assert r.status_code == 200 and r.json()["person"]["pubkey"] == me
        assert r.json()["already"] is False
        r = call(c, ada, f"/events/{DAYS[0]}/checkin", code)
        assert r.status_code == 200 and r.json()["person"]["checked_in"]
        # the day's own code is the same person, in already
        own = {"code": checkin.ticket_code(rsvc, DAYS[0], me)}
        assert call(c, ada, f"/events/{DAYS[0]}/checkin", own).json()["already"] is True
        # a day they did not pick is a question now (EV-118, test_door_signup.py)
        assert call(c, ada, f"/events/{DAYS[1]}/checkin", code).json()["error"] == "sign_up"
        # a day's code at another day or at the pass's own event is nobody's
        for d, body in ((DAYS[1], own), (VILLAGE, own)):
            r = call(c, ada, f"/events/{d}/checkin", body)
            assert r.status_code == 404 and r.json()["error"] == "no_ticket", d
