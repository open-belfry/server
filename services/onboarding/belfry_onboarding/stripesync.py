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

No personal data leaves for Odoo, the store or the log: a line's label is the belfry order's
invoice number, else the transaction's type and id; Stripe's description is used only for
Stripe's own fees and only without an ``@``.

Nothing runs by itself: ``stripe_sync`` is off until an admin turns it on, and a first run needs a
preview of the same cutoff, journal and account (``preview`` reads both sides and makes nothing).
A refusal (the key's rights, another Stripe account, the journal gone, Odoo refusing) becomes a
state on the page and one mail per cause; the tick then waits ``BACKOFF`` before it tries again.

Statements (closing one on each automatic payout) are not made here yet: lines without a
statement are valid in Odoo.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import time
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


def label(bt: dict[str, Any], tz: dt.tzinfo) -> str:
    """A line's label: never a name or an address."""
    kind = str(bt.get("type") or "transaction").replace("_", " ")
    oid, invoice = order_of(bt)
    if invoice or oid:
        return " ".join(x for x in (invoice, f"order {oid}" if oid else "") if x)
    if is_fee(bt):
        text = " ".join(str(bt.get("description") or "").split())[:100]
        return text if text and "@" not in text else "Stripe fee"
    if kind == "payout":
        day = _source(bt).get("arrival_date") or bt.get("created") or 0
        return f"Stripe payout {dt.datetime.fromtimestamp(int(day), dt.UTC).date().isoformat()}"
    src = str(_source(bt).get("id") or "")
    return " ".join(x for x in (f"Stripe {kind}", src or str(bt["id"])) if x)


def lines_for(bt: dict[str, Any], acct: str, journal: int, tz: dt.tzinfo) -> list[dict[str, Any]]:
    """The statement lines of one balance transaction: one, or two when Stripe took a fee from
    a charge or gave one back on a refund."""
    uid = f"stripe:{acct}:{bt['id']}".lower()
    day = dt.datetime.fromtimestamp(int(bt.get("created") or 0), tz).date().isoformat()
    kind = str(bt.get("type") or "")
    gross = kind in GROSS
    fee = int(bt.get("fee") or 0)
    cents = int(bt.get("amount") or 0) if gross else int(bt.get("net") or 0)
    oid, invoice = order_of(bt)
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
    }
    out = [
        {
            "journal_id": journal,
            "date": day,
            "payment_ref": label(bt, tz),
            "amount": cents / 100,
            "unique_import_id": uid,
            "narration": json.dumps(note, sort_keys=True),
        }
    ]
    if gross and fee:
        out.append(
            {
                "journal_id": journal,
                "date": day,
                "payment_ref": "Stripe fee",
                "amount": -fee / 100,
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
        ["id", "name", "code", "company_id"],
    )
    return [{**r, "label": journal_label(r)} for r in rows]


def pick_journal(svc: Services, env: str, text: str) -> dict[str, Any]:
    """The journal an admin typed (its label or its name, exactly), saved with the Stripe
    account its lines come from. Stop("journal_gone") when no journal has that name."""
    want = " ".join(text.split()).lower()
    found = [
        j
        for j in journals(svc, env)
        if want and want in (j["label"].lower(), str(j["name"]).lower())
    ]
    if len(found) != 1:
        raise Stop("journal_gone")
    j = found[0]
    _save_pick(svc, env, j)
    return j


def _save_pick(svc: Services, env: str, j: dict[str, Any]) -> None:
    from . import sales

    st = sales.settings(svc, env)
    values: dict[str, Any] = {"stripe_journal": int(j["id"]), "stripe_journal_name": j["label"]}
    if st["stripe_journal"] != int(j["id"]):
        # another journal: its lines may come from another account, and nothing was previewed
        values.update(stripe_account=None, stripe_sync=False)
        sales.store(svc).set_sync(env, {})
    sales.save_settings(svc, values, env)


def create_journal(svc: Services, env: str, name: str) -> dict[str, Any]:
    """A bank journal named NAME, made only when an admin presses the button; a journal that has
    that name already is picked instead of a second one. Odoo derives its code."""
    name = " ".join(name.split())
    if not name or len(name) > NAME_MAX:
        raise Stop("name")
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
    _save_pick(svc, env, have[0])
    return have[0]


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
def _cutoff(svc: Services, env: str) -> str:
    from . import sales

    since = str(sales.settings(svc, env)["stripe_sync_since"] or "")
    try:
        return dt.date.fromisoformat(since).isoformat()
    except ValueError:
        return dt.datetime.now(_tz(svc)).date().replace(day=1).isoformat()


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
        ["id", "name", "code", "company_id"],
        limit=1,
    )
    if not found:
        raise Stop("journal_gone")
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
        "total": round(sum(int(round(w["amount"] * 100)) for w in todo)),
        "from": todo[0]["date"] if todo else "",
        "to": todo[-1]["date"] if todo else "",
        "transactions": len(bts),
        "others": others,
        "skipped": {k: v for k, v in skipped.items() if v},
        "newest": max((int(b.get("created") or 0) for b in bts), default=newest),
    }


def _seen(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("account", "journal", "cutoff")}


def preview(svc: Services, env: str) -> dict[str, Any]:
    """Read both sides and keep what a run would add (counts, dates and a total: no line)."""
    from . import sales

    p = plan(svc, env)
    kept = {
        **_seen(p),
        **{k: p[k] for k in ("count", "total", "from", "to", "transactions", "others", "skipped")},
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
    return bool(
        seen
        and st["stripe_journal"]
        and seen.get("journal") == st["stripe_journal"]
        and seen.get("cutoff") == _cutoff(svc, env)
        and seen.get("account") == (st["stripe_account"] or seen.get("account"))
    )


def _create(remote: Any, rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Make these lines: a chunk at once, one by one when the chunk fails. → (made, refused).
    Odoo not answering stops the run (Stop("odoo_down")): what is left stays due."""
    made = refused = 0
    for i in range(0, len(rows), CHUNK):
        chunk = rows[i : i + CHUNK]
        try:
            _odoo(remote.call, LINE, "create", vals_list=chunk)
            made += len(chunk)
            continue
        except Stop as stop:
            if stop.cause != "odoo_refused" or len(chunk) == 1:
                if stop.cause != "odoo_refused":
                    raise
                refused += 1
                continue
        for row in chunk:
            try:
                _odoo(remote.call, LINE, "create", vals_list=[row])
                made += 1
            except Stop as stop:
                if stop.cause != "odoo_refused":
                    raise
                refused += 1
    return made, refused


def run(svc: Services, env: str, recent: bool = False) -> dict[str, Any]:
    """Add what is missing. Needs a preview of the same cutoff, journal and account."""
    from . import sales

    if not previewed(svc, env):
        raise Stop("no_preview")
    p = plan(svc, env, recent=recent)
    if (sales.store(svc).sync(env).get("preview") or {}).get("account") != p["account"]:
        raise Stop("no_preview")
    remote = _remote(svc, env)
    if not sales.settings(svc, env)["stripe_account"]:
        sales.save_settings(svc, {"stripe_account": p["account"]}, env)
    made, refused = _create(remote, p["lines"])
    skipped = dict(p["skipped"])
    if refused:
        skipped["refused"] = refused
    store = sales.store(svc)
    state = store.sync(env)
    last = {
        "at": sales.iso(sales.now()),
        "added": made,
        "skipped": skipped,
        "others": p["others"],
    }
    store.set_sync(
        env,
        {
            **state,
            # what was previewed is done: the page shows the run, a new run needs no new preview
            "preview": {**(state.get("preview") or {}), "done": True},
            "last": last,
            "added": int(state.get("added") or 0) + made,
            "newest": p["newest"] if not refused else int(state.get("newest") or 0),
            "error": "",
            "error_at": 0,
            "mailed": "",
        },
    )
    log.info("stripe sync (%s): %d lines added, %d not added", env, made, sum(skipped.values()))
    return last


def failed(svc: Services, env: str, cause: str, mail: bool = True) -> None:
    """Keep a refusal for the page; mail the admins once per cause."""
    from . import sales

    cause = cause if cause in CAUSES else "odoo_down"
    store = sales.store(svc)
    state = store.sync(env)
    first = state.get("mailed") != cause
    store.set_sync(
        env,
        {**state, "error": cause, "error_at": int(time.time()), "mailed": cause if mail else ""},
    )
    log.warning("stripe sync (%s): stopped: %s", env, cause)
    if mail and first:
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
                "It tries again by itself every few hours, and when you press Sync now.",
            ],
            button=(console.console_url(svc.settings) + "/plugins/stripe/odoo", "Open the sync"),
        )
    except Exception as exc:  # noqa: BLE001 — the page still says it
        log.warning("stripe sync: the admins' mail failed: %s", type(exc).__name__)


def round_(svc: Services) -> None:
    """The tick's job: each environment whose switch is on, whose journal is set and whose
    Odoo is connected. A refusal waits BACKOFF before the next try."""
    from . import sales

    for env in sales.ENVS:
        st = sales.settings(svc, env)
        if not (st["stripe_sync"] and st["stripe_journal"] and sales.odoo_ready(svc, env)):
            continue
        state = sales.store(svc).sync(env)
        if state.get("error") and time.time() - int(state.get("error_at") or 0) < BACKOFF:
            continue
        try:
            run(svc, env, recent=True)
        except Stop as stop:
            failed(svc, env, stop.cause)


__all__ = [
    "CAUSES",
    "REASONS",
    "Stop",
    "create_journal",
    "failed",
    "journals",
    "pick_journal",
    "plan",
    "preview",
    "previewed",
    "round_",
    "run",
]
