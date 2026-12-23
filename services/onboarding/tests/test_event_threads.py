"""Applications as end-to-end encrypted threads: the belfry's part (eventthreads.py,
docs/event-applications.md §2 – §10). The keys themselves are the apps'; the pure rules the
belfry runs are checked against the shared vectors in test_groupkeys_vectors.py."""

# ruff: noqa: F811
from __future__ import annotations

import json
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import devices, eventapps, events, eventthreads, groupkeys, mailer
from belfry_onboarding.app import create_app
from belfry_onboarding.holder_invites import ApiError
from belfry_onboarding.sealed import sign

from .test_events import (  # noqa: F401 — fixtures
    D,
    call,
    make_event,
    member,
    pk,
    rsvc,
    ticket,
    world,
)
from .test_holder_invites import nip98

BELFRY = PrivateKey()
V1 = "https://belfry.belfry.test/api/v1"
HOST = {"Host": "belfry.belfry.test", "Content-Type": "application/json"}


@pytest.fixture
def tsvc(rsvc, monkeypatch):
    rsvc.settings.encrypted_format = 3
    rsvc.settings.belfry_nsec = BELFRY.secret.hex()
    monkeypatch.setattr(devices, "INLINE", False)
    monkeypatch.setattr(devices, "schedule", lambda svc, account, delay=0.0: None)
    return rsvc


def v1(c, key, method, path, data=None):
    body = json.dumps(data).encode() if data is not None else b""
    time.sleep(1.05)  # the same signed request twice in a second is a replay
    return c.request(
        method,
        "/api/v1" + path,
        content=body or None,
        headers={**HOST, "Authorization": nip98(key, V1 + path, method, body)},
    )


def form(world, host, fields=None):
    """The event's questions (NIP-101 kind 30168, d = the event's id) by a host."""
    fields = fields or [
        ["field", "bring", "text", "What will you bring?", "[]", '{"renderElement":"shortText"}']
    ]
    e = world.put(host, 30168, [["d", D], ["name", "Garden day"], *fields])
    world.grp.events.remove(e)  # the questions live on the community relay, with the event
    world.comm.events.append(e)
    return e


def setup(tsvc, world, questions=True):
    ada = member(tsvc, "ada@belfry.test", "Ada")
    bea = member(tsvc, "bea@belfry.test", "Bea")
    eve = member(tsvc, "eve@belfry.test", "Eve")
    make_event(world, ada)
    ticket(world, ada, "sp", "Speaker", closed=True, prompt="What will you show?")
    if questions:
        form(world, ada)
    return ada, bea, eve


def on_list(svc, account: PrivateKey, device: PrivateKey, n: int = 1) -> None:
    """DEVICE on ACCOUNT's current device list, as the belfry published it."""
    st = devices.store(svc)
    st.keep(pk(account), n, "ab" * 32, [(pk(device),)], int(time.time()))
    st.seen([pk(device)], pk(account))


def groups_made(world, prefix):
    return sorted(
        {
            events.tag(e, "h")
            for e in world.grp.events
            if e["kind"] == 9007 and str(events.tag(e, "h")).startswith(prefix)
        }
    )


def members(world, group):
    out = {}
    for e in world.grp.events:
        if e["kind"] in (9000, 9001) and events.tag(e, "h") == group:
            p = next(t for t in e["tags"] if t[0] == "p")
            out[p[1]] = None if e["kind"] == 9001 else ("admin" if "admin" in p else "member")
    return {k: v for k, v in out.items() if v}


def announcement(svc, group, account, device, n=1, prev=None, at=None):
    """A host's device announces the group key (§5), as an app does."""
    at = at or int(time.time())
    gp = pk(PrivateKey())
    dtags = [["h", group], ["d", gp], ["n", str(n)], *([["prev", prev]] if prev else [])]
    declare = sign(device.secret, {"kind": 8571, "created_at": at, "tags": dtags, "content": ""})
    lab = eventthreads.label(svc, pk(account), pk(device), 1, group)
    body = {pk(device): "entry", "maker": pk(device), "declare": declare}
    return sign(
        account.secret,
        {
            "kind": 8571,
            "created_at": at,
            "content": json.dumps(body),
            "tags": [
                ["h", group],
                ["d", gp],
                ["role", "group"],
                ["n", str(n)],
                *([["prev", prev]] if prev else []),
                ["maker", pk(device)],
                ["proof", json.dumps(lab)],
            ],
        },
    )


# ── inert unless the event has questions ────────────────────────────────────────────────────
def test_format_1_keeps_the_join_request(rsvc, world, keycast):
    """A belfry at format 1 (or on Odoo): an application stays a join request (9021) in the
    event's group, no record, no group (test_events.py has the whole path)."""
    ada, bea, _eve = setup(rsvc, world, questions=False)
    with TestClient(create_app(rsvc)) as c:
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert r.status_code == 409 and r.json()["error"] == "publish_yourself"
        assert groups_made(world, "pod-") == [] and eventapps.find(rsvc, D, pk(bea)) is None


def test_format_1_is_never_threaded(rsvc, world, keycast):
    ada, _bea, _eve = setup(rsvc, world)
    assert not eventthreads.threaded(rsvc, events.load(rsvc, D))


# ── the groups ──────────────────────────────────────────────────────────────────────────────
def test_an_application_makes_the_hosts_group_and_the_thread(tsvc, world, keycast):
    ada, bea, _eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp", "answer": "Compost tea"})
        assert r.status_code == 422 and r.json()["error"] == "private_answers"
        assert eventapps.find(tsvc, D, pk(bea)) is None
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["thread"].startswith("pod-apply-") and out["hosts"].startswith("pod-hosts-")
        assert groups_made(world, "pod-hosts-") == [out["hosts"]]
        assert groups_made(world, "pod-apply-") == [out["thread"]]
        assert members(world, out["hosts"]) == {pk(ada): "admin"}
        assert members(world, out["thread"]) == {pk(ada): "admin", pk(bea): "member"}
        # the metadata names nothing: no event, no ticket, no person
        for e in world.grp.events:
            if e["kind"] == 9002 and events.tag(e, "h") in (out["hosts"], out["thread"]):
                assert {t[0] for t in e["tags"]} == {"h", "name", "about", "closed", "private"}
        # applying again: the same groups, nothing made twice
        n = len(world.grp.events)
        again = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        assert again["thread"] == out["thread"] and len(world.grp.events) == n
        # the record names the thread; there is no readable thread at the belfry
        mine = call(c, bea, "GET", f"/{D}/application").json()
        assert mine["thread"] == out["thread"] and mine["kind"] == "application"
        assert mine["conversation_url"].endswith(out["thread"])
        assert mine["answers_sent_at"] is None
        r = call(c, bea, "POST", f"/{D}/application/comments", {"text": "Hi"})
        assert r.status_code in (404, 405)
        got = call(c, bea, "GET", f"/{D}").json()
        assert got["me"]["application"]["thread"] == out["thread"]
        q = got["questions"]
        assert q["author"] == pk(ada) and q["coord"] == f"30168:{pk(ada)}:{D}"
        assert [f["id"] for f in q["fields"]] == ["bring"]
        assert q["fields"][0]["render"] == "shortText" and q["fields"][0]["required"] is False


def test_nobody_changes_the_groups_by_hand(tsvc, world, keycast):
    from belfry_onboarding import checkin, guests

    ada, bea, _eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        out = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
    for group in (out["hosts"], out["thread"]):
        with pytest.raises(ApiError) as err:
            checkin.set_role(tsvc, pk(ada), {"channel": group, "pubkey": pk(bea), "role": "admin"})
        assert err.value.error == "managed"
        with pytest.raises(ApiError) as err:
            checkin.set_meta(tsvc, pk(ada), {"channel": group, "name": "Mine"})
        assert err.value.error == "managed"
        with pytest.raises(ApiError) as err:
            guests.may_invite(tsvc, pk(ada), group, True)
        assert err.value.error == "managed"
    assert not eventthreads.is_managed(tsvc, "pod-apply-zzzzzzzz")


def test_a_co_host_follows_into_every_group(tsvc, world, keycast):
    ada, bea, eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        out = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
    ev = events.load(tsvc, D)
    ev.hosts.add(pk(eve))
    assert eventthreads.sync_event(tsvc, ev) == 2
    assert members(world, out["hosts"])[pk(eve)] == "admin"
    assert members(world, out["thread"])[pk(eve)] == "admin"
    ev.hosts.discard(pk(eve))
    eventthreads.sync_event(tsvc, ev)
    assert pk(eve) not in members(world, out["thread"])
    # the participant stays whatever happens
    assert members(world, out["thread"])[pk(bea)] == "member"


def test_a_host_s_app_makes_the_hosts_group_at_once(tsvc, world, keycast):
    ada, bea, _eve = setup(tsvc, world, questions=False)
    with TestClient(create_app(tsvc)) as c:
        r = v1(c, bea, "POST", f"/events/{D}/hosts-group", {})
        assert r.status_code == 403
        r = v1(c, ada, "POST", f"/events/{D}/hosts-group", {"client_id": "hosts-group-1"})
        assert r.status_code == 200 and r.json()["group"].startswith("pod-hosts-")
        # now threaded, though no question yet
        assert eventthreads.threaded(tsvc, events.load(tsvc, D))
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert r.json()["hosts"] == r.json()["hosts"] and "thread" in r.json()


# ── the group key and the labels ────────────────────────────────────────────────────────────
def test_no_key_yet_asks_the_hosts_once_a_day(tsvc, world, keycast):
    ada, bea, eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        out = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        mailer.SENT.clear()
        r = v1(c, bea, "GET", f"/groups/{out['hosts']}/key")
        assert r.status_code == 200 and r.json() == {"no_key": True}
        asked = [m for m in mailer.SENT if "waiting for you" in m["Subject"]]
        assert [m["To"] for m in asked] == ["ada@belfry.test"]
        assert "Bea" not in asked[0].get_body(("plain",)).get_content()  # never who waits
        v1(c, bea, "GET", f"/groups/{out['hosts']}/key")
        assert len([m for m in mailer.SENT if "waiting for you" in m["Subject"]]) == 1
        # someone with nothing to do with the event
        assert v1(c, eve, "GET", f"/groups/{out['hosts']}/key").status_code == 403
        # only hosts groups are served
        assert v1(c, bea, "GET", f"/groups/{out['thread']}/key").status_code == 404


def test_the_current_key_is_served_with_its_own_label_never_a_list(tsvc, world, keycast):
    ada, bea, _eve = setup(tsvc, world)
    phone, laptop = PrivateKey(), PrivateKey()
    on_list(tsvc, ada, phone)
    with TestClient(create_app(tsvc)) as c:
        out = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        hosts = out["hosts"]
        first = announcement(tsvc, hosts, ada, phone, at=int(time.time()) - 60)
        world.grp.events.append(first)
        # a forged one: its maker is no device of the host
        world.grp.events.append(announcement(tsvc, hosts, ada, laptop, n=2, prev=first["id"]))
        got = v1(c, bea, "GET", f"/groups/{hosts}/key").json()
        assert got["announcement"]["id"] == first["id"] and got["stale"] is False
        assert "proof" not in got and "lists" not in json.dumps(got)
        lab = json.loads(next(t[1] for t in got["announcement"]["tags"] if t[0] == "proof"))
        assert lab["pubkey"] == pk(BELFRY)
        assert ["device", pk(phone)] in lab["tags"] and ["h", hosts] in lab["tags"]
        assert ["list", pk(ada), "1"] in lab["tags"]
        # what a reader checks, the belfry checks too
        assert eventthreads.check_label(tsvc, lab, pk(phone), hosts) == pk(ada)
        assert eventthreads.check_label(tsvc, lab, pk(laptop), hosts) is None
        assert eventthreads.check_label(tsvc, lab, pk(phone), out["thread"]) is None


def test_a_device_asks_for_its_own_label(tsvc, world, keycast):
    ada, bea, eve = setup(tsvc, world)
    phone, stray, eves = PrivateKey(), PrivateKey(), PrivateKey()
    on_list(tsvc, ada, phone, n=3)
    on_list(tsvc, eve, eves)
    with TestClient(create_app(tsvc)) as c:
        out = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        r = v1(c, phone, "GET", f"/devices/proof?group={out['hosts']}")
        assert r.status_code == 200, r.text
        lab = r.json()["proof"]
        p = groupkeys.read_proof(lab, pk(BELFRY))
        assert isinstance(p, dict)
        assert (p["account"], p["device"], p["list_n"]) == (pk(ada), pk(phone), 3)
        assert v1(c, stray, "GET", f"/devices/proof?group={out['hosts']}").status_code == 404
        r = v1(c, eves, "GET", f"/devices/proof?group={out['hosts']}")
        assert r.status_code == 403 and r.json()["error"] == "not_member"


def test_my_own_list(tsvc, world, keycast):
    ada, _bea, _eve = setup(tsvc, world)
    lst = sign(BELFRY.secret, devices.event_for(pk(ada), 1, None, [(pk(PrivateKey()),)], 1))
    tsvc.relay.events.append(lst)
    with TestClient(create_app(tsvc)) as c:
        assert v1(c, ada, "GET", "/me/devices").json() == {"list": lst}
        # one question to the relay, on the belfry's own pooled connection, asked every time: a
        # device taken off is off the very next answer
        asked = []
        real = tsvc.relay.query

        def query(filters, sign):
            asked.append((filters, getattr(sign, "_pool_key", None)))
            return real(filters, sign)

        tsvc.relay.query = query
        shorter = sign(BELFRY.secret, devices.event_for(pk(ada), 2, lst["id"], [], 1))
        tsvc.relay.events.append(shorter)
        assert v1(c, ada, "GET", "/me/devices").json() == {"list": shorter}
        [(filters, pool)] = asked
        assert filters[0]["#p"] == [pk(ada)] and pool == f"belfry:{pk(BELFRY)}"
        tsvc.relay.fail = True
        assert v1(c, ada, "GET", "/me/devices").status_code == 503


# ── the participant's words ─────────────────────────────────────────────────────────────────
def test_sent_and_withdrawn(tsvc, world, keycast):
    ada, bea, _eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        r = v1(c, bea, "POST", f"/events/{D}/application/sent", {})
        assert r.status_code == 200 and r.json()["answers_sent_at"] > 0
        assert call(c, bea, "GET", f"/{D}/application").json()["answers_sent_at"]
        r = v1(c, bea, "POST", f"/events/{D}/application/withdraw", {})
        assert r.json() == {"state": "withdrawn"}
        me = call(c, bea, "GET", f"/{D}").json()["me"]
        assert me["withdrawn"] is True and me["applied"] is False
        rows = call(c, ada, "GET", f"/{D}/applications?state=withdrawn").json()["applications"]
        assert [x["state"] for x in rows] == ["withdrawn"]
        # asking again: pending in the same thread
        thread = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()["thread"]
        assert call(c, bea, "GET", f"/{D}/application").json()["state"] == "pending"
        assert call(c, bea, "GET", f"/{D}/application").json()["thread"] == thread


def test_a_free_ticket_s_holder_gets_the_thread_too(tsvc, world, keycast):
    """EV-74: joining with an open ticket of an event that asks questions names the holder's
    thread with the hosts; an event that asks nothing makes none."""
    ada, bea, eve = setup(tsvc, world, questions=False)
    ticket(world, ada, "free", "Free")
    with TestClient(create_app(tsvc)) as c:
        got = call(c, eve, "POST", f"/{D}/join", {"ticket": "free"}).json()
        assert got["ticket"] == f"{D}:free" and "thread" not in got
        assert groups_made(world, "pod-") == []
        form(world, ada)
        got = call(c, bea, "POST", f"/{D}/join", {"ticket": "free"}).json()
        assert got["thread"].startswith("pod-apply-") and got["hosts"].startswith("pod-hosts-")
        assert members(world, got["thread"]) == {pk(bea): "member", pk(ada): "admin"}
        # asked again: the same thread, never a second one
        again = call(c, bea, "POST", f"/{D}/join", {"ticket": "free"}).json()
        assert again["already"] is True and again["thread"] == got["thread"]
        assert groups_made(world, "pod-apply-") == [got["thread"]]
        mine = call(c, bea, "GET", f"/{D}/application").json()
        assert mine["kind"] == "holder" and mine["state"] == "in"
        r = v1(c, bea, "POST", f"/events/{D}/application/sent", {})
        assert r.status_code == 200 and r.json()["answers_sent_at"] > 0
        # Eve joined before the questions: nothing yet, and no record
        assert call(c, eve, "GET", f"/{D}/application").status_code == 404


# ── the website ─────────────────────────────────────────────────────────────────────────────
def test_a_website_session_reads_and_writes_its_groups(tsvc, world, keycast, monkeypatch):
    from belfry_onboarding import sitesessions

    ada, bea, eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        out = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        site = PrivateKey()
        bea_partner = eventapps._partner(tsvc, pk(bea))
        tsvc.odoo.site_put(pk(site), bea_partner, "Firefox", int(time.time()), 10)
        monkeypatch.setattr(sitesessions, "signer", lambda svc, acct: lambda e: sign(bea.secret, e))
        published = []
        monkeypatch.setattr(
            "belfry_onboarding.followers._relay",
            lambda svc: (
                type("R", (), {"publish": lambda self, e, s: published.append(e)})(),
                None,
            ),
        )
        body = {"kind": 8572, "tags": [["h", out["thread"]], ["d", "cd" * 32]], "content": "x"}
        from belfry_onboarding import mail

        mail._counts.clear()
        monkeypatch.setattr(eventthreads, "SITE_WRITES_PER_HOUR", 1)
        r = v1(c, site, "POST", f"/site/groups/{out['thread']}/events", body)
        assert r.status_code == 201, r.text
        [e] = published
        assert e["pubkey"] == pk(bea) and e["id"] == r.json()["id"]
        world.grp.events.append(e)
        got = v1(c, site, "GET", f"/site/groups/{out['thread']}/events").json()
        assert [x["id"] for x in got["events"]] == [e["id"]]
        # not its group; another kind; no session
        bad = {**body, "tags": [["h", out["hosts"]], ["d", "cd" * 32]]}
        assert v1(c, site, "POST", f"/site/groups/{out['hosts']}/events", bad).status_code == 403
        r = v1(c, site, "POST", f"/site/groups/{out['thread']}/events", {**body, "kind": 9})
        assert r.status_code == 422
        # 30 an hour per account (1 here): then 429
        r = v1(c, site, "POST", f"/site/groups/{out['thread']}/events", body)
        assert r.status_code == 429 and r.json()["error"] == "too_many"
        r = v1(c, eve, "GET", f"/site/groups/{out['thread']}/events")
        assert r.status_code == 401 and r.json()["error"] == "no_session"


def test_website_sessions_are_devices_only_in_a_thread(tsvc, world, keycast, monkeypatch):
    ada, bea, _eve = setup(tsvc, world)
    site = PrivateKey()
    partner = eventapps._partner(tsvc, pk(bea))
    tsvc.odoo.site_put(pk(site), partner, "Firefox", int(time.time()), 10)
    assert devices._site_rows(tsvc, pk(bea)) == []  # in no thread: nothing changes
    with TestClient(create_app(tsvc)) as c:
        call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
    [row] = devices._site_rows(tsvc, pk(bea))
    assert row["client_pubkey"] == pk(site) and row["site"] is True
    monkeypatch.setattr(devices, "sessions_of", lambda svc, account: ([], "token"))
    monkeypatch.setattr(devices, "readers_of", lambda svc, account: [])
    assert devices.entries_for(tsvc, pk(bea)) == [(pk(site),)]
