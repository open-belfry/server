"""The primary switch (docs/domains.md, "The primary switch"): a belfry moves to a new domain and
its old one keeps answering. The names that also answer (ALSO_DOMAINS), the proxy's shim for
them, what the service accepts under an old name, and the host command that makes the move."""

# ruff: noqa: F811, E501
from __future__ import annotations

import itertools
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
from pathlib import Path

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import (
    applyverified,
    blossom,
    community,
    discovery,
    domainrules,
    domains,
    domainsconsole,
    mail,
    mailalias,
    mailforward,
    mailfront,
    remoteapps,
    sessions,
    usernames,
    website,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.settings import Settings

from .test_console import belfry, make_admin, member, sign_in  # noqa: F401 — fixtures
from .test_domains import V4, V6, call, dns, person, world  # noqa: F401 — fixtures
from .test_domains import town as api_town  # noqa: F401
from .test_domains_console import town as page_town  # noqa: F401
from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_holder_invites import nip98
from .test_mail import ANA, ANA_PUB, BELFRY_PUB, dsn_of, m, outgoing_wrap  # noqa: F401
from .test_roles import pk

ROOT = Path(__file__).parents[3]
_tick = itertools.count(1)
RULES = Path(domainrules.__file__)


def _script(*args):
    return subprocess.run(  # noqa: S603
        [sys.executable, str(RULES), *args], capture_output=True, text=True, timeout=20
    )


# ── the names ───────────────────────────────────────────────────────────────────────────────
def test_an_older_name_is_checked_like_any_name_and_owns_everything_under_it():
    assert domainrules.plan("new.test", "old.test", "red.test") == (["old.test"], ["red.test"])
    # tidied, and what is not accepted is left out: the service must start anyway
    also, red = domainrules.plan(
        "new.test",
        " Old.Test., new.test x.new.test https://bad old.test sub.old.test",
        "red.test chat.old.test old.test",
    )
    assert also == ["old.test"] and red == ["red.test"]
    for text, reason in (
        ("new.test", "primary"),
        ("x.new.test", "under_primary"),
        ("test", "format"),
        ("old.test old.test", "duplicate"),
        ("old.test a.old.test", "nested"),
        ("a.old.test old.test", "nested"),
        ("a.test b.test c.test d.test", "limit"),
    ):
        with pytest.raises(domainrules.Refused) as exc:
            domainrules.plan("new.test", text, "", strict=True)
        assert exc.value.reason == reason, text
    # the primary may not sit under an older name either
    with pytest.raises(domainrules.Refused) as exc:
        domainrules.plan("a.old.test", "old.test", "", strict=True)
    assert exc.value.reason == "nested"
    # a redirect domain is never an older name, nor under or over one
    for red_text, reason in (
        ("old.test", "duplicate"),
        ("chat.old.test", "nested"),
        ("test", "format"),
    ):
        with pytest.raises(domainrules.Refused) as exc:
            domainrules.plan("new.test", "old.test", red_text, strict=True)
        assert exc.value.reason == reason


def test_the_hosts_of_an_older_name_and_of_the_primary():
    hosts = domainrules.also_hosts("old.test")
    assert hosts == [
        "old.test",
        "www.old.test",
        "chat.old.test",
        "belfry.old.test",
        "pass.old.test",
        "apps.old.test",
        "preview.old.test",
        "login.old.test",
        "relay.old.test",
        "groups-relay.old.test",
        "bunker.old.test",
        "blossom.old.test",
        "git.old.test",
        "mint.old.test",
    ]
    assert domainrules.also_hosts("old.test", push=True)[-1] == "push.old.test"
    # every site of the Caddyfile for the primary: the certificates a move asks for
    primary = domainrules.primary_hosts("new.test", "odoo")
    assert len(primary) == 26 and len(set(primary)) == 26
    assert primary[0] == "new.test" and "odoo.new.test" in primary and "push.new.test" in primary
    caddyfile = (ROOT / "infra" / "proxy" / "Caddyfile").read_text()
    sites = set()
    for line in caddyfile.splitlines():
        if line.endswith("{$BELFRY_DOMAIN} {") and not line.startswith(("\t", "#")):
            prefix = line.removesuffix("{$BELFRY_DOMAIN} {").rstrip(".")
            sites.add("shop" if prefix.startswith("{$ODOO_HOST_PREFIX") else prefix)
    assert sites == set(domainrules.PRIMARY_HOSTS)  # a site added to the Caddyfile is added here
    out = _script("hosts", "new.test", "old.test", "push", "")
    assert out.returncode == 0
    listed = out.stdout.split()
    assert listed[:26] == domainrules.primary_hosts("new.test")
    assert listed[26:] == domainrules.also_hosts("old.test", push=True)
    assert _script("hosts", "not a name").returncode == 2


def test_the_signers_lists_of_own_hosts_cover_every_other_domain():
    api, relays, files = domainrules.signer_hosts(["old.test"], True, ["red.test"])
    assert set(api) == {
        *domainrules.also_hosts("old.test", push=True),
        "red.test",
        "www.red.test",
        "chat.red.test",
        "belfry.red.test",
    }
    assert relays == ["relay.old.test", "groups-relay.old.test", "bunker.old.test", "git.old.test"]
    assert files == ["blossom.old.test"]
    out = _script("signer", "new.test", "old.test", "-", "red.test")
    lines = out.stdout.splitlines()
    assert len(lines) == 3 and "push.old.test" not in lines[0] and "belfry.red.test" in lines[0]
    assert _script("signer", "new.test", "", "-", "").stdout == "\n\n\n"
    # the signer reads them: docker-compose.signer.yml hands the three lists on
    compose = (ROOT / "infra" / "docker-compose.signer.yml").read_text()
    assert "      SIGNER_OWN_API_HOSTS: ${SIGNER_ALSO_API_HOSTS:-}\n" in compose
    assert "${BUNKER_PUBLIC_RELAYS:-} ${SIGNER_ALSO_RELAY_HOSTS:-}\n" in compose
    assert "      SIGNER_OWN_BLOSSOM_HOSTS: ${SIGNER_ALSO_BLOSSOM_HOSTS:-}\n" in compose


# ── the setting, as Compose passes it ───────────────────────────────────────────────────────
def test_the_setting_is_a_string_as_compose_passes_it(monkeypatch):
    compose = (ROOT / "infra" / "docker-compose.yml").read_text()
    # onboarding and mail-in both read it; a string, also when empty
    assert compose.count("      ALSO_DOMAINS: ${ALSO_DOMAINS:-}\n") == 2
    monkeypatch.setenv("HOOK_TOKEN", "hook")  # required, as on every box
    monkeypatch.setenv("SITE_URL", "https://new.test")
    monkeypatch.setenv("NIP05_DOMAIN", "new.test")
    monkeypatch.setenv("ALSO_DOMAINS", "old.test older.test")
    monkeypatch.setenv("REDIRECT_DOMAINS", "red.test")
    s = Settings()
    assert s.also_domains == "old.test older.test"
    assert domains.also(s) == ["old.test", "older.test"]
    assert domains.names(s) == ["new.test", "old.test", "older.test"]
    assert domains.redirects(s) == ["red.test"]
    # hand-edited: commas, the primary, a bad name, a redirect that is an older name too
    monkeypatch.setenv("ALSO_DOMAINS", "old.test, new.test,https://bad")
    monkeypatch.setenv("REDIRECT_DOMAINS", "old.test red.test")
    s = Settings()
    assert domains.also(s) == ["old.test"] and domains.redirects(s) == ["red.test"]
    monkeypatch.setenv("ALSO_DOMAINS", "")
    assert domains.also(Settings()) == []
    monkeypatch.delenv("ALSO_DOMAINS")
    assert Settings().also_domains == "" and domains.also(Settings()) == []
    # the push gateway keeps the address it is known by (PUSH_PUBLIC_URL), else the domain's
    assert (
        "      PUBLIC_URL: ${PUSH_PUBLIC_URL:-https://push.${BELFRY_DOMAIN:-localhost}}\n"
        in compose
    )


# ── the proxy's file ────────────────────────────────────────────────────────────────────────
EXPECTED = r"""# The belfry's other domains (docs/domains.md): every page goes to the primary.
# Written by `belfry apply` from REDIRECT_DOMAINS; do not edit.

# red.test -> new.test
red.test, www.red.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	redir https://new.test{uri} 302
}
chat.red.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	redir https://chat.new.test{uri} 302
}
belfry.red.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	redir https://belfry.new.test{uri} 302
}

# Domains that also answer (docs/domains.md, ALSO_DOMAINS): older names of this
# belfry. Pages go to the primary; what apps, agents and other servers call is passed
# back into this proxy for the primary's own host. Written by `belfry apply`; do not
# edit.
(belfry_also) {
	reverse_proxy https://127.0.0.1:{$CADDY_HTTPS_PORT:443} {
		header_up Host {args[0]}
		transport http {
			tls_server_name {args[0]}
			tls_insecure_skip_verify
			versions 1.1
		}
	}
}

# old.test also answers for new.test
old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	@machine path /.well-known/*
	handle @machine {
		import belfry_also new.test
	}
	handle {
		redir https://new.test{uri} 302
	}
}
www.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	redir https://new.test{uri} 302
}
chat.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	reverse_proxy https://127.0.0.1:{$CADDY_HTTPS_PORT:443} {
		header_up Host chat.new.test
		header_down Content-Security-Policy "connect-src 'self'" "connect-src 'self' https://*.old.test wss://*.old.test https://old.test"
		header_down Location ^https://chat\.new\.test/ https://chat.old.test/
		transport http {
			tls_server_name chat.new.test
			tls_insecure_skip_verify
			versions 1.1
		}
	}
}
belfry.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	@machine path /api/* /o/* /hooks/* /skills/* /skill.md /agents.md /.well-known/*
	handle @machine {
		import belfry_also belfry.new.test
	}
	@machine_more path_regexp ^/invite/[A-Za-z0-9_-]+\.md$
	handle @machine_more {
		import belfry_also belfry.new.test
	}
	handle {
		redir https://belfry.new.test{uri} 302
	}
}
pass.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	@machine path /api/* /o/* /hooks/* /skills/* /skill.md /agents.md /.well-known/* /status/* /vct/*
	handle @machine {
		import belfry_also pass.new.test
	}
	@machine_more path_regexp ^/invite/[A-Za-z0-9_-]+\.md$
	handle @machine_more {
		import belfry_also pass.new.test
	}
	handle {
		redir https://pass.new.test{uri} 302
	}
}
apps.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	@machine path /api/oauth/* /api/auth/oidc/logout /api/nostr
	handle @machine {
		import belfry_also apps.new.test
	}
	handle {
		redir https://apps.new.test{uri} 302
	}
}
preview.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	redir https://preview.new.test{uri} 302
}
login.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	redir https://login.new.test{uri} 302
}
relay.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	import belfry_also relay.new.test
}
groups-relay.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	import belfry_also groups-relay.new.test
}
bunker.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	import belfry_also bunker.new.test
}
blossom.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	import belfry_also blossom.new.test
}
git.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	import belfry_also git.new.test
}
mint.old.test {
	tls {$CADDY_TLS_ARG}
	header -Server
	import belfry_also mint.new.test
}
"""


def test_the_proxys_file_for_one_older_name_and_one_redirect():
    assert domainrules.caddy("new.test", ["red.test"], ["old.test"]) == EXPECTED
    out = _script("caddy", "new.test", "red.test", "old.test")
    assert out.returncode == 0 and out.stdout == EXPECTED
    # only a belfry that runs the push gateway has push.<old>
    with_push = domainrules.caddy("new.test", ["red.test"], ["old.test"], push=True)
    assert with_push == EXPECTED + (
        "push.old.test {\n\ttls {$CADDY_TLS_ARG}\n\theader -Server\n"
        "\timport belfry_also push.new.test\n}\n"
    )
    assert _script("caddy", "new.test", "red.test", "old.test", "push").stdout == with_push
    # an older name alone; nothing at all
    alone = domainrules.caddy("new.test", [], ["old.test"])
    assert alone.startswith("# Domains that also answer") and "red.test" not in alone
    assert domainrules.caddy("new.test", [], []) == ""
    assert _script("caddy", "new.test", "", "").stdout == ""
    # as before for a belfry without older names
    assert _script("caddy", "new.test", "red.test").stdout == domainrules.caddy(
        "new.test", ["red.test"]
    )
    # a name that is not accepted writes nothing
    out = _script("caddy", "new.test", "chat.old.test", "old.test")
    assert out.returncode == 2 and out.stdout == "" and out.stderr == "nested: chat.old.test\n"


def test_the_shim_never_asks_for_an_older_name_again_and_keeps_closed_paths_closed():
    text = domainrules.caddy("new.test", [], ["old.test", "older.test"], push=True)
    # every hand-over names a host of the primary: a request for x.<old> never comes back as
    # x.<old> (no loop), and no site block holds names of two domains (one certificate each)
    targets = [
        ln.split()[-1]
        for ln in text.splitlines()
        if "import belfry_also" in ln or "header_up Host" in ln and "args" not in ln
    ]
    assert "chat.new.test" in targets
    # the chat of an older name is served there: nothing of chat.<old> redirects
    assert "redir https://chat.new.test" not in text
    assert targets and all(domainrules.under(t, "new.test") for t in targets)
    sites = [
        ln[:-2] for ln in text.splitlines() if ln.endswith(" {") and not ln.startswith(("\t", "("))
    ]
    assert len(sites) == 30 and all("," not in s for s in sites)
    assert all(
        domainrules.under(s, "old.test") or domainrules.under(s, "older.test") for s in sites
    )
    # what the primary's sites close (the mail hand-over, the admin pages) is no machine path
    for closed in ("/internal", "/steward", "/admin", "/setup", "/members"):
        assert closed not in text


# ── what the service accepts under an older name ────────────────────────────────────────────
@pytest.fixture
def moved(api_town):
    """belfry.test with an older name, old.test (and red.test that redirects)."""
    rsvc, ada, table, fetched, folder = api_town
    rsvc.settings.also_domains = "old.test"
    rsvc.settings.redirect_domains = "red.test"
    table.update({"old.test": {V4, V6}, "chat.old.test": {V4, V6}, "red.test": {V4, V6}})
    domains._noted.clear()
    return rsvc, ada, table, fetched, folder


def _signed(c, key, url, host, forwarded=None, method="GET"):
    at = int(time.time()) - 50 + next(_tick) % 50  # each a second apart: never a replay
    headers = {"Host": host, "Authorization": nip98(key, url, method, b"", created_at=at)}
    if forwarded:
        headers["X-Forwarded-Host"] = forwarded
    return c.get("/api/v1/domains", headers=headers)


def test_a_call_signed_for_an_older_name_is_accepted_and_a_foreign_one_never(moved):
    rsvc, ada, *_ = moved
    with TestClient(create_app(rsvc)) as c:
        # as the proxy's shim hands it on: Host is the primary's, the URL signed is the old one
        r = _signed(
            c,
            ada,
            "https://belfry.old.test/api/v1/domains",
            "belfry.belfry.test",
            "belfry.old.test",
        )
        assert r.status_code == 200, r.text
        assert [d["role"] for d in r.json()["domains"]] == ["primary", "also", "redirect"]
        # the primary's own URL, as ever
        r = _signed(c, ada, "https://belfry.belfry.test/api/v1/domains", "belfry.belfry.test")
        assert r.status_code == 200
        # a redirect domain has no API; another site has none either; nor a look-alike
        for url in (
            "https://belfry.red.test/api/v1/domains",
            "https://belfry.evil.test/api/v1/domains",
            "https://belfry.old.test.evil.test/api/v1/domains",
            "https://old.test.evil.test/api/v1/domains",
            "https://xold.test/api/v1/domains",
            "http://belfry.old.test/api/v1/domains",
        ):
            r = _signed(c, ada, url, "belfry.belfry.test", "belfry.old.test")
            assert r.status_code == 401, url
    # without the setting the old name is nobody's
    rsvc.settings.also_domains = ""
    with TestClient(create_app(rsvc)) as c:
        r = _signed(
            c,
            ada,
            "https://belfry.old.test/api/v1/domains",
            "belfry.belfry.test",
            "belfry.old.test",
        )
        assert r.status_code == 401


def test_the_same_address_on_each_of_the_belfrys_names(settings):
    settings.site_url = "https://new.test"
    settings.also_domains = "old.test older.test"
    assert domains.same(settings, "https://belfry.new.test/api/v1/x?y=1") == [
        "https://belfry.new.test/api/v1/x?y=1",
        "https://belfry.old.test/api/v1/x?y=1",
        "https://belfry.older.test/api/v1/x?y=1",
    ]
    assert domains.same(settings, "https://new.test/api/x")[1:] == [
        "https://old.test/api/x",
        "https://older.test/api/x",
    ]
    for other in (
        "https://elsewhere.test/x",
        "https://xnew.test/x",
        "http://localhost:8100/api",
        "",
    ):
        assert domains.same(settings, other) == [other]
    assert domains.home(settings, "Old.Test") == domains.home(settings, "older.test")
    assert domains.home(settings, "elsewhere.test") == "elsewhere.test"


def test_an_outside_app_is_refused_the_belfrys_hosts_on_every_one_of_its_domains(settings):
    settings.nip05_domain = "new.test"
    settings.site_url = "https://new.test"
    settings.also_domains = "old.test"
    settings.redirect_domains = "red.test"
    own = remoteapps.own_hosts(settings)

    def refused(kind, tag, value):
        return remoteapps._forbidden({"kind": kind, "tags": [[tag, value]]}, None, own)

    for domain in ("new.test", "old.test", "red.test"):
        for host in (
            domain,
            f"belfry.{domain}",
            f"pass.{domain}",
            f"chat.{domain}",
            f"x.y.{domain}",
        ):
            assert refused(27235, "u", f"https://{host}/api/v1/me"), host
        for host in (
            f"relay.{domain}",
            f"groups-relay.{domain}",
            f"bunker.{domain}",
            f"git.{domain}",
        ):
            assert refused(22242, "relay", f"wss://{host}"), host
    assert refused(24242, "server", "https://blossom.new.test")
    assert refused(24242, "server", "https://blossom.old.test")
    # another site's hosts are the app's own business
    assert not refused(27235, "u", "https://api.elsewhere.test/x")
    assert not refused(27235, "u", "https://old.test.elsewhere.test/x")
    assert not refused(22242, "relay", "wss://relay.elsewhere.test")
    assert not refused(24242, "server", "https://blossom.elsewhere.test")


def test_signing_in_by_an_address_at_an_older_name(settings, monkeypatch):
    settings.nip05_domain = "new.test"
    settings.site_url = "https://new.test"
    assert sessions.domains(settings) == {"new.test"}
    settings.also_domains = "old.test"
    settings.redirect_domains = "red.test"
    # POST /session: name@old is name@new; a redirect domain's addresses are mail only
    assert sessions.domains(settings) == {"new.test", "old.test"}


def test_logging_in_with_username_at_the_older_name(m, monkeypatch):
    from belfry_onboarding import apps

    m.settings.also_domains = "old.test"
    monkeypatch.setattr(apps, "member_by_email", lambda svc, e: None)
    monkeypatch.setattr(
        applyverified, "_member_email", lambda svc, pubkey: "ana@example.org", raising=False
    )
    seen = []
    monkeypatch.setattr(
        m.keycast, "pubkey_for_name", lambda n: seen.append(n) or (ANA_PUB if n == "ana" else None)
    )
    applyverified.own_address(m, "ana@old.test")
    applyverified.own_address(m, "ana@belfry.test")
    assert seen == ["ana", "ana"]  # both are looked up as the member's username
    assert applyverified.own_address(m, "ana@elsewhere.test") == "ana@elsewhere.test"
    assert seen == ["ana", "ana"]
    # a channel's address typed with the older name
    assert mailalias.clean(m, " Garden@Old.Test ") == "garden"
    assert mailalias.clean(m, "garden@belfry.test") == "garden"
    assert mailalias.clean(m, "garden@elsewhere.test") == "garden@elsewhere.test"


# ── mail ────────────────────────────────────────────────────────────────────────────────────
def test_mail_to_an_older_name_is_the_same_mailbox(m):
    assert mail.resolve(m, "ana@old.test") is None
    m.settings.also_domains = "old.test"
    m.settings.redirect_domains = "red.test"
    assert mail.domains_in(m) == {"belfry.test", "old.test", "red.test"}
    assert mail.resolve(m, "Ana@Old.Test") == mail.resolve(m, "ana@belfry.test")
    assert mail.resolve(m, "garden@old.test") == {"kind": "channel", "channel": "garden"}
    assert mail.resolve(m, "ana@chat.old.test") is None
    assert mail.home_address(m, "ana@old.test") == "ana@belfry.test"
    assert mail.home_address(m, "ana@red.test") == "ana@red.test"  # receives, never sends
    assert mail.home_address(m, "bob@example.org") == "bob@example.org"


def test_a_member_writing_from_the_older_name_is_sent_as_the_new_one(m, monkeypatch):
    m.settings.also_domains = "old.test"
    sent = []
    monkeypatch.setattr(
        mail,
        "smtp_send",
        lambda svc, frm, rcpts, data: sent.append((frm, rcpts, data)) or (250, "OK"),
    )
    mail.handle_wrap(m, outgoing_wrap("ana@old.test", "Ana Old <ana@old.test>", email_id="o1"))
    [(frm, rcpts, data)] = sent
    assert frm == "ana@belfry.test" and rcpts == ["bob@example.org"]
    assert b"From: Ana Old <ana@belfry.test>" in data and b"old.test" not in data
    assert b"Message-ID: <" in data and b"@belfry.test>" in data
    assert dsn_of(m, "o1")["status"] == "delivered"
    # the envelope with the old name and the header with the new one (or the other way round)
    mail.handle_wrap(m, outgoing_wrap("ana@old.test", "Ana <ana@belfry.test>", email_id="o2"))
    mail.handle_wrap(m, outgoing_wrap("ana@belfry.test", "Ana <ana@old.test>", email_id="o3"))
    assert [s[0] for s in sent] == ["ana@belfry.test"] * 3
    assert all(b"old.test" not in s[2] for s in sent)


@pytest.mark.parametrize(
    ("frm", "header", "why"),
    [
        ("bob@old.test", "Ana <bob@old.test>", "not yours"),
        ("ana@red.test", "Ana <ana@red.test>", "own address"),
        ("ana@old.test", "Ana <ceo@bank.example>", "From header"),
        ("ana@old.test", "Ana <ana@old.test.evil.example>", "From header"),
    ],
)
def test_the_older_name_lets_no_one_send_as_someone_else(m, monkeypatch, frm, header, why):
    m.settings.also_domains = "old.test"
    m.settings.redirect_domains = "red.test"
    monkeypatch.setattr(mail, "smtp_send", lambda *a: pytest.fail("must not send"))
    mail.handle_wrap(m, outgoing_wrap(frm, header, email_id="n" + why[:3]))
    report = dsn_of(m, "n" + why[:3])
    assert report["status"] == "failed" and why in report["details"]


def test_the_older_name_is_this_belfry_for_the_forwarding_guards_and_the_file_server(m):
    m.settings.also_domains = "old.test"
    assert mailforward.own_domain(m, "x@old.test") and mailforward.own_domain(m, "x@chat.old.test")
    assert mailforward.own_domain(m, "x@belfry.test")
    assert not mailforward.own_domain(m, "x@elsewhere.test")
    assert website._blossom_hosts(m) >= {"blossom.belfry.test", "blossom.old.test"}


def test_an_upload_authorised_for_the_file_server_of_the_older_name(m, monkeypatch):
    seen = {}

    def check(event, method, hosts):
        seen["hosts"] = hosts
        raise blossom.BlossomAuthError(401, "stop here")

    monkeypatch.setattr(blossom, "parse_authorization", lambda a: {})
    monkeypatch.setattr(blossom, "check_event", check)
    m.settings.blossom_hosts = "blossom.belfry.test"
    m.settings.also_domains = "old.test"
    with pytest.raises(blossom.BlossomAuthError):
        blossom.authorize(m, "Nostr x", "PUT")
    assert seen["hosts"] == ["blossom.belfry.test", "blossom.old.test"]


# ── the mail front's certificate ────────────────────────────────────────────────────────────
def _cert(folder: Path, name: str) -> None:
    d = folder / "acme" / name
    d.mkdir(parents=True)
    subprocess.run(  # noqa: S603, S607
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-subj", f"/CN={name}", "-addext", f"subjectAltName=DNS:{name}",
         "-keyout", str(d / f"{name}.key"), "-out", str(d / f"{name}.crt")],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip


def _served(ctx: ssl.SSLContext, name: str | None) -> str:
    """The certificate's name a client that asks for NAME is shown (in memory, no socket)."""
    client = ssl.create_default_context()
    client.check_hostname = False
    client.verify_mode = ssl.CERT_NONE
    c_in, c_out, s_in, s_out = ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO()
    c = client.wrap_bio(c_in, c_out, server_hostname=name)
    s = ctx.wrap_bio(s_in, s_out, server_side=True)
    for _ in range(10):
        for side, out, peer in ((c, c_out, s_in), (s, s_out, c_in)):
            try:
                side.do_handshake()
            except ssl.SSLWantReadError:
                pass
            peer.write(out.read())
    der = c.getpeercert(binary_form=True)
    from cryptography import x509

    cert = x509.load_der_x509_certificate(der)
    return cert.subject.rfc4514_string().removeprefix("CN=")


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs the openssl command")
def test_the_mail_front_answers_each_name_with_its_own_certificate(tmp_path, monkeypatch):
    monkeypatch.setattr(mailfront, "CERTS", str(tmp_path))
    monkeypatch.setattr(mailfront, "DOMAIN", "new.test")
    monkeypatch.setattr(mailfront, "ALSO", ["old.test"])
    assert mailfront.tls_context() is None  # no certificate at all: plain SMTP
    # just moved: the new name's certificate is not issued yet, the old one's is there
    _cert(tmp_path, "old.test")
    ctx = mailfront.tls_context()
    assert ctx is not None and ctx.belfry_names == ["old.test"]
    assert _served(ctx, "new.test") == "old.test" and _served(ctx, None) == "old.test"
    # …then it is: each name its own, anything else the domain's
    _cert(tmp_path, "new.test")
    ctx = mailfront.tls_context()
    assert ctx.belfry_names == ["new.test", "old.test"]
    assert _served(ctx, "new.test") == "new.test"
    assert _served(ctx, "old.test") == "old.test"
    assert _served(ctx, "OLD.test") == "old.test"
    assert _served(ctx, "mx.elsewhere.test") == "new.test" and _served(ctx, None) == "new.test"
    # a name that is no plain host is never made into a path
    assert mailfront.cert_files("../new.test") is None and mailfront.cert_files("a/b") is None
    # a belfry with one name: as before
    monkeypatch.setattr(mailfront, "ALSO", [])
    ctx = mailfront.tls_context()
    assert ctx.belfry_names == ["new.test"] and _served(ctx, "old.test") == "new.test"


# ── belfry.json ─────────────────────────────────────────────────────────────────────────────
def test_belfry_json_names_the_older_names_and_says_moved_only_through_one(moved):
    rsvc, *_ = moved
    with TestClient(create_app(rsvc)) as c:
        doc = c.get("/.well-known/belfry.json").json()
        assert doc["domain"] == "belfry.test"
        assert doc["domains"] == {
            "primary": "belfry.test",
            "redirects": ["red.test"],
            "also": ["old.test"],
        }
        assert "moved" not in doc
        # asked through the old name (the shim passes the host that was asked, maybe with a port)
        for asked in (
            "old.test",
            "OLD.test",
            "old.test:443",
            "pass.old.test",
            "old.test, 10.0.0.1",
        ):
            got = c.get("/.well-known/belfry.json", headers={"X-Forwarded-Host": asked}).json()
            assert got["moved"] == {"from": "old.test", "to": "belfry.test"}, asked
            # everything else is the primary's
            assert {k: v for k, v in got.items() if k != "moved"} == doc
        # never for the primary, a redirect domain, or a name that is not this belfry's
        for asked in (
            "belfry.test",
            "chat.belfry.test",
            "red.test",
            "evil.test",
            "old.test.evil.test",
            "xold.test",
            "evil.test, old.test",
            "[::1]:443",
            "",
        ):
            got = c.get("/.well-known/belfry.json", headers={"X-Forwarded-Host": asked}).json()
            assert "moved" not in got and got == doc, asked


def test_a_tab_of_the_old_chat_may_still_call_the_api(settings):
    settings.nip05_domain = "new.test"
    settings.site_url = "https://new.test"
    assert discovery.allowed_origin(settings, "https://chat.old.test") is None
    settings.also_domains = "old.test"
    assert discovery.allowed_origin(settings, "https://chat.old.test") == "https://chat.old.test"
    assert discovery.allowed_origin(settings, "https://chat.new.test") == "https://chat.new.test"
    # never the old website's origin (pages a member published), nor another site
    assert discovery.allowed_origin(settings, "https://old.test") is None
    assert discovery.allowed_origin(settings, "https://chat.old.test.evil.test") is None


# ── who still uses the older name ───────────────────────────────────────────────────────────
def test_calls_through_an_older_name_are_counted_once_a_key_and_day(moved, monkeypatch):
    rsvc, ada, *_ = moved
    bob, _ = person(rsvc, "bob@belfry.test", "Bob")
    assert domains.still_using(rsvc, "old.test") == 0
    writes = []
    real = rsvc.odoo.domain_seen_note
    monkeypatch.setattr(
        rsvc.odoo, "domain_seen_note", lambda k, d, day: writes.append((k, d)) or real(k, d, day)
    )
    with TestClient(create_app(rsvc)) as c:
        url, host = "https://belfry.old.test/api/v1/domains", "belfry.belfry.test"
        for _ in range(3):
            assert _signed(c, ada, url, host, "belfry.old.test").status_code == 200
            time.sleep(0.01)
        assert domains.still_using(rsvc, "old.test") == 1
        assert writes == [(pk(ada), "old.test")]  # one write a day for a key
        # another key (not an admin: the call is refused after it was authenticated)
        assert _signed(c, bob, url, host, "belfry.old.test").status_code == 403
        assert domains.still_using(rsvc, "old.test") == 2
        # through the primary, or with a header that names nobody's domain: not counted
        new = "https://belfry.belfry.test/api/v1/domains"
        for forwarded in (None, "belfry.belfry.test", "belfry.evil.test", "red.test"):
            assert _signed(c, ada, new, host, forwarded).status_code == 200
        # a call that is not signed properly counts for nothing
        carol = PrivateKey()
        assert (
            _signed(
                c, carol, "https://belfry.evil.test/api/v1/domains", host, "belfry.old.test"
            ).status_code
            == 401
        )
    assert domains.still_using(rsvc, "old.test") == 2 and len(writes) == 2
    assert domains.still_using(rsvc, "belfry.test") == 0
    # only the last 30 days
    today = domains._today()
    rsvc.odoo.domain_seen_note("k-old", "old.test", today - 31)
    rsvc.odoo.domain_seen_note("k-edge", "old.test", today - 30)
    assert domains.still_using(rsvc, "old.test") == 3
    # the next day the key is written again (the same row)
    domains._noted.clear()
    monkeypatch.setattr(domains, "_today", lambda: today + 1)
    with TestClient(create_app(rsvc)) as c:
        assert _signed(c, ada, url, host, "belfry.old.test").status_code == 200
    # ada's row again (not a new one); k-edge fell out of the 30 days
    assert writes[-1] == (pk(ada), "old.test") and len(writes) == 5
    assert domains.still_using(rsvc, "old.test") == 2


def test_no_count_where_the_register_keeps_none(services):
    assert domains.still_using(services, "old.test") is None  # the Odoo register
    domains.ARRIVED.set("old.test")
    try:
        domains.note_use(services, "ab" * 32)  # never an error for the caller
    finally:
        domains.ARRIVED.set("")


# ── the console ─────────────────────────────────────────────────────────────────────────────
def test_the_list_and_the_page_of_an_older_name(page_town, monkeypatch):
    c, svc, who, table, live, _folder = page_town
    sign_in(c, svc, who["ada"])
    svc.settings.also_domains = "old.test"
    svc.settings.redirect_domains = "belfry.com"
    table.update({"old.test": {V4, V6}, "chat.old.test": {V4, V6}})
    live["old.test"] = (302, "https://belfry.test/")
    domains.forget()
    monkeypatch.setattr(domains, "still_using", lambda s, name: 12 if name == "old.test" else 0)
    page = c.get("/domains").text
    # board console/domains-after: the primary, the older name, the redirect, in that order
    assert (
        page.index('class="role pri"')
        < page.index('class="role also"')
        < page.index('class="role red"')
    )
    assert 'old.test<span class="role also">Also answers</span>' in page
    assert (
        "Pages send people to belfry.test; apps, files and mail still work here. "
        "<b>12 sessions still use it.</b>" in page
    )
    assert domainsconsole.sessions_line(1) == "1 session still uses it."
    assert domainsconsole.sessions_line(None) == ""
    # board console/domains-detail-still
    from belfry_onboarding import mailcheck

    monkeypatch.setattr(
        mailcheck, "RESOLVE", lambda name, rr: ["10 old.test."] if rr == "MX" else []
    )
    r = c.get("/domains/old.test", follow_redirects=False)
    assert r.status_code == 200
    for text in (
        'old.test<span class="role also">Also answers</span>',
        "The old name: its pages send people to belfry.test; apps, files and incoming mail keep working.",
        "Still used by",
        "12 sessions",
        "Apps not updated yet, or browsers that haven't signed in again. Falls as people move.",
        "Points here",
        "Certificate",
        "Receives mail",
        "Mail to anyone@old.test still arrives",
        "Can send mail",
        "belfry domains primary old.test",
    ):
        assert text in r.text, text
    # no button that does nothing, and no way to remove it from the page
    assert "Make it the primary" not in r.text and "<button" not in r.text.split('class="dz"')[1]
    assert "/domains/old.test/remove" not in r.text
    r = c.get("/domains/old.test/remove", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/old.test"
    r = c.get("/domains/old.test/check", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/domains/old.test"
    # no MX record: said, with the record to set
    monkeypatch.setattr(mailcheck, "RESOLVE", lambda name, rr: [])
    assert "old.test has no MX record" in c.get("/domains/old.test").text
    # the Setup page's line
    assert domainsconsole.summary(svc.settings) == "<b>belfry.test</b>; old.test also answers."


def test_an_older_name_is_not_removed_or_added_from_the_page_or_the_api(page_town):
    from .test_domains_console import H, pending

    c, svc, who, table, live, folder = page_town
    csrf = sign_in(c, svc, who["ada"])
    svc.settings.also_domains = "old.test"
    table.update({"old.test": {V4, V6}, "chat.old.test": {V4, V6}, "x.old.test": {V4, V6}})
    live["old.test"] = (302, "https://belfry.test/")
    domains.forget()
    r = c.post("/domains/old.test/remove", data={"csrf": csrf}, headers=H, follow_redirects=False)
    assert r.status_code == 303 and pending(folder) == ""
    assert "changed on the server" in c.get("/domains").text
    with pytest.raises(domains.Refusal) as exc:
        domains.remove(svc.settings, "old.test")
    assert exc.value.error == "also"
    # nor added as a redirect next to itself, nor a name under it; the role is the server's
    for name, error in (("old.test", "exists"), ("x.old.test", "invalid")):
        with pytest.raises(domains.Refusal) as exc:
            domains.add(svc.settings, name)
        assert exc.value.error == error
    with pytest.raises(domains.Refusal) as exc:
        domains.add(svc.settings, "another.test", role="also")
    assert exc.value.extra == {"reason": "role"}
    assert pending(folder) == ""


# ── profiles after a move ───────────────────────────────────────────────────────────────────
def test_nip05_move_changes_only_addresses_at_the_older_name(services, monkeypatch):
    s = services.settings
    s.nip05_domain = "new.test"
    s.site_url = "https://new.test"
    s.also_domains = "old.test"
    people = {
        1: ("k1", "t1", "ana", {"name": "Ana", "nip05": "ana@old.test", "about": "hi"}),
        2: ("k2", "t2", "bob", {"name": "Bob", "nip05": "bob@new.test"}),
        3: ("k3", "t3", "cy", {"name": "Cy", "nip05": "someone@old.test"}),  # not their own name
        4: ("k4", "t4", "di", {"name": "Di", "nip05": "di@elsewhere.org"}),
        5: ("k5", "t5", "ed", {"name": "Ed"}),
        6: None,  # holds their own key
        7: ("k7", "t7", "fay", None),  # no profile on the relay
        8: ("k8", "t8", "gus", {"nip05": "Gus@Old.Test"}),
    }
    monkeypatch.setattr(
        services.odoo,
        "search_read",
        lambda *a, **k: [{"partner_id": [p, "x"], "tier": "member"} for p in [*people, 1]],
    )
    monkeypatch.setattr(
        community, "member_token", lambda svc, p: people[p][:2] if people[p] else None
    )
    by_token = {v[1]: v[2] for v in people.values() if v}
    monkeypatch.setattr(usernames, "current", lambda svc, token: by_token[token])
    by_key = {v[0]: v[3] for v in people.values() if v}

    def query(svc, filters):
        content = by_key[filters[0]["authors"][0]]
        if content is None:
            return []
        return [
            {"kind": 0, "created_at": 100, "tags": [["x", "y"]], "content": json.dumps(content)}
        ]

    monkeypatch.setattr(community, "query", query)
    signed, published = [], []
    monkeypatch.setattr(
        services.keycast,
        "sign_event",
        lambda token, e: signed.append((token, e)) or {**e, "sig": "s"},
    )
    monkeypatch.setattr(services.relay, "publish", lambda e, sign: published.append(e))
    dry = usernames.nip05_move(services, dry_run=True)
    assert signed == [] and published == []
    assert dry["moved"] == [
        "ana: ana@old.test -> ana@new.test",
        "gus: Gus@Old.Test -> gus@new.test",
    ]
    assert dry["kept"] == [
        "bob: bob@new.test",
        "cy: someone@old.test",
        "di: di@elsewhere.org",
        "ed: no address",
    ]
    assert dry["skipped"] == ["partner-6: holds its own key", "fay: no profile"]
    done = usernames.nip05_move(services)
    assert done == dry and len(published) == 2
    token, event = signed[0]
    assert token == "t1" and event["pubkey"] == "k1" and event["kind"] == 0
    # only the address changed: the rest of the profile and its tags stay
    assert json.loads(event["content"]) == {"name": "Ana", "nip05": "ana@new.test", "about": "hi"}
    assert event["tags"] == [["x", "y"]] and event["created_at"] >= 101
    # a belfry that never moved has nothing to do
    s.also_domains = ""
    assert usernames.nip05_move(services) == {"moved": [], "kept": [], "skipped": []}


# ── the host command ────────────────────────────────────────────────────────────────────────
ENV = """BELFRY_DOMAIN=old.test
ACME_EMAIL=ops@example.org
REGISTER=belfry
SIGNER=belfry
PASS_SIGNIN=belfry
OSV_APPS=0
THEME=belfry
PUSH_GATEWAY=1
MAIL_FROM=belfry@old.test
REDIRECT_DOMAINS="new.test red.test"
SITE_URL=https://old.test
CONSOLE_URL=https://belfry.old.test
NIP05_DOMAIN=old.test
ONBOARDING_PUBLIC_URL=https://pass.old.test
COMMUNITY_RELAY_URL=wss://relay.old.test
GROUPS_RELAY_URL=wss://groups-relay.old.test
BUNKER_PUBLIC_RELAYS=wss://bunker.old.test
BLOSSOM_PUBLIC_DOMAIN=blossom.old.test
BLOSSOM_PUBLIC_URL=https://blossom.old.test
GIT_DOMAIN=git.old.test
SMTP_HOST=smtp.lettermint.co
"""
SECRET = "not-a-real-secret-0123456789"


@pytest.fixture
def box(tmp_path):
    """A fake box: the real `belfry` command, prod-env.sh and domainrules.py in a throwaway git
    tree, with a docker that only writes down what it was asked."""
    if shutil.which("git") is None or shutil.which("bash") is None:
        pytest.skip("needs git and bash")
    root = tmp_path / "box"
    (root / "infra" / "scripts").mkdir(parents=True)
    (root / "services" / "onboarding" / "belfry_onboarding").mkdir(parents=True)
    for name in ("belfry", "prod-env.sh"):
        shutil.copy(ROOT / "infra" / "scripts" / name, root / "infra" / "scripts" / name)
    shutil.copy(RULES, root / "services" / "onboarding" / "belfry_onboarding" / "domainrules.py")
    for d in (
        "infra/keycast/build",
        "services/signer",
        "infra/proxy",
        "infra/groups-relay",
        "infra/git",
    ):
        (root / d).mkdir(parents=True, exist_ok=True)
        (root / d / "f").write_text("x")
    for d in ("infra/secrets", "infra/data/setup", "infra/data/apps"):
        (root / d).mkdir(parents=True)
    (root / "infra" / ".env").write_text(ENV)
    (root / "infra" / "secrets" / "smtp_password").write_text(SECRET)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]
    for cmd in (["git", "init", "-q", "."], ["git", "add", "-A"], [*git, "commit", "-qm", "box"]):
        subprocess.run(cmd, cwd=root, check=True, capture_output=True, timeout=60)  # noqa: S603
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "docker").write_text(
        '#!/usr/bin/env bash\necho "docker $*" >> "$FAKE_DOCKER_LOG"\nexit 0\n'
    )
    (bin_ / "docker").chmod(0o755)
    home = tmp_path / "home"
    (home / "belfry-backups").mkdir(parents=True)
    log = tmp_path / "docker.log"

    def run(*args, env=None, stdin=""):
        return subprocess.run(  # noqa: S603
            ["bash", str(root / "infra" / "scripts" / "belfry"), *args],
            cwd=root,
            env={
                "PATH": f"{bin_}:{os.path.dirname(sys.executable)}:/usr/bin:/bin",
                "HOME": str(home),
                "FAKE_DOCKER_LOG": str(log),
                "BELFRY_NO_APPLY": "1",
                "BELFRY_BY": "tester",
                **(env or {}),
            },
            input=stdin,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def env_now():
        out = {}
        for line in (root / "infra" / ".env").read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k] = v.strip('"')
        return out

    return run, env_now, root, home, log


def _backup(home: Path, age_hours: float = 1.0) -> None:
    f = home / "belfry-backups" / "belfry-box-20261203T000000Z.tar.age"
    f.write_text("x")
    then = time.time() - age_hours * 3600
    os.utime(f, (then, then))


def test_the_move_is_refused_until_everything_is_ready(box):
    run, env_now, root, home, _log = box
    before = (root / "infra" / ".env").read_text()

    def refused(*args, **kw):
        r = run("domains", "primary", *args, **kw)
        assert r.returncode != 0, r.stdout
        assert (root / "infra" / ".env").read_text() == before  # nothing was written
        return r.stdout + r.stderr

    assert "usage: belfry domains" in refused()
    assert "is this belfry's domain already" in refused("old.test")
    assert "is not a domain name" in refused("https://new.test", "--no-check")
    assert "under this belfry's own domain" not in refused("x.old.test", "--no-check")
    assert "sits under, or over" in refused("x.old.test", "--no-check")
    # its DNS must point here, apex and wildcard (these names resolve nowhere)
    assert "could not be read" in refused("new.test", "--yes") or "does not point" in refused(
        "new.test", "--yes"
    )
    # a backup of the last 24 hours
    assert "no backup of the last 24 hours" in refused("new.test", "--yes", "--no-check")
    _backup(home, age_hours=30)
    assert "no backup of the last 24 hours" in refused("new.test", "--yes", "--no-check")
    _backup(home)
    # the name typed back
    out = refused("new.test", "--no-check", stdin="old.test\n")
    assert "Moving this belfry from old.test to new.test." in out and "not moved" in out
    # configurations the move does not handle, each with its reason
    for line, why in (
        ("REGISTER=odoo", "keeps its register in Odoo"),
        ("SIGNER=keycast", "signs with Keycast"),
        ("PASS_SIGNIN=authentik", "through Authentik"),
        ("OSV_APPS=1", "Open Source Village apps"),
        ("EXTRA_APPS=calendar", "Open Source Village apps"),
    ):
        (root / "infra" / ".env").write_text(ENV + line + "\n")
        r = run("domains", "primary", "new.test", "--yes", "--no-check")
        assert r.returncode != 0 and why in r.stdout + r.stderr, line
        assert (root / "infra" / ".env").read_text() == ENV + line + "\n"
    # and `belfry config` still refuses a changed domain, naming the command that does it
    (root / "infra" / ".env").write_text(ENV)
    r = run("config", env={"BELFRY_DOMAIN": "new.test"})
    assert r.returncode != 0 and "belfry domains primary new.test" in r.stderr


def test_the_move_and_the_way_back(box):
    run, env_now, root, home, log = box
    _backup(home)
    assert run("domains").stdout.splitlines() == [
        "old.test  primary",
        "new.test  redirects to old.test",
        "red.test  redirects to old.test",
    ]
    hosts = run("domains", "hosts", "new.test").stdout.split()
    assert len(hosts) == 26 + 15 and hosts[0] == "new.test" and hosts[26] == "old.test"
    assert hosts[-1] == "push.old.test"

    r = run("domains", "primary", "new.test", "--no-check", stdin="new.test\n")
    assert r.returncode == 0, r.stdout + r.stderr
    said = r.stdout
    for text in (
        "Moving this belfry from old.test to new.test.",
        "name@new.test",
        "26 hosts",
        "chat.old.test keeps working as it is; people there are not moved by themselves",
        "keep working on chat.old.test",
        "sent from belfry@new.test (was belfry@old.test)",
        "new.test MX 10 new.test.",
        "Passkeys were made for old.test",
        "old.test keeps answering",
        "The push gateway keeps its address, https://push.old.test",
        "The way back: belfry domains primary old.test",
        "Not applied (BELFRY_NO_APPLY=1)",
        "https://belfry.old.test/api/v1/charter",
    ):
        assert text in said, text
    assert SECRET not in said and SECRET not in r.stderr
    env = env_now()
    assert env["BELFRY_DOMAIN"] == "new.test" and env["NIP05_DOMAIN"] == "new.test"
    assert env["ALSO_DOMAINS"] == "old.test" and env["REDIRECT_DOMAINS"] == "red.test"
    assert env["MAIL_FROM"] == "belfry@new.test"
    assert env["PUSH_PUBLIC_URL"] == "https://push.old.test"
    assert env["ACME_EMAIL"] == "ops@example.org" and env["SMTP_HOST"] == "smtp.lettermint.co"
    # the seed stays where this belfry keeps it: on its disk (2026-12-03: the move wrote
    # /run/belfry, the signer found no seed there, and nobody could join)
    assert env.get("CUSTODY_SEED_DIR", "") == ""
    for key, value in (
        ("SITE_URL", "https://new.test"),
        ("CONSOLE_URL", "https://belfry.new.test"),
        ("ONBOARDING_PUBLIC_URL", "https://pass.new.test"),
        ("COMMUNITY_RELAY_URL", "wss://relay.new.test"),
        ("GROUPS_RELAY_URL", "wss://groups-relay.new.test"),
        ("BUNKER_PUBLIC_RELAYS", "wss://bunker.new.test"),
        ("BLOSSOM_PUBLIC_DOMAIN", "blossom.new.test"),
        ("BLOSSOM_PUBLIC_URL", "https://blossom.new.test"),
        ("CHAT_PUBLIC_URL", "https://chat.new.test"),
        ("GIT_DOMAIN", "git.new.test"),
        ("GIT_PUBLIC_URL", "https://git.new.test"),
    ):
        assert env[key] == value, key
    assert "push.old.test" in env["SIGNER_ALSO_API_HOSTS"].split()
    assert "belfry.red.test" in env["SIGNER_ALSO_API_HOSTS"].split()
    assert env["SIGNER_ALSO_RELAY_HOSTS"].split()[0] == "relay.old.test"
    assert env["SIGNER_ALSO_BLOSSOM_HOSTS"] == "blossom.old.test"
    # nothing but the old name's own settings still names it; no secret went into the file
    text = (root / "infra" / ".env").read_text()
    assert SECRET not in text
    left = [ln.split("=")[0] for ln in text.splitlines() if "old.test" in ln]
    assert sorted(left) == [
        "ALSO_DOMAINS",
        "PUSH_PUBLIC_URL",
        "SIGNER_ALSO_API_HOSTS",
        "SIGNER_ALSO_BLOSSOM_HOSTS",
        "SIGNER_ALSO_RELAY_HOSTS",
    ]
    record = json.loads((root / "infra" / "data" / "setup" / "domains-switch.json").read_text())
    assert (record["from"], record["to"], record["by"]) == ("old.test", "new.test", "tester")
    assert len(record["history"]) == 1 and abs(record["at"] - time.time()) < 300
    assert run("domains").stdout.splitlines() == [
        "new.test  primary",
        "old.test  also answers (an older name of new.test)",
        "red.test  redirects to new.test",
    ]
    assert not log.exists() or "up -d" not in log.read_text()  # not applied

    # the way back: the same command with the old name
    r = run("domains", "primary", "old.test", "--yes", "--no-check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Moving this belfry from new.test to old.test." in r.stdout
    env = env_now()
    assert env["BELFRY_DOMAIN"] == "old.test" and env["NIP05_DOMAIN"] == "old.test"
    assert env["ALSO_DOMAINS"] == "new.test" and env["REDIRECT_DOMAINS"] == "red.test"
    assert env["MAIL_FROM"] == "belfry@old.test"
    assert env["PUSH_PUBLIC_URL"] == "https://push.old.test"  # where it always was
    for key in (
        "SITE_URL",
        "CONSOLE_URL",
        "COMMUNITY_RELAY_URL",
        "BUNKER_PUBLIC_RELAYS",
        "GIT_DOMAIN",
    ):
        assert env[key] == dict(ln.split("=", 1) for ln in ENV.splitlines())[key], key
    assert env["SIGNER_ALSO_BLOSSOM_HOSTS"] == "blossom.new.test"
    record = json.loads((root / "infra" / "data" / "setup" / "domains-switch.json").read_text())
    assert (record["from"], record["to"]) == ("new.test", "old.test")
    assert [(h["from"], h["to"]) for h in record["history"]] == [
        ("old.test", "new.test"),
        ("new.test", "old.test"),
    ]


def test_a_sender_that_is_not_at_the_old_domain_is_kept(box):
    run, env_now, root, home, _log = box
    _backup(home)
    (root / "infra" / ".env").write_text(ENV.replace("belfry@old.test", "hello@example.org"))
    r = run("domains", "primary", "new.test", "--yes", "--no-check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "keep their sender, hello@example.org" in r.stdout
    assert env_now()["MAIL_FROM"] == "hello@example.org"


def test_roles_from_the_command_line_and_the_proxys_file_at_apply(box):
    run, env_now, root, home, log = box
    # an older name is added, changed and removed on the server
    r = run("domains", "add", "older.test", "--also", "--no-check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert env_now()["ALSO_DOMAINS"] == "older.test"
    r = run("domains", "role", "new.test", "also", "--no-check")
    assert r.returncode == 0, r.stdout + r.stderr
    env = env_now()
    assert env["ALSO_DOMAINS"] == "older.test new.test" and env["REDIRECT_DOMAINS"] == "red.test"
    r = run("domains", "role", "older.test", "redirect")
    assert r.returncode == 0 and "stop working" in r.stdout
    env = env_now()
    assert env["ALSO_DOMAINS"] == "new.test" and env["REDIRECT_DOMAINS"] == "red.test older.test"
    r = run("domains", "add", "x.new.test", "--no-check")
    assert r.returncode != 0 and "sits under, or over" in r.stderr
    r = run("domains", "remove", "new.test")
    assert r.returncode == 0 and "stop working" in r.stdout and env_now()["ALSO_DOMAINS"] == ""
    assert run("domains", "role", "old.test", "also").returncode != 0
    assert run("domains", "role", "red.test", "primary").returncode != 0
    # the page's settings never carry an older name
    script = (root / "infra" / "scripts" / "belfry").read_text()
    keys = script.split("SETUP_KEYS=(")[1].split(")")[0]
    assert "BELFRY_REDIRECT_DOMAINS" in keys and "BELFRY_ALSO_DOMAINS" not in keys


# ── notifications for phones that know the belfry by its older name ─────────────────────────
def test_a_phone_is_told_about_the_belfry_under_the_name_it_knows(moved):
    from belfry_onboarding import push

    rsvc, ada, *_ = moved
    reg = rsvc.odoo
    plain = {
        "v": 1,
        "domain": "belfry.test",
        "type": "dm",
        "url": "https://chat.belfry.test/#/dm",
        "body": "New message",
    }
    old_phone = {"token": "t-old" + "x" * 20, "pubkey": pk(ada)}
    new_phone = {"token": "t-new" + "x" * 20, "pubkey": pk(ada)}
    for d in (old_phone, new_phone):
        reg.push_add(
            {
                **d,
                "platform": "fcm",
                "env": "",
                "key": "k",
                "app": "a",
                "name": "n",
                "partner_id": 1,
            },
            int(time.time()),
        )
    # registered before the belfry kept names: stamped at start with the name it had then
    assert push.for_device(rsvc, old_phone, plain) == plain
    push.stamp_domains(rsvc)
    assert reg.push_domain(old_phone["token"], pk(ada)) == "old.test"
    told = push.for_device(rsvc, old_phone, plain)
    assert told["domain"] == "old.test" and told["url"] == "https://chat.old.test/#/dm"
    assert told["body"] == "New message" and plain["domain"] == "belfry.test"  # a copy
    # an app that registered through the new name is told the new name
    reg.push_domain_set(new_phone["token"], pk(ada), "belfry.test")
    assert push.for_device(rsvc, new_phone, plain) == plain
    # registering again says which name the app used (the proxy's shim names the old one)
    import base64

    added = {
        "platform": "fcm",
        "env": "production",
        "app": "belfry-android",
        "token": new_phone["token"],
        "key": base64.b64encode(b"k" * 32).decode(),
    }
    token = domains.ARRIVED.set("old.test")
    try:
        assert push.devices(rsvc, pk(ada), {"add": added})["id"]
    finally:
        domains.ARRIVED.reset(token)
    assert push.for_device(rsvc, new_phone, plain)["domain"] == "old.test"
    # a name that is no longer one of the belfry's is not used
    rsvc.settings.also_domains = ""
    assert push.for_device(rsvc, old_phone, plain) == plain
    # stamping again changes nothing, and rows of devices that are gone are dropped
    reg.push_remove(old_phone["token"])
    push.stamp_domains(rsvc)
    assert (
        reg.push_domain(old_phone["token"], pk(ada)) == ""
        and reg.push_domain(new_phone["token"], pk(ada)) == "old.test"
    )


# ── the chat of an older name keeps being served there ──────────────────────────────────────
def test_the_chat_under_an_older_name_is_the_chat(m, monkeypatch):
    from belfry_onboarding import apps, appshome, passkeys

    m.settings.also_domains = "old.test"
    assert apps.home_uri(m, "https://chat.old.test/") == "https://chat.belfry.test/"
    assert apps.home_uri(m, "https://chat.old.test") == "https://chat.belfry.test"
    for other in (
        "https://chat.old.test.evil.test/",
        "https://old.test/chat/",
        "https://chat.elsewhere.test/",
        "http://chat.old.test/",
        "",
    ):
        assert apps.home_uri(m, other) == other
    monkeypatch.setattr(
        appshome, "installed", lambda d: [{"name": "chat", "title": "Chat", "about": ""}]
    )
    monkeypatch.setattr(apps, "state", lambda svc: {})
    # approved by being installed, named "Chat", and its sessions are chat sessions (devices)
    assert apps.own_app(m, "https://chat.belfry.test/") and apps.own_app(
        m, "https://chat.old.test/"
    )
    assert not apps.own_app(m, "https://chat.elsewhere.test/")
    assert apps.session_label(m, "https://chat.old.test/") == "Chat"
    row = {
        "application_name": "Chat · Safari on iPhone",
        "redirect_origin": "https://chat.old.test",
    }
    assert discovery.chat_session(m, row)
    assert not discovery.chat_session(m, {**row, "redirect_origin": "https://chat.elsewhere.test"})
    m.settings.also_domains = ""
    assert not apps.own_app(m, "https://chat.old.test/")
    assert not discovery.chat_session(m, row)
    # a passkey belongs to the name it was made under
    m.settings.also_domains = "old.test"
    assert passkeys.rp_id(m) == "belfry.test"
    assert passkeys.origins(m)[0] == "https://chat.belfry.test"
    token = domains.ARRIVED.set("old.test")
    try:
        assert passkeys.rp_id(m) == "old.test"
        assert passkeys.origins(m) == [
            "https://chat.old.test",
            "https://belfry.old.test",
            "https://pass.old.test",
        ]
    finally:
        domains.ARRIVED.reset(token)


def test_the_move_keeps_a_seed_that_is_unlocked_in_memory(box):
    run, env_now, root, home, _log = box
    _backup(home)
    (root / "infra" / ".env").write_text(ENV + "CUSTODY_SEED_DIR=/run/belfry\n")
    r = run("domains", "primary", "new.test", "--yes", "--no-check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert env_now()["CUSTODY_SEED_DIR"] == "/run/belfry"
