"""Extra passes to give away (docs/sales.md §16).

A buyer pays once for their own ticket and for extra passes (``POST /checkout`` with
``items``). The order has several lines (sales.lines_of); its total is their sum. Once the
order is paid, each extra pass is a single-use invite code (table ``gift_invites`` in
sales.sqlite, looked up by the code's hash). Whoever opens the link enters a name and an
address and gets that pass with nothing to pay (``POST /checkout`` with ``invite``): an order
of its own, total 0, admitted like any ticket's buyer with ``["paid", "gift"]``.

- Extras take no place when bought; a place is taken when a code is used (409 ``sold_out``
  then). An unused code stays a donation: nothing is refunded.
- ``"day"``: any one of the sales setting ``day_tickets`` (same price), chosen by whoever uses
  the code.
- A code of a test order (a tester's, docs/sales.md §9) admits as a test: ``["test", "1"]``, no
  place.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from typing import Any
from urllib.parse import quote

from . import events, sales, ticketsales
from .core import Services

log = logging.getLogger(__name__)

DAY = "day"
LINE_MAX = 50  # passes per line
EXTRAS_MAX = 50  # passes to give away in one order
CODE_LEN = 12  # from sales.CODE_ALPHABET (32 letters and digits, none alike): 60 bits
INVITE_RE = re.compile(r"^[A-Z0-9]{10,40}$")
LOOKUPS = sales.Limiter(60, 60)  # GET /checkout/invite/<code>, per IP


def norm(code: Any) -> str:
    return re.sub(r"[\s-]", "", str(code or "")).upper()[:40]


def _hash(code: str) -> str:
    return hashlib.sha256(b"belfry-gift:" + code.encode()).hexdigest()


def _new_code() -> str:
    return "".join(secrets.choice(sales.CODE_ALPHABET) for _ in range(CODE_LEN))


def day_tickets(svc: Services) -> list[str]:
    return list(sales.settings(svc)["day_tickets"])


# ── buying ──────────────────────────────────────────────────────────────────────────────────
def _load(svc: Services, d: str) -> ticketsales.Wanted | None:
    from .holder_invites import ApiError

    try:
        return ticketsales._load(svc, d)
    except Exception as exc:  # noqa: BLE001 — the relay
        from . import retries

        log.warning("gifts: a ticket could not be read: %s", type(exc).__name__)
        retries.soft(exc)
        raise ApiError(503, "unavailable", "The event can't be read just now.") from exc


def _price_key(t: events.Ticket) -> tuple[str, str, str, bool]:
    return (str(sales.cents(t.amount)), t.currency, str(t.vat or ""), bool(t.vat_included))


def day_source(svc: Services) -> ticketsales.Wanted:
    """The day ticket whose price an "any day" pass is sold at: the first of ``day_tickets``
    that the checkout sells now. Every day ticket on sale must have that same price."""
    from .holder_invites import ApiError

    days = day_tickets(svc)
    if not days:
        raise ApiError(409, "no_day_tickets", "Passes for any day are not sold here.")
    currency = sales.settings(svc)["currency"]
    sellable = []
    for d in days:
        w = _load(svc, d)
        if w is not None and ticketsales._why_not(svc, w.ev, w.t, currency) is None:
            sellable.append(w)
    if not sellable:
        raise ApiError(409, "not_on_sale", "No day ticket is on sale now.")
    first = _price_key(sellable[0].t)
    if any(_price_key(w.t) != first for w in sellable[1:]):
        raise ApiError(409, "day_prices", "The day tickets don't all have the same price.")
    return sellable[0]


def parse(
    svc: Services, data: dict[str, Any], own: ticketsales.Wanted | None
) -> list[dict[str, Any]]:
    """The body's ``items``, checked: [(ticket, count, Wanted, name)] as dicts, the same ticket
    named twice added up. [] when there are none."""
    from .holder_invites import ApiError

    raw = data.get("items")
    if raw is None or raw == []:
        return []
    if not isinstance(raw, list):
        raise ApiError(422, "invalid", 'items: a list of {"ticket", "count"}.')
    counts: dict[str, int] = {}
    for it in raw:
        if not isinstance(it, dict) or not isinstance(it.get("ticket"), str):
            raise ApiError(422, "invalid", 'items: a list of {"ticket", "count"}.')
        n = it.get("count")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= LINE_MAX:
            raise ApiError(422, "invalid", f"items: count is 1 to {LINE_MAX}.")
        d = it["ticket"].strip()
        if not d or len(d) > 100:
            raise ApiError(422, "invalid", 'items: ticket is a ticket\'s id or "day".')
        counts[d] = counts.get(d, 0) + n
    if sum(counts.values()) > EXTRAS_MAX:
        raise ApiError(422, "invalid", f"At most {EXTRAS_MAX} passes to give away.")
    out = []
    for d, n in counts.items():
        if d == DAY:
            w = day_source(svc)
            name = f"{w.t.title} (any day)"[:200]
        else:
            w = ticketsales.find(svc, d)
            name = ticketsales.name(w)
        out.append({"ticket": d, "count": n, "wanted": w, "name": name})
    # the tickets named are of one event ("day" passes go with any: their links take the
    # order's event, docs/sales.md §16)
    if len({it["wanted"].ev.d for it in out if it["ticket"] != DAY}) > 1:
        raise ApiError(422, "items_event", "Passes to give away are of one event at a time.")
    return out


def anchor(items: list[dict[str, Any]]) -> ticketsales.Wanted:
    """The ticket an order of passes to give away only (no ``ticket`` of the buyer's own) is
    known by: its event, the switch, the books' product. The first ticket named, else the day
    ticket an "any day" pass is sold at."""
    named = [it for it in items if it["ticket"] != DAY]
    return (named or items)[0]["wanted"]


def only_name(items: list[dict[str, Any]], w: ticketsales.Wanted) -> str:
    """The name of an order of passes to give away only: "3 passes to give away · <event>"."""
    n = sum(it["count"] for it in items)
    what = f"{n} {'pass' if n == 1 else 'passes'} to give away"
    return (f"{what} · {w.ev.title}" if w.ev.title else what)[:200]


def _own_line(own: ticketsales.Wanted, own_unit: int, kind: str) -> dict[str, Any]:
    _n, _g, rate = ticketsales.amounts(own.t)
    return {
        "ticket": own.t.d,
        "d": own.t.d,
        "name": ticketsales.name(own),
        "count": 1,
        "unit": own_unit,
        "vat_rate": float(rate),
        "percent_off": 0,
        "own": True,
        "total": sales.split(own_unit, rate, 0, kind),
    }


def lines(
    own: ticketsales.Wanted | None, own_unit: int, items: list[dict[str, Any]], kind: str
) -> list[dict[str, Any]]:
    """The order's lines: the buyer's own ticket (none when OWN is None: passes to give away
    only), then one per item. ``unit`` in cents as the line is invoiced (a person: with VAT; an
    organisation: before), ``total`` the line's split."""
    out: list[dict[str, Any]] = []
    if own is not None:
        out.append(_own_line(own, own_unit, kind))
    for it in items:
        w = it["wanted"]
        unit = ticketsales.unit(w, kind)
        _n, _g, r = ticketsales.amounts(w.t)
        out.append(
            {
                "ticket": it["ticket"],
                "d": w.t.d,
                "name": it["name"],
                "count": it["count"],
                "unit": unit,
                "vat_rate": float(r),
                "percent_off": 0,
                "own": False,
                "total": sales.split(unit * it["count"], r, 0, kind),
            }
        )
    return out


def total_of(ls: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "net": sum(x["total"]["net"] for x in ls),
        "vat": sum(x["total"]["vat"] for x in ls),
        "gross": sum(x["total"]["gross"] for x in ls),
        "percent_off": 0,
    }


def items_answer(o: dict[str, Any]) -> list[dict[str, Any]]:
    """The passes to give away of an order. ``unit`` is the full price; with an event's code
    (evcodes.py) a line also says ``off``, what came off each unit (``total`` is paid)."""
    out = []
    for x in o.get("lines") or []:
        if x.get("own"):
            continue
        y = {
            "ticket": x["ticket"],
            "count": x["count"],
            "unit": sales.euros(x["unit"]),
            "vat": x["vat_rate"],
            "total": sales.euros(x["total"]["gross"]),
        }
        if x.get("off"):
            y["off"] = sales.euros(x["off"])
        out.append(y)
    return out


# ── the codes, once paid ────────────────────────────────────────────────────────────────────
def make(svc: Services, o: dict[str, Any]) -> int:
    """One single-use code per extra pass of a paid order. Idempotent: a code is made once per
    (order, n), whatever paid signal comes again. Returns how many were made now."""
    if not o.get("extras") or o.get("state") not in ("paid", "active"):
        return 0
    st = sales.store(svc)
    made = 0
    with st.tx() as db:
        have = {r["n"] for r in st.invites_of(o["id"], db)}
        n = 0
        for x in o.get("lines") or []:
            if x.get("own"):
                continue
            for _ in range(int(x["count"])):
                if n not in have:
                    code = _new_code()
                    while st.invite(_hash(code), db) is not None:
                        code = _new_code()
                    st.put_invite(
                        {
                            "hash": _hash(code),
                            "code": code,
                            "order": o["id"],
                            "n": n,
                            "ticket": x["ticket"],
                            "name": x["name"],
                            "env": sales.env_of(o),
                            "created": sales.iso(sales.now()),
                            "used_at": None,
                            "used_by": None,
                            "redeemed": None,
                        },
                        db,
                    )
                    made += 1
                n += 1
    if made:
        log.info("gifts: order %s: %d passes to give away", o["id"], made)
    return made


def ensure(svc: Services, o: dict[str, Any]) -> None:
    """``make``, never raising (a paid signal goes on; the next one, or the activation, makes
    what is missing)."""
    try:
        make(svc, o)
    except Exception as exc:  # noqa: BLE001
        log.warning("gifts: order %s: codes not made yet: %s", o.get("id"), type(exc).__name__)


def url_of(svc: Services, row: dict[str, Any], o: dict[str, Any]) -> str:
    """The console's checkout template filled for a code: ``{link}`` the event's address (an
    "any day" pass: the buyer's own event), ``{id}`` the ticket's d tag ("day"), ``{invite}``
    the code; a template without ``{invite}`` gets ``invite=<code>`` added. "" without one."""
    template = sales.settings(svc)["checkout_url"]
    if not template:
        return ""
    evd = o.get("event") if row["ticket"] == DAY else row["ticket"].partition(":")[0]
    url = (
        template.replace("{link}", quote(ticketsales.link(svc, evd or ""), safe=""))
        .replace("{id}", quote(row["ticket"], safe=""))
        .replace("{invite}", quote(row["code"], safe=""))
    )
    if "{invite}" not in template:
        url += ("&" if "?" in url else "?") + "invite=" + quote(row["code"], safe="")
    return url


def invites_answer(svc: Services, o: dict[str, Any]) -> list[dict[str, Any]]:
    """``invites`` of ``GET /checkout/<order>``, for its buyer, once paid."""
    if not o.get("extras") or o["state"] not in ("paid", "active"):
        return []
    return [
        {
            "code": r["code"],
            "ticket": r["ticket"],
            "url": url_of(svc, r, o) or None,
            "used": bool(r.get("used_at")),
            "used_at": r.get("used_at"),
        }
        for r in sales.store(svc).invites_of(o["id"])
    ]


def of_event(svc: Services, evd: str, key: str) -> list[dict[str, Any]]:
    """``me.gifts`` of ``GET /events/<link>``: what ``of_account`` says of the account KEY, for
    the event EVD only, and what KEY itself ordered. Nothing is asked of the register for an
    event nobody bought passes to give away for."""
    paid = sales.store(svc).orders(("paid", "active"))
    if not any(o.get("extras") and o.get("event") == evd for o in paid):
        return []
    acct = sales.account_of(svc, key)
    return of_account(svc, acct["partner"] if acct else 0, key, evd)


def of_account(
    svc: Services, partner: int, key: str = "", evd: str | None = None
) -> list[dict[str, Any]]:
    """``gifts`` of ``GET /site/me``: the paid orders on the account PARTNER that have passes to
    give away, newest first, each with its links (``invites_answer``) and names. An order that
    is on no account (bought with a browser key, passes to give away only) is in nobody's.
    With KEY, also the orders that key signed; with EVD, one event's only."""
    out = []
    for o in sales.store(svc).orders(("paid", "active")):
        mine = (partner and o.get("partner_id") == partner) or (key and o.get("key") == key)
        if not o.get("extras") or not mine or (evd is not None and o.get("event") != evd):
            continue
        names = [r["name"] for r in sales.store(svc).invites_of(o["id"])]
        invites = [
            {**r, "ticket_title": n} for r, n in zip(invites_answer(svc, o), names, strict=True)
        ]
        if invites:
            out.append(
                {
                    "order": o["id"],
                    "created": o["created"],
                    "event_link": ticketsales.link(svc, o.get("event") or ""),
                    "event_title": o.get("event_title") or "",
                    "test": sales.env_of(o) == "test",
                    "invites": invites,
                }
            )
    return out


def mail_lines(svc: Services, o: dict[str, Any]) -> list[str]:
    """The receipt's part about the passes to give away: one line per code."""
    rows = invites_answer(svc, o)
    if not rows:
        return []
    names = {r["n"]: r["name"] for r in sales.store(svc).invites_of(o["id"])}
    out = [
        f"Your {len(rows)} {'pass' if len(rows) == 1 else 'passes'} to give away: each link "
        "below works once, for one person, who enters their name and address and has "
        "nothing to pay."
    ]
    for i, r in enumerate(rows):
        out.append(f"{names.get(i) or r['ticket']}: {r['url'] or 'code ' + r['code']}")
    return out


# ── a code, seen by whoever has it ──────────────────────────────────────────────────────────
def _row(svc: Services, code: Any) -> tuple[dict[str, Any], dict[str, Any]] | None:
    c = norm(code)
    if not INVITE_RE.match(c):
        return None
    st = sales.store(svc)
    r = st.invite(_hash(c))
    if r is None:
        return None
    o = st.order(r["order"])
    if o is None or o["state"] not in ("paid", "active"):
        return None
    return r, o


def public(svc: Services, code: Any) -> dict[str, Any]:
    """``GET /checkout/invite/<code>``: what the code gives, and the buyer's first name only."""
    from .holder_invites import ApiError

    got = _row(svc, code)
    if got is None:
        raise ApiError(404, "unknown_invite", "No such invitation.")
    r, o = got
    day = r["ticket"] == DAY
    evd = o.get("event") if day else r["ticket"].partition(":")[0]
    first = " ".join(str(o.get("name") or "").split()).split(" ")[0]
    return {
        "ticket": r["ticket"],
        "event": ticketsales.link(svc, evd or "") if evd else None,
        "title": r.get("name") or "",
        "day": day,
        "used": bool(r.get("used_at")),
        "from": first if first and "@" not in first else "",
    }


# ── using a code ────────────────────────────────────────────────────────────────────────────
def redeem(svc: Services, key: str, data: dict[str, Any], ip: str = "") -> tuple[dict, int]:
    """``POST /checkout`` with ``invite``: the pass, with nothing to pay. ``pay``, ``billing``,
    ``code`` and the like are ignored. The code is taken under the same transaction that makes
    the order: two tries at once, one wins (the other: 409 ``invite_used``, or, for the same
    key, the first one's order again)."""
    from .holder_invites import ApiError

    if data.get("items"):
        raise ApiError(422, "items_with_code", "Passes to give away can't go with an invitation.")
    if data.get("code"):
        # one reduction per order (docs/sales.md §18.5): a pass given away takes no code
        from . import evcodes

        c = sales.store(svc).code(sales.norm_code(data["code"]))
        if c is None or c.get("revoked") or c.get("state") == "deleted":
            evcodes.refuse("unknown_code")
        evcodes.refuse("not_combinable")
    got = _row(svc, data.get("invite"))
    if got is None:
        raise ApiError(404, "unknown_invite", "No such invitation.")
    r, src = got
    st = sales.store(svc)

    def mine(row: dict[str, Any]) -> tuple[dict, int] | None:
        """A code already used: the same key asking again gets its order back."""
        ro = st.order(row.get("redeemed") or "") if row.get("redeemed") else None
        if ro is not None and ro["key"] == key:
            return sales.answer(svc, ro, key), 200
        return None

    if r.get("used_at"):
        again = mine(r)
        if again:
            return again
        raise ApiError(409, "invite_used", "This invitation was used already.")
    d = str(data.get("ticket") or "").strip()
    if r["ticket"] == DAY:
        if d not in day_tickets(svc):
            raise ApiError(409, "invite_ticket", "Pick one of the days.")
    elif d != r["ticket"]:
        raise ApiError(409, "invite_ticket", "This invitation is for another ticket.")
    w = _load(svc, d)
    if w is None:
        raise ApiError(409, "not_on_sale", "This ticket is not offered any more.")
    if w.ev.status == "cancelled" or w.ev.ended():
        raise ApiError(409, "event_over", "This event is over or cancelled.")
    if not w.t.on_sale:
        raise ApiError(409, "not_on_sale", "This ticket is not on sale now.")
    name = " ".join(str(data.get("name") or "").split())[:100]
    email = str(data.get("email") or "").strip()
    if not sales.EMAIL.match(email) or len(email) > 254:
        raise ApiError(422, "invalid_email", "That is not an e-mail address.")
    acct = sales.account_of(svc, key)
    if acct and not acct["verified"] and acct["pending"] and acct["pending"] != email.lower():
        raise ApiError(
            409, "email_mismatch", "Use the address this account was made with, or confirm it."
        )
    env = sales.env_of(src)
    ticketsales.check(svc, w, key, env, None, acct, switch=False)
    erase = sales.erase_flag(data)
    public_name = sales.public_name_flag(data)
    ipt = sales.ip_tag(svc, ip)
    with sales._checkout_lock:
        if env == "live":
            lft = ticketsales.left_now(svc, w)
            if lft is not None and lft <= 0:
                raise ApiError(409, "sold_out", "Sold out.")
        oid = "o_" + "".join(
            secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(16)
        )
        created = sales.now()
        _n, _g, rate = ticketsales.amounts(w.t)
        o = {
            "id": oid,
            "key": key,
            "ip": ipt,
            "product": ticketsales.PREFIX + w.t.d,
            "tier": "ticket",
            "role": None,
            "valid_from": None,
            "valid_until": None,
            "product_name": ticketsales.name(w),
            "unit": 0,
            "vat_rate": float(rate),
            "name": name or email.split("@")[0],
            "email": email,
            "code": None,
            "offer": None,
            "gift_of": r["hash"],  # the code's row (never the code itself)
            "gift_from": src["id"],
            "pay": "card",
            "billing": {"kind": "person"},
            "vat_valid": False,
            "return_url": None,
            "erase_after_event": erase,
            "erase_after_event_at": sales.iso(created) if erase else None,
            "public_name": public_name,
            "total": {"net": 0, "vat": 0, "gross": 0, "percent_off": 0},
            "state": "pending",
            "step": "activate",
            "books": "none",
            "reference": None,
            "created": sales.iso(created),
            "hold_until": None,
            "account": acct["partner"] if acct else None,
            "partner_id": acct["partner"] if acct else None,
            "env": env,
            "pass_id": None,
            "invoice": {},
            "history": [],
            "stripe": {},
            "flags": [],
            "tries": {},
            "error": None,
            **ticketsales.order_fields(w),
        }
        with st.tx() as db:
            now_r = st.invite(r["hash"], db)
            if now_r is None:
                raise ApiError(404, "unknown_invite", "No such invitation.")
            if now_r.get("used_at"):
                taken = now_r
            else:
                taken = None
                now_r.update(used_at=sales.iso(created), used_by=key, redeemed=oid)
                st.put_invite(now_r, db)
                st.put_order(o, db)
        if taken is not None:
            again = mine(taken)
            if again:
                return again
            raise ApiError(409, "invite_used", "This invitation was used already.")
    log.info(
        "gifts: order %s: a pass given by order %s taken (%s)", oid, src["id"], sales.mask(email)
    )
    sales.advance(svc, oid, first=True)
    return sales.answer(svc, st.order(oid) or o, key), 201


def from_name(svc: Services, o: dict[str, Any]) -> str:
    """The first name of whoever gave the pass of a gift's order ("" when not known)."""
    src = sales.store(svc).order(o.get("gift_from") or "") if o.get("gift_from") else None
    first = " ".join(str((src or {}).get("name") or "").split()).split(" ")[0]
    return first if first and "@" not in first else ""


def console_rows(svc: Services, o: dict[str, Any]) -> list[dict[str, Any]]:
    return sales.store(svc).invites_of(o["id"]) if o.get("extras") else []


__all__ = [
    "items_answer",
    "invites_answer",
    "make",
    "of_account",
    "parse",
    "public",
    "redeem",
]
