"""An event ticket in Apple Wallet or Google Wallet (wallet.py, docs/wallet.md). The gateway's own
modules (services/push-gateway) answer here, with a test CA for Apple's and no network."""
# ruff: noqa: F811 — the fixtures come from test_events

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import io
import json
import logging
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from coincurve import PrivateKey
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from PIL import Image

from belfry_onboarding import apps, branding, checkin, events, mailer, push, wallet
from belfry_onboarding.app import create_app
from belfry_onboarding.settings import Settings

from .test_events import (  # noqa: F401 — fixtures
    GROUP,
    HOST,
    D,
    World,
    call,
    make_event,
    member,
    pk,
    rsvc,
    ticket,
    world,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "push-gateway"))
from push_gateway import applepass, googlepass  # noqa: E402

BOTH = {
    "apple": {"pass_type": "pass.sh.test.ticket", "team": "TEAM123456"},
    "google": {"issuer": 1},
}
API = f"/api/v1/events/{D}/t/"


def certificate(subject: dict, issuer: dict, key, signer, ca: bool = False):
    def name(parts):
        return x509.Name([x509.NameAttribute(getattr(NameOID, k), v) for k, v in parts.items()])

    now = dt.datetime.now(dt.UTC)
    made = x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer))
    made = made.public_key(key.public_key()).serial_number(x509.random_serial_number())
    made = made.not_valid_before(now - dt.timedelta(days=1))
    made = made.not_valid_after(now + dt.timedelta(days=99))
    made = made.add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    return made.sign(signer, hashes.SHA256())


@pytest.fixture(scope="module")
def signer():
    """(the gateway's signer with a pass certificate of a test CA, that CA as PEM)."""
    ca_key, key = (rsa.generate_private_key(65537, 2048) for _ in range(2))
    ca = {"COMMON_NAME": "Test WWDR"}
    who = {"USER_ID": "pass.sh.test.ticket", "ORGANIZATIONAL_UNIT_NAME": "TEAM123456"}
    pem = serialization.Encoding.PEM
    leaf = certificate(who, ca, key, ca_key).public_bytes(pem).decode()
    root = certificate(ca, ca, ca_key, ca_key, ca=True).public_bytes(pem).decode()
    text = key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return applepass.ApplePass(text, leaf + root), root


@pytest.fixture
def gw(rsvc, world, monkeypatch, signer):
    """A belfry whose gateway makes both; what it was asked. ``gw.down``: it does not answer."""
    rsvc.settings.belfry_nsec = PrivateKey().secret.hex()
    monkeypatch.setattr(checkin, "groups_pubkey", lambda svc: pk(world.gkey))
    monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: set())
    monkeypatch.setattr(branding, "current", lambda svc, fresh=False: branding.cached())
    monkeypatch.setitem(branding._cache, "profile", {})

    class Gateway:
        asked: list = []
        down = False

    Gateway.asked = []

    def ask(svc, path, data):
        Gateway.asked.append((path, data))
        if Gateway.down:
            return None
        if path == "/v1/wallet/apple":
            assert applepass.manifest_problem(data["manifest"]) is None
            return {"signature": base64.b64encode(signer[0].sign(data["manifest"])).decode()}
        assert googlepass.check(data["domain"], data["ticket"]) == data["ticket"]
        return {"url": wallet.GOOGLE_SAVE + "a" * 200}

    monkeypatch.setattr(wallet, "_ask", ask)
    monkeypatch.setattr(wallet, "_fetch", lambda url: BOTH)
    wallet.forget()
    wallet.offers(rsvc, wait=True)
    wallet.PER_IP.__init__(1000, 60)
    return Gateway


def hold(w: World, key: PrivateKey, tid: str = "std", *more) -> None:
    w.put(w.gkey, 9000, [["h", GROUP], ["p", pk(key), "member"], ["ticket", f"{D}:{tid}"], *more])


def opened(raw: bytes) -> tuple[dict, dict[str, bytes]]:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.testzip() is None
        files = {n: z.read(n) for n in z.namelist()}
    return json.loads(files["pass.json"]), files


def fields(p: dict, where: str) -> dict[str, tuple[str, str]]:
    return {f["key"]: (f["label"], f["value"]) for f in p["eventTicket"][where]}


@pytest.fixture
def bea(rsvc, world, gw, monkeypatch):
    """Bea holds a Standard ticket of Ada's event; her code."""
    ada, bea = (member(rsvc, f"{n}@belfry.test", n.title()) for n in ("ada", "bea"))
    named = {pk(ada): "Ana Silva", pk(bea): "Bea Moreau"}
    monkeypatch.setattr(events, "names", lambda svc, keys: {k: named.get(k, "") for k in keys})
    world.ada, world.bea = ada, bea
    make_event(world, ada)
    ticket(world, ada, "std", "Standard")
    hold(world, bea)
    return checkin.ticket_code(rsvc, D, pk(bea))


# ── the pass ────────────────────────────────────────────────────────────────────────────────
def test_the_pass_from_end_to_end(rsvc, world, gw, bea, signer, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    with TestClient(create_app(rsvc)) as c:
        me = call(c, world.bea, "GET", f"/{D}").json()["me"]
        base = f"https://belfry.belfry.test{API}{bea}"
        assert me["wallet"] == {"apple": base + "/ticket.pkpass", "google": base + "/google"}
        # by a plain tap: nothing signed
        r = c.get(API + bea + "/ticket.pkpass", headers=HOST)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/vnd.apple.pkpass"
    assert r.headers["content-disposition"] == 'attachment; filename="ticket.pkpass"'
    assert r.headers["cache-control"] == "no-store" and "noindex" in r.headers["x-robots-tag"]
    p, files = opened(r.content)
    # the files are the ones the manifest lists, with their hashes, and the signature is over it
    listed = json.loads(files["manifest.json"])
    assert set(files) == set(listed) | {"manifest.json", "signature"}
    assert all(hashlib.sha1(files[n]).hexdigest() == h for n, h in listed.items())
    for n in ("signature", "manifest.json"):
        (tmp_path / n).write_bytes(files[n])
    (tmp_path / "ca.pem").write_text(signer[1])
    done = subprocess.run(
        ["openssl", "cms", "-verify", "-inform", "DER", "-in", "signature", "-binary"]
        + ["-content", "manifest.json", "-CAfile", "ca.pem", "-purpose", "any"],
        cwd=tmp_path,
        capture_output=True,
    )
    assert done.returncode == 0, done.stderr
    for n, size in (("icon", 38), ("logo", 40)):
        for k, suffix in ((1, ""), (2, "@2x"), (3, "@3x")):
            im = Image.open(io.BytesIO(files[f"{n}{suffix}.png"]))
            assert im.size == (size * k, size * k) and im.format == "PNG"
    # what it says
    assert (p["passTypeIdentifier"], p["teamIdentifier"]) == ("pass.sh.test.ticket", "TEAM123456")
    assert p["formatVersion"] == 1 and p["sharingProhibited"] is True
    assert p["organizationName"] == p["logoText"] == "Open Source Village"
    assert p["barcodes"] == [
        {
            "format": "PKBarcodeFormatQR",
            "message": me["ticket_url"],  # what the apps show: scanners work as they are
            "messageEncoding": "iso-8859-1",
            "altText": "Bea Moreau",
        }
    ]
    start = events.load(rsvc, D).start.astimezone(ZoneInfo("Europe/Brussels"))
    assert fields(p, "headerFields") == {"date": ("DATE", start.strftime("%a %-d %b"))}
    assert fields(p, "primaryFields") == {"event": ("EVENT", "Garden day")}
    assert fields(p, "secondaryFields") == {
        "when": ("WHEN", start.strftime("%a %-d %b %Y, %H:%M")),
        "place": ("PLACE", "The garden"),
    }
    assert fields(p, "auxiliaryFields") == {
        "ticket": ("TICKET", "Standard"),
        "holder": ("HOLDER", "Bea Moreau"),
    }
    back = fields(p, "backFields")
    assert list(back) == ["page", "note", "address", "hosts", "door", "type", "community"]
    assert back["page"][1] == f"https://belfry.test/events/{D}"
    assert back["note"][1] == "The latest details are on the event's page."
    assert back["hosts"][1] == "Ana Silva" and back["door"][1] == "Show this QR code at the door."
    assert back["community"][1] == "Open Source Village on Belfry"
    assert p["relevantDate"] == start.isoformat() and p["relevantDates"] == [
        {"date": start.isoformat()}
    ]
    end = start + dt.timedelta(hours=3)
    assert dt.datetime.fromisoformat(p["expirationDate"]) == end + dt.timedelta(hours=12)
    assert "locations" not in p and "voided" not in p
    # the code is in the QR alone; neither it nor the person reaches the gateway or a log
    without = {**p, "barcodes": []}
    assert bea not in json.dumps(without) and pk(world.bea) not in json.dumps(p)
    assert bea not in json.dumps(gw.asked) and "Bea" not in json.dumps(gw.asked)
    ours = [x.getMessage() for x in caplog.records if not x.name.startswith("httpx")]
    assert not [x for x in ours if bea in x or "Moreau" in x]


def test_the_serial_number_stays_when_the_ticket_changes(rsvc, world, gw, bea):
    ticket(world, world.ada, "two", "2-week pass")
    with TestClient(create_app(rsvc)) as c:
        first, _ = opened(c.get(API + bea + "/ticket.pkpass", headers=HOST).content)
        time.sleep(1.05)
        hold(world, world.bea, "two")  # upgraded: the same event, person and code
        then, _ = opened(c.get(API + bea + "/ticket.pkpass", headers=HOST).content)
    assert first["serialNumber"] == then["serialNumber"]
    assert first["barcodes"] == then["barcodes"]
    assert fields(then, "auxiliaryFields")["ticket"][1] == "2-week pass"
    assert first["serialNumber"] != wallet.serial(rsvc, D, pk(world.ada))
    assert first["serialNumber"] != wallet.serial(rsvc, "zz99zz", pk(world.bea))


def test_googles_link(rsvc, world, gw, bea):
    with TestClient(create_app(rsvc)) as c:
        r = c.get(API + bea + "/google", headers=HOST, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith(wallet.GOOGLE_SAVE)
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["referrer-policy"] == "no-referrer"
        [(path, data)] = gw.asked
        assert path == "/v1/wallet/google" and data["domain"] == "belfry.test"
        t = data["ticket"]
        assert t["qr"].endswith("/t/" + bea) and t["name"] == "Bea Moreau"
        assert (t["title"], t["type"], t["event"]) == ("Garden day", "Standard", D)
        # the logo it names is served, on white
        assert t["logo"] == "https://belfry.belfry.test/api/v1/wallet/logo.png"
        r = c.get("/api/v1/wallet/logo.png", headers=HOST)
        assert Image.open(io.BytesIO(r.content)).size == (660, 660)
        # a website on another domain: the gateway takes the belfry's own addresses only
        rsvc.settings.site_url = "https://elsewhere.org"
        c.get(API + bea + "/google", headers=HOST, follow_redirects=False)
        assert gw.asked[-1][1]["ticket"]["page"] == ""


def test_nobodys_code_a_ticket_given_back_a_cancelled_or_finished_event(rsvc, world, gw, bea):
    def tries(c, code=bea):
        return [
            c.get(API + code + x, headers=HOST, follow_redirects=False)
            for x in ("/ticket.pkpass", "/google")
        ]

    def refused(got):
        for r in got:
            assert r.status_code == 404 and "can&#x27;t be added to a wallet" in r.text
            assert "noindex" in r.text and "no-store" in r.headers["cache-control"]
        assert got[0].text == got[1].text
        return got[0].text

    other = checkin.ticket_code(rsvc, "zz99zz", pk(world.bea))
    with TestClient(create_app(rsvc)) as c:
        page = refused(tries(c, other))
        assert refused(tries(c, "a" * 16)) == page  # always the same words
        assert "<script>alert" not in refused(tries(c, "<script>alert(1)"))
        r = c.get(f"/api/v1/events/zz99zz/t/{bea}/ticket.pkpass", headers=HOST)
        assert r.status_code == 404 and r.text == page
        assert tries(c)[0].status_code == 200
        gw.asked.clear()
        world.put(world.gkey, 9001, [["h", GROUP], ["p", pk(world.bea)]], at=int(time.time()) + 2)
        assert refused(tries(c)) == page
        hold_again = [["h", GROUP], ["p", pk(world.bea), "member"], ["ticket", f"{D}:std"]]
        world.put(world.gkey, 9000, hold_again, at=int(time.time()) + 4)
        assert tries(c)[0].status_code == 200
        ev = make_event(world, world.ada)
        ev["tags"].append(["status", "cancelled"])
        ev["created_at"] += 5
        refused(tries(c))
        me = call(c, world.bea, "GET", f"/{D}").json()["me"]
        assert me["ticket_code"] and me["wallet"] == {"apple": None, "google": None}
        over = make_event(world, world.ada, start_in=-86400)
        over["created_at"] += 9
        refused(tries(c))


def test_only_what_the_gateway_makes_is_offered(rsvc, world, gw, bea, monkeypatch):
    def with_offers(got):
        monkeypatch.setattr(wallet, "_fetch", lambda url: got)
        wallet.forget()
        wallet.offers(rsvc, wait=True)

    ev = events.load(rsvc, D)
    for a, g in ((1, 1), (1, 0), (0, 1), (0, 0)):
        with_offers(
            {"apple": BOTH["apple"] if a else None, "google": BOTH["google"] if g else None}
        )
        got = wallet.links(rsvc, ev, bea)
        assert (bool(got["apple"]), bool(got["google"])) == (bool(a), bool(g))
    with TestClient(create_app(rsvc)) as c:
        r = c.get(API + bea + "/ticket.pkpass", headers=HOST)
        assert r.status_code == 404 and "wallet here" in r.text
        with_offers(BOTH)
        gw.down = True
        r = c.get(API + bea + "/ticket.pkpass", headers=HOST)
        assert r.status_code == 503 and "Try again" in r.text
        # no gateway, or no key to ask it with
        rsvc.settings.push_gateway_url = ""
        assert wallet.links(rsvc, ev, bea) == {"apple": None, "google": None}
        rsvc.settings.push_gateway_url = "https://push.gw.test"
        rsvc.settings.belfry_nsec = ""
        assert wallet.links(rsvc, ev, bea) == {"apple": None, "google": None}
    assert wallet.links(rsvc, ev, None) == {"apple": None, "google": None}
    for odd in (None, [], {"apple": "x"}, {"apple": {"pass_type": 1, "team": "<"}}, {"google": {}}):
        assert wallet._clean_offers(odd) == {"apple": None, "google": None}


def test_reading_a_ticket_never_waits_for_the_gateway(rsvc, world, gw, bea, monkeypatch):
    import threading

    let = threading.Event()

    def slow(url):
        let.wait(10)
        return BOTH

    monkeypatch.setattr(wallet, "_fetch", slow)
    wallet.forget()
    ev, at = events.load(rsvc, D), time.monotonic()
    assert wallet.links(rsvc, ev, bea) == {"apple": None, "google": None}
    assert time.monotonic() - at < 1
    let.set()
    for _ in range(100):
        if wallet.links(rsvc, ev, bea)["apple"]:
            break
        time.sleep(0.02)
    assert wallet.links(rsvc, ev, bea)["google"]

    # it stops answering: the last answer stays for a day
    def gone(url):
        raise OSError("down")

    monkeypatch.setattr(wallet, "_fetch", gone)
    wallet._state["at"] -= wallet.FRESH + 1
    wallet._state["tried"] -= wallet.FRESH + 1
    assert wallet.links(rsvc, ev, bea)["apple"]
    wallet._state["at"] = time.monotonic() - wallet.STALE - 1
    assert wallet.links(rsvc, ev, bea)["apple"] is None


def test_the_gateway_is_asked_with_the_belfry_key(rsvc, monkeypatch):
    import httpx

    key = PrivateKey()
    rsvc.settings.belfry_nsec = key.secret.hex()
    rsvc.settings.push_gateway_url = "https://push.gw.test/"
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(seen and 200 if len(seen) == 1 else 403, json={"signature": "x"})

    real = httpx.Client
    monkeypatch.setattr(
        wallet.httpx, "Client", lambda **k: real(transport=httpx.MockTransport(handle))
    )
    data = {"domain": "belfry.test", "manifest": "é"}
    assert wallet._ask(rsvc, "/v1/wallet/apple", data) == {"signature": "x"}
    assert wallet._ask(rsvc, "/v1/wallet/apple", data) is None
    [r, _] = seen
    assert str(r.url) == "https://push.gw.test/v1/wallet/apple"
    from push_gateway import nip98

    got = nip98.check(r.headers["authorization"], str(r.url), r.content, nip98.Replays())
    assert got == pk(key)
    assert push.Gateway(rsvc).url == "https://push.gw.test/v1/send"


def test_too_many_tries(rsvc, world, gw, bea):
    wallet.PER_IP.__init__(2, 60)
    with TestClient(create_app(rsvc)) as c:
        got = [c.get(API + "a" * 16 + "/google", headers=HOST).status_code for _ in range(3)]
    assert got == [404, 404, 429]
    wallet.PER_IP.__init__(40, 60)


def test_the_code_is_in_no_access_log(rsvc, bea, gw, caplog):
    create_app(rsvc)
    log = logging.getLogger("uvicorn.access")
    line = '%s - "%s %s HTTP/%s" %d'
    with caplog.at_level(logging.INFO, "uvicorn.access"):
        for path in (
            f"{API}{bea}/ticket.pkpass",
            f"/api/events/{D}/t/{bea}/google",
            f"/events/garden-day/t/{bea}",
        ):
            log.info(line, "1.2.3.4:5", "GET", path, "1.1", 200)
        log.info(line, "1.2.3.4:5", "GET", f"/api/events/{D}", "1.1", 200)
    assert bea not in caplog.text and f"/api/events/{D} " in caplog.text


# ── dates, places, days ─────────────────────────────────────────────────────────────────────
def an(kind: int = 31923, tz: str = "Europe/Brussels", **more) -> events.Event:
    e = events.Event(d=D, kind=kind, creator="a" * 64, version={"tags": []}, hosts=set())
    e.tz = tz
    for k, v in more.items():
        setattr(e, k, v)
    return e


def utc(*x) -> dt.datetime:
    return dt.datetime(*x, tzinfo=dt.UTC)


def test_dates_are_the_events_own():
    e = an(start=utc(2027, 1, 24, 23, 30), end=utc(2027, 1, 25, 2, 0))
    assert wallet.when(e) == "Mon 25 Jan 2027, 00:30" and wallet._short(e) == "Mon 25 Jan"
    m = wallet.moments(e)
    assert m["start"] == "2027-01-25T00:30:00+01:00" and m["end"] == "2027-01-25T03:00:00+01:00"
    assert m["expires"] == "2027-01-25T15:00:00+01:00" and m["relevant"] == m["start"]
    e = an(start=utc(2027, 7, 1, 18, 0), tz="America/New_York")
    assert wallet.when(e) == "Thu 1 Jul 2027, 14:00"
    assert wallet.moments(e)["expires"] == "2027-07-02T03:00:00-04:00"  # an hour, and a half day
    assert wallet.when(an(start=utc(2027, 7, 1, 18, 0), tz="")) == "Thu 1 Jul 2027, 18:00 UTC"
    # whole days
    e = an(31922, start=dt.date(2027, 1, 25))
    assert wallet.when(e) == "Mon 25 Jan 2027"
    m = wallet.moments(e)
    assert m["start"] is None and m["relevant"] == "2027-01-25T08:00:00+01:00"
    assert m["expires"] == "2027-01-26T12:00:00+01:00"
    e = an(31922, start=dt.date(2027, 1, 25), end=dt.date(2027, 1, 25))
    assert wallet.when(e) == "Mon 25 Jan 2027"
    e = an(31922, start=dt.date(2027, 1, 25), end=dt.date(2027, 2, 5))
    assert wallet.when(e) == "25 Jan – 5 Feb 2027"
    assert wallet.moments(e)["expires"] == "2027-02-06T12:00:00+01:00"
    e = an(31922, start=dt.date(2026, 12, 30), end=dt.date(2027, 1, 2))
    assert wallet.when(e) == "30 Dec 2026 – 2 Jan 2027"
    assert wallet.when(an()) == ""


def test_a_whole_day_says_day_and_coordinates_come_from_the_event(rsvc, world, gw, bea):
    v = make_event(world, world.ada)
    v["kind"], v["created_at"] = 31922, v["created_at"] + 5
    v["tags"] = [t for t in v["tags"] if t[0] not in ("start", "end")]
    day = (dt.date.today() + dt.timedelta(days=9)).isoformat()
    v["tags"] += [["start", day], ["g", "u151"], ["g", "u151710dv"]]
    with TestClient(create_app(rsvc)) as c:
        r = c.get(API + bea + "/ticket.pkpass", headers=HOST)
    p, _ = opened(r.content)
    assert fields(p, "headerFields")["date"][0] == "DAY"
    assert "," not in fields(p, "secondaryFields")["when"][1]
    [at] = p["locations"]
    assert abs(at["latitude"] - 50.85) < 0.2 and abs(at["longitude"] - 4.35) < 0.3
    assert wallet.place_of(an(version={"tags": [["g", "u15171"]]})) is None  # too coarse
    assert wallet.place_of(an(version={"tags": [["g", "ailo!!!!"], ["g"]]})) is None


def test_a_pass_that_opens_days_and_the_days_are_stacked_with_it(rsvc, world, gw, bea):
    ada, coord = world.ada, f"31923:{pk(world.ada)}:{D}"
    with TestClient(create_app(rsvc)) as c:
        before, _ = opened(c.get(API + bea + "/ticket.pkpass", headers=HOST).content)
        start = int(time.time()) + 8 * 86400
        day = [["d", "day001"], ["title", "Day 1"], ["start", str(start)], ["a", coord]]
        world.put(ada, 9007, [["h", "ev-day001"]])
        world.put(ada, 31923, day)
        tags = [["d", "day001:rsvp"], ["a", f"31923:{pk(ada)}:day001"], ["title", "Day RSVP"]]
        world.put(ada, 30402, [*tags, ["requires", coord, f"{D}:std"]])
        member_of = [["h", "ev-day001"], ["p", pk(world.bea), "member"]]
        world.put(world.gkey, 9000, [*member_of, ["ticket", "day001:rsvp"]])
        after, _ = opened(c.get(API + bea + "/ticket.pkpass", headers=HOST).content)
        code = checkin.ticket_code(rsvc, "day001", pk(world.bea))
        r = c.get(f"/api/v1/events/day001/t/{code}/ticket.pkpass", headers=HOST)
        one, _ = opened(r.content)
    said = "Show this QR code at the door."
    assert fields(before, "backFields")["door"][1] == said
    assert fields(after, "backFields")["door"][1] == (
        said + " This code works on every day you picked."
    )
    assert fields(one, "backFields")["door"][1] == said
    # each day its own card, stacked with the pass
    assert one["groupingIdentifier"] == after["groupingIdentifier"] == f"belfry.test:{D}"
    assert one["serialNumber"] != after["serialNumber"]
    assert one["barcodes"][0]["message"].endswith(code)


# ── the look ────────────────────────────────────────────────────────────────────────────────
def png(color, size=(300, 200), fmt="PNG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA" if fmt == "PNG" else "RGB", size, color).save(buf, fmt)
    return buf.getvalue()


def test_the_communitys_logo_and_colours(rsvc, world, gw, bea, monkeypatch):
    read = []
    monkeypatch.setitem(
        branding._cache,
        "profile",
        {"picture": "https://img.example.org/logo.png", "primary_color": "#ffe9a0"},
    )
    pictures = {"now": png((200, 0, 0, 255), (300, 300))}
    monkeypatch.setattr(wallet, "_logo_bytes", lambda svc, url: read.append(url) or pictures["now"])
    with TestClient(create_app(rsvc)) as c:
        p, files = opened(c.get(API + bea + "/ticket.pkpass", headers=HOST).content)
        c.get(API + bea + "/ticket.pkpass", headers=HOST)
    assert read == ["https://img.example.org/logo.png"]  # drawn once
    icon = Image.open(io.BytesIO(files["icon@3x.png"])).convert("RGB")
    assert icon.getpixel((57, 57)) == (200, 0, 0)
    # a pale brand colour is darkened until it reads; the words on it are readable too

    def hexed(rgb):
        return "#" + "".join(f"{int(x):02x}" for x in rgb[4:-1].split(","))

    assert branding.contrast(hexed(p["backgroundColor"]), hexed(p["foregroundColor"])) >= 4.5
    # JPEG and WebP too; anything else is the community's initial, never an error
    for good in (png("green", fmt="JPEG"), png("green", fmt="WEBP")):
        assert wallet._tile(good, "The Garden", "#112233").getpixel((330, 330)) == pytest.approx(
            (0, 128, 0), abs=3
        )
    initial = wallet._tile(None, "The Garden", "#112233").tobytes()
    for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a", b"\x89PNG\r\n", b"x" * 99):
        assert wallet._tile(bad, "The Garden", "#112233").tobytes() == initial
    assert wallet._tile(None, "村", "#112233").getextrema() != ((255, 255),) * 3


def test_the_logo_is_read_inside_or_from_public_addresses_only(rsvc, monkeypatch):
    import httpx

    from belfry_onboarding import linkpreview

    asked = []

    def handle(request):
        asked.append(str(request.url))
        return httpx.Response(200, content=b"logo")

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(wallet.httpx, "stream", lambda m, url, timeout: client.stream(m, url))
    rsvc.settings.also_domains = "old.example"
    blob = "a" * 64 + ".png"
    for host in ("belfry.test", "old.example"):  # its own Blossom, by either name
        assert wallet._logo_bytes(rsvc, f"https://blossom.{host}/{blob}") == b"logo"
    assert asked == [f"http://blossom-gate/{blob}"] * 2
    monkeypatch.setattr(linkpreview, "resolve", lambda host: ["10.0.0.7"])
    linkpreview.forget()
    assert wallet._logo_bytes(rsvc, "https://img.example.org/logo.png") is None
    assert len(asked) == 2


def test_words_are_one_plain_line():
    assert wallet.plain("a\n b‮\x00c", 50) == "a b c"
    assert wallet.plain("x" * 50, 10) == "x" * 9 + "…"
    assert wallet._near("The hall, 12 Mill Road, Riverside") == "The hall, 12 Mill Road"


# ── the mail ────────────────────────────────────────────────────────────────────────────────
def test_the_mail_of_a_person_going_has_the_two_links(rsvc, world, gw, keycast):
    ada = member(rsvc, "ada@belfry.test", "Ada")
    make_event(world, ada)
    with TestClient(create_app(rsvc)) as c:
        gus = {"name": "Gus", "email": "gus@example.org"}
        assert call(c, PrivateKey(), "POST", f"/{D}/join", gus).status_code == 200
        mailer.SENT.clear()
        events.watch(rsvc)
        [m] = [m for m in mailer.SENT if m["Subject"] == "You're going to Garden day"]
        text = m.get_body(preferencelist=("plain",)).get_content()
        [line] = [x for x in text.splitlines() if "Wallet" in x]
        assert "Add to Apple Wallet (https://belfry.belfry.test/api/v1/events/" in line
        link = line.split("Add to Apple Wallet (")[1].split(")")[0]
        assert c.get(link.removeprefix("https://belfry.belfry.test"), headers=HOST).status_code
        opened(c.get(link.removeprefix("https://belfry.belfry.test"), headers=HOST).content)
        assert "Add to Google Wallet (" in line


def test_the_mail_without_a_gateway_is_as_before(rsvc, world, keycast):
    ada = member(rsvc, "ada@belfry.test", "Ada")
    make_event(world, ada)
    assert wallet.mail_line(rsvc, events.load(rsvc, D), "a" * 64) == []


def test_settings_from_compose_are_text():
    s = Settings(PUSH_GATEWAY_URL="", BELFRY_NSEC="", HOOK_TOKEN="x", _env_file=None)
    svc = type("S", (), {"settings": s})()
    assert wallet.gateway_url(svc) == "" and wallet.offers(svc) == wallet.NOTHING
