"""Offers that cover several tickets, grants, and a place to stay (docs/stays.md, ONB-87).

What an approval is worth is a list of **grants**. Each grant is one row of sales.py's codes
(bound to the author's key and address, as the personal code of an approved offer always was):
its uses, the lock that counts them, a test order's own count and the use an unpaid order gives
back are the codes' own. What is new is that the author needs no code: an order of theirs for
something a grant covers takes the best one (``own_grant``), and ``GET /events/<link>`` and
``GET /products`` say so beforehand (``discounts``).

A **place to stay** is an offer in kind with ``label: "stay"``, the nights (``days``) and a
``place``. What it is worth comes from the sales setting ``stay_reward`` (never from the code).
Approved, its author becomes a member and the steward of a closed, private group named after
the place (``settle``); what could not be done at once is done by the sales tick (``round``).

The place's ``zip`` is the author's and the admins' alone: it is kept on the offer record and
never written to a relay event, a public answer, a mail to anyone else or a log.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from typing import Any

from . import sales
from .core import Services

log = logging.getLogger(__name__)

TICKETS_MAX = 14  # tickets one offer may list
NIGHTS_MAX = 30
BEDS = ("couch", "room")
NAME_MAX = 60
ZIP_MAX = 12
PEOPLE_MAX = 10
# a group, as the apps know one (ids starting with pod-): it shows under Groups, not as a channel
GROUP_PREFIX = "pod-house-"
REWARD_TICKETS_MAX = 31  # the tickets a night's grant may be used for
RETRY_FAST = 20  # rounds (every 15 minutes) before a house that can't be made waits a day
RETRY_SLOW = 86400


def _bad(message: str) -> Exception:
    from .holder_invites import ApiError

    return ApiError(422, "invalid", message)


def _line(v: Any) -> str:
    """One line of text: no control characters, spaces folded."""
    import unicodedata

    text = "".join(
        " " if ch.isspace() else ch
        for ch in str(v)
        if ch.isspace() or not unicodedata.category(ch).startswith("C")
    )
    return " ".join(text.split())


# ── the request ─────────────────────────────────────────────────────────────────────────────
def ticket_ids(data: dict[str, Any]) -> list[str] | None:
    """The body's ``tickets``: 1 to 14 ticket ids, each once; absent or null → None."""
    v = data.get("tickets")
    if v is None:
        return None
    bad = _bad(f"tickets: 1 to {TICKETS_MAX} ticket ids, each once.")
    if not isinstance(v, list) or not 1 <= len(v) <= TICKETS_MAX:
        raise bad
    if any(not isinstance(d, str) or not d.strip() or len(d) > 100 for d in v):
        raise bad
    ids = [d.strip() for d in v]
    if len(set(ids)) != len(ids):
        raise bad
    return ids


def clean_place(raw: Any) -> dict[str, Any]:
    """The body's ``place``: ``{"name", "bed", "people"?, "zip"?}``; anything else 422."""
    bad = _bad(
        f'place: {{"name": 1 to {NAME_MAX} characters, "bed": "couch" or "room", '
        f'"people": 1 to {PEOPLE_MAX}, "zip": up to {ZIP_MAX} characters}}.'
    )
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
        raise bad
    name = _line(raw["name"])
    if not 1 <= len(name) <= NAME_MAX or raw.get("bed") not in BEDS:
        raise bad
    people = raw.get("people", 1)
    if isinstance(people, bool) or not isinstance(people, int) or not 1 <= people <= PEOPLE_MAX:
        raise bad
    zip_ = raw.get("zip")
    if zip_ is None:
        zip_ = ""
    if not isinstance(zip_, str):
        raise bad
    zip_ = _line(zip_)
    if len(zip_) > ZIP_MAX:
        raise bad
    return {"name": name, "bed": raw["bed"], "people": people, "zip": zip_}


def nights(data: dict[str, Any]) -> list[str]:
    """The nights of a place to stay: sales.offer_days' dates, 1 to 30 of them."""
    days = sales.offer_days(data)
    if not days or len(days) > NIGHTS_MAX:
        raise _bad(f"days: the nights you can host, 1 to {NIGHTS_MAX} dates, YYYY-MM-DD.")
    return days


def is_stay(f: dict[str, Any] | None) -> bool:
    return bool(f) and isinstance(f.get("place"), dict)


def public_place(f: dict[str, Any]) -> dict[str, Any]:
    """The place as everyone may read it: never its zip."""
    p = f["place"]
    return {"name": p["name"], "bed": p["bed"], "people": int(p["people"])}


def person_nights(f: dict[str, Any]) -> int:
    return len(f.get("days") or []) * int(f["place"]["people"])


def place_words(f: dict[str, Any]) -> str:
    """ "Garden house · a room for 2 people · 3 nights" (the public card's line)."""
    p, n = f["place"], len(f.get("days") or [])
    people = int(p["people"])
    return (
        f"{p['name']} · a {p['bed']} for {people} {'person' if people == 1 else 'people'}"
        f" · {n} {'night' if n == 1 else 'nights'}"
    )


# ── the setting: what a place to stay is worth ──────────────────────────────────────────────
class RewardError(ValueError):
    """The setting's text is not a reward rule; ``args[0]`` is a key of salesconsole.MSG."""


def _percent(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 20 <= v <= 100:
        raise RewardError("stay_reward_bad")
    return v


def _ticket_exists(svc: Services, d: Any) -> str:
    from . import ticketsales

    if not isinstance(d, str) or not d.strip():
        raise RewardError("stay_reward_bad")
    try:
        found = ticketsales._load(svc, d.strip())
    except Exception as exc:  # noqa: BLE001 — the relay: nothing is saved unchecked
        log.warning("stays: a reward's ticket could not be read: %s", type(exc).__name__)
        raise RewardError("stay_reward_unread") from exc
    if found is None:
        raise RewardError("stay_reward_unknown")
    return found.t.d


def clean_reward(svc: Services, text: str) -> dict[str, Any] | None:
    """The console's JSON text as the setting ``stay_reward``; "" → None (stays are off).
    ``{"full_from": n, "full": {"percent", "ticket" | "product"}, "night": {"percent",
    "tickets": [ids]}}``: every ticket and the product must exist. RewardError otherwise."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise RewardError("stay_reward_bad") from exc
    if not isinstance(raw, dict) or set(raw) != {"full_from", "full", "night"}:
        raise RewardError("stay_reward_bad")
    full_from, full, night = raw["full_from"], raw["full"], raw["night"]
    if isinstance(full_from, bool) or not isinstance(full_from, int) or not 1 <= full_from <= 300:
        raise RewardError("stay_reward_bad")
    if not isinstance(full, dict) or not isinstance(night, dict):
        raise RewardError("stay_reward_bad")
    if set(full) not in ({"percent", "ticket"}, {"percent", "product"}):
        raise RewardError("stay_reward_bad")
    if set(night) != {"percent", "tickets"}:
        raise RewardError("stay_reward_bad")
    out_full: dict[str, Any] = {"percent": _percent(full["percent"])}
    if "ticket" in full:
        out_full["ticket"] = _ticket_exists(svc, full["ticket"])
    else:
        if not isinstance(full["product"], str) or sales.product(svc, full["product"]) is None:
            raise RewardError("stay_reward_unknown")
        out_full["product"] = full["product"]
    ids = night["tickets"]
    if not isinstance(ids, list) or not 1 <= len(ids) <= REWARD_TICKETS_MAX:
        raise RewardError("stay_reward_bad")
    tickets = [_ticket_exists(svc, d) for d in ids]
    if len(set(tickets)) != len(tickets):
        raise RewardError("stay_reward_bad")
    return {
        "full_from": full_from,
        "full": out_full,
        "night": {"percent": _percent(night["percent"]), "tickets": tickets},
    }


def rule(svc: Services) -> dict[str, Any] | None:
    """The saved rule, when it still has the shape ``clean_reward`` gave it."""
    r = sales.settings(svc).get("stay_reward")
    try:
        ok = (
            isinstance(r, dict)
            and int(r["full_from"]) >= 1
            and int(r["full"]["percent"]) > 0
            and bool(r["full"].get("ticket") or r["full"].get("product"))
            and int(r["night"]["percent"]) > 0
            and bool(r["night"]["tickets"])
        )
    except (KeyError, TypeError, ValueError):
        ok = False
    return r if ok else None


def reward(svc: Services, f: dict[str, Any], percent: int | None = None) -> dict[str, Any] | None:
    """What approving the stay offer F grants, by the setting as it is now (None: stays are
    off). PERCENT: the amount an admin approves instead of the rule's own."""
    r = rule(svc)
    if r is None or not is_stay(f):
        return None
    n = person_nights(f)
    if n >= int(r["full_from"]):
        full = r["full"]
        out: dict[str, Any] = {
            "percent": int(percent or full["percent"]),
            "what": "full",
            "count": 1,
        }
        if full.get("ticket"):
            out["tickets"] = [full["ticket"]]
        else:
            out["product"] = full["product"]
        return out
    return {
        "percent": int(percent or r["night"]["percent"]),
        "what": "night",
        "count": n,
        "tickets": list(r["night"]["tickets"]),
    }


def reward_view(svc: Services, f: dict[str, Any]) -> dict[str, Any] | None:
    """The offer's reward for the API: what was granted once approved, else what an approval
    would grant now."""
    if not is_stay(f):
        return None
    if f.get("state") == "accepted" and isinstance(f.get("reward"), dict):
        return f["reward"]
    if f.get("state") == "declined":
        return None
    try:
        return reward(svc, f)
    except Exception as exc:  # noqa: BLE001 — a hint on an answer
        log.warning("stays: a reward was not read: %s", type(exc).__name__)
        return None


def reward_words(r: dict[str, Any]) -> str:
    """ "100% off the full ticket" / "40% off a day ticket, 3 times"."""
    if r["what"] == "full":
        return f"{r['percent']}% off the full {'pass' if r.get('product') else 'ticket'}"
    n = int(r["count"])
    return f"{r['percent']}% off a day ticket, {'once' if n == 1 else f'{n} times'}"


# ── grants: what an approval is worth ───────────────────────────────────────────────────────
def codes_of(f: dict[str, Any]) -> list[str]:
    """The codes behind an approved offer's grants (one before grants existed)."""
    codes = [c for c in f.get("codes") or [] if isinstance(c, str)]
    if not codes and f.get("code"):
        codes = [f["code"]]
    return codes


def _covers(c: dict[str, Any]) -> tuple[list[str] | None, str | None]:
    """(the ticket ids, the product id) a code is for."""
    if c.get("tickets"):
        return [p.removeprefix("ticket:") for p in c["tickets"]], None
    pid = c.get("product") or ""
    if pid.startswith("ticket:"):
        return [pid.removeprefix("ticket:")], None
    return None, pid or None


def grants(svc: Services, f: dict[str, Any]) -> list[dict[str, Any]]:
    """An approved offer's grants, for its author: never the codes themselves."""
    st = sales.store(svc)
    out = []
    for code in codes_of(f) if f.get("state") == "accepted" else []:
        c = st.code(code)
        if c is None or c.get("revoked"):
            continue
        tickets, product = _covers(c)
        out.append(
            {
                "percent": int(c["percent"]),
                "tickets": tickets,
                "product": product,
                "uses": int(c["uses"]),
                "used": list(c.get("used") or []),
            }
        )
    return out


def redeemed(svc: Services, f: dict[str, Any]) -> bool:
    """Whether orders hold every use of the offer's approval."""
    got = grants(svc, f)
    return bool(got) and all(len(g["used"]) >= g["uses"] for g in got)


def best_code(svc: Services, f: dict[str, Any], pid: str) -> str:
    """The code of offer F to try for PID, for its proven author: the usable one that gives
    most; else one that is used up (the checkout then says ``code_used``); else the first (the
    checkout says ``unknown_code``, as when an approval is for something else)."""
    st = sales.store(svc)
    ranked = []
    for i, code in enumerate(codes_of(f)):
        c = st.code(code)
        why = sales._usable(c, pid, author=True)
        rank = 0 if why is None else (1 if why == "code_used" else 2)
        ranked.append((rank, -int((c or {}).get("percent") or 0), i, code))
    return min(ranked)[3] if ranked else ""


def _own_offers(svc: Services, key: str, email: str) -> list[dict[str, Any]]:
    """The approved offers whose author KEY is: it made them, or it is an account proven with
    the address they were made with (EMAIL: that account's proven address, "" when none)."""
    email = (email or "").strip().lower()
    return [
        f
        for f in sales.store(svc).offers(state="accepted")
        if f["key"] == key or (email and f.get("email", "").strip().lower() == email)
    ]


def own_grant(
    svc: Services, key: str, pid: str, email: str = "", ignore: set[str] | tuple = ()
) -> str:
    """The code of the best unused grant KEY's own approved offers hold for PID ("" when
    none). EMAIL: the proven address of KEY's account. Only ever the author's own: someone who
    knows a request's number or id gets nothing here. IGNORE: orders about to give way to the
    one being made, whose use of a grant comes back (upgrades.py)."""
    st = sales.store(svc)
    best: tuple[int, str] | None = None
    for f in _own_offers(svc, key, email):
        for code in codes_of(f):
            c = st.code(code)
            if c is None or c.get("offer") != f["id"]:
                continue
            if sales._usable(c, pid, author=True, ignore=ignore) is None:
                percent = int(c["percent"])
                if best is None or percent > best[0]:
                    best = (percent, code)
    return best[1] if best else ""


def request_number(svc: Services, f: dict[str, Any]) -> int | None:
    """The public number of the offer's thread, when it has one."""
    if not f.get("card") or not f.get("channel"):
        return None
    st = sales.store(svc)
    n = st.request_number(f["channel"], f["card"])
    if n is None:
        try:  # numbers are given when the list is read: read it once
            from . import webrequests

            webrequests.snapshot(svc)
        except Exception as exc:  # noqa: BLE001 — the number is a courtesy
            log.info("stays: the requests were not read: %s", type(exc).__name__)
        n = st.request_number(f["channel"], f["card"])
    return n


def discounts(svc: Services, key: str | None) -> dict[str, dict[str, Any]]:
    """Per product id (a ticket: ``ticket:<d>``): ``{"percent", "request"}`` of the best unused
    grant of KEY's own offers. {} for nobody, and when the sales side can't be read."""
    if not key:
        return {}
    try:
        if not sales.own(svc):
            return {}
        acct = sales.account_of(svc, key)
        email = acct["email"] if acct and acct["verified"] else ""
        st = sales.store(svc)
        out: dict[str, dict[str, Any]] = {}
        for f in _own_offers(svc, key, email):
            number: int | None | bool = False  # read once per offer, when a grant is open
            for code in codes_of(f):
                c = st.code(code)
                if c is None or c.get("revoked") or c.get("offer") != f["id"]:
                    continue
                if len(c.get("used") or []) >= int(c["uses"]):
                    continue
                if number is False:
                    number = request_number(svc, f)
                pids = c.get("tickets") or ([c["product"]] if c.get("product") else [])
                for pid in pids:
                    if pid not in out or int(c["percent"]) > out[pid]["percent"]:
                        out[pid] = {"percent": int(c["percent"]), "request": number}
        return out
    except Exception as exc:  # noqa: BLE001 — the event or the products still show
        log.warning("stays: discounts not read: %s", type(exc).__name__)
        return {}


def grant(svc: Services, f: dict[str, Any], percent: int, by: str) -> list[str]:
    """The codes of the grants an approval of F at PERCENT makes (docs/stays.md §2): one per
    listed ticket (once each); a host's reward (one over its tickets, person-nights times, or
    one on the full pass); else the one of before, on the offer's ticket or product."""
    from .holder_invites import ApiError

    common = {
        "note": f"Offer from {f['name']}",
        "by": by,
        "offer": f["id"],
        "bound_key": f["key"],
        "bound_email": f["email"],
    }
    if is_stay(f):
        r = reward(svc, f, percent)
        if r is None:
            raise ApiError(409, "stays_off", "This belfry has no reward for a place to stay set.")
        if r.get("product"):
            made = sales.make_codes(svc, percent, r["product"], 1, 1, **common)
        elif r["what"] == "full":
            made = sales.make_codes(
                svc,
                percent,
                None,
                1,
                1,
                ticket=r["tickets"][0],
                ticket_name="Full ticket (a place to stay)",
                **common,
            )
        else:
            made = sales.make_codes(
                svc,
                percent,
                None,
                int(r["count"]),
                1,
                tickets=r["tickets"],
                ticket_name="Day tickets (a place to stay)",
                **common,
            )
        f["reward"] = r
        return [c["code"] for c in made]
    listed = f.get("ticket_list") or []
    if len(listed) > 1:
        out = []
        for row in listed:
            name = f"{row.get('ticket_title') or 'Ticket'} · {row.get('event_title') or 'Event'}"
            out += sales.make_codes(
                svc, percent, None, 1, 1, ticket=row["ticket"], ticket_name=name, **common
            )
        return [c["code"] for c in out]
    made = sales.make_codes(
        svc,
        percent,
        f.get("product"),
        1,
        1,
        ticket=f.get("ticket"),  # a ticket's offer: a code for that ticket alone
        ticket_name=sales.offer_what(f) if f.get("ticket") else "",
        **common,
    )
    return [c["code"] for c in made]


# ── approved: a member, and the steward of their house ──────────────────────────────────────
_house_lock = threading.Lock()


class Later(Exception):
    """A step could not be done now: the round tries again."""


def _account(svc: Services, f: dict[str, Any]) -> str:
    """The key of the account the author asked with: the one their thread was posted by, else
    the one that signed the request, else the account of the address they proved (made now, as
    a thread from the web makes one)."""
    from . import webthreads

    for key in (f.get("account"), f["key"]):
        if key and sales.account_of(svc, key) is not None:
            return key
    me = webthreads.web_identity(svc, f["channel"], f["name"], f["email"])
    if me is None or not me.get("pubkey"):
        raise Later("no account")
    return str(me["pubkey"])


def _new_group() -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return GROUP_PREFIX + "".join(secrets.choice(alphabet) for _ in range(6))


def _exists(svc: Services, group: str) -> bool:
    """Whether the relay has the group already (its creation, or its metadata)."""
    from . import events

    for kind, name in ((9007, "h"), (39000, "d")):
        found = events.groups(svc, [{"kinds": [kind], "#" + name: [group]}], seconds=0)
        if any(e.get("kind") == kind and events.tag(e, name) == group for e in found):
            return True
    return False


def _make_group(svc: Services, f: dict[str, Any], group: str, pubkey: str) -> None:
    """The house's group on the relay, by the groups key for its steward: closed and private
    (only invited people; encrypted by the apps), never announced anywhere. Each step may be
    repeated: a second run finishes what the first left."""
    from . import events

    by = ["by", pubkey]
    access = [["closed"], ["private"]]
    if not _exists(svc, group) and not events.publish(svc, 9007, [["h", group], *access, by]):
        raise Later("relay")
    meta = [
        ["h", group],
        ["name", f["place"]["name"]],
        ["about", ""],
        *access,
        ["house", "1"],
        by,  # no tag naming the request: a private group's metadata is readable by members
    ]
    if not events.publish(svc, 9002, meta):
        raise Later("relay")
    tags = [["h", group], ["p", pubkey, "admin"], ["role", "admin"], by]
    if f.get("name"):
        tags.append(["name", f["name"]])
    if not events.publish(svc, 9000, tags):
        raise Later("relay")


def group_url(svc: Services, f: dict[str, Any]) -> str | None:
    """The chat's link to the house's group, once it is made. For the author alone."""
    h = f.get("house") or {}
    if not is_stay(f) or not h.get("made") or not h.get("group"):
        return None
    from .followers import chat_link

    return chat_link(svc, h["group"]) or None


def settle(svc: Services, fid: str) -> bool:
    """After a stay offer's approval: its author is a member (the path a guest takes to become
    one on the same key) and the steward of their house's group. Every step is recorded on the
    offer before the next, and the group's id before anything is published: a second run makes
    nothing twice. True when nothing is left to do; raises when a step has to wait."""
    from . import roles
    from .places import member_key

    st = sales.store(svc)
    with _house_lock:
        f = st.offer(fid)
        if f is None or f.get("state") != "accepted" or not is_stay(f):
            return True
        h = dict(f.get("house") or {})
        if h.get("done"):
            return True

        def save(**vals: Any) -> None:
            h.update(vals)
            st.update_offer(fid, house=dict(h))

        if not h.get("pubkey"):
            save(pubkey=_account(svc, f))
        pubkey = h["pubkey"]
        if not h.get("member"):
            if member_key(svc, pubkey) is None:
                roles.make_member(svc, pubkey, roles.default_role(svc), 0)
            save(member=True)
        if not h.get("group"):
            save(group=_new_group())
        if not h.get("made"):
            _make_group(svc, f, h["group"], pubkey)
            save(made=True)
        save(done=True, error=None)
        log.info("stays: offer %s: its author is a member and the steward of their house", fid)
    sales._requests_changed()
    return True


def try_settle(svc: Services, fid: str) -> bool:
    """``settle``, never raising: a failure is counted on the offer for the round."""
    try:
        return settle(svc, fid)
    except Exception as exc:  # noqa: BLE001 — the approval stands; the round tries again
        why = getattr(exc, "error", None) or type(exc).__name__
        log.warning("stays: offer %s: its house waits: %s", fid, why)
        st = sales.store(svc)
        f = st.offer(fid) or {}
        h = dict(f.get("house") or {})
        h.update(tries=int(h.get("tries") or 0) + 1, error=str(why)[:60], tried_at=int(time.time()))
        st.update_offer(fid, house=h)
        return False


def round(svc: Services) -> int:  # noqa: A001 — the sales tick's job, named like the others
    """The sales tick: approved stay offers whose member or group is still to make. Never given
    up: every round at first, once a day after RETRY_FAST failures."""
    from . import salesmail

    n = 0
    for f in sales.store(svc).offers(state="accepted"):
        h = f.get("house") or {}
        if not is_stay(f) or h.get("done"):
            continue
        if int(h.get("tries") or 0) >= RETRY_FAST:
            if time.time() - int(h.get("tried_at") or 0) < RETRY_SLOW:
                continue
        if try_settle(svc, f["id"]):
            n += 1
            # the approval mail left without the group's link: it follows
            salesmail.queue(svc, "stay_house", f["id"], f["email"])
    return n
