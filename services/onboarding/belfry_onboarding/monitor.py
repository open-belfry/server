"""The console's Monitor (``belfry.<domain>/monitor``): this belfry's relays, live.

(Owner, 2026-12-14: "Build the new belfry.domain/monitor as per the canvas. Web only.") The page
is for signed-in members (console.py, community.py). It shows every event in three levels: one
plain line; what it means (kind, author, relay, reply, mentions, client); technical details
(signature, copy buttons, tags in words, raw JSON). Rules: docs/requirements/server.md SRV-79…84.

What lives here:

- ``KINDS``: THE table of kinds (icon, colour, name, one-line meaning, where it is defined, how
  much of it the page may show). The stream, the Kinds tab, the filter menu and the detail view
  all read this one table; the browser gets it as JSON (``page_data``).
- ``sources``: the relays the page lists. Today exactly one, the members-only relay; a second
  one (the public relay of SRV-78) is one more ``Source`` here, nothing else.
- ``shown``: what of an event may reach the browser. The page reads with the belfry's own key,
  which the relay lets read kinds 8571–8573 of everyone, so the privacy rule is applied HERE,
  before anything is sent: count-only kinds never leave this process (only "one more of kind
  K"); encrypted kinds leave without their content.
- ``people``: names and roles for keys, never an npub as text (UI-30…35).
- ``body``: the page's HTML (fixed text only; nothing from the URL but a validated key, kind
  number and tab name, each looked up, never printed).

The script is ``static/monitor.js``: no library, no request to anywhere but this belfry.
"""

from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from . import nostr
from .core import Services

E = html.escape
HEX = re.compile(r"^[0-9a-f]{64}$")
TABS = ("events", "authors", "kinds")

# How much the page may show of a kind.
OPEN = "open"  # everything a member reads on the relay
JSON_ONLY = "json"  # the content only when it is plain JSON (NIP-78: some is encrypted to self)
SEALED = "sealed"  # encrypted: listed, never its content
COUNT = "count"  # never listed: only "one more of this kind"
UNKNOWN_MODE = "unknown"  # a kind Belfry does not know: listed, its content withheld

NIP_URL = "https://github.com/nostr-protocol/nips/blob/master/{}.md"
DOCS_URL = "https://openbelfry.org/docs/data/{}/"
BLOSSOM_URL = "https://github.com/hzrd149/blossom/blob/master/buds/03.md"
LOOK_UP_URL = "https://github.com/nostr-protocol/nips#event-kinds"


def _ref(ref: str) -> dict[str, str]:
    """A fixed link for a "defined in" entry: ``NIP-29``, ``Belfry:<docs page>`` or ``Blossom``."""
    if ref.startswith("NIP-"):
        return {"label": ref, "url": NIP_URL.format(ref[4:])}
    if ref.startswith("Belfry:"):
        return {"label": "Belfry", "url": DOCS_URL.format(ref[7:])}
    return {"label": "Blossom", "url": BLOSSOM_URL}


# (kind, name, icon, colour, what it is, defined in, what its author did, noun, mode)
_K = [
    (0, "Profile", "person", "blue", "Name, picture and about of a key.", "NIP-01",
     "updated their profile", "profile", OPEN),
    (1, "Note", "chat", "blue", "A short public text, like a post.", "NIP-01",
     "posted a note", "note", OPEN),
    (3, "Follows", "people", "gray", "The keys this key follows.", "NIP-02",
     "updated who they follow", "follow list", OPEN),
    (4, "Old private message", "lock", "purple",
     "An encrypted private message in the older format.", "NIP-04",
     "sent an encrypted message", "message", SEALED),
    (5, "Delete", "trash", "red", "Asks relays to remove some of the author's events.", "NIP-09",
     "deleted some of their events", "request", OPEN),
    (6, "Repost", "repeat", "gray", "Shares someone else's note again.", "NIP-18",
     "reposted a note", "repost", OPEN),
    (7, "Reaction", "heart", "pink", "A like or an emoji on another event.", "NIP-25",
     "reacted", "reaction", OPEN),
    (9, "Group message", "group", "green", "A message in a group (a channel).", "NIP-29",
     "sent a message", "message", OPEN),
    (13, "Seal", "lock", "purple", "The signed inner layer of a private message.", "NIP-59",
     "sent an encrypted message", "message", SEALED),
    (14, "Private message", "lock", "purple", "A private message, normally inside a gift wrap.",
     "NIP-17", "sent a private message", "message", SEALED),
    (15, "Private file", "lock", "purple", "A file in a private message.", "NIP-17",
     "sent a private file", "file", SEALED),
    (1010, "Message edit", "pencil", "gray", "Belfry: a new text for a message its author sent.",
     "Belfry:messages", "edited a message", "edit", OPEN),
    (1018, "Vote", "poll", "orange", "A choice in a poll.", "NIP-88", "voted", "vote", OPEN),
    (1059, "Gift wrap", "gift", "purple",
     "An encrypted private message. Only the person it is for can open it.", "NIP-59 NIP-17",
     "sent an encrypted message", "message", SEALED),
    (1063, "File", "file", "gray", "Describes a file: its address, type and size.", "NIP-94",
     "shared a file", "file", OPEN),
    (1068, "Poll", "poll", "orange", "A question with choices to vote on.", "NIP-88",
     "started a poll", "poll", OPEN),
    (1111, "Thread reply", "reply", "green", "A reply in a thread under another event.", "NIP-22",
     "replied in a thread", "reply", OPEN),
    (1301, "E-mail", "mail", "purple", "An e-mail carried as an event, inside a gift wrap.",
     "Belfry:mail", "sent an e-mail", "e-mail", SEALED),
    (1985, "Label", "tag", "gray", "A label put on another event or on a person.", "NIP-32",
     "added a label", "label", OPEN),
    (2100, "To-do", "todo", "green", "Belfry: something to do, in a channel.", "Belfry:todos",
     "added a to-do", "to-do", OPEN),
    (2101, "To-do update", "todo", "green", "Belfry: a to-do taken, given to someone or done.",
     "Belfry:todos", "updated a to-do", "update", OPEN),
    (2102, "To-do list name", "todo", "gray", "Belfry: the name of a list of to-dos.",
     "Belfry:todos", "named a list of to-dos", "list", OPEN),
    (2103, "To-do comment", "chat", "green", "Belfry: a comment on a to-do.", "Belfry:todos",
     "commented on a to-do", "comment", OPEN),
    (2110, "Expense", "money", "green",
     "Belfry: a shared expense, an income or a transfer. It moves no money.", "Belfry:expenses",
     "added an expense", "expense", OPEN),
    (5128, "Website snapshot", "globe", "gray", "Belfry: a kept version of the website.",
     "Belfry:website", "kept a version of the website", "website", OPEN),
    (7679, "Delivery report", "mail", "gray",
     "Belfry: tells a member whether their e-mail was delivered.", "Belfry:mail",
     "reported on an e-mail", "report", SEALED),
    (8550, "App approval request", "appok", "orange",
     "Belfry: a member asks to use an app with their key.", "Belfry:apps",
     "asked to use an app", "request", OPEN),
    (8551, "App approved", "appok", "green",
     "Belfry: a steward approved an app for a member's key.", "Belfry:apps",
     "approved an app", "approval", OPEN),
    (8552, "App approval withdrawn", "appok", "red", "Belfry: an app's approval was taken back.",
     "Belfry:apps", "withdrew an app's approval", "withdrawal", OPEN),
    (8560, "Device roster (earlier format)", "key", "purple",
     "Belfry: the devices of an account, in the earlier encryption format.", "Belfry:encryption",
     "updated their devices", "roster", SEALED),
    (8561, "Key hand-over (earlier format)", "key", "purple",
     "Belfry: a key passed to a device, in the earlier encryption format.", "Belfry:encryption",
     "handed a key to a device", "hand-over", SEALED),
    (8562, "Device request (earlier format)", "device", "purple",
     "Belfry: a device asks to be let in, in the earlier encryption format.", "Belfry:encryption",
     "asked to add a device", "request", SEALED),
    (8564, "Shared history (earlier format)", "key", "purple",
     "Belfry: earlier messages shared with a device, in the earlier encryption format.",
     "Belfry:encryption", "shared earlier messages", "history", SEALED),
    (8570, "Device list", "device", "purple",
     "Belfry: the devices an account reads its private messages on.", "Belfry:encryption",
     "updated a device list", "device list", OPEN),
    (8571, "Conversation key", "key", "purple",
     "Belfry: the key of a private conversation, sealed for each device.", "Belfry:encryption",
     "", "key", COUNT),
    (8572, "Encrypted message", "lock", "purple",
     "Belfry: a private message. Only the people in its conversation can read it.",
     "Belfry:encryption", "", "message", COUNT),
    (8573, "Key pack", "key", "purple", "Belfry: earlier keys handed to a new device.",
     "Belfry:encryption", "", "key pack", COUNT),
    (8574, "Ask for earlier messages", "device", "purple",
     "Belfry: a new device asks the account's other devices for earlier messages.",
     "Belfry:encryption", "asked for earlier messages", "request", SEALED),
    (8575, "Answer to an ask", "device", "purple",
     "Belfry: a device answers a new device's request for earlier messages.",
     "Belfry:encryption", "answered a new device", "answer", SEALED),
    (8577, "E-mail opened", "ticks", "gray", "Belfry: tells a member their e-mail was opened.",
     "Belfry:receipts", "reported an opened e-mail", "report", SEALED),
    (9000, "Added to a group", "userplus", "green",
     "Someone was put in a group, or given a role in it.", "NIP-29",
     "added someone to a group", "change", OPEN),
    (9001, "Removed from a group", "userminus", "red", "Someone was taken out of a group.",
     "NIP-29", "removed someone from a group", "change", OPEN),
    (9002, "Group settings", "sliders", "gray",
     "A group's name, description or rules were changed.", "NIP-29",
     "changed a group's settings", "change", OPEN),
    (9005, "Removed by a steward", "trash", "red", "A steward removed an event from a group.",
     "NIP-29", "removed an event from a group", "removal", OPEN),
    (9007, "New group", "group", "green", "A group was created.", "NIP-29",
     "created a group", "group", OPEN),
    (9008, "Group deleted", "trash", "red", "A group was deleted.", "NIP-29",
     "deleted a group", "removal", OPEN),
    (9021, "Ask to join", "userplus", "orange", "Someone asks to join a group.", "NIP-29",
     "asked to join a group", "request", OPEN),
    (9022, "Leave", "userminus", "gray", "Someone leaves a group.", "NIP-29",
     "left a group", "leave", OPEN),
    (10002, "Relay list", "share", "gray", "Where this key reads and writes.", "NIP-65",
     "updated their relay list", "relay list", OPEN),
    (10050, "Private message relays", "share", "purple",
     "Where this key receives private messages.", "NIP-17",
     "updated where they get private messages", "relay list", OPEN),
    (10063, "File servers", "file", "gray", "Where this key keeps its files.", "Blossom",
     "updated their file servers", "list", OPEN),
    (15128, "Website", "globe", "blue", "Belfry: the files of the live website.",
     "Belfry:website", "published the website", "website", OPEN),
    (20100, "Typing", "typing", "gray", "Belfry: someone is writing. Not kept.", "Belfry:typing",
     "is writing", "signal", OPEN),
    (21059, "Typing in a private conversation", "typing", "purple",
     "Someone is writing in a private conversation. Not kept.", "Belfry:typing", "", "signal",
     COUNT),
    (22242, "Relay sign-in", "shield", "gray", "Proves a key to a relay. Not kept.", "NIP-42",
     "signed in to a relay", "sign-in", OPEN),
    (24133, "Signer message", "key", "gray",
     "A request to, or an answer from, the signer that holds a key.", "NIP-46",
     "talked to their signer", "message", SEALED),
    (24242, "File permission", "shield", "gray",
     "Allows one upload or one removal on a file server.", "Blossom",
     "allowed a file change", "permission", OPEN),
    (27235, "Web sign-in", "shield", "gray", "Proves a key to a web address, for one call.",
     "NIP-98", "signed a web call", "sign-in", OPEN),
    (28572, "Typing in an encrypted conversation", "typing", "purple",
     "Belfry: someone is writing in an encrypted conversation. Not kept.", "Belfry:typing", "",
     "signal", COUNT),
    (30023, "Article", "article", "blue", "A long text with a title (Markdown).", "NIP-23",
     "published an article", "article", OPEN),
    (30078, "App data", "sliders", "gray", "Settings an app keeps for its user.", "NIP-78",
     "saved app settings", "settings", JSON_ONLY),
    (30402, "Ticket", "ticket", "orange", "A kind of ticket for an event, with its price.",
     "NIP-99", "set up a ticket", "ticket", OPEN),
    (31922, "All-day event", "calendar", "orange", "An event on a day, without a time.",
     "NIP-52", "created an event", "event", OPEN),
    (31923, "Calendar event", "calendar", "orange", "An event at a set time.", "NIP-52",
     "created an event", "event", OPEN),
    (31925, "RSVP", "rsvp", "orange", "Going, maybe or not going to an event.", "NIP-52",
     "answered an invitation", "answer", OPEN),
    (35128, "Named website", "globe", "gray", "Belfry: a member's version of the website.",
     "Belfry:website", "saved a version of the website", "website", OPEN),
    (38576, "Read receipt", "ticks", "gray",
     "Belfry: which messages of a group someone received and read.", "Belfry:receipts",
     "marked messages as read", "receipt", OPEN),
    (39000, "Group details", "groupinfo", "gray",
     "A group's name, picture and rules, signed by the relay.", "NIP-29",
     "updated a group's details", "details", OPEN),
    (39001, "Group stewards", "people", "gray", "Who runs a group, signed by the relay.",
     "NIP-29", "updated who runs a group", "list", OPEN),
    (39002, "Group members", "people", "gray", "Who is in a group, signed by the relay.",
     "NIP-29", "updated who is in a group", "list", OPEN),
    (39003, "Group roles", "people", "gray", "The roles a group has, signed by the relay.",
     "NIP-29", "updated a group's roles", "list", OPEN),
]  # fmt: skip

KINDS: dict[int, dict[str, Any]] = {
    k: {
        "name": name,
        "icon": icon,
        "color": color,
        "what": what,
        "refs": [_ref(r) for r in refs.split()],
        "did": did,
        "noun": noun,
        "mode": mode,
    }
    for k, name, icon, color, what, refs, did, noun, mode in _K
}
UNKNOWN_KIND: dict[str, Any] = {
    "name": "Unknown kind",
    "icon": "unknown",
    "color": "gray",
    "what": "Belfry doesn't know this kind yet.",
    "refs": [{"label": "Look it up", "url": LOOK_UP_URL}],
    "did": "published an event of a kind Belfry doesn't know",
    "noun": "event",
    "mode": UNKNOWN_MODE,
}


def kind_info(kind: Any) -> dict[str, Any]:
    return KINDS.get(kind, UNKNOWN_KIND) if isinstance(kind, int) else UNKNOWN_KIND


# Inline icons, in the console's style (24 px grid, stroke 2, round caps): console.ICONS.
ICONS = {
    "chat": '<path d="M4 5h16v11H9l-5 4z"/>',
    "group": '<path d="M4 9a9 9 0 0 1 16 0M4 9v6h3M20 9v6h-3"/><path d="M7 15a5 5 0 0 0 10 0"/>',
    "groupinfo": '<path d="M4 9a9 9 0 0 1 16 0M4 9v6h3M20 9v6h-3"/><circle cx="12" cy="13" r="1.5"/>',
    "heart": '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>',
    "gift": '<rect x="4" y="9" width="16" height="11" rx="1.5"/><path d="M12 9v11M3 9h18M12 9c-2-4-6-4-6-1.5S10 9 12 9zM12 9c2-4 6-4 6-1.5S14 9 12 9z"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
    "people": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/>',
    "calendar": '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    "rsvp": '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 15l2 2 4-4"/>',
    "file": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    "share": '<circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.3 11l7.4-3.8M8.3 13l7.4 3.8"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    "article": '<path d="M5 4h14v16H5z"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    "appok": '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12.5l3 3 5-6"/>',
    "unknown": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5V14M12 17.5v.01"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "ext": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "search": '<path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4"/>',
    "right": '<path d="M9 6l6 6-6 6"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "arrowup": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "pencil": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "reply": '<path d="M9 8l-5 5 5 5"/><path d="M4 13h10a6 6 0 0 1 6 6"/>',
    "repeat": '<path d="M17 3l3 3-3 3M4 11V9a3 3 0 0 1 3-3h13M7 21l-3-3 3-3M20 13v2a3 3 0 0 1-3 3H4"/>',
    "tag": '<path d="M4 4h7l9 9-7 7-9-9z"/><path d="M8 8v.01"/>',
    "money": '<path d="M6 3h12v18l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5L6 21z"/><path d="M9 8h6M9 12h6"/>',
    "todo": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>',
    "poll": '<path d="M5 20V10M12 20V4M19 20v-7"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
    "device": '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>',
    "sliders": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "userplus": '<circle cx="10" cy="8" r="4"/><path d="M3 21c1-4 3.5-6 7-6s6 2 7 6M19 5v6M16 8h6"/>',
    "userminus": '<circle cx="10" cy="8" r="4"/><path d="M3 21c1-4 3.5-6 7-6s6 2 7 6M16 8h6"/>',
    "ticket": '<path d="M3 9V6h18v3a3 3 0 0 0 0 6v3H3v-3a3 3 0 0 0 0-6z"/>',
    "typing": '<path d="M4 5h16v11H9l-5 4z"/><path d="M9 10.5v.01M12 10.5v.01M15 10.5v.01"/>',
    "ticks": '<path d="M2 13l4 4 8-9M11 16l1 1 9-10"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
}  # fmt: skip


def sprite() -> str:
    """Every icon once, as symbols; the script draws them with ``<use>`` (no markup in script)."""
    return (
        '<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">'
        + "".join(f'<symbol id="mi-{n}" viewBox="0 0 24 24">{p}</symbol>' for n, p in ICONS.items())
        + "</svg>"
    )


def icon(name: str) -> str:
    return f'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#mi-{name}"/></svg>'


# ── the relays the page lists ───────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Source:
    id: str  # short and fixed: it rides on every event sent to the page
    kind: str  # "members" | "public"
    title: str
    about: str
    badge: str
    shown_url: str  # the address people know (never the internal one)
    read_url: str  # where this service reads it


def sources(svc: Services) -> list[Source]:
    """The relays of this belfry the monitor can show. Today one: the members-only relay. The
    public relay (SRV-78, stage 3) becomes a second entry here, with kind "public", title
    "Public relay", about "anyone reads and writes" and badge "Public", once a belfry has one."""
    s = svc.settings
    shown = (getattr(s, "community_relay_public_url", "") or "").strip()
    return [
        Source(
            id="members",
            kind="members",
            title="Members-only relay",
            about="members and their apps",
            badge="Members",
            shown_url=shown if shown.startswith(("wss://", "ws://")) else "",
            read_url=s.relay_url,
        )
    ]


# ── what of an event may reach the browser ──────────────────────────────────────────────────
MAX_CONTENT = 8000
MAX_TAGS = 100
MAX_TAG_ITEMS = 12
MAX_TAG_TEXT = 400
WINDOW = 200  # the newest events sent when the page opens …
WINDOW_HOUR = 500  # … and everything of the last hour, up to this many
FILTER_WINDOW = 100  # the newest events of one author or kind, when the page asks for them


def checked(event: dict[str, Any]) -> bool:
    """The event's id is the hash of its fields and its signature is the author's (NIP-01)."""
    from .blossom import event_id, verify_signature

    try:
        return event_id(event) == event.get("id") and verify_signature(event)
    except Exception:  # noqa: BLE001 — anything odd is "not checked", never a tick
        return False


def _well_formed(event: Any) -> bool:
    return (
        isinstance(event, dict)
        and isinstance(event.get("kind"), int)
        and not isinstance(event.get("kind"), bool)
        and isinstance(event.get("created_at"), int)
        and isinstance(event.get("id"), str)
        and bool(HEX.match(event["id"]))
        and isinstance(event.get("pubkey"), str)
        and bool(HEX.match(event["pubkey"]))
        and isinstance(event.get("tags"), list)
        and isinstance(event.get("content"), str)
    )


def _plain_json(text: str) -> bool:
    if not text:
        return True
    try:
        return isinstance(json.loads(text), dict | list)
    except ValueError:
        return False


def _tags(tags: list[Any]) -> tuple[list[list[str]], bool]:
    out: list[list[str]] = []
    cut = len(tags) > MAX_TAGS
    for tag in tags[:MAX_TAGS]:
        if not isinstance(tag, list) or not tag or not all(isinstance(v, str) for v in tag):
            cut = True
            continue
        if len(tag) > MAX_TAG_ITEMS or any(len(v) > MAX_TAG_TEXT for v in tag):
            cut = True
        out.append([v[:MAX_TAG_TEXT] for v in tag[:MAX_TAG_ITEMS]])
    return out, cut


def shown(event: Any, source: str, live: bool = False) -> tuple[str, dict[str, Any]] | None:
    """What the page gets for EVENT: ``("count", {...})`` for a kind that is never listed,
    ``("event", {...})`` otherwise, None for something that is no event. The content of an
    encrypted kind, of a kind Belfry does not know and of NIP-78 data that is not plain JSON is
    left out here: it is not in the page at all."""
    if not _well_formed(event):
        return None
    kind = event["kind"]
    mode = kind_info(kind)["mode"]
    if mode == COUNT:
        # no id, author, recipient, tag or date: one more of this kind, and whether it is recent
        recent = event["created_at"] >= int(time.time()) - 3600
        return "count", {"kind": kind, "relay": source, "hour": recent}
    tags, cut = _tags(event["tags"])
    out: dict[str, Any] = {
        "id": event["id"],
        "pubkey": event["pubkey"],
        "kind": kind,
        "created_at": event["created_at"],
        "tags": tags,
        "sig": event["sig"] if isinstance(event.get("sig"), str) else "",
        "relay": source,
    }
    if checked(event):
        out["ok"] = True
    content = event["content"]
    if mode in (SEALED, UNKNOWN_MODE) or (mode == JSON_ONLY and not _plain_json(content)):
        out["hide"] = "unk" if mode == UNKNOWN_MODE else "enc"
    else:
        out["content"] = content[:MAX_CONTENT]
        cut = cut or len(content) > MAX_CONTENT
    if cut:
        out["cut"] = True
    if live:
        out["rx"] = round(time.time(), 1)
    return "event", out


def clean_author(author: str) -> str:
    return author if HEX.match(author or "") else ""


def clean_kind(kind: str) -> str:
    return kind if (kind or "").isdigit() and len(kind) <= 5 else ""


def clean_tab(tab: str) -> str:
    return tab if tab in TABS else "events"


def filters(author: str = "", kind: str = "") -> list[dict[str, Any]]:
    """The question the stream asks the relay. Unfiltered: the newest WINDOW events and the last
    hour (the page's first window). One author or one kind: its newest FILTER_WINDOW."""
    author, kind = clean_author(author), clean_kind(kind)
    if not author and not kind:
        return [
            {"limit": WINDOW},
            {"since": int(time.time()) - 3600, "limit": WINDOW_HOUR},
        ]
    flt: dict[str, Any] = {"limit": FILTER_WINDOW}
    if author:
        flt["authors"] = [author]
    if kind:
        flt["kinds"] = [int(kind)]
    return [flt]


def sse(what: str, data: dict[str, Any]) -> str:
    line = "data: " + json.dumps(data, separators=(",", ":")) + "\n\n"
    return line if what == "event" else f"event: {what}\n{line}"


# ── who a key is ────────────────────────────────────────────────────────────────────────────
MAX_PEOPLE = 80


def people(svc: Services, keys: list[str]) -> dict[str, dict[str, str]]:
    """For each key: ``name`` (profile name, or "Somebody" / "An agent"; never an npub), ``who``
    (the belfry | steward | member | a role's name | agent of … | guest | outside | not
    recognised), ``known`` ("1" when it has a pass or a profile) and ``npub`` (for the Copy
    button only; the page never prints it)."""
    from . import agents, community, events, roles, whois
    from .checkin import groups_pubkey
    from .homepage import belfry_pubkey

    keys = sorted({k for k in keys if HEX.match(k)})[:MAX_PEOPLE]
    if not keys:
        return {}
    try:
        tiers = whois.kinds(svc)
    except Exception:  # noqa: BLE001 — names without roles rather than nothing
        tiers = {}
    try:
        held = roles.members(svc)
        labels = {r["id"]: r["label"] for r in roles.listing(svc)[0]}
    except Exception:  # noqa: BLE001
        held, labels = {}, {}
    try:
        owners = svc.odoo.agent_owners()
    except Exception:  # noqa: BLE001
        owners = {}
    try:
        given = agents.given_names(svc)
    except Exception:  # noqa: BLE001
        given = {}
    want = sorted(set(keys) | {owners[k] for k in keys if k in owners})
    names: dict[str, tuple[int, str]] = {}
    try:
        for e in events.community(svc, [{"kinds": [0], "authors": want}]):
            try:
                c = json.loads(e.get("content") or "{}")
            except ValueError:
                continue
            if not isinstance(c, dict):
                continue
            name = str(c.get("display_name") or c.get("name") or "").strip()[:80]
            if name and e["created_at"] >= names.get(e["pubkey"], (0, ""))[0]:
                names[e["pubkey"]] = (e["created_at"], name)
    except Exception:  # noqa: BLE001 — the relay cannot be read: nobody is named
        names = {}
    own = {belfry_pubkey(svc.settings): svc.settings.community_name or "This belfry"}
    try:
        gk = groups_pubkey(svc)
    except Exception:  # noqa: BLE001
        gk = ""
    if gk:
        own.setdefault(gk, svc.settings.community_name or "This belfry")

    def name_of(key: str) -> str:
        if key in own:
            return own[key]
        if tiers.get(key) == "agent" and given.get(key):
            return given[key]
        if key in names:
            return names[key][1]
        return "An agent" if tiers.get(key) == "agent" else community.UNKNOWN

    out: dict[str, dict[str, str]] = {}
    for key in keys:
        tier = tiers.get(key)
        if key in own:
            who = "the belfry"
        elif tier == "member":
            role = held.get(key, roles.MEMBER)
            who = (
                "steward"
                if role == roles.ADMIN
                else "member"
                if role == roles.MEMBER
                else str(labels.get(role) or "member")[:40]
            )
        elif tier == "agent":
            owner = owners.get(key)
            first = name_of(owner).split(" ")[0] if owner else ""
            who = f"agent of {first}" if first and first != community.UNKNOWN else "agent"
        elif tier == "guest":
            who = "guest"
        elif key in names:
            who = "outside"
        else:
            who = "not recognised"
        out[key] = {
            "name": name_of(key),
            "who": who,
            "known": "1" if (tier or key in names or key in own) else "",
            "npub": nostr.hex_to_npub(key),
        }
    return out


# ── the page ────────────────────────────────────────────────────────────────────────────────
STYLE = """<style>
.mz{--m-panel:var(--surface);--m-line:var(--border);--m-soft:var(--surface-deep);--m-mut:var(--fg-muted);
--m-acc:#1E7B3A;--m-accbg:#E4F0E6;--m-warn:#8A5300;--m-warnbg:#FFF1D6;--m-bad:#B3261E;--m-link:#1F5FBF;
--m-pubbg:#E6F0FD;--m-pub:#1F5FBF;--m-btnbd:var(--border);--m-code:var(--surface-deep);font-size:14px}
.mz .k-blue{background:#E6F0FD;color:#1F5FBF}.mz .k-gray{background:#EEF0EC;color:#4B524D}
.mz .k-red{background:#FCE8E6;color:#B3261E}.mz .k-pink{background:#FDE8F0;color:#B4245E}
.mz .k-green{background:#E4F0E6;color:#1E7B3A}.mz .k-purple{background:#EFE8FC;color:#6B3FC4}
.mz .k-orange{background:#FFF1D6;color:#8A5300}
@media (prefers-color-scheme:dark){
.mz{--m-acc:#6FD08C;--m-accbg:#173022;--m-warn:#F3C46B;--m-warnbg:#3A2C10;--m-bad:#FF8A80;--m-link:#8DB8F5;
--m-pubbg:#13263F;--m-pub:#8DB8F5}
.mz .k-blue{background:#13263F;color:#8DB8F5}.mz .k-gray{background:#1E221F;color:#B9C0BA}
.mz .k-red{background:#3B1512;color:#FF8A80}.mz .k-pink{background:#3B1526;color:#F59ABF}
.mz .k-green{background:#173022;color:#6FD08C}.mz .k-purple{background:#261A3D;color:#C2A5F5}
.mz .k-orange{background:#3A2C10;color:#F3C46B}}
.mz .ic{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;
stroke-linejoin:round;flex:none}
.mz button{font:inherit;border:0;background:none;color:inherit;padding:0;margin:0;cursor:pointer;text-align:left}
.mz button:focus-visible,.mz a:focus-visible,.mz input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.mz [hidden]{display:none!important}
.mz .mh{display:flex;align-items:flex-end;gap:16px;margin-bottom:14px}
.mz .mh h1{margin:0}.mz .lead{color:var(--m-mut);font-size:15px;line-height:22px;margin:0}
.mz .state{margin-left:auto;white-space:nowrap}
.mz .live{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;color:var(--m-acc)}
.mz .live i{width:8px;height:8px;border-radius:4px;background:var(--m-acc);box-shadow:0 0 0 3px var(--m-accbg)}
.mz .live.pz,.mz .live.wait{color:var(--m-warn)}
.mz .live.pz i,.mz .live.wait i{background:var(--m-warn);box-shadow:0 0 0 3px var(--m-warnbg)}
.mz .rlnk{color:var(--m-link);text-decoration:underline;font-weight:600}
.mz .relays{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
.mz .relays.one{grid-template-columns:1fr}
.mz .rc{background:var(--m-panel);border:1px solid var(--m-line);border-radius:14px;padding:12px 14px;display:flex;
gap:12px;align-items:center;width:100%;box-sizing:border-box}
.mz .rc.off{opacity:.5}
.mz .rc .ico{width:36px;height:36px;border-radius:10px;display:flex;align-items:center;justify-content:center;flex:none}
.mz .rc.pub .ico{background:var(--m-pubbg);color:var(--m-pub)}.mz .rc.mem .ico{background:var(--m-accbg);color:var(--m-acc)}
.mz .rc .t{font-weight:700;font-size:15px}.mz .rc .s{font-size:13px;color:var(--m-mut)}
.mz .rc code{font:12px var(--font-mono,ui-monospace,Menlo,monospace);color:var(--m-mut);background:none;padding:0}
.mz .rc .num{margin-left:auto;text-align:right;font-size:12px;color:var(--m-mut);white-space:nowrap}
.mz .rc .num b{display:block;font-size:20px;color:var(--fg)}
.mz .chk{width:20px;height:20px;border-radius:6px;background:var(--fg);color:var(--m-panel);display:flex;
align-items:center;justify-content:center;flex:none;box-sizing:border-box}
.mz .chk .ic{width:13px;height:13px;stroke-width:3}
.mz .rc.off .chk{background:none;border:2px solid var(--m-btnbd)}.mz .rc.off .chk .ic{display:none}
.mz .tabs{display:flex;gap:4px;border-bottom:1px solid var(--m-line);margin-bottom:10px}
.mz .tabs button{padding:8px 12px;font-size:14px;font-weight:600;color:var(--m-mut);border-bottom:2px solid transparent;
margin-bottom:-1px}
.mz .tabs button[aria-selected=true]{color:var(--fg);border-color:var(--fg)}
.mz .tabs em{font-style:normal;font-weight:500;color:var(--m-mut);margin-left:4px}
.mz .fb{display:flex;gap:8px;align-items:center;margin-bottom:10px;position:relative}
.mz .ff{height:34px;border:1px solid var(--m-btnbd);border-radius:9px;background:var(--m-panel);display:flex;
align-items:center;gap:8px;padding:0 10px;font-size:14px;color:var(--m-mut);box-sizing:border-box;white-space:nowrap}
.mz .ff .ic{width:16px;height:16px}.mz .ff.grow{flex:1;min-width:0}
.mz .ff.set{color:var(--fg);border-color:var(--fg);font-weight:600}
.mz .ff input{flex:1;min-width:0;border:0;background:none;color:var(--fg);font:inherit;font-size:14px;padding:0;outline:0}
.mz .ff span{overflow:hidden;text-overflow:ellipsis;max-width:180px}
.mz .pbtn{display:inline-flex;align-items:center;justify-content:center;height:34px;padding:0 12px;font-size:14px;
font-weight:600;border-radius:9px;border:1px solid var(--m-btnbd);background:var(--m-panel);color:var(--fg);white-space:nowrap}
.mz .note{color:var(--m-mut);font-size:13px;margin:0 0 8px}
.mz .cols{display:flex;gap:14px;align-items:flex-start}
.mz .stream{flex:1;min-width:0;background:var(--m-panel);border:1px solid var(--m-line);border-radius:14px;position:relative}
.mz .stream>:first-child{border-radius:13px 13px 0 0}.mz .stream>:last-child{border-radius:0 0 13px 13px}
.mz .ev{display:flex;gap:10px;align-items:center;padding:8px 12px;position:relative;width:100%;box-sizing:border-box}
.mz .ev+.ev,.mz .ev+.sealed,.mz .sealed+.ev{border-top:1px solid var(--m-line)}
.mz .ev:hover{background:var(--m-soft)}
.mz .ev.on{background:var(--m-soft);box-shadow:inset 3px 0 0 var(--fg)}
.mz .ev.dim{opacity:.62}
.mz .ev .tm{font:12px var(--font-mono,ui-monospace,Menlo,monospace);color:var(--m-mut);flex:none;width:62px}
.mz .ev .who{display:flex;align-items:center;gap:8px;width:190px;flex:none;font-size:14px;font-weight:600;
white-space:nowrap;overflow:hidden}
.mz .ev .who>span:last-child{min-width:0;overflow:hidden;text-overflow:ellipsis}
.mz .ev .who small{display:block;font-weight:400;color:var(--m-mut);font-size:12px}
.mz .ev .what{flex:1;min-width:0;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mz .ev .pch{display:none;color:var(--m-mut)}
.mz .stream.nar .who small{display:none}.mz .stream.nar .who{width:120px}.mz .stream.nar .tm{width:56px}
.mz .sealed{display:flex;gap:10px;align-items:center;padding:8px 12px;font-size:14px}
.mz .sealed small{color:var(--m-mut);font-size:12px;display:block}
.mz .empty{padding:28px 16px;text-align:center;color:var(--m-mut)}
.mz .ki{width:28px;height:28px;border-radius:8px;display:inline-flex;align-items:center;justify-content:center;flex:none}
.mz .ki .ic{width:16px;height:16px}.mz .ki.big{width:44px;height:44px;border-radius:12px}.mz .ki.big .ic{width:24px;height:24px}
.mz .rbg{display:inline-flex;align-items:center;gap:4px;font-size:12px;font-weight:600;padding:2px 7px;border-radius:999px;flex:none}
.mz .rbg .ic{width:12px;height:12px}.mz .rbg.pub{background:var(--m-pubbg);color:var(--m-pub)}
.mz .rbg.mem{background:var(--m-accbg);color:var(--m-acc)}
.mz .av{border-radius:50%;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:600;flex:none;
border:0;background:#5F6B7A}
.mz .av.sq{border-radius:7px;background:var(--fg)}
.mz .av.idn{border-radius:7px;background:#E9E2D0;display:grid;grid-template-columns:1fr 1fr;padding:4px;gap:2px;box-sizing:border-box;place-items:stretch}
.mz .av.idn i{background:#B08A3E;border-radius:1px;display:block;min-height:6px}
.mz .av.idn i:nth-child(2),.mz .av.idn i:nth-child(3){background:transparent}
.mz .newpill{position:absolute;left:50%;top:-12px;transform:translateX(-50%);background:var(--fg);color:var(--m-panel);
font-size:12px;font-weight:600;border-radius:999px;padding:5px 12px;white-space:nowrap;z-index:3;display:inline-flex;
gap:4px;align-items:center}
.mz .newpill .ic{width:13px;height:13px;stroke-width:2.6}
.mz .dp{width:420px;flex:none;background:var(--m-panel);border:1px solid var(--m-line);border-radius:14px;padding:16px;
box-sizing:border-box;font-size:14px;overflow-wrap:anywhere}
.mz .dp .dback{display:none}
.mz .dp h3{margin:0;font-size:17px}.mz .dp h3 span{color:var(--m-mut);font-weight:500}
.mz .dp .sum{display:flex;gap:12px;align-items:flex-start;margin-bottom:12px}
.mz .dp .sum p{margin:2px 0 0;color:var(--m-mut);line-height:19px}
.mz .dp .q{background:var(--m-soft);border-radius:10px;padding:10px 12px;margin:0 0 12px;line-height:20px;white-space:pre-wrap}
.mz .dp .q.enc{display:flex;gap:8px;align-items:center}.mz .dp .q.enc .ic{width:16px;height:16px}
.mz .dl{display:grid;grid-template-columns:96px 1fr;gap:7px 10px;margin:0 0 12px;font-size:13px}
.mz .dl dt{color:var(--m-mut)}.mz .dl dd{margin:0;display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
.mz .mut{color:var(--m-mut)}
.mz .lnk{color:var(--m-link);font-weight:600;display:inline-flex;align-items:center;gap:3px;text-decoration:none}
.mz .lnk .ic{width:13px;height:13px}
.mz .cp{font-size:12px;font-weight:600;border:1px solid var(--m-btnbd);border-radius:7px;padding:1px 8px}
.mz .cp.done{color:var(--m-acc);border-color:var(--m-acc)}
.mz .lvl{display:flex;align-items:center;justify-content:space-between;border-top:1px solid var(--m-line);
padding:10px 0 0;margin-top:4px;font-weight:600;width:100%}
.mz .lvl .ic{width:16px;height:16px}
.mz .rawh{display:flex;justify-content:space-between;align-items:center}
.mz pre.raw{font:11.5px/16px var(--font-mono,ui-monospace,Menlo,monospace);background:var(--m-code);border-radius:10px;
padding:10px 12px;margin:8px 0 0;white-space:pre-wrap;word-break:break-all;color:var(--fg);max-height:420px;overflow:auto}
.mz pre.raw .k{color:var(--m-warn)}
.mz .ok2{color:var(--m-acc);font-weight:600;display:inline-flex;gap:4px;align-items:center}
.mz .ok2 .ic{width:14px;height:14px;stroke-width:2.6}.mz .bad2{color:var(--m-bad);font-weight:600}
.mz .tbl{background:var(--m-panel);border:1px solid var(--m-line);border-radius:14px;overflow:hidden;font-size:14px}
.mz .tr{display:grid;align-items:center;gap:12px;padding:9px 14px;width:100%;box-sizing:border-box}
.mz .tr+.tr{border-top:1px solid var(--m-line)}
.mz .tr.h{font-size:12px;font-weight:600;color:var(--m-mut);text-transform:uppercase;letter-spacing:.04em;padding:8px 14px;
background:var(--m-soft)}
.mz button.tr:hover{background:var(--m-soft)}
.mz .tr .mut{color:var(--m-mut);font-size:13px}.mz .tr .n{font-variant-numeric:tabular-nums;text-align:right}
.mz .tr .num{font-family:var(--font-mono,ui-monospace,Menlo,monospace)}
.mz .tr .au{display:flex;gap:10px;align-items:center;min-width:0}
.mz .minis{display:flex;gap:3px}.mz .minis .ki{width:22px;height:22px;border-radius:6px}.mz .minis .ki .ic{width:13px;height:13px}
.mz .menu{position:absolute;right:0;top:40px;background:var(--m-panel);border:1px solid var(--m-line);border-radius:14px;
box-shadow:0 12px 40px rgba(0,0,0,.16);width:340px;max-width:calc(100vw - 32px);padding:8px;z-index:5;max-height:70vh;
overflow:auto;box-sizing:border-box}
.mz .menu .ff{margin:2px 2px 6px}
.mz .menu .mi{display:flex;align-items:center;gap:10px;padding:7px 8px;border-radius:8px;font-size:14px;width:100%;box-sizing:border-box}
.mz .menu .mi.on,.mz .menu .mi:hover{background:var(--m-soft)}
.mz .menu .mi .n{margin-left:auto;color:var(--m-mut);font-size:13px}
.mz .menu .mi small{display:block;color:var(--m-mut);font-size:12px}
.mz .menu .mi .num{color:var(--m-mut);font:12px var(--font-mono,ui-monospace,Menlo,monospace)}
.mz .menu .sep{font-size:11px;font-weight:700;color:var(--m-mut);text-transform:uppercase;letter-spacing:.05em;margin:8px 8px 4px}
.mz .pexp{display:none}
.mz .pq{background:var(--m-panel);border:1px solid var(--m-line);border-radius:10px;padding:8px 10px;font-size:14px;
line-height:20px;overflow-wrap:anywhere}
.mz .pft{display:flex;align-items:center;gap:8px;margin-top:8px;font-size:12px}.mz .pft .rlnk{margin-left:auto}
.mz .phone-only{display:none}
@media (max-width:1100px) and (min-width:761px){.mz .dp{width:340px}}
@media (max-width:760px){
.mz .phone-only{display:inline}.mz .wide-only{display:none!important}
.mz .mh{align-items:center}.mz .mh .lead{display:none}.mz .mh h1{font-size:28px}
.mz .relays{grid-template-columns:1fr 1fr;gap:8px}.mz .relays.one{grid-template-columns:1fr}
.mz .rc{padding:10px;gap:8px;flex-wrap:wrap}.mz .rc code{display:none}
.mz .rc .num{margin-left:0;text-align:left;width:100%}.mz .rc .num b{display:inline;font-size:15px;margin-right:4px}
.mz .fb .ff{flex:1;min-width:0}.mz .menu{left:0;right:0;width:auto}
.mz .stream{border-radius:0;border-left:0;border-right:0;margin:0 -16px}
.mz .stream>:first-child,.mz .stream>:last-child{border-radius:0}
.mz .ev{flex-wrap:wrap;gap:8px;padding:10px 14px;align-items:center}
.mz .ev .tm{width:auto}.mz .ev .ki{width:24px;height:24px;border-radius:7px}.mz .ev .ki .ic{width:14px;height:14px}
.mz .ev .who{display:contents}.mz .ev .who>span:last-child,.mz .ev .what,.mz .ev .rbg{display:none}
.mz .ev .ps{flex:1;min-width:0;font-size:14px;line-height:19px;white-space:normal}
.mz .ev .pch{display:inline-flex}.mz .ev .pch .ic{width:16px;height:16px}
.mz .ev.on{box-shadow:none}.mz .ev .pexp{display:block;flex-basis:100%;margin:0 0 2px 58px}
.mz .tbl{margin:0 -16px;border-radius:0;border-left:0;border-right:0;overflow-x:auto}.mz .tr{min-width:560px}
.mz.detail>:not(.cols):not(svg),.mz.detail .stream{display:none}
.mz.detail .dp{width:auto;flex:1;border:0;border-radius:0;padding:0;background:none}
.mz.detail .dp .dback{display:flex;align-items:center;gap:8px;font-size:17px;font-weight:700;margin-bottom:12px}
.mz:not(.detail) .dp{display:none}
}
@media (min-width:761px){.mz .ev .ps{display:none}}
</style>"""


def _json_for_page(data: Any) -> str:
    """JSON inside a ``<script type="application/json">``: no ``<`` can close the element."""
    return json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")


def page_data(svc: Services, author: str = "", kind: str = "", tab: str = "") -> dict[str, Any]:
    return {
        "kinds": {str(k): v for k, v in KINDS.items()},
        "unknown": UNKNOWN_KIND,
        "relays": [
            {"id": s.id, "kind": s.kind, "title": s.title, "about": s.about, "badge": s.badge}
            for s in sources(svc)
        ],
        "author": clean_author(author),
        "kind": clean_kind(kind),
        "tab": clean_tab(tab),
        "max": 500,
    }


def body(svc: Services, author: str = "", kind: str = "", tab: str = "") -> str:
    """The monitor. AUTHOR, KIND and TAB come from the address: each is checked (a key, a number,
    one of three words) and only ever used to look something up; none is printed."""
    srcs = sources(svc)
    cards = ""
    for s in srcs:
        cls, ico = ("pub", "globe") if s.kind == "public" else ("mem", "lock")
        url = f"<br><code>{E(s.shown_url)}</code>" if s.shown_url else ""
        cards += (
            f'<button type="button" class="rc {cls}" data-relay="{E(s.id)}" aria-pressed="true">'
            f'<span class="chk">{icon("check")}</span><span class="ico">{icon(ico)}</span>'
            f'<span><span class="t">{E(s.title)}</span><span class="s"> · {E(s.about)}</span>{url}</span>'
            f'<span class="num"><b data-count="{E(s.id)}">0</b>last hour</span></button>'
        )
    relays = "this belfry's two relays" if len(srcs) == 2 else "this belfry's relay"
    seen = "Seen on these relays" if len(srcs) > 1 else "Seen on this relay"
    return f"""{STYLE}<div class="mz" id="mon" data-seen="{E(seen)}">{sprite()}
<div class="mh"><div><h1>Monitor</h1><p class="lead">Every event on {relays}, as it arrives. Tap one for what it means, then for the raw event.</p></div>
<span class="state"><span class="live wait" id="m-live"><i></i><span id="m-state">Connecting…</span></span><span class="phone-only" id="m-plink"> · <button type="button" class="rlnk" id="m-pause2">Pause</button></span><span class="wide-only" id="m-rlink" hidden> · <button type="button" class="rlnk" id="m-resume">Resume</button></span></span></div>
<div class="relays{" one" if len(srcs) == 1 else ""}">{cards}</div>
<div class="tabs" role="tablist"><button type="button" role="tab" data-tab="events" aria-selected="true">Events<em id="m-n-events">0</em></button><button type="button" role="tab" data-tab="authors" aria-selected="false">Authors<em id="m-n-authors">0</em></button><button type="button" role="tab" data-tab="kinds" aria-selected="false">Kinds<em id="m-n-kinds">0</em></button></div>
<div class="fb" id="m-fb"><label class="ff grow wide-only">{icon("search")}<input type="search" id="m-search" placeholder="Search the text of events" aria-label="Search the text of events" autocomplete="off"></label>
<button type="button" class="ff" id="m-fauthor" aria-haspopup="true" aria-expanded="false">{icon("people")}<span>All authors</span></button>
<button type="button" class="ff" id="m-fkind" aria-haspopup="true" aria-expanded="false">{icon("chat")}<span>All kinds</span></button>
<button type="button" class="pbtn wide-only" id="m-pause">Pause</button>
<div class="menu" id="m-menu" hidden></div></div>
<p class="note" id="m-note" hidden>Unknown keys: nobody here vouched for them. The public relay keeps their events 30 days at most.</p>
<div class="cols"><div class="stream" id="m-stream"><div class="empty">Waiting for the first events…</div></div>
<div class="tbl" id="m-table" hidden></div>
<div class="dp" id="m-detail" hidden></div></div>
<noscript><p class="note">The monitor needs JavaScript: it reads the relay live.</p></noscript>
<script type="application/json" id="mon-data">{_json_for_page(page_data(svc, author, kind, tab))}</script>
<script src="/static/monitor.js" defer></script></div>"""
