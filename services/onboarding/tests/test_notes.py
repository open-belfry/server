"""Notes on the web (notes.py, notemd.py; docs/notes.md "On the web")."""

# ruff: noqa: F811
from __future__ import annotations

import json
import re
import time

import httpx
import pytest
from coincurve import PrivateKey

from belfry_onboarding import (
    community,
    events,
    followers,
    homepage,
    mail,
    nostr,
    notemd,
    notes,
    usernames,
    webthreads,
)
from belfry_onboarding.nip46check import sign_event

from .test_members_site import (  # noqa: F401 — fixtures
    APEX,
    MEMBERS,
    PASS,
    hosts,
    member,
    person,
    put,
    rsvc,
    signed_in,
)

T0 = 1_800_000_000
SHA = "ab" * 32
BLOSSOM = "https://blossom.belfry.test"


def pk(key: PrivateKey) -> str:
    return key.public_key_xonly.format().hex()


class Groups:
    """The groups relay: every filter asked, every event kept (old copies too)."""

    def __init__(self):
        self.events: list[dict] = []
        self.asked: list[list[dict]] = []
        self.down = False

    def query(self, filters, sign):
        if self.down:
            raise TimeoutError("relay")
        self.asked.append(filters)
        out = []
        for f in filters:
            for e in self.events:
                ok = e["kind"] in f.get("kinds", [e["kind"]])
                ok = ok and e["pubkey"] in f.get("authors", [e["pubkey"]])
                for k, vals in f.items():
                    if k.startswith("#"):
                        ok = ok and any(
                            t[0] == k[1:] and t[1] in vals for t in e["tags"][:] if t[1:]
                        )
                if ok and e not in out:
                    out.append(e)
        return out

    def about_notes(self) -> int:
        """How many questions named a note (the service's own loops ask other things)."""
        return sum(any(30023 in f.get("kinds", []) for f in q) for q in self.asked)

    def group(self, gid, name="", *flags, at=1):
        tags = [["d", gid], ["name", name or gid], *[[f] for f in flags]]
        self.events.append(
            {"id": f"{gid}{at}", "kind": 39000, "pubkey": "f" * 64, "created_at": at, "tags": tags}
        )

    def add(self, key: PrivateKey, kind: int, tags, content="", at=T0):
        e = sign_event(
            key.secret, {"kind": kind, "created_at": at, "tags": tags, "content": content}
        )
        self.events.append(e)
        return e


@pytest.fixture
def groups(rsvc, monkeypatch):
    r = Groups()
    monkeypatch.setattr(followers, "_relay", lambda svc: (r, lambda e: e))
    monkeypatch.setattr(mail, "channel_id", lambda svc, name: None)
    r.group("kitchen", "Kitchen")
    webthreads._cache.update(at=0.0, sites={})
    webthreads._pending_mem.clear()
    usernames._taken.clear()
    notes.READS._seen.clear()
    notes.forget()
    from belfry_onboarding import eventchat

    eventchat.forget_people()
    yield r
    notes.forget()
    eventchat.forget_people()
    webthreads._cache.update(at=0.0, sites={})


@pytest.fixture
def ada(rsvc, groups, keycast):
    """Ada, a member whose username is ``ada`` in the signer: (her key, her partner)."""
    key = PrivateKey()
    partner, _ = member(rsvc, "Ada", "ada@example.org")
    keycast.users[f"odoo-partner-{partner}"] = {"pubkey": pk(key), "username": "ada"}
    p = rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", partner]], ["id"])[0]
    rsvc.odoo.write("belfry.pass", [p["id"]], {"keycast_pubkey": pk(key)})
    groups.add(key, 0, [], json.dumps({"name": "Ada Lovelace"}), at=1)
    return key, partner


def note(
    groups, key, *more, d="soup", h="kitchen", title="Soup for all", body="Cook.", at=T0, **kw
):
    tags = [["d", d], ["h", h], ["note", "1"], ["title", title]]
    tags += [["published_at", str(kw.get("published", at))], *[list(t) for t in more]]
    notes.forget()
    return groups.add(key, 30023, tags, body, at)


PUBLIC = ("public",)


def get(hosts, path="/ada/notes/soup", origin=APEX, **kw):
    notes.forget()
    events.forget_reads()
    return hosts(origin).get(path, **kw)


def body_of(html: str) -> str:
    return html.split('<div class="text">', 1)[1].split("</article>", 1)[0]


# ── who sees what ───────────────────────────────────────────────────────────────────────────
def test_a_public_note_is_read_by_anyone(hosts, groups, ada):
    key, _ = ada
    note(groups, key, PUBLIC, ("summary", "How we cook"), body="# Hi\n\nCook **big**.")
    r = get(hosts)
    assert r.status_code == 200, r.text
    assert "<title>Soup for all · The Orchard</title>" in r.text
    assert '<h1 class="title">Soup for all</h1>' in r.text and "<b>Ada Lovelace</b>" in r.text
    assert "Public note · belfry.test/ada/notes/soup" in r.text and "edited" not in r.text
    assert "<strong>big</strong>" in r.text
    assert 'property="og:title" content="Soup for all"' in r.text
    assert 'property="og:description" content="How we cook"' in r.text
    assert 'name="description" content="How we cook"' in r.text
    assert 'property="og:url" content="https://belfry.test/ada/notes/soup"' in r.text
    chat = "https://chat.belfry.test/#/note/ada/soup"
    assert r.text.count(f'href="{chat}"') == 2 and r.text.count("Open in the chat") == 2
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script" not in csp and "<script" not in r.text
    assert f"img-src 'self' {BLOSSOM};" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["cache-control"] == "public, max-age=25"
    assert notes.KEEP_SECONDS + notes.BROWSER_SECONDS < 60
    assert "npub" not in r.text and pk(key) not in r.text
    # the channel is not on the web: it is not named
    assert "Written at The Orchard" in r.text and "Kitchen" not in r.text


def test_the_foot_names_a_channel_only_when_it_is_on_the_web(hosts, groups, ada, monkeypatch):
    note(groups, ada[0], PUBLIC)
    for seen, words in (("public", "Written in #Kitchen at The"), ("own", "Written at The")):
        site = {"channel": "kitchen", "list": seen}
        monkeypatch.setattr(webthreads, "sites", lambda svc, s=site: {"cooks": s})
        assert words in get(hosts).text


def test_every_no_on_the_apex_is_the_same_answer(hosts, groups, ada):
    key, _ = ada
    unknown = get(hosts, "/nobody/notes/nothing")
    assert unknown.status_code == 404
    groups.group("secret", "Secret", "private", "closed")
    groups.group("shy", "Shy", "hidden")
    groups.group("ev-abc123", "Party")
    note(groups, key, d="members")  # members only
    note(groups, key, PUBLIC, d="in-private", h="secret")
    note(groups, key, PUBLIC, d="in-hidden", h="shy")
    note(groups, key, PUBLIC, d="in-event", h="ev-abc123")
    note(groups, key, PUBLIC, d="in-nowhere", h="gone")
    gone = note(groups, key, PUBLIC, d="deleted")
    groups.add(key, 5, [["a", f"30023:{pk(key)}:deleted"], ["k", "30023"]], at=gone["created_at"])
    for d in ("none", "members", "in-private", "in-hidden", "in-event", "in-nowhere", "deleted"):
        r = get(hosts, f"/ada/notes/{d}")
        assert (r.status_code, r.text) == (404, unknown.text), d
        assert dict(r.headers) == dict(unknown.headers), d


def test_a_members_only_note_asks_the_relay_no_more_than_no_note(rsvc, groups, ada):
    note(groups, ada[0], d="members")
    asked = {}
    for d in ("members", "nothing"):
        groups.asked.clear()
        events.forget_reads()
        assert notes._answer(rsvc, True, f"/ada/notes/{d}") is None
        asked[d] = len(groups.asked)
    assert asked["members"] == asked["nothing"] == 1


def test_the_members_page_needs_the_sign_in_and_the_right_to_enter(hosts, rsvc, groups, ada):
    key, partner = ada
    note(groups, key, body="Door code is with Ben.")
    out = get(hosts, origin=MEMBERS)
    assert out.status_code == 303 and out.headers["location"] == "/me/login"
    assert "Soup" not in out.text
    stranger, _ = person(rsvc, "Eve", "eve@example.org")
    notes.forget()
    groups.asked.clear()
    r = signed_in(hosts, rsvc, stranger).get("/ada/notes/soup")
    assert r.status_code == 403 and "Soup" not in r.text and not groups.about_notes()
    r = signed_in(hosts, rsvc, partner).get("/ada/notes/soup")
    assert r.status_code == 200 and "Door code is with Ben." in r.text
    assert "Members only · members.belfry.test/ada/notes/soup" in r.text
    assert "Written in #Kitchen at The Orchard" in r.text
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["x-robots-tag"] == "noindex" and "og:" not in r.text
    assert "script" not in r.headers["content-security-policy"] and "<script" not in r.text


def test_the_members_host_shows_public_notes_too_and_the_same_groups(hosts, rsvc, groups, ada):
    key, partner = ada
    groups.group("club", "Club", "closed")
    groups.group("secret", "Secret", "private")
    groups.group("ws-old", "Workshop")
    note(groups, key, PUBLIC, d="open")
    note(groups, key, d="closed", h="club")  # only the group's own people: no web address
    note(groups, key, PUBLIC, d="closed-public", h="club")
    note(groups, key, PUBLIC, d="private", h="secret")
    note(groups, key, d="event", h="ws-old")
    c = signed_in(hosts, rsvc, partner)
    got = {
        d: c.get(f"/ada/notes/{d}").status_code
        for d in ("open", "closed", "closed-public", "private", "event", "nothing")
    }
    assert got == {
        "open": 200,
        "closed": 404,
        "closed-public": 200,
        "private": 404,
        "event": 404,
        "nothing": 404,
    }
    assert "Public note · belfry.test/ada/notes/open" in c.get("/ada/notes/open").text
    r = get(hosts, "/ada/notes/closed-public")
    assert r.status_code == 200 and "Club" not in r.text  # a closed group is not named in public
    assert get(hosts, "/ada/notes/closed").status_code == 404


def test_a_public_note_never_names_its_closed_group(hosts, rsvc, groups, ada):
    """A group's id carries its name: neither is anywhere in the page, head and links included."""
    key, partner = ada
    groups.group("pod-garden-crew-ab12", "Garden crew", "closed")
    note(groups, key, PUBLIC, h="pod-garden-crew-ab12")
    r = get(hosts)
    assert r.status_code == 200
    said = (r.text + str(dict(r.headers))).lower()
    assert not re.search(r"pod-|garden|crew|ab12", said)
    # nor in the members' page's links (it does name the channel at its foot)
    text = signed_in(hosts, rsvc, partner).get("/ada/notes/soup").text
    assert "pod-garden" not in text and "Written in #Garden crew" in text


# ── which copy counts ───────────────────────────────────────────────────────────────────────
def test_only_the_authors_newest_copy_counts(hosts, groups, ada):
    key, _ = ada
    note(groups, key, PUBLIC, title="First", at=T0)
    note(groups, PrivateKey(), PUBLIC, title="Somebody else's", at=T0 + 500)
    note(groups, key, PUBLIC, title="Second", at=T0 + 120, published=T0)
    r = get(hosts)
    assert "Second" in r.text and "First" not in r.text and "Somebody else" not in r.text
    assert " · edited</span>" in r.text
    # a copy nobody signed, or changed after signing
    forged = {**note(groups, key, PUBLIC, title="Real", at=T0 + 200)}
    groups.events[-1] = {**forged, "content": "Changed on the way"}
    assert "Second" in get(hosts).text
    # public turned off again: the newest copy says so, the older public one is no way in
    note(groups, key, title="Third", at=T0 + 300)
    assert get(hosts).status_code == 404
    # and in another group: its h decides
    groups.group("secret", "Secret", "private")
    note(groups, key, PUBLIC, h="secret", at=T0 + 400)
    assert get(hosts).status_code == 404


def test_of_two_copies_of_one_second_the_lowest_id_wins(hosts, groups, ada):
    a = note(groups, ada[0], PUBLIC, title="One")
    b = note(groups, ada[0], PUBLIC, title="Two")
    title = "One" if a["id"] < b["id"] else "Two"
    assert f'<h1 class="title">{title}</h1>' in get(hosts).text


@pytest.mark.parametrize(
    "tags, body",
    [
        ([["h", "kitchen"], ["title", "T"], ["public"]], "x"),  # a proposal: no note tag
        ([["h", "kitchen"], ["note", "1"], ["public"]], "x"),
        ([["h", "kitchen"], ["note", "1"], ["title", "x" * 121], ["public"]], "x"),
        ([["note", "1"], ["title", "T"], ["public"]], "x"),
        ([["h", "kitchen"], ["h", "other"], ["note", "1"], ["title", "T"], ["public"]], "x"),
        ([["h", "kitchen"], ["note", "1"], ["title", "T"], ["public"]], " \n"),
        ([["h", "kitchen"], ["note", "1"], ["title", "T"], ["public"]], "x" * 60_001),
    ],
)
def test_what_is_no_note_is_not_shown(hosts, groups, ada, tags, body):
    groups.add(ada[0], 30023, [["d", "soup"], *tags], body)
    assert get(hosts).status_code == 404


def test_deletions(hosts, groups, ada):
    key, _ = ada
    steward, address = PrivateKey(), ["a", f"30023:{pk(key)}:soup"]
    first = note(groups, key, PUBLIC)
    kept = list(groups.events)
    # somebody else's kind 5, and a 9005 of another group, delete nothing
    groups.add(steward, 5, [address], at=T0 + 9)
    groups.add(steward, 9005, [["h", "other"], ["e", first["id"]]], at=T0 + 9)
    assert get(hosts).status_code == 200
    groups.add(steward, 9005, [["h", "kitchen"], ["e", first["id"]]], at=T0 + 9)
    assert get(hosts).status_code == 404
    # it names the copy a steward saw; the author's edit of before the deletion goes too
    groups.events = [*kept, *groups.events[-1:]]
    note(groups, key, PUBLIC, at=T0 + 5)
    assert get(hosts).status_code == 404
    groups.events = [*kept]
    groups.add(key, 5, [address, ["k", "30023"]], at=T0 - 1)  # older than the copy
    assert get(hosts).status_code == 200
    groups.add(key, 5, [address, ["k", "30023"]], at=T0)
    assert get(hosts).status_code == 404


def test_dates(hosts, groups, ada):
    now = int(time.time())
    year = time.gmtime(now).tm_year
    note(groups, ada[0], PUBLIC, published=1_600_000_000, at=now)
    assert "13 Sep 2020 · edited" in get(hosts).text
    for bad in (now + 86400, "soon", "-5", "9" * 40):  # in the future, unreadable: when it was made
        groups.events = [e for e in groups.events if e["kind"] != 30023]
        note(groups, ada[0], PUBLIC, published=bad, at=now)
        text = get(hosts).text
        day = f"{time.gmtime(now).tm_mday} {time.strftime('%b', time.gmtime(now))}"
        assert f"</b> · {day}</span>" in text and str(year) not in text.split("<main", 1)[1]


# ── the addresses ───────────────────────────────────────────────────────────────────────────
def test_only_the_exact_address_is_a_note(hosts, groups, ada):
    note(groups, ada[0], PUBLIC)
    long = "a" * 61
    note(groups, ada[0], PUBLIC, d=long)
    for path in (
        "/ada/notes/soup/",
        "/ada/notes/",
        "/ada/notes",
        "/ada/note/soup",
        "/ADA/notes/soup",
        "/ada/notes/Soup",
        "/ada/notes/soup-",
        "/x/ada/notes/soup",
        "/ada/notes/soup%0A",
        f"/ada/notes/{long}",
    ):
        assert get(hosts, path).status_code == 404, path
    assert hosts(APEX).post("/ada/notes/soup").status_code in (404, 405)
    # and on the public website's host only
    r = get(hosts, origin=PASS)
    assert r.status_code == 404


def use_site(client, rsvc, router, files: dict[str, bytes]):
    import hashlib

    rsvc.settings.homepage = "nsite:" + nostr.hex_to_npub("11" * 32)
    hp = homepage.Homepage(rsvc.settings, homepage.parse_config(rsvc.settings))
    paths = {p: hashlib.sha256(b).hexdigest() for p, b in files.items()}
    for p, b in files.items():
        router.get(f"http://blossom:3000/{paths[p]}").respond(200, content=b)
    hp._site = homepage.Site(paths, ["http://blossom:3000"], fetched_at=1e18, event_id="e" * 64)
    client.app.state.homepage = hp


def test_the_websites_own_file_wins(hosts, rsvc, groups, ada, router):
    note(groups, ada[0], PUBLIC)
    note(groups, ada[0], d="members")
    c = hosts(APEX)
    use_site(
        c,
        rsvc,
        router,
        {"/index.html": b"Home", "/404.html": b"Our own 404", "/ada/notes/tea.html": b"Site's tea"},
    )
    note(groups, ada[0], PUBLIC, d="tea")
    assert c.get("/ada/notes/tea").text == "Site's tea"
    r = c.get("/ada/notes/soup")
    assert r.status_code == 200 and "Soup for all" in r.text
    # a "no" is the website's own 404, whatever the reason
    for d in ("members", "nothing"):
        r = c.get(f"/ada/notes/{d}")
        assert (r.status_code, r.text) == (404, "Our own 404")
    assert c.get("/nobody/notes/soup").text == "Our own 404"


def test_a_proxied_website_is_asked_first(hosts, rsvc, groups, ada, router):
    note(groups, ada[0], PUBLIC)
    c = hosts(APEX)
    rsvc.settings.homepage = "https://site.example"
    c.app.state.homepage = homepage.Homepage(rsvc.settings, homepage.parse_config(rsvc.settings))
    router.get("https://site.example/ada/notes/soup").respond(404, html="Theirs: nothing")
    router.get("https://site.example/ada/notes/none").respond(404, html="Theirs: nothing")
    router.get("https://site.example/ada/notes/tea").respond(200, html="Their tea")
    router.get("https://site.example/ada/notes/down").mock(side_effect=httpx.ConnectError("x"))
    assert "Soup for all" in c.get("/ada/notes/soup").text
    assert c.get("/ada/notes/tea").text == "Their tea"
    assert c.get("/ada/notes/none").text == "Theirs: nothing"
    assert c.get("/ada/notes/down").status_code == 502


def test_an_admins_file_wins_on_the_members_host(hosts, rsvc, groups, ada):
    key, partner = ada
    note(groups, key)
    put(rsvc, {"/ada/notes/soup.md": "# The admins' page", "/index.md": "# Home"})
    c = signed_in(hosts, rsvc, partner)
    r = c.get("/ada/notes/soup")
    assert "The admins' page" in r.text and "Soup for all" not in r.text
    note(groups, key, d="tea", title="Tea")
    assert "Tea" in c.get("/ada/notes/tea").text


def test_a_changed_username_leads_to_the_new_one(hosts, rsvc, groups, ada, keycast, monkeypatch):
    key, partner = ada
    note(groups, key, PUBLIC)
    note(groups, key, d="members")
    monkeypatch.setattr(usernames, "publish_nip05", lambda *a, **k: True)
    assert usernames.change(rsvc, pk(key), "countess")["username"] == "countess"
    assert keycast.users[f"odoo-partner-{partner}"]["username"] == "countess"
    unknown = get(hosts, "/nobody/notes/soup")
    r = get(hosts)
    assert r.status_code == 302 and r.headers["location"] == "/countess/notes/soup"
    assert get(hosts, "/countess/notes/soup").status_code == 200
    # never for a note the reader may not know of
    for d in ("members", "nothing"):
        r = get(hosts, f"/ada/notes/{d}")
        assert (r.status_code, r.text) == (404, unknown.text)
    r = signed_in(hosts, rsvc, partner).get("/ada/notes/members")
    assert r.status_code == 302 and r.headers["location"] == "/countess/notes/members"
    # a second change: both old names lead to the last one
    usernames.change(rsvc, pk(key), "ada-l")
    for old in ("ada", "countess"):
        assert get(hosts, f"/{old}/notes/soup").headers["location"] == "/ada-l/notes/soup"
    # somebody else is called ada now: their notes, never hers
    keycast.users["odoo-partner-99"] = {"pubkey": pk(PrivateKey()), "username": "ada"}
    assert get(hosts).status_code == 404
    del keycast.users["odoo-partner-99"]
    monkeypatch.setattr(mail, "channel_id", lambda svc, name: name if name == "ada" else None)
    usernames._taken.clear()
    assert get(hosts).status_code == 404  # a channel has the name (and its mailbox)
    monkeypatch.setattr(mail, "channel_id", lambda svc, name: None)
    usernames._taken.clear()
    # back to the first name: it leads nowhere else
    usernames.change(rsvc, pk(key), "ada")
    assert get(hosts).status_code == 200
    assert get(hosts, "/countess/notes/soup").headers["location"] == "/ada/notes/soup"


# ── trouble ─────────────────────────────────────────────────────────────────────────────────
def test_a_relay_that_cannot_be_read_is_503_never_404(hosts, rsvc, groups, ada, monkeypatch):
    note(groups, ada[0], PUBLIC)
    groups.down = True
    monkeypatch.setattr(events.time, "sleep", lambda s: None)
    r = get(hosts)
    assert r.status_code == 503 and r.headers["cache-control"] == "no-store"
    assert r.headers["retry-after"]
    c = signed_in(hosts, rsvc, ada[1])
    assert c.get("/ada/notes/soup").status_code == 503
    groups.down = False  # nothing was kept of it
    assert hosts(APEX).get("/ada/notes/soup").status_code == 200


def test_a_signer_that_cannot_be_asked_is_503(hosts, rsvc, groups, ada, monkeypatch):
    def broken(name):
        raise httpx.ConnectError("signer")

    monkeypatch.setattr(rsvc.keycast, "pubkey_for_name", broken)
    assert get(hosts).status_code == 503


def test_pages_are_kept_for_a_moment_and_only_so_many(hosts, rsvc, groups, ada, monkeypatch):
    key, _ = ada
    note(groups, key, PUBLIC)
    c = hosts(APEX)
    assert c.get("/ada/notes/soup").status_code == 200
    n = groups.about_notes()
    assert c.get("/ada/notes/soup").status_code == 200 and groups.about_notes() == n
    groups.add(key, 5, [["a", f"30023:{pk(key)}:soup"]], at=T0)
    clock = time.monotonic()
    monkeypatch.setattr(notes.time, "monotonic", lambda: clock + notes.KEEP_SECONDS)
    assert c.get("/ada/notes/soup").status_code == 404
    monkeypatch.setattr(notes, "KEPT_MAX", 3)
    for i in range(6):
        notes._answer(rsvc, True, f"/ada/notes/n{i}")
    assert len(notes._kept) == 3


def test_too_many_pages_from_one_address(hosts, groups, ada, monkeypatch):
    note(groups, ada[0], PUBLIC)
    monkeypatch.setattr(notes, "READS", events.Limiter(2, 60))
    c = hosts(APEX)
    assert [c.get("/ada/notes/soup").status_code for _ in range(3)] == [200, 200, 429]
    other = c.get("/ada/notes/soup", headers={"X-Forwarded-For": "203.0.113.9"})
    assert other.status_code == 200


# ── personal details on the public page (PRIV-53) ───────────────────────────────────────────
def test_phone_numbers_and_outside_addresses_are_hidden_in_public(hosts, rsvc, groups, ada):
    key, partner = ada
    text = (
        "Call +32 470 12 34 56 or `0470 12 34 56`, mail ben@gmail.com or kitchen@belfry.test.\n\n"
        "[write](mailto:ben@gmail.com) [us](mailto:kitchen@belfry.test) "
        "[both](mailto:kitchen@belfry.test?cc=ben%40gmail.com) <ben@gmail.com> "
        "[wa](https://wa.me/32470123456) [tel](tel:+32470123456) &#43;32 470 12 34 56 "
        "ben\\@gmail.com\n\n| who | ben@gmail.com |\n|---|---|\n| x | +32470123456 |\n\n"
        '![0470 12 34 56](https://blossom.belfry.test/SHA.png "ben@gmail.com")'
    ).replace("SHA", SHA)
    note(
        groups,
        key,
        PUBLIC,
        ("summary", "Ask ben@gmail.com"),
        title="Ring 0470 12 34 56",
        body=text,
    )
    r = get(hosts)
    assert r.status_code == 200
    assert "gmail" not in r.text and not re.search(r"470[ \d]", r.text) and "324701" not in r.text
    assert 'href="mailto:kitchen@belfry.test"' in r.text and "kitchen@belfry.test." in r.text
    assert "[e-mail hidden]" in r.text and "[phone number hidden]" in r.text
    assert "Ring [phone number hidden]</h1>" in r.text
    r = signed_in(hosts, rsvc, partner).get("/ada/notes/soup")
    assert "ben@gmail.com" in r.text and "+32 470 12 34 56" in r.text
    assert 'href="mailto:ben@gmail.com"' in r.text


# ── hostile text ────────────────────────────────────────────────────────────────────────────
HOSTILE = """<script>alert(1)</script> <img src=x onerror=alert(1)> <a href="javascript:x">y</a>
</div></article><iframe src="https://evil.example"></iframe>

[a](javascript:alert(1)) [b](JaVaScRiPt:alert(1)) [c](&#106;avascript:alert(1))
[d](java\\script:alert(1)) [e](data:text/html,x) [f](//evil.example) [g](/me/logout)
[h](vbscript:x) [i](file:///etc/passwd) [j](https://good.example@evil.example/)
<javascript:alert(1)> [k]: javascript:alert(1)

![p](data:image/png;base64,AAAA) ![q](https://evil.example/t.gif) ![r](javascript:alert(1))
![s](https://blossom.belfry.test.evil.example/SHA256.png)
![t](https://blossom.belfry.test/SHA256.svg)
![x" onerror="alert(1)](https://blossom.belfry.test/SHA256.png "y\\" onload=\\"alert(1)")

[q](https://a.example/"onmouseover="alert(1)) `<script>` **<b onclick=x>**

[ref] [z][ref]

[ref]: javascript:alert(1)

# <img src=x onerror=alert(1)>

| <script> | b |
|---|---|
| <svg onload=alert(1)> | [x](javascript:alert(1)) |

```html"><script>
</code></pre><script>alert(1)</script>
```
""".replace("SHA256", SHA)


def test_a_hostile_body_stays_text(hosts, groups, ada):
    from html.parser import HTMLParser

    note(groups, ada[0], PUBLIC, ("summary", '"><script>alert(2)</script>'), body=HOSTILE)
    groups.events[-1]["tags"][3][1] = '</title><script>alert("t")</script>'
    e = groups.events.pop()
    groups.add(ada[0], 30023, e["tags"], e["content"], e["created_at"])
    r = get(hosts)
    assert r.status_code == 200
    seen: list[tuple[str, dict]] = []

    class Look(HTMLParser):
        def handle_starttag(self, tag, attrs):
            seen.append((tag, dict(attrs)))

    Look().feed(r.text)
    tags = {t for t, _ in seen}
    assert not tags & {"script", "iframe", "object", "embed", "form", "base", "b2"}
    for tag, attrs in seen:
        assert not [a for a in attrs if a.startswith("on") or a == "srcdoc"], (tag, attrs)
        href = attrs.get("href") or attrs.get("src") or ""
        assert re.match(r"(https://|mailto:|#|/theme/|$)", href), (tag, attrs)
        if tag == "img" and attrs.get("class") != "face" and "/theme/" not in href:
            assert href == f"{BLOSSOM}/{SHA}.png"
        # another server is linked at most, under its own words, and never behind a false name
        assert "evil" not in href or tag == "a"
        assert "good.example" not in href
    links = [a for t, a in seen if t == "a" and a.get("rel")]
    assert links and all(a["rel"] == "nofollow ugc noopener" for a in links)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text


def test_an_enormous_or_broken_body_is_rendered_in_a_moment():
    n = notes.CONTENT_MAX

    def make(text):
        return notemd.render(
            text,
            link=notes.link_address,
            image=lambda u: None,
            name=lambda w: "@x",
            hide=lambda s: notes.publictext.hide(s, ["belfry.test"]),
        )

    wide = "|a" * 39 + "|\n" + "|-" * 39 + "|\n"
    for text in (
        ">" * n,
        "> " * (n // 2),
        "- " * (n // 2),
        "\n".join(" " * k + "- a" for k in range(340)),
        "[" * n,
        "[" + "a" * (n - 1),
        "![" * (n // 2),
        "[" * (n // 2) + "]" * (n // 2),
        "[a](" * (n // 4),
        "*" * n,
        "*a " * (n // 3),
        "*a_b " * (n // 5),
        "`a``b" * (n // 5),
        "&" * n,
        "<a@" * (n // 3),
        wide + "|\n" * ((n - len(wide)) // 2),
        "|a" * 3000 + "|\n" + "|-" * 3000 + "|\n",
        "[a]: https://" + "x" * 900 + "\n\n" + "[a]" * (n // 3 - 400),
        "1" * n,
        "+1 " * (n // 3),
        "npub1" + "q" * (n - 5),
    ):
        started = time.monotonic()
        out = make(text)
        assert time.monotonic() - started < 3 and len(out) < 40 * n, text[:20]
    assert make("a | b\n---|\nx") == "<p>a | b\n---|\nx</p>"  # not a table: text
    deep = make("> " * 50 + "x")
    assert deep.count("<blockquote>") == notemd.DEPTH and "&gt; x" in deep


def test_the_marks_of_a_note():
    def make(text):
        return notemd.render(
            text,
            link=notes.link_address,
            image=lambda u: u if u.startswith(BLOSSOM) else None,
            name=lambda w: "@Ada",
        )

    assert make("- [x] a\n- [ ] b") == (
        '<ul class="tasks"><li class="task"><input type="checkbox" disabled checked><div>a</div>'
        '</li><li class="task"><input type="checkbox" disabled><div>b</div></li></ul>'
    )
    assert make("```\n# a <b>\n\n- c\n```") == "<pre><code># a &lt;b&gt;\n\n- c</code></pre>"
    assert make("1. a\n   - b\n2. c") == "<ol><li>a\n<ul><li>b</li></ul></li><li>c</li></ol>"
    assert make("# The part\n\n[to it](#the-part)").startswith('<h1 id="the-part">The part</h1>')
    assert 'href="#the-part"' in make("[to it](#the-part)")
    assert make("a_b_c *i* **b** ~~s~~ `c`") == (
        "<p>a_b_c <em>i</em> <strong>b</strong> <s>s</s> <code>c</code></p>"
    )
    assert "<td>1 | 2</td>" in make("| a |\n|---|\n| 1 \\| 2 |")
    assert make(f'![alt]({BLOSSOM}/1 "Sunday")').endswith(
        "<figcaption>Sunday</figcaption></figure>"
    )
    # a picture kept elsewhere is a link, never loaded; a link inside a link stays one link
    assert "<img" not in make("![cat](https://other.example/c.png)")
    assert make("[https://a.example](https://b.example)").count("<a ") == 1


def test_people_are_named_and_no_key_is_shown(hosts, groups, ada):
    ben, eve = PrivateKey(), PrivateKey()
    groups.add(ben, 0, [], json.dumps({"name": "Ben *<b>"}), at=1)
    npub, other = nostr.hex_to_npub(pk(ben)), nostr.hex_to_npub(pk(eve))
    nprofile = nostr.bech32_encode("nprofile", b"\x00\x20" + bytes.fromhex(pk(ben)))
    nevent = nostr.bech32_encode("nevent", b"\x00\x20" + b"\x01" * 32)
    nsec = nostr.bech32_encode("nsec", eve.secret)
    note(
        groups,
        ada[0],
        PUBLIC,
        title=f"With {npub}",
        body=f"nostr:{npub}, nostr:{nprofile} and {other}; nostr:{nevent}. [him](nostr:{npub}) "
        f"`{npub}` https://njump.me/{npub} {nsec} https://chat.belfry.test/#/c/pod-canal-41ec",
    )
    text = get(hosts).text
    shown = re.sub(r'href="[^"]*"', "", text)
    assert text.count("@Ben *&lt;b&gt;") >= 4 and "@Somebody" in text and "a message" in text
    assert not re.search(r"(npub|nprofile|nevent|nsec)1", shown) and nsec not in text
    assert "a link to the chat</a>" in text and "pod-canal" not in shown


def test_the_authors_picture_is_only_shown_from_our_own_file_server(hosts, rsvc, groups, ada):
    from belfry_onboarding import eventchat

    key, partner = ada
    note(groups, key, PUBLIC)

    def face(url, at):
        groups.add(key, 0, [], json.dumps({"name": "Ada", "picture": url}), at=at)
        eventchat.forget_people()
        return get(hosts).text

    assert 'class="face" src=' not in face("https://elsewhere.example/a.png", 2)
    assert f'<img class="face" src="{BLOSSOM}/{SHA}.jpg" alt="">' in face(f"{BLOSSOM}/{SHA}.jpg", 3)
    rsvc.odoo.write("res.partner", [partner], {"belfry_profile_visibility": "private"})
    assert 'class="face" src=' not in face(f"{BLOSSOM}/{SHA}.jpg", 4)
    r = signed_in(hosts, rsvc, partner).get("/ada/notes/soup")
    assert f'src="{BLOSSOM}/{SHA}.jpg"' in r.text  # members see it


def test_the_skill_is_served_and_announced(hosts):
    c = hosts("https://belfry.belfry.test")
    text = c.get("/skills/notes.md").text
    assert "30023" in text and '["note", "1"]' in text and '["public"]' in text
    assert "<domain>" not in text
    listed = hosts(APEX).get("/.well-known/belfry.json").json()["skills"]
    assert listed["notes"].endswith("/skills/notes.md")


def test_an_account_that_becomes_a_member_keeps_its_addresses(rsvc, groups, ada, keycast):
    """The name a member gets instead of the one the account was made under (guest-12)."""
    key, partner = ada
    keycast.users[f"odoo-partner-{partner}"]["username"] = "guest-12"
    token = community.member_token(rsvc, partner)[1]
    got = usernames.give_default(rsvc, token, "Ada Lovelace", "0001", mine=pk(key))
    assert got == "ada-lovelace"
    assert notes._moved(rsvc, "guest-12") == (pk(key), "ada-lovelace")
