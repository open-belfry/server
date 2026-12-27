"""A channel's public page (webthreads.py): /<slug> lists threads, anyone opens one after
confirming their address, members' replies are mailed to them, and the list can be private."""

from __future__ import annotations

import hashlib
import json
import re

import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import (
    apps,
    community,
    core,
    domains,
    followers,
    guests,
    mail,
    mailer,
    mentions,
    villagers,
    webthreads,
    whois,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.register import Register

ADMIN, MEMBER, GK, EVE = "a" * 64, "b" * 64, "f" * 64, "e" * 64
WEB_IDENTITY = webthreads.web_identity


class FakeRelay:
    def __init__(self):
        self.events: list[dict] = []
        self.n = 0

    def sign(self, t):
        self.n += 1
        e = {"pubkey": GK, **t}
        e.setdefault("created_at", 1_800_000_000 + self.n)
        e["id"] = hashlib.sha256(json.dumps([self.n, t], sort_keys=True).encode()).hexdigest()
        return e

    def query(self, filters, sign):
        f = filters[0]
        out = []
        for e in self.events:
            if e["kind"] not in f.get("kinds", [e["kind"]]):
                continue
            ok = True
            for k, vals in f.items():
                if k.startswith("#") and not any(t[0] == k[1:] and t[1] in vals for t in e["tags"]):
                    ok = False
            if ok:
                out.append(e)
        return out

    def publish(self, e, sign):
        self.events.append(e)

    def sign_as(self, pubkey):
        return lambda t: {**self.sign(t), "pubkey": pubkey}


@pytest.fixture
def world(services, tmp_path, settings, monkeypatch):
    mailer.SENT.clear()
    mail._counts.clear()
    services.odoo = Register(tmp_path / "register.sqlite", settings)
    services.settings.site_url = "https://belfry.test"
    services.settings.nip05_domain = "belfry.test"
    relay = FakeRelay()
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, relay.sign))
    monkeypatch.setattr(webthreads, "_groups_pubkey", lambda svc: GK)
    monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: {ADMIN})
    monkeypatch.setattr(whois, "kinds", lambda svc: {MEMBER: "member"})
    # these tests cover the card path (no account could be made); test_an_account_* the other
    monkeypatch.setattr(webthreads, "web_identity", lambda *a: None)
    webthreads._cache.update(at=0.0, sites={})
    villagers.forget_names()
    relay.events += [
        {
            "id": "m1",
            "kind": 39000,
            "pubkey": GK,
            "created_at": 1,
            "tags": [["d", "props"], ["name", "Proposals"], ["about", "Ideas for the community"]],
            "content": "",
        },
        {
            "id": "m2",
            "kind": 39001,
            "pubkey": GK,
            "created_at": 1,
            "tags": [["d", "props"], ["p", MEMBER]],
            "content": "",
        },
        {
            "id": "k0",
            "kind": 0,
            "pubkey": MEMBER,
            "created_at": 1,
            "tags": [],
            "content": '{"name":"Mia","nip05":"mia@belfry.test"}',
        },
    ]
    yield services, relay
    webthreads._cache.update(at=0.0, sites={})
    villagers.forget_names()


def setting(relay, by, on=True, slug="ideas", lst="public", at=10, vis=None, posts=None):
    relay.events.append(
        {
            "id": f"s{at}",
            "kind": 30078,
            "pubkey": by,
            "created_at": at,
            "content": json.dumps(
                {
                    "on": on,
                    "slug": slug,
                    **({"visibility": vis} if vis else {"list": lst}),
                    **({"posts": posts} if posts else {}),
                }
            ),
            "tags": [["d", "belfry:web:props"], ["h", "props"], ["t", "belfry-web"]],
        }
    )
    webthreads._cache.update(at=0.0, sites={})


def link_in(msg) -> str:
    text = msg.get_body(preferencelist=("plain",)).get_content()
    return re.search(r"https://belfry\.test(/\S+)", text).group(1)


def test_a_public_page_where_anyone_opens_a_thread(world):
    svc, relay = world
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        assert c.get("/ideas").status_code != 200 or "Open a thread" not in c.get("/ideas").text
        setting(relay, "c" * 64)  # not an admin of the channel: ignored
        assert "Open a thread" not in c.get("/ideas").text
        setting(relay, MEMBER, at=11)  # the channel's admin
        page = c.get("/ideas")
        assert (
            page.status_code == 200
            and "Proposals" in page.text
            and "Ideas for the community" in page.text
        )
        # the issues template (#issues 2026-11-13): Open / Closed, sign in or post as a guest
        assert "Nothing open: be the first" in page.text and "Open an issue" in page.text
        assert "Sign in</a>" in page.text and "chat.belfry.test/#/c/props" in page.text
        r = c.post(
            "/ideas",
            data={
                "title": "A tool library",
                "text": "Let's share tools.",
                "name": "Eve",
                "email": "eve@example.org",
            },
        )
        assert r.status_code == 200 and "Check your e-mail" in r.text
        assert not [
            e for e in relay.events if e["kind"] == 9
        ]  # nothing posted before the confirmation
        confirm_link = link_in(mailer.SENT[-1])
        r = c.get(confirm_link, follow_redirects=False)
        assert r.status_code == 303
        card = next(e for e in relay.events if e["kind"] == 9)
        assert ["mail-from", "eve@example.org"] in card["tags"] and [
            "client",
            "belfry-web",
        ] in card["tags"]
        assert ["subject", "A tool library"] in card["tags"]
        mine = r.headers["location"]
        assert mine.startswith(f"/ideas/{card['id']}?k=")
        # the list: the thread, its author from outside
        page = c.get("/ideas").text
        assert "A tool library" in page and "from outside" in page
        assert "Open <b>1</b>" in page and 'class="wt-ico open"' in page and "#1 opened" in page
        # a member closes it in the chat: under Closed now
        relay.events.append(
            {
                "id": "l" * 64,
                "kind": 1985,
                "pubkey": MEMBER,
                "created_at": card["created_at"] + 1,
                "content": "",
                "tags": [
                    ["h", "props"],
                    ["L", "belfry/inbox"],
                    ["l", "closed", "belfry/inbox"],
                    ["e", card["id"]],
                ],
            }
        )
        assert "A tool library" not in c.get("/ideas").text
        closed = c.get("/ideas?state=closed").text
        assert "A tool library" in closed and "Closed <b>1</b>" in closed
        relay.events.pop()
        # a member answers in the chat; Eve gets a mail; the page shows Mia as a member
        relay.events.append(
            {
                "id": "r" * 64,
                "kind": 1111,
                "pubkey": MEMBER,
                "created_at": card["created_at"] + 5,
                "content": "Great idea!",
                "tags": [
                    ["h", "props"],
                    ["E", card["id"], "", GK],
                    ["K", "9"],
                    ["e", card["id"]],
                    ["k", "9"],
                ],
            }
        )
        mailer.SENT.clear()
        assert webthreads.notify(svc, now=card["created_at"] + 60) == 1
        assert (
            "Mia: Great idea!" in mailer.SENT[-1].get_body(preferencelist=("plain",)).get_content()
        )
        assert webthreads.notify(svc, now=card["created_at"] + 120) == 0  # once
        t = c.get(mine.split("&")[0]).text
        assert "Great idea!" in t and "Mia" in t and 'class="wt-role member"' in t
        # Eve comments through her link; someone else can't
        assert c.post(f"/ideas/{card['id']}?k=nope", data={"text": "hi"}).status_code == 403
        c.post(mine.split("&")[0], data={"text": "Thanks!"}, follow_redirects=False)
        reply = [e for e in relay.events if e["kind"] == 1111 and e["pubkey"] == GK]
        assert (
            reply
            and reply[0]["content"] == "Thanks!"
            and ["E", card["id"], "", GK] in reply[0]["tags"]
        )
        # the confirmation link again: back to the same thread, no second post
        again = c.get(confirm_link, follow_redirects=False)
        assert again.headers["location"].startswith(f"/ideas/{card['id']}?k=")
        assert len([e for e in relay.events if e["kind"] == 9]) == 1


def villager(svc, key, username="mia", visibility=None, name="Mia", keycast=None):
    """A belfry account (a partner and an active pass) for KEY, as the register keeps one."""
    vals = {"name": name}
    if visibility:
        vals["belfry_profile_visibility"] = visibility
    pid = svc.odoo.create("res.partner", vals)
    svc.odoo.create("belfry.pass", {"partner_id": pid, "state": "active", "keycast_pubkey": key})
    if keycast is not None:
        keycast.users[f"odoo-partner-{pid}"] = {"pubkey": key, "username": username}
    return pid


def test_a_named_person_shows_with_an_avatar_that_opens_their_profile(world, keycast):
    """CHG-4: on the issues and proposals pages a named person of this belfry whose profile is
    listed or public shows with a small avatar that opens their profile: a picture the belfry
    keeps itself, else the default drawn from their key; an e-mail sender from outside is named
    but has no profile to open."""
    svc, relay = world
    villager(svc, MEMBER, "mia", keycast=keycast)
    setting(relay, MEMBER)
    root = relay.sign(
        {
            "kind": 9,
            "pubkey": MEMBER,
            "content": "A parklet",
            "tags": [["h", "props"], ["proposal", "1"]],
        }
    )
    relay.events.append(root)
    profile = 'href="https://chat.belfry.test/u/mia"'
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        page = c.get("/ideas").text
        assert profile in page and f'src="https://belfry.test/avatar/{MEMBER}.png"' in page
        assert "npub1" not in page  # named by username, never a key (UI-30)
        # the thread page too
        thread = c.get(f"/ideas/{root['id']}").text
        assert profile in thread and f'src="https://belfry.test/avatar/{MEMBER}.png"' in thread
        # a picture the belfry keeps itself (its Blossom) is used
        own = f"https://blossom.belfry.test/{'d' * 64}.jpg"
        relay.events.append(
            {
                "id": "k1",
                "kind": 0,
                "pubkey": MEMBER,
                "created_at": 2,
                "tags": [],
                "content": json.dumps(
                    {"name": "Mia", "nip05": "mia@belfry.test", "picture": own}
                ),
            }
        )
        assert f'src="{own}"' in c.get("/ideas").text
        # an outside picture is never put in the page: the default from their key shows
        relay.events.append(
            {
                "id": "k1b",
                "kind": 0,
                "pubkey": MEMBER,
                "created_at": 3,
                "tags": [],
                "content": json.dumps(
                    {
                        "name": "Mia",
                        "nip05": "mia@belfry.test",
                        "picture": "https://example.org/mia.png",
                    }
                ),
            }
        )
        page = c.get("/ideas").text
        assert "https://example.org/mia.png" not in page
        assert f'src="https://belfry.test/avatar/{MEMBER}.png"' in page
        # an e-mail sender from outside: a named person, but no profile to open
        relay.events.append(
            relay.sign(
                {
                    "kind": 9,
                    "pubkey": GK,
                    "content": "Hello",
                    "tags": [
                        ["h", "props"],
                        ["mail-from", "eve@example.org"],
                        ["mail-name", "Eve"],
                    ],
                }
            )
        )
        page = c.get("/ideas").text
        assert "Eve" in page and f"/avatar/{GK}.png" not in page
        # the proposals page is the same template
        setting(relay, MEMBER, slug="proposals", at=12, posts="proposal")
        assert profile in c.get("/proposals").text


def test_a_private_profile_shows_only_the_name(world, keycast):
    """A private profile shows no face and no profile link on these public pages."""
    svc, relay = world
    villager(svc, MEMBER, "mia", visibility="private", keycast=keycast)
    setting(relay, MEMBER)
    root = relay.sign(
        {
            "kind": 9,
            "pubkey": MEMBER,
            "content": "A parklet",
            "tags": [["h", "props"], ["proposal", "1"]],
        }
    )
    relay.events.append(root)
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        for page in (c.get("/ideas").text, c.get(f"/ideas/{root['id']}").text):
            assert "Mia" in page
            assert 'class="wt-person"' not in page
            assert f"/avatar/{MEMBER}.png" not in page
            assert 'href="https://chat.belfry.test/u/mia"' not in page


def test_a_foreign_nip05_links_nowhere(world, keycast):
    """A nip05 at another domain is no name of ours, even when a member here has that username."""
    svc, relay = world
    villager(svc, MEMBER, "ana", keycast=keycast)
    relay.events.append(
        {
            "id": "k1",
            "kind": 0,
            "pubkey": MEMBER,
            "created_at": 2,
            "tags": [],
            "content": json.dumps({"name": "Ana", "nip05": "ana@elsewhere.org"}),
        }
    )
    setting(relay, MEMBER)
    root = relay.sign(
        {
            "kind": 9,
            "pubkey": MEMBER,
            "content": "A parklet",
            "tags": [["h", "props"], ["proposal", "1"]],
        }
    )
    relay.events.append(root)
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        for page in (c.get("/ideas").text, c.get(f"/ideas/{root['id']}").text):
            assert "Ana" in page
            assert 'href="https://chat.belfry.test/u/ana"' not in page
            assert "/u/" not in page


def test_an_outside_picture_is_never_in_the_page(world, keycast):
    """An https:// picture from a profile is never put in the page as it is."""
    svc, relay = world
    villager(svc, MEMBER, "mia", keycast=keycast)
    relay.events.append(
        {
            "id": "k1",
            "kind": 0,
            "pubkey": MEMBER,
            "created_at": 2,
            "tags": [],
            "content": json.dumps(
                {
                    "name": "Mia",
                    "nip05": "mia@belfry.test",
                    "picture": "https://evil.example/pic.jpg",
                }
            ),
        }
    )
    setting(relay, MEMBER)
    root = relay.sign(
        {
            "kind": 9,
            "pubkey": MEMBER,
            "content": "A parklet",
            "tags": [["h", "props"], ["proposal", "1"]],
        }
    )
    relay.events.append(root)
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        for page in (c.get("/ideas").text, c.get(f"/ideas/{root['id']}").text):
            assert "evil.example" not in page
            assert "pic.jpg" not in page
            assert f'src="https://belfry.test/avatar/{MEMBER}.png"' in page


def test_externals_see_only_their_own_thread_when_the_list_is_private(world):
    svc, relay = world
    setting(relay, ADMIN, lst="own")  # a belfry admin may set it too
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        page = c.get("/ideas").text
        # the requests template: the form first, nobody's list
        assert "Only they read what you send" in page and 'class="wt-box"' not in page
        assert page.index("Send a request") < page.index("</form>")
        c.post(
            "/ideas",
            data={"title": "Secret", "text": "Hush", "name": "Eve", "email": "eve@example.org"},
        )
        r = c.get(link_in(mailer.SENT[-1]), follow_redirects=False)
        card = next(e for e in relay.events if e["kind"] == 9)
        assert c.get(f"/ideas/{card['id']}").status_code == 403
        assert c.get(r.headers["location"]).status_code == 200


def test_bots_wrong_addresses_and_reserved_slugs(world):
    svc, relay = world
    setting(relay, MEMBER, slug="api", at=11)
    assert webthreads.sites(svc, fresh=True) == {}
    setting(relay, MEMBER, at=12)
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        r = c.post(
            "/ideas", data={"title": "x", "text": "y", "name": "z", "email": "not-an-address"}
        )
        assert r.status_code == 400 and "does not look right" in r.text
        mailer.SENT.clear()
        c.post(
            "/ideas",
            data={"title": "x", "text": "y", "name": "z", "email": "a@b.org", "website": "spam"},
        )
        assert not mailer.SENT
        # an off switch takes the page away
        setting(relay, MEMBER, on=False, at=13)
        assert "Open a thread" not in c.get("/ideas").text


def reply(relay, root, at, text, by=MEMBER):
    relay.events.append(
        {
            "id": hashlib.sha256(f"{root}{at}{text}".encode()).hexdigest(),
            "kind": 1111,
            "pubkey": by,
            "created_at": at,
            "content": text,
            "tags": [["h", "props"], ["E", root, "", GK], ["K", "9"], ["e", root], ["k", "9"]],
        }
    )


def test_replies_are_gathered_hourly_one_mail_per_address(world):
    """Xavier, 2026-11-11: mail is not real time; gather the replies, one mail at most an hour."""
    svc, relay = world
    setting(relay, MEMBER, vis="members")  # the channel's visibility, the newer form
    assert webthreads.sites(svc, fresh=True)["ideas"]["list"] == "own"
    # what the public page hides leaves the belfry's own addresses (PRIV-53)
    assert domains.primary(svc.settings) in webthreads.sites(svc)["ideas"]["domains"]
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        cards = []
        for title in ("First", "Second"):
            c.post(
                "/ideas",
                data={"title": title, "text": "x", "name": "Eve", "email": "eve@example.org"},
            )
            c.get(link_in(mailer.SENT[-1]), follow_redirects=False)
            cards.append([e for e in relay.events if e["kind"] == 9][-1])
        t0 = max(e["created_at"] for e in cards)
        reply(relay, cards[0]["id"], t0 + 5, "One")
        reply(relay, cards[0]["id"], t0 + 9, "Two")
        reply(relay, cards[1]["id"], t0 + 12, "Three")
        mailer.SENT.clear()
        assert webthreads.notify(svc, now=t0 + 60) == 1  # one mail, both threads
        text = mailer.SENT[-1].get_body(preferencelist=("plain",)).get_content()
        assert "Mia: One" in text and "Mia: Two" in text and "Mia: Three" in text
        assert "2 threads" in text
        reply(relay, cards[0]["id"], t0 + 120, "Four")
        assert webthreads.notify(svc, now=t0 + 600) == 0  # not within the hour
        assert webthreads.notify(svc, now=t0 + 60 + 3600) == 1
        assert "Mia: Four" in mailer.SENT[-1].get_body(preferencelist=("plain",)).get_content()
        # the page lives on the public website only: the service's hosts send there
        r = c.get("https://pass.belfry.test/ideas?x=1", follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == "https://belfry.test/ideas?x=1"


def test_an_account_for_the_author_from_the_web(world, monkeypatch):
    """Xavier, 2026-11-11: behind the confirmed address, an identity on the belfry and its
    signer, so the same pipes carry it: the thread and comments are theirs, signed as them."""
    svc, relay = world
    monkeypatch.setattr(webthreads, "web_identity", WEB_IDENTITY)
    made, admitted = [], []

    def ensure(svc, partner, number, own_pubkey=None):
        made.append((partner["id"], number))
        return EVE, "npub1eve", ""

    monkeypatch.setattr(core, "_ensure_keycast_user", ensure)
    monkeypatch.setattr(community, "member_signer", lambda svc, pid: (EVE, relay.sign_as(EVE)))
    monkeypatch.setattr(guests, "admitted", lambda svc, pass_id: admitted.append(pass_id) or True)
    setting(relay, MEMBER)
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        for title in ("A tool library", "A repair café"):
            c.post(
                "/ideas",
                data={"title": title, "text": "Let's.", "name": "Eve", "email": "Eve@Example.org"},
            )
            r = c.get(link_in(mailer.SENT[-1]), follow_redirects=False)
        cards = [e for e in relay.events if e["kind"] == 9]
        assert [e["pubkey"] for e in cards] == [EVE, EVE]  # posted as her, both times
        assert all(not any(t[0] == "mail-from" for t in e["tags"]) for e in cards)
        assert ["subject", "A tool library"] in cards[0]["tags"]
        assert len(made) == 1  # one account; the second thread reuses it
        pid = made[0][0]
        assert svc.odoo.read_one("res.partner", pid, ["email"])["email"] == "eve@example.org"
        p = svc.odoo.search_read(
            "belfry.pass",
            [["partner_id", "=", pid]],
            ["tier", "guest_channel", "state", "keycast_pubkey"],
        )
        assert len(p) == 1 and (p[0]["tier"], p[0]["guest_channel"]) == ("guest", "props")
        assert (p[0]["state"], p[0]["keycast_pubkey"]) == ("active", EVE)
        assert admitted == [p[0]["id"]]  # into the channel, once
        assert mentions.prefs(svc, pid)["f"] == "off"  # the thread mail instead
        # her link: she reads and comments, as herself
        mine = r.headers["location"].split("&")[0]
        assert c.get(mine).status_code == 200
        c.post(mine, data={"text": "Thanks!"}, follow_redirects=False)
        comment = [e for e in relay.events if e["kind"] == 1111][-1]
        assert comment["pubkey"] == EVE and ["E", cards[1]["id"], "", EVE] in comment["tags"]
        # a member answers: the hourly mail goes to her proven address
        reply(relay, cards[1]["id"], cards[1]["created_at"] + 5, "Count me in")
        mailer.SENT.clear()
        assert webthreads.notify(svc, now=cards[1]["created_at"] + 60) == 1
        assert mailer.SENT[-1]["To"] == "eve@example.org"


def test_default_channels(world, monkeypatch):
    """Xavier, 2026-11-11: the channel says who sees it. 🌐 #events is public (the events page at
    <domain>/events), #proposals is for members; each takes its own type of post. The relay's own
    key sets them up. Since 2026-11-14 no #bookings and no #requests on new belfries; since
    2026-11-17 (Xavier: "by default don't add fairground, scriptorium, assembly") #general alone:
    no #events, #proposals or #website. A belfry that has them keeps them."""
    svc, relay = world
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, lambda t: relay.sign(t)))
    relay.events = [e for e in relay.events if e["kind"] != 39000]
    made = followers.ensure_channels(svc)["made"]
    assert made == ["general", "issues"]  # 2026-12-15: every belfry has a public /issues
    assert not [
        e
        for e in relay.events
        if e["kind"] in (9002, 9007, 30078)
        and any(
            t[:2] in (["h", c] for c in ("bookings", "requests", "events", "proposals", "website"))
            for t in e["tags"]
        )
    ]
    for cid in made:  # the relay publishes 39000 for them, signed by its key
        relay.events.append(
            {
                "id": "meta-" + cid,
                "kind": 39000,
                "pubkey": GK,
                "created_at": 2,
                "tags": [["d", cid], ["name", cid]],
                "content": "",
            }
        )
    found = webthreads.sites(svc, fresh=True)  # /events is the events page, proposals members'
    assert list(found) == ["issues"] and found["issues"]["list"] == "public"
    assert followers.ensure_channels(svc)["made"] == []  # once


def test_requests_channel_of_an_earlier_default_keeps_working(world, monkeypatch):
    """A belfry set up before 2026-11-14 has #requests and #bookings: they stay as they are, and
    the public /requests page still takes requests."""
    svc, relay = world
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, lambda t: relay.sign(t)))
    old = {
        "requests": {"on": True, "slug": "requests", "visibility": "public", "posts": "request"},
        "bookings": {"on": False, "slug": "bookings", "visibility": "members", "posts": "event"},
    }
    for cid in ("general", "events", "bookings", "requests", "proposals"):
        relay.events.append(
            {
                "id": "meta-" + cid,
                "kind": 39000,
                "pubkey": GK,
                "created_at": 2,
                "tags": [["d", cid], ["name", cid]],
                "content": "",
            }
        )
        if cid in old:
            relay.events.append(
                {
                    "id": "web-" + cid,
                    "kind": 30078,
                    "pubkey": GK,
                    "created_at": 3,
                    "content": json.dumps(old[cid]),
                    "tags": [["d", f"belfry:web:{cid}"], ["h", cid], ["t", "belfry-web"]],
                }
            )
    before = len(relay.events)
    assert followers.ensure_channels(svc)["made"] == ["issues"]  # only the new default
    assert not [e for e in relay.events[before:] if ["h", "requests"] in e["tags"]]
    found = webthreads.sites(svc, fresh=True)
    assert sorted(found) == ["issues", "requests"]
    assert found["requests"]["posts"] == "request" and found["requests"]["list"] == "public"
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        page = c.get("/requests").text
        assert "Make a request" in page and "New request" in page and "wt-box" in page
        r = c.post(
            "/requests",
            data={
                "title": "A bench",
                "text": "By the door",
                "name": "Eve",
                "email": "eve@example.org",
            },
        )
        assert r.status_code == 200 and "Check your e-mail" in r.text


def test_an_earlier_public_proposals_channel_becomes_members_only(world, monkeypatch):
    svc, relay = world
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, lambda t: relay.sign(t)))
    for cid in ("general", "events", "bookings", "requests", "proposals"):
        relay.events.append(
            {
                "id": "meta-" + cid,
                "kind": 39000,
                "pubkey": GK,
                "created_at": 2,
                "tags": [["d", cid], ["name", cid]],
                "content": "",
            }
        )
    relay.events.append(
        {
            "id": "old",
            "kind": 30078,
            "pubkey": GK,
            "created_at": 3,
            "content": json.dumps(
                {"on": True, "slug": "proposals", "visibility": "public", "posts": "proposal"}
            ),
            "tags": [["d", "belfry:web:proposals"], ["h", "proposals"], ["t", "belfry-web"]],
        }
    )
    assert "proposals" in webthreads.sites(svc, fresh=True)
    followers.ensure_channels(svc)
    assert "proposals" not in webthreads.sites(svc, fresh=True)  # members only now
    # a community that opened a public /proposals page itself keeps it
    setting(relay, MEMBER, slug="proposals", at=10**10)
    relay.events[-1]["tags"] = [
        ["d", "belfry:web:proposals"],
        ["h", "proposals"],
        ["t", "belfry-web"],
    ]
    relay.events.append(
        {
            "id": "m3",
            "kind": 39001,
            "pubkey": GK,
            "created_at": 4,
            "tags": [["d", "proposals"], ["p", MEMBER]],
            "content": "",
        }
    )
    followers.ensure_channels(svc)
    assert "proposals" in webthreads.sites(svc, fresh=True)


def test_old_default_descriptions_are_refreshed(world, monkeypatch):
    svc, relay = world
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, lambda t: relay.sign(t)))
    dom = followers.domain(svc)
    for cid, about in (
        ("proposals", f"Proposals for {dom}: one per thread, discussed and voted on."),
        ("events", "Mine"),
    ):
        relay.events.append(
            {
                "id": "meta-" + cid,
                "kind": 39000,
                "pubkey": GK,
                "created_at": 2,
                "tags": [["d", cid], ["name", cid], ["about", about]],
                "content": "",
            }
        )
    followers.ensure_channels(svc)
    edits = [e for e in relay.events if e["kind"] == 9002 and ["h", "proposals"] in e["tags"]]
    assert (
        edits
        and ["about", "Proposals members discuss and vote on. Members only."] in edits[-1]["tags"]
    )
    assert not [
        e for e in relay.events if e["kind"] == 9002 and ["h", "events"] in e["tags"]
    ]  # changed by people: kept


def test_moving_a_channel_is_never_retroactive(world):
    """#issues 2026-11-13: what was posted while members only stays private once it goes public,
    and what was posted while public stays public once it goes members only."""
    svc, relay = world

    def post(id_, at, text):
        relay.events.append(
            {
                "id": id_,
                "kind": 9,
                "pubkey": MEMBER,
                "created_at": at,
                "content": text,
                "tags": [["h", "props"], ["subject", text]],
            }
        )

    post("1" * 64, 100, "Before")
    post("2" * 64, 300, "During")
    post("3" * 64, 600, "After")
    relay.events.append(
        {
            "id": "s1",
            "kind": 30078,
            "pubkey": ADMIN,
            "created_at": 700,
            "content": json.dumps(
                {"on": True, "slug": "ideas", "visibility": "members", "periods": [[200, 500]]}
            ),
            "tags": [["d", "belfry:web:props"], ["h", "props"], ["t", "belfry-web"]],
        }
    )
    webthreads._cache.update(at=0.0, sites={})
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        page = c.get("/ideas").text
        assert "During" in page and "Before" not in page and "After" not in page
        assert "posted while the channel was public" in page
        assert c.get("/ideas/" + "2" * 64).status_code == 200
        assert c.get("/ideas/" + "1" * 64).status_code == 403
        assert c.get("/ideas/" + "3" * 64).status_code == 403


def test_a_nice_page_address_is_for_belfry_admins(world):
    """#issues 2026-11-15: a channel admin who is no belfry admin gets the channel's id or an
    address with 4 random characters at the end; older settings keep theirs."""
    svc, relay = world
    new = webthreads.SLUG_RULE_SINCE + 10
    setting(relay, MEMBER, slug="ideas", at=new)
    assert "ideas" not in webthreads.sites(svc, fresh=True)
    setting(relay, MEMBER, slug="ideas-x7k2", at=new + 1)
    assert "ideas-x7k2" in webthreads.sites(svc, fresh=True)
    setting(relay, ADMIN, slug="ideas", at=new + 2)
    assert "ideas" in webthreads.sites(svc, fresh=True)


def test_a_page_on_the_website_is_taken_only_on_the_belfrys_own_domain(world, caplog):
    """The setting's ``page`` (docs/requests.md) is written by clients: checked where it is
    read. Anything but https on the apex is ignored: the belfry keeps serving the page."""
    svc, relay = world

    def page(value, at):
        relay.events.append(
            {
                "id": f"p{at}",
                "kind": 30078,
                "pubkey": MEMBER,
                "created_at": at,
                "content": json.dumps(
                    {"on": True, "slug": "ideas", "list": "public", "page": value}
                ),
                "tags": [["d", "belfry:web:props"], ["h", "props"], ["t", "belfry-web"]],
            }
        )
        return webthreads.sites(svc, fresh=True)["ideas"]

    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        at = 20
        for bad in (
            "https://evil.test/requests",
            "http://belfry.test/requests",
            "https://chat.belfry.test/requests",
            "https://belfry.test.evil.test/x",
            "https://belfry.test@evil.test/x",
            "https://belfry.test:8443/x",
            "https://belfry.test/x?y=1",
            "https://belfry.test/x#k",
            "//belfry.test/x",
            "/requests",
            "javascript:alert(1)",
            ["https://belfry.test/x"],
            {"a": 1},
            7,
        ):
            at += 1
            assert page(bad, at)["page"] == "", bad
            assert "Open an issue" in c.get("/ideas").text, bad  # served here, as before
        assert "its page is not on this domain" in caplog.text
        said = caplog.text.count("its page is not on this domain")
        webthreads.sites(svc, fresh=True)
        assert caplog.text.count("its page is not on this domain") == said  # logged once
        assert page("", at + 1)["page"] == ""
        assert page("https://belfry.test/in-kind/", at + 2)["page"] == "https://belfry.test/in-kind"
        r = c.get("/ideas")
        assert "Open an issue" not in r.text and "wt-head" not in r.text  # the website's now


def test_issues_is_made_only_where_no_channel_has_the_page(world, monkeypatch):
    """openbelfry.org had its own #issues (another id) on /issues: no second one is made."""
    svc, relay = world
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, lambda t: relay.sign(t)))
    relay.events.append(
        {
            "id": "web-old-issues",
            "kind": 30078,
            "pubkey": GK,
            "created_at": 3,
            "content": json.dumps({"on": True, "slug": "issues", "visibility": "public"}),
            "tags": [["d", "belfry:web:issues-5fce"], ["h", "issues-5fce"], ["t", "belfry-web"]],
        }
    )
    made = followers.ensure_channels(svc)["made"]
    assert "issues" not in made


def test_an_unproven_address_gets_one_mail_a_day_and_old_ones_are_forgotten(world, monkeypatch):
    svc, relay = world
    monkeypatch.setattr(webthreads, "ASK_AGAIN_SECONDS", 86400)
    form = {"title": "Hello", "text": "Hi.", "name": "Test User", "email": "stranger@example.org"}
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        setting(relay, MEMBER, at=11)
        before = len(mailer.SENT)
        assert "Check your e-mail" in c.post("/ideas", data=form).text
        assert len(mailer.SENT) == before + 1
        # the same address again, from anywhere: no second mail today
        r = c.post(
            "/ideas", data={**form, "title": "Again"}, headers={"x-forwarded-for": "9.9.9.9"}
        )
        assert "A link was sent to this address already" in r.text
        assert len(mailer.SENT) == before + 1
        # another address is its own count
        assert "Check your e-mail" in c.post("/ideas", data={**form, "email": "b@example.org"}).text
        assert len(mailer.SENT) == before + 2
        # once the link is pressed the address is free again
        assert c.get(link_in(mailer.SENT[before]), follow_redirects=False).status_code == 303
        assert "Check your e-mail" in c.post("/ideas", data={**form, "title": "More"}).text
        # what nobody confirmed is forgotten after its link's life; a posted thread is kept
        waiting = webthreads._params_under(svc, "belfry.web.pending.")
        assert len(waiting) == 3
        monkeypatch.setattr(webthreads, "PENDING_SECONDS", -1)
        monkeypatch.setattr(webthreads, "ASK_AGAIN_SECONDS", -1)
        assert webthreads.purge(svc, force=True)["threads"] == 2
        left = webthreads._params_under(svc, "belfry.web.pending.")
        assert len(left) == 1 and "posted" in next(iter(left.values()))
        assert not webthreads._params_under(svc, webthreads.ASKED)


def test_a_thread_names_who_took_part_and_keeps_each_versions_fold(world):
    """CHG-9: the header says who took part and how many comments; every card folds, and the
    choice is kept per version (an edit opens again)."""
    svc, relay = world
    setting(relay, MEMBER, at=11)
    root_id, comment_id = "1" * 64, "2" * 64
    relay.events += [
        {
            "id": root_id,
            "kind": 9,
            "pubkey": MEMBER,
            "created_at": 1_800_000_100,
            "content": "A tool library\n\nLet's share tools.",
            "tags": [["h", "props"], ["subject", "A tool library"]],
        },
        {
            "id": comment_id,
            "kind": 1111,
            "pubkey": ADMIN,
            "created_at": 1_800_000_200,
            "content": "Yes, please.",
            "tags": [
                ["h", "props"],
                ["E", root_id, "", GK],
                ["K", "9"],
                ["e", root_id],
                ["k", "9"],
            ],
        },
        {
            "id": "3" * 64,
            "kind": 0,
            "pubkey": ADMIN,
            "created_at": 1,
            "tags": [],
            "content": '{"name":"Ada"}',
        },
    ]
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        page = c.get(f"/ideas/{root_id}").text
    assert 'href="#comments"' in page and "1 comment" in page
    assert "Mia" in page and "Ada" in page and 'id="comments"' in page
    assert page.count('<details class="wt-c" open') == 2
    assert f'data-keep="{root_id}:0"' in page and f'data-keep="{comment_id}:0"' in page
    assert "localStorage" in page and "belfry:wt:open:" in page
    # the author's edit is a new version: a new key, so the card opens again
    relay.events.append(
        {
            "id": "4" * 64,
            "kind": 1010,
            "pubkey": ADMIN,
            "created_at": 1_800_000_300,
            "content": "Yes, please!",
            "tags": [["h", "props"], ["e", comment_id], ["k", "1111"]],
        }
    )
    with TestClient(create_app(svc), base_url="https://belfry.test") as c:
        page = c.get(f"/ideas/{root_id}").text
    assert f'data-keep="{comment_id}:1800000300"' in page
    assert f'data-keep="{comment_id}:0"' not in page
