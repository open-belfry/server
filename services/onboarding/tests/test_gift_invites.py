"""Extra passes to give away (gifts.py, docs/sales.md §16): a buyer pays once for their own
ticket and for passes to give away; once paid, each is a single-use invitation code; whoever
uses one gets that pass with nothing to pay."""

# ruff: noqa: F811
from __future__ import annotations

import datetime as dt
import threading

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import events, gifts, mailer, retries, sales, salesodoo
from belfry_onboarding.app import create_app
from belfry_onboarding.holder_invites import ApiError
from belfry_onboarding.settings import Settings

from .test_events import D
from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import buy, shop  # noqa: F401 — fixtures
from .test_sales_console import H
from .test_sales_noodoo import BANK, fete, plain  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import event, stripe  # noqa: F401 — fixtures
from .test_site_sessions import site  # noqa: F401 — fixtures
from .test_testers import TESTER, envs, make_tester  # noqa: F401 — fixtures
from .test_ticket_sales import admissions, fair, order, pay_card, tk  # noqa: F401

FULL = f"{D}:full"
DAY1, DAY2 = f"{D}:day1", f"{D}:day2"
TEMPLATE = "https://belfry.test/tickets?event={link}&ticket={id}"
ITEMS = [{"ticket": "day", "count": 2}, {"ticket": FULL, "count": 1}]


def tickets(w, ada, quantity: str = "10") -> None:
    tk(w, ada, "full", "Two weeks", ["price", "300", "EUR"], ["vat", "21"], ["quantity", quantity])
    tk(w, ada, "day1", "Day pass", ["price", "50", "EUR"], ["vat", "21"], ["quantity", "10"])
    tk(w, ada, "day2", "Day pass", ["price", "50", "EUR"], ["vat", "21"], ["quantity", "10"])


def setup(rsvc, w, ada, quantity: str = "10") -> None:
    tickets(w, ada, quantity)
    sales.save_settings(
        rsvc, {"tickets": True, "checkout_url": TEMPLATE, "day_tickets": [DAY1, DAY2]}
    )


def buy_with_gifts(c, key, items=ITEMS, email="gus@example.org", **more):
    return order(c, key, ticket=FULL, email=email, items=items, **more)


def codes(rsvc, oid) -> list[dict]:
    return sales.store(rsvc).invites_of(oid)


def redeem(c, key, code, ticket, email="kim@example.org", **more):
    body = {"ticket": ticket, "invite": code, "name": "Kim Friend", "email": email, **more}
    return call(c, key, "/checkout", body)


# ── buying ──────────────────────────────────────────────────────────────────────────────────
def test_buying_passes_to_give_away_by_card_with_odoo(fair, keycast):
    rsvc, w, ada, live_odoo, _t, made = fair
    setup(rsvc, w, ada)
    me = PrivateKey()
    mailer.SENT.clear()
    with TestClient(create_app(rsvc)) as c:
        r = buy_with_gifts(c, me)
        assert r.status_code == 201, r.text
        got = r.json()
        oid = got["order"]
        # 363.00 + 2 × 60.50 + 363.00
        assert got["total"] == {"net": 700.0, "vat": 147.0, "gross": 847.0, "percent_off": 0}
        assert got["items"] == [
            {"ticket": "day", "count": 2, "unit": 60.5, "vat": 21.0, "total": 121.0},
            {"ticket": FULL, "count": 1, "unit": 363.0, "vat": 21.0, "total": 363.0},
        ]
        assert "invites" not in got  # nothing before the money
        # Stripe gets the same lines
        f = made[-1]["form"]
        assert [f[f"line_items[{i}][price_data][unit_amount]"] for i in range(3)] == [
            "36300",
            "12100",
            "36300",
        ]
        assert f["line_items[1][price_data][product_data][name]"] == "2 × Day pass (any day)"
        assert codes(rsvc, oid) == []
        assert pay_card(c, got, 84700, "evt_g1").json()["result"] == "paid"
        o = sales.store(rsvc).order(oid)
        assert o["state"] == "active" and o["extras"] == 3
        # only the buyer's own ticket is admitted; the extras took no place
        assert len(admissions(w, FULL)) == 1
        ev = events.load(rsvc, D)
        assert events.people(rsvc, ev).taken(FULL) == 1
        # the invoice: one line per line
        move = live_odoo.records["account.move"][o["invoice"]["move_id"]]
        lines = [x[2] for x in move["invoice_line_ids"]]
        assert [(x["name"], x["quantity"], x["price_unit"]) for x in lines] == [
            ("Two weeks · Garden day", 1, 363.0),
            ("Day pass (any day)", 2, 60.5),
            ("Two weeks · Garden day", 1, 363.0),
        ]
        assert move["amount_total"] == 847.0 and "odoo_total" not in o["flags"]
        # three codes, once, whatever paid signal comes again
        rows = codes(rsvc, oid)
        assert [r["ticket"] for r in rows] == ["day", "day", FULL]
        assert all(len(r["code"]) == 12 for r in rows)
        assert len({r["code"] for r in rows}) == 3
        assert pay_card(c, got, 84700, "evt_g2").json()["result"] == "paid"
        sales.mark_paid(rsvc, oid, "hand", "again")
        assert gifts.make(rsvc, sales.store(rsvc).order(oid)) == 0
        assert codes(rsvc, oid) == rows
        # the buyer sees them, with links to the website's page
        got = call(c, me, f"/checkout/{oid}", method="GET").json()
        inv = got["invites"]
        assert [i["used"] for i in inv] == [False] * 3
        assert inv[0]["url"] == (
            f"https://belfry.test/tickets?event={D}&ticket=day&invite={rows[0]['code']}"
        )
        assert inv[2]["url"].endswith(f"&ticket={D}%3Afull&invite={rows[2]['code']}")
    # the receipt lists the links
    text = "".join(m.get_body(("plain",)).get_content() for m in mailer.SENT)
    assert all(i["url"] in text for i in inv)


def test_buying_passes_to_give_away_by_transfer_with_odoo(fair, keycast):
    rsvc, w, ada, live_odoo, _t, _made = fair
    setup(rsvc, w, ada)
    sales.save_settings(rsvc, BANK)
    with TestClient(create_app(rsvc)) as c:
        r = buy_with_gifts(c, PrivateKey(), pay="invoice")
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["state"] == "invoiced" and got["total"]["gross"] == 847.0
        o = sales.store(rsvc).order(got["order"])
        move = live_odoo.records["account.move"][o["invoice"]["move_id"]]
        assert len(move["invoice_line_ids"]) == 3 and move["amount_total"] == 847.0
        assert codes(rsvc, o["id"]) == []
        move["payment_state"] = "paid"
        sales.tick(rsvc, force=True)
        assert sales.store(rsvc).order(o["id"])["state"] == "active"
        assert len(codes(rsvc, o["id"])) == 3


def test_buying_passes_to_give_away_with_no_odoo(fete, keycast):
    rsvc, w, ada, made, _v = fete
    setup(rsvc, w, ada)
    sales.save_settings(rsvc, BANK)
    mailer.SENT.clear()
    with TestClient(create_app(rsvc)) as c:
        # by card
        r = buy_with_gifts(c, PrivateKey())
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["total"]["gross"] == 847.0 and got["reference"]
        assert made[-1]["line_items[2][price_data][unit_amount]"] == "36300"
        oid = got["order"]
        sales.mark_paid(rsvc, oid, "card", "pi_1", amount=84700)
        assert len(codes(rsvc, oid)) == 3
        receipt = [m for m in mailer.SENT if "receipt" in str(m["Subject"])][-1]
        text = receipt.get_body(("plain",)).get_content()
        assert "2 × Day pass (any day): €121.00" in text and "€847.00" in text
        assert codes(rsvc, oid)[0]["code"] in text
        # by transfer: an admin marks it paid
        r = buy_with_gifts(c, PrivateKey(), pay="invoice", email="ann@example.org")
        assert r.status_code == 201, r.text
        oid2 = r.json()["order"]
        assert sales.store(rsvc).order(oid2)["state"] == "pending"
        sales.mark_paid(rsvc, oid2, "hand", "transfer seen", "Ada")
        assert len(codes(rsvc, oid2)) == 3


def test_what_buying_passes_to_give_away_refuses(fair, keycast):
    rsvc, w, ada, _l, _t, _made = fair
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True})
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        r = buy_with_gifts(c, me)
        assert r.status_code == 409 and r.json()["error"] == "no_day_tickets"
        sales.save_settings(rsvc, {"day_tickets": [DAY1, DAY2]})
        for bad in (
            [{"ticket": "day", "count": 0}],
            [{"ticket": "day", "count": 51}],
            [{"ticket": "day", "count": 30}, {"ticket": FULL, "count": 21}],
            [{"ticket": "day", "count": True}],
            "day",
        ):
            r = buy_with_gifts(c, me, items=bad)
            assert r.status_code == 422 and r.json()["error"] == "invalid", bad
        # an offer's or a grant's code never goes with them (an event's code does: evcodes.py)
        r = buy_with_gifts(c, me, code=sales.make_codes(rsvc, 50)[0]["code"])
        assert r.status_code == 422 and r.json()["error"] == "items_with_code"
        r = buy_with_gifts(c, me, code="ABCD-EFGH")
        assert r.status_code == 404 and r.json()["error"] == "unknown_code"
        r = call(c, me, "/checkout", {"product": "village-2027", "email": "a@b.co", "items": ITEMS})
        assert r.status_code == 422 and r.json()["error"] == "invalid"
        r = buy_with_gifts(c, me, items=[{"ticket": f"{D}:nope", "count": 1}])
        assert r.status_code == 404 and r.json()["error"] == "unknown_ticket"
        # day tickets of different prices
        tk(w, ada, "day3", "Day pass", ["price", "55", "EUR"], ["vat", "21"])
        sales.save_settings(rsvc, {"day_tickets": [DAY1, DAY2, f"{D}:day3"]})
        r = buy_with_gifts(c, me)
        assert r.status_code == 409 and r.json()["error"] == "day_prices"


def test_the_day_tickets_setting_reads_text_too(rsvc, monkeypatch):
    assert sales.day_tickets_of("a:b1, a:b2\na:b3  a:b1") == ["a:b1", "a:b2", "a:b3"]
    assert sales.day_tickets_of('["a:b1", "a:b2"]') == ["a:b1", "a:b2"]
    assert sales.day_tickets_of(["a:b1", 7, None, "x y"]) == ["a:b1"]
    assert sales.day_tickets_of("") == [] and sales.day_tickets_of(None) == []
    # the environment's string, when the console has none
    monkeypatch.setenv("SALES_DAY_TICKETS", "e1:d1,e1:d2")
    monkeypatch.setenv("HOOK_TOKEN", "h" * 32)
    s = Settings()
    assert s.sales_day_tickets == "e1:d1,e1:d2"
    rsvc.settings.sales_day_tickets = s.sales_day_tickets
    assert sales.settings(rsvc)["day_tickets"] == ["e1:d1", "e1:d2"]
    sales.save_settings(rsvc, {"day_tickets": ["e2:x"]})
    assert sales.settings(rsvc)["day_tickets"] == ["e2:x"]


# ── using a code ────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def given(fair, keycast):
    """A paid order with 2 day passes and 1 two-week pass to give away."""
    rsvc, w, ada, _l, _t, _made = fair
    setup(rsvc, w, ada)
    retries.forget()
    with TestClient(create_app(rsvc)) as c:
        r = order(c, PrivateKey(), ticket=FULL, name="Gus van Guest", items=ITEMS)
        assert r.status_code == 201, r.text
        oid = r.json()["order"]
        sales.mark_paid(rsvc, oid, "card", "pi_1", amount=84700)
    rows = codes(rsvc, oid)
    return rsvc, w, ada, oid, rows


def test_what_a_code_shows_and_using_it(given, keycast):
    rsvc, w, _ada, oid, rows = given
    day, full = rows[0]["code"], rows[2]["code"]
    with TestClient(create_app(rsvc)) as c:
        got = c.get(f"/api/v1/checkout/invite/{full}", headers=H)
        assert got.status_code == 200
        assert got.json() == {
            "ticket": FULL,
            "event": D,
            "title": "Two weeks · Garden day",
            "day": False,
            "used": False,
            "from": "Gus",  # the first name only: never the rest, never the address
        }
        assert "example.org" not in got.text and "Guest" not in got.text
        assert c.get(f"/api/v1/checkout/invite/{day}", headers=H).json()["day"] is True
        r = c.get("/api/v1/checkout/invite/NOPENOPENOPE", headers=H)
        assert r.status_code == 404 and r.json()["error"] == "unknown_invite"
        # the website (and its previews) may read it
        r = c.get(
            f"/api/v1/checkout/invite/{full}",
            headers={**H, "Origin": "https://preview.belfry.test"},
        )
        assert r.headers.get("access-control-allow-origin") == "https://preview.belfry.test"
        # used: admitted at once, nothing to pay
        kim = PrivateKey()
        r = redeem(c, kim, full, FULL, pay="invoice", billing={"kind": "person"})
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["state"] == "active" and got["total"]["gross"] == 0 and got["bunker_url"]
        assert got["ticket"] == FULL
        (e,) = [a for a in admissions(w, FULL) if ["paid", "gift"] in a["tags"]]
        assert ["name", "Kim Friend"] in e["tags"]
        ro = sales.store(rsvc).order(got["order"])
        assert ro["gift_from"] == oid and ro["partner_id"]
        assert c.get(f"/api/v1/checkout/invite/{full}", headers=H).json()["used"] is True
        # once only: another key is refused, the same key gets its order again
        r = redeem(c, PrivateKey(), full, FULL, email="lou@example.org")
        assert r.status_code == 409 and r.json()["error"] == "invite_used"
        r = redeem(c, kim, full, FULL)
        assert r.status_code == 200 and r.json()["order"] == got["order"]
        # the buyer sees it used
        buyer = sales.store(rsvc).order(oid)["key"]
        assert buyer  # the buyer's browser key, kept on the order
        inv = sales.answer(rsvc, sales.store(rsvc).order(oid), buyer)["invites"]
        assert [i["used"] for i in inv] == [False, False, True] and inv[2]["used_at"]
        # a day code: one of the day tickets, picked by whoever uses it
        r = redeem(c, PrivateKey(), day, f"{D}:nope", email="mo@example.org")
        assert r.status_code == 409 and r.json()["error"] == "invite_ticket"
        r = redeem(c, PrivateKey(), day, FULL, email="mo@example.org")
        assert r.status_code == 409 and r.json()["error"] == "invite_ticket"
        r = redeem(c, PrivateKey(), rows[1]["code"], DAY2, email="mo@example.org")
        assert r.status_code == 201, r.text
        assert [a for a in admissions(w, DAY2) if ["paid", "gift"] in a["tags"]]
        # a code for one ticket is that ticket only
        sales.store(rsvc).put_invite({**rows[2], "used_at": None, "redeemed": None})
        r = redeem(c, PrivateKey(), full, DAY1, email="no@example.org")
        assert r.status_code == 409 and r.json()["error"] == "invite_ticket"


def test_a_retry_with_client_id_gets_the_first_answer(given, keycast):
    rsvc, _w, _ada, _oid, rows = given
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        # a known account (no session in the answer): the answer is kept and given again
        bob, _bob_id = person(rsvc, "bob@example.org", "Bob")
        first = redeem(
            c, bob, rows[0]["code"], DAY1, email="bob@example.org", client_id="abcdefgh1"
        )
        assert first.status_code == 201, first.text
        again = redeem(
            c, bob, rows[0]["code"], DAY1, email="bob@example.org", client_id="abcdefgh1"
        )
        assert again.status_code == 201 and again.headers.get("X-Belfry-Replayed") == "1"
        assert again.json() == first.json()
        # someone new (a session in the answer): run again, the same order
        a = redeem(c, me, rows[1]["code"], DAY1, client_id="abcdefgh2")
        b = redeem(c, me, rows[1]["code"], DAY1, client_id="abcdefgh2")
        assert a.status_code == 201 and b.status_code == 200
        assert a.json()["order"] == b.json()["order"]


def test_two_at_once_one_wins(given, keycast):
    rsvc, _w, _ada, _oid, rows = given
    code = rows[2]["code"]
    out: list = []

    def go(i: int) -> None:
        body = {"ticket": FULL, "invite": code, "name": "N", "email": f"p{i}@example.org"}
        try:
            out.append(sales.checkout(rsvc, pk(PrivateKey()), body)[1])
        except ApiError as exc:
            out.append(exc.error)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(map(str, out)) == ["201", "invite_used", "invite_used", "invite_used"]
    assert sales.store(rsvc).invite(rows[2]["hash"])["used_at"]


def test_no_place_left_when_a_code_is_used(fair, keycast):
    rsvc, w, ada, _l, _t, _made = fair
    setup(rsvc, w, ada, quantity="1")  # one place: the buyer's own
    with TestClient(create_app(rsvc)) as c:
        r = order(c, PrivateKey(), ticket=FULL, items=[{"ticket": FULL, "count": 2}])
        assert r.status_code == 201, r.text  # extras take no place when bought
        oid = r.json()["order"]
        sales.mark_paid(rsvc, oid, "card", "pi_1", amount=108900)
        code = codes(rsvc, oid)[0]["code"]
        r = redeem(c, PrivateKey(), code, FULL)
        assert r.status_code == 409 and r.json()["error"] == "sold_out"
        assert not sales.store(rsvc).invite(gifts._hash(code))["used_at"]  # still usable


def test_codes_of_a_test_order_admit_as_a_test(fair, keycast):
    rsvc, w, ada, _l, _t, _made = fair
    setup(rsvc, w, ada, quantity="1")
    sales.save_settings(rsvc, {"tickets": False})
    make_tester(rsvc)
    with TestClient(create_app(rsvc)) as c:
        r = order(c, PrivateKey(), ticket=FULL, email=TESTER, items=[{"ticket": FULL, "count": 1}])
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["test"] is True
        assert pay_card(c, got, 72600, "evt_t1", test=True).json()["result"] == "paid"
        (row,) = codes(rsvc, got["order"])
        assert row["env"] == "test"
        # the tester's own ticket and the friend's: no place taken (the one place is free)
        r = redeem(c, PrivateKey(), row["code"], FULL)
        assert r.status_code == 201, r.text
        assert r.json()["test"] is True
        gift = [a for a in admissions(w, FULL) if ["paid", "gift"] in a["tags"]]
        assert gift and ["test", "1"] in gift[0]["tags"]
        assert events.people(rsvc, events.load(rsvc, D)).taken(FULL) == 0


def test_unpaid_orders_end_and_make_no_codes(fair, keycast):
    rsvc, w, ada, live_odoo, _t, _made = fair
    setup(rsvc, w, ada)
    sales.save_settings(rsvc, BANK)
    with TestClient(create_app(rsvc)) as c:
        r = buy_with_gifts(c, PrivateKey(), pay="invoice")
        oid = r.json()["order"]
    past = sales.iso(sales.now() - dt.timedelta(minutes=1))
    sales.store(rsvc).update(oid, hold_until=past)
    assert sales.expire_holds(rsvc) == 1
    o = sales.store(rsvc).order(oid)
    assert o["state"] == "expired" and o["invoice"].get("credited")
    refunds = [
        m for m in live_odoo.records["account.move"].values() if m["move_type"] == "out_refund"
    ]
    assert len(refunds) == 1 and refunds[0]["amount_total"] == 847.0
    assert codes(rsvc, oid) == []


def test_reissuing_an_invoice_with_several_lines(fair, keycast):
    rsvc, w, ada, live_odoo, _t, _made = fair
    setup(rsvc, w, ada)
    sales.save_settings(rsvc, BANK)
    with TestClient(create_app(rsvc)) as c:
        r = buy_with_gifts(c, PrivateKey(), pay="invoice")
        oid = r.json()["order"]
    o = sales.store(rsvc).order(oid)
    old = o["invoice"]["move_id"]
    o = salesodoo.reissue(rsvc, o, by="Ada", expect=o["invoice"]["number"])
    new = live_odoo.records["account.move"][o["invoice"]["move_id"]]
    assert new["id"] != old and len(new["invoice_line_ids"]) == 3
    assert new["amount_total"] == 847.0
    assert o["total"]["gross"] == 84700 and "odoo_total" not in o["flags"]
    assert sales.computed_gross(o) == 84700


def test_an_order_of_one_line_is_unchanged(fair, keycast):
    rsvc, w, ada, live_odoo, _t, made = fair
    setup(rsvc, w, ada)
    with TestClient(create_app(rsvc)) as c:
        r = order(c, PrivateKey(), ticket=FULL)
        assert r.status_code == 201, r.text
        got = r.json()
        assert "items" not in got and got["total"]["gross"] == 363.0
        f = made[-1]["form"]
        assert "line_items[1][quantity]" not in f
        assert f["line_items[0][price_data][product_data][name]"] == "Two weeks · Garden day"
        pay_card(c, got, 36300, "evt_o1")
        o = sales.store(rsvc).order(got["order"])
        assert "lines" not in o and "extras" not in o
        assert sales.lines_of(o)[0]["count"] == 1 and sales.computed_gross(o) == 36300
        move = live_odoo.records["account.move"][o["invoice"]["move_id"]]
        assert len(move["invoice_line_ids"]) == 1
        line = move["invoice_line_ids"][0][2]
        assert (line["quantity"], line["price_unit"], line["discount"]) == (1, 363.0, 0.0)
        assert (
            "invites" not in call(c, PrivateKey(), f"/checkout/{got['order']}", method="GET").json()
        )


def test_the_console_shows_lines_and_codes(given, keycast):
    from belfry_onboarding import salesconsole, ticketsales

    rsvc, _w, _ada, oid, rows = given
    o = sales.store(rsvc).order(oid)
    out = salesconsole.gifts_html(rsvc, o)
    assert "+ 2 × Day pass (any day) to give away" in out and "€121.00" in out
    assert "Passes given: 0 of 3 used" in out and rows[0]["code"] in out
    # the template may say where the code goes; a ticket's own link never carries it
    url = "https://belfry.test/t?event={link}&ticket={id}&invite={invite}"
    assert ticketsales.clean_checkout_url(rsvc, url) == url
    w = ticketsales.find(rsvc, FULL)
    got = ticketsales.checkout_url(rsvc, w.ev, w.t, url)
    assert "invite" not in got and got.endswith("&ticket=" + FULL.replace(":", "%3A"))


# ── passes to give away only: items without a ticket of the buyer's own ───────────────────
def buy_gifts_only(c, key, items=ITEMS, email="gus@example.org", **more):
    body = {"name": "Gus Guest", "email": email, "items": items, **more}
    return call(c, key, "/checkout", body)


def test_passes_to_give_away_only_admit_nobody_and_take_no_place(fair, keycast):
    rsvc, w, ada, live_odoo, _t, made = fair
    setup(rsvc, w, ada, quantity="1")
    me = PrivateKey()
    mailer.SENT.clear()
    with TestClient(create_app(rsvc)) as c:
        r = buy_gifts_only(c, me)
        assert r.status_code == 201, r.text
        got = r.json()
        oid = got["order"]
        # 2 × 60.50 + 363.00: no line of the buyer's own
        assert got["total"]["gross"] == 484.0
        assert got["own"] is False and "ticket" not in got
        o = sales.store(rsvc).order(oid)
        assert o["own"] is False and o["extras"] == 3 and len(o["lines"]) == 2
        assert not any(x["own"] for x in o["lines"])
        assert o["ticket"] == FULL and o["event"] == D  # known by its first ticket named
        assert "to give away" in o["product_name"]
        # no place held while it waits: the only two-week place is still free
        ev = events.load(rsvc, D)
        from belfry_onboarding import ticketsales

        assert ticketsales.left_now(rsvc, ticketsales.find(rsvc, FULL)) == 1
        f = made[-1]["form"]
        assert [f[f"line_items[{i}][price_data][unit_amount]"] for i in range(2)] == [
            "12100",
            "36300",
        ]
        assert "line_items[2][price_data][unit_amount]" not in f
        # the same key, address and items again: the same order
        again = buy_gifts_only(c, me)
        assert again.status_code == 200 and again.json()["order"] == oid
        assert pay_card(c, got, 48400, "evt_go1").json()["result"] == "paid"
        o = sales.store(rsvc).order(oid)
        assert o["state"] == "active" and not o.get("ticket_pubkey") and not o.get("bunker_url")
        assert not o.get("partner_id")  # no account made for the buyer's browser key
        assert admissions(w, FULL) == [] and admissions(w, "day") == []
        assert events.people(rsvc, ev).taken(FULL) == 0
        move = live_odoo.records["account.move"][o["invoice"]["move_id"]]
        assert [x[2]["quantity"] for x in move["invoice_line_ids"]] == [2, 1]
        assert move["amount_total"] == 484.0
        rows = codes(rsvc, oid)
        assert [r["ticket"] for r in rows] == ["day", "day", FULL]
        inv = call(c, me, f"/checkout/{oid}", method="GET").json()["invites"]
        assert len(inv) == 3
        # the buyer is not a ticket holder: they may still buy their own ticket after
        r = order(c, me, ticket=FULL)
        assert r.status_code == 201, r.text
        # the place is still the one left: a gift used now finds none (the buyer's order holds it)
        r = redeem(c, PrivateKey(), rows[2]["code"], FULL)
        assert r.status_code == 409 and r.json()["error"] == "sold_out"
    text = "".join(m.get_body(("plain",)).get_content() for m in mailer.SENT)
    assert "Your passes to give away" in text and "your ticket" not in text
    assert all(i["url"] in text for i in inv)


def test_passes_to_give_away_only_for_someone_who_has_their_ticket(fair, keycast):
    rsvc, w, ada, _l, _t, _made = fair
    setup(rsvc, w, ada)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        r = order(c, me, ticket=FULL)
        assert r.status_code == 201, r.text
        assert pay_card(c, r.json(), 36300, "evt_h1").json()["result"] == "paid"
        assert len(admissions(w, FULL)) == 1
        # another ticket of the event with passes: already (one key, one ticket of an event)
        r = order(c, me, ticket=DAY1, items=[{"ticket": "day", "count": 1}])
        assert r.status_code == 409 and r.json()["error"] == "already"
        # without it: only the passes
        r = buy_gifts_only(c, me)
        assert r.status_code == 201, r.text
        assert pay_card(c, r.json(), 48400, "evt_h2").json()["result"] == "paid"
        assert len(admissions(w, FULL)) == 1  # nobody more admitted
        assert len(codes(rsvc, r.json()["order"])) == 3


def test_passes_to_give_away_only_never_look_up_a_grant(fair, keycast, monkeypatch):
    rsvc, w, ada, _l, _t, _made = fair
    setup(rsvc, w, ada)
    from belfry_onboarding import stays

    asked = []

    def grant(svc, key, pid, email=""):
        asked.append(pid)
        return "GRANTCODE"

    monkeypatch.setattr(stays, "own_grant", grant)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        # their own approved request covers their ticket: not together with extras
        r = buy_with_gifts(c, me)
        assert r.status_code == 422 and r.json()["error"] == "items_with_code"
        assert asked
        asked.clear()
        # resent without the ticket: bought at full price, no grant looked up
        r = buy_gifts_only(c, me)
        assert r.status_code == 201, r.text
        assert r.json()["total"]["gross"] == 484.0 and asked == []
        assert sales.store(rsvc).order(r.json()["order"])["code"] is None


def test_what_passes_to_give_away_only_refuse(fair, keycast, monkeypatch):
    rsvc, w, ada, _l, _t, _made = fair
    setup(rsvc, w, ada)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        r = buy_gifts_only(c, me, code=sales.make_codes(rsvc, 50)[0]["code"])
        assert r.status_code == 422 and r.json()["error"] == "items_with_code"
        r = buy_gifts_only(c, me, code="ABCD-EFGH")
        assert r.status_code == 404 and r.json()["error"] == "unknown_code"
        r = buy_gifts_only(c, me, offer="f_123")
        assert r.status_code == 422 and r.json()["error"] == "items_with_code"
        r = buy_gifts_only(c, me, items="day")
        assert r.status_code == 422 and r.json()["error"] == "invalid"
        sales.save_settings(rsvc, {"tickets": False})
        r = buy_gifts_only(c, me)
        assert r.status_code == 409 and r.json()["error"] == "tickets_off"
    # tickets of two events in one order
    from types import SimpleNamespace

    from belfry_onboarding import ticketsales

    def find(svc, d):
        return SimpleNamespace(ev=SimpleNamespace(d=d.split(":")[0], title=""), t=None)

    monkeypatch.setattr(ticketsales, "find", find)
    monkeypatch.setattr(ticketsales, "name", lambda w: "x")
    items = [{"ticket": "e1:a", "count": 1}, {"ticket": "e2:b", "count": 1}]
    with pytest.raises(ApiError) as e:
        gifts.parse(rsvc, {"items": items}, None)
    assert e.value.status == 422 and e.value.error == "items_event"
    one = [{"ticket": "e1:a", "count": 1}, {"ticket": "e1:b", "count": 2}]
    assert len(gifts.parse(rsvc, {"items": one}, None)) == 2


# ── on the account (GET /site/me) ───────────────────────────────────────────────────────────
def _site_session(c, email, name):
    from .test_site_sessions import guest

    return guest(c, email, name)


def test_a_buyer_sees_their_links_on_every_device(site, keycast):
    rsvc, w, ada = site
    setup(rsvc, w, ada)
    with TestClient(create_app(rsvc)) as c:
        kim = _site_session(c, "kim@example.org", "Kim Cook")
        eve = _site_session(c, "eve@example.org", "Eve Else")
        assert call(c, kim, "/site/me", method="GET").json()["gifts"] == []
        got = buy_with_gifts(c, kim, email="kim@example.org").json()
        # nothing before the money
        assert call(c, kim, "/site/me", method="GET").json()["gifts"] == []
        assert pay_card(c, got, 84700, "evt_a1").json()["result"] == "paid"
        # another browser of hers, that never saw the order
        phone = _site_session(c, "kim@example.org", "Kim Cook")
        [mine] = call(c, phone, "/site/me", method="GET").json()["gifts"]
        asked = call(c, kim, f"/checkout/{got['order']}", method="GET").json()["invites"]
        plain_ = [{k: v for k, v in i.items() if k != "ticket_title"} for i in mine["invites"]]
        assert plain_ == asked
        assert [i["ticket_title"] for i in mine["invites"]] == [
            "Day pass (any day)",
            "Day pass (any day)",
            "Two weeks · Garden day",
        ]
        assert set(mine) == {"order", "created", "event_link", "event_title", "test", "invites"}
        assert (mine["order"], mine["event_link"], mine["event_title"], mine["test"]) == (
            got["order"],
            D,
            "Garden day",
            False,
        )
        # nobody else's: not another account's, nor what a stranger ordered with her address
        assert call(c, eve, "/site/me", method="GET").json()["gifts"] == []
        body = {"name": "Eve", "email": "kim@example.org", "pay": "card", "items": ITEMS}
        only = call(c, PrivateKey(), "/checkout", body)
        assert only.status_code == 201, only.text
        assert pay_card(c, only.json(), 48400, "evt_a2").json()["result"] == "paid"
        assert len(call(c, phone, "/site/me", method="GET").json()["gifts"]) == 1
        # a used link says so
        code = mine["invites"][2]["code"]
        assert redeem(c, PrivateKey(), code, FULL, email="lee@example.org").status_code == 201
        [mine] = call(c, phone, "/site/me", method="GET").json()["gifts"]
        assert [i["used"] for i in mine["invites"]] == [False, False, True]


def test_a_test_orders_links_are_on_the_testers_account_only(site, keycast):
    rsvc, w, ada = site
    setup(rsvc, w, ada)
    make_tester(rsvc)
    with TestClient(create_app(rsvc)) as c:
        kim = _site_session(c, "kim@example.org", "Kim Cook")
        tess = _site_session(c, TESTER, "Tess")
        got = order(c, PrivateKey(), ticket=FULL, email=TESTER, items=ITEMS[1:]).json()
        assert got["test"] is True
        assert pay_card(c, got, 72600, "evt_a3", test=True).json()["result"] == "paid"
        [mine] = call(c, tess, "/site/me", method="GET").json()["gifts"]
        assert mine["test"] is True and mine["order"] == got["order"]
        assert call(c, kim, "/site/me", method="GET").json()["gifts"] == []


def test_the_event_answer_carries_the_buyers_links(fair, keycast):
    """EV-120: the chat finds the links again on any device of the buyer's account."""
    rsvc, w, ada, *_ = fair
    setup(rsvc, w, ada)
    ben, _ = person(rsvc, "ben@example.org", "Ben")
    eve, _ = person(rsvc, "eve@example.org", "Eve")

    def me(c, key):
        return call(c, key, f"/events/{D}", method="GET").json()["me"]

    with TestClient(create_app(rsvc)) as c:
        got = buy_with_gifts(
            c, ben, items=[{"ticket": FULL, "count": 2}], email="ben@example.org"
        ).json()
        assert "gifts" not in me(c, ben)  # nothing before the money
        assert pay_card(c, got, 108900, "evt_e1").json()["result"] == "paid"
        [mine] = me(c, ben)["gifts"]
        assert mine["order"] == got["order"] and len(mine["invites"]) == 2
        asked = call(c, ben, f"/checkout/{got['order']}", method="GET").json()["invites"]
        assert [i["url"] for i in mine["invites"]] == [i["url"] for i in asked]
        # nobody else's, a host's included, and nothing without a viewer
        assert "gifts" not in me(c, eve) and "gifts" not in me(c, ada)
        assert mine["invites"][0]["code"] not in c.get(f"/api/v1/events/{D}").text
