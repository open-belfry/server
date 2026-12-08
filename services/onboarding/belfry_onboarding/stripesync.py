"""Stripe's money in the seller's Odoo, as bank statement lines of one journal (docs/sales.md §15;
the console's Plugins → Stripe → Odoo sync, plugins.py).

Every Stripe balance transaction since the cutoff becomes one ``account.bank.statement.line`` in
the journal the admin picked, over the Odoo plugin's own connection (``salesodoo.client_for``):
standard records, JSON-2, no module. What chb (github.com/commonshub/chb) learned is kept:

- a charge or a refund is booked at its **gross** amount with a second line ``<id>:fee`` for
  Stripe's fee; anything else (a payout, a Stripe fee, a dispute, an adjustment) is one line at
  its net amount. Net lines would understate the revenue and never match an invoice;
- a line's ``unique_import_id`` is ``stripe:<account>:<transaction>``: before anything is made the
  ids are looked up in Odoo, never trusted to a date, so two runs make nothing twice;
- a line that exists is never rewritten or deleted; nothing is written on or before Odoo's lock
  date (those lines are counted and reported, and stay due).

Odoo is the seller's own books, so a payment's line carries who paid (the owner, 2026-12-08):
the customer's name and address in the line's note, and the line's contact, matched by e-mail,
then by name, else made (``stripe_no_partners`` turns contacts off). Nothing of that is kept in
the store, the log or a mail: those hold counts, dates and fixed words only.

Nothing runs by itself: ``stripe_sync`` is off until an admin turns it on, and a first run needs a
preview of the same cutoff, journal and account (``preview`` reads both sides and makes nothing).
Turned on, an environment is synced once an hour, and at the tick after Stripe's webhook was
heard for it (``nudge``: a payment, and a payout or a refund when the admin added those events).
A refusal (the key's rights, another Stripe account, the journal gone, Odoo refusing) becomes a
state on the page and one mail per cause; the tick then waits ``BACKOFF`` before it tries again.

Statements (closing one on each automatic payout) are not made here yet: lines without a
statement are valid in Odoo.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from . import salesstripe
from .clients.odoo import OdooError
from .core import Services

log = logging.getLogger(__name__)

LINE = "account.bank.statement.line"
PAGE = 100
CHUNK = 100
MAX_PAGES = 500  # 50,000 transactions: more than that is not a belfry's account
LOOKBACK_DAYS = 35  # the tick reads this far before the newest line it made (late refunds)
BACKOFF = 6 * 3600  # after a refusal the tick waits this long; an admin's press never waits
RUN_MAX = 1800  # a run that has not ended after this long is taken for dead
SETTLE = 600  # after Odoo went silent while lines were being made, nothing is made this long
MAIL_EVERY = 86400  # the admins hear of one cause at most this often
# a cause that passes by itself is tried again at the next tick; any other waits BACKOFF
TRANSIENT = ("stripe_down", "odoo_down", "running", "settling")
# Stripe's amounts are in the currency's smallest unit: none for these, a thousandth for those
ZERO_DECIMAL = frozenset("BIF CLP DJF GNF JPY KMF KRW MGA PYG RWF UGX VND VUV XAF XOF XPF".split())
THREE_DECIMAL = frozenset("BHD JOD KWD OMR TND".split())
TICK = 840  # a little under sales.tick's quarter of an hour: "wait one tick"
EVERY = 3600  # the tick syncs an environment this often, and sooner after a webhook (nudge)
KINDS = ("payments", "refunds", "fees", "payouts", "others")  # the last run, by kind
GROSS = ("charge", "payment", "refund", "payment_refund")
NAME_MAX = 60
SLEEP = time.sleep

# what the page and the admins' mail say for each cause (fixed texts; nothing from Stripe or Odoo)
CAUSES = {
    "no_key": "Stripe has no key for this environment yet.",
    "rights": "The Stripe key may not read the balance. Give the restricted key Read on Balance, "
    "Balance transaction sources, Charges and Payouts.",
    "stripe_down": "Stripe did not answer. Nothing was changed.",
    "no_odoo": "Odoo is not connected for this environment.",
    "odoo_down": "Odoo did not answer. What was not added stays due.",
    "odoo_refused": "Odoo refused. Check that the API key's user may write bank statement lines.",
    "no_journal": "No journal is picked.",
    "odoo_changed": "The sync was turned off: Odoo is another database than when the journal "
    "was picked, or the journal is gone or no longer a bank journal. Pick the journal again.",
    "running": "A sync is running. Wait for it to end.",
    "settling": "Odoo did not confirm the last lines. The sync waits ten minutes before it "
    "reads Odoo again, so nothing is added twice.",
    "too_many": "This Stripe account has more transactions since that day than one sync takes. "
    "Pick a later day to sync from.",
    "journal_gone": "The journal that was picked is no longer in Odoo. Pick one again.",
    "wrong_account": "The Stripe key belongs to another Stripe account than the one this journal "
    "was synced from. Nothing was changed.",
    "currency": "The Stripe account's currency is not the Odoo company's. Accounts in another "
    "currency are not synced yet.",
    "no_preview": "Run a preview first: nothing is added to Odoo before you have seen what "
    "would be.",
    "name": f"Give the journal a name of at most {NAME_MAX} characters.",
}
# why a line was not added, for the page (counts only)
REASONS = {
    "locked": "dated on or before Odoo's lock date",
    "elsewhere": "already in another journal of this Odoo",
    "currency": "in another currency",
    "refused": "refused by Odoo",
}


class Stop(Exception):
    """The sync can't go on; ``cause`` is a key of CAUSES."""

    def __init__(self, cause: str):
        super().__init__(cause)
        self.cause = cause


# ── Stripe ──────────────────────────────────────────────────────────────────────────────────
def _get(svc: Services, path: str, params: Any = None, env: str = "live") -> dict[str, Any]:
    from . import sales

    key = sales.secret(svc, "stripe_key", env)
    if not key:
        raise Stop("no_key")
    for attempt in range(4):
        try:
            r = salesstripe.HTTP.get(
                salesstripe.API + path, params=params, headers={"Authorization": f"Bearer {key}"}
            )
        except httpx.HTTPError as exc:
            raise Stop("stripe_down") from exc
        if r.status_code == 429 and attempt < 3:
            SLEEP(2.0)
            continue
        if r.status_code in (401, 403):
            raise Stop("rights")
        if not r.is_success:
            raise Stop("stripe_down")
        try:
            return r.json()
        except ValueError as exc:
            raise Stop("stripe_down") from exc
    raise Stop("stripe_down")


def account(svc: Services, env: str) -> dict[str, str]:
    """The Stripe account the key belongs to: its id and its currency (upper case)."""
    got = _get(svc, "/account", env=env)
    acct = str(got.get("id") or "")
    if not acct.startswith("acct_"):
        raise Stop("stripe_down")
    return {"id": acct, "currency": str(got.get("default_currency") or "").upper()}


def transactions(svc: Services, env: str, since: int) -> list[dict[str, Any]]:
    """Every balance transaction created at or after SINCE, oldest first."""
    out: list[dict[str, Any]] = []
    after = ""
    for _ in range(MAX_PAGES):
        params: list[tuple[str, Any]] = [
            ("limit", PAGE),
            ("created[gte]", int(since)),
            ("expand[]", "data.source"),
        ]
        if after:
            params.append(("starting_after", after))
        got = _get(svc, "/balance_transactions", params, env)
        rows = [r for r in got.get("data") or [] if isinstance(r, dict) and r.get("id")]
        out += rows
        if not got.get("has_more") or not rows:
            break
        after = str(rows[-1]["id"])
    else:
        raise Stop("too_many")  # never a silent cut: Stripe lists the newest first
    out.sort(key=lambda r: (int(r.get("created") or 0), str(r["id"]).lower()))
    return out


# ── a balance transaction as lines ──────────────────────────────────────────────────────────
def _tz(svc: Services) -> dt.tzinfo:
    try:
        return ZoneInfo(str(getattr(svc.settings, "digest_tz", "") or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):
        return dt.UTC


def _source(bt: dict[str, Any]) -> dict[str, Any]:
    src = bt.get("source")
    return src if isinstance(src, dict) else {"id": str(src or "")}


def order_of(bt: dict[str, Any]) -> tuple[str, str]:
    """(belfry order id, invoice number) of a charge made by this belfry's checkout, else
    ("", ""): salesstripe puts both in the payment's metadata."""
    meta = _source(bt).get("metadata")
    meta = meta if isinstance(meta, dict) else {}
    return str(meta.get("belfry_order") or "")[:64], str(meta.get("invoice") or "")[:64]


def is_fee(bt: dict[str, Any]) -> bool:
    return bt.get("type") == "stripe_fee" or bt.get("reporting_category") == "fee"


def customer_of(bt: dict[str, Any]) -> tuple[str, str]:
    """(name, e-mail address) of who paid a charge, as Stripe has them; ("", "") otherwise."""
    src = _source(bt)
    if bt.get("type") not in ("charge", "payment"):
        return "", ""
    bd = src.get("billing_details")
    bd = bd if isinstance(bd, dict) else {}
    name = " ".join(str(bd.get("name") or "").split())[:120]
    email = str(bd.get("email") or src.get("receipt_email") or "").strip().lower()[:200]
    return name, email if "@" in email else ""


def kind_of(bt: dict[str, Any]) -> str:
    kind = str(bt.get("type") or "")
    if is_fee(bt):
        return "fees"
    if kind in ("charge", "payment"):
        return "payments"
    if kind in ("refund", "payment_refund"):
        return "refunds"
    return "payouts" if kind == "payout" else "others"


def label(bt: dict[str, Any], tz: dt.tzinfo) -> str:
    """A line's label in Odoo: the invoice of a belfry order, else what Stripe calls it."""
    kind = str(bt.get("type") or "transaction").replace("_", " ")
    oid, invoice = order_of(bt)
    if invoice or oid:
        return " ".join(x for x in (invoice, f"order {oid}" if oid else "") if x)
    text = " ".join(str(bt.get("description") or "").split())[:100]
    if is_fee(bt):
        return text or "Stripe fee"
    if kind in ("charge", "payment") and (text or customer_of(bt)[0]):
        return text or customer_of(bt)[0]
    if kind == "payout":
        day = _source(bt).get("arrival_date") or bt.get("created") or 0
        return f"Stripe payout {dt.datetime.fromtimestamp(int(day), dt.UTC).date().isoformat()}"
    src = str(_source(bt).get("id") or "")
    return " ".join(x for x in (f"Stripe {kind}", src or str(bt["id"])) if x)


def exponent(currency: str) -> int:
    """How many decimals the smallest unit of CURRENCY (upper case) stands for."""
    return 0 if currency in ZERO_DECIMAL else (3 if currency in THREE_DECIMAL else 2)


def major(minor: int, exp: int) -> float:
    """An amount in the smallest unit as Odoo's number, exactly (never minor / 100)."""
    return float(Decimal(int(minor)).scaleb(-exp))


def lines_for(bt: dict[str, Any], acct: str, journal: int, tz: dt.tzinfo) -> list[dict[str, Any]]:
    """The statement lines of one balance transaction: one, or two when Stripe took a fee from
    a charge or gave one back on a refund."""
    uid = f"stripe:{acct}:{bt['id']}"  # as Stripe writes them: its ids are case-sensitive
    exp = exponent(str(bt.get("currency") or "").upper())
    day = dt.datetime.fromtimestamp(int(bt.get("created") or 0), tz).date().isoformat()
    kind = str(bt.get("type") or "")
    gross = kind in GROSS
    fee = int(bt.get("fee") or 0)
    cents = int(bt.get("amount") or 0) if gross else int(bt.get("net") or 0)
    oid, invoice = order_of(bt)
    name, email = customer_of(bt)
    note = {
        "provider": "stripe",
        "account": acct,
        "balanceTransaction": str(bt["id"]),
        "type": kind,
        "reportingCategory": str(bt.get("reporting_category") or ""),
        "currency": str(bt.get("currency") or "").upper(),
        "amount": int(bt.get("amount") or 0),
        "fee": fee,
        "net": int(bt.get("net") or 0),
        "source": str(_source(bt).get("id") or ""),
        **({"order": oid} if oid else {}),
        **({"invoice": invoice} if invoice else {}),
        **({"customerName": name} if name else {}),
        **({"customerEmail": email} if email else {}),
    }
    out = [
        {
            # "_…": for this module only, never sent to Odoo
            "_kind": kind_of(bt),
            "_who": {"name": name, "email": email, "order": oid},
            "_minor": cents,
            "journal_id": journal,
            "date": day,
            "payment_ref": label(bt, tz),
            "amount": major(cents, exp),
            "unique_import_id": uid,
            "narration": json.dumps(note, sort_keys=True),
        }
    ]
    if gross and fee:
        out.append(
            {
                "_kind": "fees",
                "_minor": -fee,
                "journal_id": journal,
                "date": day,
                "payment_ref": "Stripe fee",
                "amount": major(-fee, exp),
                "unique_import_id": uid + ":fee",
                "narration": json.dumps(
                    {"provider": "stripe", "kind": "fee", "of": str(bt["id"]), "fee": fee},
                    sort_keys=True,
                ),
            }
        )
    return out


# ── Odoo ────────────────────────────────────────────────────────────────────────────────────
def _odoo(fn, *a: Any, **k: Any) -> Any:
    try:
        return fn(*a, **k)
    except OdooError as exc:
        status = int((exc.data or {}).get("status") or 0)
        refused = 400 <= status < 500 and status != 429
        raise Stop("odoo_refused" if refused else "odoo_down") from exc
    except (httpx.HTTPError, OSError) as exc:
        raise Stop("odoo_down") from exc


def _remote(svc: Services, env: str):
    from . import sales, salesodoo

    if not sales.odoo_ready(svc, env):
        raise Stop("no_odoo")
    return salesodoo.client_for(svc, env)


def _company(svc: Services, remote: Any, env: str, journal: dict[str, Any] | None = None) -> int:
    from . import sales
    from .core import m2o_id

    picked = sales.settings(svc, env)["company"]
    if picked:
        return int(picked)
    if journal and m2o_id(journal.get("company_id")):
        return int(m2o_id(journal["company_id"]))
    rows = _odoo(remote.search_read, "res.company", [], ["id", "name"], limit=1)
    if not rows:
        raise Stop("odoo_refused")
    return int(rows[0]["id"])


def _company_facts(remote: Any, company: int) -> tuple[str, str]:
    """(the company's currency, its lock date or "")."""
    from .core import m2o_id

    rows = _odoo(
        remote.search_read,
        "res.company",
        [["id", "=", company]],
        ["currency_id", "fiscalyear_lock_date", "hard_lock_date"],
        limit=1,
    )
    row = rows[0] if rows else {}
    cur = row.get("currency_id")
    code = str(cur[1]) if isinstance(cur, list) and len(cur) > 1 else ""
    if not code and m2o_id(cur):
        got = _odoo(remote.search_read, "res.currency", [["id", "=", m2o_id(cur)]], ["name"])
        code = str(got[0]["name"]) if got else ""
    lock = max(str(row.get(k) or "") for k in ("fiscalyear_lock_date", "hard_lock_date"))
    return code.upper(), lock[:10]


def odoo_identity(svc: Services, env: str) -> str:
    """Which Odoo database ENV is connected to, as a short hash: a journal's id means nothing
    in another database."""
    from . import sales

    st = sales.settings(svc, env)
    where = f"{(st['odoo_url'] or '').rstrip('/').lower()}|{st['odoo_db'] or ''}"
    return hashlib.sha256(where.encode()).hexdigest()[:16]


def journal_label(j: dict[str, Any]) -> str:
    code = str(j.get("code") or "").strip()
    return f"{j['name']} ({code})" if code else str(j["name"])


def journals(svc: Services, env: str) -> list[dict[str, Any]]:
    """The bank journals of ENV's Odoo, for the page's autocomplete: id and label."""
    from . import sales

    remote = _remote(svc, env)
    company = sales.settings(svc, env)["company"]
    rows = _odoo(
        remote.search_read,
        "account.journal",
        [["type", "=", "bank"], *([["company_id", "=", int(company)]] if company else [])],
        ["id", "name", "code", "company_id", "type"],
    )
    return [{**r, "label": journal_label(r)} for r in rows]


def pick_journal(svc: Services, env: str, text: str, confirmed: bool = False) -> dict[str, Any]:
    """The journal an admin typed (its label or its name, exactly). Stop("journal_gone") when
    no journal has that name; Stop("confirm") when it has to be confirmed first (``_propose``)."""
    _not_running(svc, env)
    want = " ".join(text.split()).lower()
    found = [
        j
        for j in journals(svc, env)
        if want and want in (j["label"].lower(), str(j["name"]).lower())
    ]
    if len(found) != 1:
        raise Stop("journal_gone")
    return _propose(svc, env, found[0], confirmed)


def _propose(svc: Services, env: str, j: dict[str, Any], confirmed: bool) -> dict[str, Any]:
    """One journal (the owner, 2026-12-08): the journal the sync fills is also the one card
    payments are registered in, so Odoo matches a payment with its line. That changes what
    happens to new orders (their card payment is booked there), so a pick that changes
    ``card_journal`` is kept aside until an admin confirms it, with the names of both."""
    from . import sales

    st = sales.settings(svc, env)
    card = st["card_journal"]
    if card == int(j["id"]) or confirmed:
        _save_pick(svc, env, j)
        return j
    was = ""
    if card:
        got = _odoo(
            _remote(svc, env).search_read,
            "account.journal",
            [["id", "=", int(card)]],
            ["id", "name", "code"],
            limit=1,
        )
        was = journal_label(got[0]) if got else "another journal"
    store = sales.store(svc)
    store.set_sync(
        env,
        {
            **store.sync(env),
            "pending": {
                "id": int(j["id"]),
                "label": j["label"],
                "was": was,
                "odoo": odoo_identity(svc, env),
            },
        },
    )
    raise Stop("confirm")


def confirm_journal(svc: Services, env: str) -> dict[str, Any]:
    """An admin confirmed the pick kept aside: it is picked now, if Odoo still has it."""
    from . import sales

    _not_running(svc, env)
    pending = sales.store(svc).sync(env).get("pending") or {}
    # the journal that was shown, in the Odoo it was shown from: its id AND its name
    found = [
        j
        for j in journals(svc, env)
        if j["id"] == pending.get("id")
        and j["label"] == pending.get("label")
        and pending.get("odoo") == odoo_identity(svc, env)
    ]
    if not found:
        cancel_journal(svc, env)
        raise Stop("journal_gone")
    _save_pick(svc, env, found[0])
    return found[0]


def cancel_journal(svc: Services, env: str) -> None:
    from . import sales

    store = sales.store(svc)
    state = store.sync(env)
    state.pop("pending", None)
    store.set_sync(env, state)


def clear_journal(svc: Services, env: str) -> None:
    """No journal: the sync is off. ``card_journal`` stays as it is, so card payments are
    never silently back to "not booked"."""

    _not_running(svc, env)
    _forget(svc, env)


def _forget(svc: Services, env: str, reason: str = "", mail: bool = False) -> None:
    """No journal any more: the switch off, nothing previewed, no first run done. REASON (a
    key of CAUSES) when it was not the admin's own doing: kept in the Store and shown on the
    page and the summary until a journal is picked again; MAIL: the admins hear of it once."""
    from . import sales

    was_on = bool(sales.settings(svc, env)["stripe_sync"])
    sales.save_settings(
        svc,
        {
            "stripe_journal": None,
            "stripe_journal_name": "",
            "stripe_account": None,
            "stripe_odoo": None,
            "stripe_sync": False,
        },
        env,
    )
    kept = {"forgotten": reason, "forgotten_at": int(time.time())} if reason else {}
    sales.store(svc).set_sync(env, kept)
    if reason and mail and was_on:
        _mail(svc, env, reason)


def odoo_connection_saved(svc: Services, env: str, before: str) -> None:
    """ENV's Odoo connection was saved (plugins.py). When it is another database than BEFORE
    (``odoo_identity``), the sync's pick is forgotten: its journal id belongs to the old one.
    The page says why until a journal is picked again."""
    from . import sales

    if sales.settings(svc, env)["stripe_journal"] and before != odoo_identity(svc, env):
        _forget(svc, env, "odoo_changed")
        log.info("stripe sync (%s): the Odoo connection changed; the journal pick is cleared", env)


def _not_running(svc: Services, env: str) -> None:
    from . import sales

    if sales.store(svc).sync_running(env, RUN_MAX):
        raise Stop("running")


def _save_pick(svc: Services, env: str, j: dict[str, Any]) -> None:
    """Pick J: the sync's journal and the card payments' journal, together. Orders already
    flagged ``payment_not_booked`` are not touched: nothing is booked back."""
    from . import sales

    st = sales.settings(svc, env)
    values: dict[str, Any] = {
        "stripe_journal": int(j["id"]),
        "stripe_journal_name": j["label"],
        "stripe_odoo": odoo_identity(svc, env),
        "card_journal": int(j["id"]),
    }
    if not st["stripe_sync_since"]:
        # the day to sync from is fixed when the journal is picked, never worked out again
        values["stripe_sync_since"] = default_since(svc)
    store = sales.store(svc)
    if st["stripe_journal"] != int(j["id"]) or st["stripe_odoo"] != values["stripe_odoo"]:
        # another journal: its lines may come from another account, and nothing was previewed
        values.update(stripe_account=None, stripe_sync=False)
        store.set_sync(env, {})
    else:
        state = store.sync(env)
        state.pop("pending", None)
        store.set_sync(env, state)
    sales.save_settings(svc, values, env)


def create_journal(svc: Services, env: str, name: str, confirmed: bool = False) -> dict[str, Any]:
    """A bank journal named NAME, made only when an admin presses the button; a journal that has
    that name already is picked instead of a second one. Odoo derives its code. Picking it
    follows ``_propose``: Stop("confirm") when the card payments' journal would change."""
    name = " ".join(name.split())
    if not name or len(name) > NAME_MAX:
        raise Stop("name")
    _not_running(svc, env)
    remote = _remote(svc, env)
    have = [j for j in journals(svc, env) if str(j["name"]).lower() == name.lower()]
    if not have:
        company = _company(svc, remote, env)
        currency, _lock = _company_facts(remote, company)
        if account(svc, env)["currency"] != currency:
            raise Stop("currency")
        _odoo(
            remote.create, "account.journal", {"name": name, "type": "bank", "company_id": company}
        )
        have = [j for j in journals(svc, env) if str(j["name"]).lower() == name.lower()]
        if not have:
            raise Stop("odoo_refused")
        log.info("stripe sync: a bank journal was made in Odoo (%s)", env)
    return _propose(svc, env, have[0], confirmed)


def _existing(remote: Any, ids: list[str]) -> dict[str, int]:
    """Which of these import ids Odoo has, with the journal each is in."""
    from .core import m2o_id

    out: dict[str, int] = {}
    for i in range(0, len(ids), 200):
        rows = _odoo(
            remote.search_read,
            LINE,
            [["unique_import_id", "in", ids[i : i + 200]]],
            ["unique_import_id", "journal_id"],
        )
        for r in rows:
            out[str(r["unique_import_id"])] = int(m2o_id(r.get("journal_id")) or 0)
    return out


# ── the plan, the preview, the run ──────────────────────────────────────────────────────────
def default_since(svc: Services) -> str:
    """The day the page proposes to sync from: the first of this month."""
    return dt.datetime.now(_tz(svc)).date().replace(day=1).isoformat()


def _cutoff(svc: Services, env: str) -> str:
    """The saved day to sync from. It is saved with the journal and never recomputed: a new
    month must not move it. Stop("no_journal") when there is none."""
    from . import sales

    since = str(sales.settings(svc, env)["stripe_sync_since"] or "")
    try:
        return dt.date.fromisoformat(since).isoformat()
    except ValueError:
        raise Stop("no_journal") from None


def plan(svc: Services, env: str, recent: bool = False) -> dict[str, Any]:
    """What a run would do, read from Stripe and Odoo; makes nothing. RECENT (the tick): only
    the transactions since LOOKBACK_DAYS before the newest one already synced."""
    from . import sales

    st = sales.settings(svc, env)
    journal = st["stripe_journal"]
    if not journal:
        raise Stop("no_journal")
    remote = _remote(svc, env)
    acct = account(svc, env)
    if st["stripe_account"] and st["stripe_account"] != acct["id"]:
        raise Stop("wrong_account")
    found = _odoo(
        remote.search_read,
        "account.journal",
        [["id", "=", int(journal)]],
        ["id", "name", "code", "company_id", "type"],
        limit=1,
    )
    if st["stripe_odoo"] != odoo_identity(svc, env) or not found or found[0].get("type") != "bank":
        # another database, or no bank journal under that id any more: never write there. The
        # pick is forgotten (the switch off, nothing previewed, no first run done), the reason
        # is kept for the page and mailed once, and the journal is asked again.
        _forget(svc, env, "odoo_changed", mail=True)
        raise Stop("odoo_changed")
    if journal_label(found[0]) != st["stripe_journal_name"]:
        # the same journal in the same database, renamed (or its code changed): its new name
        # is kept and the sync carries on
        sales.save_settings(svc, {"stripe_journal_name": journal_label(found[0])}, env)
    currency, lock = _company_facts(remote, _company(svc, remote, env, found[0]))
    if currency != acct["currency"]:
        raise Stop("currency")
    tz = _tz(svc)
    cutoff = _cutoff(svc, env)
    since = int(dt.datetime.combine(dt.date.fromisoformat(cutoff), dt.time(), tz).timestamp())
    newest = int(sales.store(svc).sync(env).get("newest") or 0)
    if recent and newest:
        since = max(since, newest - LOOKBACK_DAYS * 86400)
    bts = transactions(svc, env, since)
    wanted: list[dict[str, Any]] = []
    skipped = {k: 0 for k in REASONS}
    others = 0
    for bt in bts:
        if str(bt.get("currency") or "").upper() != currency:
            skipped["currency"] += 1
            continue
        if not order_of(bt)[0] and bt.get("type") in ("charge", "payment"):
            others += 1
        wanted += lines_for(bt, acct["id"], int(journal), tz)
    have = _existing(remote, [w["unique_import_id"] for w in wanted])
    todo = []
    for w in wanted:
        where = have.get(w["unique_import_id"])
        if where is not None:
            skipped["elsewhere"] += where != int(journal)
        elif lock and w["date"] <= lock:
            skipped["locked"] += 1
        else:
            todo.append(w)
    return {
        "account": acct["id"],
        "journal": int(journal),
        "cutoff": cutoff,
        "lines": todo,
        "count": len(todo),
        "total": sum(int(w["_minor"]) for w in todo),
        "currency": currency,
        "from": todo[0]["date"] if todo else "",
        "to": todo[-1]["date"] if todo else "",
        "transactions": len(bts),
        "others": others,
        "kinds": _kinds(todo),
        "skipped": {k: v for k, v in skipped.items() if v},
        "newest": max((int(b.get("created") or 0) for b in bts), default=newest),
    }


def _kinds(rows: list[dict[str, Any]]) -> dict[str, int]:
    out = {k: sum(1 for r in rows if r.get("_kind") == k) for k in KINDS}
    return {k: v for k, v in out.items() if v}


def _seen(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("account", "journal", "cutoff")}


def preview(svc: Services, env: str) -> dict[str, Any]:
    """Read both sides and keep what a run would add (counts, dates and a total: no line)."""
    from . import sales

    p = plan(svc, env)
    kept = {
        **_seen(p),
        **{
            k: p[k]
            for k in ("count", "total", "currency", "from", "to", "others", "kinds", "skipped")
        },
        "at": sales.iso(sales.now()),
    }
    store = sales.store(svc)
    store.set_sync(env, {**store.sync(env), "preview": kept, "error": "", "error_at": 0})
    return kept


def previewed(svc: Services, env: str) -> bool:
    """A preview of this cutoff, journal and account was made: a run may write."""
    from . import sales

    st = sales.settings(svc, env)
    seen = sales.store(svc).sync(env).get("preview") or {}
    try:
        cutoff = _cutoff(svc, env)
    except Stop:
        return False
    return bool(
        seen
        and st["stripe_journal"]
        and st["stripe_odoo"] == odoo_identity(svc, env)
        and seen.get("journal") == st["stripe_journal"]
        and seen.get("cutoff") == cutoff
        and seen.get("account") == (st["stripe_account"] or seen.get("account"))
    )


def _sent(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def _missing(remote: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those of ROWS Odoo does not have, asked now: right before they are made, whatever a
    plan read earlier. Nothing here relies on Odoo refusing a second line with the same id."""
    have = _existing(remote, [r["unique_import_id"] for r in rows])
    return [r for r in rows if r["unique_import_id"] not in have]


def _create(
    svc: Services, env: str, remote: Any, rows: list[dict[str, Any]], contacts: bool, alive: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Make these lines → (the rows made, the rows Odoo refused, how many contacts were made).

    A hundred at once, one by one when Odoo refuses the hundred. Before every lot, in this
    order: its contacts are made; ALIVE() gives the run's sign of life and, when the run lost
    its environment to another one, stops it at once (Stop("running")); and the lot is looked
    up in Odoo again, right before it is made, so a line another run made meanwhile is left.
    Until Odoo has taken a first line the lots are of one line; three of them refused in a row
    with none taken stop the run (Stop("odoo_refused")): an Odoo that takes no line gets no
    more contacts. A line refused on its own is that line's failure, not the run's.
    Odoo not answering stops the run (Stop("odoo_down")): what is left stays due."""
    made: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    people = i = 0

    def fresh(lot: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not alive():
            raise Stop("running")
        return _missing(remote, lot)

    while i < len(rows):
        size = CHUNK if made else 1
        chunk = rows[i : i + size]
        i += size
        if contacts:
            people += _contacts(svc, env, remote, _missing(remote, chunk))
        chunk = fresh(chunk)
        if not chunk:
            continue
        try:
            _odoo(remote.call, LINE, "create", vals_list=[_sent(r) for r in chunk])
            made += chunk
            continue
        except Stop as stop:
            if stop.cause != "odoo_refused":
                raise
        if len(chunk) == 1:
            refused += chunk
            if not made and len(refused) >= 3:
                raise Stop("odoo_refused")
            continue
        for row in chunk:
            if not fresh([row]):
                continue
            try:
                _odoo(remote.call, LINE, "create", vals_list=[_sent(row)])
                made.append(row)
            except Stop as stop:
                if stop.cause != "odoo_refused":
                    raise
                refused.append(row)
    if not made and len(refused) >= 2:
        raise Stop("odoo_refused")  # several lines tried, none taken: Odoo takes no line
    return made, refused, people


def _by_email(remote: Any, email: str) -> int | None:
    """The oldest contact whose address is exactly EMAIL, case ignored. ``=ilike`` reads ``%``
    and ``_`` as wildcards (and ``_`` is common in addresses), so they are escaped, and what
    Odoo returns is compared again here: a contact with another address is never used."""
    want = email.strip().casefold()
    pattern = email.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    got = _odoo(remote.search_read, "res.partner", [["email", "=ilike", pattern]], ["id", "email"])
    same = [int(r["id"]) for r in got if str(r.get("email") or "").strip().casefold() == want]
    return min(same, default=None)


def _contacts(svc: Services, env: str, remote: Any, rows: list[dict[str, Any]]) -> int:
    """Give each payment's line its contact in Odoo (``partner_id``): the belfry order's own
    when it has one, else the oldest contact with exactly that e-mail address, else a new one
    (name and address only). Never matched by name: two people with one name would get each
    other's payments. A payment without an address gets none. → how many were made. A contact
    Odoo refuses to find or make leaves the line without one: the line still goes in."""
    from . import sales

    made = 0
    known: dict[str, int | None] = {}
    for row in rows:
        who = row.get("_who") or {}
        name, email, oid = who.get("name") or "", who.get("email") or "", who.get("order") or ""
        key = f"order:{oid}" if oid else email
        if not key:
            continue
        if key not in known:
            found: int | None = None
            try:
                o = sales.store(svc).order(oid) if oid else None
                if o and sales.env_of(o) == env and o.get("odoo_partner"):
                    found = int(o["odoo_partner"])
                if found is None and email:
                    found = _by_email(remote, email)
                    if found is None:
                        shown = name or email.split("@")[0].replace(".", " ").title()
                        found = int(
                            _odoo(remote.create, "res.partner", {"name": shown, "email": email})
                        )
                        made += 1
            except Stop as stop:
                if stop.cause != "odoo_refused":
                    raise
            known[key] = found
        if known[key]:
            row["partner_id"] = known[key]
    return made


def run(svc: Services, env: str, recent: bool = False, checked: bool = False) -> dict[str, Any]:
    """Add what is missing. Needs a preview of the same cutoff, journal and account, and for
    the very first run the admin's word (CHECKED) that Odoo won't count card payments twice.
    One run per environment at a time: a second one is refused at once (Stop("running"))."""
    from . import sales

    if not previewed(svc, env):
        raise Stop("no_preview")
    store = sales.store(svc)
    state = store.sync(env)
    if not checked and not state.get("last"):
        raise Stop("check")
    if time.time() < int(state.get("settle_until") or 0):
        raise Stop("settling")
    token = store.sync_lock(env, RUN_MAX)
    if not token:
        raise Stop("running")
    try:
        return _run(svc, env, recent, lambda: store.sync_alive(env, token))
    finally:
        store.sync_unlock(env, token)  # only its own: a run that lost the lock frees nothing


def _run(svc: Services, env: str, recent: bool, alive: Any) -> dict[str, Any]:
    from . import sales

    store = sales.store(svc)
    p = plan(svc, env, recent=recent)
    if (store.sync(env).get("preview") or {}).get("account") != p["account"]:
        raise Stop("no_preview")
    remote = _remote(svc, env)
    st = sales.settings(svc, env)
    if not st["stripe_account"]:
        sales.save_settings(svc, {"stripe_account": p["account"]}, env)
    try:
        rows, refused, contacts = _create(
            svc, env, remote, p["lines"], not st["stripe_no_partners"], alive
        )
    except Stop as stop:
        if stop.cause == "odoo_down":
            # Odoo may still be writing what it did not answer for: wait before reading it
            # again, or a line it commits late would be made a second time
            store.set_sync(env, {**store.sync(env), "settle_until": int(time.time()) + SETTLE})
        raise
    if not alive():
        raise Stop("running")  # another run took over: the state is its to write
    made = len(rows)
    skipped = dict(p["skipped"])
    if refused:
        skipped["refused"] = len(refused)
    state = store.sync(env)
    last = {
        "at": sales.iso(sales.now()),
        "added": made,
        "kinds": _kinds(rows),
        "contacts": contacts,
        "skipped": skipped,
        # the lines Odoo refused, by Stripe's own id (no name): they stay due and are shown
        "refused": [r["unique_import_id"].split(":", 2)[2] for r in refused][:5],
        "others": p["others"],
    }
    store.set_sync(
        env,
        {
            **state,  # "due" is left as it is: a webhook heard during this run still counts
            # what was previewed is done: the page shows the run, a new run needs no new preview
            "preview": {**(state.get("preview") or {}), "done": True},
            "last": last,
            "added": int(state.get("added") or 0) + made,
            "newest": p["newest"],
            "error": "",
            "error_at": 0,
            "streak": 0,
        },
    )
    log.info("stripe sync (%s): %d lines added, %d not added", env, made, sum(skipped.values()))
    return last


def failed(svc: Services, env: str, cause: str, mail: bool = True) -> None:
    """Keep a refusal for the page. MAIL (the tick): the admins are mailed when the same cause
    was met at two tries in a row, and at most once a day per cause, so one timeout or a
    connection that comes and goes mails nobody."""
    from . import sales

    cause = cause if cause in CAUSES else "odoo_down"
    store = sales.store(svc)
    state = store.sync(env)
    now = int(time.time())
    streak = int(state.get("streak") or 0) + 1 if state.get("error") == cause else 1
    mails = dict(state.get("mails") or {})
    send = (
        mail
        and streak >= 2
        and cause not in ("running", "settling")  # they pass by themselves: never mailed
        and now - int(mails.get(cause) or 0) >= MAIL_EVERY
    )
    if send:
        mails[cause] = now
    store.set_sync(
        env,
        {
            **state,
            "error": cause,
            "error_at": now,
            "streak": streak if mail else int(state.get("streak") or 0),
            "mails": mails,
        },
    )
    log.warning("stripe sync (%s): stopped: %s", env, cause)
    if send:
        _mail(svc, env, cause)


def _mail(svc: Services, env: str, cause: str) -> None:
    from . import console

    mailer = getattr(svc.odoo, "mailer", None)
    emails = sorted({e for e in console.admin_emails(svc) if e and "@" in e})
    if mailer is None or not emails:
        return
    community = svc.settings.community_name or "Your belfry"
    where = "the test environment" if env == "test" else "production"
    try:
        mailer.send(
            emails,
            f"{community}: the Stripe sync to Odoo stopped",
            [
                f"The sync of Stripe into Odoo ({where}) stopped:",
                CAUSES[cause],
                "It tries again by itself, and when you press Try again.",
            ],
            button=(
                console.console_url(svc.settings) + f"/plugins/stripe/{env}/odoo",
                "Open the sync",
            ),
        )
    except Exception as exc:  # noqa: BLE001 — the page still says it
        log.warning("stripe sync: the admins' mail failed: %s", type(exc).__name__)


def nudge(svc: Services, env: str) -> None:
    """Stripe's webhook was heard for ENV: sync it at the next tick, not only at the hour.
    Does nothing (no write, no call) while the switch is off."""
    from . import sales

    if not sales.settings(svc, env)["stripe_sync"]:
        return
    store = sales.store(svc)
    state = store.sync(env)
    if not state.get("due"):
        store.set_sync(env, {**state, "due": True})


def _wait(state: dict[str, Any]) -> int:
    """How long the tick waits after the failure kept in STATE. What passes by itself (a
    timeout, a 5xx, a 429, a run still going): the next tick, then 30 minutes, then an hour.
    A refusal: the next tick once, then BACKOFF."""
    cause = state.get("error")
    streak = max(int(state.get("streak") or 0), 1)
    if not cause:
        return 0
    if cause in TRANSIENT:
        return (TICK, 1800, EVERY)[min(streak, 3) - 1]
    return 0 if streak < 2 else BACKOFF


def round_(svc: Services) -> None:
    """The tick's job: each environment whose switch is on, whose journal is set and whose
    Odoo is connected, once an hour and after a webhook. With the switch off nothing is asked
    of Stripe or Odoo."""
    from . import sales

    for env in sales.ENVS:
        st = sales.settings(svc, env)
        if not (st["stripe_sync"] and st["stripe_journal"] and sales.odoo_ready(svc, env)):
            continue
        store = sales.store(svc)
        state = store.sync(env)
        now = int(time.time())
        if not state.get("last"):
            continue  # never synced by hand: the first run is an admin's, never the tick's
        if state.get("error"):
            if now - int(state.get("error_at") or 0) < _wait(state):
                continue
        elif not state.get("due") and now - int(state.get("tried_at") or 0) < EVERY:
            continue
        store.set_sync(env, {**state, "tried_at": now, "due": False})
        try:
            run(svc, env, recent=True)
        except Stop as stop:
            failed(svc, env, stop.cause)
        except Exception as exc:  # noqa: BLE001 — never a message: it may quote a record
            log.warning("stripe sync (%s): failed: %s", env, type(exc).__name__)
            failed(svc, env, "odoo_down")


__all__ = [
    "CAUSES",
    "REASONS",
    "Stop",
    "cancel_journal",
    "clear_journal",
    "confirm_journal",
    "create_journal",
    "default_since",
    "failed",
    "journals",
    "nudge",
    "odoo_connection_saved",
    "odoo_identity",
    "pick_journal",
    "plan",
    "preview",
    "previewed",
    "round_",
    "run",
]
