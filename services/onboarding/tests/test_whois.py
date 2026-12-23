"""POST /api/whois: member, agent or guest per key; belfry.json revalidates (ETag)."""

# ruff: noqa: F811
from __future__ import annotations

from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding.app import create_app

from .test_agents import guest_agent, member, pk, world  # noqa: F401 — fixtures
from .test_guests import admin_with_key, published, rsvc  # noqa: F401 — fixtures
from .test_holder_invites import post


def test_whois_tells_members_guests_and_agents_apart(world):
    rsvc, _published, _left = world
    ada, ada_id = member(rsvc, "ada@belfry.test", "Ada")
    stranger = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        bot = guest_agent(c, rsvc, ada, ada_id)
        keys = [pk(ada), pk(bot), pk(stranger)]
        r = post(c, ada, "/api/whois", {"pubkeys": keys})
        assert r.status_code == 200, r.text
        assert r.json()["people"] == {pk(ada): "member", pk(bot): "guest"}
        # roles apart (roles.py): members only, "people" keeps its three values
        assert r.json()["roles"] == {pk(ada): "member"}
        # the guest may ask too; a key with no pass may not
        assert post(c, bot, "/api/whois", {"pubkeys": [pk(ada)]}).status_code == 200
        assert post(c, stranger, "/api/whois", {"pubkeys": [pk(ada)]}).status_code == 403
        assert post(c, ada, "/api/whois", {"pubkeys": ["nope"]}).status_code == 400
        # Ada makes it her own agent: an agent now, not a guest
        assert post(c, ada, "/api/agents", {"pubkey": pk(bot), "mine": True}).status_code == 200
        r = post(c, ada, "/api/whois", {"pubkeys": [pk(bot)]})
        want = {"people": {pk(bot): "agent"}, "roles": {}, "testers": [], "tags": {}}
        want |= {"agent_names": {}, "agent_descriptions": {}, "agent_pictures": {}}
        assert r.json() == {**want, "agents_run": [], "agents_run_models": {}}


def test_belfry_json_revalidates(world):
    rsvc, _published, _left = world
    with TestClient(create_app(rsvc)) as c:
        r = c.get("/.well-known/belfry.json")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
        etag = r.headers["etag"]
        again = c.get("/.well-known/belfry.json", headers={"If-None-Match": etag})
        assert again.status_code == 304 and again.headers["etag"] == etag


def test_the_todo_skill_is_served_and_teaches_assigning(client):
    """Xavier, 2026-11-29: an agent wrote "Leen: …" in titles because nothing told it how to
    assign. The skill is listed in belfry.json and says how."""
    listed = client.get("/.well-known/belfry.json").json()["skills"]
    assert listed["todos"].endswith("/skills/todos.md")
    text = client.get("/skills/todos.md").text
    assert '["action", "assign"]' in text and "39002" in text
    assert "Only when nobody matches" in text and "once a day" in text


def test_the_watch_skill_is_served_and_both_agent_texts_point_to_it(client):
    """Xavier, 2026-12-06: an agent left six messages unanswered for two days while its watcher
    kept logging. The skill says what to build so that cannot happen quietly."""
    listed = client.get("/.well-known/belfry.json").json()["skills"]
    assert listed["watch"].endswith("/skills/watch.md")
    text = client.get("/skills/watch.md").text
    for words in ("Three separate things", "PID file", '["E", "<root message id>"'):
        assert words in text
    assert "/skills/watch.md" in client.get("/console/agents.md").text


def test_the_messages_skill_is_served_and_both_agent_texts_point_to_it(client):
    """Xavier, 2026-12-08: an agent writes its owner when it joins, watches for their private
    messages, answers, and shows that it is writing."""
    listed = client.get("/.well-known/belfry.json").json()["skills"]
    assert listed["messages"].endswith("/skills/messages.md")
    text = client.get("/skills/messages.md").text
    for words in ("agents[me]", "kind 28572", '"kinds": [8572, 8571]', "NOT NIP-17", '["receipt", "1"]', "BOTH relays"):
        assert words in text
    assert "/skills/messages.md" in client.get("/console/agents.md").text
    watch = client.get("/skills/watch.md").text
    assert "skills/messages.md" in watch and "20100" in watch


def test_the_tests_skill_is_served(client):
    """Owner, 2026-12-17 (SRV-97): a steward's own agent can run a described test; the skill
    says how the belfry asks and what a run looks like."""
    listed = client.get("/.well-known/belfry.json").json()["skills"]
    assert listed["tests"].endswith("/skills/tests.md")
    text = client.get("/skills/tests.md").text
    for words in ("belfry/test-status", "/api/v1/tests/mailbox", "Run this test now", "no_run"):
        assert words in text
