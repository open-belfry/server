"""A belfry's other domains (domains.py, domainrules.py; docs/domains.md): the names that are
accepted, where a name points, the proxy's file, the admins' API and belfry.json."""

# ruff: noqa: F811
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import discovery, domainrules, domains, setup
from belfry_onboarding.app import create_app
from belfry_onboarding.settings import Settings

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, world  # noqa: F401 — fixtures

RULES = Path(domainrules.__file__)
V4, V6 = "203.0.113.7", "2001:db8::7"
RECORDS = [
    {"type": "A", "name": "@", "value": V4},
    {"type": "A", "name": "*", "value": V4},
    {"type": "AAAA", "name": "@", "value": V6},
    {"type": "AAAA", "name": "*", "value": V6},
]


# ── names ───────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "name",
    ["belfry.com", "open-belfry.org", "a.b.example.co.uk", "xn--bcher-kva.example", "x1.io"],
)
def test_plain_domain_names_are_accepted(name):
    assert domainrules.validate(name, "belfry.org") == name


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("", "format"),
        ("localhost", "format"),  # no dot
        ("https://belfry.com", "format"),
        ("belfry.com/path", "format"),
        ("belfry.com:8443", "format"),
        ("Belfry.com", "format"),  # validate takes a tidied name: lower case
        ("belfry..com", "format"),
        ("-belfry.com", "format"),
        ("belfry-.com", "format"),
        ("bel_fry.com", "format"),
        ("*.belfry.com", "format"),
        ("belfry.com.", "format"),
        ("203.0.113.7", "format"),  # an address, not a name
        ("belfry.c", "format"),
        ("a" * 64 + ".com", "format"),
        (".".join(["a" * 60] * 5) + ".com", "format"),  # over 253 characters
        ("belfry.com {\n respond 200\n}", "format"),
        ("belfry.org", "primary"),
        ("chat.belfry.org", "under_primary"),
        ("deep.er.belfry.org", "under_primary"),
    ],
)
def test_other_names_are_refused_with_a_reason(name, reason):
    with pytest.raises(domainrules.Refused) as exc:
        domainrules.validate(name, "belfry.org")
    assert exc.value.reason == reason and reason in domainrules.REASONS


def test_a_name_is_tidied_before_it_is_checked():
    assert domainrules.normal("  Belfry.COM. ") == "belfry.com"
    assert domainrules.parse("belfry.com, Example.NET.\n  third.org,") == [
        "belfry.com",
        "example.net",
        "third.org",
    ]
    assert domainrules.checked("belfry.com,example.net", "belfry.org") == [
        "belfry.com",
        "example.net",
    ]
    assert domainrules.checked("", "belfry.org") == []


def test_duplicates_overlaps_and_the_limit():
    def reason(name, others, primary="belfry.org"):
        with pytest.raises(domainrules.Refused) as exc:
            domainrules.validate(name, primary, others)
        return exc.value.reason

    assert reason("belfry.com", ["belfry.com"]) == "duplicate"
    # chat.belfry.com is one of belfry.com's four hosts already, and the other way round
    assert reason("chat.belfry.com", ["belfry.com"]) == "overlap"
    assert reason("belfry.com", ["www.belfry.com"]) == "overlap"
    # a redirect domain whose chat. host is the primary itself
    assert reason("example.org", [], primary="chat.example.org") == "overlap"
    # a name under another redirect domain that shares no host is fine
    assert domainrules.validate("town.belfry.com", "belfry.org", ["belfry.com"])
    ten = [f"d{i}.example" for i in range(10)]
    assert domainrules.checked(" ".join(ten), "belfry.org") == ten
    assert reason("eleven.example", ten) == "limit"
    with pytest.raises(domainrules.Refused):
        domainrules.checked("belfry.com belfry.com", "belfry.org")
    # a hand-edited setting never stops the service: what is not accepted is left out
    assert domainrules.accepted(
        "belfry.com nope belfry.org chat.belfry.com x.net", "belfry.org"
    ) == [
        "belfry.com",
        "x.net",
    ]


# ── the setting, as Docker passes it ────────────────────────────────────────────────────────
def test_the_setting_is_read_from_the_environment_as_text(monkeypatch):
    # docker-compose.yml: REDIRECT_DOMAINS: ${REDIRECT_DOMAINS:-} — a string, also when empty
    monkeypatch.setenv("HOOK_TOKEN", "hook")  # required, as on every box
    monkeypatch.setenv("SITE_URL", "https://belfry.org")
    monkeypatch.setenv("REDIRECT_DOMAINS", "belfry.com example.net")
    s = Settings()
    assert s.redirect_domains == "belfry.com example.net"
    assert domains.primary(s) == "belfry.org"
    assert domains.redirects(s) == ["belfry.com", "example.net"]
    monkeypatch.setenv("REDIRECT_DOMAINS", "belfry.com, belfry.org,https://bad")
    assert domains.redirects(Settings()) == ["belfry.com"]
    monkeypatch.setenv("REDIRECT_DOMAINS", "")
    assert domains.redirects(Settings()) == []
    monkeypatch.delenv("REDIRECT_DOMAINS")
    assert Settings().redirect_domains == ""


def test_the_compose_file_passes_the_setting_to_the_service():
    compose = (Path(__file__).parents[3] / "infra" / "docker-compose.yml").read_text()
    assert "      REDIRECT_DOMAINS: ${REDIRECT_DOMAINS:-}\n" in compose


# ── the proxy's file ────────────────────────────────────────────────────────────────────────
CADDY_TWO = """\
# The belfry's other domains (docs/domains.md): every page goes to the primary.
# Written by `belfry apply` from REDIRECT_DOMAINS; do not edit.

# belfry.com -> belfry.org
belfry.com, www.belfry.com {
\ttls {$CADDY_TLS_ARG}
\theader -Server
\tredir https://belfry.org{uri} 302
}
chat.belfry.com {
\ttls {$CADDY_TLS_ARG}
\theader -Server
\tredir https://chat.belfry.org{uri} 302
}
belfry.belfry.com {
\ttls {$CADDY_TLS_ARG}
\theader -Server
\tredir https://belfry.belfry.org{uri} 302
}

# example.net -> belfry.org
example.net, www.example.net {
\ttls {$CADDY_TLS_ARG}
\theader -Server
\tredir https://belfry.org{uri} 302
}
chat.example.net {
\ttls {$CADDY_TLS_ARG}
\theader -Server
\tredir https://chat.belfry.org{uri} 302
}
belfry.example.net {
\ttls {$CADDY_TLS_ARG}
\theader -Server
\tredir https://belfry.belfry.org{uri} 302
}
"""


def test_the_proxys_file_for_two_domains():
    assert domainrules.caddy("belfry.org", ["belfry.com", "example.net"]) == CADDY_TWO
    assert domainrules.caddy("belfry.org", []) == ""
    assert "permanent" not in CADDY_TWO and " 301" not in CADDY_TWO


def _script(*args):
    return subprocess.run(
        [sys.executable, str(RULES), *args], capture_output=True, text=True, timeout=30
    )


def test_the_hosts_command_runs_the_same_file_as_a_script():
    # infra/scripts/belfry: python3 domainrules.py caddy|normalize PRIMARY "NAMES"
    out = _script("caddy", "belfry.org", "belfry.com, Example.NET.")
    assert out.returncode == 0 and out.stdout == CADDY_TWO
    out = _script("caddy", "belfry.org", "")
    assert out.returncode == 0 and out.stdout == ""
    out = _script("normalize", "belfry.org", " belfry.com,example.net ")
    assert out.returncode == 0 and out.stdout == "belfry.com example.net\n"
    out = _script("normalize", "belfry.org", "belfry.com https://x.org")
    assert out.returncode == 2 and out.stdout == ""
    assert out.stderr == "format: https://x.org\n"
    out = _script("caddy", "belfry.org", "belfry.com chat.belfry.com")
    assert out.returncode == 2 and out.stdout == "" and out.stderr.startswith("overlap: ")


def test_the_host_command_and_the_proxy_know_the_file():
    root = Path(__file__).parents[3] / "infra"
    belfry = (root / "scripts" / "belfry").read_text()
    assert "services/onboarding/belfry_onboarding/domainrules.py" in belfry
    assert "BELFRY_REDIRECT_DOMAINS" in (root / "scripts" / "setup-revert.py").read_text()
    lines = (root / "proxy" / "Caddyfile").read_text().splitlines()
    assert "import /srv/apps/_domains/*.caddy" in lines  # top level: no indentation
    assert "BELFRY_REDIRECT_DOMAINS" in setup.FIELDS


# ── DNS ─────────────────────────────────────────────────────────────────────────────────────
def dns(table):
    def resolve(name):
        got = table.get(name, set())
        if isinstance(got, Exception):
            raise got
        return set(got)

    return resolve


HERE = {"belfry.org": {V4, V6}}


def test_a_domain_points_here_when_all_its_addresses_are_the_primarys():
    r = dns({**HERE, "belfry.com": {V4}, "chat.belfry.com": {V4, V6}})
    assert domainrules.check("belfry.com", "belfry.org", r) == {
        "dns": "points_here",
        "wildcard": True,
        "records": RECORDS,
    }
    # the domain itself, but not the names under it
    r = dns({**HERE, "belfry.com": {V4, V6}})
    got = domainrules.check("belfry.com", "belfry.org", r)
    assert got["dns"] == "points_here" and got["wildcard"] is False


def test_not_yet_names_the_records_to_set():
    for table in (
        {},  # no address at all
        {"belfry.com": {"198.51.100.1"}},  # somewhere else
        {"belfry.com": {V4, "198.51.100.1"}},  # here and somewhere else: not every address
        {"belfry.com": {V4, "2001:db8::99"}},
    ):
        got = domainrules.check("belfry.com", "belfry.org", dns({**HERE, **table}))
        assert got == {"dns": "not_yet", "wildcard": False, "records": RECORDS}, table
    only4 = domainrules.check("belfry.com", "belfry.org", dns({"belfry.org": {V4}}))
    assert only4["records"] == RECORDS[:2]


def test_unknown_when_dns_can_not_say(monkeypatch):
    unknown = {"dns": "unknown", "wildcard": False}
    r = dns({**HERE, "belfry.com": OSError("servfail")})
    assert domainrules.check("belfry.com", "belfry.org", r) == unknown
    # the primary itself can't be resolved: nothing to compare with
    assert domainrules.check("belfry.com", "belfry.org", dns({"belfry.com": {V4}})) == unknown
    r = dns({"belfry.org": OSError("down"), "belfry.com": {V4}})
    assert domainrules.check("belfry.com", "belfry.org", r) == unknown


def test_a_slow_resolver_is_not_waited_for(monkeypatch):
    monkeypatch.setattr(domainrules, "DNS_SECONDS", 0.2)

    def slow(name):
        time.sleep(1.5)
        return {V4}

    start = time.monotonic()
    assert domainrules.check("belfry.com", "belfry.org", slow)["dns"] == "unknown"
    assert time.monotonic() - start < 1.0


def test_the_real_resolver_reads_names_and_their_absence():
    assert domainrules._addresses("localhost") <= {"127.0.0.1", "::1"}
    assert domainrules._addresses("no-such-name.invalid") == set()


# ── the API ─────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def town(world, tmp_path, monkeypatch):
    """A belfry on belfry.test with a setup folder, a fake DNS and no network."""
    rsvc, _p, _k, ada, _ada_id, _s = world
    rsvc.settings.site_url = "https://belfry.test"
    rsvc.settings.setup_dir = str(tmp_path / "setup")
    (tmp_path / "setup").mkdir()
    table = {"belfry.test": {V4, V6}}
    monkeypatch.setattr(domainrules, "RESOLVE", dns(table))
    fetched: list[str] = []

    def fetch(name):
        fetched.append(name)
        return 302, "https://belfry.test/"

    monkeypatch.setattr(domains, "FETCH", fetch)
    domains.forget()
    return rsvc, ada, table, fetched, tmp_path / "setup"


def pending(folder):
    return (folder / "pending.env").read_text() if (folder / "pending.env").exists() else ""


def test_only_admins_see_and_change_the_domains(town):
    rsvc, ada, _table, _f, folder = town
    bob, _ = person(rsvc, "bob@belfry.test", "Bob")
    with TestClient(create_app(rsvc)) as c:
        assert c.get("/api/domains").status_code == 401
        r = c.post(
            "/api/v1/domains", json={"add": "belfry.com"}, headers={"Host": "belfry.belfry.test"}
        )
        assert r.status_code == 401
        for r in (
            call(c, bob, "/domains", method="GET"),
            call(c, bob, "/domains", {"add": "belfry.com", "role": "redirect"}),
            call(c, bob, "/domains", {"check": "belfry.com"}),
            call(c, bob, "/domains", {"remove": "belfry.com"}),
        ):
            assert r.status_code == 403 and r.json()["error"] == "not_admin"
        assert pending(folder) == ""
        r = call(c, ada, "/domains", method="GET")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        assert r.json() == {
            "primary": "belfry.test",
            "domains": [
                {
                    "name": "belfry.test",
                    "role": "primary",
                    "dns": "points_here",
                    "wildcard": True,
                    "ready": True,
                }
            ],
        }


def test_adding_a_domain_whose_dns_points_here(town):
    rsvc, ada, table, fetched, folder = town
    table.update({"belfry.com": {V4, V6}, "chat.belfry.com": {V4, V6}})
    with TestClient(create_app(rsvc)) as c:
        r = call(c, ada, "/domains", {"add": " Belfry.COM. ", "role": "redirect"})
        assert r.status_code == 202, r.text
        got = r.json()
        assert got["queued"] is True and got["primary"] == "belfry.test"
        assert got["domains"][1] == {
            "name": "belfry.com",
            "role": "redirect",
            "dns": "points_here",
            "wildcard": True,
            "ready": False,
            "pending": "add",
        }
        # handed to the host as an added app is: pending.env, with who asked
        assert "BELFRY_REDIRECT_DOMAINS='belfry.com'\n" in pending(folder)
        assert "BELFRY_BY='Ada Admin'\n" in pending(folder)
        assert fetched == []  # not applied yet: nothing to ask the name itself
        # a second one before the host applied the first keeps the first
        table["example.net"] = {V4}
        assert call(c, ada, "/domains", {"add": "example.net"}).status_code == 202
        assert "BELFRY_REDIRECT_DOMAINS='belfry.com example.net'\n" in pending(folder)
        r = call(c, ada, "/domains", {"add": "belfry.com"})
        assert r.status_code == 409 and r.json()["error"] == "exists"
        rows = call(c, ada, "/domains", method="GET").json()["domains"]
        assert [(d["name"], d.get("pending"), d["wildcard"]) for d in rows[1:]] == [
            ("belfry.com", "add", True),
            ("example.net", "add", False),
        ]
    # the host applied it: the service starts again with the setting
    rsvc.settings.redirect_domains = "belfry.com example.net"
    with TestClient(create_app(rsvc)) as c:
        rows = call(c, ada, "/domains", method="GET").json()["domains"]
        assert [(d["name"], d["ready"], d.get("pending")) for d in rows] == [
            ("belfry.test", True, None),
            ("belfry.com", True, None),
            ("example.net", True, None),
        ]
        assert sorted(fetched) == ["belfry.com", "example.net"]
        call(c, ada, "/domains", method="GET")
        assert len(fetched) == 2  # kept for a minute


def test_a_domain_that_does_not_point_here_is_refused(town):
    rsvc, ada, table, _f, folder = town
    with TestClient(create_app(rsvc)) as c:
        r = call(c, ada, "/domains", {"add": "belfry.com", "role": "redirect"})
        assert r.status_code == 409
        assert r.json()["error"] == "dns" and r.json()["records"] == RECORDS
        table["belfry.com"] = {"198.51.100.1"}
        assert call(c, ada, "/domains", {"add": "belfry.com"}).json()["error"] == "dns"
        r = call(c, ada, "/domains", {"check": "belfry.com"})
        assert r.status_code == 200
        assert r.json() == {
            "name": "belfry.com",
            "dns": "not_yet",
            "wildcard": False,
            "records": RECORDS,
        }
        table["belfry.com"] = OSError("servfail")
        r = call(c, ada, "/domains", {"add": "belfry.com"})
        assert r.status_code == 503 and r.json()["error"] == "dns_unknown"
        assert call(c, ada, "/domains", {"check": "belfry.com"}).json() == {
            "name": "belfry.com",
            "dns": "unknown",
            "wildcard": False,
        }
        table["belfry.com"] = {V4}
        assert call(c, ada, "/domains", {"check": "belfry.com"}).json() == {
            "name": "belfry.com",
            "dns": "points_here",
            "wildcard": False,
        }
        assert pending(folder) == ""  # a check and a refusal change nothing


def test_names_that_are_not_accepted(town):
    rsvc, ada, table, _f, folder = town
    asked: list[str] = []
    inner = domainrules.RESOLVE

    def resolve(name):
        asked.append(name)
        return inner(name)

    domainrules.RESOLVE = resolve
    with TestClient(create_app(rsvc)) as c:
        for name, reason in (
            ("https://belfry.com/", "format"),
            ("onboarding", "format"),
            ("belfry.com:443", "format"),
            ("belfry.test", "primary"),
            ("chat.belfry.test", "under_primary"),
        ):
            for body in ({"add": name, "role": "redirect"}, {"check": name}):
                r = call(c, ada, "/domains", body)
                assert r.status_code == 422, (body, r.text)
                assert r.json()["error"] == "invalid" and r.json()["reason"] == reason
                # fixed words: the answer never carries what was sent
                assert name not in r.text or name == "onboarding"
        assert asked == []  # only a plain domain name is ever looked up
        r = call(c, ada, "/domains", {"add": "belfry.com", "role": "primary"})
        assert r.status_code == 422 and r.json()["reason"] == "role"
        for body in ({}, {"add": "a.com", "remove": "b.com"}, {"add": 7}, {"check": ["a.com"]}):
            r = call(c, ada, "/domains", body)
            assert r.status_code == 422 and r.json()["reason"] == "body", body
        table.update({f"d{i}.example": {V4} for i in range(11)})
        rsvc.settings.redirect_domains = " ".join(f"d{i}.example" for i in range(10))
        r = call(c, ada, "/domains", {"add": "d10.example"})
        assert r.status_code == 409 and r.json()["error"] == "limit"
        rsvc.settings.redirect_domains = "belfry.com"
        r = call(c, ada, "/domains", {"add": "chat.belfry.com"})
        assert r.status_code == 422 and r.json()["reason"] == "overlap"
    assert pending(folder) == ""


def test_removing_a_domain_never_the_primary(town):
    rsvc, ada, _table, _f, folder = town
    rsvc.settings.redirect_domains = "belfry.com example.net"
    with TestClient(create_app(rsvc)) as c:
        r = call(c, ada, "/domains", {"remove": "belfry.test"})
        assert r.status_code == 409 and r.json()["error"] == "primary"
        r = call(c, ada, "/domains", {"remove": "nope.org"})
        assert r.status_code == 404 and r.json()["error"] == "not_found"
        assert pending(folder) == ""
        r = call(c, ada, "/domains", {"remove": "Belfry.com"})
        assert r.status_code == 202, r.text
        assert "BELFRY_REDIRECT_DOMAINS='example.net'\n" in pending(folder)
        rows = r.json()["domains"]
        assert [(d["name"], d.get("pending")) for d in rows[1:]] == [
            ("belfry.com", "remove"),
            ("example.net", None),
        ]
        assert call(c, ada, "/domains", {"remove": "example.net"}).status_code == 202
        assert "BELFRY_REDIRECT_DOMAINS=''\n" in pending(folder)  # empty: none


def test_what_was_asked_is_not_pending_for_ever(town):
    rsvc, _ada, _table, _f, folder = town
    rsvc.settings.redirect_domains = "belfry.com"
    (folder / domains.WANTED_FILE).write_text(
        json.dumps({"domains": ["belfry.com", "x.org"], "at": int(time.time()) - 60})
    )
    assert domains.wanted(rsvc.settings) == ["belfry.com", "x.org"]
    (folder / domains.WANTED_FILE).write_text(
        json.dumps({"domains": ["belfry.com", "x.org"], "at": int(time.time()) - 4000})
    )
    assert domains.wanted(rsvc.settings) == ["belfry.com"]
    (folder / domains.WANTED_FILE).write_text("not json")
    assert domains.wanted(rsvc.settings) == ["belfry.com"]


def test_a_belfry_without_a_setup_folder_says_so(town):
    rsvc, ada, table, _f, _folder = town
    rsvc.settings.setup_dir = ""
    table["belfry.com"] = {V4}
    with TestClient(create_app(rsvc)) as c:
        r = call(c, ada, "/domains", {"add": "belfry.com"})
        assert r.status_code == 409 and r.json()["error"] == "unsupported"


def test_ready_means_the_name_answers_a_redirect_to_the_primary(monkeypatch):
    answers = {
        "a.com": (302, "https://belfry.test/"),
        "b.com": (302, "https://belfry.test"),
        "c.com": (200, ""),
        "d.com": (302, "https://belfry.test.evil.example/"),
        "e.com": (302, "http://belfry.test/"),
        "f.com": OSError("refused"),
    }

    def fetch(name):
        got = answers[name]
        if isinstance(got, Exception):
            raise got
        return got

    monkeypatch.setattr(domains, "FETCH", fetch)
    domains.forget()
    got = {n: domains.answers(n, "belfry.test") for n in answers}
    assert got == {
        "a.com": True,
        "b.com": True,
        "c.com": False,
        "d.com": False,
        "e.com": False,
        "f.com": False,
    }
    answers["c.com"] = (302, "https://belfry.test/")
    assert domains.answers("c.com", "belfry.test") is False  # kept for a minute
    domains.forget()
    assert domains.answers("c.com", "belfry.test") is True


# ── belfry.json ─────────────────────────────────────────────────────────────────────────────
def test_belfry_json_names_the_primary_and_the_redirects(settings):
    settings.site_url = "https://belfry.test"
    doc = discovery.document(settings)
    assert doc["domain"] == "belfry.test"
    assert doc["domains"] == {"primary": "belfry.test", "redirects": [], "also": []}
    settings.redirect_domains = "belfry.com, example.net bad_name belfry.test"
    doc = discovery.document(settings)
    assert doc["domains"] == {
        "primary": "belfry.test",
        "redirects": ["belfry.com", "example.net"],
        "also": [],
    }
    assert doc["domain"] == "belfry.test"
