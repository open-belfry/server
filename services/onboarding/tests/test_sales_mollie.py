"""Online payments through Mollie (salesmollie.py): a payment per order, the hook that reads it
back from Mollie, and the same settling rules as Stripe (sales.settle_card)."""

# ruff: noqa: F811
from __future__ import annotations

import json
import re

import httpx
import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import plugins, sales
from belfry_onboarding import salesmollie as sales_m
from belfry_onboarding.app import create_app

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import buy, shop  # noqa: F401 — fixtures
from .test_sales_console import H, admin, post, signed_in  # noqa: F401 — admin: fixture
from .test_sales_noodoo import plain  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures

LIVE_KEY = "live_" + "m" * 30
TEST_KEY = "test_" + "m" * 30


@pytest.fixture
def mollie(plain, router):
    """``plain`` (no Odoo) with Mollie as the way to pay: a fake Mollie keeps the payments it
    made, by id, and answers them back; Stripe is not set."""
    rsvc = plain[0]
    sales.set_secret(rsvc, "stripe_key", None)
    sales.set_secret(rsvc, "mollie_key", TEST_KEY)  # production with a test key: test payments
    rsvc.settings.console_url = "https://belfry.belfry.test"
    payments: dict[str, dict] = {}
    seen: list[httpx.Request] = []

    def create(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        pid = f"tr_test{len(payments) + 1:04d}"
        payments[pid] = {
            "id": pid,
            "mode": "test",
            "status": "open",
            "amount": body["amount"],
            "metadata": body["metadata"],
            "expiresAt": "2099-01-01T00:00:00+00:00",
            "_links": {"checkout": {"href": f"https://www.mollie.com/checkout/{pid}"}},
        }
        return httpx.Response(201, json=payments[pid])

    def read(request: httpx.Request) -> httpx.Response:
        pid = request.url.path.rsplit("/", 1)[-1]
        if pid not in payments:
            return httpx.Response(404, json={"title": "Not Found"})
        if request.method == "DELETE":
            payments[pid]["status"] = "canceled"
        return httpx.Response(200, json=payments[pid])

    router.post("https://api.mollie.com/v2/payments").mock(side_effect=create)
    router.route(url__regex=r"https://api\.mollie\.com/v2/payments/tr_\w+").mock(side_effect=read)
    return rsvc, payments, seen


def hook(c, pid: str, env: str = "live"):
    path = "/hooks/mollie" + ("/test" if env == "test" else "")
    return c.post(path, data={"id": pid}, headers=H)


def test_money_both_ways():
    assert [sales_m.money(x) for x in (0, 5, 6050, 20000)] == ["0.00", "0.05", "60.50", "200.00"]
    assert [sales_m.cents(x) for x in ("60.50", "200.00", "1", "1.5", None)] == [
        6050,
        20000,
        -1,
        -1,
        -1,
    ]


def test_a_pass_paid_through_mollie(mollie, keycast):
    rsvc, payments, seen = mollie
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        assert c.get("/api/v1/products", headers=H).json()["can_sell"] is True
        r = buy(c, me)
        assert r.status_code == 201, r.text
        got = r.json()
        oid = got["order"]
        (pid,) = payments
        assert got["card_url"] == f"https://www.mollie.com/checkout/{pid}"
        sent = json.loads(seen[-1].content)
        assert sent["amount"] == {"currency": "EUR", "value": "200.00"}
        assert sent["metadata"] == {"belfry_order": oid}
        assert sent["webhookUrl"] == "https://belfry.belfry.test/hooks/mollie"
        assert sent["redirectUrl"].endswith(f"?order={oid}")
        assert seen[-1].headers["Authorization"] == f"Bearer {TEST_KEY}"
        assert seen[-1].headers["Idempotency-Key"] == f"belfry-{oid}-1"
        o = sales.store(rsvc).order(oid)
        assert o["stripe"]["provider"] == "mollie" and o["stripe"]["id"] == pid
        # still open: nothing happens
        assert hook(c, pid).json()["result"] == "open"
        assert sales.store(rsvc).order(oid)["state"] == "pending"
        # paid at Mollie: the hook reads it back and the pass opens
        payments[pid]["status"] = "paid"
        assert hook(c, pid).json()["result"] == "paid"
        o = sales.store(rsvc).order(oid)
        assert o["state"] == "active" and o["paid"]["how"] == "card"
        assert o["paid"]["session"] == pid and o["paid"]["amount"] == 20000
        # Mollie calls again: nothing twice
        assert hook(c, pid).json()["result"] == "paid"
        assert sales.store(rsvc).order(oid)["flags"] in (None, [])


def test_mollie_payments_that_dont_match_open_nothing(mollie, keycast):
    rsvc, payments, _seen = mollie
    with TestClient(create_app(rsvc)) as c:
        oid = buy(c, PrivateKey()).json()["order"]
        (pid,) = payments
        payments[pid].update(status="paid", amount={"currency": "EUR", "value": "1.00"})
        assert hook(c, pid).json()["result"] == "mismatch"
        o = sales.store(rsvc).order(oid)
        assert o["state"] == "pending" and "mollie_mismatch" in o["flags"]
        # a live-mode payment on the test hook, a test one on a production hook with a live key
        payments[pid].update(amount={"currency": "EUR", "value": "200.00"})
        sales.set_secret(rsvc, "mollie_key", TEST_KEY, "test")
        assert hook(c, pid, "test").json()["result"] == "wrong_env"  # a live order
        payments[pid]["mode"] = "live"
        assert hook(c, pid, "test").json()["result"] == "wrong_mode"
        payments[pid]["mode"] = "test"
        sales.set_secret(rsvc, "mollie_key", LIVE_KEY)
        assert hook(c, pid).json()["result"] == "wrong_mode"
        # nobody's payments, made-up ids, and junk
        assert hook(c, "tr_nobodys0001").json()["result"] == "unknown_payment"
        assert hook(c, "../etc/passwd").json()["result"] == "invalid"
        assert sales.store(rsvc).order(oid)["state"] == "pending"


def test_mollie_refusing_leaves_the_transfer(mollie, router, keycast):
    rsvc, _payments, _seen = mollie
    sales.save_settings(
        rsvc,
        {"bank_holder": "The Village", "bank_iban": "BE68539007547034", "bank_bic": "GKCCBEBB"},
    )
    router.post("https://api.mollie.com/v2/payments").mock(
        return_value=httpx.Response(422, json={"title": "Unprocessable Entity"})
    )
    with TestClient(create_app(rsvc)) as c:
        got = buy(c, PrivateKey()).json()
        o = sales.store(rsvc).order(got["order"])
        assert got.get("card_url") is None
        assert "card_failed" in o["flags"] and o["step"] == "wait"
        assert "Mollie refused" in o["error"]


def test_mollie_is_used_over_stripe_and_the_console_checks_keys(mollie):
    rsvc = mollie[0]
    sales.set_secret(rsvc, "stripe_key", "rk_test_" + "k" * 24)
    assert sales.card_module(rsvc, "live").__name__.endswith("salesmollie")
    sales.set_secret(rsvc, "mollie_key", None)
    assert sales.card_module(rsvc, "live").__name__.endswith("salesstripe")
    assert plugins.mollie_refusal(TEST_KEY, "live") == "mollie_test_in_live"
    assert plugins.mollie_refusal(LIVE_KEY, "test") == "mollie_live_in_test"
    assert plugins.mollie_refusal("sk_live_abc", "live") == "mollie_bad"
    assert plugins.mollie_refusal(LIVE_KEY, "live") == ""
    assert re.search(r"Stripe set, Mollie not set", sales.status_line(rsvc))


def test_the_console_keeps_the_mollie_key_write_only(admin, world):
    rsvc, ada_id = admin
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, ada_id)
        assert "Not set up" in c.get("/plugins", headers=H).text
        post(c, "/plugins/mollie/live", key="live_" + "a" * 26 + "ZZ99")
        t = c.get("/plugins/mollie", headers=H).text
        assert "··· ZZ99" in t and "a" * 26 not in t and "/hooks/mollie" in t
        assert "Live" in c.get("/plugins", headers=H).text
        # a test key never goes into production
        post(c, "/plugins/mollie/live", key=TEST_KEY)
        assert "Production takes a live key" in c.get("/plugins/mollie", headers=H).text
        assert sales.secret(rsvc, "mollie_key").endswith("ZZ99")
        post(c, "/plugins/clear", secret="mollie_key", env="live", back="mollie")
        assert not sales.secret_state(rsvc, "mollie_key")["set"]
