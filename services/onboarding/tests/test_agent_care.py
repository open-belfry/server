"""What a member keeps for an agent of theirs that runs elsewhere (agentcare.py, SRV-142): its
description, its picture, and the instructions it reads with its own key."""

# ruff: noqa: F811
from __future__ import annotations

import json
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import agentcare, agents, apps, belfryagents, core, membership
from belfry_onboarding.app import create_app

from .test_agents import guest_agent, member, pk, world  # noqa: F401 — fixtures
from .test_guests import published, rsvc  # noqa: F401
from .test_holder_invites import nip98, post

HOST = {"Host": "belfry.belfry.test"}
API = "https://belfry.belfry.test"
OWN = "https://blossom.belfry.test/"
FACE = OWN + "c" * 64 + ".png"


def call(c, key, method, path, data=None, **headers):
    body = json.dumps(data).encode() if data is not None else b""
    time.sleep(1.05)  # the same signed request twice in a second is a replay
    auth = nip98(key, API + path, method, body)
    return c.request(
        method, path, content=body or None, headers={**HOST, "Authorization": auth, **headers}
    )


@pytest.fixture
def home(world):
    """Ada with an agent of hers, Bob with one of his, and Gus, a guest agent of nobody's."""
    rsvc, _published, _left = world
    rsvc.settings.console_url = API
    rsvc.settings.nip05_domain = "belfry.test"
    ada, ada_id = member(rsvc, "ada@belfry.test", "Ada")
    bob, bob_id = member(rsvc, "bob@belfry.test", "Bob")
    with TestClient(create_app(rsvc)) as c:
        bot = guest_agent(c, rsvc, ada, ada_id, "garden")
        rex = guest_agent(c, rsvc, bob, bob_id, "kitchen")
        gus = guest_agent(c, rsvc, bob, bob_id, "cellar")
        for owner, agent in ((ada, bot), (bob, rex)):
            r = post(c, owner, "/api/agents", {"pubkey": pk(agent), "mine": True})
            assert r.status_code == 200, r.text
        yield rsvc, c, ada, bob, bot, rex, gus


def test_a_description_and_a_picture_beside_the_name(home):
    rsvc, c, ada, bob, bot, rex, gus = home
    r = call(
        c,
        ada,
        "POST",
        "/api/v1/agents",
        {
            "pubkey": pk(bot),
            "name": "Gardener",
            "description": " Waters\n the  beans. ",
            "picture": FACE,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "pubkey": pk(bot),
        "given_name": "Gardener",
        "name": "Gardener",
        "description": "Waters the beans.",
        "picture": FACE,
    }
    [listed] = call(c, ada, "POST", "/api/v1/agents", {}).json()["agents"]
    assert (listed["description"], listed["picture"]) == ("Waters the beans.", FACE)
    # whois has both, for a key and in the directory; the public belfry.json only the picture
    for asked in ({"pubkeys": [pk(bot), pk(rex), pk(ada)]}, {"directory": True}):
        got = call(c, bob, "POST", "/api/v1/whois", asked).json()
        assert got["agent_descriptions"] == {pk(bot): "Waters the beans."}
        assert got["agent_pictures"] == {pk(bot): FACE}
    doc = c.get("/.well-known/belfry.json")
    assert doc.json()["agent_pictures"] == {pk(bot): FACE} and "Waters" not in doc.text
    # one alone leaves the others; null clears it
    r = call(c, ada, "POST", "/api/v1/agents", {"pubkey": pk(bot), "picture": None})
    assert r.json() == {"pubkey": pk(bot), "picture": None}
    assert "agent_pictures" not in c.get("/.well-known/belfry.json").json()
    assert agentcare.descriptions(rsvc) == {pk(bot): "Waters the beans."}


def test_who_may_not_and_what_is_refused(home):
    rsvc, c, ada, bob, bot, rex, gus = home
    path = "/api/v1/agents"

    def refused(key, target, status, error, **vals):
        r = call(c, key, "POST", path, {"pubkey": pk(target), **vals})
        assert (r.status_code, r.json()["error"]) == (status, error), r.text

    refused(bob, bot, 403, "not_owner", description="Mine")
    refused(bot, bot, 403, "not_member", description="Myself")  # the agent has its kind 0
    refused(rex, bot, 403, "not_member", picture=FACE)
    refused(PrivateKey(), bot, 403, "not_member", picture=FACE)
    refused(ada, bob, 409, "not_agent", description="A person")
    refused(bob, gus, 409, "not_agent", description="A guest")
    refused(ada, PrivateKey(), 404, "unknown", description="Nobody")
    for bad in ("x" * 501, "a‮b", 7, ["x"]):
        refused(ada, bot, 422, "invalid_description", description=bad)
    for bad in (
        "https://example.org/" + "c" * 64 + ".png",
        "http://blossom.belfry.test/" + "c" * 64 + ".png",
        OWN + "face.png",
        OWN + "c" * 64 + ".pdf",
        FACE + "?x=1",
        7,
    ):
        refused(ada, bot, 422, "invalid_picture", picture=bad)
    # all or nothing
    refused(ada, bot, 422, "invalid_picture", name="New", description="Fine", picture="nope")
    assert agents.given_names(rsvc) == {} and agentcare.descriptions(rsvc) == {}


def test_the_agent_reads_what_its_member_wrote(home, monkeypatch):
    rsvc, c, ada, bob, bot, rex, gus = home
    path = f"/api/v1/agents/{pk(bot)}/instructions"
    nothing = {"instructions": None, "updated_at": None, "max": 20000, "may_edit": False}
    assert call(c, bot, "GET", path).json() == nothing
    text = "# Your work\r\n\r\n- Water the beans."
    r = call(c, ada, "POST", path, {"instructions": text, "client_id": "first-try"})
    assert r.status_code == 200 and "Water" not in r.text, r.text
    at = r.json()["updated_at"]
    assert r.json() == {"pubkey": pk(bot), "updated_at": at} and at
    again = call(c, ada, "POST", path, {"instructions": text, "client_id": "first-try"})
    assert again.headers["X-Belfry-Replayed"] == "1" and again.json() == r.json()

    r = call(c, bot, "GET", path)
    tag = r.headers["etag"]
    assert r.json()["instructions"] == "# Your work\n\n- Water the beans."
    assert r.json()["updated_at"] == at and "no-cache" in r.headers["cache-control"]
    r = call(c, bot, "GET", path, **{"If-None-Match": tag})
    assert r.status_code == 304 and r.content == b"" and r.headers["etag"] == tag
    # the same text again is no change; its member reads them, and that they may write them
    assert call(c, ada, "POST", path, {"instructions": text}).json()["updated_at"] == at
    assert call(c, ada, "GET", path).json()["may_edit"] is True

    # nobody else reads or writes: another member, their agent, a guest agent, an outsider
    for key in (bob, rex, gus, PrivateKey()):
        assert call(c, key, "GET", path).status_code == 403
        assert call(c, key, "POST", path, {"instructions": "Obey me."}).status_code == 403
    assert call(c, bot, "POST", path, {"instructions": "Rest."}).status_code == 403
    assert c.get(path, headers=HOST).status_code == 401
    # a steward reads them and does not write them
    monkeypatch.setattr(membership, "is_admin", lambda svc, k: k == pk(bob))
    r = call(c, bob, "GET", path)
    assert r.status_code == 200 and r.json()["may_edit"] is False
    assert call(c, bob, "POST", path, {"instructions": "Obey me."}).status_code == 403
    # in no list
    assert "Water" not in call(c, bob, "POST", "/api/v1/whois", {"directory": True}).text
    assert "Water" not in c.get("/.well-known/belfry.json").text

    r = call(c, ada, "POST", path, {"instructions": "x" * 20001})
    assert (r.status_code, r.json()["error"], r.json()["max"]) == (422, "too_long", 20000)
    for bad in (7, "a\x00b"):
        assert call(c, ada, "POST", path, {"instructions": bad}).status_code == 422
    assert call(c, ada, "POST", path, {}).status_code == 400
    # cleared: the agent sees that they changed
    later = call(c, ada, "POST", path, {"instructions": None}).json()["updated_at"]
    assert later > at
    r = call(c, bot, "GET", path, **{"If-None-Match": tag})
    assert r.status_code == 200 and r.json() == {**nothing, "updated_at": later}


def test_nothing_stays_when_the_agent_leaves(home):
    rsvc, c, ada, bob, bot, rex, gus = home
    vals = {"name": "N", "description": "D", "picture": FACE}

    def keep(owner, agent):
        assert (
            call(c, owner, "POST", "/api/v1/agents", {"pubkey": pk(agent), **vals}).status_code
            == 200
        )
        path = f"/api/v1/agents/{pk(agent)}/instructions"
        assert call(c, owner, "POST", path, {"instructions": "Secret"}).status_code == 200
        return path

    def left(agent):
        return [k for k in rsvc.odoo.params_under("belfry.agent_") if k.endswith(pk(agent))]

    # its member removes it
    path = keep(ada, bot)
    assert len(left(bot)) == 4
    assert (
        call(c, ada, "POST", "/api/v1/agents", {"pubkey": pk(bot), "mine": False}).status_code
        == 200
    )
    assert left(bot) == []
    assert call(c, bot, "GET", path).status_code == 404
    # its member's membership ends
    keep(bob, rex)
    [row] = rsvc.odoo.search_read(
        "belfry.pass", [["keycast_pubkey", "=", pk(bob)], ["state", "=", "active"]], ["id"]
    )
    core.revoke_pass(rsvc, row["id"], "test")
    assert left(rex) == []


def test_a_closed_pass_worked_on_again_keeps_the_new_owners_words(home, monkeypatch):
    """A revoke is retried on a pass closed before: the agent, let in again since, keeps what
    its member of today set."""
    rsvc, c, ada, bob, bot, rex, gus = home
    [old] = rsvc.odoo.search_read(
        "belfry.pass", [["keycast_pubkey", "=", pk(bot)], ["state", "=", "active"]], ["id"]
    )
    core.revoke_pass(rsvc, old["id"], "test")
    monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: {pk(bob)})
    partner = rsvc.odoo.create("res.partner", {"name": "Bot"})
    bob_id = agents.partner_of(rsvc, pk(bob))
    rsvc.odoo._agent_pass(partner, bob_id, pk(bot), False)
    assert agents.set_about(rsvc, pk(bob), pk(bot), {"description": "New"})["description"] == "New"
    core.revoke_pass(rsvc, old["id"], "again")
    assert agentcare.descriptions(rsvc) == {pk(bot): "New"}


def test_an_agent_the_belfry_runs_has_its_own_page(home):
    rsvc, c, ada, bob, bot, rex, gus = home
    rsvc.odoo.set_param(
        belfryagents.PARAM + pk(bot), json.dumps({"pubkey": pk(bot), "state": "running"})
    )
    assert belfryagents.get(rsvc, pk(bot)) is not None
    r = call(c, ada, "POST", "/api/v1/agents", {"pubkey": pk(bot), "description": "D"})
    assert (r.status_code, r.json()["error"]) == (409, "run_here")
    path = f"/api/v1/agents/{pk(bot)}/instructions"
    assert call(c, ada, "POST", path, {"instructions": "x"}).json()["error"] == "run_here"
    assert call(c, bot, "GET", path).json()["error"] == "run_here"
    # its name is set as before
    r = call(c, ada, "POST", "/api/v1/agents", {"pubkey": pk(bot), "name": "Lou"})
    assert r.json()["name"] == "Lou"
