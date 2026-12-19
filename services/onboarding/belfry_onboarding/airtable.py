"""Airtable: a host keeps an Airtable base in step with the events they host (docs/airtable.md).

Xavier, 2026-12-17: "a steward user should be able to connect an airtable base to sync list of
users and their application status per event (that the steward is a co-host of) with the
ability to change the status in airtable as another interface (exactly as if I'd ask my agent
to do it for me, it should be recorded as my airtable did it "Xavier via airtable") and also
the list of answers."

- **Belfry level**: an app an admin adds on the console's Apps page (features.py ``airtable``).
  Off: every page and endpoint here answers 404 and the round does nothing. Own register only.
- **Member level**: a member (not a guest, not an agent) who hosts an event connects ONE base:
  an Airtable personal access token and the base. The token is a secret: in
  ``airtable-secrets.json`` (mode 600, next to the register), checked against Airtable before it
  is saved, never in an answer, a log line or an error; shown back as its last 4 at most.
- **What goes out**, per switched-on event the member hosts, in two tables the belfry makes:
  ``Belfry applications`` (one row per person per event) and ``Belfry answers`` (one row per
  person, event and question). Only what a host already sees in the apps; no e-mail address.
- **Status changed in Airtable** = the host decided through Airtable: the same code path as
  ``POST /events/<d>/decide`` acting as the connection's owner, the 9000 / 9001 tagged
  ``["via", "airtable"]``. A change that is not one a host may make is put back, with a fixed
  sentence in ``Sync note``. The belfry is the truth.
- **The round**: every 2 minutes, one connection at a time, under 4 requests a second per base,
  10 records per call, 30 s back-off on 429. Airtable refusing the token (401 / 403) stops the
  connection until its owner saves a token again.

- **The members list** (Xavier, 2026-12-19: "Stewards of the belfry should also be able to
  sync the list of members of the belfry with their email address and name and roles and
  profile data"): a third table, ``Belfry members``, for a connection whose owner is a steward
  (an admin of the belfry) and turned it on. One row per member, as the console's Members page
  lists them to a steward, e-mail address included; no guest, agent or tester. Read-only: a
  change in Airtable is written over. A steward who stops being one loses the rows.

Pages show fixed words chosen by the server (flash.py); nothing from the URL.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .core import Services

log = logging.getLogger(__name__)

FEATURE = "airtable"
PATH = "/api/airtable"
API_BASE = "https://api.airtable.com"
SECRETS_FILE = "airtable-secrets.json"
STORE_FILE = "airtable.sqlite"
APPS = "Belfry applications"
ANSWERS = "Belfry answers"
MEMBERS = "Belfry members"
MEMBERS_D = "@members"  # the members list among a connection's switches (no event has this d)
EVENT_TABLES = (APPS, ANSWERS)
ABOUT_MAX, URL_MAX = 2000, 500
# the states the server has for a person of an event (events.people): a ticket that asked
# (an application approved, a price settled) is Approved; one taken freely (or an RSVP) Going
STATUSES = ("Pending", "Approved", "Declined", "Going", "Waitlist")
ROUND_SECONDS = 120
GAP = 0.26  # seconds between two calls to one base: under 4 a second (Airtable allows 5)
BATCH = 10  # records per call (Airtable's limit)
BACKOFF = 30.0  # after a 429, Airtable asks for 30 s
TRIES = 3
TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]{20,400}$")
BASE_RE = re.compile(r"(?<![A-Za-z0-9])(app[A-Za-z0-9]{14})(?![A-Za-z0-9])")
ANSWER_MAX = 10000
WROTE = "-"  # the ``written`` mark of an answer's row: the belfry made it

transport: httpx.BaseTransport | None = None  # tests put the fake Airtable here
sleep = time.sleep  # tests make the back-off instant

_DT = {"dateFormat": {"name": "iso"}, "timeFormat": {"name": "24hour"}, "timeZone": "utc"}
_KEY_ABOUT = "The belfry's key for this row: leave it as it is. You may hide this column."
FIELDS: dict[str, list[dict[str, Any]]] = {
    APPS: [
        {"name": "Name", "type": "singleLineText"},  # the first: the primary field
        {"name": "Event", "type": "singleLineText"},
        {"name": "Username", "type": "singleLineText"},
        {"name": "Ticket", "type": "singleLineText"},
        {
            "name": "Status",
            "type": "singleSelect",
            "options": {"choices": [{"name": s} for s in STATUSES]},
            "description": "Change it to Approved or Declined to decide, as in the apps.",
        },
        {"name": "Applied at", "type": "dateTime", "options": _DT},
        {"name": "Decided by", "type": "singleLineText"},
        {"name": "Answer", "type": "multilineText"},
        {"name": "Updated at", "type": "dateTime", "options": _DT},
        {"name": "Sync note", "type": "singleLineText"},
        {"name": "Belfry id", "type": "singleLineText", "description": _KEY_ABOUT},
    ],
    ANSWERS: [
        {"name": "Name", "type": "singleLineText"},
        {"name": "Event", "type": "singleLineText"},
        {"name": "Question", "type": "multilineText"},
        {"name": "Answer", "type": "multilineText"},
        {"name": "At", "type": "dateTime", "options": _DT},
        {"name": "Belfry id", "type": "singleLineText", "description": _KEY_ABOUT},
    ],
    MEMBERS: [
        {"name": "Name", "type": "singleLineText"},
        {"name": "Email", "type": "email"},
        {"name": "Username", "type": "singleLineText"},
        {"name": "Role", "type": "singleLineText"},
        {"name": "Member number", "type": "singleLineText"},
        {"name": "Member since", "type": "date", "options": {"dateFormat": {"name": "iso"}}},
        {"name": "About", "type": "multilineText"},
        {"name": "Website", "type": "url"},
        {"name": "Picture", "type": "url"},
        {"name": "Belfry id", "type": "singleLineText", "description": _KEY_ABOUT},
    ],
}
ABOUT = {
    MEMBERS: "The members of your belfry, kept in step by your belfry. Changes made here are "
    "written over: change a member in the belfry.",
    APPS: "The people of the events you host, kept in step by your belfry. Change Status to "
    "Approved or Declined to decide.",
    ANSWERS: "What people answered when they applied, kept in step by your belfry.",
}
# the fields the belfry owns in each table (Status and Sync note are handled apart)
OWN = {
    APPS: ("Name", "Event", "Username", "Ticket", "Applied at", "Decided by", "Answer"),
    ANSWERS: ("Name", "Event", "Question", "Answer", "At"),
    MEMBERS: (
        "Name",
        "Email",
        "Username",
        "Role",
        "Member number",
        "Member since",
        "About",
        "Website",
        "Picture",
    ),
}

# fixed sentences: the Sync note, the page's results (by key, never text from anywhere else)
NOTE = {
    "approved": "Approved through Airtable.",
    "declined": "Declined through Airtable.",
    "not_allowed": "Only Approved or Declined can be chosen here, and only for someone who is "
    "waiting or decided; the belfry put back its status.",
    "no_ticket": "The belfry could not tell which ticket to give: approve in the app.",
    "not_host": "You no longer host this event: the belfry put back its status.",
    "failed": "That did not work just now; the belfry put back its status.",
}
RESULT = {
    "ok": "In step",
    "not_host": "You no longer host this event: its rows were removed.",
    "unreadable": "The event could not be read just now; tried again at the next round.",
    "failed": "Airtable did not take the changes; tried again at the next round.",
    "refused": "Airtable refused the token. Save a token again.",
    "not_steward": "You are no longer a steward: the members were removed from your base.",
    "members_unreadable": "The members could not be read just now; tried again at the next round.",
}


class AirtableError(Exception):
    """A call Airtable did not answer well. ``status`` only: never the token, never a body."""

    def __init__(self, status: int, kind: str = "") -> None:
        super().__init__(f"Airtable answered {status} {kind}".strip())
        self.status = status
        self.kind = kind


class Refused(AirtableError):
    """401 / 403: Airtable refused the token (or the token can't open the base)."""


# ── the client ──────────────────────────────────────────────────────────────────────────────
_pace_lock = threading.Lock()
_last_call: dict[str, float] = {}


def _pace(base: str) -> None:
    """At most one call to a base every GAP seconds, whoever calls."""
    with _pace_lock:
        now = time.monotonic()
        at = max(now, _last_call.get(base, 0.0) + GAP)
        _last_call[base] = at
    if at > now:
        sleep(at - now)


class Client:
    def __init__(self, token: str, base: str) -> None:
        self.base = base
        self._http = httpx.Client(
            base_url=API_BASE,
            transport=transport,
            timeout=20.0,
            headers={"Authorization": f"Bearer {token}"},
        )

    def close(self) -> None:
        self._http.close()

    def call(self, method: str, path: str, **kw: Any) -> dict[str, Any]:
        for _ in range(TRIES):
            _pace(self.base)
            r = self._http.request(method, path, **kw)
            if r.status_code == 429:
                log.info("airtable: 429, waiting %ss", int(BACKOFF))
                sleep(BACKOFF)
                continue
            kind = ""
            if r.status_code >= 400:
                with contextlib.suppress(ValueError, AttributeError, TypeError):
                    err = r.json().get("error")
                    kind = str(err.get("type") if isinstance(err, dict) else err or "")[:60]
            if r.status_code in (401, 403):
                raise Refused(r.status_code, kind)
            if r.status_code >= 400:
                raise AirtableError(r.status_code, kind)
            try:
                out = r.json()
            except ValueError as exc:
                raise AirtableError(r.status_code, "not_json") from exc
            return out if isinstance(out, dict) else {}
        raise AirtableError(429, "RATE_LIMIT_REACHED")

    # metadata
    def whoami(self) -> dict[str, Any]:
        return self.call("GET", "/v0/meta/whoami")

    def base_name(self) -> str:
        offset = ""
        for _ in range(20):
            got = self.call("GET", "/v0/meta/bases", params={"offset": offset} if offset else None)
            for b in got.get("bases") or []:
                if isinstance(b, dict) and b.get("id") == self.base:
                    return str(b.get("name") or "")[:100]
            offset = str(got.get("offset") or "")
            if not offset:
                break
        return ""

    def tables(self) -> list[dict[str, Any]]:
        got = self.call("GET", f"/v0/meta/bases/{self.base}/tables")
        return [t for t in got.get("tables") or [] if isinstance(t, dict)]

    def make_table(self, name: str, fields: list[dict[str, Any]]) -> str:
        body = {"name": name, "description": ABOUT[name], "fields": fields}
        return str(self.call("POST", f"/v0/meta/bases/{self.base}/tables", json=body)["id"])

    def make_field(self, table: str, field: dict[str, Any]) -> None:
        self.call("POST", f"/v0/meta/bases/{self.base}/tables/{table}/fields", json=field)

    # records
    def records(self, table: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        offset = ""
        for _ in range(1000):  # 100 000 rows at most
            params: dict[str, Any] = {"pageSize": 100}
            if offset:
                params["offset"] = offset
            got = self.call("GET", f"/v0/{self.base}/{table}", params=params)
            out += [r for r in got.get("records") or [] if isinstance(r, dict) and r.get("id")]
            offset = str(got.get("offset") or "")
            if not offset:
                break
        return out

    def create(self, table: str, rows: list[dict[str, Any]]) -> None:
        for i in range(0, len(rows), BATCH):
            body = {"records": [{"fields": f} for f in rows[i : i + BATCH]], "typecast": True}
            self.call("POST", f"/v0/{self.base}/{table}", json=body)

    def update(self, table: str, rows: list[tuple[str, dict[str, Any]]]) -> None:
        for i in range(0, len(rows), BATCH):
            body = {
                "records": [{"id": rid, "fields": f} for rid, f in rows[i : i + BATCH]],
                "typecast": True,
            }
            self.call("PATCH", f"/v0/{self.base}/{table}", json=body)

    def delete(self, table: str, ids: list[str]) -> None:
        for i in range(0, len(ids), BATCH):
            params = [("records[]", rid) for rid in ids[i : i + BATCH]]
            self.call("DELETE", f"/v0/{self.base}/{table}", params=params)


def ensure_tables(client: Client, names: tuple[str, ...] = EVENT_TABLES) -> dict[str, str]:
    """The tables NAMES, made if missing, with any field they miss: {table name: id}."""
    have = {str(t.get("name")): t for t in client.tables()}
    out: dict[str, str] = {}
    for name in names:
        fields = FIELDS[name]
        t = have.get(name)
        if t is None:
            out[name] = client.make_table(name, fields)
            continue
        out[name] = str(t["id"])
        named = {str(f.get("name", "")).casefold() for f in t.get("fields") or []}
        for f in fields:
            if f["name"].casefold() not in named:
                client.make_field(out[name], f)
    return out


def base_of(text: str) -> str:
    """The base's id from what was typed: the id itself or the base's address."""
    m = BASE_RE.search(str(text or "").strip())
    return m.group(1) if m else ""


# ── what the belfry keeps: the token apart, the rest in a small SQLite file ─────────────────
_secrets_lock = threading.Lock()


def _secrets_path(svc: Services) -> Path:
    return Path(svc.settings.register_path).with_name(SECRETS_FILE)


def _read_secrets(svc: Services) -> dict[str, str]:
    try:
        data = json.loads(_secrets_path(svc).read_text())
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items() if v} if isinstance(data, dict) else {}


def token_of(svc: Services, owner: str) -> str:
    return _read_secrets(svc).get(owner, "")


def set_token(svc: Services, owner: str, token: str | None) -> None:
    """Write (or with None remove) a member's token, atomically, mode 600."""
    path = _secrets_path(svc)
    with _secrets_lock:
        data = _read_secrets(svc)
        if token:
            data[owner] = token
        else:
            data.pop(owner, None)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{SECRETS_FILE}.{secrets.token_hex(4)}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)


class Store:
    def __init__(self, path: str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS conns (
                owner TEXT PRIMARY KEY, base TEXT NOT NULL, base_name TEXT NOT NULL DEFAULT '',
                events TEXT NOT NULL DEFAULT '[]', results TEXT NOT NULL DEFAULT '{}',
                refused INTEGER NOT NULL DEFAULT 0, round_at INTEGER NOT NULL DEFAULT 0,
                made INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS written (
                owner TEXT NOT NULL, bid TEXT NOT NULL, status TEXT NOT NULL,
                PRIMARY KEY (owner, bid));
            """
        )

    def get(self, owner: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM conns WHERE owner = ?", (owner,)).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["events"] = [d for d in json.loads(out["events"] or "[]") if isinstance(d, str)]
        out["results"] = json.loads(out["results"] or "{}")
        return out

    def owners(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT owner FROM conns ORDER BY made")]

    def connect(self, owner: str, base: str, base_name: str) -> None:
        """A (new) token saved: the connection works again; another base starts afresh."""
        with self._lock:
            old = self.get(owner)
            if old is not None and old["base"] == base:
                self._db.execute(
                    "UPDATE conns SET refused = 0, base_name = ? WHERE owner = ?",
                    (base_name, owner),
                )
                return
            self._db.execute("DELETE FROM written WHERE owner = ?", (owner,))
            self._db.execute(
                "INSERT OR REPLACE INTO conns (owner, base, base_name, events, results, "
                "refused, round_at, made) VALUES (?, ?, ?, ?, '{}', 0, 0, ?)",
                (
                    owner,
                    base,
                    base_name,
                    json.dumps(old["events"] if old else []),
                    int(time.time()),
                ),
            )

    def drop(self, owner: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM conns WHERE owner = ?", (owner,))
            self._db.execute("DELETE FROM written WHERE owner = ?", (owner,))

    def set_events(self, owner: str, ds: list[str]) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE conns SET events = ? WHERE owner = ?", (json.dumps(sorted(set(ds))), owner)
            )

    def finish(self, owner: str, results: dict[str, Any], refused: bool = False) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE conns SET results = ?, refused = ?, round_at = ? WHERE owner = ?",
                (json.dumps(results), int(refused), int(time.time()), owner),
            )

    def written(self, owner: str) -> dict[str, str]:
        with self._lock:
            rows = self._db.execute("SELECT bid, status FROM written WHERE owner = ?", (owner,))
            return {r[0]: r[1] for r in rows}

    def set_written(self, owner: str, values: dict[str, str | None]) -> None:
        with self._lock:
            for bid, status in values.items():
                if status is None:
                    self._db.execute(
                        "DELETE FROM written WHERE owner = ? AND bid = ?", (owner, bid)
                    )
                else:
                    self._db.execute(
                        "INSERT OR REPLACE INTO written (owner, bid, status) VALUES (?, ?, ?)",
                        (owner, bid, status),
                    )


_stores: dict[str, Store] = {}
_stores_lock = threading.Lock()


def store(svc: Services) -> Store:
    path = str(Path(svc.settings.register_path).with_name(STORE_FILE))
    with _stores_lock:
        if path not in _stores:
            _stores[path] = Store(path)
        return _stores[path]


# ── who may, and which events ──────────────────────────────────────────────────────────────
def available(svc: Services) -> bool:
    from . import features

    return FEATURE in features.enabled(svc)


def own(svc: Services) -> bool:
    from . import invite

    return invite.own(svc)


def kind_of(svc: Services, pubkey: str) -> str:
    from . import whois

    return whois.kinds(svc).get(pubkey, "")


def key_of_partner(svc: Services, partner: int) -> str:
    """A console session's member key: their active pass that is no guest's or agent's."""
    rows = svc.odoo.search_read(
        "belfry.pass",
        [["partner_id", "=", int(partner)], ["state", "=", "active"]],
        ["keycast_pubkey", "tier"],
    )
    for r in rows:
        if r.get("keycast_pubkey") and r.get("tier") not in ("guest", "agent"):
            return str(r["keycast_pubkey"])
    return ""


def hosted(svc: Services, owner: str) -> list[Any]:
    """The events OWNER hosts (creator or co-host, events.Event.hosts), newest start first."""
    from . import events

    found = [ev for ev in events._recent(svc) if owner in ev.hosts]
    return sorted(found, key=lambda ev: events._unix(ev.start) or 0, reverse=True)


# ── the rows of one event ──────────────────────────────────────────────────────────────────
def _iso(ts: int | None) -> str:
    if not ts:
        return ""
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _link(v: Any) -> str:
    v = str(v or "").strip()
    return v if v.startswith("https://") and len(v) <= URL_MAX and " " not in v else ""


def _profiles(svc: Services, keys: list[str]) -> dict[str, dict[str, str]]:
    """Each key's profile (its newest kind 0): username (name@domain from its NIP-05, when it is
    one of this belfry's addresses), about, website, picture. Raises when the relay does not
    answer."""
    from . import events

    if not keys:
        return {}
    domain = (svc.settings.nip05_domain or "").lower()
    newest: dict[str, tuple[int, dict[str, Any]]] = {}
    for e in events.community(svc, [{"kinds": [0], "authors": keys}]):
        try:
            data = json.loads(e.get("content") or "{}")
        except ValueError:
            continue
        if isinstance(data, dict) and e["created_at"] >= newest.get(e["pubkey"], (0, {}))[0]:
            newest[e["pubkey"]] = (e["created_at"], data)
    out = {}
    for key, (_at, data) in newest.items():
        nip05 = str(data.get("nip05") or "").strip().lower()
        out[key] = {
            "username": nip05 if domain and nip05.endswith("@" + domain) else "",
            "about": str(data.get("about") or "").strip()[:ABOUT_MAX],
            "website": _link(data.get("website")),
            "picture": _link(data.get("picture")),
        }
    return out


def _usernames(svc: Services, keys: list[str]) -> dict[str, str]:
    """name@domain of each key that has one."""
    try:
        found = _profiles(svc, keys)
    except Exception:  # noqa: BLE001 — a username is a nicety
        return {}
    return {k: p["username"] for k, p in found.items() if p["username"]}


def is_steward(svc: Services, owner: str) -> bool:
    """OWNER is an admin of the belfry: who may send the members list (asked each round)."""
    from . import apps

    return bool(owner) and owner in apps.admin_pubkeys(svc)


def member_rows(svc: Services) -> dict[str, dict[str, Any]]:
    """The belfry's members as rows, {Belfry id: fields}: who the console's Members page lists
    to a steward, without the guests, the agents and the testers. Raises when the profiles
    cannot be read (the rows then stay as they are)."""
    from . import console, roles

    key_of = {r["partner"]: r["key"] for r in roles.member_rows(svc)}
    role_of = roles.members(svc)
    label = {r["id"]: r["label"] for r in roles.listing(svc)[0]}
    people = [
        m
        for m in console.members(svc)
        if m["tier"] not in ("guest", "agent") and not m.get("tester")
    ]
    profiles = _profiles(
        svc, sorted({key_of[m["partner"]] for m in people if m["partner"] in key_of})
    )
    # an address that is not proven yet is never sent: the register keeps it apart, in
    # ``belfry_pending_email`` (sales.py), and a contact that has one waiting sends none
    waiting = (
        {
            r["id"]
            for r in svc.odoo.read(
                "res.partner", [m["partner"] for m in people], ["belfry_pending_email"]
            )
            if r.get("belfry_pending_email")
        }
        if people
        else set()
    )
    out: dict[str, dict[str, Any]] = {}
    for m in people:
        key = key_of.get(m["partner"], "")
        p = profiles.get(key, {})
        role = roles.ADMIN if m["admin"] else role_of.get(key, roles.MEMBER)
        out[f"{MEMBERS_D}:{m['partner']}"] = {
            "Name": m["name"],
            "Email": "" if m["partner"] in waiting else m["email"],
            "Username": p.get("username", ""),
            "Role": label.get(role, label[roles.MEMBER]),
            "Member number": str(m["number"] or ""),
            "Member since": m["since"],
            "About": p.get("about", ""),
            "Website": p.get("website", ""),
            "Picture": p.get("picture", ""),
        }
    return out


def _removed(svc: Services, keys: list[str]) -> set[str]:
    """Keys of people removed from the belfry: they have passes and none is active or pending
    any more. (Someone with no pass at all, an outside Nostr key that applied, stays.)"""
    if not keys:
        return set()
    rows = svc.odoo.search_read(
        "belfry.pass", [["keycast_pubkey", "in", keys]], ["keycast_pubkey", "state"]
    )
    seen: set[str] = set()
    live: set[str] = set()
    for r in rows:
        k = r.get("keycast_pubkey")
        if not k:
            continue
        seen.add(k)
        if r.get("state") in ("active", "pending"):
            live.add(k)
    return seen - live


def decided_by(svc: Services, e: dict[str, Any] | None, names: dict[str, str]) -> str:
    """Who decided, in words: "<Name>", "<Name> via Airtable"; "" when nobody did (an open
    ticket taken). The groups key's 9000 / 9001 names the host in ``by``."""
    from . import checkin, events

    if not e:
        return ""
    gk = checkin.groups_pubkey(svc)
    who = e.get("pubkey", "")
    by = events.tag(e, "by") or ""
    if who == gk:
        if not re.fullmatch(r"[0-9a-f]{64}", by):
            return ""
        who = by
    name = names.get(who) or "A host"
    return f"{name} via Airtable" if events.tag(e, "via") == "airtable" else name


class EventRows:
    """An event as rows: {Belfry id: fields} for each table, and what a decision needs."""

    def __init__(self, svc: Services, ev: Any) -> None:
        from . import checkin, events

        self.ev = ev
        ppl = events.people(svc, ev)
        tks = events.tickets(svc, ev)
        by_d = {t.d: t for t in tks}
        have = checkin.holders(ev, ppl, tks)
        found = events.groups(svc, [{"kinds": [9000, 9001, 9021], "#h": [ev.group]}])
        applied: dict[str, dict[str, Any]] = {}
        decision: dict[str, dict[str, Any]] = {}
        for e in sorted(found, key=lambda e: e["created_at"]):
            if events.tag(e, "h") != ev.group:
                continue
            p = events.tag(e, "p") or ""
            if e.get("kind") == 9021:
                applied[e["pubkey"]] = e
            elif (e.get("kind") == 9000 and events.tag(e, "ticket")) or e.get("kind") == 9001:
                if p:
                    decision[p] = e
        # applications recorded at the belfry (docs/event-applications.md): no 9021 in the
        # group; the record says who waits, who may pay (approved), who was declined or withdrew
        records: dict[str, dict[str, Any]] = {}
        if events.threads_here(svc):
            from . import eventapps

            records = {r["pubkey"]: r for r in eventapps.of_event(svc, ev.d)}
        closed = {k for k, r in records.items() if r["state"] in ("declined", "withdrawn")}
        keys = sorted(set(have) | set(ppl.applications) | set(ppl.declined) | set(records))
        gone = _removed(svc, keys) - ppl.declined - closed
        keys = [k for k in keys if k not in gone]
        named = events.names(
            svc,
            keys
            + [by for e in decision.values() if (by := events.tag(e, "by"))]
            + [e["pubkey"] for e in decision.values()]
            + [by for r in records.values() if (by := r.get("decided_by"))],
        )
        from .community import UNKNOWN

        names = {k: v for k, v in named.items() if v and v != UNKNOWN}
        usernames = _usernames(svc, keys)
        self.status: dict[str, str] = {}  # Belfry id → status
        self.key: dict[str, str] = {}  # Belfry id → pubkey
        self.ticket: dict[str, str] = {}  # Belfry id → the ticket an approval gives
        self.rsvp_only: set[str] = set()  # Going by their own RSVP alone (no 9000 to undo)
        self.withdrawn: set[str] = set()  # they withdrew: not a host's to approve
        self.apps: dict[str, dict[str, Any]] = {}
        self.answers: dict[str, dict[str, Any]] = {}
        for k in keys:
            bid = f"{ev.d}:{k}"
            app = applied.get(k)
            asked = (events.tag(app, "ticket") or "") if app else ""
            rec = records.get(k)
            at = _iso(app["created_at"]) if app else ""
            who_decided = decided_by(svc, decision.get(k), names)
            if k in have:
                t = by_d.get(have[k])
                status = "Approved" if t is not None and t.asks else "Going"
                ticket_d = have[k]
                if k not in ppl.holders:
                    self.rsvp_only.add(bid)
            elif rec is not None:
                # a record wins over an old join request, as in events.decide
                if rec["state"] == "pending":
                    status = "Waitlist" if rec["waitlist"] else "Pending"
                elif rec["state"] == "approved":
                    status = "Approved"  # may pay; in the event once paid
                else:
                    status = "Declined"
                    if rec["state"] == "withdrawn":
                        self.withdrawn.add(bid)
                ticket_d = rec["ticket"]
                who_decided = ""
                if rec["state"] in ("approved", "declined") and rec.get("decided_by"):
                    who_decided = names.get(rec["decided_by"]) or "A host"
                    if rec.get("decided_via") == FEATURE:
                        who_decided += " via Airtable"
            elif k in ppl.applications:
                status = "Waitlist" if events.has(ppl.applications[k], "waitlist") else "Pending"
                ticket_d = asked
            else:
                status = "Declined"
                ticket_d = asked
            if rec is not None:
                at = _iso(rec["created"])
            t = by_d.get(ticket_d)
            name = names.get(k) or "Someone"
            answer = (app.get("content") or "")[:ANSWER_MAX] if app else ""
            self.status[bid] = status
            self.key[bid] = k
            self.ticket[bid] = ticket_d
            self.apps[bid] = {
                "Name": name,
                "Event": ev.title,
                "Username": usernames.get(k, ""),
                "Ticket": t.title if t else "",
                "Applied at": at,
                "Decided by": who_decided,
                "Answer": answer,
            }
            if app and answer.strip():
                q = by_d.get(asked)
                qid = asked.rpartition(":")[2] or "ticket"
                self.answers[f"{ev.d}:{k}:{qid}"] = {
                    "Name": name,
                    "Event": ev.title,
                    "Question": (q.prompt if q and q.prompt else "Why do you want to come?"),
                    "Answer": answer,
                    "At": _iso(app["created_at"]),
                }


# ── a status changed in Airtable: the host decides ─────────────────────────────────────────
def _decide(svc: Services, owner: str, rows: EventRows, bid: str, wanted: str) -> str:
    """Make the decision WANTED (a status chosen in Airtable) as the owner: a NOTE key."""
    from . import events
    from .holder_invites import ApiError

    now = rows.status[bid]
    if wanted == "Approved" and now in ("Pending", "Waitlist", "Declined"):
        if bid in rows.withdrawn:
            return "not_allowed"  # they withdrew: theirs to apply again
        action = "approve"
    elif wanted == "Declined" and now in ("Pending", "Waitlist", "Approved", "Going"):
        if bid in rows.rsvp_only:
            return "not_allowed"  # their own RSVP: nothing a host takes back
        action = "decline"
    else:
        return "not_allowed"
    ev = events.load(svc, rows.ev.d)  # the owner must host it at this very moment
    if ev is None or owner not in ev.hosts:
        return "not_host"
    data = {"pubkey": rows.key[bid], "action": action}
    if action == "approve" and rows.ticket[bid]:
        data["ticket"] = rows.ticket[bid]
    try:
        out = events.decide(svc, ev, owner, data, via=FEATURE)
    except ApiError as exc:
        return "no_ticket" if exc.error == "no_ticket" else "failed"
    if not (out.get("approved") or out.get("declined") or out.get("already")):
        return "failed"
    log.info("airtable: %s %s on %s (via airtable)", action, "done", ev.d)
    return "approved" if action == "approve" else "declined"


# ── one round for one connection ───────────────────────────────────────────────────────────
_owner_locks: dict[str, threading.Lock] = {}
_locks_lock = threading.Lock()


def _owner_lock(owner: str) -> threading.Lock:
    with _locks_lock:
        return _owner_locks.setdefault(owner, threading.Lock())


def _cell(v: Any) -> str:
    return "" if v is None else str(v)


def _same_time(a: str, b: str) -> bool:
    """Airtable may write a time back with or without its milliseconds."""
    return a.replace(".000Z", "Z") == b.replace(".000Z", "Z")


def _diff(table: str, have: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for f in OWN[table]:
        a, b = _cell(have.get(f)), _cell(want.get(f))
        if f in ("Applied at", "At"):
            if not _same_time(a, b):
                out[f] = b or None
        elif a != b:
            out[f] = b
    return out


def sync(svc: Services, owner: str) -> dict[str, Any]:
    """One round for OWNER's connection: {"busy": True} when one is already running."""
    lock = _owner_lock(owner)
    if not lock.acquire(blocking=False):
        return {"busy": True}
    try:
        return _sync(svc, owner)
    finally:
        lock.release()


def _sync(svc: Services, owner: str) -> dict[str, Any]:
    from . import events

    st = store(svc)
    conn = st.get(owner)
    token = token_of(svc, owner)
    if conn is None or conn["refused"] or not token:
        return {"ran": False}
    results: dict[str, Any] = {}
    now = int(time.time())
    if kind_of(svc, owner) != "member":
        return {"ran": False}
    client = Client(token, conn["base"])
    try:
        written = st.written(owner)
        # the members' table: when the list is on, or was and its rows are still to remove
        names = EVENT_TABLES + (
            (MEMBERS,)
            if MEMBERS_D in conn["events"] or any(b.startswith(MEMBERS_D + ":") for b in written)
            else ()
        )
        tables = ensure_tables(client, names)
        recs = {name: client.records(tid) for name, tid in tables.items()}
        by_bid: dict[str, dict[str, list[dict[str, Any]]]] = {n: {} for n in FIELDS}
        for name, rows in recs.items():
            for r in rows:
                bid = _cell((r.get("fields") or {}).get("Belfry id")).strip()
                if bid:
                    by_bid[name].setdefault(bid, []).append(r)
        want: dict[str, dict[str, dict[str, Any]]] = {n: {} for n in FIELDS}
        status: dict[str, str] = {}
        notes: dict[str, str] = {}
        keep: set[str] = set()  # events whose rows stay as they are this round
        mine: set[str] = set()  # events read and in step: any other row of theirs goes
        for d in conn["events"]:
            if d == MEMBERS_D:
                if not is_steward(svc, owner):
                    results[d] = {"at": now, "key": "not_steward"}
                    continue
                try:
                    want[MEMBERS] = member_rows(svc)
                except Exception as exc:  # noqa: BLE001 — the rows stay as they are
                    log.warning("airtable: the members were not read: %s", type(exc).__name__)
                    results[d] = {"at": now, "key": "members_unreadable"}
                    keep.add(d)
                    continue
                results[d] = {"at": now, "key": "ok", "people": len(want[MEMBERS])}
                mine.add(d)
                continue
            ev = events.load(svc, d)
            if ev is None:
                results[d] = {"at": now, "key": "unreadable"}
                keep.add(d)
                continue
            if owner not in ev.hosts:
                results[d] = {"at": now, "key": "not_host"}
                continue
            rows = EventRows(svc, ev)
            decided = False
            for bid, b in rows.status.items():
                rec = (by_bid[APPS].get(bid) or [None])[0]
                if rec is None:
                    continue
                a = _cell((rec.get("fields") or {}).get("Status"))
                w = written.get(bid)
                if a == b or w is None or a == w:
                    continue  # in step, or the belfry's own change to write
                note = _decide(svc, owner, rows, bid, a)
                notes[bid] = NOTE[note]
                decided = decided or note in ("approved", "declined")
            if decided:
                rows = EventRows(svc, ev)  # as the decisions left it
            want[APPS].update(rows.apps)
            want[ANSWERS].update(rows.answers)
            status.update(rows.status)
            results[d] = {"at": now, "key": "ok", "people": len(rows.apps)}
            mine.add(d)
        stamp = _iso(now)
        new_written: dict[str, str | None] = {}
        for name in names:
            make: list[dict[str, Any]] = []
            change: list[tuple[str, dict[str, Any]]] = []
            drop: list[str] = []
            for bid, fields in want[name].items():
                found = by_bid[name].get(bid) or []
                drop += [r["id"] for r in found[1:]]  # a copied row: one per key
                rec = found[0] if found else None
                if rec is None:
                    row = {k: v for k, v in fields.items() if v} | {"Belfry id": bid}
                    if name == APPS:
                        row |= {"Status": status[bid], "Updated at": stamp}
                        if bid in notes:
                            row["Sync note"] = notes[bid]
                        new_written[bid] = status[bid]
                    else:
                        new_written[bid] = WROTE
                    make.append(row)
                    continue
                have = rec.get("fields") or {}
                diff = _diff(name, have, fields)
                if name == APPS:
                    if _cell(have.get("Status")) != status[bid]:
                        diff["Status"] = status[bid]
                        diff.setdefault("Sync note", notes.get(bid, ""))
                    if bid in notes:
                        diff["Sync note"] = notes[bid]
                    if diff:
                        diff["Updated at"] = stamp
                    if written.get(bid) != status[bid]:
                        new_written[bid] = status[bid]
                elif bid not in written:
                    new_written[bid] = WROTE
                if diff:
                    change.append((rec["id"], diff))
            # rows that go: another row of an event in step here (a person no longer listed,
            # removed from the belfry), or one this connection wrote whose event it no longer
            # keeps (switched off, no longer hosted). A row another host's connection wrote
            # into the same base, of an event this one does not keep, is left to them.
            for bid, found in by_bid[name].items():
                d = bid.split(":", 1)[0]
                if bid in want[name] or d in keep or (d not in mine and bid not in written):
                    continue
                drop += [r["id"] for r in found]
                new_written[bid] = None
            client.create(tables[name], make)
            client.update(tables[name], change)
            client.delete(tables[name], drop)
        for bid in written:  # rows deleted in Airtable by hand, of events no longer kept
            d = bid.split(":", 1)[0]
            if d not in keep and not any(bid in want[n] or bid in by_bid[n] for n in want):
                new_written[bid] = None
        st.set_written(owner, new_written)
        st.finish(owner, results)
        return {"ran": True, "results": results}
    except Refused:
        log.info("airtable: the token of a connection was refused; stopped")
        st.finish(owner, {**conn["results"], **results}, refused=True)
        return {"ran": True, "refused": True}
    except (AirtableError, httpx.HTTPError) as exc:
        log.warning(
            "airtable: a round failed: %s",
            type(exc).__name__ if isinstance(exc, httpx.HTTPError) else exc,
        )
        failed = {d: {"at": now, "key": "failed"} for d in conn["events"]}
        st.finish(owner, {**failed, **{d: r for d, r in results.items() if r["key"] != "ok"}})
        return {"ran": True, "failed": True}
    finally:
        client.close()


def round_all(svc: Services) -> int:
    """Every connection with a switch on, one at a time. The number that ran."""
    if not own(svc) or not available(svc):
        return 0
    st = store(svc)
    n = 0
    for owner in st.owners():
        conn = st.get(owner)
        if conn is None or conn["refused"] or not conn["events"]:
            continue
        try:
            if sync(svc, owner).get("ran"):
                n += 1
        except Exception as exc:  # noqa: BLE001 — the next connection still runs
            log.warning("airtable: a round failed: %s", type(exc).__name__)
    return n


@contextlib.asynccontextmanager
async def running(app: FastAPI):
    async def loop() -> None:
        while True:
            await asyncio.sleep(ROUND_SECONDS)
            try:
                await run_in_threadpool(round_all, app.state.services)
            except Exception as exc:  # noqa: BLE001 — the next round tries again
                log.warning("airtable: round failed: %s", type(exc).__name__)

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


# ── what a member does: the API and the page share these ───────────────────────────────────
def _err(status: int, code: str, message: str) -> Exception:
    from .holder_invites import ApiError

    return ApiError(status, code, message)


def check(svc: Services, owner: str) -> None:
    """404 when the belfry has no Airtable app; 409 on Odoo; 403 for anyone but a member."""
    if not available(svc):
        raise _err(404, "not_found", "Not found.")
    if not own(svc):
        raise _err(409, "unsupported", "Airtable needs the belfry's own register.")
    kind = kind_of(svc, owner)
    if kind == "guest":
        raise _err(403, "guest", "Airtable is for members.")
    if kind == "agent":
        raise _err(403, "agent", "Airtable is for members, not agents.")
    if kind != "member":
        raise _err(403, "not_member", "Airtable is for members.")


def state(svc: Services, owner: str) -> tuple[str, str]:
    """(text, kind) of OWNER's own connection, for the Plugins list: fixed words."""
    conn = store(svc).get(owner) if owner and own(svc) else None
    if conn is None:
        return "Not connected", ""
    if conn["refused"]:
        return "Needs attention", "warn"
    return "Connected", "ok"


def status(svc: Services, owner: str, evs: list[Any] | None = None) -> dict[str, Any]:
    from . import events

    conn = store(svc).get(owner)
    token = token_of(svc, owner)
    evs = hosted(svc, owner) if evs is None else evs
    on = set(conn["events"]) if conn else set()
    results = conn["results"] if conn else {}
    out_events = []

    def last(d: str) -> dict[str, Any] | None:
        r = results.get(d) or {}
        if not r:
            return None
        return {
            "at": r.get("at"),
            "ok": r.get("key") == "ok",
            "text": RESULT.get(r.get("key", ""), ""),
            "people": r.get("people"),
        }

    for ev in evs:
        out_events.append(
            {
                "d": ev.d,
                "title": ev.title,
                "start": events._iso(ev.start),
                "on": ev.d in on,
                "last": last(ev.d),
            }
        )
    return {
        "available": True,
        "connected": conn is not None,
        "base": {"id": conn["base"], "name": conn["base_name"]} if conn else None,
        "token": {"saved": True, "last4": token[-4:] if len(token) >= 12 else ""}
        if conn and token
        else None,
        "refused": bool(conn and conn["refused"]),
        "round_at": (conn["round_at"] or None) if conn else None,
        # the members list: a steward's to turn on (``event`` with d ``@members``)
        "members": {
            "allowed": is_steward(svc, owner),
            "on": MEMBERS_D in on,
            "last": last(MEMBERS_D),
        },
        "events": out_events,
    }


def connect(svc: Services, owner: str, token: str, base_text: str) -> dict[str, Any]:
    token = str(token or "").strip()
    base = base_of(base_text)
    if not TOKEN_RE.match(token) or not base:
        raise _err(422, "invalid", "Send the token and the base (its id app… or its address).")
    if not hosted(svc, owner) and not is_steward(svc, owner):
        raise _err(409, "no_events", "Connect Airtable once you host an event.")
    client = Client(token, base)
    try:
        client.whoami()
        name = client.base_name()
        ensure_tables(client)
    except Refused as exc:
        raise _err(
            422,
            "token_refused",
            "Airtable refused the token or the base: check the "
            "token's scopes and that the base is added to it.",
        ) from exc
    except AirtableError as exc:
        if exc.status == 404:
            raise _err(422, "base_not_found", "Airtable has no such base for this token.") from exc
        raise _err(503, "airtable_unavailable", "Airtable did not answer well. Try again.") from exc
    except httpx.HTTPError as exc:
        raise _err(503, "airtable_unavailable", "Airtable did not answer. Try again.") from exc
    finally:
        client.close()
    set_token(svc, owner, token)
    store(svc).connect(owner, base, name)
    log.info("airtable: a member connected a base")
    return status(svc, owner)


def disconnect(svc: Services, owner: str) -> dict[str, Any]:
    if store(svc).get(owner) is None:
        raise _err(409, "not_connected", "No Airtable base is connected.")
    with _owner_lock(owner):
        set_token(svc, owner, None)
        store(svc).drop(owner)
    log.info("airtable: a member disconnected their base")
    return status(svc, owner)


def switch(svc: Services, owner: str, d: str, on: bool) -> dict[str, Any]:
    st = store(svc)
    conn = st.get(owner)
    if conn is None:
        raise _err(409, "not_connected", "Connect an Airtable base first.")
    evs = hosted(svc, owner)
    if d == MEMBERS_D:
        if on and not is_steward(svc, owner):
            raise _err(403, "not_steward", "Only stewards send the members list.")
    elif d not in {ev.d for ev in evs}:
        raise _err(404, "unknown_event", "That is not an event you host.")
    ds = set(conn["events"])
    (ds.add if on else ds.discard)(d)
    st.set_events(owner, sorted(ds))
    return status(svc, owner, evs)


def sync_now(svc: Services, owner: str) -> dict[str, Any]:
    conn = store(svc).get(owner)
    if conn is None:
        raise _err(409, "not_connected", "Connect an Airtable base first.")
    if conn["refused"]:
        raise _err(409, "token_refused", "Airtable refused the token. Save a token again.")
    if sync(svc, owner).get("busy"):
        raise _err(409, "busy", "A round is running. Try again in a moment.")
    return status(svc, owner)


def api(svc: Services, caller: str, data: dict[str, Any]) -> dict[str, Any]:
    check(svc, caller)
    action = str(data.get("action") or "status")
    if action == "status":
        return status(svc, caller)
    if action == "connect":
        return connect(svc, caller, str(data.get("token") or ""), str(data.get("base") or ""))
    if action == "disconnect":
        return disconnect(svc, caller)
    if action == "event":
        on = data.get("on")
        if not isinstance(on, bool):
            raise _err(422, "invalid", 'Send {"action": "event", "d", "on": true | false}.')
        return switch(svc, caller, str(data.get("d") or ""), on)
    if action == "sync":
        return sync_now(svc, caller)
    raise _err(422, "invalid", "Unknown action.")


def register(app: FastAPI) -> None:
    from .holder_invites import ApiError, authenticate

    @app.post(PATH)
    async def airtable_api(request: Request) -> JSONResponse:
        s = request.app.state.services
        if not await run_in_threadpool(available, s):
            raise ApiError(404, "not_found", "Not found.")
        body = await request.body()
        caller = authenticate(
            s, request.app.state.api_seen, request.headers.get("authorization"), "POST", PATH, body
        )
        try:
            data: Any = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")
        out = await run_in_threadpool(api, s, caller, data)
        return JSONResponse(out, headers={"Cache-Control": "no-store"})


__all__ = ["register", "running", "round_all", "sync", "api", "ensure_tables", "Client"]
