"""Airtable (airtable.py, airtablepage.py, docs/airtable.md): a host's own base kept in step
with the events they host, against an in-process fake of the Airtable calls used. Never run
against the real Airtable here."""
# ruff: noqa: F811 — the fixtures come from test_events

from __future__ import annotations

import json
import os
import re
import time

import httpx
import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import airtable, checkin, console, events, features, mypass
from belfry_onboarding.app import create_app

from .test_events import (  # noqa: F401 — fixtures
    GROUP,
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
from .test_holder_invites import nip98

TOKEN = "patFAKEFAKEFAKE01.0000000000000000000000000000000000000000000000000000000000wxyz"
BASE = "appAAAAAAAAAAAAAA"
BASE2 = "appCCCCCCCCCCCCCC"
H = {"Host": "belfry.belfry.test"}
API_URL = "https://belfry.belfry.test/api/v1/airtable"


class FakeAirtable:
    """The REST calls airtable.py makes, in memory: whoami, bases, tables, fields, records."""

    def __init__(self) -> None:
        self.tokens = {TOKEN}
        self.bases = {
            BASE: {"name": "Garden crew", "tables": {}},
            BASE2: {"name": "Speakers", "tables": {}},
        }
        self.calls: list[tuple[str, str]] = []
        self.fail_next: list[int] = []  # statuses to answer before the next calls
        self.n = 0

    def _id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n:014d}"

    def table(self, name: str, base: str = BASE) -> dict:
        return next(t for t in self.bases[base]["tables"].values() if t["name"] == name)

    def rows(self, name: str, base: str = BASE) -> list[dict]:
        return list(self.table(name, base)["records"].values())

    def row(self, name: str, bid: str) -> dict:
        return next(r for r in self.rows(name) if r["fields"].get("Belfry id") == bid)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if self.fail_next:
            code = self.fail_next.pop(0)
            return httpx.Response(code, json={"error": {"type": "X", "message": "x"}})
        auth = request.headers.get("authorization", "")
        if auth.removeprefix("Bearer ") not in self.tokens:
            return httpx.Response(401, json={"error": {"type": "AUTHENTICATION_REQUIRED"}})
        body = json.loads(request.content) if request.content else {}
        if path == "/v0/meta/whoami":
            return httpx.Response(200, json={"id": "usrFAKE"})
        if path == "/v0/meta/bases":
            return httpx.Response(
                200, json={"bases": [{"id": b, "name": v["name"]} for b, v in self.bases.items()]}
            )
        m = re.fullmatch(r"/v0/meta/bases/(\w+)/tables(?:/(\w+)/fields)?", path)
        if m:
            base = self.bases.get(m.group(1))
            if base is None:
                return httpx.Response(404, json={"error": "NOT_FOUND"})
            if m.group(2):  # a new field
                base["tables"][m.group(2)]["fields"].append(body)
                return httpx.Response(200, json={"id": self._id("fld"), **body})
            if request.method == "POST":
                tid = self._id("tbl")
                base["tables"][tid] = {
                    "name": body["name"],
                    "fields": body["fields"],
                    "records": {},
                }
                return httpx.Response(200, json={"id": tid, "name": body["name"]})
            tables = [
                {"id": tid, "name": t["name"], "fields": [{"name": f["name"]} for f in t["fields"]]}
                for tid, t in base["tables"].items()
            ]
            return httpx.Response(200, json={"tables": tables})
        m = re.fullmatch(r"/v0/(\w+)/(\w+)", path)
        if m and m.group(1) in self.bases:
            t = self.bases[m.group(1)]["tables"][m.group(2)]
            recs = t["records"]
            if request.method == "GET":
                size = int(request.url.params.get("pageSize", 100))
                start = int(request.url.params.get("offset") or 0)
                page = list(recs.values())[start : start + size]
                out = {"records": [{"id": r["id"], "fields": r["fields"]} for r in page]}
                if start + size < len(recs):
                    out["offset"] = str(start + size)
                return httpx.Response(200, json=out)
            if request.method == "POST":
                assert len(body["records"]) <= 10
                made = []
                for r in body["records"]:
                    rid = self._id("rec")
                    recs[rid] = {"id": rid, "fields": {k: v for k, v in r["fields"].items() if v}}
                    made.append(recs[rid])
                return httpx.Response(200, json={"records": made})
            if request.method == "PATCH":
                assert len(body["records"]) <= 10
                for r in body["records"]:
                    f = recs[r["id"]]["fields"]
                    f.update(r["fields"])
                    for k in [k for k, v in f.items() if v in ("", None)]:
                        del f[k]
                return httpx.Response(200, json={"records": body["records"]})
            if request.method == "DELETE":
                ids = request.url.params.get_list("records[]")
                assert len(ids) <= 10
                for rid in ids:
                    recs.pop(rid, None)
                return httpx.Response(
                    200, json={"records": [{"id": i, "deleted": True} for i in ids]}
                )
        return httpx.Response(404, json={"error": "NOT_FOUND"})


@pytest.fixture
def fake(monkeypatch) -> FakeAirtable:
    f = FakeAirtable()
    monkeypatch.setattr(airtable, "transport", httpx.MockTransport(f))
    waits: list[float] = []
    f.waits = waits  # type: ignore[attr-defined]
    monkeypatch.setattr(airtable, "sleep", lambda s: waits.append(s))
    airtable._stores.clear()
    airtable._last_call.clear()
    features.forget()
    yield f
    features.forget()


@pytest.fixture
def aw(world: World, monkeypatch) -> World:
    monkeypatch.setattr(checkin, "groups_pubkey", lambda svc: pk(world.gkey))
    names = {}
    world.names = names  # type: ignore[attr-defined]
    monkeypatch.setattr(events, "names", lambda svc, pks: {k: names[k] for k in pks if k in names})
    return world


def on(rsvc) -> None:
    features.set_enabled(rsvc, "airtable", True)


def post(c, key, data):
    body = json.dumps(data).encode()
    time.sleep(1.05)  # the same signed request twice in a second is a replay
    return c.post(
        "/api/v1/airtable",
        content=body,
        headers={
            **H,
            "Content-Type": "application/json",
            "Authorization": nip98(key, API_URL, "POST", body),
        },
    )


def apply9021(w: World, key: PrivateKey, tid: str, answer: str, waitlist=False):
    tags = [["h", GROUP], ["ticket", f"{D}:{tid}"]] + ([["waitlist"]] if waitlist else [])
    return w.put(key, 9021, tags, answer)


def setup_event(rsvc, aw):
    """Ada hosts Garden day: Bea applied to the closed Speaker ticket, Cy holds a Standard one."""
    ada = member(rsvc, "ada@belfry.test", "Ada")
    bea = member(rsvc, "bea@belfry.test", "Bea")
    cy = member(rsvc, "cy@belfry.test", "Cy")
    aw.names.update({pk(ada): "Ada", pk(bea): "Bea", pk(cy): "Cy"})
    make_event(aw, ada)
    ticket(aw, ada, "std", "Standard")
    ticket(aw, ada, "sp", "Speaker", closed=True, prompt="What will you talk about?")
    apply9021(aw, bea, "sp", "Beans, mostly.")
    aw.put(aw.gkey, 9000, [["h", GROUP], ["p", pk(cy), "member"], ["ticket", f"{D}:std"]])
    aw.put(bea, 0, [], json.dumps({"name": "Bea", "nip05": "bea@belfry.test"}))
    return ada, bea, cy


# ── the app is the belfry's choice ─────────────────────────────────────────────────────────
def test_off_everything_answers_404_and_the_round_does_nothing(rsvc, aw, fake):
    ada, _bea, _cy = setup_event(rsvc, aw)
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        r = post(c, ada, {"action": "status"})
        assert r.status_code == 404 and r.json()["error"] == "not_found"
        assert c.get("/plugins/airtable", headers=H).status_code == 404
        assert c.get("/airtable", headers=H).status_code == 404
        assert c.post("/plugins/airtable/connect", headers=H, data={"csrf": "x"}).status_code == 404
    assert airtable.round_all(rsvc) == 0 and fake.calls == []


def test_the_menu_shows_it_to_members_once_added(rsvc, fake):
    who = {"admin": False}
    titles = lambda: [t for _s, items in console.menu_items(who) for _h, t, _i in items]  # noqa: E731
    features.enabled(rsvc, fresh=True)
    # a member's way in is Plugins, which they see once Airtable (their own plugin) is added
    assert "Plugins" not in titles()
    assert features.FEATURES["airtable"]["path"] == "/plugins/airtable"
    on(rsvc)
    assert "Plugins" in titles() and "Setup" not in titles()


def test_odoo_belfry_answers_unsupported(services, fake, monkeypatch):
    monkeypatch.setattr(airtable, "available", lambda svc: True)
    with pytest.raises(Exception) as got:
        airtable.check(services, "a" * 64)
    assert got.value.status == 409 and got.value.error == "unsupported"


# ── connecting ─────────────────────────────────────────────────────────────────────────────
def test_connect_checks_the_token_keeps_it_secret_and_makes_the_tables(rsvc, aw, fake):
    ada, _bea, _cy = setup_event(rsvc, aw)
    stranger = PrivateKey()
    on(rsvc)
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        assert post(c, stranger, {"action": "status"}).json()["error"] == "not_member"
        r = post(c, ada, {"action": "connect", "token": "short", "base": BASE})
        assert r.status_code == 422 and r.json()["error"] == "invalid"
        bad = TOKEN[:-4] + "0000"
        r = post(c, ada, {"action": "connect", "token": bad, "base": BASE})
        assert r.status_code == 422 and r.json()["error"] == "token_refused"
        assert "0000" not in r.text and bad not in r.text
        r = post(c, ada, {"action": "connect", "token": TOKEN, "base": "appBBBBBBBBBBBBBB"})
        assert r.json()["error"] == "base_not_found"
        url = f"https://airtable.com/{BASE}/tblX/viwY?blocks=hide"
        r = post(c, ada, {"action": "connect", "token": TOKEN, "base": url})
        assert r.status_code == 200, r.text
        got = r.json()
        assert got["connected"] and got["base"] == {"id": BASE, "name": "Garden crew"}
        assert got["token"] == {"saved": True, "last4": "wxyz"}
        assert TOKEN not in r.text
        assert [e["title"] for e in got["events"]] == ["Garden day"] and not got["events"][0]["on"]
    # the tables, with their fields; the token in its own file, mode 600
    names = {t["name"] for t in fake.bases[BASE]["tables"].values()}
    assert names == {airtable.APPS, airtable.ANSWERS}
    status = next(f for f in fake.table(airtable.APPS)["fields"] if f["name"] == "Status")
    assert [c["name"] for c in status["options"]["choices"]] == list(airtable.STATUSES)
    path = os.path.join(os.path.dirname(rsvc.settings.register_path), "airtable-secrets.json")
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    assert TOKEN in open(path).read()
    assert TOKEN not in open(rsvc.settings.register_path, "rb").read().decode("latin-1")


def test_a_member_who_hosts_nothing_cannot_connect(rsvc, aw, fake):
    setup_event(rsvc, aw)
    dee = member(rsvc, "dee@belfry.test", "Dee")
    on(rsvc)
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        r = post(c, dee, {"action": "connect", "token": TOKEN, "base": BASE})
        assert r.status_code == 409 and r.json()["error"] == "no_events"
        r = post(c, dee, {"action": "event", "d": D, "on": True})
        assert r.json()["error"] == "not_connected"


# ── the round ──────────────────────────────────────────────────────────────────────────────
def connected(rsvc, ada) -> None:
    on(rsvc)
    airtable.connect(rsvc, pk(ada), TOKEN, BASE)
    airtable.switch(rsvc, pk(ada), D, True)


def test_the_round_writes_the_people_and_their_answers(rsvc, aw, fake):
    ada, bea, cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    assert airtable.round_all(rsvc) == 1
    b = fake.row(airtable.APPS, f"{D}:{pk(bea)}")["fields"]
    assert b["Name"] == "Bea" and b["Event"] == "Garden day" and b["Status"] == "Pending"
    assert b["Ticket"] == "Speaker" and b["Answer"] == "Beans, mostly."
    assert b["Username"] == "bea@belfry.test" and b["Applied at"].endswith("Z")
    c = fake.row(airtable.APPS, f"{D}:{pk(cy)}")["fields"]
    assert c["Status"] == "Going" and c["Ticket"] == "Standard" and "Answer" not in c
    a = fake.row(airtable.ANSWERS, f"{D}:{pk(bea)}:sp")["fields"]
    assert a["Question"] == "What will you talk about?" and a["Answer"] == "Beans, mostly."
    assert len(fake.rows(airtable.ANSWERS)) == 1
    # no e-mail address goes out
    assert "@belfry.test" not in json.dumps(fake.rows(airtable.APPS)).replace("bea@belfry.test", "")
    # a second round with nothing new writes nothing
    before = len([x for x in fake.calls if x[0] != "GET"])
    airtable.round_all(rsvc)
    assert len([x for x in fake.calls if x[0] != "GET"]) == before
    # a row the person made themselves (no Belfry id) is left alone; a stray key is removed
    t = fake.table(airtable.APPS)["records"]
    t["recMINE"] = {"id": "recMINE", "fields": {"Name": "My note"}}
    t["recOLD"] = {"id": "recOLD", "fields": {"Name": "Gone", "Belfry id": f"{D}:{'e' * 64}"}}
    airtable.round_all(rsvc)
    assert "recMINE" in t and "recOLD" not in t
    st = airtable.status(rsvc, pk(ada))
    assert st["events"][0]["last"]["ok"] and st["events"][0]["last"]["people"] == 2


def test_approved_in_airtable_is_the_host_deciding_via_airtable(rsvc, aw, fake):
    ada, bea, _cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    airtable.round_all(rsvc)
    bid = f"{D}:{pk(bea)}"
    fake.row(airtable.APPS, bid)["fields"]["Status"] = "Approved"
    airtable.round_all(rsvc)
    last = [e for e in aw.grp.events if e["kind"] == 9000 and ["p", pk(bea), "member"] in e["tags"]]
    assert len(last) == 1
    e = last[0]
    assert e["pubkey"] == pk(aw.gkey) and ["by", pk(ada)] in e["tags"]
    assert ["via", "airtable"] in e["tags"] and ["ticket", f"{D}:sp"] in e["tags"]
    row = fake.row(airtable.APPS, bid)["fields"]
    assert row["Status"] == "Approved" and row["Decided by"] == "Ada via Airtable"
    assert row["Sync note"] == airtable.NOTE["approved"]
    # declined in Airtable afterwards: a 9001, by Ada, via Airtable
    row["Status"] = "Declined"
    airtable.round_all(rsvc)
    out = [e for e in aw.grp.events if e["kind"] == 9001]
    assert (
        len(out) == 1
        and ["via", "airtable"] in out[0]["tags"]
        and ["by", pk(ada)] in out[0]["tags"]
    )
    assert fake.row(airtable.APPS, bid)["fields"]["Status"] == "Declined"


def test_applications_recorded_at_the_belfry_are_rows_and_are_decided(rsvc, aw, fake, keycast):
    """Own register and format 3 (docs/event-applications.md): no 9021 in the group, the record
    is the row; a status changed in Airtable answers the record, via Airtable."""
    from belfry_onboarding import eventapps

    rsvc.settings.encrypted_format = 3
    ada = member(rsvc, "ada@belfry.test", "Ada")
    bea = member(rsvc, "bea@belfry.test", "Bea")
    eve = member(rsvc, "eve@belfry.test", "Eve")
    aw.names.update({pk(ada): "Ada", pk(bea): "Bea", pk(eve): "Eve"})
    make_event(aw, ada)
    ticket(aw, ada, "sp", "Speaker", closed=True, prompt="What will you talk about?")
    with TestClient(create_app(rsvc)) as c:
        for who in (bea, eve):
            assert call(c, who, "POST", f"/{D}/apply", {"ticket": "sp"}).status_code == 200
    assert not [e for e in aw.grp.events if e["kind"] == 9021]
    connected(rsvc, ada)
    airtable.round_all(rsvc)
    bid, eid = f"{D}:{pk(bea)}", f"{D}:{pk(eve)}"
    b = fake.row(airtable.APPS, bid)["fields"]
    assert b["Status"] == "Pending" and b["Ticket"] == "Speaker" and b["Applied at"].endswith("Z")
    assert "Answer" not in b and fake.rows(airtable.ANSWERS) == []  # encrypted: not the belfry's
    # approved in Airtable: the record's decision, the 9000 by Ada via Airtable
    b["Status"] = "Approved"
    airtable.round_all(rsvc)
    [e] = [e for e in aw.grp.events if e["kind"] == 9000 and ["p", pk(bea), "member"] in e["tags"]]
    rec = eventapps.find(rsvc, D, pk(bea))
    assert ["by", pk(ada)] in e["tags"] and ["via", "airtable"] in e["tags"]
    assert ["application", rec["id"]] in e["tags"]
    assert rec["state"] == "approved" and rec["decided_via"] == "airtable"
    b = fake.row(airtable.APPS, bid)["fields"]
    assert b["Status"] == "Approved" and b["Decided by"] == "Ada via Airtable"
    # Eve declined in Airtable: no 9001 (she holds nothing), the record says who and how
    fake.row(airtable.APPS, eid)["fields"]["Status"] = "Declined"
    airtable.round_all(rsvc)
    rec = eventapps.find(rsvc, D, pk(eve))
    assert rec["state"] == "declined" and rec["decided_by"] == pk(ada)
    assert not [e for e in aw.grp.events if e["kind"] == 9001]
    v = fake.row(airtable.APPS, eid)["fields"]
    assert v["Status"] == "Declined" and v["Decided by"] == "Ada via Airtable"
    assert v["Sync note"] == airtable.NOTE["declined"]
    # someone who withdrew reads Declined, and is not a host's to approve
    eventapps.events.store(rsvc).run(
        "UPDATE applications SET state = 'withdrawn', decided_by = NULL, decided_via = NULL "
        "WHERE id = ?",
        (rec["id"],),
    )
    airtable.round_all(rsvc)
    assert fake.row(airtable.APPS, eid)["fields"].get("Decided by", "") == ""
    fake.row(airtable.APPS, eid)["fields"]["Status"] = "Approved"
    airtable.round_all(rsvc)
    v = fake.row(airtable.APPS, eid)["fields"]
    assert v["Status"] == "Declined" and v["Sync note"] == airtable.NOTE["not_allowed"]
    assert eventapps.find(rsvc, D, pk(eve))["state"] == "withdrawn"


def test_a_change_a_host_cannot_make_is_put_back(rsvc, aw, fake):
    ada, bea, cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    airtable.round_all(rsvc)
    n = len(aw.grp.events)
    fake.row(airtable.APPS, f"{D}:{pk(bea)}")["fields"]["Status"] = "Going"
    fake.row(airtable.APPS, f"{D}:{pk(cy)}")["fields"]["Status"] = "Pending"
    airtable.round_all(rsvc)
    assert len(aw.grp.events) == n  # nothing published
    b = fake.row(airtable.APPS, f"{D}:{pk(bea)}")["fields"]
    assert b["Status"] == "Pending" and b["Sync note"] == airtable.NOTE["not_allowed"]
    assert fake.row(airtable.APPS, f"{D}:{pk(cy)}")["fields"]["Status"] == "Going"


def test_the_belfrys_own_changes_go_to_airtable(rsvc, aw, fake):
    ada, bea, _cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    airtable.round_all(rsvc)
    # approved in the app: Airtable follows, naming the host without "via"
    events.decide(
        rsvc,
        events.load(rsvc, D),
        pk(ada),
        {"pubkey": pk(bea), "action": "approve", "ticket": "sp"},
    )
    airtable.round_all(rsvc)
    row = fake.row(airtable.APPS, f"{D}:{pk(bea)}")["fields"]
    assert row["Status"] == "Approved" and row["Decided by"] == "Ada"


def test_an_owner_who_no_longer_hosts_gets_nothing_more(rsvc, aw, fake):
    ada, bea, _cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    airtable.round_all(rsvc)
    assert fake.rows(airtable.APPS)
    # Dee, a co-host, connects her own base; then is taken out as co-host
    dee = member(rsvc, "dee@belfry.test", "Dee")
    aw.put(aw.gkey, 9000, [["h", GROUP], ["p", pk(dee), "admin"], ["role", "admin"]])
    airtable.connect(rsvc, pk(dee), TOKEN, BASE2)
    airtable.switch(rsvc, pk(dee), D, True)
    airtable.sync(rsvc, pk(dee))
    assert len(fake.rows(airtable.APPS, BASE2)) == 2
    aw.put(aw.gkey, 9001, [["h", GROUP], ["p", pk(dee)]], at=int(time.time()) + 1)
    airtable.sync(rsvc, pk(dee))
    assert fake.rows(airtable.APPS, BASE2) == []  # nothing of an event she no longer hosts
    assert fake.rows(airtable.ANSWERS, BASE2) == []
    st = airtable.status(rsvc, pk(dee))
    assert st["events"] == []
    assert len(fake.rows(airtable.APPS)) == 2  # Ada's own base is hers: untouched
    # a second host writing into the same base leaves the rows of events she doesn't keep
    airtable.store(rsvc).connect(pk(dee), BASE, "")  # her switch on D stays, the base changes
    assert airtable.sync(rsvc, pk(dee))["ran"]
    assert len(fake.rows(airtable.APPS)) == 2


def test_429_backs_off_30_seconds_and_401_stops_the_connection(rsvc, aw, fake):
    ada, _bea, _cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    fake.fail_next = [429]
    airtable.round_all(rsvc)
    assert 30.0 in fake.waits and fake.rows(airtable.APPS)
    # the token is revoked at Airtable: marked, and no more calls until a new one is saved
    fake.tokens.clear()
    airtable.round_all(rsvc)
    st = airtable.status(rsvc, pk(ada))
    assert st["refused"] is True
    calls = len(fake.calls)
    assert airtable.round_all(rsvc) == 0 and len(fake.calls) == calls
    fake.tokens.add(TOKEN)
    airtable.connect(rsvc, pk(ada), TOKEN, BASE)
    assert airtable.status(rsvc, pk(ada))["refused"] is False
    assert airtable.round_all(rsvc) == 1


def test_disconnect_forgets_the_token(rsvc, aw, fake):
    ada, _bea, _cy = setup_event(rsvc, aw)
    connected(rsvc, ada)
    airtable.disconnect(rsvc, pk(ada))
    assert airtable.token_of(rsvc, pk(ada)) == ""
    assert airtable.status(rsvc, pk(ada))["connected"] is False
    assert airtable.round_all(rsvc) == 0


# ── the page ───────────────────────────────────────────────────────────────────────────────
def test_the_page_connects_switches_and_never_shows_the_token(rsvc, aw, fake):
    ada, _bea, _cy = setup_event(rsvc, aw)
    on(rsvc)
    rsvc.settings.pass_page_secret = "p" * 32
    rsvc.settings.pass_page_oidc_client_secret = "pass-secret"
    partner = rsvc.odoo.search_read(
        "belfry.pass", [["keycast_pubkey", "=", pk(ada)]], ["partner_id"]
    )
    pid = partner[0]["partner_id"]
    pid = pid[0] if isinstance(pid, list | tuple) else pid
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        r = c.get("/plugins/airtable", headers=H, follow_redirects=False)
        assert r.status_code == 303 and "/login" in r.headers["location"]
        csrf = "c" * 16
        c.cookies.set(
            console.COOKIE,
            mypass._sign(rsvc, {"kind": "console", "partner": pid, "csrf": csrf}, 3600),
        )
        # the place it had in its first days
        r = c.get("/airtable", headers=H, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/plugins/airtable"
        # Plugins, for a member who is not an admin: Airtable and none of the belfry's own
        t = c.get("/plugins", headers=H).text
        assert 'href="/plugins/airtable"' in t and "Not connected" in t
        assert "/plugins/stripe" not in t and "Testers" not in t
        assert c.get("/plugins/stripe", headers=H).status_code == 403
        t = c.get("/plugins/airtable", headers=H).text
        assert "Personal access token" in t and 'data-busy-label="Checking…"' in t
        assert "schema.bases:write" in t
        # the two levels, and what is shared, said before anything is connected
        assert "On this belfry" in t and "Your connection" in t
        assert "nothing of yours goes to Airtable" in t
        assert "What Airtable gets" in t and "the e-mail address of someone who applied" in t
        assert "Members of the belfry" not in t  # the members list is the stewards'
        assert "What Airtable may do in your name" in t and "via Airtable" in t
        assert "connected a base" not in t  # the count is the admins'
        # a wrong csrf: nothing done
        r = c.post(
            "/plugins/airtable/connect", headers=H, data={"csrf": "x", "token": TOKEN, "base": BASE}
        )
        assert r.status_code == 200 and "The form expired" in r.text
        r = c.post(
            "/plugins/airtable/connect",
            headers=H,
            data={"csrf": csrf, "token": TOKEN, "base": BASE},
        )
        t = r.text
        assert "Connected." in t and "Garden crew" in t and "ending in wxyz" in t
        assert TOKEN not in t and TOKEN[:-4] not in t
        assert "Garden day" in t and 'role="switch" aria-checked="false"' in t
        assert "Now: nothing, no event is turned on." in t
        t = c.post(
            "/plugins/airtable/event", headers=H, data={"csrf": csrf, "d": D, "on": "1"}
        ).text
        assert "Turned on" in t and 'role="switch" aria-checked="true"' in t
        assert "Now: 1 event." in t
        t = c.post("/plugins/airtable/sync", headers=H, data={"csrf": csrf}).text
        assert "your base is in step" in t and "In step · 2 people" in t
        assert "Now: 1 event, 2 people." in t
        assert ">Connected<" in c.get("/plugins", headers=H).text
        # an event not hosted: a fixed sentence, nothing from the form shown
        t = c.post(
            "/plugins/airtable/event", headers=H, data={"csrf": csrf, "d": "<b>zz", "on": "1"}
        ).text
        assert "That is not an event you host." in t and "<b>zz" not in t
        t = c.post("/plugins/airtable/disconnect", headers=H, data={"csrf": csrf}).text
        assert "Disconnected." in t and "Personal access token" in t


# ── the members list: a steward's ──────────────────────────────────────────────────────────
def test_a_steward_sends_the_members_list_and_only_a_steward(rsvc, aw, fake, monkeypatch):
    from belfry_onboarding import airtablepage, apps

    ada, bea, cy = setup_event(rsvc, aw)
    on(rsvc)
    stewards = {"ada@belfry.test"}
    monkeypatch.setattr(console, "admin_emails", lambda svc: set(stewards))
    apps.forget()
    aw.put(
        cy,
        0,
        [],
        json.dumps({"name": "Cy", "about": "Grows beans.", "website": "javascript:alert(1)"}),
    )
    M = airtable.MEMBERS_D
    # a member who is no steward: not offered, and refused
    assert airtable.status(rsvc, pk(bea))["members"] == {
        "allowed": False,
        "on": False,
        "last": None,
    }
    airtable.store(rsvc).connect(pk(bea), BASE2, "Speakers")
    with pytest.raises(Exception) as exc:
        airtable.switch(rsvc, pk(bea), M, True)
    assert exc.value.error == "not_steward"
    # the steward
    airtable.connect(rsvc, pk(ada), TOKEN, BASE)
    assert airtable.MEMBERS not in [t["name"] for t in fake.bases[BASE]["tables"].values()]
    st = airtable.switch(rsvc, pk(ada), M, True)
    assert st["members"]["allowed"] and st["members"]["on"]
    airtable.sync(rsvc, pk(ada))
    rows = {r["fields"]["Name"]: r["fields"] for r in fake.rows(airtable.MEMBERS)}
    assert sorted(rows) == ["Ada", "Bea", "Cy"]
    assert (
        rows["Bea"]["Email"] == "bea@belfry.test" and rows["Bea"]["Username"] == "bea@belfry.test"
    )
    assert rows["Bea"]["Role"] == "Member" and rows["Ada"]["Role"] == "Admin"
    assert rows["Cy"]["About"] == "Grows beans." and "Website" not in rows["Cy"]
    assert rows["Cy"]["Belfry id"].startswith("@members:")
    assert airtable.status(rsvc, pk(ada))["members"]["last"]["people"] == 3
    # no e-mail address anywhere else
    assert all("Email" not in r["fields"] for r in fake.rows(airtable.APPS))
    # read-only: a change made in Airtable is written over
    next(r for r in fake.rows(airtable.MEMBERS) if r["fields"]["Name"] == "Bea")["fields"][
        "Email"
    ] = "other@belfry.test"
    airtable.sync(rsvc, pk(ada))
    rows = {r["fields"]["Name"]: r["fields"] for r in fake.rows(airtable.MEMBERS)}
    assert rows["Bea"]["Email"] == "bea@belfry.test"
    # an address that is not proven yet (it waits in belfry_pending_email) is never sent
    cy_id = next(m["partner"] for m in console.members(rsvc) if m["name"] == "Cy")
    rsvc.odoo.write(
        "res.partner", [cy_id], {"email": False, "belfry_pending_email": "cy@belfry.test"}
    )
    airtable.sync(rsvc, pk(ada))
    rows = {r["fields"]["Name"]: r["fields"] for r in fake.rows(airtable.MEMBERS)}
    assert not rows["Cy"].get("Email") and rows["Bea"]["Email"] == "bea@belfry.test"
    assert all("cy@belfry.test" not in str(r["fields"]) for r in fake.rows(airtable.MEMBERS))
    rsvc.odoo.write(
        "res.partner",
        [cy_id],
        {"email": "cy@belfry.test", "belfry_pending_email": "new@belfry.test"},
    )
    airtable.sync(rsvc, pk(ada))
    rows = {r["fields"]["Name"]: r["fields"] for r in fake.rows(airtable.MEMBERS)}
    assert not rows["Cy"].get("Email")
    rsvc.odoo.write("res.partner", [cy_id], {"belfry_pending_email": False})
    # no longer a steward: the rows go, and it says so
    stewards.clear()
    apps.forget()
    airtable.sync(rsvc, pk(ada))
    assert fake.rows(airtable.MEMBERS) == []
    last = airtable.status(rsvc, pk(ada))["members"]["last"]
    assert not last["ok"] and "no longer a steward" in last["text"]
    # a steward again, then turned off: the rows go
    stewards.add("ada@belfry.test")
    apps.forget()
    airtable.sync(rsvc, pk(ada))
    assert len(fake.rows(airtable.MEMBERS)) == 3
    airtable.switch(rsvc, pk(ada), M, False)
    airtable.sync(rsvc, pk(ada))
    assert fake.rows(airtable.MEMBERS) == []
    # the page, for a steward: the toggle above the events, and what it sends
    html = airtablepage.column_html(
        rsvc, {"name": "Ada", "admin": True, "csrf": "c" * 16}, pk(ada), "", ""
    )
    assert html.index("Members of the belfry") < html.index("Events to sync")
    assert 'value="@members"' in html and "their name and their e-mail address" in html
    assert "Now: off, no member" in html
    html = airtablepage.column_html(
        rsvc, {"name": "Bea", "admin": False, "csrf": "c" * 16}, pk(bea), "", ""
    )
    assert "Members of the belfry" not in html
