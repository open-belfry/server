"""Agents the belfry runs, personas and the console's Agents page (docs/belfry-agents.md).

OpenRouter is never called: ``openrouter.check_key`` and ``openrouter.chat`` are fakes here.
"""

# ruff: noqa: F811
from __future__ import annotations

import json
import os
import stat

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import (
    agentrunner,
    apps,
    belfryagents,
    console,
    core,
    followers,
    guests,
    mail,
    openrouter,
    personas,
    whois,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.groups_members import signed
from belfry_onboarding.settings import Settings

from .fakes import FakeRelay, flash_of
from .test_guests import admin_with_key, rsvc  # noqa: F401 — fixtures
from .test_holder_invites import BASE

KEY = "sk-or-v1-" + "a" * 40
OTHER = "sk-or-v1-" + "b" * 40


def pk(key: PrivateKey) -> str:
    return key.public_key_xonly.format().hex()


@pytest.fixture
def world(rsvc, monkeypatch, tmp_path):  # noqa: F811
    rsvc.settings.public_url = BASE
    rsvc.settings.console_url = "https://belfry.belfry.test"
    rsvc.settings.register_path = str(tmp_path / "register.sqlite")
    rsvc.settings.community_name = "Riverside Commons"
    rsvc.settings.pass_page_secret = "p" * 32
    rsvc.settings.pass_page_oidc_client_secret = "pass-secret"
    key, ada = admin_with_key(rsvc)
    monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: {pk(key)})
    monkeypatch.setattr(console, "admin_emails", lambda svc: {"admin@belfry.test"})
    monkeypatch.setattr(core, "_keycast_pubkey_for", lambda svc, row: None)
    # the groups relay: a fake, the groups key a real one
    groups = FakeRelay()
    gkey = PrivateKey()

    def gsign(t):
        return signed(gkey, t)

    monkeypatch.setattr(followers, "_relay", lambda svc: (groups, gsign))
    monkeypatch.setattr(
        mail, "_top_channels", lambda svc: [("general", "general"), ("support", "support")]
    )
    rsvc.relay = FakeRelay()
    published: list[tuple[int, list[list[str]]]] = []
    monkeypatch.setattr(
        guests, "_channel_event", lambda svc, kind, tags: published.append((kind, tags)) or True
    )
    checked: list[str] = []

    def check(key):
        checked.append(key[-4:])
        if key != KEY and key != OTHER:
            raise openrouter.Refused("key_refused")

    monkeypatch.setattr(openrouter, "check_key", check)
    personas.forget()
    return rsvc, key, ada, groups, published, checked


def client(rsvc, ada) -> TestClient:
    c = TestClient(create_app(rsvc), base_url="https://belfry.belfry.test")
    claims = {"kind": "console", "partner": ada, "csrf": "tok"}
    c.cookies.set(console.COOKIE, console.mypass._sign(rsvc, claims, 3600))
    return c


def make(c, **body):
    data = {
        "csrf": "tok",
        "type": "support",
        "name": "Riverside Help",
        "description": "Answers questions about how to use the belfry.",
        "prompt": "Be kind.",
        "channels": ["support"],
        "model": "anthropic/claude-haiku-4.5",
        "key_choice": "own",
        "key": KEY,
        "save_key": True,
    }
    data.update(body)
    return c.post("/agents/create", json=data)


def test_settings_parse_as_text():
    s = Settings(
        _env_file=None,
        HOOK_TOKEN="x",
        AGENTS_DAILY_CALLS="50",
        AGENTS_MAX_TOKENS="",
        AGENTS_POLL_SECONDS="0",
        AGENTS_MODELS="a/b, c/d",
    )
    assert (s.agents_daily_calls, s.agents_max_tokens, s.agents_poll_seconds) == (50, 800, 0)
    assert belfryagents.models(s)[0] == "anthropic/claude-haiku-4.5"
    assert "a/b" in belfryagents.models(s) and "c/d" in belfryagents.models(s)
    with pytest.raises(ValueError):
        Settings(_env_file=None, HOOK_TOKEN="x", AGENTS_DAILY_CALLS="-1")


def test_the_empty_page_and_a_steward_only(world):
    rsvc, key, ada, *_ = world
    with client(rsvc, ada) as c:
        page = c.get("/agents").text
        assert "No agents yet" in page and "Add an agent" in page
        assert "Create one the belfry runs for you, or invite one you already run." in page
        # Add an agent opens a column at the right of the list, never a window (console_new-*)
        assert 'href="/agents/new"' in page and "Show personas" in page and "<dialog" not in page
        step1 = c.get("/agents/new").text
        assert "Step 1 of 2 · What it does" in step1 and 'class="rcol"' in step1
        assert 'name="type" value="persona"' in step1 and "No agents yet" in step1
        step2 = c.get("/agents/new?type=support").text
        assert "Create a new agent · Support" in step2 and "Step 2 of 2 · Settings" in step2
        assert "All fields are needed unless marked optional." in step2
        assert 'data-busy-label="Creating…"' in step2
        # a kind that doesn't exist is step 1 again, its name shown nowhere
        assert "Step 1 of 2" in c.get("/agents/new?type=%3Cb%3Ex").text
        c.cookies.clear()
        assert c.get("/agents", follow_redirects=False).status_code == 303


def test_step_2_is_a_plain_form_and_a_refusal_keeps_what_was_typed(world):
    rsvc, key, ada, groups, published, checked = world
    form = {
        "csrf": "tok",
        "type": "support",
        "name": "Riverside Help",
        "description": "Answers questions.",
        "prompt": "Be very kind, always.",
        "channels": ["support"],
        "model": "anthropic/claude-haiku-4.5",
        "key_choice": "own",
        "key": "sk-or-v1-" + "z" * 40,
        "save_key": "1",
    }
    with client(rsvc, ada) as c:
        r = c.post("/agents/new", data=form)
        assert r.status_code == 422 and not belfryagents.all_agents(rsvc)
        # the column again, the prompt as typed, the key field in red, the key never echoed
        assert "Be very kind, always." in r.text and 'aria-invalid="true"' in r.text
        assert "OpenRouter refused this key. Check it, or make a new one." in r.text
        assert "z" * 40 not in r.text
        r = c.post("/agents/new", data={**form, "csrf": "no"}, follow_redirects=False)
        assert r.status_code == 303 and not belfryagents.all_agents(rsvc)
        r = c.post("/agents/new", data={**form, "key": KEY}, follow_redirects=False)
        assert r.status_code == 303, r.text
        [agent] = belfryagents.all_agents(rsvc)
        assert r.headers["location"].endswith(f"/agents/run/{agent['pass_id']}")
        assert flash_of(r) == "Created. It answers in its channels now."
        assert belfryagents.saved_key(rsvc, ada) == KEY and KEY not in r.text


def test_a_steward_makes_an_agent_with_a_key_checked_first(world):
    rsvc, key, ada, groups, published, checked = world
    with client(rsvc, ada) as c:
        # a refused key: nothing is made
        r = make(c, key="sk-or-v1-" + "z" * 40)
        assert r.status_code == 422 and r.json()["error"] == "key_refused"
        assert r.json()["message"] == "OpenRouter refused this key. Check it, or make a new one."
        assert not belfryagents.all_agents(rsvc) and not published
        # no key at all
        r = make(c, key="")
        assert r.status_code == 422 and r.json()["error"] == "key_needed"
        # the wrong csrf
        assert make(c, csrf="no").status_code == 403
        # a field out of bounds, with its name
        r = make(c, name="x" * 61)
        assert r.status_code == 422 and r.json()["field"] == "name"
        r = make(c, channels=["nowhere"])
        assert r.json()["field"] == "channels"
        r = make(c)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["ok"] and out["name"] == "Riverside Help"
        assert out["listens"] == (
            "It now listens in #support and answers there as an agent of Riverside Commons."
        )
        assert KEY not in r.text
    [agent] = belfryagents.all_agents(rsvc)
    me = agent["pubkey"]
    # its pass: tier agent, owned by the steward, run by the belfry, no own key
    row = rsvc.odoo.read_one(
        "belfry.pass",
        agent["pass_id"],
        ["tier", "agent_owner", "belfry_run", "own_pubkey", "state", "keycast_pubkey"],
    )
    assert row["tier"] == "agent" and row["agent_owner"] == ada and row["belfry_run"]
    assert row["state"] == "active" and row["keycast_pubkey"] == me and not row["own_pubkey"]
    assert me in core.active_pubkeys(rsvc)
    # into #support by the groups key
    assert (
        9000,
        [["h", "support"], ["p", me, "member"], ["agent", "1"], ["invited-by", pk(key)]],
    ) in published
    # its profile, signed as the agent, on both relays, saying it is a bot
    [k0] = [e for e in rsvc.relay.events if e["kind"] == 0]
    assert k0["pubkey"] == me and json.loads(k0["content"])["bot"] is True
    assert any(e["kind"] == 0 and e["pubkey"] == me for e in groups.events)
    # the key: saved for the steward, mode 600, never in the settings
    path = os.path.join(os.path.dirname(rsvc.settings.register_path), "agents-secrets.json")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert belfryagents.saved_key(rsvc, ada) == KEY and agent["key"] == "saved"
    assert KEY not in json.dumps(agent)


def test_the_list_the_settings_and_remove(world):
    rsvc, key, ada, groups, published, checked = world
    with client(rsvc, ada) as c:
        assert make(c).status_code == 200
        [agent] = belfryagents.all_agents(rsvc)
        page = c.get("/agents").text
        assert "On Riverside Commons · 1" in page and "Riverside Help" in page
        assert "Running" in page and f'href="/agents/run/{agent["pass_id"]}"' in page
        assert agent["pubkey"] not in page and "npub1" not in page
        # the title, Add an agent and Show personas stay; the agents scroll (UI-105)
        assert page.index("Add an agent") < page.index("Show personas") < page.index('"lscroll"')
        assert page.index('"lscroll"') < page.index("On Riverside Commons")
        # the agent opens in the column to the right of the list
        opened = c.get(f"/agents/run/{agent['pass_id']}").text
        assert 'class="rcol"' in opened and "On Riverside Commons · 1" in opened
        assert "The belfry&#x27;s agent" in opened and "runs on this belfry" in opened
        assert "#support" in opened and agent["pubkey"] not in opened
        # the second agent uses the saved key: no key asked, none checked
        n = len(checked)
        r = make(c, type="custom", name="Lou", channels=["general"], key_choice="saved", key="")
        assert r.status_code == 200 and len(checked) == n
        settings = c.get(f"/agents/run/{agent['pass_id']}").text
        assert "Your saved key" in settings and KEY not in settings and KEY[-4:] not in settings
        assert "Remove Riverside Help?" in settings
        # pause and resume
        r = c.post(
            f"/agents/run/{agent['pass_id']}/pause", data={"csrf": "tok"}, follow_redirects=False
        )
        assert (
            flash_of(r) == "Paused."
            and belfryagents.get(rsvc, agent["pubkey"])["state"] == "paused"
        )
        assert "Paused" in c.get("/agents").text
        r = c.post(
            f"/agents/run/{agent['pass_id']}/resume", data={"csrf": "tok"}, follow_redirects=False
        )
        assert belfryagents.get(rsvc, agent["pubkey"])["state"] == "running"
        # a different key for this agent only: checked, kept apart, shown as its last 4
        r = c.post(
            f"/agents/run/{agent['pass_id']}/save",
            data={
                "csrf": "tok",
                "name": "Riverside Help",
                "description": "Helps.",
                "prompt": "Be kind.",
                "channels": ["support", "general"],
                "model": "anthropic/claude-haiku-4.5",
                "key_choice": "own",
                "key": OTHER,
            },
            follow_redirects=False,
        )
        assert flash_of(r) == "Saved.", flash_of(r)
        a = belfryagents.get(rsvc, agent["pubkey"])
        assert a["key"] == "own" and belfryagents.key_of(rsvc, a) == OTHER
        assert belfryagents.saved_key(rsvc, ada) == KEY
        assert (
            9000,
            [
                ["h", "general"],
                ["p", a["pubkey"], "member"],
                ["agent", "1"],
                ["invited-by", pk(key)],
            ],
        ) in published
        settings = c.get(f"/agents/run/{agent['pass_id']}").text
        assert OTHER not in settings and "…" + OTHER[-4:] in settings
        # remove: its pass ends, its own key goes, the list says so
        r = c.post(
            f"/agents/run/{agent['pass_id']}/remove", data={"csrf": "tok"}, follow_redirects=False
        )
        assert flash_of(r) == "Removed."
        assert belfryagents.get(rsvc, agent["pubkey"]) is None
        assert agent["pubkey"] not in core.active_pubkeys(rsvc)
        with open(
            os.path.join(os.path.dirname(rsvc.settings.register_path), "agents-secrets.json")
        ) as f:
            assert OTHER not in f.read()


def test_personas_are_hidden_unless_a_steward_turns_them_on(world, monkeypatch):
    rsvc, key, ada, groups, published, checked = world
    with client(rsvc, ada) as c:
        r = make(c, type="persona", name="Test newcomer", channels=["general"])
        assert r.status_code == 200
        [ghost] = belfryagents.all_agents(rsvc)
        page = c.get("/agents").text
        assert "1 persona hidden. Turn on Show personas to see it." in page
        assert f'href="/agents/run/{ghost["pass_id"]}"' not in page
        r = c.post("/agents/personas", data={"csrf": "tok", "show": "1"}, follow_redirects=False)
        page = c.get("/agents").text
        assert f'href="/agents/run/{ghost["pass_id"]}"' in page
        assert '<span class="chip-s dash">Persona</span>' in page and "persona hidden" not in page
        opened = c.get(f"/agents/run/{ghost['pass_id']}").text
        assert "The stewards&#x27; agent" in opened
        # belfry.json names the personas for the apps
    assert personas.is_persona(rsvc, ghost["pubkey"])
    with TestClient(create_app(rsvc)) as c:
        doc = c.get("/.well-known/belfry.json").json()
        assert doc.get("personas") == [ghost["pubkey"]], sorted(doc)
    # the directory leaves it out, unless a steward asks
    monkeypatch.setattr(rsvc.odoo, "agent_owners", lambda: {ghost["pubkey"]: pk(key)})
    monkeypatch.setattr(whois, "kinds", lambda svc: {pk(key): "member", ghost["pubkey"]: "agent"})
    monkeypatch.setattr("belfry_onboarding.mentions._names", lambda svc, keys: {})
    assert ghost["pubkey"] not in whois.directory(rsvc, pk(key))["agents"]
    shown = whois.directory(rsvc, pk(key), True)
    assert ghost["pubkey"] in shown["agents"] and shown["personas"] == [ghost["pubkey"]]
    # a member who asks still doesn't see it
    member = PrivateKey()
    monkeypatch.setattr(
        whois,
        "kinds",
        lambda svc: {pk(key): "member", pk(member): "member", ghost["pubkey"]: "agent"},
    )
    assert ghost["pubkey"] not in whois.directory(rsvc, pk(member), True)["agents"]
    assert personas.hide(rsvc, [ghost["pubkey"], pk(key)]) == [pk(key)]


def test_a_persona_may_cohost_an_event():
    from belfry_onboarding import cohost

    class Odoo:
        def search_read(self, model, domain, fields, **kw):
            return [{"tier": "agent", "persona": True, "keycast_pubkey": "a" * 64}]

    class Svc:
        odoo = Odoo()

    assert cohost._member(Svc(), "a" * 64) == "member"


def test_no_support_channel_is_said_and_made(world, monkeypatch):
    rsvc, key, ada, groups, published, checked = world
    monkeypatch.setattr(mail, "_top_channels", lambda svc: [("general", "general")])
    with client(rsvc, ada) as c:
        r = make(c)
        assert r.status_code == 409 and r.json()["error"] == "no_support"
        r = c.post("/agents/support-channel", json={"csrf": "tok"})
        assert r.json() == {"ok": True}
        assert [e["kind"] for e in groups.events][-2:] == [9007, 9002]
        assert ["name", "support"] in groups.events[-1]["tags"]


def _message(author: PrivateKey, content: str, tags: list[list[str]], kind: int = 9) -> dict:
    return signed(author, {"kind": kind, "created_at": 0, "tags": tags, "content": content})


def test_the_runner_answers_in_the_thread_then_removes_its_eyes(world, monkeypatch):
    import time

    rsvc, key, ada, groups, published, checked = world
    rsvc.settings.agents_poll_seconds = 15
    with client(rsvc, ada) as c:
        assert make(c).status_code == 200
    [agent] = belfryagents.all_agents(rsvc)
    me = agent["pubkey"]
    # the fake signer signs anything; the agent's events carry its key
    monkeypatch.setattr(
        "belfry_onboarding.community.member_signer",
        lambda svc, partner: (
            me,
            lambda t: {**t, "pubkey": me, "id": os.urandom(32).hex(), "sig": ""},
        ),
    )
    asked: list[dict] = []

    def chat(k, model, messages, tools, max_tokens):
        asked.append(
            {"key": k, "messages": messages, "tools": [t["function"]["name"] for t in tools]}
        )
        return {"text": "", "calls": [{"name": "reply", "args": {"text": "Tap the bell."}}]}

    monkeypatch.setattr(openrouter, "chat", chat)
    monkeypatch.setattr(
        "belfry_onboarding.community.names_for", lambda svc, keys: {k: "Lina" for k in keys}
    )
    lina = PrivateKey()
    now = int(time.time()) + 5
    q = _message(lina, "How do I follow a channel?", [["h", "support"]])
    q["created_at"] = now
    groups.events.append(q)
    other = _message(lina, "Off topic", [["h", "general"]])
    other["created_at"] = now
    groups.events.append(other)
    assert agentrunner.run_once(rsvc) == 1
    assert asked[0]["key"] == KEY and asked[0]["tools"] == ["reply", "react"]
    assert "from Lina:\nHow do I follow a channel?" in asked[0]["messages"][-1]["content"]
    assert lina.public_key_xonly.format().hex() not in json.dumps(asked[0]["messages"])
    mine = [e for e in groups.events if e.get("pubkey") == me and e["kind"] != 0]
    kinds = [e["kind"] for e in mine]
    assert kinds[:2] == [7, 20100] and 1111 in kinds and kinds[-1] == 5
    [reply] = [e for e in mine if e["kind"] == 1111]
    assert reply["content"] == "Tap the bell."
    assert ["E", q["id"], "", pk(lina)] in reply["tags"] and ["h", "support"] in reply["tags"]
    eyes = mine[0]
    assert eyes["content"] == "👀" and mine[-1]["tags"][0] == ["e", eyes["id"]]
    # nothing twice; its own reply is never answered
    assert agentrunner.run_once(rsvc) == 0
    # a reply in its thread is answered again
    follow = _message(
        lina,
        "Thanks, and where?",
        [["h", "support"], ["E", q["id"], "", pk(lina)], ["K", "9"], ["e", reply["id"], "", me]],
        1111,
    )
    follow["created_at"] = now + 10
    groups.events.append(follow)
    assert agentrunner.run_once(rsvc) == 1


def test_a_refused_key_pauses_the_agent_and_the_cap_stops_it(world, monkeypatch):
    import time

    rsvc, key, ada, groups, published, checked = world
    rsvc.settings.agents_poll_seconds = 15
    with client(rsvc, ada) as c:
        assert make(c).status_code == 200
    [agent] = belfryagents.all_agents(rsvc)
    me = agent["pubkey"]
    monkeypatch.setattr(
        "belfry_onboarding.community.member_signer",
        lambda svc, partner: (
            me,
            lambda t: {**t, "pubkey": me, "id": os.urandom(32).hex(), "sig": ""},
        ),
    )

    def refuse(*a, **k):
        raise openrouter.Refused("no_credit")

    monkeypatch.setattr(openrouter, "chat", refuse)
    lina = PrivateKey()
    q = _message(lina, "Hello?", [["h", "support"]])
    q["created_at"] = int(time.time()) + 5
    groups.events.append(q)
    assert agentrunner.run_once(rsvc) == 0
    a = belfryagents.get(rsvc, me)
    assert a["state"] == "paused" and a["why"] == "no_credit"
    with client(rsvc, ada) as c:
        assert "No credit left" in c.get("/agents").text
    # the daily cap
    belfryagents.set_state(rsvc, a, True)
    rsvc.settings.agents_daily_calls = 1
    belfryagents.count_call(rsvc, me)
    q2 = _message(lina, "Again?", [["h", "support"]])
    q2["created_at"] = int(time.time()) + 20
    groups.events.append(q2)
    assert agentrunner.run_once(rsvc) == 0
    assert belfryagents.get(rsvc, me)["why"] == "cap"


def test_who_an_agent_answers():
    me, other_agent, person = "a" * 64, "b" * 64, "c" * 64
    support = {"pubkey": me, "type": "support"}
    custom = {"pubkey": me, "type": "custom"}
    top = {"kind": 9, "pubkey": person, "tags": [["h", "support"]], "content": "hi", "id": "1"}
    assert agentrunner.for_agent(support, top, [], {other_agent})
    assert not agentrunner.for_agent(custom, top, [], {other_agent})
    mention = {**top, "tags": [["h", "general"], ["p", me]]}
    assert agentrunner.for_agent(custom, mention, [], set())
    by_agent = {**mention, "pubkey": other_agent}
    assert not agentrunner.for_agent(custom, by_agent, [], {other_agent})
    mine = {**mention, "pubkey": me}
    assert not agentrunner.for_agent(custom, mine, [], set())
    in_thread = {
        "kind": 1111,
        "pubkey": person,
        "tags": [["h", "general"], ["E", "r"]],
        "content": "",
        "id": "2",
    }
    assert agentrunner.for_agent(custom, in_thread, ["r"], set())
    assert not agentrunner.for_agent(custom, in_thread, [], set())


def test_a_persona_reports_an_issue_in_the_issues_channel(monkeypatch):
    """Xavier, 2026-12-15: personas report their issues on <domain>/issues."""
    sent = []

    class R:
        def publish(self, e, sign):
            sent.append(e)

    monkeypatch.setattr(agentrunner, "issues_channel", lambda svc: "issues")
    agent = {"persona": True, "pubkey": "a" * 64}
    e = {"id": "1" * 64, "pubkey": "b" * 64, "kind": 9, "tags": [["h", "general"]]}
    ok = agentrunner.tool(
        None, R(), lambda t: t, agent, e, "report_issue", {"title": " Can't  RSVP ", "text": "x"}
    )
    assert ok and sent[0]["kind"] == 9 and ["h", "issues"] in sent[0]["tags"]
    assert sent[0]["content"].startswith("**Can't RSVP**")
    assert not agentrunner.tool(None, R(), lambda t: t, {"persona": False}, e, "report_issue", {"title": "t"})
