"""What device a session is (device.py, apps.session_name, sessionnames.py; docs/encrypted.md
§29): the name a session gets when it is made, POST /api/sessions/device, the ``device`` of
GET /api/me/sessions, and that none of it changes which sessions are chat sessions or what
the published device lists say."""

# ruff: noqa: F811
from __future__ import annotations

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import apps, device, discovery, sessionnames
from belfry_onboarding.app import create_app
from belfry_onboarding.register import Register

from .test_devices import chain_of, lists, m, member, pub  # noqa: F401 — fixtures
from .test_holder_invites import BASE, post

CHROME_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
OKHTTP = "Belfry/0.10.0 (Linux; Android 15) okhttp/4.12.0"
CHAT = "https://chat.belfry.test"
_tick = iter(range(10_000))


@pytest.fixture
def names(m, odoo, tmp_path):
    """The belfry of test_devices, with the own register's ``session_names`` table."""
    reg = Register(tmp_path / "names.sqlite", m.settings)
    for method in ("session_names", "session_name_set", "session_name_forget"):
        setattr(odoo, method, getattr(reg, method))
    yield m
    reg._db.close()


@pytest.fixture
def web(names):
    with TestClient(create_app(names)) as c:
        yield c


def session(m, token, name, origin=None) -> tuple[PrivateKey, dict]:
    key = PrivateKey()
    more = {"origin": origin} if origin else {}
    return key, m.keycast.create_bunker(token, name, pub(key), **more)


def row(name, origin="", client=""):
    return {"application_name": name, "redirect_origin": origin, "client_pubkey": client}


# ── the value a client names ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("Pixel 8", "Pixel 8"),
        ("  Pixel 8  ", "Pixel 8"),
        ("Xavier's iPhone 15 Pro", "Xavier's iPhone 15 Pro"),
        ("Pixel · 8", "Pixel 8"),
        ("Pixel·8", "Pixel 8"),
        ("x" * 40, "x" * 40),
        ("x" * 41, ""),
        ("", ""),
        ("   ", ""),
        (" · ", ""),
        ("Pixel\n8", ""),
        ("Pixel\t8", ""),
        ("Pixel\x008", ""),
        ("Pixel​8", ""),
        (None, ""),
        (8, ""),
        (["Pixel 8"], ""),
        ({"name": "Pixel 8"}, ""),
    ],
)
def test_a_named_device_is_cleaned_or_ignored(sent, kept):
    assert device.clean(sent) == kept


def test_a_name_never_outgrows_what_the_signer_keeps():
    full = device.join("Belfry for Android", "x" * 39 + " y")
    assert len(full) <= device.NAME_MAX and not full.endswith(" ")
    assert device.split(full) == ("Belfry for Android", "x" * 39)
    # and one the signer cut anyway still names the same app
    assert device.split("Belfry for Android · Pixel 8 ")[0] == "Belfry for Android"


# ── split: free text only after a phone app's own name ──────────────────────────────────────
@pytest.mark.parametrize(
    ("full", "parts"),
    [
        ("Chat · Safari on iPhone", ("Chat", "Safari on iPhone")),
        ("Chat", ("Chat", "")),
        ("Belfry for Android", ("Belfry for Android", "")),
        ("Belfry for Android · Pixel 8", ("Belfry for Android", "Pixel 8")),
        ("Belfry for iPhone · Xavier's iPhone", ("Belfry for iPhone", "Xavier's iPhone")),
        ("Belfry app · Pixel 8", ("Belfry app", "Pixel 8")),
        ("Belfry for Android · Android", ("Belfry for Android", "Android")),
        # any other app: a known browser/system label or nothing, as before
        ("Chat · Pixel 8", ("Chat · Pixel 8", "")),
        ("Chat (guest) · Pixel 8", ("Chat (guest) · Pixel 8", "")),
        ("Evil · Chat", ("Evil · Chat", "")),
        ("Something · Belfry for Android", ("Something · Belfry for Android", "")),
        ("Notes · Belfry for Android · Pixel 8", ("Notes · Belfry for Android · Pixel 8", "")),
        ("Belfry for Android · a · b", ("Belfry for Android · a · b", "")),
        ("Belfry for Android · " + "x" * 41, ("Belfry for Android · " + "x" * 41, "")),
        ("Belfry for Android · a\nb", ("Belfry for Android · a\nb", "")),
        ("Belfry for Android · ", ("Belfry for Android · ", "")),
        ("belfry for android · Pixel 8", ("belfry for android · Pixel 8", "")),
        ("Notes · Firefox on Linux", ("Notes", "Firefox on Linux")),
    ],
)
def test_split(full, parts):
    assert device.split(full) == parts


# ── which sessions are chat sessions: decided as before ─────────────────────────────────────
@pytest.mark.parametrize(
    ("name", "origin", "chat"),
    [
        ("Chat", "", True),
        ("Chat · Chrome on Mac", CHAT, True),
        ("Belfry for Android", "sh.belfry.app://connect", True),
        ("Belfry for Android · Pixel 8", "", True),
        ("Belfry for Android · Pixel 8", "sh.belfry.app://connect", True),
        ("Belfry for iPhone · Xavier's iPhone", "", True),
        ("Chat (guest) · Safari on iPhone", "", True),
        # a device label never makes another app's session one of ours…
        ("Evil · Chat", "", False),
        ("Something · Belfry for Android", "", False),
        ("Notes · Belfry for Android · Pixel 8", "", False),
        ("Chat · Pixel 8", "", False),
        ("Notes · Firefox on Linux", "", False),
        ("Notes", "", False),
        # …and a session opened from somewhere else is not, whatever it is called
        ("Belfry for Android · x", "https://evil.example", False),
        ("Belfry for Android", "https://evil.example", False),
        ("Chat · Chrome on Mac", "https://evil.example", False),
        ("Chat", "https://notes.belfry.test", False),
    ],
)
def test_chat_sessions_are_judged_by_app_and_origin(m, name, origin, chat):
    assert discovery.chat_session(m, row(name, origin)) is chat


def test_no_other_app_is_named_like_a_chat_session_with_a_device(m, odoo, keycast, monkeypatch):
    """An admin may call an app anything: its sessions never get a name that reads as the
    chat's or a phone app's with a device after it."""
    uri = "https://notes.belfry.test/"
    for chosen in (
        "Chat",
        "Chat · Safari on iPhone",
        "Belfry for Android · Pixel 8",
        "Belfry for iPhone · x",
        "Chat (guest) · Chrome on Mac",
    ):
        monkeypatch.setattr(
            apps, "display_name", lambda svc, u, chosen=chosen: chosen if u == uri else "Chat"
        )
        label = apps.session_label(m, uri)
        assert label == "notes.belfry.test", chosen
        for agent in ("", CHROME_MAC):
            made = device.name(label, agent)
            assert not discovery.chat_session(m, row(made, ""))
    monkeypatch.setattr(apps, "display_name", lambda svc, u: "Notes" if u == uri else "Chat")
    assert apps.session_label(m, uri) == "Notes"


# ── the name a new session gets ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("label", "agent", "hint", "made"),
    [
        ("Chat", CHROME_MAC, "", ("Chat · Chrome on Mac", "")),
        ("Chat", "", "", ("Chat", "")),
        ("Chat", "curl/8", "", ("Chat", "")),
        ("Chat (guest)", CHROME_MAC, "", ("Chat (guest) · Chrome on Mac", "")),
        ("Belfry for Android", OKHTTP, "Pixel 8", ("Belfry for Android · Pixel 8", "")),
        ("Belfry for Android", OKHTTP, "", ("Belfry for Android · Android", "")),
        ("Belfry for Android", OKHTTP, "a\nb", ("Belfry for Android · Android", "")),
        ("Belfry for iPhone", "Belfry/42 CFNetwork/1568 Darwin/24", "", ("Belfry for iPhone", "")),
        ("Belfry for iPhone", "", "Lina · iPhone", ("Belfry for iPhone · Lina iPhone", "")),
        # a phone app that joined as a guest: the name stays the guests', the device is kept
        ("Chat (guest)", OKHTTP, "Pixel 8", ("Chat (guest) · Android", "Pixel 8")),
        ("Chat", "", "Pixel 8", ("Chat", "Pixel 8")),
        # never for a session that is not the belfry's own chat
        ("Notes", CHROME_MAC, "Pixel 8", ("Notes · Chrome on Mac", "")),
        ("Tickets", "", "Pixel 8", ("Tickets", "")),
    ],
)
def test_session_name(m, label, agent, hint, made):
    assert apps.session_name(m, label, agent, hint) == made
    name, _ = made
    assert discovery.chat_session(m, row(name)) is (label in apps.chat_names(m))
    assert device.split(name)[0] == label


def test_what_the_request_said_is_heard_only_in_that_request(m):
    import contextvars

    def inside():
        device.heard(CHROME_MAC, " Pixel 8 ")
        return device.current(), apps.session_name(m, "Chat")

    heard, made = contextvars.copy_context().run(inside)
    assert heard == (CHROME_MAC, "Pixel 8") and made == ("Chat · Chrome on Mac", "Pixel 8")
    assert device.current() == ("", "")
    assert apps.session_name(m, "Chat") == ("Chat", "")


# ── GET /api/me/sessions ────────────────────────────────────────────────────────────────────
def shown(web, acct) -> dict[str, dict]:
    import time

    from .test_holder_invites import nip98

    at = int(time.time()) - 50 + next(_tick) % 50  # an authorization is single use
    auth = nip98(acct, BASE + "/api/me/sessions", created_at=at)
    r = web.get("/api/me/sessions", headers={"Authorization": auth})
    assert r.status_code == 200, r.text
    return {s["client_pubkey"]: s for s in r.json()["sessions"]}


def test_the_sessions_list_says_what_each_device_is(names, odoo, keycast, web):
    acct, _, token = member(names, odoo, keycast)
    phone, _ = session(names, token, "Belfry for Android · Pixel 8")
    old, _ = session(names, token, "Belfry for Android")
    laptop, _ = session(names, token, "Chat · Chrome on Mac")
    bare, _ = session(names, token, "Chat")
    notes, _ = session(names, token, "Notes")
    sessionnames.keep(names, pub(old), "Galaxy S24")
    sessionnames.keep(names, pub(notes), "Not a chat session")
    rows = shown(web, acct)
    got = {k: (v["application_name"], v["device"]) for k, v in rows.items()}
    assert got[pub(phone)] == ("Belfry for Android", "Pixel 8")
    assert got[pub(old)] == ("Belfry for Android", "Galaxy S24")
    assert got[pub(laptop)] == ("Chat", "Chrome on Mac")
    assert got[pub(bare)] == ("Chat", "")
    assert got[pub(notes)] == ("Notes", "")  # another app's session: nothing of ours on it
    assert [rows[pub(k)]["chat"] for k in (phone, old, laptop, bare, notes)] == [
        True,
        True,
        True,
        True,
        False,
    ]
    # the fields the phone apps decode are all still there
    assert {
        "application_name",
        "redirect_origin",
        "bunker_pubkey",
        "client_pubkey",
        "created_at",
        "last_activity",
        "activity_count",
        "device",
        "chat",
    } <= set(rows[pub(phone)])


# ── POST /api/sessions/device ───────────────────────────────────────────────────────────────
PATH = sessionnames.PATH


def name_it(web, key, body, agent=None):
    import json
    import time

    from .test_holder_invites import nip98

    raw = json.dumps(body).encode()
    at = int(time.time()) - 50 + next(_tick) % 50  # an authorization is single use
    headers = {
        "Authorization": nip98(key, BASE + PATH, "POST", raw, created_at=at),
        "Content-Type": "application/json",
    }
    if agent is not None:
        headers["User-Agent"] = agent
    return web.post(PATH, content=raw, headers=headers)


def test_a_session_names_its_own_device(names, odoo, keycast, web):
    acct, _, token = member(names, odoo, keycast)
    phone, _ = session(names, token, "Belfry for Android")
    other, _ = session(names, token, "Belfry for Android")
    r = name_it(web, phone, {"device": " Pixel 8 "})
    assert r.status_code == 200, r.text
    assert r.json() == {"application_name": "Belfry for Android", "device": "Pixel 8"}
    assert r.headers["cache-control"] == "no-store"
    rows = shown(web, acct)
    assert rows[pub(phone)]["device"] == "Pixel 8"
    assert rows[pub(phone)]["application_name"] == "Belfry for Android"
    assert rows[pub(other)]["device"] == ""  # only its own
    # the signer's name is not touched: what makes it a chat session stays what it was
    assert sorted(b["app_name"] for b in keycast.bunkers) == ["Belfry for Android"] * 2
    # again, with another name: the last word counts
    r = name_it(web, phone, {"device": "Pixel 9"})
    assert r.json()["device"] == "Pixel 9"


def test_a_browser_session_is_named_by_its_user_agent(names, odoo, keycast, web):
    acct, _, token = member(names, odoo, keycast)
    tab, _ = session(names, token, "Chat")
    r = name_it(web, tab, {}, CHROME_MAC)
    assert r.status_code == 200, r.text
    assert r.json() == {"application_name": "Chat", "device": "Chrome on Mac"}
    assert shown(web, acct)[pub(tab)]["device"] == "Chrome on Mac"
    # a browser nothing is known of has nothing to say
    r = name_it(web, tab, {}, "curl/8")
    assert r.status_code == 422 and r.json()["error"] == "invalid"
    assert shown(web, acct)[pub(tab)]["device"] == "Chrome on Mac"


def test_the_account_is_found_without_the_device_lists_too(names, odoo, keycast, web):
    """A session made before the belfry kept which account a device key is on: the caller
    names its account, and the signer's list is what proves it."""
    from belfry_onboarding import devices

    acct, _, token = member(names, odoo, keycast)
    other, _, _ = member(names, odoo, keycast, "Bo")
    phone, _ = session(names, token, "Belfry for iPhone")
    with devices.store(names)._lock:
        devices.store(names)._db.execute("DELETE FROM owners")
    assert name_it(web, phone, {"device": "iPhone 15"}).status_code == 404
    # naming another account's key finds no session of this key there
    r = name_it(web, phone, {"device": "iPhone 15", "pubkey": pub(other)})
    assert r.status_code == 404 and r.json()["error"] == "no_session"
    r = name_it(web, phone, {"device": "iPhone 15", "pubkey": pub(acct)})
    assert r.status_code == 200 and r.json()["device"] == "iPhone 15"


@pytest.mark.parametrize("bad", ["", "   ", "x" * 41, "a\nb", 7, ["Pixel"], {"a": 1}])
def test_an_unusable_name_is_refused_and_changes_nothing(names, odoo, keycast, web, bad):
    acct, _, token = member(names, odoo, keycast)
    phone, _ = session(names, token, "Belfry for Android · Pixel 8")
    r = name_it(web, phone, {"device": bad})
    assert r.status_code == 422 and r.json()["error"] == "invalid", r.text
    assert shown(web, acct)[pub(phone)]["device"] == "Pixel 8"


def test_only_a_live_chat_session_names_itself(names, odoo, keycast, web, monkeypatch):
    acct, _, token = member(names, odoo, keycast)
    notes, _ = session(names, token, "Notes · Firefox on Linux")
    away, _ = session(names, token, "Belfry for Android · x")
    real = names.keycast.list_sessions

    def listed(tok):  # the signer recorded where that one was opened from
        return [
            {**r, "redirect_origin": "https://evil.example"}
            if r.get("client_pubkey") == pub(away)
            else r
            for r in real(tok)
        ]

    monkeypatch.setattr(names.keycast, "list_sessions", listed)
    phone, made = session(names, token, "Belfry for Android")
    r = name_it(web, notes, {"device": "Pixel 8"})
    assert r.status_code == 409 and r.json()["error"] == "not_chat"
    r = name_it(web, away, {"device": "Pixel 8"})
    assert r.status_code == 409 and r.json()["error"] == "not_chat"
    # a key that is no session; the account's own key
    for key in (PrivateKey(), acct):
        r = name_it(web, key, {"device": "Pixel 8"})
        assert r.status_code == 404 and r.json()["error"] == "no_session", r.text
    assert name_it(web, phone, {"device": "Pixel 8"}).status_code == 200
    # ended: the name goes with it, and the key names nothing any more
    names.keycast.revoke_session(token, made["bunker_pubkey"])
    assert sessionnames.stored(names, [pub(phone)]) == {}
    r = name_it(web, phone, {"device": "Pixel 8"})
    assert r.status_code == 404 and r.json()["error"] == "no_session"
    rows = shown(web, acct)
    assert rows[pub(notes)]["device"] == "Firefox on Linux" and not rows[pub(notes)]["chat"]
    assert rows[pub(away)]["device"] == "x" and not rows[pub(away)]["chat"]


def test_a_signer_that_does_not_answer_and_a_bad_signature(names, odoo, keycast, web, monkeypatch):
    acct, _, token = member(names, odoo, keycast)
    phone, _ = session(names, token, "Belfry for Android")

    def down(_token):
        raise RuntimeError("down")

    monkeypatch.setattr(names.keycast, "list_sessions", down)
    r = name_it(web, phone, {"device": "Pixel 8"})
    assert r.status_code == 503 and r.json()["error"] == "signer"
    assert web.post(PATH, json={"device": "Pixel 8"}).status_code == 401


def test_without_the_own_register_it_says_so(m, odoo, keycast):
    acct, _, token = member(m, odoo, keycast)
    phone, _ = session(m, token, "Belfry for Android")
    with TestClient(create_app(m)) as c:
        r = name_it(c, phone, {"device": "Pixel 8"})
        assert r.status_code == 409 and r.json()["error"] == "unsupported"
        assert shown(c, acct)[pub(phone)]["device"] == ""


def test_the_one_who_removed_a_device_is_named_with_its_device(names, odoo, keycast, web):
    from belfry_onboarding import devices

    acct, _, token = member(names, odoo, keycast)
    phone, made = session(names, token, "Chat · Safari on iPhone")
    tablet, _ = session(names, token, "Belfry for Android")
    assert name_it(web, tablet, {"device": "Pixel Tablet"}).status_code == 200
    r = post(
        web,
        acct,
        "/api/me/sessions/revoke",
        {"bunker_pubkey": made["bunker_pubkey"], "by": pub(tablet)},
    )
    assert r.status_code == 200, r.text
    gone = devices.store(names).removal(pub(phone))
    assert gone["by_name"] == "Belfry for Android · Pixel Tablet"


# ── the published device lists carry keys, never a name ─────────────────────────────────────
def test_a_device_name_changes_nothing_in_the_published_list(names, odoo, keycast, web):
    acct, _, token = member(names, odoo, keycast)
    plain, _ = session(names, token, "Belfry for Android")
    named, _ = session(names, token, "Belfry for Android · Pixel 8 of Xavier")
    before = lists(names, pub(acct))
    assert chain_of(names, pub(acct))[-1] == sorted([pub(plain), pub(named)])
    assert name_it(web, plain, {"device": "Galaxy S24 secret-name"}).status_code == 200
    from belfry_onboarding import devices

    assert devices.refresh(names, pub(acct)) == "same"
    after = lists(names, pub(acct))
    assert after == before  # no new list, and the old ones as they were
    for e in after:
        assert e["content"] == ""
        assert {t[0] for t in e["tags"]} <= {"p", "n", "prev", "device"}
        for t in e["tags"]:
            if t[0] == "device":
                assert len(t) == 2 and len(t[1]) == 64
        assert "Pixel" not in repr(e) and "Galaxy" not in repr(e) and "Android" not in repr(e)


# ── sign-ins on the community's website ─────────────────────────────────────────────────────
def test_my_website_sign_ins_are_listed_apart_and_can_be_ended(names, odoo, keycast, tmp_path):
    """A website sign-in's key can stand on the device list: its owner is told what it is."""
    import time

    from belfry_onboarding.sitesessions import IDLE_DAYS

    from .test_holder_invites import get

    reg = Register(tmp_path / "site.sqlite", names.settings)
    for method in ("site_put", "site_get", "site_list", "site_drop", "site_touch"):
        setattr(odoo, method, getattr(reg, method))
    acct, partner, token = member(names, odoo, keycast)
    now = int(time.time())
    here, old, other = pub(PrivateKey()), pub(PrivateKey()), pub(PrivateKey())
    reg.site_put(here, partner, "Safari on Mac", now, 10)
    reg.site_put(old, partner, "Chrome on Mac", now - (IDLE_DAYS + 1) * 86400, 10)
    reg.site_put(other, partner + 1000, "Edge on Windows", now, 10)
    with TestClient(create_app(names)) as c:
        session(names, token, "Chat · Safari on iPhone")
        out = get(c, acct, "/api/me/sessions").json()
        assert [w["client_pubkey"] for w in out["website"]] == [here]
        w = out["website"][0]
        assert w["device"] == "Safari on Mac" and w["website"] == names.settings.nip05_domain
        assert w["created_at"] == now and w["last_activity"] == now
        assert all(s.get("client_pubkey") != here for s in out["sessions"])
        # somebody else's is not mine to end
        r = post(c, acct, "/api/me/sessions/revoke", {"client_pubkey": other})
        assert r.status_code == 404 and reg.site_get(other)
        r = post(c, acct, "/api/me/sessions/revoke", {"client_pubkey": here})
        assert r.status_code == 200 and reg.site_get(here) is None
        assert get(c, acct, "/api/me/sessions").json()["website"] == []
        # neither key: as before
        assert post(c, acct, "/api/me/sessions/revoke", {}).status_code == 422
    reg._db.close()
