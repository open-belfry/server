"""belfry.<domain> (console.py): overview, status, members, website; the placeholder homepage."""

from __future__ import annotations

import hashlib
import json

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import console, homepage, mypass, setup, stewards, theme
from belfry_onboarding.app import create_app
from belfry_onboarding.nip46check import sign_event

from .conftest import authentik_only
from .fakes import flash_of

CONSOLE = {"Host": "belfry.belfry.test"}


@pytest.fixture
def belfry(services, authentik):
    s = services.settings
    s.pass_page_oidc_client_secret = "pass-secret"
    s.pass_page_secret = "p" * 32
    s.belfry_nsec = PrivateKey().secret.hex()
    s.site_url = "https://belfry.test"
    s.public_url = "https://pass.belfry.test"
    s.console_url = "https://belfry.belfry.test"
    s.community_name = "Example Commons"
    authentik.groups["belfry-stewards"] = {"pk": "0000-stewards", "members": set()}
    console._admins["at"] = 0.0
    console._status["data"] = None
    return services


@pytest.fixture
def web(belfry, monkeypatch):
    async def fake_checks(settings):
        return [
            {"name": "Signer (Keycast)", "up": True, "ms": 3, "detail": "HTTP 200"},
            {"name": "Community relay", "up": False, "ms": 4000, "detail": "ConnectTimeout"},
        ]

    monkeypatch.setattr(console, "check_all", fake_checks)
    with TestClient(create_app(belfry), base_url="https://belfry.belfry.test") as c:
        yield c


def member(odoo, name="Alice", email=None) -> int:
    partner = odoo.add(
        "res.partner",
        name=name,
        email=email or f"{name.lower()}@example.org",
        belfry_member_number=f"M-{name}",
    )
    odoo.add(
        "belfry.pass", partner_id=partner, tier="week", state="active", date_start="2026-11-01"
    )
    return partner


def make_admin(authentik, email):
    from belfry_onboarding import steward

    del steward  # the group is enough for console.admin_emails
    pk = len(authentik.users) + 100
    authentik.users.append(
        {
            "pk": pk,
            "username": email,
            "email": email,
            "name": email,
            "attributes": {},
            "path": "users",
            "groups": [],
        }
    )
    authentik.groups["belfry-stewards"]["members"].add(pk)
    console._admins["at"] = 0.0


def sign_in(web, services, partner) -> str:
    csrf = "c" * 16
    cookie = mypass._sign(services, {"kind": "console", "partner": partner, "csrf": csrf}, 3600)
    web.cookies.set(console.COOKIE, cookie)
    return csrf


# ── host mapping and the overview ───────────────────────────────────────────────────────────
def test_overview_summarises_status_members_and_website(web, belfry, odoo):
    member(odoo, "Alice")
    member(odoo, "Bob")
    r = web.get("/", headers=CONSOLE)
    assert r.status_code == 200
    assert "Example Commons" in r.text and 'href="/login"' in r.text
    assert "1 of 2 services answering" in r.text  # the fake checks: one down
    assert "Alice" not in r.text and "Your belfry" not in r.text  # names only for members


def test_home_for_a_member_and_for_an_admin(web, belfry, odoo, authentik):
    alice = member(odoo, "Alice")
    member(odoo, "Bob")
    sign_in(web, belfry, alice)
    r = web.get("/", headers=CONSOLE)
    assert "Welcome, Alice" in r.text and "Bob" in r.text
    # the pass page belongs to the first set-up: no tile for it on a belfry with its own signer
    assert ("Your pass" in r.text) == (not stewards.own_mode(belfry.settings))
    assert "Your belfry" not in r.text
    side = menu_of(r.text)
    assert 'href="/members"' in side and 'href="/monitor"' in side
    assert 'href="/setup"' not in side and 'href="/agents"' not in side  # admins only
    make_admin(authentik, "alice@example.org")
    r = web.get("/", headers=CONSOLE)
    assert "Your belfry" in r.text and 'href="/setup"' in menu_of(r.text)
    assert "1 of 2 services working" in r.text and "Placeholder" in r.text
    assert "Set up e-mail" in r.text  # no mail provider in the tests
    assert "Invite your first members" not in r.text  # two members already
    sub = web.get("/members", headers=CONSOLE).text
    assert '<a href="/members" aria-current="page">' in menu_of(sub)
    assert 'href="/setup"' in menu_of(sub) and "Alice · admin" not in sub


def menu_of(page: str) -> str:
    """The side menu of a console page."""
    assert '<aside class="side" id="side"' in page, "no side menu"
    return page.split('<aside class="side" id="side"', 1)[1].split("</aside>", 1)[0]


ADMIN_PAGES = [
    ("/", "/"),
    ("/status", "/status"),
    ("/members", "/members"),
    ("/website", "/website"),
    ("/monitor", "/monitor"),
    ("/apps", "/apps"),
    ("/apps/add?app=vote", "/apps"),
    ("/agents", "/agents"),
    ("/setup", "/setup"),
]


@pytest.mark.parametrize(("path", "current"), ADMIN_PAGES)
def test_every_console_page_has_the_side_menu(web, belfry, odoo, authentik, path, current):
    """Xavier, 2026-11-14: a left side menu (a drawer on phones) instead of the Manage row."""
    alice = member(odoo, "Alice")
    sign_in(web, belfry, alice)
    make_admin(authentik, "alice@example.org")
    page = web.get(path, headers=CONSOLE).text
    side = menu_of(page)
    assert side.count('aria-current="page"') == 1
    assert f'<a href="{current}" aria-current="page">' in side
    for section in ("Community", "People", "Belfry"):
        assert f'<p class="sec">{section}</p>' in side
    assert "Alice" in side and "Admin · alice@example.org" in side
    # Xavier, 2026-11-17: no Log out at the bottom left; my name opens my profile, which has it
    assert 'href="/profile"' in side and 'href="/logout"' not in side
    # the phone bar: ☰ opens the same menu
    assert 'class="icon-btn menu-btn"' in page and 'for="nav-open"' in page
    assert 'class="manage"' not in page  # the old tab row is gone


def test_the_menu_counts_agents_waiting(web, belfry, odoo, authentik, monkeypatch):
    from belfry_onboarding import agentrequests

    alice = member(odoo, "Alice")
    sign_in(web, belfry, alice)
    make_admin(authentik, "alice@example.org")
    monkeypatch.setattr(agentrequests, "own", lambda svc: True)
    monkeypatch.setattr(
        type(odoo), "agent_requests", lambda self, state=None: [{"id": 1}, {"id": 2}], raising=False
    )
    side = menu_of(web.get("/status", headers=CONSOLE).text)
    assert '<span class="badge" aria-label="2 waiting">2</span>' in side


def test_visitors_get_the_bar_without_a_menu(web):
    page = web.get("/status", headers=CONSOLE).text
    assert '<aside class="side"' not in page and 'href="/login"' in page


def test_console_paths_move_to_the_console_host(web):
    r = web.get("/console/status", headers={"Host": "pass.belfry.test"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "https://belfry.belfry.test/status"


def test_status_page_and_json(web, belfry, tmp_path):
    path = tmp_path / "changelog.json"
    path.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "at": "2026-11-04T10:00:00+00:00",
                        "type": "code",
                        "summary": "Add the console",
                        "by": ["Xavier"],
                        "ref": "abcdef1234567890",
                    }
                ]
            }
        )
    )
    belfry.settings.changelog_path = str(path)
    r = web.get("/status", headers=CONSOLE)
    assert "1 of 2 services answer" in r.text and "ConnectTimeout" in r.text
    assert "abcdef123456" in r.text and "Add the console" in r.text
    j = web.get("/status.json", headers=CONSOLE).json()
    assert j["up"] == 1 and j["total"] == 2 and j["version"] == "abcdef123456"


def test_checks_list_the_configured_services(belfry):
    s = belfry.settings
    s.relay_url = "ws://relay:8080"
    s.git_public_url = "https://git.belfry.test"
    names = [c[0] for c in console.checks(s)]
    assert "Community relay" in names and "Git server" in names and "Files (Blossom)" in names
    relay = next(c for c in console.checks(s) if c[0] == "Community relay")
    assert relay[1] == "http://relay:8080" and relay[2]["Accept"] == "application/nostr+json"


# ── sign-in handoff ─────────────────────────────────────────────────────────────────────────
def test_sign_in_goes_through_the_pass_page_and_back(web, belfry, odoo):
    """A belfry on Authentik: the pass page holds Authentik's client, so it signs people in."""
    belfry.settings.pass_signin = "authentik"
    partner = member(odoo)
    r = web.get("/login?to=/members", headers=CONSOLE, follow_redirects=False)
    assert r.headers["location"] == "https://pass.belfry.test/me/console?to=%2Fmembers"
    # not signed in on the pass page: sign in there first, then come back
    r = web.get(
        "/me/console?to=/members", headers={"Host": "pass.belfry.test"}, follow_redirects=False
    )
    assert r.headers["location"] == "/me/login" and "belfry_pass_next" in r.headers["set-cookie"]
    web.cookies.clear()
    web.cookies.set(
        mypass.SESSION_COOKIE, mypass._sign(belfry, {"kind": "session", "partner": partner}, 600)
    )
    r = web.get(
        "/me/console?to=/members", headers={"Host": "pass.belfry.test"}, follow_redirects=False
    )
    target = r.headers["location"]
    assert target.startswith("https://belfry.belfry.test/session?t=")
    web.cookies.clear()
    r = web.get(
        target.removeprefix("https://belfry.belfry.test"), headers=CONSOLE, follow_redirects=False
    )
    assert r.status_code == 303 and r.headers["location"] == "/members"
    assert console.COOKIE in r.headers["set-cookie"]
    # a forged ticket does nothing
    r = web.get("/session?t=nope", headers=CONSOLE, follow_redirects=False)
    assert r.headers["location"] == "/login"
    # its pages stay where they were: the changelog on pass.<domain>, the sign-in page too
    r = web.get("/changelog", headers=CONSOLE, follow_redirects=False)
    assert r.headers["location"] == "https://pass.belfry.test/changelog"
    assert web.get("/changelog", headers={"Host": "pass.belfry.test"}).status_code == 200
    doc = web.get("/.well-known/belfry.json", headers={"Host": "belfry.test"}).json()
    assert "belfry.belfry.test" not in doc["sign_in"]["login"]
    assert theme.load(belfry.settings).links[0] == (
        "https://pass.belfry.test/changelog",
        "Changelog",
    )


# ── a belfry with its own sign-in page: everything on belfry.<domain> ───────────────────────
PASS = {"Host": "pass.belfry.test"}
HERE = "https://belfry.belfry.test"


@pytest.fixture
def own_web(web, belfry, monkeypatch):
    """The same belfry signing in with its own page (PASS_SIGNIN=belfry), code "123456"."""
    from belfry_onboarding import apps, connect

    belfry.settings.pass_signin = "belfry"
    belfry.settings.nip05_domain = "belfry.test"

    def send(svc, f, email):
        row = svc.odoo.search_read("res.partner", [("email", "=", email)], ["id"])
        if not row:
            raise connect.ConnectError(404, "No member has this address.")
        f["pending"] = {"email": email, "partner": row[0]["id"], "pubkey": "b" * 64}
        return {"to": email}

    def may(svc, email):  # the sign-in asks once more, as it ends, who may sign in today
        row = svc.odoo.search_read("res.partner", [("email", "=", email)], ["id"])
        return {"email": email, "partner": row[0]["id"], "pubkey": "b" * 64} if row else None

    monkeypatch.setattr(connect, "send_code", send)
    monkeypatch.setattr(
        connect, "verify_code", lambda svc, f, code: f["pending"] if code == "123456" else None
    )
    monkeypatch.setattr(apps, "signin_member", may)
    web.follow_redirects = False
    return web


def _flow(page: str) -> dict:
    import re

    return {
        "flow": re.search(r'data-flow="([^"]+)"', page).group(1),
        "csrf": re.search(r'data-csrf="([^"]+)"', page).group(1),
    }


def test_the_sign_in_page_says_nothing_about_a_username(own_web, belfry, odoo, keycast):
    """ONB-103: the belfry's own pages take an e-mail address. A username at the domain gets one
    answer, whether or not somebody has it, and no mail."""
    web = own_web
    alice = member(odoo)
    assert alice is not False
    keycast.users["odoo-partner-1"] = {"pubkey": "a" * 64, "username": "alice"}
    domain = belfry.settings.nip05_domain
    told = []
    for name in ("alice", "nobody"):
        body = _flow(web.get("/me/login", headers=CONSOLE).text)
        r = web.post(
            "/me/login/send",
            json={**body, "email": f"{name}@{domain}"},
            headers={**CONSOLE, "Origin": HERE},
        )
        told.append((r.status_code, dict(r.headers), r.json()))
    assert told[0] == told[1] and told[0][0] == 404
    assert not odoo.mailed_codes


def test_signing_in_to_the_console_never_leaves_its_host(own_web, belfry, odoo):
    web = own_web
    member(odoo)
    r = web.get("/login?to=/members", headers=CONSOLE)
    assert r.status_code == 303 and r.headers["location"] == "/me/login"
    assert "belfry_pass_next" in r.headers["set-cookie"]
    page = web.get("/me/login", headers=CONSOLE)
    assert page.status_code == 200 and 'data-base="/me/login"' in page.text
    assert "pass.belfry.test" not in page.text.replace("https://pass.belfry.test/me", "")
    body = _flow(page.text)
    # the steps are this host's own: no other origin's, pass.<domain>'s included
    r = web.post(
        "/me/login/send",
        json={**body, "email": "alice@example.org"},
        headers={**CONSOLE, "Origin": "https://pass.belfry.test"},
    )
    assert r.status_code == 403
    r = web.post(
        "/me/login/send",
        json={**body, "email": "alice@example.org"},
        headers={**CONSOLE, "Origin": HERE},
    )
    assert r.status_code == 200 and r.json() == {"to": "alice@example.org"}
    r = web.post(
        "/me/login/verify", json={**body, "code": "123456"}, headers={**CONSOLE, "Origin": HERE}
    )
    assert r.json() == {"next": "in", "to": "/members"}
    cookies = r.headers.get_list("set-cookie")
    made = [c for c in cookies if c.startswith(console.COOKIE + "=")]
    assert len(made) == 1 and "HttpOnly" in made[0] and "Secure" in made[0]
    assert "Domain" not in made[0] and "SameSite=lax" in made[0]
    # the session of this host only: nothing of the pass page is made
    assert not any(c.startswith(mypass.SESSION_COOKIE + "=ey") for c in cookies)
    page = web.get("/members", headers=CONSOLE)
    assert page.status_code == 200 and "Alice" in page.text
    # signed in already: /login goes straight on
    r = web.get("/login?to=/status", headers=CONSOLE)
    assert r.status_code == 303 and r.headers["location"] == "/status"
    # the session is a console session: it is none on the pass page
    r = web.get("/me", headers=PASS)
    assert r.headers["location"] == "/me/login"


def test_after_a_sign_in_only_a_page_of_the_console(own_web, odoo):
    web = own_web
    member(odoo)
    for to, lands in (
        ("//evil.example/x", "/"),
        ("https://evil.example/", "/"),
        ("/\\evil.example", "/"),
        ("/website", "/website"),
    ):
        web.cookies.clear()
        web.get("/login", params={"to": to}, headers=CONSOLE)
        body = _flow(web.get("/me/login", headers=CONSOLE).text)
        web.post("/me/login/send", json={**body, "email": "alice@example.org"}, headers=CONSOLE)
        r = web.post("/me/login/verify", json={**body, "code": "123456"}, headers=CONSOLE)
        assert r.json() == {"next": "in", "to": lands}, to
    # no /login before it (the page opened by itself), or a target of another host's sign-in
    for kept in ("", "/steward/login", "/drop/" + "T" * 22, "/me"):
        web.cookies.clear()
        body = _flow(web.get("/me/login", headers=CONSOLE).text)
        if kept:
            web.cookies.set("belfry_pass_next", kept)
        web.post("/me/login/send", json={**body, "email": "alice@example.org"}, headers=CONSOLE)
        r = web.post("/me/login/verify", json={**body, "code": "123456"}, headers=CONSOLE)
        assert r.json() == {"next": "in", "to": "/"}, kept


def test_the_pass_host_sends_a_sign_in_to_the_console(own_web, belfry, odoo):
    web = own_web
    partner = member(odoo)
    # the page: opened by itself, or by the older start of a console sign-in
    r = web.get("/me/login", headers=PASS)
    assert r.status_code == 302 and r.headers["location"] == f"{HERE}/login?to=%2F"
    web.cookies.set("belfry_pass_next", "/me/console?to=%2Fmembers")
    r = web.get("/me/login", headers=PASS)
    assert r.status_code == 302 and r.headers["location"] == f"{HERE}/login?to=%2Fmembers"
    # the older start itself, from a link or a tab that was open
    web.cookies.clear()
    r = web.get("/me/console?to=/members", headers=PASS)
    assert r.status_code == 302 and r.headers["location"] == f"{HERE}/login?to=%2Fmembers"
    assert "set-cookie" not in r.headers
    r = web.get("/me/console?to=//evil.example", headers=PASS)
    assert r.headers["location"] == f"{HERE}/login?to=%2F"
    # no loop: the console's /login ends on its own page, which is served
    r = web.get("/login?to=/members", headers=CONSOLE)
    assert r.headers["location"] == "/me/login"
    assert web.get("/me/login", headers=CONSOLE).status_code == 200
    r = web.get("/me/console?to=/members", headers=CONSOLE)
    assert r.status_code == 302 and r.headers["location"] == f"{HERE}/login?to=%2Fmembers"
    # a sign-in that was in progress on pass.<domain> when the belfry updated: its steps still
    # answer there (the flow is gone: "start again"), and starting again lands on the console
    web.cookies.clear()
    r = web.post(
        "/me/login/verify",
        json={"flow": "gone", "csrf": "x", "code": "123456"},
        headers={**PASS, "Origin": "https://pass.belfry.test"},
    )
    assert r.status_code == 410
    # somebody signed in on pass.<domain> is still handed over: nobody signs in twice
    web.cookies.set(
        mypass.SESSION_COOKIE, mypass._sign(belfry, {"kind": "session", "partner": partner}, 600)
    )
    r = web.get("/me/console?to=/members", headers=PASS)
    assert r.status_code == 303
    assert r.headers["location"].startswith(f"{HERE}/session?t=")
    web.cookies.clear()
    r = web.get(r.headers["location"].removeprefix(HERE), headers=CONSOLE)
    assert r.headers["location"] == "/members" and console.COOKIE in r.headers["set-cookie"]
    # what still signs in with the pass page's session keeps its page there
    for kept in ("/steward/login", "/drop/" + "T" * 22):
        web.cookies.clear()
        web.cookies.set("belfry_pass_next", kept)
        page = web.get("/me/login", headers=PASS)
        assert page.status_code == 200 and 'data-base="/me/login"' in page.text, kept
    # a session of the console made before this (no change to it) is still one
    web.cookies.clear()
    web.cookies.set(
        console.COOKIE,
        mypass._sign(belfry, {"kind": "console", "partner": partner, "csrf": "c" * 32}, 600),
    )
    assert "Alice" in web.get("/members", headers=CONSOLE).text


def test_the_pages_that_moved_to_the_console(own_web, belfry, odoo):
    web = own_web
    doc = web.get("/.well-known/belfry.json", headers={"Host": "belfry.test"}).json()
    assert doc["sign_in"]["login"] == f"{HERE}/me/login" and doc["pass"]
    # the changelog is a page of this host; pass.<domain> sends there
    page = web.get("/changelog", headers=CONSOLE)
    assert page.status_code == 200 and "Changelog" in page.text
    assert web.get("/changelog.json", headers=CONSOLE).json() == {"entries": []}
    r = web.get("/changelog", headers=PASS)
    assert r.status_code == 302 and r.headers["location"] == f"{HERE}/changelog"
    assert web.get("/changelog.json", headers=PASS).status_code == 200
    assert theme.load(belfry.settings).links[0] == (f"{HERE}/changelog", "Changelog")
    # feedback and the default pictures answer here
    page = web.get("/feedback", headers=CONSOLE)
    assert page.status_code == 200 and 'action="/feedback"' in page.text
    r = web.get("/avatar/" + "a" * 64 + ".svg", headers=CONSOLE)
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg")
    assert web.get("/avatar/nope.svg", headers=CONSOLE).status_code == 404


def test_feedback_on_the_console_knows_who_sends_it(own_web, belfry, odoo):
    web = own_web
    partner = member(odoo)
    assert 'name="email"' in web.get("/feedback", headers=CONSOLE).text
    web.cookies.set(
        console.COOKIE,
        mypass._sign(belfry, {"kind": "console", "partner": partner, "csrf": "c" * 32}, 600),
    )
    assert 'name="email"' not in web.get("/feedback", headers=CONSOLE).text
    # the console's session says nothing on pass.<domain>
    assert 'name="email"' in web.get("/feedback", headers=PASS).text


# ── members ─────────────────────────────────────────────────────────────────────────────────
def test_members_list_is_for_members_and_emails_for_admins(web, belfry, odoo, authentik):
    alice = member(odoo, "Alice")
    member(odoo, "Bob")
    r = web.get("/members", headers=CONSOLE)
    assert "2 members" in r.text and "Bob" not in r.text
    sign_in(web, belfry, alice)
    r = web.get("/members", headers=CONSOLE)
    assert "Bob" in r.text and "bob@example.org" not in r.text and "Add people" not in r.text
    make_admin(authentik, "alice@example.org")
    r = web.get("/members", headers=CONSOLE)
    # the "+" alone, its name for screen readers and as its tooltip
    assert 'href="/members/new" aria-label="Add people" title="Add people"><svg' in r.text
    assert "Add people</a>" not in r.text
    assert "bob@example.org" in r.text
    # Xavier, 2026-12-15: no modals; Add people and a person open in a column to the right of
    # the list (boards console_new-members)
    assert 'href="/members/new"' in r.text and "<dialog" not in r.text
    assert 'class="rcol"' not in r.text
    added = web.get("/members/new", headers=CONSOLE).text
    assert 'class="rcol"' in added and "Add people" in added
    assert 'action="/members/link"' in added and 'action="/members/add"' in added
    # a person: a role choice and Remove; not on my own row
    bob = next(m for m in console.members(belfry) if m["name"] == "Bob")["partner"]
    me = next(m for m in console.members(belfry) if m["name"] == "Alice")["partner"]
    page = web.get(f"/members/{bob}", headers=CONSOLE).text
    assert f'action="/members/{bob}/edit"' in page and 'aria-label="Remove Bob"' in page
    assert "Steward" in page and 'data-save="mb-form"' in page
    page = web.get(f"/members/{me}", headers=CONSOLE).text
    assert 'aria-label="Remove Alice"' not in page and 'type="radio" name="admin" value="1" checked disabled' in page
    # a non-admin opens nobody
    assert web.get("/members/999999", headers=CONSOLE, follow_redirects=False).status_code == 303


def test_profile_page_edits_my_name_lists_devices_and_logs_out(
    web, belfry, odoo, authentik, monkeypatch
):
    alice = member(odoo, "Alice")
    assert web.get("/profile", headers=CONSOLE, follow_redirects=False).status_code == 303
    csrf = sign_in(web, belfry, alice)
    sessions = [
        {
            "application_name": "Chat · Safari on iPhone",
            "redirect_origin": "https://chat.example.org",
            "bunker_pubkey": "b" * 64,
            "last_activity": "2026-11-16T10:00:00Z",
        }
    ]
    revoked = []
    monkeypatch.setattr(console.community, "member_token", lambda svc, pid: ("a" * 64, "tok"))
    monkeypatch.setattr(belfry.keycast, "list_sessions", lambda tok: sessions, raising=False)
    monkeypatch.setattr(
        belfry.keycast, "revoke_session", lambda tok, b: revoked.append(b), raising=False
    )
    page = web.get("/profile", headers=CONSOLE).text
    assert 'value="Alice"' in page and "Devices · 1" in page and "Chat · Safari on iPhone" in page
    assert '<details class="menu">' in page  # the devices behind a menu
    assert page.index('class="logout" href="/logout"') > page.index("Devices · 1")  # last
    assert 'aria-current="page"' in menu_of(page).split('href="/profile"', 1)[1][:40]
    r = web.post(
        "/profile", headers=CONSOLE, data={"csrf": csrf, "name": "Alice B."}, follow_redirects=False
    )
    assert r.status_code == 303 and flash_of(r) == "Saved."
    assert odoo.tables["res.partner"][alice]["name"] == "Alice B."
    r = web.post(
        "/profile/devices/revoke",
        headers=CONSOLE,
        data={"csrf": csrf, "bunker": "b" * 64},
        follow_redirects=False,
    )
    assert r.status_code == 303 and revoked == ["b" * 64]
    r = web.post(
        "/profile", headers=CONSOLE, data={"csrf": "wrong", "name": "X"}, follow_redirects=False
    )
    assert odoo.tables["res.partner"][alice]["name"] == "Alice B."


def test_invite_link_from_the_members_page(web, belfry, odoo, authentik, monkeypatch):
    from belfry_onboarding import guests

    alice = member(odoo, "Alice")
    csrf = sign_in(web, belfry, alice)
    r = web.post("/members/link", headers=CONSOLE, data={"csrf": csrf, "as": "member"})
    assert r.status_code == 403  # admins only
    make_admin(authentik, "alice@example.org")
    for p in odoo.tables["belfry.pass"].values():
        p.setdefault("keycast_pubkey", "c" * 64)
    asked = []

    def fake(svc, pubkey, who, data):
        asked.append(data)
        return {"url": "https://chat.example.org/join/tok"}

    monkeypatch.setattr(guests, "make_channel_invite", fake)
    monkeypatch.setattr(
        "belfry_onboarding.holder_invites.holder", lambda svc, pk: {"partner_id": alice}
    )
    for kind, days in (("admin", 7), ("member", 7), ("guest", 30)):
        r = web.post(
            "/members/link", headers=CONSOLE, data={"csrf": csrf, "as": kind, "days": str(days)}
        )
        assert r.json() == {"url": "https://chat.example.org/join/tok"}
    assert asked[0]["as"] == "member" and asked[0]["role"] == "admin"
    assert asked[1]["as"] == "member" and asked[1]["role"] == "member"
    assert asked[2] == {"channel": "general", "people": 1, "link_days": 7, "guest_days": 30}
    r = web.post("/members/link", headers=CONSOLE, data={"csrf": csrf, "as": "guest", "days": "3"})
    assert r.status_code == 409 and "a day, a week or a month" in r.json()["message"]


def test_admin_adds_edits_and_removes_members(web, belfry, odoo, authentik):
    alice = member(odoo, "Alice")
    make_admin(authentik, "alice@example.org")
    csrf = sign_in(web, belfry, alice)
    r = web.post(
        "/members/add",
        headers=CONSOLE,
        data={"csrf": csrf, "email": "Carol@Example.org", "name": "Carol"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and "carol@example.org is a member" in flash_of(r)
    carol_pass = next(
        p
        for p in odoo.tables["belfry.pass"].values()
        if p.get("partner_id")
        and odoo.tables["res.partner"][console.core.m2o_id(p["partner_id"])].get("email")
        == "carol@example.org"
    )
    assert carol_pass["state"] == "active"
    carol = console.core.m2o_id(carol_pass["partner_id"])
    # make Carol an admin and rename her
    web.post(
        f"/members/{carol}/edit",
        headers=CONSOLE,
        data={"csrf": csrf, "name": "Carol B", "admin": "1"},
    )
    assert odoo.tables["res.partner"][carol]["name"] == "Carol B"
    assert "carol@example.org" in console.admin_emails(belfry)
    # remove her: pass revoked, no longer admin
    web.post(f"/members/{carol}/remove", headers=CONSOLE, data={"csrf": csrf})
    assert carol_pass["state"] == "revoked"
    assert "carol@example.org" not in console.admin_emails(belfry)


def test_members_forms_need_an_admin_and_the_csrf(web, belfry, odoo, authentik):
    alice = member(odoo, "Alice")
    csrf = sign_in(web, belfry, alice)
    r = web.post(
        "/members/add",
        headers=CONSOLE,
        data={"csrf": csrf, "email": "x@example.org"},
        follow_redirects=False,
    )
    assert "Only admins" in flash_of(r)
    make_admin(authentik, "alice@example.org")
    r = web.post(
        "/members/add",
        headers=CONSOLE,
        data={"csrf": "wrong", "email": "x@example.org"},
        follow_redirects=False,
    )
    assert "Only admins" in flash_of(r)
    r = web.post(
        "/members/add",
        headers=CONSOLE,
        data={"csrf": csrf, "email": "not-an-address"},
        follow_redirects=False,
    )
    assert "e-mail" in flash_of(r)
    r = web.post(
        f"/members/{alice}/remove", headers=CONSOLE, data={"csrf": csrf}, follow_redirects=False
    )
    assert "yourself" in flash_of(r)


# ── website ─────────────────────────────────────────────────────────────────────────────────
def test_logged_out_pages_use_the_full_width(web, belfry):
    """Xavier, 2026-11-17: signed out, /website was squeezed into the menu's column on a laptop."""
    page = web.get("/website", headers=CONSOLE).text
    assert '<div class="shell anon">' in page and ".shell.anon{display:block}" in page


def test_placeholder_until_the_website_is_published(web, belfry, authentik, odoo, tmp_path):
    belfry.settings.homepage = "nsite"
    belfry.settings.setup_dir = str(tmp_path)  # the setup can be opened (setup.open_for_anyone)
    web.app.state.homepage = homepage.Homepage(
        belfry.settings, homepage.parse_config(belfry.settings)
    )
    web.app.state.homepage._resolve = lambda: (_ for _ in ()).throw(homepage.HomepageError("none"))
    # no admin yet: set it up (no code), or let an agent ask; the belfry's look, no script needed
    console._admins["at"] = 0.0
    r = web.get("/", headers={"Host": "belfry.test", "Accept": "text/html"})
    assert r.status_code == 200 and "has no admin yet" in r.text
    assert 'href="https://belfry.belfry.test/setup">Set up this belfry' in r.text
    assert "https://belfry.belfry.test/agents.md" in r.text
    assert "/theme/belfry/theme.css" in r.text and "will be here" not in r.text
    assert "evil" not in web.get("/?msg=evil", headers={"Host": "belfry.test"}).text
    # a belfry with members and no admin on record: /setup is closed, so the homepage does not
    # offer it either (the same rule, setup.has_admin)
    member(odoo, "Mia")
    assert setup.has_admin(belfry) and not setup.open_for_anyone(belfry)
    r = web.get("/", headers={"Host": "belfry.test", "Accept": "text/html"})
    assert "has no admin yet" not in r.text and "Set up this belfry" not in r.text
    make_admin(authentik, "boss@example.org")
    console._admins["at"] = 0.0
    r = web.get("/", headers={"Host": "belfry.test", "Accept": "text/html"})
    assert "has no admin yet" not in r.text and r.status_code == 200
    # the default homepage: the name, the description, the chat and the apps, the website part;
    # Belfry's default mark is in the header only
    assert '<img class="logo"' not in r.text
    assert "<h1>" not in r.text and r.text.count("Example Commons</span>") == 1  # the name once
    assert 'Run by <a href="https://openbelfry.org">Open Belfry</a>' in r.text
    assert '<a href="https://belfry.belfry.test">Configure</a>' in r.text and "Changelog" not in r.text
    assert 'id="ph-qr-btn"' in r.text and '<div id="ph-qr" hidden>' in r.text and "<svg" in r.text
    assert "A sovereign community with its own server and communication infrastructure" in r.text
    assert "How to enter the community chat?" in r.text and 'href="https://chat.' in r.text
    assert "iOS app</a>" in r.text and "Android app</a>" in r.text
    assert "Login to update this" in r.text and '/login?to=/home"' in r.text
    # the prompt is in the page, hidden until the console says a member is looking
    assert '<div id="ph-in" hidden>' in r.text and "become the webmaster of Example Commons" in r.text
    assert "/skills/homepage.md" in r.text
    # who is looking: a yes or no, for the apex only
    role = web.get("/home/role", headers={"Host": "belfry.belfry.test"})
    assert role.status_code == 200 and role.json() == {"member": False}
    assert role.headers["access-control-allow-credentials"] == "true"


def test_admin_approves_a_members_website(web, belfry, odoo, authentik, relay, router):
    router.head(url__startswith="http://blossom-gate/").respond(200)  # its files are here already
    alice = member(odoo, "Alice")
    make_admin(authentik, "alice@example.org")
    csrf = sign_in(web, belfry, alice)
    ben = PrivateKey()
    ben_pk = ben.public_key_xonly.format().hex()
    belfry_pk = homepage.belfry_pubkey(belfry.settings)
    index = hashlib.sha256(b"<h1>Ben's site</h1>").hexdigest()
    site = sign_event(
        ben.secret,
        {
            "kind": 35128,
            "created_at": 10,
            "content": "",
            "tags": [["d", "website"], ["path", "/index.html", index], ["title", "Commons"]],
        },
    )
    prop = sign_event(
        ben.secret,
        {
            "kind": 1,
            "created_at": 11,
            "content": "New website\n\n#proposal",
            "tags": [
                ["t", "proposal"],
                ["t", "website"],
                ["p", belfry_pk],
                ["subject", "New website"],
                ["a", f"35128:{ben_pk}:website"],
            ],
        },
    )
    relay.events += [site, prop]
    r = web.get("/website", headers=CONSOLE)
    assert "New website" in r.text and "Approve and publish" in r.text
    r = web.post(
        f"/website/{prop['id']}/approve",
        headers=CONSOLE,
        data={"csrf": csrf},
        follow_redirects=False,
    )
    assert "Published" in flash_of(r), flash_of(r)
    root = next(e for e in relay.events if e["kind"] == 15128)
    assert root["pubkey"] == belfry_pk and ["path", "/index.html", index] in root["tags"]
    assert ["a", f"35128:{ben_pk}:website"] in root["tags"] and [
        "A",
        f"35128:{ben_pk}:website",
    ] in root["tags"]
    snap = next(e for e in relay.events if e["kind"] == 5128)
    assert "approved by Alice" in snap["content"]
    # the changelog shows the website change
    # (on belfry.<domain> where the belfry signs in there, else on pass.<domain>)
    own = console.signs_in_here(belfry.settings)
    host = CONSOLE if own else {"Host": "pass.belfry.test"}
    assert "approved by Alice" in web.get("/changelog", headers=host).text
    # approved and published: who and when, not the button again (Xavier, 2026-11-17)
    page = web.get("/website", headers=CONSOLE).text
    assert "Approve and publish</button>" not in page
    assert "Approved and published by Alice" in page
    # members can't approve
    console._admins["at"] = 0.0
    authentik.groups["belfry-stewards"]["members"].clear()
    r = web.post(
        f"/website/{prop['id']}/approve",
        headers=CONSOLE,
        data={"csrf": csrf},
        follow_redirects=False,
    )
    assert "Only admins" in flash_of(r)


def test_discovery_names_the_console_and_the_belfry_key(web, belfry):
    doc = web.get("/.well-known/belfry.json", headers={"Host": "belfry.test"}).json()
    assert doc["console"] == "https://belfry.belfry.test"
    assert doc["nostr"]["pubkey"] == homepage.belfry_pubkey(belfry.settings)
    assert doc["skills"]["website"].endswith("/skills/homepage.md")


def test_status_shows_the_version_and_admins_can_update(web, belfry, odoo, authentik, tmp_path):
    import json as _json

    belfry.settings.setup_dir = str(tmp_path)
    (tmp_path / "version.json").write_text(
        _json.dumps(
            {
                "branch": "belfry-sh",
                "commit": "abc1234def",
                "short": "abc1234",
                "date": "2026-11-08T10:00:00+00:00",
                "subject": "Shared inboxes",
                "latest": "fff9999",
                "behind": 2,
                "newer": ["Lettermint in the setup", "Version and updates"],
                "checked_at": "2026-11-08T12:00:00Z",
            }
        )
    )
    page = web.get("/status", headers=CONSOLE).text
    assert "abc1234" in page and "2 updates available" in page and "Lettermint in the setup" in page
    assert "Update now" not in page  # signed out
    from belfry_onboarding import discovery

    assert discovery.document(belfry.settings)["code"]["short"] == "abc1234"
    plain = member(odoo, "Bob", "bob@example.org")
    csrf = sign_in(web, belfry, plain)
    assert "Update now" not in web.get("/status", headers=CONSOLE).text
    r = web.post("/update", data={"csrf": csrf}, headers=CONSOLE, follow_redirects=False)
    assert r.status_code == 303 and not (tmp_path / "update.request").exists()
    admin = member(odoo, "Ada", "ada@example.org")
    make_admin(authentik, "ada@example.org")
    csrf = sign_in(web, belfry, admin)
    assert "Update now" in web.get("/status", headers=CONSOLE).text
    r = web.post("/update", data={"csrf": csrf}, headers=CONSOLE, follow_redirects=False)
    assert r.status_code == 303 and (tmp_path / "update.request").exists()
    page = web.get("/status", headers=CONSOLE).text
    assert "Updating" in page and "Update now" not in page
    (tmp_path / "update.request").unlink()
    (tmp_path / "update.json").write_text(
        _json.dumps(
            {
                "state": "failed",
                "from": "abc1234",
                "to": "abc1234",
                "message": "no space left",
                "at": "2026-11-08T13:00:00Z",
            }
        )
    )
    assert "The last update failed" in web.get("/status", headers=CONSOLE).text


def test_the_monitor_lives_on_the_console(web, belfry, odoo):
    r = web.get("/monitor", headers={"Host": "pass.belfry.test"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "https://belfry.belfry.test/monitor"
    page = web.get("/monitor", headers=CONSOLE)
    assert page.status_code == 200 and "sign in" in page.text and "EventSource" not in page.text
    assert 'href="/login?to=/monitor"' in page.text  # visitors: no menu, a way to sign in
    assert web.get("/monitor/stream", headers=CONSOLE).status_code == 401
    assert web.get("/monitor/names?p=" + "a" * 64, headers=CONSOLE).status_code == 401


def test_no_odoo_check_without_odoo(belfry):
    s = belfry.settings
    s.register_mode = "belfry"
    assert not any("Odoo" in name for name, _, _ in console.checks(s))
    s.register_mode = "odoo"
    assert any("Odoo" in name for name, _, _ in console.checks(s))


def test_apps_home_lists_the_installed_apps(web, belfry, tmp_path):
    apps = tmp_path / "apps"
    (apps / "_routes").mkdir(parents=True)
    for name in ("chat", "notes", "gone"):
        (apps / name).mkdir()
        (apps / name / "index.html").write_text("<p>app</p>")
    (apps / "chat" / "manifest.webmanifest").write_text(
        json.dumps({"name": "Open Source Village", "icons": [{"src": "icons/icon-192.png"}]})
    )
    (apps / "notes" / "manifest.webmanifest").write_text(
        json.dumps({"short_name": "<b>Notes</b>", "icons": [{"src": "https://x.org/i.png"}]})
    )
    (apps / "_routes" / "chat.caddy").write_text("")
    (apps / "_routes" / "notes.caddy").write_text("")
    belfry.settings.apps_dir = str(apps)
    belfry.settings.nip05_domain = "belfry.test"
    r = web.get("/apps-home", headers={"Host": "apps.belfry.test"})
    assert r.status_code == 200
    # served from the community's domain: one origin for all its apps
    assert 'href="https://chat.belfry.test/"' in r.text
    assert 'src="https://chat.belfry.test/icons/icon-192.png"' in r.text
    assert "Chat" in r.text and "&lt;b&gt;Notes" in r.text and "https://x.org" not in r.text
    assert "/gone/" not in r.text and "Open Source Village" not in r.text


def test_apps_home_shows_what_can_be_added_to_admins_only(web, belfry, odoo, authentik, tmp_path):
    """apps.<domain>/: your apps for everyone; the apps that can be added in a hidden part that
    the page opens for admins (the console's /apps/role); adding asks, then queues EXTRA_APPS."""
    s = belfry.settings
    s.osv_apps, s.extra_apps, s.nip05_domain = False, "vote", "belfry.test"
    s.apps_public_url, s.setup_dir = "https://apps.belfry.test", str(tmp_path)
    page = web.get("/apps-home", headers={"Host": "apps.belfry.test"}).text
    assert 'href="https://vote.belfry.test/"' in page  # added: under your apps
    more = page[page.index('<section id="more" hidden>') :]
    assert "/apps/add?app=calendar" in more and "/apps/add?app=vote" not in more
    assert "https://belfry.belfry.test/apps/role" in more

    r = web.get("/apps/role", headers=CONSOLE)
    assert r.json() == {"admin": False}
    assert r.headers["access-control-allow-origin"] == "https://apps.belfry.test"
    assert r.headers["access-control-allow-credentials"] == "true"
    alice = member(odoo, "Alice")
    csrf = sign_in(web, belfry, alice)
    assert web.get("/apps/role", headers=CONSOLE).json() == {"admin": False}
    assert "Only admins" in web.get("/apps/add?app=calendar", headers=CONSOLE).text
    r = web.post(
        "/apps/add", data={"csrf": csrf, "app": "calendar"}, headers=CONSOLE, follow_redirects=False
    )
    assert r.status_code in (302, 303) and not (tmp_path / "pending.env").exists()

    make_admin(authentik, "alice@example.org")
    assert web.get("/apps/role", headers=CONSOLE).json() == {"admin": True}
    ask = web.get("/apps/add?app=calendar", headers=CONSOLE).text
    assert "Add Calendar?" in ask and "https://calendar.belfry.test" in ask
    assert "Only admins" in web.get("/apps/add?app=<script>", headers=CONSOLE).text
    r = web.post(
        "/apps/add",
        data={"csrf": "wrong", "app": "calendar"},
        headers=CONSOLE,
        follow_redirects=False,
    )
    assert not (tmp_path / "pending.env").exists()
    r = web.post("/apps/add", data={"csrf": csrf, "app": "calendar"}, headers=CONSOLE)
    assert "Adding Calendar" in r.text
    pending = (tmp_path / "pending.env").read_text()
    assert (
        "BELFRY_EXTRA_APPS='calendar vote'" in pending
        or 'BELFRY_EXTRA_APPS="calendar vote"' in pending
    )


@authentik_only
def test_admins_are_not_asked_again_at_once_when_authentik_is_down(belfry, monkeypatch):
    """A failing Authentik was asked on every page view (30 s timeout each)."""
    calls = []

    def down(_group):
        calls.append(1)
        raise RuntimeError("authentik is down")

    monkeypatch.setattr(belfry.authentik, "group_member_emails", down)
    monkeypatch.setitem(console._admins, "at", 0.0)
    monkeypatch.setitem(console._admins, "emails", {"ada@belfry.test"})
    assert console.admin_emails(belfry) == {"ada@belfry.test"}
    assert console.admin_emails(belfry) == {"ada@belfry.test"}
    assert len(calls) == 1


def test_skills_live_on_the_belfry_host(web):
    r = web.get("/skills/homepage.md", headers={"Host": "belfry.belfry.test"})
    assert r.status_code == 200 and "text/markdown" in r.headers["content-type"]
    assert web.get("/skill.md", headers={"Host": "belfry.belfry.test"}).status_code == 200
    # old links on pass.<domain> move there
    r = web.get(
        "/skills/homepage.md",
        headers={"Host": "pass.belfry.test"},
        follow_redirects=False,
    )
    assert r.status_code == 301
    assert r.headers["location"] == "https://belfry.belfry.test/skills/homepage.md"
    doc = web.get("/.well-known/belfry.json", headers={"Host": "pass.belfry.test"}).json()
    assert doc["skills"]["website"] == "https://belfry.belfry.test/skills/homepage.md"


def test_the_menu_shows_the_branding_logo(web, belfry, odoo, authentik, monkeypatch):
    """An uploaded logo wins over the theme's mark; if it doesn't load, the mark comes back."""
    from belfry_onboarding import branding

    alice = member(odoo, "Alice")
    sign_in(web, belfry, alice)
    monkeypatch.setattr(
        branding, "cached", lambda: {"logo": "https://blossom.belfry.test/logo.png"}
    )
    side = menu_of(web.get("/members", headers=CONSOLE).text)
    assert 'src="https://blossom.belfry.test/logo.png"' in side
    assert "this.src='/theme/belfry/logo.svg'" in side
