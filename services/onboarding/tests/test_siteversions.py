"""The website's versions (siteversions.py), their page on the console (websitepage.py) and
their pictures (siteshots.py): docs/website-versions.md, SRV-143."""

from __future__ import annotations

import hashlib
import json
import re
import time
from types import SimpleNamespace

import httpx
import pytest
from coincurve import PrivateKey

from belfry_onboarding import (
    actions,
    apps,
    community,
    followers,
    homepage,
    membersite,
    nostr,
    selftests,
    siteproposals,
    siteshots,
    siteversions,
    testbrowser,
    website,
    websitepage,
)
from belfry_onboarding.nip46check import sign_event
from belfry_onboarding.settings import Settings

from .fakes import FakeRelay, flash_of
from .test_console import CONSOLE, belfry, make_admin, member, sign_in, web  # noqa: F401 — fixtures

NOW = int(time.time())


def h(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def shas(files: dict[str, bytes]) -> dict[str, str]:
    return {p: h(b) for p, b in files.items()}


ONE = {"/index.html": b"<h1>one</h1>", "/404.html": b"no"}
TWO = {**ONE, "/tickets/index.html": b"tickets", "/tickets/a.css": b"a{}"}
THREE = {**TWO, "/index.html": b"<h1>three</h1>"}
del THREE["/tickets/a.css"]


# ── the versions, from bare snapshots ───────────────────────────────────────────────────────
def snap(n: int, at: int, paths: dict[str, str], note: str = "") -> dict:
    return {
        "id": f"{n:064x}"[::-1],
        "kind": 5128,
        "created_at": at,
        "content": note,
        "pubkey": "a" * 64,
        "tags": [["path", p, s] for p, s in paths.items()],
    }


A, B, C = "1" * 64, "2" * 64, "3" * 64
P1, P2 = {"/index.html": A}, {"/index.html": A, "/ios/index.html": B}
P3 = {"/index.html": C, "/ios/index.html": B}


def root_of(paths):
    return {"kind": 15128, "tags": [["path", p, s] for p, s in paths.items()]}


def test_newest_first_with_what_each_changed():
    got = siteversions.build([snap(2, 20, P2), snap(1, 10, P1), snap(3, 30, P3)], root_of(P3))
    assert [v.at for v in got] == [30, 20, 10]
    assert [v.current for v in got] == [True, False, False]
    assert [v.changed_paths for v in got] == [["/index.html"], ["/ios/index.html"], ["/index.html"]]
    assert siteversions.words(got[1]) == "1 file added in /ios/"


def test_only_the_newest_of_two_same_versions_is_current():
    got = siteversions.build([snap(1, 10, P1), snap(2, 20, P2), snap(3, 30, P1)], root_of(P1))
    assert [v.current for v in got] == [True, False, False]


def test_a_cut_history_does_not_say_what_its_oldest_changed():
    got = siteversions.build([snap(1, 10, P1), snap(2, 20, P2)], None, complete=False)
    assert got[-1].change is None and "isn't known" in siteversions.words(got[-1])
    assert not any(v.current for v in got)


def test_the_code_has_a_preview_codes_form():
    assert re.fullmatch(website.CODE, siteversions.code_of("f0" * 32))


@pytest.mark.parametrize(
    ("said", "by", "of"),
    [
        ("Website updated by Ada, from Bo's version.", "Ada", "Bo"),
        ("Website updated by Ada, from Bo's version, only /ios/ and /a/.", "Ada", "Bo"),
        ("Website updated: proposed by Bo, approved by Ada.", "Ada", "Bo"),
        ("Website published from the server by Ada via Claude.", "Ada via Claude", ""),
        ("Something else.", "an admin", ""),
    ],
)
def test_who_published_an_older_version_is_read_from_its_own_words(said, by, of):
    d = siteversions._said(said)
    assert (d.by, d.author) == (by, of)


@pytest.mark.parametrize(
    ("text", "on"), [("1", True), ("true", True), ("0", False), ("", False), ("no", False)]
)
def test_the_setting_as_docker_passes_it(monkeypatch, text, on):
    monkeypatch.setenv("HOOK_TOKEN", "t")
    monkeypatch.setenv("WEBSITE_VERSIONS", text)
    assert Settings(_env_file=None).website_versions is on
    monkeypatch.delenv("WEBSITE_VERSIONS")
    assert Settings(_env_file=None).website_versions is False


# ── a belfry with a website ─────────────────────────────────────────────────────────────────
@pytest.fixture
def site(web, belfry, relay, router, odoo, authentik, monkeypatch):  # noqa: F811
    """A belfry whose website had three versions; Alice is an admin, signed in."""
    siteversions.forget()
    siteproposals.forget()
    websitepage._looked.clear()
    s = belfry.settings
    s.homepage, s.website_versions, s.relay_url = "nsite", True, "ws://relay.test"
    s.nip05_domain = "belfry.test"
    s.blossom_public_url = "https://blossom.belfry.test"
    blobs: dict[str, bytes] = {}

    def held(request):
        sha = request.url.path.lstrip("/")
        return httpx.Response(200, content=blobs[sha]) if sha in blobs else httpx.Response(404)

    def put(request):
        body = request.read()
        blobs[h(body)] = body
        return httpx.Response(200, json={})

    router.route(host="blossom-gate", method="HEAD").mock(side_effect=held)
    router.route(host="blossom-gate", method="PUT").mock(side_effect=put)
    router.route(host="blossom", method="GET").mock(side_effect=held)
    monkeypatch.setattr(homepage, "RelayPublisher", lambda url, timeout=0: relay)
    monkeypatch.setattr(website, "PUBLIC_RELAYS", [])
    logged: list[tuple[str, list]] = []
    monkeypatch.setattr(
        website, "changelog", lambda svc, text, tags=None: logged.append((text, tags or []))
    )
    key = homepage.belfry_key(s)
    for n, files in enumerate((ONE, TWO, THREE)):
        blobs.update({h(b): b for b in files.values()})
        tags = [["path", p, x] for p, x in shas(files).items()]
        at = NOW - 3000 + 1000 * n
        note = f"Website updated by Ada{n}, from Bo's version."
        relay.events += [
            sign_event(key.secret, {"kind": 15128, "created_at": at, "content": "", "tags": tags}),
            sign_event(key.secret, {"kind": 5128, "created_at": at, "content": note, "tags": tags}),
        ]
    alice = member(odoo, "Alice")
    make_admin(authentik, "alice@example.org")
    csrf = sign_in(web, belfry, alice)
    yield SimpleNamespace(
        svc=belfry, web=web, relay=relay, blobs=blobs, logged=logged, csrf=csrf, router=router
    )
    siteversions.forget()


def page(site) -> str:
    r = site.web.get("/website", headers=CONSOLE)
    assert r.status_code == 200
    return r.text


def post(site, url, /, **data):
    return site.web.post(
        url, headers=CONSOLE, data={"csrf": site.csrf, **data}, follow_redirects=False
    )


def settled():
    """The round behind the page (siteversions.want) is over."""
    assert siteversions._working.acquire(timeout=10)
    siteversions._working.release()


def vs(site):
    return siteversions.versions(site.svc)[0]


def live(site):
    return siteversions.live_root(site.svc)


def snaps(site):
    return [e for e in site.relay.events if e["kind"] == 5128]


def rows(text: str) -> list[str]:
    """Each version's line in the list, the opened one with what is under it on a phone."""
    got = text.split('<div class="wlist">')[1].split('<div class="wside')[0]
    return [r for r in got.split('<div class="witem')[1:] if not r.startswith(" add")]


def side(text: str) -> str:
    return text.split('<div class="wside')[1]


def opened(site, v) -> str:
    r = site.web.get(f"/website?v={v if isinstance(v, str) else v.code}", headers=CONSOLE)
    assert r.status_code == 200
    return side(r.text)


def test_one_line_per_version_and_one_opened_beside(site, monkeypatch):
    monkeypatch.setattr(siteversions, "want", lambda *a: False)  # not worked out yet
    text = page(site)
    now, second, first = vs(site)
    got = rows(text)
    assert [v.code in r for v, r in zip((now, second, first), got, strict=True)] == [True] * 3
    assert "Online</span>" in got[0] and "Roll back" not in got[0]
    # who, and no button: a line opens the version, the button in there leads to the question
    assert all("· Bo</small>" in r and "Proposed by" not in r for r in got[1:])
    assert got[1].count("<a ") == 1 and f'href="/website?v={second.code}"' in got[1]
    assert "Roll back" not in got[1] and "/back/" not in got[1]
    assert f"/back/{now.code}" not in text and "/back/" not in side(text)  # the live one is open
    text = opened(site, second)
    assert f'href="/website/back/{second.code}">Roll back</a>' in text
    assert "Proposed by Bo, " in text and "put online by Ada1" in text
    assert "2 files added" in text and "/tickets/a.css" in text
    assert (
        f'href="https://{second.code}.preview.belfry.test/" target="_blank" rel="noopener"' in text
    )
    assert "No pictures." in text and "<img" not in text
    for e in snaps(site):
        assert e["id"] not in text
    # an address nobody made: the first line is open
    for odd in ("nothere", "<b>evil", second.code + "x"):
        r = site.web.get("/website", params={"v": odd, "p": "99"}, headers=CONSOLE)
        assert "evil" not in r.text and "Online</span>" in rows(r.text)[0]


def test_off_or_not_an_admin_the_page_is_the_one_from_before(site, odoo, authentik):
    site.svc.settings.website_versions = False
    text = page(site)
    assert "How it gets updated" in text and "Roll back" not in text
    code = siteversions.code_of(snaps(site)[0]["id"])
    for path in (f"/website/back/{code}", "/website/members-back"):
        assert "Only admins" in flash_of(
            site.web.get(path, headers=CONSOLE, follow_redirects=False)
        )
    for path in (f"/website/back/{code}", "/website/deploy/aaaaaaaa", "/website/propose"):
        assert "Only admins" in flash_of(post(site, path, ref="x", live=live(site)["id"]))
    host = {"Host": f"{code}.preview.belfry.test"}
    assert site.web.get("/", headers=host).status_code == 404
    # on, for a member who is no admin: the same as before too
    site.svc.settings.website_versions = True
    site.csrf = sign_in(site.web, site.svc, member(odoo, "Mia"))
    assert "How it gets updated" in page(site) and "Roll back" not in page(site)
    ask = site.web.get(f"/website/back/{code}", headers=CONSOLE, follow_redirects=False)
    assert "Only admins" in flash_of(ask)
    for path in (
        f"/website/back/{code}",
        "/website/deploy/aaaaaaaa",
        "/website/propose",
        "/website/members-back",
    ):
        assert "Only admins" in flash_of(post(site, path, ref="x", live=live(site)["id"]))
    assert len(snaps(site)) == 3


def test_a_wrong_token_does_nothing(site):
    first = vs(site)[-1]
    site.csrf = "x" * 16
    for path in (f"/website/back/{first.code}", "/website/deploy/aaaaaaaa", "/website/propose"):
        assert "Only admins" in flash_of(post(site, path, ref="x", live=live(site)["id"]))
    assert len(snaps(site)) == 3


def test_a_snapshot_of_another_key_or_altered_is_no_version(site):
    other = PrivateKey()
    tags = [["path", p, x] for p, x in shas(ONE).items()]
    theirs = sign_event(
        other.secret, {"kind": 5128, "created_at": NOW, "content": "", "tags": tags}
    )
    altered = {**snaps(site)[0], "content": "Website updated by Mallory.", "created_at": NOW}
    # …also when the relay hands them out for the belfry's own
    real = site.relay.query
    site.relay.query = lambda f, sign: [*real(f, sign), theirs, altered]
    assert len(vs(site)) == 3 and "Mallory" not in page(site)
    assert siteversions.find(site.svc, theirs["id"]) is None
    assert siteversions.by_code(site.svc, siteversions.code_of(theirs["id"])) is None


def test_a_version_has_a_host_of_its_own_with_exactly_its_files(site):
    first = vs(site)[-1]
    host = {"Host": f"{first.code}.preview.belfry.test"}
    r = site.web.get("/", headers=host)
    assert r.content == ONE["/index.html"] and r.headers["x-robots-tag"] == "noindex"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert site.web.get("/tickets/", headers=host).status_code == 404  # came later
    ask = site.web.get(
        "/internal/preview-host",
        params={"domain": f"{first.code}.preview.belfry.test"},
        headers={"Host": "onboarding"},
    )
    assert ask.status_code == 200
    ask = site.web.get(
        "/internal/preview-host",
        params={"domain": "aaaaaaaa.preview.belfry.test"},
        headers={"Host": "onboarding"},
    )
    assert ask.status_code == 404
    old = site.web.get(
        f"/v/{first.code}/", headers={"Host": "preview.belfry.test"}, follow_redirects=False
    )
    assert old.headers["location"] == f"https://{first.code}.preview.belfry.test/"
    # a file that is not what its hash says is never shown
    siteversions.forget()
    site.blobs[h(ONE["/index.html"])] = b"<script>evil</script>"
    r = site.web.get("/", headers=host)
    assert r.status_code == 502 and "evil" not in r.text


def test_unknown_codes_do_not_make_the_relay_work(site):
    siteversions.by_code(site.svc, "aaaaaaaa")
    asked = []
    real = site.relay.query
    site.relay.query = lambda f, sign: asked.append(f) or real(f, sign)
    for code in ("aaaaaaab", "aaaaaaac", "aaaaaaad"):
        assert siteversions.by_code(site.svc, code) is None
    assert not [f for f in asked if f[0].get("kinds") == [5128]]  # others read there too


def test_rolling_back_asks_first_then_publishes_a_new_version(site, monkeypatch):
    ran = []

    async def tests(app, version):
        ran.append(version)

    monkeypatch.setattr(websitepage, "test_after", tests)
    first = vs(site)[-1]
    before = live(site)
    ask = site.web.get(f"/website/back/{first.code}", headers=CONSOLE).text
    assert "Put the version of today " in ask or "Put the version of " in ask
    assert "back online?" in ask and "Yes, roll back" in ask and before["id"] in ask
    assert "<span>/ (front page)</span>" in ask and "/tickets/ · removed" in ask
    assert len(snaps(site)) == 3  # asking changes nothing
    r = post(site, f"/website/back/{first.code}", live=before["id"])
    assert "Done" in flash_of(r), flash_of(r)
    now = live(site)
    assert homepage.manifest_paths(now) == shas(ONE) and len(snaps(site)) == 4
    text, _ = site.logged[-1]
    assert text.startswith("**Website rolled back** by Alice: back to the version of ")
    got = vs(site)
    assert len(got) == 4 and [v.current for v in got] == [True, False, False, False]
    assert ran == [got[0].id]
    lines = rows(page(site))
    assert "Rolled back by Alice" in lines[0] and "Back to the version of" in lines[0]
    assert "Same as now" in lines[3] and "Roll back" not in lines[3]
    # the same form again (two people, or two taps): the live site moved since
    r = post(site, f"/website/back/{first.code}", live=before["id"])
    assert "changed since this page was opened" in flash_of(r) and len(snaps(site)) == 4
    r = post(site, f"/website/back/{first.code}", live=now["id"])
    assert "is the website now" in flash_of(r) and len(snaps(site)) == 4
    # and rolling back is itself undone the same way
    third = got[1]
    r = post(site, f"/website/back/{third.code}", live=now["id"])
    assert "Done" in flash_of(r) and homepage.manifest_paths(live(site)) == shas(THREE)


def test_a_version_with_a_file_gone_is_shown_without_the_way_back(site):
    first = vs(site)[-1]
    del site.blobs[h(ONE["/index.html"])]  # the first two versions' front page
    lines = rows(page(site))
    assert all("Files gone" in x and "Roll back" not in x for x in lines[1:])
    text = opened(site, first)
    assert "Some files of this version are gone." in text and "/back/" not in text
    assert f"{first.code}.preview" in text
    r = site.web.get(f"/website/back/{first.code}", headers=CONSOLE, follow_redirects=False)
    assert "can't be rolled back" in flash_of(r)
    r = post(site, f"/website/back/{first.code}", live=live(site)["id"])
    assert "gone from the file server" in flash_of(r) and len(snaps(site)) == 3


def test_ten_at_first_then_more(site, monkeypatch):
    monkeypatch.setattr(siteversions, "PAGE", 2)
    text = page(site)
    assert len(rows(text)) == 2 and 'href="/website?n=4"' in text
    more = site.web.get("/website?n=4", headers=CONSOLE).text
    assert len(rows(more)) == 3 and "Show more" not in more and "&amp;n=4" in rows(more)[1]
    odd = site.web.get("/website?n=<b>&msg=evil", headers=CONSOLE)
    assert odd.status_code == 200 and "evil" not in odd.text


def test_what_an_older_version_lacks_comes_from_its_message_in_website(site, monkeypatch):
    key = PrivateKey()
    shot = "https://blossom.belfry.test/" + "e" * 64 + ".png"
    first, second = vs(site)[-1], vs(site)[-2]

    def note(at, by, text, k=key):
        return sign_event(
            k.secret,
            {
                "kind": 9,
                "created_at": at,
                "content": f"**Website updated** by {by}: {text}\n{shot}\n---\nx",
                "tags": [["h", "website"], ["imeta", f"url {shot}", "alt Front page"]],
            },
        )

    notes = [note(first.at + 3, "Ada0", "a <b>new</b> look"), note(second.at + 900, "Ada1", "late")]
    fake = SimpleNamespace(query=lambda f, sign: notes)
    monkeypatch.setattr(followers, "_relay", lambda svc: (fake, None))
    site.svc.groups = SimpleNamespace(key=key)
    got = siteversions.details(site.svc, vs(site))
    assert got[first.id].summary == "a <b>new</b> look"
    assert got[first.id].shots[0]["url"] == shot
    assert got[second.id].summary == "" and got[second.id].shots == []  # too long after
    text = opened(site, first)
    assert "A &lt;b&gt;new&lt;/b&gt; look" in text and f'src="{shot}"' in text
    # a message of somebody else that looks like the belfry's
    notes[:] = [note(first.at + 3, "Ada0", "fake", PrivateKey())]
    assert siteversions.details(site.svc, vs(site))[first.id].summary == ""


def test_the_tests_run_after_rolling_back_and_never_stop_it(site, monkeypatch):
    import asyncio

    now = vs(site)[0]
    app = SimpleNamespace(state=SimpleNamespace(services=site.svc))
    monkeypatch.setattr(selftests, "wanted_before", lambda svc, what: what == "website")
    states = []

    async def run(app, names, by):
        states.append(websitepage._after(site.svc)["state"])
        return [SimpleNamespace(status=selftests.FAILED, title="Follow <by> mail", name="follow")]

    monkeypatch.setattr(selftests, "run", run)
    asyncio.run(websitepage.test_after(app, now.id))
    assert states == ["running"]
    assert "tests failed: Follow &lt;by&gt; mail" in page(site)
    # about another version than the live one: said no more
    asyncio.run(websitepage.test_after(app, vs(site)[1].id))
    assert "tests failed" not in page(site)


# ── publishing ──────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def bo(site, monkeypatch):
    """Bo's nsite: a new tickets page, on the belfry's own relay and file server."""
    key = PrivateKey()
    pub = key.public_key_xonly.format().hex()
    files = {
        "/index.html": b"<h1>bo's front</h1>",
        "/tickets/index.html": b"new tickets",
        "/tickets/new.png": b"png",
    }

    def put(files, at=NOW - 50):
        site.blobs.update({h(b): b for b in files.values()})
        site.relay.events.append(
            sign_event(
                key.secret,
                {
                    "kind": 35128,
                    "created_at": at,
                    "content": "",
                    "tags": [["d", "web"], *[["path", p, x] for p, x in shas(files).items()]],
                },
            )
        )

    put(files)
    monkeypatch.setattr(
        community, "names_for", lambda svc, keys: {k: "Bo" if k == pub else "x" for k in keys}
    )
    return SimpleNamespace(ref=f"{nostr.hex_to_npub(pub)}/web", put=put, files=files, pub=pub)


@pytest.fixture
def room(site, monkeypatch):
    """#website: the groups relay, and the belfry's groups key in it."""
    key = PrivateKey()
    relay = FakeRelay()

    def sign(e):
        return e if "sig" in e else sign_event(key.secret, e)

    def publish(e, sign_):
        # the service's own rounds (its other channels) write there too: not what is looked at
        if any(t[0] == "h" and t[1] in ("website", "prop-x") for t in e["tags"]):
            relay.events.append(e)

    relay.publish = publish
    site.svc.groups = SimpleNamespace(key=key)
    monkeypatch.setattr(followers, "_relay", lambda svc: (relay, sign))
    monkeypatch.setattr(website, "ensure_channel", lambda svc: {})
    pub = key.public_key_xonly.format().hex()
    monkeypatch.setattr(actions, "trusted_keys", lambda svc: {pub})
    return SimpleNamespace(relay=relay, key=key, pub=pub, sign=sign)


ME = "c" * 64


@pytest.fixture
def me(site, bo, monkeypatch):
    """Alice's key, and her name on it."""
    real = apps.signin_member
    monkeypatch.setattr(
        apps, "signin_member", lambda svc, email: {**(real(svc, email) or {}), "pubkey": ME}
    )
    names = {ME: "Alice", bo.pub: "Bo"}
    monkeypatch.setattr(
        community, "names_for", lambda svc, keys: {k: names.get(k, "Somebody") for k in keys}
    )


def ask(site, code) -> dict[str, str]:
    """The hidden fields of the question before Deploy."""
    r = site.web.get(f"/website/deploy/{code}", headers=CONSOLE, follow_redirects=False)
    assert r.status_code == 200, flash_of(r)
    form = r.text.split(f'action="/website/deploy/{code}"')[1].split("</form>")[0]
    return {k: v for k, v in re.findall(r'name="(\w+)" value="([^"]*)"', form) if k != "csrf"}


def proposed(site, r) -> str:
    assert r.status_code == 303 and "Proposed. Deploy it" in flash_of(r), r.text[-3000:]
    return r.headers["location"].split("?v=")[1]


def test_the_form_asks_where_then_the_path_then_the_url(site):
    text = page(site)
    assert 'aria-label="Propose' not in text and text.count("Propose a new version") == 1
    first = text.split('<div class="wlist">')[1].split('<div class="witem')[1]  # the first line
    assert 'href="/website?new=1"' in first and "<b>Propose a new version</b>" in first
    text = site.web.get("/website?new=1", headers=CONSOLE).text
    # under its line on a phone, beside the list on a laptop: no id twice
    ids = re.findall(r' id="([^"]+)"', text)
    assert text.count('<form class="f"') == 2 and len(ids) == len(set(ids))
    text = side(text)
    order = ["Public website", ">Path<", ">URL of the preview to deploy<", ">Propose</button>"]
    assert [text.index(x) for x in order] == sorted(text.index(x) for x in order)
    assert "This version will be at belfry.test and replace the whole site." in text
    assert "Its pages are copied when you propose it" in text
    assert "Vercel" not in text and "Members only" not in text


def test_proposing_copies_it_and_says_so_in_website_and_deploys_that_copy(site, bo, room, me):
    # /tickets is the page a visitor knows by that address
    r = post(site, "/website/propose", path="/tickets", ref=bo.ref)
    code = proposed(site, r)
    assert len(snaps(site)) == 3 and homepage.manifest_paths(live(site)) == shas(THREE)
    (message,) = room.relay.events
    belfry_ = homepage.belfry_pubkey(site.svc.settings)
    tags = message["tags"]
    a = next(t[1] for t in tags if t[0] == "a")
    assert re.fullmatch(rf"35128:{belfry_}:prop-[a-z2-7]{{8}}", a)
    assert ["by", ME] in tags and ["path", "/tickets/"] in tags and ["h", "website"] in tags
    assert ["button", "publish", "Approve and publish", "primary", siteproposals.PUBLISH] in tags
    assert message["content"].startswith("**New version of the website proposed** by Alice\n---\n")
    assert "For /tickets/. /tickets/ changed." in message["content"]
    # the page: that one on top, open, named by what it changes
    r = site.web.get(f"/website?v={code}", headers=CONSOLE)
    row = rows(r.text)[0]
    assert "<b>/tickets/ changed</b>" in row and "· Alice</small>" in row and ">New</span>" in row
    assert "Proposed by Alice, today" in side(r.text)
    assert "Proposed. Deploy it when you are ready." in side(r.text)
    assert "<span>/tickets/</span>" in side(r.text) and "1 technical file<" in side(r.text)
    assert f'href="/website/deploy/{code}">Deploy</a>' in side(r.text)
    # the belfry's own copy is no version and not the website
    assert len(vs(site)) == 3 and vs(site)[0].current
    # its preview: that part, and the live site around it
    url = f"https://preview.belfry.test/p/{nostr.hex_to_npub(belfry_)}@"
    assert url in side(r.text)
    # Bo's site moves on, even away: what is deployed is what was proposed
    bo.put({"/tickets/index.html": b"something else"}, at=NOW)
    f = ask(site, code)
    r = post(site, f"/website/deploy/{code}", **f)
    assert "Done: it is online." in flash_of(r), flash_of(r)
    got = homepage.manifest_paths(live(site))
    assert got["/tickets/index.html"] == h(b"new tickets") and got["/tickets/new.png"] == h(b"png")
    assert got["/index.html"] == h(THREE["/index.html"])  # outside the path: as it was
    # …and #website shows it as done: the button is finished for everyone
    answer = room.relay.events[-1]
    assert answer["pubkey"] == room.pub and ["closed", "1"] in answer["tags"]
    assert ["e", message["id"]] in answer["tags"]
    assert answer["content"] == "Published by Alice: only /tickets/."
    lines = rows(page(site))
    assert "Online</span>" in lines[0] and "· Alice</small>" in lines[0]
    assert "Deploy" not in page(site)
    assert "isn't waiting any more" in flash_of(post(site, f"/website/deploy/{code}", **f))


def test_two_taps_make_one_and_there_is_an_end_to_them(site, bo, room, me, monkeypatch):
    first = proposed(site, post(site, "/website/propose", path="/tickets/", ref=bo.ref))
    again = proposed(site, post(site, "/website/propose", path="/tickets", ref=bo.ref))
    assert first == again and len(room.relay.events) == 1
    whole = proposed(site, post(site, "/website/propose", path="/", ref=bo.ref))
    assert whole != first and len(room.relay.events) == 2
    monkeypatch.setattr(siteproposals, "MOST_WAITING", 2)
    bo.put({**bo.files, "/index.html": b"third"}, at=NOW)
    r = post(site, "/website/propose", path="/", ref=bo.ref)
    assert "proposed versions waiting already" in r.text and len(room.relay.events) == 2


def test_when_the_live_version_moves_the_words_are_worked_out_again(site, bo, room, me):
    code = proposed(site, post(site, "/website/propose", path="/tickets/", ref=bo.ref))
    f = ask(site, code)
    # meanwhile the same tickets page went online another way
    key = homepage.belfry_key(site.svc.settings)
    files = {**THREE, "/tickets/index.html": b"new tickets"}
    tags = [["path", p, x] for p, x in shas(files).items()]
    site.relay.events.append(
        sign_event(key.secret, {"kind": 15128, "created_at": NOW - 5, "content": "", "tags": tags})
    )
    assert "changed since this page was opened" in flash_of(
        post(site, f"/website/deploy/{code}", **f)
    )
    assert "<b>A new build</b>" in rows(page(site))[0] and "<span>/tickets/</span>" not in side(
        page(site)
    )


def test_files_that_are_missing_or_tampered_with_are_not_proposed(site, bo, room, me):
    before = len(site.relay.events)
    good = site.blobs.pop(h(b"new tickets"))
    r = post(site, "/website/propose", path="/tickets/", ref=bo.ref)
    assert "could not be found on its file servers" in side(r.text)
    assert room.relay.events == [] and len(site.relay.events) == before
    site.blobs[h(b"new tickets")] = good
    proposed(site, post(site, "/website/propose", path="/tickets/", ref=bo.ref))


@pytest.mark.parametrize(
    ("data", "words"),
    [
        ({"path": "/../x/"}, "The path starts with /"),
        ({"path": "/.well-known/x.json"}, "The path starts with /"),
        ({"path": "tickets/"}, "The path starts with /"),
        ({"path": "/docs/"}, "no files in /docs/"),
        ({"ref": "https://example.org/"}, "Only a preview link or an nsite for now."),
        ({"ref": "https://my-site.vercel.app"}, "Only a preview link or an nsite for now."),
        ({"ref": "<script>alert(1)</script>"}, "Only a preview link or an nsite for now."),
    ],
)
def test_a_form_that_is_wrong_says_why_and_makes_nothing(site, bo, room, me, data, words):
    before = len(site.relay.events)
    r = post(site, "/website/propose", **{"path": "", "ref": bo.ref, **data})
    assert r.status_code == 200 and words in side(r.text) and "ferr" in side(r.text)
    assert "<script>alert" not in r.text
    assert room.relay.events == [] and len(site.relay.events) == before


def test_both_forms_of_a_preview_link_and_an_nsite(site, bo, room, me):
    npub, name = bo.ref.split("/")
    code = website.short_code(site.svc, bo.pub, name)
    for ref in (
        bo.ref,
        f"nsite:{bo.ref}",
        f"https://preview.belfry.test/p/{npub}@{name}/tickets/",
        f"https://{code}.preview.belfry.test/",
    ):
        assert websitepage.read_ref(site.svc, ref) == (bo.pub, name)
    first = vs(site)[-1]
    r = post(site, "/website/propose", path="/", ref=siteversions.url(site.svc, first))
    assert "That is an earlier version" in r.text and room.relay.events == []
    r = post(site, "/website/propose", path="/tickets/", ref=bo.ref)
    proposed(site, r)


def test_what_the_path_means():
    files = {"/kids/index.html": "a", "/kids.html": "b", "/map.html": "c"}
    for typed, scope in (
        ("", None),
        (" / ", None),
        ("/kids", ["/kids/", "/kids.html"]),
        ("/map", ["/map.html"]),
        ("/none", ["/none/"]),
        ("/kids/", ["/kids/"]),
        ("/a.pdf", ["/a.pdf"]),
    ):
        assert websitepage._paths(typed, files) == scope


# ── what others proposed in #website ────────────────────────────────────────────────────────
def offer(room, bo, at, *tags, key=None, text="A new version") -> dict:
    """A message by Bo's agent with the button."""
    e = sign_event(
        (key or PrivateKey()).secret,
        {
            "kind": 9,
            "created_at": at,
            "content": text,
            "tags": [
                ["h", "website"],
                ["a", f"35128:{bo.pub}:web"],
                ["button", "publish", "Approve and publish", "primary", siteproposals.PUBLISH],
                *map(list, tags),
            ],
        },
    )
    room.relay.events.append(e)
    return e


def made_at(site, bo, at, files=None):
    """Bo's site as published then, and nothing of it since."""
    site.relay.events[:] = [e for e in site.relay.events if e["kind"] != 35128]
    bo.put(files or bo.files, at=at)


@pytest.mark.parametrize("way", ["button", "form"])
def test_deploy_warns_when_it_takes_later_changes_off_again(site, bo, room, me, way):
    def asked(at, files=None, **data) -> str:
        room.relay.events.clear()
        made_at(site, bo, at, files)
        if way == "form":
            code = proposed(
                site, post(site, "/website/propose", ref=bo.ref, path=data.get("path", ""))
            )
        else:
            tags = [["path", data["path"]]] if data.get("path") else []
            code = siteversions.code_of(offer(room, bo, NOW - 40, *tags)["id"])
        siteproposals.forget()
        websitepage._looked.clear()
        r = site.web.get(f"/website/deploy/{code}", headers=CONSOLE)
        assert "Yes, deploy" in r.text
        return r.text.split('<article class="wask">')[1]

    # the front page was changed (version three) after Bo made this one
    text = asked(NOW - 1500)
    warned = text.split('<div class="wwarn"')[1].split("</div>")[0]
    assert websitepage.TAKES_OFF in warned and "<p>/ (front page) changed.</p>" in warned
    assert text.index("wwarn") < text.index("What visitors will see differently")
    # only /tickets/: what changed since stays as it is. Made on what is online: nothing to say.
    assert "wwarn" not in asked(NOW - 1500, path="/tickets/")
    assert "wwarn" not in asked(NOW - 900)
    # it has the later change itself
    assert "wwarn" not in asked(NOW - 1500, {**bo.files, "/index.html": THREE["/index.html"]})
    # made before the first version known, or its files are gone: not known, so not said
    assert "wwarn" not in asked(NOW - 9000)
    site.blobs.pop(h(TWO["/index.html"]))
    assert "wwarn" not in asked(NOW - 1500, {**bo.files, "/index.html": b"yet another"})


def test_pictures_are_whole_and_have_their_place_before_they_load(site, bo, room, me):
    url = "https://blossom.belfry.test/" + "e" * 64 + ".png"
    odd = "https://blossom.belfry.test/" + "f" * 64 + ".png"
    offer(
        room,
        bo,
        NOW - 40,
        ["imeta", f"url {url}", "dim 1170x2532"],
        ["imeta", f"url {odd}", 'dim 1x1;"><b>'],
    )
    text = page(site)
    img = side(text).split(f'<img src="{url}"')[1].split(">")[0]
    assert ' class="fit" style="--r:0.4621;--w:1170px"' in img
    assert "object-fit:cover" not in websitepage.STYLE and "1x1" not in text
    assert websitepage.fit_of({"dim": "0x10"}) == websitepage.fit_of({"dim": "a"}) == ""


def waiting(site):
    siteproposals.forget()
    return siteproposals.read(site.svc, vs(site)[0].at).waiting


def test_messages_with_the_button_since_the_last_publish_one_per_author(site, bo, room, me):
    since, bot = vs(site)[0].at, PrivateKey()
    offer(room, bo, since - 5, ["summary", "before what is online"])
    offer(room, bo, since + 5, ["summary", "first try"], key=bot)
    second = offer(
        room, bo, since + 9, ["summary", "<b>second</b>"], ["path", "/tickets/"], key=bot
    )
    other = offer(room, bo, since + 7, ["summary", "of somebody else"])
    got = waiting(site)
    assert [p.event["id"] for p in got] == [second["id"], other["id"]]
    assert got[0].scope == ["/tickets/"] and got[0].way == "button"
    text = page(site)
    assert "&lt;b&gt;second&lt;/b&gt;" in rows(text)[0] and "first try" not in text

    # answered in the chat: gone. An answer of anybody else, or one that failed, is none
    def answer(e, key, *tags):
        room.relay.events.append(
            sign_event(
                key.secret,
                {
                    "kind": 1985,
                    "created_at": NOW,
                    "content": "",
                    "tags": [["L", actions.RESULT_NS], ["e", e["id"]], *map(list, tags)],
                },
            )
        )

    answer(second, PrivateKey(), ["closed", "1"])
    answer(second, room.key, ["code", "failed"])
    assert len(waiting(site)) == 2
    answer(second, room.key, ["closed", "1"])
    assert [p.event["id"] for p in waiting(site)] == [other["id"]]  # not "first try" again
    # a path that isn't valid is said, and can't be deployed
    odd = offer(room, bo, since + 20, ["path", "/../etc/"])
    code = siteversions.code_of(odd["id"])
    siteproposals.forget()
    text = opened(site, code)
    assert "path that isn&#x27;t valid" in text and "/deploy/" not in text
    r = site.web.get(f"/website/deploy/{code}", headers=CONSOLE, follow_redirects=False)
    assert "isn't valid" in flash_of(r)


def test_deploying_an_agents_message_answers_its_button(site, bo, room, me):
    e = offer(room, bo, NOW - 20, ["summary", "New tickets"], ["path", "/tickets/"])
    code = siteversions.code_of(e["id"])
    f = ask(site, code)
    # their site moved on since the question: refused, and the button stays
    bo.put({**bo.files, "/tickets/index.html": b"moved"}, at=NOW - 3)
    r = post(site, f"/website/deploy/{code}", **f)
    assert "changed since you checked it" in flash_of(r) and len(room.relay.events) == 1
    r = post(site, f"/website/deploy/{code}", **ask(site, code))
    assert "Done" in flash_of(r), flash_of(r)
    assert ["e", e["id"]] in room.relay.events[-1]["tags"]
    assert "<b>New tickets</b>" in rows(page(site))[0]
    assert "Proposed by Bo" in rows(page(site))[0]


def proposal(site, room, bo, at, vid="1", *tags):
    """A 30023 proposal of the website, with its card in #website."""
    key = PrivateKey()
    pub = key.public_key_xonly.format().hex()
    e = sign_event(
        key.secret,
        {
            "kind": 30023,
            "created_at": at,
            "content": "text",
            "tags": [
                ["d", "proposal-x"],
                ["t", "website"],
                ["title", "Website: a better tickets page"],
                ["website", f"nsite:{bo.ref}"],
                ["path", "/tickets/"],
                ["h", "prop-x"],
            ],
        },
    )
    site.relay.events.append(e)
    coord = f"30023:{pub}:proposal-x"
    room.relay.events.append(
        sign_event(
            key.secret,
            {
                "kind": 9,
                "created_at": at,
                "content": "card",
                "tags": [["h", "website"], ["proposal", "prop-x"], ["a", coord]],
            },
        )
    )
    return e, coord


def test_deploying_a_proposal_marks_it_passed_by_the_admin_and_once(
    site, bo, room, me, monkeypatch
):
    e, coord = proposal(site, room, bo, NOW - 20)
    code = siteversions.code_of(e["id"])
    assert "A better tickets page" in rows(page(site))[0]
    # an admin whose key isn't here can't sign for themselves
    monkeypatch.setattr(community, "member_signer", lambda svc, p: None)
    r = post(site, f"/website/deploy/{code}", **ask(site, code))
    assert "Passed in #website" in flash_of(r) and len(snaps(site)) == 3
    alice = PrivateKey()
    pub = alice.public_key_xonly.format().hex()
    monkeypatch.setattr(
        community, "member_signer", lambda svc, p: (pub, lambda t: sign_event(alice.secret, t))
    )
    monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: {pub})
    # one that fails is still there, and nothing says it passed
    with monkeypatch.context() as m:

        async def fails(*a, **k):
            raise homepage.HomepageError("no")

        m.setattr(website, "publish_from", fails)
        post(site, f"/website/deploy/{code}", **ask(site, code))
    assert "A better tickets page" in rows(page(site))[0]
    assert not any(x["kind"] == 1985 for x in room.relay.events)
    r = post(site, f"/website/deploy/{code}", **ask(site, code))
    assert "Done" in flash_of(r), flash_of(r)
    label = next(x for x in room.relay.events if x["kind"] == 1985)
    assert label["pubkey"] == pub and ["a", coord] in label["tags"]
    assert ["l", "passed", website.PROPOSAL_NS] in label["tags"]
    assert room.relay.events[-1]["content"].startswith("✅ Live now at https://belfry.test")
    # the watcher sees a passed proposal, already published
    monkeypatch.setattr(
        website,
        "proposal_versions",
        lambda svc: (
            [
                {
                    "coord": coord,
                    "version": e,
                    "group": "prop-x",
                    "ref": (bo.pub, "web"),
                    "scope": ["/tickets/"],
                    "bad_paths": False,
                    "title": "",
                }
            ],
            (room.relay, room.sign),
        ),
    )
    assert website.passed_proposals(site.svc) == []


@pytest.mark.parametrize("status", ["passed", "rejected", "closed", "voting"])
def test_a_proposal_that_was_decided_is_not_listed(site, bo, room, me, monkeypatch, status):
    e, coord = proposal(site, room, bo, NOW - 20)
    boss = PrivateKey()
    pub = boss.public_key_xonly.format().hex()
    monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: {pub})

    def label(key):
        room.relay.events.append(
            sign_event(
                key.secret,
                {
                    "kind": 1985,
                    "created_at": NOW,
                    "content": "",
                    "tags": [
                        ["L", website.PROPOSAL_NS],
                        ["l", status, website.PROPOSAL_NS],
                        ["a", coord],
                        ["h", "prop-x"],
                    ],
                },
            )
        )

    label(PrivateKey())  # somebody else's word counts for nothing
    assert len(waiting(site)) == 1
    label(boss)
    assert len(waiting(site)) == (1 if status == "voting" else 0)


def test_when_website_cannot_be_read_the_versions_are_there(site, room, monkeypatch):
    room.relay.query = lambda f, sign: (_ for _ in ()).throw(RuntimeError("down"))
    siteproposals.forget()
    text = page(site)
    assert "could not be read just now" in text and len(rows(text)) == 3


def test_the_tip_about_a_website_agent(site, bo, room, me, monkeypatch):
    def tip():
        siteproposals.forget()
        return (
            "Pro tip: add a website agent." in site.web.get("/website?new=1", headers=CONSOLE).text
        )

    bot = PrivateKey()
    monkeypatch.setattr(siteproposals, "_agents", lambda svc: {bot.public_key_xonly.format().hex()})
    assert tip()  # an agent is here, and never offered a version
    offer(room, bo, NOW - 90000)  # a person did
    assert tip()
    offer(room, bo, NOW - 90000, key=bot)  # long ago, published since
    assert not tip()


@pytest.fixture
def members(site, monkeypatch, tmp_path):
    site.svc.settings.members_site_dir = str(tmp_path / "pages")
    monkeypatch.setattr(membersite, "home", lambda s: "https://members.belfry.test")
    return site


def test_roll_back_the_members_only_website(members):
    site, s = members, members.svc.settings
    assert "Members only website" not in page(site)  # nothing there
    membersite.publish(s, {"/index.md": b"# Hello"})
    membersite.publish(s, {"/index.md": b"# Hello", "/rules.md": b"# Rules"})
    assert 'href="/website/members-back"' in page(site)
    ask_ = site.web.get("/website/members-back", headers=CONSOLE).text
    was = membersite.live_id(s)
    assert was in ask_ and "2 files now → 1 file after" in ask_
    assert "Done" in flash_of(post(site, "/website/members-back", live=was))
    assert membersite.status(s)["files"] == 1
    assert "changed since" in flash_of(post(site, "/website/members-back", live=was))
    r = post(site, "/website/members-back", live=membersite.live_id(s))
    assert "Done" in flash_of(r) and membersite.status(s)["files"] == 2


# ── what a visitor sees differently ─────────────────────────────────────────────────────────
def test_two_builds_of_a_generator_say_what_a_visitor_sees(site, bo, room, me):
    from .test_sitediff import NEW, OLD, build

    def publish(files, at):
        bo.put(files, at=NOW - 40 + at)
        code = proposed(site, post(site, "/website/propose", path="/", ref=bo.ref))
        r = post(site, f"/website/deploy/{code}", **ask(site, code))
        assert "Done" in flash_of(r), flash_of(r)
        time.sleep(1.05)  # versions are a second apart

    publish(build(OLD, 0), 1)
    publish(build(NEW, 1), 2)
    text, _ = site.logged[-1]
    assert "\n---\nNothing visible changed (a new build).\n" in text and " files: " in text
    publish(build(OLD, 0, price="€300"), 3)
    assert "\n---\n/tickets/ changed.\n" in site.logged[-1][0]
    text = page(site)
    assert "<b>/tickets/ changed</b>" in rows(text)[0] and "<b>A new build</b>" in rows(text)[1]
    assert "<span>/tickets/</span>" in side(text)
    assert "technical files<" in side(text) and "/_next/" in side(text)
    build_ = vs(site)[1].code
    text = opened(site, build_)
    assert "Nothing visible changed (a new build)." in text
    assert "No pictures: nothing visible changed." in text
    # rolling back to it says the same way what changes
    text = site.web.get(f"/website/back/{build_}", headers=CONSOLE).text
    assert "<span>/tickets/</span>" in text and "technical files<" in text


def test_it_is_worked_out_once_behind_the_page(site, monkeypatch):
    calls = []
    real = siteversions.see
    monkeypatch.setattr(siteversions, "see", lambda *a, **k: calls.append(1) or real(*a, **k))
    second = vs(site)[1]
    text = opened(site, second)  # the files until then
    assert "2 files added." in text
    settled()
    text = opened(site, second)
    assert len(calls) == 3 and "/tickets/ · new" in text and "1 technical file<" in text
    settled()
    assert len(calls) == 3
    # a file that is gone: the files are listed, and it is not tried for ever
    siteversions.record(site.svc, vs(site)[0].id, seen={})
    del site.blobs[h(THREE["/index.html"])]
    for _ in range(6):
        siteversions._not_before[0] = 0.0
        assert "1 file changed, 1 removed." in side(page(site))
        settled()
    assert len(calls) == 3 + siteversions.TRIES


def test_with_the_setting_off_nothing_is_read_for_the_message(site):
    snapshot = vs(site)[0].id
    site.svc.settings.website_versions = False
    assert siteversions.told(site.svc, snapshot) == ""


# ── approving a member's proposal ───────────────────────────────────────────────────────────
def test_an_older_notes_version_is_copied_here_first(site, bo):
    key = PrivateKey()
    pub = key.public_key_xonly.format().hex()
    body, far = b"<h1>from afar</h1>", {}
    manifest = sign_event(
        key.secret,
        {
            "kind": 35128,
            "created_at": NOW - 40,
            "content": "",
            "tags": [
                ["d", "website"],
                ["path", "/index.html", h(body)],
                ["server", "http://plain.test"],
                ["server", "https://far.test"],
            ],
        },
    )
    shot = "https://blossom.belfry.test/" + "d" * 64 + ".png"
    prop = sign_event(
        key.secret,
        {
            "kind": 1,
            "created_at": NOW - 30,
            "content": "New",
            "tags": [
                ["t", "website"],
                ["p", homepage.belfry_pubkey(site.svc.settings)],
                ["subject", "From <afar>"],
                ["a", f"35128:{pub}:website"],
                ["imeta", f"url {shot}"],
            ],
        },
    )
    site.relay.events += [manifest, prop]
    site.router.get(f"https://far.test/{h(body)}").mock(
        side_effect=lambda r: httpx.Response(200, content=far.get("body", b"evil"))
    )
    text = page(site)
    code = siteversions.code_of(prop["id"])
    assert "From &lt;afar&gt;" in rows(text)[0] and ">New</span>" in rows(text)[0] and shot in text
    assert f'href="/website/deploy/{code}">Deploy</a>' in side(text)
    assert "Online</span>" in rows(text)[1]
    files = homepage.aggregate_hash({"/index.html": h(body)})
    now = homepage.aggregate_hash(shas(THREE))
    ask = site.web.get(f"/website/deploy/{code}", headers=CONSOLE).text
    assert "Put this version online?" in ask and "Yes, deploy" in ask
    assert f'name="files" value="{files}"' in ask and f'name="live" value="{now}"' in ask
    url = f"/website/deploy/{code}"
    assert "changed since" in flash_of(post(site, url, files="0" * 64, live=now))
    assert "changed since" in flash_of(post(site, url, files=files, live="0" * 64))
    # the server gives something else than the hash says
    assert "Not published" in flash_of(post(site, url, files=files, live=now))
    assert len(snaps(site)) == 3
    far["body"] = body
    assert "Done" in flash_of(post(site, url, files=files, live=now))
    assert site.blobs[h(body)] == body
    text = page(site)
    assert "Deploy" not in text and "Files gone" not in text and shot in rows(text)[0]
    assert "isn't waiting any more" in flash_of(post(site, url, files=files, live=now))


# ── the belfry's own pictures ───────────────────────────────────────────────────────────────
def test_the_picture_is_of_the_first_page_that_changed(site):
    now, second, first = vs(site)
    assert siteshots.page_of(now) == "/" and siteshots.page_of(second) == "/tickets/"
    second.change = website.Change(["/villagers/_.html", "/a/b.html"], [], [], {})
    assert siteshots.page_of(second) == "/a/b.html"


class Wire:
    """The tests' browser at the other end of the DevTools socket: it asks for the page's
    address, and for one elsewhere, when told to go to it."""

    def __init__(self):
        self.out, self.answers, self.gone = [], [], []

    def send(self, raw):
        m = json.loads(raw)
        method = m["method"]
        if method.startswith("Fetch."):
            self.answers.append((method, m["params"]))
        result = {
            "Target.createBrowserContext": {"browserContextId": "c"},
            "Target.createTarget": {"targetId": "t"},
            "Target.attachToTarget": {"sessionId": "s"},
            "Page.captureScreenshot": {"data": "anBlZw=="},
        }.get(method, {})
        self.out.append({"id": m["id"], "result": result})
        if method == "Page.navigate":
            self.gone.append(m["params"]["url"])
            for n, u in enumerate((m["params"]["url"], "https://elsewhere.test/x.js")):
                p = {"requestId": str(n), "request": {"url": u, "method": "GET"}}
                self.out.append({"method": "Fetch.requestPaused", "params": p})
            self.out.append({"method": "Page.loadEventFired", "params": {}})

    def recv(self, timeout=0):
        if not self.out:
            raise TimeoutError
        return json.dumps(self.out.pop(0))

    def close(self):
        pass


def test_a_version_without_pictures_gets_one_once(site, monkeypatch):
    s = site.svc.settings
    wires = []

    def connect(settings, allowed, make):
        wires.append(Wire())
        b = make(wires[-1], allowed)
        b.start()
        return b

    monkeypatch.setattr(testbrowser, "connect", connect)
    monkeypatch.setattr(testbrowser, "SETTLE", 0.01)
    monkeypatch.setattr(siteshots.Window, "wait", lambda self, n: None)
    page(site)
    settled()  # what each changed is worked out first: the picture is of that page
    assert wires == []  # no tests' browser here: no picture
    s.tests_browser_url = "http://tests-browser:9222"
    siteshots._state.update(busy=False, taken=0, not_before=0.0)
    page(site)
    until = time.time() + 10
    while siteshots._state["busy"] and time.time() < until:
        time.sleep(0.02)
    assert len(wires) == 3
    second = vs(site)[1]
    assert wires[1].gone == [f"https://{second.code}.preview.belfry.test/tickets/"]
    (how, sent), (refused, _) = wires[1].answers[-2:]
    assert how == "Fetch.fulfillRequest" and refused == "Fetch.failRequest"
    assert sent["responseCode"] == 200 and sent["body"] == "dGlja2V0cw=="  # its own file
    text = page(site)
    assert text.count(h(b"jpeg")) >= 4
    assert len(wires) == 3  # once


def test_a_browser_that_does_not_answer_is_left_alone_for_a_while(site, monkeypatch):
    tried = []

    def connect(*a):
        tried.append(1)
        raise testbrowser.Unreachable("no")

    monkeypatch.setattr(testbrowser, "connect", connect)
    site.svc.settings.tests_browser_url = "http://tests-browser:9222"
    siteshots._state.update(busy=False, taken=0, not_before=0.0)
    page(site)
    settled()
    page(site)
    until = time.time() + 5
    while siteshots._state["busy"] and time.time() < until:
        time.sleep(0.02)
    page(site)
    assert tried == [1]
    siteshots._state.update(not_before=0.0)


def test_the_relay_away_is_said(site):
    site.relay.fail = True
    r = site.web.get("/website", headers=CONSOLE)
    assert r.status_code == 200 and "could not be read just now" in r.text
    assert "Nothing published yet" not in r.text
