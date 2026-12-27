"""Upgrading a ticket and paying the difference (upgrades.py, docs/sales.md §22, EV-101): from a
day pass to a 3-day pass or to the 2-week pass, and from the 3-day pass to the 2-week pass."""

# ruff: noqa: F811
from __future__ import annotations

import re
import threading
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import (
    checkin,
    events,
    gifts,
    mailer,
    sales,
    salesmollie,
    salesstripe,
    stays,
    ticketsales,
    upgrades,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.holder_invites import ApiError

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_passes import THREE, a_ticket, an_event, names, ticket_of
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_pdf_invoices import pdf_mode
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_site_sessions import VILLAGE
from .test_testers import TESTER, envs, make_tester  # noqa: F401 — fixtures
from .test_ticket_sales import ORG, fair, pay_card  # noqa: F401 — fixtures

TWO = f"{VILLAGE}:two"
DAYS = ("day001", "day002", "day003", "day004")
BOB = "bob@example.org"
EUR21 = ["vat", "21"]


def shape(w, host, limit="3"):
    first = int(time.time()) + 20 * 86400
    an_event(w, host, VILLAGE, "The village", first)
    a_ticket(w, host, THREE, "3-day pass", ["price", "100", "EUR"], EUR21, ["quantity", "5"])
    a_ticket(w, host, TWO, "2-week pass", ["price", "200", "EUR"], EUR21)
    at = f"31923:{pk(host)}:{VILLAGE}"
    for i, d in enumerate(DAYS):
        an_event(w, host, d, f"Day {i + 1}", first + i * 86400)
        a_ticket(w, host, f"{d}:pass", "Day pass", ["price", "50", "EUR"], EUR21)
        a_ticket(w, host, f"{d}:three", "Day RSVP", ["requires", at, THREE, limit])
        a_ticket(w, host, f"{d}:two", "Day RSVP", ["requires", at, TWO])


@pytest.fixture
def shop_(fair, keycast):
    rsvc, w, ada, live_odoo, _t, made = fair
    shape(w, ada)
    sales.save_settings(rsvc, {"tickets": True, "checkout_url": "https://belfry.test/t?id={id}"})
    bob, _ = person(rsvc, BOB, "Bob")
    mailer.SENT.clear()
    with TestClient(create_app(rsvc)) as c:
        yield rsvc, w, ada, bob, c, live_odoo, made


def ask(c, key, ticket, upgrade=True, email=BOB, **more):
    body = {"ticket": ticket, "name": "Bob", "email": email, **more}
    return call(c, key, "/checkout", {**body, "upgrade": True} if upgrade else body)


def buy(c, key, ticket, upgrade=False, test=False, **more) -> str:
    """Ordered and paid by card: the order's id."""
    r = ask(c, key, ticket, upgrade, **more)
    assert r.status_code == 201, r.text
    o = r.json()
    if o["total"]["gross"]:
        got = pay_card(c, o, round(o["total"]["gross"] * 100), "evt_" + o["order"], test)
        assert got.json()["result"] == "paid", got.text
    return o["order"]


def holds(rsvc, d: str) -> dict[str, str]:
    return events.people(rsvc, events.load(rsvc, d)).holders


def order(rsvc, oid):
    return sales.store(rsvc).order(oid)


def test_from_the_three_day_pass_to_the_two_weeks(shop_):
    rsvc, w, ada, bob, c, odoo, made = shop_
    first = buy(c, bob, THREE)
    for d in DAYS[:2]:
        assert call(c, bob, f"/events/{d}/join", {"ticket": "three"}).status_code == 200
    village = call(c, bob, f"/events/{VILLAGE}", method="GET").json()
    three, two = (next(t for t in village["tickets"] if t["id"] == i) for i in ("three", "two"))
    assert three["upgrade"] is None and three["left"] == 4  # theirs
    assert (
        two["can_pay"] is True
        and two["checkout_url"]
        and two["upgrade"]
        == {
            "from": [
                {"event_link": VILLAGE, "event_title": "The village", "ticket_title": "3-day pass"}
            ],
            "price": 200.0,
            "credit": 100.0,
            "to_pay": 100.0,
            "currency": "EUR",
            "vat": "21",
        }
    )
    # without asking for the upgrade: as before
    r = ask(c, bob, TWO, upgrade=False)
    assert r.status_code == 409 and r.json()["error"] == "already"
    r = ask(c, bob, TWO)
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["total"] == {"net": 100.0, "vat": 21.0, "gross": 121.0, "percent_off": 0}
    assert got["upgrade"] == two["upgrade"] and got["ticket"] == TWO and got["card_url"]
    # one amount for the card
    f = made[-1]["form"]
    assert f["line_items[0][price_data][unit_amount]"] == "12100"
    name = "2-week pass, upgrade from 3-day pass · The village"
    assert f["line_items[0][price_data][product_data][name]"] == name
    assert "line_items[1][quantity]" not in f
    assert ask(c, bob, TWO).json()["order"] == got["order"]  # asked again: the same order
    assert holds(rsvc, VILLAGE) == {pk(bob): THREE}  # nothing before the money
    assert pay_card(c, got, 12100, "evt_two").json()["result"] == "paid"
    o = order(rsvc, got["order"])
    assert o["state"] == "active" and o["flags"] == []
    # the new ticket is theirs, the old one's place is free, and so are its days
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    assert next(e for e in reversed(w.grp.events) if ["ticket", TWO] in e["tags"])["kind"] == 9000
    assert ticket_of(c, bob, VILLAGE)["left"] == 5
    assert [holds(rsvc, d) for d in DAYS[:3]] == [
        {pk(bob): f"{DAYS[0]}:two"},
        {pk(bob): f"{DAYS[1]}:two"},
        {},
    ]
    assert events.picked(rsvc, THREE, pk(bob)) == {}
    assert names(events.picked(rsvc, TWO, pk(bob)).values()) == ["Day 1", "Day 2"]
    r = call(c, bob, f"/events/{DAYS[3]}/join", {"ticket": "two"})
    assert r.status_code == 200, r.text
    # an ordinary invoice for the difference, in one line; the first one stands
    move = odoo.records["account.move"][o["invoice"]["move_id"]]
    (x,) = [x[2] for x in move["invoice_line_ids"]]
    assert x["name"] == name + " (already paid: €100.00 before VAT)"
    assert x["price_unit"] == 121.0 and x["quantity"] == 1 and x["discount"] == 0
    assert move["amount_untaxed"] == 100.0 and move["amount_total"] == 121.0
    assert not [m for m in odoo.records["account.move"].values() if m["move_type"] != "out_invoice"]
    assert order(rsvc, first)["flags"] == []
    # done: nothing more to upgrade to, and the page says what they have
    r = ask(c, bob, TWO, email=BOB, client_id="again-0001")
    assert r.json()["order"] == got["order"]  # a repeat of a day: the order it made
    assert ask(c, bob, THREE).json()["error"] == "no_upgrade"
    mine = call(c, bob, f"/events/{VILLAGE}", method="GET").json()
    assert mine["me"]["ticket"] == TWO and all(t["upgrade"] is None for t in mine["tickets"])


def test_from_day_passes_to_three_days_and_on(shop_, monkeypatch):
    rsvc, w, ada, bob, c, odoo, _made = shop_
    monkeypatch.setattr(checkin, "groups_pubkey", lambda svc: pk(w.gkey))
    buy(c, bob, f"{DAYS[0]}:pass")
    up = ticket_of(c, bob, VILLAGE)["upgrade"]
    assert (up["price"], up["credit"], up["to_pay"]) == (100.0, 50.0, 50.0)
    assert up["from"] == [
        {"event_link": DAYS[0], "event_title": "Day 1", "ticket_title": "Day pass"}
    ]
    o = order(rsvc, buy(c, bob, THREE, upgrade=True))
    assert o["total"]["net"] == 5000 and o["total"]["vat"] == 1050
    assert o["product_name"] == "3-day pass, upgrade from Day pass · The village"
    # the day is one of the three now, on its own event as on the list
    assert holds(rsvc, VILLAGE) == {pk(bob): THREE}
    assert holds(rsvc, DAYS[0]) == {pk(bob): f"{DAYS[0]}:three"}
    need = ticket_of(c, bob, DAYS[1])["requires"]
    assert need["used"] == 1 and names(need["days"]) == ["Day 1"]
    r = call(c, ada, f"/events/{DAYS[0]}/attendees", {})
    assert [p["ticket"] for p in r.json()["people"]] == [f"{DAYS[0]}:three"]
    # it can be changed for another day, as the others
    assert call(c, bob, f"/events/{DAYS[0]}/leave").status_code == 200
    for d in DAYS[1:]:
        assert call(c, bob, f"/events/{d}/join", {"ticket": "three"}).status_code == 200
    # and on to the two weeks: what was paid in all (50 + 50) comes off
    up = ticket_of(c, bob, VILLAGE, "two")["upgrade"]
    assert (up["credit"], up["to_pay"]) == (100.0, 100.0)
    o = order(rsvc, buy(c, bob, TWO, upgrade=True))
    assert o["total"]["net"] == 10000 and o["flags"] == []
    assert [holds(rsvc, d).get(pk(bob)) for d in DAYS] == [
        None,
        *(f"{d}:two" for d in DAYS[1:]),
    ]


def test_straight_from_a_day_to_the_two_weeks(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[2]}:pass")
    o = order(rsvc, buy(c, bob, TWO, upgrade=True))
    assert o["total"]["net"] == 15000 and o["upgrade"]["credit"] == 5000
    assert holds(rsvc, DAYS[2]) == {pk(bob): f"{DAYS[2]}:two"}


def test_two_days_are_credited_together_and_may_leave_nothing_to_pay(shop_):
    rsvc, w, _ada, bob, c, odoo, made = shop_
    for d in DAYS[:2]:
        buy(c, bob, f"{d}:pass")
    n, invoices = len(made), len(odoo.records["account.move"])
    r = ask(c, bob, THREE)
    assert r.status_code == 201, r.text
    got = r.json()
    # admitted at once, no payment, no invoice
    assert got["state"] == "active" and got["total"]["gross"] == 0
    assert got["upgrade"]["credit"] == 100.0 and got["upgrade"]["to_pay"] == 0
    assert len(made) == n and len(odoo.records["account.move"]) == invoices
    assert holds(rsvc, VILLAGE) == {pk(bob): THREE}
    e = next(e for e in reversed(w.grp.events) if ["ticket", THREE] in e["tags"])
    assert ["paid", "paid"] in e["tags"]
    assert names(events.picked(rsvc, THREE, pk(bob)).values()) == ["Day 1", "Day 2"]
    assert "Day pass" in order(rsvc, got["order"])["product_name"]
    assert "upgrade from 2 × Day pass" in order(rsvc, got["order"])["product_name"]
    sales.tick(rsvc, force=True)
    text = "".join(m.get_body(("plain",)).get_content() for m in mailer.SENT)
    assert "Nothing to pay: what you paid already covers it." in text


def test_a_pass_with_its_days_and_a_day_bought_on_top(shop_):
    rsvc, w, ada, bob, c, *_ = shop_
    buy(c, bob, THREE)
    for d in DAYS[:3]:
        assert call(c, bob, f"/events/{d}/join", {"ticket": "three"}).status_code == 200
    buy(c, bob, f"{DAYS[3]}:pass")
    # a day the hosts give no two-week ticket for: it stays as it was picked
    a_ticket(w, ada, f"{DAYS[1]}:two", "Not for the pass any more")
    w.comm.events[-1]["created_at"] += 1
    up = ticket_of(c, bob, VILLAGE, "two")["upgrade"]
    assert (up["credit"], up["to_pay"]) == (150.0, 50.0)
    assert [x["ticket_title"] for x in up["from"]] == ["3-day pass", "Day pass"]
    o = order(rsvc, buy(c, bob, TWO, upgrade=True))
    assert o["flags"] == [] and "upgrade from 3-day pass and Day pass" in o["product_name"]
    assert [holds(rsvc, d)[pk(bob)] for d in DAYS] == [
        f"{DAYS[0]}:two",
        f"{DAYS[1]}:three",
        f"{DAYS[2]}:two",
        f"{DAYS[3]}:two",
    ]


def test_a_price_that_includes_its_vat(shop_):
    rsvc, w, ada, bob, c, *_ = shop_
    buy(c, bob, THREE)
    incl = ["vat", "21", "included"]
    for t, price in ((THREE, "121"), (TWO, "242")):
        a_ticket(w, ada, t, "Pass", ["price", price, "EUR"], incl)
        w.comm.events[-1]["created_at"] += 1
    got = ask(c, bob, TWO).json()
    assert got["upgrade"]["price"] == 200.0 and got["total"]["gross"] == 121.0


def test_more_paid_than_it_costs_is_not_paid_back(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    for d in DAYS[:3]:
        buy(c, bob, f"{d}:pass")
    got = ask(c, bob, THREE).json()
    assert got["upgrade"]["credit"] == 100.0 and got["total"]["gross"] == 0
    # what counts for the next one is what the pass cost, not the 150
    assert ticket_of(c, bob, VILLAGE, "two")["upgrade"]["credit"] == 100.0


def test_too_many_days_for_the_pass(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    for d in DAYS:
        buy(c, bob, f"{d}:pass")
    assert ticket_of(c, bob, VILLAGE)["upgrade"] is None
    r = ask(c, bob, THREE)
    assert r.status_code == 409 and r.json()["error"] == "too_many_days"
    assert r.json()["limit"] == 3 and r.json()["used"] == 4
    assert names(r.json()["days"]) == ["Day 1", "Day 2", "Day 3", "Day 4"]
    # the two weeks take them all: 4 × 50 paid
    assert ask(c, bob, TWO).json()["state"] == "active"
    assert [holds(rsvc, d)[pk(bob)] for d in DAYS] == [f"{d}:two" for d in DAYS]


def test_who_has_nothing_to_upgrade(shop_):
    rsvc, w, ada, bob, c, *_ = shop_
    eve, _ = person(rsvc, "eve@example.org", "Eve")
    none = (409, "no_upgrade")

    def err(r):
        return r.status_code, r.json().get("error")

    assert err(ask(c, eve, TWO, email="eve@example.org")) == none
    assert err(ask(c, PrivateKey(), TWO, email="new@example.org")) == none
    buy(c, bob, TWO)
    assert err(ask(c, bob, THREE)) == none  # never to a cheaper one
    for body in ({"items": [{"ticket": THREE, "count": 1}]}, {"invite": "ABCDEFGHJKLM"}):
        assert err(ask(c, eve, TWO, email="eve@example.org", **body)) == (422, "invalid")
    r = call(c, eve, "/checkout", {"product": "village-2027", "upgrade": True, "email": "e@b.co"})
    assert err(r) == (422, "invalid")
    r = ask(c, eve, TWO, upgrade=False, email="eve@example.org")
    assert r.status_code == 201  # an ordinary order, untouched
    assert "upgrade" not in r.json()
    # another currency, or VAT stated another way: not compared
    t = events.Ticket(d="a", id="a", title="A", priced=True, amount="50", currency="EUR", vat="21")
    t2 = events.Ticket(d="b", id="b", title="B", priced=True, amount="90", currency="EUR", vat="21")
    assert upgrades.cheaper(t, t2) and not upgrades.cheaper(t2, t) and not upgrades.cheaper(t, t)
    t2.vat_included = True
    assert not upgrades.cheaper(t, t2)
    t2.vat_included, t2.currency = False, "USD"
    assert not upgrades.cheaper(t, t2)


def test_someone_a_host_let_in_pays_all_of_it(shop_):
    rsvc, w, ada, bob, c, *_ = shop_
    w.put(ada, 9000, [["h", "ev-" + VILLAGE], ["p", pk(bob), "member"], ["ticket", THREE]])
    up = ticket_of(c, bob, VILLAGE, "two")["upgrade"]
    assert (up["credit"], up["to_pay"]) == (0.0, 200.0)
    o = order(rsvc, buy(c, bob, TWO, upgrade=True))
    assert o["upgrade"]["from"][0]["order"] is None and o["flags"] == []
    assert "already paid" not in o["lines"][0]["name"]
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}


def test_a_ticket_is_credited_once(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    # by invoice: it stands
    first = ask(c, bob, THREE, pay="invoice").json()
    r = ask(c, bob, TWO)
    assert r.status_code == 409 and r.json()["error"] == "upgrade_pending"
    assert r.json()["order"] == first["order"]
    # it ended unpaid: the credit is free again
    sales.cancel(rsvc, first["order"], "changed their mind")
    second = ask(c, bob, TWO).json()
    assert second["upgrade"]["credit"] == 50.0
    assert pay_card(c, second, 18150, "evt_s").json()["result"] == "paid"
    # and the one that ended is paid late: they keep the better ticket, the admins look
    assert pay_card(c, first, 6050, "evt_f").json()["result"] == "paid"
    o = order(rsvc, first["order"])
    assert o["state"] == "active"
    assert {"paid_late", "upgrade_changed", "already_admitted"} <= set(o["flags"])
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    assert holds(rsvc, DAYS[0]) == {pk(bob): f"{DAYS[0]}:two"}


def test_an_unpaid_card_order_gives_way(shop_, monkeypatch):
    rsvc, _w, ada, bob, c, *_ = shop_
    ended = []
    monkeypatch.setattr(salesstripe, "expire_session", lambda svc, o: ended.append(o["id"]))
    call(c, ada, f"/events/{VILLAGE}/codes", {"code": "SPRING", "kind": "percent", "value": 10})
    buy(c, bob, f"{DAYS[0]}:pass")
    first = ask(c, bob, THREE, code="SPRING").json()
    assert ask(c, bob, THREE, code="SPRING").json()["order"] == first["order"]
    second = ask(c, bob, TWO)
    assert second.status_code == 201, second.text
    o = order(rsvc, first["order"])
    assert o["state"] == "cancelled" and o["ended"]["reason"] == "replaced by a new order"
    assert ended == [first["order"]] and o["stripe"]["expired"] is True
    assert sales.store(rsvc).code("SPRING")["taken"] == {}
    assert ticket_of(c, bob, VILLAGE)["left"] == 5  # its place too
    # the same ticket with a code gives way as well
    third = ask(c, bob, TWO, code="SPRING").json()
    assert order(rsvc, second.json()["order"])["state"] == "cancelled"
    assert third["total"]["net"] == 130.0
    # another person's order is their own
    eve, _ = person(rsvc, "eve@example.org", "Eve")
    buy(c, eve, f"{DAYS[0]}:pass", email="eve@example.org")
    assert ask(c, eve, TWO, email="eve@example.org").status_code == 201
    assert order(rsvc, third["order"])["state"] == "pending"
    assert pay_card(c, third, 15730, "evt_3").json()["result"] == "paid"
    assert order(rsvc, third["order"])["flags"] == []


def test_the_last_place_and_the_only_grant_go_to_the_new_order(shop_, monkeypatch):
    rsvc, w, ada, bob, c, *_ = shop_
    a_ticket(w, ada, TWO, "2-week pass", ["price", "200", "EUR"], EUR21, ["quantity", "1"])
    w.comm.events[-1]["created_at"] += 1
    offer = "f_" + "a" * 16
    made = sales.make_codes(rsvc, 50, tickets=[THREE, TWO], offer=offer, bound_key=pk(bob))
    code = made[0]["code"]
    monkeypatch.setattr(stays, "_own_offers", lambda svc, k, e: [{"id": offer}])
    monkeypatch.setattr(stays, "codes_of", lambda f: [code])
    monkeypatch.setattr(stays, "discounts", lambda svc, k: {})
    buy(c, bob, f"{DAYS[0]}:pass")
    first = ask(c, bob, TWO).json()
    assert first["total"]["net"] == 50.0  # 200 − 50% − 50
    assert ticket_of(c, bob, VILLAGE, "two")["left"] == 0
    a_ticket(w, ada, THREE, "3-day pass", ["price", "150", "EUR"], EUR21)
    w.comm.events[-1]["created_at"] += 1
    second = ask(c, bob, THREE).json()
    assert second["total"]["net"] == 25.0  # the approval came back with the order it was on
    assert sales.store(rsvc).code(code)["used"] == [second["order"]]


@pytest.mark.parametrize("new_first", [True, False])
def test_a_replaced_order_paid_after_all(shop_, new_first):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    old = ask(c, bob, THREE).json()
    new = ask(c, bob, TWO).json()
    pays = [(new, 18150), (old, 6050)] if new_first else [(old, 6050), (new, 18150)]
    for o, cents in pays:
        assert pay_card(c, o, cents, "evt_" + o["order"]).json()["result"] == "paid"
    was, now = order(rsvc, old["order"]), order(rsvc, new["order"])
    assert was["state"] == now["state"] == "active"
    assert {"paid_late", "upgrade_changed"} <= set(was["flags"])
    if new_first:
        assert "already_admitted" in was["flags"] and now["flags"] == []
    else:
        assert now["flags"] == ["upgrade_changed"]  # the day pass was credited twice: it says so
    # the better ticket, and the day under it, whichever was paid first
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    assert holds(rsvc, DAYS[0]) == {pk(bob): f"{DAYS[0]}:two"}


def test_a_cheaper_order_never_takes_a_better_ticket_away(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    old = ask(c, bob, TWO).json()
    new = ask(c, bob, THREE).json()
    pay_card(c, old, 18150, "evt_old")
    pay_card(c, new, 6050, "evt_new")
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    assert holds(rsvc, DAYS[0]) == {pk(bob): f"{DAYS[0]}:two"}
    assert {"upgrade_changed", "already_admitted"} <= set(order(rsvc, new["order"])["flags"])


def test_an_order_paid_while_it_is_replaced_stands(shop_, monkeypatch):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    old = ask(c, bob, THREE).json()
    real = sales._end

    def end(svc, oid, *a, **k):
        if oid == old["order"]:  # the card's news comes just before
            sales.store(svc).update(oid, state="paid")
        return real(svc, oid, *a, **k)

    monkeypatch.setattr(sales, "_end", end)
    n = len(sales.store(rsvc).orders())
    r = ask(c, bob, TWO)
    assert r.status_code == 409 and r.json()["error"] == "upgrade_pending"
    assert len(sales.store(rsvc).orders()) == n


def test_two_upgrades_at_once(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    gate = threading.Barrier(2)
    got = []

    def go(ticket):
        gate.wait()
        try:
            body = {"ticket": ticket, "upgrade": True, "name": "Bob", "email": BOB}
            got.append(sales.checkout(rsvc, pk(bob), body)[0]["order"])
        except ApiError as exc:
            got.append(exc.error)

    ts = [threading.Thread(target=go, args=(t,)) for t in (THREE, TWO)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    # one after the other: the second took the first one's place
    assert len(got) == 2 and all(x.startswith("o_") for x in got)
    assert sorted(order(rsvc, x)["state"] for x in got) == ["cancelled", "pending"]


def test_an_event_code_comes_off_before_what_was_paid(shop_):
    rsvc, _w, ada, bob, c, odoo, made = shop_
    r = call(c, ada, f"/events/{VILLAGE}/codes", {"code": "SPRING", "kind": "percent", "value": 10})
    assert r.status_code == 201, r.text
    buy(c, bob, THREE)
    r = ask(c, bob, TWO, code="SPRING")
    assert r.status_code == 201, r.text
    got = r.json()
    # 200 − 10% − 100, then the VAT
    assert got["total"]["net"] == 80.0 and got["total"]["gross"] == 96.8
    assert got["upgrade"]["price"] == 200.0 and got["upgrade"]["to_pay"] == 80.0
    assert got["discount"]["code"] == "SPRING" and got["discount"]["amount"] == 24.2
    assert pay_card(c, got, 9680, "evt_c").json()["result"] == "paid"
    o = order(rsvc, got["order"])
    move = odoo.records["account.move"][o["invoice"]["move_id"]]
    (x,) = [x[2] for x in move["invoice_line_ids"]]
    assert x["name"].endswith("(already paid: €100.00 before VAT; code SPRING: −€20.00)")
    assert move["amount_total"] == 96.8 and "odoo_total" not in o["flags"]
    assert sales.store(rsvc).code("SPRING")["taken"][o["id"]]["state"] == "paid"


def test_a_sponsored_part_was_not_paid(shop_, monkeypatch):
    rsvc, _w, _ada, bob, c, *_ = shop_

    def grant(ticket, percent):
        code = sales.make_codes(
            rsvc, percent, ticket=ticket, offer="f_" + "a" * 16, bound_key=pk(bob)
        )[0]["code"]
        monkeypatch.setattr(
            stays, "own_grant", lambda svc, k, pid, email="": code if pid.endswith(ticket) else ""
        )

    grant(THREE, 50)
    first = order(rsvc, buy(c, bob, THREE))
    assert first["total"]["net"] == 5000
    up = ticket_of(c, bob, VILLAGE, "two")["upgrade"]
    assert (up["credit"], up["to_pay"]) == (50.0, 150.0)
    # their own approved request for the better one counts too: 200 − 50% − 50
    grant(TWO, 50)
    got = ask(c, bob, TWO).json()
    assert got["total"]["net"] == 50.0
    assert "50% off: −€100.00" in order(rsvc, got["order"])["lines"][0]["name"]


def test_a_pass_someone_gave_counts_for_what_it_cost(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    eve, _ = person(rsvc, "eve@example.org", "Eve")
    body = {"name": "Eve", "email": "eve@example.org", "items": [{"ticket": THREE, "count": 2}]}
    got = call(c, eve, "/checkout", body).json()
    assert pay_card(c, got, 24200, "evt_gift").json()["result"] == "paid"
    code = sales.store(rsvc).invites_of(got["order"])[1]["code"]
    r = call(c, bob, "/checkout", {"ticket": THREE, "invite": code, "name": "Bob", "email": BOB})
    assert r.status_code == 201, r.text
    up = ticket_of(c, bob, VILLAGE, "two")["upgrade"]
    assert (up["credit"], up["to_pay"]) == (100.0, 100.0)
    oid = buy(c, bob, TWO, upgrade=True)
    # the giver's money goes back: said on both orders, nobody is moved
    ticketsales.refunded(rsvc, order(rsvc, got["order"]))
    assert "upgrade_source_refunded" in order(rsvc, oid)["flags"]
    assert "refunded_upgraded" in order(rsvc, got["order"])["flags"]
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    assert gifts.INVITE_RE.match(code)


def test_a_refund_before_and_after_the_upgrade(shop_):
    rsvc, w, ada, bob, c, *_ = shop_
    day = buy(c, bob, f"{DAYS[0]}:pass")
    got = ask(c, bob, TWO).json()
    # refunded, and taken out of the day, while the upgrade waits to be paid
    ticketsales.refunded(rsvc, order(rsvc, day))
    w.put(ada, 9001, [["h", "ev-" + DAYS[0]], ["p", pk(bob)]], at=int(time.time()) + 1)
    assert pay_card(c, got, 18150, "evt_late").json()["result"] == "paid"
    o = order(rsvc, got["order"])
    assert o["state"] == "active" and o["flags"] == ["upgrade_changed"]
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO} and holds(rsvc, DAYS[0]) == {}
    # the upgrade itself refunded: flagged, as any ticket's order
    ticketsales.refunded(rsvc, o)
    assert "refunded_admitted" in order(rsvc, o["id"])["flags"]
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}


def test_what_was_refunded_is_not_credited(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    three = buy(c, bob, THREE)
    ticketsales.refunded(rsvc, order(rsvc, three))
    assert ticket_of(c, bob, VILLAGE, "two")["upgrade"]["credit"] == 0.0


def test_a_day_that_could_not_be_moved_is_tried_again(shop_, monkeypatch):
    rsvc, w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    got = ask(c, bob, THREE).json()
    real, down = events.publish, {"on": True}

    def publish(svc, kind, tags, content="", at=None):
        if down["on"] and ["h", "ev-" + DAYS[0]] in tags:
            return False
        return real(svc, kind, tags, content, at)

    monkeypatch.setattr(events, "publish", publish)
    pay_card(c, got, 6050, "evt_t")
    assert order(rsvc, got["order"])["state"] == "paid"  # admitted; the day still to do
    down["on"] = False
    sales.try_again(rsvc, got["order"])
    o = order(rsvc, got["order"])
    assert o["state"] == "active" and o["flags"] == []
    assert holds(rsvc, DAYS[0]) == {pk(bob): f"{DAYS[0]}:three"}
    assert len([e for e in w.grp.events if ["ticket", THREE] in e["tags"]]) == 1


def test_an_organisation_and_the_belfrys_own_invoice(shop_):
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, THREE)
    pdf_mode(rsvc)
    sales.save_settings(rsvc, {"bank_holder": "The Village", "bank_iban": "BE68539007547034"})
    r = ask(c, bob, TWO, pay="invoice", billing=ORG)
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["total"] == {"net": 100.0, "vat": 21.0, "gross": 121.0, "percent_off": 0}
    o = order(rsvc, got["order"])
    from belfry_onboarding import invoicepdf

    (row,) = invoicepdf._rows(o)
    assert row["text"] == (
        "2-week pass, upgrade from 3-day pass · The village (already paid: €100.00 before VAT)"
    )
    assert (row["net"], row["vat"], row["gross"], row["unit"]) == (10000, 2100, 12100, 10000)
    number = o["pdf_invoice"]["number"]
    assert sales.store(rsvc).document(number)["pdf"].startswith(b"%PDF")
    sales.mark_paid(rsvc, o["id"], "hand", "bank statement")
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}


def test_a_testers_upgrade_stays_in_the_test_environment(shop_):
    rsvc, w, ada, _bob, c, *_ = shop_
    tess, _pid = make_tester(rsvc)
    buy(c, tess, THREE, email=TESTER, test=True)
    assert call(c, tess, f"/events/{DAYS[0]}/join", {"ticket": "three"}).status_code == 200
    up = ticket_of(c, tess, VILLAGE, "two")["upgrade"]
    assert up["credit"] == 100.0
    oid = buy(c, tess, TWO, upgrade=True, email=TESTER, test=True)
    o = order(rsvc, oid)
    assert sales.env_of(o) == "test" and o["flags"] == []
    ppl = events.people(rsvc, events.load(rsvc, DAYS[0]))
    assert ppl.holders == {pk(tess): f"{DAYS[0]}:two"} and pk(tess) in ppl.tests
    assert events.people(rsvc, events.load(rsvc, VILLAGE)).tests == {pk(tess)}
    # a real ticket is not a start for a test order
    tim, _ = make_tester(rsvc, "tim@example.org", "Tim")
    w.put(ada, 9000, [["h", "ev-" + VILLAGE], ["p", pk(tim), "member"], ["ticket", THREE]])
    r = ask(c, tim, TWO, email="tim@example.org")
    assert r.status_code == 409 and r.json()["error"] == "no_upgrade"


# ── what the independent review found (2026-12-24) ──────────────────────────────────────────
def a_new_buyer(rsvc, c, *tickets, email=BOB) -> str:
    """Someone buys without logging in, with an address nobody proved: their account's key."""
    key = PrivateKey()
    first = order(rsvc, buy(c, key, tickets[0], email=email))
    who = first["ticket_pubkey"]
    for t in tickets[1:]:  # the next ones on the account they have now
        o = sales.checkout(rsvc, who, {"ticket": t, "name": "Bob", "email": email})[0]
        sales.mark_paid(rsvc, o["order"], "hand")
    return who


def prove(rsvc, who: str) -> str:
    acct = sales.account_of(rsvc, who)
    return sales.confirm(rsvc, acct["partner"], acct["pending"])["state"]


def test_an_unproven_account_upgrades_after_its_address(shop_):
    """Review 1a."""
    rsvc, _w, _ada, _bob, c, *_ = shop_
    who = a_new_buyer(rsvc, c, THREE, email="new@example.org")
    body = {"ticket": TWO, "upgrade": True, "name": "New", "email": "new@example.org"}
    ev = events.load(rsvc, VILLAGE)

    def shown():
        return next(t for t in events.public_json(rsvc, ev, who)["tickets"] if t["id"] == "two")

    with pytest.raises(ApiError) as e:
        sales.checkout(rsvc, who, body)
    assert (e.value.status, e.value.error) == (409, "not_verified")
    assert shown()["upgrade"] is None
    assert prove(rsvc, who) == "confirmed"
    assert shown()["upgrade"]["credit"] == 100.0
    assert sales.checkout(rsvc, who, body)[0]["total"]["net"] == 100.0


def test_a_payment_is_credited_once_whoevers_key_it_is(shop_):
    """Review 1b: known by the order that paid, not by the key that held the ticket."""
    rsvc, _w, _ada, bob, c, *_ = shop_
    three = buy(c, bob, THREE)
    up = buy(c, bob, TWO, upgrade=True)
    sales.store(rsvc).update(up, upgrade={**order(rsvc, up)["upgrade"], "pubkey": "0" * 64})
    item = {"ticket": THREE, "order": three}
    assert upgrades.Books(rsvc).credited(item, pk(bob))["id"] == up


def test_everything_moves_when_the_address_is_an_accounts(shop_, monkeypatch):
    """Review 1c: several tickets, the days picked with a pass, an upgrade, an open order."""
    rsvc, w, ada, bob, c, *_ = shop_
    who = a_new_buyer(rsvc, c, THREE, f"{DAYS[2]}:pass")
    for d in DAYS[:2]:
        events.join(rsvc, events.load(rsvc, d), who, {"ticket": "three"})
    # an upgrade made before this rule, by an account whose address was not proven
    real = sales.account_of
    monkeypatch.setattr(
        sales, "account_of", lambda svc, k: {**a, "verified": True} if (a := real(svc, k)) else a
    )
    up = sales.checkout(rsvc, who, {"ticket": TWO, "upgrade": True, "name": "Bob", "email": BOB})[0]
    sales.mark_paid(rsvc, up["order"], "hand")
    monkeypatch.setattr(sales, "account_of", real)
    waiting = sales.checkout(rsvc, who, {"ticket": f"{DAYS[3]}:pass", "name": "B", "email": BOB})[0]
    temp = order(rsvc, up["order"])["partner_id"]
    assert holds(rsvc, VILLAGE) == {who: TWO}

    assert prove(rsvc, who) == "moved"
    me, two = pk(bob), {pk(bob): TWO}
    assert holds(rsvc, VILLAGE) == two
    assert [holds(rsvc, d) for d in DAYS] == [*({me: f"{d}:two"} for d in DAYS[:3]), {}]
    for o in sales.store(rsvc).orders():
        assert o["moved_from"] == temp and o["partner_id"] == sales.account_of(rsvc, me)["partner"]
        assert o["flags"] == [] and o.get("upgrade", {}).get("pubkey", me) == me
    left = rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", temp]], ["state"])
    assert {p["state"] for p in left} == {"revoked"}
    mine = rsvc.odoo.search_read("belfry.pass", [["keycast_pubkey", "=", me]], ["tier"])
    assert len(mine) == 1  # no copies of the events' guest passes
    # what was paid is not there to be credited again
    assert ticket_of(c, bob, VILLAGE)["upgrade"] is None
    assert ask(c, bob, THREE).json()["error"] == "no_upgrade"
    # the open order, paid now, admits the account that is left
    assert pay_card(c, waiting, 6050, "evt_w").json()["result"] == "paid"
    assert holds(rsvc, DAYS[3]) == {me: f"{DAYS[3]}:pass"}


def test_moving_where_there_is_a_ticket_already_says_so(shop_):
    """Review 1c: the account's own ticket stays, the admins are told which order to look at."""
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, TWO)
    who = a_new_buyer(rsvc, c, THREE)
    assert prove(rsvc, who) == "moved"
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    (o,) = [x for x in sales.store(rsvc).orders() if x["ticket"] == THREE]
    assert o["flags"] == ["already_admitted"]


def test_money_that_went_back_is_not_credited_through_an_upgrade(shop_):
    """Review 2: day → 3 days → 2 weeks, the day refunded in between."""
    rsvc, _w, _ada, bob, c, *_ = shop_
    day = buy(c, bob, f"{DAYS[0]}:pass")
    three = buy(c, bob, THREE, upgrade=True)
    ticketsales.refunded(rsvc, order(rsvc, day))
    assert ticket_of(c, bob, VILLAGE, "two")["upgrade"]["credit"] == 50.0  # not 100
    assert "upgrade_source_refunded" in order(rsvc, three)["flags"]
    two = buy(c, bob, TWO, upgrade=True)
    assert order(rsvc, two)["total"]["net"] == 15000


def test_a_refund_at_mollie_reaches_the_upgrades(shop_, monkeypatch):
    """Review 2: every order down the line says it, as for any refund."""
    rsvc, _w, _ada, bob, c, *_ = shop_
    day = buy(c, bob, f"{DAYS[0]}:pass")
    three = buy(c, bob, THREE, upgrade=True)
    two = buy(c, bob, TWO, upgrade=True)
    st = sales.store(rsvc)
    st.add_mollie("tr_day", day, "live")
    pay = {
        "id": "tr_day",
        "mode": "live",
        "status": "paid",
        "metadata": {"belfry_order": day},
        "amount": {"value": "60.50", "currency": "EUR"},
        "amountRefunded": {"value": "60.50", "currency": "EUR"},
    }
    monkeypatch.setattr(sales, "mollie_ready", lambda *a: True)
    monkeypatch.setattr(salesmollie, "_call", lambda *a, **k: pay)
    monkeypatch.setattr(salesmollie, "_paid", lambda *a, **k: "paid")
    assert salesmollie.handle(rsvc, "tr_day", "live") == "mollie_refunded"
    assert {"mollie_refunded", "refunded_upgraded"} <= set(order(rsvc, day)["flags"])
    for oid in (three, two):
        assert "upgrade_source_refunded" in order(rsvc, oid)["flags"]


def test_a_refunded_upgrade_frees_what_it_used(shop_):
    """Review 3: the upgrade's money went back and a host gave them their old ticket again."""
    rsvc, w, ada, bob, c, *_ = shop_
    buy(c, bob, THREE)
    up = buy(c, bob, TWO, upgrade=True)
    ticketsales.refunded(rsvc, order(rsvc, up))
    tags = [["h", "ev-" + VILLAGE], ["p", pk(bob), "member"], ["ticket", THREE]]
    w.put(ada, 9000, tags, at=int(time.time()) + 5)
    assert ticket_of(c, bob, VILLAGE, "two")["upgrade"]["credit"] == 100.0


def test_an_open_upgrade_follows_what_they_hold(shop_):
    """Review 4: another day bought since, the order is made again; by invoice it stands."""
    rsvc, _w, _ada, bob, c, *_ = shop_
    buy(c, bob, f"{DAYS[0]}:pass")
    first = ask(c, bob, TWO).json()
    assert first["total"]["net"] == 150.0
    second_day = buy(c, bob, f"{DAYS[1]}:pass")
    second = ask(c, bob, TWO).json()
    assert second["order"] != first["order"] and second["total"]["net"] == 100.0
    assert order(rsvc, first["order"])["state"] == "cancelled"
    assert ask(c, bob, TWO).json()["order"] == second["order"]
    # a refund changes it too
    ticketsales.refunded(rsvc, order(rsvc, second_day))
    third = ask(c, bob, TWO, pay="invoice").json()
    assert third["order"] != second["order"] and third["total"]["net"] == 150.0
    buy(c, bob, f"{DAYS[2]}:pass")
    r = ask(c, bob, TWO, pay="invoice")
    assert r.status_code == 409 and r.json()["error"] == "upgrade_pending"
    assert r.json()["order"] == third["order"]


def test_prices_with_their_vat_are_subtracted_as_they_are_said(shop_):
    """Review 5: 100 to 200, VAT included, is 100 to pay, not 100.01."""
    rsvc, w, ada, bob, c, odoo, made = shop_
    incl = ["vat", "21", "included"]
    for t, price in ((THREE, "100"), (TWO, "200")):
        a_ticket(w, ada, t, "Pass", ["price", price, "EUR"], incl)
        w.comm.events[-1]["created_at"] += 1
    buy(c, bob, THREE)
    got = ask(c, bob, TWO).json()
    assert got["total"] == {"net": 82.64, "vat": 17.36, "gross": 100.0, "percent_off": 0}
    assert got["upgrade"]["to_pay"] == 82.64
    assert made[-1]["form"]["line_items[0][price_data][unit_amount]"] == "10000"
    assert pay_card(c, got, 10000, "evt_i").json()["result"] == "paid"
    o = order(rsvc, got["order"])
    move = odoo.records["account.move"][o["invoice"]["move_id"]]
    assert move["amount_total"] == 100.0 and "odoo_total" not in o["flags"]
    assert upgrades.paid(upgrades.Books(rsvc), o)[1] == 20000  # what the next one would credit
    # an organisation: before VAT, as its invoice
    eve, _ = person(rsvc, "eve@example.org", "Eve")
    buy(c, eve, THREE, email="eve@example.org", billing=ORG)
    r = ask(c, eve, TWO, email="eve@example.org", billing=ORG)
    t = r.json()["total"]
    assert t["net"] == 82.65 and round(t["net"] + t["vat"], 2) == t["gross"]


def test_from_a_ticket_that_is_off_sale(shop_):
    """Review 5: its VAT can't be read any more; the wanted ticket's terms are used."""
    rsvc, w, ada, bob, c, *_ = shop_
    incl = ["vat", "21", "included"]
    a_ticket(w, ada, TWO, "2-week pass", ["price", "110", "EUR"], incl)
    w.comm.events[-1]["created_at"] += 1
    a_ticket(w, ada, THREE, "3-day pass", ["price", "100", "EUR"], incl)
    w.comm.events[-1]["created_at"] += 1
    buy(c, bob, THREE)
    past = str(int(time.time()) - 60)
    a_ticket(w, ada, THREE, "3-day pass", ["price_at", "100", "EUR", "", past], incl)
    w.comm.events[-1]["created_at"] += 2
    up = ticket_of(c, bob, VILLAGE, "two")["upgrade"]
    assert up is not None and up["credit"] == 82.64


def test_the_receipt_says_what_covered_it(shop_):
    """Review 5: a 100% code, not what was paid before."""
    rsvc, _w, ada, bob, c, *_ = shop_
    call(c, ada, f"/events/{VILLAGE}/codes", {"code": "ALLOFIT", "kind": "percent", "value": 100})
    buy(c, bob, THREE)
    mailer.SENT.clear()
    got = ask(c, bob, TWO, code="ALLOFIT").json()
    assert got["state"] == "active" and got["upgrade"]["credit"] == 0
    sales.tick(rsvc, force=True)
    text = "".join(m.get_body(("plain",)).get_content() for m in mailer.SENT)
    assert "Nothing to pay: your code covered it." in text
    assert not re.search("what you paid already", text)


def test_an_event_page_reads_little_for_who_holds_a_lot(shop_, monkeypatch):
    """Review 6: 3,000 orders and twelve free days held: the orders are read once, and no day
    is loaded for a ticket it can't lead to."""
    rsvc, w, ada, bob, c, *_ = shop_
    template = order(rsvc, buy(c, bob, THREE))
    st = sales.store(rsvc)
    with st.tx() as db:
        for i in range(3000):
            st.put_order({**template, "id": f"o_{i:016d}", "ticket_pubkey": f"{i:064x}"}, db)
    at = f"31923:{pk(ada)}:{VILLAGE}"
    for i in range(12):
        d = f"free{i:02d}"
        an_event(w, ada, d, f"Free {i}", int(time.time()) + (30 + i) * 86400)
        a_ticket(w, ada, f"{d}:three", "Day", ["requires", at, TWO])
        g = [["h", "ev-" + d], ["p", pk(bob), "member"], ["ticket", f"{d}:three"]]
        w.put(ada, 9000, [*g, ["paid", "free"]])
    loaded: list[str] = []
    read = {"all": 0}
    load, orders = events.load, sales.Store.orders

    def count(self, states=None, key=None, limit=0):
        read["all"] += states is not None and "active" in states and key is None
        return orders(self, states, key, limit)

    monkeypatch.setattr(events, "load", lambda svc, d, s=None: loaded.append(d) or load(svc, d, s))
    monkeypatch.setattr(sales.Store, "orders", count)
    ev = load(rsvc, VILLAGE)
    tks, ppl = events.tickets(rsvc, ev), events.people(rsvc, ev)
    t0 = time.perf_counter()
    got = ticketsales.fields(rsvc, ev, tks, ppl, pk(bob))
    took = time.perf_counter() - t0
    assert got[TWO]["upgrade"]["credit"] == 100.0
    assert read["all"] == 1 and not [d for d in loaded if d.startswith("free")]
    print(f"fields: {took * 1000:.0f} ms, {len(loaded)} events loaded")


def test_the_page_and_the_checkout_ask_the_same_about_the_address(shop_, monkeypatch):
    """Second review D3: an account with no address at all, not even one to confirm."""
    rsvc, _w, _ada, _bob, c, *_ = shop_
    who = a_new_buyer(rsvc, c, THREE, email="new@example.org")
    pid = sales.account_of(rsvc, who)["partner"]
    rsvc.odoo.write("res.partner", [pid], {"belfry_pending_email": False})
    ev = events.load(rsvc, VILLAGE)
    two = next(t for t in events.public_json(rsvc, ev, who)["tickets"] if t["id"] == "two")
    assert two["upgrade"] is None
    body = {"ticket": TWO, "upgrade": True, "name": "New", "email": "new@example.org"}
    with pytest.raises(ApiError) as e:
        sales.checkout(rsvc, who, body)
    assert e.value.error == "not_verified"


def test_a_ticket_a_replaced_order_gave_is_flagged_when_it_goes(shop_):
    """Second review D4: also when no money was credited (a host had let them in)."""
    rsvc, w, ada, bob, c, *_ = shop_
    tags = [["h", "ev-" + DAYS[0]], ["p", pk(bob), "member"], ["ticket", f"{DAYS[0]}:pass"]]
    w.put(ada, 9000, tags)
    old = ask(c, bob, THREE).json()
    new = ask(c, bob, TWO).json()
    pay_card(c, old, 12100, "evt_o")
    # the hosts give the day pass back meanwhile: the day alone would not tell
    w.put(ada, 9000, tags, at=int(time.time()) + 5)
    pay_card(c, new, 24200, "evt_n")
    assert holds(rsvc, VILLAGE) == {pk(bob): TWO}
    assert order(rsvc, new["order"])["flags"] == ["upgrade_changed"]
