"""Someone buys event tickets without logging in, and the address they confirm belongs to an
account already (sales.confirm, ticketsales.moved, docs/sales.md §10 "Who gets the ticket")."""

# ruff: noqa: F811
from __future__ import annotations

import threading
import time

import pytest
from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import core, events, membersite, sales, ticketsales
from belfry_onboarding.app import create_app
from belfry_onboarding.clients.signer import KeyNotHeld

from .test_guests import _code, published, rsvc  # noqa: F401 — fixtures
from .test_passes import THREE, a_ticket, an_event, fortnight
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_site_sessions import VILLAGE, site  # noqa: F401 — fixtures
from .test_testers import envs  # noqa: F401 — fixtures
from .test_ticket_sales import fair, pay_card  # noqa: F401 — fixtures

TWO = f"{VILLAGE}:two"
DAY1, DAY2, DAY3 = "day001", "day002", "day003"
SOUP = "soup01"
MAIL = "bob@example.org"


@pytest.fixture
def town(site, keycast):
    """The village and its days (test_passes), a dinner with a price; tickets are on sale."""
    rsvc, w, ada = site
    fortnight(w, ada)
    an_event(w, ada, SOUP, "Soup night", int(time.time()) + 9 * 86400)
    a_ticket(w, ada, f"{SOUP}:bowl", "Bowl", ["price", "10", "EUR"])
    sales.save_settings(rsvc, {"tickets": True})
    with TestClient(create_app(rsvc)) as c:
        yield rsvc, w, ada, c, keycast


def order(rsvc, oid):
    return sales.store(rsvc).order(oid)


def holds(rsvc, d: str) -> dict[str, str]:
    return events.people(rsvc, events.load(rsvc, d)).holders


def ask(rsvc, key: str, ticket: str, email=MAIL) -> str:
    body = {"ticket": ticket, "name": "Bob", "email": email}
    return sales.checkout(rsvc, key, body)[0]["order"]


def newcomer(rsvc, *tickets, email=MAIL) -> str:
    """Buys TICKETS from a browser nobody knows, the address unproven: the account's key."""
    oid = ask(rsvc, pk(PrivateKey()), tickets[0], email)
    sales.mark_paid(rsvc, oid, "hand")
    who = order(rsvc, oid)["ticket_pubkey"]
    for t in tickets[1:]:
        sales.mark_paid(rsvc, ask(rsvc, who, t, email), "hand")
    return who


def prove(rsvc, who: str) -> dict:
    acct = sales.account_of(rsvc, who)
    return sales.confirm(rsvc, acct["partner"], acct["pending"])


def last_years_guest(rsvc, email=MAIL) -> tuple[str, int]:
    """A contact with a proven address whose only pass ended: (their key, the contact)."""
    who = newcomer(rsvc, f"{SOUP}:bowl", email=email)
    pid = sales.account_of(rsvc, who)["partner"]
    assert prove(rsvc, who)["state"] == "confirmed"
    for p in rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", pid]], ["id"]):
        core.revoke_pass(rsvc, p["id"], "the event is over")
    assert sales.account_of(rsvc, who) is None
    return who, pid


def sign_in(c, rsvc, email=MAIL) -> str:
    """With a code by e-mail, in the chat: the key of the account it opens."""
    me = PrivateKey()
    assert call(c, me, "/login/start", {"email": email}).status_code == 202
    r = call(c, me, "/login/verify", {"email": email, "code": _code(), "client": "belfry-web"})
    assert r.status_code == 200 and r.json()["state"] == "signed_in", r.text
    assert r.json()["bunker_url"]
    return r.json()["pubkey"]


def test_last_years_guest_gets_their_account_back_with_the_tickets(town):
    rsvc, _w, _ada, c, keycast = town
    old, pid = last_years_guest(rsvc)
    assert keycast.status[old] == "suspended"
    who = newcomer(rsvc, THREE, f"{SOUP}:bowl")
    assert who != old
    # the code itself proves the address, moves everything, and opens the account that is left
    assert sign_in(c, rsvc) == old
    assert keycast.status[old] == "active" and keycast.status[who] == "suspended"
    assert holds(rsvc, VILLAGE) == {old: THREE} and holds(rsvc, SOUP) == {old: f"{SOUP}:bowl"}
    assert sales.account_of(rsvc, old) == {
        "partner": pid,
        "name": "Bob",
        "email": MAIL,
        "verified": True,
        "pending": "",
    }
    mine = [o for o in sales.store(rsvc).orders() if o.get("moved_from")]
    assert len(mine) == 2 and all(o["flags"] == [] and o["partner_id"] == pid for o in mine)
    assert sign_in(c, rsvc) == old  # and again


def test_someone_who_held_their_own_key_keeps_the_account_they_bought_with(town):
    rsvc, _w, _ada, c, _k = town
    old, pid = last_years_guest(rsvc)
    rsvc.odoo.write("res.partner", [pid], {"belfry_key_custody": "self"})
    who = newcomer(rsvc, THREE, f"{SOUP}:bowl")
    assert sign_in(c, rsvc) == who
    assert holds(rsvc, VILLAGE) == {who: THREE}
    assert holds(rsvc, SOUP)[who] == f"{SOUP}:bowl"
    # one address, one contact; the old one is still there with its orders
    now = sales.account_of(rsvc, who)["partner"]
    row = rsvc.odoo.read_one("res.partner", pid, ["name", "email", "belfry_email_moved_to"])
    assert row["name"] == "Bob" and not row["email"] and row["belfry_email_moved_to"] == now
    assert [o for o in sales.store(rsvc).orders() if o["partner_id"] == pid]


@pytest.mark.parametrize("ended", [False, True])
def test_an_order_paid_after_the_merge_admits_the_account_that_is_left(town, ended):
    rsvc, _w, _ada, c, _k = town
    bob, bob_id = person(rsvc, MAIL, "Bob")
    who = newcomer(rsvc, THREE)
    oid = ask(rsvc, who, f"{SOUP}:bowl")
    if ended:
        sales.cancel(rsvc, oid, "the hold ended")
    assert prove(rsvc, who) == {"state": "moved", "partner": bob_id}
    assert pay_card(c, {"order": oid}, 1000, "evt_soup").json()["result"] == "paid"
    o = order(rsvc, oid)
    assert o["state"] == "active" and o["ticket_pubkey"] == pk(bob)
    assert holds(rsvc, SOUP) == {pk(bob): f"{SOUP}:bowl"}
    assert o["flags"] == (["paid_late"] if ended else [])


def test_an_order_being_paid_during_the_merge(town, monkeypatch):
    """The payment's admission and the merge take the order's lock in turn: whichever is
    first, the ticket is on the account that is left."""
    rsvc, _w, _ada, _c, _k = town
    bob, _ = person(rsvc, MAIL, "Bob")
    who = newcomer(rsvc, THREE)
    oid = ask(rsvc, who, f"{SOUP}:bowl")
    inside, go = threading.Event(), threading.Event()
    real = ticketsales._admit

    def slow(svc, ev, o, pubkey, extra):
        inside.set()
        go.wait(5)
        return real(svc, ev, o, pubkey, extra)

    monkeypatch.setattr(ticketsales, "_admit", slow)
    pay = threading.Thread(target=sales.mark_paid, args=(rsvc, oid, "hand"))
    pay.start()
    assert inside.wait(5)
    merge = threading.Thread(target=prove, args=(rsvc, who))
    merge.start()
    time.sleep(0.3)
    go.set()
    pay.join(10)
    merge.join(10)
    o = order(rsvc, oid)
    assert o["state"] == "active" and o["ticket_pubkey"] == pk(bob)
    assert holds(rsvc, SOUP) == {pk(bob): f"{SOUP}:bowl"}


def test_an_admission_reads_its_order_again(town, monkeypatch):
    rsvc, _w, _ada, _c, _k = town
    bob, bob_id = person(rsvc, MAIL, "Bob")
    who = newcomer(rsvc, THREE)
    oid = ask(rsvc, who, f"{SOUP}:bowl")
    real, once = rsvc.odoo.event_guest_pass, []

    def moves(*a, **k):  # the order goes to Bob's account in the middle of its activation
        if not once:
            once.append(1)
            sales.store(rsvc).update(oid, partner_id=bob_id, account=bob_id, key=pk(bob))
        return real(*a, **k)

    monkeypatch.setattr(rsvc.odoo, "event_guest_pass", moves)
    sales.mark_paid(rsvc, oid, "hand")
    assert holds(rsvc, SOUP) == {pk(bob): f"{SOUP}:bowl"}


def test_a_merge_that_broke_off_goes_on(town, monkeypatch):
    rsvc, _w, _ada, _c, _k = town
    bob, _ = person(rsvc, MAIL, "Bob")
    who = newcomer(rsvc, THREE, f"{SOUP}:bowl")
    real, n = events.publish, []

    def publish(svc, kind, tags, content="", at=None):
        if kind == 9000:
            n.append(1)
            if len(n) == 2:
                return False
        return real(svc, kind, tags, content, at)

    monkeypatch.setattr(events, "publish", publish)
    with pytest.raises(RuntimeError):
        prove(rsvc, who)
    assert sales.account_of(rsvc, who)["pending"] == MAIL  # still to do
    assert prove(rsvc, who)["state"] == "moved"
    assert holds(rsvc, VILLAGE) == {pk(bob): THREE}
    assert holds(rsvc, SOUP) == {pk(bob): f"{SOUP}:bowl"}
    assert [o["flags"] for o in sales.store(rsvc).orders()] == [[], []]


def test_free_tickets_move_too(town):
    """Also when nothing was ever bought for an event: a pass picked days, a free evening."""
    rsvc, w, ada, _c, _k = town
    bob, _ = person(rsvc, MAIL, "Bob")
    who = newcomer(rsvc, THREE)
    events.join(rsvc, events.load(rsvc, DAY1), who, {"ticket": "three"})
    an_event(w, ada, "film01", "Film", int(time.time()) + 5 * 86400)
    events.join(rsvc, events.load(rsvc, "film01"), who, {})
    assert prove(rsvc, who)["state"] == "moved"
    assert holds(rsvc, DAY1) == {pk(bob): f"{DAY1}:three"}
    assert holds(rsvc, "film01") == {pk(bob): "film01:free"}


@pytest.mark.parametrize(
    "bought, had, stays",
    [(TWO, THREE, TWO), (THREE, TWO, TWO), (THREE, THREE, THREE), (THREE, "free", THREE)],
)
def test_the_better_ticket_of_an_event_stays(town, bought, had, stays):
    rsvc, w, ada, _c, _k = town
    bob, _ = person(rsvc, MAIL, "Bob")
    a_ticket(w, ada, f"{VILLAGE}:look", "Look around")
    if had == "free":
        events.join(rsvc, events.load(rsvc, VILLAGE), pk(bob), {"ticket": "look"})
        theirs = None
    else:
        theirs = ask(rsvc, pk(bob), had)
        sales.mark_paid(rsvc, theirs, "hand")
    who = newcomer(rsvc, bought)
    (new,) = [o["id"] for o in sales.store(rsvc).orders() if o["ticket_pubkey"] == who]
    assert prove(rsvc, who)["state"] == "moved"
    assert holds(rsvc, VILLAGE) == {pk(bob): stays}
    won_by_new = (bought, had) in ((TWO, THREE), (THREE, "free"))
    assert order(rsvc, new)["flags"] == ([] if won_by_new else ["already_admitted"])
    if theirs:
        assert order(rsvc, theirs)["flags"] == (["already_admitted"] if won_by_new else [])


# ── the last reading (2026-12-24) ───────────────────────────────────────────────────────────
def test_a_free_order_confirmed_while_the_address_is_too(town, monkeypatch):
    """1: the two take the same two locks, in the same order."""
    rsvc, _w, _ada, _c, _k = town
    person(rsvc, MAIL, "Bob")
    who = newcomer(rsvc, THREE)
    acct = sales.account_of(rsvc, who)
    oid = ask(rsvc, who, f"{SOUP}:bowl")
    sales.store(rsvc).update(oid, state="confirm", step="confirm")
    real_unverified, real_revive = sales.is_unverified, ticketsales.moved
    order_held, confirm_held = threading.Event(), threading.Event()

    def unverified(svc, pid):  # confirm_order, with the order's lock
        order_held.set()
        confirm_held.wait(0.5)
        return real_unverified(svc, pid)

    def moved(*a):  # confirm, with its own lock
        confirm_held.set()
        order_held.wait(0.5)
        return real_revive(*a)

    monkeypatch.setattr(sales, "is_unverified", unverified)
    monkeypatch.setattr(ticketsales, "moved", moved)
    ts = [
        threading.Thread(target=sales.confirm_order, args=(rsvc, oid), daemon=True),
        threading.Thread(
            target=sales.confirm, args=(rsvc, acct["partner"], acct["pending"]), daemon=True
        ),
    ]
    [t.start() for t in ts]
    [t.join(10) for t in ts]
    assert not any(t.is_alive() for t in ts)


@pytest.mark.parametrize("reason", ["removed by an admin", "steward", "refund", "chargeback"])
def test_someone_taken_out_does_not_get_that_account_back(town, reason):
    """2."""
    rsvc, _w, _ada, c, keycast = town
    old, pid = last_years_guest(rsvc)
    (p,) = rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", pid]], ["id"])
    rsvc.odoo.write("belfry.pass", [p["id"]], {"revoke_reason": reason})
    who = newcomer(rsvc, THREE)
    assert sign_in(c, rsvc) == who
    assert keycast.status[old] == "suspended" and holds(rsvc, VILLAGE) == {who: THREE}
    (o,) = [o for o in sales.store(rsvc).orders() if o["ticket"] == THREE]
    assert o["flags"] == ["address_of_removed"] and o["address_of"] == pid
    now = sales.account_of(rsvc, who)["partner"]
    assert rsvc.odoo.read_one("res.partner", pid, ["belfry_email_moved_to"]) == {
        "id": pid,
        "belfry_email_moved_to": now,
    }


def test_the_old_devices_stay_signed_out(town):
    """3."""
    rsvc, _w, _ada, c, keycast = town
    old, _pid = last_years_guest(rsvc)
    before = [b for b in keycast.bunkers if b["pubkey"] == old and not b.get("revoked")]
    assert before  # last year's browser
    newcomer(rsvc, THREE)
    assert sign_in(c, rsvc) == old
    assert all(b.get("revoked") for b in before)
    live = [b for b in keycast.bunkers if b["pubkey"] == old and not b.get("revoked")]
    assert len(live) == 1  # the one just signed in


def test_an_account_whose_sessions_do_not_end_is_not_opened(town, monkeypatch):
    """3: closed again, and the confirmation can be tried again."""
    rsvc, _w, _ada, c, keycast = town
    old, _pid = last_years_guest(rsvc)
    who = newcomer(rsvc, THREE)
    real = rsvc.keycast.revoke_session

    def down(*a):
        raise RuntimeError("the signer is away")

    monkeypatch.setattr(rsvc.keycast, "revoke_session", down)
    with pytest.raises(RuntimeError):
        prove(rsvc, who)
    assert keycast.status[old] == "suspended" and holds(rsvc, VILLAGE) == {who: THREE}
    monkeypatch.setattr(rsvc.keycast, "revoke_session", real)
    assert sign_in(c, rsvc) == old


def test_a_key_the_signer_does_not_have_blocks_nobody(town, monkeypatch, caplog):
    """4."""
    rsvc, _w, _ada, c, _k = town
    _old, pid = last_years_guest(rsvc)
    who = newcomer(rsvc, THREE)
    real = core._ensure_keycast_user

    def ensure(svc, partner, *a):
        if partner["id"] == pid:
            raise KeyNotHeld(f"odoo-partner-{pid}")
        return real(svc, partner, *a)

    monkeypatch.setattr(core, "_ensure_keycast_user", ensure)
    assert sign_in(c, rsvc) == who
    assert holds(rsvc, VILLAGE) == {who: THREE} and MAIL not in caplog.text


@pytest.mark.parametrize("removed", [False, True])
def test_a_former_member_keeps_the_members_pages(town, removed):
    """5: with the account they bought with, their address being on it now."""
    rsvc, _w, _ada, c, _k = town
    _bob, pid = person(rsvc, MAIL, "Bob")
    for p in rsvc.odoo.search_read("belfry.pass", [["partner_id", "=", pid]], ["id"]):
        rsvc.odoo.write("belfry.pass", [p["id"]], {"state": "expired"})
        if removed:
            gone = {"state": "revoked", "revoke_reason": "removed by an admin"}
            rsvc.odoo.write("belfry.pass", [p["id"]], gone)
    rsvc.odoo.write("res.partner", [pid], {"belfry_key_custody": "self"})
    membersite.forget()
    assert membersite.may_enter(rsvc, pid) is not removed
    who = newcomer(rsvc, THREE)
    now = sales.account_of(rsvc, who)["partner"]
    assert not membersite.may_enter(rsvc, now)  # a ticket alone opens nothing
    assert sign_in(c, rsvc) == who
    membersite.forget()
    assert membersite.may_enter(rsvc, now) is not removed


def test_an_admin_whose_pass_lapsed_is_opened_again(town, monkeypatch):
    """6."""
    from belfry_onboarding import apps, stewards

    rsvc, _w, _ada, c, keycast = town
    old, pid = last_years_guest(rsvc)
    rsvc.odoo.write("res.partner", [pid], {"belfry_steward": True})
    monkeypatch.setattr(stewards, "own", lambda svc: True)
    apps.forget()
    assert apps.signin_member(rsvc, MAIL)["pubkey"] == old and keycast.status[old] == "suspended"
    who = newcomer(rsvc, THREE)
    assert prove(rsvc, who) == {"state": "moved", "partner": pid}
    assert keycast.status[old] == "active" and holds(rsvc, VILLAGE) == {old: THREE}
    assert sign_in(c, rsvc) == old
