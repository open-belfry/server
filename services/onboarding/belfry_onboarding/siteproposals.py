"""The versions of the website proposed since the one that is online (docs/website-versions.md),
for the console's Website page: the three ways a version is proposed (website.py, docs/actions.md),
read together, and putting one online the way each of them does it, so #website shows it as done.

- a message in #website with a ``belfry:website-publish`` button: ``website.publish_from`` with the
  message, then the belfry's closing answer under it (the button is finished for everyone);
- a proposal (kind 30023, carded in #website): the admin's own "passed" label, signed by them,
  and ``website.publish_from`` as ``website.watch`` does it, never twice for one label;
- the older kind-1 note (``console.approve_website``).

And making one from the page's own form (``propose``): the files are copied to the belfry's own
Blossom server and listed as a named site of the belfry's key (kind 35128, a name made from the
files and the path), offered in #website by a message with the usual button, posted by the belfry
with a ``by`` tag naming the person. What is deployed later is that copy, whatever becomes of the
site it was made from.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from starlette.concurrency import run_in_threadpool

from . import actions, community, homepage, siteversions, website
from .blossom import event_id
from .core import Services

log = logging.getLogger(__name__)

HEX = re.compile(r"[0-9a-f]{64}")
DONE = {"passed", "rejected", "closed"}  # a proposal nobody has to decide about any more
PUBLISH = "belfry:website-publish"
UNTITLED = "A new version"
CACHE_SECONDS = 15.0
_cache: dict[str, tuple[float, int, Found]] = {}
_lock = threading.Lock()


@dataclass
class Proposal:
    way: str  # "button" | "proposal" | "note"
    event: dict[str, Any]  # what was posted: the message, the 30023's newest version, the note
    site: tuple[str, str]  # (pubkey, name) of the nsite it offers
    title: str
    by: str = community.UNKNOWN
    scope: list[str] | None = None
    bad_paths: bool = False
    shots: list[dict[str, str]] = field(default_factory=list)
    group: str = website.CHANNEL
    coord: str = ""
    who: str = ""  # the key of the person, also when the belfry posted it for them
    made_here: bool = False  # from the page's form

    @property
    def at(self) -> int:
        return int(self.event["created_at"])

    @property
    def code(self) -> str:
        return siteversions.code_of(self.event["id"])


@dataclass
class Found:
    waiting: list[Proposal]
    # an agent of this belfry offered a version in #website (the newest 300 messages there)
    agent: bool = True


def forget() -> None:
    with _lock:
        _cache.clear()


def read(svc: Services, since: int) -> Found:
    """What was proposed after SINCE (when the version that is online was published) and is
    neither published nor turned down, newest first, one per site and author. Raises when a
    relay can't be read."""
    key = homepage.belfry_pubkey(svc.settings)
    with _lock:
        held = _cache.get(key)
        if held and held[1] == since and time.monotonic() - held[0] < CACHE_SECONDS:
            return held[2]
    found = _read(svc, key, since)
    with _lock:
        _cache[key] = (time.monotonic(), since, found)
    return found


def _button(e: dict[str, Any]) -> bool:
    return any(b["action"] == PUBLISH for b in actions.parse_buttons(e.get("tags", [])))


def _agents(svc: Services) -> set[str]:
    owners = getattr(svc.odoo, "agent_owners", None)
    return set(owners()) if owners else set()


def _read(svc: Services, belfry: str, since: int) -> Found:
    from . import apps, console, followers

    got = followers._relay(svc)
    posts: list[dict[str, Any]] = []
    if got is not None:
        relay, sign = got
        posts = relay.query([{"kinds": [9, 1111], "#h": [website.CHANNEL], "limit": 300}], sign)
        posts = [e for e in posts or [] if _sound(e)]
    main = community.query(
        svc,
        [
            {"kinds": [30023], "#t": ["website"], "since": since + 1, "limit": 200},
            {
                "kinds": [1],
                "#t": [console.WEBSITE_TAG],
                "#p": [belfry],
                "since": since + 1,
                "limit": 100,
            },
            {"kinds": [1], "authors": [belfry], "since": since + 1, "limit": 200},
        ],
    )
    main = [e for e in main if _sound(e)]
    cards = {website._tagv(e, "a"): website._tagv(e, "proposal") for e in posts}
    agents = _agents(svc)
    offers = [
        e
        for e in posts
        if e["pubkey"] in agents
        and (website._tagv(e, "proposal") or actions.website_target(svc, e) is not None)
    ]

    out: list[Proposal] = []
    for e in posts:
        if e["created_at"] > since and _button(e):
            site = actions.website_target(svc, e)
            if site is not None:
                out.append(_made(svc, "button", e, site))
    newest: dict[str, dict[str, Any]] = {}
    for e in main:
        if e["kind"] == 30023:
            coord = f"30023:{e['pubkey']}:{website._tagv(e, 'd')}"
            if coord not in newest or e["created_at"] > newest[coord]["created_at"]:
                newest[coord] = e
        elif e["pubkey"] != belfry and (ref := console.site_ref(e)):
            kind, pubkey, d = ref
            out.append(_made(svc, "note", e, (pubkey, d if kind == "35128" else "")))
    for coord, e in newest.items():
        site = website.parse_ref(website._tagv(e, "website"), website.domain(svc), svc)
        group = cards.get(coord)
        if site is None or not group or website._tagv(e, "h") != group:
            continue
        p = _made(svc, "proposal", e, site)
        p.group, p.coord = group, coord
        out.append(p)

    # one per site and author, the newest: an older one was replaced by it, whatever became of it
    out.sort(key=lambda p: (p.at, p.event["id"]), reverse=True)
    first: dict[Any, Proposal] = {}
    for p in out:
        first.setdefault((p.site, p.who), p)
    out = list(first.values())

    done = {website._tagv(e, "e") for e in main if e["kind"] == 1 and e["pubkey"] == belfry}
    messages = [p.event["id"] for p in out if p.way == "button"]
    groups = [p.group for p in out if p.way == "proposal"]
    asks: list[dict[str, Any]] = []
    if messages:
        asks.append({"kinds": [1985], "#L": [actions.RESULT_NS], "#e": messages, "limit": 500})
    if groups:
        asks.append({"kinds": [1985], "#h": groups, "limit": 500})
    if asks and got is not None:
        labels = [e for e in got[0].query(asks, got[1]) or [] if e.get("kind") == 1985]
        trusted, admins = actions.trusted_keys(svc), set(apps.admin_pubkeys(svc))
        for e in labels:
            if e.get("pubkey") in trusted and website._tagv(e, "closed"):
                done.add(website._tagv(e, "e"))
        published = website._published(svc)
        for p in out:
            if p.way == "proposal" and _decided(p, labels, admins, published):
                done.add(p.event["id"])
    out = [p for p in out if p.event["id"] not in done]
    if out:
        names = community.names_for(svc, [p.who for p in out])
        for p in out:
            p.by = names.get(p.who) or community.UNKNOWN
            if p.by == community.UNKNOWN and p.who in agents:
                p.by = "an agent"
    return Found(out, bool(offers))


def _sound(e: Any) -> bool:
    return (
        isinstance(e, dict)
        and bool(HEX.fullmatch(str(e.get("id"))))
        and bool(HEX.fullmatch(str(e.get("pubkey"))))
        and isinstance(e.get("created_at"), int)
    )


def _made(svc: Services, way: str, e: dict[str, Any], site: tuple[str, str]) -> Proposal:
    try:
        scope, bad = website.parse_paths(website.path_tags(e)) if way != "note" else None, False
    except website.PathsError:
        scope, bad = None, True
    title = website.summary_of(e, svc, site[1])
    if not title and way == "note":
        title = community.subject(e)
    return Proposal(
        way,
        e,
        site,
        title or UNTITLED,
        scope=scope,
        bad_paths=bad,
        shots=website.screenshots_of(svc, e),
        who=website.said_by(svc, e),
        made_here=e["pubkey"] in actions.trusted_keys(svc)
        and site[0] == homepage.belfry_pubkey(svc.settings),
    )


def _decided(
    p: Proposal, labels: list[dict[str, Any]], admins: set[str], published: list[str]
) -> bool:
    """P passed, was turned down or closed (its latest status, by an admin or its author), or
    this very version was published already."""
    if any(k.startswith(f"{p.coord}:{p.event['id']}:") for k in published):
        return True
    mine = [
        x
        for x in labels
        if x.get("pubkey") in admins | {p.event["pubkey"]}
        and website._tagv(x, "a") == p.coord
        and ["L", website.PROPOSAL_NS] in [t[:2] for t in x.get("tags", [])]
    ]
    if not mine:
        return False
    last = max(mine, key=lambda x: x.get("created_at", 0))
    status = next(
        (t[1] for t in last["tags"] if t[:1] == ["l"] and t[2:3] == [website.PROPOSAL_NS]), ""
    )
    if status == "passed" and last["created_at"] < p.at:
        return False  # written again since: somebody has to look at the new text
    return status in DONE


# ── making one from the page's form ─────────────────────────────────────────────────────────
MOST_WAITING = 20
FULL = (
    f"There are {MOST_WAITING} proposed versions waiting already. "
    "Deploy one, or delete some of their messages in #website."
)
UNREACHABLE = "#website could not be reached, so nothing was proposed. Try again in a minute."
_making = threading.Lock()


def name_for(paths: dict[str, str], scope: list[str] | None) -> str:
    """The name of the belfry's own site that holds these files for that part of the website:
    the same files for the same path are the same site, so the same proposal."""
    text = homepage.aggregate_hash(paths) + "\n" + "\n".join(scope or ["/"])
    code = base64.b32encode(hashlib.sha256(text.encode()).digest()[:5]).decode().lower()
    return f"prop-{code}"  # 13 characters, the most a site's name has


def propose(
    svc: Services,
    me: dict[str, Any],
    paths: dict[str, str],
    servers: list[str],
    scope: list[str] | None,
    words: str,
    shots: list[dict[str, str]],
    since: int,
) -> str:
    """Copy PATHS (path → sha256: that version's files in SCOPE, found on SERVERS) and offer them
    in #website for the admin ME; the id of the message. The same files and path waiting
    already: that proposal's. HomepageError with words for the person; nothing is posted then."""
    from . import apps, followers

    own = homepage.belfry_pubkey(svc.settings)
    name = name_for(paths, scope)
    with _making:
        forget()
        try:
            waiting = read(svc, since).waiting
        except Exception as exc:  # noqa: BLE001
            raise homepage.HomepageError(UNREACHABLE) from exc
        for p in waiting:
            if p.site == (own, name):
                return p.event["id"]
        if sum(p.made_here for p in waiting) >= MOST_WAITING:
            raise homepage.HomepageError(FULL)
        got = followers._relay(svc)
        if got is None:
            raise homepage.HomepageError(UNREACHABLE)
        relay, sign = got
        homepage.copy_blobs(svc.settings, paths, servers, website.MAX_FILES, website.MAX_TOTAL)
        homepage.publish_named(svc.settings, name, paths)
        person = apps.signin_member(svc, me["email"]) or {}
        where = website.scope_words(scope) if scope else "the whole site"
        text, imeta = website.folded(
            f"**New version of the website proposed** by {me['name'] or siteversions.SOMEBODY}",
            None,
            shots,
            [
                f"For {where}. {words}".strip(),
                f"Preview: {website.preview_url(svc, own, name)}",
                "An admin can deploy it with the button under this message, or on the "
                "belfry's Website page.",
            ],
        )
        message = sign(
            {
                "kind": 9,
                "created_at": max(int(time.time()), since + 1),
                "tags": [
                    ["h", website.CHANNEL],
                    ["client", "belfry-website"],
                    ["a", f"{homepage.NAMED_KIND}:{own}:{name}"],
                    *[["path", p] for p in scope or []],
                    ["button", "publish", "Approve and publish", "primary", PUBLISH],
                    *([["by", person["pubkey"]]] if person.get("pubkey") else []),
                    *imeta,
                ],
                "content": text,
            }
        )
        try:
            website.ensure_channel(svc)
        except Exception as exc:  # noqa: BLE001 — the message is still worth trying
            log.warning("website proposals: #website not made: %s", type(exc).__name__)
        try:
            relay.publish(message, sign)
        except Exception as exc:  # noqa: BLE001
            log.warning("website proposals: not posted: %r", exc)
            raise homepage.HomepageError(UNREACHABLE) from exc
        forget()
        return message["id"]


# ── putting one online ──────────────────────────────────────────────────────────────────────
OWN_KEY = (
    "Your key isn't kept by this belfry, so it can't sign for you here: "
    "mark the proposal Passed in #website instead."
)


async def deploy(
    svc: Services, p: Proposal, me: dict[str, Any], expect: str, expect_live: str
) -> dict[str, Any]:
    """Put P online for the admin ME (console.viewer), as its own way does it. EXPECT and
    EXPECT_LIVE as in ``website.publish_from``. HomepageError / ValueError when it can't be
    done; nothing is marked as done then."""
    name = me["name"] or siteversions.SOMEBODY
    try:
        if p.way == "note":
            return await run_in_threadpool(_note, svc, p, name, expect, expect_live)
        if p.way == "button":
            out = await website.publish_from(
                svc, *p.site, name, p.scope, source=p.event, expect=expect, expect_live=expect_live
            )
            await run_in_threadpool(_answer, svc, p, me, name)
            return out
        label, sign = await run_in_threadpool(_passed, svc, p, me)
        out = await website.publish_from(
            svc, *p.site, name, p.scope, source=p.event, expect=expect, expect_live=expect_live
        )
        # The watcher (website.watch) publishes a passed proposal by itself: not this label, so
        # it is noted before the label is sent; only now, so one that failed stays in the list.
        await run_in_threadpool(
            website._mark_published, svc, f"{p.coord}:{p.event['id']}:{label['id']}"
        )
        await run_in_threadpool(_label, svc, p, label, sign)
        return out
    finally:
        forget()


def _note(svc: Services, p: Proposal, name: str, expect: str, expect_live: str) -> dict[str, Any]:
    from . import console

    with website.publishing_sync():
        root = siteversions.live_root(svc)
        now = homepage.aggregate_hash(homepage.manifest_paths(root)) if root else ""
        if now != expect_live:
            raise homepage.HomepageError(website.LIVE_MOVED)
        return console.approve_website(svc, p.event["id"], name, expect)


def _person(svc: Services, me: dict[str, Any]) -> tuple[str, Any] | None:
    try:
        return community.member_signer(svc, int(me["partner"]))
    except Exception as exc:  # noqa: BLE001
        log.warning("website proposals: signer: %s", type(exc).__name__)
        return None


def _answer(svc: Services, p: Proposal, me: dict[str, Any], name: str) -> None:
    """The belfry's closing answer under the message (docs/actions.md §3), as after a press in
    the chat. The press itself was made here: its id is that of the press the person's app would
    have signed."""
    from . import followers

    try:
        got = followers._relay(svc)
        if got is None:
            return
        relay, sign = got
        who = _person(svc, me)
        pubkey = who[0] if who else p.event["pubkey"]
        button = next(
            b["id"] for b in actions.parse_buttons(p.event["tags"]) if b["action"] == PUBLISH
        )
        press: dict[str, Any] = {
            "pubkey": pubkey,
            "kind": 1985,
            "created_at": int(time.time()),
            "tags": [
                ["L", actions.PRESS_NS],
                ["l", button, actions.PRESS_NS],
                ["e", p.event["id"]],
                ["p", p.event["pubkey"]],
                ["h", p.group],
            ],
            "content": "",
        }
        press = {**press, "id": event_id(press), "message": p.event["id"], "group": p.group}
        only = f": only {website.scope_words(p.scope)}" if p.scope else ""
        result = actions.Result("ok", f"Published by {name}{only}.", closed=True)
        relay.publish(sign(actions.answer_event(press, result)), sign)
    except Exception as exc:  # noqa: BLE001 — it is online; the button stays as it was
        log.warning("website proposals: the button was not answered: %r", exc)


def _passed(svc: Services, p: Proposal, me: dict[str, Any]) -> tuple[dict[str, Any], Any]:
    """The admin's own "passed" label on P (what the chat's Passed makes), signed, not sent."""
    from . import apps

    who = _person(svc, me)
    if who is None or who[0] not in apps.admin_pubkeys(svc):
        raise homepage.HomepageError(OWN_KEY)
    label = who[1](
        {
            "kind": 1985,
            "created_at": max(int(time.time()), p.at + 1),
            "tags": [
                ["L", website.PROPOSAL_NS],
                ["l", "passed", website.PROPOSAL_NS],
                ["a", p.coord],
                ["h", p.group],
            ],
            "content": "",
        }
    )
    return label, who[1]


def _label(svc: Services, p: Proposal, label: dict[str, Any], sign: Any) -> None:
    from . import followers

    try:
        got = followers._relay(svc)
        if got is not None:
            got[0].publish(label, sign)
        website._post(svc, p.group, website.live_words(svc, p.scope))
    except Exception as exc:  # noqa: BLE001 — it is online; the proposal keeps its status
        log.warning("website proposals: the proposal was not marked: %r", exc)
