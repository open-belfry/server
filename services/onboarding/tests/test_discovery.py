"""What an app needs to connect: /.well-known/belfry.json, /api/me and CORS of /api/*."""

from __future__ import annotations

import pytest
from coincurve import PrivateKey

from belfry_onboarding.nostr import hex_to_npub

from .test_holder_invites import BASE, get, holder, nip98


def test_discovery_document(services, client, monkeypatch):
    s = services.settings
    s.public_url, s.site_url = BASE, "https://belfry.test"
    s.odoo_public_url = "https://shop.belfry.test"
    s.community_relay_public_url = "wss://relay.belfry.test"
    s.groups_relay_public_url = "wss://groups-relay.belfry.test"
    s.bunker_relays = "wss://bunker.belfry.test"
    s.blossom_public_url = "https://blossom.belfry.test/"
    s.git_public_url = "https://git.belfry.test"
    s.nip05_domain = "belfry.test"
    monkeypatch.setenv("COMMUNITY_APPS", "Chat|https://chat.belfry.test|Messages;Bad|ftp://x|")

    r = client.get("/.well-known/belfry.json", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"
    doc = r.json()
    assert doc["belfry"] == 1 and doc["name"] == "Open Source Village"
    assert doc["domain"] == "belfry.test" and doc["site"] == "https://belfry.test"
    assert doc["relays"] == {
        "community": "wss://relay.belfry.test",
        "groups": "wss://groups-relay.belfry.test",
        "signer": ["wss://bunker.belfry.test"],
    }
    assert doc["blossom"] == "https://blossom.belfry.test"
    assert doc["git"] == "https://git.belfry.test"
    assert doc["api"]["me"] == BASE + "/api/me"
    assert doc["api"]["invite_offer"] == "https://shop.belfry.test/belfry/api/invites/{token}"
    assert doc["apps"] == [
        {"name": "Chat", "url": "https://chat.belfry.test", "description": "Messages"}
    ]
    assert doc["skills"]["steward"] == BASE + "/skills/steward.md"


def test_expenses_are_named_only_where_the_belfry_has_them(services):
    """docs/expenses.md §5: absent = apps don't offer to turn them on; off by default."""
    from belfry_onboarding import discovery

    off = discovery.document(services.settings)
    assert "expenses" not in off and "expenses" not in off["skills"] and "todos" in off["skills"]
    services.settings.expenses = True
    on = discovery.document(services.settings)
    assert on["expenses"] is True and on["skills"]["expenses"].endswith("/skills/expenses.md")


@pytest.mark.parametrize(
    ("text", "on"),
    [(None, False), ("", False), ("0", False), ("1", True), (" 1 ", True), ("maybe", False)],
)
def test_the_expenses_setting_is_text(monkeypatch, text, on):
    """Docker passes text, an empty one too: nothing written there stops the service."""
    from belfry_onboarding.settings import Settings

    monkeypatch.delenv("EXPENSES", raising=False)
    if text is not None:
        monkeypatch.setenv("EXPENSES", text)
    assert Settings(HOOK_TOKEN="x", _env_file=None).expenses is on


def test_bunker_links_are_named_only_where_they_can_work(services):
    """remote_apps.bunker: the belfry's own register (the endpoint and its Hub are only there)
    and a bunker relay to put in the link."""
    from belfry_onboarding import discovery

    s = services.settings
    s.nip05_domain, s.bunker_relays = "belfry.test", "wss://bunker.belfry.test"
    s.register_mode = "belfry"
    assert discovery.document(s)["remote_apps"] == {"bunker": True}
    s.register_mode = "odoo"  # Odoo as the register: POST /remote-apps/bunker answers 409
    assert discovery.document(s)["remote_apps"] == {"bunker": False}
    s.register_mode = "belfry"
    s.bunker_relays, s.nip05_domain = "", ""  # no relay a link could name
    assert discovery.document(s)["remote_apps"] == {"bunker": False}


def test_skills_are_served_by_name(services, client):
    services.settings.site_url = "https://belfry.test"
    r = client.get("/skills/steward.md")
    assert r.status_code == 200 and "steward" in r.text
    # no "belfry-" in the URL (Xavier, 2026-11-17): the long names redirect to the short ones
    r = client.get("/skills/belfry-steward.md", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/skills/steward.md"
    assert "<domain>" not in r.text  # filled in with the deployment's domain
    assert client.get("/skills/visitor.md").text == client.get("/skill.md").text
    assert client.get("/skills/nope.md").status_code == 404
    assert client.get("/skills/..%2Fsecrets.md").status_code == 404


def test_me_for_a_member(services, odoo, client, keycast):
    key, partner = holder(services, odoo)
    pk = key.public_key_xonly.format().hex()
    for u in keycast.users.values():
        if u["pubkey"] == pk:
            u["username"] = "ana"  # the address is the signer's username, not the member number
    odoo.tables["res.partner"][partner]["belfry_member_number"] = "OSV-0042"
    for p in odoo.tables["belfry.pass"].values():
        p["cashu_amount"] = 350  # a week's tokens, minted at activation
    services.settings.nip05_domain = "belfry.test"
    r = get(client, key, "/api/me")
    assert r.status_code == 200, r.text
    me = r.json()
    pubkey = key.public_key_xonly.format().hex()
    assert me["pubkey"] == pubkey and me["npub"] == hex_to_npub(pubkey)
    assert me["member"] is True and me["steward"] is False
    assert me["nip05"] in ("ana@belfry.test", "osv-0042@belfry.test")
    assert [(p["state"], p["tier"]) for p in me["passes"]] == [("active", "week")]
    assert me["passes"][0]["tokens"] == 350


def test_me_for_a_steward(services, odoo, client, authentik):
    key, _ = holder(services, odoo, authentik, steward_group=True)
    assert get(client, key, "/api/me").json()["steward"] is True


def test_me_for_an_order_with_ones_own_key_and_for_a_stranger(services, odoo, client):
    services.settings.public_url = BASE
    key = PrivateKey()
    partner = odoo.add("res.partner", name="Dana", email="dana@example.org")
    odoo.add(
        "belfry.pass",
        partner_id=partner,
        tier="day",
        state="pending",
        own_pubkey=key.public_key_xonly.format().hex(),
    )
    me = get(client, key, "/api/me").json()
    assert me["member"] is False and me["nip05"] is None
    assert [(x["state"], x["tier"]) for x in me["passes"]] == [("pending", "day")]

    stranger = get(client, PrivateKey(), "/api/me").json()
    assert stranger["member"] is False and stranger["passes"] == []


def test_me_needs_a_valid_signature(services, client):
    services.settings.public_url = BASE
    assert client.get("/api/me").status_code == 401
    key = PrivateKey()
    wrong_url = nip98(key, BASE + "/api/invites")
    r = client.get("/api/me", headers={"Authorization": wrong_url})
    assert r.status_code == 401 and r.json()["error"] == "unauthorized"
    auth = nip98(key, BASE + "/api/me")
    assert client.get("/api/me", headers={"Authorization": auth}).status_code == 200
    assert client.get("/api/me", headers={"Authorization": auth}).status_code == 200  # again: a read


def test_cors_of_the_api_for_configured_origins(services, odoo, client):
    origin = "http://localhost:5173"
    preflight = {"Origin": origin, "Access-Control-Request-Method": "POST"}
    assert client.options("/api/invites", headers=preflight).status_code == 403  # off by default
    r = client.get("/api/me", headers={"Origin": origin})
    assert "access-control-allow-origin" not in r.headers

    services.settings.api_cors_origins = "https://app.test, " + origin
    r = client.options(
        "/api/invites", headers={**preflight, "Access-Control-Request-Headers": "authorization"}
    )
    assert r.status_code == 204
    assert r.headers["access-control-allow-origin"] == origin
    assert "Authorization" in r.headers["access-control-allow-headers"]
    # answers and errors alike, so the page can read why
    r = client.get("/api/me", headers={"Origin": origin})
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == origin
    r = client.get("/api/me", headers={"Origin": "https://elsewhere.test"})
    assert "access-control-allow-origin" not in r.headers
    # other paths are not affected
    r = client.get("/health", headers={"Origin": origin})
    assert "access-control-allow-origin" not in r.headers

    services.settings.api_cors_origins = "*"
    r = client.get("/api/me", headers={"Origin": "https://anywhere.test"})
    assert r.headers["access-control-allow-origin"] == "*"


def test_the_community_s_own_domain_may_call_the_api(settings):
    """The installed apps (the chat) live at https://<domain>/<name>/: their calls to pass.<domain>
    (guest links, follows, sessions) must pass CORS."""
    from belfry_onboarding.discovery import allowed_origin

    settings.nip05_domain = "belfry.test"
    assert allowed_origin(settings, "https://belfry.test") == "https://belfry.test"
    assert allowed_origin(settings, "https://evil.test") is None
    assert allowed_origin(settings, "http://belfry.test") is None


def test_the_sender_of_the_belfrys_mails(monkeypatch, tmp_path):
    """UI-91: `mail.from` is the bare address codes come from; absent without a mail provider.
    Values as the environment gives them: text."""
    from belfry_onboarding import discovery
    from belfry_onboarding.settings import Settings

    def doc(**env):
        for k in ("SMTP_HOST", "MAIL_FROM"):
            monkeypatch.delenv(k, raising=False)
        monkeypatch.setenv("REGISTER_PATH", str(tmp_path / "register.sqlite"))
        monkeypatch.setenv("NIP05_DOMAIN", "belfry.test")
        monkeypatch.setenv("HOOK_TOKEN", "hook")
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        return discovery.document(Settings(_env_file=None))

    assert "mail" not in doc()
    assert "mail" not in doc(SMTP_HOST="mailpit", MAIL_FROM="belfry@belfry.test")
    assert doc(SMTP_HOST="smtp.resend.com")["mail"] == {"from": "belfry@belfry.test"}
    assert doc(SMTP_HOST="smtp.resend.com", MAIL_FROM="hello@village.example")["mail"] == {
        "from": "hello@village.example"
    }
    named = doc(SMTP_HOST="smtp.lettermint.co", MAIL_FROM="Village Hall <hello@village.example>")
    assert named["mail"] == {"from": "hello@village.example"}


def test_the_sender_is_in_the_served_document(services, client):
    s = services.settings
    s.nip05_domain, s.smtp_host, s.mail_from = "belfry.test", "smtp.resend.com", ""
    assert client.get("/.well-known/belfry.json").json()["mail"] == {"from": "belfry@belfry.test"}
    s.smtp_host = "mailpit"
    assert "mail" not in client.get("/.well-known/belfry.json").json()
