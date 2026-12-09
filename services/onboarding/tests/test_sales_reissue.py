"""Reissuing an invoice (salesodoo.reissue, docs/sales.md §14): a credit note and a corrected
invoice in Odoo, the buyer mailed both only after an admin saw an example, the console's
buttons. The production case: a person's invoice charged VAT twice (73.21 for 60.50 paid)."""

# ruff: noqa: F811
from __future__ import annotations

import copy

import httpx
import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import mailer, sales, salesmail, salesodoo
from belfry_onboarding.app import create_app

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import buy, shop  # noqa: F401 — fixtures
from .test_sales_console import H, admin, post, signed_in  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_testers import TESTER, envs, make_tester  # noqa: F401 — fixtures

BUYER = "bea@example.org"
ADMIN = "admin@belfry.test"


@pytest.fixture
def day(seller, keycast):
    """A day pass of 60.50 with VAT in it, and both tax picks on the tax Odoo adds on top
    (what the belfry had in production)."""
    rsvc, fake, _v = seller
    sales.save_product(
        rsvc,
        {
            "id": "day-2027",
            "name": "Day pass",
            "tier": "participant",
            "prices": [{"amount": 60.5}],
            "vat_rate": 21,
        },
    )
    sales.save_settings(
        rsvc,
        {
            "odoo_products": {"village-2027": 1, "day-2027": 1},
            "tax_included": 11,
            "card_journal": None,
            "manual_journal": None,
        },
    )
    return rsvc, fake


@pytest.fixture
def sent(day, monkeypatch):
    """A mail provider that takes every mail: what left, as (message, recipients)."""
    rsvc = day[0]
    rsvc.settings.smtp_host = "smtp.test"
    out: list[tuple] = []
    monkeypatch.setattr(mailer.Mailer, "_smtp", lambda self, msg, rcpts: out.append((msg, rcpts)))
    return out


def wrong(rsvc, fake, c, email=BUYER, how="card", pay="card", **more) -> str:
    """An order whose invoice was made as before the fix: the line carries the price with VAT
    in it and Odoo adds the VAT on top (the old code never asked whether the tax is included;
    here the tax says it is while Odoo computes on top)."""
    fake.records["account.tax"][11]["price_include"] = True
    try:
        r = buy(c, PrivateKey(), product="day-2027", email=email, pay=pay, **more)
        assert r.status_code == 201, r.text
        oid = r.json()["order"]
        if how:
            sales.mark_paid(rsvc, oid, how, "pi_1", amount=6050 if how == "card" else None)
    finally:
        fake.records["account.tax"][11]["price_include"] = False
    return oid


def order(rsvc, oid):
    return sales.store(rsvc).order(oid)


def moves(fake, kind="out_invoice"):
    return [
        m
        for m in fake.records["account.move"].values()
        if m["move_type"] == kind and m["state"] != "cancel"
    ]


def passes(rsvc, oid):
    rows = rsvc.odoo.search_read("belfry.pass", [["sale_order", "=", oid]], ["state"])
    return [p["state"] for p in rows]


def refused(fn) -> str:
    with pytest.raises(sales.Refused) as exc:
        fn()
    return exc.value.code


def body(msg) -> str:
    return msg.get_body(("plain",)).get_content()


def pdfs(msg) -> list[str]:
    return sorted(a.get_filename() for a in msg.iter_attachments())


# ── Odoo ────────────────────────────────────────────────────────────────────────────────────
def test_the_invoice_that_charged_vat_twice_is_credited_and_made_again(day, sent):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c)
    o = order(rsvc, oid)
    old = fake.records["account.move"][o["invoice"]["move_id"]]
    # what production had: 60.50 paid, an invoice of 73.21
    assert o["state"] == "active" and o["total"]["gross"] == 6050
    assert old["amount_total"] == 73.21 and "odoo_total" in o["flags"]
    assert "payment_not_booked" in o["flags"]  # no journal picked
    del sent[:]
    o = salesodoo.reissue(rsvc, o, by="Ada Admin", expect=o["invoice"]["number"])
    # the old invoice is closed by its credit note, in full
    (credit,) = moves(fake, "out_refund")
    assert credit["state"] == "posted" and credit["reversed_entry_id"] == old["id"]
    assert credit["amount_total"] == 73.21 and "Replaced by a corrected invoice" in credit["ref"]
    assert old["payment_state"] == "reversed" and old["amount_residual"] == 0
    assert credit["amount_residual"] == 0
    # the new one, by today's code: 50.00 + 10.50
    new = fake.records["account.move"][o["invoice"]["move_id"]]
    assert new["id"] != old["id"] and new["state"] == "posted"
    assert new["ref"] == f"Belfry {oid}-2" and new["partner_id"] == old["partner_id"]
    assert new["invoice_line_ids"][0][2]["price_unit"] == 50.0
    assert (new["amount_untaxed"], new["amount_tax"], new["amount_total"]) == (50.0, 10.5, 60.5)
    # the order points to it and keeps what happened
    assert o["invoice"]["number"] == new["name"] and o["invoice_round"] == 2
    assert o["history"][-1]["number"] == old["name"] and o["history"][-1]["credited"]
    (rec,) = o["reissued"]
    assert (rec["old_number"], rec["credit_number"], rec["new_number"]) == (
        old["name"],
        credit["name"],
        new["name"],
    )
    assert rec["by"] == "Ada Admin" and rec["at"] and o["reissue"] is None
    assert "odoo_total" not in o["flags"] and o["total"]["gross"] == 6050
    # no journal: the payment is still for the admins to book, on the new invoice
    assert "payment_not_booked" in o["flags"] and new["payment_state"] == "not_paid"
    assert o["step"] == "done" and not o["payment_due"]
    # nobody was mailed, and the credit note closes no pass
    assert sent == []
    sales.tick(rsvc, force=True)
    assert order(rsvc, oid)["state"] == "active" and passes(rsvc, oid) == ["active"]
    assert sent == []
    # a repeat makes nothing; the form of the old invoice (a second click) is refused
    salesodoo.reissue(rsvc, o)
    assert refused(lambda: salesodoo.reissue(rsvc, o, expect=old["name"])) == "changed"
    assert len(moves(fake, "out_refund")) == 1 and len(moves(fake)) == 2
    assert len(order(rsvc, oid)["reissued"]) == 1


def test_a_reissue_that_stops_anywhere_is_continued_and_makes_nothing_twice(day):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c)
    sales.save_settings(rsvc, {"card_journal": 7})  # so the payment's step is in it too
    before, records = order(rsvc, oid), copy.deepcopy(fake.records)
    stopped = 0
    for k in range(1, 60):
        sales.store(rsvc).put_order(copy.deepcopy(before))
        fake.records = copy.deepcopy(records)
        fake.fail_at = len(fake.calls) + k
        try:
            salesodoo.reissue(rsvc, before, by="Ada", expect=before["invoice"]["number"])
        except httpx.ConnectError:
            stopped += 1
        if fake.fail_at is not None:
            break  # the whole of it took fewer calls than k: every step was tried
        # Odoo is back; the tick in between closes no pass and makes no second invoice
        sales.tick(rsvc, force=True)
        assert passes(rsvc, oid) == ["active"], k
        salesodoo.reissue(rsvc, before)
        sales.tick(rsvc, force=True)
        o = order(rsvc, oid)
        assert len(moves(fake, "out_refund")) == 1 and len(moves(fake)) == 2, k
        assert len(o["reissued"]) == 1 and o["reissue"] is None, k
        old = fake.records["account.move"][before["invoice"]["move_id"]]
        new = fake.records["account.move"][o["invoice"]["move_id"]]
        assert old["payment_state"] == "reversed" and new["amount_total"] == 60.5, k
        assert new["ref"] == f"Belfry {oid}-2" and o["reissued"][0]["new_number"] == new["name"]
        assert new["payment_state"] == "paid" and new["paid_journal"] == 7, k
        assert o["step"] == "done" and "paid_twice" not in o["flags"], k
        assert o["state"] == "active" and passes(rsvc, oid) == ["active"], k
    fake.fail_at = None
    assert stopped >= 10  # it did stop between the steps


def test_an_invoice_with_a_payment_on_it_in_odoo_is_never_guessed(day):
    rsvc, fake = day
    sales.save_settings(rsvc, {"card_journal": 7})
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c)  # the 60.50 was booked on the 73.21 invoice: partly paid
        other = wrong(rsvc, fake, c, email="cy@example.org")
    o = order(rsvc, oid)
    old = fake.records["account.move"][o["invoice"]["move_id"]]
    assert old["payment_state"] == "partial" and old["amount_residual"] == 12.71
    assert refused(lambda: salesodoo.reissue(rsvc, o)) == "paid"
    # paid in full (a transfer reconciled in Odoo): the same
    o2 = order(rsvc, other)
    fake.records["account.move"][o2["invoice"]["move_id"]].update(
        payment_state="paid", amount_residual=0.0
    )
    assert refused(lambda: salesodoo.reissue(rsvc, o2)) == "paid"
    for x in (oid, other):
        assert order(rsvc, x).get("reissue") is None and not order(rsvc, x).get("reissued")
        assert order(rsvc, x)["invoice"]["number"]
    assert moves(fake, "out_refund") == [] and len(moves(fake)) == 2


def test_the_payment_goes_on_the_new_invoice_when_a_journal_is_picked(day):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        card = wrong(rsvc, fake, c)
        hand = wrong(rsvc, fake, c, email="cy@example.org", how="hand")
        none = wrong(rsvc, fake, c, email="di@example.org")
    sales.save_settings(rsvc, {"card_journal": 7, "manual_journal": 8})
    for oid, journal in ((card, 7), (hand, 8)):
        o = salesodoo.reissue(rsvc, order(rsvc, oid))
        new = fake.records["account.move"][o["invoice"]["move_id"]]
        assert new["payment_state"] == "paid" and new["paid_journal"] == journal
        assert new["amount_residual"] == 0 and "payment_not_booked" not in o["flags"]
        assert o["step"] == "done" and not o["payment_due"]
    # the card's payment says what Stripe took and the new invoice's number
    reg = list(fake.records["account.payment.register"].values())[0]
    assert reg["journal_id"] == 7 and order(rsvc, card)["invoice"]["number"] in reg["communication"]
    # no journal: nothing booked, flagged for the admins
    sales.save_settings(rsvc, {"card_journal": None})
    o = salesodoo.reissue(rsvc, order(rsvc, none))
    new = fake.records["account.move"][o["invoice"]["move_id"]]
    assert new["payment_state"] == "not_paid" and "payment_not_booked" in o["flags"]
    assert len(fake.records["account.payment.register"]) == 2


def test_a_credit_note_odoo_left_open_is_reconciled_or_the_reissue_waits(day):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c)
        other = wrong(rsvc, fake, c, email="cy@example.org")
    fake.no_auto_reconcile = True
    # Odoo did not close them when the credit note was posted: their lines are reconciled
    o = salesodoo.reissue(rsvc, order(rsvc, oid))
    old = fake.records["account.move"][o["reissued"][0]["old_move_id"]]
    assert old["payment_state"] == "reversed" and ("account.move.line", "reconcile") in fake.calls
    # Odoo refuses that too: stopped with the credit note made and no new invoice yet
    fake.refuse_reconcile = True
    o2 = order(rsvc, other)
    assert refused(lambda: salesodoo.reissue(rsvc, o2)) == "not_reconciled"
    o2 = order(rsvc, other)
    assert o2["reissue"]["step"] == "credit" and o2["invoice"]["number"]
    assert len(moves(fake, "out_refund")) == 2 and len(moves(fake)) == 3
    sales.tick(rsvc, force=True)
    assert passes(rsvc, other) == ["active"]
    # an admin reconciles them in Odoo; the next run goes on with the same credit note
    old2 = fake.records["account.move"][o2["invoice"]["move_id"]]
    credit2 = next(m for m in moves(fake, "out_refund") if m["reversed_entry_id"] == old2["id"])
    fake._reconcile(old2, credit2)
    o2 = salesodoo.reissue(rsvc, o2)
    assert o2["reissued"][0]["credit_number"] == credit2["name"] and o2["reissue"] is None
    assert len(moves(fake, "out_refund")) == 2 and len(moves(fake)) == 4


def test_what_is_never_reissued(day, sent):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        # an order that is not invoiced yet (a card order waiting for its payment)
        r = buy(c, PrivateKey(), product="day-2027", email=BUYER, pay="card")
        waiting = order(rsvc, r.json()["order"])
        assert refused(lambda: salesodoo.reissue(rsvc, waiting)) in ("state", "no_invoice")
        oid = wrong(rsvc, fake, c, email="cy@example.org")
        ended = wrong(rsvc, fake, c, email="di@example.org", how="", pay="invoice")
        credited = wrong(rsvc, fake, c, email="ed@example.org")
        draft = wrong(rsvc, fake, c, email="fay@example.org")
    o = order(rsvc, oid)
    assert refused(lambda: salesodoo.reissue(rsvc, o, why="because")) == "why"
    # an order whose books are not in Odoo
    sales.store(rsvc).update(oid, books="none")
    assert refused(lambda: salesodoo.reissue(rsvc, o)) == "no_books"
    assert not salesodoo.can_reissue(order(rsvc, oid))
    sales.store(rsvc).update(oid, books="odoo")
    # an order that ended
    sales.cancel(rsvc, ended, "test")
    assert refused(lambda: salesodoo.reissue(rsvc, order(rsvc, ended))) == "state"
    # an invoice someone credited in Odoo, and one put back to draft there
    o = order(rsvc, credited)
    fake.records["account.move"][o["invoice"]["move_id"]]["payment_state"] = "reversed"
    assert refused(lambda: salesodoo.reissue(rsvc, o)) == "credited"
    o = order(rsvc, draft)
    fake.records["account.move"][o["invoice"]["move_id"]]["state"] = "draft"
    assert refused(lambda: salesodoo.reissue(rsvc, o)) == "not_posted"
    # Odoo refusing (4xx) is a refusal too, Odoo down is not
    fake.records["account.move"][o["invoice"]["move_id"]]["state"] = "posted"
    fake.refuse = True
    with pytest.raises(sales.Refused):
        salesodoo.reissue(rsvc, o)
    fake.refuse, fake.down = False, True
    with pytest.raises(httpx.ConnectError):
        salesodoo.reissue(rsvc, o)
    fake.down = False
    assert order(rsvc, draft).get("reissue") is None
    assert len(moves(fake, "out_refund")) == 1  # only the cancelled order's own
    # nothing to mail for an order that was not reissued
    assert refused(lambda: salesmail.reissue_notify(rsvc, oid, "buyer")) == "none"
    assert refused(lambda: salesmail.reissue_notify(rsvc, oid, f"admin:{ADMIN}")) == "none"


# ── the mails ───────────────────────────────────────────────────────────────────────────────
def test_an_example_goes_to_the_admin_and_the_buyer_only_when_asked(day, sent):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c)
    del sent[:]
    o = salesodoo.reissue(rsvc, order(rsvc, oid), by="Ada")
    rec = o["reissued"][0]
    moves_before = len(fake.records["account.move"])
    # the buyer can't be mailed before an example of this very mail was sent
    assert refused(lambda: salesodoo.reissue(rsvc, o, notify="buyer")) == "no_example"
    assert sent == []
    o = salesodoo.reissue(rsvc, o, notify=f"admin:{ADMIN}", by="Ada")
    ((msg, rcpts),) = sent
    assert rcpts == [ADMIN] and msg["To"] == ADMIN
    assert msg["Subject"] == "[Example] Corrected invoice: Day pass"  # no invoice number
    text = body(msg)
    assert (
        f'Your invoice {rec["old_number"]} for "Day pass" charged VAT twice by our mistake. '
        f"Attached: the credit note {rec['credit_number']} that cancels it, and the correct "
        f"invoice {rec['new_number']} for your records. No action needed. It's already paid."
    ) in " ".join(text.split())
    assert pdfs(msg) == sorted(
        [
            f"Credit note {rec['credit_number'].replace('/', '-')}.pdf",
            f"Invoice {rec['new_number'].replace('/', '-')}.pdf",
        ]
    )
    assert "looking forward" not in text  # no closing line unless the community set one
    assert all(a.get_content().startswith(b"%PDF") for a in msg.iter_attachments())
    rec = order(rsvc, oid)["reissued"][0]
    assert rec["example_sent"] and not rec.get("buyer_sent")
    assert BUYER not in str(rec) and ADMIN not in str(order(rsvc, oid))  # no address kept
    # a second example: another mail, still only to the admin; with the community's closing line
    sales.save_settings(rsvc, {"mail_closing": "See you at the  village!"})
    salesmail.reissue_notify(rsvc, oid, f"admin:{ADMIN}", "Ada")
    assert len(sent) == 2 and sent[1][1] == [ADMIN]
    assert "See you at the village!" in " ".join(body(sent[1][0]).split())
    sales.save_settings(rsvc, {"mail_closing": ""})
    sales.tick(rsvc, force=True)
    assert len(sent) == 2
    # the buyer, in a step of its own: the same mail without the mark, once
    salesodoo.reissue(rsvc, o, notify="buyer", by="Ada")
    assert len(sent) == 3
    msg, rcpts = sent[2]
    assert rcpts == [BUYER] and msg["Subject"] == "Corrected invoice: Day pass"
    assert body(msg) == text and pdfs(msg) == pdfs(sent[0][0])
    rec = order(rsvc, oid)["reissued"][0]
    assert rec["buyer_sent"] and rec["buyer_by"] == "Ada"
    assert refused(lambda: salesmail.reissue_notify(rsvc, oid, "buyer", "Ada")) == "already"
    sales.tick(rsvc, force=True)
    assert len(sent) == 3
    # none of it redid anything in Odoo
    assert len(fake.records["account.move"]) == moves_before
    assert len(order(rsvc, oid)["reissued"]) == 1


def test_the_mail_waits_for_both_pdfs(day, sent):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c)
    del sent[:]
    o = salesodoo.reissue(rsvc, order(rsvc, oid))
    rec = o["reissued"][0]
    fake.no_pdf_for = {rec["credit_move_id"]}  # Odoo has no PDF of the credit note yet
    salesmail.reissue_notify(rsvc, oid, f"admin:{ADMIN}")
    assert sent == [] and not order(rsvc, oid)["reissued"][0].get("example_sent")
    assert refused(lambda: salesmail.reissue_notify(rsvc, oid, "buyer")) == "no_example"
    sales.tick(rsvc, force=True)
    assert sent == []
    fake.no_pdf_for = set()
    sales.tick(rsvc, force=True)
    ((msg, rcpts),) = sent
    assert rcpts == [ADMIN] and len(pdfs(msg)) == 2
    assert order(rsvc, oid)["reissued"][0]["example_sent"]


def test_an_unpaid_order_follows_the_new_invoice_and_is_told_what_is_due(day, sent):
    rsvc, fake = day
    with TestClient(create_app(rsvc)) as c:
        oid = wrong(rsvc, fake, c, how="", pay="invoice")
    o = order(rsvc, oid)
    # the order had followed the wrong invoice
    assert o["state"] == "invoiced" and o["total"]["gross"] == 7321 and "odoo_total" in o["flags"]
    del sent[:]
    o = salesodoo.reissue(rsvc, o, notify=f"admin:{ADMIN}")
    assert o["state"] == "invoiced" and "odoo_total" not in o["flags"]
    assert o["total"] == {"net": 5000, "vat": 1050, "gross": 6050, "percent_off": 0}
    new = fake.records["account.move"][o["invoice"]["move_id"]]
    assert new["payment_state"] == "not_paid" and not fake.records.get("account.payment.register")
    text = " ".join(body(sent[0][0]).split())
    assert "charged VAT twice by our mistake. Attached:" in text and "To pay: €60.50." in text
    assert "you paid" not in text and "Nothing to pay" not in text
    assert o["invoice"]["communication"] in text and f"/pay/{oid}" in text
    # the transfer for the new invoice opens the pass
    new["payment_state"] = "paid"
    sales.tick(rsvc, force=True)
    assert order(rsvc, oid)["state"] == "active" and passes(rsvc, oid) == ["active"]


def test_an_organisations_invoice(day, sent):
    rsvc, fake = day
    billing = {
        "kind": "organisation",
        "name": "Acme",
        "vat": "BE 0123.456.789",
        "street": "Rue 1",
        "zip": "1000",
        "city": "Brussels",
        "country": "BE",
        "invoice_email": "books@acme.test",
    }
    with TestClient(create_app(rsvc)) as c:
        r = buy(c, PrivateKey(), product="day-2027", email=BUYER, pay="invoice", billing=billing)
        assert r.status_code == 201, r.text
    oid = r.json()["order"]
    o = order(rsvc, oid)
    assert o["total"]["gross"] == 7321  # 60.50 + VAT on top: right for an organisation
    partners = len(fake.records["res.partner"])
    del sent[:]
    o = salesodoo.reissue(rsvc, o, why="mistake")
    old = fake.records["account.move"][o["reissued"][0]["old_move_id"]]
    new = fake.records["account.move"][o["invoice"]["move_id"]]
    assert old["payment_state"] == "reversed" and new["amount_total"] == 73.21
    assert new["partner_id"] == old["partner_id"] and len(fake.records["res.partner"]) == partners
    assert new["invoice_line_ids"][0][2]["tax_ids"] == [[6, 0, [11]]]
    assert o["total"]["gross"] == 7321 and o["state"] == "invoiced"
    salesmail.reissue_notify(rsvc, oid, f"admin:{ADMIN}")
    salesmail.reissue_notify(rsvc, oid, "buyer")
    assert [r for _m, r in sent] == [[ADMIN], ["books@acme.test"]]  # where its invoices go
    text = " ".join(body(sent[1][0]).split())
    assert f'Your invoice {old["name"]} for "Day pass" had a mistake. Attached:' in text
    assert "To pay: €73.21." in text and "VAT twice" not in text


def test_a_test_order_is_reissued_in_the_test_odoo(envs, keycast, monkeypatch):
    rsvc, live_odoo, test_odoo, _made = envs
    rsvc.settings.smtp_host = "smtp.test"
    sent: list[tuple] = []
    monkeypatch.setattr(mailer.Mailer, "_smtp", lambda self, msg, rcpts: sent.append((msg, rcpts)))
    tess, _pid = make_tester(rsvc)
    with TestClient(create_app(rsvc)) as c:
        r = buy(c, tess, email=TESTER, pay="invoice")
        assert r.status_code == 201 and r.json()["test"] is True, r.text
    oid = r.json()["order"]
    live_before = copy.deepcopy(live_odoo.records)
    del sent[:]
    o = salesodoo.reissue(rsvc, order(rsvc, oid), notify=f"admin:{ADMIN}")
    assert len(moves(test_odoo, "out_refund")) == 1 and len(moves(test_odoo)) == 2
    new = test_odoo.records["account.move"][o["invoice"]["move_id"]]
    assert new["ref"] == f"Belfry {oid}-2" and new["amount_total"] == 200.0
    assert live_odoo.records == live_before  # production's Odoo never touched
    ((msg, rcpts),) = sent
    assert rcpts == [ADMIN] and len(pdfs(msg)) == 2
    assert msg["Subject"].startswith("[TEST] [Example] Corrected invoice: ")


# ── the console ─────────────────────────────────────────────────────────────────────────────
def test_the_console_reissues_then_an_example_then_the_buyer(admin, day, sent):
    rsvc, ada_id = admin
    fake = day[1]
    _bob, bob_id = person(rsvc, "bob@example.org", "Bob")
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        oid = wrong(rsvc, fake, c)
        old = order(rsvc, oid)["invoice"]["number"]
        del sent[:]
        # a member who is no admin, nobody signed in, an admin's form without the csrf: nothing
        signed_in(c, rsvc, bob_id)
        assert post(c, "/sales/reissue", id=oid, do="run", number=old).status_code == 303
        c.cookies.clear()
        post(c, "/sales/reissue", id=oid, do="run", number=old)
        signed_in(c, rsvc, ada_id)
        c.post("/sales/reissue", data={"id": oid, "do": "run", "number": old}, headers=H)
        c.post("/sales/reissue", data={"csrf": "x" * 16, "id": oid, "do": "run"}, headers=H)
        assert not order(rsvc, oid).get("reissued") and moves(fake, "out_refund") == []
        # the row offers it, and says what it will do
        t = c.get("/sales", headers=H).text
        assert "Reissue invoice…" in t and "No mail is sent yet" in t
        assert f'name="number" value="{old}"' in t and "Send me an example" not in t
        r = post(c, "/sales/reissue", id=oid, do="run", number=old, why="vat_twice")
        assert r.status_code == 303 and "msg=" not in r.headers["location"]
        rec = order(rsvc, oid)["reissued"][0]
        assert rec["by"] == "Ada Admin" and sent == []
        t = c.get("/sales", headers=H).text
        assert "Nobody was mailed" in t  # the fixed message
        assert f"replaces {old} → credit note {rec['credit_number']} → {rec['new_number']}" in t
        assert "Send me an example" in t and "Reissue invoice…" not in t
        assert 'value="buyer" disabled' in t and "Send yourself an example first." in t
        # the same form sent twice makes nothing more
        post(c, "/sales/reissue", id=oid, do="run", number=old, why="vat_twice")
        assert "was reissued already" in c.get("/sales", headers=H).text
        assert len(moves(fake, "out_refund")) == 1 and len(moves(fake)) == 2
        # the buyer is refused until an example left, whatever the page's button says
        post(c, "/sales/reissue", id=oid, do="buyer")
        assert "Send yourself an example of this order" in c.get("/sales", headers=H).text
        assert sent == []
        # no admin, no example either
        signed_in(c, rsvc, bob_id)
        post(c, "/sales/reissue", id=oid, do="example")
        post(c, "/sales/reissue", id=oid, do="buyer")
        assert sent == []
        signed_in(c, rsvc, ada_id)
        post(c, "/sales/reissue", id=oid, do="example")
        ((msg, rcpts),) = sent
        assert rcpts == [ADMIN] and msg["Subject"].startswith("[Example] Corrected invoice")
        t = c.get("/sales", headers=H).text
        assert "on its way to your own address" in t and "example sent " in t
        assert 'value="buyer" disabled' not in t and 'value="buyer"' in t
        post(c, "/sales/reissue", id=oid, do="buyer")
        assert len(sent) == 2 and sent[1][1] == [BUYER]
        t = c.get("/sales", headers=H).text
        assert "on its way to the buyer" in t and "sent to the buyer " in t
        assert 'value="buyer"' not in t
        post(c, "/sales/reissue", id=oid, do="buyer")
        assert "The buyer was mailed already." in c.get("/sales", headers=H).text
        assert len(sent) == 2
        # nothing on the page comes from the URL
        t = c.get("/sales?msg=<b>x</b>&err=reissued", headers=H).text
        assert "<b>x</b>" not in t and "Nobody was mailed" not in t


def test_the_console_says_why_odoo_stopped_it_and_continues(admin, day, sent):
    rsvc, ada_id = admin
    fake = day[1]
    sales.save_settings(rsvc, {"card_journal": 7})
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        paid = wrong(rsvc, fake, c)  # its payment is on the wrong invoice
        sales.save_settings(rsvc, {"card_journal": None})
        oid = wrong(rsvc, fake, c, email="cy@example.org")
        signed_in(c, rsvc, ada_id)
        del sent[:]
        post(c, "/sales/reissue", id=paid, do="run")
        assert "Odoo has a payment on that invoice" in c.get("/sales", headers=H).text
        assert not order(rsvc, paid).get("reissued")
        # Odoo stops answering after the credit note: the row says where it is, and continues
        number = order(rsvc, oid)["invoice"]["number"]
        fake.fail_at = len(fake.calls) + 11  # the search for the new invoice
        post(c, "/sales/reissue", id=oid, do="run", number=number)
        assert fake.fail_at is None
        o = order(rsvc, oid)
        assert o["reissue"]["step"] == "invoice" and not o.get("reissued")
        t = c.get("/sales", headers=H).text
        assert "Odoo did not answer" in t and "Continue the reissue" in t
        assert f"Being reissued: {number} → credit note {o['reissue']['credit']['number']}" in t
        post(c, "/sales/reissue", id=oid, do="run")
        o = order(rsvc, oid)
        assert o["reissue"] is None and len(o["reissued"]) == 1
        assert len(moves(fake, "out_refund")) == 1
        # an order that does not exist, or a step that does not
        assert post(c, "/sales/reissue", id="o_" + "z" * 16, do="run").status_code == 303
        assert post(c, "/sales/reissue", id=oid, do="everything").status_code == 303
        assert len(order(rsvc, oid)["reissued"]) == 1 and sent == []
