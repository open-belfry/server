"""Applications to an event as records of the belfry (eventapps.py,
docs/event-applications.md): on a belfry with its own register and format 3, an application is
a row for the hosts, never a join request in the event's group, and nothing said is kept (the
answers and messages are in the participant's encrypted thread, test_event_threads.py). A
priced ticket approved is paid before anyone is let in. Belfries at format 1 keep the join
request (9021): test_events.py."""

# ruff: noqa: F811
from __future__ import annotations

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import eventapps, events, mailer, sales, ticketsales
from belfry_onboarding.app import create_app

from .test_events import (  # noqa: F401 — fixtures
    GROUP,
    D,
    call,
    make_event,
    member,
    pk,
    rsvc,
    ticket,
    world,
)
from .test_holder_invites import nip98


@pytest.fixture
def tsvc(rsvc):
    rsvc.settings.encrypted_format = 3
    return rsvc


def _body(m) -> str:
    return m.get_body(("plain",)).get_content()


def setup(tsvc, world):
    ada = member(tsvc, "ada@belfry.test", "Ada")
    bea = member(tsvc, "bea@belfry.test", "Bea")
    eve = member(tsvc, "eve@belfry.test", "Eve")
    make_event(world, ada)
    ticket(world, ada, "sp", "Speaker", closed=True, prompt="What will you show?")
    return ada, bea, eve


def test_an_application_is_a_record_for_the_hosts_only(tsvc, world, keycast):
    ada, bea, eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        mailer.SENT.clear()
        # answers never reach the belfry: not as ``answer``, not as an old signed ``request``
        for body in ({"answer": "Compost tea"}, {"request": {"kind": 9021}}):
            r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp", **body})
            assert r.status_code == 422 and r.json()["error"] == "private_answers"
        assert eventapps.find(tsvc, D, pk(bea)) is None
        n = len([e for e in world.grp.events if events.tag(e, "h") == GROUP])
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert r.status_code == 200, r.text
        app_id = r.json()["application"]
        # nothing in the event's group (EV-78)
        assert len([e for e in world.grp.events if events.tag(e, "h") == GROUP]) == n
        [told] = [m for m in mailer.SENT if "applied to Garden day" in m["Subject"]]
        assert told["To"] == "ada@belfry.test" and "encrypted conversation" in _body(told)

        # someone who is not a host reads nothing
        assert call(c, eve, "GET", f"/{D}/applications").json()["error"] == "not_host"
        assert call(c, eve, "GET", f"/{D}/applications/{app_id}").status_code == 403
        assert call(c, eve, "GET", f"/{D}/application").json()["error"] == "none"
        # the hosts' list: with the key /decide takes
        listed = call(c, ada, "GET", f"/{D}/applications").json()
        [row] = listed["applications"]
        assert row["id"] == app_id and row["pubkey"] == pk(bea) and row["state"] == "pending"
        assert row["person"]["name"] == "Bea" and row["ticket"]["title"] == "Speaker"
        assert "answer" not in row and "comments" not in row and "reactions" not in row
        assert listed["earlier"] == []
        assert call(c, ada, "GET", f"/{D}/applications?state=nope").status_code == 422

        # the applicant's own view: "My application", nobody named by a key
        mine = call(c, bea, "GET", f"/{D}/application").json()
        assert "pubkey" not in mine and "answer" not in mine
        assert mine["event"]["title"] == "Garden day" and mine["kind"] == "application"
        assert mine["thread"].startswith("pod-apply-")
        everything = c.get(
            "/api/v1/me/applications",
            headers={
                "Host": "belfry.belfry.test",
                "Authorization": nip98(
                    bea, "https://belfry.belfry.test/api/v1/me/applications", "GET", b""
                ),
            },
        ).json()
        assert [a["id"] for a in everything["applications"]] == [app_id]
        # the readable thread of the first draft is gone
        r = call(c, bea, "POST", f"/{D}/application/comments", {"text": "Hi"})
        assert r.status_code in (404, 405)


def test_the_answer_does_not_wait_for_the_hosts_mails(tsvc, world, keycast, monkeypatch):
    """The mails and pushes to the hosts go out behind the answer; one that fails changes
    nothing for the applicant."""
    import threading

    ada, bea, eve = setup(tsvc, world)
    monkeypatch.setattr(events, "BEHIND_WAIT", 0.0)
    go, told = threading.Event(), threading.Event()
    real = eventapps.tell_hosts_new

    def slow(*args):
        go.wait(20)
        real(*args)
        told.set()

    monkeypatch.setattr(eventapps, "tell_hosts_new", slow)
    with TestClient(create_app(tsvc)) as c:
        mailer.SENT.clear()
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert r.status_code == 200 and r.json()["thread"], r.text
        assert not mailer.SENT and not told.is_set()  # answered, nobody told yet
        go.set()
        assert told.wait(20)
        assert [m["To"] for m in mailer.SENT] == ["ada@belfry.test"]

        def broken(*args):
            raise RuntimeError("no mail today")

        monkeypatch.setattr(eventapps, "tell_hosts_new", broken)
        assert call(c, eve, "POST", f"/{D}/apply", {"ticket": "sp"}).status_code == 200
        assert eventapps.find(tsvc, D, pk(eve))["state"] == "pending"


def test_an_events_hosts_and_status_are_one_question(tsvc, world, monkeypatch):
    ada, _bea, _eve = setup(tsvc, world)
    asked = []

    def groups(svc, f, seconds=None):
        return events._shared(str(f), lambda: asked.append(f) or world.grp.query(f, None), seconds)

    monkeypatch.setattr(events, "groups", groups)
    monkeypatch.setattr(events, "READ_SHORT", 2.0)
    ev = events.load(tsvc, D)
    assert ev.hosts == {pk(ada)} and ev.status == "scheduled" and len(asked) == 1
    world.put(
        ada,
        1985,
        [["h", GROUP], ["L", events.STATUS_NS], ["l", "cancelled", events.STATUS_NS]],
        "Rain",
    )
    events.forget_reads()
    ev = events.load(tsvc, D)
    assert (ev.status, ev.status_reason) == ("cancelled", "Rain") and len(asked) == 2


def test_declined_then_asked_again_keeps_the_record_and_the_thread(tsvc, world, keycast):
    ada, bea, _eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        first = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        r = call(
            c,
            ada,
            "POST",
            f"/{D}/decide",
            {"application": first["application"], "action": "decline"},
        )
        assert r.json()["state"] == "declined"
        me = call(c, bea, "GET", f"/{D}").json()["me"]
        assert me["declined"] is True and me["applied"] is False
        again = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()
        assert again["application"] == first["application"] and "already" not in again
        assert again["thread"] == first["thread"]
        assert call(c, bea, "GET", f"/{D}/application").json()["state"] == "pending"
        r = call(c, ada, "POST", f"/{D}/decide", {"application": "ap_nothere", "action": "approve"})
        assert r.status_code == 404 and r.json()["error"] == "unknown"


def test_a_priced_ticket_approved_is_paid_before_anyone_is_let_in(
    tsvc, world, keycast, monkeypatch
):
    ada = member(tsvc, "ada@belfry.test", "Ada")
    bea = member(tsvc, "bea@belfry.test", "Bea")
    make_event(world, ada)
    ticket(world, ada, "pro", "Pro", closed=True, price=["50", "EUR"])
    # the checkout sells it (the switch on): stands in for sales' settings here
    monkeypatch.setattr(ticketsales, "sells", lambda svc, ev, t, who: True)
    with TestClient(create_app(tsvc)) as c:
        app_id = call(c, bea, "POST", f"/{D}/apply", {"ticket": "pro"}).json()["application"]
        n = len(world.grp.events)
        mailer.SENT.clear()
        r = call(c, ada, "POST", f"/{D}/decide", {"application": app_id, "action": "approve"})
        assert r.json() == {"approved": True, "state": "approved", "application": app_id}
        assert len(world.grp.events) == n  # nobody let in at the approval
        assert any("You can now get your ticket" in m["Subject"] for m in mailer.SENT)
        assert eventapps.approved_for(tsvc, pk(bea), f"{D}:pro")
        r = call(
            c,
            ada,
            "POST",
            f"/{D}/decide",
            {"application": app_id, "action": "approve", "paid": True},
        )
        assert r.json()["state"] == "in"
        put = world.grp.events[-1]
        assert put["kind"] == 9000 and ["paid", "paid"] in put["tags"]
        assert call(c, bea, "GET", f"/{D}/application").json()["state"] == "in"


def test_a_host_s_website_session_decides(tsvc, world, keycast, monkeypatch):
    from belfry_onboarding import sitesessions

    ada, bea, _eve = setup(tsvc, world)
    with TestClient(create_app(tsvc)) as c:
        app_id = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"}).json()["application"]
        site_key = PrivateKey()
        real = sitesessions.acting

        def acting(svc, key):
            if key == pk(site_key):
                return pk(ada), {"pubkey": pk(ada), "partner": 1}
            return real(svc, key)

        monkeypatch.setattr(sitesessions, "acting", acting)
        # the website is an app like any other (EV-89): a host's website session decides
        r = call(c, site_key, "POST", f"/{D}/decide", {"application": app_id, "action": "approve"})
        assert r.status_code == 200 and r.json()["application"] == app_id
        assert call(c, site_key, "GET", f"/{D}/applications").status_code == 200


def test_checkout_takes_a_closed_ticket_only_from_an_approved_applicant(tsvc, world, keycast):
    ada, bea, eve = setup(tsvc, world)
    ev = events.load(tsvc, D)
    t = next(x for x in events.tickets(tsvc, ev) if x.id == "sp")
    t.priced, t.amount, t.currency = True, "50", "EUR"
    assert ticketsales._why_not(tsvc, ev, t, "EUR") == "needs_application"
    assert not ticketsales._approved(tsvc, pk(bea), t)
    row, _ = eventapps.record(tsvc, ev, t, pk(bea), False)
    eventapps._set_state(tsvc, row["id"], "approved", pk(ada))
    assert ticketsales._approved(tsvc, pk(bea), t)
    assert not ticketsales._approved(tsvc, pk(eve), t)
    assert eventapps.checkout_account(tsvc, pk(eve), t.d) is None
    assert sales.own(tsvc)


def test_an_application_of_the_old_kind_is_answered_as_before(tsvc, world, keycast):
    """A 9021 in the event's group, sent before applications were recorded (``earlier``)."""
    ada = member(tsvc, "ada@belfry.test", "Ada")
    bea = member(tsvc, "bea@belfry.test", "Bea")
    make_event(world, ada)
    ticket(world, ada, "sp", "Speaker", closed=True)
    req = world.put(bea, 9021, [["h", GROUP], ["ticket", f"{D}:sp"]], "Old style")
    with TestClient(create_app(tsvc)) as c:
        assert call(c, bea, "GET", f"/{D}").json()["me"]["applied"] is True
        listed = call(c, ada, "GET", f"/{D}/applications").json()
        assert listed["applications"] == []
        assert [x["pubkey"] for x in listed["earlier"]] == [pk(bea)]
        assert listed["earlier"][0]["answer"] == "Old style"
        r = call(c, ada, "POST", f"/{D}/decide", {"pubkey": pk(bea), "action": "approve"})
        assert r.json()["approved"] is True
        put = world.grp.events[-1]
        assert put["kind"] == 9000 and ["e", req["id"]] in put["tags"]


A1, A2, GONE = "a1" * 32, "a2" * 32, "ff" * 32


def test_the_charter_agreements_accepted_ride_with_the_application(
    tsvc, world, keycast, monkeypatch
):
    from belfry_onboarding import apply, applyverified

    ada, bea, _eve = setup(tsvc, world)
    rules = [{"id": A1, "title": "Be kind"}, {"id": A2, "title": "Leave no trace"}]
    monkeypatch.setattr(apply, "_agreements", lambda svc: rules)
    applyverified.PER_IP.__init__(1000, 3600)
    with TestClient(create_app(tsvc)) as c:
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp", "agreed": "x"})
        assert r.status_code == 422 and r.json()["error"] == "invalid"
        assert eventapps.find(tsvc, D, pk(bea)) is None
        body = {"ticket": "sp", "agreed": [A1, GONE, A1]}
        app_id = call(c, bea, "POST", f"/{D}/apply", body).json()["application"]
        assert call(c, bea, "GET", f"/{D}/application").json()["agreed"] == [
            {"id": A1, "title": "Be kind"}
        ]
        r = call(c, bea, "POST", f"/{D}/apply", body)
        assert r.json().get("already") is True
        r = call(c, bea, "POST", f"/{D}/apply", {**body, "agreed": [A1, A2]})
        assert r.json()["application"] == app_id and "already" not in r.json()
        # no ``agreed`` in the body leaves what is stored
        call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert eventapps.agreed_ids(eventapps.find(tsvc, D, pk(bea))) == [A1, A2]
        assert not [e for e in world.grp.events if e.get("kind") == 7]

        # a new person: ``agreed`` rides with the code (EV-70); recorded once it is right
        gus = PrivateKey()
        form = {"ticket": "sp", "name": "Gus", "email": "gus@example.org"}
        r = call(c, gus, "POST", f"/{D}/apply", {**form, "agreed": [A2, GONE]})
        assert r.status_code == 202
        code = mailer.SENT[-1]["Subject"][:6]
        r = call(c, gus, "POST", f"/{D}/apply/verify", {"email": "gus@example.org", "code": code})
        assert r.status_code == 200, r.text
        assert r.json()["applied"] is True and "needs_request" not in r.json()
        row = eventapps.find(tsvc, D, r.json()["pubkey"])
        assert eventapps.agreed_ids(row) == [A2]


def test_the_store_keeps_nothing_said(tmp_path):
    st = events.Store(str(tmp_path / "events.sqlite"))
    cols = {r["name"] for r in st.rows("PRAGMA table_info(applications)")}
    assert "answer" not in cols and {"kind", "answers_sent_at", "withdrawn_at"} <= cols
    tables = {r["name"] for r in st.rows("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not tables & {"application_comments", "application_reactions"}
