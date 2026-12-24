"""Event tickets sold through the checkout (docs/sales.md §10, docs/checkin.md "Ticket prices").

A ticket type with a price (a kind 30402 of an event, events.py) is bought with
``POST /api/v1/checkout {"ticket": "<its d tag>", …}`` and paid like a product: by card
(Stripe) or against an invoice (Odoo). The order is an ordinary sales order (sales.py: states,
holds, the tick, testers' test orders); what differs is here:

- the price is the ticket's own, now (``events.price_of``), with its ``vat`` tag;
- the places are the ticket's ``quantity``, less the people who hold it and the unpaid orders
  that hold one;
- a paid order opens **no membership pass**: the buyer is admitted to the event, the way a host
  approving their application admits them (the event group's 9000 with ``["paid", "paid"]`` and
  the ``ticket`` tag, by the groups key). Someone with no account gets what a guest of the
  event gets (a contact, a guest pass of the event's group, an account in the signer), with
  the checkout's rule for the address: unproven until confirmed.

Off until an admin turns it on in the console (setting ``tickets``); a tester's test order goes
through while it is off.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import quote, urlparse

from . import events, sales
from .core import Services, m2o_id

log = logging.getLogger(__name__)

PREFIX = "ticket:"  # an order's ``product`` for a ticket: never a product's id (no colon there)
HOLDING = ("pending", "invoiced", "paid")  # an order that holds a place and admitted nobody yet
URL_OK = re.compile(r"^https://[A-Za-z0-9._~!$&'()*+,;=:@%/?{}-]+$")


@dataclass
class Wanted:
    ev: events.Event
    t: events.Ticket


# ── settings ────────────────────────────────────────────────────────────────────────────────
def on(svc: Services) -> bool:
    """The console's switch "Sell event tickets through the checkout"."""
    return bool(sales.settings(svc)["tickets"])


def odoo_product(st: dict[str, Any]) -> int | None:
    """The Odoo product a ticket's invoice line uses: the one picked for tickets, else the
    server's fallback (``ACCOUNTING_PRODUCTS``: ``ticket`` or ``*``), else the product every
    Belfry product is invoiced as when they all share one."""
    picked = set((st.get("odoo_products") or {}).values())
    fallback = st.get("fallback_products") or {}
    got = (
        st.get("ticket_product")
        or fallback.get("ticket")
        or fallback.get("*")
        or (next(iter(picked)) if len(picked) == 1 else None)
    )
    return int(got) if got else None


def tax_ok(st: dict[str, Any], vat: bool = True, kind: str | None = None) -> bool:
    """Whether the VAT tax this sale's invoice line needs is picked. A ticket that states no
    VAT (no ``vat`` tag) needs none: its line then carries no tax unless one is picked. KIND:
    the buyer's billing kind when known (an organisation: the tax on top; else the one in the
    price)."""
    if not vat:
        return True
    return bool(st["tax_excluded"] if kind == "organisation" else st["tax_included"])


def can_sell(svc: Services, env: str = "live", vat: bool = True, kind: str | None = None) -> bool:
    """Tickets can be paid in ENV (the switch is asked apart): a way to pay, and, when ENV has
    an Odoo connected, what the invoice needs. Without Odoo the buyer gets Belfry's receipt
    (sales.booked). The Odoo product is never what is missing: with none picked Belfry finds or
    makes one ("Event ticket") at the first sale (``prepare``), unless Odoo refused that. VAT,
    KIND: see ``tax_ok``."""
    if not (sales.card_ready(svc, env) or sales.bank_ready(svc)):
        return False
    if sales.invoicing(svc, env) != "odoo":
        return True
    st = sales.settings(svc, env)
    return bool((odoo_product(st) or not st["ticket_product_refused"]) and tax_ok(st, vat, kind))


def missing(svc: Services, env: str = "live", vat: bool = True, kind: str | None = None) -> str:
    """What an admin still has to set before tickets can be sold in ENV, as one sentence naming
    the console's places ("" when nothing is missing). Shown with `test_not_set_up` and
    `cannot_sell`, so the person testing knows which piece it is."""
    st = sales.settings(svc, env)
    where = "Test" if env == "test" else "Production"
    parts = []
    # without Odoo's invoices (none, or the belfry's own PDFs) only a way to pay is needed
    if sales.invoicing(svc, env) == "odoo":
        if not odoo_product(st) and st["ticket_product_refused"]:
            parts.append(
                "Odoo did not let Belfry create the product “Event ticket” (its API key's user "
                "may not create products): create a service product in Odoo and pick it as the "
                f"product event tickets are invoiced as (Plugins → Odoo → {where})"
            )
        if not tax_ok(st, vat, kind):
            which = (
                "VAT for organisations (on top)"
                if kind == "organisation"
                else "VAT for people (price includes it)"
            )
            parts.append(f"pick the tax “{which}” (Plugins → Odoo → {where})")
    if not (sales.card_ready(svc, env) or sales.bank_ready(svc)):
        parts.append(
            f"connect Stripe or Mollie (Plugins → Stripe or Mollie → {where}) or set the bank "
            "account (Sales)"
        )
    if not parts:
        return ""
    return "Still to do in the console: " + "; ".join(parts) + "."


_prepared: dict[str, float] = {}
PREPARE_AGAIN = 300  # after Odoo refused to create the product: asked again at most this often


def prepare(svc: Services, env: str = "live", force: bool = False) -> None:
    """With Odoo connected and no product for event tickets picked, make sure one exists
    (salesodoo.ensure_ticket_product): at the first ticket sale, and when an admin saves the
    Odoo connection or its picks (FORCE). Never raises: a refusal is remembered in the settings
    (``can_sell`` and ``missing`` say so), Odoo not answering is left for the invoice step."""
    from . import salesodoo

    st = sales.settings(svc, env)
    if sales.invoicing(svc, env) != "odoo" or odoo_product(st):
        return
    key = f"{svc.settings.register_path}:{env}"
    if st["ticket_product_refused"] and not force:
        if time.monotonic() - _prepared.get(key, -1e9) < PREPARE_AGAIN:
            return
    _prepared[key] = time.monotonic()
    try:
        salesodoo.ensure_ticket_product(svc, env)
    except sales.Refused:
        pass  # remembered in the settings
    except Exception as exc:  # noqa: BLE001 — Odoo is down: the invoice step asks again
        log.info("ticket sales: no product made sure of in Odoo yet: %s", type(exc).__name__)


def clean_checkout_url(svc: Services, raw: Any) -> str:
    """The console's "Where people buy tickets": a template on the belfry's own domain with
    only the placeholders ``{link}``, ``{id}`` and ``{invite}`` (a pass given away, gifts.py);
    "" = none. ValueError when it is not one."""
    url = str(raw or "").strip()
    if not url:
        return ""
    plain = url.replace("{link}", "x").replace("{id}", "x").replace("{invite}", "x")
    if len(url) > 500 or not URL_OK.match(url) or "{" in plain or "}" in plain:
        raise ValueError("not a template")
    try:
        u = urlparse(plain)
        port = u.port
    except ValueError as exc:
        raise ValueError("not a template") from exc
    host = (u.hostname or "").lower()
    domain = svc.settings.nip05_domain.lower().strip(".")
    if u.scheme != "https" or "@" in u.netloc or port is not None or u.fragment:
        raise ValueError("not a template")
    if not re.fullmatch(r"[a-z0-9.-]+", host) or ".." in host or u.netloc.lower() != host:
        raise ValueError("not a template")
    from . import domains as _names

    # the belfry's domain or an older name of it (docs/domains.md: an address kept from before
    # a move still leads here)
    mine = [domain, *_names.also(svc.settings)]
    if not any(host == d or host.endswith("." + d) for d in mine):
        raise ValueError("not on this domain")
    # the placeholders stand in the path or the query, never in the host
    if "{" in urlparse(url).netloc:
        raise ValueError("not a template")
    return url


def checkout_url(svc: Services, ev: events.Event, t: events.Ticket, template: str = "") -> str:
    """The template filled for one ticket ("" when none is set): ``{link}`` = the event's
    address (its slug, else its id), ``{id}`` = the ticket's d tag, both URL-encoded. An
    ``{invite}`` placeholder (gifts.py) is left out of a ticket's own address."""
    template = template or sales.settings(svc)["checkout_url"]
    if not template:
        return ""
    template = _no_invite(template)
    return template.replace("{link}", quote(events.link_of(svc, ev), safe="")).replace(
        "{id}", quote(t.d, safe="")
    )


def _no_invite(template: str) -> str:
    """The template without its ``{invite}`` placeholder (and the parameter holding it)."""
    if "{invite}" not in template:
        return template
    out = re.sub(r"[?&][^?&#=]*=\{invite\}(?=&|$)", "", template)
    out = out.replace("{invite}", "")
    if "?" not in out and "&" in out:
        out = out.replace("&", "?", 1)
    return out


# ── what a ticket costs and how many are left ───────────────────────────────────────────────
def amounts(t: events.Ticket) -> tuple[int, int, Decimal]:
    """(net, gross, VAT rate) of the ticket's price now, in cents. ``["vat", rate]``: the price
    is before VAT; ``["vat", rate, "included"]``: it includes it; no ``vat`` tag: rate 0, the
    price is the total."""
    return amounts_at(t, sales.cents(t.amount))


def amounts_at(t: events.Ticket, amount: int) -> tuple[int, int, Decimal]:
    """``amounts`` for AMOUNT cents stated the way the ticket states its price (an event code
    takes its reduction off the stated price, then the VAT split follows: docs/sales.md §18.4)."""
    rate = Decimal(t.vat or "0")
    if rate and not t.vat_included:
        net = amount
        gross = net + sales._round(Decimal(net) * rate / 100)
    else:
        gross = amount
        net = sales._round(Decimal(gross) * 100 / (100 + rate))
    return net, gross, rate


def unit(w: Wanted, kind: str) -> int:
    """The order's unit price as sales.split and the invoice line take it: with VAT for a
    person (Odoo's price-included tax), before VAT for an organisation (the tax on top)."""
    net, gross, _rate = amounts(w.t)
    return net if kind == "organisation" else gross


def held(svc: Services) -> Counter:
    """Places held by unpaid (or paid, not yet admitted) orders, per ticket. A tester's test
    orders hold none."""
    return Counter(
        o["ticket"]
        for o in sales.store(svc).orders(HOLDING)
        if o.get("ticket") and sales.env_of(o) == "live" and not sales.gifts_only(o)
    )


def left(t: events.Ticket, ppl: events.People, holds: Counter) -> int | None:
    if t.quantity is None:
        return None
    return max(0, t.quantity - ppl.taken(t.d) - holds[t.d])


def left_now(svc: Services, w: Wanted) -> int | None:
    if w.t.quantity is None:
        return None
    return left(w.t, events.people(svc, w.ev), held(svc))


def full(svc: Services, o: dict[str, Any]) -> bool:
    """Whether an order's ticket has no place left (for the ``oversold`` flag of an order paid
    after it ended). Never raises."""
    try:
        w = _load(svc, o["ticket"])
        lft = left_now(svc, w) if w else None
        return lft is not None and lft <= 0
    except Exception:  # noqa: BLE001 — a flag only
        return False


def _why_not(svc: Services, ev: events.Event, t: events.Ticket, currency: str) -> str | None:
    """Why this ticket is not one the checkout sells, whoever asks (None: it is)."""
    if ev.status == "cancelled" or ev.ended():
        return "event_over"
    if t.implicit or not t.priced:
        return "free"
    if not t.on_sale or not t.amount:
        return "not_on_sale"  # no price now, or a price tag that can't be read
    if t.currency != currency:
        return "currency"
    try:
        if sales.cents(t.amount) <= 0:
            return "free"
    except (ValueError, ArithmeticError):
        return "not_on_sale"
    if t.closed:
        return "needs_application"
    return None


def _members_only(ev: events.Event, t: events.Ticket) -> bool:
    return t.members or ev.visibility == "members"


def fields(
    svc: Services,
    ev: events.Event,
    tks: list[events.Ticket],
    ppl: events.People,
    viewer: str | None,
) -> dict[str, dict[str, Any]]:
    """Per ticket d, for ``GET /events/<link>`` and the public page: ``left`` (places, counting
    the orders that hold one), ``can_pay`` (this viewer could buy it through the checkout now),
    ``checkout_url`` (the console's template filled, when can_pay and one is set) and
    ``upgrade`` (what the viewer would pay with what they hold, upgrades.py; else None)."""
    if not sales.own(svc):
        return {}
    from . import testers, upgrades

    st = sales.settings(svc)
    tester: bool | None = None
    holds_now: upgrades.Holdings | None = None

    def sold(t: events.Ticket) -> bool:
        """The checkout can take this ticket's money: live (the switch), or for a tester in
        the test environment. The tax asked for is the one a person's invoice needs."""
        nonlocal tester
        vat = bool(Decimal(t.vat or "0"))
        if st["tickets"] and can_sell(svc, "live", vat):
            return True
        if not viewer:
            return False
        if tester is None:
            tester = testers.is_tester_key(svc, viewer)
        return tester and can_sell(svc, "test", vat)

    inside: bool | None = None
    holds = held(svc)
    out: dict[str, dict[str, Any]] = {}
    for t in tks:
        lft = left(t, ppl, holds)
        why = _why_not(svc, ev, t, st["currency"])
        if why == "needs_application" and _approved(svc, viewer, t):
            why = None  # the hosts approved the viewer's application: they may pay now
        ok = why is None and (lft is None or lft > 0) and sold(t)
        if ok and t.requires is not None:
            got = events.required(svc, t, viewer)  # only who holds the ticket it needs
            ok = bool(got and got[1])
        if ok and _members_only(ev, t):
            if inside is None:
                inside = bool(viewer) and (viewer in ev.hosts or events.is_member(svc, viewer))
            ok = inside
        url = checkout_url(svc, ev, t, st["checkout_url"]) if ok else ""
        up = None
        if ok and viewer:
            # what they hold can be paid up to this one (upgrades.py, docs/sales.md §22);
            # not before their address is proven
            if holds_now is None:
                priced = [x for x in tks if x.priced]
                acct = sales.account_of(svc, viewer)  # the checkout's own test
                known = bool(acct and acct["verified"])
                holds_now = upgrades.Holdings(svc, viewer, priced if known else [])
            if tester is None:
                tester = testers.is_tester_key(svc, viewer)
            env = "test" if tester else "live"
            up = upgrades.offered(svc, Wanted(ev, t), viewer, env, holds_now)
        out[t.d] = {
            "left": lft,
            "can_pay": bool(ok),
            "checkout_url": url or None,
            "upgrade": up,
        }
    return out


def _approved(svc: Services, key: str | None, t: events.Ticket) -> bool:
    """Whether KEY's application for T is approved (eventapps.py): a ticket that takes an
    application is then sold to them (docs/event-applications.md)."""
    if not key:
        return False
    from . import eventapps

    try:
        return eventapps.approved_for(svc, key, t.d)
    except Exception as exc:  # noqa: BLE001 — not approved then
        log.warning("ticket sales: an application was not read: %s", type(exc).__name__)
        return False


def sells(svc: Services, ev: events.Event, t: events.Ticket, who: str) -> bool:
    """Whether the checkout takes the money of the priced ticket T from WHO once the hosts
    approve their application: the switch (or a tester's test environment), the price in the
    sales currency, on sale now. Places are not counted: a full ticket is paid when one frees
    up. False: the hosts settle it themselves (EV-21)."""
    if not sales.own(svc):
        return False
    st = sales.settings(svc)
    why = _why_not(svc, ev, t, st["currency"])
    if why not in (None, "needs_application"):
        return False
    vat = bool(Decimal(t.vat or "0"))
    if st["tickets"] and can_sell(svc, "live", vat):
        return True
    from . import testers

    return testers.is_tester_key(svc, who) and can_sell(svc, "test", vat)


def can_pay(svc: Services, ev: events.Event, t: events.Ticket, viewer: str | None) -> bool:
    try:
        got = fields(svc, ev, [t], events.people(svc, ev), viewer)
    except Exception:  # noqa: BLE001 — a hint on an error's body
        return False
    return bool(got.get(t.d, {}).get("can_pay"))


# ── the checkout's part ─────────────────────────────────────────────────────────────────────
def _load(svc: Services, d: str) -> Wanted | None:
    evd, sep, _tid = d.partition(":")
    if not sep or not events.D_RE.match(evd) or len(d) > 100:
        return None
    ev = events.load(svc, evd)
    if ev is None:
        return None
    t = next((t for t in events.tickets(svc, ev) if t.d == d), None)
    return Wanted(ev, t) if t is not None else None


def _why_no_offer(ev: events.Event, t: events.Ticket, currency: str) -> str | None:
    """Why nobody can ask for this ticket against a contribution (``POST /offers``): the rules
    of ``_why_not`` but the time. A ticket whose sale has not started can be asked for."""
    if ev.status == "cancelled" or ev.ended():
        return "event_over"
    if t.implicit or not t.priced:
        return "free"
    if t.on_sale and t.amount:
        if t.currency != currency:
            return "currency"
        try:
            if sales.cents(t.amount) <= 0:
                return "free"
        except (ValueError, ArithmeticError):
            pass
    elif t.prices and not any(r.get("currency") == currency for r in t.prices):
        return "currency"
    if t.closed:
        return "needs_application"
    return None


def find(svc: Services, d: str, offer: bool = False, key: str | None = None) -> Wanted:
    """The ticket ``POST /checkout`` names, when the checkout sells it; ApiError otherwise.
    OFFER: the ticket ``POST /offers`` names (it need not be on sale now)."""
    from .holder_invites import ApiError

    if not sales.own(svc):
        raise ApiError(409, "unsupported", "Selling needs the belfry's own register.")
    try:
        w = _load(svc, d.strip())
    except Exception as exc:  # noqa: BLE001 — the relay
        from . import retries

        log.warning("ticket sales: the event could not be read: %s", type(exc).__name__)
        retries.soft(exc)  # POST /offers: 503 relay
        raise ApiError(503, "unavailable", "The event can't be read just now.") from exc
    if w is None:
        raise ApiError(404, "unknown_ticket", "No such ticket.")
    currency = sales.settings(svc)["currency"]
    why = _why_no_offer(w.ev, w.t, currency) if offer else _why_not(svc, w.ev, w.t, currency)
    if why == "needs_application" and not offer and _approved(svc, key, w.t):
        why = None  # KEY's application for it is approved: they pay for it now
    if why:
        status, text = {
            "event_over": (409, "This event is over or cancelled."),
            "free": (409, "This ticket is free: take it on the event's page."),
            "not_on_sale": (409, "This ticket is not on sale now."),
            "currency": (409, "This ticket's price is settled with the hosts, not paid here."),
            "needs_application": (409, "This ticket takes an application."),
        }[why]
        raise ApiError(status, why, text)
    return w


def name(w: Wanted) -> str:
    """The ticket by name: "<ticket> · <event>"."""
    return f"{w.t.title} · {w.ev.title}"[:200]


def as_product(w: Wanted) -> dict[str, Any]:
    """The ticket in the shape the checkout knows a product by. The name is the invoice's and
    Stripe's line: "<ticket> · <event>"."""
    _net, _gross, rate = amounts(w.t)
    return {
        "id": PREFIX + w.t.d,
        "name": name(w),
        "tier": "ticket",
        "role": None,
        "valid_from": None,
        "valid_until": None,
        "vat_rate": float(rate),
        "quantity": w.t.quantity,
        "on_sale": True,
    }


def link(svc: Services, d: str) -> str:
    """An event's address by its d (events.link_of, without reading the event)."""
    return events.store(svc).current_slug(d) or d


def one_day(ev: events.Event) -> str:
    """The event's date as the event page writes one (events.when_text), when the event is on
    one day; "" otherwise."""
    if ev.start is None:
        return ""
    if isinstance(ev.start, dt.datetime):
        tz = events._zone(ev.tz)
        s = ev.start.astimezone(tz)
        if isinstance(ev.end, dt.datetime) and ev.end.astimezone(tz).date() != s.date():
            return ""
        return s.strftime("%A %-d %B %Y")
    if isinstance(ev.end, dt.date) and ev.end != ev.start:
        return ""
    return events.when_text(ev)


def offer_url(svc: Services, f: dict[str, Any]) -> str:
    """Where the author of an approved offer for a ticket goes on: the console's template
    filled for the offer's event and ticket, with ``offer=<id>`` ("" when none is set)."""
    template = sales.settings(svc)["checkout_url"]
    if not template or not f.get("ticket") or not f.get("event"):
        return ""
    url = (
        _no_invite(template)
        .replace("{link}", quote(link(svc, f["event"]), safe=""))
        .replace("{id}", quote(f["ticket"], safe=""))
    )
    return url + ("&" if "?" in url else "?") + "offer=" + quote(f["id"], safe="")


def order_fields(w: Wanted) -> dict[str, Any]:
    return {
        "ticket": w.t.d,
        "event": w.ev.d,
        "event_title": w.ev.title,
        "ticket_title": w.t.title,
    }


def _pubkey_of(svc: Services, partner_id: int) -> str:
    """The key of PARTNER's account: of a member's pass first, else a guest's."""
    rows = [
        r
        for r in svc.odoo.search_read(
            "belfry.pass",
            [["partner_id", "=", int(partner_id)], ["state", "=", "active"]],
            ["keycast_pubkey", "tier"],
        )
        if r.get("keycast_pubkey") and r.get("tier") != "agent"
    ]
    rows.sort(key=lambda r: r.get("tier") == "guest")
    return str(rows[0]["keycast_pubkey"]) if rows else ""


def check(
    svc: Services,
    w: Wanted,
    key: str,
    env: str,
    tester: int | None,
    owner: dict[str, Any] | None,
    switch: bool = True,
    own: bool = True,
    upgrade: bool = False,
) -> None:
    """Whether this buyer may order the ticket: the switch (a tester's test order passes while
    it is off; SWITCH false: an approved offer at 100%, where nothing is sold), members-only
    tickets, one ticket of an event per person. OWN false: passes to give away only
    (gifts.py): nothing is for the buyer, so only the switch counts. UPGRADE: a ticket of the
    event they hold is what the order starts from (upgrades.py), unless it is this very one."""
    from .holder_invites import ApiError

    if switch and env == "live" and not on(svc):
        raise ApiError(409, "tickets_off", "Tickets of events are not sold here yet.")
    if not own:
        return
    if _members_only(w.ev, w.t) and tester is None:
        if not (key in w.ev.hosts or events.is_member(svc, key)):
            raise ApiError(403, "members_only", "This ticket is for members.")
    who = _pubkey_of(svc, tester) if tester is not None else (key if owner else "")
    # a ticket that needs another one: only an account that holds that one (409 requires)
    events.refuse_requires(svc, w.t, who or None)
    held = events.people(svc, w.ev).holders.get(who) if who else None
    if held and not (upgrade and held != w.t.d):
        raise ApiError(409, "already", "You have a ticket for this event already.")
    if upgrade:
        return
    for o in sales.store(svc).orders(("paid", "active"), key=key):
        if (
            o.get("event") == w.ev.d
            and o.get("ticket") != w.t.d
            and sales.env_of(o) == env
            and not sales.gifts_only(o)  # passes given away are not the buyer's ticket
        ):
            # one key is one person: a second ticket of the same event would admit nobody
            raise ApiError(409, "already", "You have a ticket for this event already.")


# ── a paid order: the buyer is admitted ─────────────────────────────────────────────────────
def _ticket_of(svc: Services, ev: events.Event, o: dict[str, Any]) -> events.Ticket:
    """The order's ticket as it is now; when the hosts removed it since, as it was sold."""
    t = next((t for t in events.tickets(svc, ev) if t.d == o["ticket"]), None)
    if t is not None:
        t.priced = True  # it was paid for, whatever its price tag says today
        return t
    return events.Ticket(
        d=o["ticket"],
        id=o["ticket"].split(":", 1)[1],
        title=o.get("ticket_title") or "Ticket",
        priced=True,
    )


def _admit(
    svc: Services, ev: events.Event, o: dict[str, Any], pubkey: str, extra: list[list[str]]
) -> str:
    """The event group's 9000 for PUBKEY with the order's ticket, as a host approving their
    application publishes it (events.decide). "admitted", or "already" when they hold a ticket
    of this event."""
    t = _ticket_of(svc, ev, o)
    if sales.env_of(o) == "test":
        extra = [*extra, ["test", "1"]]  # a tester's ticket takes no place (events.people)
    with events._issue_lock:
        ppl = events.people(svc, ev)
        held = ppl.holders.get(pubkey)
        if held:
            from . import upgrades

            # an upgrade's ticket takes the place of the one it started from: the newest
            # admission's ticket is the one a person holds (events.people)
            if held == t.d or not upgrades.replaces(o, held):
                return "already"
        app = ppl.applications.get(pubkey)
        tags = events._ticket_tags(
            ev, pubkey, t, [["by", "checkout"], *([["e", app["id"]]] if app else []), *extra]
        )
        if o.get("event_code") and o["total"]["gross"] == 0:
            # an event's discount code covered the whole order (docs/sales.md §18.4)
            tags = [["paid", "code"] if x[:1] == ["paid"] else x for x in tags]
        elif o.get("offer") and o["total"]["percent_off"] == 100:
            # an approved request (in kind, sponsored) settled it, not a payment
            tags = [["paid", "offer"] if x[:1] == ["paid"] else x for x in tags]
        elif o.get("gift_of"):
            # a pass someone else paid for and gave away (gifts.py)
            tags = [["paid", "gift"] if x[:1] == ["paid"] else x for x in tags]
        if not events.admit(svc, ev, t, pubkey, tags, ppl):
            raise RuntimeError("the event's group could not be reached")
    return "admitted"


def _new_guest(svc: Services, ev: events.Event, o: dict[str, Any]) -> tuple[int, int, str, Any]:
    """A buyer nobody knows (a browser key): the contact and guest pass of the event's group an
    event's guest gets (events.new_guest), with the checkout's rule for the address: kept as
    ``belfry_pending_email`` until it is proven. The same key again: the same guest.
    (partner, pass, pubkey, signer token)."""
    from . import core

    made = svc.odoo.event_guest(ev.group, o["name"], "", o["key"], ev.guest_until(), "active")
    pid, pass_id = int(m2o_id(made["partner_id"])), int(made["pass_id"])
    row = svc.odoo.read_one("res.partner", pid, ["name", "email", "belfry_pending_email"]) or {}
    vals: dict[str, Any] = {"belfry_sale_order": o["id"]}
    if o.get("odoo_partner"):
        vals["belfry_odoo_partner"] = o["odoo_partner"]
    if not row.get("email") and not row.get("belfry_pending_email"):
        vals["belfry_pending_email"] = o["email"]
    svc.odoo.write("res.partner", [pid], vals)
    partner = {"id": pid, "name": row.get("name") or o["name"]}
    pubkey, npub, ucan = core._ensure_keycast_user(svc, partner, f"guest-{pid}")
    if not made.get("again"):
        svc.odoo.write("res.partner", [pid], {"belfry_npub": npub})
    had = svc.odoo.read_one("belfry.pass", pass_id, ["event_email", "sale_order"]) or {}
    pvals: dict[str, Any] = {"keycast_pubkey": pubkey, "state": "active"}
    if not had.get("event_email"):
        pvals["event_email"] = o["email"]  # where the event's own mails go (events._email_of)
    if not had.get("sale_order"):
        pvals["sale_order"] = o["id"]
    svc.odoo.write("belfry.pass", [pass_id], pvals)
    return pid, pass_id, pubkey, ucan


def activate(svc: Services, o: dict[str, Any]) -> None:
    """The order is paid: its buyer holds the ticket. No membership pass is made."""
    from .clients.keycast import ClientKeyTaken

    st = sales.store(svc)
    oid = o["id"]
    o = st.order(oid) or o
    if sales.gifts_only(o):
        _activate_gifts_only(svc, o)
        return
    # a tester's own test order. A pass given away from one (gifts.py) is a test admission too
    # (["test", "1"], no place: _admit), for whoever took it, made like any buyer's account
    test = sales.env_of(o) == "test" and not o.get("gift_of")
    ev = events.load(svc, o["event"])
    if ev is None:
        raise RuntimeError("the event could not be read")  # the tick tries again
    pid = o.get("partner_id")
    extra: list[list[str]] = []
    ucan = None
    if test:
        # only on the account of the tester it was made for, while they still are one
        from . import testers

        if not pid or testers.tester_by_email(svc, o["email"]) != int(pid):
            st.update(oid, step="stuck", stuck_step="activate", flags=sales._flag(o, "tester_gone"))
            log.warning("sales: test order %s: its tester is gone; no ticket", oid)
            return
        pubkey = _pubkey_of(svc, int(pid))
    elif o.get("account"):
        pubkey = o["key"]  # a signed-in member or guest signs with their account's own key
        acct = svc.odoo.read_one("res.partner", pid, ["email", "belfry_pending_email"]) or {}
        if not acct.get("email") and not acct.get("belfry_pending_email"):
            svc.odoo.write("res.partner", [pid], {"belfry_pending_email": o["email"]})
    else:
        pid, pass_id, pubkey, ucan = _new_guest(svc, ev, o)
        o = st.update(oid, partner_id=pid, pass_id=pass_id)
        extra = [["name", o["name"]], ["guest", ev.guest_until()]]
    if not pubkey:
        st.update(oid, step="stuck", stuck_step="activate", flags=sales._flag(o, "pass_closed"))
        log.warning("sales: order %s: its buyer has no account any more; no ticket", oid)
        return
    if o.get("account") or test:
        if not events.is_member(svc, pubkey):
            # a guest of another channel: one more guest pass, this event's group's
            svc.odoo.event_guest_pass(pubkey, ev.group, ev.guest_until(), "active")
    now = st.order(oid) or o
    if (now["key"], now.get("partner_id")) != (o["key"], o.get("partner_id")):
        activate(svc, now)  # its account moved meanwhile (``moved``): never the old key
        return
    flags = []
    if o.get("ticket_pubkey") != pubkey:  # the first try (a retry finds its own 9000)
        held = events.people(svc, ev).holders.get(pubkey)
        if o.get("upgrade"):
            from . import upgrades

            if upgrades.changed(svc, o, pubkey):
                flags.append("upgrade_changed")
        if held and not (o.get("upgrade") and upgrades.replaces(o, held)):
            # they held a ticket of this event before this order was paid: the admins look
            flags.append("already_admitted")
        if ev.status == "cancelled" or ev.ended():
            flags.append("event_over")  # paid after the event ended or was cancelled
        need = events.required(svc, _ticket_of(svc, ev, o), pubkey)
        if need and need[0].get("used_up"):
            # the pass this ticket needs opened its N others since the order was made: they
            # paid, they get in, the admins look
            flags.append("pass_used_up")
        o = st.update(oid, ticket_pubkey=pubkey, flags=sales._flag(o, *flags))
    _admit(svc, ev, o, pubkey, extra)
    if o.get("upgrade"):
        from . import upgrades

        upgrades.keep_days(svc, o, pubkey)  # their days, as days of the new pass
    # EV-74: the buyer's thread with the hosts, when the event asks questions (the order's
    # answer then carries `questions`; a failure here never holds the ticket back)
    from . import eventthreads

    eventthreads.for_holder(svc, ev, pubkey, o.get("ticket"))
    sales.mark_erase(svc, pid, o)
    if ucan and not o.get("bunker_url"):
        # the browser that paid is signed in (never for a test order: nothing is created there)
        try:
            bunker = svc.keycast.create_bunker(ucan, "Tickets", o["key"])
        except ClientKeyTaken:
            log.warning("sales: order %s: the browser key belongs to another account", oid)
            bunker = {}
        o = st.update(oid, bunker_url=bunker.get("bunker_url") or None)
    o = st.update(oid, state="active", activated=sales.iso(sales.now()), error=None)
    o = st.update(oid, step=sales.next_after_pass(o))
    if o.get("event_code"):
        from . import evcodes

        evcodes.settle(svc, o)  # a free order's use counts as paid (docs/sales.md §18.6)
    if o.get("extras"):
        from . import gifts

        gifts.ensure(svc, o)  # made when it was paid; here again if that failed
    if o["step"] != "invoice":  # else the receipt waits for the invoice (with its PDF)
        from . import salesmail

        salesmail.queue(svc, "receipt", oid, o["email"])
    log.info("sales: order %s active (a ticket of event %s)", oid, o["event"])


def _activate_gifts_only(svc: Services, o: dict[str, Any]) -> None:
    """An order of passes to give away only is paid: nobody is admitted, no account is made for
    the buyer (their key owns the order and its codes); the codes, the receipt."""
    from . import gifts, salesmail

    st = sales.store(svc)
    o = st.update(o["id"], state="active", activated=sales.iso(sales.now()), error=None)
    o = st.update(o["id"], step=sales.next_after_pass(o))
    if o.get("event_code"):
        from . import evcodes

        evcodes.settle(svc, o)
    gifts.ensure(svc, o)
    if o["step"] != "invoice":  # else the receipt waits for the invoice (with its PDF)
        salesmail.queue(svc, "receipt", o["id"], o["email"])
    log.info("sales: order %s active (passes to give away, event %s)", o["id"], o["event"])


def questions_fields(svc: Services, o: dict[str, Any], make: bool = False) -> dict[str, Any]:
    """EV-74: what the order's answer says about the event's questions (docs/sales.md §20):
    ``{"questions": {"event", "thread", "hosts"}}`` once the buyer has a thread with the hosts.
    Whose thread: the account the order is on (a signed-in person, a website session), else the
    account the ticket went to when it was paid. MAKE: at the checkout itself, the thread of an
    order that is on an account is made now, so the answers can be sent before it is paid.
    Nothing for an order of passes to give away only, a test order before it is paid, or an
    event that asks nothing."""
    from . import eventthreads

    if not o.get("ticket") or not o.get("event") or sales.gifts_only(o):
        return {}
    who = o.get("ticket_pubkey") or (
        o["key"] if o.get("account") and sales.env_of(o) != "test" else None
    )
    if not who:
        return {}
    try:
        got = eventthreads.thread_fields(svc, o["event"], who)
        if not got and make:
            ev = events.load(svc, o["event"])
            got = eventthreads.for_holder(svc, ev, who, o["ticket"]) if ev is not None else {}
        if not got:
            return {}
        return {"questions": {"event": link(svc, o["event"]), **got}}
    except Exception as exc:  # noqa: BLE001 — the order's answer never fails on this
        log.warning("ticket sales: questions not read: %s", type(exc).__name__)
        return {}


def list_net(t: events.Ticket, terms: events.Ticket) -> tuple[str, int] | None:
    """(currency, price before VAT in cents) of a ticket now; one that is no longer on sale at
    the last price it had, with the VAT stated as on TERMS (its own is not read then)."""
    amount, currency, by = t.amount, t.currency, t
    if not amount and t.prices:
        amount, currency, by = t.prices[-1]["amount"], t.prices[-1]["currency"], terms
    if not amount:
        return None
    return currency, amounts_at(by, sales.cents(amount))[0]


def better(tks: list[events.Ticket], ppl: events.People, new: str, old: str) -> bool:
    """At a merge, whether the ticket of the key NEW is worth more than the one of OLD (both
    hold one of this event): a real one than a tester's, a paid one than a free one, else the
    dearer by list price before VAT. Equal, or not comparable: no."""
    if (new in ppl.tests) != (old in ppl.tests):
        return old in ppl.tests
    a, b = (next((t for t in tks if t.d == ppl.holders[k]), None) for k in (new, old))

    def paid(k: str, t: events.Ticket | None) -> bool:
        said = ppl.paid.get(k, "")
        return said != "free" if said else bool(t and t.priced)

    if paid(new, a) != paid(old, b):
        return paid(new, a)
    if a is None or b is None:
        return False
    x, y = list_net(a, b), list_net(b, a)
    return bool(x and y and x[0] == y[0] and x[1] > y[1])


def event_pass(
    svc: Services, partner: int, pubkey: str, group: str, until: str, email: str = ""
) -> None:
    """PARTNER's account (PUBKEY) is a guest of the event's GROUP until UNTIL; a member needs no
    pass for it. Also for a contact that has no active pass at all."""
    if svc.odoo.event_guest_pass(pubkey, group, until, "active") is not None:
        return
    svc.odoo.create(
        "belfry.pass",
        {
            "partner_id": partner,
            "tier": "guest",
            "guest_channel": group,
            "guest_days": 0,
            "guest_inviter": "",
            "guest_event": True,
            "keycast_pubkey": pubkey,
            "event_email": email or False,
            "date_start": sales.today().isoformat(),
            "date_end": until,
            "state": "active",
        },
    )


def taken_out(svc: Services, partner: int) -> bool:
    """Whether a pass of this contact was ever closed by an admin or a steward, or for money (a
    refund, a chargeback): not an account that buying a ticket opens again."""
    from . import membersite

    return any(
        p.get("state") == "revoked"
        and (p.get("revoke_reason") or "") in membersite.REMOVED | membersite.MONEY
        for p in svc.odoo.search_read(
            "belfry.pass", [["partner_id", "=", int(partner)]], ["state", "revoke_reason"]
        )
    )


def revive(svc: Services, partner: int, admin: bool = False) -> str:
    """The key of a contact that has no active pass (last year's guest), usable again: the
    signer's own account of that person, the same key as before. Its old sessions end: a device
    of last year does not wake up, whoever has it now; the sign-in that follows makes its own.
    "" when there is none to give: they hold their own key, the signer does not have the
    register's key, or they were taken out (``taken_out``; not asked for an ADMIN, who is one
    today)."""
    from . import appsignin, core, signerguard
    from .clients.signer import KeyNotHeld

    row = (
        svc.odoo.read_one(
            "res.partner",
            partner,
            ["name", "belfry_member_number", "belfry_key_version", "belfry_key_custody"],
        )
        or {}
    )
    if row.get("belfry_key_custody") == "self" or signerguard.own_key_person_once(svc, partner):
        return ""
    if not admin and taken_out(svc, partner):
        return ""
    number = str(row.get("belfry_member_number") or f"guest-{partner}")
    try:
        pubkey, npub, token = core._ensure_keycast_user(svc, {**row, "id": partner}, number)
    except KeyNotHeld:
        log.warning("sales: the signer does not hold the key of contact %d: not reopened", partner)
        return ""
    try:
        for s in svc.keycast.list_sessions(token):
            if s.get("bunker_pubkey"):
                svc.keycast.revoke_session(token, s["bunker_pubkey"])
    except Exception:
        # not open with an old device on it: closed again, and the whole confirmation is retried
        svc.keycast.set_user_status(pubkey, "suspended", reason="its old sessions did not end")
        raise
    appsignin.session_revoked(svc, partner)
    svc.odoo.site_drop(partner_id=partner)
    svc.odoo.write("res.partner", [partner], {"belfry_npub": npub})
    return pubkey


def moved(svc: Services, temp: int, other: int, pubkey: str) -> None:
    """The buyer's address was proven and belongs to another account already (sales.confirm):
    everything the temporary account TEMP has goes to OTHER's own key PUBKEY: its orders, and
    each event ticket it holds (bought, given, picked with a pass, a free one). Of two tickets of
    one event the better one stays (``better``; equal: OTHER's own) and the order of the one that
    lost is flagged. The caller closes the temporary passes, which takes the temporary key out
    of the events' groups. Done again (a try that broke off), it goes on where it stopped."""
    st = sales.store(svc)
    was = _pubkey_of(svc, temp)
    # first the orders that may still be paid, ended ones included (a late payment): from here
    # on they admit the account that is left, never the key that closes
    for oid in [o["id"] for o in st.orders() if temp in (o.get("partner_id"), o.get("account"))]:
        with sales._order_lock(oid):
            o = st.order(oid)
            if o is None or o["state"] == "active":
                continue
            vals: dict[str, Any] = {"partner_id": other, "account": other, "key": pubkey}
            st.update(oid, moved_from=temp, bunker_url=None, **vals, **_moved_upgrade(o, pubkey))
    mine = [
        o
        for o in st.orders(("active",))
        if o.get("ticket") and temp in (o.get("partner_id"), o.get("account"))
    ]
    held = {d: x[0] for d, x in events.held_by(svc, was).items()} if was else {}
    ours: dict[str, set[str]] = {}  # event → the tickets TEMP's orders are for
    for o in [*mine, *(o for o in st.orders(("active",)) if o.get("moved_from") == temp)]:
        if o.get("event") and not sales.gifts_only(o):
            ours.setdefault(o["event"], set()).add(o["ticket"])
    flags: dict[str, str] = {}  # event → what its orders of TEMP say
    beaten: list[str] = []  # OTHER's own tickets that lost
    for d in {*held, *ours}:
        ev = events.load(svc, d)
        if ev is None:
            flags[d] = "pass_closed"  # nothing to admit: the admins look
            continue
        with events._issue_lock:
            ppl = events.people(svc, ev)
            theirs = ppl.holders.get(pubkey)
            if was not in ppl.holders:
                # moved by the try that broke off; else a host took them out before
                if theirs not in ours.get(d, set()):
                    flags[d] = "already_admitted" if theirs else "pass_closed"
                continue
            tks = events.tickets(svc, ev)
            ticket = ppl.holders[was]
            if theirs and not better(tks, ppl, was, pubkey):
                flags[d] = "already_admitted"
            else:
                t = next((t for t in tks if t.d == ticket), None) or events.Ticket(
                    d=ticket, id=ticket.partition(":")[2], title="Ticket"
                )
                said = ppl.paid.get(was) or ("paid" if t.priced else "free")
                tags = events._ticket_tags(
                    ev, pubkey, t, [["by", pubkey if said == "free" else "checkout"]]
                )
                tags = [["paid", said] if x[:1] == ["paid"] else x for x in tags]
                if was in ppl.tests:
                    tags.append(["test", "1"])
                if not events.is_member(svc, pubkey):
                    event_pass(svc, other, pubkey, ev.group, ev.guest_until())
                if not events.admit(svc, ev, t, pubkey, tags, ppl):
                    raise RuntimeError("the event's group could not be reached")
                if theirs:
                    beaten.append(theirs)
            # the temporary key leaves, dated after its own ticket whatever second that was
            # given in (closing its guest pass says it again)
            at = max(int(time.time()), ppl.since.get(was, 0))
            events.publish(svc, 9001, [["h", ev.group], ["p", was], ["by", pubkey]], at=at)
    for ticket in beaten:
        for o in st.orders(("active",)):
            if (
                o.get("ticket") == ticket
                and o.get("ticket_pubkey") == pubkey
                and not sales.gifts_only(o)
            ):
                with sales._order_lock(o["id"]):
                    now = st.order(o["id"]) or o
                    st.update(o["id"], flags=sales._flag(now, "already_admitted"))
    for row in mine:
        with sales._order_lock(row["id"]):
            o = st.order(row["id"]) or row
            say = flags.get(o["event"]) if not sales.gifts_only(o) else None
            done = st.update(
                o["id"],
                partner_id=other,
                account=other if o.get("account") else None,
                pass_id=None,
                moved_from=temp,
                bunker_url=None,
                ticket_pubkey=pubkey if o.get("ticket_pubkey") else None,
                flags=sales._flag(o, *([say] if say else [])),
                **_moved_upgrade(o, pubkey),
            )
        sales.mark_erase(svc, other, done)


def _moved_upgrade(o: dict[str, Any], pubkey: str) -> dict[str, Any]:
    return {"upgrade": {**o["upgrade"], "pubkey": pubkey}} if o.get("upgrade") else {}


def refunded(svc: Services, o: dict[str, Any]) -> None:
    """The order's invoice was credited in full after its buyer was admitted: nobody is taken
    out of the event by itself; the order is flagged for the admins."""
    flag = "refunded" if sales.gifts_only(o) else "refunded_admitted"  # nobody admitted
    sales.store(svc).update(o["id"], closed=sales.iso(sales.now()), flags=sales._flag(o, flag))
    log.warning("sales: order %s: refunded after its buyer was admitted to the event", o["id"])
    from . import upgrades

    upgrades.money_back(svc, o)


__all__ = ["activate", "can_pay", "can_sell", "check", "fields", "find", "moved", "on", "refunded"]
