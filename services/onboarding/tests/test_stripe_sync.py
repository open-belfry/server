"""Stripe's money as bank statement lines of one Odoo journal (stripesync.py; the console's
Plugins → Stripe → Odoo sync): a preview first, nothing made twice, a late refund, a chunk Odoo
refuses, a key without rights, the lock date, another Stripe account, and no personal data."""

# ruff: noqa: F811
from __future__ import annotations

import json
import logging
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
    """The seller's Odoo with bank journals and statement lines. ``refuse_ids``: import ids Odoo
    refuses (422), which also fails the chunk they are in."""

    def __init__(self) -> None:
        super().__init__()
        self.records["res.company"][1].update(
            currency_id=[1, "EUR"], fiscalyear_lock_date=False, hard_lock_date=False
        )
        self.add("account.journal", name="Bank", code="BNK1", type="bank", company_id=[1, "XL"])
        self.add("account.journal", name="Sales", code="INV", type="sale", company_id=[1, "XL"])
        self.refuse_ids: set[str] = set()
        self.down_at_create = 0  # the Nth creation of lines fails once as a network error
        self.creates = 0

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
            have = {r["unique_import_id"] for r in self.records.get(LINE, {}).values()}
            for r in rows:
                if r["unique_import_id"] in have | self.refuse_ids:
                    raise OdooError(f"{LINE}.create: refused", {"status": 422})
            return [self.add(LINE, **r) for r in rows]
        return super().call(model, method, ids=ids, context=context, **params)

    def lines(self) -> list[dict]:
        return list(self.records.get(LINE, {}).values())


def bt(n: int, kind: str = "charge", amount: int = 10000, fee: int = 320, **more) -> dict:
    """A balance transaction. A charge carries a customer's address, as Stripe's does."""
    src = {"id": f"ch_{n}", "metadata": {}, "receipt_email": SECRET_MAIL}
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
    sales.save_settings(rsvc, {"stripe_journal": 1, "stripe_sync_since": "2026-11-01"})
    return rsvc, fake, state, ada_id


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
        stripesync.run(rsvc, "live")
    assert stop.value.cause == "no_preview" and not fake.lines()
    seen = stripesync.preview(rsvc, "live")
    assert not fake.lines()  # a preview makes nothing
    assert seen["count"] == 6 and seen["from"] == "2026-11-01" and seen["others"] == 1
    # 100.00 − 3.20, twice; the payout −150.00; the fee −2.00
    assert seen["total"] == 2 * (10000 - 320) - 15000 - 200
    last = stripesync.run(rsvc, "live")
    assert last["added"] == 6
    got = by_id(fake)
    # a charge at its gross amount, Stripe's fee as its own line
    assert got["stripe:acct_1own:txn_001"]["amount"] == 100.0
    assert got["stripe:acct_1own:txn_001:fee"]["amount"] == -3.2
    assert got["stripe:acct_1own:txn_001"]["payment_ref"] == "INV/2026/0001 order ord1"
    assert got["stripe:acct_1own:txn_002"]["payment_ref"] == "Stripe charge ch_2"
    # anything else at its net amount, one line
    assert got["stripe:acct_1own:txn_003"]["amount"] == -150.0
    assert got["stripe:acct_1own:txn_003"]["payment_ref"] == "Stripe payout 2026-11-04"
    assert got["stripe:acct_1own:txn_004"]["payment_ref"] == "Billing - Usage Fee"
    assert "stripe:acct_1own:txn_003:fee" not in got
    assert all(r["journal_id"] == 1 and r["date"] == "2026-11-01" for r in fake.lines())
    assert sales.settings(rsvc)["stripe_account"] == "acct_1Own"
    # a second run, and the tick's: nothing more
    assert stripesync.run(rsvc, "live")["added"] == 0
    sales.save_settings(rsvc, {"stripe_sync": True})
    stripesync.round_(rsvc)
    assert len(fake.lines()) == 6


def test_no_personal_data_in_odoo_the_store_or_the_log(world_, caplog):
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
        stripesync.run(rsvc, "live")
        state["status"] = 403
        with pytest.raises(stripesync.Stop):
            stripesync.plan(rsvc, "live")
        stripesync.failed(rsvc, "live", "rights")
    everything = json.dumps(fake.lines()) + json.dumps(sales.store(rsvc).sync("live"))
    everything += caplog.text + "".join(m.as_string() for m in mailer.SENT)
    assert "lina" not in everything and "@example.org" not in everything.replace(
        "ada@example.org", ""
    )
    assert by_id(fake)["stripe:acct_1own:txn_003"]["payment_ref"] == "Stripe fee"


def test_the_tick_is_off_until_turned_on_and_finds_a_late_refund(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n) for n in range(1, 4)]
    stripesync.round_(rsvc)  # the switch is off: Stripe isn't even asked
    assert not state["asked"] and not fake.lines()
    stripesync.preview(rsvc, "live")
    stripesync.run(rsvc, "live")
    sales.save_settings(rsvc, {"stripe_sync": True})
    # weeks later a new payment, and a refund Stripe dates BEFORE the newest line we made
    state["bts"].append(bt(600))
    stripesync.round_(rsvc)
    state["bts"].append(bt(590, "refund", -10000, -320, source={"id": "re_9"}))
    state["asked"].clear()
    stripesync.round_(rsvc)
    got = by_id(fake)
    assert got["stripe:acct_1own:txn_590"]["amount"] == -100.0
    assert got["stripe:acct_1own:txn_590:fee"]["amount"] == 3.2  # Stripe gives the fee back
    # the tick read from before its newest line, never only from it
    since = int(state["asked"][0]["created[gte]"])
    assert since == T0 - 3600  # the cutoff (midnight in Brussels): nearer than the look-back
    assert len(fake.lines()) == 2 * 5


def test_many_pages_and_a_chunk_odoo_refuses(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n, fee=0) for n in range(1, 231)]
    fake.refuse_ids = {"stripe:acct_1own:txn_150"}
    stripesync.preview(rsvc, "live")
    assert len(state["asked"]) == 3  # 230 transactions, 100 a page
    last = stripesync.run(rsvc, "live")
    # the chunk with the refused line went one by one: only that line is missing
    assert last["added"] == 229 and last["skipped"] == {"refused": 1}
    assert "stripe:acct_1own:txn_150" not in by_id(fake)
    fake.refuse_ids = set()
    assert stripesync.run(rsvc, "live")["added"] == 1  # it stayed due
    assert len(fake.lines()) == 230


def test_odoo_down_halfway_leaves_the_rest_due(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(n, fee=0) for n in range(1, 151)]
    stripesync.preview(rsvc, "live")
    fake.down_at_create = 2  # the second chunk
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.run(rsvc, "live")
    assert stop.value.cause == "odoo_down" and len(fake.lines()) == 100
    assert stripesync.run(rsvc, "live")["added"] == 50


def test_a_key_without_rights_stops_the_sync_with_one_mail(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    stripesync.run(rsvc, "live")
    sales.save_settings(rsvc, {"stripe_sync": True})
    state["status"] = 403
    mailer.SENT.clear()
    stripesync.round_(rsvc)
    assert sales.store(rsvc).sync("live")["error"] == "rights"
    mails = [m for m in mailer.SENT if "Stripe sync" in str(m["Subject"])]
    assert len(mails) == 1
    stripesync.round_(rsvc)  # the next tick waits, and says nothing more
    assert len([m for m in mailer.SENT if "Stripe sync" in str(m["Subject"])]) == 1
    # an hour past the wait: tried again, the same cause is not mailed twice
    st = sales.store(rsvc)
    st.set_sync("live", {**st.sync("live"), "error_at": 1})
    stripesync.round_(rsvc)
    assert len([m for m in mailer.SENT if "Stripe sync" in str(m["Subject"])]) == 1
    state["status"] = 200
    st.set_sync("live", {**st.sync("live"), "error_at": 1})
    state["bts"].append(bt(2))
    stripesync.round_(rsvc)
    assert not sales.store(rsvc).sync("live")["error"] and len(fake.lines()) == 4


def test_the_lock_date_skips_and_reports_without_moving_the_cutoff(world_):
    rsvc, fake, state, _a = world_
    fake.records["res.company"][1]["fiscalyear_lock_date"] = "2026-11-01"
    state["bts"] = [bt(1, fee=0), bt(30, fee=0)]  # 1 Nov (locked) and 2 Nov
    seen = stripesync.preview(rsvc, "live")
    assert seen["count"] == 1 and seen["skipped"] == {"locked": 1}
    last = stripesync.run(rsvc, "live")
    assert last["added"] == 1 and last["skipped"] == {"locked": 1}
    assert sales.settings(rsvc)["stripe_sync_since"] == "2026-11-01"
    fake.records["res.company"][1]["fiscalyear_lock_date"] = False
    assert stripesync.run(rsvc, "live")["added"] == 1  # the accountant reopened: it was due


def test_another_stripe_account_or_currency_is_refused(world_):
    rsvc, fake, state, _a = world_
    state["bts"] = [bt(1)]
    stripesync.preview(rsvc, "live")
    stripesync.run(rsvc, "live")
    state["account"] = "acct_2Other"
    for fn in (stripesync.preview, stripesync.run):
        with pytest.raises(stripesync.Stop) as stop:
            fn(rsvc, "live")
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
    st.set_sync("live", {"preview": {"journal": 1, "cutoff": "2026-11-01", "account": "acct_1Own"}})
    with TestClient(create_app(rsvc)) as c:
        sales.tick(rsvc, force=True)
        assert st.sync("live")["error"] == "rights"
        r = buy(c, PrivateKey(), pay="card")
        assert r.status_code == 201 and r.json()["card_url"].endswith("cs_1")


def test_a_journal_by_name_and_a_new_one_only_on_the_button(world_):
    rsvc, fake, state, _a = world_
    sales.save_settings(rsvc, {"stripe_journal": None})
    assert [j["label"] for j in stripesync.journals(rsvc, "live")] == ["Bank (BNK1)"]
    with pytest.raises(stripesync.Stop):
        stripesync.pick_journal(rsvc, "live", "Nope")
    assert stripesync.pick_journal(rsvc, "live", " bank (bnk1) ")["id"] == 1
    for bad in ("", "x" * 61):
        with pytest.raises(stripesync.Stop) as stop:
            stripesync.create_journal(rsvc, "live", bad)
        assert stop.value.cause == "name"
    made = stripesync.create_journal(rsvc, "live", "Stripe")
    assert fake.records["account.journal"][made["id"]]["type"] == "bank"
    st = sales.settings(rsvc)
    assert st["stripe_journal"] == made["id"] and st["stripe_journal_name"] == "Stripe (STRI)"
    # the same name again picks it: no second journal
    assert stripesync.create_journal(rsvc, "live", "stripe")["id"] == made["id"]
    assert len(fake.records["account.journal"]) == 3
    # another journal than the one previewed: a new preview is needed
    stripesync.preview(rsvc, "live")
    stripesync.pick_journal(rsvc, "live", "Bank")
    assert not stripesync.previewed(rsvc, "live")
    # a Stripe account in another currency gets no journal
    state["currency"] = "usd"
    with pytest.raises(stripesync.Stop) as stop:
        stripesync.create_journal(rsvc, "live", "Dollars")
    assert stop.value.cause == "currency" and len(fake.records["account.journal"]) == 3


def test_the_pages(world_):
    rsvc, fake, state, ada_id = world_
    sales.save_settings(rsvc, {"stripe_journal": None})
    state["bts"] = [bt(1)]
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        t = c.get("/plugins/stripe", headers=H).text
        # the main page: a summary, no form, no webhook address
        assert "<form" not in t.split('class="sales plugins"')[1]
        assert "/plugins/stripe/live" in t and "/plugins/stripe/test" in t
        assert "/plugins/stripe/odoo" in t and "Off: no journal picked" in t
        t = c.get("/plugins/stripe/live", headers=H).text
        assert "https://belfry.belfry.test/hooks/stripe" in t and "hooks/stripe/test" not in t
        assert "Balance transaction sources" in t and "k" * 20 not in t
        assert "hooks/stripe/test" in c.get("/plugins/stripe/test", headers=H).text
        r = c.get("/plugins/stripe/nope", headers=H, follow_redirects=False)
        assert r.status_code == 303
        t = c.get("/plugins/stripe/odoo", headers=H).text
        assert 'value="Bank (BNK1)"' in t and "Sync now" not in t and "Test</h2>" not in t
        # saving a key lands back on that environment's page
        r = post(c, "/plugins/stripe/test", key="rk_test_" + "t" * 24)
        assert r.headers["location"].endswith("/plugins/stripe/test")
        # the journal, a preview, then the run
        r = post(c, "/plugins/stripe/odoo/live/journal", journal="Bank (BNK1)", since="2026-11-01")
        assert r.status_code == 303 and sales.settings(rsvc)["stripe_journal"] == 1
        t = c.get("/plugins/stripe/odoo", headers=H).text
        assert "Sync now</button>" in t and "disabled>Sync now" in t
        post(c, "/plugins/stripe/odoo/live/run")
        assert not fake.lines()  # no preview yet
        post(c, "/plugins/stripe/odoo/live/switch", on="1")
        assert not sales.settings(rsvc)["stripe_sync"]  # never synced by hand yet
        post(c, "/plugins/stripe/odoo/live/preview")
        t = c.get("/plugins/stripe/odoo", headers=H).text
        assert "2 lines would be added" in t and "total 96.80" in t
        assert "did not come from this belfry" in t and "disabled>Sync now" not in t
        post(c, "/plugins/stripe/odoo/live/run")
        assert len(fake.lines()) == 2
        t = c.get("/plugins/stripe/odoo", headers=H).text
        assert "2 lines added" in t
        post(c, "/plugins/stripe/odoo/live/switch", on="1")
        assert sales.settings(rsvc)["stripe_sync"]
        assert "On · Bank (BNK1)" in c.get("/plugins/stripe", headers=H).text
        # a refusal is a state on the page, in fixed words
        state["status"] = 403
        post(c, "/plugins/stripe/odoo/live/preview")
        t = c.get("/plugins/stripe/odoo", headers=H).text
        assert "may not read the balance" in t and SECRET_MAIL not in t
        # without the csrf, or as a member, nothing happens
        r = c.post("/plugins/stripe/odoo/live/switch", data={"on": ""}, headers=H)
        assert sales.settings(rsvc)["stripe_sync"]
        _bob, bob_id = person(rsvc, "bob@example.org", "Bob")
        signed_in(c, rsvc, bob_id)
        assert c.get("/plugins/stripe/odoo", headers=H).status_code == 403
        post(c, "/plugins/stripe/odoo/live/create", name="Mine")
        assert len(fake.records["account.journal"]) == 2
