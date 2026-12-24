"""Wallet tickets (wallet.py, docs/wallet.md §2): who may ask, what is signed and what never is.
A test CA stands for Apple's, a made-up account for Google's; nothing leaves the machine."""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import logging
import subprocess
import time

import httpx
import jwt
import pytest
import respx
from coincurve import PrivateKey
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from push_gateway import applepass, belfries, googlepass
from push_gateway.app import create_app
from push_gateway.settings import Settings

from .test_gateway import auth

BASE = "https://push.gw.test"
DOMAIN = "garden.org"
IP = "93.184.216.34"
CODE = "abcdefgh234567ab"
MANIFEST = json.dumps({n: "ab" * 20 for n in ("pass.json", "icon.png", "icon@2x.png")})


def pem(key) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def certificate(subject, issuer, key, signer, days=365, ca=False):
    now = dt.datetime.now(dt.UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .sign(signer, hashes.SHA256())
    )


def name(**parts) -> x509.Name:
    return x509.Name([x509.NameAttribute(getattr(NameOID, k), v) for k, v in parts.items()])


@pytest.fixture(scope="module")
def apple():
    """(key, leaf, intermediate): a CA as Apple's intermediate, and a pass certificate of it."""
    ca_key, key = (rsa.generate_private_key(65537, 2048) for _ in range(2))
    ca = name(COMMON_NAME="Test WWDR", ORGANIZATIONAL_UNIT_NAME="G4")
    who = name(
        USER_ID="pass.sh.test.ticket",
        COMMON_NAME="Pass Type ID: pass.sh.test.ticket",
        ORGANIZATIONAL_UNIT_NAME="TEAM123456",
    )
    return key, certificate(who, ca, key, ca_key), certificate(ca, ca, ca_key, ca_key, ca=True)


@pytest.fixture(scope="module")
def google_key():
    return rsa.generate_private_key(65537, 2048)


def chain(*certs) -> str:
    return "".join(c.public_bytes(serialization.Encoding.PEM).decode() for c in certs)


def settings(apple=None, google_key=None, **over) -> Settings:
    account = {
        "type": "service_account",
        "client_email": "wallet-tickets@belfry-wallet-123456.iam.gserviceaccount.com",
        "private_key": pem(google_key) if google_key else "",
        "token_uri": "https://oauth2.test/token",
    }
    return Settings(
        PUBLIC_URL=BASE,
        APNS_KEY_PATH="/nonexistent",
        FCM_SERVICE_ACCOUNT_PATH="/nonexistent",
        PASS_SIGNING_KEY_PATH="/nonexistent",
        PASS_SIGNING_CERT_PATH="/nonexistent",
        GOOGLE_WALLET_SERVICE_ACCOUNT_PATH="/nonexistent",
        PASS_SIGNING_KEY=pem(apple[0]) if apple else "",
        PASS_SIGNING_CERT=chain(apple[1], apple[2]) if apple else "",
        GOOGLE_WALLET_SERVICE_ACCOUNT=json.dumps(account) if google_key else "",
        **{"GOOGLE_WALLET_ISSUER_ID": "3388000000012345678" if google_key else "", **over},
    )


@pytest.fixture
def garden(monkeypatch):
    """The belfry of garden.org: its key, and its belfry.json at a public address."""
    key = PrivateKey()

    async def resolve(host):
        return {DOMAIN: [IP]}.get(host, [])

    monkeypatch.setattr(belfries, "resolve", resolve)
    with respx.mock(assert_all_called=False) as mock:
        mock.belfry_json = mock.get(f"https://{IP}/.well-known/belfry.json").mock(
            return_value=httpx.Response(200, json={"nostr": {"pubkey": pk(key)}})
        )
        yield key, mock


def pk(key: PrivateKey) -> str:
    return key.public_key_xonly.format().hex()


_n = iter(range(100_000))


def post(c, key, which, data, url=None):
    body = json.dumps(data).encode()
    path = f"/v1/wallet/{which}"
    signed = auth(key, body, url=url or BASE + path, at=int(time.time()) - next(_n) % 50)
    return c.post(path, content=body, headers={"Authorization": signed})


def ticket(**over) -> dict:
    return {
        "organisation": "The Garden",
        "title": "Garden day",
        "when": "Mon 25 Jan 2027, 10:00–18:00",
        "place": "The garden, 1 Rose Lane, Brussels",
        "type": "Day ticket",
        "name": "Kim Cook",
        "hosts": "Ana Silva and Ben Okafor",
        "door": "Show this QR code at the door.",
        "serial": "0f" * 20,
        "event": "ab12cd",
        "group": f"{DOMAIN}:ab12cd",
        "start": "2027-01-25T10:00:00+01:00",
        "end": "2027-01-25T18:00:00+01:00",
        "expires": "2027-01-26T06:00:00+01:00",
        "color": "#2b402e",
        "qr": f"https://chat.{DOMAIN}/events/garden-day/t/{CODE}",
        "page": f"https://{DOMAIN}/events/garden-day",
        "logo": f"https://belfry.{DOMAIN}/api/v1/wallet/logo.png",
        **over,
    }


# ── what is offered ─────────────────────────────────────────────────────────────────────────
def test_what_it_can_make_with_both_one_or_none(apple, google_key):
    for a, g in ((apple, google_key), (apple, None), (None, google_key), (None, None)):
        with TestClient(create_app(settings(a, g))) as c:
            r = c.get("/v1/wallet")
            assert r.json() == {
                "apple": {"pass_type": "pass.sh.test.ticket", "team": "TEAM123456"} if a else None,
                "google": {"issuer": "3388000000012345678"} if g else None,
            }
            assert "max-age" in r.headers["cache-control"]
            health = c.get("/health").json()
            assert (health["wallet_apple"], health["wallet_google"]) == (bool(a), bool(g))
            assert bool(health["wallet_apple_until"]) is bool(a)


def test_credentials_that_do_not_fit_turn_a_wallet_off(apple, google_key, caplog):
    key, leaf, ca = apple
    other = rsa.generate_private_key(65537, 2048)
    ended = certificate(leaf.subject, ca.subject, key, other, days=0.5)
    plain = certificate(name(COMMON_NAME="x"), ca.subject, key, other)
    later = time.time() + 86400
    assert applepass.ApplePass(pem(key), chain(leaf, ca)).configured
    assert applepass.ApplePass(pem(key), chain(ca, leaf)).configured  # in any order
    assert not applepass.ApplePass(pem(key), chain(ended, ca), lambda: later).configured
    for k, certs in (
        (pem(other), chain(leaf, ca)),  # another key's certificate
        (pem(key), chain(leaf)),  # no intermediate
        (pem(key), chain(plain, ca)),  # not a pass certificate
        ("nonsense", chain(leaf, ca)),
        (pem(key), "nonsense"),
        ("", chain(leaf, ca)),
        (pem(key), ""),
    ):
        assert not applepass.ApplePass(k, certs).configured
    good = json.dumps({"client_email": "a@b.iam", "private_key": pem(google_key)})
    assert googlepass.GooglePass("3388000000012345678", good, None).configured
    for issuer, account in (("", good), ("12ab", good), ("3388000000012345678", "{}"), ("1", "")):
        assert not googlepass.GooglePass(issuer, account, None).configured
    assert "PRIVATE" not in caplog.text and "nonsense" not in caplog.text


def test_settings_are_text_also_empty():
    s = Settings(WALLET_LIMIT_PER_BELFRY="", WALLET_LIMIT_TOTAL=" ", WALLET_BLOCKED_KEYS="")
    assert (s.wallet_per_belfry_hour, s.wallet_total_hour, s.blocked) == (1000, 10_000, frozenset())
    s = Settings(WALLET_LIMIT_PER_BELFRY="3", WALLET_BLOCKED_KEYS="AA, bb\ncc")
    assert s.wallet_per_belfry_hour == 3 and s.blocked == {"aa", "bb", "cc"}


# ── Apple ───────────────────────────────────────────────────────────────────────────────────
def test_a_manifest_is_signed_and_openssl_agrees(apple, garden, tmp_path):
    key, _ = garden
    with TestClient(create_app(settings(apple))) as c:
        r = post(c, key, "apple", {"domain": DOMAIN, "manifest": MANIFEST})
        assert r.status_code == 200, r.text
        # Google's is not set up here
        r2 = post(c, key, "google", {"domain": DOMAIN, "ticket": ticket()})
        assert r2.status_code == 503 and r2.json() == {"error": "not_configured"}
    der = base64.b64decode(r.json()["signature"])
    (tmp_path / "signature").write_bytes(der)
    (tmp_path / "ca.pem").write_text(chain(apple[2]))

    def verify(text: str) -> subprocess.CompletedProcess:
        (tmp_path / "manifest.json").write_text(text)
        return subprocess.run(
            ["openssl", "cms", "-verify", "-inform", "DER", "-in", "signature", "-binary"]
            + ["-content", "manifest.json", "-CAfile", "ca.pem", "-purpose", "any"],
            cwd=tmp_path,
            capture_output=True,
        )

    assert verify(MANIFEST).returncode == 0, verify(MANIFEST).stderr
    assert verify(MANIFEST + " ").returncode != 0
    shown = subprocess.run(
        ["openssl", "cms", "-cmsout", "-print", "-inform", "DER", "-in", "signature"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    ).stdout
    assert "signingTime" in shown and "eContent: <ABSENT>" in shown and "sha256" in shown
    assert shown.count("cert_info") == 2  # the pass certificate and the intermediate


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hello",
        "[]",
        "{}",
        json.dumps({"icon.png": "ab" * 20}),  # no pass.json
        json.dumps({"pass.json": "ab" * 32}),  # SHA-256: not Apple's format for passes
        json.dumps({"pass.json": "AB" * 20}),
        json.dumps({"pass.json": 1}),
        json.dumps({"pass.json": "ab" * 20, "note": "ab" * 20}),
        json.dumps({"pass.json": "ab" * 20, "../icon.png": "ab" * 20}),
        json.dumps({"pass.json": "ab" * 20, "icon.png\n": "ab" * 20}),
        json.dumps({"pass.json": "ab" * 20, "icon.png": "ab" * 20 + "\n"}),
        '{"pass.json": "' + "ab" * 20 + '", "pass.json": "' + "cd" * 20 + '"}',
        json.dumps({"pass.json": "ab" * 20}) + " " * 9000,
        "[" * 5000,
        MANIFEST + "é",
        None,
        {"pass.json": "ab" * 20},
    ],
)
def test_nothing_but_a_manifest_is_signed(apple, garden, text, monkeypatch):
    monkeypatch.setattr(
        applepass.ApplePass, "sign", lambda *a: (_ for _ in ()).throw(AssertionError("signed"))
    )
    with TestClient(create_app(settings(apple))) as c:
        r = post(c, garden[0], "apple", {"domain": DOMAIN, "manifest": text})
    assert r.status_code == 400 and r.json()["error"] == "invalid"


# ── who may ask ─────────────────────────────────────────────────────────────────────────────
def test_only_the_domains_own_belfry(apple, garden, caplog):
    caplog.set_level(logging.INFO)
    key, mock = garden
    data = {"domain": DOMAIN, "manifest": MANIFEST}
    with TestClient(create_app(settings(apple))) as c:
        r = post(c, PrivateKey(), "apple", data)
        assert r.status_code == 403 and r.json()["error"] == "not_your_domain"
        assert post(c, key, "apple", data).status_code == 200
        assert post(c, key, "apple", data).status_code == 200
        assert mock.belfry_json.call_count == 1  # kept: not read for each ticket
        # signed for another address, another body, or not at all
        assert post(c, key, "apple", data, url=BASE + "/v1/send").status_code == 401
        assert c.post("/v1/wallet/apple", json=data).status_code == 401
        # another domain is not this belfry's
        r = post(c, key, "apple", {**data, "domain": "other.org"})
        assert r.status_code == 403
        for bad in ("localhost", "10.0.0.1", "garden.test", "a/b.org", "garden.org\n", "", 3, None):
            assert post(c, key, "apple", {**data, "domain": bad}).status_code == 400, bad
        assert post(c, key, "apple", {**data, "more": 1}).status_code == 400
    assert "garden.org: ok" in caplog.text
    assert "ab" * 20 not in caplog.text and "icon.png" not in caplog.text


def test_belfry_json_is_read_from_a_public_address_only(monkeypatch):
    seen = []

    async def go(addresses, answer):
        async def resolve(host):
            return addresses

        monkeypatch.setattr(belfries, "resolve", resolve)

        def handle(request):
            seen.append(request)
            return answer

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await belfries.Belfries(http).owns(DOMAIN, "ab" * 32, "ip")

    import asyncio

    good = httpx.Response(200, json={"nostr": {"pubkey": "ab" * 32}})
    for private in (["127.0.0.1"], ["10.1.2.3"], [IP, "192.168.1.1"], ["::ffff:10.0.0.1"], []):
        assert asyncio.run(go(private, good)) is False
    assert not seen
    assert asyncio.run(go([IP], good)) is True
    [r] = seen
    assert str(r.url) == f"https://{IP}/.well-known/belfry.json"  # the address that was checked
    assert r.headers["host"] == DOMAIN and r.extensions["sni_hostname"] == DOMAIN
    for bad in (
        httpx.Response(302, headers={"location": "https://127.0.0.1/"}),
        httpx.Response(200, content=b" " * 300_000),
        httpx.Response(200, content=b"nonsense"),
        httpx.Response(200, json={"nostr": {}}),
        httpx.Response(200, json=[]),
    ):
        assert asyncio.run(go([IP], bad)) is False


def test_a_changed_key_is_read_again_and_an_outage_forgiven(monkeypatch):
    import asyncio

    now = [1_000_000.0]
    names = {"key": "aa" * 32}

    async def run():
        b = belfries.Belfries(None, lookups_per_minute=3, clock=lambda: now[0])

        async def read(domain):
            if names["key"] is None:
                raise belfries.Unknown("down")
            return names["key"]

        monkeypatch.setattr(b, "read", read)
        assert await b.owns(DOMAIN, "aa" * 32, "x")
        names["key"] = "bb" * 32
        assert not await b.owns(DOMAIN, "bb" * 32, "x")  # read again after a minute
        now[0] += 61
        assert await b.owns(DOMAIN, "bb" * 32, "x")
        names["key"] = None
        now[0] += 7200
        assert await b.owns(DOMAIN, "bb" * 32, "x")  # its server is down: the last answer
        now[0] += 86400
        assert not await b.owns(DOMAIN, "bb" * 32, "x")
        # one address looks up three domains a minute here
        names["key"] = "cc" * 32
        got = [await b.owns(f"d{i}.org", "cc" * 32, "y") for i in range(5)]
        assert got == [True, True, True, False, False]

    asyncio.run(run())


def test_blocked_keys_and_limits(apple, garden):
    key, _ = garden
    data = {"domain": DOMAIN, "manifest": MANIFEST}
    with TestClient(create_app(settings(apple, WALLET_BLOCKED_KEYS=pk(key)))) as c:
        r = post(c, key, "apple", data)
        assert r.status_code == 403 and r.json()["error"] == "blocked"
    for limit in ({"WALLET_LIMIT_PER_BELFRY": "2"}, {"WALLET_LIMIT_TOTAL": "2"}):
        with TestClient(create_app(settings(apple, **limit))) as c:
            assert [post(c, key, "apple", data).status_code for _ in range(3)] == [200, 200, 429]


# ── Google ──────────────────────────────────────────────────────────────────────────────────
API = "https://walletobjects.googleapis.com/walletobjects/v1/"


@pytest.fixture
def google(garden):
    """Google's token and Wallet endpoints: what is stored, by kind and id."""
    _, mock = garden
    stored: dict[str, dict] = {"eventTicketClass": {}, "eventTicketObject": {}}
    mock.oauth = mock.post("https://oauth2.test/token").mock(
        return_value=httpx.Response(200, json={"access_token": "at", "expires_in": 3600})
    )

    def take(what):
        def answer(request):
            assert request.headers["authorization"] == "Bearer at"
            body = json.loads(request.content)
            if request.method == "POST" and body["id"] in stored[what]:
                return httpx.Response(409, json={})
            if request.method == "PUT":
                assert str(request.url) == f"{API}{what}/{body['id']}"
                assert body["id"] in stored[what]
            stored[what][body["id"]] = body
            return httpx.Response(200, json={})

        return answer

    for what in stored:
        mock.post(API + what).mock(side_effect=take(what))
        mock.put(url__startswith=f"{API}{what}/").mock(side_effect=take(what))
    return stored


def google_url(google_key, garden, **over):
    with TestClient(create_app(settings(None, google_key))) as c:
        return post(c, garden[0], "google", {"domain": DOMAIN, "ticket": ticket(**over)})


def claims(url: str, google_key) -> dict:
    assert url.startswith("https://pay.google.com/gp/v/save/")
    token = url.removeprefix("https://pay.google.com/gp/v/save/")
    assert len(token) <= 1800  # Google's safe length
    return jwt.decode(token, google_key.public_key(), algorithms=["RS256"], audience="google")


def test_googles_ticket_is_stored_and_its_link_names_it(google_key, garden, google, caplog):
    caplog.set_level(logging.INFO)
    r = google_url(google_key, garden)
    assert r.status_code == 200, r.text
    [event], [mine] = (list(kind.values()) for kind in google.values())
    got = claims(r.json()["url"], google_key)
    assert got["typ"] == "savetowallet" and got["iss"].startswith("wallet-tickets@")
    assert not {"scope", "sub", "exp"} & set(got)
    assert got["payload"] == {"eventTicketObjects": [{"id": mine["id"], "classId": event["id"]}]}
    assert event["id"].startswith("3388000000012345678.e") and mine["classId"] == event["id"]
    assert event["eventName"]["defaultValue"]["value"] == "Garden day"
    assert event["issuerName"] == "The Garden" and event["reviewStatus"] == "UNDER_REVIEW"
    assert event["dateTime"]["start"] == "2027-01-25T10:00:00+01:00"
    assert event["venue"]["name"]["defaultValue"]["value"] == "The garden"
    assert mine["barcode"] == {
        "type": "QR_CODE",
        "value": f"https://chat.{DOMAIN}/events/garden-day/t/{CODE}",
        "alternateText": "Kim Cook",
    }
    words = {w["header"]: w["body"] for w in mine["textModulesData"]}
    assert set(words) == {"Hosted by", "At the door", "Changes"}
    assert mine["ticketHolderName"] == "Kim Cook" and mine["state"] == "ACTIVE"
    assert mine["validTimeInterval"]["end"]["date"] == "2027-01-26T06:00:00+01:00"
    # the token asked for is for the Wallet API and nothing else
    asked = garden[1].oauth.calls[0].request.content.decode()
    assertion = dict(x.split("=", 1) for x in asked.split("&"))["assertion"]
    got = jwt.decode(assertion, options={"verify_signature": False})
    assert got["scope"] == "https://www.googleapis.com/auth/wallet_object.issuer"
    # added again after the event moved and the ticket changed: the same card, written over
    moved = {"start": "2027-01-25T11:00:00+01:00", "type": "2-week pass"}
    assert google_url(google_key, garden, **moved).status_code == 200
    [event2], [mine2] = (list(kind.values()) for kind in google.values())
    assert (event2["id"], mine2["id"]) == (event["id"], mine["id"])
    assert event2["dateTime"]["start"] == "2027-01-25T11:00:00+01:00"
    assert mine2["ticketType"]["defaultValue"]["value"] == "2-week pass"
    # another event or another person is another one
    google_url(google_key, garden, event="zz99zz", serial="1e" * 20)
    assert [len(kind) for kind in google.values()] == [2, 2]
    assert CODE not in caplog.text and "Kim" not in caplog.text


def test_whole_days_are_said_in_words(google_key, garden, google):
    r = google_url(google_key, garden, start=None, end=None, when="Mon 25 Jan 2027", logo="")
    assert r.status_code == 200
    [event], [mine] = (list(kind.values()) for kind in google.values())
    assert "dateTime" not in event
    said = mine["textModulesData"][0]
    assert (said["header"], said["body"]) == ("When", "Mon 25 Jan 2027")


def test_long_words_keep_the_link_short(google_key, garden, google):
    r = google_url(google_key, garden, title="村" * 200, place="🌻" * 300, name="é" * 120)
    claims(r.json()["url"], google_key)


def test_google_not_answering_is_said(google_key, garden, google, caplog):
    _, mock = garden
    mock.post(API + "eventTicketObject").mock(return_value=httpx.Response(403, json={}))
    r = google_url(google_key, garden)
    assert r.status_code == 502 and r.json() == {"error": "upstream"}
    # a token that ran out: another one, once
    mock.post(API + "eventTicketClass").mock(return_value=httpx.Response(401, json={}))
    before = mock.oauth.call_count
    assert google_url(google_key, garden).status_code == 502
    assert mock.oauth.call_count == before + 2
    mock.post("https://oauth2.test/token").mock(return_value=httpx.Response(400, json={}))
    assert google_url(google_key, garden).status_code == 502
    assert "Kim" not in caplog.text


@pytest.mark.parametrize(
    "over",
    [
        {"qr": f"https://chat.other.org/events/garden-day/t/{CODE}"},
        {"qr": f"https://chat.{DOMAIN}.evil.org/events/garden-day/t/{CODE}"},
        {"qr": "hello"},
        {"page": "https://evil.org/"},
        {"page": f"https://{DOMAIN}@evil.org/"},
        {"page": f"https://{DOMAIN}:8443/"},
        {"page": f"http://{DOMAIN}/"},
        {"logo": f"https://not{DOMAIN}/logo.png"},
        {"title": ""},
        {"title": "x" * 201},
        {"title": "a\nb"},
        {"title": "a‮b"},
        {"title": 3},
        {"serial": "zz"},
        {"start": "tomorrow"},
        {"start": "2027-13-25T10:00:00+01:00"},
        {"expires": None},
        {"color": "red"},
        {"aud": "https://oauth2.googleapis.com/token"},
        {"payload": {}},
    ],
)
def test_nothing_but_a_ticket_becomes_a_link(google_key, garden, over, monkeypatch):
    def never(*a):
        raise AssertionError("signed")

    monkeypatch.setattr(googlepass.GooglePass, "jwt", never)
    monkeypatch.setattr(googlepass.GooglePass, "content", never)
    r = google_url(google_key, garden, **over)
    assert r.status_code == 400 and r.json()["error"] == "invalid"


def test_a_text_or_a_hash_is_never_signed(google_key, garden):
    with TestClient(create_app(settings(None, google_key))) as c:
        for data in (
            {"domain": DOMAIN, "ticket": "eyJhbGciOiJSUzI1NiJ9.e30"},
            {"domain": DOMAIN, "ticket": hashlib.sha256(b"x").hexdigest()},
            {"domain": DOMAIN, "jwt": "x"},
            {"domain": DOMAIN},
        ):
            assert post(c, garden[0], "google", data).status_code == 400
