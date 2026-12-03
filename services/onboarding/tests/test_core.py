from __future__ import annotations

import datetime as dt
import json

import httpx
import pytest

from belfry_onboarding import core
from belfry_onboarding.nostr import hex_to_npub

from .conftest import (
    HOOK_TOKEN,
    TEST_SIGNER,
    authentik_only,
    seed_member,
)

# With Authentik every member gets a user there and a place in its participants group; a belfry
# on its own signer (BELFRY_TEST_SIGNER=belfry) has no Authentik and makes none of it.
AK = TEST_SIGNER == "keycast"
USERS = 1 if AK else 0


# (1) a membership -> one Authentik user, one source link, one Keycast preload, pass active
def test_a_membership_activates_everything(services, odoo, authentik, keycast):
    ids = seed_member(odoo)

    assert core.activate_free_pass(services, ids["pass"]) == "activated"

    p = odoo.get("belfry.pass", ids["pass"])
    partner = odoo.get("res.partner", ids["partner"])
    assert p["state"] == "active"
    assert p["tier"] == "member"
    assert partner["belfry_member_number"] == "0001"
    # a membership starts today and has no end until it is revoked
    assert p["date_start"] == core.today().isoformat()
    assert p["date_end"] == "2099-12-31"
    assert p["activated_at"]

    if AK:
        assert authentik.user_creates == 1
        assert authentik.connection_creates == 1
        user = authentik.users[0]
        assert user["username"] == "0001"
        assert user["path"] == "belfry/participants"
        assert user["attributes"] == {
            "belfry_member_number": "0001",
            "odoo_partner_id": ids["partner"],
        }
        assert authentik.connections[0] == {
            "pk": 1,
            "user": 1,
            "source": "pass-bridge",
            "identifier": "0001",
        }
        assert partner["belfry_authentik_user_id"] == 1
        assert p["authentik_user_id"] == 1
    else:  # no Authentik: nothing made there, nothing kept about it
        assert not partner["belfry_authentik_user_id"] and not p["authentik_user_id"]

    assert keycast.preloads == 1
    kc_user = keycast.users[f"odoo-partner-{ids['partner']}"]
    assert kc_user["username"] == "alice-example"  # their name, not the number (usernames.py)
    assert p["keycast_pubkey"] == kc_user["pubkey"]
    assert p["npub"] == partner["belfry_npub"] == hex_to_npub(kc_user["pubkey"])
    assert p["npub"].startswith("npub1")
    assert keycast.status[kc_user["pubkey"]] == "active"


def test_profile_published_with_name_and_address_only(services, odoo, keycast, relay):
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"

    by_kind = {e["kind"]: e for e in relay.events}
    assert sorted(by_kind) == [0, 3, 10002, 10050]
    ev = by_kind[0]
    partner = odoo.get("res.partner", ids["partner"])
    assert ev["pubkey"] == odoo.get("belfry.pass", ids["pass"])["keycast_pubkey"]
    assert json.loads(ev["content"]) == {
        "name": partner["name"],
        "display_name": partner["name"],
        "nip05": "alice-example@belfry.local",
        "picture": f"{services.settings.public_url}/avatar/{ev['pubkey']}.png",
    }
    # empty follow list; both relay lists name the community relay (RELAY_URL without a public one)
    assert by_kind[3]["tags"] == []
    assert by_kind[10002]["tags"] == [["r", relay.url]]
    assert by_kind[10050]["tags"] == [["relay", relay.url]]
    # NIP-42: the challenge was signed with the same key, and every signature went through Keycast
    assert len(relay.auth_events) == 4
    assert [e["kind"] for e in keycast.signed if e["kind"] != 22242] == [0, 3, 10002, 10050]
    # the Keycast user token was used for this only and not written anywhere
    assert "ucan-token" not in json.dumps(odoo.tables["belfry.pass"])


def test_starter_events_use_the_public_relay_and_never_overwrite(services, odoo, keycast, relay):
    services.settings.community_relay_public_url = "wss://relay.belfry.test"
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    by_kind = {e["kind"]: e for e in relay.events}
    assert by_kind[10002]["tags"] == [["r", "wss://relay.belfry.test"]]
    assert by_kind[10050]["tags"] == [["relay", "wss://relay.belfry.test"]]

    # the participant's own follow list stays; the backfill only adds what is missing
    pubkey = by_kind[0]["pubkey"]
    relay.events = [e for e in relay.events if e["kind"] != 10050]
    relay.events = [
        {**e, "tags": [["p", "ab" * 32]]} if e["kind"] == 3 else e for e in relay.events
    ]
    assert core.publish_starter_events(services) == {"published": {"0001": [10050]}}
    follows = [e for e in relay.events if e["kind"] == 3]
    assert len(follows) == 1 and follows[0]["tags"] == [["p", "ab" * 32]]
    assert [e["kind"] for e in relay.events if e["pubkey"] == pubkey].count(10050) == 1
    assert core.publish_starter_events(services) == {"published": {"0001": []}}


def test_profile_carries_the_default_avatar_and_the_backfill_adds_it(services, odoo, relay):
    services.settings.public_url = "https://pass.belfry.test"
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    profile = next(e for e in relay.events if e["kind"] == 0)
    pubkey = profile["pubkey"]
    picture = f"https://pass.belfry.test/avatar/{pubkey}.png"
    assert json.loads(profile["content"])["picture"] == picture

    # a profile the participant wrote without a picture: the backfill adds it, keeps the rest
    own = {"name": "Al", "about": "hi", "website": "https://al.example"}
    relay.events = [e for e in relay.events if e["kind"] != 0] + [
        {**profile, "content": json.dumps(own), "created_at": 2_000_000_000, "tags": [["x", "1"]]}
    ]
    assert core.publish_starter_events(services) == {"published": {"0001": [0]}}
    latest = max((e for e in relay.events if e["kind"] == 0), key=lambda e: e["created_at"])
    assert json.loads(latest["content"]) == {**own, "picture": picture}
    assert latest["tags"] == [["x", "1"]] and latest["created_at"] == 2_000_000_001
    # with a picture of their own nothing is touched
    assert core.publish_starter_events(services) == {"published": {"0001": []}}


def test_relay_failure_does_not_block_activation(services, odoo, relay):
    relay.fail = True
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    assert relay.events == []


def test_no_relay_configured_skips_profile(services, odoo, keycast):
    services.relay = None
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    assert keycast.signed == []


@authentik_only
def test_activation_survives_authentik_refusing_the_source_link(services, odoo, authentik, keycast):
    """authentik 2026.8.5 rejects API-created source connections; activation must still complete."""
    authentik.reject_connections = True
    ids = seed_member(odoo)

    assert core.activate_free_pass(services, ids["pass"]) == "activated"

    assert authentik.user_creates == 1
    assert authentik.connection_creates == 0
    assert keycast.preloads == 1
    assert odoo.get("belfry.pass", ids["pass"])["state"] == "active"


# (2) the same webhook replayed three times -> no additional creates, same npub
def test_activation_resumes_after_partial_failure(services, odoo, authentik, keycast):
    """Authentik user created, then Keycast fails: the retry creates no second user or link."""
    ids = seed_member(odoo)
    preload = keycast.preload_route
    original = preload.side_effect
    preload.side_effect = lambda request: httpx.Response(500, json={"error": "boom"})
    with pytest.raises(httpx.HTTPStatusError):
        core.activate_free_pass(services, ids["pass"])
    assert authentik.user_creates == USERS
    assert odoo.get("belfry.pass", ids["pass"])["state"] == "pending"

    preload.side_effect = original
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    assert authentik.user_creates == USERS
    assert authentik.connection_creates == USERS
    assert keycast.preloads == 1
    assert odoo.get("belfry.pass", ids["pass"])["state"] == "active"


# (3) unpaid or pending transaction -> nothing created
# (4) refund -> pass revoked, Keycast suspended
# (5) a second active pass for the same partner keeps Keycast active when the first is revoked
def test_revoking_keeps_keycast_active_with_second_active_pass(services, odoo, keycast):
    first = seed_member(odoo)
    assert core.activate_free_pass(services, first["pass"]) == "activated"
    second = seed_member(odoo, partner_id=first["partner"])
    assert core.activate_free_pass(services, second["pass"]) == "activated"
    # same partner, same key (the own signer's client reads an account that exists and asks
    # for a new one only once)
    assert keycast.preloads == (2 if AK else 1) and len(keycast.users) == 1

    assert core.revoke_pass(services, first["pass"], "steward") == "revoked"
    assert odoo.get("belfry.pass", first["pass"])["state"] == "revoked"
    assert odoo.get("belfry.pass", second["pass"])["state"] == "active"
    pubkey = odoo.get("belfry.pass", first["pass"])["keycast_pubkey"]
    assert keycast.status[pubkey] == "active"
    assert (pubkey, "suspended") not in keycast.status_calls


# (6) expiry job expires only passes with date_end < today
def test_expire_only_passes_past_date_end(services, odoo, keycast, monkeypatch):
    fake_today = dt.date(2027, 1, 28)
    monkeypatch.setattr(core, "today", lambda: fake_today)
    a = seed_member(odoo, sold_end="2027-01-26")
    core.activate_free_pass(services, a["pass"])
    b = seed_member(odoo, sold_end="2027-01-31")
    core.activate_free_pass(services, b["pass"])
    c = seed_member(odoo, sold_end="2027-01-27")  # still pending (never activated)
    assert odoo.get("belfry.pass", a["pass"])["date_end"] == "2027-01-26"

    result = core.expire(services)
    assert result["expired"] == [odoo.get("belfry.pass", a["pass"])["id"]]
    pa, pb = odoo.get("belfry.pass", a["pass"]), odoo.get("belfry.pass", b["pass"])
    assert pa["state"] == "expired" and pa["revoke_reason"] == "expiry" and pa["revoked_at"]
    assert pb["state"] == "active"
    assert keycast.status[pa["keycast_pubkey"]] == "suspended"
    assert keycast.status[pb["keycast_pubkey"]] == "active"
    assert odoo.get("belfry.pass", c["pass"])["state"] == "pending"
    # running it again changes nothing
    assert core.expire(services) == {"expired": []}


def test_reconcile_endpoint_requires_token(client):
    assert client.post("/admin/reconcile").status_code == 401
    r = client.post(f"/admin/reconcile?token={HOOK_TOKEN}")
    assert r.status_code == 200 and r.json() == {
        "participants": {"members": 0, "added": [], "removed": []} if AK else None,
        "tokens": {},
    }


@authentik_only
def test_existing_authentik_user_found_by_email_is_reused(services, odoo, authentik):
    authentik.users.append(
        {"pk": 7, "username": "alice", "email": "alice@example.com", "attributes": {}}
    )
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    assert authentik.user_creates == 0
    assert authentik.connection_creates == 1
    assert authentik.connections[0]["user"] == 7
    assert odoo.get("belfry.pass", ids["pass"])["authentik_user_id"] == 7


def test_keycast_client_sends_tenant_host_header(router):
    from belfry_onboarding.clients.keycast import KeycastClient

    route = router.post("http://keycast.test/api/admin/preload-user").mock(
        return_value=httpx.Response(200, json={"pubkey": "ab" * 32, "token": "t"})
    )
    KeycastClient("http://keycast.test", "a", "s", tenant_domain="belfry.example").preload_user(
        "odoo-partner-1", "0001", "Alice"
    )
    assert route.calls.last.request.headers["host"] == "belfry.example"
    assert route.calls.last.request.headers["authorization"] == "Bearer a"


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_npub_encoding_known_vector():
    # Test vector from NIP-19
    hex_pk = "7e7e9c42a91bfef19fa929e5fda1b72e0ebc1a4c1141673e2794234d86addf4e"
    assert hex_to_npub(hex_pk) == "npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptg"


# -- self-custody (Keycast patch 0012) -------------------------------------------------------------


def test_key_changed_moves_the_pass_and_the_whitelist(services, odoo, keycast, whitelist, client):
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    p = odoo.get("belfry.pass", ids["pass"])
    old, new = p["keycast_pubkey"], "ab" * 32
    vine = f"odoo-partner-{ids['partner']}"

    assert client.post("/hooks/keycast/key-changed", json={}).status_code == 401
    r = client.post(
        f"/hooks/keycast/key-changed?token={HOOK_TOKEN}",
        json={"vine_id": vine, "old_pubkey": old, "new_pubkey": old},
    )
    assert r.json() == {"result": "took_custody"} and p["keycast_pubkey"] == old

    r = client.post(
        f"/hooks/keycast/key-changed?token={HOOK_TOKEN}",
        json={"vine_id": vine, "old_pubkey": old, "new_pubkey": new},
    )
    assert r.json() == {"result": "moved"}
    assert p["keycast_pubkey"] == new and p["npub"] == hex_to_npub(new)
    assert odoo.get("res.partner", ids["partner"])["belfry_npub"] == hex_to_npub(new)
    rendered = whitelist.config_path.read_text()
    assert new in rendered and old not in rendered

    bad = client.post(
        f"/hooks/keycast/key-changed?token={HOOK_TOKEN}",
        json={"vine_id": "vine-1", "old_pubkey": old, "new_pubkey": new},
    )
    assert bad.status_code == 400


# -- derived keys and recovery (Keycast patch 0014) ------------------------------------------------


def test_activation_passes_the_key_version(services, odoo, keycast):
    ids = seed_member(odoo)
    odoo.get("res.partner", ids["partner"])["belfry_key_version"] = 2
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    assert keycast.preload_bodies[-1]["key_version"] == 2


def test_restore_keys_recreates_accounts_with_the_same_npubs(services, odoo, keycast, client):
    keycast.derived = True
    a = seed_member(odoo)
    assert core.activate_free_pass(services, a["pass"]) == "activated"
    pa = odoo.get("belfry.pass", a["pass"])
    odoo.get("res.partner", a["partner"])["belfry_key_custody"] = "belfry"

    # a second participant moved to their own key
    bob = odoo.add("res.partner", name="Bob Example", email="bob@example.com")
    b = seed_member(odoo, partner_id=bob)
    assert core.activate_free_pass(services, b["pass"]) == "activated"
    pb = odoo.get("belfry.pass", b["pass"])
    own = "cd" * 32
    core.key_changed(services, f"odoo-partner-{b['partner']}", pb["keycast_pubkey"], own)
    assert odoo.get("res.partner", b["partner"])["belfry_key_custody"] == "self"

    # Keycast's database is lost
    keycast.users.clear()
    keycast.status.clear()
    report = core.restore_keys(services)
    assert report["partners"] == {
        odoo.get("res.partner", a["partner"])["belfry_member_number"]: "ok",
        odoo.get("res.partner", b["partner"])["belfry_member_number"]: "own_key",
    }
    assert keycast.users[f"odoo-partner-{a['partner']}"]["pubkey"] == pa["keycast_pubkey"]
    assert keycast.users[f"odoo-partner-{b['partner']}"]["pubkey"] == own
    assert keycast.preload_bodies[-1].get("pubkey") in (own, None)
    # running it again changes nothing
    assert core.restore_keys(services) == report


def test_restore_keys_reports_a_random_key_that_cannot_come_back(services, odoo, keycast):
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"  # sequential = "random"
    keycast.users.clear()
    keycast.derived = True
    report = core.restore_keys(services)
    assert list(report["partners"].values()) == ["mismatch"]


# -- joining with an own key (invite page) ---------------------------------------------------------


def own_key_proof(path: str = "/belfry/invite/tok") -> tuple[str, str]:
    """A key of the participant's own and the NIP-98 event the invite page has them sign."""
    from coincurve import PrivateKey

    from belfry_onboarding.blossom import event_id

    key = PrivateKey()
    pubkey = key.public_key_xonly.format().hex()
    event = {
        "pubkey": pubkey,
        "created_at": 1800000000,
        "kind": 27235,
        "tags": [["u", f"https://shop.example{path}"], ["method", "POST"]],
        "content": "Join Open Source Village with this key",
    }
    event["id"] = event_id(event)
    event["sig"] = key.sign_schnorr(bytes.fromhex(event["id"])).hex()
    return pubkey, json.dumps(event)


def seed_own_key_pass(odoo, ids: dict, pubkey: str, proof: str) -> None:
    odoo.get("belfry.pass", ids["pass"]).update(own_pubkey=pubkey, own_pubkey_proof=proof)


def test_own_key_gets_a_keyless_account_and_no_profile(services, odoo, keycast, relay, whitelist):
    ids = seed_member(odoo)
    pubkey, proof = own_key_proof()
    seed_own_key_pass(odoo, ids, pubkey, proof)

    assert core.activate_free_pass(services, ids["pass"]) == "activated"

    p = odoo.get("belfry.pass", ids["pass"])
    partner = odoo.get("res.partner", ids["partner"])
    assert keycast.preload_bodies[-1]["pubkey"] == pubkey
    assert p["keycast_pubkey"] == pubkey
    assert p["npub"] == partner["belfry_npub"] == hex_to_npub(pubkey)
    assert partner["belfry_key_custody"] == "self"
    assert keycast.status[pubkey] == "active"
    # Belfry cannot sign for the key: no profile, no relay or follow lists
    assert relay.events == []
    assert keycast.signed == []
    assert pubkey in whitelist.config_path.read_text()


def test_own_key_with_a_tampered_proof_stops_the_activation(services, odoo, keycast):
    ids = seed_member(odoo)
    pubkey, proof = own_key_proof()
    other, _ = own_key_proof()
    seed_own_key_pass(odoo, ids, other, proof)  # the proof is for another key

    with pytest.raises(RuntimeError, match="does not hold"):
        core.activate_free_pass(services, ids["pass"])
    assert keycast.preloads == 0
    assert odoo.get("belfry.pass", ids["pass"])["state"] == "pending"


def test_starter_events_skip_participants_with_their_own_key(services, odoo, keycast, relay):
    ids = seed_member(odoo)
    pubkey, proof = own_key_proof()
    seed_own_key_pass(odoo, ids, pubkey, proof)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"

    assert core.publish_starter_events(services) == {"published": {}}
    assert relay.events == []


def test_concurrent_activation_runs_once(services, odoo, authentik, keycast, monkeypatch):
    """Two activations of the same pass at once (an admin's click and an accepted invite): one
    activation, one link."""
    import threading
    import time

    ids = seed_member(odoo)
    links = []
    login_link = core._login_link

    def slow_login_link(svc):
        links.append(svc)
        time.sleep(0.05)  # widen the window between reading the pass and writing it
        return login_link(svc)

    monkeypatch.setattr(core, "_login_link", slow_login_link)
    results = []

    def run():
        results.append(core.activate_free_pass(services, ids["pass"]))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["activated", "already_active"]
    assert len(links) == 1
    assert odoo.get("belfry.pass", ids["pass"])["state"] == "active"
