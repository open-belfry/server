"""Public forms (formguard.py, SRV-141, docs/public-forms.md): the proof of work and the cap a
day on confirmation mails to addresses nobody has proven."""

# ruff: noqa: F811
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import formguard, mailer, sales, webthreads
from belfry_onboarding.app import create_app
from belfry_onboarding.settings import Settings

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_noodoo import fete, plain  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_site_sessions import site  # noqa: F401 — fixtures
from .test_testers import envs  # noqa: F401 — fixtures
from .test_ticket_sales import fair  # noqa: F401 — fixtures
from .test_webthreads import MEMBER, setting
from .test_webthreads import world as threads  # noqa: F401 — fixtures

CHECK = formguard.check  # conftest turns it off for every other test
FORM = {"title": "Hello", "text": "Hi.", "name": "Test User", "email": "stranger@example.org"}


@pytest.fixture(autouse=True)
def guard(monkeypatch):
    monkeypatch.setattr(formguard, "check", CHECK)
    monkeypatch.setattr(formguard, "BITS", 8)
    formguard._used.clear()
    webthreads._pending_mem.clear()
    told = []
    monkeypatch.setattr(formguard, "_tell", lambda svc, most: told.append(most))
    return told


def solve(challenge: str) -> str:
    bits = int(challenge.split(".")[1])
    for n in range(10**7):
        h = hashlib.sha256(f"{challenge}:{n}".encode()).digest()
        if int.from_bytes(h, "big") >> (256 - bits) == 0:
            return f"{challenge}:{n}"
    raise AssertionError("not solved")


def pow_of(page: str) -> str:
    return solve(re.search(r'data-challenge="([^"]+)"', page).group(1))


# ── the proof ───────────────────────────────────────────────────────────────────────────────
def test_a_proof_is_for_one_form_one_time_and_a_while(services, monkeypatch):
    good = solve(formguard.challenge(services, "offers"))
    assert not formguard.check(services, "apply", good)  # another form's
    assert formguard.check(services, "offers", good)
    assert not formguard.check(services, "offers", good)  # used
    # the same challenge with another number that works is the same challenge
    challenge, n = good.split(":")
    again = next(
        f"{challenge}:{i}"
        for i in range(int(n) + 1, 10**6)
        if hashlib.sha256(f"{challenge}:{i}".encode()).digest()[0] == 0
    )
    assert not formguard.check(services, "offers", again)
    old = solve(formguard.challenge(services, "offers"))
    now = time.time()
    monkeypatch.setattr(formguard.time, "time", lambda: now + formguard.LIFE + 2)
    assert not formguard.check(services, "offers", old)


def test_a_forged_or_unsolved_proof_is_refused(services):
    c = formguard.challenge(services, "offers")
    exp, bits, rand, mac = c.split(".")
    wrong = next(f"{c}:{i}" for i in range(100) if hashlib.sha256(f"{c}:{i}".encode()).digest()[0])
    for bad in (
        None,
        7,
        "",
        "-",
        c,
        wrong,
        "x" * 10000,
        solve(f"{int(exp) + 999}.{bits}.{rand}.{mac}"),  # a longer life
        f"{exp}.00.{rand}.{mac}:1",  # no work at all
        solve(f"{exp}.{bits}.{rand}.{'A' * 22}"),
    ):
        assert not formguard.check(services, "offers", bad), bad
    assert formguard.check(services, "offers", solve(c))  # none of those used it up


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_pages_script_finds_a_proof_the_server_takes(services, monkeypatch):
    monkeypatch.setattr(formguard, "BITS", 16)
    c = formguard.challenge(services, "page:ideas")
    assert len(c) == 45  # with ":" and nine digits: one block of SHA-256
    js = Path(formguard.__file__).parent / "static" / "formproof.js"
    run = f"require({str(js)!r}).solve({c!r}, 16, p => console.log(p))"
    out = subprocess.run(
        ["node", "-e", run], capture_output=True, text=True, timeout=60, check=True
    )
    assert formguard.check(services, "page:ideas", out.stdout.strip())


# ── the belfry's own pages ──────────────────────────────────────────────────────────────────
def test_a_channels_page_wants_the_proof(threads):
    svc, relay = threads
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        setting(relay, MEMBER, at=11)
        before = len(mailer.SENT)
        for proof in ({}, {"pow": "nonsense"}):
            r = c.post("/ideas", data={**FORM, **proof})
            assert formguard.NOT_PROVEN in r.text and 'value="Hello"' in r.text
        assert len(mailer.SENT) == before
        assert not webthreads._params_under(svc, "belfry.web.pending.")
        good = pow_of(r.text)  # the refused page has a fresh one
        assert "Check your e-mail" in c.post("/ideas", data={**FORM, "pow": good}).text
        assert len(mailer.SENT) == before + 1
        r = c.post("/ideas", data={**FORM, "email": "b@example.org", "pow": good})
        assert formguard.NOT_PROVEN in r.text and len(mailer.SENT) == before + 1


def test_the_page_to_join_wants_the_proof(client, odoo):
    form = {"name": "Carol", "email": "carol@example.org", "motivation": "Mesh."}
    page = client.get("/apply")
    assert page.headers["cache-control"] == "no-store"
    r = client.post("/apply", data=form)
    assert r.status_code == 400 and formguard.NOT_PROVEN in r.text
    assert not odoo.tables["belfry.application"]
    r = client.post("/apply", data={**form, "pow": pow_of(page.text)})
    assert r.status_code == 200 and len(odoo.tables["belfry.application"]) == 1


def test_an_invites_page_wants_the_proof_but_not_the_caps_leave(rsvc):
    rsvc.settings.confirm_mails_per_day = 0
    made = rsvc.odoo.call(
        "belfry.invite", "belfry_steward_create", ["admin@belfry.test", "", "Ada"]
    )
    path, form = f"/invite/{made['token']}", {"name": "Bo", "email": "bo@example.org"}
    mailer.SENT.clear()
    with TestClient(create_app(rsvc)) as c:
        assert c.post(path, data=form, follow_redirects=False).status_code == 303
        page = c.get(path).text
        assert formguard.NOT_PROVEN in page and not mailer.SENT
        c.post(path, data={**form, "pow": pow_of(page)}, follow_redirects=False)
        assert [m["To"] for m in mailer.SENT] == ["bo@example.org"]


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def test_an_api_call_may_send_a_proof_and_must_where_the_belfry_says_so(client, services, odoo):
    form = {"email": "carol@example.org", "motivation": "Mesh."}
    got = client.get("/api/form-challenge?form=apply")
    assert got.headers["cache-control"] == "no-store"
    got = got.json()
    assert set(got) == {"form", "challenge", "bits", "life", "required"}
    assert got["required"] is False and got["life"] == 1800
    r = client.get("/api/form-challenge?form=page:apply")
    assert r.status_code == 422 and r.json()["error"] == "invalid"
    # not asked for: as before; one that is sent has to hold
    assert client.post("/api/apply", json=form).status_code == 200
    r = client.post("/api/apply", json={**form, "pow": "nonsense"})
    assert r.status_code == 422 and r.json()["error"] == "pow_invalid"
    services.settings.form_proof_required = True
    r = client.post("/api/apply", json=form)
    assert r.status_code == 422 and r.json()["error"] == "pow_needed"
    assert len(odoo.tables["belfry.application"]) == 1
    r = client.post("/api/apply", json={**form, "pow": solve(got["challenge"])})
    assert r.status_code == 200
    r = client.post("/api/apply", json={**form, "pow": solve(got["challenge"])})
    assert r.status_code == 422 and r.json()["error"] == "pow_invalid"
    r = client.post("/follow", data={"email": "x@example.org"})
    assert r.status_code == 422 and formguard.NOT_PROVEN in r.text


OFFER = {"type": "enquiry", "name": "Eve", "email": "eve@example.org", "offer": "Hello?"}


def test_offers_are_capped_and_may_need_a_proof(site, guard):
    rsvc, _w, _ada = site
    rsvc.settings.confirm_mails_per_day = 1
    with TestClient(create_app(rsvc)) as c:
        rsvc.settings.form_proof_required = True
        r = call(c, PrivateKey(), "/offers", OFFER)
        assert r.status_code == 422 and r.json()["error"] == "pow_needed", r.text
        rsvc.settings.form_proof_required = False
        r = call(c, PrivateKey(), "/offers", OFFER)
        assert r.status_code == 201, r.text
        r = call(c, PrivateKey(), "/offers", {**OFFER, "email": "stranger@example.org"})
        assert r.status_code == 429
        assert r.json() == {"error": "too_many_today", "message": formguard.FULL}
        assert not [m for m in mailer.SENT if m["To"] == "stranger@example.org"]


def test_a_free_order_that_waits_for_its_link_is_capped_too(shop):
    rsvc, _ada = shop[0], shop[1]
    sales.save_product(
        rsvc,
        {
            "id": "gift",
            "name": "Gift",
            "tier": "member",
            "vat_rate": 0,
            "on_sale": True,
            "prices": [{"from": None, "until": None, "amount": 0}],
        },
    )
    rsvc.settings.confirm_mails_per_day = 0
    body = {"product": "gift", "name": "Eve", "email": "eve@example.org", "pay": "card"}
    with TestClient(create_app(rsvc)) as c:
        r = call(c, PrivateKey(), "/checkout", body)
        assert r.status_code == 429 and r.json()["error"] == "too_many_today", r.text
        assert not sales.store(rsvc).orders()
        rsvc.settings.confirm_mails_per_day = 1
        r = call(c, PrivateKey(), "/checkout", body)
        assert r.status_code == 201 and r.json()["state"] == "confirm", r.text


# ── the cap ─────────────────────────────────────────────────────────────────────────────────
def test_the_cap_is_a_day_long_and_told_once(threads, guard, monkeypatch, caplog):
    svc, relay = threads
    svc.settings.confirm_mails_per_day = 2
    monkeypatch.setattr(formguard, "check", lambda *a: True)
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        setting(relay, MEMBER, at=11)

        def send(who):
            return c.post("/ideas", data={**FORM, "email": f"{who}@example.org"}).text

        before = len(mailer.SENT)
        assert "Check your e-mail" in send("a") and "Check your e-mail" in send("b")
        for who in "cde":
            page = send(who)
            assert formguard.FULL in page and 'value="Hello"' in page
        assert len(mailer.SENT) == before + 2
        assert len(webthreads._params_under(svc, "belfry.web.pending.")) == 2
        r = c.post("/follow", data={"email": "f@example.org"})
        assert r.status_code == 429 and formguard.FULL in r.text
        r = c.post("/api/apply", json={"email": "g@example.org", "motivation": "x"})
        assert r.status_code == 429 and r.json()["error"] == "too_many_today"
        assert len(mailer.SENT) == before + 2
        assert guard == [2]
        assert len([x for x in caplog.records if "used up" in x.getMessage()]) == 1
        # an address an account holds goes on, and counts for nothing
        svc.odoo.create(
            "res.partner", {"name": "Mia", "email": "mia@example.org", "belfry_npub": "npub1x"}
        )
        assert "Check your e-mail" in send("mia")
        # an address somebody only typed in /follow is not an account's
        assert not webthreads._known_address(svc, "f@example.org")
        tomorrow = formguard.dt.datetime.now(formguard.dt.UTC) + formguard.dt.timedelta(days=1)

        class Later(formguard.dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return tomorrow

        monkeypatch.setattr(formguard.dt, "datetime", Later)
        formguard.count(svc)
        formguard.count(svc)
        with pytest.raises(formguard.DayFull):
            formguard.count(svc)


def test_the_admins_mail_says_nothing_of_what_was_typed(services, monkeypatch):
    from belfry_onboarding import agentrequests

    monkeypatch.undo()
    monkeypatch.setattr(agentrequests, "admins", lambda svc: [{"email": "ada@example.org"}])
    mailer.SENT.clear()
    formguard._tell(services, 100)
    [m] = mailer.SENT
    assert m["To"] == "ada@example.org"
    assert "CONFIRM_MAILS_PER_DAY" in m.get_body(("plain",)).get_content()


def test_the_settings_arrive_as_text(monkeypatch):
    monkeypatch.setenv("HOOK_TOKEN", "x")

    def made(cap, proof):
        monkeypatch.setenv("CONFIRM_MAILS_PER_DAY", cap)
        monkeypatch.setenv("FORM_PROOF_REQUIRED", proof)
        s = Settings(_env_file=None)
        return s.confirm_mails_per_day, s.form_proof_required

    assert made("100", "0") == (100, False)
    assert made("", "") == (100, False)
    assert made(" 250 ", "1") == (250, True)
    assert made("0", "true") == (0, True)
    for bad in ("-1", "many"):
        with pytest.raises(ValueError):
            made(bad, "0")
