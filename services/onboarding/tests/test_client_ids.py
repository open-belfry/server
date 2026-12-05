"""A call sent twice with the same ``client_id`` is done once and answered the same
(retries.repeatable / begin, docs/retries.md)."""

# ruff: noqa: F811 — the fixtures come from the tests of each module
from __future__ import annotations

import json

from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import holder_invites, mailer, mailforward, retries
from belfry_onboarding.app import create_app

from .test_archive import garden
from .test_checkin import cw  # noqa: F401 — fixture
from .test_events import D, make_event, member, ticket
from .test_events import world as world  # noqa: F401, PLC0414 — fixture (cw needs it by name)
from .test_guests import _code, published, rsvc  # noqa: F401 — fixtures
from .test_mailforward import ADA, CH, fw  # noqa: F401 — fixture
from .test_meetingguests import CH as MEETING
from .test_meetingguests import NEW
from .test_meetingguests import world as mg_world  # noqa: F401 — fixture
from .test_roles import call, person, pk
from .test_roles import world as roles_world  # noqa: F401 — fixture

REPLAYED = retries.REPLAYED


def twice(c, key, path, data, cid="first-try-0001"):
    """The same call, with the same client id, two times: both answers."""
    a = call(c, key, path, {**data, "client_id": cid})
    b = call(c, key, path, {**data, "client_id": cid})
    return a, b


def same(a, b, status=200):
    assert a.status_code == status, a.text
    assert REPLAYED not in a.headers
    assert b.status_code == status and b.headers[REPLAYED] == "1", (b.status_code, b.text)
    assert b.json() == a.json()
    return a.json()


def test_a_role_is_made_once(roles_world):
    rsvc, _p, _k, ada, _id, _s = roles_world
    with TestClient(create_app(rsvc)) as c:
        # an error is never remembered: the same id works once the call is right
        bad = call(c, ada, "/roles", {"label": "", "client_id": "first-try-0001"})
        assert bad.status_code == 422
        a, b = twice(c, ada, "/roles", {"label": "Host"})
        made = same(a, b, 201)
        assert "client_id" not in json.dumps(made)
        labels = [r["label"] for r in call(c, ada, "/roles", method="GET").json()["roles"]]
        assert labels.count("Host") == 1
        # without an id the repeat is refused: the label exists
        r = call(c, ada, "/roles", {"label": "Host"})
        assert r.status_code == 409 and r.json()["error"] == "taken"
        # another id is another call
        r = call(c, ada, "/roles", {"label": "Host", "client_id": "second-try-0002"})
        assert r.status_code == 409 and r.json()["error"] == "taken"
        # an id that is not one
        r = call(c, ada, "/roles", {"label": "Cook", "client_id": "short"})
        assert r.status_code == 422 and r.json()["error"] == "invalid"
        # deleting it: a repeat is answered, not "unknown_role"
        rid = next(r["id"] for r in made["roles"] if r["label"] == "Host")
        same(*twice(c, ada, f"/roles/{rid}/delete", {}))
        r = call(c, ada, f"/roles/{rid}/delete", {})
        assert r.status_code == 404 and r.json()["error"] == "unknown_role"


def test_an_answer_is_kept_for_the_account_that_signed(roles_world):
    rsvc, _p, _k, ada, _id, stewards = roles_world
    bob, _ = person(rsvc, "bob@belfry.test", "Bob")
    with TestClient(create_app(rsvc)) as c:
        a = call(c, ada, "/roles", {"label": "Host", "client_id": "first-try-0001"})
        assert a.status_code == 201
        # the same id from someone else is their own call
        r = call(c, bob, "/roles", {"label": "Host", "client_id": "first-try-0001"})
        assert r.status_code == 403 and REPLAYED not in r.headers


def test_a_place_is_added_once(roles_world):
    rsvc, _p, _k, ada, _id, _s = roles_world
    body = {"name": "Moorsel", "country": "BE", "near": "gn:2800866"}
    with TestClient(create_app(rsvc)) as c:
        a, b = twice(c, ada, "/places", body)
        assert same(a, b)["place"]["id"] == "b:1"
        # without an id: the place that is there (the same name and country)
        assert call(c, ada, "/places", body).json()["place"]["id"] == "b:1"


def test_a_guest_link_is_made_once(roles_world):
    rsvc, _p, _k, ada, _id, _s = roles_world
    with TestClient(create_app(rsvc)) as c:
        a, b = twice(c, ada, "/channel-invites", {"channel": "garden"})
        url = same(a, b)["url"]
        # another id (or none) is another link
        other = call(c, ada, "/channel-invites", {"channel": "garden", "client_id": "second-0002"})
        assert other.status_code == 200 and other.json()["url"] != url
        assert call(c, ada, "/channel-invites", {"channel": "garden"}).json()["url"] not in (
            url,
            other.json()["url"],
        )
        assert len(rsvc.odoo.search_read("belfry.invite", [], ["id"])) == 3


def test_joining_and_saving_a_guest_account(roles_world):
    rsvc, published, keycast, ada, _id, _s = roles_world
    with TestClient(create_app(rsvc)) as c:
        url = call(c, ada, "/channel-invites", {"channel": "garden"}).json()["url"]
        path = f"/channel-invites/{url.rsplit('/', 1)[-1]}/join"
        # a new guest: the answer carries a session, which is never kept; the repeat runs again
        # and finds the same account
        session = PrivateKey()
        a, b = twice(c, session, path, {"name": "Gus"})
        assert a.status_code == 200 and a.json()["bunker_url"].startswith("bunker://")
        assert b.status_code == 200 and REPLAYED not in b.headers
        assert b.json()["pubkey"] == a.json()["pubkey"]
        assert sum(1 for kind, _tags in published if kind == 9000) == 1
        # our own key stands in for the guest's identity (the signer holds the real one)
        me = PrivateKey()
        p = rsvc.odoo.search_read(
            "belfry.pass", [["keycast_pubkey", "=", a.json()["pubkey"]]], ["id"]
        )[0]
        rsvc.odoo.write("belfry.pass", [p["id"]], {"keycast_pubkey": pk(me)})
        # the code: one mail, and the first code stays the one that works
        sent = len(mailer.SENT)
        a, b = twice(c, me, "/guest/save", {"email": "gus@example.org"})
        assert same(a, b, 202) == {"sent": True}
        assert len(mailer.SENT) == sent + 1
        code = _code()
        a, b = twice(c, me, "/guest/save/verify", {"email": "gus@example.org", "code": code})
        assert same(a, b)["saved"] is True
        # without an id, the code is spent
        r = call(c, me, "/guest/save/verify", {"email": "gus@example.org", "code": code})
        assert r.status_code == 410 and r.json()["error"] == "expired"


def test_a_name_only_guest_of_a_meeting_is_made_once(mg_world):
    svc, _relay, _who, made = mg_world
    with TestClient(create_app(svc)) as c:
        body = {"channel": MEETING, "name": "Grandma Rose", "client_id": "first-try-0001"}
        a = c.post("/api/meeting-guests", json=body)
        b = c.post("/api/meeting-guests", json=body)
        assert same(a, b) == {"pubkey": NEW, "held": True}
        assert len(made) == 1
        # another id (or none) is another person of that name
        c.post("/api/meeting-guests", json={**body, "client_id": "second-try-0002"})
        c.post("/api/meeting-guests", json={"channel": MEETING, "name": "Grandma Rose"})
        assert len(made) == 3
        # handing it over: a repeat is answered, not "has_email"
        body = {"pubkey": NEW, "email": "rose@example.org", "client_id": "first-try-0001"}
        sent = len(mailer.SENT)
        a = c.post("/api/meeting-guests/transfer", json=body)
        b = c.post("/api/meeting-guests/transfer", json=body)
        assert same(a, b) == {"transferred": True}
        assert len(mailer.SENT) == sent + 1
        r = c.post(
            "/api/meeting-guests/transfer", json={"pubkey": NEW, "email": "rose@example.org"}
        )
        assert r.status_code == 409 and r.json()["error"] == "has_email"


def test_a_forwards_confirmation_is_mailed_once(fw, monkeypatch):
    monkeypatch.setattr(holder_invites, "authenticate", lambda *a: ADA)
    with TestClient(create_app(fw)) as c:

        def send(data):
            return c.post("/api/mail-forward", json=data)

        # setting it while it waits: one mail, and its link keeps working
        body = {"channel": CH, "address": "old@example.net", "client_id": "first-try-0001"}
        a, b = send(body), send(body)
        assert same(a, b)["forward"]["state"] == "pending"
        assert len(fw.mails) == 1
        token = mailforward.load(fw, CH)["token"]
        # sending it again
        body = {"channel": CH, "resend": True, "client_id": "resend-try-0001"}
        a, b = send(body), send(body)
        same(a, b)
        assert len(fw.mails) == 2
        assert mailforward.load(fw, CH)["token"] != token
        # another id is another mail; so is none
        assert send({**body, "client_id": "resend-try-0002"}).status_code == 200
        assert len(fw.mails) == 3


def test_a_ticket_is_taken_once(rsvc, world, keycast):
    rsvc.settings.public_url = "https://belfry.test"
    rsvc.settings.console_url = "https://belfry.belfry.test"
    rsvc.settings.nip05_domain = "belfry.test"
    ada = member(rsvc, "ada@belfry.test", "Ada")
    bea = member(rsvc, "bea@belfry.test", "Bea")
    make_event(world, ada)
    ticket(world, ada, "std", "Standard", quantity=5)
    with TestClient(create_app(rsvc)) as c:
        a, b = twice(c, bea, f"/events/{D}/join", {"ticket": "std"})
        first = same(a, b)
        assert not first.get("already")
        n = sum(1 for e in world.grp.events if e["kind"] == 9000)
        # without an id the repeat says so itself
        assert call(c, bea, f"/events/{D}/join", {"ticket": "std"}).json()["already"] is True
        assert sum(1 for e in world.grp.events if e["kind"] == 9000) == n
        # the id counts for the event it was sent to
        r = call(
            c, bea, "/events/2026-zzzzzz/join", {"ticket": "std", "client_id": "first-try-0001"}
        )
        assert r.status_code == 404 and REPLAYED not in r.headers
        # someone new: the answer carries their session and is not kept; the same account again
        session = PrivateKey()
        a, b = twice(c, session, f"/events/{D}/join", {"ticket": "std", "name": "Gus"})
        assert a.json()["bunker_url"].startswith("bunker://")
        assert b.status_code == 200 and REPLAYED not in b.headers
        assert b.json()["pubkey"] == a.json()["pubkey"]


def test_a_group_is_deleted_once(rsvc, cw, keycast):
    rsvc.settings.public_url = "https://belfry.test"
    rsvc.settings.console_url = "https://belfry.belfry.test"
    ada = member(rsvc, "ada@belfry.test", "Ada")
    bea = member(rsvc, "bea@belfry.test", "Bea")
    cy = member(rsvc, "cy@belfry.test", "Cy")
    garden(cw, ada, bea, cy, "pod-empty")
    with TestClient(create_app(rsvc)) as c:
        a, b = twice(c, bea, "/group-delete", {"channel": "pod-empty"})
        assert same(a, b) == {"channel": "pod-empty", "deleted": True}
        assert sum(1 for e in cw.grp.events if e["kind"] == 9008) == 1
        # without an id the repeat runs again. This test's relay keeps the group's events, so
        # it is deleted a second time; a real relay drops them (then 403 or 404: docs/retries.md)
        r = call(c, bea, "/group-delete", {"channel": "pod-empty"})
        assert r.status_code == 200 and REPLAYED not in r.headers
        assert sum(1 for e in cw.grp.events if e["kind"] == 9008) == 2


def test_an_application_from_the_chat_form_is_filed_once(roles_world):
    rsvc, _p, _k, _ada, _id, _s = roles_world
    body = {"email": "new@example.org", "motivation": "To garden.", "client_id": "first-try-0001"}
    with TestClient(create_app(rsvc)) as c:
        a = c.post("/api/apply", json=body)
        b = c.post("/api/apply", json=body)
        assert same(a, b) == {"ok": True}
        rows = rsvc.odoo.search_read("belfry.application", [], ["email"])
        assert len(rows) == 1
        # another address with the same id is another application
        c.post("/api/apply", json={**body, "email": "other@example.org"})
        assert len(rsvc.odoo.search_read("belfry.application", [], ["email"])) == 2
