"""The belfry's own tests (selftests.py, docs/tests.md): the three that come with a belfry run
against the app itself, mail nobody, leave nothing, and are recorded as a thread and a message;
a failed blocking one stops a website version or an update."""

# ruff: noqa: F811
from __future__ import annotations

import asyncio
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import (
    followers,
    homepage,
    mailer,
    sales,
    selftests,
    website,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.groups_members import signed

from .conftest import HOOK_TOKEN
from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import person, world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_console import CSRF, H, post, signed_in
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_testers import TESTER, envs, make_tester  # noqa: F401
from .test_ticket_sales import fair, tk  # noqa: F401 — fixtures

AUTH = {"Authorization": f"Bearer {HOOK_TOKEN}"}


def go(app, *names, by="a test"):
    return asyncio.run(selftests.run(app, list(names) or None, by))


def steps(res):
    return {s.title: s.status for s in res.steps}


@pytest.fixture(autouse=True)
def _fresh():
    selftests._running.update(at=0.0, names=[])
    mailer.SENT.clear()
    yield
    assert not mailer._watched  # no run leaves an address watched


class Relay:
    """The groups relay, as far as the record needs it."""

    def __init__(self):
        self.key = PrivateKey()
        self.events: list[dict] = []

    def sign(self, template):
        return signed(self.key, template)

    def publish(self, event, sign):
        self.events.append(event)

    def query(self, filters, sign):
        out = []
        for e in self.events:
            for f in filters:
                tags = {(t[0], t[1]) for t in e["tags"] if len(t) > 1}
                if (
                    e["kind"] in f.get("kinds", [e["kind"]])
                    and e["id"] in f.get("ids", [e["id"]])
                    and all(
                        any((k[1:], v) in tags for v in vals)
                        for k, vals in f.items()
                        if k.startswith("#")
                    )
                ):
                    out.append(e)
                    break
        return out


@pytest.fixture
def grelay(monkeypatch):
    r = Relay()
    monkeypatch.setattr(followers, "_relay", lambda svc: (r, r.sign))
    return r


# ── the mailer never hands a test's mail to a provider ──────────────────────────────────────
def test_a_watched_address_gets_its_mail_kept_and_nobody_else_gets_a_copy(settings):
    m = mailer.Mailer(settings)
    mailer.watch("Tess@Example.org")
    try:
        assert m.send("tess@example.org", "Hello", ["text"], cc="hello@example.org") is True
        assert m.send_html("tess@example.org", "Again", "<p>x</p>", {}) is True
        assert [str(x["Subject"]) for x in mailer.caught("tess@example.org")] == ["Hello", "Again"]
        assert not mailer.SENT
    finally:
        assert len(mailer.unwatch("tess@example.org")) == 2
    # nobody's address is never given to a provider, watched or not
    assert m.send("x@belfry-tests.invalid", "Hello", ["text"]) is False
    assert not mailer.SENT
    assert not selftests.quiet("x@belfry-tests.invalid")


# ── the three tests, on the app itself ──────────────────────────────────────────────────────
def test_following_passes_and_leaves_nothing(rsvc):
    rsvc.settings.public_url = "https://belfry.test"
    people = len(rsvc.odoo.search_read("res.partner", [], ["id"]))
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "follow")
    assert res.status == "passed", res.steps
    assert set(steps(res).values()) == {"passed"} and len(res.steps) == 5
    assert not rsvc.odoo.search_read("belfry.follower", [], ["id"])
    assert len(rsvc.odoo.search_read("res.partner", [], ["id"])) == people
    assert not mailer.SENT  # nothing went the way real mail goes
    # kept for the console's page
    last = selftests.last(rsvc)["follow"]
    assert last["status"] == "passed" and last["by"] == "a test"


def test_following_passes_where_the_forms_ask_for_a_proof(rsvc):
    # OSV, 2026-12-28: FORM_PROOF_REQUIRED was turned on and the test, which sent none, held every deploy
    rsvc.settings.public_url = "https://belfry.test"
    rsvc.settings.form_proof_required = True
    rsvc.settings.confirm_mails_per_day = 0  # and a robot has used up the day
    with TestClient(create_app(rsvc)) as c:
        # everybody else: no proof is refused, and the day's cap holds on both ways in
        assert c.post("/follow", data={"email": "ana@example.org"}).status_code == 422
        r = c.post("/api/follow", json={"email": "ana@example.org"})
        assert (r.status_code, r.json()["error"]) == (429, "too_many_today")
        (res,) = go(c.app, "follow")
    assert res.status == "passed", res.steps


def test_applying_passes_tells_nobody_and_leaves_nothing(rsvc, published, monkeypatch):
    rsvc.settings.public_url = "https://belfry.test"
    told = []
    monkeypatch.setattr("belfry_onboarding.guestapply._push", lambda *a, **k: told.append(a))
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "apply")
    assert res.status == "passed", res.steps
    got = steps(res)
    assert got["A wrong code is refused"] == "passed"
    assert got["The stewards have it in their list"] == "passed"
    assert not rsvc.odoo.search_read("belfry.application", [], ["id"])
    assert not rsvc.odoo.search_read("belfry.key.code", [], ["id"])
    assert not [
        p
        for p in rsvc.odoo.search_read("res.partner", [], ["email"])
        if "invalid" in (p["email"] or "")
    ]
    assert not told and not published and not mailer.SENT


def test_a_step_that_fails_ends_the_test_in_plain_words(rsvc, monkeypatch):
    rsvc.settings.public_url = "https://belfry.test"
    monkeypatch.setattr(mailer, "caught", lambda address: [])
    monkeypatch.setattr(selftests, "MAIL_WAIT", 0.2)
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "follow")
    assert res.status == "failed"
    assert res.steps[-1].title == "A confirmation mail is written"
    assert res.steps[-1].words == "No mail was written for the address."
    assert len(res.steps) == 2  # what follows is not tried
    assert not rsvc.odoo.search_read("belfry.follower", [], ["id"])


def test_tickets_a_testers_order_in_the_test_environment_then_cancelled(fair, keycast):
    rsvc, w, ada, live_odoo, test_odoo, made = fair
    tk(w, ada, "day", "Day ticket", ["price", "50", "EUR"], ["vat", "21"])
    people = len(rsvc.odoo.search_read("res.partner", [], ["id"]))
    with TestClient(create_app(rsvc)) as c:
        mailer.SENT.clear()
        # no tester yet: the test makes its own for the run, and takes it away again
        (res,) = go(c.app, "tickets")
        assert res.status == "passed", res.steps
        buy = next(s for s in res.steps if s.title.startswith("A ticket can be bought"))
        assert buy.status == "passed" and "a tester made for this run" in buy.words
        (o,) = sales.store(rsvc).orders()
        assert o["state"] == "cancelled" and sales.env_of(o) == "test"
        assert o["email"].endswith("@belfry-tests.invalid")
        assert len(rsvc.odoo.search_read("res.partner", [], ["id"])) == people
        assert not rsvc.odoo.search_read("belfry.pass", [["selftest", "=", True]], ["id"])
        assert not live_odoo.records.get("account.move") and not mailer.SENT
        # an address of the tests' that is no tester's can never order (a browser agent's guard)
        from belfry_onboarding.holder_invites import ApiError

        with pytest.raises(ApiError) as refused:
            sales.checkout(
                rsvc,
                "a" * 64,
                {"ticket": o["ticket"], "email": "visitor-1@belfry-tests.invalid", "name": "V"},
            )
        assert refused.value.error == "test_only"
        make_tester(rsvc)
        mailer.SENT.clear()
        (res,) = go(c.app, "tickets")
    assert res.status == "passed", res.steps
    got = steps(res)
    assert got["A ticket can be bought in the test environment"] == "passed"
    assert got["The test order is cancelled"] == "passed"
    (o,) = [  # the belfry's own tester this time
        o for o in sales.store(rsvc).orders() if not o["email"].endswith("@belfry-tests.invalid")
    ]
    assert o["state"] == "cancelled" and sales.env_of(o) == "test"
    assert made[-1]["auth"].endswith("T" * 24)  # Stripe's test key, never production's
    assert not live_odoo.records.get("account.move")
    assert not mailer.SENT  # the tester got no mail from the run
    assert not sales.store(rsvc).due_mails()


def test_with_odoo_as_the_register_every_test_is_skipped(services):
    with TestClient(create_app(services)) as c:
        got = go(c.app)
    assert [r.status for r in got] == ["skipped"] * 4


# ── the record: a thread per test, a message per run ────────────────────────────────────────
def test_a_run_is_a_message_in_the_tests_thread(rsvc, grelay):
    relay = grelay
    res = selftests.Result(
        "follow",
        "failed",
        [
            selftests.Step("The website's form takes an address", "passed"),
            selftests.Step("A confirmation mail is written", "failed", "No mail was written."),
        ],
        1.2,
        int(time.time()),
        "Ada",
    )
    selftests.record(rsvc, res)
    kinds = [e["kind"] for e in relay.events]
    assert kinds[:2] == [9007, 9002] and kinds[-2:] == [9, 1111]
    meta = relay.events[1]
    assert ["closed"] in meta["tags"] and ["h", "tests"] in meta["tags"]
    root, run = relay.events[-2:]
    assert ["l", "follow", "belfry/test"] in root["tags"] and ["h", "tests"] in root["tags"]
    assert ["l", "failed", "belfry/test-status"] in run["tags"]
    assert ["E", root["id"], "", root["pubkey"]] in run["tags"] and ["K", "9"] in run["tags"]
    assert run["content"].startswith("**Failed** in 1.2 s · run by Ada")
    assert "✗ A confirmation mail is written: No mail was written." in run["content"]
    assert res.thread == root["id"] and res.event == run["id"]
    assert selftests.thread_url(rsvc, res.thread).endswith(f"/#/c/tests/thread/{root['id']}")
    # the next run answers in the same thread; the group is not made again
    n = len(relay.events)
    res2 = selftests.record(rsvc, selftests.Result("follow", "passed", [], 0.5, 1, "Ada"))
    assert res2.thread == root["id"] and [e["kind"] for e in relay.events[n:]] == [1111]
    assert selftests.last(rsvc)["follow"]["status"] == "passed"


# ── before a website version or an update ───────────────────────────────────────────────────
def failing(monkeypatch, *names):
    if names and isinstance(names[0], dict):
        names = names[0]

    async def run(app, wanted=None, by="", before="", **limits):
        return [
            selftests.Result(
                n,
                names[n] if isinstance(names, dict) else "failed" if n in names else "passed",
                [],
                0.1,
                1,
                by,
            )
            for n in selftests.TESTS
        ]

    monkeypatch.setattr(selftests, "run", run)


def test_a_failed_blocking_test_stops_it_until_a_steward_allows_it(rsvc, monkeypatch):
    rsvc.settings.tests_before = "website update"
    rsvc.settings.console_url = "https://belfry.belfry.test"
    with TestClient(create_app(rsvc)) as c:
        failing(monkeypatch, "follow", "tickets")
        selftests.set_blocking(rsvc, "tickets", False)
        out = asyncio.run(selftests.gate(c.app, "update"))
        assert out["blocked"] == ["follow"] and out["warned"] == ["tickets"]
        assert "Anyone can subscribe to public updates" in out["message"]
        assert "belfry tests allow update" in out["message"]
        assert "belfry.belfry.test/tests" in out["message"]
        # the website's own publishing stops with the same words
        with pytest.raises(homepage.HomepageError, match="belfry tests allow website"):
            asyncio.run(website.publish_from(rsvc, "0" * 64, "site", "Ada"))
        # the command line, through the service: allow, once
        r = c.post("/internal/tests/allow", json={"what": "update"})
        assert r.status_code == 401
        assert c.post("/internal/tests/allow", json={"what": "x"}, headers=AUTH).status_code == 422
        assert (
            c.post("/internal/tests/allow", json={"what": "update"}, headers=AUTH).status_code
            == 200
        )
        r = c.post("/internal/tests/run", json={"before": "update"}, headers=AUTH)
        assert r.json()["blocked"] == [] and r.json()["allowed"] is True
        r = c.post("/internal/tests/run", json={"before": "update"}, headers=AUTH)
        assert r.json()["blocked"] == ["follow"]
        # an allowance that waited too long is no allowance
        selftests.allow(rsvc, "update", now=time.time() - 2 * selftests.ALLOW_SECONDS)
        assert asyncio.run(selftests.gate(c.app, "update"))["blocked"] == ["follow"]
        # nothing failed, or only what warns: it goes ahead
        failing(monkeypatch, "tickets")
        out = asyncio.run(selftests.gate(c.app, "website"))
        assert out["ran"] and not out["blocked"] and out["warned"] == ["tickets"]
        # turned off for this belfry (TESTS_BEFORE): nothing runs
        rsvc.settings.tests_before = "off"
        assert asyncio.run(selftests.gate(c.app, "update")) == {
            "ran": False,
            "blocked": [],
            "warned": [],
            "allowed": False,
        }


def test_the_setting_as_the_environment_gives_it():
    class S:
        tests_before = "website update"

    class Svc:
        settings = S()

    assert selftests.wanted_before(Svc, "website") and selftests.wanted_before(Svc, "update")
    S.tests_before = "update"
    assert not selftests.wanted_before(Svc, "website")
    S.tests_before = ""
    assert not selftests.wanted_before(Svc, "update")


def test_a_skipped_test_never_blocks_and_never_warns(rsvc, monkeypatch):
    rsvc.settings.tests_before = "update"
    with TestClient(create_app(rsvc)) as c:
        failing(monkeypatch, dict.fromkeys(selftests.TESTS, "skipped"))
        out = asyncio.run(selftests.gate(c.app, "update"))
    assert out["ran"] and out["blocked"] == [] and out["warned"] == []
    assert not selftests.stopped(rsvc)


# ── the console's page and the command line's way in ────────────────────────────────────────
@pytest.fixture
def desk(rsvc, world, monkeypatch):
    """The console, a steward (Ada) signed in; runs asked for are noted, not run."""
    rsvc.settings.pass_page_oidc_client_secret = "pass-secret"
    rsvc.settings.pass_page_secret = "p" * 32
    started = []
    monkeypatch.setattr(
        selftests, "start", lambda app, names, by: started.append((names, by)) or True
    )
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        yield c, rsvc, world[4], started


def test_the_page_is_the_admins_and_runs_on_a_form_with_its_csrf(desk):
    c, rsvc, ada_id, started = desk
    _bob, bob_id = person(rsvc, "bob@example.org", "Bob")
    r = c.get("/tests", headers=H, follow_redirects=False)
    assert r.status_code == 303 and "/login" in r.headers["location"]
    signed_in(c, rsvc, bob_id)
    assert c.get("/tests", headers=H).status_code == 403
    assert c.get("/tests/state.json", headers=H).status_code == 401
    assert post(c, "/tests/run").status_code == 303 and not started
    signed_in(c, rsvc, ada_id)
    page = c.get("/tests?x=<b>shown</b>", headers=H).text
    # the board's words (console/tests)
    for words in (
        "Run all",
        "Run by themselves before the belfry is updated or the website published, and by hand.",
        "Defaults · 4",
        "Subscribe to updates",
        "Apply to join",
        "Buy a ticket",
        "<b>Blocking</b> · ",
        "Never run",
        "Add a test",
    ):
        assert words in page, words
    assert "shown" not in page and "Added · " not in page and CSRF in page
    # a form without the csrf does nothing
    r = c.post("/tests/run", data={"csrf": "x" * 16}, headers=H, follow_redirects=False)
    assert r.status_code == 303 and not started
    assert post(c, "/tests/run", test="nope").status_code == 303 and not started
    post(c, "/tests/run", test="apply")
    post(c, "/tests/run")
    assert [s[0] for s in started] == [["apply"], None] and started[0][1]
    # a test opens in the column to the right
    one = c.get("/tests/t/follow", headers=H).text
    for words in (
        "Default test · a thread in #tests (closed)",
        "What it checks",
        "If it fails, the update or the publish waits",
        "Runs",
        "Never run yet.",
        'aria-checked="true"',
    ):
        assert words in one, words
    assert "Change this test" not in one  # a default can't be changed
    assert "Default test" not in c.get("/tests/t/nope", headers=H).text
    assert "Default test" in c.get("/tests/t/follow/edit", headers=H).text  # no form for one
    # the blocking option
    post(c, "/tests/blocking", test="follow", blocking="0")
    assert not selftests.blocking(rsvc, "follow") and selftests.blocking(rsvc, "apply")
    assert 'aria-checked="false"' in c.get("/tests/t/follow", headers=H).text
    post(c, "/tests/blocking", test="follow", blocking="1")
    assert selftests.blocking(rsvc, "follow")
    assert post(c, "/tests/blocking", test="nope", blocking="0").status_code == 303
    # a run shows as its message, with its steps, escaped, and its pictures
    res = selftests.Result(
        "follow", "failed", [selftests.Step("A <step>", "failed", "said & done")], 2, 1, "Ada"
    )
    res.shots = [["imeta", "url https://blossom.belfry.test/abc.jpg", "alt The <page>"]]
    selftests.record(rsvc, res)
    page = c.get("/tests/t/follow", headers=H).text
    assert "A &lt;step&gt;: said &amp; done" in page and "Failed in 2.0 s." in page
    assert 'src="https://blossom.belfry.test/abc.jpg"' in page and "The &lt;page&gt;" in page
    assert "Last run" in c.get("/tests", headers=H).text


def test_while_a_run_goes_on_the_page_says_which_test_and_asks_again(desk):
    c, rsvc, ada_id, _started = desk
    signed_in(c, rsvc, ada_id)
    key = c.get("/tests/state.json", headers=H).json()
    assert key["running"] == 0
    selftests._running.update(
        at=time.time(),
        names=["apply", "tickets"],
        all=["follow", "apply", "tickets"],
        by="Ada",
        started=int(time.time()),
    )
    page = c.get("/tests", headers=H).text
    assert "Running 2 of 3…" in page and "Run all" not in page
    assert "Started by Ada, just now" in page
    assert page.count(">Running</span>") == 1 and page.count(">Waiting</span>") == 1
    assert "data-tests-run=" in page and "/static/tests.js" in page
    now = c.get("/tests/state.json", headers=H).json()
    assert now["running"] == 2 and now["key"] != key["key"]
    assert c.get("/static/tests.js", headers=H).status_code == 200
    assert "Running…" in c.get("/tests/t/apply", headers=H).text


def test_a_stopped_update_says_so_and_a_steward_can_update_anyway(desk, monkeypatch, caplog):
    c, rsvc, ada_id, started = desk
    rsvc.settings.tests_before = "website update"
    _bob, bob_id = person(rsvc, "bob@example.org", "Bob")
    asked = []
    monkeypatch.setattr(
        "belfry_onboarding.console.request_update", lambda settings, by: asked.append(by) or True
    )
    failing(monkeypatch, "tickets")
    out = asyncio.run(selftests.gate(c.app, "update"))
    assert out["blocked"] == ["tickets"] and "update" in selftests.stopped(rsvc)
    signed_in(c, rsvc, ada_id)
    page = c.get("/tests", headers=H).text
    # the board's words (console/tests-blocked)
    assert "Update stopped" in page
    assert (
        "A blocking test failed: Buy a ticket. Fix it and run it again, or a steward can "
        "update anyway." in page
    )
    assert "Run it again" in page and 'href="/tests/anyway/update"' in page
    res = selftests.Result("tickets", "failed", [], 1, int(time.time()), "", before="update")
    selftests.record(rsvc, res)
    selftests._note_gate(rsvc, "update", ["tickets"])
    assert "before the update, stopped it" in c.get("/tests/t/tickets", headers=H).text
    # Run it again: the tests that stopped it
    post(c, "/tests/run", again="update")
    assert started[-1][0] == ["tickets"]
    # Update anyway asks first; nothing from the address is shown
    ask = c.get("/tests/anyway/update", headers=H).text
    assert "Update anyway? The belfry updates although this test failed: Buy a ticket." in ask
    assert 'data-busy-label="Updating…"' in ask and "Cancel" in ask
    assert "Update anyway?" not in c.get("/tests/anyway/<b>x</b>", headers=H).text
    # only a steward, only with the form's csrf
    signed_in(c, rsvc, bob_id)
    post(c, "/tests/anyway", what="update")
    assert not asked and "update" in selftests.stopped(rsvc)
    signed_in(c, rsvc, ada_id)
    c.post("/tests/anyway", data={"csrf": "x" * 16, "what": "update"}, headers=H)
    assert not asked
    with caplog.at_level("WARNING", logger="belfry_onboarding.selftestspage"):
        r = post(c, "/tests/anyway", what="update")
    assert r.status_code == 303 and len(asked) == 1
    assert any(f"partner {ada_id} lets the update go ahead" in m for m in caplog.messages)
    assert "Updating…" in c.get("/tests", headers=H).text
    assert "update" not in selftests.stopped(rsvc)
    assert "Update stopped" not in c.get("/tests", headers=H).text
    # the same as `belfry tests allow`: the next run before the update stops nothing, once
    out = asyncio.run(selftests.gate(c.app, "update"))
    assert out["allowed"] is True and out["blocked"] == []
    assert asyncio.run(selftests.gate(c.app, "update"))["blocked"] == ["tickets"]
    # nothing stopped: nothing to let through
    post(c, "/tests/anyway", what="website")
    assert len(asked) == 1
    # a website version: allowed, and the steward approves it again
    asyncio.run(selftests.gate(c.app, "website"))
    assert "Website update stopped" in c.get("/tests", headers=H).text
    assert "Publish anyway?" in c.get("/tests/anyway/website", headers=H).text
    post(c, "/tests/anyway", what="website")
    assert "approve it again" in c.get("/tests", headers=H).text and len(asked) == 1
    # a stop is forgotten when the tests pass the next time
    asyncio.run(selftests.gate(c.app, "update"))
    assert "update" in selftests.stopped(rsvc)
    failing(monkeypatch)
    asyncio.run(selftests.gate(c.app, "update"))
    assert not selftests.stopped(rsvc)


def test_the_command_lines_way_in_needs_the_hook_token(rsvc):
    rsvc.settings.public_url = "https://belfry.test"
    with TestClient(create_app(rsvc)) as c:
        assert c.post("/internal/tests/run", json={}).status_code == 401
        r = c.post("/internal/tests/run", json={"tests": ["nope"]}, headers=AUTH)
        assert r.status_code == 404
        r = c.post("/internal/tests/run", json={"tests": ["follow"]}, headers=AUTH)
        assert r.status_code == 200, r.text
        (res,) = r.json()["results"]
        assert res["name"] == "follow" and res["status"] == "passed"
        assert res["by"] == "the command line"
