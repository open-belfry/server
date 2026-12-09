"""Who runs a closed group, and who keeps it safe (docs/checkin.md "Who runs a closed group").

The owner, 2026-12-09: a belfry steward is not automatically a steward of a closed group. Running
it (settings, requests to join, roles, inviting, its mail and card settings) belongs to its own
stewards, its creator and the people made steward of it; the belfry's stewards keep the safety
actions (remove a message, remove a person, archive, delete)."""
# ruff: noqa: F811 — the fixtures come from test_events / test_checkin / test_moderation

from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from belfry_onboarding import cards, checkin, guests, mail, mailalias, mailforward, whois
from belfry_onboarding.app import create_app

from .test_archive import delete_post
from .test_checkin import HOST, cw, decide_post, meta_post, roles_post  # noqa: F401 — fixtures
from .test_events import GROUP, World, make_event, member, pk, rsvc, world  # noqa: F401
from .test_holder_invites import nip98
from .test_moderation import mw  # noqa: F401 — fixtures
from .test_moderation import post as delete_message

POD = "pod-garden"
OPEN = "kitchen"


def powers_post(c, key, data):
    body = json.dumps(data).encode()
    time.sleep(1.05)
    url = "https://belfry.belfry.test/api/v1/group-powers"
    return c.post(
        "/api/v1/group-powers",
        content=body,
        headers={**HOST, "Authorization": nip98(key, url, "POST", body)},
    )


def people(rsvc):
    """Ada made the group, Bea is its steward by role, Cy a plain member of it, Sam a steward
    of the belfry who is none of those, Dan a member of the belfry outside the group."""
    return tuple(
        member(rsvc, f"{n.lower()}@belfry.test", n) for n in ("Ada", "Bea", "Cy", "Sam", "Dan")
    )


def closed_group(w: World, ada, bea, cy, sam, group: str = POD, private: bool = False) -> None:
    w.put(ada, 9007, [["h", group]])
    access = [["closed"], ["private"]] if private else [["closed"]]
    w.put(w.gkey, 39000, [["d", group], ["name", "Garden"], ["about", "Roof"], *access])
    # the relay lists its creator and, through zooid's patch, every belfry admin
    w.admins(group, [pk(ada), pk(sam)])
    w.put(w.gkey, 9000, [["h", group], ["p", pk(bea), "admin"], ["role", "admin"]])
    w.put(w.gkey, 9000, [["h", group], ["p", pk(cy)]])
    w.belfry_admins = {pk(sam)}  # type: ignore[attr-defined]


def open_channel(w: World, ada, cy, sam, group: str = OPEN) -> None:
    w.put(ada, 9007, [["h", group]])
    w.put(w.gkey, 39000, [["d", group], ["name", "Kitchen"]])
    w.admins(group, [pk(ada), pk(sam)])
    w.put(w.gkey, 9000, [["h", group], ["p", pk(cy)]])
    w.belfry_admins = {pk(sam)}  # type: ignore[attr-defined]


def test_the_rule(rsvc, cw):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    st = checkin.group_state(rsvc, POD)
    assert st.closed is True
    assert st.own == st.running == {pk(ada), pk(bea)}
    assert pk(sam) in st.admins  # the relay's list still names the belfry's admins
    for who, runs, safe in ((ada, 1, 1), (bea, 1, 1), (cy, 0, 0), (sam, 0, 1), (dan, 0, 0)):
        assert checkin.runs(rsvc, st, pk(who)) is bool(runs)
        assert checkin.keeps_safe(rsvc, st, pk(who)) is bool(safe)
    assert checkin.orphaned(rsvc, st) is False
    # a belfry steward who was made steward of it runs it like the others
    cw.put(cw.gkey, 9000, [["h", POD], ["p", pk(sam), "admin"], ["role", "admin"]])
    assert checkin.runs(rsvc, checkin.group_state(rsvc, POD), pk(sam)) is True


def test_settings_of_a_closed_group(rsvc, cw):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    with TestClient(create_app(rsvc)) as c:
        for body in (
            {"channel": POD, "name": "Mine now"},
            {"channel": POD, "closed": False},  # nor opening it to get it back
            {"channel": POD, "private": True},
            {"channel": POD, "vouches": 2},
            {"channel": POD, "archived": True, "name": "Mine now"},
            {"channel": POD},
        ):
            r = meta_post(c, sam, body)
            assert r.status_code == 403 and r.json()["error"] == "not_allowed", body
        assert meta_post(c, cy, {"channel": POD, "name": "x"}).status_code == 403
        assert meta_post(c, ada, {"channel": POD, "name": "Roof garden"}).status_code == 200
        r = meta_post(c, bea, {"channel": POD, "about": "Beans"})
        assert r.status_code == 200 and r.json()["closed"] is True
        # safety: the belfry's steward archives and unarchives it, a member doesn't
        assert meta_post(c, cy, {"channel": POD, "archived": True}).status_code == 403
        r = meta_post(c, sam, {"channel": POD, "archived": True})
        assert r.status_code == 200 and r.json()["archived"] is True, r.text
        r = meta_post(c, sam, {"channel": POD, "archived": False})
        assert r.status_code == 200 and r.json()["archived"] is False
        e = cw.grp.events[-1]
        assert e["kind"] == 9002 and ["closed"] in e["tags"] and ["archived", "0"] in e["tags"]


def test_requests_to_join_a_closed_group(rsvc, cw):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    cw.put(dan, 9021, [["h", POD]], "I grow beans")
    ask = {"channel": POD, "pubkey": pk(dan), "action": "approve"}
    with TestClient(create_app(rsvc)) as c:
        for who in (sam, cy):
            r = decide_post(c, who, ask)
            assert r.status_code == 403 and r.json()["error"] == "not_allowed"
            r = decide_post(c, who, {**ask, "action": "decline"})
            assert r.status_code == 403 and r.json()["error"] == "not_allowed"
        r = decide_post(c, bea, ask)
        assert r.json() == {"approved": True}
        assert ["by", pk(bea)] in cw.grp.events[-1]["tags"]


def test_roles_in_a_closed_group(rsvc, cw, keycast):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    with TestClient(create_app(rsvc)) as c:
        n = len(cw.grp.events)
        # the belfry's steward gives and takes no role
        for body in (
            {"channel": POD, "pubkey": pk(cy), "role": "admin"},
            {"channel": POD, "pubkey": pk(bea), "role": "member"},
            {"channel": POD, "pubkey": pk(sam), "role": "admin"},  # nor themselves
        ):
            r = roles_post(c, sam, body)
            assert r.status_code == 403 and r.json()["error"] == "not_allowed", body
        r = roles_post(c, cy, {"channel": POD, "pubkey": pk(cy), "role": "admin"})
        assert r.status_code == 403
        assert len(cw.grp.events) == n
        # the relay's list puts a belfry admin neither inside nor among its stewards
        r = roles_post(c, ada, {"channel": POD, "pubkey": pk(sam), "role": "admin"})
        assert r.status_code == 409 and r.json()["error"] == "not_in_group"
        # its own stewards do, also to one another; the creator stays
        r = roles_post(c, bea, {"channel": POD, "pubkey": pk(cy), "role": "admin"})
        assert r.status_code == 200 and r.json() == {"role": "admin"}
        r = roles_post(c, ada, {"channel": POD, "pubkey": pk(cy), "role": "member"})
        assert r.status_code == 200 and r.json() == {"role": "member"}
        r = roles_post(c, bea, {"channel": POD, "pubkey": pk(ada), "role": "member"})
        assert r.status_code == 409 and r.json()["error"] == "always_admin"
        # safety: the belfry's steward takes a person out; a member takes nobody out
        r = roles_post(c, cy, {"channel": POD, "pubkey": pk(cy), "role": "removed"})
        assert r.status_code == 403
        r = roles_post(c, sam, {"channel": POD, "pubkey": pk(cy), "role": "removed"})
        assert r.status_code == 200 and r.json() == {"role": "removed"}
        e = cw.grp.events[-1]
        assert e["kind"] == 9001 and ["p", pk(cy)] in e["tags"] and ["by", pk(sam)] in e["tags"]
        # a belfry admin who joined is a member like any other: its stewards can take them out
        cw.put(cw.gkey, 9000, [["h", POD], ["p", pk(sam)]])
        r = roles_post(c, bea, {"channel": POD, "pubkey": pk(sam), "role": "removed"})
        assert r.status_code == 200, r.text


def test_an_orphaned_closed_group_gets_a_steward_from_the_belfry(rsvc, cw, keycast, monkeypatch):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    real = whois.kinds
    gone: set[str] = set()
    monkeypatch.setattr(
        whois, "kinds", lambda svc: {k: v for k, v in real(svc).items() if k not in gone}
    )
    appoint = {"channel": POD, "pubkey": pk(cy), "role": "admin"}
    with TestClient(create_app(rsvc)) as c:
        # one steward still has a pass: not orphaned
        gone.add(pk(ada))
        assert checkin.orphaned(rsvc, checkin.group_state(rsvc, POD)) is False
        assert roles_post(c, sam, appoint).status_code == 403
        assert powers_post(c, sam, {"channel": POD}).json()["appoint"] is False
        # none has: the belfry's steward may appoint, and nothing else
        gone.add(pk(bea))
        assert checkin.orphaned(rsvc, checkin.group_state(rsvc, POD)) is True
        got = powers_post(c, sam, {"channel": POD}).json()
        assert got["runs"] is False and got["safety"] is True and got["appoint"] is True
        assert meta_post(c, sam, {"channel": POD, "name": "Mine now"}).status_code == 403
        r = roles_post(c, sam, {"channel": POD, "pubkey": pk(sam), "role": "admin"})
        assert r.status_code == 409 and r.json()["error"] == "not_in_group"  # not themselves
        r = roles_post(c, sam, {"channel": POD, "pubkey": pk(dan), "role": "admin"})
        assert r.status_code == 409 and r.json()["error"] == "not_in_group"  # one of its members
        r = roles_post(c, cy, appoint)
        assert r.status_code == 403  # nor a member, themselves
        r = roles_post(c, sam, appoint)
        assert r.status_code == 200 and r.json() == {"role": "admin"}, r.text
        e = cw.grp.events[-1]
        assert e["kind"] == 9000 and ["p", pk(cy), "admin"] in e["tags"]
        assert ["by", pk(sam)] in e["tags"]
        # it has a steward again: the belfry's steward is back to the safety actions
        st = checkin.group_state(rsvc, POD)
        assert checkin.orphaned(rsvc, st) is False and checkin.runs(rsvc, st, pk(cy)) is True
        r = roles_post(c, sam, {"channel": POD, "pubkey": pk(bea), "role": "admin"})
        assert r.status_code == 403
        assert meta_post(c, cy, {"channel": POD, "name": "Roof"}).status_code == 200


def test_messages_and_the_group_itself_stay_with_the_belfrys_stewards(rsvc, mw):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(mw, ada, bea, cy, sam)
    one = mw.put(cy, 9, [["h", POD]], "one")
    two = mw.put(cy, 9, [["h", POD]], "two")
    with TestClient(create_app(rsvc)) as c:
        r = delete_message(c, dan, {"channel": POD, "id": one["id"]})
        assert r.status_code == 403
        r = delete_message(c, sam, {"channel": POD, "id": one["id"]})
        assert r.status_code == 200 and r.json()["ids"] == [one["id"]], r.text
        r = delete_message(c, bea, {"channel": POD, "id": two["id"]})
        assert r.status_code == 200 and r.json()["ids"] == [two["id"]]
        # deleting the (now empty) group: the belfry's steward too, a member not
        r = delete_post(c, cy, {"channel": POD})
        assert r.status_code == 403 and r.json()["error"] == "not_allowed"
        r = delete_post(c, sam, {"channel": POD})
        assert r.status_code == 200 and r.json()["deleted"] is True, r.text


def test_inviting_mail_and_cards_of_a_closed_group(rsvc, cw, monkeypatch):
    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    open_channel(cw, ada, cy, sam)
    monkeypatch.setattr(guests, "_closed", lambda svc, ch: ch == POD)
    monkeypatch.setattr(guests, "_in_channel", lambda svc, ch, k: ch == POD and k == pk(cy))
    # inviting: its stewards and its members; not the belfry's steward, not an outsider
    assert mail.group_admins(rsvc, POD) == {pk(ada), pk(bea)}
    for who, may in ((ada, True), (bea, True), (cy, True), (sam, False), (dan, False)):
        assert guests.may_invite(rsvc, pk(who), POD, False) is may
    assert guests.may_invite(rsvc, pk(sam), POD, True) is False  # the register's steward flag
    assert guests.may_invite(rsvc, pk(sam), OPEN, False) is True
    # its mail settings (forwarding, the address check) and its card
    for who, may in ((ada, True), (bea, True), (cy, False), (sam, False), (dan, False)):
        assert mailforward.may_edit(rsvc, pk(who), POD) is may
        assert cards._may_manage(rsvc, pk(who), POD) is may
    assert mailforward.may_edit(rsvc, pk(sam), OPEN) is True
    assert cards._may_manage(rsvc, pk(sam), OPEN) is True
    # retiring a card stops its link: a safety action, the belfry's steward too
    assert cards._may_manage(rsvc, pk(sam), POD, safety=True) is True
    assert cards._may_manage(rsvc, pk(cy), POD, safety=True) is False
    # choosing its address: a belfry admin, and here only one who also runs the group
    assert mailalias.info(rsvc, pk(sam), POD)["may_set"] is False
    assert mailalias.info(rsvc, pk(sam), OPEN)["may_set"] is True
    cw.put(cw.gkey, 9000, [["h", POD], ["p", pk(sam), "admin"], ["role", "admin"]])
    assert mailalias.info(rsvc, pk(sam), POD)["may_set"] is True


def test_a_shared_inbox_setting_of_a_closed_group(rsvc, cw, monkeypatch):
    """Only the setting of the group's own stewards (or the belfry's own key) turns it on."""
    from belfry_onboarding import followers, webthreads

    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam)
    monkeypatch.setattr(followers, "_relay", lambda svc: (cw.grp, None))
    monkeypatch.setattr(webthreads, "_groups_pubkey", lambda svc: pk(cw.gkey))

    def setting(key, on: bool, at: int) -> None:
        tags = [["d", mail.inbox_d(POD)], ["h", POD]]
        cw.put(key, 30078, tags, json.dumps({"on": on}), at=at)

    now = int(time.time())
    setting(sam, True, now - 30)
    assert mail.inbox_now(rsvc, POD) is False
    setting(bea, True, now - 20)
    assert mail.inbox_now(rsvc, POD) is True
    setting(sam, False, now - 10)  # nor turns it off
    assert mail.inbox_now(rsvc, POD) is True
    setting(cw.gkey, False, now - 5)  # `belfry inbox`, the console
    assert mail.inbox_now(rsvc, POD) is False


def test_an_open_channel_is_unchanged(rsvc, cw, keycast):
    ada, bea, cy, sam, dan = people(rsvc)
    open_channel(cw, ada, cy, sam)
    st = checkin.group_state(rsvc, OPEN)
    assert st.closed is False and checkin.runs(rsvc, st, pk(sam)) is True
    assert checkin.orphaned(rsvc, st) is False
    cw.put(dan, 9021, [["h", OPEN]], "hello")
    with TestClient(create_app(rsvc)) as c:
        got = powers_post(c, sam, {"channel": OPEN}).json()
        assert got["runs"] is True and got["safety"] is True and got["appoint"] is False
        assert meta_post(c, sam, {"channel": OPEN, "name": "Big kitchen"}).status_code == 200
        r = decide_post(c, sam, {"channel": OPEN, "pubkey": pk(dan), "action": "approve"})
        assert r.json() == {"approved": True}
        r = roles_post(c, sam, {"channel": OPEN, "pubkey": pk(cy), "role": "admin"})
        assert r.status_code == 200 and r.json() == {"role": "admin"}
        r = roles_post(c, sam, {"channel": OPEN, "pubkey": pk(cy), "role": "member"})
        assert r.status_code == 200
        # the belfry's admins stay admins of an open channel
        r = roles_post(c, ada, {"channel": OPEN, "pubkey": pk(sam), "role": "removed"})
        assert r.status_code == 409 and r.json()["error"] == "always_admin"
        # closing it is theirs too; from then on it is its own stewards'
        r = meta_post(c, sam, {"channel": OPEN, "closed": True})
        assert r.status_code == 200 and r.json()["closed"] is True
        cw.put(cw.gkey, 39000, [["d", OPEN], ["name", "Big kitchen"], ["closed"]])
        r = meta_post(c, sam, {"channel": OPEN, "closed": False})
        assert r.status_code == 403 and r.json()["error"] == "not_allowed"
        assert meta_post(c, ada, {"channel": OPEN, "closed": False}).status_code == 200


def test_an_event_is_unchanged(rsvc, cw):
    ada, bea, cy, sam, dan = people(rsvc)
    make_event(cw, ada)
    cw.admins(GROUP, [pk(ada), pk(sam)])
    cw.belfry_admins = {pk(sam)}
    cw.put(cw.gkey, 39000, [["d", GROUP], ["name", "Garden day"], ["closed"]])
    cw.put(cw.gkey, 9000, [["h", GROUP], ["p", pk(cy)]])
    st = checkin.group_state(rsvc, GROUP)
    assert st.running == {pk(ada)} and checkin.orphaned(rsvc, st) is False
    with TestClient(create_app(rsvc)) as c:
        got = powers_post(c, sam, {"channel": GROUP}).json()
        assert got["runs"] is False and got["safety"] is False and got["appoint"] is False
        assert meta_post(c, sam, {"channel": GROUP, "name": "x"}).status_code == 403
        r = roles_post(c, sam, {"channel": GROUP, "pubkey": pk(cy), "role": "removed"})
        assert r.status_code == 403
        r = roles_post(c, ada, {"channel": GROUP, "pubkey": pk(cy), "role": "admin"})
        assert r.status_code == 200, r.text
    assert guests.may_invite(rsvc, pk(sam), GROUP, False) is True  # as before


def test_a_cards_group_is_run_by_whoever_started_it(rsvc, cw):
    """A printed card's group is made by the groups key for the person in its ``by`` tag."""
    ada, bea, cy, sam, dan = people(rsvc)
    group = "pod-bread"
    cw.put(cw.gkey, 9007, [["h", group], ["by", pk(cy)]])
    cw.put(cw.gkey, 39000, [["d", group], ["name", "Bread"], ["closed"]])
    cw.admins(group, [pk(cw.gkey), pk(sam)])
    cw.put(cw.gkey, 9000, [["h", group], ["p", pk(cy), "admin"]])
    cw.belfry_admins = {pk(sam)}
    st = checkin.group_state(rsvc, group)
    assert st.creator == pk(cy) and st.running == {pk(cy)}
    with TestClient(create_app(rsvc)) as c:
        assert meta_post(c, sam, {"channel": group, "name": "x"}).status_code == 403
        assert meta_post(c, cy, {"channel": group, "name": "Sourdough"}).status_code == 200
        got = powers_post(c, cy, {"channel": group}).json()
        assert got == {
            "channel": group,
            "closed": True,
            "runs": True,
            "safety": True,
            "appoint": False,
            "stewards": [pk(cy)],
        }
    # made by the groups key for nobody (no ``by``): nobody with a pass runs it → orphaned
    cw.put(cw.gkey, 9007, [["h", "pod-old"]])
    cw.put(cw.gkey, 39000, [["d", "pod-old"], ["name", "Old"], ["closed"]])
    assert checkin.orphaned(rsvc, checkin.group_state(rsvc, "pod-old")) is True


def test_what_a_caller_may_do_is_told_to_people_of_the_belfry_only(rsvc, cw):
    from coincurve import PrivateKey

    ada, bea, cy, sam, dan = people(rsvc)
    closed_group(cw, ada, bea, cy, sam, private=True)
    with TestClient(create_app(rsvc)) as c:
        assert powers_post(c, PrivateKey(), {"channel": POD}).status_code == 403
        assert powers_post(c, ada, {"channel": "nowhere"}).status_code == 404
        assert powers_post(c, ada, {"channel": "../x"}).status_code == 422
        got = powers_post(c, dan, {"channel": POD}).json()  # outside it: no names
        assert got["runs"] is False and got["safety"] is False and got["stewards"] == []
        got = powers_post(c, cy, {"channel": POD}).json()
        assert got["runs"] is False and got["stewards"] == sorted([pk(ada), pk(bea)])
        assert powers_post(c, bea, {"channel": POD}).json()["runs"] is True
