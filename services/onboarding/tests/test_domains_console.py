"""The console page "Domains" (domainsconsole.py; boards console/domains-*): who sees it, the
forms without script, the messages by key, and that nothing from the address is shown."""

# ruff: noqa: F811
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import domainrules, domains, domainsconsole
from belfry_onboarding.app import create_app

from .fakes import flash_of
from .test_console import belfry, make_admin, member, sign_in  # noqa: F401 — fixtures
from .test_domains import V4, V6, dns

H = {"Origin": "https://belfry.belfry.test"}


@pytest.fixture
def town(belfry, tmp_path, monkeypatch, odoo, authentik):
    """belfry.test with a setup folder, a fake DNS, no network; Ada is an admin, Bob a member."""
    folder = tmp_path / "setup"
    folder.mkdir()
    belfry.settings.setup_dir = str(folder)
    belfry.settings.nip05_domain = "belfry.test"
    table = {"belfry.test": {V4, V6}}
    monkeypatch.setattr(domainrules, "RESOLVE", dns(table))
    live: dict[str, tuple[int, str]] = {}

    def fetch(name):
        return live.get(name, (0, ""))

    monkeypatch.setattr(domains, "FETCH", fetch)
    domains.forget()
    ada = member(odoo, "Ada", "ada@example.org")
    bob = member(odoo, "Bob")
    make_admin(authentik, "ada@example.org")
    with TestClient(create_app(belfry), base_url="https://belfry.belfry.test") as c:
        yield c, belfry, {"ada": ada, "bob": bob}, table, live, folder


def pending(folder):
    f = folder / "pending.env"
    return f.read_text() if f.exists() else ""


def works(live, name, to="belfry.test"):
    live[name] = (302, f"https://{to}/")
    domains.forget()


# ── who sees it ─────────────────────────────────────────────────────────────────────────────
PAGES = ["/domains", "/domains/add", "/domains/belfry.test", "/domains/belfry.test/check"]


def test_a_visitor_is_sent_to_sign_in(town):
    c, *_ = town
    for path in [*PAGES, "/domains/x.org/remove"]:
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login?to=/domains", path
    assert c.get("/domains/x.org/status").status_code == 403
    for path in ("/domains/add", "/domains/x.org/check", "/domains/x.org/remove"):
        r = c.post(path, data={"name": "x.org", "csrf": ""}, follow_redirects=False)
        assert r.status_code == 303 and "expired" in flash_of(r), path


def test_a_member_who_is_no_admin_is_refused(town):
    c, svc, who, table, _live, folder = town
    csrf = sign_in(c, svc, who["bob"])
    for path in [*PAGES, "/domains/x.org/remove"]:
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 403 and "Only the belfry's admins see this page." in r.text
        assert "Add a domain" not in r.text
    assert c.get("/domains/x.org/status").status_code == 403
    table["x.org"] = {V4}
    r = c.post("/domains/add", data={"name": "x.org", "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and "expired" in flash_of(r)
    assert pending(folder) == "" and domains.waiting(svc.settings) == {}


def test_the_list_for_an_admin(town):
    c, svc, who, _table, live, _folder = town
    sign_in(c, svc, who["ada"])
    svc.settings.redirect_domains = "belfry.com"
    works(live, "belfry.com")
    r = c.get("/domains")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    page = r.text
    assert "<h1>Domains</h1>" in page and domainsconsole.INTRO.replace("'", "&#x27;") not in page
    assert "The names people can reach this belfry at." in page
    assert 'href="/domains/belfry.test"' in page and '<span class="role pri">Primary</span>' in page
    assert "Links, members' addresses and e-mail use this name." in page
    assert (
        'href="/domains/belfry.com"' in page and '<span class="role red">Redirects</span>' in page
    )
    assert "Every page goes to belfry.test." in page
    assert page.count("Ready</span>") == 2
    assert page.count('href="/domains/add"') == 2  # top right, and at the bottom on a phone
    assert 'href="/setup"' in page.split('class="dz"')[1]  # the way back
    # the side menu keeps Setup lit, as the board does
    assert '<a href="/setup" aria-current="page">' in page


def test_setup_has_a_domains_row(town):
    c, svc, who, _table, _live, folder = town
    (folder / "status.json").write_text(json.dumps({"set": {}, "values": {}}))
    sign_in(c, svc, who["ada"])
    page = c.get("/setup").text
    row = page.split('<details id="domains">')[1].split("</details>")[0]
    assert "<strong>Domains</strong>" in row and "<b>belfry.test</b>" in row
    assert 'href="/domains"' in row and ">Manage</a>" in row
    assert page.index('<details id="homepage"') < page.index('<details id="domains">')
    assert page.index('<details id="domains">') < page.index('<details id="members">')
    svc.settings.redirect_domains = "belfry.com"
    assert "<b>belfry.test</b>, and belfry.com that redirects to it." in c.get("/setup").text
    svc.settings.redirect_domains = "belfry.com example.net"
    assert "<b>belfry.test</b>, and 2 others that redirect to it." in c.get("/setup").text


# ── adding ──────────────────────────────────────────────────────────────────────────────────
def test_the_add_form(town):
    c, svc, who, *_ = town
    csrf = sign_in(c, svc, who["ada"])
    page = c.get("/domains/add").text
    assert "<h1>Add a domain</h1>" in page
    assert "Buy the name first, at any registrar. We check it points here before adding it." in page
    assert "Without www or https://" in page and ">Check and add</button>" in page
    assert f'name="csrf" value="{csrf}"' in page
    assert 'name="role" value="redirect" checked' in page
    assert "Every page goes to belfry.test. Nothing else." in page
    # the later role is shown, greyed, and can't be picked; never called "Still answers"
    assert (
        'value="also" disabled' in page and 'Also answers <span class="later">LATER</span>' in page
    )
    assert "Still answers" not in page


def test_adding_a_domain_that_points_here_without_script(town):
    c, svc, who, table, live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    table.update({"belfry.com": {V4, V6}, "chat.belfry.com": {V4}})
    r = c.post(
        "/domains/add",
        data={"name": " https://WWW.Belfry.com/ ", "role": "redirect", "csrf": csrf},
        headers=H,
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/domains/belfry.com/check"
    assert "BELFRY_REDIRECT_DOMAINS='belfry.com'\n" in pending(folder)
    assert "BELFRY_BY='Ada'\n" in pending(folder)
    # asked, the server is applying it: the board's checking state
    page = c.get("/domains/belfry.com/check").text
    assert 'data-state="checking"' in page and "Checking belfry.com…" in page
    assert '<meta http-equiv="refresh" content="10">' in page  # without script it reloads
    assert c.get("/domains/belfry.com/status").json() == {"state": "checking"}
    assert "Checking…" in c.get("/domains").text
    r = c.get("/domains/belfry.com", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/belfry.com/check"
    # the host applied it; the certificate is not there yet
    svc.settings.redirect_domains = "belfry.com"
    page = c.get("/domains/belfry.com/check").text
    assert 'data-state="cert"' in page and "Making the certificate…" in page
    assert "belfry.com and *.belfry.com reach this belfry." in page
    assert "You can leave this page." in page
    assert c.get("/domains/belfry.com/status").json() == {"state": "cert"}
    # it answers
    works(live, "belfry.com")
    assert c.get("/domains/belfry.com/status").json() == {"state": "ready"}
    page = c.get("/domains/belfry.com/check").text
    assert 'data-state="ready"' in page and "Back to Domains" in page
    assert "opens belfry.test. Links people already have keep working." in page
    assert "http-equiv" not in page
    # and its own page
    page = c.get("/domains/belfry.com").text
    assert "Every page goes to belfry.test. Nothing else: no mail, no apps." in page
    assert "<small>belfry.com and *.belfry.com</small>" in page and "Renewed by itself" in page
    day = time.gmtime()
    assert f"{day.tm_mday} {time.strftime('%b', day)} by Ada" in page
    assert 'href="/domains/belfry.com/remove">Remove belfry.com</a>' in page


def test_a_domain_that_does_not_point_here_waits_with_its_records(town):
    c, svc, who, table, _live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    r = c.post("/domains/add", data={"name": "belfry.com", "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/belfry.com/check"
    assert pending(folder) == ""  # nothing is handed to the server
    assert list(domains.waiting(svc.settings)) == ["belfry.com"]
    page = c.get("/domains/belfry.com/check").text
    assert 'data-state="notyet"' in page
    assert "Doesn't point here yet" in page
    assert "set these four records, then come back" in page
    # the primary's real addresses, for the name and for every name under it; each with Copy
    for shown, value in (("belfry.com", V4), ("*.belfry.com", V4), ("belfry.com", V6)):
        assert f"<span>{shown}</span>" in page and f'data-copy="{value}"' in page
    assert page.count('class="cp" hidden') == 4 and "203.0.113.24" not in page
    assert "Last checked just now. We also check by ourselves every 10 minutes" in page
    assert ">Check again</button>" in page and ">Remove it</button>" in page
    assert "Doesn&#x27;t point here yet</span>" in c.get("/domains").text
    # Check again: still not
    r = c.post("/domains/belfry.com/check", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/belfry.com/check"
    assert pending(folder) == ""
    # one address family only: two records
    table["belfry.test"] = {V4}
    assert "set these two records" in c.get("/domains/belfry.com/check").text
    # the DNS is set: Check again adds it
    table["belfry.com"] = {V4}
    r = c.post("/domains/belfry.com/check", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    assert "BELFRY_REDIRECT_DOMAINS='belfry.com'\n" in pending(folder)
    assert domains.waiting(svc.settings) == {}
    assert 'data-state="checking"' in c.get("/domains/belfry.com/check").text


def test_a_waiting_domain_is_dropped_with_remove_it(town):
    c, svc, who, _table, _live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    c.post("/domains/add", data={"name": "belfry.com", "csrf": csrf})
    r = c.post("/domains/belfry.com/remove", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains"
    assert flash_of(r) == "The domain was removed."
    assert domains.waiting(svc.settings) == {} and pending(folder) == ""
    assert "belfry.com" not in c.get("/domains").text


@pytest.mark.parametrize(
    ("typed", "key"),
    [
        ("not a name", "format"),
        ("belfry.test", "primary"),
        ("chat.belfry.test", "under_primary"),
        ("chat.belfry.com", "overlap"),
        ("belfry.com", "exists"),
    ],
)
def test_names_that_are_refused_say_why_in_fixed_words(town, typed, key):
    c, svc, who, table, _live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    svc.settings.redirect_domains = "belfry.com"
    r = c.post("/domains/add", data={"name": typed, "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/add"  # nothing in the URL
    assert flash_of(r) == domainsconsole.MSG[key]
    page = c.get("/domains/add").text
    assert domainsconsole.MSG[key].replace("'", "&#x27;") in page
    assert typed not in page.split('class="dz"')[1] or typed == "belfry.test"
    assert domainsconsole.MSG[key].replace("'", "&#x27;") not in c.get("/domains/add").text  # once
    assert pending(folder) == "" and domains.waiting(svc.settings) == {}


def test_only_redirects_can_be_added(town):
    c, svc, who, table, _live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    table["belfry.com"] = {V4}
    r = c.post(
        "/domains/add",
        data={"name": "belfry.com", "role": "also", "csrf": csrf},
        follow_redirects=False,
    )
    assert flash_of(r) == domainsconsole.MSG["role"] and pending(folder) == ""


# ── csrf ────────────────────────────────────────────────────────────────────────────────────
def test_every_post_needs_the_sessions_csrf_and_its_own_origin(town):
    c, svc, who, table, live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    table["belfry.com"] = {V4}
    svc.settings.redirect_domains = "example.net"
    works(live, "example.net")
    for path, data in (
        ("/domains/add", {"name": "belfry.com"}),
        ("/domains/example.net/remove", {}),
        ("/domains/example.net/check", {}),
    ):
        for bad, headers in (
            ({"csrf": ""}, {}),
            ({"csrf": "wrong"}, {}),
            ({}, {}),
            ({"csrf": csrf}, {"Origin": "https://evil.example"}),
        ):
            r = c.post(path, data={**data, **bad}, headers=headers, follow_redirects=False)
            assert r.status_code == 303 and flash_of(r) == domainsconsole.MSG["expired"], path
    assert pending(folder) == "" and domains.waiting(svc.settings) == {}
    assert domainsconsole.MSG["expired"] in c.get("/domains").text


# ── removing ────────────────────────────────────────────────────────────────────────────────
def test_removing_asks_first_and_says_what_stops(town):
    c, svc, who, _table, live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    svc.settings.redirect_domains = "belfry.com"
    works(live, "belfry.com")
    page = c.get("/domains/belfry.com/remove").text
    assert "Remove belfry.com?</h2>" in page and 'role="dialog"' in page
    assert (
        "Links to belfry.com stop working. The name stays yours at your registrar; you can add "
        "it again later." in page
    )
    assert 'method="post" action="/domains/belfry.com/remove"' in page
    assert '<a class="bt" href="/domains/belfry.com">Cancel</a>' in page
    assert pending(folder) == ""  # asking changes nothing
    r = c.post("/domains/belfry.com/remove", data={"csrf": csrf}, headers=H, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains"
    assert flash_of(r) == "The domain was removed."
    assert "BELFRY_REDIRECT_DOMAINS=''\n" in pending(folder)
    page = c.get("/domains").text
    assert "The domain was removed." in page and "Being removed…" in page
    assert "The domain was removed." not in c.get("/domains").text  # shown once
    r = c.get("/domains/belfry.com", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains"


def test_the_primary_shows_its_states_and_is_never_removed(town):
    c, svc, who, _table, _live, folder = town
    csrf = sign_in(c, svc, who["ada"])
    page = c.get("/domains/belfry.test").text
    assert '<h1 class="hr">belfry.test<span class="role pri">Primary</span></h1>' in page
    assert (
        "Links, members' addresses (name@belfry.test), the From of e-mails, new sign-ins." in page
    )
    assert "The primary can't be removed. Make another domain the primary first." in page
    assert "Remove belfry.test" not in page and "/remove" not in page
    # what the belfry can't know is said so, never guessed: no mail check ran, no provider here
    assert "Not checked</span>" in page and "Not yet</span>" in page
    assert "Verified with your mail provider" not in page
    r = c.get("/domains/belfry.test/remove", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/belfry.test"
    r = c.post("/domains/belfry.test/remove", data={"csrf": csrf}, follow_redirects=False)
    assert flash_of(r) == domainsconsole.MSG["primary"] and pending(folder) == ""


def test_the_primarys_mail_rows_follow_what_is_known(town, monkeypatch):
    from belfry_onboarding import mailcheck

    c, svc, who, *_ = town
    sign_in(c, svc, who["ada"])
    svc.settings.smtp_host = "smtp.lettermint.co"
    svc.settings.mail_from = "hello@belfry.test"
    monkeypatch.setattr(mailcheck, "status_rows", lambda s: [{"name": "Mail in", "up": True}])
    page = c.get("/domains/belfry.test").text
    assert "<small>Mail to anyone@belfry.test arrives</small>" in page
    assert "Through Lettermint, as hello@belfry.test" in page
    monkeypatch.setattr(mailcheck, "status_rows", lambda s: [{"up": True}, {"up": False}])
    assert "The mail check is failing: see Status." in c.get("/domains/belfry.test").text


# ── nothing from the address ────────────────────────────────────────────────────────────────
def test_a_name_in_the_address_is_looked_up_never_shown(town):
    c, svc, who, table, _live, _folder = town
    csrf = sign_in(c, svc, who["ada"])
    asked: list[str] = []
    inner = domainrules.RESOLVE

    def resolve(name):
        asked.append(name)
        return inner(name)

    domainrules.RESOLVE = resolve
    marker = "zz-not-on-the-list.example"
    for path in (f"/domains/{marker}", f"/domains/{marker}/check", f"/domains/{marker}/remove"):
        r = c.get(path + "?msg=Hello+there&err=Boo&name=injected.example", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/domains", path
        assert flash_of(r) == domainsconsole.MSG["gone"]
        assert marker not in r.text
    assert c.get(f"/domains/{marker}/status").json() == {"state": "gone"}
    for path in (f"/domains/{marker}/check", f"/domains/{marker}/remove"):
        r = c.post(path, data={"csrf": csrf}, follow_redirects=False)
        assert flash_of(r) == domainsconsole.MSG["gone"]
    assert not any(marker in n for n in asked)  # and never looked up in DNS either
    for path in ("/domains", "/domains/add", "/domains/belfry.test"):
        page = c.get(path + "?msg=Hello+there&err=Boo&name=injected.example&open=x").text
        assert "Hello there" not in page and "Boo" not in page and "injected.example" not in page


def test_pieces(town):
    _c, svc, *_ = town
    assert domainsconsole.tidy(" HTTPS://www.Example.org/ ") == "example.org"
    assert domainsconsole.tidy("example.org/path") == "example.org/path"  # for the rules to refuse
    now = 1_000_000.0
    assert domainsconsole.ago(now - 5, now) == "just now"
    assert domainsconsole.ago(now - 125, now) == "2 minutes ago"
    assert domainsconsole.ago(now - 60, now) == "1 minute ago"
    assert domainsconsole.ago(now - 7300, now) == "2 hours ago"
    assert domainsconsole.ago(None, now) == ""
    assert domainsconsole.summary(svc.settings) == "<b>belfry.test</b>"
    # every message is fixed text
    assert all(isinstance(v, str) and "{" not in v for v in domainsconsole.MSG.values())
