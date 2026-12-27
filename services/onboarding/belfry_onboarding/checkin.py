"""Roles in a group, tickets with a QR code, and checking people in (docs/checkin.md).

Xavier, 2026-11-15: a ticket's QR opens the event; the event's admins (host, co-hosts) and its
stewards check people in, by scanning or from the list.

Roles per group (a channel, a group, an event's ``ev-<d>``):

- ``admin`` of an EVENT (``ev-``, ``ws-``; Xavier, 2026-11-26: "Only the person who created the
  event and the person invited as co-hosts should be admins of the event and seen as co-hosts.
  Any co-host can remove any co-host."): its creator and the people put in with the admin role
  (below), nobody else: not the relay's 39001 (the relay owner, the belfry's admins), who
  administer every group on the relay but host no event they didn't make or weren't invited to.
  The creator can't be removed; any other host can be, by any host.
- ``admin`` of an OPEN channel or group: the relay's 39001 (the relay owner, the community's
  admins through zooid patch 0003, the group's creator) plus everyone put in with the admin role.
- ``admin`` (steward) of a CLOSED group (its metadata carries ``closed``: a group by application,
  a closed channel, a private group; the owner, 2026-12-09): like an event, only its creator and
  the people put in with the admin role. A belfry admin who is neither does not run it
  (``runs``); they keep the safety actions (``keeps_safe``: remove a message, remove a person,
  archive, delete) and, when no steward of the group has an active pass any more, may appoint
  one of its members (``orphaned``). docs/checkin.md "Who runs a closed group".
- put in with the admin role: the latest 9000/9001 for that key in the group is a 9000 whose
  ``p`` tag says ``admin`` (co-host links and accepted co-host invitations do this, guests.py,
  cohost.py; so does ``POST /group-roles`` and the hosts migration below). A 9000 tagged
  ``["role", "member"]`` or a 9001 ends it; a ticket's 9000 (no ``role`` tag) does not.
  zooid itself has no per-group admins (its 39001 never lists them, and it refuses their
  moderation events), so whatever such an admin does on the relay goes through the belfry, signed
  by the groups key (events.decide, the check-in below).
- ``steward``: events only. Kind 1985, ``L`` ``belfry/group-role``, ``l`` ``steward`` (``none``
  clears it), ``p``, ``h``, ``by``, by the groups key; the latest per ``p`` wins.
- ``member``: everyone else.

Tickets: everyone holding one (a 9000 with a ``ticket`` tag; on an event with only the implicit
free ticket, a member's own RSVP "going" counts too) has a code, 16 characters of lowercase
base32 of HMAC-SHA256(secret, "belfry-ticket:<d>:<pubkey>")[:10]. The QR holds
``https://chat.<domain>/events/<link>/t/<code>``.

Check-in: kind 1985, ``L`` ``belfry/ticket``, ``l`` ``checked-in`` / ``not-checked-in``, ``p``,
``h``, ``by``, by the groups key; the latest per ``p`` wins.

API (belfry.<domain>/api/v1/…, NIP-98): ``POST /group-roles``, ``POST /events/<d>/attendees``,
``POST /events/<d>/checkin``; and new fields in ``GET /events/<link>``'s ``me`` (also sent as
``viewer``): ``ticket_code``, ``ticket_url``, ``wallet`` (wallet.py), ``checked_in``, ``roles``,
``may_check_in``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import events, expenses
from .core import Services

ROLE_NS = "belfry/group-role"
TICKET_NS = "belfry/ticket"
ROLES = ("admin", "steward", "member", "removed")
GROUP_RE = re.compile(r"^[a-z0-9_-]{1,64}$")
HEX = re.compile(r"^[0-9a-f]{64}$")
CODE_RE = re.compile(r"^[a-z2-7]{16}$")
PATH = "/api/group-roles"


def is_event_group(group: str) -> bool:
    return group.startswith(("ev-", "ws-"))


def groups_pubkey(svc: Services) -> str:
    """The groups key's pubkey: only its labels count."""
    key = getattr(getattr(svc, "groups", None), "key", None)
    return key.public_key_xonly.format().hex() if key is not None else ""


def creator_of(made: list[dict[str, Any]], gk: str) -> str | None:
    """Who made a group, from its 9007s (oldest first): the author, or, when the groups key
    made it for someone (a printed card, cards.py), the person in its ``by`` tag."""
    if not made:
        return None
    first = min(made, key=lambda e: (e.get("created_at", 0), e.get("id", "")))
    if gk and first.get("pubkey") == gk:
        by = events.tag(first, "by")
        if by and HEX.match(str(by)):
            return str(by)
    return first.get("pubkey")


def role_admins(found: list[dict[str, Any]]) -> set[str]:
    """Keys put in GROUP with the admin role and not taken out since (9000/9001 of one group)."""
    state: dict[str, bool] = {}
    for e in sorted(found, key=lambda e: (e.get("created_at", 0), e.get("id", ""))):
        k = e.get("kind")
        if k not in (9000, 9001):
            continue
        for t in e.get("tags", []):
            if t[:1] != ["p"] or len(t) < 2:
                continue
            p = str(t[1])
            if k == 9001:
                state[p] = False
            elif len(t) > 2 and t[2] == "admin":
                state[p] = True
            elif events.tag(e, "role") == "member":
                state[p] = False
    return {p for p, on in state.items() if on}


def latest_labels(found: list[dict[str, Any]], ns: str, signer: str) -> dict[str, tuple[str, int]]:
    """Per ``p``: the latest label of NS by SIGNER → (value, created_at)."""
    out: dict[str, tuple[str, int]] = {}
    for e in sorted(found, key=lambda e: (e.get("created_at", 0), e.get("id", ""))):
        if e.get("kind") != 1985 or not signer or e.get("pubkey") != signer:
            continue
        if events.tag(e, "L") != ns:
            continue
        value = next(
            (t[1] for t in e.get("tags", []) if t[:1] == ["l"] and len(t) > 2 and t[2] == ns),
            None,
        )
        p = events.tag(e, "p")
        if value and p:
            out[p] = (str(value), int(e.get("created_at", 0)))
    return out


@dataclass
class GroupState:
    group: str
    relay_admins: set[str]  # 39001
    creator: str | None
    by_role: set[str]  # put in with the admin role
    stewards: set[str]
    members: set[str]  # 39002, plus anyone whose latest 9000/9001 is a 9000
    checked: dict[str, int] = field(default_factory=dict)  # pubkey → checked in at
    closed: bool = False  # its metadata (39000) carries ``closed``

    @property
    def own(self) -> set[str]:
        """The group's own stewards: its creator and the people put in with the admin role."""
        return self.by_role | ({self.creator} if self.creator else set())

    @property
    def admins(self) -> set[str]:
        """An event's hosts (creator + co-hosts by role); a channel's admins (39001 too). For a
        closed group this still holds the relay's list (so every belfry admin): who RUNS it is
        ``running`` / ``runs``."""
        return self.own if is_event_group(self.group) else self.relay_admins | self.own

    @property
    def running(self) -> set[str]:
        """Who runs the group: an event's hosts; a closed group's own stewards (never the
        relay's 39001, which lists every belfry admin); an open channel's admins."""
        return self.own if self.closed or is_event_group(self.group) else self.admins


def group_state(svc: Services, group: str) -> GroupState:
    found = events.groups(
        svc,
        [
            {"kinds": [39000, 39001, 39002], "#d": [group]},
            {"kinds": [9007, 9000, 9001], "#h": [group]},
            {"kinds": [1985], "#h": [group], "#L": [ROLE_NS, TICKET_NS]},
        ],
    )
    relay_admins: set[str] = set()
    listed: set[str] = set()
    latest_list: dict[int, int] = {}
    closed, meta_at = False, -1
    for e in found:
        k = e.get("kind")
        if k == 39000 and events.tag(e, "d") == group and e.get("created_at", 0) >= meta_at:
            meta_at = e.get("created_at", 0)
            closed = any(t[:1] == ["closed"] for t in e.get("tags", []))
        if k in (39001, 39002) and events.tag(e, "d") == group:
            if e.get("created_at", 0) < latest_list.get(k, 0):
                continue
            latest_list[k] = e.get("created_at", 0)
            keys = {str(t[1]) for t in e.get("tags", []) if t[:1] == ["p"] and len(t) > 1}
            if k == 39001:
                relay_admins = keys
            else:
                listed = keys
    made = sorted(
        (e for e in found if e.get("kind") == 9007 and events.tag(e, "h") == group),
        key=lambda e: e["created_at"],
    )
    put: dict[str, bool] = {}
    for e in sorted(found, key=lambda e: e.get("created_at", 0)):
        if e.get("kind") in (9000, 9001) and events.tag(e, "h") == group:
            p = events.tag(e, "p")
            if p:
                put[p] = e["kind"] == 9000
    gk = groups_pubkey(svc)
    in_group = [e for e in found if events.tag(e, "h") == group]
    roles = latest_labels(in_group, ROLE_NS, gk)
    checks = latest_labels(in_group, TICKET_NS, gk)
    return GroupState(
        group=group,
        relay_admins=relay_admins,
        creator=creator_of(made, gk),
        by_role=role_admins(in_group),
        stewards={p for p, (v, _) in roles.items() if v == "steward"}
        if is_event_group(group)
        else set(),
        members=listed | {p for p, on in put.items() if on},
        checked={p: at for p, (v, at) in checks.items() if v == "checked-in"},
        closed=closed,
    )


def _belfry_admins(svc: Services) -> set[str]:
    from . import apps

    try:
        return set(apps.admin_pubkeys(svc))
    except Exception:  # noqa: BLE001 — without the list, only the group's own admins
        return set()


# ── who runs a group, who keeps it safe (the owner, 2026-12-09; docs/checkin.md) ────────────
def runs(svc: Services, st: GroupState, pubkey: str) -> bool:
    """Whether PUBKEY runs the group: its settings, its requests to join, its roles, inviting,
    its mail and card settings. An event: its hosts. A closed group: its own stewards only (its
    creator and the people made steward of it); a belfry admin only by being one of those. An
    open channel or group: its admins and the belfry's, as before."""
    if not pubkey:
        return False
    if st.closed or is_event_group(st.group):
        return pubkey in st.own
    return pubkey in st.admins or pubkey in _belfry_admins(svc)


def keeps_safe(svc: Services, st: GroupState, pubkey: str) -> bool:
    """The safety actions (remove a message, remove a person, archive, delete the group): whoever
    runs the group, and the belfry's admins everywhere."""
    return bool(pubkey) and (runs(svc, st, pubkey) or pubkey in _belfry_admins(svc))


def orphaned(svc: Services, st: GroupState) -> bool:
    """A closed group none of whose own stewards has an active pass on this belfry any more
    (the lead's ruling, to confirm by the owner): then, and only then, a belfry admin may appoint
    one of its members as steward. False when the register can't say: nothing on a guess."""
    if not st.closed or is_event_group(st.group):
        return False
    from . import whois

    try:
        active = set(whois.kinds(svc))
    except Exception:  # noqa: BLE001
        return False
    return not (st.own & active)


def powers(svc: Services, st: GroupState, pubkey: str) -> dict[str, Any]:
    """What PUBKEY may do in the group, for an app to show or hide its controls."""
    admin = pubkey in _belfry_admins(svc)
    run = runs(svc, st, pubkey)
    event = is_event_group(st.group)
    return {
        "channel": st.group,
        "closed": st.closed,
        "runs": run,
        "safety": run if event else keeps_safe(svc, st, pubkey),
        "appoint": admin and not run and orphaned(svc, st),
        # who runs it; a private group's only for its own people and the belfry's admins
        "stewards": sorted(st.running)
        if admin or pubkey in st.members or pubkey in st.running
        else [],
    }


def viewer_roles(
    svc: Services, st: GroupState, pubkey: str, creator: str | None = None
) -> list[str]:
    """Of host / cohost / steward. Host = the creator; co-host = someone put in with the admin
    role. For a channel also any other admin of its 39001 except the community's admins and the
    relay's own keys (they administer every group); never for an event (Xavier, 2026-11-26)."""
    creator = creator or st.creator
    out = []
    if pubkey == creator:
        out.append("host")
    elif pubkey in st.by_role or (
        not is_event_group(st.group)
        and pubkey in st.relay_admins
        and pubkey not in _belfry_admins(svc)
        and pubkey != groups_pubkey(svc)
    ):
        out.append("cohost")
    if pubkey in st.stewards and not out:
        out.append("steward")
    return out


def may_check_in(svc: Services, st: GroupState, pubkey: str, creator: str | None = None) -> bool:
    """An event's host, co-hosts and stewards (door). The belfry's admins only when they host."""
    if not pubkey:
        return False
    if is_event_group(st.group):
        return bool(viewer_roles(svc, st, pubkey, creator))
    return (
        bool(viewer_roles(svc, st, pubkey, creator))
        or pubkey in st.admins
        or pubkey in _belfry_admins(svc)
    )


# ── archived groups (docs/archive.md) ────────────────────────────────────────────────────────
ARCHIVED = "archived"
ALWAYS_OPEN = "general"  # the one channel every belfry keeps open


def archivable(group: str) -> bool:
    """Channels and groups (``pod-…``). Events and proposals have their own cancel / status."""
    return not group.startswith(("ev-", "ws-", "prop-"))


def is_archived(svc: Services, group: str) -> bool:
    """Whether GROUP is archived: the latest of its 9002s (and the relay's 39000 mirror of the
    last one) that carries an ``archived`` tag says ``"1"``. The clients read it the same way, so
    an edit by a client that doesn't know the tag (its 9002 has none) changes nothing. False when
    the relay can't be asked: nothing is refused on a guess."""
    try:
        found = events.groups(
            svc,
            [{"kinds": [39000], "#d": [group]}, {"kinds": [9007, 9002], "#h": [group]}],
        )
    except Exception as exc:  # noqa: BLE001 — the relay not answering
        from . import retries

        retries.soft(exc)  # the website's calls: 503 relay
        return False
    value = None
    for e in sorted(found, key=lambda e: (e.get("created_at", 0), e.get("id", ""))):
        k = e.get("kind")
        if events.tag(e, "d" if k == 39000 else "h") != group or k not in (39000, 9007, 9002):
            continue
        v = events.tag(e, ARCHIVED)
        if v is not None:
            value = v
    return value == "1"


def expenses_on(svc: Services, group: str) -> bool:
    """Whether GROUP has expenses on (docs/expenses.md §5): of its 9007, its 9002s and the relay's
    39000, the latest that carries a valid ``expenses`` tag says so. 503 ``relay`` when it can't
    be asked."""
    from .holder_invites import ApiError

    asked = [{"kinds": [39000], "#d": [group]}, {"kinds": [9007, 9002], "#h": [group]}]
    try:
        found = events.groups(svc, asked)
    except Exception as exc:  # noqa: BLE001 — the relay not answering
        raise ApiError(503, "relay", "The group could not be reached. Try again.") from exc
    who = "off"
    for e in sorted(found, key=lambda e: (e.get("created_at", 0), e.get("id", ""))):
        k = e.get("kind")
        if events.tag(e, "d" if k == 39000 else "h") != group or k not in (39000, 9007, 9002):
            continue
        rows = [t for t in e.get("tags", []) if t and t[0] == "expenses"]
        if len(rows) == 1 and len(rows[0]) > 2:
            tag = expenses.setting_tag({"who": rows[0][1], "unit": rows[0][2]})
            who = tag[1] if tag else who
    return who != "off"


def refuse_archived(svc: Services, group: str) -> None:
    """409 ``archived``: nothing changes in an archived group but unarchiving it."""
    from .holder_invites import ApiError

    if is_archived(svc, group):
        raise ApiError(409, "archived", "This group is archived. Unarchive it first.")


# ── changing a role ─────────────────────────────────────────────────────────────────────────
def _label(svc: Services, ns: str, value: str, pubkey: str, group: str, caller: str) -> bool:
    return events.publish(
        svc,
        1985,
        [["L", ns], ["l", value, ns], ["p", pubkey], ["h", group], ["by", caller]],
    )


def set_role(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    from . import guests
    from .holder_invites import ApiError

    group = str(data.get("channel") or "").strip()
    target = str(data.get("pubkey") or "").strip().lower()
    role = data.get("role")
    if not GROUP_RE.match(group) or not HEX.match(target) or role not in ROLES:
        raise ApiError(
            422,
            "invalid",
            'Send {"channel", "pubkey", "role": "admin" | "steward" | "member" | "removed"}.',
        )
    from . import eventthreads

    eventthreads.refuse_managed(svc, group)  # an event's hosts / thread group: never by hand
    st = group_state(svc, group)
    event = is_event_group(group)
    # an event's roles are its hosts' business only: the belfry's admins host no event they
    # didn't make or weren't invited to (Xavier, 2026-11-26); any host changes any co-host
    belfry_admins = set() if event else _belfry_admins(svc)
    appointing = False
    if not runs(svc, st, caller):
        # a closed group is run by its own stewards. A belfry admin who is none of them keeps
        # the safety action (taking a person out) and, when no steward of the group has an
        # active pass any more, appoints one of its members; nothing else (2026-12-09)
        refused = ApiError(403, "not_allowed", "Only the group's admins change roles.")
        if caller not in belfry_admins:
            raise refused
        if role == "admin":
            if not orphaned(svc, st):
                raise refused
            appointing = True
        elif role != "removed":
            raise refused
    refuse_archived(svc, group)
    if role == "steward" and not is_event_group(group):
        raise ApiError(409, "events_only", "Stewards are for events.")
    # in a closed group the relay's list (every belfry admin) puts nobody inside
    inside = target in st.members or target in st.running
    if not inside and group.startswith("ev-") and events.D_RE.match(group[3:]):
        ev = events.load(svc, group[3:])
        if ev is not None:
            ppl = events.people(svc, ev)
            inside = target in ppl.holders or ppl.rsvps.get(target) in ("accepted", "tentative")
    if not inside:
        raise ApiError(409, "not_in_group", "This person is not in the group.")
    creator = {st.creator} if st.creator else set()
    always = creator if event or st.closed else st.relay_admins | creator | belfry_admins
    if event and target in creator and role != "admin":
        raise ApiError(409, "always_admin", "The event's creator stays its host.")
    was_admin = target in st.running
    was_steward = target in st.stewards
    relay_fail = ApiError(503, "relay", "The group could not be reached. Try again.")
    if role == "admin":
        from . import personas

        # a persona may be an event's co-host, as a member would (ONB-98); it has no e-mail
        ghost = bool(event) and personas.is_persona(svc, target)
        if guests._is_agent(svc, target) and not ghost:
            raise ApiError(409, "agent", "An agent can't be an admin.")
        if not ghost and not guests._saved_email(svc, target):
            raise ApiError(409, "guest_not_saved", "This person has no e-mail address yet.")
        if appointing:
            from . import whois

            if target not in whois.kinds(svc):  # the new steward must be here to run it
                raise ApiError(409, "not_member", "This person has no active pass here.")
        if not was_admin and not events.publish(
            svc,
            9000,
            [["h", group], ["p", target, "admin"], ["role", "admin"], ["by", caller]],
        ):
            raise relay_fail
        if was_steward and not _label(svc, ROLE_NS, "none", target, group, caller):
            raise relay_fail
        return {"role": "admin"}
    if role == "removed":
        # out of the group (a 9001 by the groups key; for an event that also takes the ticket
        # back, as a host's removal does): co-hosts can't publish a 9001 on the relay themselves
        if target in always:
            raise ApiError(409, "always_admin", "The creator and the belfry's admins stay admins.")
        if was_admin and not (st.running - {target}):
            raise ApiError(409, "last_admin", "A group keeps at least one admin.")
        if not events.publish(svc, 9001, [["h", group], ["p", target], ["by", caller]]):
            raise relay_fail
        if was_steward and not _label(svc, ROLE_NS, "none", target, group, caller):
            raise relay_fail
        return {"role": "removed"}
    # member or steward
    if was_admin:
        if target in always:
            raise ApiError(409, "always_admin", "The creator and the belfry's admins stay admins.")
        if not (st.running - {target}):
            raise ApiError(409, "last_admin", "A group keeps at least one admin.")
        if not events.publish(
            svc,
            9000,
            [["h", group], ["p", target, "member"], ["role", "member"], ["by", caller]],
        ):
            raise relay_fail
    if role == "steward" and not was_steward:
        if not _label(svc, ROLE_NS, "steward", target, group, caller):
            raise relay_fail
    if role == "member" and was_steward:
        if not _label(svc, ROLE_NS, "none", target, group, caller):
            raise relay_fail
    return {"role": role}


# ── the hosts migration (2026-11-26) ────────────────────────────────────────────────────────
# Before 2026-11-26 an event's hosts were also the relay's 39001 (the belfry's admins), and their
# edits made the event's newest version. Now only the creator and the co-hosts by role count, so
# such an edit would drop out of the event. Once, at start: whoever signed an event's newest
# version under the old rule and is neither its creator nor a co-host by role is made a co-host
# by role (the 9000 ``POST /group-roles`` publishes, by the groups key), so the edit keeps
# counting. Recorded in events.sqlite's params; a run that can't read or write is retried at the
# next start (and a person made a co-host is never added twice: they count as one then).
HOSTS_MIGRATION = "hosts-migration-2026-11-26"
MIGRATION_PAGE = 300  # the community relay's cap on ``limit``


def _all_versions(svc: Services) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    until: int | None = None
    for _ in range(100):
        f: dict[str, Any] = {"kinds": list(events.KINDS), "limit": MIGRATION_PAGE}
        if until is not None:
            f["until"] = until
        page = [e for e in events.community(svc, [f]) if e.get("kind") in events.KINDS]
        seen = {e.get("id") for e in out}
        new = [e for e in page if e.get("id") not in seen]
        out += new
        if len(page) < MIGRATION_PAGE or not new:
            break
        until = min(int(e.get("created_at", 0)) for e in page)
    return out


def migrate_event_hosts(svc: Services) -> list[tuple[str, str]]:
    """Run the hosts migration once; returns the (d, pubkey) made co-hosts this time."""
    from . import community

    st = events.store(svc)
    if st.param(HOSTS_MIGRATION):
        return []
    log = logging.getLogger(__name__)
    gk = groups_pubkey(svc)
    service = {gk, community.belfry_pubkey(svc.settings)} - {""}
    by_d: dict[str, list[dict[str, Any]]] = {}
    for v in _all_versions(svc):
        d = events.tag(v, "d") or ""
        if events.D_RE.match(d):
            by_d.setdefault(d, []).append(v)
    added: list[tuple[str, str]] = []
    ok = True
    for d, versions in sorted(by_d.items()):
        group = events.group_id(d)
        found = events.groups(
            svc,
            [
                {"kinds": [39001], "#d": [group], "limit": 1},
                {"kinds": [9007, 9000, 9001], "#h": [group]},
            ],
        )
        listed = {
            str(t[1])
            for e in found
            if e.get("kind") == 39001 and events.tag(e, "d") == group
            for t in e.get("tags", [])
            if t[:1] == ["p"] and len(t) > 1
        }
        inside = [e for e in found if events.tag(e, "h") == group]
        creator = creator_of([e for e in inside if e.get("kind") == 9007], gk)
        if creator is None:
            creator = min(versions, key=lambda v: v["created_at"])["pubkey"]
        now_hosts = role_admins(inside) | {creator}
        old_hosts = now_hosts | listed
        mine = [v for v in versions if v.get("pubkey") in old_hosts]
        if not mine:
            continue
        latest = max(mine, key=lambda v: (v["created_at"], v.get("id", "")))
        who = str(latest.get("pubkey") or "")
        if who in now_hosts or who in service or not HEX.match(who):
            continue
        tags = [["h", group], ["p", who, "admin"], ["role", "admin"], ["migrated", "hosts"]]
        if events.publish(svc, 9000, tags):
            added.append((d, who))
            log.info("events: hosts migration: %s made a co-host of %s", who[:8], d)
        else:
            ok = False
            log.warning("events: hosts migration: %s not made a co-host of %s", who[:8], d)
    if ok:
        st.set_param(HOSTS_MIGRATION, str(int(time.time())))
        log.info("events: hosts migration done (%d co-hosts added)", len(added))
    return added


# ── requests to join a closed channel or group, answered by any of its admins ───────────────
REQUESTS_PATH = "/api/group-requests/decide"


def decide_request(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    """``{"channel", "pubkey", "action": "approve" | "decline"}`` by whoever runs the channel
    (``runs``: an open one's admins and the belfry's; a closed one's own stewards only, its
    creator and its admins by role): the request (the person's
    latest unanswered 9021) is answered by the groups key, naming who decided. The relay takes
    a 9000 / 9001 only from the few admins it knows, so an admin by role decides through here."""
    from .holder_invites import ApiError

    group = str(data.get("channel") or "").strip()
    target = str(data.get("pubkey") or "").strip().lower()
    action = data.get("action")
    if not GROUP_RE.match(group) or not HEX.match(target) or action not in ("approve", "decline"):
        raise ApiError(
            422, "invalid", 'Send {"channel", "pubkey", "action": "approve" | "decline"}.'
        )
    if is_event_group(group):
        raise ApiError(409, "event", "An event's requests are answered on the event.")
    st = group_state(svc, group)
    if not runs(svc, st, caller):
        raise ApiError(403, "not_allowed", "Only the admins of this channel answer its requests.")
    refuse_archived(svc, group)
    found = events.groups(
        svc,
        [
            {"kinds": [9021, 9022], "#h": [group], "authors": [target]},
            {"kinds": [9000, 9001], "#h": [group], "#p": [target]},
        ],
    )
    found = [e for e in found if events.tag(e, "h") == group]
    asks = [e for e in found if e.get("kind") == 9021 and e.get("pubkey") == target]
    if not asks:
        if target in st.members and action == "approve":
            return {"already": True}
        raise ApiError(409, "no_request", "This person has no open request here.")
    ask = max(asks, key=lambda e: e.get("created_at", 0))
    after = [
        e
        for e in found
        if e is not ask
        and e.get("created_at", 0) >= ask.get("created_at", 0)
        and (
            (e.get("kind") == 9022 and e.get("pubkey") == target)
            or (e.get("kind") in (9000, 9001) and events.tag(e, "p") == target)
        )
    ]
    if after:
        last = max(after, key=lambda e: e.get("created_at", 0))
        if last.get("kind") == 9000 and action == "approve":
            return {"already": True}
        raise ApiError(409, "no_request", "This person has no open request here.")
    relay_fail = ApiError(503, "relay", "The group could not be reached. Try again.")
    if action == "decline":
        tags = [["h", group], ["p", target], ["by", caller], ["e", ask["id"]]]
        if not events.publish(svc, 9001, tags):
            raise relay_fail
        return {"declined": True}
    tags = [["h", group], ["p", target, "member"], ["by", caller], ["e", ask["id"]]]
    if not events.publish(svc, 9000, tags):
        raise relay_fail
    return {"approved": True}


# ── a group's name and description, by any of its admins ────────────────────────────────
META_PATH = "/api/group-meta"
FLAGS = ("closed", "open", "private", "public", "hidden", "restricted")


GROUP_TAGS_MAX = 10


def clean_group_tags(value: Any) -> list[str]:
    """A group's hashtags as sent (CH-123): lower case, no ``#``, spaces as ``-``, each once."""
    from .holder_invites import ApiError

    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ApiError(422, "invalid", "tags: a list of words.")
    out: list[str] = []
    for v in value:
        word = "-".join(v.strip().lstrip("#").lower().split())
        if not re.fullmatch(r"[\w-]{1,30}", word):
            raise ApiError(422, "invalid", "tags: letters, digits and - only, 30 at most.")
        if word not in out:
            out.append(word)
    if len(out) > GROUP_TAGS_MAX:
        raise ApiError(422, "invalid", f"tags: {GROUP_TAGS_MAX} at most.")
    return out


def current_meta(svc: Services, group: str) -> list[list[str]] | None:
    """The group's metadata as the relay has it (its latest 39000), as 9002 tags (no ``h``)."""
    found = [
        e
        for e in events.groups(svc, [{"kinds": [39000], "#d": [group]}])
        if e.get("kind") == 39000 and events.tag(e, "d") == group
    ]
    if not found:
        return None
    latest = max(found, key=lambda e: e.get("created_at", 0))
    return [list(map(str, t)) for t in latest.get("tags", []) if t and t[0] not in ("d", "-")]


def set_meta(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    """``{"channel", "name"?, "about"?, "picture"?, "closed"?, "prompt"?, "vouches"?,
    "tags"?, "expenses"?, "archived"?}``: a new 9002 by the groups key, every other tag of the
    metadata kept (zooid replaces the whole metadata with each 9002). For admins by role, whose
    own 9002 the relay refuses. ``archived`` (true / false) archives or unarchives the group
    (docs/archive.md): while it is archived only ``{"channel", "archived": false}`` passes,
    anything else is ``409 archived``; ``general`` is never archived (``409 always_open``)."""
    from .holder_invites import ApiError

    group = str(data.get("channel") or "").strip()
    if not GROUP_RE.match(group):
        raise ApiError(422, "invalid", 'Send {"channel", "name"?, "about"?}.')
    if ARCHIVED in data and not isinstance(data[ARCHIVED], bool):
        raise ApiError(422, "invalid", "archived: true or false.")
    from . import eventthreads

    eventthreads.refuse_managed(svc, group)
    st = group_state(svc, group)
    editable = ("name", "about", "picture", "closed", "private", "prompt", "vouches", "tags")
    editable = (*editable, "expenses")
    others = [k for k in editable if k in data]
    if not runs(svc, st, caller):
        # a closed group's settings are its own stewards'; a belfry admin who is none of them
        # only archives or unarchives it (safety, 2026-12-09)
        only_archive = ARCHIVED in data and not others
        if not only_archive or is_event_group(group) or not keeps_safe(svc, st, caller):
            raise ApiError(403, "not_allowed", "Only the group's admins change it.")
    tags = current_meta(svc, group)
    if tags is None:
        raise ApiError(404, "not_found", "No such group.")
    if data.get(ARCHIVED) is True:
        if group == ALWAYS_OPEN:
            raise ApiError(409, "always_open", "This channel can't be archived.")
        if not archivable(group):
            raise ApiError(422, "invalid", "Events and proposals can't be archived.")
    was_archived = is_archived(svc, group)
    if was_archived and (others or data.get(ARCHIVED) is not False):
        raise ApiError(409, "archived", "This group is archived. Unarchive it first.")

    def put(name: str, value: str | None) -> None:
        nonlocal tags
        tags = [t for t in tags if t[0] != name]
        if value:
            tags.append([name, value])

    if "name" in data:
        name = " ".join(str(data["name"] or "").split())[:100]
        if not name:
            raise ApiError(422, "invalid", "A name, please.")
        put("name", name)
    if "about" in data:
        put("about", str(data["about"] or "")[:2000])
    if "picture" in data:
        pic = str(data["picture"] or "")
        if pic and not pic.startswith("https://"):
            raise ApiError(422, "invalid", "picture: an https:// URL.")
        put("picture", pic[:500])
    if "closed" in data:
        if not isinstance(data["closed"], bool):
            raise ApiError(422, "invalid", "closed: true or false.")
        tags = [t for t in tags if t[0] not in ("closed", "open")]
        tags.append(["closed"] if data["closed"] else ["open"])
    if "private" in data:
        # NIP-29 `private`: only its members read it. With `closed`, "Private · only invited
        # people" (docs/one-shape.md "Groups"): nobody asks to join, an admin adds people.
        if not isinstance(data["private"], bool):
            raise ApiError(422, "invalid", "private: true or false.")
        if not data["private"] and any(t[0] == "private" for t in tags):
            # ENC-114: people wrote there because it was private
            raise ApiError(
                409, "always_private", "A private group stays private. Make a new group instead."
            )
        tags = [t for t in tags if t[0] not in ("private", "public")]
        tags.append(["private"] if data["private"] else ["public"])
    if "prompt" in data:
        put("prompt", str(data["prompt"] or "")[:500])
    if "vouches" in data:
        try:
            n = int(data["vouches"] or 0)
        except (TypeError, ValueError):
            n = -1
        if not 0 <= n <= 5:
            raise ApiError(422, "invalid", "vouches: 0 to 5.")
        put("vouches", str(n) if n else None)
    if "tags" in data:  # the group's own hashtags, NIP-12's `t` (CH-123)
        words = clean_group_tags(data["tags"])
        tags = [t for t in tags if t[0] != "t"] + [["t", w] for w in words]
    if "expenses" in data:  # who may add shared expenses, in which currency (docs/expenses.md §5)
        tag = expenses.setting_tag(data["expenses"])
        if tag is None:
            raise ApiError(
                422, "invalid", 'expenses: {"who": "stewards" | "everyone" | "off", "unit": "eur"}.'
            )
        # where they are on already, the currency and who may add can still change
        here = getattr(svc.settings, "expenses", False)
        if tag[1] != "off" and not here and not expenses_on(svc, group):
            raise ApiError(409, "expenses_off", "This belfry doesn't have expenses yet.")
        tags = [t for t in tags if t[0] != "expenses"] + [tag]
    if ARCHIVED in data:
        # always said, "0" too: the latest 9002 that says anything about it wins
        put(ARCHIVED, "1" if data[ARCHIVED] else "0")
    archived = data[ARCHIVED] if ARCHIVED in data else was_archived
    if not events.publish(svc, 9002, [["h", group], *tags]):
        raise ApiError(503, "relay", "The group could not be reached. Try again.")
    meta = {t[0]: (t[1] if len(t) > 1 else True) for t in tags}
    answer = {
        "channel": group,
        "name": meta.get("name", ""),
        "about": meta.get("about", ""),
        "closed": "closed" in meta,
        "private": "private" in meta,
        "archived": archived,
    }
    words = [t[1] for t in tags if t[0] == "t" and len(t) > 1]
    if words or "tags" in data:
        answer["tags"] = words
    if "expenses" in data:
        answer["expenses"] = {"who": tag[1], "unit": tag[2]}
    return answer


# ── deleting an empty channel (Xavier, 2026-11-17: Settings → Channels deletes a channel nobody
# wrote in, archives one with messages) ─────────────────────────────────────────────────────────
DELETE_PATH = "/api/group-delete"
POWERS_PATH = "/api/group-powers"
# what people post in a group: an empty group has none of these (its own metadata, roles, web
# setting, labels and reactions don't count). 2100 a to-do, 2110 an expense; 8572 anything written
# in a private group: the belfry can't tell what it is, so such a group is never empty
CONTENT_KINDS = [9, 10, 11, 12, 20, 1063, 1068, 1111, 2100, 2110, 8572, 9802]
CONTENT_KINDS += [30023, 31922, 31923]


def is_empty(svc: Services, group: str) -> bool:
    """Whether nobody posted in GROUP. A relay that does not answer raises: nothing is deleted on
    a guess (and without a relay the 9008 can't be published either)."""
    found = events.groups(svc, [{"kinds": CONTENT_KINDS, "#h": [group], "limit": 1}])
    return not any(events.tag(e, "h") == group for e in found)


def delete_group(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    """``{"channel"}``: a 9008 by the groups key, for the group's admins and the belfry's. Only an
    empty channel (409 ``not_empty``: archive it instead); never #general (409 ``always_open``),
    nor events and proposals."""
    from .holder_invites import ApiError

    group = str(data.get("channel") or "").strip()
    if not GROUP_RE.match(group):
        raise ApiError(422, "invalid", 'Send {"channel"}.')
    if group == ALWAYS_OPEN:
        raise ApiError(409, "always_open", "This channel can't be deleted.")
    if not archivable(group):
        raise ApiError(422, "invalid", "Events and proposals can't be deleted here.")
    from . import eventthreads

    eventthreads.refuse_managed(svc, group)
    st = group_state(svc, group)
    if not keeps_safe(svc, st, caller):
        raise ApiError(403, "not_allowed", "Only the group's admins delete it.")
    if current_meta(svc, group) is None:
        raise ApiError(404, "not_found", "No such group.")
    if not is_empty(svc, group):
        raise ApiError(409, "not_empty", "People wrote in this channel: archive it instead.")
    if not events.publish(svc, 9008, [["h", group]]):
        raise ApiError(503, "relay", "The group could not be reached. Try again.")
    logging.getLogger(__name__).info("group-delete: %s deleted by %s", group, caller[:12])
    return {"channel": group, "deleted": True}


# ── tickets ─────────────────────────────────────────────────────────────────────────────────
def ticket_code(svc: Services, d: str, pubkey: str) -> str:
    secret = (svc.settings.pass_page_secret or svc.settings.hook_token or "").encode()
    mac = hmac.new(secret, f"belfry-ticket:{d}:{pubkey}".encode(), hashlib.sha256).digest()
    return base64.b32encode(mac[:10]).decode().lower()


def ticket_url(svc: Services, ev: events.Event, code: str) -> str:
    return f"https://chat.{events.domain(svc)}/events/{events.link_of(svc, ev)}/t/{code}"


def holders(ev: events.Event, ppl: events.People, tks: list[events.Ticket]) -> dict[str, str]:
    """Who has a ticket → its ``d``: the 9000s, and on an event with only the implicit free
    ticket, everyone whose own RSVP says going."""
    out = dict(ppl.holders)
    if len(tks) == 1 and tks[0].implicit:
        for p, s in ppl.rsvps.items():
            if s == "accepted" and p not in out:
                out[p] = tks[0].d
    return out


def holder_of(svc: Services, ev: events.Event, have: dict[str, str], code: str) -> str | None:
    """Whose ticket CODE is, among the people who hold one now (``holders``)."""
    if not CODE_RE.fullmatch(code):
        return None
    return next((p for p in have if hmac.compare_digest(ticket_code(svc, ev.d, p), code)), None)


def viewer_fields(
    svc: Services, ev: events.Event, viewer: str, ppl: events.People
) -> dict[str, Any]:
    """The check-in fields of ``GET /events/<link>``'s viewer block."""
    from . import wallet

    st = group_state(svc, ev.group)
    tks = events.tickets(svc, ev)
    mine = holders(ev, ppl, tks)
    code = ticket_code(svc, ev.d, viewer) if viewer in mine else None
    held = ppl.holders.get(viewer)
    title = next((t.title for t in tks if t.d == held), "Ticket") if held else None
    return {
        "ticket_title": title,
        "ticket_code": code,
        "ticket_url": ticket_url(svc, ev, code) if code else None,
        # the same ticket in the phone's wallet, where that can be made (wallet.py)
        "wallet": wallet.links(svc, ev, code),
        "checked_in": st.checked.get(viewer) if viewer in mine else None,
        "roles": viewer_roles(svc, st, viewer, ev.creator),
        "may_check_in": may_check_in(svc, st, viewer, ev.creator),
    }


def _person(
    svc: Services,
    ev: events.Event,
    st: GroupState,
    ppl: events.People,
    tks: dict[str, events.Ticket],
    pubkey: str,
    ticket_d: str,
    name: str,
) -> dict[str, Any]:
    t = tks.get(ticket_d)
    roles = viewer_roles(svc, st, pubkey, ev.creator)
    return {
        "pubkey": pubkey,
        "name": name,
        "ticket": ticket_d,
        # <d>:free next to ticket types: signed up at the door without one (doorsignup.py)
        "ticket_title": t.title if t else "RSVP" if ticket_d == f"{ev.d}:{events.FREE}" else "",
        "rsvp": ppl.rsvps.get(pubkey, "accepted"),
        "checked_in": st.checked.get(pubkey),
        "role": roles[0] if roles else "member",
    }


def _check_allowed(svc: Services, ev: events.Event, caller: str) -> GroupState:
    from .holder_invites import ApiError

    st = group_state(svc, ev.group)
    if not may_check_in(svc, st, caller, ev.creator):
        raise ApiError(403, "not_allowed", "Only the event's hosts and stewards check people in.")
    return st


def attendees(
    svc: Services, ev: events.Event, caller: str, data: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The ticket holders. With ``"emails": true`` each also carries the address the belfry
    writes to about this event (EV-119): for the file its hosts download (the creator and the
    co-hosts), not for the stewards at the door. The plain list never
    has it: apps keep that one on the device."""
    from .holder_invites import ApiError

    st = _check_allowed(svc, ev, caller)
    emails = (data or {}).get("emails") is True
    if emails and not {"host", "cohost"} & set(viewer_roles(svc, st, caller, ev.creator)):
        raise ApiError(403, "not_host", "Only the event's hosts get the e-mail addresses.")
    ppl = events.people(svc, ev)
    tks = events.tickets(svc, ev)
    have = holders(ev, ppl, tks)
    by_d = {t.d: t for t in tks}
    names = events.names(svc, sorted(have))
    people = [_person(svc, ev, st, ppl, by_d, p, d, names.get(p, "")) for p, d in have.items()]
    if emails:
        for x in people:
            x["email"] = events._email_of(svc, x["pubkey"], ev.group)
        logging.getLogger(__name__).info(
            "event %s: %s took the addresses of %d attendees", ev.d, caller[:12], len(people)
        )
    people.sort(key=lambda x: ((x["name"] or "~").casefold(), x["pubkey"]))
    return {
        "people": people,
        "going": sum(1 for x in people if x["rsvp"] == "accepted"),
        "checked_in": sum(1 for x in people if x["checked_in"]),
    }


def _by_pass(
    svc: Services, tks: list[events.Ticket], have: dict[str, str | None], code: str
) -> str | None:
    """Whose pass CODE is (EV-109): someone who holds a ticket of this event that ``requires``
    a ticket of another one (a day of a pass) may show the pass's own QR here. One card for all
    the days; the day still has to be theirs, and it is this event they are checked in to."""
    needs = {t.d: t.requires["event"] for t in tks if t.requires and t.requires["ok"]}
    for p, ticket in have.items():
        d = needs.get(ticket or "")
        if d and hmac.compare_digest(ticket_code(svc, d, p), code):
            return p
    return None


def _noted(svc: Services, ev: events.Event, pubkey: str) -> dict[str, str | None]:
    """PUBKEY's ticket of EV by the belfry's own note, while the relay does not show it yet."""
    held = events.held_by(svc, pubkey).get(ev.d)
    return {pubkey: held[0]} if held else {}


def checkin(svc: Services, ev: events.Event, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    """Check someone in by their code or key, or undo it. A code that is a ticket of the event
    this one is part of (EV-118, doorsignup.py) is a question first (409 ``sign_up``); the same
    call with ``"sign_up": true`` signs them up here and checks them in."""
    from . import doorsignup
    from .holder_invites import ApiError

    st = _check_allowed(svc, ev, caller)
    code = data.get("code")
    pubkey = data.get("pubkey")
    undo = data.get("undo") is True
    if (code is None) == (pubkey is None):
        raise ApiError(422, "invalid", 'Send {"code"} or {"pubkey"}, and "undo": true to undo.')
    ppl = events.people(svc, ev)
    tks = events.tickets(svc, ev)
    have = holders(ev, ppl, tks)
    who = None
    signed_up: dict[str, Any] = {}
    if code is not None:
        code = str(code).strip().lower()
        who = holder_of(svc, ev, have, code)
        if CODE_RE.fullmatch(code):
            if who is None:
                who = _by_pass(svc, tks, have, code)
            found = doorsignup.find(svc, ev, tks, code) if who is None else None
            if found is not None:
                p = found.pubkey
                if p not in have and p in (noted := _noted(svc, ev, p)):
                    have.update(noted)
                if p in have:  # signed up here already: no question
                    who = p
                elif not undo:
                    role = next(iter(viewer_roles(svc, st, p, ev.creator)), "member")
                    if data.get("sign_up") is not True or data.get("peek") is True:
                        asked = doorsignup.question(svc, ev, tks, ppl, found, role)
                        if data.get("peek") is True:
                            return {**asked, "already": False, "sign_up": True}
                        exc = ApiError(409, "sign_up", asked.pop("message"))
                        exc.extra = asked
                        raise exc
                    got, ppl, full = doorsignup.sign_up(svc, ev, tks, found, caller, role)
                    who = p
                    if got is None:  # another scanner was quicker
                        have = {**holders(ev, ppl, tks), **_noted(svc, ev, p)}
                        st = group_state(svc, ev.group)
                    else:
                        have[p] = got.d
                        signed_up = {"signed_up": True, "full": full}
                        st.checked.pop(p, None)  # from an earlier ticket they no longer had
    else:
        p = str(pubkey).strip().lower()
        who = p if HEX.match(p) and p in have else None
    if who is None:
        raise ApiError(404, "no_ticket", "This is not a ticket for this event.")
    before = st.checked.get(who)
    if data.get("peek") is True:  # who it is and where they stand, nothing recorded
        name = events.names(svc, [who]).get(who, "")
        person = _person(svc, ev, st, ppl, {t.d: t for t in tks}, who, have[who], name)
        return {"person": person, "already": before is not None}
    already = (before is None) if undo else (before is not None)
    if not already:
        value = "not-checked-in" if undo else "checked-in"
        if not _label(svc, TICKET_NS, value, who, ev.group, caller):
            raise ApiError(503, "relay", "The event could not be reached. Try again.")
        if undo:
            st.checked.pop(who, None)
        else:
            st.checked[who] = int(time.time())
    if signed_up:
        doorsignup.thread_later(svc, ev, who, have[who] or "")
    name = events.names(svc, [who]).get(who, "")
    person = _person(svc, ev, st, ppl, {t.d: t for t in tks}, who, have[who], name)
    return {"person": person, "already": already, **signed_up}


# ── routes ──────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import retries
    from .holder_invites import ApiError, authenticate

    async def signed(request: Request, path: str) -> tuple[Services, str, dict[str, Any]]:
        s = request.app.state.services
        body = await request.body()
        caller = authenticate(
            s, request.app.state.api_seen, request.headers.get("authorization"), "POST", path, body
        )
        try:
            data: Any = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")
        return s, caller, data

    async def event_of(s: Services, d: str) -> events.Event:
        ev = await run_in_threadpool(events.load, s, d)
        if ev is None:
            raise ApiError(404, "not_found", "No such event.")
        return ev

    @app.post(PATH)
    @retries.repeatable
    async def group_roles(request: Request) -> JSONResponse:
        s, caller, data = await signed(request, PATH)
        await retries.begin(request, caller, data)  # a repeat is answered (docs/retries.md)
        out = await run_in_threadpool(set_role, s, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(REQUESTS_PATH)
    @retries.repeatable
    async def group_request_decide(request: Request) -> JSONResponse:
        s, caller, data = await signed(request, REQUESTS_PATH)
        await retries.begin(request, caller, data)
        out = await run_in_threadpool(decide_request, s, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(META_PATH)
    @retries.repeatable
    async def group_meta(request: Request) -> JSONResponse:
        s, caller, data = await signed(request, META_PATH)
        await retries.begin(request, caller, data)
        out = await run_in_threadpool(set_meta, s, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(DELETE_PATH)
    @retries.repeatable
    async def group_delete(request: Request) -> JSONResponse:
        s, caller, data = await signed(request, DELETE_PATH)
        await retries.begin(request, caller, data)
        out = await run_in_threadpool(delete_group, s, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(POWERS_PATH)
    async def group_powers(request: Request) -> JSONResponse:
        """``{"channel"}`` → what the caller may do there (``powers``); reads only."""
        from . import whois

        s, caller, data = await signed(request, POWERS_PATH)
        group = str(data.get("channel") or "").strip()
        if not GROUP_RE.match(group):
            raise ApiError(422, "invalid", 'Send {"channel"}.')

        def read() -> dict[str, Any]:
            if caller not in whois.kinds(s) and caller not in _belfry_admins(s):
                raise ApiError(403, "not_allowed", "Only people of this belfry can ask.")
            if current_meta(s, group) is None:
                raise ApiError(404, "not_found", "No such group.")
            return powers(s, group_state(s, group), caller)

        out = await run_in_threadpool(read)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(events.API + "/{d}/attendees")
    async def event_attendees(request: Request, d: str) -> JSONResponse:
        s, caller, data = await signed(request, f"{events.API}/{d}/attendees")
        ev = await event_of(s, d)
        out = await run_in_threadpool(attendees, s, ev, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.post(events.API + "/{d}/checkin")
    @retries.repeatable
    async def event_checkin(request: Request, d: str) -> JSONResponse:
        s, caller, data = await signed(request, f"{events.API}/{d}/checkin")
        await retries.begin(request, caller, data)
        ev = await event_of(s, d)
        out = await run_in_threadpool(checkin, s, ev, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})


__all__ = [
    "register",
    "set_role",
    "set_meta",
    "attendees",
    "checkin",
    "ticket_code",
    "group_state",
    "is_archived",
    "refuse_archived",
    "runs",
    "keeps_safe",
    "orphaned",
    "powers",
]
