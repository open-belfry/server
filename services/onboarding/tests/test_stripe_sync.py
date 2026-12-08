"""Stripe's money as bank statement lines of one Odoo journal (stripesync.py; the console's
Plugins → Stripe → Odoo sync): a preview first, nothing made twice, a late refund, a chunk Odoo
refuses, a key without rights, the lock date, another Stripe account, contacts, one journal,
the rhythm, and no personal data outside Odoo."""

# ruff: noqa: F811
from __future__ import annotations

import json
import logging
import re
import urllib.parse

import httpx
import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import mailer, sales, salesodoo, stripesync
from belfry_onboarding.app import create_app
from belfry_onboarding.clients.odoo import OdooError

from .fakes import FakeSellerOdoo
from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import buy, shop  # noqa: F401 — fixtures
from .test_sales_console import CSRF, H, admin, post, signed_in  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures

LINE = "account.bank.statement.line"
DAY = 86400
T0 = 1793491200  # 2026-11-01 00:00 UTC
SECRET_MAIL = "lina.moreau@example.org"


class SyncOdoo(FakeSellerOdoo):
    """The seller's Odoo with bank journals and statement lines. It takes a second line with the
    same import id, as an Odoo without that constraint would. ``refuse_ids``: import ids Odoo
    refuses (422), which also fails the chunk they are in."""

    def __init__(self) -> None:
        super().__init__()
        self.records["res.company"][1].update(
            currency_id=[1, "EUR"], fiscalyear_lock_date=False, hard_lock_date=False
        )
        self.add("account.journal", name="Bank", code="BNK1", type="bank", company_id=[1, "XL"])
        self.add("account.journal", name="Sales", code="INV", type="sale", company_id=[1, "XL"])
        self.refuse_ids: set[str] = set()
        self.refuse_all = False  # Odoo refuses every line (422)
        self.on_create = None  # called once, while lines are being made
        self.down_at_create = 0  # the Nth creation of lines fails once as a network error
        self.creates = 0

    def search_read(self, model, domain, fields, limit=None):
        """``=ilike`` as Odoo's: ``%`` and ``_`` are wildcards unless escaped with a backslash."""
        likes = [d for d in domain if d[1] == "=ilike"]
        if model != "res.partner" or not likes:
            return super().search_read(model, domain, fields, limit)
        self._fail(model, "search_read")
        out = []
        for r in self.records.get(model, {}).values():
            for field, _op, pattern in likes:
                rx = re.sub(
                    r"\\(.)|(%)|(_)|(.)",
                    lambda m: (
                        re.escape(m[1] or m[4]) if (m[1] or m[4]) else (".*" if m[2] else ".")
                    ),
                    pattern,
                    flags=re.S,
                )
                if re.fullmatch(rx, str(r.get(field) or ""), flags=re.I | re.S):
                    out.append(dict(r))
        return out

    def create(self, model, vals, context=None):
        if model == "account.journal":
            self._fail(model, "create")
            return self.add(
                model, **{**vals, "code": vals["name"][:4].upper(), "company_id": [1, "XL"]}
            )
        return super().create(model, vals, context)

    def call(self, model, method, ids=None, context=None, **params):
        if model == LINE and method == "create":
            self._fail(model, method)
            self.creates += 1
            if self.creates == self.down_at_create:
                raise httpx.ConnectError("odoo down")
            rows = params["vals_list"]
            if self.on_create:
                hook, self.on_create = self.on_create, None
                hook()
            # Odoo is NOT trusted to refuse a second line with the same import id: this fake
            # takes duplicates, so only the sync's own care keeps them out
            for r in rows:
                if self.refuse_all or r["unique_import_id"] in self.refuse_ids:
                    raise OdooError(f"{LINE}.create: refused", {"status": 422})
            return [self.add(LINE, **r) for r in rows]
        return super().call(model, method, ids=ids, context=context, **params)

    def lines(self) -> list[dict]:
        return list(self.records.get(LINE, {}).values())


def bt(n: int, kind: str = "charge", amount: int = 10000, fee: int = 320, **more) -> dict:
    """A balance transaction. A charge carries a customer's address, as Stripe's does."""
    src = {
        "id": f"ch_{n}",
        "metadata": {},
        "billing_details": {"name": "Lina Moreau", "email": SECRET_MAIL.upper()},
    }
    src.update(more.pop("source", {}))
    return {
        "id": f"txn_{n:03d}",
        "type": kind,
        "reporting_category": more.pop("category", kind),
        "amount": amount,
        "fee": fee,
        "net": amount - fee,
        "currency": "eur",
        "created": T0 + n * 3600,
        "description": f"Payment from {SECRET_MAIL}",
        "source": src,
        **more,
    }


@pytest.fixture
def world_(admin, router, monkeypatch):
    rsvc, ada_id = admin
    fake = SyncOdoo()
    monkeypatch.setattr(salesodoo, "client", lambda svc: fake)
    monkeypatch.setattr(stripesync, "SLEEP", lambda s: None)
    sales.set_secret(rsvc, "stripe_key", "rk_live_" + "k" * 24)
    state = {"bts": [], "account": "acct_1Own", "status": 200, "asked": [], "currency": "eur"}

    def acct(request: httpx.Request) -> httpx.Response:
        if state["status"] != 200:
            return httpx.Response(state["status"], json={"error": {"message": SECRET_MAIL}})
        return httpx.Response(
            200, json={"id": state["account"], "default_currency": state["currency"]}
        )

    def listing(request: httpx.Request) -> httpx.Response:
        if state["status"] != 200:
            return httpx.Response(state["status"], json={"error": {"message": SECRET_MAIL}})
        q = dict(urllib.parse.parse_qsl(request.url.query.decode()))
        state["asked"].append(q)
        rows = sorted(state["bts"], key=lambda b: -b["created"])  # newest first, as Stripe
        rows = [b for b in rows if b["created"] >= int(q["created[gte]"])]
        if q.get("starting_after"):
            at = [b["id"] for b in rows].index(q["starting_after"])
            rows = rows[at + 1 :]
        size = int(q["limit"])
        return httpx.Response(200, json={"data": rows[:size], "has_more": len(rows) > size})

    router.get("https://api.stripe.com/v1/account").mock(side_effect=acct)
    router.get("https://api.stripe.com/v1/balance_transactions").mock(side_effect=listing)
    sales.save_settings(rsvc, {"stripe_sync_since": "2026-11-01"})
    stripesync.pick_journal(rsvc, "live", "Bank", confirmed=True)
    return rsvc, fake, state, ada_id


def ids(fake) -> list[str]:
    return sorted(r["unique_import_id"] for r in fake.lines())


def unsettle(rsvc):
    st = sales.store(rsvc)
    st.set_sync("live", {**st.sync("live"), "settle_until": 0})


def run(rsvc):
    """A run by an admin who ticked the box of the first run."""
    return stripesync.run(rsvc, "live", checked=True)


def tick(rsvc):
    """The tick's job, an hour after the last one."""
    st = sales.store(rsvc)
    st.set_sync("live", {**st.sync("live"), "tried_at": 0})
    stripesync.round_(rsvc)


def by_id(fake) -> dict[str, dict]:
    return {r["unique_import_id"]: r for r in fake.lines()}


def test_a_preview_first_then_nothing_is_made_twice(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [
        bt(1, source={"metadata": {"belfry_order": "ord1", "invoice": "INV/2026/0001"}}),
        bt(2),
        bt(3, "payout", -15000, 0, source={"id": "po_1", "arrival_date": T0 + 3 * DAY}),
        bt(4, "stripe_fee", -200, 0, category="fee", description="Billing - Usage Fee"),
    ]
    with pytest.raises(stripesync.Stop) as stop:
        run(rsvc)
    assert stop.value.cause == "no_preview" and not fake.lines()
    seen = stripesync.preview(rsvc, "live")
    assert not fake.lines() and len(fake.records.get("res.partner", {})) == 0  # nothing made
    assert seen["count"] == 6 and seen["from"] == "2026-11-01" and seen["others"] == 1
    assert seen["kinds"] == {"payments": 2, "fees": 3, "payouts": 1}
    # 100.00 − 3.20, twice; the payout −150.00; the fee −2.00
    assert seen["total"] == 2 * (10000 - 320) - 15000 - 200
    # the very first run needs the admin's word that Odoo won't count card payments twice
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.run(rsvc, "live")
    assert stop.value.cause == "check" and not fake.lines()
    last = run(rsvc)
    assert last["added"] == 6 and last["kinds"] == {"payments": 2, "fees": 3, "payouts": 1}
    got = by_id(fake)
    # a charge at its gross amount, Stripe's fee as its own line
    assert got["stripe:acct_1Own:txn_001"]["amount"] == 100.0
    assert got["stripe:acct_1Own:txn_001:fee"]["amount"] == -3.2
    assert got["stripe:acct_1Own:txn_001"]["payment_ref"] == "INV/2026/0001 order ord1"
    assert got["stripe:acct_1Own:txn_002"]["payment_ref"] == f"Payment from {SECRET_MAIL}"
    # anything else at its net amount, one line
    assert got["stripe:acct_1Own:txn_003"]["amount"] == -150.0
    assert got["stripe:acct_1Own:txn_003"]["payment_ref"] == "Stripe payout 2026-11-04"
    assert got["stripe:acct_1Own:txn_004"]["payment_ref"] == "Billing - Usage Fee"
    assert "stripe:acct_1Own:txn_003:fee" not in got
    assert all(r["journal_id"] == 1 and r["date"] == "2026-11-01" for r in fake.lines())
    assert not any(k.startswith("_") for r in fake.lines() for k in r)  # nothing private sent
    assert sales.settings(rsvc)["stripe_account"] == "acct_1Own"
    # a second run (no box any more), and the tick's: nothing more
    assert stripesync.run(rsvc, "live")["added"] == 0
    sales.save_settings(rsvc, {"stripe_sync": True})
    tick(rsvc)
    assert len(fake.lines()) == 6


def test_contacts_by_the_order_then_by_address_never_by_name(world_):
    rsvc, fake, state, _a = world_
    old = fake.add("res.partner", name="L. Moreau", email=SECRET_MAIL)
    fake.add("res.partner", name="Lina Moreau", email=SECRET_MAIL)  # a newer one, same address
    fake.add("res.partner", name="Sam Okoro", email="another@example.org")
    state["bts"] = [
        bt(1),
        bt(2),
        # the same name with another address is another person
        bt(3, source={"billing_details": {"name": "Sam Okoro", "email": "sam@example.org"}}),
        # no address: no contact, even with a name Odoo knows
        bt(4, source={"billing_details": {"name": "Sam Okoro"}}),
        bt(5, source={"billing_details": {"email": "j.doe@example.org"}}),
        bt(6, "payout", -100, 0, source={"id": "po_1"}),
    ]
    stripesync.preview(rsvc, "live")
    before = len(fake.records["res.partner"])
    last = run(rsvc)
    got = by_id(fake)
    partners = fake.records["res.partner"]
    assert got["stripe:acct_1Own:txn_001"]["partner_id"] == old  # the oldest with that address
    assert got["stripe:acct_1Own:txn_002"]["partner_id"] == old
    sam = got["stripe:acct_1Own:txn_003"]["partner_id"]
    assert partners[sam] == {"id": sam, "name": "Sam Okoro", "email": "sam@example.org"}
    assert "partner_id" not in got["stripe:acct_1Own:txn_004"]
    assert partners[got["stripe:acct_1Own:txn_005"]["partner_id"]]["name"] == "J Doe"
    assert "partner_id" not in got["stripe:acct_1Own:txn_006"]
    assert "partner_id" not in got["stripe:acct_1Own:txn_001:fee"]
    assert last["contacts"] == 2 and len(partners) == before + 2
    # who paid is in the line's note
    note = json.loads(got["stripe:acct_1Own:txn_001"]["narration"])
    assert note["customerName"] == "Lina Moreau" and note["customerEmail"] == SECRET_MAIL
    # opted out: no contact is looked up or made
    sales.save_settings(rsvc, {"stripe_no_partners": True})
    state["bts"].append(bt(7, source={"billing_details": {"email": "new@example.org"}}))
    stripesync.run(rsvc, "live")
    assert "partner_id" not in by_id(fake)["stripe:acct_1Own:txn_007"]
    assert len(partners) == before + 2


def test_an_underscore_in_an_address_matches_nobody_else(world_):
    rsvc, fake, state, _a = world_
    # Odoo reads "_" and "%" in =ilike as wildcards: these two are other people
    other = fake.add("res.partner", name="A B", email="a.b@example.org")
    wide = fake.add("res.partner", name="Any", email="anyone@example.org")
    state["bts"] = [
        bt(1, source={"billing_details": {"name": "A_B", "email": "a_b@example.org"}}),
        bt(2, source={"billing_details": {"name": "Pct", "email": "%@example.org"}}),
        bt(3, source={"billing_details": {"name": "Ab", "email": "A.B@Example.org"}}),
    ]
    stripesync.preview(rsvc, "live")
    assert run(rsvc)["contacts"] == 2
    got = by_id(fake)
    partners = fake.records["res.partner"]
    mine = got["stripe:acct_1Own:txn_001"]["partner_id"]
    assert mine not in (other, wide) and partners[mine]["email"] == "a_b@example.org"
    pct = got["stripe:acct_1Own:txn_002"]["partner_id"]
    assert pct not in (other, wide, mine) and partners[pct]["email"] == "%@example.org"
    assert got["stripe:acct_1Own:txn_003"]["partner_id"] == other  # the case is ignored
    # a second run finds the ones it made: no third contact
    state["bts"].append(bt(4, source={"billing_details": {"email": "a_b@example.org"}}))
    assert stripesync.run(rsvc, "live")["contacts"] == 0
    assert by_id(fake)["stripe:acct_1Own:txn_004"]["partner_id"] == mine


def test_a_belfry_order_keeps_its_own_contact(world_, keycast):
    rsvc, fake, state, _a = world_
    from coincurve import PrivateKey

    with TestClient(create_app(rsvc)) as c:
        oid = buy(c, PrivateKey(), pay="invoice").json()["order"]
    o = sales.store(rsvc).order(oid)
    assert o["odoo_partner"]
    state["bts"] = [
        bt(
            1,
            source={
                "metadata": {"belfry_order": oid, "invoice": "INV/2026/0001"},
                "billing_details": {"name": "Card Holder", "email": "payer@example.org"},
            },
        )
    ]
    stripesync.preview(rsvc, "live")
    n = len(fake.records["res.partner"])
    run(rsvc)
    assert fake.lines()[0]["partner_id"] == o["odoo_partner"]
    assert len(fake.records["res.partner"]) == n  # the card holder is not a new contact


def test_personal_data_only_in_odoo(world_, caplog):
    rsvc, fake, state, _a = world_
    state["bts"] = [
        bt(1),
        bt(2, "refund", -5000, 0, source={"id": "re_1"}),
        bt(3, "stripe_fee", -100, 0, category="fee", description=f"Fee for {SECRET_MAIL}"),
        bt(4, "adjustment", -1500, 0, category="dispute"),
    ]
    mailer.SENT.clear()
    with caplog.at_level(logging.DEBUG):
        stripesync.preview(rsvc, "live")
        run(rsvc)
        state["status"] = 403
        with pytest.raises(stripesync.Stop):
            stripesync.plan(rsvc, "live")
        stripesync.failed(rsvc, "live", "rights")
    assert SECRET_MAIL in json.dumps(fake.lines())  # Odoo is the seller's own books
    kept = json.dumps(sales.store(rsvc).sync("live")) + caplog.text
    kept += "".join(m.as_string() for m in mailer.SENT)
    assert "lina" not in kept.lower() and "moreau" not in kept.lower()
    assert "@example.org" not in kept.replace("ada@example.org", "")


def test_the_tick_does_nothing_while_off_then_finds_a_late_refund(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n) for n in range(1, 4)]
    calls = len(fake.calls)
    tick(rsvc)  # the switch is off: neither Stripe nor Odoo is asked
    assert not state["asked"] and len(fake.calls) == calls and not fake.lines()
    # on, but never synced by hand: still nothing
    sales.save_settings(rsvc, {"stripe_sync": True})
    tick(rsvc)
    assert not state["asked"] and len(fake.calls) == calls
    stripesync.preview(rsvc, "live")
    run(rsvc)
    # weeks later a new payment, and a refund Stripe dates BEFORE the newest line we made
    state["bts"].append(bt(600))
    tick(rsvc)
    state["bts"].append(bt(590, "refund", -10000, -320, source={"id": "re_9"}))
    state["asked"].clear()
    tick(rsvc)
    got = by_id(fake)
    assert got["stripe:acct_1Own:txn_590"]["amount"] == -100.0
    assert got["stripe:acct_1Own:txn_590:fee"]["amount"] == 3.2  # Stripe gives the fee back
    # the tick read from before its newest line, never only from it
    since = int(state["asked"][0]["created[gte]"])
    assert since == T0 - 3600  # the cutoff (midnight in Brussels): nearer than the look-back
    assert len(fake.lines()) == 2 * 5


def test_once_an_hour_and_after_a_webhook(world_):
    rsvc, fake, state, _a = world_
    from belfry_onboarding.stripe_sig import sign_header

    from .test_sales_stripe import WHSEC

    sales.set_secret(rsvc, "stripe_webhook_secret", WHSEC)
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    run(rsvc)
    st = sales.store(rsvc)

    def hook(c, kind, secret=WHSEC, live=True):
        body = json.dumps({"id": f"evt_{kind}_{live}", "type": kind, "livemode": live}).encode()
        return c.post(
            "/hooks/stripe",
            content=body,
            headers={**H, "Stripe-Signature": sign_header(secret, body)},
        )

    with TestClient(create_app(rsvc)) as c:
        # off: an event sets no mark
        assert hook(c, "payout.paid").status_code == 200
        assert not st.sync("live").get("due")
        sales.save_settings(rsvc, {"stripe_sync": True})
        stripesync.round_(rsvc)  # the first tick after turning on
        state["asked"].clear()
        state["bts"].append(bt(2))
        stripesync.round_(rsvc)  # within the hour, nothing heard: Stripe is not asked
        assert not state["asked"] and len(fake.lines()) == 2
        # an event with a wrong signature, or of the other mode, sets nothing
        assert hook(c, "charge.refunded", secret="whsec_" + "x" * 32).status_code == 400
        hook(c, "charge.refunded", live=False)
        assert not st.sync("live").get("due")
        # a verified one of a type the checkout doesn't use: 200 at once, and the mark
        r = hook(c, "charge.refunded")
        assert r.status_code == 200 and r.json() == {"result": "ignored"}
        assert st.sync("live")["due"] is True
        stripesync.round_(rsvc)
        assert len(fake.lines()) == 4 and not st.sync("live").get("due")
        # one mark, one sync
        state["asked"].clear()
        stripesync.round_(rsvc)
        assert not state["asked"]


def test_many_pages_and_a_chunk_odoo_refuses(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n, fee=0) for n in range(1, 231)]
    fake.refuse_ids = {"stripe:acct_1Own:txn_150"}
    stripesync.preview(rsvc, "live")
    assert len(state["asked"]) == 3  # 230 transactions, 100 a page
    last = run(rsvc)
    # the chunk with the refused line went one by one: only that line is missing
    assert last["added"] == 229 and last["skipped"] == {"refused": 1}
    assert "stripe:acct_1Own:txn_150" not in by_id(fake)
    fake.refuse_ids = set()
    assert run(rsvc)["added"] == 1  # it stayed due
    assert len(fake.lines()) == 230


def test_odoo_down_halfway_leaves_the_rest_due(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n, fee=0) for n in range(1, 151)]
    stripesync.preview(rsvc, "live")
    fake.down_at_create = 3  # the first line alone, a hundred, then this lot
    with pytest.raises(stripesync.Stop) as stop:
        run(rsvc)
    assert stop.value.cause == "odoo_down" and len(fake.lines()) == 101
    # Odoo may still be writing what it did not answer for: nothing is made for ten minutes
    with pytest.raises(stripesync.Stop) as stop:
        run(rsvc)
    assert stop.value.cause == "settling" and len(fake.lines()) == 101
    unsettle(rsvc)
    assert run(rsvc)["added"] == 49
    assert len(set(ids(fake))) == 150 == len(fake.lines())


def sync_mails():
    return [m for m in mailer.SENT if "Stripe sync" in str(m["Subject"])]


def test_a_key_without_rights_is_mailed_once_after_two_tries(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    run(rsvc)
    sales.save_settings(rsvc, {"stripe_sync": True})
    st = sales.store(rsvc)
    state["status"] = 403
    mailer.SENT.clear()
    tick(rsvc)
    assert st.sync("live")["error"] == "rights" and not sync_mails()  # once: nobody is mailed
    state["asked"].clear()
    stripesync.round_(rsvc)  # the next tick tries again, and now the admins hear of it
    assert len(sync_mails()) == 1 and "/plugins/stripe/live/odoo" in sync_mails()[0].as_string()
    # a refusal met twice waits six hours: the tick after asks nothing
    calls = len(fake.calls)
    stripesync.round_(rsvc)
    assert len(fake.calls) == calls and len(sync_mails()) == 1
    # past the wait: tried again, the same cause is not mailed again that day
    st.set_sync("live", {**st.sync("live"), "error_at": 1})
    stripesync.round_(rsvc)
    assert len(sync_mails()) == 1
    state["status"] = 200
    st.set_sync("live", {**st.sync("live"), "error_at": 1})
    state["bts"].append(bt(2))
    stripesync.round_(rsvc)
    assert not st.sync("live")["error"] and len(fake.lines()) == 4
    # it breaks again the same day (a connection that comes and goes): no second mail
    state["status"] = 403
    tick(rsvc)
    stripesync.round_(rsvc)
    assert st.sync("live")["error"] == "rights" and len(sync_mails()) == 1


def test_a_timeout_is_tried_at_the_next_tick_and_backs_off(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    run(rsvc)
    sales.save_settings(rsvc, {"stripe_sync": True})
    st = sales.store(rsvc)
    mailer.SENT.clear()
    state["status"] = 503
    tick(rsvc)
    assert st.sync("live")["error"] == "stripe_down" and not sync_mails()
    assert stripesync._wait(st.sync("live")) == stripesync.TICK  # the next tick, no six hours
    # it goes on: 15 minutes, 30, then every hour, and still nobody is mailed
    for waited in (1800, 3600, 3600):
        st.set_sync("live", {**st.sync("live"), "error_at": 1})
        stripesync.round_(rsvc)
        assert stripesync._wait(st.sync("live")) == waited
    assert len(sync_mails()) == 1  # an outage that lasts is said once, not at every try
    stripesync.round_(rsvc)  # within the wait: Stripe is not asked
    state["status"] = 200
    state["bts"].append(bt(2))
    state["asked"].clear()
    stripesync.round_(rsvc)
    assert not state["asked"]
    st.set_sync("live", {**st.sync("live"), "error_at": 1})
    stripesync.round_(rsvc)
    assert not st.sync("live")["error"] and len(fake.lines()) == 4 and len(sync_mails()) == 1


def test_two_runs_at_once_and_another_writer_make_no_duplicate(world_, monkeypatch):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n) for n in range(1, 121)]
    stripesync.preview(rsvc, "live")
    seen: list[str] = []

    def second_press():
        # while the first run is making its lines: a second press, the tick, a journal change
        for fn in (
            lambda: run(rsvc),
            lambda: stripesync.pick_journal(rsvc, "live", "Bank"),
            lambda: stripesync.clear_journal(rsvc, "live"),
        ):
            with pytest.raises(stripesync.Stop) as stop:
                fn()
            seen.append(stop.value.cause)

    fake.on_create = second_press
    assert run(rsvc)["added"] == 240
    assert seen == ["running"] * 3
    assert len(fake.lines()) == 240 == len(set(ids(fake)))
    assert not sales.store(rsvc).sync_running("live", stripesync.RUN_MAX)  # released
    # another writer (a run on another box, Odoo committing late) makes lines between this
    # run's reading and its writing: each lot is looked up again right before it is made
    state["bts"] += [bt(n) for n in range(200, 260)]
    real = stripesync.plan

    def plan_then_someone_else(svc, env, recent=False):
        p = real(svc, env, recent=recent)
        for row in p["lines"][:50]:
            fake.add(LINE, **stripesync._sent(row))
        return p

    monkeypatch.setattr(stripesync, "plan", plan_then_someone_else)
    assert run(rsvc)["added"] == 70
    assert len(fake.lines()) == 360 == len(set(ids(fake)))
    # a run that died holding the lock is taken for dead after a while
    monkeypatch.setattr(stripesync, "plan", real)
    assert sales.store(rsvc).sync_lock("live", stripesync.RUN_MAX)
    with pytest.raises(stripesync.Stop):
        run(rsvc)
    monkeypatch.setattr(stripesync, "RUN_MAX", -1)
    assert run(rsvc)["added"] == 0


def test_another_odoo_database_or_journal_turns_the_sync_off(world_, monkeypatch):
    rsvc, fake, state, ada_id = world_
    state["bts"] = [bt(1)]

    def synced_and_on():
        sales.save_settings(rsvc, {"stripe_sync_since": "2026-11-01"})
        stripesync.pick_journal(rsvc, "live", "Bank", confirmed=True)
        stripesync.preview(rsvc, "live")
        run(rsvc)
        sales.save_settings(rsvc, {"stripe_sync": True})

    def is_off():
        st = sales.settings(rsvc)
        return (
            st["stripe_journal"] is None
            and not st["stripe_sync"]
            and not stripesync.previewed(rsvc, "live")
            and not sales.store(rsvc).sync("live").get("last")
        )

    # renamed in Odoo (or its code changed): the same journal, its new name is kept, it goes on
    synced_and_on()
    fake.records["account.journal"][1].update(name="Stripe money", code="STM")
    state["bts"].append(bt(2))
    tick(rsvc)
    st = sales.settings(rsvc)
    assert st["stripe_journal"] == 1 and st["stripe_sync"] and len(fake.lines()) == 4
    assert st["stripe_journal_name"] == "Stripe money (STM)"
    assert not sales.store(rsvc).sync("live").get("error")
    fake.records["account.journal"][1].update(name="Bank", code="BNK1")
    # no longer a bank journal, or gone: the pick is dropped, said on the page, mailed once
    for change in ({"type": "cash"}, None):
        synced_and_on()
        old = dict(fake.records["account.journal"][1])
        if change:
            fake.records["account.journal"][1].update(change)
        else:
            del fake.records["account.journal"][1]
        lines = len(fake.lines())
        mailer.SENT.clear()
        tick(rsvc)
        kept = sales.store(rsvc).sync("live")
        assert kept["forgotten"] == "odoo_changed" and is_off() and len(fake.lines()) == lines
        assert len(sync_mails()) == 1 and "Pick the journal again" in sync_mails()[0].as_string()
        tick(rsvc)
        assert len(sync_mails()) == 1  # the switch is off: nothing more is tried or mailed
        fake.records["account.journal"][1] = old
        with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
            signed_in(c, rsvc, ada_id)
            assert "Needs attention: turned off" in c.get("/plugins/stripe", headers=H).text
            t = c.get("/plugins/stripe/live/odoo", headers=H).text
            assert "The sync was turned off" in t and 'name="journal"' in t
            # a new pick clears it
            post(c, "/plugins/stripe/live/odoo/journal", journal="Bank", since="2026-11-01")
            assert (
                "The sync was turned off" not in c.get("/plugins/stripe/live/odoo", headers=H).text
            )
    # the connection points at another database: the same id means another journal there
    synced_and_on()
    sales.save_settings(rsvc, {"odoo_db": "another"})
    with pytest.raises(stripesync.Stop) as stop:
        run(rsvc)
    assert stop.value.cause == "no_preview"  # what was previewed was the other database
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.preview(rsvc, "live")
    assert stop.value.cause == "odoo_changed" and is_off()
    assert sales.store(rsvc).sync("live")["forgotten"] == "odoo_changed"
    sales.save_settings(rsvc, {"odoo_db": "xl"})
    # saving another connection on Plugins → Odoo clears the pick at once; card_journal stays
    synced_and_on()
    monkeypatch.setattr(salesodoo, "check_connection", lambda url, db, key: [{"id": 1}])
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        post(c, "/plugins/odoo/live", url="https://xl.odoo.test", db="xl")  # the same: kept
        assert sales.settings(rsvc)["stripe_journal"] == 1 and sales.settings(rsvc)["stripe_sync"]
        post(c, "/plugins/odoo/live", url="https://other.odoo.test", db="other")
    assert is_off() and sales.settings(rsvc)["card_journal"] == 1


def test_the_day_to_sync_from_is_saved_once_and_never_moves(world_, monkeypatch):
    rsvc, fake, state, _a = world_
    stripesync.clear_journal(rsvc, "live")
    sales.save_settings(rsvc, {"stripe_sync_since": ""})
    monkeypatch.setattr(stripesync, "default_since", lambda svc: "2026-11-01")
    with pytest.raises(stripesync.Stop):
        stripesync.create_journal(rsvc, "live", "Stripe")  # no date given: to be confirmed
    stripesync.confirm_journal(rsvc, "live")
    assert sales.settings(rsvc)["stripe_sync_since"] == "2026-11-01"  # saved with the pick
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    # the month turns: the day does not, and what was previewed still stands
    monkeypatch.setattr(stripesync, "default_since", lambda svc: "2026-12-01")
    assert stripesync._cutoff(rsvc, "live") == "2026-11-01"
    assert stripesync.previewed(rsvc, "live") and run(rsvc)["added"] == 2


def test_currencies_without_cents_or_with_thousandths(world_):
    rsvc, fake, state, ada_id = world_
    assert stripesync.major(1000, 0) == 1000.0 and stripesync.major(1005, 3) == 1.005
    assert stripesync.major(-5, 2) == -0.05 and stripesync.major(1999, 2) == 19.99
    fake.records["res.company"][1]["currency_id"] = [2, "JPY"]
    state["currency"] = "jpy"
    state["bts"] = [bt(1, amount=1000, fee=36, currency="jpy")]
    seen = stripesync.preview(rsvc, "live")
    assert seen["total"] == 964 and seen["currency"] == "JPY"
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        assert "total 964 JPY" in c.get("/plugins/stripe/live/odoo", headers=H).text
    run(rsvc)
    got = by_id(fake)
    assert got["stripe:acct_1Own:txn_001"]["amount"] == 1000.0  # 1000 yen, not 10.00
    assert got["stripe:acct_1Own:txn_001:fee"]["amount"] == -36.0


def test_an_odoo_that_takes_no_line_is_a_failed_run(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [
        bt(n, source={"billing_details": {"email": f"p{n}@example.org"}}) for n in range(1, 41)
    ]
    stripesync.preview(rsvc, "live")
    fake.refuse_all = True
    with pytest.raises(stripesync.Stop) as stop:
        run(rsvc)
    assert stop.value.cause == "odoo_refused" and not fake.lines()
    # it stopped after three lines: no contacts for the lines it never tried
    assert len(fake.records.get("res.partner", {})) <= 3
    # the first run was not done: its tick box is asked again, the switch stays refused
    state_ = sales.store(rsvc).sync("live")
    assert not state_.get("last")
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.run(rsvc, "live")
    assert stop.value.cause == "check"
    fake.refuse_all = False
    assert run(rsvc)["added"] == 80


def test_more_transactions_than_one_sync_takes_is_said_not_cut(world_, monkeypatch):
    rsvc, fake, state, _a = world_
    monkeypatch.setattr(stripesync, "MAX_PAGES", 2)
    state["bts"] = [bt(n) for n in range(1, 251)]
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.preview(rsvc, "live")
    assert stop.value.cause == "too_many"


def test_on_but_not_connected_asks_nothing_and_test_stays_apart(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    run(rsvc)
    sales.save_settings(rsvc, {"stripe_sync": True})
    # the test environment's sync settings are its own
    live = sales.settings(rsvc)
    test = sales.settings(rsvc, "test")
    assert live["stripe_journal"] == 1 and test["stripe_journal"] is None
    assert not test["stripe_sync"] and not test["stripe_sync_since"] and not test["stripe_odoo"]
    assert not sales.store(rsvc).sync("test")
    # Odoo's key is gone: the switch is on, and still nothing is asked of Stripe or Odoo
    sales.set_secret(rsvc, "odoo_api_key", None)
    assert not sales.odoo_ready(rsvc)
    state["asked"].clear()
    calls = len(fake.calls)
    tick(rsvc)
    assert not state["asked"] and len(fake.calls) == calls


def test_the_webhook_answers_whatever_the_sync_does(world_, monkeypatch, caplog):
    rsvc, _fake, _state, _a = world_
    from belfry_onboarding.stripe_sig import sign_header

    from .test_sales_stripe import WHSEC

    sales.set_secret(rsvc, "stripe_webhook_secret", WHSEC)
    order: list[str] = []

    def boom(svc, env):
        order.append("nudge")
        raise RuntimeError(f"cannot write for {SECRET_MAIL}")

    monkeypatch.setattr(stripesync, "nudge", boom)
    from belfry_onboarding import salesstripe

    real = salesstripe.handle
    monkeypatch.setattr(
        salesstripe, "handle", lambda *a, **k: (order.append("handled"), real(*a, **k))[1]
    )
    body = json.dumps({"id": "evt_9", "type": "payout.paid", "livemode": True}).encode()
    with caplog.at_level(logging.DEBUG), TestClient(create_app(rsvc)) as c:
        r = c.post(
            "/hooks/stripe",
            content=body,
            headers={**H, "Stripe-Signature": sign_header(WHSEC, body)},
        )
    assert r.status_code == 200 and r.json() == {"result": "ignored"}
    assert order == ["handled", "nudge"]  # the event first, the sync's mark after
    assert "RuntimeError" in caplog.text and SECRET_MAIL not in caplog.text


def test_an_unexpected_error_shows_fixed_words_only(world_, monkeypatch, caplog):
    rsvc, _fake, _state, ada_id = world_

    def boom(svc, env):
        raise RuntimeError(f"record of {SECRET_MAIL}")

    monkeypatch.setattr(stripesync, "preview", boom)
    with caplog.at_level(logging.DEBUG):
        with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
            signed_in(c, rsvc, ada_id)
            r = post(c, "/plugins/stripe/live/odoo/preview")
            assert r.status_code == 303
            t = c.get("/plugins/stripe/live/odoo", headers=H).text
    assert "Odoo did not answer" in t and SECRET_MAIL not in t
    assert "RuntimeError" in caplog.text and SECRET_MAIL not in caplog.text


def test_the_journal_guards_over_http(world_):
    rsvc, fake, _state, ada_id = world_
    other = fake.add("account.journal", name="Cards", code="CRD", type="bank", company_id=[1, "X"])
    sync = "/plugins/stripe/live/odoo"
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        # (b) another journal than the card payments': both are named, nothing changes yet
        post(c, sync + "/journal", journal="Cards (CRD)", since="2026-11-01", partners="1")
        t = c.get(sync, headers=H).text
        assert "Use Cards (CRD) for Stripe?" in t and "no longer in <strong>Bank (BNK1)" in t
        assert sales.settings(rsvc)["card_journal"] == 1
        post(c, sync + "/cancel")
        assert "Use Cards" not in c.get(sync, headers=H).text
        # a pick that went stale: the journal was renamed in Odoo before the admin confirmed
        post(c, sync + "/journal", journal="Cards (CRD)", since="2026-11-01", partners="1")
        fake.records["account.journal"][other]["name"] = "Something else"
        post(c, sync + "/confirm")
        st = sales.settings(rsvc)
        assert st["stripe_journal"] == 1 and st["card_journal"] == 1  # nothing was picked
        t = c.get(sync, headers=H).text
        assert "no longer in Odoo" in t and "Use Cards" not in t
        # the create route: made on the press, then confirmed like any pick
        n = len(fake.records["account.journal"])
        post(c, sync + "/create", name="Stripe")
        assert len(fake.records["account.journal"]) == n + 1
        assert sales.settings(rsvc)["stripe_journal"] == 1
        assert "Use Stripe (STRI) for Stripe?" in c.get(sync, headers=H).text
        post(c, sync + "/confirm")
        st = sales.settings(rsvc)
        assert st["stripe_journal"] == n + 1 == st["card_journal"]
        # (c) emptied: the sync is off, card payments stay in that journal
        post(c, sync + "/journal", journal="", since="2026-11-01")
        st = sales.settings(rsvc)
        assert st["stripe_journal"] is None and st["card_journal"] == n + 1


def test_a_long_run_keeps_its_lock_and_a_run_that_lost_it_stops(world_, monkeypatch):
    rsvc, fake, state, ada_id = world_
    store = sales.store(rsvc)
    state["bts"] = [bt(n, fee=0) for n in range(1, 301)]
    stripesync.preview(rsvc, "live")
    real_time = sales.time.time
    clock = {"now": int(real_time())}
    monkeypatch.setattr(sales.time, "time", lambda: clock["now"])
    created = {"n": 0}
    real_call = fake.call

    def slow(model, method, **k):
        # every lot takes 20 minutes: the run lasts far longer than the 30 the lock allows
        if model == LINE and method == "create":
            created["n"] += 1
            clock["now"] += 1200
            # all the while a second press, and the tick, find it running
            assert store.sync_lock("live", stripesync.RUN_MAX) == ""
            assert store.sync_running("live", stripesync.RUN_MAX)
        return real_call(model, method, **k)

    monkeypatch.setattr(fake, "call", slow)
    assert run(rsvc)["added"] == 300 and created["n"] == 4  # 1 + 100 + 100 + 99
    assert not store.sync_running("live", stripesync.RUN_MAX)
    assert len(fake.lines()) == 300 == len(set(ids(fake)))

    # a run that lost its lock (it hung for hours and another one took over) stops at once,
    # writes no state, and does not free the lock that is now the other's
    state["bts"] += [bt(n, fee=0) for n in range(400, 700)]
    stolen = {}
    before = store.sync("live")["last"]

    def hang_then_lose(model, method, **k):
        out = real_call(model, method, **k)
        if model == LINE and method == "create" and not stolen:
            clock["now"] += 3 * 3600
            stolen["token"] = store.sync_lock("live", stripesync.RUN_MAX)
            assert stolen["token"]
        return out

    monkeypatch.setattr(fake, "call", hang_then_lose)
    with pytest.raises(stripesync.Stop) as stop:
        run(rsvc)
    assert stop.value.cause == "running"
    assert len(fake.lines()) == 301  # the lot it was in; not one line after it lost the lock
    assert store.sync("live")["last"] == before
    assert store.sync_running("live", stripesync.RUN_MAX)  # still the other run's
    # the page says a sync is running, with its own words
    monkeypatch.setattr(fake, "call", real_call)
    # back to the real clock (the console's session is signed by it): the other run's lock was
    # stamped three hours ahead, so it stays alive for what follows
    monkeypatch.setattr(sales.time, "time", real_time)
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        t = c.get("/plugins/stripe/live/odoo", headers=H).text
        assert "A sync is running since" in t and "up to 30 minutes" in t
        post(c, "/plugins/stripe/live/odoo/run")
        assert len(fake.lines()) == 301
    # "running" is never mailed, however often the tick meets it
    sales.save_settings(rsvc, {"stripe_sync": True})
    mailer.SENT.clear()
    for _ in range(3):
        st = store.sync("live")
        store.set_sync("live", {**st, "tried_at": 0, "error_at": 1})
        stripesync.round_(rsvc)
    assert store.sync("live")["error"] == "running" and not sync_mails()
    store.sync_unlock("live", stolen["token"])
    store.set_sync("live", {**store.sync("live"), "error_at": 1})
    stripesync.round_(rsvc)
    assert len(fake.lines()) == 600 == len(set(ids(fake)))


def test_one_line_odoo_refuses_for_good_does_not_stop_the_sync(world_):
    rsvc, fake, state, ada_id = world_
    state["bts"] = [bt(n, fee=0) for n in range(1, 6)]
    fake.refuse_ids = {"stripe:acct_1Own:txn_003"}
    stripesync.preview(rsvc, "live")
    last = run(rsvc)
    assert last["added"] == 4 and last["refused"] == ["txn_003"]
    sales.save_settings(rsvc, {"stripe_sync": True})
    store = sales.store(rsvc)
    mailer.SENT.clear()
    # now it is the only line left: every tick tries it, and that is not a failed run
    for _ in range(3):
        tick(rsvc)
        kept = store.sync("live")
        assert not kept.get("error") and kept["last"]["refused"] == ["txn_003"]
        assert kept["last"]["added"] == 0 and kept["last"]["skipped"] == {"refused": 1}
    assert not sync_mails()
    # and new payments still go in meanwhile
    state["bts"].append(bt(9, fee=0))
    tick(rsvc)
    assert store.sync("live")["last"]["added"] == 1 and len(fake.lines()) == 5
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        t = c.get("/plugins/stripe/live/odoo", headers=H).text
        assert "Refused by Odoo, tried again at each sync: <code>txn_003</code>" in t
    # the accountant fixes it in Odoo: it goes in
    fake.refuse_ids = set()
    tick(rsvc)
    assert len(fake.lines()) == 6 and not store.sync("live")["last"]["refused"]


def test_the_lock_date_skips_and_reports_without_moving_the_cutoff(world_):
    rsvc, fake, state, _a = world_
    fake.records["res.company"][1]["fiscalyear_lock_date"] = "2026-11-01"
    state["bts"] = [bt(1, fee=0), bt(30, fee=0)]  # 1 Nov (locked) and 2 Nov
    seen = stripesync.preview(rsvc, "live")
    assert seen["count"] == 1 and seen["skipped"] == {"locked": 1}
    last = run(rsvc)
    assert last["added"] == 1 and last["skipped"] == {"locked": 1}
    assert sales.settings(rsvc)["stripe_sync_since"] == "2026-11-01"
    fake.records["res.company"][1]["fiscalyear_lock_date"] = False
    assert run(rsvc)["added"] == 1  # the accountant reopened: it was due


def test_another_stripe_account_or_currency_is_refused(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    run(rsvc)
    state["account"] = "acct_2Other"
    for fn in (lambda: stripesync.preview(rsvc, "live"), lambda: run(rsvc)):
        with pytest.raises(stripesync.Stop) as stop:
            fn()
        assert stop.value.cause == "wrong_account"
    assert len(fake.lines()) == 2
    state["account"], state["currency"] = "acct_1Own", "usd"
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.preview(rsvc, "live")
    assert stop.value.cause == "currency"
    # a line of this account's that sits in another journal is reported, never made again
    state["currency"] = "eur"
    fake.lines()[0]["journal_id"] = [9, "Other"]
    assert stripesync.preview(rsvc, "live")["skipped"] == {"elsewhere": 1}


def test_checkout_works_with_a_key_that_may_not_read_the_balance(world_, router):
    rsvc, _fake, state, _a = world_
    from coincurve import PrivateKey

    router.post("https://api.stripe.com/v1/checkout/sessions").mock(
        return_value=httpx.Response(
            200, json={"id": "cs_1", "url": "https://checkout.stripe.com/c/pay/cs_1"}
        )
    )
    state["status"] = 403  # every read of the account or the balance is refused
    sales.save_settings(rsvc, {"stripe_sync": True})
    st = sales.store(rsvc)
    seen = {"journal": 1, "cutoff": "2026-11-01", "account": "acct_1Own"}
    st.set_sync("live", {"preview": seen, "last": {"at": "2026-11-02T00:00:00Z", "added": 1}})
    with TestClient(create_app(rsvc)) as c:
        sales.tick(rsvc, force=True)
        assert st.sync("live")["error"] == "rights"
        r = buy(c, PrivateKey(), pay="card")
        assert r.status_code == 201 and r.json()["card_url"].endswith("cs_1")


def test_one_journal_for_the_sync_and_card_payments_after_a_confirmation(world_):
    rsvc, fake, state, _a = world_
    other = fake.add("account.journal", name="Cards", code="CRD", type="bank", company_id=[1, "X"])
    sales.save_settings(rsvc, {"stripe_journal": None, "card_journal": None})
    assert [j["label"] for j in stripesync.journals(rsvc, "live")] == ["Bank (BNK1)", "Cards (CRD)"]
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.pick_journal(rsvc, "live", "Nope")
    assert stop.value.cause == "journal_gone"
    # (a) no card journal yet: asked first, nothing saved
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.pick_journal(rsvc, "live", " bank (bnk1) ")
    assert stop.value.cause == "confirm"
    st = sales.settings(rsvc)
    assert st["stripe_journal"] is None and st["card_journal"] is None
    pending = sales.store(rsvc).sync("live")["pending"]
    assert (pending["id"], pending["label"], pending["was"]) == (1, "Bank (BNK1)", "")
    stripesync.cancel_journal(rsvc, "live")
    assert not sales.store(rsvc).sync("live").get("pending")
    with pytest.raises(stripesync.Stop):
        stripesync.pick_journal(rsvc, "live", "Bank")
    stripesync.confirm_journal(rsvc, "live")
    st = sales.settings(rsvc)
    assert st["stripe_journal"] == 1 and st["card_journal"] == 1
    # the same journal again (the cutoff changed): nothing to confirm
    assert stripesync.pick_journal(rsvc, "live", "Bank")["id"] == 1
    # (b) another journal than the card payments': confirmed with both names
    stripesync.preview(rsvc, "live")
    with pytest.raises(stripesync.Stop):
        stripesync.pick_journal(rsvc, "live", "Cards")
    pending = sales.store(rsvc).sync("live")["pending"]
    assert (pending["id"], pending["label"], pending["was"]) == (
        other,
        "Cards (CRD)",
        "Bank (BNK1)",
    )
    assert sales.settings(rsvc)["card_journal"] == 1 and stripesync.previewed(rsvc, "live")
    stripesync.confirm_journal(rsvc, "live")
    st = sales.settings(rsvc)
    assert st["stripe_journal"] == other and st["card_journal"] == other
    assert not stripesync.previewed(rsvc, "live") and not st["stripe_sync"]  # a new preview
    # (c) clearing the sync's journal leaves the card payments' journal
    stripesync.clear_journal(rsvc, "live")
    st = sales.settings(rsvc)
    assert st["stripe_journal"] is None and st["card_journal"] == other


def test_picking_a_journal_books_nothing_back(world_, keycast):
    rsvc, fake, _state, _a = world_
    from coincurve import PrivateKey

    sales.save_settings(rsvc, {"stripe_journal": None, "card_journal": None})
    with TestClient(create_app(rsvc)) as c:
        oid = buy(c, PrivateKey(), pay="invoice").json()["order"]
    st = sales.store(rsvc)
    sales.mark_paid(rsvc, oid, "card", "pi_1")
    o = st.order(oid)
    assert "payment_not_booked" in o["flags"]
    stripesync.pick_journal(rsvc, "live", "Bank", confirmed=True)
    sales.tick(rsvc, force=True)
    # (d) the order paid before the pick stays as it was: no payment is registered for it
    assert "payment_not_booked" in st.order(oid)["flags"]
    assert not fake.records.get("account.payment.register")


def test_a_new_journal_only_on_the_button(world_):
    rsvc, fake, state, _a = world_
    for bad in ("", "x" * 61):
        with pytest.raises(stripesync.Stop) as stop:
            stripesync.create_journal(rsvc, "live", bad)
        assert stop.value.cause == "name"
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.create_journal(rsvc, "live", "Stripe")  # made, and to be confirmed
    assert stop.value.cause == "confirm" and len(fake.records["account.journal"]) == 3
    made = stripesync.confirm_journal(rsvc, "live")
    assert fake.records["account.journal"][made["id"]]["type"] == "bank"
    st = sales.settings(rsvc)
    assert st["stripe_journal"] == made["id"] and st["stripe_journal_name"] == "Stripe (STRI)"
    # the same name again picks it: no second journal
    assert stripesync.create_journal(rsvc, "live", "stripe")["id"] == made["id"]
    assert len(fake.records["account.journal"]) == 3
    # a Stripe account in another currency gets no journal
    state["currency"] = "usd"
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.create_journal(rsvc, "live", "Dollars")
    assert stop.value.cause == "currency" and len(fake.records["account.journal"]) == 3


def test_the_pages(world_):
    rsvc, fake, state, ada_id = world_
    sales.save_settings(rsvc, {"stripe_journal": None, "card_journal": None})
    state["bts"] = [bt(1)]
    sync = "/plugins/stripe/live/odoo"
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        t = c.get("/plugins/stripe", headers=H).text
        # the main page: a summary, no form, no webhook address
        assert "<form" not in t.split('class="sales plugins"')[1]
        assert 'href="/plugins/stripe/live"' in t and 'href="/plugins/stripe/test"' in t
        assert 'href="/plugins/stripe/live/odoo"' in t and 'href="/plugins/stripe/test/odoo"' in t
        assert "Off: no journal picked" in t and "Odoo is not connected" in t  # live, test
        t = c.get("/plugins/stripe/live", headers=H).text
        assert "https://belfry.belfry.test/hooks/stripe" in t and "hooks/stripe/test" not in t
        assert "Balance transaction sources" in t and "k" * 20 not in t
        assert "hooks/stripe/test" in c.get("/plugins/stripe/test", headers=H).text
        for gone in ("/plugins/stripe/nope", "/plugins/stripe/nope/odoo", "/plugins/stripe/odoo"):
            assert c.get(gone, headers=H, follow_redirects=False).status_code == 303
        # the test environment has its own page; without a test Odoo it only says so
        t = c.get("/plugins/stripe/test/odoo", headers=H).text
        assert "Connect your test Odoo" in t and 'name="journal"' not in t
        t = c.get(sync, headers=H).text
        assert 'value="Bank (BNK1)"' in t and "Sync now" not in t
        # saving a key lands back on that environment's page
        r = post(c, "/plugins/stripe/test", key="rk_test_" + "t" * 24)
        assert r.headers["location"].endswith("/plugins/stripe/test")
        # the journal is confirmed in the page's own words before anything changes
        r = post(c, sync + "/journal", journal="Bank (BNK1)", since="2026-11-01", partners="1")
        assert r.status_code == 303 and sales.settings(rsvc)["stripe_journal"] is None
        t = c.get(sync, headers=H).text
        assert (
            "Use Bank (BNK1) for Stripe?" in t and "card payments of new orders are booked in" in t
        )
        post(c, sync + "/confirm")
        st = sales.settings(rsvc)
        assert st["stripe_journal"] == 1 and st["card_journal"] == 1
        assert not st["stripe_no_partners"]
        # Plugins → Odoo shows the card payments' journal as text, and saving there keeps it
        t = c.get("/plugins/odoo", headers=H).text
        assert "Change it in Stripe → Odoo sync" in t and 'name="card_journal"' not in t
        post(c, "/plugins/odoo/live/picks", tax_included="10", tax_excluded="11")
        assert sales.settings(rsvc)["card_journal"] == 1
        # a preview, then the run
        t = c.get(sync, headers=H).text
        assert "disabled>Sync now" in t and "Preview first" in t
        post(c, sync + "/run", checked="1")
        assert not fake.lines()  # no preview yet
        post(c, sync + "/switch", on="1")
        assert not sales.settings(rsvc)["stripe_sync"]  # never synced by hand yet
        post(c, sync + "/preview")
        t = c.get(sync, headers=H).text
        assert "2 lines would be added" in t and "(1 payment, 1 fee)" in t and "total 96.80" in t
        assert "come from this belfry" in t and 'name="checked"' in t
        post(c, sync + "/run")
        assert not fake.lines()  # the first run needs the box
        assert "Tick the box first" in c.get(sync, headers=H).text
        post(c, sync + "/run", checked="1")
        assert len(fake.lines()) == 2
        t = c.get(sync, headers=H).text
        assert "2 lines added (1 payment, 1 fee) · 1 contact created" in t
        assert 'name="checked"' not in t and "would be added" not in t
        # the page never shows who paid
        assert "Lina" not in t and "lina" not in t
        post(c, sync + "/switch", on="1")
        assert sales.settings(rsvc)["stripe_sync"]
        assert "Every hour, and after each payment or payout" in c.get(sync, headers=H).text
        assert "On · Bank (BNK1)" in c.get("/plugins/stripe", headers=H).text
        # contacts off
        post(c, sync + "/journal", journal="Bank (BNK1)", since="2026-11-01")
        assert sales.settings(rsvc)["stripe_no_partners"]
        # a refusal is a state on the page, in fixed words, with Try again
        state["status"] = 403
        post(c, sync + "/preview")
        t = c.get(sync, headers=H).text
        assert "may not read the balance" in t and "Try again" in t and SECRET_MAIL not in t
        assert "Needs attention" in c.get("/plugins/stripe", headers=H).text
        # without the csrf, or as a member, nothing happens
        c.post(sync + "/switch", data={"on": ""}, headers=H)
        assert sales.settings(rsvc)["stripe_sync"]
        _bob, bob_id = person(rsvc, "bob@example.org", "Bob")
        signed_in(c, rsvc, bob_id)
        assert c.get(sync, headers=H).status_code == 403
        post(c, sync + "/create", name="Mine")
        assert len(fake.records["account.journal"]) == 2
        # an admin empties the journal: the sync is off, card payments stay where they were
        signed_in(c, rsvc, ada_id)
        post(c, sync + "/journal", journal="", since="2026-11-01")
        st = sales.settings(rsvc)
        assert st["stripe_journal"] is None and st["card_journal"] == 1 and not st["stripe_sync"]
