"""Sign in to an app as name@domain (sessions.py): by NIP-17 DM and over HTTPS."""

from __future__ import annotations

import json

import pytest
from coincurve import PrivateKey

from belfry_onboarding import apps, nostr, sessions, steward

from .test_holder_invites import BASE, nip98, post


@pytest.fixture
def member(services, odoo, authentik, keycast):
    services.settings.public_url = BASE
    services.settings.belfry_nsec = PrivateKey().secret.hex()
    authentik.groups["belfry-stewards"] = {"pk": "0000-stewards", "members": set()}
    made = steward.add_steward(services, "ana@example.org", "Ana")
    p = odoo.tables["belfry.pass"][made["pass"]["pass_id"]]
    vine = f"odoo-partner-{p['partner_id']}"
    keycast.users[vine]["username"] = "ana"
    return {
        "pubkey": p["keycast_pubkey"],
        "email": "ana@example.org",
        "partner": p["partner_id"],
        "name": "Ana",
    }


CHAT = "https://chat.example.org/"
CAL = "https://calendar.example.org/app"


def approve(services, member, uri, name=""):
    from belfry_onboarding import console

    console._admins["at"] = 0.0
    apps.forget()
    apps.decide(services, member, uri, name, True)


def nip05(services, name="ana"):
    return f"{name}@{services.settings.nip05_domain}"


def test_unwrap_and_wrap_round_trip():
    a, b = PrivateKey(), PrivateKey()
    bpk = b.public_key_xonly.format().hex()
    w = sessions.wrap_dm(a.secret, bpk, "hello", [["client", "Chat"]])
    assert w["kind"] == 1059 and ["p", bpk] in w["tags"]
    assert w["pubkey"] != a.public_key_xonly.format().hex()
    sender, rumor = sessions.unwrap(b.secret, w)
    assert sender == a.public_key_xonly.format().hex() and rumor["content"] == "hello"
    with pytest.raises(ValueError):
        sessions.unwrap(PrivateKey().secret, w)


def test_sign_in_by_dm(services, odoo, keycast, member, client):
    approve(services, member, CHAT, "Chat")
    belfry = PrivateKey(bytes.fromhex(services.settings.belfry_nsec))
    session = PrivateKey()
    spk = session.public_key_xonly.format().hex()
    s = client.app.state.sessions

    def say(text, tags=()):
        w = sessions.wrap_dm(
            session.secret, belfry.public_key_xonly.format().hex(), text, list(tags)
        )
        sender, rumor = sessions.unwrap(belfry.secret, w)
        assert sender == spk
        text, tags = s.answer_dm(sender, rumor)
        # the reply is readable by the session key only
        _, back = sessions.unwrap(session.secret, sessions.wrap_dm(belfry.secret, spk, text, tags))
        return back["content"], back["tags"]

    text, tags = say(
        json.dumps({"nip05": nip05(services), "app": CHAT}),
    )
    # the address behind the name is never told (ONB-100)
    assert ["belfry", "code_sent"] in tags and "example.org" not in text
    code = odoo.mailed_codes["ana@example.org"]
    text, tags = say("000000")
    assert ["belfry", "error"] in tags and "not right" in text
    text, tags = say(f"Here it is: {code}")
    assert ["belfry", "open"] in tags
    bunker = next(t[1] for t in tags if t[0] == "bunker")
    assert bunker == keycast.bunkers[-1]["bunker_url"]
    # an app from elsewhere that an admin named "Chat" is called by its address in the signer:
    # that name is kept for the belfry's own chat (docs/sealed.md §6, apps.session_label)
    assert keycast.bunkers[-1]["app_name"] == "chat.example.org"
    assert keycast.bunkers[-1]["pubkey"] == member["pubkey"]
    # the session key never lands in the registry as the member's key
    assert odoo.tables["res.partner"][member["partner"]].get("belfry_verified_pubkey") != spk


def test_sign_in_over_https(services, odoo, keycast, member, client):
    approve(services, member, CAL)
    key = PrivateKey()
    r = post(client, key, "/api/session", {"nip05": nip05(services), "app": CAL})
    assert r.status_code == 200 and r.json()["state"] == "code_sent"
    assert post(client, key, "/api/session/verify", {"code": "111111"}).status_code == 422
    code = odoo.mailed_codes["ana@example.org"]
    r = post(client, key, "/api/session/verify", {"code": code})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["state"] == "open" and data["npub"] == nostr.hex_to_npub(member["pubkey"])
    assert data["bunker_url"].startswith("bunker://")
    # another key can't use this request
    assert post(client, PrivateKey(), "/api/session/verify", {"code": code}).status_code == 410


def test_other_domains_and_bad_requests(services, member, client):
    key = PrivateKey()
    r = post(client, key, "/api/session", {"nip05": "ana@elsewhere.example", "app": CHAT})
    assert r.status_code == 404
    r = post(client, key, "/api/session", {"nip05": nip05(services), "app": "Chat"})
    assert r.status_code == 422 and r.json()["error"] == "app_address"
    r = post(client, key, "/api/session", {"nip05": "not an address"})
    assert r.status_code == 422
    assert client.post("/api/session", json={"nip05": nip05(services)}).status_code == 401


def test_a_name_nobody_has_reads_the_same_and_mails_nothing(
    services, odoo, member, client, monkeypatch
):
    """ONB-103, field by field: every answer to ``ana`` (a member) and ``nobody``."""
    body = {"app": "sh.belfry.app://connect", "client": "belfry-ios"}

    def told(r, name):
        head = {k: v for k, v in r.headers.items() if k != "content-length"}
        return r.status_code, head, json.loads(r.text.replace(name, "NAME"))

    def walk(name):
        key, out = PrivateKey(), []
        out.append(post(client, key, "/api/session", {**body, "nip05": nip05(services, name)}))
        for n in range(6):  # five tries, then expired
            out.append(post(client, key, "/api/session/verify", {"code": f"00000{n}"}))
        for _ in range(5):  # and the limit on one name
            asked = {**body, "nip05": nip05(services, name)}
            out.append(post(client, PrivateKey(), "/api/session", asked))
        out.append(post(client, PrivateKey(), "/api/session/verify", {"code": "000000"}))
        return [told(r, name) for r in out]

    ana, nobody = walk("ana"), walk("nobody")
    assert ana == nobody
    assert [a[0] for a in ana] == [200, *[422] * 5, 410, *[200] * 4, 429, 410]
    assert [a[2].get("tries_left") for a in ana[1:6]] == [4, 3, 2, 1, 0]
    assert ana[0][2] == {
        "state": "code_sent",
        "to": nip05(services, "NAME"),
        "nip05": nip05(services, "NAME"),
    }
    assert set(odoo.mailed_codes) == {"ana@example.org"}
    # a mail that can't leave, or a lookup that fails, changes nothing either
    monkeypatch.setattr(sessions.Sessions, "_member", lambda *_a: 1 / 0)
    r = post(client, PrivateKey(), "/api/session", {**body, "nip05": nip05(services, "ben")})
    assert told(r, "ben") == ana[0]


def test_the_answer_does_not_wait_for_the_lookup_or_the_mail(services, odoo, monkeypatch):
    import threading

    from belfry_onboarding import usernamecode

    monkeypatch.setattr(usernamecode, "IN_BACKGROUND", True)
    found, sent = threading.Event(), threading.Event()
    ask = usernamecode.Ask(lambda: found.wait(5) and "ana", lambda who: sent.wait(5))
    assert not found.is_set()  # made while the lookup still runs
    found.set()
    assert ask.who() == "ana" and not sent.is_set()  # nor does the code step wait for the mail
    sent.set()


def test_an_app_nobody_approved_gets_no_session(
    services, odoo, keycast, relay, authentik, member, client
):
    # Bob is a member, not an admin: the right code sends the admins a request, signed by Bob
    made = steward.add_steward(services, "bob@example.org", "Bob")
    bob_pk = next(u["pk"] for u in authentik.users if u.get("email") == "bob@example.org")
    authentik.groups["belfry-stewards"]["members"].discard(bob_pk)
    from belfry_onboarding import console

    console._admins.update(at=0.0)
    apps.forget()
    bob_pid = odoo.tables["belfry.pass"][made["pass"]["pass_id"]]["partner_id"]
    keycast.users[f"odoo-partner-{bob_pid}"]["username"] = "bob"
    assert not apps.is_admin(services, {"email": "bob@example.org"})
    key = PrivateKey()
    r = post(client, key, "/api/session", {"nip05": nip05(services, "bob"), "app": CHAT})
    assert r.status_code == 200
    r = post(client, key, "/api/session/verify", {"code": odoo.mailed_codes["bob@example.org"]})
    assert r.status_code == 403 and r.json()["error"] == "app_not_approved"
    req = [e for e in relay.events if e["kind"] == apps.REQUEST]
    assert len(req) == 1 and ["r", CHAT] in req[0]["tags"]


def test_the_phone_app_signs_in_without_a_browser(services, odoo, keycast, member, client):
    key = PrivateKey()
    body = {"nip05": nip05(services), "app": "sh.belfry.app://connect", "client": "belfry-android"}
    r = post(client, key, "/api/session", body)
    assert r.status_code == 200 and r.json()["state"] == "code_sent"
    r = post(client, key, "/api/session/verify", {"code": "000000"})
    assert r.status_code == 422 and r.json()["error"] == "wrong_code"
    assert r.json()["tries_left"] >= 1
    code = odoo.mailed_codes["ana@example.org"]
    r = post(client, key, "/api/session/verify", {"code": code})
    assert r.status_code == 200 and r.json()["state"] == "open", r.text


def test_a_signer_that_does_not_answer_is_not_an_own_key(services, odoo, keycast, member, client):
    key = PrivateKey()
    body = {"nip05": nip05(services), "app": "sh.belfry.app://connect", "client": "belfry-ios"}
    assert post(client, key, "/api/session", body).status_code == 200

    def down(*_a, **_k):
        raise RuntimeError("connection refused")

    services.keycast.create_bunker = down
    r = post(client, key, "/api/session/verify", {"code": odoo.mailed_codes["ana@example.org"]})
    assert r.status_code == 503 and r.json()["error"] == "signer"


def test_the_phone_app_says_what_device_it_is(services, odoo, keycast, member, client):
    """``device`` with the call that makes the session; nothing usable sent: the system its
    requests tell, else the app's name alone. Never an error."""
    app = "sh.belfry.app://connect"
    ua = {"User-Agent": "Belfry/0.10 (Linux; Android 15) okhttp/4.12"}

    def sign_in(client_id, verify_more, headers=None):
        key = PrivateKey()
        body = json.dumps({"nip05": nip05(services), "app": app, "client": client_id}).encode()
        r = client.post(
            "/api/session",
            content=body,
            headers={"Authorization": nip98(key, BASE + "/api/session", "POST", body)},
        )
        assert r.status_code == 200, r.text
        body = json.dumps({"code": odoo.mailed_codes["ana@example.org"], **verify_more}).encode()
        r = client.post(
            "/api/session/verify",
            content=body,
            headers={
                "Authorization": nip98(key, BASE + "/api/session/verify", "POST", body),
                **(headers or {}),
            },
        )
        assert r.status_code == 200 and r.json()["state"] == "open", r.text
        return keycast.bunkers[-1]["app_name"]

    assert sign_in("belfry-android", {"device": " Pixel 8 "}) == "Belfry for Android · Pixel 8"
    assert sign_in("belfry-ios", {"device": "Lina · iPhone"}) == "Belfry for iPhone · Lina iPhone"
    assert sign_in("belfry-android", {}, ua) == "Belfry for Android · Android"
    assert sign_in("belfry-ios", {"device": ["no"]}) == "Belfry for iPhone"
