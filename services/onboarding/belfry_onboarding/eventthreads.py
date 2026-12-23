"""Event applications as end-to-end encrypted threads: the belfry's part
(docs/event-applications.md, ENC-63, ENC-64, EV-84 … EV-91).

The belfry never holds a group key or a thread key. It keeps:

- **the relay groups** (§2, §3): the hosts group ``pod-hosts-<8>`` (the event's hosts) and one
  thread group ``pod-apply-<8>`` per participant (the participant + the hosts), both made by the
  groups key, closed + private, and kept in step with the event's hosts and participants. Nobody
  changes them by hand (409 ``managed``, ``is_managed``).
- **device labels** (§5): a NIP-32 label (kind 1985, ``belfry/device``) signed by the belfry key,
  naming ONE device as a device of a member of a group. Never a device list to anyone but its
  own account (ENC-26).
- **the hosts group's current key announcement** (§5), as the relay holds it, checked as any
  reader checks it, with a fresh label for its maker: ``GET /api/groups/<g>/key``. Never forged
  (the belfry can't make one: the ``declare`` is signed by a device).

Endpoints (belfry.<domain>/api/v1/…, NIP-98):

- ``GET  /groups/<group>/key``          participants and members of the hosts group
- ``GET  /devices/proof?group=<g>``     a device key: its own label for G
- ``GET  /me/devices``                  the account's current 8570
- ``POST /events/<d>/hosts-group``      a host: the hosts group, made now
- ``POST /events/<link>/application/sent``     the participant: their answers are in the thread
- ``POST /events/<link>/application/withdraw`` the applicant withdraws (EV-88)
- ``GET|POST /site/groups/<group>/events``     a website session in its own groups

Only on a belfry with its own register and format 3 (``possible``): there every application
is a thread. Elsewhere (Odoo, format 1) applications stay join requests (9021) in the event's
group. Website sessions count as devices, and a waiting applicant has a device list, only while
the account is in a hosts or thread group (devices.py).
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import events, retries
from .core import Services
from .holder_invites import ApiError

log = logging.getLogger(__name__)

ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"
HOSTS_PREFIX = "pod-hosts-"
THREAD_PREFIX = "pod-apply-"
HOSTS_NAME = "Hosts"
THREAD_NAME = "Application"
FORM_KIND = 30168
ENVELOPE = 8571
MESSAGE = 8572
TYPING = 28572
LABEL_KIND = 1985
LABEL_NS = "belfry/device"
LABEL_VALUE = "member-device"
LABEL_DAYS = 37  # a label (and so an announcement) older than this is stale (§5)
ASK_EVERY = 86400  # the hosts asked for a first key at most once a day per event
SITE_KINDS = (ENVELOPE, MESSAGE, TYPING)
SITE_META = (39000, 39001, 39002)  # read only: the group's relay-signed metadata
SITE_CONTENT_MAX = 400_000
SITE_LIMIT_MAX = 500
SITE_WRITES_PER_HOUR = 30  # per account, like the event chat's posts
NO_STORE = {"Cache-Control": "no-store"}
HEX = re.compile(r"^[0-9a-f]{64}$")
GROUP = re.compile(r"^pod-(hosts|apply)-[a-z0-9]{8}$")
ANY_GROUP = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")

_lock = threading.RLock()


def _now() -> int:
    return int(time.time())


def is_key(value: Any) -> bool:
    return isinstance(value, str) and bool(HEX.match(value))


def new_id(prefix: str) -> str:
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(8))


# ── the store (events.sqlite) ───────────────────────────────────────────────────────────────
SCHEMA = """
CREATE TABLE IF NOT EXISTS event_groups (
    grp TEXT PRIMARY KEY, d TEXT NOT NULL, role TEXT NOT NULL,
    pubkey TEXT NOT NULL DEFAULT '', made INTEGER NOT NULL DEFAULT 0, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS event_groups_d ON event_groups (d);
CREATE UNIQUE INDEX IF NOT EXISTS event_groups_one ON event_groups (d, role, pubkey);
CREATE TABLE IF NOT EXISTS event_group_members (
    grp TEXT NOT NULL, pubkey TEXT NOT NULL, admin INTEGER NOT NULL, at INTEGER NOT NULL,
    PRIMARY KEY (grp, pubkey));
"""


def _st(svc: Services) -> events.Store:
    return events.store(svc)


def _group_row(svc: Services, d: str, role: str, pubkey: str = "") -> dict[str, Any] | None:
    rows = _st(svc).rows(
        "SELECT * FROM event_groups WHERE d = ? AND role = ? AND pubkey = ?", (d, role, pubkey)
    )
    return rows[0] if rows else None


def group_of(svc: Services, group: str) -> dict[str, Any] | None:
    """The record of a group this module keeps (None for any other group)."""
    rows = _st(svc).rows("SELECT * FROM event_groups WHERE grp = ?", (group,))
    return rows[0] if rows else None


def is_managed(svc: Services, group: str) -> bool:
    """Whether GROUP is a hosts group or a thread group the belfry keeps: nobody changes it by
    hand (409 ``managed``)."""
    if not GROUP.match(group or ""):
        return False
    try:
        return group_of(svc, group) is not None
    except Exception:  # noqa: BLE001 — a store that can't say: the prefix decides
        return True


def refuse_managed(svc: Services, group: str) -> None:
    if is_managed(svc, group):
        raise ApiError(409, "managed", "The belfry keeps this group in step with the event.")


def hosts_group_id(svc: Services, d: str) -> str | None:
    row = _group_row(svc, d, "hosts")
    return row["grp"] if row and row["made"] else None


def thread_id(svc: Services, d: str, pubkey: str) -> str | None:
    row = _group_row(svc, d, "thread", pubkey)
    return row["grp"] if row and row["made"] else None


def in_any(svc: Services, pubkey: str) -> bool:
    """Whether PUBKEY is in a group this module keeps (devices.py: then its website sessions
    are devices and a pending applicant has a list)."""
    return bool(
        _st(svc).rows("SELECT 1 FROM event_group_members WHERE pubkey = ? LIMIT 1", (pubkey,))
    )


def _members_kept(svc: Services, group: str) -> dict[str, bool]:
    rows = _st(svc).rows("SELECT pubkey, admin FROM event_group_members WHERE grp = ?", (group,))
    return {r["pubkey"]: bool(r["admin"]) for r in rows}


# ── when an event is threaded ───────────────────────────────────────────────────────────────
def possible(svc: Services) -> bool:
    """The belfry's own register and encryption format 3."""
    from . import enc, invite

    return invite.own(svc) and enc.format3(svc)


def questions(svc: Services, ev: events.Event) -> dict[str, Any] | None:
    """The event's questions form (NIP-101 kind 30168, ``d`` = the event's id, the newest by a
    current host, groupkeys.current_form), read from the community relay, or None. The ticket's
    own ``prompt`` stays on the ticket."""
    from . import groupkeys

    found = events.community(svc, [{"kinds": [FORM_KIND], "#d": [ev.d]}])
    return groupkeys.current_form(found, ev.d, ev.hosts)


def threaded(svc: Services, ev: events.Event | None = None) -> bool:
    """Whether applications are encrypted threads here (every event, ``possible``)."""
    return possible(svc)


# ── making the groups ───────────────────────────────────────────────────────────────────────
class Later(Exception):
    """The relay could not be reached: tried again by the next call or round."""


def _publish(svc: Services, kind: int, tags: list[list[str]]) -> None:
    if not events.publish(svc, kind, tags):
        raise Later("relay")


def _make(svc: Services, group: str, name: str) -> None:
    """GROUP on the relay, by the groups key: closed and private, named NAME only (no tag names
    the event, the ticket or a person: a private group's metadata is served to every relay
    member). Each step may be repeated."""
    access = [["closed"], ["private"]]
    _publish(svc, 9007, [["h", group], *access])
    _publish(svc, 9002, [["h", group], ["name", name], ["about", ""], *access])


def _ensure(svc: Services, ev: events.Event, role: str, pubkey: str = "") -> str:
    """The group for (EV, ROLE, PUBKEY), made now when it is missing. The id is recorded before
    anything is published: a second call finishes what the first left."""
    st = _st(svc)
    with _lock:
        row = _group_row(svc, ev.d, role, pubkey)
        if row is None:
            group = new_id(HOSTS_PREFIX if role == "hosts" else THREAD_PREFIX)
            st.run(
                "INSERT INTO event_groups (grp, d, role, pubkey, made, at)"
                " VALUES (?, ?, ?, ?, 0, ?)",
                (group, ev.d, role, pubkey, _now()),
            )
            row = {"grp": group, "made": 0}
        group = row["grp"]
        if not row["made"]:
            _make(svc, group, HOSTS_NAME if role == "hosts" else THREAD_NAME)
            st.run("UPDATE event_groups SET made = 1 WHERE grp = ?", (group,))
    sync_group(svc, ev, group, role, pubkey)
    return group


def wanted_members(ev: events.Event, role: str, pubkey: str) -> dict[str, bool]:
    """Who belongs in a group (key → admin): the hosts as admins; the participant, no role."""
    out = {h: True for h in ev.hosts if is_key(h)}
    if role == "thread" and is_key(pubkey) and pubkey not in out:
        out[pubkey] = False
    return out


def sync_group(svc: Services, ev: events.Event, group: str, role: str, pubkey: str) -> int:
    """GROUP's members brought in step with the event (§3): 9000 for whoever is missing (admin
    for the hosts), 9001 for a host who is no longer one. The participant of a thread never
    leaves it (declined, withdrawn: they keep writing). The changes made."""
    st = _st(svc)
    wanted = wanted_members(ev, role, pubkey)
    changed = 0
    with _lock:
        kept = _members_kept(svc, group)
        for key, admin in sorted(wanted.items()):
            if kept.get(key) is admin:
                continue
            tags = [["h", group], ["p", key, *(["admin"] if admin else [])]]
            if admin:
                tags.append(["role", "admin"])
            _publish(svc, 9000, tags)
            st.run(
                "INSERT OR REPLACE INTO event_group_members (grp, pubkey, admin, at)"
                " VALUES (?, ?, ?, ?)",
                (group, key, int(admin), _now()),
            )
            changed += 1
        for key in sorted(set(kept) - set(wanted)):
            if role == "thread" and key == pubkey:
                continue
            _publish(svc, 9001, [["h", group], ["p", key]])
            st.run("DELETE FROM event_group_members WHERE grp = ? AND pubkey = ?", (group, key))
            changed += 1
    if changed:
        _devices_changed(svc, set(wanted) | set(kept))
    return changed


def _devices_changed(svc: Services, keys: set[str]) -> None:
    """Members joined or left a group: their device lists are looked at (a pending applicant
    gets one, §10)."""
    from . import devices

    for k in keys:
        try:
            devices.schedule(svc, k)
        except Exception:  # noqa: BLE001 — the 10-minute check does it
            pass


def hosts_group(svc: Services, ev: events.Event) -> str:
    return _ensure(svc, ev, "hosts")


def thread_group(svc: Services, ev: events.Event, pubkey: str) -> str:
    hosts_group(svc, ev)
    return _ensure(svc, ev, "thread", pubkey)


def sync_event(svc: Services, ev: events.Event) -> int:
    """Every group of EV in step with its hosts now (a co-host added or removed)."""
    n = 0
    for row in _st(svc).rows("SELECT * FROM event_groups WHERE d = ? AND made = 1", (ev.d,)):
        n += sync_group(svc, ev, row["grp"], row["role"], row["pubkey"])
    return n


def after_record(svc: Services, ev: events.Event, pubkey: str) -> dict[str, str]:
    """An application or a ticket of a threaded event: its participant's thread group (and the
    hosts group). ``{"thread", "hosts"}``, or {} when the relay can't be reached now (the round
    tries again; the record stands)."""
    try:
        thread = thread_group(svc, ev, pubkey)
        return {"thread": thread, "hosts": hosts_group_id(svc, ev.d) or ""}
    except Later:
        log.warning("eventthreads %s: groups wait for the relay", ev.d)
        return {}


def thread_fields(svc: Services, d: str, pubkey: str | None) -> dict[str, str]:
    """``{"thread", "hosts"}`` of PUBKEY's thread for event D as recorded (nothing is made)."""
    thread = thread_id(svc, d, pubkey) if pubkey and is_key(pubkey) else None
    if not thread:
        return {}
    return {"thread": thread, "hosts": hosts_group_id(svc, d) or ""}


def asks(svc: Services, ev: events.Event, ticket_d: str | None = None) -> bool:
    """Whether a holder of TICKET_D is asked anything: the event's own questions (its 30168
    form) or the ticket's own question (its ``prompt``, which only a ticket that takes an
    application shows, as ``GET /events/<link>`` serves it)."""
    tks = events.tickets(svc, ev) if ticket_d else []
    if any(t.d == ticket_d and t.closed and t.prompt for t in tks):
        return True
    return questions(svc, ev) is not None


def for_holder(
    svc: Services, ev: events.Event, pubkey: str | None, ticket_d: str | None = None
) -> dict[str, str]:
    """EV-74: someone buys or gets a ticket of EV without applying. When they are asked
    something (``asks``), their thread with the hosts is made now: the same ``pod-apply-``
    group an application gets (§3), one per person and event, so someone who has one (an
    applicant) gets that one back, questions or not. ``{"thread", "hosts"}``; {} when nothing
    is asked, for a host, where threads don't run, or while the relay can't be reached (the
    round tries again)."""
    if not pubkey or not is_key(pubkey) or pubkey in ev.hosts:
        return {}
    try:
        if not possible(svc):
            return {}
        had = thread_fields(svc, ev.d, pubkey)
        if had and (group_of(svc, had["thread"]) or {}).get("made"):
            return had
        if not asks(svc, ev, ticket_d):
            return {}
        return after_record(svc, ev, pubkey)
    except Exception as exc:  # noqa: BLE001 — the ticket or the order stands; the round repairs
        log.warning("eventthreads %s: a holder's thread waits: %s", ev.d, type(exc).__name__)
        return {}


def holder_sent_at(svc: Services, d: str, pubkey: str) -> int | None:
    """When a ticket holder without an application said their answers were sent (EV-74)."""
    rows = _st(svc).rows("SELECT at FROM sent WHERE key = ?", (f"answers-sent:{d}:{pubkey}",))
    return int(rows[0]["at"]) if rows else None


def round(svc: Services) -> None:  # noqa: A001 — the followers tick's word
    """Repair drift: every event with groups made, its members in step; groups whose making was
    cut short, finished; holders of a threaded event without a thread, given one (§3)."""
    if not possible(svc):
        return
    ds = [r["d"] for r in _st(svc).rows("SELECT DISTINCT d FROM event_groups", ())]
    for d in ds:
        ev = events.load(svc, d)
        if ev is None:
            continue
        try:
            for row in _st(svc).rows("SELECT * FROM event_groups WHERE d = ?", (d,)):
                if not row["made"]:
                    _ensure(svc, ev, row["role"], row["pubkey"])
            sync_event(svc, ev)
            if threaded(svc, ev):
                ppl = events.people(svc, ev)
                for holder in sorted(ppl.holders):
                    if is_key(holder) and holder not in ev.hosts and not thread_id(svc, d, holder):
                        thread_group(svc, ev, holder)
        except Later:
            log.info("eventthreads %s: the round waits for the relay", d)


# ── the account behind a key ────────────────────────────────────────────────────────────────
def _passes(svc: Services, pubkey: str) -> list[dict[str, Any]]:
    return svc.odoo.search_read(
        "belfry.pass",
        [["keycast_pubkey", "=", pubkey]],
        ["state", "tier", "partner_id", "guest_event"],
    )


def account_alive(svc: Services, pubkey: str) -> bool:
    """An active pass, or a pending applicant's pass (§10)."""
    return any(
        p.get("state") == "active" or (p.get("state") == "pending" and p.get("guest_event"))
        for p in _passes(svc, pubkey)
    )


def account_of_site_key(svc: Services, key: str) -> str | None:
    """The account a website session key stands for (a pending applicant's too)."""
    from . import sitesessions

    if not sitesessions.own(svc):
        return None
    acct = sitesessions.site_account(svc, key, touch=False)
    return acct["pubkey"] if acct else None


def account_of_device(svc: Services, device: str) -> str | None:
    """The account DEVICE (a chat or phone session's client key, or a website session's key) is
    a device of, from the belfry's own records."""
    from . import devices

    found = account_of_site_key(svc, device)
    if found:
        return found
    try:
        return devices.store(svc).owner(device)
    except Exception:  # noqa: BLE001
        return None


def current_list(svc: Services, account: str) -> dict[str, Any] | None:
    """The account's current list as the belfry published it: ``{"n", "id", "devices"}``."""
    from . import devices

    latest = devices.store(svc).latest(account)
    if latest is None:
        try:
            latest = devices.relay_latest(svc, account)
        except Exception:  # noqa: BLE001
            latest = None
    return latest


def listed(svc: Services, account: str, device: str) -> int | None:
    """The n of ACCOUNT's current list when DEVICE is on it (a plain device or a reader), else
    None."""
    lst = current_list(svc, account)
    if lst is None:
        return None
    if any(e and e[0] == device for e in lst["devices"]):
        return int(lst["n"])
    return None


def members_of(svc: Services, group: str) -> set[str]:
    """GROUP's members: for a group the belfry keeps, its own record; for any other, the
    relay's latest 39002 and 39001. Raises when the relay can't be read."""
    if group_of(svc, group) is not None:
        return set(_members_kept(svc, group))
    found = events.groups(svc, [{"kinds": [39001, 39002], "#d": [group]}])
    out: set[str] = set()
    for kind in (39001, 39002):
        mine = [e for e in found if e.get("kind") == kind and events.tag(e, "d") == group]
        if mine:
            last = max(mine, key=lambda e: e.get("created_at", 0))
            out |= {t[1] for t in last.get("tags", []) if len(t) > 1 and t[0] == "p"}
    return out


# ── labels (§5) ─────────────────────────────────────────────────────────────────────────────
def _belfry_secret(svc: Services) -> bytes:
    from .homepage import belfry_key

    key = belfry_key(svc.settings)
    if key is None:
        raise ApiError(503, "unavailable", "This belfry has no key yet.")
    return key.secret


def label(svc: Services, account: str, device: str, n: int, group: str) -> dict[str, Any]:
    """The belfry's word that DEVICE is a device of ACCOUNT (list N), a member of GROUP."""
    from . import groupkeys
    from .sealed import sign

    return sign(_belfry_secret(svc), groupkeys.proof_template(account, device, n, group, _now()))


def _trust(svc: Services, group: str) -> Any:
    from . import groupkeys
    from .homepage import belfry_pubkey

    def known(account: str, at: int) -> int | None:
        # the belfry keeps only the newest list: it counts when it is dated at or before AT
        lst = current_list(svc, account)
        if not lst or int(lst.get("at") or 0) > at:
            return None
        return int(lst["n"])

    return groupkeys.Trust(belfry_pubkey(svc.settings), members_of(svc, group), known)


def check_label(
    svc: Services, lab: Any, device: str, group: str, at: int | None = None
) -> str | None:
    """The account LAB vouches for when it is a valid label of DEVICE in GROUP for an event
    dated AT (groupkeys.check_proof: the belfry's signature, the device, the group, the date,
    the list not behind, a member), else None."""
    from . import groupkeys

    p = groupkeys.read_proof(lab, _trust(svc, group).belfry)
    if isinstance(p, str):
        return None
    got = groupkeys.check_proof(lab, device, p["account"], group, at or _now(), _trust(svc, group))
    return None if isinstance(got, str) else str(got["account"])


def proof_for(svc: Services, device: str, group: str) -> dict[str, Any]:
    """``GET /devices/proof``: the label of DEVICE in GROUP. 404 ``not_listed`` when DEVICE is
    on no account's current list; 403 ``not_member`` when that account is not in GROUP."""
    account = account_of_device(svc, device)
    n = listed(svc, account, device) if account else None
    if account is None or n is None:
        raise ApiError(404, "not_listed", "This device is not on its account's list yet.")
    if account not in members_of(svc, group):
        raise ApiError(403, "not_member", "Your account is not in this group.")
    return {"proof": label(svc, account, device, n, group)}


# ── the group key's announcement (§5) ───────────────────────────────────────────────────────
def _one(e: dict[str, Any], name: str) -> list[str]:
    return [t[1] for t in e.get("tags", []) if len(t) > 1 and t[0] == name]


def current_key(svc: Services, group: str) -> tuple[dict[str, Any], bool] | None:
    """(the current announcement, stale) of GROUP, or None: every
    announcement on the relay checked as any reader checks it (groupkeys.check_announcement),
    the current one picked as a reader holding none picks it (groupkeys.current_group_key), and
    only announcements whose maker is still on its account's current list (the belfry never
    vouches for a device it no longer lists). Raises when the relay can't be read."""
    from . import groupkeys

    now = _now()
    found = events.groups(svc, [{"kinds": [ENVELOPE], "#h": [group]}], seconds=0)
    trust = _trust(svc, group)
    valid, raw = [], {}
    for e in found:
        a = groupkeys.check_announcement(e, group, trust, now)
        if not isinstance(a, dict):
            continue
        # only what the belfry can vouch for today: its maker still on its account's list
        n_list = listed(svc, a["account"], a["maker"])
        if n_list is None:
            continue
        valid.append(a)
        raw[a["id"]] = e
    a = groupkeys.current_group_key(valid)
    if a is None:
        return None
    return raw[a["id"]], groupkeys.is_stale(a, now)


def _participant_of(svc: Services, d: str, account: str) -> bool:
    """An account with a record for event D: an application, a thread, or a ticket."""
    from . import eventapps

    if eventapps.find(svc, d, account) is not None or thread_id(svc, d, account):
        return True
    ev = events.load(svc, d)
    return bool(ev and account in events.people(svc, ev).holders)


def group_key(svc: Services, account: str, group: str) -> dict[str, Any]:
    """``GET /groups/<group>/key`` for ACCOUNT (§9)."""
    row = group_of(svc, group)
    if row is None or row["role"] != "hosts" or not row["made"]:
        raise ApiError(404, "not_found", "No such group.")
    if account not in members_of(svc, group) and not _participant_of(svc, row["d"], account):
        raise ApiError(403, "not_allowed", "Only the event's people ask for this.")
    got = current_key(svc, group)
    if got is None:
        ask_hosts(svc, row["d"])
        return {"no_key": True}
    if got[1]:
        ask_hosts(svc, row["d"])  # stale: a host's device rotates it
    # readers check the label the announcement carries; no fresh label here (it would be
    # dated after the declare it proves)
    return {"announcement": got[0], "stale": got[1]}


def ask_hosts(svc: Services, d: str) -> bool:
    """Nobody has made the hosts' key yet: the hosts are asked to open an app (push + mail, at
    most once a day per event). Never names the person waiting."""
    from . import eventapps

    if not _st(svc).once(f"hosts-key:{d}:{_now() // ASK_EVERY}"):
        return False
    ev = events.load(svc, d)
    if ev is None:
        return False
    title = "Open Belfry to receive answers"
    body = f"Someone's answers to {ev.title} are waiting: open the app once."
    eventapps._push(svc, ev, sorted(ev.hosts), title, body)
    eventapps._hosts_mail(
        svc,
        ev,
        f"Answers to {ev.title} are waiting for you",
        [
            f"Someone applied to {ev.title}. Their answers are encrypted for the hosts.",
            "Open the event in the Belfry app or the chat once, so they can be sent to you.",
        ],
    )
    return True


# ── the account's own list ──────────────────────────────────────────────────────────────────
def my_list(svc: Services, account: str) -> dict[str, Any]:
    """``GET /me/devices``: the account's current 8570 as the relay holds it (to its own
    account only)."""
    from . import devices

    if svc.relay is None:
        raise ApiError(503, "relay", "The relay can't be reached just now.")
    got = devices.current_on_relay(svc, account)
    return {"list": got[0] if got else None}


# ── the participant's words ─────────────────────────────────────────────────────────────────
def answers_sent(svc: Services, link: str, account: str) -> dict[str, Any]:
    """``POST /events/<link>/application/sent``: the participant's app says their answers are
    in the thread. The hosts get a push (never a mail, never the answers)."""
    from . import eventapps

    ev = eventapps._event(svc, link)
    row = eventapps.find(svc, ev.d, account)
    if row is None:
        # a buyer or a ticket holder who never applied (EV-74): their thread is the record
        if not thread_id(svc, ev.d, account):
            raise ApiError(404, "none", "You have no application to this event.")
        if _st(svc).once(f"answers-sent:{ev.d}:{account}"):
            name = eventapps._name(svc, account)
            eventapps._push(svc, ev, sorted(ev.hosts), ev.title, f"{name} sent their answers")
        return {"answers_sent_at": holder_sent_at(svc, ev.d, account) or _now()}
    now = _now()
    first = not row.get("answers_sent_at")
    _st(svc).run(
        "UPDATE applications SET answers_sent_at = ?, updated = ? WHERE id = ?",
        (now, now, row["id"]),
    )
    if first:
        name = eventapps._name(svc, account)
        eventapps._push(svc, ev, sorted(ev.hosts), ev.title, f"{name} sent their answers")
    return {"answers_sent_at": now}


def withdraw(svc: Services, link: str, account: str) -> dict[str, Any]:
    """``POST /events/<link>/application/withdraw`` (EV-88): pending or approved → withdrawn.
    The thread stays and they keep writing. 409 ``already_in`` once they hold a ticket."""
    from . import eventapps

    ev = eventapps._event(svc, link)
    row = eventapps.find(svc, ev.d, account)
    if row is None:
        raise ApiError(404, "none", "You have no application to this event.")
    if account in events.people(svc, ev).holders:
        raise ApiError(409, "already_in", "You have a ticket: give it back from the event.")
    if row["state"] == "withdrawn":
        return {"state": "withdrawn"}
    now = _now()
    _st(svc).run(
        "UPDATE applications SET state = 'withdrawn', withdrawn_at = ?, updated = ? WHERE id = ?",
        (now, now, row["id"]),
    )
    name = eventapps._name(svc, account)
    eventapps._push(svc, ev, sorted(ev.hosts), ev.title, f"{name} withdrew their application")
    return {"state": "withdrawn"}


def make_hosts_group(svc: Services, d: str, account: str) -> dict[str, Any]:
    """``POST /events/<d>/hosts-group``: a host's app makes the first key at once (§5)."""
    if not possible(svc):
        raise ApiError(409, "unsupported", "This needs the belfry's own register and format 3.")
    ev = events.load(svc, d)
    if ev is None:
        raise ApiError(404, "not_found", "No such event.")
    if account not in ev.hosts:
        raise ApiError(403, "not_host", "Only the event's hosts.")
    try:
        return {"group": hosts_group(svc, ev)}
    except Later as exc:
        raise ApiError(503, "relay", "The groups relay can't be reached just now.") from exc


# ── a website session in its groups ────────────────────────────────────────────────────────
def site_member(svc: Services, acct: dict[str, Any], group: str) -> None:
    if not GROUP.match(group) or group_of(svc, group) is None:
        raise ApiError(404, "not_found", "No such group.")
    if acct["pubkey"] not in members_of(svc, group):
        raise ApiError(403, "not_member", "Your account is not in this group.")


def site_read(svc: Services, acct: dict[str, Any], group: str, q: dict[str, str]) -> dict:
    """``GET /site/groups/<group>/events``: the group's encrypted events as the relay holds them
    (the belfry reads them as the groups key and can't open any)."""
    site_member(svc, acct, group)
    kinds: list[int] = []
    for raw in (q.get("kinds") or "").split(","):
        if raw.strip():
            try:
                k = int(raw)
            except ValueError:
                raise ApiError(422, "invalid", "kinds: numbers.") from None
            if k not in (ENVELOPE, MESSAGE, *SITE_META):
                raise ApiError(422, "invalid", "kinds: 8571, 8572, 39000, 39001, 39002.")
            kinds.append(k)
    meta = [k for k in kinds if k in SITE_META]
    kinds = [k for k in kinds if k not in SITE_META]
    f: dict[str, Any] = {"kinds": kinds or [ENVELOPE, MESSAGE], "#h": [group]}
    for name in ("since", "until", "limit"):
        if q.get(name):
            try:
                f[name] = int(q[name])
            except ValueError:
                raise ApiError(422, "invalid", f"{name}: a number.") from None
    f["limit"] = max(1, min(int(f.get("limit", 200)), SITE_LIMIT_MAX))
    found: list[dict[str, Any]] = []
    if kinds or not meta:
        found = [e for e in events.groups(svc, [f], seconds=0) if events.tag(e, "h") == group]
    found.sort(key=lambda e: (-int(e.get("created_at", 0)), e.get("id", "")))
    found = found[: f["limit"]]
    if meta:
        # the group's own metadata as the relay signed it (name, admins, members): what a
        # reader checks labels and announcements against; raw events, nothing added
        own = events.groups(svc, [{"kinds": meta, "#d": [group]}], seconds=0)
        found += [e for e in own if e.get("kind") in meta and events.tag(e, "d") == group]
    return {"events": found}


def site_write(svc: Services, acct: dict[str, Any], group: str, data: dict[str, Any]) -> dict:
    """``POST /site/groups/<group>/events``: the website's device-made content in the group
    event, signed as the account through the signer. The belfry checks the member and the kind,
    never the content."""
    from . import followers, mail, sitesessions

    site_member(svc, acct, group)
    kind = data.get("kind")
    tags = data.get("tags")
    content = data.get("content")
    if kind not in SITE_KINDS:
        raise ApiError(422, "invalid", "kind: 8571, 8572 or 28572.")
    if not isinstance(content, str) or len(content) > SITE_CONTENT_MAX:
        raise ApiError(422, "invalid", "content: a string.")
    if not isinstance(tags, list) or not all(
        isinstance(t, list) and t and all(isinstance(x, str) for x in t) for t in tags
    ):
        raise ApiError(422, "invalid", "tags: a list of lists of strings.")
    if _one({"tags": tags}, "h") != [group] or len(_one({"tags": tags}, "d")) != 1:
        raise ApiError(422, "invalid", 'tags: one ["h", group] and one ["d", …].')
    sign = sitesessions.signer(svc, acct)  # 409 own_key, 503 signer
    if mail._limited(f"site-group:{acct['partner']}", SITE_WRITES_PER_HOUR, 3600):
        raise ApiError(429, "too_many", "Too many messages in a short time.")
    got = followers._relay(svc)
    if got is None:
        raise ApiError(503, "relay", "The groups relay can't be reached just now.")
    event = sign({"kind": kind, "created_at": _now(), "tags": tags, "content": content})
    if event.get("pubkey") != acct["pubkey"]:
        raise ApiError(503, "signer", "The signer signed for another key.")
    got[0].publish(event, sign)
    events.forget_reads()
    return {"id": event["id"], "event": event}


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import sitesessions
    from .holder_invites import authenticate

    async def signed(request: Request, body: bytes = b"") -> str:
        s: Services = request.app.state.services
        auth = request.headers.get("authorization")
        if not auth:
            raise ApiError(401, "unauthorized", "Sign the request (NIP-98).")
        path = request.url.path + ("?" + request.url.query if request.url.query else "")
        return authenticate(s, request.app.state.api_seen, auth, request.method, path, body)

    async def account_of(request: Request, body: bytes = b"") -> str:
        s: Services = request.app.state.services
        if not possible(s):
            raise ApiError(409, "unsupported", "This needs the belfry's own register and format 3.")
        key = await signed(request, body)
        acting, _acct = await run_in_threadpool(sitesessions.acting, s, key)
        return str(acting or key)

    async def run(fn: Any, *args: Any) -> Any:
        try:
            return await retries.run(fn, *args)
        except ApiError:
            raise
        except Exception as exc:  # noqa: BLE001 — never a trace
            log.warning("eventthreads: %s failed: %s", fn.__name__, type(exc).__name__)
            raise ApiError(503, "unavailable", "That can't be done just now. Try again.") from exc

    def body_of(raw: bytes) -> dict[str, Any]:
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")
        return data

    @app.get("/api/groups/{group}/key")
    async def group_key_api(request: Request, group: str) -> JSONResponse:
        me = await account_of(request)
        out = await run(group_key, request.app.state.services, me, group)
        return JSONResponse(out, headers=NO_STORE)

    @app.get("/api/devices/proof")
    async def device_proof(request: Request) -> JSONResponse:
        s: Services = request.app.state.services
        if not possible(s):
            raise ApiError(409, "unsupported", "This needs the belfry's own register and format 3.")
        group = request.query_params.get("group") or ""
        if not ANY_GROUP.match(group):
            raise ApiError(422, "invalid", "group: a group's id.")
        device = await signed(request)  # the device's own key, never acting as its account
        return JSONResponse(await run(proof_for, s, device, group), headers=NO_STORE)

    @app.get("/api/me/devices")
    async def me_devices(request: Request) -> JSONResponse:
        me = await account_of(request)
        return JSONResponse(await run(my_list, request.app.state.services, me), headers=NO_STORE)

    async def write(request: Request, fn: Any, *args: Any) -> JSONResponse:
        raw = await request.body()
        me = await account_of(request, raw)
        data = body_of(raw)
        cid = retries.client_id(data)

        async def make() -> JSONResponse:
            out = await run(fn, request.app.state.services, *args, me)
            return JSONResponse(out, headers=NO_STORE)

        return await retries.once(request, me, cid, make)

    @app.post("/api/events/{d}/hosts-group")
    async def hosts_group_api(request: Request, d: str) -> JSONResponse:
        return await write(request, make_hosts_group, d)

    @app.post("/api/events/{link}/application/sent")
    async def application_sent(request: Request, link: str) -> JSONResponse:
        return await write(request, answers_sent, link)

    @app.post("/api/events/{link}/application/withdraw")
    async def application_withdraw(request: Request, link: str) -> JSONResponse:
        return await write(request, withdraw, link)

    async def site_acct(request: Request, body: bytes = b"") -> dict[str, Any]:
        s: Services = request.app.state.services
        if not possible(s):
            raise ApiError(409, "unsupported", "This needs the belfry's own register and format 3.")
        key = await signed(request, body)
        acct = await run_in_threadpool(sitesessions.site_account, s, key)
        if acct is None:
            raise ApiError(401, "no_session", "Log in on the website first.")
        return acct

    @app.get("/api/site/groups/{group}/events")
    async def site_group_read(request: Request, group: str) -> JSONResponse:
        acct = await site_acct(request)
        q = dict(request.query_params)
        out = await run(site_read, request.app.state.services, acct, group, q)
        return JSONResponse(out, headers=NO_STORE)

    @app.post("/api/site/groups/{group}/events")
    async def site_group_write(request: Request, group: str) -> JSONResponse:
        raw = await request.body()
        acct = await site_acct(request, raw)
        data = body_of(raw)
        cid = retries.client_id(data)

        async def make() -> JSONResponse:
            out = await run(site_write, request.app.state.services, acct, group, data)
            return JSONResponse(out, status_code=201, headers=NO_STORE)

        return await retries.once(request, acct["pubkey"], cid, make)


__all__ = [
    "register",
    "threaded",
    "is_managed",
    "refuse_managed",
    "after_record",
    "round",
    "label",
    "check_label",
]
