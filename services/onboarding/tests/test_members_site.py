"""members.<domain>: the members-only part of the website (membersite.py, docs/members-site.md)."""

from __future__ import annotations

import base64
import io
import json
import re
import tarfile
import time
import zipfile
from contextlib import ExitStack

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import agents, apps, console, core, events, mailer, membersite, mypass, nostr
from belfry_onboarding.app import create_app
from belfry_onboarding.register import Register

from .test_holder_invites import nip98

MEMBERS = "https://members.belfry.test"
PASS = "https://pass.belfry.test"
APEX = "https://belfry.test"
CONSOLE = "https://belfry.belfry.test"
BOX = "https://dropbox.belfry.test"


def _key() -> str:
    return PrivateKey().public_key_xonly.format().hex()


@pytest.fixture
def rsvc(services, tmp_path, settings, monkeypatch):
    """One belfry with its own register and the members' pages on."""
    from belfry_onboarding import theme

    mailer.SENT.clear()
    membersite.forget()
    apps.forget()
    console._admins["at"] = 0.0
    # the send step answers before the code is mailed; here the mail is looked at right after
    monkeypatch.setattr(membersite, "SEND_IN_BACKGROUND", False)
    s = services.settings
    s.theme, s.osv_apps, s.pass_signin = "belfry", False, "belfry"
    s.community_name, s.nip05_domain = "The Orchard", "belfry.test"
    monkeypatch.setattr(theme, "CURRENT", theme.load(s))
    s.site_url, s.public_url, s.console_url = APEX, PASS, CONSOLE
    s.dropbox_url, s.members_url = BOX, MEMBERS
    s.members_site_dir = str(tmp_path / "members-site")
    s.pass_page_secret = "p" * 32
    services.odoo = Register(tmp_path / "register.sqlite", settings)
    yield services
    membersite.forget()
    apps.forget()
    console._admins["at"] = 0.0


@pytest.fixture
def hosts(rsvc):
    """``hosts(origin)`` is a browser on that origin of the belfry."""
    app = create_app(rsvc)
    with ExitStack() as stack:

        def at(origin):
            return stack.enter_context(
                TestClient(app, base_url=origin, follow_redirects=False, cookies={})
            )

        yield at


# ── people of the register ──────────────────────────────────────────────────────────────────
def person(svc, name="Ana", email="ana@example.org", key=None, **more) -> tuple[int, str]:
    key = key or _key()
    vals = {"name": name, "belfry_npub": nostr.hex_to_npub(key), **more}
    if email:
        vals["email"] = email
    return svc.odoo.create("res.partner", vals), key


def give(svc, partner, key, state="active", **vals) -> int:
    """A pass of PARTNER in STATE (and why, for a closed one)."""
    reason = vals.pop("revoke_reason", None)
    pid = svc.odoo.create("belfry.pass", {"partner_id": partner, "keycast_pubkey": key, **vals})
    if state != "pending":
        svc.odoo.write("belfry.pass", [pid], {"state": state})
    if reason:
        svc.odoo.write("belfry.pass", [pid], {"revoke_reason": reason})
    membersite.forget()
    return pid


def member(svc, name="Mia", email="mia@example.org", state="active", **vals) -> tuple[int, str]:
    partner, key = person(svc, name, email)
    give(svc, partner, key, state, tier="member", **vals)
    return partner, key


def guest(svc, inviter="", state="active", email="gus@example.org", **vals) -> tuple[int, str]:
    partner, key = person(svc, "Gus", email)
    give(
        svc,
        partner,
        key,
        state,
        tier="guest",
        guest_channel="garden",
        guest_inviter=inviter,
        **vals,
    )
    return partner, key


def enters(svc, partner) -> bool:
    membersite.forget()
    return membersite.may_enter(svc, partner)


def session(svc, partner, host=membersite.HOST_CLAIM) -> str:
    claims = {"kind": "session", "partner": partner, "sid": membersite.new_session_id()}
    if host:
        claims["host"] = host
    return mypass._sign(svc, claims, 3600)


def own_signer(svc, monkeypatch):
    """The belfry of a default install: admins are the register's (stewards.own)."""
    monkeypatch.setattr(svc.settings, "signer", "belfry")
    console._admins["at"] = 0.0


def _mailed_code() -> str:
    return re.search(r"\b(\d{6})\b", json.dumps(mailer.SENT[-1], default=str)).group(1)


def _sign_in(client, origin, email="mia@example.org"):
    """The whole sign-in of ORIGIN's own page in CLIENT: the answer of its code step."""
    body = _flow(client.get("/me/login").text)
    r = client.post("/me/login/send", json={**body, "email": email}, headers={"Origin": origin})
    assert r.status_code == 200, r.text
    return client.post(
        "/me/login/verify", json={**body, "code": _mailed_code()}, headers={"Origin": origin}
    )


def signed_in(hosts, svc, partner):
    c = hosts(MEMBERS)
    c.cookies.set(mypass.SESSION_COOKIE, session(svc, partner))
    return c


def with_key(hosts, key: PrivateKey, url: str, method: str = "GET", **over):
    """A client on the members' host that signs each request with KEY (NIP-98), no session."""
    c = hosts(MEMBERS)
    c.headers["authorization"] = nip98(key, url, method, **over)
    return c


def put(svc, files: dict[str, str | bytes], scope=None):
    data = {p: (c.encode() if isinstance(c, str) else c) for p, c in files.items()}
    return membersite.publish(svc.settings, data, scope)


def zipped(files: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()


# ── the setting ─────────────────────────────────────────────────────────────────────────────
def test_the_setting_comes_as_text_and_only_for_a_belfry_with_its_own_sign_in(monkeypatch):
    from belfry_onboarding.settings import Settings

    monkeypatch.setenv("MEMBERS_URL", " https://members.belfry.test/ ")
    monkeypatch.setenv("MEMBERS_SITE_DIR", "/belfry-members-site")
    monkeypatch.setenv("PASS_SIGNIN", "belfry")
    monkeypatch.setenv("HOOK_TOKEN", "x")
    s = Settings(_env_file=None)
    assert s.members_url == "https://members.belfry.test/" and membersite.home(s) == MEMBERS
    assert str(membersite.folder(s)) == "/belfry-members-site"
    monkeypatch.setenv("PASS_SIGNIN", "authentik")  # Authentik's sign-in is not this host's
    assert membersite.home(Settings(_env_file=None)) == ""
    monkeypatch.setenv("PASS_SIGNIN", "belfry")
    for off in ("", "  ", "members.belfry.test", "ftp://members.belfry.test", "https://a@b"):
        monkeypatch.setenv("MEMBERS_URL", off)
        assert membersite.home(Settings(_env_file=None)) == "", off
    monkeypatch.delenv("MEMBERS_URL")
    monkeypatch.setenv("MEMBERS_SITE_DIR", "")
    s = Settings(_env_file=None)
    assert membersite.home(s) == "" and membersite.folder(s) is None


def test_off_when_the_setting_is_empty(rsvc, hosts):
    rsvc.settings.members_url = ""
    partner, key = member(rsvc)
    put(rsvc, {"/index.md": "# Handbook\n\nSecret."})
    c = hosts(MEMBERS)
    c.cookies.set(mypass.SESSION_COOKIE, session(rsvc, partner))
    r = c.get("/")
    assert r.status_code == 404 and "Secret." not in r.text and "Handbook" not in r.text
    assert "members" not in hosts(PASS).get("/.well-known/belfry.json").json()
    # the API is not there either
    body = json.dumps({"zip": base64.b64encode(zipped({"index.md": "x"})).decode()}).encode()
    r = hosts(PASS).post(membersite.API, content=body)
    assert r.status_code == 404 and r.json()["error"] == "not_found"


def test_belfry_json_names_the_host_and_its_skill(rsvc, hosts):
    doc = hosts(PASS).get("/.well-known/belfry.json").json()
    assert doc["members"] == MEMBERS
    assert doc["skills"]["members_site"] == f"{CONSOLE}/skills/members-site.md"
    skill = hosts(CONSOLE).get("/skills/members-site.md")
    assert skill.status_code == 200 and "members-site/publish" in skill.text
    from belfry_onboarding import domainrules, passkeys, remoteapps

    assert "members.new.test" in domainrules.primary_hosts("new.test")
    assert "members.belfry.test" in remoteapps.own_hosts(rsvc.settings).api
    # never a place a passkey is used from: the host serves scripts an admin published
    assert MEMBERS not in passkeys.origins(rsvc) and BOX in passkeys.origins(rsvc)


# ── signed out ──────────────────────────────────────────────────────────────────────────────
def test_signed_out_every_path_is_the_sign_in_page_and_nothing_else(rsvc, hosts):
    put(rsvc, {"/index.md": "# Handbook\n\nSecret.", "/a/b.html": "<p>Secret.</p>"})
    c = hosts(MEMBERS)
    for path in (
        "/",
        "/a/b.html",
        "/index.md",
        "/nothing-here",
        "/docs",
        "/openapi.json",
        "/steward",
        "/hooks/stripe",
        "/admin/reconcile",
        "/internal/mail/data",
        "/.well-known/belfry.json",
        "/console",
        "/health",
        "/a/../../etc/passwd",
        "/%2e%2e/x",
        "/x?to=https://evil.example/&name=<b>Zed</b>",
    ):
        r = c.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/me/login", path
        assert "Secret" not in r.text and "Zed" not in r.text
        assert r.headers["cache-control"] == "private, no-store"
    # the names kept for the service answer nothing at all here
    for path in ("/api/me", "/api/v1/me", "/api/products", "/me", "/me/console", "/API/x"):
        assert c.get(path).status_code == 404, path
    assert c.head("/a/b.html").status_code == 303
    assert c.post("/a/b.html").status_code == 404
    assert c.post("/api/session", json={}).status_code == 404
    assert c.post(membersite.API, content=b"{}").status_code == 404
    page = c.get("/me/login")
    assert page.status_code == 200
    assert "Sign in to The Orchard" in page.text
    assert "This part of the website is for members." in page.text
    assert "Secret" not in page.text
    # the look of the page is served, nothing more
    assert c.get("/theme/belfry/theme.css").status_code == 200
    assert c.get("/static/busy.js").status_code == 200
    # the other hosts' sign-in pages do not carry the line
    assert "for members." not in hosts(BOX).get("/me/login").text


def test_the_path_asked_for_is_kept_only_as_a_plain_path(rsvc, hosts):
    from belfry_onboarding import passlogin

    c = hosts(MEMBERS)
    r = c.get("/handbook/rules")
    assert f'{passlogin.NEXT}="/handbook/rules"' in r.headers["set-cookie"]
    for path in ("/", "/x?next=//evil.example", "/me/console"):
        c = hosts(MEMBERS)
        r = c.get(path)
        kept = c.cookies.get(passlogin.NEXT)
        assert kept in (None, "", '"/x"'), path
    assert membersite._plain_path("/a/b.md") and membersite._plain_path("/a/")
    for bad in ("//evil.example", "/a//b", "/.env", "/a/../b", "/a?b", "https://x", "/me/login"):
        assert not membersite._plain_path(bad), bad


def _flow(page: str) -> dict:
    return {
        "flow": re.search(r'data-flow="([^"]+)"', page).group(1),
        "csrf": re.search(r'data-csrf="([^"]+)"', page).group(1),
    }


def test_signing_in_makes_a_session_of_this_host_only(rsvc, hosts, monkeypatch):
    partner, key = member(rsvc)
    put(rsvc, {"/index.md": "# Handbook\n\nSecret.", "/handbook/rules.md": "# Rules\n\nBe kind."})
    c = hosts(MEMBERS)
    assert c.get("/handbook/rules").headers["location"] == "/me/login"
    body = _flow(c.get("/me/login").text)
    # the steps are this host's own: not another origin's
    r = c.post(
        "/me/login/send", json={**body, "email": "mia@example.org"}, headers={"Origin": PASS}
    )
    assert r.status_code == 403
    r = c.post(
        "/me/login/send", json={**body, "email": "mia@example.org"}, headers={"Origin": MEMBERS}
    )
    assert r.status_code == 200
    r = c.post(
        "/me/login/verify", json={**body, "code": _mailed_code()}, headers={"Origin": MEMBERS}
    )
    assert r.json() == {"next": "in", "to": "/handbook/rules"}  # back where they were going
    cookie = r.cookies.get(mypass.SESSION_COOKIE)
    claims = mypass._verify(rsvc, cookie, "session")
    assert claims["partner"] == partner and claims["host"] == membersite.HOST_CLAIM
    page = c.get("/handbook/rules")
    assert page.status_code == 200 and "Be kind." in page.text
    # …and it is no session anywhere else
    other = hosts(PASS)
    other.cookies.set(mypass.SESSION_COOKIE, cookie)
    assert other.get("/me").headers["location"] == "/me/login"
    r = other.get("/me/console", params={"to": "/members"})
    assert r.status_code == 302 and r.headers["location"].startswith(f"{CONSOLE}/login")
    box = hosts(BOX)
    box.cookies.set(mypass.SESSION_COOKIE, cookie)
    assert box.get("/me/console").status_code == 404
    # signing out ends it here, and on the server: the cookie itself is worth nothing after
    r = c.post("/me/logout", headers={"Origin": MEMBERS})
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert c.get("/").headers["location"] == "/me/login"
    thief = hosts(MEMBERS)
    thief.cookies.set(mypass.SESSION_COOKIE, cookie)
    assert thief.get("/handbook/rules").headers["location"] == "/me/login"
    membersite.forget()  # a restart of the service: still signed out (kept in the folder)
    assert thief.get("/handbook/rules").status_code == 303
    # a session of this host with no id (none is made so) is none
    old = hosts(MEMBERS)
    claims = {"kind": "session", "partner": partner, "host": membersite.HOST_CLAIM}
    old.cookies.set(mypass.SESSION_COOKIE, mypass._sign(rsvc, claims, 3600))
    assert old.get("/").status_code == 303


def test_a_session_of_another_host_is_none_here(rsvc, hosts):
    partner, key = member(rsvc)
    put(rsvc, {"/index.md": "# Handbook\n\nSecret."})
    for host in (None, "dropbox", "pass", "Members"):
        c = hosts(MEMBERS)
        c.cookies.set(mypass.SESSION_COOKIE, session(rsvc, partner, host))
        r = c.get("/")
        assert r.status_code == 303 and "Secret" not in r.text, host
    # the console's own session cookie is not one either
    c = hosts(MEMBERS)
    c.cookies.set(console.COOKIE, mypass._sign(rsvc, console.session_claims(rsvc, partner), 3600))
    assert c.get("/").status_code == 303
    # a forged or expired one neither
    c = hosts(MEMBERS)
    c.cookies.set(mypass.SESSION_COOKIE, session(rsvc, partner)[:-3] + "abc")
    assert c.get("/").status_code == 303
    assert signed_in(hosts, rsvc, partner).get("/").status_code == 200


def test_someone_whose_passes_have_ended_still_signs_in_here(rsvc, hosts):
    """The real code step: a former member gets a code on this host (and on no other)."""
    partner, key = member(rsvc, state="expired")
    put(rsvc, {"/index.md": "# Handbook\n\nWelcome back."})
    assert apps.signin_member(rsvc, "mia@example.org") is None
    found = membersite.signin_member(rsvc, "MIA@example.org")
    assert found["partner"] == partner and found["pubkey"] == key
    # nobody accepted this one: no code for them
    outsider, _ = person(rsvc, "Otto", "otto@example.org")
    give(rsvc, outsider, _key(), "expired", tier="guest", guest_channel="hello", guest_inviter="")
    assert membersite.signin_member(rsvc, "otto@example.org") is None
    assert membersite.signin_member(rsvc, "nobody@example.org") is None
    assert membersite.signin_member(rsvc, "%@example.org") is None

    c = hosts(MEMBERS)
    body = _flow(c.get("/me/login").text)
    origin = {"Origin": MEMBERS}
    n = len(mailer.SENT)
    r = c.post("/me/login/send", json={**body, "email": "otto@example.org"}, headers=origin)
    assert r.status_code == 200 and len(mailer.SENT) == n  # the same answer; no code
    r = c.post("/me/login/send", json={**body, "email": "mia@example.org"}, headers=origin)
    assert r.status_code == 200, r.text
    assert len(mailer.SENT) == n + 1
    code = re.search(r"\b(\d{6})\b", json.dumps(mailer.SENT[-1], default=str)).group(1)
    r = c.post("/me/login/verify", json={**body, "code": code}, headers=origin)
    assert r.status_code == 200 and r.json()["next"] == "in", r.text
    assert "Welcome back." in c.get("/").text
    # the pass page's sign-in still does not know them
    p = hosts(CONSOLE)
    body = _flow(p.get("/me/login").text)
    r = p.post(
        "/me/login/send", json={**body, "email": "mia@example.org"}, headers={"Origin": CONSOLE}
    )
    assert r.status_code == 404


# ── who gets in ─────────────────────────────────────────────────────────────────────────────
def test_members_of_every_kind_get_in(rsvc):
    for tier in ("member", "steward", "agent", "week"):
        partner, key = person(rsvc, "P", f"{tier}@example.org")
        give(rsvc, partner, key, tier=tier)
        assert enters(rsvc, partner), tier
    # ever: a membership that ended still counts
    assert enters(rsvc, member(rsvc, email="a@example.org", state="expired")[0])
    # a guest who became a member: the closed guest pass and the membership both say yes
    partner, key = person(rsvc, "Zoe", "zoe@example.org")
    give(rsvc, partner, key, "revoked", tier="guest", revoke_reason="became a member")
    give(rsvc, partner, key, tier="member")
    assert enters(rsvc, partner)


def test_an_admin_gets_in_whatever_their_pass(rsvc, monkeypatch):
    own_signer(rsvc, monkeypatch)
    partner, key = person(rsvc, "Ada", "ada@example.org", belfry_steward=True)
    assert enters(rsvc, partner) and membersite.is_admin(rsvc, partner)
    plain, _ = person(rsvc, "Bo", "bo@example.org")
    assert not enters(rsvc, plain) and not membersite.is_admin(rsvc, plain)


def test_a_guest_invited_by_someone_who_may_enter_gets_in(rsvc):
    host, host_key = member(rsvc)
    g, g_key = guest(rsvc, inviter=host_key)
    assert enters(rsvc, g)
    # …and still once the guest's time is over
    g2, _ = guest(rsvc, inviter=host_key, state="expired", email="g2@example.org")
    assert enters(rsvc, g2)
    # invited by a guest who was invited by a member: the chain holds
    g3, _ = guest(rsvc, inviter=g_key, email="g3@example.org")
    assert enters(rsvc, g3)
    # a member's agent, and an agent invited as a guest
    agent, agent_key = person(rsvc, "Bot", "")
    give(rsvc, agent, agent_key, tier="agent", agent_owner=host)
    assert enters(rsvc, agent)
    ga, ga_key = person(rsvc, "Bot2", "")
    give(rsvc, ga, ga_key, tier="guest", guest_agent=True, guest_inviter=host_key)
    assert enters(rsvc, ga)


def test_a_guest_a_host_accepted_gets_in(rsvc):
    host, host_key = member(rsvc)
    g, g_key = guest(rsvc, inviter="", guest_event=True)
    assert not enters(rsvc, g)  # a ticket alone: nobody accepted them
    st = events.store(rsvc)
    now = int(time.time())

    def application(state, by):
        st._db.execute("DELETE FROM applications")
        st._db.execute(
            "INSERT INTO applications (id, d, pubkey, ticket, state, created, updated, decided_by,"
            " decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("a1", "abc123", g_key, "abc123:t1", state, now, now, by, now),
        )
        st._db.commit()

    for state in ("approved", "paid", "in"):
        application(state, host_key)
        assert enters(rsvc, g), state
    for state in ("pending", "declined", "withdrawn"):
        application(state, host_key)
        assert not enters(rsvc, g), state
    application("approved", None)  # nobody named: nobody accepted
    assert not enters(rsvc, g)
    application("approved", _key())  # a host who is nobody here
    assert not enters(rsvc, g)


def test_who_is_kept_out(rsvc):
    host, host_key = member(rsvc)
    assert not membersite.may_enter(rsvc, None) and not membersite.may_enter(rsvc, 99999)
    # no pass at all: an applicant to the belfry, a contact from a form
    assert not enters(rsvc, person(rsvc, "No", "no@example.org")[0])
    # a website visitor who opened a thread or a request: a guest nobody invited
    assert not enters(rsvc, guest(rsvc, inviter="", email="w@example.org")[0])
    # a ticket taken or bought, a pass given away: an event's guest with no host's yes
    assert not enters(rsvc, guest(rsvc, inviter="", guest_event=True, email="t@example.org")[0])
    # not accepted yet: a pending pass of any kind
    assert not enters(rsvc, member(rsvc, email="p@example.org", state="pending")[0])
    assert not enters(
        rsvc, guest(rsvc, inviter=host_key, state="pending", email="q@example.org")[0]
    )
    # an applicant to an event the hosts declined
    assert not enters(
        rsvc, guest(rsvc, inviter="", guest_event=True, state="revoked", email="d@example.org")[0]
    )
    # invited by a key nobody holds, by someone who may not enter, or by themselves
    assert not enters(rsvc, guest(rsvc, inviter=_key(), email="x@example.org")[0])
    w, w_key = guest(rsvc, inviter="", email="w2@example.org")
    assert not enters(rsvc, guest(rsvc, inviter=w_key, email="y@example.org")[0])
    me, my_key = person(rsvc, "Self", "self@example.org")
    give(rsvc, me, my_key, tier="guest", guest_inviter=my_key)
    assert not enters(rsvc, me)
    # two guests who "invited" each other
    a, a_key = person(rsvc, "A", "aa@example.org")
    b, b_key = person(rsvc, "B", "bb@example.org")
    give(rsvc, a, a_key, tier="guest", guest_inviter=b_key)
    give(rsvc, b, b_key, tier="guest", guest_inviter=a_key)
    assert not enters(rsvc, a) and not enters(rsvc, b)
    # a membership closed for money, or for a reason nobody wrote down
    for reason in ("refund", "chargeback", "credit note", ""):
        p, k = person(rsvc, "R", f"r{len(reason)}@example.org")
        give(rsvc, p, k, "revoked", tier="member", revoke_reason=reason)
        assert not enters(rsvc, p), reason


def test_someone_taken_out_no_longer_gets_in(rsvc, monkeypatch):
    host, host_key = member(rsvc)
    for i, reason in enumerate(sorted(membersite.REMOVED)):
        p, k = person(rsvc, "Out", f"out{i}@example.org")
        give(rsvc, p, k, "expired", tier="member")  # what they held before counts no more
        give(rsvc, p, k, "revoked", tier="member", revoke_reason=reason)
        assert not enters(rsvc, p), reason
        give(rsvc, p, k, "expired", tier="guest", guest_inviter=host_key)
        assert not enters(rsvc, p), reason
        give(rsvc, p, k, "active", tier="member")  # let in again: they are back
        assert enters(rsvc, p), reason
    # the console's own removal
    p, k = member(rsvc, email="gone@example.org")
    assert enters(rsvc, p)

    def close(svc, pass_id, reason):  # core.revoke_pass, without the signer and the relays
        svc.odoo.write("belfry.pass", [pass_id], {"state": "revoked", "revoke_reason": reason})

    monkeypatch.setattr(core, "revoke_pass", close)
    console.remove_member(rsvc, p)
    assert not enters(rsvc, p)
    # a membership that simply ended is not a removal
    for i, reason in enumerate(sorted(membersite.ENDED_QUIETLY)):
        p, k = person(rsvc, "Was", f"was{i}@example.org")
        give(rsvc, p, k, "revoked", tier="member", revoke_reason=reason)
        assert enters(rsvc, p), reason


def test_the_answer_is_kept_for_a_moment_and_a_broken_register_lets_nobody_in(rsvc, monkeypatch):
    p, k = member(rsvc)
    assert membersite.may_enter(rsvc, p)
    calls = []
    monkeypatch.setattr(membersite, "_enters", lambda *a: calls.append(1) or True)
    assert membersite.may_enter(rsvc, p) and calls == []
    membersite.forget()

    def broken(*a):
        raise RuntimeError("down")

    monkeypatch.setattr(membersite, "_enters", broken)
    assert not membersite.may_enter(rsvc, p)


def test_signed_in_but_no_member_sees_one_fixed_page(rsvc, hosts):
    put(rsvc, {"/index.md": "# Handbook\n\nSecret.", "/a.css": "body{}"})
    w, _ = guest(rsvc, inviter="")
    c = signed_in(hosts, rsvc, w)
    for path in ("/", "/a.css", "/index.md", "/nothing", "/<b>x</b>"):
        r = c.get(path)
        assert r.status_code == 403, path
        assert "This part is for members of The Orchard." in r.text
        assert 'href="https://chat.belfry.test/apply"' in r.text
        assert "Secret" not in r.text and "body{}" not in r.text and "<b>x</b>" not in r.text
        assert r.headers["x-robots-tag"] == "noindex"


# ── a key instead of a browser session (NIP-98) ────────────────────────────────────────────
def test_a_member_reads_with_a_key_and_no_session(rsvc, hosts):
    put(rsvc, {"/rules.md": "# Rules\n\nBe kind."})
    key = PrivateKey()
    partner, pub = person(rsvc, "Ana", "ana@example.org", key=key.public_key_xonly.format().hex())
    give(rsvc, partner, pub, tier="member")
    r = with_key(hosts, key, MEMBERS + "/rules.md").get("/rules.md")
    assert r.status_code == 200 and "Be kind." in r.text
    assert "set-cookie" not in r.headers  # the key is no session


def test_a_key_reads_the_front_page(rsvc, hosts):
    put(rsvc, {"/index.md": "The front page."})
    key = PrivateKey()
    partner, pub = person(rsvc, "Ana", "ana@example.org", key=key.public_key_xonly.format().hex())
    give(rsvc, partner, pub, tier="member")
    # the front page is both "/" and the host's own address
    assert "The front page." in with_key(hosts, key, MEMBERS + "/").get("/").text
    assert "The front page." in with_key(hosts, key, MEMBERS).get("/").text


def test_a_members_agent_reads_with_its_own_key(rsvc, hosts):
    put(rsvc, {"/rules.md": "Agents read too."})
    member(rsvc)  # a member exists to have accepted it
    key = PrivateKey()
    partner, pub = person(rsvc, "Aria", "aria@example.org", key=key.public_key_xonly.format().hex())
    give(rsvc, partner, pub, tier="agent")
    r = with_key(hosts, key, MEMBERS + "/rules.md").get("/rules.md")
    assert r.status_code == 200 and "Agents read too." in r.text


def test_an_agent_reads_no_more_once_its_member_left(rsvc, hosts):
    put(rsvc, {"/rules.md": "Be kind."})
    owner, _ = member(rsvc)
    key = PrivateKey()
    pub = key.public_key_xonly.format().hex()
    partner, _ = person(rsvc, "Aria", None, key=pub)
    give(rsvc, partner, pub, tier="agent", agent_owner=owner)
    url = MEMBERS + "/rules.md"
    assert with_key(hosts, key, url).get("/rules.md").status_code == 200
    passes = rsvc.odoo.search_read(
        "belfry.pass", [["partner_id", "=", owner]], ["partner_id", "tier", "keycast_pubkey"]
    )
    rsvc.odoo.write("belfry.pass", [passes[0]["id"]], {"state": "revoked"})
    agents.closed(rsvc, passes[0])
    membersite.forget()
    assert membersite.partner_of_key(rsvc, pub) == 0
    r = with_key(hosts, key, url).get("/rules.md")
    assert r.status_code == 403 and "Be kind." not in r.text


@pytest.mark.parametrize("state", ["expired", "revoked"])
def test_an_agent_invited_as_a_guest_reads_while_its_pass_is_active(rsvc, hosts, state):
    put(rsvc, {"/rules.md": "Be kind."})
    _, inviter = member(rsvc)
    key = PrivateKey()
    pub = key.public_key_xonly.format().hex()
    partner, _ = person(rsvc, "Bot", None, key=pub)
    pid = give(rsvc, partner, pub, tier="guest", guest_inviter=inviter, guest_agent=True)
    url = MEMBERS + "/rules.md"
    assert with_key(hosts, key, url).get("/rules.md").status_code == 200
    rsvc.odoo.write("belfry.pass", [pid], {"state": state})
    membersite.forget()
    assert with_key(hosts, key, url).get("/rules.md").status_code == 403


def test_a_key_that_may_not_enter_gets_the_members_page_only(rsvc, hosts):
    put(rsvc, {"/secret.md": "SECRET"})
    r = with_key(hosts, PrivateKey(), MEMBERS + "/secret.md").get("/secret.md")
    assert r.status_code == 403 and "This part is for members of The Orchard." in r.text
    assert "SECRET" not in r.text


def test_the_key_of_a_closed_pass_reads_nothing(rsvc, hosts):
    """The person may still enter (another pass is active), but the key of the pass someone
    closed is not theirs to read with any more: a lost or replaced key opens nothing."""
    put(rsvc, {"/rules.md": "Be kind."})
    old = PrivateKey()
    partner, pub = person(rsvc, "Ana", "ana@example.org")
    give(rsvc, partner, pub, tier="member")
    give(
        rsvc,
        partner,
        old.public_key_xonly.format().hex(),
        "revoked",
        tier="member",
        revoke_reason="a key that was lost",
    )
    r = with_key(hosts, old, MEMBERS + "/rules.md").get("/rules.md")
    assert r.status_code == 403 and "Be kind." not in r.text


def test_a_key_authorization_must_name_this_page_and_method(rsvc, hosts):
    put(rsvc, {"/rules.md": "Be kind."})
    key = PrivateKey()
    assert with_key(hosts, key, MEMBERS + "/elsewhere").get("/rules.md").status_code == 401
    assert with_key(hosts, key, MEMBERS + "/rules.md", "POST").get("/rules.md").status_code == 401
    old = with_key(hosts, key, MEMBERS + "/rules.md", created_at=int(time.time()) - 3600).get(
        "/rules.md"
    )
    assert old.status_code == 401 and "Be kind." not in old.text
    # a signed-out browser still goes to the sign-in page, never a 401
    r = hosts(MEMBERS).get("/rules.md")
    assert r.status_code == 303 and r.headers["location"] == "/me/login"


# ── the pages ───────────────────────────────────────────────────────────────────────────────
def test_the_default_page(rsvc, hosts, monkeypatch):
    own_signer(rsvc, monkeypatch)
    p, _ = member(rsvc)
    r = signed_in(hosts, rsvc, p).get("/")
    assert r.status_code == 200
    assert "Members' pages" in r.text and "The Orchard" in r.text
    assert "Nothing has been published here yet." in r.text
    assert "How to publish" not in r.text  # a member is told nothing about publishing
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["x-robots-tag"] == "noindex"
    assert "script-src 'self';" in r.headers["content-security-policy"]
    assert "'unsafe-inline'" not in r.headers["content-security-policy"].split("style-src")[0]
    assert signed_in(hosts, rsvc, p).get("/anything").status_code == 404
    admin, _ = person(rsvc, "Ada", "ada@example.org", belfry_steward=True)
    r = signed_in(hosts, rsvc, admin).get("/")
    assert "How to publish" in r.text and "belfry members-site publish" in r.text
    assert f'href="{CONSOLE}/skills/members-site.md"' in r.text
    # no folder for the pages at all: the same default page
    rsvc.settings.members_site_dir = ""
    assert "Nothing has been published" in signed_in(hosts, rsvc, p).get("/").text


def test_markdown_is_rendered_in_the_belfrys_frame_and_files_are_served(rsvc, hosts):
    p, _ = member(rsvc)
    put(
        rsvc,
        {
            "/index.md": "# Handbook\n\nHello **members**. <script>alert(1)</script>\n\n- one\n- 2",
            "/rules.md": "# Rules\n\nBe kind.",
            "/guide/index.md": "# Guide\n\nStart here.",
            "/guide/map.png": b"\x89PNG\r\n\x1a\nxx",
            "/app/index.html": "<!doctype html><title>App</title><p>Plain HTML.</p>",
            "/app/site.css": "body{color:red}",
            "/app/app.js": "console.log(1)",
            "/doc.pdf": b"%PDF-1.4",
            "/notes.txt": "plain",
        },
    )
    c = signed_in(hosts, rsvc, p)
    r = c.get("/")
    assert r.status_code == 200 and "<title>Handbook</title>" in r.text
    assert "<strong>members</strong>" in r.text and "<li>one</li><li>2</li>" in r.text
    assert "<script>alert(1)</script>" not in r.text  # Markdown's text is escaped
    assert "The Orchard" in r.text and "/theme/" in r.text and "Sign out" in r.text  # the frame
    for path in ("/rules", "/rules.md"):
        r = c.get(path)
        assert r.status_code == 200 and "Be kind." in r.text and "<title>Rules</title>" in r.text
    assert "Start here." in c.get("/guide/").text
    r = c.get("/guide")
    assert r.status_code == 302 and r.headers["location"] == "/guide/"
    r = c.get("/app/")
    assert r.text.startswith("<!doctype html><title>App</title>")  # HTML as it was published
    assert r.headers["content-type"].startswith("text/html")
    assert c.get("/app/index.html").status_code == 200
    kinds = {
        "/app/site.css": "text/css",
        "/app/app.js": "text/javascript",
        "/guide/map.png": "image/png",
        "/doc.pdf": "application/pdf",
        "/notes.txt": "text/plain",
    }
    for path, kind in kinds.items():
        r = c.get(path)
        assert r.status_code == 200 and r.headers["content-type"].startswith(kind), path
        assert r.headers["cache-control"] == "private, no-store"
        assert r.headers["x-robots-tag"] == "noindex"
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert c.get("/doc.pdf").content == b"%PDF-1.4"
    r = c.get("/nothing")
    assert r.status_code == 404 and "There is no such page here." in r.text
    assert c.get("/me").status_code == 404 and c.get("/me/console").status_code == 404
    assert c.get("/api/products").status_code == 404


def test_traversal_and_dotfiles_are_refused(rsvc, hosts, tmp_path):
    p, _ = member(rsvc)
    put(rsvc, {"/index.md": "# Handbook", "/a/b.txt": "fine"})
    base = membersite.folder(rsvc.settings)
    (tmp_path / "outside.txt").write_text("OUTSIDE")
    (base / "secret.txt").write_text("PREVIOUS")  # next to current/, not in it
    cur = base / "current"
    (cur / ".env").write_text("HIDDEN")
    (cur / ".git").mkdir()
    (cur / ".git" / "config.txt").write_text("HIDDEN")
    (cur / "link.txt").symlink_to(tmp_path / "outside.txt")
    (cur / "up").symlink_to(tmp_path)
    (cur / "data.bin").write_bytes(b"HIDDEN")  # a kind of file the pages never serve
    c = signed_in(hosts, rsvc, p)
    assert c.get("/a/b.txt").text == "fine"
    for path in (
        "/.env",
        "/.git/config.txt",
        "/../secret.txt",
        "/a/../../secret.txt",
        "/%2e%2e/secret.txt",
        "/a/%2e%2e/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/a/..%5c..%5csecret.txt",
        "/link.txt",
        "/up/outside.txt",
        "/data.bin",
        "//etc/passwd",
        "/a/b.txt%00.md",
        "/published.json",
    ):
        r = c.get(path)
        assert r.status_code in (404, 302), path
        assert "HIDDEN" not in r.text and "OUTSIDE" not in r.text and "PREVIOUS" not in r.text, path
    for path in ("/.env", "/a/../b", "/a\\b", "/a/./b", "/" + "x" * 300):
        assert membersite.find(rsvc.settings, path)[0] == "none", path


# ── publishing ──────────────────────────────────────────────────────────────────────────────
def test_publish_replaces_and_keeps_the_version_before(rsvc):
    out = put(rsvc, {"/index.md": "one", "/old.md": "old"})
    assert out == {"files": 2, "added": 2, "changed": 0, "removed": 0, "paths": []}
    out = put(rsvc, {"/index.md": "two", "/new.md": "new"})
    assert out == {"files": 2, "added": 1, "changed": 1, "removed": 1, "paths": []}
    base = membersite.folder(rsvc.settings)
    assert (base / "current" / "index.md").read_text() == "two"
    assert not (base / "current" / "old.md").exists()
    assert (base / "previous" / "old.md").read_text() == "old"
    put(rsvc, {"/index.md": "three"})
    assert (base / "previous" / "index.md").read_text() == "two"  # one version back, no more
    assert not (base / "previous" / "old.md").exists()
    st = membersite.status(rsvc.settings)
    assert st["files"] == 1 and st["previous"] and st["url"] == MEMBERS and st["published_at"]


def test_a_scoped_publish_changes_only_that_folder(rsvc):
    put(rsvc, {"/index.md": "home", "/handbook/a.md": "a", "/handbook/b.md": "b", "/x/y.md": "y"})
    out = put(
        rsvc,
        {"/handbook/a.md": "A", "/handbook/c.md": "c", "/index.md": "ignored"},
        ["/handbook/"],
    )
    assert out == {"files": 4, "added": 1, "changed": 1, "removed": 1, "paths": ["/handbook/"]}
    cur = membersite.folder(rsvc.settings) / "current"
    assert (cur / "index.md").read_text() == "home" and (cur / "x" / "y.md").read_text() == "y"
    assert (cur / "handbook" / "a.md").read_text() == "A"
    assert (cur / "handbook" / "c.md").exists() and not (cur / "handbook" / "b.md").exists()
    put(rsvc, {"/index.md": "HOME"}, ["/index.md"])  # one file
    assert (cur / "index.md").read_text() == "HOME" and (cur / "handbook" / "a.md").exists()
    assert membersite.clean_scope(None) is None and membersite.clean_scope(["/"]) is None
    for bad in (["handbook/"], ["/a/../b/"], ["/.x/"], "/handbook/", ["/a"] * 11, ["/noext"]):
        with pytest.raises(membersite.PublishError) as e:
            membersite.clean_scope(bad)
        assert e.value.code == "invalid_paths"


def test_the_zip_is_checked(rsvc, monkeypatch):
    good = membersite.files_from_zip(
        zipped({"index.md": "# Hi", "a/b.html": "<p>", "./c.css": "x", "a/": ""})
    )
    assert sorted(good) == ["/a/b.html", "/c.css", "/index.md"]
    for name in (
        "../up.md",
        "a/../../up.md",
        "/abs.md",
        ".env",
        ".hidden/a.md",
        "a/.b.md",
        "a\\b.md",
        "a//b.md",
        "sp ace.md",
        "é.md",
        "me/login.html",
        "x" * 250 + ".md",
    ):
        with pytest.raises(membersite.PublishError) as e:
            membersite.files_from_zip(zipped({"index.md": "ok", name: "x"}))
        assert e.value.code == "invalid_path" and e.value.status == 422, name
    for name in ("run.sh", "a.exe", "data.json", "noext", "a.php", "a.md.bin"):
        with pytest.raises(membersite.PublishError) as e:
            membersite.files_from_zip(zipped({name: "x"}))
        assert e.value.code == "invalid_type", name
    for junk, code in ((b"not a zip", "invalid_zip"), (zipped({}), "empty")):
        with pytest.raises(membersite.PublishError) as e:
            membersite.files_from_zip(junk)
        assert e.value.code == code
    # a link is no file of the site
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo("link.md")
        info.external_attr = 0o120777 << 16
        z.writestr(info, "/etc/passwd")
    with pytest.raises(membersite.PublishError) as e:
        membersite.files_from_zip(buf.getvalue())
    assert e.value.code == "invalid_path"
    # too big, too many
    monkeypatch.setattr(membersite, "MAX_ZIP", 200)
    with pytest.raises(membersite.PublishError) as e:
        membersite.files_from_zip(b"x" * 201)
    assert e.value.code == "too_large" and e.value.status == 413
    monkeypatch.setattr(membersite, "MAX_ZIP", 10**7)
    monkeypatch.setattr(membersite, "MAX_FILE", 100)
    with pytest.raises(membersite.PublishError) as e:  # small as a zip, big once unpacked
        membersite.files_from_zip(zipped({"index.md": "a" * 5000}))
    assert e.value.code == "too_large"
    monkeypatch.setattr(membersite, "MAX_FILES", 3)
    with pytest.raises(membersite.PublishError) as e:
        membersite.files_from_zip(zipped({f"p{i}.md": "x" for i in range(4)}))
    assert e.value.code == "too_many"
    # publish() checks the paths again itself, and needs a folder
    with pytest.raises(membersite.PublishError):
        membersite.publish(rsvc.settings, {"/../x.md": b"x"})
    with pytest.raises(membersite.PublishError):
        membersite.publish(rsvc.settings, {"/.env": b"x"})
    rsvc.settings.members_site_dir = ""
    with pytest.raises(membersite.PublishError) as e:
        membersite.publish(rsvc.settings, {"/index.md": b"x"})
    assert e.value.code == "no_storage"


def _admin(svc, monkeypatch) -> PrivateKey:
    key = PrivateKey()
    hexkey = key.public_key_xonly.format().hex()
    partner, _ = person(svc, "Ada", "ada@example.org", key=hexkey)
    give(svc, partner, hexkey, tier="member")
    monkeypatch.setattr(console, "admin_emails", lambda s: {"ada@example.org"})
    apps.forget()
    return key


def _publish(client, key, data, base=PASS, path=membersite.API):
    body = json.dumps(data).encode()
    auth = nip98(key, base + path, "POST", body)
    return client.post(
        path, content=body, headers={"Authorization": auth, "Content-Type": "application/json"}
    )


def _b64(files) -> str:
    return base64.b64encode(zipped(files)).decode()


def test_an_admin_publishes_over_the_api(rsvc, hosts, monkeypatch):
    key = _admin(rsvc, monkeypatch)
    api = hosts(PASS)
    r = _publish(api, key, {"zip": _b64({"index.md": "# Handbook\n\nFresh.", "a/b.md": "# B"})})
    assert r.status_code == 200, r.text
    assert r.json() == {
        "ok": True,
        "files": 2,
        "added": 2,
        "changed": 0,
        "removed": 0,
        "paths": [],
        "url": MEMBERS,
    }
    assert r.headers["cache-control"] == "no-store"
    p, _ = member(rsvc)
    assert "Fresh." in signed_in(hosts, rsvc, p).get("/").text
    # the same endpoint as the belfry's API, signed with its own address
    time.sleep(1.1)
    r = _publish(
        hosts(CONSOLE),
        key,
        {"zip": _b64({"handbook/x.md": "# X", "index.md": "no"}), "paths": ["/handbook/"]},
        base=CONSOLE,
        path="/api/v1/members-site/publish",
    )
    assert r.status_code == 200, r.text
    assert r.json()["files"] == 3 and r.json()["paths"] == ["/handbook/"]
    assert "Fresh." in signed_in(hosts, rsvc, p).get("/").text  # outside the scope: untouched
    assert signed_in(hosts, rsvc, p).get("/handbook/x").status_code == 200
    # a browser of the belfry's own pages may call it (CORS, also on a refusal)
    r = api.post(membersite.API, content=b"{}", headers={"Origin": "https://chat.belfry.test"})
    assert r.status_code == 401 and r.json()["error"] == "unauthorized"
    assert r.headers.get("access-control-allow-origin") == "https://chat.belfry.test"


def test_what_the_api_refuses(rsvc, hosts, monkeypatch):
    key = _admin(rsvc, monkeypatch)
    api = hosts(PASS)
    assert api.post(membersite.API, content=b"{}").status_code == 401

    def refused(data, status, code):
        time.sleep(1.1)  # the same signed request twice in a second is a replay
        r = _publish(api, key, data)
        assert (r.status_code, r.json()["error"]) == (status, code), r.text

    refused({}, 400, "invalid_json")
    refused({"zip": 5}, 400, "invalid_json")
    refused({"zip": "not base64 !!"}, 422, "invalid_zip")
    refused({"zip": base64.b64encode(b"nope").decode()}, 422, "invalid_zip")
    refused({"zip": _b64({"../x.md": "x"})}, 422, "invalid_path")
    refused({"zip": _b64({".env": "x"})}, 422, "invalid_path")
    refused({"zip": _b64({"a.exe": "x"})}, 422, "invalid_type")
    refused({"zip": _b64({"index.md": "x"}), "paths": ["handbook"]}, 422, "invalid_paths")
    refused({"zip": _b64({"index.md": "x"}), "client_id": "short"}, 422, "invalid")
    refused({"zip": "A" * (membersite.MAX_ZIP * 4 // 3 + 2000)}, 413, "too_large")
    assert not (membersite.folder(rsvc.settings) / "current").exists()  # nothing was written
    # a member who is no admin, a guest, a stranger
    for holder in (member(rsvc), guest(rsvc, inviter="")):
        k = PrivateKey()
        rsvc.odoo.write(
            "belfry.pass",
            [
                p["id"]
                for p in rsvc.odoo.search_read(
                    "belfry.pass", [["partner_id", "=", holder[0]]], ["id"]
                )
            ],
            {"keycast_pubkey": k.public_key_xonly.format().hex()},
        )
        r = _publish(api, k, {"zip": _b64({"index.md": "x"})})
        assert (r.status_code, r.json()["error"]) == (403, "not_admin")
    r = _publish(api, PrivateKey(), {"zip": _b64({"index.md": "x"})})
    assert (r.status_code, r.json()["error"]) == (403, "not_admin")
    assert not (membersite.folder(rsvc.settings) / "current").exists()


def test_a_repeated_publish_is_answered_once(rsvc, hosts, monkeypatch):
    key = _admin(rsvc, monkeypatch)
    api = hosts(PASS)
    data = {"zip": _b64({"index.md": "one"}), "client_id": "publish-0001"}
    first = _publish(api, key, data)
    assert first.status_code == 200, first.text
    put(rsvc, {"/index.md": "changed since"})
    time.sleep(1.1)
    again = _publish(api, key, data)
    assert again.status_code == 200 and again.json() == first.json()
    assert again.headers.get("x-belfry-replayed") == "1"
    cur = membersite.folder(rsvc.settings) / "current"
    assert (cur / "index.md").read_text() == "changed since"  # not published a second time


def test_the_servers_command(rsvc, capsys):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, content in {
            "./index.md": b"# Handbook",
            "./a/b.html": b"<p>",
            "./.git/config": b"x",  # left out, as the homepage's command does
            "./.DS_Store": b"x",
        }.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        link = tarfile.TarInfo("./evil.md")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    assert membersite.cli(rsvc.settings, "members-site-publish", buf.getvalue()) == 0
    assert "2 files" in capsys.readouterr().out
    cur = membersite.folder(rsvc.settings) / "current"
    assert sorted(p.name for p in cur.rglob("*") if p.is_file()) == ["b.html", "index.md"]
    assert membersite.cli(rsvc.settings, "members-site-status") == 0
    out = capsys.readouterr().out
    assert MEMBERS in out and "2 files" in out
    # a file the pages do not take stops the whole publish
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        info = tarfile.TarInfo("./run.sh")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    assert membersite.cli(rsvc.settings, "members-site-publish", buf.getvalue()) == 2
    assert "Not published" in capsys.readouterr().err
    assert membersite.cli(rsvc.settings, "members-site-publish", b"junk") == 2
    assert (cur / "index.md").exists()


# ── the review of 2026-12-21 ────────────────────────────────────────────────────────────────
def _started_here(hosts, email="mia@example.org"):
    """A sign-in started on the members' host, its code mailed: (flow cookie, flow, code)."""
    from belfry_onboarding import passlogin

    c = hosts(MEMBERS)
    body = _flow(c.get("/me/login").text)
    r = c.post("/me/login/send", json={**body, "email": email}, headers={"Origin": MEMBERS})
    assert r.status_code == 200, r.text
    return c.cookies.get(passlogin.COOKIE), body, _mailed_code()


@pytest.mark.parametrize("other", [CONSOLE, PASS, BOX])
def test_a_sign_in_started_here_is_finished_on_no_other_host(rsvc, hosts, other):
    """A former member gets a code on the members' pages only; the flow it belongs to is one
    of that host, and makes no session of the console, the pass or the drop boxes."""
    from belfry_onboarding import passlogin

    member(rsvc, state="expired")
    fid, body, code = _started_here(hosts)
    p = hosts(other)
    p.cookies.set(passlogin.COOKIE, fid)
    for step, more in (("verify", {"code": code}), ("send", {"email": "mia@example.org"})):
        r = p.post(f"/me/login/{step}", json={**body, **more}, headers={"Origin": other})
        assert r.status_code == 410, (step, r.text)
        assert mypass.SESSION_COOKIE not in r.cookies and console.COOKIE not in r.cookies
    r = p.post("/me/login/passkey/options", json=body, headers={"Origin": other})
    assert r.status_code == 410
    # the page of the other host does not take the flow up either: it makes its own
    if other != PASS:
        assert body["flow"] not in p.get("/me/login").text
    # …and the flow is still good where it was made
    c = hosts(MEMBERS)
    c.cookies.set(passlogin.COOKIE, fid)
    r = c.post("/me/login/verify", json={**body, "code": code}, headers={"Origin": MEMBERS})
    assert r.status_code == 200 and r.json()["next"] == "in"


def test_a_flow_of_another_host_is_none_here(rsvc, hosts):
    from belfry_onboarding import passlogin

    member(rsvc)
    p = hosts(CONSOLE)
    body = _flow(p.get("/me/login").text)
    r = p.post(
        "/me/login/send", json={**body, "email": "mia@example.org"}, headers={"Origin": CONSOLE}
    )
    assert r.status_code == 200
    c = hosts(MEMBERS)
    c.cookies.set(passlogin.COOKIE, p.cookies.get(passlogin.COOKIE))
    r = c.post(
        "/me/login/verify", json={**body, "code": _mailed_code()}, headers={"Origin": MEMBERS}
    )
    assert r.status_code == 410 and mypass.SESSION_COOKIE not in r.cookies
    # a flow made outside a request (no host) passes no step anywhere
    f = passlogin.new_flow()
    assert passlogin.flow_of(f["id"], "") is None
    assert passlogin.flow_of(f["id"], "https://belfry.belfry.test|belfry.belfry.test") is None


def test_the_sign_in_of_each_host_still_works_on_that_host(rsvc, hosts):
    from belfry_onboarding import passlogin

    partner, _ = member(rsvc)
    r = _sign_in(hosts(MEMBERS), MEMBERS)
    assert r.status_code == 200 and r.json()["next"] == "in"
    assert mypass._verify(rsvc, r.cookies[mypass.SESSION_COOKIE], "session")["host"] == "members"
    r = _sign_in(hosts(CONSOLE), CONSOLE)
    assert r.status_code == 200 and r.json()["next"] == "in" and console.COOKIE in r.cookies
    r = _sign_in(hosts(BOX), BOX)
    assert r.status_code == 200 and r.json()["next"] == "in"
    assert mypass._verify(rsvc, r.cookies[mypass.SESSION_COOKIE], "session")["host"] == "dropbox"
    p = hosts(PASS)
    p.cookies.set(passlogin.NEXT, "/steward/login")  # what still signs in on pass.<domain>
    r = _sign_in(p, PASS)
    assert r.status_code == 200 and r.json()["next"] == "in"
    claims = mypass._verify(rsvc, r.cookies[mypass.SESSION_COOKIE], "session")
    assert claims["partner"] == partner and "host" not in claims


@pytest.mark.parametrize("other", [CONSOLE, BOX])
def test_no_other_host_signs_in_someone_without_an_active_pass(rsvc, hosts, other):
    """The second guard: whatever a flow says, a sign-in that ends on another host than the
    members' pages is for who may sign in today, asked again at that moment."""
    partner, key = member(rsvc)
    c = hosts(other)
    body = _flow(c.get("/me/login").text)
    r = c.post(
        "/me/login/send", json={**body, "email": "mia@example.org"}, headers={"Origin": other}
    )
    assert r.status_code == 200
    code = _mailed_code()
    pid = rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", partner]], ["id"])[0]["id"]
    rsvc.odoo.write("belfry.pass", [pid], {"state": "expired"})  # the membership ended meanwhile
    apps.forget()
    r = c.post("/me/login/verify", json={**body, "code": code}, headers={"Origin": other})
    assert r.status_code == 409, r.text
    assert mypass.SESSION_COOKIE not in r.cookies and console.COOKIE not in r.cookies


SERVICE_PATHS = (
    "/",
    "/me/login",
    "/me",
    "/docs",
    "/openapi.json",
    "/redoc",
    "/steward",
    "/apps-home",
    "/blossom/auth",
    "/internal/mail/data",
    "/.well-known/belfry.json",
    "/api/products",
    "/health",
    "/static/busy.js",
    "/theme/belfry/theme.css",
)


def _nothing_answers(c):
    for path in SERVICE_PATHS:
        r = c.get(path)
        assert r.status_code == 404 and r.text == "Not found", path
    for path in ("/admin/reconcile", "/hooks/stripe", "/api/login/start", "/me/login/send"):
        r = c.post(path, json={"email": "mia@example.org"})
        assert r.status_code == 404 and r.text == "Not found", path


@pytest.mark.parametrize("why", ["empty", "authentik"])
def test_off_the_members_host_answers_nothing_at_all(rsvc, hosts, why):
    """The proxy serves members.<domain> whatever the settings say: with the feature off the
    name must not be one more door to the service's other routes."""
    if why == "empty":
        rsvc.settings.members_url = ""
    else:
        rsvc.settings.pass_signin = "authentik"
    _nothing_answers(hosts(MEMBERS))
    _nothing_answers(hosts("https://MEMBERS.belfry.test:443"))
    # through the proxy's shim of an older domain: the name asked for is what counts
    shim = hosts(PASS)
    shim.headers["X-Forwarded-Host"] = "members.belfry.test"
    assert shim.get("/docs").status_code == 404
    # the other hosts are untouched
    assert hosts(PASS).get("/.well-known/belfry.json").status_code == 200
    assert hosts("https://membersx.belfry.test").get("/health").status_code == 200


@pytest.mark.parametrize("why", ["empty", "authentik"])
def test_off_the_dropbox_host_answers_nothing_at_all(rsvc, hosts, why):
    """The same hole, the same door shut: dropbox.<domain> without the drop boxes' host."""
    if why == "empty":
        rsvc.settings.dropbox_url = ""
    else:
        rsvc.settings.pass_signin = "authentik"
    _nothing_answers(hosts(BOX))
    assert hosts(PASS).get("/.well-known/belfry.json").status_code == 200


def test_on_the_members_host_answers_only_its_own_paths(rsvc, hosts):
    p, _ = member(rsvc)
    put(rsvc, {"/index.md": "# Handbook"})
    for c in (hosts(MEMBERS), signed_in(hosts, rsvc, p)):
        for path in ("/api/products", "/api/v1/me", "/api", "/me", "/me/console", "/me/callback"):
            assert c.get(path).status_code == 404, path
        for path in ("/admin/reconcile", "/hooks/stripe", "/api/login/start", "/internal/x", "/"):
            assert c.post(path, json={}).status_code == 404, path
        for path in ("/docs", "/openapi.json", "/redoc", "/steward", "/apps-home", "/blossom/auth"):
            r = c.get(path)  # never the service's own answer: the sign-in, or "no such page"
            assert r.status_code in (303, 404), path
            assert "swagger" not in r.text.lower() and "openapi" not in r.text.lower(), path


def test_no_passkey_on_the_members_host(rsvc, hosts):
    from belfry_onboarding import passkeys

    member(rsvc)
    assert MEMBERS not in passkeys.origins(rsvc)
    c = hosts(MEMBERS)
    page = c.get("/me/login").text
    assert '<button type="button" class="btn ghost full" data-passkey' not in page
    assert "Sign in with a passkey" not in page
    assert "Sign in with a passkey" in hosts(BOX).get("/me/login").text  # the others offer one
    body = _flow(page)
    for step in ("options", "verify"):
        r = c.post(f"/me/login/passkey/{step}", json=body, headers={"Origin": MEMBERS})
        assert r.status_code == 404, step


def test_a_folder_redirect_never_names_another_host(rsvc, hosts):
    p, _ = member(rsvc)
    put(rsvc, {"/index.md": "# H", "/handbook/index.md": "# y", "/x/index.md": "# x"})
    for path in ("//handbook", "///handbook", "//x", "/\\x", "/a//b", "//handbook//", "handbook"):
        assert membersite.find(rsvc.settings, path) == ("none", None), path
    assert membersite.find(rsvc.settings, "/handbook") == ("folder", "/handbook/")
    c = signed_in(hosts, rsvc, p)
    for path in ("//x", "//handbook", "/%5Cx", "/handbook//", "/x//index.md"):
        r = c.get(MEMBERS + path)  # the path as it is: two slashes are not another host's name
        assert r.status_code == 404 and "location" not in r.headers, path
    assert c.get("/handbook").headers["location"] == "/handbook/"


def test_a_contact_with_an_admins_address_is_no_admin(rsvc, monkeypatch):
    own_signer(rsvc, monkeypatch)
    admin, _ = person(rsvc, "Ada", "ada@example.org", belfry_steward=True)
    twin, twin_key = person(rsvc, "Twin", "ada@example.org")
    give(rsvc, twin, twin_key, "pending", tier="guest", guest_channel="x", guest_inviter="")
    assert membersite.is_admin(rsvc, admin) and enters(rsvc, admin)
    assert not membersite.is_admin(rsvc, twin) and not enters(rsvc, twin)
    v, v_key = person(rsvc, "Val", "val@example.org")
    give(rsvc, v, v_key, tier="guest", guest_channel="x", guest_inviter=twin_key)
    assert not enters(rsvc, v)  # invited by the twin's key: by nobody who counts


def test_with_authentik_an_admin_is_a_member_in_the_stewards_group(rsvc, monkeypatch):
    """The console's own check there (console.viewer): an active membership and the group."""
    monkeypatch.setattr(rsvc.settings, "signer", "keycast")
    monkeypatch.setattr(console, "admin_emails", lambda s: {"ada@example.org"})
    ada, ada_key = person(rsvc, "Ada", "ada@example.org")
    assert not membersite.is_admin(rsvc, ada)  # the address alone is nothing
    give(rsvc, ada, ada_key, tier="member")
    assert membersite.is_admin(rsvc, ada)
    twin, twin_key = person(rsvc, "Twin", "ada@example.org")
    give(rsvc, twin, twin_key, tier="guest", guest_channel="x", guest_inviter="")
    assert not membersite.is_admin(rsvc, twin) and not enters(rsvc, twin)


def test_a_guest_stays_in_when_the_inviter_is_removed_later(rsvc):
    """The owner: a member is someone "that has ever been accepted / invited by someone else
    already a member". What happens to the inviter afterwards changes nothing for the guest."""
    m, m_key = member(rsvc)
    g, g_key = guest(rsvc, inviter=m_key, state="expired")
    g2, _ = guest(rsvc, inviter=g_key, email="g2@example.org")  # a guest of the guest
    host, host_key = member(rsvc, name="Hal", email="hal@example.org")
    a, a_key = person(rsvc, "Ann", "ann@example.org")
    give(rsvc, a, a_key, tier="guest", guest_event=True, guest_inviter="")
    st, now = events.store(rsvc), int(time.time())
    st._db.execute(
        "INSERT INTO applications (id, d, pubkey, ticket, state, created, updated, decided_by,"
        " decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("a1", "abc123", a_key, "abc123:t1", "approved", now, now, host_key, now),
    )
    st._db.commit()
    assert enters(rsvc, g) and enters(rsvc, g2) and enters(rsvc, a)
    for partner in (m, host):
        pid = rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", partner]], ["id"])[0]["id"]
        rsvc.odoo.write(
            "belfry.pass", [pid], {"state": "revoked", "revoke_reason": "removed by an admin"}
        )
    assert not enters(rsvc, m) and not enters(rsvc, host)  # out themselves
    assert enters(rsvc, g) and enters(rsvc, g2) and enters(rsvc, a)  # whom they brought in stay
    # the guest's OWN removal puts the guest out; their own guest stays
    pid = rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", g]], ["id"])[0]["id"]
    rsvc.odoo.write("belfry.pass", [pid], {"state": "revoked", "revoke_reason": "steward"})
    assert not enters(rsvc, g) and enters(rsvc, g2)
    # an inviter whose pass was closed for money never counted, before or after
    payer, payer_key = person(rsvc, "Pay", "pay@example.org")
    give(rsvc, payer, payer_key, "revoked", tier="member", revoke_reason="refunded")
    g3, _ = guest(rsvc, inviter=payer_key, email="g3@example.org")
    assert not enters(rsvc, g3)


def test_circles_and_long_chains_let_nobody_in(rsvc):
    a, a_key = person(rsvc, "A", "a@example.org")
    b, b_key = person(rsvc, "B", "b@example.org")
    give(rsvc, a, a_key, tier="guest", guest_channel="x", guest_inviter=b_key)
    give(rsvc, b, b_key, tier="guest", guest_channel="x", guest_inviter=a_key)
    s, s_key = person(rsvc, "S", "s@example.org")
    give(rsvc, s, s_key, tier="guest", guest_channel="x", guest_inviter=s_key)
    assert not enters(rsvc, a) and not enters(rsvc, b) and not enters(rsvc, s)
    _, key = member(rsvc)
    last = None
    for i in range(membersite.DEPTH + 2):  # each invited by the one before
        last, key = guest(rsvc, inviter=key, email=f"chain{i}@example.org")
        assert enters(rsvc, last) == (i < membersite.DEPTH), i


def test_the_services_own_names_cannot_be_published(rsvc):
    for name in (
        "me/x.md",
        "static/x.js",
        "theme/own.css",
        "brand/logo.svg",
        "api/x.html",
        "API/x.md",
        "Static/a.css",
    ):
        with pytest.raises(membersite.PublishError) as e:
            membersite.clean_path(name)
        assert e.value.code == "invalid_path" and e.value.status == 422, name
        with pytest.raises(membersite.PublishError):
            put(rsvc, {"/" + name: "x"})
    assert membersite.clean_path("apiary/x.md") == "/apiary/x.md"
    assert membersite.clean_path("handbook/static/x.md") == "/handbook/static/x.md"


def test_a_file_where_a_folder_is_stops_the_publish(rsvc, hosts, monkeypatch):
    put(rsvc, {"/index.md": "home", "/a.md": "kept", "/b/c.md": "kept"})
    for files, scope in (
        ({"/a.md/x.md": "new"}, ["/a.md/"]),  # a kept file would have to be a folder
        ({"/b": "new"}, None),
        ({"/n.md": "one", "/n.md/x.md": "two"}, None),  # inside one publish
    ):
        files = {p: c.encode() for p, c in files.items()}
        if files.get("/b"):
            files = {"/b.md/x.md": b"", "/b.md": b"x"}
        with pytest.raises(membersite.PublishError) as e:
            membersite.publish(rsvc.settings, files, scope)
        assert (e.value.status, e.value.code) == (422, "path_clash")
    cur = membersite.folder(rsvc.settings) / "current"
    assert (cur / "a.md").read_text() == "kept"  # nothing changed
    # over the API: 422 and the fixed code, never a 500
    key = _admin(rsvc, monkeypatch)
    r = _publish(hosts(PASS), key, {"zip": _b64({"a.md/x.md": "new"}), "paths": ["/a.md/"]})
    assert r.status_code == 422 and r.json()["error"] == "path_clash"


def test_a_publish_switches_whole_versions_in_one_step(rsvc):
    import threading

    put(rsvc, {"/index.md": "one", "/only-one.md": "x"})
    base = membersite.folder(rsvc.settings)
    assert (base / "current").is_symlink()
    first = membersite._current(rsvc.settings)
    assert first.parent.name == membersite.VERSIONS and first.is_dir()
    # a reader who resolved the version before a publish keeps reading that whole version
    put(rsvc, {"/index.md": "two"})
    assert (first / "index.md").read_text() == "one" and (first / "only-one.md").exists()
    second = membersite._current(rsvc.settings)
    assert second != first and (second / "index.md").read_text() == "two"
    assert (base / "previous").resolve() == first
    put(rsvc, {"/index.md": "three"})
    assert not first.exists()  # one version back, no more
    assert sorted(p.name for p in (base / membersite.VERSIONS).iterdir()) == sorted(
        [second.name, membersite._current(rsvc.settings).name]
    )
    # a link that leads out of the versions is no content
    (base / "current").unlink()
    (base / "current").symlink_to(base)
    assert membersite._current(rsvc.settings) is None
    assert membersite.find(rsvc.settings, "/") == ("empty", None)
    (base / "current").unlink()
    put(rsvc, {"/index.md": "four"})

    # the lock is a file's: another process that holds it (the server's command) is waited for
    import fcntl

    done = []
    with open(base / ".lock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        t = threading.Thread(target=lambda: done.append(put(rsvc, {"/index.md": "five"})))
        t.start()
        t.join(0.4)
        assert t.is_alive() and not done
        assert (membersite._current(rsvc.settings) / "index.md").read_text() == "four"
        fcntl.flock(fh, fcntl.LOCK_UN)
    t.join(10)
    assert done and (membersite._current(rsvc.settings) / "index.md").read_text() == "five"


def test_a_folder_from_before_versions_is_taken_over(rsvc):
    base = membersite.folder(rsvc.settings)
    (base / "current").mkdir(parents=True)
    (base / "current" / "index.md").write_text("old")
    assert membersite.find(rsvc.settings, "/")[0] == "markdown"
    out = put(rsvc, {"/index.md": "new"})
    assert out["changed"] == 1 and (base / "current").is_symlink()
    assert (base / "previous" / "index.md").read_text() == "old"


def test_the_upload_is_refused_by_its_size_before_anything_else(rsvc, hosts, monkeypatch):
    monkeypatch.setattr(membersite, "MAX_BODY", 4096)  # the line, small enough for a test
    key = _admin(rsvc, monkeypatch)
    api = hosts(PASS)
    assert api.post(membersite.API, content=b"{}").status_code == 401  # who are you, usually
    big = b'{"zip": "' + b"A" * 8000 + b'"}'
    r = api.post(membersite.API, content=big)  # no signature at all: the size answers first
    assert r.status_code == 413 and r.json()["error"] == "too_large"
    r = _publish(api, key, {"zip": "A" * 8000})  # an admin's own: the same line
    assert r.status_code == 413

    def pieces():  # no Content-Length at all: the read itself stops at the line
        for _ in range(8):
            yield b"A" * 1000

    r = api.post(membersite.API, content=pieces())
    assert r.status_code == 413
    monkeypatch.setattr(membersite, "MAX_BODY", 1 << 20)
    r = _publish(api, key, {"zip": _b64({"index.md": "# ok"})})
    assert r.status_code == 200, r.text


def test_what_a_version_may_weigh(rsvc, monkeypatch):
    assert membersite.MAX_TOTAL == 60 * 1024 * 1024 and membersite.MAX_FILE == 25 * 1024 * 1024
    assert membersite.MAX_BODY < 28 * 1024 * 1024
    monkeypatch.setattr(membersite, "MAX_FILE", 1000)
    monkeypatch.setattr(membersite, "MAX_TOTAL", 2500)
    membersite.files_from_zip(zipped({"a.txt": "x" * 1000, "b.txt": "x" * 1000}))
    for files in ({"a.txt": "x" * 1001}, {f"{i}.txt": "x" * 900 for i in range(3)}):
        with pytest.raises(membersite.PublishError) as e:
            membersite.files_from_zip(zipped(files))
        assert (e.value.status, e.value.code) == (413, "too_large")

    def tarred(files):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for name, content in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
        return buf.getvalue()

    assert len(membersite.files_from_tar(tarred({"a.txt": b"x" * 1000}))) == 1
    for files in ({"a.txt": b"x" * 1001}, {f"{i}.txt": b"x" * 900 for i in range(3)}):
        with pytest.raises(membersite.PublishError) as e:
            membersite.files_from_tar(tarred(files))
        assert e.value.code == "too_large"
    # the server's command reads no more than a version may weigh
    monkeypatch.setattr(membersite, "MAX_TAR", 4096)
    assert membersite.cli(rsvc.settings, "members-site-publish", b"\0" * 4097) == 2


def test_the_command_reads_a_capped_archive(rsvc, monkeypatch, capsys):
    from belfry_onboarding import __main__ as main

    monkeypatch.setattr(membersite, "MAX_TAR", 2048)
    read = []

    class Stdin:
        class buffer:  # noqa: N801
            @staticmethod
            def read(n=-1):
                read.append(n)
                return b"\0" * 4096 if n < 0 else b"\0" * min(n, 4096)

    monkeypatch.setattr(main.sys, "stdin", Stdin)
    monkeypatch.setattr(main, "Settings", lambda: rsvc.settings)
    assert main.main(["members-site-publish"]) == 2
    assert read == [2049] and "Not published" in capsys.readouterr().err


def test_files_are_sent_in_pieces(rsvc, hosts):
    from starlette.responses import FileResponse

    p, _ = member(rsvc)
    put(rsvc, {"/index.md": "# H", "/big.pdf": b"%PDF" + b"x" * 300_000})
    kind, what = membersite.find(rsvc.settings, "/big.pdf")
    assert kind == "file" and isinstance(membersite._file(what), FileResponse)
    r = signed_in(hosts, rsvc, p).get("/big.pdf")
    assert r.status_code == 200 and len(r.content) == 300_004
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["content-security-policy"] == membersite.CSP


def test_markdown_links_and_published_words(rsvc, hosts):
    p, _ = member(rsvc)
    put(
        rsvc,
        {
            "/index.md": "# Open Source Village notes\n\n"
            "[rules](rules.md) [vendors](../tech/vendors) [part](#part) [top](/handbook/) "
            "[web](https://example.org/a?b=1) [js](javascript:alert(1)) [d](data:text/html,x) "
            "[mail](mailto:a@example.org) [other](//evil.example/x) [http](http://example.org/) "
            "[back](\\\\evil.example)\n\n"
            "Write {{name}} and {{domain}} as they are. The Open Source Village handbook.\n\n"
            "{{app_list}}\n\n| a | b |\n| - | - |\n| [cell](cell.md) | [no](javascript:x) |\n",
            "/rules.md": "# Rules",
        },
    )
    t = signed_in(hosts, rsvc, p).get("/").text
    for href in (
        "rules.md",
        "../tech/vendors",
        "#part",
        "/handbook/",
        "https://example.org/a?b=1",
        "cell.md",
    ):
        assert f'<a href="{href}">' in t, href
    for bad in (
        "javascript:",
        "data:text",
        "mailto:",
        "//evil.example",
        "http://example.org",
        "evil.example",
    ):
        assert f'href="{bad}' not in t and f'href="\\\\{bad}' not in t, bad
    assert t.count("<a href=") - t.count('<a href="/theme') >= 6
    assert "[js](javascript:alert(1))" in t  # shown as the text it is
    # published words are shown as written: no variables, no renaming of the first belfry
    assert "Write {{name}} and {{domain}} as they are." in t and "{{app_list}}" in t
    assert "The Open Source Village handbook." in t
    assert "<title>Open Source Village notes</title>" in t
    # the frame around them is still the belfry's own
    assert "The Orchard" in t and "Sign out" in t
    assert membersite.page_link("x" * 3000) is None and membersite.page_link("") is None
    # the theme pages keep their own rule
    from belfry_onboarding import pages

    title, body = pages.render("# T\n\nHi {{name}} [a](rel.md) [b](/x)", {"name": "Zed"})
    assert "Hi Zed" in body and '<a href="/x">' in body and "[a](rel.md)" in body


def test_pictures_of_the_pages_stay_on_this_host(rsvc, hosts):
    """The frame's logo is a file of the service on this host (theme.py), so no page here
    needs a picture from anywhere else."""
    from belfry_onboarding import theme

    assert theme.current().logo.startswith("/theme/")
    assert "img-src 'self' data:;" in membersite.CSP and "https:" not in membersite.CSP
    p, _ = member(rsvc)
    put(rsvc, {"/index.md": "# H", "/p.html": "<p>x</p>"})
    c = signed_in(hosts, rsvc, p)
    for path in ("/", "/p.html", "/nothing"):
        assert c.get(path).headers["content-security-policy"] == membersite.CSP, path


def test_the_send_step_says_the_same_to_everyone(rsvc, hosts):
    """Nothing tells an unknown address, somebody never accepted and a former member apart:
    the same status and the same words, and the code step counts tries the same way."""
    member(rsvc, state="expired")  # a former member: gets a code
    never, _ = person(rsvc, "Otto", "otto@example.org")
    give(rsvc, never, _key(), "expired", tier="guest", guest_channel="x", guest_inviter="")
    answers, wrong = {}, {}
    for email in ("mia@example.org", "otto@example.org", "nobody@example.org", "not an address"):
        c = hosts(MEMBERS)
        body = _flow(c.get("/me/login").text)
        n = len(mailer.SENT)
        r = c.post("/me/login/send", json={**body, "email": email}, headers={"Origin": MEMBERS})
        answers[email] = (r.status_code, sorted(r.json()), len(mailer.SENT) - n)
        assert r.json() == {"to": email}
        tries = []
        for _ in range(7):
            r = c.post(
                "/me/login/verify", json={**body, "code": "000000"}, headers={"Origin": MEMBERS}
            )
            tries.append((r.status_code, r.json()["message"]))
            assert mypass.SESSION_COOKIE not in r.cookies
        wrong[email] = tries
    assert answers["mia@example.org"] == (200, ["to"], 1)
    for email in ("otto@example.org", "nobody@example.org", "not an address"):
        assert answers[email] == (200, ["to"], 0), email
        assert wrong[email] == wrong["mia@example.org"], email
    assert wrong["mia@example.org"][0] == (422, "That code is not right (4 tries left).")
    assert wrong["mia@example.org"][-1] == (410, "That code expired. Send a new one.")
    # the code step with no send before it
    c = hosts(MEMBERS)
    body = _flow(c.get("/me/login").text)
    r = c.post("/me/login/verify", json={**body, "code": "000000"}, headers={"Origin": MEMBERS})
    assert r.status_code == 409


def test_the_code_is_mailed_behind_the_answer(rsvc, hosts, monkeypatch):
    """As the service runs: the answer does not wait for the lookup or the mail, and the code
    step waits for a send that is still on its way."""
    import threading

    monkeypatch.setattr(membersite, "SEND_IN_BACKGROUND", True)
    member(rsvc, state="expired")
    gate, real = threading.Event(), membersite.signin_member
    monkeypatch.setattr(membersite, "signin_member", lambda *a: gate.wait(10) and real(*a))
    c = hosts(MEMBERS)
    body = _flow(c.get("/me/login").text)
    n = len(mailer.SENT)
    r = c.post(
        "/me/login/send", json={**body, "email": "mia@example.org"}, headers={"Origin": MEMBERS}
    )
    assert r.status_code == 200 and r.json() == {"to": "mia@example.org"}
    assert len(mailer.SENT) == n  # answered before anything was looked up
    gate.set()
    r = c.post("/me/login/verify", json={**body, "code": "000000"}, headers={"Origin": MEMBERS})
    assert r.status_code == 422 and len(mailer.SENT) == n + 1
    r = c.post(
        "/me/login/verify", json={**body, "code": _mailed_code()}, headers={"Origin": MEMBERS}
    )
    assert r.status_code == 200 and r.json()["next"] == "in"
