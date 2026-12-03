"""Online payments for selling passes (sales.py) through Mollie, the community's own Mollie
account, over Mollie's Payments API with an API key (no SDK). Used instead of Stripe when the
environment has a Mollie key (``sales.card_module``): the buyer picks the method on Mollie's page
(card, Bancontact, iDEAL… whatever the account has switched on).

- A payment is made from the order's gross amount (the invoice's when it has one), with the order
  id (and the invoice number) in its metadata. It is kept in ``o["stripe"]`` like Stripe's session,
  with ``provider: "mollie"``; an open payment expires at Mollie (``expiresAt``), then
  ``GET /checkout/<order>`` makes a new one, as for Stripe.
- ``belfry.<domain>/hooks/mollie`` (``/hooks/mollie/test`` for the test environment): Mollie
  posts only ``id=tr_…`` and signs nothing, so the hook reads the payment back from Mollie with
  the environment's own key: what Mollie answers is the truth, whoever called. A paid payment
  is checked against the order (amount, currency, order id, mode) and settled by
  ``sales.settle_card``, the same rules as Stripe's. Calling it again changes nothing.

Refunds and chargebacks are not read: as with Stripe, an admin refunds at Mollie and marks the
order refunded in the console. The key is never logged, never in an answer.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .core import Services

log = logging.getLogger(__name__)

API = "https://api.mollie.com/v2"
HTTP = httpx.Client(timeout=20.0)
PAYMENT_ID = re.compile(r"^tr_[A-Za-z0-9]{4,40}$")


def _call(
    svc: Services, method: str, path: str, env: str, json: Any = None, idem: str = ""
) -> dict:
    from . import sales

    headers = {"Authorization": f"Bearer {sales.secret(svc, 'mollie_key', env)}"}
    if idem:
        headers["Idempotency-Key"] = idem
    r = HTTP.request(method, API + path, json=json, headers=headers)
    if 400 <= r.status_code < 500 and r.status_code not in (408, 409, 429):
        try:
            code = r.json().get("title") or r.status_code
        except ValueError:
            code = r.status_code
        raise sales.Refused(f"Mollie refused: {code}")
    r.raise_for_status()
    return r.json() if r.content else {}


def money(cents: int) -> str:
    """Mollie's amount value: "60.50" for 6050 cents."""
    return f"{cents // 100}.{cents % 100:02d}"


def cents(value: Any) -> int:
    """6050 for Mollie's "60.50"; -1 for anything else."""
    m = re.fullmatch(r"(\d+)\.(\d{2})", str(value or ""))
    return int(m[1]) * 100 + int(m[2]) if m else -1


def hook_url(svc: Services, env: str) -> str:
    from . import console

    base = console.console_url(svc.settings)
    return (base + ("/hooks/mollie" if env == "live" else "/hooks/mollie/test")) if base else ""


def make_session(svc: Services, o: dict[str, Any]) -> None:
    """A Mollie payment for the order (see the module). Mollie refusing leaves the transfer
    (flag card_failed); Mollie down leaves the step for the tick."""
    from . import sales

    st = sales.store(svc)
    inv = o.get("invoice") or {}
    env = sales.env_of(o)
    if not sales.mollie_ready(svc, env):
        sales.no_card(svc, o)
        return
    old = o.get("stripe") or {}
    if old.get("id") and not old.get("expired"):
        # a new amount or reference: the old session (Mollie's or Stripe's) can't be paid
        sales.card_module_of(o).expire_session(svc, o)
    attempt = int(old.get("attempt") or 0) + 1
    back = sales._with_order(o.get("return_url") or sales.thanks_url(svc), o["id"])
    name = f"{o['product_name']} ({inv['number']})" if inv.get("number") else o["product_name"]
    body: dict[str, Any] = {
        "amount": {
            "currency": sales.settings(svc)["currency"].upper(),
            "value": money(int(o["total"]["gross"])),
        },
        "description": name[:255],
        "redirectUrl": back,
        "cancelUrl": back,
        "metadata": {
            "belfry_order": o["id"],
            **({"invoice": inv["number"]} if inv.get("number") else {}),
        },
    }
    hook = hook_url(svc, env)
    if hook:
        body["webhookUrl"] = hook
    try:
        got = _call(svc, "POST", "/payments", env, body, f"belfry-{o['id']}-{attempt}")
    except sales.Refused as exc:
        log.warning("sales: order %s: no Mollie payment: %s", o["id"], exc)
        sales.no_card(svc, o, str(exc))
        return
    expires = got.get("expiresAt")
    try:
        expires_at = int(dt.datetime.fromisoformat(str(expires)).timestamp()) if expires else None
    except ValueError:
        expires_at = None
    amounts = {**(o.get("stripe_amounts") or {}), got["id"]: int(o["total"]["gross"])}
    st.update(
        o["id"],
        step="wait",
        stripe={
            "provider": "mollie",
            "id": got["id"],
            "url": ((got.get("_links") or {}).get("checkout") or {}).get("href"),
            "expires_at": expires_at,
            "attempt": attempt,
        },
        stripe_amounts=amounts,
        error=None,
    )
    log.info("sales: order %s: Mollie payment made", o["id"])
    if inv.get("number"):
        sales.queue_invoice_mail(svc, st.order(o["id"]) or o)


def expire_session(svc: Services, o: dict[str, Any]) -> None:
    """An order that ended, or a new payment for it: the open one is cancelled (best effort:
    Mollie cancels only some methods' payments; a late payment is flagged ``paid_twice``)."""
    from . import sales

    pid = (o.get("stripe") or {}).get("id")
    if not pid:
        return
    try:
        _call(svc, "DELETE", f"/payments/{pid}", sales.env_of(o))
    except Exception as exc:  # noqa: BLE001
        log.info("sales: order %s: Mollie payment not cancelled: %s", o["id"], type(exc).__name__)


def mode_ok(svc: Services, mode: Any, env: str) -> bool:
    """Mollie's ``mode`` must match the hook's environment: the test hook takes only test
    payments; production takes live ones, and test ones only while its own key is a test key."""
    from . import sales

    if env == "test":
        return mode == "test"
    return mode == "live" or sales.secret(svc, "mollie_key").startswith("test_")


def handle(svc: Services, pid: str, env: str = "live") -> str:
    """Mollie says payment PID changed: read it back and settle the order. A short result."""
    from . import sales

    if not PAYMENT_ID.match(pid):
        return "invalid"
    if not sales.mollie_ready(svc, env):
        return "not_set_up"
    try:
        p = _call(svc, "GET", f"/payments/{pid}", env)
    except sales.Refused:
        return "unknown_payment"  # not this account's (or not this mode's) payment
    if not mode_ok(svc, p.get("mode"), env):
        log.warning("sales: a Mollie payment of the wrong mode on the %s hook", env)
        return "wrong_mode"
    oid = str((p.get("metadata") or {}).get("belfry_order") or "")
    o = sales.store(svc).order(oid) if sales.ORDER_RE.match(oid) else None
    if o is None:
        return "unknown_order"
    if sales.env_of(o) != env:
        log.warning(
            "sales: order %s is %s; a Mollie call on the %s hook", oid, sales.env_of(o), env
        )
        return "wrong_env"
    if p.get("status") != "paid":
        return str(p.get("status") or "not_paid")[:20]
    amount = p.get("amount") or {}
    return sales.settle_card(
        svc,
        o,
        session=pid,
        amount=cents(amount.get("value")),
        currency=str(amount.get("currency") or ""),
        ref_ok=True,  # the order came from the payment's own metadata, read from Mollie
        payment_ref=pid,
        mismatch_flag="mollie_mismatch",
    )


def register(app: FastAPI) -> None:
    @app.post("/console/hooks/mollie", include_in_schema=False)
    async def mollie_hook(request: Request) -> JSONResponse:
        return await hook(request, "live")

    @app.post("/console/hooks/mollie/test", include_in_schema=False)
    async def mollie_hook_test(request: Request) -> JSONResponse:
        """The test environment's hook (Mollie's test mode): settles only test orders."""
        return await hook(request, "test")

    async def hook(request: Request, env: str) -> JSONResponse:
        form = await request.form()
        pid = str(form.get("id") or "")
        try:
            result = await run_in_threadpool(handle, request.app.state.services, pid, env)
        except Exception:  # noqa: BLE001 — Mollie calls again (Mollie down, a failed step)
            log.exception("sales: Mollie hook failed")
            return JSONResponse({"error": "failed"}, status_code=500)
        return JSONResponse({"result": result})
