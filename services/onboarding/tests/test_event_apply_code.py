"""A new person who applies to an event proves their address with a 6-digit code first (EV-70,
events.apply / events.apply_verify): nothing is kept before the code is right, the account they
get is saved, and an address that has an account here signs the device in as that account."""

# ruff: noqa: F811 — the fixtures of test_events
from __future__ import annotations

import re
import time

from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import applyverified, events, mailer
from belfry_onboarding.app import create_app
from belfry_onboarding.groups_members import signed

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

MAIL = "gus@example.org"
FORM = {"ticket": "sp", "name": "Gus", "email": MAIL}


def counts(rsvc) -> tuple[int, int]:
    return (
        len(rsvc.odoo.search_read("res.partner", [], ["id"])),
        len(rsvc.odoo.search_read("belfry.pass", [], ["id"])),
    )


def code() -> str:
    return mailer.SENT[-1]["Subject"][:6]


def other(right: str) -> str:
    return "000000" if right != "000000" else "111111"


def setup_event(rsvc, world, **opts):
    ada = member(rsvc, "ada@belfry.test", "Ada")
    make_event(world, ada)
    ticket(world, ada, "sp", "Speaker", closed=True, **opts)
    applyverified.PER_IP.__init__(1000, 3600)
    return ada


def request_of(key: PrivateKey, content: str = "Compost") -> dict:
    return signed(
        key,
        {
            "kind": 9021,
            "created_at": int(time.time()),
            "content": content,
            "tags": [["h", GROUP], ["ticket", f"{D}:sp"]],
        },
    )


def test_nothing_is_stored_before_the_code_and_the_mail_names_the_event(rsvc, world, keycast):
    setup_event(rsvc, world)
    made = []
    real = rsvc.keycast.create_bunker
    rsvc.keycast.create_bunker = lambda *a, **k: made.append(a) or real(*a, **k)
    with TestClient(create_app(rsvc)) as c:
        before = counts(rsvc)
        mailer.SENT.clear()
        gus = PrivateKey()
        r = call(c, gus, "POST", f"/{D}/apply", FORM)
        assert r.status_code == 202 and r.json() == {"state": "code_sent"}
        assert counts(rsvc) == before and made == []  # no contact, no pass, no signer session
        [mail] = mailer.SENT
        assert mail["To"] == MAIL
        assert re.fullmatch(r"\d{6} is your code to apply to Garden day", mail["Subject"])
        # what they filled in rides on the code only; the mail's words are not kept with it
        [row] = rsvc.odoo.search_read("belfry.key.code", [], ["purpose", "data", "pubkey"])
        assert row["purpose"] == "event" and row["pubkey"] == pk(gus)
        assert row["data"] == {"d": D, "ticket": f"{D}:sp", "name": "Gus"}
        # a wrong code: the shape of /apply/verify, and still nothing stored
        r = call(c, gus, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": other(code())})
        assert r.status_code == 422 and r.json()["error"] == "wrong_code"
        assert r.json()["tries_left"] == 4
        assert counts(rsvc) == before
        # another key with the right code: not its code
        r = call(c, PrivateKey(), "POST", f"/{D}/apply/verify", {"email": MAIL, "code": code()})
        assert r.status_code == 410 and r.json()["error"] == "expired"
        assert counts(rsvc) == before and made == []


def test_refusals_come_before_any_mail(rsvc, world, keycast):
    ada = setup_event(rsvc, world)
    ticket(world, ada, "open", "Open")
    ticket(world, ada, "crew", "Crew", closed=True, members=True)
    with TestClient(create_app(rsvc)) as c:
        mailer.SENT.clear()
        key = PrivateKey()

        def err(data, d=D):
            r = call(c, key, "POST", f"/{d}/apply", data)
            return r.status_code, r.json().get("error")

        assert err({**FORM, "ticket": "nope"}) == (404, "no_ticket")
        assert err({**FORM, "ticket": "open"}) == (409, "use_join")
        assert err({**FORM, "ticket": "crew"}) == (403, "members_only")
        assert err({"ticket": "sp", "email": MAIL}) == (422, "name_needed")
        assert err({"ticket": "sp", "name": "Gus"}) == (422, "email_needed")
        assert err({**FORM, "email": "gus@nowhere"}) == (422, "invalid")
        assert err(FORM, "2026-zzzzzz") == (404, "not_found")
        assert mailer.SENT == []
        assert rsvc.odoo.search_read("belfry.key.code", [], ["id"]) == []


def test_a_new_address_gets_a_saved_guest_and_a_pending_application(rsvc, world, keycast):
    setup_event(rsvc, world)
    with TestClient(create_app(rsvc)) as c:
        session = PrivateKey()
        assert call(c, session, "POST", f"/{D}/apply", FORM).status_code == 202
        right = code()
        r = call(c, session, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": right})
        got = r.json()
        assert r.status_code == 200, got
        assert got["new"] is True and got["saved"] is True and got["needs_request"] is True
        assert got["waitlist"] is False and got["ticket"] == f"{D}:sp"
        assert got["bunker_url"].startswith("bunker://")
        [row] = rsvc.odoo.search_read(
            "belfry.pass",
            [["keycast_pubkey", "=", got["pubkey"]]],
            ["id", "state", "event_email", "partner_id", "guest_client", "tier"],
        )
        assert (row["state"], row["tier"], row["event_email"]) == ("pending", "guest", MAIL)
        assert row["guest_client"] == pk(session)
        pid = row["partner_id"][0] if isinstance(row["partner_id"], list) else row["partner_id"]
        # saved: the proven address is the contact's own
        contact = rsvc.odoo.read_one("res.partner", pid, ["name", "email"])
        assert (contact["name"], contact["email"]) == ("Gus", MAIL)
        after = counts(rsvc)

        # the answer got lost: the same key and code again → the same account, nothing twice
        r = call(c, session, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": right})
        again = r.json()
        assert r.status_code == 200, again
        assert again["pubkey"] == got["pubkey"] and again["saved"] is True
        assert again["needs_request"] is True and again["bunker_url"].startswith("bunker://")
        assert counts(rsvc) == after
        # … but never with another code, and not for another event
        r = call(c, session, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": other(right)})
        assert r.status_code == 410 and r.json()["error"] == "expired"

        # the application itself, as before: the identity signs its request (a key of ours
        # stands in for the signer's), the belfry hands it in and tells the hosts
        gus = PrivateKey()
        rsvc.odoo.write("belfry.pass", [row["id"]], {"keycast_pubkey": pk(gus)})
        req = request_of(gus)
        mailer.SENT.clear()
        r = call(c, gus, "POST", f"/{D}/apply", {"ticket": "sp", "request": req})
        assert r.status_code == 200 and r.json()["applied"] is True
        assert world.grp.events[-1]["id"] == req["id"]
        assert "applied to Garden day" in mailer.SENT[-1]["Subject"]
        assert counts(rsvc) == after

        # they come back on another device: the e-mail code logs them in to that account
        rsvc.odoo.write("belfry.pass", [row["id"]], {"keycast_pubkey": got["pubkey"]})
        laptop = PrivateKey()
        r = _login(c, laptop, "/api/v1/login/start", {"email": MAIL})
        assert r.status_code == 202
        r = _login(c, laptop, "/api/v1/login/verify", {"email": MAIL, "code": code()})
        assert r.status_code == 200 and r.json()["state"] == "signed_in", r.json()
        assert r.json()["pubkey"] == got["pubkey"]
        assert counts(rsvc) == after


def _login(c, key, path, body):
    import json

    from .test_holder_invites import nip98

    raw = json.dumps(body).encode()
    time.sleep(1.05)
    return c.post(
        path,
        content=raw,
        headers={
            "Host": "belfry.belfry.test",
            "Content-Type": "application/json",
            "Authorization": nip98(key, "https://belfry.belfry.test" + path, "POST", raw),
        },
    )


def test_a_code_sent_for_one_event_is_not_taken_for_another(rsvc, world, keycast):
    setup_event(rsvc, world)
    with TestClient(create_app(rsvc)) as c:
        session = PrivateKey()
        assert call(c, session, "POST", f"/{D}/apply", FORM).status_code == 202
        ev = events.load(rsvc, D)
        elsewhere = type(ev)(**{**ev.__dict__, "d": "2026-other1"})
        before = counts(rsvc)
        try:
            events.apply_verify(rsvc, elsewhere, pk(session), {"email": MAIL, "code": code()})
            raise AssertionError("taken")
        except Exception as exc:  # noqa: BLE001
            assert getattr(exc, "error", "") == "expired"
        assert counts(rsvc) == before


def test_the_address_of_an_account_applies_as_that_account(rsvc, world, keycast):
    setup_event(rsvc, world)
    with TestClient(create_app(rsvc)) as c:
        # Gus has a saved guest account here already (an earlier application, since answered)
        first = PrivateKey()
        assert call(c, first, "POST", f"/{D}/apply", FORM).status_code == 202
        got = call(c, first, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": code()}).json()
        account = got["pubkey"]
        [row] = rsvc.odoo.search_read(
            "belfry.pass", [["keycast_pubkey", "=", account]], ["id", "partner_id"]
        )
        rsvc.odoo.write(
            "belfry.pass", [row["id"]], {"state": "active", "guest_channel": "ev-2026-before"}
        )
        after = counts(rsvc)

        # a new device, the same address: no second account, a session of that one
        bound = []
        real = rsvc.keycast.create_bunker

        def create(token, label, client_pubkey=None):
            bound.append(client_pubkey)
            return real(token, label, client_pubkey)

        rsvc.keycast.create_bunker = create
        phone = PrivateKey()
        r = call(c, phone, "POST", f"/{D}/apply", {**FORM, "name": "Someone else"})
        assert r.status_code == 202  # says nothing about whether the address has an account
        right = code()
        r = call(c, phone, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": right})
        got = r.json()
        assert r.status_code == 200, got
        assert got["signed_in"] is True and got["pubkey"] == account and got["new"] is False
        assert got["bunker_url"].startswith("bunker://") and got["saved"] is True
        assert got["nip05"].endswith("@" + rsvc.settings.nip05_domain)
        assert got["needs_request"] is True and got["member"] is False
        assert bound == [pk(phone)]
        people, passes = counts(rsvc)
        assert people == after[0] and passes == after[1] + 1  # one more guest pass, same contact
        here = rsvc.odoo.search_read(
            "belfry.pass",
            [["keycast_pubkey", "=", account], ["guest_channel", "=", GROUP]],
            ["state", "partner_id"],
        )
        assert [p["state"] for p in here] == ["pending"]
        assert here[0]["partner_id"] == row["partner_id"]
        # the contact keeps its name: what the form said is not written on an account
        pid = row["partner_id"][0] if isinstance(row["partner_id"], list) else row["partner_id"]
        assert rsvc.odoo.read_one("res.partner", pid, ["name"])["name"] == "Gus"

        # the answer got lost: again, the same answer and nothing new
        r = call(c, phone, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": right})
        assert r.status_code == 200 and r.json()["pubkey"] == account, r.json()
        assert r.json()["needs_request"] is True
        assert counts(rsvc) == (people, passes)

        # once their request waits in the group, a further device is told so
        gus = PrivateKey()
        for p in rsvc.odoo.search_read("belfry.pass", [["keycast_pubkey", "=", account]], ["id"]):
            rsvc.odoo.write("belfry.pass", [p["id"]], {"keycast_pubkey": pk(gus)})
        r = call(c, gus, "POST", f"/{D}/apply", {"ticket": "sp", "request": request_of(gus)})
        assert r.status_code == 200 and r.json()["applied"] is True
        tablet = PrivateKey()
        assert call(c, tablet, "POST", f"/{D}/apply", FORM).status_code == 202
        r = call(c, tablet, "POST", f"/{D}/apply/verify", {"email": MAIL, "code": code()})
        assert r.status_code == 200 and r.json()["applied"] is True, r.json()
        assert "needs_request" not in r.json() and r.json()["signed_in"] is True
        assert counts(rsvc) == (people, passes)


def test_a_members_address_signs_the_device_in_as_the_member(rsvc, world, keycast):
    setup_event(rsvc, world)
    with TestClient(create_app(rsvc)) as c:
        before = counts(rsvc)
        phone = PrivateKey()
        form = {"ticket": "sp", "name": "Ada", "email": "ada@belfry.test"}
        assert call(c, phone, "POST", f"/{D}/apply", form).status_code == 202
        r = call(
            c, phone, "POST", f"/{D}/apply/verify", {"email": "ada@belfry.test", "code": code()}
        )
        got = r.json()
        assert r.status_code == 200, got
        assert got["signed_in"] is True and got["member"] is True and got["needs_request"] is True
        assert got["bunker_url"].startswith("bunker://")
        assert counts(rsvc) == before  # a member needs no guest pass


def test_someone_with_an_account_applies_without_a_code(rsvc, world, keycast):
    ada = setup_event(rsvc, world)
    bea = member(rsvc, "bea@belfry.test", "Bea")
    ticket(world, ada, "std", "Standard")
    with TestClient(create_app(rsvc)) as c:
        # a guest of the event (an open ticket) who asks for the speaker's one
        session = PrivateKey()
        r = call(c, session, "POST", f"/{D}/join", {"ticket": "std", "name": "Ivy"})
        ident = r.json()["pubkey"]
        [row] = rsvc.odoo.search_read("belfry.pass", [["keycast_pubkey", "=", ident]], ["id"])
        ivy = PrivateKey()
        rsvc.odoo.write("belfry.pass", [row["id"]], {"keycast_pubkey": pk(ivy)})
        mailer.SENT.clear()
        r = call(c, ivy, "POST", f"/{D}/apply", {"ticket": "sp", "request": request_of(ivy)})
        # their request is handed in at once, as before: no code for someone with an account
        assert r.status_code == 200 and r.json()["applied"] is True, r.json()
        r = call(c, bea, "POST", f"/{D}/apply", {"ticket": "sp"})
        assert r.status_code == 409 and r.json()["error"] == "publish_yourself"
        assert not [m for m in mailer.SENT if "code" in m["Subject"]]
        assert rsvc.odoo.search_read("belfry.key.code", [], ["id"]) == []


def test_the_limits_of_code_mails_hold_here_too(rsvc, world, keycast):
    setup_event(rsvc, world)
    with TestClient(create_app(rsvc)) as c:
        key = PrivateKey()
        for _ in range(5):  # register.CODES_PER_EMAIL
            assert call(c, key, "POST", f"/{D}/apply", FORM).status_code == 202
        r = call(c, key, "POST", f"/{D}/apply", FORM)
        assert r.status_code == 429 and r.json()["error"] == "too_many"
