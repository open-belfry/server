"""The console's Monitor (monitor.py): one kinds table, what may leave the server, the page."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import community, monitor, mypass
from belfry_onboarding.app import create_app
from belfry_onboarding.nip46check import sign_event

KEY = PrivateKey(b"\x07" * 32)
PUB = KEY.public_key_xonly.format().hex()
OTHER = "b" * 64


@pytest.fixture
def belfry(services):
    services.settings.pass_page_oidc_client_secret = "pass-secret"
    services.settings.pass_page_secret = "p" * 32
    services.settings.belfry_nsec = PrivateKey(b"\x09" * 32).secret.hex()
    return services


@pytest.fixture
def web(belfry):
    with TestClient(create_app(belfry), follow_redirects=False) as c:
        yield c


def member(odoo, name="Alice", tier="week") -> int:
    partner = odoo.add("res.partner", name=name, belfry_member_number=f"M-{name}")
    odoo.add("belfry.pass", partner_id=partner, tier=tier, state="active")
    return partner


def sign_in(web, services, partner: int) -> None:
    cookie = mypass._sign(services, {"kind": "session", "partner": partner}, 3600)
    web.cookies.set(mypass.SESSION_COOKIE, cookie)


def ev(kind: int, content: str = "", tags: list | None = None, ago: int = 5) -> dict:
    return sign_event(
        KEY.secret,
        {
            "kind": kind,
            "created_at": int(time.time()) - ago,
            "tags": tags or [],
            "content": content,
        },
    )


# ── the one table ───────────────────────────────────────────────────────────────────────────
def test_every_kind_has_a_name_an_icon_a_meaning_and_a_fixed_https_link():
    for kind, info in monitor.KINDS.items():
        assert isinstance(kind, int)
        assert info["name"] and info["what"].endswith(".") and "\n" not in info["what"]
        assert info["icon"] in monitor.ICONS, kind
        assert info["mode"] in (monitor.OPEN, monitor.JSON_ONLY, monitor.SEALED, monitor.COUNT)
        assert info["refs"], kind
        for ref in info["refs"]:
            assert (
                ref["url"].startswith(
                    ("https://github.com/nostr-protocol/nips/", "https://openbelfry.org/docs/")
                )
                or ref["url"] == monitor.BLOSSOM_URL
            )
    assert monitor.UNKNOWN_KIND["refs"][0]["label"] == "Look it up"
    assert monitor.kind_info(4242) is monitor.UNKNOWN_KIND


def test_the_table_covers_what_a_belfry_writes():
    for kind in (0, 1, 5, 7, 9, 1059, 1111, 1985, 2100, 2101, 2103, 2110, 8570, 8571, 8572, 8573,
                 8576, 8577, 9000, 9021, 22242, 28572, 30023, 30078, 31923, 39000):  # fmt: skip
        assert kind in monitor.KINDS or kind == 8576, kind


def test_the_script_and_the_old_page_have_no_kinds_table_of_their_own():
    js = (Path(monitor.__file__).parent / "static" / "monitor.js").read_text()
    assert "NIP-" not in js and "nostr-protocol" not in js and "openbelfry.org" not in js
    assert not hasattr(community, "KIND_NAMES") and not hasattr(community, "MONITOR_JS")


# ── what may leave the server ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", [8571, 8572, 8573, 28572, 21059])
def test_private_kinds_leave_as_a_count_and_nothing_else(kind):
    e = ev(kind, "c2VjcmV0", [["p", OTHER], ["d", "e" * 64]])
    what, data = monitor.shown(e, "members")
    assert what == "count" and data == {"kind": kind, "relay": "members", "hour": True}
    wire = monitor.sse(what, data)
    assert wire.startswith("event: count\n")
    for secret in (e["id"], e["pubkey"], e["sig"], OTHER, "c2VjcmV0", "e" * 64):
        assert secret not in wire


def test_a_gift_wrap_is_listed_without_its_content():
    what, data = monitor.shown(ev(1059, "QUJDRA==", [["p", OTHER]]), "members")
    assert what == "event" and "content" not in data and data["hide"] == "enc"
    assert data["tags"] == [["p", OTHER]] and "QUJDRA" not in monitor.sse(what, data)


def test_app_data_shows_plain_json_and_never_an_encrypted_text():
    _, plain = monitor.shown(ev(30078, json.dumps({"order": ["general"]}), [["d", "x"]]), "members")
    assert json.loads(plain["content"]) == {"order": ["general"]} and "hide" not in plain
    _, sealed = monitor.shown(ev(30078, "AbCdEf012345==", [["d", "belfry:read"]]), "members")
    assert "content" not in sealed and sealed["hide"] == "enc"


def test_an_unknown_kind_is_listed_without_its_content():
    _, data = monitor.shown(ev(4242, "who knows"), "members")
    assert "content" not in data and data["hide"] == "unk"


def test_a_note_keeps_its_text_and_long_parts_are_cut():
    _, data = monitor.shown(ev(1, "hello"), "members")
    assert data["content"] == "hello" and data["ok"] is True and "rx" not in data
    _, long = monitor.shown(ev(1, "x" * 20000, [["t", "y" * 900]] * 150), "members", live=True)
    assert len(long["content"]) == monitor.MAX_CONTENT and len(long["tags"]) == monitor.MAX_TAGS
    assert len(long["tags"][0][1]) == monitor.MAX_TAG_TEXT and long["cut"] and long["rx"]


def test_signature_checked_only_when_it_really_verifies():
    good = ev(1, "hello")
    assert monitor.checked(good)
    forged = dict(good, content="hello!")
    assert not monitor.checked(forged)
    _, data = monitor.shown(forged, "members")
    assert "ok" not in data
    assert "ok" not in monitor.shown(dict(good, sig="0" * 128), "members")[1]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "text",
        {},
        {
            "id": "zz",
            "pubkey": PUB,
            "kind": 1,
            "created_at": 1,
            "tags": [],
            "content": "",
            "sig": "",
        },
        {"id": "a" * 64, "pubkey": PUB, "kind": "1", "created_at": 1, "tags": [], "content": ""},
        {"id": "a" * 64, "pubkey": PUB, "kind": 1, "created_at": 1, "tags": "x", "content": ""},
    ],
)
def test_a_malformed_event_is_dropped(bad):
    assert monitor.shown(bad, "members") is None


# ── the address ─────────────────────────────────────────────────────────────────────────────
def test_filters_from_the_address_are_checked_strictly():
    assert monitor.clean_author(PUB) == PUB
    for bad in ("", "abc", PUB.upper(), PUB + "0", "<script>", "npub1xyz"):
        assert monitor.clean_author(bad) == ""
    assert monitor.clean_kind("1059") == "1059"
    for bad in ("", "-1", "1e3", "999999", "1 or 1", "<b>"):
        assert monitor.clean_kind(bad) == ""
    assert monitor.clean_tab("kinds") == "kinds" and monitor.clean_tab("<x>") == "events"
    assert monitor.filters("<x>", "y") == monitor.filters()
    assert all("authors" not in f and "kinds" not in f for f in monitor.filters())
    assert monitor.filters(PUB, "7") == [
        {"limit": monitor.FILTER_WINDOW, "authors": [PUB], "kinds": [7]}
    ]


def test_the_page_never_prints_text_from_the_address(web, belfry, odoo):
    sign_in(web, belfry, member(odoo))
    r = web.get(
        "/monitor?author=%3Cscript%3Ealert(1)%3C/script%3E&kind=zzTOKENzz&tab=%22%3E%3Cu%3Ezz"
    )
    assert r.status_code == 200
    assert "alert(1)" not in r.text and "zzTOKENzz" not in r.text and "<u>zz" not in r.text
    data = json.loads(re.search(r'id="mon-data">(.*?)</script>', r.text, re.S).group(1))
    assert data["author"] == "" and data["kind"] == "" and data["tab"] == "events"
    ok = web.get(f"/monitor?author={PUB}&kind=7&tab=kinds").text
    data = json.loads(re.search(r'id="mon-data">(.*?)</script>', ok, re.S).group(1))
    assert (data["author"], data["kind"], data["tab"]) == (PUB, "7", "kinds")


# ── the page ────────────────────────────────────────────────────────────────────────────────
def test_the_page_draws_one_card_per_relay_and_only_the_relays_there_are(web, belfry, odoo):
    sign_in(web, belfry, member(odoo))
    text = web.get("/monitor").text
    assert len(monitor.sources(belfry)) == 1
    assert text.count('class="rc') == 1 and "Members-only relay" in text
    assert "Public relay" not in text
    assert "Every event on this belfry's relay, as it arrives." in text
    for words in ("Events", "Authors", "Kinds", "Search the text of events", "All authors",
                  "All kinds", "Pause"):  # fmt: skip
        assert words in text
    data = json.loads(re.search(r'id="mon-data">(.*?)</script>', text, re.S).group(1))
    assert data["kinds"]["7"]["name"] == "Reaction" and data["max"] == 500
    assert [r["kind"] for r in data["relays"]] == ["members"]
    assert "ws://" not in text.split('id="mon-data"')[1].split("</script>")[0]  # internal address


def test_the_page_loads_nothing_from_elsewhere(web, belfry, odoo):
    sign_in(web, belfry, member(odoo))
    text = web.get("/monitor").text
    body = text[text.index('class="mz') : text.index("/static/monitor.js")]
    assert not re.findall(r'(?:src|href)="https?://', body)  # links come from the table, in data
    js = (Path(monitor.__file__).parent / "static" / "monitor.js").read_text()
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "eval(" not in js
    assert not re.findall(r"https?://(?!www\.w3\.org/2000/svg)", js)
    assert set(re.findall(r'(?:fetch|EventSource)\("([^"?]+)', js)) == {
        "/monitor/people",
        "/monitor/stream",
    }


def test_people_have_names_and_roles_never_a_key_as_a_name(web, belfry, odoo, relay):
    sign_in(web, belfry, member(odoo))
    relay.events.append(
        {"id": "1" * 64, "pubkey": PUB, "kind": 0, "created_at": 5, "tags": [],
         "content": json.dumps({"name": "<b>Carol</b>"}), "sig": "x"}
    )  # fmt: skip
    got = web.get(f"/monitor/people?p={PUB},{OTHER},notakey").json()
    assert set(got) == {PUB, OTHER}
    assert got[PUB]["name"] == "<b>Carol</b>" and got[PUB]["who"] == "outside"  # text, not markup
    assert got[PUB]["known"] == "1" and got[PUB]["npub"].startswith("npub1")
    assert got[OTHER] == {
        "name": community.UNKNOWN,
        "who": "not recognised",
        "known": "",
        "npub": got[OTHER]["npub"],
    }


def test_the_monitor_is_for_members(web, belfry, odoo):
    for path in ("/monitor/people?p=" + PUB, "/monitor/stream", "/monitor/names"):
        assert web.get(path).status_code == 401
    sign_in(web, belfry, member(odoo, "Gus", tier="guest"))
    assert web.get("/monitor/people?p=" + PUB).status_code == 401
    assert web.get("/monitor/stream").status_code == 401


# ── the stream ──────────────────────────────────────────────────────────────────────────────
def test_the_stream_filters_before_anything_reaches_the_browser(belfry, monkeypatch):
    import websockets.asyncio.client as wsclient

    note, private, wrap = ev(1, "hi"), ev(8572, "c2VjcmV0", [["p", OTHER]]), ev(1059, "QUJD")
    late = ev(1, "later", ago=0)
    sent: list = []

    class FakeWS:
        def __init__(self):
            self.queue = [
                json.dumps(["AUTH", "challenge"]),
                json.dumps(["EVENT", "monitor", private]),
                json.dumps(["EVENT", "monitor", note]),
                json.dumps(["EVENT", "monitor", wrap]),
                json.dumps(["EVENT", "other", note]),
                json.dumps(["EOSE", "monitor"]),
                json.dumps(["EVENT", "monitor", late]),
            ]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def send(self, m):
            sent.append(json.loads(m))
            if sent[-1][0] == "AUTH":
                self.queue.insert(0, json.dumps(["OK", sent[-1][1]["id"], True, ""]))

        async def recv(self):
            if self.queue:
                return self.queue.pop(0)
            await asyncio.sleep(30)

    monkeypatch.setattr(wsclient, "connect", lambda *a, **k: FakeWS())

    class Req:
        async def is_disconnected(self):
            return False

    async def collect():
        out = []
        async for chunk in community.relay_stream(belfry, monitor.filters(), Req()):
            out.append(chunk)
            if len(out) == 4:
                break
        return out

    chunks = asyncio.run(collect())
    assert chunks[0] == 'event: count\ndata: {"kind":8572,"relay":"members","hour":true}\n\n'
    assert json.loads(chunks[1][6:])["content"] == "hi"
    assert "content" not in json.loads(chunks[2][6:])
    last = json.loads(chunks[3][6:])
    assert last["content"] == "later" and last["rx"]
    everything = "".join(chunks)
    assert (
        "c2VjcmV0" not in everything and private["id"] not in everything and OTHER not in everything
    )
    reqs = [m for m in sent if m[0] == "REQ"]
    assert len(reqs) == 2 and reqs[0][2:] == monitor.filters()  # asked again after AUTH
