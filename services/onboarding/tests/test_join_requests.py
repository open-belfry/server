"""A request to join is a message in the group ``joining`` (joinrequests.py;
docs/join-requests.md): posted as the person, 👍 = a vouch, the thread for the person asking,
the outcome on the message."""

# ruff: noqa: F811
from __future__ import annotations

import itertools
import json
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import apps, charter, followers, joinrequests, mailer, membership
from belfry_onboarding.app import create_app
from belfry_onboarding.places import member_key

from .fakes import FakeRelay
from .test_applyverified import (  # noqa: F401 — fixtures
    NORA,
    WHY,
    apply,
    apps_of,
    belfry,
    bound_keys,
    fresh_limits,
    to,
)
from .test_guestapply import guest
from .test_guests import _code, published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures

GROUPS_KEY = "f" * 64
_ids = itertools.count(1)


def gsign(template):
    """The groups key's signature: an id of its own, as a real one has."""
    return {**template, "pubkey": GROUPS_KEY, "id": f"{next(_ids):056x}aaaaaaaa", "sig": "fake"}


@pytest.fixture
def groups(monkeypatch):
    """The groups relay (the fake takes whatever is published: see the notes in the docs)."""
    r = FakeRelay()
    monkeypatch.setattr(followers, "_relay", lambda svc: (r, gsign))
    charter.forget()
    yield r
    charter.forget()


def held(rsvc, keycast, email, name):
    """A member whose key the signer holds (as every member's is): the belfry signs as them."""
    key, pid = person(rsvc, email, name)
    keycast.users[f"odoo-partner-{pid}"] = {"pubkey": pk(key), "username": name.lower()}
    keycast.status[pk(key)] = "active"
    return key, pid


def of(groups, kind, **tags):
    return [
        e
        for e in groups.events
        if e["kind"] == kind and all([k, v] in [t[:2] for t in e["tags"]] for k, v in tags.items())
    ]


def request_of(groups):
    [e] = of(groups, 9, h="joining", request="join")
    return e


def put(groups, kind, pubkey, content, tags, at=None):
    """An event a member's app published in the group."""
    e = {
        "id": f"{next(_ids):056x}bbbbbbbb",
        "kind": kind,
        "pubkey": pubkey,
        "created_at": int(time.time()) if at is None else at,
        "content": content,
        "tags": [["h", "joining"], *tags],
    }
    groups.events.append(e)
    joinrequests.forget()  # the belfry keeps what it read for a moment
    return e


def listed(c, key):
    r = call(c, key, "/applications", {"list": True})
    assert r.status_code == 200, r.text
    return r.json()["applications"]


def test_the_request_is_posted_as_the_person_once_their_address_is_proven(belfry):
    rsvc, _k, ada, rule, groups = belfry
    nora = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        r = call(
            c,
            nora,
            "/apply/start",
            {"email": NORA, "motivation": WHY, "agreed": [rule], "name": "Nora New"}
            | {"username": "nora"},
        )
        assert r.status_code == 202
        assert not of(groups, 9, h="joining"), "nothing before the address is proven"
        r = call(c, nora, "/apply/verify", {"email": NORA, "code": _code()})
        assert r.json() == {"state": "pending"}, r.text
        # the group is the belfry's: made by the groups key, members only (no page, no flag)
        assert [e["pubkey"] for e in of(groups, 9007, h="joining")] == [GROUPS_KEY]
        [meta] = of(groups, 9002, h="joining")
        assert ["name", "Requests to join"] in meta["tags"] and ["public"] not in meta["tags"]
        # one message, signed as the person, with what they asked and never their address
        e = request_of(groups)
        [row] = rsvc.odoo.search_read(
            "belfry.application", [], ["request_event", "request_author", "applicant_partner"]
        )
        assert e["content"] == WHY and e["id"] == row["request_event"]
        assert ["application", str(row["id"])] in e["tags"]
        assert ["name", "Nora New"] in e["tags"] and ["username", "nora"] in e["tags"]
        assert e["pubkey"] == row["request_author"] != GROUPS_KEY
        assert e["pubkey"] not in (pk(nora), pk(ada)), "their account's key, not the browser's"
        assert NORA not in json.dumps(groups.events) and "nora@" not in json.dumps(groups.events)
        # they stand in the group for the write only: put in without a join line, taken out
        [into] = of(groups, 9000, h="joining")
        [out] = of(groups, 9001, h="joining")
        assert ["p", e["pubkey"], "member"] in into["tags"] and ["reading", "1"] in into["tags"]
        assert ["p", e["pubkey"]] in out["tags"]
        order = [x["id"] for x in groups.events]
        assert order.index(into["id"]) < order.index(e["id"]) < order.index(out["id"])
        # nobody here yet: no pass, so nothing signs them in or lists them
        assert not rsvc.odoo.search_read("belfry.pass", [["partner_id.email", "=", NORA]], ["id"])
        assert apps.member_by_email(rsvc, NORA) is None
        # a repeat finds the request: no second message
        assert apply(c, nora, rule).json() == {"state": "pending"}
        assert len(of(groups, 9, h="joining")) == 1
        # the list names the message
        [item] = listed(c, ada)
        assert item["event"] == e["id"] and item["vouches"] == 0


def test_a_thumbs_up_by_a_member_is_a_vouch(belfry, keycast):
    rsvc, _k, ada, rule, groups = belfry
    bob, _ = held(rsvc, keycast, "bob@belfry.test", "Bob")
    cleo, _ = held(rsvc, keycast, "cleo@belfry.test", "Cleo")
    with TestClient(create_app(rsvc)) as c:
        apply(c, PrivateKey(), rule)
        e = request_of(groups)
        on = [["e", e["id"]], ["p", e["pubkey"]], ["k", "9"]]
        thumb = put(groups, 7, pk(bob), "👍", on, at=1_790_000_000)
        put(groups, 7, pk(cleo), "❤️", on)  # another emoji: a reaction, nothing more
        put(groups, 7, pk(PrivateKey()), "👍", on)  # not a member
        put(groups, 7, e["pubkey"], "+", on)  # the person themselves: not a member either
        [item] = listed(c, ada)
        assert item["vouches"] == 1 and item["vouched"] is False
        assert item["vouches_by"] == [{"pubkey": pk(bob), "name": "Bob", "at": 1_790_000_000}]
        assert listed(c, bob)[0]["vouched"] is True
        # "+" is the same vouch; a skin tone too
        put(groups, 7, pk(cleo), "+", on, at=1_790_000_100)
        assert [v["name"] for v in listed(c, ada)[0]["vouches_by"]] == ["Bob", "Cleo"]
        # taken back by its author (kind 5): it no longer counts; someone else's 5 does nothing
        put(groups, 5, pk(cleo), "", [["e", thumb["id"]]])
        assert listed(c, ada)[0]["vouches"] == 2
        put(groups, 5, pk(bob), "", [["e", thumb["id"]]])
        assert [v["name"] for v in listed(c, ada)[0]["vouches_by"]] == ["Cleo"]


def test_a_vouch_through_the_api_is_a_reaction_and_the_list_works_without_the_relay(
    belfry, keycast
):
    rsvc, _k, ada, rule, groups = belfry
    bob, _ = held(rsvc, keycast, "bob@belfry.test", "Bob")
    dan, _ = person(rsvc, "dan@belfry.test", "Dan")  # the signer does not hold Dan's key
    with TestClient(create_app(rsvc)) as c:
        apply(c, PrivateKey(), rule)
        e = request_of(groups)
        [row] = apps_of(rsvc)
        r = call(c, bob, "/applications", {"vouch": row["id"]})
        assert r.status_code == 200 and r.json()["application"]["vouched"] is True, r.text
        [thumb] = of(groups, 7, h="joining")
        assert thumb["pubkey"] == pk(bob) and thumb["content"] == "👍"
        assert ["e", e["id"]] in thumb["tags"] and ["p", e["pubkey"]] in thumb["tags"]
        assert ["k", "9"] in thumb["tags"]
        # a member writes there as anywhere: nobody is put in or taken out for it
        assert len(of(groups, 9000, h="joining")) == 1
        stored = rsvc.odoo.read_one("belfry.application", row["id"], ["vouched_by"])
        assert not stored["vouched_by"], "the reaction is the vouch"
        # again: no second reaction
        call(c, bob, "/applications", {"vouch": row["id"]})
        assert len(of(groups, 7, h="joining")) == 1
        # someone the belfry can't sign for: the vouch is kept on the request, as before
        r = call(c, dan, "/applications", {"vouch": row["id"]})
        assert r.json()["application"]["vouches"] == 2
        stored = rsvc.odoo.read_one("belfry.application", row["id"], ["vouched_by"])
        assert stored["vouched_by"] == [pk(dan)]
        # the relay can't be read: the list still answers, with the vouches it keeps
        groups.fail = True
        joinrequests.forget()
        [item] = listed(c, ada)
        assert [v["name"] for v in item["vouches_by"]] == ["Dan"]
        groups.fail = False
        joinrequests.forget()
        # taken back: the reaction is deleted as the member
        r = call(c, bob, "/applications", {"vouch": row["id"], "on": False})
        assert r.json()["application"]["vouched"] is False
        [gone] = of(groups, 5, h="joining")
        assert gone["pubkey"] == pk(bob) and ["e", thumb["id"]] in gone["tags"]
        assert [v["name"] for v in listed(c, ada)[0]["vouches_by"]] == ["Dan"]


def test_enough_thumbs_accept_the_request_and_the_outcome_is_on_the_message(belfry, keycast):
    rsvc, _k, ada, rule, groups = belfry
    bob, _ = held(rsvc, keycast, "bob@belfry.test", "Bob")
    nora = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        call(c, ada, "/membership", {"accept": "vouches", "vouches": 1})
        apply(c, nora, rule)
        e = request_of(groups)
        assert membership.settle(rsvc) == []
        put(groups, 7, pk(bob), "👍", [["e", e["id"]], ["k", "9"]])
        [done] = membership.settle(rsvc)  # the watcher's round
        assert rsvc.odoo.read_one("belfry.application", done, ["state"])["state"] == "accepted"
        [label] = of(groups, 1985, h="joining")
        assert label["pubkey"] == GROUPS_KEY and ["e", e["id"]] in label["tags"]
        assert ["L", "belfry/request"] in label["tags"]
        assert ["l", "accepted", "belfry/request"] in label["tags"]
        assert ["by", "vouches"] in label["tags"]
        assert call(c, nora, "/apply/status", {}).json()["state"] == "approved"


def test_the_person_asking_reads_and_writes_their_thread_through_the_belfry(belfry, keycast):
    rsvc, _k, ada, rule, groups = belfry
    bob, _ = held(rsvc, keycast, "bob@belfry.test", "Bob")
    nora, stranger = PrivateKey(), PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        apply(c, nora, rule, name="Nora New")
        e = request_of(groups)
        got = call(c, nora, "/apply/status", {}).json()
        assert got["thread"] == {"id": e["id"], "comments": [], "reactions": []}
        on = [["E", e["id"], "", e["pubkey"]], ["K", "9"], ["e", e["id"]], ["k", "9"]]
        reply = put(groups, 1111, pk(bob), "Which Saturdays?", on, at=1_790_000_000)
        put(groups, 1111, pk(bob), "(deleted)", on)
        put(groups, 5, pk(bob), "", [["e", groups.events[-1]["id"]]])
        put(groups, 7, pk(bob), "👍", [["e", e["id"]], ["k", "9"]])
        put(groups, 7, pk(ada), "+", [["e", e["id"]], ["k", "9"]])
        put(groups, 7, pk(ada), "🎉", [["e", e["id"]], ["k", "9"]])
        thread = call(c, nora, "/apply/status", {}).json()["thread"]
        assert thread["comments"] == [
            {
                "id": reply["id"],
                "name": "Bob",
                "text": "Which Saturdays?",
                "at": 1_790_000_000,
                "mine": False,
            }
        ]
        assert thread["reactions"] == [{"emoji": "👍", "count": 2}, {"emoji": "🎉", "count": 1}]
        assert pk(bob) not in json.dumps(thread), "names, never keys"
        # an edit by its author shows, with when
        put(groups, 1010, pk(bob), "Which Saturdays, Nora?", [["e", reply["id"]]], at=1_790_000_500)
        [shown] = call(c, nora, "/apply/status", {}).json()["thread"]["comments"]
        assert shown["text"] == "Which Saturdays, Nora?" and shown["edited_at"] == 1_790_000_500
        # they answer: a reply in the thread, signed as them; a repeat is answered, not posted
        body = {"text": " Every other one. ", "client_id": "retry-0001"}
        r = call(c, nora, "/apply/comment", body)
        assert r.status_code == 200, r.text
        mine = r.json()["comment"]
        assert mine["text"] == "Every other one." and mine["mine"] is True
        assert mine["name"] == "Nora New"
        again = call(c, nora, "/apply/comment", body)
        assert again.json() == r.json() and again.headers["X-Belfry-Replayed"] == "1"
        [posted] = [x for x in of(groups, 1111, h="joining") if x["pubkey"] == e["pubkey"]]
        assert posted["id"] == mine["id"] and ["E", e["id"], "", e["pubkey"]] in posted["tags"]
        assert ["K", "9"] in posted["tags"]
        # in for the write, out after it: twice now (the request, the reply)
        assert len(of(groups, 9000, h="joining")) == len(of(groups, 9001, h="joining")) == 2
        both = call(c, nora, "/apply/status", {}).json()["thread"]["comments"]
        assert [(x["name"], x["mine"]) for x in both] == [("Bob", False), ("Nora New", True)]
        # only their own key speaks for the request; words are needed
        r = call(c, stranger, "/apply/comment", {"text": "hi"})
        assert r.status_code == 404 and r.json()["error"] == "not_found"
        for bad in ("", "  ", "x" * 2001, 7):
            r = call(c, nora, "/apply/comment", {"text": bad})
            assert r.status_code == 422 and r.json()["error"] == "invalid"
        # the relay is down: 503, tried again
        groups.fail = True
        r = call(c, nora, "/apply/comment", {"text": "Still there?"})
        assert r.status_code == 503 and r.json()["error"] == "relay"
        assert call(c, nora, "/apply/status", {}).json()["state"] == "pending"  # no thread, no 503


def test_members_replies_are_mailed_to_the_person_once_an_hour(belfry, keycast):
    rsvc, _k, _ada, rule, groups = belfry
    bob, _ = held(rsvc, keycast, "bob@belfry.test", "Bob")
    with TestClient(create_app(rsvc)) as c:
        apply(c, PrivateKey(), rule, name="Nora New")
        e = request_of(groups)
        on = [["E", e["id"]], ["K", "9"]]
        mailer.SENT.clear()
        assert joinrequests.mail_replies(rsvc) == 0
        put(groups, 1111, pk(bob), "Which Saturdays?", on, at=1_790_000_000)
        put(groups, 1111, e["pubkey"], "Every other one.", on, at=1_790_000_010)  # their own
        assert joinrequests.mail_replies(rsvc, now=1_790_000_100) == 1
        [mail] = to(NORA)
        text = mail.get_body(preferencelist=("plain",)).get_content()
        assert mail["Subject"].startswith("1 new reply to your request to join")
        assert "Bob: Which Saturdays?" in text and "chat.belfry.test" in text
        assert "Every other one." not in text
        # more within the hour: they wait; then one mail with both
        put(groups, 1111, pk(bob), "And tools?", on, at=1_790_000_200)
        put(groups, 1111, pk(bob), "We have a stand.", on, at=1_790_000_300)
        assert joinrequests.mail_replies(rsvc, now=1_790_000_400) == 0
        assert joinrequests.mail_replies(rsvc, now=1_790_003_800) == 1
        assert to(NORA)[-1]["Subject"].startswith("2 new replies to your request")
        assert joinrequests.mail_replies(rsvc, now=1_790_009_000) == 0


def test_accepting_writes_the_outcome_and_the_same_account_is_the_member(belfry, monkeypatch):
    rsvc, _k, ada, rule, groups = belfry
    bound = bound_keys(rsvc, monkeypatch)
    nora = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        apply(c, nora, rule, name="Nora New")
        e = request_of(groups)
        [row] = apps_of(rsvc)
        assert bound == [], "no session while they wait"
        r = call(c, ada, "/applications", {"decide": row["id"], "approve": True})
        assert r.json()["application"]["state"] == "accepted", r.text
        [label] = of(groups, 1985, h="joining")
        assert label["pubkey"] == GROUPS_KEY and ["e", e["id"]] in label["tags"]
        assert ["l", "accepted", "belfry/request"] in label["tags"]
        assert ["by", pk(ada)] in label["tags"]
        assert "admin@" not in json.dumps(label), "who decided is a key, never an address"
        # the key that signed the request is the member's key
        [p] = rsvc.odoo.search_read(
            "belfry.pass", [["partner_id.email", "=", NORA]], ["state", "tier", "keycast_pubkey"]
        )
        assert (p["state"], p["tier"], p["keycast_pubkey"]) == ("active", "member", e["pubkey"])
        assert member_key(rsvc, e["pubkey"]) is not None
        assert pk(ada) != e["pubkey"] and e["pubkey"] not in apps.admin_pubkeys(rsvc)
        # the browser that waited gets its session on that account, bound to its own key
        got = call(c, nora, "/apply/status", {}).json()
        assert got["state"] == "approved" and got["pubkey"] == e["pubkey"]
        assert bound == [("Chat", pk(nora))]
        # written once: the round has nothing left to write
        assert joinrequests.outcomes(rsvc) == 0
        r = call(c, nora, "/apply/comment", {"text": "Thanks!"})
        assert r.status_code == 409 and r.json()["error"] == "decided"


def test_declining_marks_the_message_and_their_reading_ends_after_a_week(belfry):
    rsvc, _k, ada, rule, groups = belfry
    nora = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        apply(c, nora, rule)
        e = request_of(groups)
        [row] = apps_of(rsvc)
        r = call(c, ada, "/applications", {"decide": row["id"], "approve": False})
        assert r.json()["application"]["state"] == "declined"
        [label] = of(groups, 1985, h="joining")
        assert ["l", "declined", "belfry/request"] in label["tags"]
        assert ["e", e["id"]] in label["tags"] and ["by", pk(ada)] in label["tags"]
        r = call(c, nora, "/apply/comment", {"text": "Why?"})
        assert r.status_code == 409 and r.json()["error"] == "decided"
        got = call(c, nora, "/apply/status", {}).json()
        assert got["state"] == "declined" and got["thread"]["id"] == e["id"]
        # a week later the thread is no longer theirs to read
        rsvc.odoo.write("belfry.application", [row["id"]], {"handled_at": "2026-01-01 00:00:00"})
        assert call(c, nora, "/apply/status", {}).json() == {"state": "declined"}
        assert not rsvc.odoo.search_read("belfry.pass", [["partner_id.email", "=", NORA]], ["id"])


def test_the_outcome_is_written_later_when_the_relay_was_down(belfry):
    rsvc, _k, ada, rule, groups = belfry
    with TestClient(create_app(rsvc)) as c:
        apply(c, PrivateKey(), rule)
        [row] = apps_of(rsvc)
        real = groups.publish

        def no_labels(event, sign):
            if event["kind"] == 1985:
                raise RuntimeError("relay down")
            real(event, sign)

        groups.publish = no_labels
        r = call(c, ada, "/applications", {"decide": row["id"], "approve": False})
        assert r.json()["application"]["state"] == "declined", "the decision stands"
        assert not of(groups, 1985, h="joining")
        groups.publish = real
        assert joinrequests.outcomes(rsvc) == 1
        [label] = of(groups, 1985, h="joining")
        assert ["l", "declined", "belfry/request"] in label["tags"]
        assert ["by", pk(ada)] in label["tags"]


def test_nothing_is_stored_when_the_message_cannot_be_posted(belfry):
    rsvc, _k, ada, rule, groups = belfry
    nora = PrivateKey()
    form = {"email": NORA, "motivation": WHY, "agreed": [rule], "name": "Nora New"}
    with TestClient(create_app(rsvc)) as c:
        assert call(c, nora, "/apply/start", form).status_code == 202
        code = _code()
        mailer.SENT.clear()
        groups.fail = True
        r = call(c, nora, "/apply/verify", {"email": NORA, "code": code})
        assert r.status_code == 503 and r.json()["error"] == "relay", r.text
        assert not apps_of(rsvc), "no request without its message"
        assert not mailer.SENT, "the admins are not told"
        proof = r.json()["proof"]
        # the code is used: the proof stands in for it, also while the relay is still down
        r = call(c, nora, "/apply/start", {**form, "proof": proof})
        assert r.status_code == 503 and not apps_of(rsvc)
        # the message itself refused while the rest of the relay answers: the same
        groups.fail = False
        real = groups.publish

        def no_messages(event, sign):
            if event["kind"] == 9:
                raise RuntimeError("relay down")
            real(event, sign)

        groups.publish = no_messages
        r = call(c, nora, "/apply/start", {**form, "proof": proof})
        assert r.status_code == 503 and not apps_of(rsvc)
        assert len(of(groups, 9000, h="joining")) == len(of(groups, 9001, h="joining")) == 1
        groups.publish = real
        r = call(c, nora, "/apply/start", {**form, "proof": r.json()["proof"]})
        assert r.status_code == 200 and r.json() == {"state": "pending"}, r.text
        [row] = rsvc.odoo.search_read(
            "belfry.application", [], ["request_event", "request_author", "state"]
        )
        e = request_of(groups)
        assert row["request_event"] == e["id"] and row["state"] == "new"
        # the account made at the first try is the one that signed
        assert len(rsvc.odoo.search_read("res.partner", [["email", "=", NORA]], ["id"])) == 1
        assert listed(c, ada)[0]["event"] == e["id"]


def test_the_old_forms_application_is_a_message_by_the_belfry(belfry, keycast):
    rsvc, _k, ada, rule, groups = belfry
    olga = "olga@example.org"
    with TestClient(create_app(rsvc)) as c:
        body = {"email": olga, "motivation": WHY, "agreed": [rule], "name": "Olga Old"}
        assert c.post("/api/apply", json=body).json() == {"ok": True}
        e = request_of(groups)
        # nobody proved the address: no account signs, the groups key posts what was typed
        assert e["pubkey"] == GROUPS_KEY and e["content"] == WHY
        assert ["name", "Olga Old"] in e["tags"] and ["form", "1"] in e["tags"]
        assert olga not in json.dumps(groups.events)
        assert not of(groups, 9000, h="joining")
        assert not rsvc.odoo.search_read("res.partner", [["email", "=", olga]], ["id"])
        [item] = listed(c, ada)
        assert item["event"] == e["id"] and item["verified"] is False
        # accepted as before: an invite; the message says accepted
        r = call(c, ada, "/applications", {"decide": item["id"], "approve": True})
        assert r.json()["application"]["state"] == "invited"
        [label] = of(groups, 1985, h="joining")
        assert ["l", "accepted", "belfry/request"] in label["tags"]


def test_the_owner_of_the_address_asks_again_in_their_own_words(belfry, keycast):
    rsvc, _k, ada, rule, groups = belfry
    bob, _ = held(rsvc, keycast, "bob@belfry.test", "Bob")
    nora = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        body = {"email": NORA, "motivation": "typed by anyone", "agreed": [rule]}
        assert c.post("/api/apply", json=body).json() == {"ok": True}
        first = request_of(groups)
        put(groups, 7, pk(bob), "👍", [["e", first["id"]], ["k", "9"]], at=1_790_000_000)
        assert apply(c, nora, rule, name="Nora New").json() == {"state": "pending"}
        # their own message replaces the form's (deleted by the groups key); the vouch is kept
        [gone] = of(groups, 9005, h="joining")
        assert ["e", first["id"]] in gone["tags"]
        mine = [e for e in of(groups, 9, h="joining") if e["pubkey"] != GROUPS_KEY]
        assert [e["content"] for e in mine] == [WHY]
        [item] = listed(c, ada)
        assert item["event"] == mine[0]["id"] and item["verified"] is True
        assert item["vouches_by"] == [{"pubkey": pk(bob), "name": "Bob", "at": 1_790_000_000}]


def test_a_saved_guest_asks_from_the_app_with_their_own_key(belfry, keycast):
    rsvc, _k, ada, rule, groups = belfry
    gus, _pid = guest(rsvc, keycast, pk(ada))
    with TestClient(create_app(rsvc)) as c:
        r = call(c, gus, "/applications", {"apply": {"answer": "I garden.", "agreed": [rule]}})
        assert r.status_code == 200, r.text
        e = request_of(groups)
        assert e["pubkey"] == pk(gus) and e["content"] == "I garden."
        assert ["name", "Gus Guest"] in e["tags"]
        assert "gus@" not in json.dumps(groups.events)
        # they hold a session: in the group for the write only, so it reads no other request
        [into] = of(groups, 9000, h="joining")
        [out] = of(groups, 9001, h="joining")
        assert ["p", pk(gus), "member"] in into["tags"] and ["p", pk(gus)] in out["tags"]
        # the same two calls, with their own key
        got = call(c, gus, "/apply/status", {}).json()
        assert got["state"] == "pending" and got["thread"]["id"] == e["id"]
        assert "email" not in got
        r = call(c, gus, "/apply/comment", {"text": "Tuesdays too."})
        assert r.status_code == 200 and r.json()["comment"]["name"] == "Gus Guest"
        assert listed(c, ada)[0]["event"] == e["id"]
        # the relay is down: no half-made request
        r = call(c, ada, "/applications", {"decide": listed(c, ada)[0]["id"], "approve": False})
        assert r.json()["application"]["state"] == "declined"
        groups.fail = True
        r = call(c, gus, "/applications", {"apply": {"answer": "Again.", "agreed": [rule]}})
        assert r.status_code == 503 and r.json()["error"] == "relay"
        assert [a["state"] for a in apps_of(rsvc)] == ["declined"]


def test_a_removal_that_failed_is_done_by_the_round(belfry):
    rsvc, _k, _ada, rule, groups = belfry
    real = groups.publish

    def no_removals(event, sign):
        if event["kind"] == 9001:
            raise RuntimeError("relay down")
        real(event, sign)

    with TestClient(create_app(rsvc)) as c:
        groups.publish = no_removals
        assert apply(c, PrivateKey(), rule).json() == {"state": "pending"}
        e = request_of(groups)
        assert not of(groups, 9001, h="joining")
        groups.publish = real
        assert joinrequests.leave_again(rsvc) == 1
        [out] = of(groups, 9001, h="joining")
        assert ["p", e["pubkey"]] in out["tags"]
        assert joinrequests.leave_again(rsvc) == 0


def test_the_group_takes_no_mail_no_digest_and_no_page(belfry):
    from belfry_onboarding import mail, usernames, webthreads

    rsvc, _k, ada, _rule, groups = belfry
    with TestClient(create_app(rsvc)) as c:
        joinrequests.ensure_group(rsvc)
        assert joinrequests.ensure_group(rsvc) is False, "made once"
        assert len(of(groups, 9007, h="joining")) == 1
        groups.events.append(
            {
                "id": "c" * 64,
                "kind": 39000,
                "pubkey": GROUPS_KEY,
                "created_at": 1,
                "tags": [["d", "joining"], ["name", "Requests to join"]],
                "content": "",
            }
        )
        assert ("joining", "Requests to join") not in mail._top_channels(rsvc)
        assert "joining" in usernames.RESERVED
        assert followers.follow(rsvc, 1, "joining") is False
        r = call(c, ada, "/mail-alias", {"channel": "joining"})
        assert r.status_code == 404 and r.json()["error"] == "unknown_channel"
        # an admin's page setting for it is ignored
        groups.events.append(
            {
                "id": "d" * 64,
                "kind": 30078,
                "pubkey": pk(ada),
                "created_at": 2,
                "tags": [["d", "belfry:web:joining"], ["h", "joining"], ["t", "belfry-web"]],
                "content": json.dumps({"on": True, "slug": "joining", "visibility": "public"}),
            }
        )
        assert webthreads._read_sites(rsvc, groups, gsign) == {}
