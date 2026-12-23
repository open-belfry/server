"""Notes on the web (docs/notes.md "On the web", CH-93): a member's long post, kind 30023 in a
channel, read at an address of its own:

- ``https://members.<domain>/<username>/notes/<slug>``: inside the members' host, after its
  sign-in and its ``may_enter`` (membersite._serve calls ``members_page`` last);
- ``https://<domain>/<username>/notes/<slug>``: a note with ``["public"]``, for anyone.

What an admin or the community's website published at that path wins on both. Every reason for
"no" on the apex (nobody, no note, deleted, members only, a private or an event's group) is one
answer: the website's own 404, or the 404 of any unknown address.

What the relay says is what members wrote: every copy's signature, author, tags and sizes are
checked here (``_newest``), the text becomes HTML in notemd.py, and the page runs no script.

A changed username: ``renamed`` keeps old name → account (register params), called where a
username changes; the old address leads to the new one while nobody else has the old name.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import re
import threading
import time
from collections import OrderedDict
from typing import Any
from urllib.parse import unquote, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from . import notemd, publictext, retries
from .blossom import event_id, verify_signature
from .core import Services
from .events import Limiter

log = logging.getLogger(__name__)
E = html.escape

KIND = 30023
# exactly this form, always with fullmatch: a username, "notes", a slug
PATH = re.compile(
    r"/([a-z0-9](?:[a-z0-9._-]{0,28}[a-z0-9])?)/notes/([a-z0-9]+(?:-[a-z0-9]+)*+)", re.ASCII
)
SLUG_MAX = 60
TITLE_MAX = 120
SUMMARY_MAX = 280
CONTENT_MAX = 60_000
MENTIONS_MAX = 100  # people named in one note; more read "Somebody"
# a page is at most 60 seconds behind the relay: kept here, then by the browser
KEEP_SECONDS = 30
NONE_SECONDS = 5  # "no such note": a note just published is there at once
BROWSER_SECONDS = 25
KEPT_MAX = 200
KEPT_CHARS = 8_000_000
READS = Limiter(120, 60)  # pages a minute, per address of the network (per person for members)
WAS, IS = "belfry.username_was.", "belfry.username_is."  # register params

_lock = threading.Lock()
_kept: OrderedDict[tuple[bool, str, str], tuple[float, tuple[str, str] | None]] = OrderedDict()


def forget() -> None:
    with _lock:
        _kept.clear()


# ── usernames that changed ──────────────────────────────────────────────────────────────────
def renamed(svc: Services, pubkey: str, old: str, new: str) -> None:
    """An account changed its username from OLD to NEW: OLD leads to it from now on. NEW is
    somebody's own name again: it leads nowhere else. Best effort, the change stands."""
    from . import webthreads as params

    if not pubkey or not new or old == new:
        return
    try:
        params._del_param(svc, WAS + new)
        params._set_param(svc, IS + pubkey, new)
        if old:
            params._set_param(svc, WAS + old, pubkey)
        forget()
    except Exception as exc:  # noqa: BLE001
        log.warning("notes: an old username was not kept: %s", type(exc).__name__)


def _account(svc: Services, name: str) -> str:
    """The key of the account called NAME, "" for nobody. A signer that does not answer is no
    "nobody": 503."""
    try:
        return str(svc.keycast.pubkey_for_name(name) or "").lower()
    except Exception as exc:
        log.warning("notes: signer not asked about a name: %s", type(exc).__name__)
        raise retries.RelayDown from exc


def _moved(svc: Services, name: str) -> tuple[str, str]:
    """(key, current username) of the account that was called NAME, when nobody (an account, a
    guest's page, a channel) is called that today; ("", "") otherwise."""
    from . import usernames
    from . import webthreads as params

    key = params._param(svc, WAS + name)
    now = params._param(svc, IS + key) if key else ""
    if not now or now == name or not usernames.VALID.fullmatch(now):
        return "", ""
    if usernames.holder(svc, name) or _account(svc, now) != key:
        return "", ""
    return key, now


# ── reading ─────────────────────────────────────────────────────────────────────────────────
def _tags(e: dict[str, Any], name: str) -> list[list[str]]:
    return [t for t in e.get("tags") or [] if isinstance(t, list) and t[:1] == [name]]


def _tag(e: dict[str, Any], name: str) -> str:
    return next((t[1] for t in _tags(e, name) if len(t) > 1 and isinstance(t[1], str)), "")


def _genuine(e: Any) -> bool:
    """An event as its author signed it."""
    try:
        return event_id(e) == e["id"] and verify_signature(e)
    except Exception:  # noqa: BLE001 — not an event at all
        return False


def _newest(found: list[dict[str, Any]], key: str, slug: str) -> dict[str, Any] | None:
    """The copy that counts: the author's own newest (then the lowest id). It decides
    everything, its ``h`` and ``public`` included; when it is no note (docs/notes.md, "The
    event") there is none. ``oldest``: when the first known copy was made."""
    copies = [
        e
        for e in found
        if e.get("kind") == KIND
        and e.get("pubkey") == key
        and _tag(e, "d") == slug
        and isinstance(e.get("created_at"), int)
        and _genuine(e)
    ]
    if not copies:
        return None
    e = min(copies, key=lambda e: (-e["created_at"], e["id"]))
    title = " ".join(_tag(e, "title").split())
    body = e.get("content")
    if (
        _tag(e, "note") != "1"
        or len(_tags(e, "h")) != 1
        or not 1 <= len(title) <= TITLE_MAX
        or not isinstance(body, str)
        or not body.strip()
        or len(body) > CONTENT_MAX
    ):
        return None
    made, oldest = _tag(e, "published_at"), min(c["created_at"] for c in copies)
    at = int(made) if re.fullmatch(r"[0-9]{1,11}", made) else -1
    return {
        "id": e["id"],
        "ids": {c["id"]: c["created_at"] for c in copies},
        "at": e["created_at"],
        "group": _tag(e, "h"),
        "title": title,
        "summary": " ".join(_tag(e, "summary").split())[:SUMMARY_MAX],
        "body": body,
        "public": bool(_tags(e, "public")),
        "published": at if 0 <= at <= e["created_at"] + 300 else oldest,
    }


def _deleted(svc: Services, note: dict[str, Any], key: str, slug: str, own: list[dict]) -> bool:
    """Gone: the author's kind 5 (naming the note's ``a`` or a copy), or a 9005 the relay took
    in the note's group; for every copy dated up to it."""
    from . import events

    address = ["a", f"{KIND}:{key}:{slug}"]
    named = events.groups(svc, [{"kinds": [5, 9005], "#e": sorted(note["ids"])}])
    for e in [*own, *named]:
        tags = e.get("tags") or []
        copies = [t[1] for t in tags if t[:1] == ["e"] and len(t) > 1 and t[1] in note["ids"]]
        if e.get("kind") == 5 and e.get("pubkey") == key:
            hit = bool(copies) or any(t[:2] == address for t in tags)
        elif e.get("kind") == 9005:
            hit = bool(copies) and _tag(e, "h") == note["group"]
        else:
            hit = False
        if hit and (note["id"] in copies or int(e.get("created_at") or 0) >= note["at"]):
            return True
    return False


def _group(svc: Services, group: str) -> dict[str, Any] | None:
    """The channel or group, None for one whose notes have no web address: private (or hidden),
    an event's, or one the relay doesn't have."""
    from . import checkin, events

    if not checkin.GROUP_RE.fullmatch(group) or checkin.is_event_group(group):
        return None
    found = [
        e
        for e in events.groups(svc, [{"kinds": [39000], "#d": [group]}])
        if e.get("kind") == 39000 and _tag(e, "d") == group
    ]
    if not found:
        return None
    meta = max(found, key=lambda e: e.get("created_at", 0))
    if _tags(meta, "private") or _tags(meta, "hidden"):
        return None
    name = " ".join(_tag(meta, "name").split())[:100]
    return {"name": name if name != group else "", "closed": bool(_tags(meta, "closed"))}


def find(svc: Services, key: str, slug: str, public: bool) -> dict[str, Any] | None:
    """The note SLUG of the account KEY as this host may show it, or None."""
    from . import events

    found = events.groups(
        svc,
        [
            {"kinds": [KIND], "authors": [key], "#d": [slug]},
            {"kinds": [5], "authors": [key], "#a": [f"{KIND}:{key}:{slug}"]},
        ],
    )
    note = _newest(found, key, slug)
    # a members-only note stops here, after the very lookups of a note that doesn't exist
    if note is None or (public and not note["public"]):
        return None
    if _deleted(svc, note, key, slug, [e for e in found if e.get("kind") == 5]):
        return None
    group = _group(svc, note["group"])
    if group is None or (group["closed"] and not note["public"]):
        return None
    return {**note, "channel": group["name"]}


# ── the page ────────────────────────────────────────────────────────────────────────────────
_GLOBE = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M3.5 '
    "12h17M12 3.5c2.5 2.6 3.5 5.4 3.5 8.5s-1 5.9-3.5 8.5c-2.5-2.6-3.5-5.4-3.5-8.5s1-5.9 "
    '3.5-8.5z"/></svg>'
)
_LOCK = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" '
    'rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>'
)
_FACES = ("#7A5AF8", "#B4611B", "#23804A", "#1F66CC", "#A03A9E", "#93664A")
# the boards notes/page-public, -members and their phone size, in the theme's own colours
_STYLE = """
*{box-sizing:border-box}
:root{--note-link:%(light)s}
@media (prefers-color-scheme:dark){:root{--note-link:%(dark)s}}
body{margin:0;background:var(--surface);color:var(--fg);font:19px/31px var(--font-sans);
 letter-spacing:-.01em;overflow-wrap:break-word;-webkit-text-size-adjust:100%%}
.top{height:64px;display:flex;align-items:center;gap:12px;padding:0 32px;
 border-bottom:1px solid var(--border)}
.top .home{display:flex;align-items:center;gap:12px;min-width:0;color:inherit;text-decoration:none;
 font-size:17px;font-weight:700}
.top img{height:32px;width:auto;max-width:200px;display:block;flex:none}
.top .home span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.open{margin-left:auto;flex:none;height:40px;padding:0 18px;border-radius:20px;font-size:15px;
 font-weight:600;display:flex;align-items:center;white-space:nowrap;text-decoration:none;
 background:var(--accent);color:var(--on-accent)}
.foot .open{background:none;border:1px solid var(--border-strong);color:var(--fg)}
.col{max-width:724px;margin:0 auto;padding:56px 22px 72px}
.where{display:flex;align-items:center;gap:6px;font-size:13px;line-height:20px;
 color:var(--fg-muted);margin:0 0 19px;overflow-wrap:anywhere}
.where svg{width:15px;height:15px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;
 stroke-linecap:round;stroke-linejoin:round}
.title{font:700 40px/46px var(--font-title);letter-spacing:-.02em;margin:0 0 22px}
.by{display:flex;align-items:center;gap:10px;font-size:15px;line-height:20px;color:var(--fg-muted);
 margin:0 0 34px}
.by b{color:var(--fg)}
.face{width:32px;height:32px;border-radius:16px;flex:none;object-fit:cover;display:flex;
 align-items:center;justify-content:center;color:#fff;font-size:14px;font-weight:600}
.text h1,.text h2,.text h3,.text h4,.text h5,.text h6{font-family:var(--font-title);
 font-weight:700;letter-spacing:-.01em;margin:34px 0 10px;font-size:20px;line-height:28px}
.text h1{font-size:30px;line-height:38px}.text h2{font-size:26px;line-height:34px}
.text h3{font-size:22px;line-height:30px}
.text>:first-child{margin-top:0}
.text p,.text ul,.text ol,.text blockquote{margin:0 0 18px}
.text ul,.text ol{padding-left:24px}.text li>ul,.text li>ol{margin:0}
.text li>p:last-child,.text blockquote>:last-child{margin-bottom:0}
.text li+li{margin-top:4px}
.text ul.tasks{list-style:none;padding-left:2px}
.text li.task{display:flex;gap:10px;list-style:none}
.text li.task>div{min-width:0}
.text li.task input{appearance:none;-webkit-appearance:none;flex:none;width:18px;height:18px;
 margin:7px 0 0;border:1.5px solid var(--fg-faint);border-radius:4px;opacity:1}
.text li.task input:checked{background:var(--fg);border-color:var(--fg)}
.text blockquote{border-left:3px solid var(--border-strong);padding:0 0 0 16px;
 color:var(--fg-muted)}
.text .table{overflow-x:auto;margin:0 0 22px}
.text table{border-collapse:collapse;width:100%%;font-size:16px;line-height:22px}
.text th,.text td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--border);
 overflow-wrap:normal}
.text th{font-weight:600;background:var(--surface-deep)}
.text .mid{text-align:center}.text .end{text-align:right}
.text pre{background:var(--surface-deep);border-radius:12px;padding:14px 16px;margin:0 0 22px;
 overflow-x:auto;font:14px/22px var(--font-mono);letter-spacing:0}
.text code{font-family:var(--font-mono);font-size:15px;letter-spacing:0;border-radius:6px;
 padding:1px 6px;background:var(--surface-deep)}
.text pre code{font-size:inherit;padding:0;background:none}
.text img{max-width:100%%;height:auto;border-radius:14px}
.text figure{margin:6px 0 24px}.text figure img{display:block;margin:0 auto}
.text figcaption{font-size:14px;line-height:20px;color:var(--fg-muted);margin-top:8px;
 text-align:center}
.text hr{border:0;border-top:1px solid var(--border);margin:28px 0}
.text a{color:var(--note-link)}
.foot{margin-top:66px;padding-top:20px;border-top:1px solid var(--border);font-size:15px;
 line-height:20px;color:var(--fg-muted);display:flex;align-items:center;gap:12px}
@media (max-width:600px){
 .top{height:56px;padding:0 16px}.top .home{font-size:16px}
 .top .open{height:36px;padding:0 14px;font-size:14px}
 .col{padding-top:28px}.title{font-size:30px;line-height:37px}
 .foot{flex-direction:column;align-items:flex-start}.foot .open{margin-left:0}
}
"""


def _day(ts: int) -> str:
    """ "30 Nov"; with its year when that isn't this one."""
    d = dt.datetime.fromtimestamp(ts, dt.UTC)
    return d.strftime("%-d %b" if d.year == dt.datetime.now(dt.UTC).year else "%-d %b %Y")


def _csp(svc: Services) -> str:
    """No script at all; styles and fonts of this host, pictures of this host and of the
    belfry's own file server."""
    from . import website

    files = " ".join(f"https://{h}" for h in sorted(website._blossom_hosts(svc)))
    return (
        f"default-src 'none'; img-src 'self' {files}; style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def _picture(svc: Services, url: str) -> str | None:
    """URL as a picture of the belfry's own file server (at its present address), else None."""
    from . import eventchat, website

    m = website.BLOB_URL.fullmatch(url)
    ext = (m.group(3) or "") if m else ""
    if not m or m.group(1) not in website._blossom_hosts(svc):
        return None
    if ext and ext not in eventchat.IMAGE_TYPES:
        return None
    return f"{website.blossom_base(svc)}/{m.group(2)}" + (f".{ext}" if ext else "")


def _own_domains(svc: Services) -> list[str]:
    from . import domains

    return [*domains.names(svc.settings), *domains.redirects(svc.settings)]


def link_address(url: str, hide: Any = None) -> str | None:
    """What an address in a note becomes: itself for https, http, mailto and the note's own
    ``#part``, None for anything else. HIDE (the public page): an address that carries a phone
    number or an outside e-mail address is no link."""
    if len(url) > 2000 or re.search(r"[\s\x00-\x1f\x7f\\]", url):
        return None
    if url.startswith("#"):
        return url if len(url) > 1 else None
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme in ("http", "https"):
        # a name before the host (https://bank.example@evil.example) is only ever a trick
        if not host or "@" in parts.netloc:
            return None
    elif parts.scheme != "mailto" or not parts.path:
        return None
    if hide is not None:
        for said in (url, unquote(url)):
            if hide(said) != said:
                return None
    return url


def _names(svc: Services, author: str, body: str) -> tuple[dict[str, dict[str, Any]], Any]:
    """(the people of the page by key, what a nostr reference reads as)."""
    from . import community, eventchat

    keys: list[str] = []
    for m in notemd.REF.finditer(body):
        k = eventchat._mention_key(m.group(1).lower())
        if k and k != author and k not in keys:
            keys.append(k)
        if len(keys) >= MENTIONS_MAX:
            break
    people = eventchat.people(svc, {author, *keys})

    def name(word: str) -> str:
        if word.startswith(("npub", "nprofile")):
            who = people.get(eventchat._mention_key(word)) or {}
            return "@" + (who.get("name") or community.UNKNOWN)
        if word.startswith("nsec"):
            return "…"  # a private key somebody pasted
        return "a post" if word.startswith("naddr") else "a message"

    return people, name


def _face(svc: Services, key: str, who: dict[str, Any], name: str, public: bool) -> str:
    """The author's picture when it is on the belfry's own file server (nothing is loaded from
    elsewhere), else their initial. On the public page not for a profile kept for villagers."""
    src = _picture(svc, who.get("picture") or "")
    if src and public:
        from . import villagers

        try:
            acct = villagers._account_of_key(svc, key)
            row = villagers._contact(svc, acct["partner"]) if acct else {}
            if acct is None or villagers.visibility_of(row) == "private":
                src = None
        except Exception as exc:  # noqa: BLE001 — not known: not shown
            log.info("notes: a profile's visibility was not read: %s", type(exc).__name__)
            src = None
    if src:
        return f'<img class="face" src="{E(src)}" alt="">'
    initial = next((c for c in name if c.isalnum()), "·").upper()
    color = _FACES[int(key[:8], 16) % len(_FACES)]
    return f'<span class="face" style="background:{color}" aria-hidden="true">{E(initial)}</span>'


def _on_the_web(svc: Services, group: str) -> bool:
    """The channel is itself published on the public website, today."""
    from . import webthreads

    return any(
        s["channel"] == group and s["list"] == "public" for s in webthreads.sites(svc).values()
    )


def page(svc: Services, note: dict[str, Any], key: str, username: str, slug: str, public: bool):
    """The note as a whole page (HTML). PUBLIC: the apex's, for anyone."""
    from . import theme

    own = _own_domains(svc)

    def hide(text: str) -> str:
        return publictext.hide(text, own) if public else text

    def words(text: str) -> str:
        """A line of the note's own tags: hidden and without keys, not yet escaped."""
        return notemd.REF.sub(lambda m: hide(name(m.group(1).lower())), hide(text))

    chat = f"https://chat.{svc.settings.nip05_domain}"
    people, name = _names(svc, key, note["title"] + "\n" + note["summary"] + "\n" + note["body"])
    body = notemd.render(
        note["body"],
        link=lambda u: link_address(u, hide if public else None),
        image=lambda u: _picture(svc, u),
        name=lambda w: hide(name(w)),
        hide=hide,
        # an address of the chat carries channel ids: it never reads as itself
        words=lambda u: "a link to the chat" if u.lower().startswith(chat + "/") else None,
    )
    t = theme.current()
    community_name = t.name
    title = words(note["title"])
    who = people.get(key) or {}
    author = hide(who.get("name") or "Somebody")
    site = urlsplit(svc.settings.site_url or "").netloc or svc.settings.nip05_domain
    path = f"/{username}/notes/{slug}"
    if note["public"]:
        where = f"{_GLOBE}<span>Public note · {E(site + path)}</span>"
    else:
        from . import membersite

        home = urlsplit(membersite.home(svc.settings)).netloc
        where = f"{_LOCK}<span>Members only · {E(home + path)}</span>"
    # without the channel: a group's id carries its name, and it may be a closed one
    link = f"{chat}/#/note/{username}/{slug}"
    edited = " · edited" if note["at"] - note["published"] > 60 else ""
    channel = note["channel"]
    if public and channel and not _on_the_web(svc, note["group"]):
        channel = ""
    written = f"Written in #{words(channel).lstrip('#')}" if channel else "Written"
    logo = f'<img src="{E(t.logo)}" alt="{E(t.name) if t.logo_is_wordmark else ""}">'
    brand = logo if t.logo_is_wordmark else f"{logo}<span>{E(community_name)}</span>"
    head = ""
    if public:
        url = f"https://{site}{path}"
        desc = words(note["summary"]) or notemd.plain(body)
        desc = desc if len(desc) <= 200 else desc[:199].rstrip() + "…"
        head = (
            f'<meta name="description" content="{E(desc)}">'
            '<meta property="og:type" content="article">'
            f'<meta property="og:title" content="{E(title)}">'
            f'<meta property="og:description" content="{E(desc)}">'
            f'<meta property="og:url" content="{E(url)}">'
            f'<meta property="og:site_name" content="{E(community_name)}">'
            f'<link rel="canonical" href="{E(url)}">'
        )
    else:
        head = '<meta name="robots" content="noindex">'
    blue = {"light": "#0A5FC4", "dark": "#5AA9FF"}
    if t.scheme in blue:
        blue = dict.fromkeys(blue, blue[t.scheme])
    css = "".join(f'<link rel="stylesheet" href="{E(h)}">' for h in t.css)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="{E(t.scheme)}">
<title>{E(title)} · {E(community_name)}</title>{head}
<link rel="icon" href="{E(t.favicon)}">{css}<style>{_STYLE % blue}</style></head><body>
<header class="top"><a class="home" href="{E(t.url)}">{brand}</a>\
<a class="open" href="{E(link)}">Open in the chat</a></header>
<main class="col"><article>
<p class="where">{where}</p>
<h1 class="title">{E(title)}</h1>
<div class="by">{_face(svc, key, who, author, public)}\
<span><b>{E(author)}</b> · {_day(note["published"])}{edited}</span></div>
<div class="text">{body}</div>
</article>
<footer class="foot"><span>{E(written)} at {E(community_name)}</span>\
<a class="open" href="{E(link)}">Open in the chat</a></footer>
</main></body></html>"""


# ── answering ───────────────────────────────────────────────────────────────────────────────
def _make(svc: Services, public: bool, username: str, slug: str) -> tuple[str, str] | None:
    """("page", HTML), ("to", the path under the new username), or None."""
    key, now = _account(svc, username), username
    if not key:
        key, now = _moved(svc, username)
    if not key:
        return None
    note = find(svc, key, slug, public)
    if note is None:
        return None
    if now != username:
        return "to", f"/{now}/notes/{slug}"
    return "page", page(svc, note, key, username, slug, public)


def _answer(svc: Services, public: bool, path: str) -> tuple[str, str] | None:
    """What is at PATH, at most KEEP_SECONDS old. A relay that can't be read raises
    ``RelayDown``: nothing is kept of that."""
    m = PATH.fullmatch(path)
    if m is None or len(m.group(2)) > SLUG_MAX:
        return None
    at = (public, m.group(1), m.group(2))
    now = time.monotonic()
    with _lock:
        hit = _kept.get(at)
        if hit and now - hit[0] < (KEEP_SECONDS if hit[1] else NONE_SECONDS):
            return hit[1]
    made = retries.strictly(_make, svc, *at)
    with _lock:
        _kept.pop(at, None)
        _kept[at] = (now, made)  # as old as the moment its reading began
        while len(_kept) > KEPT_MAX or (
            len(_kept) > 1 and sum(len(v[1][1]) for v in _kept.values() if v[1]) > KEPT_CHARS
        ):
            _kept.popitem(last=False)
    return made


def _said(title: str, text: str, status: int, headers: dict[str, str]) -> HTMLResponse:
    """One of this module's fixed answers, in the belfry's own page."""
    from . import theme

    body = f'<div class="card"><h1>{E(title)}</h1><p>{E(text)}</p></div>'
    return HTMLResponse(theme.frame(title, body), status_code=status, headers=headers)


def _respond(
    svc: Services, public: bool, path: str, who: str, headers: dict[str, str]
) -> Response | None:
    """The answer at PATH, None when there is no note to show."""
    late = {**headers, "Cache-Control": "no-store", "Retry-After": "10"}
    late.pop("Content-Security-Policy", None)  # these are framed pages: the policy they have
    if not public:
        from . import membersite

        late["Content-Security-Policy"] = membersite.CSP
    if not READS.allow(who):
        return _said("Not now", "Too many pages from here. Try again in a minute.", 429, late)
    try:
        got = _answer(svc, public, path)
    except retries.RelayDown:
        return _said("Not now", "This can't be read just now. Try again in a minute.", 503, late)
    if got is None:
        return None
    if got[0] == "to":
        return RedirectResponse(got[1], status_code=302, headers=headers)
    return HTMLResponse(got[1], headers=headers)


def members_page(svc: Services, partner: int, path: str) -> Response | None:
    """members.<domain>, for PARTNER who may enter (membersite._serve checked it, and that no
    file is published at PATH)."""
    from . import membersite

    if PATH.fullmatch(path) is None:
        return None
    headers = {**membersite.HEADERS, "Content-Security-Policy": _csp(svc)}
    return _respond(svc, False, path, f"partner:{partner}", headers)


def install(app: FastAPI) -> None:
    """The apex: call it after the homepage's middleware, so it runs first."""

    @app.middleware("http")
    async def public_notes(request: Request, call_next):
        from . import sales, webthreads

        path = request.scope["path"]
        if request.method not in ("GET", "HEAD") or PATH.fullmatch(path) is None:
            return await call_next(request)
        s: Services = request.app.state.services
        apex = urlsplit(s.settings.site_url or "").netloc.lower()
        if not apex or request.headers.get("host", "").lower() != apex:
            return await call_next(request)
        if webthreads._route_taken(request.app, request.scope):
            return await call_next(request)  # an address of the service itself
        hp = getattr(request.app.state, "homepage", None)
        own = None
        if hp is not None and hp.enabled:
            own = await hp.serve(request)
            if own.status_code != 404:
                return own  # the website's own file (or its own trouble)
        headers = {
            "Cache-Control": f"public, max-age={BROWSER_SECONDS}",
            "Content-Security-Policy": _csp(s),
            "Referrer-Policy": "strict-origin-when-cross-origin",
        }
        who = "ip:" + sales.client_ip(request)
        out = await run_in_threadpool(_respond, s, True, path, who, headers)
        if out is None:
            # every reason for "no": what any address nobody has answers here
            return own if own is not None else await call_next(request)
        if own is not None and own.background is not None:
            await own.background()  # a proxied website's 404, not passed on: closed
        return out
