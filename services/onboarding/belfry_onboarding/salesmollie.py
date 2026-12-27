"""Card payments for selling passes and tickets (sales.py) through Mollie, the community's own
Mollie account, over Mollie's Payments API v2 with its API key (no SDK). docs/sales.md §21.

- A payment is made from the order: its gross amount (a string with two decimals), one line of
  description, ``metadata.belfry_order`` (and the invoice number). No ``lines``: Mollie refuses a
  line whose VAT is not its own rounding of the line's total, and Belfry's VAT is the invoice's.
- Mollie keeps an open payment 15 minutes to an hour, so the buyer's ``card_url`` is the
  belfry's own link (``/pay/<order>/card?t=<page token>``): it sends the buyer to the open
  payment's checkout, or makes a new one when that one expired, ended or is for another amount.
- ``belfry.<domain>/hooks/mollie`` (and ``/hooks/mollie/test``): Mollie posts only ``id=tr_…``,
  unsigned. An id this belfry did not make is answered 200 with no call out; for one it made,
  the payment is read from Mollie with the environment's key and only that answer counts:
  ``paid`` → ``sales.mark_paid``, as Stripe's event does; a refund or a chargeback flags the
  order for the admins (nothing closes by itself).

The key is never logged, never in an answer; nothing of a hook's body is logged.
"""

from __future__ import annotations

import datetime as dt
import hmac
import logging
import re
import time
import urllib.parse
from decimal import Decimal
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from .core import Services

log = logging.getLogger(__name__)

API = "https://api.mollie.com/v2"
HTTP = httpx.Client(timeout=20.0)
KEY = re.compile(r"^(test|live)_[A-Za-z0-9]{16,100}$")
PAYMENT_ID = re.compile(r"^tr_[A-Za-z0-9]{4,64}$")
AMOUNT = re.compile(r"^-?[0-9]{1,15}(\.[0-9]{1,3})?$")
DEFAULT_LIFE = 15 * 60  # when Mollie gives no expiresAt: the shortest life it documents
FRESH = 60  # a payment with less than this left is not sent to the buyer
LINK_PER_ORDER_HOUR = 10  # new payments the buyer's link may make per order and hour
LINK_PER_IP_HOUR = 30  # … and per IP and hour
HOOK_PER_IP_MINUTE = 120  # the hook's calls per IP and minute
READS_PER_PAYMENT_HOUR = 20  # Mollie asked about one payment, per hour (hook and polls)
POLL_SECONDS = 60  # an open order's payment is read from Mollie at most this often
POLL_PER_TICK = 50  # open orders whose payment the tick reads
ENDED = ("expired", "failed", "canceled")
NEW_FROM = ("wait", "card", "stuck")  # the steps the card link may replace by a new payment
# the currencies whose amounts have two decimals at Mollie (others: none, JPY, HUF, ISK; not taken)
CURRENCIES = frozenset(
    "AED AUD BGN BRL CAD CHF CZK DKK EUR GBP HKD ILS MXN MYR NOK NZD PHP PLN RON SEK SGD THB "
    "TWD USD ZAR".split()
)


class Retry(Exception):
    """A payment of ours that can't be read now (no key, the key refused, Mollie down): the
    hook answers 503 so that Mollie calls again."""


# ── Mollie's API ────────────────────────────────────────────────────────────────────────────
def _call(
    svc: Services,
    method: str,
    path: str,
    env: str,
    body: dict[str, Any] | None = None,
    idem: str = "",
) -> dict[str, Any]:
    """One call with ENV's key. Mollie refusing (a 4xx but 408/409/429) → sales.Refused, with
    Mollie's status only; anything else that is not a 2xx raises (retried later)."""
    from . import sales

    headers = {"Authorization": f"Bearer {sales.secret(svc, 'mollie_key', env)}"}
    if idem:
        headers["Idempotency-Key"] = idem
    r = HTTP.request(method, API + path, json=body, headers=headers)
    if 400 <= r.status_code < 500 and r.status_code not in (408, 409, 429):
        exc = sales.Refused(f"Mollie refused: {r.status_code}")
        exc.status = r.status_code  # type: ignore[attr-defined]
        raise exc
    r.raise_for_status()
    if not r.content:
        return {}
    got = r.json()
    return got if isinstance(got, dict) else {}


def check_key(key: str) -> str:
    """Whether Mollie takes KEY: ``ok``, ``refused`` (401/403) or ``down`` (anything else). A
    read that changes nothing (the methods the account offers)."""
    try:
        r = HTTP.get(API + "/methods", headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError:
        return "down"
    if r.status_code == 200:
        return "ok"
    return "refused" if r.status_code in (401, 403) else "down"


def amount(minor: int) -> str:
    """Minor units as Mollie's amount value: "12.50"."""
    minor = int(minor)
    sign = "-" if minor < 0 else ""
    return f"{sign}{abs(minor) // 100}.{abs(minor) % 100:02d}"


def minor_of(value: Any) -> int | None:
    """Mollie's amount object → minor units (None when it is not one)."""
    if not isinstance(value, dict):
        return None
    raw = str(value.get("value") or "")
    if not AMOUNT.match(raw):  # Mollie's are "12.50": never a NaN, an infinity or an exponent
        return None
    try:
        return int((Decimal(raw) * 100).to_integral_value())
    except (ArithmeticError, ValueError):  # InvalidOperation, Overflow, OverflowError
        return None


def checkout_ok(url: Any) -> bool:
    """A checkout address Mollie gave: https, on mollie.com, nothing a browser would read
    another way (no user part, backslash, space or control character; port 443 at most)."""
    if not isinstance(url, str) or not url or len(url) > 2000:
        return False
    if any(c in url for c in "\\@") or any(
        c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url
    ):
        return False
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    return (
        p.scheme == "https"
        and p.username is None
        and p.password is None
        and port in (None, 443)
        and (host == "mollie.com" or host.endswith(".mollie.com"))
    )


def _expires(got: dict[str, Any]) -> int:
    try:
        at = dt.datetime.fromisoformat(str(got.get("expiresAt") or "").replace("Z", "+00:00"))
        return int(at.timestamp())
    except ValueError:
        return int(time.time()) + DEFAULT_LIFE


def hook_url(svc: Services, env: str) -> str:
    from . import console

    return console.console_url(svc.settings) + (
        "/hooks/mollie" if env == "live" else "/hooks/mollie/test"
    )


def link(svc: Services, oid: str) -> str:
    """The buyer's card link of a Mollie order: the belfry's own, with the page token."""
    from . import sales, salespay

    return f"{sales.pay_url(svc, oid)}/card?t={salespay.page_token(svc, oid)}"


def description(o: dict[str, Any]) -> str:
    """One line for Mollie's checkout and the bank statement: the product (or the lines), the
    invoice number, the discount code."""
    from . import sales

    inv = (o.get("invoice") or {}).get("number")
    lines = sales.lines_of(o)
    if len(lines) > 1:
        what = ", ".join(
            x["name"] if int(x["count"]) == 1 else f"{x['count']} × {x['name']}" for x in lines
        )
    else:
        what = o["product_name"]
    if inv:
        what = f"{what} ({inv})"
    code = (o.get("discount") or {}).get("code")
    if code:
        what = f"{what} · code {code}"
    return " ".join(what.split())[:255]


# ── the order's payment ─────────────────────────────────────────────────────────────────────
def _no_card(svc: Services, o: dict[str, Any]) -> None:
    """No payment page: the order waits for a transfer (as salesstripe does)."""
    from . import sales

    inv = o.get("invoice") or {}
    if inv.get("number"):
        sales.queue_invoice_mail(svc, sales.store(svc).order(o["id"]) or o)
    elif not sales.booked(o):
        sales.wait_for_transfer(svc, o)


def make_payment(svc: Services, o: dict[str, Any]) -> None:
    """A Mollie payment for the order (its step ``card``). Mollie refusing leaves the transfer
    (flag card_failed); Mollie down leaves the step for the tick."""
    from . import sales

    st = sales.store(svc)
    env = sales.env_of(o)
    inv = o.get("invoice") or {}
    if not sales.mollie_ready(svc, env):
        st.update(o["id"], step="wait")
        _no_card(svc, o)
        return
    old = o.get("mollie") or {}
    if old.get("id") and not old.get("closed"):
        try:
            cancel_payment(svc, o)  # another amount or reference: the old one can't be paid
        except Exception as exc:  # noqa: BLE001 — it expires by itself; a late payment is flagged
            log.info(
                "sales: order %s: Mollie payment not cancelled: %s", o["id"], type(exc).__name__
            )
    attempt = int(old.get("attempt") or 0) + 1
    currency = sales.settings(svc)["currency"].upper()
    back = sales._with_order(o.get("return_url") or sales.thanks_url(svc), o["id"])
    gross = int(o["total"]["gross"])
    meta = {"belfry_order": o["id"]}
    if inv.get("number"):
        meta["invoice"] = inv["number"]
    body = {
        "amount": {"currency": currency, "value": amount(gross)},
        "description": description(o),
        "redirectUrl": back,
        "cancelUrl": back,
        "webhookUrl": hook_url(svc, env),
        "metadata": meta,
    }
    try:
        if currency not in CURRENCIES:
            raise sales.Refused(f"Mollie: no amounts in {currency[:3]} here")
        got = _call(svc, "POST", "/payments", env, body, f"belfry-{o['id']}-{attempt}")
        pid = str(got.get("id") or "")
        checkout = ((got.get("_links") or {}).get("checkout") or {}).get("href")
        if not PAYMENT_ID.match(pid) or not checkout_ok(checkout):
            raise sales.Refused("Mollie gave no checkout")
    except sales.Refused as exc:
        log.warning("sales: order %s: no Mollie payment: %s", o["id"], exc)
        st.update(o["id"], step="wait", flags=sales._flag(o, "card_failed"), error=str(exc)[:200])
        _no_card(svc, o)
        return
    st.add_mollie(pid, o["id"], env)
    st.update(
        o["id"],
        step="wait",
        mollie={
            "id": pid,
            "checkout": checkout,
            "expires_at": _expires(got),
            "attempt": attempt,
            "made_for": gross,
            "invoice": inv.get("number") or "",
        },
        mollie_amounts={**(o.get("mollie_amounts") or {}), pid: gross},
        error=None,
    )
    log.info("sales: order %s: Mollie payment made", o["id"])
    if inv.get("number"):
        sales.queue_invoice_mail(svc, st.order(o["id"]) or o)


def cancel_payment(svc: Services, o: dict[str, Any]) -> None:
    """The order's open payment can't be paid any more. Mollie lets only some be cancelled
    (``isCancelable``); the others expire by themselves within the hour."""
    from . import sales

    pid = (o.get("mollie") or {}).get("id")
    if pid:
        _call(svc, "DELETE", f"/payments/{pid}", sales.env_of(o))


def _usable(o: dict[str, Any]) -> str | None:
    """The open payment's checkout when the buyer may be sent there now, else None."""
    m = o.get("mollie") or {}
    if (
        m.get("id")
        and not m.get("closed")
        and int(m.get("expires_at") or 0) > time.time() + FRESH
        and int(m.get("made_for") or -1) == int(o["total"]["gross"])
        and (m.get("invoice") or "") == ((o.get("invoice") or {}).get("number") or "")
        and checkout_ok(m.get("checkout"))
    ):
        return str(m["checkout"])
    return None


def checkout_for(svc: Services, oid: str, ip: str) -> str | None:
    """Where the buyer's card link goes: the open payment's checkout, or a new payment's
    (limited per order and per IP). None: the order's own page."""
    from . import sales

    st = sales.store(svc)
    o = st.order(oid)
    if (
        o is None
        or o["state"] not in ("pending", "invoiced")
        or not o["total"]["gross"]
        or sales.provider_of(svc, o) != "mollie"
    ):
        return None
    got = _usable(o)
    if got:
        return got
    if not sales.mollie_ready(svc, sales.env_of(o)) or o.get("step") not in NEW_FROM:
        return None  # no key, or the order is on another step (an invoice to pay instead)
    if not st.hit(f"mollie-ip:{sales.ip_tag(svc, ip)}", LINK_PER_IP_HOUR, 3600):
        return None
    if not st.hit(f"mollie-link:{oid}", LINK_PER_ORDER_HOUR, 3600):
        return None
    with sales._order_lock(oid):
        o = st.order(oid)
        if o is None or o["state"] not in ("pending", "invoiced"):
            return None
        if not _usable(o):
            if o.get("step") not in NEW_FROM:
                return None
            st.update(oid, step="card")
    o = sales.advance(svc, oid) or o
    return _usable(st.order(oid) or o)


# ── the hook, and the reads that back it ───────────────────────────────────────────────────
def handle(svc: Services, pid: str, env: str) -> str:
    """Mollie says payment PID of ENV changed → a short result (for the logs and the tests,
    never in the hook's answer). Only payments this belfry made are read from Mollie; only
    Mollie's answer counts. Retry: a payment of ours that can't be read now."""
    from . import sales

    st = sales.store(svc)
    oid = st.mollie_order(pid, env)
    if oid is None:
        return "unknown"
    o = st.order(oid)
    if o is None or sales.env_of(o) != env:
        return "unknown_order"
    if not st.hit(f"mollie-read:{pid}", READS_PER_PAYMENT_HOUR, 3600):
        raise Retry("read too often")
    if not sales.mollie_ready(svc, env):
        _unread(svc, oid)
        raise Retry("no key")
    try:
        pay = _call(svc, "GET", f"/payments/{pid}", env)
    except sales.Refused as exc:
        if getattr(exc, "status", 0) == 404:  # Mollie has no such payment: final
            log.warning("sales: order %s: Mollie has no such payment", oid)
            return "refused"
        _unread(svc, oid)  # the key refused (changed?): Mollie calls again, admins look
        raise Retry(str(exc)) from None
    if pay.get("id") != pid or pay.get("mode") != ("live" if env == "live" else "test"):
        log.warning("sales: order %s: a Mollie payment of the wrong mode", oid)
        return "wrong_mode"
    meta = pay.get("metadata") if isinstance(pay.get("metadata"), dict) else {}
    status = str(pay.get("status") or "")
    result = status or "unknown"
    if status == "paid":
        result = _paid(svc, oid, pid, pay, meta)
    elif status in ENDED:
        with sales._order_lock(oid):
            cur = st.order(oid) or o
            m = cur.get("mollie") or {}
            if m.get("id") == pid and not m.get("closed"):
                st.update(oid, mollie={**m, "closed": True})
    # money that went back: flagged for the admins, nothing closes by itself
    back = []
    if (minor_of(pay.get("amountRefunded")) or 0) > 0:
        back.append("mollie_refunded")
    if (minor_of(pay.get("amountChargedBack")) or 0) > 0:
        back.append("charged_back")
    if back:
        with sales._order_lock(oid):
            cur = st.order(oid) or o
            if not set(back) <= set(cur.get("flags") or []):
                st.update(oid, flags=sales._flag(cur, *back))
                log.warning("sales: order %s: %s at Mollie", oid, " and ".join(back))
                from . import upgrades

                upgrades.money_back(svc, st.order(oid) or cur)  # an upgrade that credited it
        result = back[-1]
    return result


def _unread(svc: Services, oid: str) -> None:
    from . import sales

    st = sales.store(svc)
    with sales._order_lock(oid):
        cur = st.order(oid)
        if cur is not None and "mollie_unread" not in (cur.get("flags") or []):
            st.update(oid, flags=sales._flag(cur, "mollie_unread"))
            log.warning("sales: order %s: its Mollie payment can't be read", oid)


def _paid(svc: Services, oid: str, pid: str, pay: dict[str, Any], meta: dict) -> str:
    """A payment Mollie says is paid, checked against the order as it is now (read again under
    the order's lock, so two payments at once are told apart)."""
    from . import sales

    st = sales.store(svc)
    paid = minor_of(pay.get("amount"))
    currency = str((pay.get("amount") or {}).get("currency") or "").upper()
    with sales._order_lock(oid):
        o = st.order(oid)
        if o is None:
            return "unknown_order"
        made_for = int((o.get("mollie_amounts") or {}).get(pid, -2))
        inv = (o.get("invoice") or {}).get("number")
        ok = (
            paid == made_for
            and currency == sales.settings(svc)["currency"].upper()
            and meta.get("belfry_order") == oid
            and meta.get("invoice") in (None, inv)
        )
        if not ok:
            st.update(oid, flags=sales._flag(o, "mollie_mismatch"))
            log.warning("sales: order %s: a Mollie payment that doesn't match it", oid)
            return "mismatch"
        if o["state"] not in ("paid", "active"):
            if made_for != int(o["total"]["gross"]):
                st.update(oid, flags=sales._flag(o, "paid_old_amount"))
            sales.mark_paid(svc, oid, "card", pid, session=pid, amount=paid)
        o = st.order(oid) or o
        if (o.get("paid") or {}).get("session") != pid:
            # a second payment of an order already paid: nothing changes, the admins refund one
            if pid not in (o.get("paid_twice") or []):
                twice = [*(o.get("paid_twice") or []), pid][-10:]
                st.update(oid, flags=sales._flag(o, "paid_twice"), paid_twice=twice)
                log.warning("sales: order %s was paid twice (a second Mollie payment)", oid)
            return "paid_twice"
    return "paid"


def poll(svc: Services, o: dict[str, Any]) -> None:
    """An open order's payment read from Mollie (the buyer came back, or the tick): the same
    handling as the hook, should Mollie's call never come. At most once a minute per order."""
    from . import sales

    m = o.get("mollie") or {}
    if o["state"] not in ("pending", "invoiced") or not m.get("id") or m.get("closed"):
        return
    if not sales.store(svc).hit(f"mollie-poll:{o['id']}", 1, POLL_SECONDS):
        return
    try:
        handle(svc, str(m["id"]), sales.env_of(o))
    except Exception as exc:  # noqa: BLE001 — the hook or the next poll
        log.info("sales: order %s: Mollie not read: %s", o["id"], type(exc).__name__)


def round_(svc: Services) -> None:
    """The tick: open orders with an open Mollie payment, newest first."""
    from . import sales

    n = 0
    for o in sales.store(svc).orders(("pending", "invoiced")):
        m = o.get("mollie") or {}
        if m.get("id") and not m.get("closed"):
            poll(svc, o)
            n += 1
            if n >= POLL_PER_TICK:
                break


def _hook_id(body: bytes) -> str:
    if len(body) > 2048:
        return ""
    try:
        got = urllib.parse.parse_qs(body.decode("ascii"), max_num_fields=5).get("id") or [""]
    except (UnicodeDecodeError, ValueError):
        return ""
    return got[0] if PAYMENT_ID.match(got[0]) else ""


def register(app: FastAPI) -> None:
    from . import sales, salespay

    @app.post("/console/hooks/mollie", include_in_schema=False)
    async def mollie_hook(request: Request) -> JSONResponse:
        return await hook(request, "live")

    @app.post("/console/hooks/mollie/test", include_in_schema=False)
    async def mollie_hook_test(request: Request) -> JSONResponse:
        """The test environment's hook (Mollie's test mode): settles only test orders."""
        return await hook(request, "test")

    async def hook(request: Request, env: str) -> JSONResponse:
        s: Services = request.app.state.services
        st = sales.store(s)
        tag = sales.ip_tag(s, sales.client_ip(request))
        if not await run_in_threadpool(st.hit, f"mollie-hook:{tag}", HOOK_PER_IP_MINUTE, 60):
            return JSONResponse(
                {"error": "rate_limited"}, status_code=429, headers={"Retry-After": "60"}
            )
        pid = _hook_id(await request.body())
        if not pid:
            return JSONResponse({"error": "invalid"}, status_code=400)
        try:
            result = await run_in_threadpool(handle, s, pid, env)
        except Retry:
            return JSONResponse(
                {"error": "unavailable"}, status_code=503, headers={"Retry-After": "300"}
            )
        except Exception as exc:  # noqa: BLE001 — Mollie calls again (10 times in 26 hours)
            log.warning("sales: Mollie hook (%s) failed: %s", env, type(exc).__name__)
            return JSONResponse({"error": "failed"}, status_code=500)
        log.info("sales: Mollie hook (%s): %s", env, result)
        # the same answer whatever the id: a caller learns nothing of the belfry's payments
        return JSONResponse({"ok": True})

    @app.get("/console/pay/{oid}/card", include_in_schema=False)
    async def pay_by_card(oid: str, request: Request):
        """A Mollie order's card link: to the open payment's checkout at Mollie, or a new one;
        an ended, paid or unknown order goes to its own page."""
        s: Services = request.app.state.services
        given = str(request.query_params.get("t") or "").encode("utf-8", "replace")
        if not sales.own(s) or not sales.ORDER_RE.match(oid):
            return salespay._frame("<p>Not found.</p>", 404)
        if not hmac.compare_digest(given, salespay.page_token(s, oid).encode()):
            return RedirectResponse(f"/pay/{oid}", status_code=303)
        try:
            to = await run_in_threadpool(checkout_for, s, oid, sales.client_ip(request))
        except Exception as exc:  # noqa: BLE001 — the order's page says how else to pay
            log.warning("sales: order %s: card link failed: %s", oid, type(exc).__name__)
            to = None
        if to and checkout_ok(to):
            return RedirectResponse(to, status_code=303, headers={"Cache-Control": "no-store"})
        return RedirectResponse(f"/pay/{oid}", status_code=303)
