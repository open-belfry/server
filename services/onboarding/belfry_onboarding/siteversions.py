"""The website's versions (Xavier, 2026-12-23: "a better overview of current version and previous
versions of the website"): what each one changed, an address of its own, and going back to one.
The page is websitepage.py; docs/website-versions.md, SRV-143.

Every publish leaves a snapshot (NIP-5A kind 5128) under the belfry's key: the whole list of files
(path → sha256). A version is one of those:

- what it changed is its list compared with the version before it;
- ``<code>.preview.<domain>`` shows exactly those files: the code comes from the snapshot's id, so
  no register is written and an address never moves to another version;
- going back publishes that list again, as a new version (``homepage.publish`` with only ``keep``,
  which refuses when a file is no longer on the file server). The history only grows, so going back
  can itself be undone.

A snapshot has no place for who published it, its one-line summary and its pictures, so those are
kept in the register (``record``); for a version from before that, they are read from the
snapshot's own words and from the "Website updated" message in #website (``details``).
"""

from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import community, homepage, sitediff, website
from .blossom import event_id, verify_signature
from .core import Services

log = logging.getLogger(__name__)

SNAPSHOT_KIND = 5128
PAGE = 10  # versions shown at first; "Show more" adds as many
MOST = 500  # the most the page ever lists
CHUNK = 100  # snapshots asked for at a time (each may list hundreds of files)


def on(settings: Any) -> bool:
    return bool(getattr(settings, "website_versions", False))


@dataclass
class Version:
    id: str
    at: int
    note: str
    paths: dict[str, str]
    change: website.Change | None  # against the version before it; None: not known
    current: bool = False
    servers: list[str] = field(default_factory=list)

    @property
    def code(self) -> str:
        return code_of(self.id)

    @property
    def changed_paths(self) -> list[str]:
        c = self.change
        return sorted([*c.added, *c.changed, *c.removed]) if c else []


def code_of(snapshot_id: str) -> str:
    """Eight base32 characters of the snapshot's id, the form of every preview code."""
    return base64.b32encode(bytes.fromhex(snapshot_id)[:5]).decode().lower()


def _valid(e: dict[str, Any], belfry: str, kind: int = SNAPSHOT_KIND) -> bool:
    return (
        e.get("kind") == kind
        and e.get("pubkey") == belfry
        and event_id(e) == e.get("id")
        and verify_signature(e)
    )


def _version(e: dict[str, Any], change: website.Change | None) -> Version:
    return Version(
        e["id"],
        e["created_at"],
        (e.get("content") or "").strip(),
        homepage.manifest_paths(e),
        change,
        servers=[t[1] for t in e["tags"] if len(t) > 1 and t[0] == "server"],
    )


def build(
    snapshots: list[dict[str, Any]], root: dict[str, Any] | None, complete: bool = True
) -> list[Version]:
    """The versions, newest first. The current one is the newest whose files are the live site's
    (ROOT, the kind 15128); none when the live site was published some other way. COMPLETE False:
    older ones exist, so the last one's change isn't known either."""
    old = sorted({e["id"]: e for e in snapshots}.values(), key=lambda e: (e["created_at"], e["id"]))
    out: list[Version] = []
    before: dict[str, str] | None = {} if complete else None
    for e in old:
        v = _version(e, None)
        v.change = website.diff(before, v.paths, None) if before is not None else None
        out.append(v)
        before = v.paths
    out.reverse()
    if root is not None:
        live = homepage.manifest_paths(root)
        now = next((v for v in out if v.paths == live), None)
        if now is not None:
            now.current = True
    return out


# ── reading them ────────────────────────────────────────────────────────────────────────────
def _snapshots(
    svc: Services, belfry: str, most: int, since: int | None = None
) -> list[dict[str, Any]]:
    """The newest MOST snapshots by the belfry's own key, their signature checked."""
    found: dict[str, dict[str, Any]] = {}
    until: int | None = None
    while len(found) < most:
        flt: dict[str, Any] = {
            "kinds": [SNAPSHOT_KIND],
            "authors": [belfry],
            "limit": min(CHUNK, most - len(found) + 1),
        }
        if until is not None:
            flt["until"] = until
        if since is not None:
            flt["since"] = since
        got = community.query(svc, [flt])
        fresh = [e for e in got if e.get("id") not in found and _valid(e, belfry)]
        if not fresh:
            break
        found |= {e["id"]: e for e in fresh}
        until = min(e["created_at"] for e in fresh)
        if len(got) < flt["limit"]:
            break
    return sorted(found.values(), key=lambda e: (e["created_at"], e["id"]), reverse=True)[:most]


def live_root(svc: Services) -> dict[str, Any] | None:
    """The live site's own event (kind 15128 by the belfry's key), or None."""
    belfry = homepage.belfry_pubkey(svc.settings)
    if not belfry or svc.relay is None:
        return None
    got = community.query(svc, [{"kinds": [homepage.ROOT_KIND], "authors": [belfry], "limit": 1}])
    got = [e for e in got if _valid(e, belfry, homepage.ROOT_KIND)]
    # the relay keeps the newest; of two of one second the lower id (NIP-01)
    return min(got, key=lambda e: (-e["created_at"], e["id"])) if got else None


def versions(svc: Services, most: int = PAGE) -> tuple[list[Version], bool]:
    """(the newest MOST versions, whether older ones exist)."""
    belfry = homepage.belfry_pubkey(svc.settings)
    if not belfry or svc.relay is None:
        return [], False
    snaps = _snapshots(svc, belfry, most + 1)  # one more: what the last one changed
    more = len(snaps) > most
    with _index_lock:  # the addresses the page is about to show answer at once
        held = _index.setdefault(belfry, {"codes": {}, "newest": None, "asked": -1e9})
        held["codes"].update({code_of(e["id"]): e["id"] for e in snaps})
    return build(snaps, live_root(svc), complete=not more)[:most], more


def find(svc: Services, snapshot_id: str) -> Version | None:
    """That version (its ``change`` not worked out), whether it is the live one included."""
    belfry = homepage.belfry_pubkey(svc.settings)
    if not re.fullmatch(r"[0-9a-f]{64}", snapshot_id or "") or not belfry or svc.relay is None:
        return None
    got = community.query(svc, [{"ids": [snapshot_id]}])
    e = next((e for e in got if e.get("id") == snapshot_id and _valid(e, belfry)), None)
    if e is None:
        return None
    root = live_root(svc)
    v = _version(e, None)
    v.current = root is not None and homepage.manifest_paths(root) == v.paths
    return v


def online_at(svc: Services, at: int) -> Version | None:
    """The version that was online at that time (its ``change`` not worked out)."""
    belfry = homepage.belfry_pubkey(svc.settings)
    if at <= 0 or not belfry or svc.relay is None:
        return None
    got = community.query(
        svc, [{"kinds": [SNAPSHOT_KIND], "authors": [belfry], "until": at, "limit": 1}]
    )
    got = [e for e in got if _valid(e, belfry) and e["created_at"] <= at]
    if not got:
        return None
    return _version(max(got, key=lambda e: (e["created_at"], e["id"])), None)


# code → snapshot id. Read whole once, then only what is newer, and not more often than
# INDEX_SECONDS: anybody can ask for the preview of a code that does not exist.
INDEX_SECONDS = 5.0
_index: dict[str, dict[str, Any]] = {}  # the belfry's key → {codes, newest, asked}
_index_lock = threading.Lock()


def by_code(svc: Services, code: str) -> Version | None:
    """The version whose preview address has CODE; None when unknown, or the setting is off."""
    if not on(svc.settings) or not re.fullmatch(website.CODE, code or ""):
        return None
    belfry = homepage.belfry_pubkey(svc.settings)
    if not belfry or svc.relay is None:
        return None
    with _index_lock:
        held = _index.setdefault(belfry, {"codes": {}, "newest": None, "asked": -1e9})
        if code not in held["codes"] and time.monotonic() - held["asked"] > INDEX_SECONDS:
            held["asked"] = time.monotonic()
            try:
                for e in _snapshots(svc, belfry, MOST, held["newest"]):
                    held["codes"][code_of(e["id"])] = e["id"]
                    held["newest"] = max(held["newest"] or 0, e["created_at"])
            except Exception as exc:  # noqa: BLE001 — not known now; asked again later
                log.warning("website versions: not readable: %s", type(exc).__name__)
        found = held["codes"].get(code)
    try:
        return find(svc, found) if found else None
    except Exception as exc:  # noqa: BLE001
        log.warning("website versions: not readable: %s", type(exc).__name__)
        return None


def forget() -> None:
    """Nothing kept in memory (tests)."""
    with _index_lock:
        _index.clear()
    _present.clear()
    _not_before[0] = 0.0
    website._previews.clear()


def url(svc: Services, v: Version) -> str:
    """Where that one version is, in a tab of its own."""
    return f"https://{website.preview_host(svc, v.code)}/"


def words(v: Version) -> str:
    """What it changed, for people: counts, and places from checked path names only."""
    if v.change is None:
        return f"{website._files(len(v.paths))}. The version before it isn't known."
    if v.change.none:
        return "The same files as the version before it."
    return f"{change_words(v.change)} in {website.areas(v.changed_paths)}"


def change_words(c: website.Change) -> str:
    """ "2 files changed, 1 added"."""
    parts = [
        (len(n), w)
        for n, w in ((c.changed, "changed"), (c.added, "added"), (c.removed, "removed"))
        if n
    ]
    if not parts:
        return "Nothing changed"
    first, rest = parts[0], parts[1:]
    return ", ".join([f"{website._files(first[0])} {first[1]}", *[f"{n} {w}" for n, w in rest]])


# ── the files: are they still here ──────────────────────────────────────────────────────────
PRESENT_SECONDS = 600.0
CHECK_SECONDS = 4.0
_present: OrderedDict[str, float] = OrderedDict()  # sha256 → when it was last seen


def missing(svc: Services, shas: set[str]) -> set[str]:
    """Those of SHAS the belfry's own file server says it does not have. A server that does not
    answer, or not in CHECK_SECONDS, says nothing: going back checks every file again."""
    now = time.monotonic()
    ask = [s for s in shas if now - _present.get(s, -1e9) > PRESENT_SECONDS]
    if not ask:
        return set()
    base = homepage.upload_url(svc.settings)
    gone: set[str] = set()
    with httpx.Client(timeout=2.0) as http:

        def head(sha: str) -> None:
            if time.monotonic() - now > CHECK_SECONDS:
                return
            try:
                status = http.head(f"{base}/{sha}").status_code
            except httpx.HTTPError:
                return
            if status == 200:
                _present[sha] = time.monotonic()
            elif status in (404, 410):
                gone.add(sha)

        with ThreadPoolExecutor(8) as pool:
            list(pool.map(head, ask))
    while len(_present) > 20000:
        _present.popitem(last=False)
    return gone


# ── who, why, what it looked like ───────────────────────────────────────────────────────────
PARAM = "belfry.website_versions"
KEEP = 300
_record_lock = threading.Lock()
SOMEBODY = "an admin"


@dataclass
class Details:
    by: str = SOMEBODY
    author: str = ""  # whose version it was, when not the publisher's own
    summary: str = ""
    shots: list[dict[str, str]] = field(default_factory=list)
    shot: str = ""  # a picture the belfry took (siteshots.py); "none": it could not
    seen: sitediff.Seen | None = None  # what a visitor sees differently; None: not known
    asked: bool = False  # …and it was tried: it stays not known
    back: bool = False  # somebody went back to an earlier version


def _kept(svc: Services) -> dict[str, dict[str, Any]]:
    from .webthreads import _param

    try:
        got = json.loads(_param(svc, PARAM) or "{}")
    except (ValueError, TypeError):
        return {}
    if not isinstance(got, dict):
        return {}
    return {k: v for k, v in got.items() if isinstance(v, dict)}


def record(svc: Services, snapshot_id: str | None, **what: Any) -> None:
    """Keep WHAT (by, author, summary, shots, shot) about that version; best effort: the version
    is published either way."""
    from .webthreads import _set_param

    if not snapshot_id:
        return
    try:
        with _record_lock:
            kept = _kept(svc)
            kept[snapshot_id] = {**kept.get(snapshot_id, {}), **what}
            for old in list(kept)[: max(0, len(kept) - KEEP)]:
                del kept[old]
            _set_param(svc, PARAM, json.dumps(kept))
    except Exception as exc:  # noqa: BLE001
        log.warning("website versions: not recorded: %s", type(exc).__name__)


# the words every publish wrote into its snapshot so far → (who, whose version)
_SAID = (
    (re.compile(r"Website updated by (?P<by>.+?), from (?P<of>.+)'s version(?:, only .+)?\."), 1),
    (re.compile(r"Website updated: proposed by (?P<of>.+?), approved by (?P<by>.+)\."), 1),
    (re.compile(r"Website published from the server by (?P<by>.+)\."), 0),
    (re.compile(r"Website rolled back by (?P<by>.+?) to the version of .+\."), 0),
)
_LINE = re.compile(r"\*\*Website (?:updated|rolled back)\*\* by ")
NOTE_SECONDS = 300  # the message in #website follows the snapshot within this


def _said(note: str) -> Details:
    for pattern, whose in _SAID:
        m = pattern.fullmatch(note)
        if m:
            return Details(
                by=m["by"], author=m["of"] if whose else "", back="rolled back" in pattern.pattern
            )
    return Details()


def _notes(svc: Services, since: int, until: int) -> list[dict[str, Any]]:
    """The belfry's own "Website updated" messages in #website of that time."""
    from . import followers

    try:
        got = followers._relay(svc)
        if got is None:
            return []
        relay, sign = got
        key = svc.groups.key.public_key_xonly.format().hex()
        found = relay.query(
            [
                {
                    "kinds": [9],
                    "#h": [website.CHANNEL],
                    "authors": [key],
                    "since": since,
                    "until": until,
                    "limit": 300,
                }
            ],
            sign,
        )
    except Exception as exc:  # noqa: BLE001 — the versions are shown without them
        log.info("website versions: #website not readable: %s", type(exc).__name__)
        return []
    return [
        e for e in found or [] if e.get("pubkey") == key and _LINE.match(e.get("content") or "")
    ]


def details(svc: Services, vs: list[Version]) -> dict[str, Details]:
    """What is known about each of VS: from the register, else from the words of its snapshot and
    its message in #website."""
    kept = _kept(svc)
    out: dict[str, Details] = {}
    older = []
    for v in vs:
        k = kept.get(v.id) or {}
        d = _said(v.note)
        d.shot = str(k.get("shot") or "")
        d.seen = sitediff.from_dict(k.get("seen"))
        d.asked = d.seen is not None or _failed(k) >= TRIES
        if "by" in k:
            d.by = str(k.get("by") or SOMEBODY)
            d.author = str(k.get("author") or "")
            d.summary = str(k.get("summary") or "")
            d.shots = [s for s in k.get("shots") or [] if isinstance(s, dict) and s.get("url")]
        else:
            older.append(v)
        out[v.id] = d
    if older:
        notes = _notes(svc, min(v.at for v in older), max(v.at for v in older) + NOTE_SECONDS)
        for v in older:
            near = [n for n in notes if 0 <= n["created_at"] - v.at <= NOTE_SECONDS]
            if not near:
                continue
            note = min(near, key=lambda n: n["created_at"])
            notes.remove(note)
            d = out[v.id]
            first = (note["content"].splitlines() or [""])[0]
            m = re.match(r"\*\*[^*]+\*\* by " + re.escape(d.by) + r": (.+)", first)
            d.summary = m.group(1)[: website.MAX_SUMMARY] if m else ""
            d.shots = website.screenshots_of(svc, note)
    return out


# ── what a visitor sees differently ─────────────────────────────────────────────────────────
def reader(svc: Services, http: httpx.Client, after: list[str] | None = None) -> sitediff.Get:
    """The files of two versions from the belfry's own file server; those of the second also
    from AFTER (the servers of a version not copied here yet, https:// only)."""
    own = (getattr(svc.settings, "homepage_blossom_url", "") or "http://blossom:3000").rstrip("/")

    def get(side: str, path: str, sha: str) -> bytes | None:
        servers = [own]
        if side == "after":
            servers += [s for s in after or [] if s.startswith("https://")]
        for s in servers:
            body = homepage.fetch(http, f"{s}/{sha}", sha, sitediff.MAX_PAGE)
            if body is not None:
                return body
        return None

    return get


def see(
    svc: Services,
    before: dict[str, str],
    after: dict[str, str],
    servers: list[str] | None = None,
    seconds: float | None = None,
) -> sitediff.Seen | None:
    """``sitediff.compare`` of two lists of files; None when it can't be told."""
    try:
        timeout = httpx.Timeout(10.0, connect=3.0)
        with httpx.Client(timeout=timeout, follow_redirects=False) as http:
            return sitediff.compare(before, after, reader(svc, http, servers), seconds)
    except sitediff.Unknown as exc:
        log.info("website versions: what changed can't be told: %s", exc)
    except Exception as exc:  # noqa: BLE001 — a page no parser takes: the files are listed
        log.warning("website versions: what changed can't be told: %s", type(exc).__name__)
    return None


def told(svc: Services, snapshot_id: str | None) -> str:
    """What the version just published changes for a visitor, worked out and kept; "" when that
    can't be told, or with the setting off. For the "Website updated" message."""
    if not snapshot_id or not on(svc.settings):
        return ""
    try:
        v = next((v for v in versions(svc, 2)[0] if v.id == snapshot_id), None)
        if v is None or v.change is None:
            return ""
        seen = _work_out(svc, v)
        return sitediff.words(seen) if seen else ""
    except Exception as exc:  # noqa: BLE001 — the version is published either way
        log.warning("website versions: not told: %s", type(exc).__name__)
        return ""


def _before(v: Version) -> dict[str, str]:
    """The files of the version before V, from what V changed."""
    c = v.change
    assert c is not None
    out = {p: h for p, h in v.paths.items() if p not in set(c.added)}
    return {**out, **c.old}


# A file server that is away for a moment is no reason to give up: three tries, not at once.
TRIES = 3
AGAIN = 600.0
_not_before = [0.0]


def _failed(kept: dict[str, Any]) -> int:
    seen = kept.get("seen")
    n = seen.get("failed") if isinstance(seen, dict) else 0
    return n if isinstance(n, int) else 0


def _work_out(svc: Services, v: Version) -> sitediff.Seen | None:
    seen = see(svc, _before(v), v.paths)
    if seen:
        record(svc, v.id, seen=seen.as_dict())
    else:
        record(svc, v.id, seen={"failed": _failed(_kept(svc).get(v.id) or {}) + 1})
        _not_before[0] = time.monotonic() + AGAIN
    return seen


_working = threading.Lock()


def want(svc: Services, vs: list[Version], known: dict[str, Details]) -> bool:
    """Work out, behind the answer, what a visitor saw differently in those of VS where that was
    never tried. Once per version; False: nothing to do, or a round is going on."""
    todo = [v for v in vs if v.change and not v.change.none and not known[v.id].asked]
    if not todo or time.monotonic() < _not_before[0]:
        return False
    if not _working.acquire(blocking=False):
        return False

    def work() -> None:
        try:
            for v in todo:
                _work_out(svc, v)
        finally:
            _working.release()

    threading.Thread(target=work, name="website-changes", daemon=True).start()
    return True


# ── going back ──────────────────────────────────────────────────────────────────────────────
GONE = "Some files of this version are gone from the file server, so it can't be brought back."


def can_go_back(svc: Services) -> bool:
    """The website is the belfry's own site: the only one the belfry can publish to."""
    try:
        c = homepage.parse_config(svc.settings)
    except homepage.HomepageError:
        return False
    return c.mode == "nsite" and not c.name and c.pubkey == homepage.belfry_pubkey(svc.settings)


def roll_back(svc: Services, snapshot_id: str, by: str, expect_live: str) -> dict[str, Any]:
    """Publish that version's files again as the website, as a new version. EXPECT_LIVE: the id
    of the live site's event the person was looking at. HomepageError when it can't be done; the
    live site is then untouched. The belfry's tests don't stand in the way: this is the way out
    when something broke (websitepage.py runs them afterwards)."""
    if not can_go_back(svc):
        raise homepage.HomepageError("The website isn't served from the belfry's own site.")
    with website.publishing_sync():
        v = find(svc, snapshot_id)
        if v is None:
            raise homepage.HomepageError("No such version of the website.")
        root = live_root(svc)
        if (root or {}).get("id", "") != expect_live:
            raise homepage.HomepageError(website.LIVE_MOVED)
        if v.current:
            raise homepage.HomepageError("That version is the website now.")
        _present.clear()
        if missing(svc, set(v.paths.values())):
            raise homepage.HomepageError(GONE)
        if root is not None:
            # of two sites of one second a relay keeps the lower id, which could be the old one
            time.sleep(min(2.0, max(0.0, root["created_at"] + 1 - time.time())))
        live = homepage.manifest_paths(root) if root else {}
        change = website.diff(live, v.paths, None)
        when = community.when(v.at)
        out = homepage.publish(
            svc.settings,
            {},
            by=by,
            note=f"Website rolled back by {by} to the version of {when}.",
            keep=v.paths,
        )
    summary = f"back to the version of {when}"
    seen = told(svc, out.get("snapshot"))
    record(svc, out.get("snapshot"), by=by, author="", summary=summary, shots=[])
    text, tags = website.folded(
        f"**Website rolled back** by {by}",
        summary,
        [],
        [
            seen,
            f"{change_words(change)}. {website._files(len(v.paths))}, the whole site.",
            f"Live: https://{website.domain(svc)} · This version: {url(svc, v)}",
        ],
    )
    website.changelog(svc, text, tags=tags)
    return out
