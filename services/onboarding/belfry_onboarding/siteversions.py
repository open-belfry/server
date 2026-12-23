"""The website's versions (Xavier, 2026-12-23: "a better overview of current version and previous
versions of the website"): what each one changed, an address of its own, and going back to one.

Every publish leaves a snapshot (NIP-5A kind 5128) under the belfry's key: the whole list of files
(path → sha256). A version is one of those, nothing else is kept:

- what it changed is its list compared with the version before it;
- ``<code>.preview.<domain>`` shows exactly those files: the code comes from the snapshot's id, so
  no register is written and an address never moves to another version;
- going back publishes that list again, as a new version (``homepage.publish`` with only ``keep``,
  which refuses when a file is no longer on the file server). The history only grows, so going back
  can itself be undone.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

from . import community, homepage, website
from .blossom import event_id, verify_signature
from .core import Services

SNAPSHOT_KIND = 5128
MOST = 100


@dataclass
class Version:
    id: str
    at: int
    note: str
    paths: dict[str, str]
    change: website.Change | None  # against the version before it; None: the oldest one known
    current: bool = False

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


def _valid(e: dict[str, Any], belfry: str) -> bool:
    return (
        e.get("kind") == SNAPSHOT_KIND
        and e.get("pubkey") == belfry
        and event_id(e) == e.get("id")
        and verify_signature(e)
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
        paths = homepage.manifest_paths(e)
        change = website.diff(before, paths, None) if before is not None else None
        out.append(
            Version(e["id"], e["created_at"], (e.get("content") or "").strip(), paths, change)
        )
        before = paths
    out.reverse()
    if root is not None:
        live = homepage.manifest_paths(root)
        now = next((v for v in out if v.paths == live), None)
        if now is not None:
            now.current = True
    return out


def versions(svc: Services) -> list[Version]:
    belfry = homepage.belfry_pubkey(svc.settings)
    if not belfry or svc.relay is None:
        return []
    events = community.query(
        svc,
        [
            {"kinds": [SNAPSHOT_KIND], "authors": [belfry], "limit": MOST},
            {"kinds": [homepage.ROOT_KIND], "authors": [belfry], "limit": 1},
        ],
    )
    snaps = [e for e in events if _valid(e, belfry)]
    roots = [e for e in events if e["kind"] == homepage.ROOT_KIND and e["pubkey"] == belfry]
    root = max(roots, key=lambda e: e["created_at"]) if roots else None
    return build(snaps, root, complete=len(snaps) < MOST)


def find(svc: Services, *, id: str = "", code: str = "") -> Version | None:
    return next(
        (v for v in versions(svc) if (id and v.id == id) or (code and v.code == code)), None
    )


def url(svc: Services, v: Version) -> str:
    """Where that one version is, in a tab of its own."""
    return f"https://{website.preview_host(svc, v.code)}/"


def words(v: Version) -> str:
    """What it changed, for people: counts, and places from checked path names only."""
    if v.change is None:
        return f"{website._files(len(v.paths))}. The version before it isn't known."
    if v.change.none:
        return "The same files as the version before it."
    c = v.change
    parts = [
        f"{len(n)} {w}"
        for n, w in ((c.added, "added"), (c.changed, "changed"), (c.removed, "removed"))
        if n
    ]
    return f"{', '.join(parts)} in {website.areas(v.changed_paths)}"


def roll_back(svc: Services, snapshot_id: str, by: str) -> dict[str, Any]:
    """Publish that version's files again as the website. HomepageError when it can't be done; the
    live site is then untouched."""
    if homepage.parse_config(svc.settings).mode != "nsite":
        raise homepage.HomepageError("The website isn't served from the belfry's own site.")
    v = find(svc, id=snapshot_id)
    if v is None:
        raise homepage.HomepageError("No such version of the website.")
    if v.current:
        raise homepage.HomepageError("That version is the website now.")
    when = community.when(v.at)
    out = homepage.publish(
        svc.settings, {}, "", by, f"Website rolled back by {by} to the version of {when}.", v.paths
    )
    text, tags = website.folded(
        f"**Website rolled back** by {by}",
        f"To the version of {when}.",
        [],
        [
            f"{website._files(len(v.paths))}, the whole site.",
            f"Live: https://{website.domain(svc)}",
        ],
    )
    website.changelog(svc, text, tags=tags)
    return out
