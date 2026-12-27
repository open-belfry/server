"""The web app for all of a person's communities (multiapp.py, docs/multi-app.md): accepted
until an admin removes it, what its origin may read then, what its sessions are called, and that turning
it off ends those and no others."""

# ruff: noqa: F811
from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import (
    applyverified,
    apps,
    appshome,
    community,
    device,
    devices,
    discovery,
    multiapp,
    sales,
    usernames,
)
from belfry_onboarding.app import create_app
from belfry_onboarding.settings import MULTI_APP_ORIGIN, Settings

from .test_cards import START, _confirm_mail, land  # noqa: F401 — fixtures
from .test_guests import _code, published, rsvc  # noqa: F401 — fixtures
from .test_holder_invites import nip98
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales_console import H, post, signed_in

APP = "https://app.openbelfry.org"
HOST = {"Host": "belfry.belfry.test"}
CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131"
LOOK_ALIKES = [
    "http://app.openbelfry.org",
    "https://app.openbelfry.org:8443",
    "https://app.openbelfry.org:443",
    "https://app.openbelfry.org/",
    "https://x.app.openbelfry.org",
    "https://openbelfry.org",
    "https://app.openbelfry.org.evil.test",
    "https://evil-app.openbelfry.org",
    "https://app.openbelfry.orgx",
    "HTTPS://APP.OPENBELFRY.ORG",
    "null",
    "",
]


@pytest.fixture
def belfry(world, monkeypatch):
    """A belfry with its own sign-in and register, its admin (Ada) with an account."""
    svc, _published, keycast, _ada, ada_id, _stewards = world
    svc.settings.pass_signin = "belfry"
    svc.settings.pass_page_secret = "pass-page-secret"
    applyverified.PER_IP._seen.clear()
    usernames._taken.clear()
    monkeypatch.setattr(multiapp, "SETTLE_SECONDS", 0)
    svc.odoo.set_param(multiapp.PARAM, multiapp.OFF)  # removed by an admin: each test adds it
    return svc


def preflight(c, origin, path="/api/v1/me", method="GET"):
    return c.options(
        path, headers={**HOST, "Origin": origin, "Access-Control-Request-Method": method}
    )


def allowed(r) -> str | None:
    assert "access-control-allow-credentials" not in r.headers
    return r.headers.get("access-control-allow-origin")


def named(svc, partner) -> list[str]:
    token = community.member_token(svc, partner)[1]
    return sorted(s["application_name"] for s in svc.keycast.list_sessions(token))


def login(c, key, email, origin=None):
    c.headers["user-agent"] = CHROME
    c.headers.pop("origin", None)
    if origin:
        c.headers["origin"] = origin
    try:
        r = call(c, key, "/login/start", {"email": email})
        if r.status_code != 202:
            return r
        return call(c, key, "/login/verify", {"email": email, "code": _code()})
    finally:
        c.headers.pop("origin", None)


def wait(until, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        time.sleep(0.02)
    return False


# ── the setting ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "want"),
    [
        (None, MULTI_APP_ORIGIN),
        ("", MULTI_APP_ORIGIN),  # what Compose passes for an unset one
        ("  ", MULTI_APP_ORIGIN),
        ("https://app.example.org", "https://app.example.org"),
        ("http://app.example.org", ""),
        ("https://app.example.org/", ""),
        ("https://app.example.org/x", ""),
        ("https://app.example.org:8443", ""),
        ("https://u@app.example.org", ""),
        ("https://*.example.org", ""),
        ("https://a.org https://b.org", ""),
        ("https://localhost", ""),
        ('https://a.org"', ""),
        ("*", ""),
    ],
)
def test_the_setting_from_the_environment(monkeypatch, text, want):
    """As Docker passes it: text. A wrong one switches the app off, never the service."""
    monkeypatch.delenv("MULTI_APP_ORIGIN", raising=False)
    if text is not None:
        monkeypatch.setenv("MULTI_APP_ORIGIN", text)
    assert Settings(HOOK_TOKEN="x", _env_file=None).multi_app_origin == want


def test_no_address_no_switch(belfry):
    belfry.settings.multi_app_origin = ""
    with pytest.raises(ValueError):
        multiapp.turn(belfry, True)
    assert not multiapp.enabled(belfry) and not multiapp.is_it(belfry.settings, "")
    assert "All communities" not in apps._multi_html(belfry, {"admin": True, "csrf": "x"})


# ── off, on, and who gains nothing ──────────────────────────────────────────────────────────
def test_accepted_until_an_admin_removes_it(belfry):
    belfry.odoo.set_param(multiapp.PARAM, "")  # nobody chose
    with TestClient(create_app(belfry)) as c:
        assert c.get("/.well-known/belfry.json").json()["multi_app"] == APP
        r = c.get("/api/v1/me", headers={**HOST, "Origin": APP})
        assert r.json().get("error") != "app_off" and allowed(r) == APP
        multiapp.turn(belfry, False)
        assert "multi_app" not in c.get("/.well-known/belfry.json").json()
    multiapp._cache.update(at=0.0, register=None, stored=None)  # a restart
    multiapp.round_(belfry)
    assert not multiapp.enabled(belfry)  # the choice stays


def test_another_address_than_the_projects_own_needs_an_admin(belfry):
    belfry.odoo.set_param(multiapp.PARAM, "")
    belfry.settings.multi_app_origin = "https://app.example.org"
    assert not multiapp.enabled(belfry)
    multiapp.turn(belfry, True)
    assert multiapp.enabled(belfry)


def test_an_unreadable_register_at_the_start_is_off(belfry, monkeypatch):
    def broken(*a, **k):
        raise OSError("locked")

    monkeypatch.setattr(belfry.odoo, "param", broken)
    multiapp._cache.update(at=0.0, register=None, stored=None)
    assert not multiapp.enabled(belfry)


def test_removed_and_the_page_can_read_why(belfry):
    with TestClient(create_app(belfry)) as c:
        assert "multi_app" not in c.get("/.well-known/belfry.json").json()
        r = preflight(c, APP)
        assert r.status_code == 204 and allowed(r) == APP
        r = c.get("/api/v1/me", headers={**HOST, "Origin": APP})
        assert r.status_code == 403 and r.json()["error"] == "app_off"
        assert r.json()["message"] and allowed(r) == APP


def test_off_nothing_of_the_endpoint_runs(belfry):
    key = PrivateKey()
    with TestClient(create_app(belfry)) as c:
        from belfry_onboarding import mailer

        mailer.SENT.clear()
        r = login(c, key, "admin@belfry.test", APP)
        assert r.status_code == 403 and r.json()["error"] == "app_off"
        assert not mailer.SENT


def test_off_whatever_else_would_allow_it(belfry, monkeypatch):
    """A wildcard, the configured origins, an approved app: only the switch counts."""
    monkeypatch.setattr(apps, "state", lambda svc: {APP + "/": {"approved": True}})
    with TestClient(create_app(belfry)) as c:
        for origins in ("", APP, "*"):
            belfry.settings.api_cors_origins = origins
            r = c.get("/api/v1/me", headers={**HOST, "Origin": APP})
            assert r.status_code == 403 and r.json()["error"] == "app_off"


def test_on_it_reads_what_the_chat_reads(belfry):
    multiapp.turn(belfry, True)
    chat = "https://chat.belfry.test"
    with TestClient(create_app(belfry)) as c:
        assert c.get("/.well-known/belfry.json").json()["multi_app"] == APP
        for path, method in (
            ("/api/v1/me", "GET"),
            ("/api/v1/login/start", "POST"),
            ("/api/v1/cards/abc234/claim-start", "POST"),  # the chat's alone (_chat_only)
            ("/api/v1/events/x/cohost-invites", "POST"),
        ):
            for origin in (APP, chat):
                r = preflight(c, origin, path, method)
                assert r.status_code == 204 and allowed(r) == origin, (path, origin)
        r = c.get("/api/v1/me", headers={**HOST, "Origin": APP})  # errors too
        assert r.status_code == 401 and allowed(r) == APP
        # elsewhere in the service it is nobody
        assert allowed(c.get("/health", headers={"Origin": APP})) is None


def test_the_website_and_its_previews_gain_nothing(belfry):
    sites = ("https://belfry.test", "https://preview.belfry.test", "https://x.preview.belfry.test")
    paths = ("/api/v1/cards/abc234/claim-start", "/api/v1/events/x/cohost-invites", "/api/v1/me")
    with TestClient(create_app(belfry)) as c:
        before = [(preflight(c, s, p, "POST").status_code) for s in sites for p in paths]
        multiapp.turn(belfry, True)
        assert before == [(preflight(c, s, p, "POST").status_code) for s in sites for p in paths]
        assert before[:2] == [403, 403]


@pytest.mark.parametrize("origin", LOOK_ALIKES)
def test_look_alikes_are_nobody(belfry, origin):
    with TestClient(create_app(belfry)) as c:
        for on in (False, True):
            multiapp.turn(belfry, on)
            r = c.get("/api/v1/me", headers={**HOST, "Origin": origin})
            assert r.status_code == 401 and allowed(r) is None
            assert preflight(c, origin).status_code == 403


def test_the_console_and_cookie_pages_refuse_it_even_when_on(belfry, world):
    multiapp.turn(belfry, True)
    with TestClient(create_app(belfry), base_url="https://belfry.belfry.test") as c:
        signed_in(c, belfry, world[4])
        c.headers["origin"] = APP
        r = post(c, "/apps/part", part="multi_app", on="0")
        assert r.status_code == 303 and multiapp.enabled(belfry)
        assert allowed(c.get("/apps", headers=H)) != APP


# ── the sessions ────────────────────────────────────────────────────────────────────────────
def test_a_login_there_is_named_for_it_and_is_a_chat_session(belfry, world):
    multiapp.turn(belfry, True)
    ada_id = world[4]
    with TestClient(create_app(belfry)) as c:
        assert login(c, PrivateKey(), "admin@belfry.test", APP).json()["state"] == "signed_in"
        r = login(c, PrivateKey(), "admin@belfry.test", "https://chat.belfry.test")
        assert r.json()["state"] == "signed_in"
    assert named(belfry, ada_id) == ["All communities · Chrome on Mac", "Chat · Chrome on Mac"]
    token = community.member_token(belfry, ada_id)[1]
    rows = belfry.keycast.list_sessions(token)
    assert all(discovery.chat_session(belfry, r) for r in rows)
    assert [multiapp.is_session(belfry, r) for r in rows].count(True) == 1


def test_it_is_a_listed_device(belfry, world, monkeypatch):
    belfry.settings.device_lists = True
    belfry.settings.belfry_nsec = PrivateKey().secret.hex()
    monkeypatch.setattr(devices, "PACE_SECONDS", 0.0)
    monkeypatch.setattr(devices, "INLINE", True)
    multiapp.turn(belfry, True)
    account, token = community.member_token(belfry, world[4])
    [pass_] = belfry.odoo.search_read("belfry.pass", [["partner_id", "=", world[4]]], ["id"])
    belfry.odoo.write("belfry.pass", [pass_["id"]], {"keycast_pubkey": account})
    key = PrivateKey()
    belfry.keycast.create_bunker(token, "All communities · Chrome on Mac", pk(key))
    assert (pk(key),) in devices.entries_for(belfry, account)


def test_the_header_names_nothing_while_it_is_off(belfry):
    assert apps.session_name(belfry, "Chat", CHROME)[0] == "Chat · Chrome on Mac"
    with multiapp.speaking_for(True):
        assert apps.session_name(belfry, "Chat", CHROME)[0] == "All communities · Chrome on Mac"
        assert apps.session_name(belfry, apps.GUEST_CHAT, CHROME)[0].startswith("All communities ·")
        # an outside app stays what it is, whatever origin its request names
        assert apps.session_name(belfry, "notes.example", CHROME)[0].startswith("notes.example ·")
    assert not multiapp.here()


@pytest.mark.parametrize("name", ["All communities", "All communities · Chrome on Mac"])
def test_no_other_app_takes_the_name(belfry, monkeypatch, name):
    uri = "https://evil.test/app"
    monkeypatch.setattr(apps, "display_name", lambda svc, u: name if u == uri else "Chat")
    assert apps.session_label(belfry, uri) == "evil.test/app"
    row = {"application_name": f"{name}", "redirect_origin": "https://evil.test"}
    assert not multiapp.is_session(belfry, row)


@pytest.mark.parametrize("waiting", [APP, None])
def test_a_cards_confirm_button_names_the_page_that_waits(land, waiting):
    """The mail's button opens in the chat, or in the app: the session is the waiting page's."""
    svc = land.rsvc
    multiapp.turn(svc, True)
    made = []
    real = svc.keycast.create_bunker
    svc.keycast.create_bunker = lambda t, label, k=None: made.append(label) or real(t, label, k)
    card = land.card()
    with TestClient(create_app(svc)) as c:
        c.headers["user-agent"] = CHROME
        if waiting:
            c.headers["origin"] = waiting
        r = call(c, PrivateKey(), f"/cards/{card}/claim-start", START)
        assert r.status_code < 300, r.text
        _, token = _confirm_mail()
        c.headers.pop("origin", None)
        if not waiting:
            c.headers["origin"] = APP
        r = call(c, PrivateKey(), f"/cards/{card}/claim-confirm", {"token": token})
        assert r.status_code == 200, r.text
    want = "All communities" if waiting else "Chat"
    assert made == [f"{want} · Chrome on Mac"]


def test_a_confirm_button_after_it_was_turned_off_makes_nothing(land):
    svc = land.rsvc
    multiapp.turn(svc, True)
    card = land.card()
    with TestClient(create_app(svc)) as c:
        c.headers["origin"] = APP
        call(c, PrivateKey(), f"/cards/{card}/claim-start", START)
        _, token = _confirm_mail()
        c.headers.pop("origin")
        multiapp.turn(svc, False)
        r = call(c, PrivateKey(), f"/cards/{card}/claim-confirm", {"token": token})
        assert r.status_code == 410
        assert not svc.odoo.card_get(card)["group"]


# ── turning it off ──────────────────────────────────────────────────────────────────────────
def test_an_admin_adds_and_removes_it_on_the_apps_page(belfry, world):
    ada_id = world[4]
    _bob, bob_id = person(belfry, "bob@example.org", "Bob")
    with TestClient(create_app(belfry), base_url="https://belfry.belfry.test") as c:
        signed_in(c, belfry, bob_id)
        assert "All communities in one app" not in c.get("/apps", headers=H).text
        post(c, "/apps/part", part="multi_app", on="1")
        assert not multiapp.enabled(belfry)
        signed_in(c, belfry, ada_id)
        page = c.get("/apps", headers=H).text
        assert "All communities in one app" in page and "app.openbelfry.org" in page
        assert "a page run by openbelfry.org. That page then holds their sign-ins." in page
        c.post("/apps/part", data={"csrf": "no", "part": "multi_app", "on": "1"}, headers=H)
        assert not multiapp.enabled(belfry)
        r = post(c, "/apps/part", part="multi_app", on="1")
        assert r.status_code == 303 and multiapp.enabled(belfry)
        assert "Remove All communities in one app" in c.get("/apps", headers=H).text

        login(c, PrivateKey(), "admin@belfry.test", APP)
        login(c, PrivateKey(), "bob@example.org", APP)
        login(c, PrivateKey(), "admin@belfry.test")
        token = community.member_token(belfry, ada_id)[1]
        belfry.keycast.create_bunker(token, "Belfry for iPhone · Ada's", pk(PrivateKey()))
        signed_in(c, belfry, ada_id)
        post(c, "/apps/part", part="multi_app", on="0")
        assert "2 sessions made there are being ended" in c.get("/apps", headers=H).text
        assert "multi_app" not in c.get("/.well-known/belfry.json").json()
        assert wait(lambda: not multiapp.sessions(belfry)[0])
    assert named(belfry, ada_id) == ["Belfry for iPhone · Ada's", "Chat · Chrome on Mac"]
    assert named(belfry, bob_id) == []


def test_what_could_not_be_ended_is_tried_again(belfry, world, monkeypatch):
    ada_id = world[4]
    multiapp.turn(belfry, True)
    token = community.member_token(belfry, ada_id)[1]
    belfry.keycast.create_bunker(token, "All communities · Chrome on Mac", pk(PrivateKey()))
    real = belfry.keycast.revoke_session
    tried = threading.Event()

    def down(*a):
        tried.set()
        raise RuntimeError("signer down")

    monkeypatch.setattr(belfry.keycast, "revoke_session", down)
    assert multiapp.turn(belfry, False) == 1
    assert tried.wait(5)
    multiapp.round_(belfry)
    assert belfry.odoo.param(multiapp.ENDING, "")  # still owed, also after a restart
    monkeypatch.setattr(belfry.keycast, "revoke_session", real)
    multiapp.round_(belfry)
    assert named(belfry, ada_id) == [] and not belfry.odoo.param(multiapp.ENDING, "")


def test_the_round_slows_down_when_it_cannot_finish():
    wait, seen = 60.0, []
    for left, before in (("", ""), ("5", ""), ("5", "5"), ("5", "5"), ("9", "5"), ("", "9")):
        wait = multiapp.next_wait(wait, left, before)
        seen.append(wait)
    assert seen == [60, 60, 120, 240, 60, 60]
    assert multiapp.next_wait(3000, "5", "5") == multiapp.ROUND_MAX


def test_a_sign_in_under_way_when_it_was_turned_off_ends_too(belfry, world, monkeypatch):
    monkeypatch.setattr(multiapp, "SETTLE_SECONDS", 60)
    multiapp.turn(belfry, True)
    assert multiapp.turn(belfry, False) == 0
    token = community.member_token(belfry, world[4])[1]
    belfry.keycast.create_bunker(token, "All communities · Chrome on Mac", pk(PrivateKey()))
    multiapp.round_(belfry)
    assert named(belfry, world[4]) == []
    assert belfry.odoo.param(multiapp.ENDING, "")  # a minute has not passed: looked at again
    monkeypatch.setattr(multiapp, "SETTLE_SECONDS", 0)
    multiapp.round_(belfry)
    assert not belfry.odoo.param(multiapp.ENDING, "")


def test_another_address_in_the_setting_is_not_accepted_by_itself(belfry, world):
    multiapp.turn(belfry, True)
    token = community.member_token(belfry, world[4])[1]
    belfry.keycast.create_bunker(token, "All communities · Chrome on Mac", pk(PrivateKey()))
    belfry.settings.multi_app_origin = "https://app.example.org"
    assert not multiapp.enabled(belfry)
    multiapp.round_(belfry)
    assert named(belfry, world[4]) == [] and belfry.odoo.param(multiapp.PARAM, "") == multiapp.OFF


def test_an_unreadable_register_keeps_what_was_known(belfry, monkeypatch):
    multiapp.turn(belfry, True)
    monkeypatch.setattr(multiapp, "TTL", 0.0)

    def broken(*a, **k):
        raise OSError("locked")

    monkeypatch.setattr(belfry.odoo, "param", broken)
    assert multiapp.enabled(belfry)


# ── the rest ────────────────────────────────────────────────────────────────────────────────
def test_the_return_address_of_a_checkout(belfry):
    back = APP + "/orders/thanks"
    assert sales._own_url(belfry, back) is None
    multiapp.turn(belfry, True)
    assert sales._own_url(belfry, back) == back
    for bad in (
        "http://app.openbelfry.org/x",
        "https://app.openbelfry.org:8443/x",
        "https://x.app.openbelfry.org/x",
        "https://app.openbelfry.org.evil.test/x",
        "https://openbelfry.org/x",
        "https://u@app.openbelfry.org/x",
        APP + "/x?a=1",
        APP + "/x#f",
    ):
        assert sales._own_url(belfry, bad) is None, bad
    multiapp.turn(belfry, False)
    assert sales._own_url(belfry, back) is None


def test_its_files_are_no_app_of_the_community(tmp_path):
    for name in ("multi", "poll"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "index.html").write_text("x")
        (tmp_path / "_routes").mkdir(exist_ok=True)
        (tmp_path / "_routes" / f"{name}.caddy").write_text("")
    assert [a["name"] for a in appshome.installed(str(tmp_path))] == ["poll"]


def test_the_name_fits_and_splits():
    for browser in ("Samsung Internet on Android", "Chrome on ChromeOS"):
        full = device.join(multiapp.NAME, browser)
        assert len(full) <= device.NAME_MAX and device.split(full) == (multiapp.NAME, browser)


SCRIPT = Path(__file__).resolve().parents[3] / "infra" / "scripts" / "belfry"


def test_apply_installs_it_only_where_it_is_served(tmp_path):
    """infra/scripts/belfry, its own functions: files and the proxy's site with MULTI_APP_HOST=1,
    nothing (and an old site taken away) without."""
    text = SCRIPT.read_text()
    start = text.index("MULTI_APP=multi\n")
    functions = text[start : text.index("\ncmd_app() {", start)]
    src = tmp_path / "shipped" / "multi"
    src.mkdir(parents=True)
    (src / "index.html").write_text("<title>All communities</title></head>")
    (src / ".build").write_text("abc")
    data = tmp_path / "apps"
    data.mkdir()
    env = tmp_path / ".env"

    def apply(lines: str) -> str:
        env.write_text(lines)
        program = f"""set -euo pipefail
ENV_FILE={env}; APPS_DIR={data}; SHIPPED_APPS={tmp_path / "shipped"}
say() {{ echo "$*"; }}
env_get() {{ sed -nE "s/^$1=\\"?([^\\"#]*)\\"?.*/\\1/p" "$ENV_FILE" | tail -n1; }}
env_set() {{ echo "env_set $1=[$2]"; }}
{functions}
multi_app_origin; shipped_apps; multi_app_site"""
        return subprocess.run(
            ["bash", "-c", program], capture_output=True, text=True, check=True
        ).stdout

    site = data / "_multi" / "app.caddy"
    assert apply("BELFRY_DOMAIN=hub.test\n") == ""
    assert not (data / "multi").exists() and not site.exists()
    out = apply("BELFRY_DOMAIN=hub.test\nMULTI_APP_HOST=1\n")
    assert "https://app.hub.test/" in out
    assert (data / "multi" / "index.html").read_text() == (src / "index.html").read_text()
    assert "app.{$BELFRY_DOMAIN} {\n\timport multi_app\n}" in site.read_text()
    assert not (data / "_routes").exists()  # no address under the community's own domain
    assert apply("BELFRY_DOMAIN=hub.test\nMULTI_APP_HOST=1\n") == ""  # the same build: left alone
    apply("BELFRY_DOMAIN=hub.test\nMULTI_APP_HOST=0\n")
    assert not site.exists()
    out = apply('BELFRY_DOMAIN=hub.test\nMULTI_APP_ORIGIN=https://a.org/"x\n')
    assert "env_set MULTI_APP_ORIGIN=[]" in out
    assert apply("BELFRY_DOMAIN=hub.test\nMULTI_APP_ORIGIN=https://app.example.org\n") == ""


def test_signed_calls_work_from_it(belfry, world):
    multiapp.turn(belfry, True)
    path = "https://belfry.belfry.test/api/v1/me"
    headers = {**HOST, "Origin": APP, "Authorization": nip98(world[3], path)}
    with TestClient(create_app(belfry)) as c:
        r = c.get("/api/v1/me", headers=headers)
        assert r.status_code == 200 and r.json()["member"] and allowed(r) == APP
