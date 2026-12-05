"""A request to join the belfry is a message (docs/join-requests.md; ONB-84, ONB-85, ONB-86).

Every belfry on its own register has a group ``joining`` on the groups relay ("Requests to
join"): members only, never public. When a request becomes a waiting request the belfry posts
ONE kind 9 there, signed **as the person asking** (their key is the signer's: the key they
keep when they are accepted), with ``["request", "join"]``, ``["application", "<id>"]``,
``["name", …]`` and ``["username", …]``; never an e-mail address. Members react and reply in
its thread like on any message; a 👍 (or ``+``) by someone who is a member now is a vouch.
The person asking holds no session: the belfry reads the thread for them and signs their
replies, proven by the key that made the request (``/api/apply/status``,
``/api/apply/comment``). The outcome is a kind 1985 by the groups key on the message
(``L`` ``belfry/request``, ``l`` ``accepted`` | ``declined``).

How the person's key writes in a group they are not in: the groups key puts them in
(9000 with ``["reading", "1"]``: no join line), their event is published, and the groups key
takes them out again (9001). They are in the group for that moment only, so no session of
theirs (a saved guest has one) ever reads the other requests. A removal that failed is tried
again by the round (``leave_again``).

The account of an applicant with a proven address is their contact (``applicant_partner`` on
the application) and its key in the signer; no pass before they are accepted, so nothing that
looks an address up (sign-in, mail from members, the directory) knows them yet. Accepting
opens the membership on that contact: the same key.

Everything here needs the belfry's own register and a groups relay; without either, requests
are what they were (rows in the register, vouches kept on the row).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .core import Services
from .events import Limiter
from .holder_invites import ApiError

log = logging.getLogger(__name__)

GROUP = "joining"
NAME = "Requests to join"
ABOUT = "People who ask to join. React with 👍 to vouch for someone, reply to talk with them."
CLIENT = "belfry-join"
LABEL_NS = "belfry/request"
THUMB = "👍"
CACHE_SECONDS = 15
ACCESS_DAYS = 7  # how long a declined person still reads their thread
COMMENT_MAX = 2000
COMMENTS = Limiter(20, 3600)  # an applicant's replies, per request
MAIL_SECONDS = 3600  # members' replies are mailed at most once an hour per request
LEAVE_PARAM = "belfry.joining.leave"  # keys whose 9001 did not go through
NO_STORE = {"Cache-Control": "no-store"}

_writing = threading.Lock()  # one person's write (in, publish, out) at a time
_lock = threading.Lock()
_cache: dict[str, Any] = {"svc": None, "at": 0.0, "events": None}


def own(svc: Services) -> bool:
    from . import invite

    return invite.own(svc)


def hidden(channel: Any) -> bool:
    """Whether CHANNEL is the requests' group: no mail address, no digest, no page."""
    return channel == GROUP


def _relay(svc: Services):
    from . import followers

    return followers._relay(svc)


def on(svc: Services) -> bool:
    """Requests are messages here: the belfry's own register and a groups relay."""
    return own(svc) and _relay(svc) is not None


def forget() -> None:
    with _lock:
        _cache.update(svc=None, at=0.0, events=None)


def _tag(e: dict[str, Any], k: str) -> str:
    return next((str(t[1]) for t in e.get("tags", []) if t and t[0] == k and len(t) > 1), "")


def _now() -> int:
    return int(time.time())


# ── the group ───────────────────────────────────────────────────────────────────────────────
def ensure_group(svc: Services) -> bool:
    """Make ``joining`` when it is missing (the groups key's 9007 + 9002). True when it was
    made now. Raises what the relay raises."""
    from . import followers, retries

    if not own(svc):
        return False
    got = _relay(svc)
    if got is None:
        return False
    relay, sign = got
    try:
        return _ensure(relay, sign, followers)
    except Exception as exc:
        raise retries.RelayDown from exc


def _ensure(relay: Any, sign: Any, followers: Any) -> bool:
    if relay.query(
        [
            {"kinds": [39000], "#d": [GROUP], "limit": 1},
            {"kinds": [9007], "#h": [GROUP], "limit": 1},
        ],
        sign,
    ):
        return False
    followers._publish(relay, sign, 9007, [["h", GROUP]])
    # members only (no page, no public flag), open to every member like any channel
    followers._publish(
        relay, sign, 9002, [["h", GROUP], ["name", NAME], ["about", ABOUT], ["open"]]
    )
    log.info("join requests: made the group %s", GROUP)
    return True


def ensure_quietly(svc: Services) -> dict[str, Any]:
    """For the service's round (followers.tick)."""
    return {"made": [GROUP] if ensure_group(svc) else []}


# ── writing as someone who is not in the group ──────────────────────────────────────────────
def _left(svc: Services) -> list[str]:
    try:
        data = json.loads(svc.odoo.param(LEAVE_PARAM, "[]") or "[]")
    except ValueError:
        data = []
    return [k for k in data if isinstance(k, str)] if isinstance(data, list) else []


def _note_left(svc: Services, pubkey: str, done: bool) -> None:
    try:
        keys = [k for k in _left(svc) if k != pubkey]
        if not done:
            keys.append(pubkey)
        if keys != _left(svc):
            svc.odoo.set_param(LEAVE_PARAM, json.dumps(keys[-500:]))
    except Exception as exc:  # noqa: BLE001 — the next write as them takes them out again
        log.warning("join requests: %s not noted: %s", LEAVE_PARAM, type(exc).__name__)


def _out(svc: Services, relay: Any, gsign: Any, pubkey: str) -> bool:
    from . import followers

    try:
        followers._publish(
            relay, gsign, 9001, [["h", GROUP], ["p", pubkey], ["reading", "1"], ["request", "join"]]
        )
        return True
    except Exception as exc:  # noqa: BLE001 — the round tries again (leave_again)
        log.warning("join requests: %s… not taken out of %s: %s", pubkey[:8], GROUP, exc)
        return False


def write(
    svc: Services, pubkey: str, sign: Any, templates: list[dict[str, Any]], inside: bool = False
) -> list[dict[str, Any]]:
    """Publish TEMPLATES in ``joining`` signed by SIGN (the signer, for PUBKEY). INSIDE: a
    member, who writes there as anywhere. Anyone else is put in for the write and taken out
    after it. The first template must go through (else the relay's or the signer's error is
    raised: the relay's as ``RelayDown``); the others are best effort. Returns the events
    published."""
    from . import followers, retries

    got = _relay(svc)
    if got is None:
        raise RuntimeError("no groups relay")
    relay, gsign = got
    out: list[dict[str, Any]] = []
    with _writing:
        if not inside:
            try:
                followers._publish(
                    relay,
                    gsign,
                    9000,
                    [["h", GROUP], ["p", pubkey, "member"], ["reading", "1"], ["request", "join"]],
                )
            except Exception as exc:
                raise retries.RelayDown from exc
        try:
            for i, template in enumerate(templates):
                try:
                    event = sign({"created_at": _now(), **template})
                    if event.get("pubkey") != pubkey:
                        raise RuntimeError("the signer signed for another key")
                    try:
                        relay.publish(event, sign)
                    except Exception as exc:
                        raise retries.RelayDown from exc
                except Exception:
                    if i == 0:
                        raise
                    log.info(
                        "join requests: an extra event (kind %s) not published", template["kind"]
                    )
                    continue
                out.append(event)
        finally:
            if not inside:
                _note_left(svc, pubkey, _out(svc, relay, gsign, pubkey))
    _add(svc, out)
    return out


def leave_again(svc: Services) -> int:
    """The removals (9001) that failed before."""
    keys = _left(svc)
    got = _relay(svc)
    if not keys or got is None:
        return 0
    relay, gsign = got
    done = 0
    with _writing:
        for k in keys:
            ok = _out(svc, relay, gsign, k)
            _note_left(svc, k, ok)
            done += ok
    return done


# ── who signs ───────────────────────────────────────────────────────────────────────────────
def _signer(svc: Services, partner: int) -> tuple[str, Any] | None:
    """(pubkey, sign) of PARTNER's key in the signer; None when they hold their own key.
    ApiError 503 ``signer`` when the signer does not answer."""
    from . import community

    try:
        return community.member_signer(svc, int(partner))
    except Exception as exc:  # noqa: BLE001
        raise ApiError(503, "signer", "The signer isn't answering: try again in a moment.") from exc


def _failed(exc: Exception) -> ApiError:
    """What a failed write answers: 503 ``relay`` or 503 ``signer``."""
    from . import retries

    if isinstance(exc, ApiError):
        return exc
    if retries.is_relay(exc):
        return retries.RelayDown()
    return ApiError(503, "signer", "The signer isn't answering: try again in a moment.")


def _request_tags(aid: int, name: str, username: str) -> list[list[str]]:
    tags = [["h", GROUP], ["request", "join"], ["application", str(aid)], ["name", name[:200]]]
    if username:
        tags.append(["username", username[:64]])
    tags.append(["client", CLIENT])
    return tags


# ── posting the request ─────────────────────────────────────────────────────────────────────
def post_applicant(svc: Services, aid: int, email: str, form: dict[str, Any]) -> dict[str, Any]:
    """The request AID of someone whose address EMAIL is proven: their account (the contact
    and its key in the signer; made now when they have none) signs the message. Returns the
    fields for the application (``request_event``, ``request_author``, ``applicant_partner``),
    {} when requests are no messages here or they hold their own key. ApiError 503 ``relay`` /
    ``signer`` when it could not be posted: the caller stores nothing then."""
    if not on(svc):
        return {}
    name = str(form.get("name") or "").strip() or "Somebody"
    try:
        ensure_group(svc)
        contact = svc.odoo.applicant_contact(name, email)
        pid = int(contact["partner_id"])
        found = _signer(svc, pid)
        if found is None:
            log.info("join requests: request %s: they hold their own key, no message", aid)
            return {"applicant_partner": pid}
        pubkey, sign = found
        templates = [
            {
                "kind": 9,
                "content": str(form.get("motivation") or ""),
                "tags": _request_tags(aid, name, str(form.get("username") or "")),
            }
        ]
        if contact.get("new"):
            # so that an app shows who asks: a profile with the name they gave, nothing else
            profile = json.dumps({"name": name[:100], "display_name": name[:100]})
            templates.append({"kind": 0, "content": profile, "tags": []})
        event = write(svc, pubkey, sign, templates)[0]
    except Exception as exc:  # noqa: BLE001 — the relay or the signer: nothing is stored
        log.warning("join requests: request %s not posted: %r", aid, exc)
        raise _failed(exc) from exc
    return {"request_event": event["id"], "request_author": pubkey, "applicant_partner": pid}


def post_guest(svc: Services, aid: int, row: dict[str, Any]) -> dict[str, Any]:
    """The request of a saved guest (guestapply.py), signed with their key through the signer.
    {} when requests are no messages here, or when they hold their own key (the request is
    shown from the list alone). ApiError 503 as ``post_applicant``."""
    if not on(svc) or not row.get("guest_partner"):
        return {}
    try:
        ensure_group(svc)
        found = _signer(svc, int(row["guest_partner"]))
        if found is None or found[0] != row.get("pubkey"):
            return {}
        pubkey, sign = found
        template = {
            "kind": 9,
            "content": str(row.get("motivation") or ""),
            "tags": _request_tags(aid, str(row.get("name") or "Guest"), ""),
        }
        event = write(svc, pubkey, sign, [template])[0]
    except Exception as exc:  # noqa: BLE001
        log.warning("join requests: a guest's request %s not posted: %r", aid, exc)
        raise _failed(exc) from exc
    return {"request_event": event["id"], "request_author": pubkey}


def post_form(svc: Services, aid: int) -> str:
    """The old form's application (apply.py): nobody proved the address, so there is no account
    to sign with: the groups key posts it, with the name they typed. Best effort (the
    application is in either way): the message's id, or ""."""
    if not on(svc):
        return ""
    try:
        row = svc.odoo.read_one(
            "belfry.application", int(aid), ["name", "motivation", "state", "request_event"]
        )
        if not row or row.get("state") != "new" or row.get("request_event"):
            return ""
        ensure_group(svc)
        relay, gsign = _relay(svc)
        event = gsign(
            {
                "kind": 9,
                "created_at": _now(),
                "content": str(row.get("motivation") or ""),
                "tags": [
                    *_request_tags(aid, str(row.get("name") or "Somebody"), ""),
                    ["form", "1"],
                ],
            }
        )
        relay.publish(event, gsign)
        svc.odoo.write(
            "belfry.application",
            [int(aid)],
            {"request_event": event["id"], "request_author": event["pubkey"]},
        )
        _add(svc, [event])
        return event["id"]
    except Exception as exc:  # noqa: BLE001
        log.warning("join requests: the form's request %s not posted: %r", aid, exc)
        return ""


def retire(svc: Services, row: dict[str, Any]) -> None:
    """ROW's message is replaced (the old form's, once its owner proved the address and asked
    in their own words): the vouches it gathered are kept on the row, the message is deleted by
    the groups key. Best effort."""
    old = row.get("request_event")
    if not old or not on(svc):
        return
    try:
        keep = vouchers(svc, row)
        if keep:
            keys = [k for k in row.get("vouched_by") or [] if isinstance(k, str)]
            at = (
                dict(row.get("vouched_at") or {}) if isinstance(row.get("vouched_at"), dict) else {}
            )
            for k, when in keep.items():
                if k not in keys:
                    keys.append(k)
                at.setdefault(k, when)
            svc.odoo.write(
                "belfry.application", [row["id"]], {"vouched_by": keys, "vouched_at": at}
            )
        relay, gsign = _relay(svc)
        from . import followers

        followers._publish(relay, gsign, 9005, [["h", GROUP], ["e", str(old)]])
    except Exception as exc:  # noqa: BLE001
        log.info("join requests: an older message of request %s stays: %s", row.get("id"), exc)
    forget()


# ── reading the group: one read for every request, kept a moment ────────────────────────────
def _events(svc: Services) -> list[dict[str, Any]]:
    """What happened in ``joining`` around the requests (reactions, replies, edits, deletions,
    labels), kept CACHE_SECONDS. Raises what the relay raises (a failure is kept as long, so a
    relay that is down costs one try per CACHE_SECONDS, not one per request)."""
    with _lock:
        if _cache["svc"] is svc and time.monotonic() - _cache["at"] < CACHE_SECONDS:
            held = _cache["events"]
            if isinstance(held, Exception):
                raise held
            if held is not None:
                return list(held)
    got = _relay(svc)
    if got is None:
        return []
    relay, sign = got
    try:
        found = (
            relay.query(
                [{"kinds": [7, 1111, 5, 9005, 1010, 1985], "#h": [GROUP], "limit": 5000}], sign
            )
            or []
        )
    except Exception as exc:
        with _lock:
            _cache.update(svc=svc, at=time.monotonic(), events=exc)
        raise
    with _lock:
        _cache.update(svc=svc, at=time.monotonic(), events=list(found))
    return found


def _add(svc: Services, events: list[dict[str, Any]]) -> None:
    """What the belfry just published itself is in the kept answer at once."""
    with _lock:
        held = _cache["events"]
        if _cache["svc"] is svc and isinstance(held, list):
            ids = {e.get("id") for e in held}
            held.extend(e for e in events if e.get("id") not in ids and _tag(e, "h") == GROUP)


def _gone(events: list[dict[str, Any]]) -> set[str]:
    """Ids deleted: by their author (kind 5) or by an admin through the relay (9005)."""
    author = {e["id"]: e["pubkey"] for e in events if e.get("id")}
    out: set[str] = set()
    for x in events:
        if x["kind"] not in (5, 9005):
            continue
        for t in x.get("tags", []):
            if t[:1] == ["e"] and len(t) > 1 and t[1] in author:
                if x["kind"] == 9005 or x["pubkey"] == author[t[1]]:
                    out.add(t[1])
    return out


def _emoji(content: Any) -> str:
    """A reaction's emoji as counted: ``+`` and an empty one are 👍 (NIP-25), a skin tone is
    left out."""
    text = "".join(ch for ch in str(content or "").strip() if not 0x1F3FB <= ord(ch) <= 0x1F3FF)
    text = text.replace("️", "")
    return THUMB if text in ("", "+") else text[:32]


def _reactions(events: list[dict[str, Any]], target: str) -> dict[tuple[str, str], dict[str, Any]]:
    """The live reactions on TARGET: (who, emoji) → their latest such reaction."""
    gone = _gone(events)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for e in sorted(events, key=lambda e: (e.get("created_at", 0), e.get("id", ""))):
        if e["kind"] != 7 or e.get("id") in gone or _tag(e, "e") != target:
            continue
        out[(e["pubkey"], _emoji(e.get("content")))] = e
    return out


def vouchers(svc: Services, row: dict[str, Any]) -> dict[str, int]:
    """Who has a 👍 on ROW's message → when. Raises what the relay raises."""
    target = row.get("request_event")
    if not target or not on(svc):
        return {}
    found = _reactions(_events(svc), str(target))
    return {
        who: int(e.get("created_at") or 0) for (who, emoji), e in found.items() if emoji == THUMB
    }


def vouches(svc: Services, row: dict[str, Any]) -> list[tuple[str, int]]:
    """ROW's vouches: (member key, when), the ones kept on the row first, then the 👍 on its
    message by time; only people who are members now. When the relay cannot be read the kept
    ones alone (an API call inside ``retries.strictly`` gets 503 ``relay`` instead)."""
    from . import membership, retries

    stored = [k for k in row.get("vouched_by") or [] if isinstance(k, str)]
    at = row.get("vouched_at") if isinstance(row.get("vouched_at"), dict) else {}
    when = {k: int(at.get(k) or 0) for k in stored}
    try:
        reacted = vouchers(svc, row)
    except Exception as exc:  # noqa: BLE001 — the list still works, with the kept vouches
        retries.soft(exc)
        log.info("join requests: reactions not read: %s", type(exc).__name__)
        reacted = {}
    keys = stored + [k for k, _ in sorted(reacted.items(), key=lambda kv: kv[1]) if k not in when]
    when.update(reacted)  # a 👍 that is there says when
    return [(k, when.get(k, 0)) for k in membership._counted(svc, keys)]


def react(svc: Services, caller: str, row: dict[str, Any]) -> bool:
    """The member CALLER's 👍 on ROW's message, signed through the signer. False when it could
    not be published (no message, they hold their own key, the signer or the relay is down):
    the caller keeps the vouch on the row then."""
    target, author = row.get("request_event"), row.get("request_author")
    if not target or not on(svc):
        return False
    try:
        if caller in vouchers(svc, row):
            return True
        found = _member_signer(svc, caller)
        if found is None:
            return False
        tags = [["h", GROUP], ["e", str(target)], ["k", "9"], ["client", CLIENT]]
        if author:
            tags.insert(2, ["p", str(author)])
        write(svc, caller, found, [{"kind": 7, "content": THUMB, "tags": tags}], inside=True)
        return True
    except Exception as exc:  # noqa: BLE001 — kept on the row instead
        log.info("join requests: a vouch not published as a reaction: %s", type(exc).__name__)
        return False


def unreact(svc: Services, caller: str, row: dict[str, Any]) -> bool:
    """Delete CALLER's 👍 on ROW's message (kind 5, signed through the signer). False when one
    is still there (they hold their own key: they take it back in their app)."""
    target = row.get("request_event")
    if not target or not on(svc):
        return True
    try:
        mine = [
            e
            for (who, emoji), e in _reactions(_events(svc), str(target)).items()
            if who == caller and emoji == THUMB
        ]
        if not mine:
            return True
        found = _member_signer(svc, caller)
        if found is None:
            return False
        tags = [["h", GROUP], *[["e", e["id"]] for e in mine], ["k", "7"]]
        write(svc, caller, found, [{"kind": 5, "content": "", "tags": tags}], inside=True)
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("join requests: a reaction not taken back: %s", type(exc).__name__)
        return False


def _member_signer(svc: Services, pubkey: str) -> Any:
    """What signs as the member PUBKEY, or None (their key is their own)."""
    from . import community, webthreads

    pid = webthreads._partner_of_key(svc, pubkey)
    if not pid:
        return None
    found = community.member_signer(svc, int(pid))
    if found is None or found[0] != pubkey:
        return None
    return found[1]


# ── the thread, for the person asking ───────────────────────────────────────────────────────
def _stamp_unix(value: Any) -> int:
    try:
        return int(dt.datetime.fromisoformat(str(value)).replace(tzinfo=dt.UTC).timestamp())
    except ValueError:
        return 0


def readable(row: dict[str, Any]) -> bool:
    """Whether the person asking still reads ROW's thread: while it waits, and ACCESS_DAYS
    after a decline."""
    if not row.get("request_event"):
        return False
    if row.get("state") == "new":
        return True
    if row.get("state") != "declined":
        return False
    at = _stamp_unix(row.get("handled_at"))
    return bool(at) and _now() - at < ACCESS_DAYS * 86400


def _names(svc: Services, row: dict[str, Any], keys: set[str]) -> dict[str, str]:
    from . import guestapply

    names: dict[str, str] = {}
    try:
        names = guestapply.names(svc, sorted(keys))
    except Exception as exc:  # noqa: BLE001 — "Somebody" then
        log.info("join requests: names not read: %s", type(exc).__name__)
    if row.get("request_author"):
        names[str(row["request_author"])] = str(row.get("name") or "")
    return names


def _comments(events: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    """The replies in TARGET's thread, oldest first, as their authors last wrote them
    (``edited_at`` on an edited one)."""
    gone = _gone(events)
    found = [
        e
        for e in events
        if e["kind"] == 1111 and e.get("id") not in gone and target in (_tag(e, "E"), _tag(e, "e"))
    ]
    by_id = {e["id"]: e for e in found}
    out = {e["id"]: dict(e) for e in found}
    for x in sorted(events, key=lambda e: (e.get("created_at", 0), e.get("id", ""))):
        if x["kind"] != 1010 or x.get("id") in gone:
            continue
        t = by_id.get(_tag(x, "e"))
        if t is not None and t["pubkey"] == x["pubkey"]:  # only the author edits
            out[t["id"]].update(content=x.get("content") or "", edited_at=int(x["created_at"]))
    return sorted(out.values(), key=lambda e: (e.get("created_at", 0), e.get("id", "")))


def _comment(e: dict[str, Any], names: dict[str, str], me: str) -> dict[str, Any]:
    from .community import UNKNOWN

    out = {
        "id": e["id"],
        "name": names.get(e["pubkey"]) or UNKNOWN,
        "text": e.get("content") or "",
        "at": int(e.get("created_at") or 0),
        "mine": e["pubkey"] == me,
    }
    if e.get("edited_at"):
        out["edited_at"] = int(e["edited_at"])
    return out


def thread(svc: Services, row: dict[str, Any]) -> dict[str, Any] | None:
    """ROW's thread as the person asking sees it: names, never keys. None when there is none
    for them (no message, their time is over) or the relay cannot be read just now."""
    from . import retries

    if not readable(row) or not on(svc):
        return None
    target, me = str(row["request_event"]), str(row.get("request_author") or "")
    try:
        events = _events(svc)
    except Exception as exc:  # noqa: BLE001 — the status answers without the thread
        retries.soft(exc)
        log.info("join requests: a thread not read: %s", type(exc).__name__)
        return None
    comments = _comments(events, target)
    names = _names(svc, row, {e["pubkey"] for e in comments})
    counts: dict[str, list[int]] = {}
    for (_who, emoji), e in _reactions(events, target).items():
        c = counts.setdefault(emoji, [0, int(e.get("created_at") or 0)])
        c[0] += 1
        c[1] = min(c[1], int(e.get("created_at") or 0))
    return {
        "id": target,
        "comments": [_comment(e, names, me) for e in comments],
        "reactions": [
            {"emoji": k, "count": v[0]}
            for k, v in sorted(counts.items(), key=lambda kv: (-kv[1][0], kv[1][1], kv[0]))
        ],
    }


def mine(svc: Services, key: str) -> dict[str, Any] | None:
    """The latest request KEY speaks for: as an applicant key (a proven address), else as the
    own key of a saved guest who asked from the app."""
    from . import guestapply, membership

    rows = svc.odoo.search_read(
        "belfry.application",
        [["client", "=", key], ["verified", "=", True]],
        membership.FIELDS,
        limit=1,
        order="id desc",
    )
    return rows[0] if rows else guestapply.latest(svc, key)


def guest_status(svc: Services, key: str) -> dict[str, Any] | None:
    """``/apply/status`` for a saved guest's own key: the state of their request and its
    thread; None when they have none."""
    from . import guestapply

    row = guestapply.latest(svc, key)
    if row is None:
        return None
    state = row.get("state")
    if state == "new":
        out: dict[str, Any] = {
            "state": "pending",
            "name": row.get("name") or "",
            "motivation": row.get("motivation") or "",
        }
    elif state == "declined":
        out = {"state": "declined"}
    elif state == guestapply.ACCEPTED:
        return {"state": "approved", "signed_in": False}
    else:
        return None
    if (t := thread(svc, row)) is not None:
        out["thread"] = t
    return out


def comment(svc: Services, key: str, body: dict[str, Any]) -> dict[str, Any]:
    """``POST /apply/comment``: the person asking replies in their thread."""
    row = mine(svc, key)
    if row is None:
        raise ApiError(404, "not_found", "No request of yours is here.")
    if row.get("state") != "new":
        raise ApiError(409, "decided", "This request was answered already.")
    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > COMMENT_MAX:
        raise ApiError(422, "invalid", f"text: 1 to {COMMENT_MAX} characters.")
    target, author = row.get("request_event"), str(row.get("request_author") or "")
    partner = (
        row.get("guest_partner") if row.get("kind") == "guest" else row.get("applicant_partner")
    )
    if not target or not partner or not on(svc):
        raise ApiError(409, "no_thread", "This request has no thread: the admins answer by mail.")
    if not COMMENTS.allow(f"request:{row['id']}"):
        raise ApiError(429, "too_many", "Too many replies in an hour: try again later.")
    try:
        found = _signer(svc, int(partner))
        if found is None or found[0] != author:
            raise ApiError(409, "own_key", "You hold your own key: reply in the chat, with it.")
        tags = [
            ["h", GROUP],
            ["E", str(target), "", author],
            ["K", "9"],
            ["P", author],
            ["e", str(target), "", author],
            ["k", "9"],
            ["p", author],
            ["client", CLIENT],
        ]
        event = write(
            svc, author, found[1], [{"kind": 1111, "content": text.strip(), "tags": tags}]
        )[0]
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("join requests: a reply to request %s not posted: %r", row["id"], exc)
        raise _failed(exc) from exc
    log.info("join requests: request %s: its author replied", row["id"])
    return {"comment": _comment(event, {author: str(row.get("name") or "")}, author)}


# ── the outcome, on the message ─────────────────────────────────────────────────────────────
def decided(svc: Services, aid: int, by: str = "") -> bool:
    """Write the outcome of request AID on its message, once: a kind 1985 by the groups key.
    BY: the key of the admin who decided, or "vouches". Best effort: False is tried again by
    the round (``outcomes``)."""
    try:
        if not on(svc):
            return False
        row = svc.odoo.read_one(
            "belfry.application",
            int(aid),
            ["state", "request_event", "request_author", "outcome_event", "decided_key"],
        )
        if not row or not row.get("request_event") or row.get("outcome_event"):
            return False
        label = {"accepted": "accepted", "invited": "accepted", "declined": "declined"}.get(
            str(row.get("state"))
        )
        if label is None:
            return False
        by = by or str(row.get("decided_key") or "")
        if by and by != row.get("decided_key"):
            svc.odoo.write("belfry.application", [int(aid)], {"decided_key": by})
        tags = [
            ["h", GROUP],
            ["L", LABEL_NS],
            ["l", label, LABEL_NS],
            ["e", str(row["request_event"])],
        ]
        if row.get("request_author"):
            tags.append(["p", str(row["request_author"])])
        if by:
            tags.append(["by", by])
        relay, gsign = _relay(svc)
        event = gsign({"kind": 1985, "created_at": _now(), "content": "", "tags": tags})
        relay.publish(event, gsign)
        svc.odoo.write("belfry.application", [int(aid)], {"outcome_event": event["id"]})
        _add(svc, [event])
        log.info("join requests: request %s is marked %s", aid, label)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("join requests: the outcome of request %s not written: %r", aid, exc)
        return False


def outcomes(svc: Services) -> int:
    """The outcomes that could not be written when the request was answered (the last
    ACCESS_DAYS days)."""
    from . import membership

    floor = _now() - ACCESS_DAYS * 86400
    done = 0
    for r in svc.odoo.search_read(
        "belfry.application",
        [["state", "!=", "new"]],
        ["request_event", "outcome_event", "handled_at", "handled_by"],
        limit=200,
        order="id desc",
    ):
        if not r.get("request_event") or r.get("outcome_event"):
            continue
        if _stamp_unix(r.get("handled_at")) < floor:
            continue
        by = "vouches" if r.get("handled_by") == membership.BY_VOUCHES else ""
        done += decided(svc, r["id"], by)
    return done


# ── members' replies, mailed to the person ──────────────────────────────────────────────────
def mail_replies(svc: Services, now: int | None = None) -> int:
    """Mail each waiting person the replies members wrote since the last mail: at most one mail
    per request per MAIL_SECONDS, only to an address that is proven."""
    from .community import UNKNOWN

    now = _now() if now is None else int(now)
    rows = svc.odoo.search_read(
        "belfry.application",
        [["state", "=", "new"]],
        [
            "name",
            "email",
            "kind",
            "verified",
            "request_event",
            "request_author",
            "replies_seen",
            "replies_mailed",
        ],
    )
    rows = [
        r
        for r in rows
        if r.get("request_event")
        and r.get("email")
        and (r.get("verified") or r.get("kind") == "guest")
    ]
    mailer = getattr(svc.odoo, "mailer", None)
    if not rows or mailer is None:
        return 0
    events = _events(svc)
    community = svc.settings.community_name or "the belfry"
    link = f"https://chat.{svc.settings.nip05_domain}/"
    sent = 0
    for r in rows:
        seen = int(r.get("replies_seen") or 0)
        news = [
            e
            for e in _comments(events, str(r["request_event"]))
            if e["pubkey"] != r.get("request_author") and int(e.get("created_at") or 0) > seen
        ]
        if not news or now - int(r.get("replies_mailed") or 0) < MAIL_SECONDS:
            continue
        names = _names(svc, r, {e["pubkey"] for e in news})
        n = len(news)
        lines = [f"Hello {r.get('name') or ''},".replace(" ,", ",")]
        for e in news[:10]:
            words = " ".join(str(e.get("content") or "").split())
            lines.append(f"{names.get(e['pubkey']) or UNKNOWN}: {words[:500]}")
        if n > 10:
            lines.append(f"… and {n - 10} more.")
        try:
            mailer.send(
                str(r["email"]),
                f"{n} new {'reply' if n == 1 else 'replies'} to your request to join {community}",
                lines,
                button=(link, "Read and answer"),
                footer="You get this because you asked to join " + community + ".",
            )
        except Exception as exc:  # noqa: BLE001 — the next round
            log.warning("join requests: replies of request %s not mailed: %s", r["id"], exc)
            continue
        svc.odoo.write(
            "belfry.application",
            [r["id"]],
            {"replies_mailed": now, "replies_seen": max(int(e["created_at"]) for e in news)},
        )
        sent += 1
    return sent


def round(svc: Services) -> None:  # noqa: A001 — the service's round (followers.membership_round)
    """What is done behind the requests, every few minutes: outcomes not written yet, people
    still standing in the group, members' replies to mail."""
    if not on(svc):
        return
    for job in (outcomes, leave_again, mail_replies):
        try:
            job(svc)
        except Exception as exc:  # noqa: BLE001 — the next round
            log.warning("join requests: %s failed: %s", job.__name__, exc)


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    from . import retries
    from .holder_invites import authenticate

    @app.post("/api/apply/comment")
    @retries.repeatable
    async def apply_comment(request: Request) -> JSONResponse:
        s: Services = request.app.state.services
        raw = await request.body()
        key = authenticate(
            s,
            request.app.state.api_seen,
            request.headers.get("authorization"),
            "POST",
            "/api/apply/comment",
            raw,
        )
        if not own(s):
            raise ApiError(409, "unsupported", "Applying here needs the belfry's own register.")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise ApiError(400, "invalid_json", "Send a JSON object.")
        await retries.begin(request, key, body)  # a repeat is answered, not posted twice
        out = await run_in_threadpool(comment, s, key, body)
        return JSONResponse(out, headers=NO_STORE)
