"""Discount codes for an event (evcodes.py, docs/sales.md §18, EV-73, EV-75): hosts make them,
buyers use them at the checkout; one reduction per order; limits shared across an event and its
child events; a use is held while its order waits and released when it ends."""

# ruff: noqa: F811
from __future__ import annotations

import datetime as dt
import threading
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import evcodes, events, mailer, sales, stays
from belfry_onboarding.app import create_app
from belfry_onboarding.holder_invites import ApiError

from .test_events import GROUP, D, World
from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import buy, shop  # noqa: F401 — fixtures
from .test_sales_console import H
from .test_sales_noodoo import BANK, fete, plain  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import event, stripe  # noqa: F401 — fixtures
from .test_testers import TESTER, envs, make_tester  # noqa: F401 — fixtures
from .test_ticket_sales import admissions, fair, order, pay_card, tk  # noqa: F401

FULL = f"{D}:full"
DAY = f"{D}:day"
D2, D3, D4 = "2026-c1h1ld", "2026-c2h2ld", "2026-a1o1ne"


def tickets(w, ada) -> None:
    tk(w, ada, "full", "Two weeks", ["price", "300", "EUR"], ["vat", "21"])
    tk(w, ada, "day", "Day pass", ["price", "50", "EUR"], ["vat", "21"])


def mk(c, key, link=D, **body):
    return call(c, key, f"/events/{link}/codes", body)


def code_of(rsvc, code: str) -> dict:
    return sales.store(rsvc).code(sales.norm_code(code))


def check(c, key, code, ticket=FULL, **more):
    return call(c, key, "/codes/check", {"ticket": ticket, "code": code, **more})


def other_event(w: World, host: PrivateKey, d: str, parent: str | None, title: str) -> str:
    """An all-day event D (its group made by HOST), pointing at PARENT when given, with one
    ticket ``day`` at 50 + 21%. Returns the ticket's d."""
    day = (dt.date.today() + dt.timedelta(days=10)).isoformat()
    w.put(host, 9007, [["h", "ev-" + d]])
    tags = [["d", d], ["title", title], ["start", day], ["visibility", "public"]]
    if parent:
        tags.append(["a", parent])
    w.put(host, 31922, tags)
    w.put(
        host,
        30402,
        [
            ["d", f"{d}:day"],
            ["a", f"31922:{pk(host)}:{d}"],
            ["h", "ev-" + d],
            ["title", "Day one"],
            ["t", "ticket"],
            ["price", "50", "EUR"],
            ["vat", "21"],
        ],
    )
    return f"{d}:day"


@pytest.fixture(autouse=True)
def _limits():
    sales.CODE_CHECKS.reset()
    yield


# ── the hosts' side ─────────────────────────────────────────────────────────────────────────
def test_hosts_make_list_pause_and_delete_codes(fete, keycast, world):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    stewards = world[5]
    stewards.add("eve@belfry.test")
    eve, _ = person(rsvc, "eve@belfry.test", "Eve Admin")  # a belfry admin, no host
    bob, _ = person(rsvc, "bob@belfry.test", "Bob")
    carl, _ = person(rsvc, "carl@belfry.test", "Carl")
    w.put(w.gkey, 9000, [["h", GROUP], ["p", pk(bob), "admin"]])  # a co-host by role
    old = sales.make_codes(rsvc, 50)[0]["code"]  # an admin's code for passes
    with TestClient(create_app(rsvc)) as c:
        r = mk(c, ada, code="summer 25", kind="percent", value=25, max_tickets=40, note="news")
        assert r.status_code == 201, r.text
        got = r.json()
        assert got == {
            "code": "SUMMER25",
            "kind": "percent",
            "value": 25,
            "currency": None,
            "tickets": None,
            "max_tickets": 40,
            "max_value": None,
            "expires_at": None,
            "state": "active",
            "note": "news",
            "made_at": got["made_at"],
            "used": {"tickets": 0, "value": 0.0, "orders": 0, "held": 0},
            "left": {"tickets": 40, "value": None},
            "closed": None,
        }
        # a co-host by role makes one too, of an amount, at random
        r = mk(c, bob, kind="amount", value="12.50", tickets=[FULL], max_value=100)
        assert r.status_code == 201, r.text
        amt = r.json()
        assert amt["value"] == 12.5 and amt["currency"] == "EUR" and amt["tickets"] == [FULL]
        assert amt["max_value"] == 100.0 and len(amt["code"]) == 14
        assert code_of(rsvc, amt["code"])["made_by"] == pk(bob)
        # never a belfry admin who isn't a host, nor anyone else
        for who in (eve, carl):
            r = mk(c, who, kind="percent", value=10)
            assert r.status_code == 403 and r.json()["error"] == "not_host"
            r = call(c, who, f"/events/{D}/codes", method="GET")
            assert r.status_code == 403 and r.json()["error"] == "not_host"
        r = mk(c, ada, link="2026-zzzzzz", kind="percent", value=10)
        assert r.status_code == 404 and r.json()["error"] == "unknown_event"
        # what's refused
        future = int(time.time()) + 86400
        for body, err in (
            ({"kind": "half", "value": 5}, "invalid"),
            ({"kind": "percent", "value": 0}, "invalid"),
            ({"kind": "percent", "value": 101}, "invalid"),
            ({"kind": "percent", "value": 12.5}, "invalid"),
            ({"kind": "amount", "value": "-1"}, "invalid"),
            ({"kind": "amount", "value": 0}, "invalid"),
            ({"kind": "percent", "value": 5, "max_tickets": 0}, "invalid"),
            ({"kind": "percent", "value": 5, "expires_at": int(time.time()) - 5}, "invalid"),
            ({"kind": "percent", "value": 5, "note": "x" * 201}, "invalid"),
            ({"kind": "percent", "value": 5, "code": "ab"}, "invalid_code"),
            ({"kind": "percent", "value": 5, "code": "-abcd"}, "invalid_code"),
            ({"kind": "percent", "value": 5, "code": "abcd"}, "invalid_code"),  # 5 at least
            ({"kind": "percent", "value": 5, "code": "summer25"}, "code_taken"),
            ({"kind": "percent", "value": 5, "code": old.lower()}, "code_taken"),
            ({"kind": "percent", "value": 5, "tickets": [f"{D}:nope"]}, "unknown_ticket"),
        ):
            r = mk(c, ada, **body)
            assert r.json().get("error") == err, (body, r.text)
        r = mk(c, ada, kind="percent", value=5, max_tickets=0)
        assert r.json()["field"] == "max_tickets"
        r = mk(c, ada, kind="percent", value=10, expires_at=future, code="LATER")
        assert r.status_code == 201 and r.json()["expires_at"] == future
        # a create repeated with its client id: answered once
        r1 = mk(c, ada, kind="percent", value=10, client_id="k3j-0001-abcd")
        r2 = mk(c, ada, kind="percent", value=10, client_id="k3j-0001-abcd")
        assert r1.status_code == r2.status_code == 201 and r1.json() == r2.json()
        # the list, newest first; pause, resume, delete
        got = call(c, ada, f"/events/{D}/codes", method="GET").json()["codes"]
        assert len(got) == 4 and {x["code"] for x in got} >= {"SUMMER25", "LATER"}
        r = call(c, bob, f"/events/{D}/codes/summer25", {"state": "paused"})
        assert r.status_code == 200 and r.json()["state"] == "paused"
        assert r.json()["closed"] == "paused"
        r = call(c, bob, f"/events/{D}/codes/summer25", {"state": "paused"})
        assert r.status_code == 200  # the same again
        r = call(c, ada, f"/events/{D}/codes/SUMMER25", {"state": "closed"})
        assert r.status_code == 422
        r = call(c, ada, f"/events/{D}/codes/SUMMER25/delete")
        assert r.json() == {"deleted": True}
        assert call(c, ada, f"/events/{D}/codes/SUMMER25/delete").json() == {"deleted": True}
        r = call(c, ada, f"/events/{D}/codes/SUMMER25", {"state": "active"})
        assert r.status_code == 409 and r.json()["error"] == "deleted"
        got = call(c, ada, f"/events/{D}/codes", method="GET").json()["codes"]
        assert "SUMMER25" not in {x["code"] for x in got}
        got = call(c, ada, f"/events/{D}/codes?deleted=1", method="GET").json()["codes"]
        assert {x["code"]: x["closed"] for x in got}["SUMMER25"] == "deleted"
        # a deleted code is never made again
        r = mk(c, ada, kind="percent", value=5, code="summer25")
        assert r.json()["error"] == "code_taken"
        r = call(c, ada, f"/events/{D}/codes/{old}", method="GET")
        assert r.status_code == 404 and r.json()["error"] == "unknown_code"
        # 30 an hour per key
        evcodes.MAKES_PER_HOUR, before = 3, evcodes.MAKES_PER_HOUR  # Ada made 3
        try:
            r = mk(c, ada, kind="percent", value=5)
            assert r.status_code == 429 and r.json()["error"] == "too_many"
        finally:
            evcodes.MAKES_PER_HOUR = before
    # older paths never take an event's code; the console neither lists nor revokes it
    c_ = code_of(rsvc, "LATER")
    assert sales._usable(c_, "ticket:" + FULL) == "unknown_code"
    assert sales._usable(c_, "village-2027") == "unknown_code"
    assert sales.revoke_code(rsvc, "LATER") is False
    assert code_of(rsvc, "LATER")["state"] == "active"


def test_codes_need_the_belfrys_own_register_and_a_live_event(fete, keycast, monkeypatch):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    with TestClient(create_app(rsvc)) as c:
        monkeypatch.setattr(events.Event, "ended", lambda self, now=None: True)
        r = mk(c, ada, kind="percent", value=10)
        assert r.status_code == 409 and r.json()["error"] == "event_over"
        monkeypatch.setattr(sales, "own", lambda svc: False)
        r = mk(c, ada, kind="percent", value=10)
        assert r.status_code == 409 and r.json()["error"] == "unsupported"


# ── buying with a code ──────────────────────────────────────────────────────────────────────
def test_a_percent_code_by_card_with_odoo(fair, keycast):
    rsvc, w, ada, live_odoo, _t, made = fair
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True})
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        assert mk(c, ada, code="summer25", kind="percent", value=25, max_tickets=40).status_code
        assert c.get(f"/api/v1/events/{D}", headers=H).json()["codes"] is True
        r = order(c, me, ticket=FULL, code="summer25")
        assert r.status_code == 201, r.text
        got = r.json()
        oid = got["order"]
        # 300 − 25% = 225, + 21% VAT
        assert got["total"] == {"net": 225.0, "vat": 47.25, "gross": 272.25, "percent_off": 0}
        assert got["discount"] == {"code": "SUMMER25", "tickets": 1, "amount": 90.75}
        f = made[-1]["form"]
        assert f["line_items[0][price_data][unit_amount]"] == "27225"
        assert (
            f["line_items[0][price_data][product_data][name]"]
            == "Two weeks · Garden day · code SUMMER25"
        )
        held = code_of(rsvc, "SUMMER25")["taken"][oid]
        assert held["state"] == "held" and held["tickets"] == 1 and held["value"] == 7500
        assert pay_card(c, got, 27225, "evt_c1").json()["result"] == "paid"
        o = sales.store(rsvc).order(oid)
        assert o["state"] == "active" and o["code"] == "SUMMER25"
        assert code_of(rsvc, "SUMMER25")["taken"][oid]["state"] == "paid"
        (e,) = admissions(w, FULL)
        assert ["paid", "paid"] in e["tags"]
        # the invoice: the ticket at full price, then the discount on a line of its own
        move = live_odoo.records["account.move"][o["invoice"]["move_id"]]
        lines = [x[2] for x in move["invoice_line_ids"]]
        assert [(x["name"], x["quantity"], x["price_unit"]) for x in lines] == [
            ("Two weeks · Garden day", 1, 363.0),
            ("Discount SUMMER25", 1, -90.75),
        ]
        assert lines[1]["tax_ids"] == lines[0]["tax_ids"]
        assert move["amount_total"] == 272.25 and "odoo_total" not in o["flags"]
        # the hosts see the use: a name and what the code took off, never an address or an order
        got = call(c, ada, f"/events/{D}/codes/SUMMER25", method="GET").json()
        assert got["used"] == {"tickets": 1, "value": 75.0, "orders": 1, "held": 0}
        assert got["left"] == {"tickets": 39, "value": None}
        assert got["uses"] == [
            {
                "name": "Gus Guest",
                "tickets": 1,
                "off": 75.0,
                "state": "paid",
                "at": got["uses"][0]["at"],
            }
        ]
        assert "gus@" not in str(got) and oid not in str(got)


def test_an_amount_code_with_passes_to_give_away_and_a_value_limit(fete, keycast):
    rsvc, w, ada, made, _v = fete
    tickets(w, ada)
    mailer.SENT.clear()
    with TestClient(create_app(rsvc)) as c:
        r = mk(c, ada, kind="amount", value="50", tickets=[FULL], max_value="500")
        code = r.json()["code"]
        r = order(
            c, PrivateKey(), ticket=FULL, code=code.lower(), items=[{"ticket": FULL, "count": 2}]
        )
        assert r.status_code == 201, r.text
        got = r.json()
        # §18.10: three units, 50 off each before VAT
        assert got["total"] == {"net": 750.0, "vat": 157.5, "gross": 907.5, "percent_off": 0}
        assert got["discount"] == {"code": code, "tickets": 3, "amount": 181.5}
        assert got["items"] == [
            {"ticket": FULL, "count": 2, "unit": 363.0, "vat": 21.0, "total": 605.0, "off": 60.5}
        ]
        f = made[-1]
        assert [f[f"line_items[{i}][price_data][unit_amount]"] for i in range(2)] == [
            "30250",
            "60500",
        ]
        assert f["line_items[1][price_data][product_data][name]"] == (
            f"2 × Two weeks · Garden day · code {code}"
        )
        row = call(c, ada, f"/events/{D}/codes/{code}", method="GET").json()
        assert row["used"] == {"tickets": 3, "value": 150.0, "orders": 1, "held": 3}
        assert row["left"] == {"tickets": None, "value": 350.0}
        oid = got["order"]
        sales.mark_paid(rsvc, oid, "card", "pi_1", amount=90750)
        assert sales.store(rsvc).order(oid)["state"] == "active"
        receipt = [m for m in mailer.SENT if "receipt" in str(m["Subject"])][-1]
        text = receipt.get_body(("plain",)).get_content()
        assert "1 × Two weeks · Garden day: €363.00" in text
        assert "2 × Two weeks · Garden day: €726.00" in text
        assert f"Discount (code {code}): −€181.50" in text and "€907.50" in text
        # the last unit gets a part: the line is split into equal units
        part = mk(c, ada, kind="amount", value=50, max_value=120).json()["code"]
        r = order(
            c,
            PrivateKey(),
            ticket=FULL,
            code=part,
            email="ann@example.org",
            items=[{"ticket": FULL, "count": 2}],
        )
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["discount"] == {"code": part, "tickets": 3, "amount": 145.2}
        assert got["total"]["gross"] == 302.5 + 302.5 + 338.8
        o = sales.store(rsvc).order(got["order"])
        assert [(x["count"], x.get("off_value", 0)) for x in o["lines"]] == [
            (1, 5000),
            (1, 5000),
            (1, 2000),
        ]
        assert sales.computed_gross(o) == 94380
        # nothing left
        r = order(c, PrivateKey(), ticket=FULL, code=part, email="kim@example.org")
        assert r.status_code == 409 and r.json()["error"] == "used_up"
        # units past a ticket limit are sold at full price
        two = mk(c, ada, kind="percent", value=50, max_tickets=1).json()["code"]
        r = order(
            c,
            PrivateKey(),
            ticket=FULL,
            code=two,
            email="lou@example.org",
            items=[{"ticket": FULL, "count": 1}],
        )
        assert r.json()["discount"]["tickets"] == 1
        assert r.json()["total"]["gross"] == 181.5 + 363.0


def test_two_buyers_never_take_the_last_use(fete, keycast):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=20, max_tickets=1).json()["code"]
    out: list = []

    def go(i: int) -> None:
        body = {"ticket": FULL, "code": code, "name": "N", "email": f"p{i}@example.org"}
        try:
            out.append(sales.checkout(rsvc, pk(PrivateKey()), body)[1])
        except ApiError as exc:
            out.append(exc.error)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(map(str, out)) == ["201", "used_up", "used_up", "used_up"]
    assert len(code_of(rsvc, code)["taken"]) == 1


def test_a_held_use_comes_back_when_its_order_ends(fete, keycast):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    st = sales.store(rsvc)
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=20, max_tickets=1).json()["code"]
        a = order(c, PrivateKey(), ticket=FULL, code=code, email="a@example.org").json()["order"]
        r = order(c, PrivateKey(), ticket=FULL, code=code, email="b@example.org")
        assert r.status_code == 409 and r.json()["error"] == "used_up"
        # pausing changes no order: the held use keeps its discount
        call(c, ada, f"/events/{D}/codes/{code}", {"state": "paused"})
        assert a in code_of(rsvc, code)["taken"]
        call(c, ada, f"/events/{D}/codes/{code}", {"state": "active"})
        sales.cancel(rsvc, a, "changed my mind")
        assert code_of(rsvc, code)["taken"] == {}
        b = order(c, PrivateKey(), ticket=FULL, code=code, email="b@example.org").json()["order"]
        # B's hold ends unpaid: released
        st.update(b, hold_until=sales.iso(sales.now() - dt.timedelta(minutes=1)))
        assert sales.expire_holds(rsvc) == 1
        assert code_of(rsvc, code)["taken"] == {}
        k = order(c, PrivateKey(), ticket=FULL, code=code, email="k@example.org").json()["order"]
        # B is paid late: its use is written back past the limit, flagged
        sales.mark_paid(rsvc, b, "card", "pi_late", amount=29040)
        o = st.order(b)
        assert o["state"] == "active" and "code_over" in o["flags"]
        taken = code_of(rsvc, code)["taken"]
        assert set(taken) == {b, k} and taken[b]["state"] == "paid"
        # a refund leaves the use counted
        sales.mark_refunded(rsvc, b, "refunded", "Ada")
        assert b in code_of(rsvc, code)["taken"]


def test_child_events_share_the_code_and_its_limits(fete, keycast, world):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    bob, _ = person(rsvc, "bob@belfry.test", "Bob")
    carl, _ = person(rsvc, "carl@belfry.test", "Carl")
    w.put(w.gkey, 9000, [["h", GROUP], ["p", pk(bob), "admin"]])
    parent = f"31923:{pk(ada)}:{D}"
    child = other_event(w, ada, D2, parent, "Day one")
    stranger = other_event(w, carl, D3, parent, "Carl's day")  # points at it; Ada hosts not
    alone = other_event(w, ada, D4, None, "Another day")
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=10, max_tickets=2).json()["code"]
        # a child's ticket: in the code
        r = order(c, PrivateKey(), ticket=child, code=code, email="a@example.org")
        assert r.status_code == 201, r.text
        assert r.json()["discount"]["tickets"] == 1
        r = order(c, PrivateKey(), ticket=FULL, code=code, email="b@example.org")
        assert r.status_code == 201  # one count across the event and its children
        r = order(c, PrivateKey(), ticket=child, code=code, email="c@example.org")
        assert r.status_code == 409 and r.json()["error"] == "used_up"
        code2 = mk(c, ada, kind="percent", value=10).json()["code"]
        r = order(c, PrivateKey(), ticket=stranger, code=code2, email="d@example.org")
        assert r.status_code == 409 and r.json()["error"] == "not_for_ticket"
        r = order(c, PrivateKey(), ticket=alone, code=code2, email="e@example.org")
        assert r.status_code == 404 and r.json()["error"] == "unknown_code"
        # chosen tickets: a child's only when the maker hosts it
        r = mk(c, ada, kind="percent", value=10, tickets=[child])
        assert r.status_code == 201 and r.json()["tickets"] == [child]
        r = mk(c, bob, kind="percent", value=10, tickets=[child])
        assert r.status_code == 422 and r.json()["error"] == "unknown_ticket"
        r = mk(c, ada, kind="percent", value=10, tickets=[stranger])
        assert r.status_code == 422 and r.json()["error"] == "unknown_ticket"
        # a code of Bob's (co-host of the event, not of the child): not for the child
        code3 = mk(c, bob, kind="percent", value=10).json()["code"]
        r = order(c, PrivateKey(), ticket=child, code=code3, email="f@example.org")
        assert r.status_code == 409 and r.json()["error"] == "not_for_ticket"
        # the child's page says a code works there
        assert c.get(f"/api/v1/events/{D2}", headers=H).json()["codes"] is True
        assert c.get(f"/api/v1/events/{D4}", headers=H).json()["codes"] is False


def test_what_a_code_refuses_in_order(fete, keycast, monkeypatch):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    tk(w, ada, "ask", "Ask us", ["price", "50", "EUR"], ["closed"])
    st = sales.store(rsvc)
    me = PrivateKey()

    def err(r):
        return r.status_code, r.json().get("error")

    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=10, tickets=[FULL]).json()["code"]
        # no code on a ticket the hosts must approve (EV-75): the ticket's own refusal
        assert err(order(c, me, ticket=f"{D}:ask", code=code)) == (409, "needs_application")
        assert err(order(c, me, ticket=DAY, code=code)) == (409, "not_for_ticket")
        assert err(order(c, me, ticket=FULL, code="NOPE-NOPE")) == (404, "unknown_code")
        # one reduction per order: an offer named, a pass given away, a grant of their own
        r = order(c, me, ticket=FULL, code=code, offer="f_" + "a" * 16)
        assert err(r) == (409, "not_combinable")
        r = call(
            c,
            me,
            "/checkout",
            {
                "ticket": FULL,
                "invite": "A" * 12,
                "code": code,
                "name": "K",
                "email": "k@example.org",
            },
        )
        assert err(r) == (409, "not_combinable")
        r = call(
            c,
            me,
            "/checkout",
            {
                "ticket": FULL,
                "invite": "A" * 12,
                "code": "NOPE-NOPE",
                "name": "K",
                "email": "k@example.org",
            },
        )
        assert err(r) == (404, "unknown_code")
        monkeypatch.setattr(stays, "own_grant", lambda svc, key, pid, email="": "GRANT")
        r = order(c, me, ticket=FULL, code=code)
        assert err(r) == (409, "not_combinable") and r.json()["grant"] is True
        r = check(c, me, code)
        assert err(r) == (409, "not_combinable") and r.json()["grant"] is True
        monkeypatch.setattr(stays, "own_grant", lambda svc, key, pid, email="": "")
        call(c, ada, f"/events/{D}/codes/{code}", {"state": "paused"})
        assert err(order(c, me, ticket=FULL, code=code)) == (409, "paused")
        assert err(check(c, PrivateKey(), code)) == (409, "paused")
        call(c, ada, f"/events/{D}/codes/{code}", {"state": "active"})
        row = st.code(code)
        row["expires_at"] = int(time.time()) - 10
        st.put_code(row)
        r = order(c, PrivateKey(), ticket=FULL, code=code)
        assert err(r) == (409, "expired") and r.json()["expires_at"] == row["expires_at"]
        amt = mk(c, ada, kind="amount", value=10).json()["code"]
        row = st.code(amt)
        row["currency"] = "USD"
        st.put_code(row)
        assert err(order(c, PrivateKey(), ticket=FULL, code=amt)) == (409, "currency")
        call(c, ada, f"/events/{D}/codes/{amt}/delete")
        assert err(order(c, PrivateKey(), ticket=FULL, code=amt)) == (404, "unknown_code")
        # a code is for an event's tickets, never the belfry's own products
        r = call(
            c,
            PrivateKey(),
            "/checkout",
            {"product": "village-2027", "code": amt, "email": "p@example.org"},
        )
        assert r.status_code in (404, 409)
        # 10 refusals an hour per key; an answer that holds is asked again freely
        good = mk(c, ada, kind="percent", value=10).json()["code"]
        k = PrivateKey()
        for _ in range(9):
            assert err(check(c, k, "NOPE-NOPE")) == (404, "unknown_code")
        for _ in range(5):
            assert check(c, k, good).status_code == 200
        assert err(check(c, k, "NOPE-NOPE")) == (404, "unknown_code")
        assert err(check(c, k, good)) == (429, "too_many")
        assert err(order(c, k, ticket=FULL, code=good)) == (429, "too_many")


def test_a_code_that_covers_it_all_still_asks_for_the_address(fete, keycast):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    bob, _ = person(rsvc, "bob@belfry.test", "Bob")
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=100).json()["code"]
        # the sales switch counts (only a 100% offer goes through with it off)
        sales.save_settings(rsvc, {"tickets": False})
        r = order(c, PrivateKey(), ticket=FULL, code=code)
        assert r.status_code == 409 and r.json()["error"] == "tickets_off"
        sales.save_settings(rsvc, {"tickets": True})
        r = order(c, PrivateKey(), ticket=FULL, code=code)
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["state"] == "confirm" and got["total"]["gross"] == 0
        oid = got["order"]
        assert code_of(rsvc, code)["taken"][oid]["state"] == "held"
        sales.confirm_order(rsvc, oid)
        assert sales.store(rsvc).order(oid)["state"] == "active"
        (e,) = admissions(w, FULL)
        assert ["paid", "code"] in e["tags"]
        assert code_of(rsvc, code)["taken"][oid]["state"] == "paid"
        # an account with that address proven: straight in
        r = order(c, bob, ticket=FULL, code=code, email="bob@belfry.test")
        assert r.status_code == 201, r.text
        assert r.json()["state"] == "active"


def test_a_retry_gets_its_order_and_an_order_sent_to_pay_stays(fair, keycast):
    rsvc, w, ada, _l, _t, _made = fair
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True, **BANK})
    st = sales.store(rsvc)
    with TestClient(create_app(rsvc)) as c:
        a = mk(c, ada, kind="percent", value=10).json()["code"]
        b = mk(c, ada, kind="percent", value=20).json()["code"]
        full = mk(c, ada, kind="percent", value=100).json()["code"]
        # a retry: the same order
        me = PrivateKey()
        first = order(c, me, ticket=FULL, code=a).json()["order"]
        assert order(c, me, ticket=FULL, code=a).json()["order"] == first
        # a card session is open: never replaced
        assert (st.order(first).get("stripe") or {}).get("id")
        r = order(c, me, ticket=FULL, code=b)
        assert r.status_code == 409 and r.json()["error"] == "order_open"
        assert first in code_of(rsvc, a)["taken"]
        # by invoice: never replaced
        k = PrivateKey()
        r = order(c, k, ticket=FULL, code=a, pay="invoice")
        assert r.status_code == 201 and r.json()["invoice"]
        r = order(c, k, ticket=FULL, code=b)
        assert r.status_code == 409 and r.json()["error"] == "order_open"
        # an order nothing was sent for yet (a free one to confirm) gives way, to another
        # code or to none, and its use comes back
        k2 = PrivateKey()
        one = order(c, k2, ticket=FULL, code=full).json()["order"]
        assert st.order(one)["state"] == "confirm"
        r = order(c, k2, ticket=FULL, code=full, email="other@example.org")
        assert r.status_code == 201  # another address: never replaced
        two = r.json()["order"]
        assert st.order(one)["state"] == "confirm"
        r = order(c, k2, ticket=FULL)
        assert r.status_code == 201
        assert st.order(one)["state"] == "cancelled" and st.order(two)["state"] == "confirm"
        assert set(code_of(rsvc, full)["taken"]) == {two}


def test_a_transfer_with_its_reference_is_never_replaced(fete, keycast):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    sales.save_settings(rsvc, BANK)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        a = mk(c, ada, kind="percent", value=10).json()["code"]
        b = mk(c, ada, kind="percent", value=20).json()["code"]
        r = order(c, me, ticket=FULL, code=a, pay="invoice")
        assert r.status_code == 201 and r.json()["reference"], r.text
        r = order(c, me, ticket=FULL, code=b)
        assert r.status_code == 409 and r.json()["error"] == "order_open"
        # a free order waiting for its address's confirmation gives way, its use comes back
        k = PrivateKey()
        full = mk(c, ada, kind="percent", value=100).json()["code"]
        first = order(c, k, ticket=FULL, code=full).json()
        assert first["state"] == "confirm"
        r = order(c, k, ticket=FULL, code=a)
        assert r.status_code == 201
        assert sales.store(rsvc).order(first["order"])["state"] == "cancelled"
        assert code_of(rsvc, full)["taken"] == {}


def test_check_refuses_the_ticket_first_and_counts_per_address(fete, keycast, monkeypatch):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    tk(w, ada, "ask", "Ask us", ["price", "50", "EUR"], ["closed"])
    tk(w, ada, "mem", "Members", ["price", "50", "EUR"], ["members"])
    tk(w, ada, "tiny", "Tiny", ["price", "0.40", "EUR"])

    def err(r):
        return r.status_code, r.json().get("error")

    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=1).json()["code"]
        # the ticket's own refusals, as at the checkout, before anything about the code
        assert err(check(c, PrivateKey(), code, f"{D}:ask")) == (409, "needs_application")
        assert err(check(c, PrivateKey(), code, f"{D}:mem")) == (403, "members_only")
        assert err(check(c, PrivateKey(), code, f"{D}:nope")) == (404, "unknown_ticket")
        # 1% of 0.40 rounds to nothing: not for this ticket (never "used up")
        assert err(check(c, PrivateKey(), code, f"{D}:tiny")) == (409, "not_for_ticket")
        assert err(order(c, PrivateKey(), ticket=f"{D}:tiny", code=code)) == (
            409,
            "not_for_ticket",
        )
        sales.save_settings(rsvc, {"tickets": False})
        assert err(check(c, PrivateKey(), code)) == (409, "tickets_off")
        sales.save_settings(rsvc, {"tickets": True})


def test_refused_codes_count_per_address(fete, keycast, monkeypatch):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)

    def err(r):
        return r.status_code, r.json().get("error")

    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=10).json()["code"]
        # a new key for each guess changes nothing: refusals count per address too
        monkeypatch.setattr(sales, "FAILS_PER_IP_HOUR", 4)
        for _ in range(4):
            assert err(check(c, PrivateKey(), "NOPE-NOPE")) == (404, "unknown_code")
        assert err(check(c, PrivateKey(), code)) == (429, "too_many")
        assert err(order(c, PrivateKey(), ticket=FULL, code=code)) == (429, "too_many")


def test_a_buyer_at_the_limit_still_gets_their_order_back(fete, keycast):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=10).json()["code"]
        first = order(c, me, ticket=FULL, code=code)
        assert first.status_code == 201
        for _ in range(evcodes.REFUSALS_PER_HOUR):
            evcodes.refused(rsvc, pk(me))
        r = order(c, me, ticket=FULL, code=code)
        assert r.status_code == 200 and r.json()["order"] == first.json()["order"]
        assert check(c, me, code).status_code == 429


def test_checking_a_code_before_buying(fete, keycast):
    rsvc, w, ada, _made, _v = fete
    tickets(w, ada)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, code="summer25", kind="percent", value=25, max_tickets=2).json()["code"]
        r = check(c, me, "Summer25")
        assert r.status_code == 200, r.text
        assert r.json() == {
            "kind": "percent",
            "value": 25,
            "currency": None,
            "price": {"amount": 300.0, "vat": 21, "vat_included": False},
            "price_after": {"amount": 225.0, "vat": 21, "vat_included": False},
            "tickets": 1,
            "expires_at": None,
            "tickets_left": 2,
        }
        assert check(c, me, code, count=3).json()["tickets"] == 2
        assert check(c, me, code, count=52).status_code == 422
        # an older mailed code (an approved offer's) answers in the same shape
        old = sales.make_codes(rsvc, 50, ticket=FULL, bound_key=pk(me), expires="2030-01-01")
        r = check(c, me, old[0]["code"])
        assert r.status_code == 200, r.text
        until = int(dt.datetime(2030, 1, 1, 23, 59, 59, tzinfo=dt.UTC).timestamp())
        assert r.json() == {
            "kind": "percent",
            "value": 50,
            "currency": None,
            "price": {"amount": 300.0, "vat": 21, "vat_included": False},
            "price_after": {"amount": 150.0, "vat": 21, "vat_included": False},
            "tickets": 1,
            "expires_at": until,
        }
        r = check(c, PrivateKey(), old[0]["code"])  # bound to its requester
        assert r.status_code == 404 and r.json()["error"] == "unknown_code"
        # the belfry's products as before
        r = call(c, me, "/codes/check", {"product": "village-2027", "code": code})
        assert r.status_code == 404 and r.json()["error"] == "unknown_code"
        # the event's page: a code field only while one works
        assert c.get(f"/api/v1/events/{D}", headers=H).json()["codes"] is True
        call(c, ada, f"/events/{D}/codes/{code}", {"state": "paused"})
        assert c.get(f"/api/v1/events/{D}", headers=H).json()["codes"] is False


def test_a_testers_order_never_counts(fair, keycast):
    rsvc, w, ada, _l, _t, _made = fair
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True})
    make_tester(rsvc)
    with TestClient(create_app(rsvc)) as c:
        code = mk(c, ada, kind="percent", value=10, max_tickets=1).json()["code"]
        r = order(c, PrivateKey(), ticket=FULL, code=code, email=TESTER)
        assert r.status_code == 201, r.text
        row = code_of(rsvc, code)
        assert row["taken"] == {} and len(row["test_taken"]) == 1
        r = order(c, PrivateKey(), ticket=FULL, code=code, email="real@example.org")
        assert r.status_code == 201, r.text
        got = call(c, ada, f"/events/{D}/codes/{code}", method="GET").json()
        assert got["used"]["orders"] == 1 and len(got["uses"]) == 1


def test_a_holder_checks_a_code_for_others_only(fair, keycast):
    """EV-120: who has a ticket buys only links, and sees the reduction before the order."""
    rsvc, w, ada, *_ = fair
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True})
    me, _ = person(rsvc, "gus@example.org", "Gus")
    with TestClient(create_app(rsvc)) as c:
        assert mk(c, ada, code="FRIENDS", kind="percent", value=10).status_code == 201
        assert pay_card(c, order(c, me, ticket=FULL).json(), 36300, "evt_o1").status_code == 200
        r = check(c, me, "FRIENDS", count=2)
        assert r.status_code == 409 and r.json()["error"] == "already"
        got = check(c, me, "FRIENDS", count=2, own=False).json()
        assert got["tickets"] == 2 and got["value"] == 10
        assert check(c, me, "NOPE", own=False).json()["error"] == "unknown_code"
        assert check(c, me, "FRIENDS", own="no").status_code == 422


def test_the_same_passes_can_be_bought_again(fair, keycast):
    rsvc, w, ada, *_ = fair
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True})
    me = PrivateKey()
    body = {"name": "Gus", "email": "gus@example.org", "pay": "card"}
    body["items"] = [{"ticket": FULL, "count": 1}]
    with TestClient(create_app(rsvc)) as c:
        first = call(c, me, "/checkout", {**body, "client_id": "wish-0001"}).json()
        # unpaid: another try is the same order
        again = call(c, me, "/checkout", {**body, "client_id": "wish-0002"}).json()
        assert again["order"] == first["order"]
        assert pay_card(c, first, 36300, "evt_o2").json()["result"] == "paid"
        # the same call repeated is the first answer; a new wish is a new order
        same = call(c, me, "/checkout", {**body, "client_id": "wish-0001"}).json()
        assert same["order"] == first["order"]
        new = call(c, me, "/checkout", {**body, "client_id": "wish-0003"})
        assert new.status_code == 201 and new.json()["order"] != first["order"]
        # without a client_id: the paid order, as before
        assert call(c, me, "/checkout", body).status_code == 200
