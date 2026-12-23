"""The belfry's own tests, the parts of 2026-12-17 (docs/tests.md §1, §11, §12): outside e-mail
with a group and back (SRV-110), the tests' ghost people (SRV-111), the runs around a deploy
(SRV-113, SRV-114)."""

# ruff: noqa: F811
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import (
    apps,
    core,
    events,
    followers,
    mail,
    mailer,
    mailswitch,
    membership,
    personas,
    push,
    selftests,
    whois,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.groups_members import signed
from belfry_onboarding.settings import Settings

from .conftest import HOOK_TOKEN
from .test_guests import admin_with_key, published, rsvc  # noqa: F401 — fixtures

AUTH = {"Authorization": f"Bearer {HOOK_TOKEN}"}
BELFRY = PrivateKey(b"\x01" * 32)


def go(app, *names, by="a test"):
    return asyncio.run(selftests.run(app, list(names) or None, by))


def steps(res):
    return {s.title: s.status for s in res.steps}


@pytest.fixture(autouse=True)
def _fresh():
    selftests._running.update(at=0.0, names=[])
    selftests._acting.clear()
    mailer.SENT.clear()
    mail._cache.clear()
    mail._counts.clear()
    personas.forget()
    yield
    assert not mailer._watched  # no run leaves an address watched
    assert not selftests._acting  # …nor a ghost with a say


class Relay:
    """The groups relay as zooid answers it, as far as the e-mail test needs: a group's
    metadata (39000) follows its 9002, a deleted group (9008) loses what was in it."""

    def __init__(self):
        self.key = PrivateKey()
        self.pub = self.key.public_key_xonly.format().hex()
        self.events: list[dict] = []
        self.deleted: list[str] = []

    def sign(self, template):
        return signed(self.key, template)

    def publish(self, event, sign):
        h = next((t[1] for t in event["tags"] if t[0] == "h" and len(t) > 1), "")
        if event["kind"] == 9008:
            self.deleted.append(h)
            self.events = [
                e for e in self.events if ["h", h] not in e["tags"] and ["d", h] not in e["tags"]
            ]
            return
        self.events.append(event)
        if event["kind"] == 9002:
            keep = [t for t in event["tags"] if t[0] in ("name", "about", "closed")]
            self.events.append(
                self.sign(
                    {
                        "kind": 39000,
                        "created_at": event["created_at"],
                        "tags": [["d", h], *keep],
                        "content": "",
                    }
                )
            )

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
def box(rsvc, monkeypatch):
    """A belfry on its own register that takes mail, with a groups relay."""
    r = Relay()
    monkeypatch.setattr(followers, "_relay", lambda svc: (r, r.sign))
    rsvc.groups = SimpleNamespace(key=r.key, own=r.pub)
    s = rsvc.settings
    s.public_url = "https://belfry.test"
    s.nip05_domain = "belfry.test"
    s.belfry_nsec = BELFRY.secret.hex()
    s.mail_in = True
    monkeypatch.setattr(rsvc.keycast, "pubkey_for_name", lambda name: None)
    return rsvc, r


# ── outside e-mail reaches a group and the reply goes out ───────────────────────────────────
def test_mail_comes_into_a_group_and_the_reply_leaves_and_nothing_stays(box, monkeypatch):
    rsvc, relay = box
    told = []
    monkeypatch.setattr(push, "announce", lambda svc, e: told.append(e))
    people = len(rsvc.odoo.search_read("res.partner", [], ["id"]))
    seen: list[dict] = []
    real = relay.publish

    def publish(event, sign):
        seen.append(event)
        real(event, sign)

    relay.publish = publish
    turned = []
    turn = mailswitch.turn
    monkeypatch.setattr(
        mailswitch, "turn", lambda svc, ch, on: turned.append((ch, on)) or turn(svc, ch, on)
    )
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "mail")
    assert res.status == "passed", [(s.title, s.status, s.words) for s in res.steps]
    assert set(steps(res).values()) == {"passed"} and len(res.steps) == 8
    assert not mailer.SENT  # nothing went the way real mail goes
    # what the run wrote: a closed group of the tests' own, its inbox, three cards, its end
    made = next(e for e in seen if e["kind"] == 9007 and selftests.ghost_group(mail.tag(e, "h")))
    group = mail.tag(made, "h")
    assert ["closed"] in made["tags"]
    # made after the switch went live: its e-mail is turned on, and nothing of that stays
    assert int(rsvc.odoo.param(mailswitch.SINCE)) <= made["created_at"]
    assert turned == [(group, True)] and not rsvc.odoo.params_under(mailswitch.PARAM)
    cards = [e for e in seen if e["kind"] == 9 and ["h", group] in e["tags"]]
    assert [mail.tag(e, "client") for e in cards] == [
        "belfry-mail",
        "belfry-mail-out",
        "belfry-mail",
    ]
    first, out, second = cards
    assert all(e["pubkey"] == relay.pub for e in cards)
    assert mail.tag(first, "mail-from").endswith("@belfry-tests.invalid")
    assert mail.tag(first, "belfry-auth") == "none"  # unproven: nobody is told (CH-96)
    assert mail.tag(out, "mail-to") == mail.tag(first, "mail-from")
    assert mail.tag(first, "message-id") in mail.tag(second, "references")
    assert mail.tag(out, "message-id") in mail.tag(second, "references")
    # …and all of it is gone with the group
    assert relay.deleted == [group]
    assert not [e for e in relay.events if ["h", group] in e["tags"]]
    assert not told
    # the tests' ghost steward stays for the next run, seen by nobody
    assert len(rsvc.odoo.search_read("res.partner", [], ["id"])) == people
    assert [g["role"] for g in selftests.ghosts(rsvc)] == ["steward"]


def test_the_reply_that_does_not_leave_fails_the_test_and_the_group_still_goes(box, monkeypatch):
    rsvc, relay = box
    monkeypatch.setattr(selftests, "MAIL_WAIT", 0.2)
    monkeypatch.setattr(
        mail, "may_send", lambda *a: (_ for _ in ()).throw(mail.MailError(554, "no"))
    )
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "mail")
    assert res.status == "failed"
    assert res.steps[-1].title == "A reply as the group leaves for the sender"
    assert "refused" in res.steps[-1].words
    assert len(relay.deleted) == 1 and not mailer.SENT


def test_a_belfry_that_takes_no_mail_skips_it(box):
    rsvc, relay = box
    rsvc.settings.mail_in = False
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "mail")
    assert res.status == "skipped" and "takes no e-mail" in res.steps[0].words
    assert not relay.deleted
    assert not [e for e in relay.events if selftests.ghost_group(mail.tag(e, "h"))]


def test_a_mail_on_its_way_out_to_a_watched_address_is_kept(settings):
    svc = SimpleNamespace(settings=settings)
    raw = b"From: a@belfry.test\r\nTo: Tess@Example.org\r\nSubject: Hi\r\n\r\nx\r\n"
    mailer.watch("tess@example.org")
    try:
        assert mail.smtp_send(svc, "a@belfry.test", ["Tess@Example.org", "b@example.org"], raw) == (
            250,
            "OK",
        )
        (kept,) = mailer.caught("tess@example.org")
        assert str(kept["Subject"]) == "Hi"
    finally:
        mailer.unwatch("tess@example.org")
    # nobody's address is never given to a provider
    code, _ = mail.smtp_send(svc, "a@belfry.test", ["x@belfry-tests.invalid"], raw)
    assert code == 550
    with pytest.raises(mail.MailError):  # anyone else: as before (no provider here)
        mail.smtp_send(svc, "a@belfry.test", ["b@example.org"], raw)


def test_nobody_is_told_about_a_group_of_the_tests():
    seen = []
    w = push.Watcher.__new__(push.Watcher)
    w.first_time = lambda _id: True
    w.remember = lambda e: None
    w.clock = time.time
    w.message = lambda e: seen.append(e) or [("x", "y")]
    e = {"id": "1" * 64, "kind": 9, "created_at": int(time.time()), "tags": [["h", "garden"]]}
    assert w.handle(e, "groups") and len(seen) == 1
    e = {**e, "id": "2" * 64, "tags": [["h", selftests.GHOST_GROUP + "abc123"]]}
    assert w.handle(e, "groups") == [] and len(seen) == 1


# ── ghost people ────────────────────────────────────────────────────────────────────────────
def test_a_ghost_is_in_no_list_and_is_found_by_what_names_it(rsvc):
    key, ada = admin_with_key(rsvc)
    reg = rsvc.odoo
    before = {
        "partners": len(reg.search_read("res.partner", [], ["id"])),
        "passes": len(reg.search_read("belfry.pass", [], ["id"])),
        "active": sorted(core.active_pubkeys(rsvc)),
        "kinds": whois.kinds(rsvc),
    }
    g = selftests.ghost(rsvc, "member")
    s = selftests.ghost(rsvc, "steward")
    assert g["pubkey"] != s["pubkey"] and g["email"].endswith("@belfry-tests.invalid")
    # made once, the same at every run
    again = selftests.ghost(rsvc, "member")
    assert again["pubkey"] == g["pubkey"] and again["partner"] == g["partner"]
    assert sorted(x["role"] for x in selftests.ghosts(rsvc)) == ["member", "steward"]
    # in no list, count, directory or allow list
    assert len(reg.search_read("res.partner", [], ["id"])) == before["partners"]
    assert len(reg.search_read("belfry.pass", [], ["id"])) == before["passes"]
    assert reg.execute_kw("belfry.pass", "search_count", [[["state", "=", "active"]]]) == len(
        reg.search_read("belfry.pass", [["state", "=", "active"]], ["id"])
    )
    assert sorted(core.active_pubkeys(rsvc)) == before["active"]
    assert whois.kinds(rsvc) == before["kinds"]
    assert not reg.search_read("res.partner", [["email", "ilike", "belfry-tests"]], ["id"])
    assert g["pubkey"] not in reg.agent_owners() and g["pubkey"] not in apps.admin_pubkeys(rsvc)
    caller = key.public_key_xonly.format().hex()
    listed = whois.directory(rsvc, caller, True)
    assert g["pubkey"] not in str(listed) and s["pubkey"] not in str(listed)
    # hidden wherever a persona is, also from a steward who asked to see personas
    assert {g["pubkey"], s["pubkey"]} <= personas.keys(rsvc)
    assert personas.hide(rsvc, [g["pubkey"], "a" * 64], show=True) == ["a" * 64]
    # found by its key, its contact or its address (a signed call's own lookups)
    assert reg.search_read("belfry.pass", [["keycast_pubkey", "=", g["pubkey"]]], ["tier"])
    assert reg.search_read("belfry.pass", [["partner_id", "=", g["partner"]]], ["id"])
    assert apps.member_by_email(rsvc, g["email"])["pubkey"] == g["pubkey"]
    assert mail.active_pubkey(rsvc, s["pubkey"])
    # a say only while a run acts as it
    assert not membership.is_member(rsvc, g["pubkey"])
    assert not membership.is_admin(rsvc, s["pubkey"])
    selftests._acting[s["pubkey"]] = "steward"
    assert membership.is_admin(rsvc, s["pubkey"]) and membership.is_member(rsvc, s["pubkey"])
    selftests._acting.clear()
    # what a run forgets leaves them; one command takes them away
    assert reg.selftest_forget(selftests.DOMAIN)["contacts"] == 0
    assert len(selftests.ghosts(rsvc)) == 2
    assert selftests.ghosts_remove(rsvc) == 2
    assert not selftests.ghosts(rsvc) and not personas.ghosts(rsvc)
    assert not reg.search_read("belfry.pass", [["keycast_pubkey", "=", g["pubkey"]]], ["id"])
    assert len(reg.search_read("res.partner", [], ["id"])) == before["partners"]
    assert ada  # the admin is still there


def test_the_command_line_lists_and_removes_the_ghosts(rsvc):
    with TestClient(create_app(rsvc)) as c:
        assert c.post("/internal/tests/ghosts", json={}).status_code == 401
        assert c.post("/internal/tests/ghosts", json={}, headers=AUTH).json() == {"ghosts": []}
        made = selftests.ghost(rsvc, "steward")
        got = c.post("/internal/tests/ghosts", json={}, headers=AUTH).json()
        assert got == {"ghosts": [{"role": "steward", "name": "Test Steward"}]}
        assert made["pubkey"] not in str(got) and "invalid" not in str(got)
        r = c.post("/internal/tests/ghosts", json={"remove": True}, headers=AUTH)
        assert r.json() == {"removed": 1} and not selftests.ghosts(rsvc)


def test_applying_is_seen_by_a_signed_in_steward_and_a_member_has_no_say(rsvc, published):
    rsvc.settings.public_url = "https://belfry.test"
    with TestClient(create_app(rsvc)) as c:
        (res,) = go(c.app, "apply")
    assert res.status == "passed", [(s.title, s.status, s.words) for s in res.steps]
    got = steps(res)
    assert got["A steward who is signed in sees the request"] == "passed"
    assert got["A member sees it without the address and cannot answer it"] == "passed"
    assert len(res.steps) == 9
    assert not rsvc.odoo.search_read("belfry.application", [], ["id"])
    assert not published  # nobody was let into anything, nothing was posted


# ── around a deploy ─────────────────────────────────────────────────────────────────────────
def failing(monkeypatch, status):
    """Every run gives STATUS per test ({name: status}; the others pass)."""
    calls = []

    async def run(app, wanted=None, by="", before="", budget=None, left_out=None):
        calls.append({"by": by, "before": before, "budget": budget})
        return [
            selftests.Result(n, status.get(n, "passed"), [], 0.1, 1, by, before=before)
            for n in selftests.TESTS
        ]

    monkeypatch.setattr(selftests, "run", run)
    return calls


@pytest.mark.parametrize(
    ("value", "website", "update", "deploy"),
    [
        ("website update", True, True, False),  # written before deploys were tested: as it was
        ("website update deploy", True, True, True),
        ("  Website,UPDATE   deploy ", True, True, True),  # as an environment gives it
        ("deploy", False, False, True),
        ("all", True, True, True),
        ("off", False, False, False),
        ("off deploy", False, False, False),
        ("", False, False, False),
        ("   ", False, False, False),
    ],
)
def test_the_setting_as_text_from_the_environment(monkeypatch, value, website, update, deploy):
    monkeypatch.setenv("TESTS_BEFORE", value)
    monkeypatch.setenv("HOOK_TOKEN", "x")
    svc = SimpleNamespace(settings=Settings(_env_file=None))
    assert isinstance(svc.settings.tests_before, str)
    assert selftests.wanted_before(svc, "website") is website
    assert selftests.wanted_before(svc, "update") is update
    assert selftests.wanted_before(svc, "deploy") is deploy
    assert not selftests.wanted_before(svc, "after") and not selftests.wanted_before(svc, "x")


def test_by_default_the_tests_run_around_a_deploy_too(monkeypatch):
    monkeypatch.delenv("TESTS_BEFORE", raising=False)
    monkeypatch.setenv("HOOK_TOKEN", "x")
    svc = SimpleNamespace(settings=Settings(_env_file=None))
    assert all(selftests.wanted_before(svc, w) for w in ("website", "update", "deploy"))


def test_before_a_deploy_a_failed_blocking_test_stops_it(rsvc, monkeypatch):
    rsvc.settings.tests_before = "website update deploy"
    rsvc.settings.console_url = "https://belfry.belfry.test"
    with TestClient(create_app(rsvc)) as c:
        calls = failing(monkeypatch, {"mail": "failed", "tickets": "failed", "apply": "skipped"})
        selftests.set_blocking(rsvc, "tickets", False)
        r = c.post("/internal/tests/run", json={"before": "deploy"}, headers=AUTH)
        got = r.json()
        assert got["ran"] and got["blocked"] == ["mail"] and got["warned"] == ["tickets"]
        assert "the new code was not applied" in got["message"]
        assert "belfry apply --anyway" in got["message"]
        assert "Outside e-mail reaches a group" in got["message"]
        assert calls[-1] == {
            "by": "the belfry, before a deploy",
            "before": "deploy",
            "budget": selftests.DEPLOY_SECONDS,
        }
        assert [x["name"] for x in got["results"]] == list(selftests.TESTS)
        # the console's red box is for updates and website versions only
        assert not selftests.stopped(rsvc)
        # a steward lets the next one through, once
        r = c.post("/internal/tests/allow", json={"what": "deploy"}, headers=AUTH)
        assert r.status_code == 200
        got = c.post("/internal/tests/run", json={"before": "deploy"}, headers=AUTH).json()
        assert got["blocked"] == [] and got["allowed"] is True
        got = c.post("/internal/tests/run", json={"before": "deploy"}, headers=AUTH).json()
        assert got["blocked"] == ["mail"]
        # a value from before deploys were tested, or off: nothing runs
        n = len(calls)
        for value in ("website update", "off", ""):
            rsvc.settings.tests_before = value
            got = c.post("/internal/tests/run", json={"before": "deploy"}, headers=AUTH).json()
            assert got["ran"] is False and got["blocked"] == [] and got["results"] == []
            got = c.post("/internal/tests/run", json={"after": "deploy"}, headers=AUTH).json()
            assert got["ran"] is False and got["failed"] == []
        assert len(calls) == n


def test_a_runner_that_breaks_before_a_deploy_stops_nothing(rsvc, monkeypatch):
    rsvc.settings.tests_before = "deploy"

    async def broken(*a, **k):
        raise RuntimeError("boom")

    with TestClient(create_app(rsvc)) as c:
        monkeypatch.setattr(selftests, "run", broken)
        got = c.post("/internal/tests/run", json={"before": "deploy"}, headers=AUTH).json()
        assert got["blocked"] == [] and got["ran"] is False
        got = c.post("/internal/tests/run", json={"after": "deploy"}, headers=AUTH).json()
        assert got["failed"] == [] and got["ran"] is False


def test_after_a_deploy_failures_are_told_once_and_nothing_is_stopped(rsvc, monkeypatch):
    rsvc.settings.tests_before = "deploy"
    rsvc.settings.console_url = "https://belfry.belfry.test"
    admin_with_key(rsvc)
    monkeypatch.setattr(
        "belfry_onboarding.agentrequests.admins",
        lambda svc: [{"email": "admin@belfry.test", "pubkey": "a" * 64}],
    )
    with TestClient(create_app(rsvc)) as c:
        calls = failing(monkeypatch, {"follow": "failed", "tickets": "failed"})
        selftests.set_blocking(rsvc, "tickets", False)
        mailer.SENT.clear()
        got = c.post("/internal/tests/run", json={"after": "deploy"}, headers=AUTH).json()
        assert got["ran"] and got["failed"] == ["follow", "tickets"]
        assert (
            "Nothing was undone" in got["message"] and "belfry.belfry.test/tests" in got["message"]
        )
        assert calls[-1]["by"] == "the belfry, after a deploy" and calls[-1]["before"] == "after"
        assert calls[-1]["budget"] == selftests.DEPLOY_SECONDS
        # one mail to the admins, with the tests that failed (no provider here: it is kept)
        (msg,) = mailer.SENT
        assert "tests fail after the last update" in str(msg["Subject"])
        text = msg.get_body(("plain",)).get_content()
        assert "Anyone can subscribe to public updates (blocking)" in text
        assert "• Anyone can buy a ticket or apply to an event\n" in text
        assert "Nothing was undone" in text and "belfry.belfry.test/tests" in text
        # a row on the console's Status, until a run after a deploy passes
        (row,) = selftests.status_rows(rsvc)
        assert row["name"] == "Tests" and row["up"] is False
        assert "Subscribe to updates, Buy a ticket" in row["detail"]
        # nothing is ever stopped by it: no stop is kept, nothing waits to be allowed
        assert not selftests.stopped(rsvc) and not selftests.stored(rsvc)["stopped"]
        # the next deploy's run passes: the row goes, nobody is mailed
        failing(monkeypatch, {})
        mailer.SENT.clear()
        got = c.post("/internal/tests/run", json={"after": "deploy"}, headers=AUTH).json()
        assert got["ran"] and got["failed"] == [] and "message" not in got
        assert not selftests.status_rows(rsvc) and not mailer.SENT


def test_a_run_with_only_so_much_time_leaves_long_tests_out(rsvc, monkeypatch):
    rsvc.settings.public_url = "https://belfry.test"
    ran = []

    async def one(app, svc, name, by):
        ran.append(name)
        return selftests.Result(name, "passed", [], 0.1, 1, by)

    monkeypatch.setattr(selftests, "_one", one)
    monkeypatch.setattr(selftests, "record", lambda svc, res, spec=None: res)
    monkeypatch.setattr(
        selftests, "_longest", lambda svc, spec: 500.0 if spec["short"] == "Buy a ticket" else 1.0
    )
    left: list[str] = []
    with TestClient(create_app(rsvc)) as c:
        got = asyncio.run(selftests.run(c.app, None, "x", "deploy", budget=240, left_out=left))
    assert [r.name for r in got] == ["follow", "apply", "mail"] == ran
    assert left == ["tickets"] and all(r.before == "deploy" for r in got)
    assert not selftests.running()


def test_the_command_line_around_a_deploy(rsvc, monkeypatch, capsys):
    asked = []

    class R:
        status_code = 200

        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    answers = {}

    def ask(settings, path, body, wait=selftests.CLI_WAIT):
        asked.append((path, body, wait))
        return answers.get("r")

    monkeypatch.setattr(selftests, "_ask", ask)
    row = {"name": "mail", "status": "failed", "seconds": 1.0, "steps": [], "title": "Mail"}
    # before: a failed blocking test is exit 3; anything else lets the apply go on
    answers["r"] = R({"ran": True, "blocked": ["mail"], "message": "stopped!", "results": [row]})
    assert selftests.cli(rsvc.settings, "run", [], "deploy") == 3
    assert asked[-1] == ("/internal/tests/run", {"tests": [], "before": "deploy"}, 300)
    assert "stopped!" in capsys.readouterr().out
    answers["r"] = R({"ran": True, "blocked": [], "warned": ["mail"], "results": [row]})
    assert selftests.cli(rsvc.settings, "run", [], "deploy") == 0
    answers["r"] = R({"ran": False, "blocked": [], "results": [], "not_run": ["d-abc123"]})
    assert selftests.cli(rsvc.settings, "run", [], "deploy") == 0
    assert "Not run, for lack of time: d-abc123" in capsys.readouterr().out
    answers["r"] = None  # the service does not answer: exit 2, which stops nothing
    assert selftests.cli(rsvc.settings, "run", [], "deploy") == 2
    # after: never an exit that could stop anything
    answers["r"] = R(
        {"ran": True, "failed": ["mail"], "message": "fails!", "told": True, "results": [row]}
    )
    assert selftests.cli(rsvc.settings, "run", [], "", "deploy") == 0
    assert asked[-1] == ("/internal/tests/run", {"after": "deploy"}, 300)
    out = capsys.readouterr().out
    assert "fails!" in out and "The stewards were told." in out
    answers["r"] = None
    assert selftests.cli(rsvc.settings, "run", [], "", "deploy") == 2
    # allow, and the ghosts
    answers["r"] = R({"allowed": "deploy", "until": 1})
    assert selftests.cli(rsvc.settings, "allow", ["deploy"]) == 0
    assert selftests.cli(rsvc.settings, "allow", ["nope"]) == 2
    answers["r"] = R({"ghosts": [{"role": "steward", "name": "Test Steward"}]})
    assert selftests.cli(rsvc.settings, "ghosts", []) == 0
    assert "Test Steward" in capsys.readouterr().out
    answers["r"] = R({"removed": 2})
    assert selftests.cli(rsvc.settings, "ghosts", ["remove"]) == 0
    assert asked[-1][:2] == ("/internal/tests/ghosts", {"remove": True})
    assert selftests.cli(rsvc.settings, "ghosts", ["x"]) == 2


def test_the_events_cache_is_not_what_the_test_reads(box):
    """The test asks the relay again after what it wrote (events.forget_reads)."""
    rsvc, relay = box
    assert events.publish(rsvc, 9008, [["h", "pod-tests-000000"]])
    assert relay.deleted == ["pod-tests-000000"]
