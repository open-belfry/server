"""``belfry.<domain>/plugins``: the services a belfry plugs into, for its admins (docs/sales.md §2
and §9). Three plugins, each with its own page:

- **Stripe** (``/plugins/stripe``): a summary with no form. Production and Test each have their
  own page (``/plugins/stripe/live``, ``/plugins/stripe/test``) with their restricted key, webhook
  signing secret and webhook URL (``/hooks/stripe`` and ``/hooks/stripe/test``). Production
  refuses a test key (``sk_test_`` / ``rk_test_``), Test refuses a live one.
  ``/plugins/stripe/live/odoo`` and ``/plugins/stripe/test/odoo`` set up the sync of Stripe
  into a journal of that environment's Odoo (stripesync.py, docs/sales.md §15): the journal by
  name, a cutoff, contacts, a preview first.
- **Mollie** (``/plugins/mollie``): the same shape for Mollie (salesmollie.py, docs/sales.md §21):
  Production and Test pages (``/plugins/mollie/live``, ``/plugins/mollie/test``) with the API key
  only, checked with Mollie before it is saved. With Stripe and Mollie both connected, each
  environment page of both says which one takes the card payments (``pay_provider``).
- **Odoo** (``/plugins/odoo``): Production and Test, each a complete connection (URL, database,
  API key, "Check") and its own picks read from that database (company, products, taxes,
  journals): a test database has other ids, so nothing Odoo-specific is shared.
- **E-mail** (``/plugins/email``): the mail provider (Lettermint or Resend), the same column as the
  Setup page's (setup.mail_column); it saves through ``POST /setup``. No test environment.

Like the rest of the console (consoleui.py), the plugins are a list and each page opens in a
column at its right; Production and Test are two tabs of a column.

The test environments are used only by testers' orders (testers.py). Production keeps the
settings and secrets it had before this page existed (``belfry.sales.settings`` and the
unprefixed names in ``sales-secrets.json``); the test ones are ``belfry.sales.settings.test`` and
``test_<name>``. Secrets are write-only: set or not, and their last 4 characters. Every form
carries the console's csrf and answers with a fixed message (flash.py); nothing on these pages
comes from their URL except the environment, which is one of two fixed words.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import re
import secrets as pysecrets
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import (
    airtable,
    console,
    flash,
    invoicepdf,
    sales,
    salesconsole,
    salesmollie,
    salesodoo,
    stripesync,
    testers,
)
from .clients.odoo import OdooError
from .core import Services

log = logging.getLogger(__name__)
E = html.escape
PATH = "/plugins"
ENV_TITLE = {"live": "Production", "test": "Test"}
STRIPE_KEY = re.compile(r"^(rk|sk)_(test|live)_[A-Za-z0-9]{8,200}$")
WEBHOOK = re.compile(r"^whsec_[A-Za-z0-9]{8,200}$")
PROVIDER_NAME = {"stripe": "Stripe", "mollie": "Mollie"}

MSG = {
    "odoo_ok": "Odoo answers. Now pick the company, products, taxes and journals below.",
    "odoo_ok_no_ticket": "Odoo answers, but it did not let Belfry create the product “Event "
    "ticket” (the API key's user may not create products). Create a service product in Odoo and "
    "pick it below as the product event tickets are invoiced as.",
    "picks_no_ticket": "Saved. Odoo did not let Belfry create the product “Event ticket”: "
    "create a service product in Odoo and pick it as the product event tickets are invoiced as.",
    "odoo_bad": "Odoo did not accept the connection. Check the URL, the database and the key.",
    "odoo_need": "Give the URL, the database and the API key.",
    "odoo_same": "The test Odoo must be another database than production's.",
    "picks": "Saved.",
    "stripe": "Stripe saved.",
    "stripe_bad": "The key starts with rk_ or sk_; the webhook secret with whsec_.",
    "stripe_test_in_live": "That is a test key (…_test_…). Production takes a live key; put "
    "test keys in the Test section.",
    "stripe_live_in_test": "That is a live key (…_live_…). The Test section takes only a test "
    "key, so no real money can move there.",
    "cleared": "Cleared.",
    "mollie": "Mollie saved: it took the key.",
    "mollie_bad": "The API key starts with live_ or test_.",
    "mollie_test_in_live": "That is a test key (test_…). Production takes a live key; put "
    "test keys in the Test section.",
    "mollie_live_in_test": "That is a live key (live_…). The Test section takes only a test "
    "key, so no real money can move there.",
    "mollie_refused": "Mollie did not take that key. Nothing was saved.",
    "mollie_down": "Mollie could not be reached to check the key. Nothing was saved; try again.",
    "provider": "Saved.",
    "unchanged": "Nothing was changed.",
    "sync_saved": "Saved. Run a preview to see what would be added.",
    "sync_journal": "The journal is picked. Run a preview to see what would be added.",
    "sync_preview": "The preview is below. Nothing was added.",
    "sync_done": "Synced. What was added is below.",
    "sync_on": "Keep in sync is on.",
    "sync_off": "Keep in sync is off.",
    "sync_date": "Give the day to sync from, not in the future.",
    "sync_first": "Sync once by hand before turning this on.",
    "sync_confirm": "Confirm the journal below.",
    "sync_cleared": "No journal: the sync is off. Card payments stay booked where they were.",
    "sync_cancelled": "Nothing was changed.",
    "sync_check": "Tick the box first: check in Odoo that card payments are not counted twice.",
    **{f"sync_{k}": v for k, v in stripesync.CAUSES.items()},
    "expired": "The form expired; try again.",
    "invoicing": "Saved.",
    "invoicing_seller": "To make PDF invoices, give the legal name, the address and the country "
    "they are from.",
    "invoicing_prefix": "The number's prefix is 1 to 10 capital letters and digits.",
    "invoicing_cc": "That copy address is not one e-mail address.",
    "invoicing_no_odoo": "No Odoo is connected in this environment: connect one first "
    "(Plugins → Odoo), or make PDF invoices.",
}

# ── state ───────────────────────────────────────────────────────────────────────────────────
def _test_key(svc: Services, env: str) -> bool:
    return bool(re.match(r"^(sk|rk)_test_", sales.secret(svc, "stripe_key", env)))


def stripe_missing(svc: Services, env: str) -> list[str]:
    out = []
    if not sales.secret(svc, "stripe_key", env):
        out.append("the restricted key")
    if not sales.secret(svc, "stripe_webhook_secret", env):
        out.append("the webhook signing secret")
    return out


def odoo_missing(svc: Services, env: str) -> list[str]:
    st = sales.settings(svc, env)
    out = []
    if not sales.odoo_ready(svc, env):
        out.append("the connection (URL, database, API key)")
        return out
    if not (st["odoo_products"] or st["fallback_products"]):
        out.append("the Odoo product each Belfry product is invoiced as")
    if not st["tax_included"] or not st["tax_excluded"]:
        out.append("both VAT taxes")
    return out


def stripe_status(svc: Services) -> tuple[str, str]:
    """(text, kind) for the Stripe card: kind ok | warn | ""."""
    live, test = not stripe_missing(svc, "live"), not stripe_missing(svc, "test")
    if sales.secret(svc, "stripe_key") and _test_key(svc, "live"):
        return "Needs attention: production has a test key", "warn"
    partly = any(
        sales.secret(svc, k, e) for e in sales.ENVS for k in ("stripe_key", "stripe_webhook_secret")
    )
    if live and test:
        return "Live, with a test environment", "ok"
    if live:
        return "Live", "ok"
    if test:
        return "Test only", "warn"
    return ("Needs attention: half set up", "warn") if partly else ("Not set up", "")


def mollie_status(svc: Services) -> tuple[str, str]:
    """(text, kind) for the Mollie card: kind ok | warn | ""."""
    live, test = sales.mollie_ready(svc, "live"), sales.mollie_ready(svc, "test")
    if live and test:
        return "Live, with a test environment", "ok"
    if live:
        return "Live", "ok"
    if test:
        return "Test only", "warn"
    return "Not set up", ""


def odoo_status(svc: Services) -> tuple[str, str]:
    live, test = not odoo_missing(svc, "live"), not odoo_missing(svc, "test")
    if live and test:
        return "Live, with a test database", "ok"
    if live:
        return "Live", "ok"
    if sales.odoo_ready(svc, "live") or sales.odoo_ready(svc, "test"):
        return ("Test only", "warn") if test else ("Needs attention: picks missing", "warn")
    return "Not set up", ""


INVOICING_WORDS = {
    "pdf": "PDF invoices",
    "odoo": "Odoo",
    "": "Receipts only",
}


def invoicing_status(svc: Services) -> tuple[str, str]:
    """What a new order gets, production then test when they differ."""
    live, test = sales.invoicing(svc, "live"), sales.invoicing(svc, "test")
    text = INVOICING_WORDS[live]
    if test != live:
        text += f" · test: {INVOICING_WORDS[test].lower()}"
    return text, "ok" if live else ""


def email_status(svc: Services) -> tuple[str, str]:
    from . import setup

    st = setup.state(svc.settings)
    if not st.get("available"):
        return "Set on the server (belfry config)", ""
    lm = bool(st["set"].get("BELFRY_LETTERMINT_API_KEY"))
    rs = bool(st["set"].get("BELFRY_RESEND_API_KEY"))
    if not (lm or rs):
        return "Not set up", ""
    sender = str(st["values"].get("BELFRY_MAIL_FROM", ""))
    name = "Lettermint" if lm else "Resend"
    return f"Live: {name}" + (f" · sends as {sender}" if sender else ""), "ok"


def tester_note(svc: Services) -> str:
    """What testers need, for the overview: fixed text and counts only."""
    n = len(testers.tester_partners(svc))
    # a test Odoo is optional: without one a tester's order gets Belfry's receipt, no invoice
    no_odoo = not sales.odoo_ready(svc, "test")
    miss = [] if no_odoo else [f"Odoo test: {m}" for m in odoo_missing(svc, "test")]
    if stripe_missing(svc, "test") and (
        sales.stripe_ready(svc, "test") or not sales.bank_ready(svc)
    ):
        # no way to pay at all, or a key without its webhook secret (payments nobody hears of)
        miss += [f"Stripe test: {m}" for m in stripe_missing(svc, "test")]
    who = f"{n} tester{'s' if n != 1 else ''}" if n else "No testers yet"
    head = (
        f"<p>{E(who)}. A tester is a member made for trying payments: what they buy goes through "
        "the Test sections of Stripe and Odoo, never production. Add one from "
        '<a href="/members/new">Members › Add people</a>, then Tester.</p>'
    )
    if not miss:
        note = " Without a test Odoo, a tester's order gets a receipt and no invoice."
        return (
            head
            + f'<p class="st ok">The test environment is ready.{E(note) if no_odoo else ""}</p>'
        )
    items = "".join(f"<li>{E(m)}</li>" for m in miss)
    return (
        head
        + '<p class="st warn">Testers can buy free passes only until the test environment has:</p>'
        + f'<ul class="missing">{items}</ul>'
    )


# ── pages (board console_new-plugins): the plugins as a list, one opens in a column at its right
STYLE = """<style>
.pl .hint{margin:6px 0 0;font-size:13px;line-height:1.5;color:var(--k-mut)}
.pl .hint code,.pl p code{font-size:12.5px;word-break:break-all}
.pl p:not(.help):not(.ferr):not(.hint){font-size:15px;line-height:1.5}
.pl .bad{color:var(--k-err)} .pl .st.warn{color:var(--k-wnt)} .pl .st.ok{color:var(--k-okt)}
.pl .missing{margin:6px 0 0;padding-left:18px;font-size:14px;line-height:1.5}
.pl form.f{margin:0}
.pl form.f label{display:grid;gap:6px;margin:16px 0 0;font-size:14px;font-weight:600;color:var(--k-lab)}
.pl form.f label.check{display:flex;flex-direction:row;gap:10px;align-items:flex-start;font-weight:500}
.pl form.f label.check input{width:auto;flex:none;margin:3px 0 0}
.pl .actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:16px 0 0}
.pl form.inline{display:inline}
.pl .preview{border:1px solid var(--k-line2);border-radius:12px;padding:4px 16px 12px;margin:14px 0;background:var(--k-field)}
.pl .newj{margin:18px 0 0} .pl .newj summary{cursor:pointer;font-weight:600;font-size:15px}
.pl .sec{margin:0 0 6px}
.pl .saved{display:flex;align-items:center;justify-content:space-between;gap:10px}
.pl-tests{margin:14px 0 0;font-size:13px;line-height:1.5;color:var(--k-mut)}
.pl.pl-tests p:not(.help):not(.ferr):not(.hint){margin:0 0 6px;font-size:13px}.pl-tests .missing{font-size:13px}
</style>"""

# a plugin's state as a short chip in the list (the column says the rest)
CHIP = {"ok": "ok", "warn": "wait", "": "dash"}


def _chip(state: tuple[str, str]) -> str:
    text, kind = state
    short = text.split(":")[0].split(",")[0].split(" · ")[0].replace("Odoo is not", "Not")
    return console.consoleui.chip(short, CHIP.get(kind, ""))


def _plug_tile() -> str:
    ui = console.consoleui
    return f'<span class="tick-c" aria-hidden="true">{ui.svg(ui.PLUG, 16)}</span>'


def _note(msg: str, err: str) -> str:
    return console.consoleui.notes(msg, err)


def airtable_row(svc: Services, who: dict[str, Any] | None) -> tuple[str, str, str, Any] | None:
    """Airtable's row, when the belfry added it (Apps): the one plugin a member connects for
    themself, so its state is the viewer's own connection (airtablepage.py)."""
    if not airtable.available(svc):
        return None
    owner = airtable.key_of_partner(svc, int(who["partner"])) if who else ""
    about = "Your own base, in step with your events"
    return ("airtable", "Airtable", about, airtable.state(svc, owner))


def list_html(svc: Services, current: str = "", who: dict[str, Any] | None = None) -> str:
    """The plugins and the testers, as the list column. A member who is not an admin sees the
    plugins a member connects for themself (Airtable) and nothing of the belfry's own."""
    ui = console.consoleui
    admin = bool(who and who.get("admin"))  # not knowing who looks is not an admin
    mine = airtable_row(svc, who)
    listed = [
        ("stripe", "Stripe", "Card payments", stripe_status(svc)),
        ("mollie", "Mollie", "Card payments, Bancontact, iDEAL", mollie_status(svc)),
        ("odoo", "Odoo", "Invoices, VAT and payments", odoo_status(svc)),
        ("invoicing", "Invoicing", "PDF invoices, or Odoo", invoicing_status(svc)),
        ("email", "E-mail", "The belfry's mail provider", email_status(svc)),
    ]
    listed = (listed if admin else []) + ([mine] if mine else [])
    rows = "".join(
        ui.lrow(f"{PATH}/{path}", _plug_tile(), name, about, _chip(state), current=current == path)
        for path, name, about, state in listed
    )
    if not admin:
        return (
            ui.list_head("Plugins", "The services you plug into this belfry.")
            + f'<div class="lscroll"><div class="lrows">{rows}</div></div>'
        )
    people = [m for m in console.members(svc) if m.get("tester")]
    trow = "".join(
        ui.lrow(
            f"/members/{m['partner']}",
            f'<span class="ltile round {ui.tone(m["name"])}" aria-hidden="true">{ui.initial(m["name"])}</span>',
            m["name"] or "Somebody",
            "Buys with test cards",
        )
        for m in people
    )
    return (
        ui.list_head("Plugins", "The services this belfry plugs into.")
        + f'<div class="lscroll"><div class="lrows">{rows}</div>'
        + '<p class="lcap" style="margin-top:22px">Testers</p>'
        + (f'<div class="lrows">{trow}</div>' if trow else "")
        + f'<div class="pl pl-tests">{tester_note(svc)}</div></div>'
    )


def _page(svc: Services, who: dict[str, Any], title: str, current: str, column: str) -> str:
    ui = console.consoleui
    return console.frame(
        title,
        PATH,
        who,
        STYLE + ui.cols(list_html(svc, current, who), column),
        layout="cols",
    )


def overview_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    ui = console.consoleui
    return console.frame(
        "Plugins",
        PATH,
        who,
        STYLE + ui.cols(_note(msg, err) + list_html(svc, who=who)),
        layout="cols",
    )


def _stripe_env_state(svc: Services, env: str) -> tuple[str, str]:
    """(text, kind) of one Stripe environment for the summary."""
    miss = stripe_missing(svc, env)
    if env == "live" and sales.secret(svc, "stripe_key") and _test_key(svc, "live"):
        return "Needs attention: this is a test key", "warn"
    if not miss:
        tail = sales.secret_state(svc, "stripe_key", env)["last4"]
        return "Set up" + (f" · key ··· {tail}" if tail else "") + " · webhook set", "ok"
    if len(miss) == 2:
        return "Not set up", ""
    return f"Needs attention: {miss[0]} is missing", "warn"


def sync_state(svc: Services, env: str) -> tuple[str, str]:
    """(text, kind) of the Odoo sync of one environment: fixed words, a journal's name, counts."""
    st = sales.settings(svc, env)
    state = sales.store(svc).sync(env)
    if not sales.odoo_ready(svc, env):
        return "Odoo is not connected", ""
    if not st["stripe_journal"]:
        if state.get("forgotten") in stripesync.CAUSES:
            return "Needs attention: turned off, pick the journal again", "warn"
        return "Off: no journal picked", ""
    name = st["stripe_journal_name"] or "the journal picked"
    if state.get("error"):
        return f"Needs attention · {name}", "warn"
    last = state.get("last") or {}
    if not last:
        return f"{name} · never synced", ""
    on = "On" if st["stripe_sync"] else "Off (by hand)"
    return f"{on} · {name} · last synced {last['at'][:10]}", "ok" if st["stripe_sync"] else ""


def _env_rows(svc: Services, env: str) -> str:
    ui = console.consoleui
    keys, sync = _stripe_env_state(svc, env), sync_state(svc, env)
    return (
        ui.cap(ENV_TITLE[env])
        + '<div class="lrows">'
        + ui.lrow(f"{PATH}/stripe/{env}", _plug_tile(), "Keys", keys[0], _chip(keys))
        + ui.lrow(f"{PATH}/stripe/{env}/odoo", _plug_tile(), "Odoo sync", sync[0], _chip(sync))
        + "</div>"
    )


def stripe_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    """Stripe: what is set up in each environment; each part opens its own column."""
    ui = console.consoleui
    body = (
        _note(msg, err)
        + '<p class="intro">Card payments through your own Stripe account, and Stripe\'s '
        "payments, fees and payouts in a journal of your Odoo. Test is a safe place to try: "
        "Stripe's test mode and your test Odoo.</p>"
        + "".join(_env_rows(svc, env) for env in sales.ENVS)
    )
    column = ui.column("Stripe", "Card payments", f'<div class="pl">{body}</div>', close=PATH)
    return _page(svc, who, "Stripe", "stripe", column)


def _segs(href: str, env: str) -> str:
    return (
        '<nav class="segs" aria-label="Environment">'
        + "".join(
            f'<a href="{href.format(env=e)}"{" aria-current=page" if e == env else ""}>{ENV_TITLE[e]}</a>'
            for e in sales.ENVS
        )
        + "</nav>"
    )


def _secret_field(
    svc: Services,
    name: str,
    env: str,
    field: str,
    label: str,
    ph: str,
    help_: str,
    missing: str = "",
) -> str:
    """A write-only secret: a field to paste it in; once saved, only its last 4 characters show.
    MISSING (fixed words) marks it red."""
    ui = console.consoleui
    st = sales.secret_state(svc, name, env)
    fid = f"pl-{field}"
    if st["set"]:
        tail = f" ··· {st['last4']}" if st["last4"] else ""
        where = " (from the server's settings)" if st["from"] == "environment" else ""
        return (
            ui.label(label, fid)
            + f'<input id="{fid}" type="password" name="{field}" autocomplete="off" '
            f'placeholder="{E("Saved" + tail + ". Paste a new one to replace it.")}">'
            + ui.help_(f"Saved{tail}{where}. {help_}")
        )
    bad = f' aria-invalid="true" aria-describedby="e-{fid}"' if missing else ""
    return (
        ui.label(label, fid)
        + f'<input id="{fid}" type="password" name="{field}" autocomplete="off" '
        f'placeholder="{E(ph)}"{bad}>'
        + (ui.error(missing, f"e-{fid}") if missing else ui.help_(help_))
    )


def stripe_env_html(env: str):
    """One Stripe environment: its restricted key and its webhook signing secret."""

    def build(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
        ui = console.consoleui
        csrf = E(who["csrf"])
        base = console.console_url(svc.settings)
        hook = base + ("/hooks/stripe" if env == "live" else "/hooks/stripe/test")
        ph = "rk_live_…" if env == "live" else "rk_test_…"
        about = (
            "Real payments. Takes only a live key."
            if env == "live"
            else "Stripe's test mode, for testers only: test cards, no real money. Takes only a "
            "test key."
        )
        warn = (
            '<p class="note-bad">This is a test key: production takes real payments only with a '
            "live key.</p>"
            if env == "live" and sales.secret(svc, "stripe_key") and _test_key(svc, "live")
            else ""
        )
        miss = stripe_missing(svc, env)
        partly = len(miss) == 1
        key = _secret_field(
            svc, "stripe_key", env, "key", "Restricted key", ph,
            f"Starts with {ph[:8]}. Kept on the server, never shown again.",
            "Missing: no payment can start without it." if partly and "the restricted key" in miss else "",
        )
        wh = _secret_field(
            svc, "stripe_webhook_secret", env, "webhook", "Webhook signing secret", "whsec_…",
            "Kept on the server, never shown again.",
            "Missing: payments can't be confirmed without it."
            if partly and "the webhook signing secret" in miss
            else "",
        )
        sync = sync_state(svc, env)
        form = f"""<form id="pl-stripe" class="cform" method="post" action="{PATH}/stripe/{env}" data-track>
<input type="hidden" name="csrf" value="{csrf}">{ui.cap("Keys")}{key}{wh}{provider_choice(svc, env)}</form>
{ui.cap("Webhook")}<p class="hint">At Stripe{" (in test mode)" if env == "test" else ""}, add the webhook <code>{E(hook)}</code> with the events
<code>checkout.session.completed</code> and <code>checkout.session.async_payment_succeeded</code>.</p>
<p class="hint">The restricted key needs <strong>Checkout Sessions: Write</strong> to take payments. For the
Odoo sync it also needs <strong>Read</strong> on Balance, Balance transaction sources,
Charges and Payouts; without them payments still work and only the sync stops. To sync right after a payout or a refund,
also send this webhook the events <code>payout.paid</code> and <code>charge.refunded</code>.</p>
{ui.cap("Odoo")}<div class="lrows">{ui.lrow(f"{PATH}/stripe/{env}/odoo", _plug_tile(), "Odoo sync", sync[0], _chip(sync))}</div>"""
        body = (
            _segs(PATH + "/stripe/{env}", env)
            + _note(msg, err)
            + warn
            + f'<p class="intro">{E(about)}</p>'
            + form
        )
        foot = ui.save_foot(
            "pl-stripe",
            left=f'<a class="btn ghost" href="{PATH}/stripe">Cancel</a>'
            '<span class="count" data-count="pl-stripe" aria-live="polite"></span>',
        )
        column = ui.column(
            "Stripe", f"Card payments · {ENV_TITLE[env]}", f'<div class="pl">{body}</div>',
            close=PATH, back=f"{PATH}/stripe", foot=foot,
        )
        return _page(svc, who, "Stripe", "stripe", column)

    return build


def provider_choice(svc: Services, env: str) -> str:
    """Which provider takes ENV's card payments, when both are connected: two choice cards,
    part of the page's form (field ``provider``). "" when there is nothing to choose."""
    if not (sales.stripe_ready(svc, env) and sales.mollie_ready(svc, env)):
        return ""
    ui = console.consoleui
    now = sales.card_provider(svc, env)

    def card(value: str, sub: str) -> str:
        on = " checked" if now == value else ""
        return (
            f'<label class="opt-card"><input type="radio" name="provider" value="{value}"{on}>'
            f'<span class="dot"></span><span><b>{PROVIDER_NAME[value]}</b><small>{E(sub)}</small>'
            "</span></label>"
        )

    return (
        ui.cap("Card payments go through")
        + '<div class="choice" role="radiogroup" aria-label="Card payments go through">'
        + card("stripe", "Stripe Checkout.")
        + card(
            "mollie",
            "Mollie's checkout: cards, Bancontact, iDEAL and the methods turned on at Mollie.",
        )
        + "</div>"
        + ui.help_(
            "Both are connected here. New orders pay through the one picked; an order that "
            "started paying keeps its own."
        )
    )


def mollie_missing(svc: Services, env: str) -> list[str]:
    return [] if sales.mollie_ready(svc, env) else ["the API key"]


def _mollie_env_state(svc: Services, env: str) -> tuple[str, str]:
    if not sales.mollie_ready(svc, env):
        return "Not set up", ""
    tail = sales.secret_state(svc, "mollie_key", env)["last4"]
    used = " · takes the card payments" if sales.card_provider(svc, env) == "mollie" else ""
    return "Set up" + (f" · key ··· {tail}" if tail else "") + used, "ok"


def mollie_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    """Mollie: what is set up in each environment; each opens its own column."""
    ui = console.consoleui
    rows = "".join(
        ui.cap(ENV_TITLE[env])
        + '<div class="lrows">'
        + ui.lrow(
            f"{PATH}/mollie/{env}", _plug_tile(), "API key", _mollie_env_state(svc, env)[0],
            _chip(_mollie_env_state(svc, env)),
        )
        + "</div>"
        for env in sales.ENVS
    )
    body = (
        _note(msg, err)
        + '<p class="intro">Card payments, Bancontact and iDEAL through your own Mollie account. '
        "Test is a safe place to try: Mollie's test mode, no real money.</p>"
        + rows
    )
    column = ui.column("Mollie", "Card payments", f'<div class="pl">{body}</div>', close=PATH)
    return _page(svc, who, "Mollie", "mollie", column)


def mollie_env_html(env: str):
    """One Mollie environment: its API key, checked with Mollie before it is saved."""

    def build(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
        ui = console.consoleui
        csrf = E(who["csrf"])
        hook = salesmollie.hook_url(svc, env)
        ph = "live_…" if env == "live" else "test_…"
        about = (
            "Real payments. Takes only a live key."
            if env == "live"
            else "Mollie's test mode, for testers only: no real money. Takes only a test key."
        )
        key = _secret_field(
            svc, "mollie_key", env, "key", "API key", ph,
            f"Starts with {ph[:5]}. Checked with Mollie, then kept on the server, never shown "
            "again.",
        )
        form = f"""<form id="pl-mollie" class="cform" method="post" action="{PATH}/mollie/{env}" data-track>
<input type="hidden" name="csrf" value="{csrf}">{ui.cap("Key")}{key}{provider_choice(svc, env)}</form>
{ui.cap("Webhook")}<p class="hint">Nothing to set up at Mollie: each payment tells Mollie to call <code>{E(hook)}</code>{" (in test mode)" if env == "test" else ""}.</p>
<p class="hint">The methods the buyer sees are the ones turned on for this profile at Mollie{" (in test mode)" if env == "test" else ""}.</p>"""
        body = (
            _segs(PATH + "/mollie/{env}", env)
            + _note(msg, err)
            + f'<p class="intro">{E(about)}</p>'
            + form
        )
        foot = ui.save_foot(
            "pl-mollie",
            left=f'<a class="btn ghost" href="{PATH}/mollie">Cancel</a>'
            '<span class="count" data-count="pl-mollie" aria-live="polite"></span>',
        )
        column = ui.column(
            "Mollie", f"Card payments · {ENV_TITLE[env]}", f'<div class="pl">{body}</div>',
            close=PATH, back=f"{PATH}/mollie", foot=foot,
        )
        return _page(svc, who, "Mollie", "mollie", column)

    return build


def mollie_refusal(key: str, env: str) -> str:
    """The MSG key refusing this Mollie key for ENV by its form, or ""."""
    if not salesmollie.KEY.match(key):
        return "mollie_bad"
    if env == "live" and key.startswith("test_"):
        return "mollie_test_in_live"
    if env == "test" and key.startswith("live_"):
        return "mollie_live_in_test"
    return ""


def stripe_odoo_html(env: str):
    def build(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
        ui = console.consoleui
        body = (
            _segs(PATH + "/stripe/{env}/odoo", env)
            + _note(msg, err)
            + '<p class="intro">Every payment, refund, fee and payout of your Stripe account as a '
            "bank statement line of one journal in your Odoo, with its customer, ready to match "
            "with invoices. A payment is booked in full, with Stripe's fee as its own line.</p>"
            + _sync_section(svc, E(who["csrf"]), env)
        )
        column = ui.column(
            "Odoo sync",
            f"Stripe · {ENV_TITLE[env]}",
            f'<div class="pl">{body}</div>',
            close=PATH,
            back=f"{PATH}/stripe/{env}",
        )
        return _page(svc, who, "Stripe", "stripe", column)

    return build


def odoo_html(env: str = "live"):
    """Odoo, one environment at a time: its connection, then its picks read from that database."""

    def build(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
        ui = console.consoleui
        csrf = E(who["csrf"])
        st = sales.settings(svc, env)
        about = (
            "Real invoices, VAT and payments (Odoo Online works)."
            if env == "live"
            else "A separate Odoo database for testers' orders: its own connection and its own "
            "picks, since a test database has other ids."
        )
        key = _secret_field(
            svc, "odoo_api_key", env, "key", "API key", "Paste the key",
            "Kept on the server, never shown again.",
        )
        clears = _clears(svc, csrf, ("odoo_api_key",), env, f"odoo/{env}")
        conn = f"""<form id="pl-odoo" class="cform" method="post" action="{PATH}/odoo/{env}" data-track>
<input type="hidden" name="csrf" value="{csrf}">{ui.cap("Connection")}
{ui.label("URL", "pl-url")}<input id="pl-url" type="text" name="url" inputmode="url" placeholder="https://yourorg.odoo.com" value="{E(st["odoo_url"] or "")}">
{ui.label("Database", "pl-db")}<input id="pl-db" type="text" name="db" value="{E(st["odoo_db"] or "")}">
{key}</form>{f'<div class="actions">{clears}</div>' if clears else ""}"""
        picks = ""
        if sales.odoo_ready(svc, env):
            picks = ui.cap("What Belfry uses in this Odoo") + _picks_form(svc, csrf, env)
        body = (
            _segs(PATH + "/odoo?env={env}", env)
            + _note(msg, err)
            + '<p class="intro">Invoices, VAT and payments live in your Odoo. Optional: without '
            "Odoo a paid order gets Belfry's own receipt by mail and no invoice, and bank "
            "transfers are marked paid by hand on the Sales page.</p>"
            + f'<p class="hint" style="margin-top:-8px">{E(about)}</p>'
            + conn
            + picks
        )
        foot = (
            f'<a class="btn ghost" href="{PATH}">Cancel</a><span class="end"><button class="btn" '
            'type="submit" form="pl-odoo" data-save="pl-odoo" data-busy-label="Checking…">'
            "Check and save</button></span>"
        )
        column = ui.column(
            "Odoo",
            f"Invoices, VAT and payments · {ENV_TITLE[env]}",
            f'<div class="pl">{body}</div>',
            close=PATH,
            foot=foot,
        )
        return _page(svc, who, "Odoo", "odoo", column)

    return build


def invoicing_html(env: str = "live"):
    """How an environment invoices (docs/sales.md §19, EV-77): the belfry's own PDF invoices,
    with their setup and a preview, or Odoo, with a link to its connection."""

    def build(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
        ui = console.consoleui
        csrf = E(who["csrf"])
        st = sales.settings(svc, env)
        mode = sales.invoicing(svc, env)
        odoo = sales.odoo_ready(svc, env)
        saved = sales._param(svc, sales.SETTINGS_PARAM)
        cc = sales.mail_cc_of(saved.get("mail_cc")) if isinstance(saved, dict) else ""

        def card(value: str, title: str, sub: str, tag: str = "") -> str:
            on = " checked" if mode == value else ""
            t = f'<span class="tag">{E(tag)}</span>' if tag else ""
            return (
                f'<label class="opt-card"><input type="radio" name="invoicing" value="{value}"{on}>'
                f'<span class="dot"></span><span><b>{E(title)}</b><small>{E(sub)}</small>{t}</span></label>'
            )

        choice = (
            '<div class="choice" role="radiogroup" aria-label="Invoicing">'
            + card(
                "pdf",
                "Generate a PDF invoice",
                "The belfry makes the invoice itself, numbered and with your logo, for every "
                "buyer, and mails it as a PDF.",
            )
            + card(
                "odoo",
                "Use Odoo",
                "Invoices, VAT and payments are kept in your Odoo, which makes the PDF.",
                "" if odoo else "No Odoo connected here yet",
            )
            + "</div>"
        )
        now = {
            "pdf": "New orders get the belfry's own PDF invoice.",
            "odoo": "New orders are invoiced in Odoo.",
            "": "New orders get a receipt by mail and no invoice, until you choose below.",
        }[mode]
        shared = (
            '<p class="hint">These details are the same for Production and Test. A test '
            "invoice has its own numbers (TEST-…) and says TEST across the page.</p>"
        )
        fields = f"""{ui.cap("PDF invoices: who they are from")}
{ui.label("Legal name", "pl-inv-name")}<input id="pl-inv-name" type="text" name="inv_name" maxlength="120" value="{E(st["inv_name"])}">
{ui.label("Address", "pl-inv-address")}<textarea id="pl-inv-address" name="inv_address" rows="3" maxlength="330">{E(chr(10).join(st["inv_address"]))}</textarea>
{ui.help_("Up to four lines: street, postcode and town.")}
{ui.label("Country", "pl-inv-country")}<input id="pl-inv-country" type="text" name="inv_country" maxlength="60" value="{E(st["inv_country"])}">
{ui.label("VAT or company number", "pl-inv-vat", optional=True)}<input id="pl-inv-vat" type="text" name="inv_vat" maxlength="40" value="{E(st["inv_vat"])}">
{ui.label("Invoice number prefix", "pl-inv-prefix")}<input id="pl-inv-prefix" type="text" name="inv_prefix" maxlength="10" value="{E(invoicepdf.clean_prefix(st["inv_prefix"]) or invoicepdf.DEFAULT_PREFIX)}">
{ui.help_("Numbers read PREFIX/year/00001 and follow each other without a gap, one sequence a year.")}
{ui.label("Footer note", "pl-inv-footer", optional=True)}<input id="pl-inv-footer" type="text" name="inv_footer" maxlength="200" value="{E(st["inv_footer"])}">
{ui.help_("One line at the foot of every invoice, for a legal mention of your own.")}
{ui.label("Copy to (Cc)", "pl-inv-cc", optional=True)}<input id="pl-inv-cc" type="email" name="mail_cc" value="{E(cc)}">
{ui.help_("Gets the invoices and credit notes only, exactly as the buyer gets them.")}
{shared}"""
        bank = (
            f"Bank transfers are paid to {st['bank_holder']}, as set on the Sales page."
            if sales.bank_ready(svc)
            else "No bank account is set on the Sales page: invoices show no transfer details, "
            "and buyers pay by card only."
        )
        form = f"""<form id="pl-inv" class="cform" method="post" action="{PATH}/invoicing/{env}" data-track>
<input type="hidden" name="csrf" value="{csrf}">{ui.cap("How to invoice")}{choice}{fields}</form>
<p class="hint">{E(bank)}</p>
{ui.cap("Preview")}<p class="hint">A sample invoice with a made-up buyer, as saved: save first to see a change.</p>
<div class="actions"><a class="btn ghost" href="{PATH}/invoicing/{env}/preview.pdf" target="_blank" rel="noopener">Preview the PDF invoice</a>
<a class="btn ghost" href="{PATH}/odoo?env={env}">Odoo connection settings</a></div>"""
        body = (
            _segs(PATH + "/invoicing?env={env}", env)
            + _note(msg, err)
            + '<p class="intro">A paid order gets an invoice: one the belfry makes itself as a '
            "PDF, or one from your Odoo. A ticket or a pass is given only once it is paid.</p>"
            + f'<p class="hint" style="margin-top:-8px">{E(now)}</p>'
            + form
        )
        foot = ui.save_foot(
            "pl-inv",
            left=f'<a class="btn ghost" href="{PATH}">Cancel</a>'
            '<span class="count" data-count="pl-inv" aria-live="polite"></span>',
        )
        column = ui.column(
            "Invoicing",
            f"PDF invoices, or Odoo · {ENV_TITLE[env]}",
            f'<div class="pl">{body}</div>',
            close=PATH,
            foot=foot,
        )
        return _page(svc, who, "Invoicing", "invoicing", column)

    return build


def email_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    """The mail provider: Setup's E-mail form, saved through POST /setup and answered here."""
    from . import setup

    ui = console.consoleui
    st = setup.state(svc.settings)
    if not st.get("available"):
        body = (
            "<p>This belfry has no setup folder: set the mail provider on the server with "
            "<code>belfry config</code>.</p>"
        )
        column = ui.column("E-mail", "The belfry's mail provider", body, close=PATH)
    else:
        key_err = err if err and err not in setup.GENERAL_ERRORS else ""
        column = setup.mail_column(
            st, who["csrf"], key_err, PATH, back=f"{PATH}/email", sub="The belfry's mail provider"
        )
        note = _note(msg, "" if key_err else err)
        if st["pending"] or st["applying"]:
            note += (
                '<p class="note-soft">Applying the changes: the belfry restarts what changed, '
                "which can take a few minutes.</p>"
            )
        note += '<p class="hint" style="margin:0 0 14px">There is no test environment for e-mail.</p>'
        column = column.replace('<div class="cbody">', f'<div class="cbody">{note}', 1)
    return _page(svc, who, "E-mail", "email", column)


def _clear(csrf: str, name: str, env: str, back: str) -> str:
    return (
        f'<form method="post" action="{PATH}/clear" class="inline">'
        f'<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="secret" value="{E(name)}">'
        f'<input type="hidden" name="env" value="{E(env)}"><input type="hidden" name="back" value="{E(back)}">'
        '<button class="btn ghost" type="submit">Clear</button></form>'
    )


def _clears(svc: Services, csrf: str, names: tuple[str, ...], env: str, back: str) -> str:
    return "".join(
        _clear(csrf, n, env, back)
        for n in names
        if sales.secret_state(svc, n, env)["from"] == "console"
    )


def _money(minor: int, currency: str = "") -> str:
    """An amount in the currency's smallest unit, with the currency's own decimals."""
    exp = stripesync.exponent(currency)
    return f"{stripesync.major(minor, exp):,.{exp}f}" + (f" {currency}" if currency else "")


def _skips(skipped: dict[str, Any]) -> str:
    return "".join(
        f"<li>{int(n)} line{'s' if int(n) != 1 else ''} {E(stripesync.REASONS[k])} "
        f"{'was' if int(n) == 1 else 'were'} not added</li>"
        for k, n in skipped.items()
        if k in stripesync.REASONS and n
    )


KIND_WORDS = {
    "payments": ("payment", "payments"),
    "refunds": ("refund", "refunds"),
    "fees": ("fee", "fees"),
    "payouts": ("payout", "payouts"),
    "others": ("other line", "other lines"),
}


def _kinds(kinds: dict[str, Any]) -> str:
    got = [
        f"{int(kinds[k])} {KIND_WORDS[k][int(kinds[k]) != 1]}"
        for k in stripesync.KINDS
        if kinds.get(k)
    ]
    return " (" + ", ".join(got) + ")" if got else ""


def _n(n: Any, one: str, many: str) -> str:
    return f"{int(n)} {one if int(n) == 1 else many}"


def _sync_section(svc: Services, csrf: str, env: str) -> str:
    st = sales.settings(svc, env)
    head = ""
    if not sales.odoo_ready(svc, env):
        what = "your test Odoo" if env == "test" else "Odoo"
        return f"""<section class="env {env}" id="{env}">{head}<p>{what.capitalize()} is not connected.
<a href="{PATH}/odoo?env={env}">Connect {what}</a> first: the sync uses that connection.</p></section>"""
    try:
        names = stripesync.journals(svc, env)
    except stripesync.Stop:
        return f"""<section class="env {env}" id="{env}">{head}
<p class="bad">Odoo did not answer just now; the journals show when it does.</p></section>"""
    state = sales.store(svc).sync(env)
    act = f"{PATH}/stripe/{env}/odoo"
    hidden = f'<input type="hidden" name="csrf" value="{csrf}">'

    def button(
        what: str, text: str, cls: str = "btn ghost", off: bool = False, more: str = ""
    ) -> str:
        return (
            f'<form method="post" action="{act}/{what}" class="inline">{hidden}{more}'
            f'<button class="{cls}" type="submit"{" disabled" if off else ""}>{E(text)}</button></form>'
        )

    pending = state.get("pending") or {}
    if pending:
        name = E(pending["label"])
        was = f", no longer in <strong>{E(pending['was'])}</strong>" if pending.get("was") else ""
        return f"""<section class="env {env}" id="{env}"><div class="preview">
<p><strong>Use {name} for Stripe?</strong></p>
<p>Stripe's payments, fees and payouts go into this journal. From now on, card payments of new orders are booked in
<strong>{name}</strong>{was}, so Odoo can match each payment with its line. Earlier orders are not booked afterwards.</p>
<div class="actions">{button("cancel", "Cancel")}{button("confirm", f"Use {pending['label']}", "btn")}</div></div></section>"""
    opts = "".join(f'<option value="{E(j["label"])}">' for j in names)
    current = st["stripe_journal_name"] if st["stripe_journal"] else ""
    since = st["stripe_sync_since"] or stripesync.default_since(svc)
    picked = bool(st["stripe_journal"])
    out = f"""<section class="env {env}" id="{env}">{head}
<form method="post" action="{act}/journal" class="f">{hidden}
<label>Journal <input type="text" name="journal" list="journals-{env}" autocomplete="off" value="{E(current)}" placeholder="Type a journal's name"></label>
<datalist id="journals-{env}">{opts}</datalist>
<p class="hint">Card payments are registered in this journal too. Empty it to stop the sync.</p>
<label>Sync from <input type="date" name="since" value="{E(since)}"></label>
<p class="hint">Stripe's transactions from this day on are added. Earlier ones stay out.</p>
<label class="check"><input type="checkbox" name="partners" value="1"{"" if st["stripe_no_partners"] else " checked"}> Create contacts in Odoo</label>
<p class="hint">Each payment gets its customer as the line's contact: the one with that e-mail address in your Odoo, else a new one
(name and address). Everything in the Stripe account is synced, so customers of other projects paid into it become contacts too.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form>
<details class="newj"><summary>Create a new journal</summary>
<form method="post" action="{act}/create" class="f">{hidden}
<label>Name <input type="text" name="name" maxlength="{stripesync.NAME_MAX}" placeholder="Stripe"></label>
<p class="hint">A bank journal with this name is made in your Odoo when you press the button; Odoo gives it its code.
If a journal has that name already, it is picked.</p>
<div class="actions"><button class="btn ghost" type="submit">Create the journal</button></div></form></details>"""
    if not picked:
        why = state.get("forgotten")
        if why in stripesync.CAUSES:
            # the pick was dropped by the sync itself: said here until a journal is picked again
            out = (
                f'<div class="preview"><p class="st warn">{E(stripesync.CAUSES[why])}</p></div>'
                + out
            )
        return out + "</section>"
    since_ = sales.store(svc).sync_running(env, stripesync.RUN_MAX)
    if since_:
        at = dt.datetime.fromtimestamp(since_, dt.UTC).strftime("%H:%M")
        out += f"""<div class="preview"><p><strong>A sync is running since {at} UTC.</strong> Reload this page to see it end.</p>
<p class="hint">If the belfry was restarted meanwhile, this can show for up to 30 minutes; then a sync can run again.</p></div>"""
    failed = state.get("error") in stripesync.CAUSES and not (
        since_ and state["error"] == "running"
    )
    if failed:
        out += f"""<div class="preview"><p class="st warn">{E(stripesync.CAUSES[state["error"]])}</p>
<div class="actions">{button("preview", "Try again")}</div></div>"""
    seen = state.get("preview") or {}
    ready = stripesync.previewed(svc, env)
    last = state.get("last") or {}
    if ready and not seen.get("done"):
        span = f" from {E(seen['from'])} to {E(seen['to'])}" if seen.get("count") else ""
        other = (
            f"<li>{_n(seen['others'], 'payment', 'payments')} didn't come from this belfry's checkout; "
            "they are added too.</li>"
            if seen.get("others")
            else ""
        )
        out += f"""<div class="preview"><p><strong>Preview · nothing was added.</strong> {_n(seen["count"], "line", "lines")} would be added{span}{_kinds(seen.get("kinds") or {})},
total {_money(int(seen["total"]), str(seen.get("currency") or ""))}.</p><ul class="missing">{_skips(seen.get("skipped") or {})}{other}</ul></div>"""
    elif not ready and not failed:
        out += '<p class="hint">Preview first: it reads Stripe and Odoo, and nothing is added.</p>'
    first = ready and not last
    check = (
        '<label class="check"><input type="checkbox" name="checked" value="1" required> I checked in Odoo: a payment '
        "in this journal waits in an outstanding account, not on the bank account at once.</label>"
        '<p class="hint">Otherwise the money is counted twice. Asked once, before the first sync.</p>'
        if first
        else ""
    )
    if ready:
        out += f"""<form method="post" action="{act}/run" class="f">{hidden}{check}
<div class="actions"><button class="btn" type="submit">Sync now</button></div></form>
<div class="actions">{button("preview", "Preview again")}</div>"""
    else:
        out += f"""<div class="actions">{button("preview", "Preview", "btn")}{button("run", "Sync now", "btn ghost", True)}</div>"""
    if last:
        ids = ", ".join(E(str(x)) for x in last.get("refused") or [])
        again = (
            f"<li>Refused by Odoo, tried again at each sync: <code>{ids}</code>. Look for the transaction in Stripe "
            "and for what Odoo objects to (a locked period, a rule on the journal).</li>"
            if ids
            else ""
        )
        made = (
            f" · {_n(last['contacts'], 'contact', 'contacts')} created"
            if last.get("contacts")
            else ""
        )
        out += f"""<p><strong>Last sync:</strong> {E(last["at"][:16].replace("T", " "))} UTC · {_n(last["added"], "line", "lines")} added{_kinds(last.get("kinds") or {})}{made}.</p>
<ul class="missing">{_skips(last.get("skipped") or {})}{again}</ul>"""
    on = st["stripe_sync"]
    more = f'<input type="hidden" name="on" value="{"" if on else "1"}">'
    out += f"""<p><strong>Keep in sync:</strong> {"on. Every hour, and after each payment or payout." if on else "off. Lines are added only when you press Sync now."}</p>
<div class="actions">{button("switch", "Turn off" if on else "Turn on", "btn ghost", not (on or last), more)}</div>
<p class="hint">Lines already in Odoo are never changed or deleted.</p></section>"""
    return out


def _picks_form(svc: Services, csrf: str, env: str) -> str:
    st = sales.settings(svc, env)
    try:
        lists = salesodoo.pick_lists(svc, env)
    except (OdooError, httpx.HTTPError, OSError, sales.Refused):
        lists = None
    if lists is None:
        return '<p class="bad">Odoo did not answer just now; the picks show when it does.</p>'
    sel = salesconsole._select

    def tax(t: dict[str, Any]) -> str:
        return f"{t['name']} ({t['amount']:g}%)"

    prod_rows = (
        "".join(
            f"<label>{E(p['name'])} is invoiced as "
            + sel(
                f"product_{p['id']}",
                lists["products"],
                lambda r: r["display_name"],
                st["odoo_products"].get(p["id"]),
                "— pick a product —",
            )
            + "</label>"
            for p in sales.products(svc)
        )
        or '<p class="hint">Add a product on the <a href="/sales">Sales</a> page first.</p>'
    )
    # the product for event tickets: an admin's pick, else the one Belfry found or made in this
    # Odoo ("Event ticket", ticketsales.prepare: when the connection or these picks are saved,
    # and at the first ticket sale); shown selected even when Odoo's list leaves it out
    tickets = list(lists["products"])
    mine = st["ticket_product"]
    if mine and all(r["id"] != mine for r in tickets):
        tickets.append(
            {
                "id": mine,
                "display_name": salesodoo.TICKET_PRODUCT
                if mine == st["ticket_product_auto"]
                else "(the product picked earlier)",
            }
        )
    if mine and mine == st["ticket_product_auto"]:
        ticket_hint = (
            '<p class="hint">Belfry found or made the service product “Event ticket” in this '
            "Odoo for event tickets (the invoice line carries the ticket's own name and price). "
            "Pick another one if you prefer.</p>"
        )
    elif not mine and st["ticket_product_refused"]:
        ticket_hint = (
            '<p class="bad">Odoo did not let Belfry create the product “Event ticket” (the API '
            "key's user may not create products). Create a service product in Odoo and pick it "
            "here.</p>"
        )
    elif not mine:
        ticket_hint = (
            '<p class="hint">Nothing picked: Belfry makes a service product “Event ticket” in '
            "this Odoo when you save, or at the first ticket sale.</p>"
        )
    else:
        ticket_hint = ""
    card = (
        f"<p>Journal for card payments: <strong>{E(st['stripe_journal_name'])}</strong>, the journal Stripe is synced "
        f'into. <a href="{PATH}/stripe/{env}/odoo">Change it in Stripe → Odoo sync</a>.</p>'
        if st["stripe_journal"]
        else "<label>Journal for card payments "
        + sel(
            "card_journal",
            lists["journals"],
            lambda r: r["name"],
            st["card_journal"],
            "— not booked —",
        )
        + "</label>"
    )
    return f"""<form method="post" action="{PATH}/odoo/{env}/picks" class="f">
<input type="hidden" name="csrf" value="{csrf}">
<label>Company {sel("company", lists["companies"], lambda r: r["name"], st["company"], "— the key's default —")}</label>
{prod_rows}
<label>Event tickets are invoiced as {sel("ticket_product", tickets, lambda r: r["display_name"], st["ticket_product"], "— Belfry's own “Event ticket” —")}</label>{ticket_hint}
<label>VAT for people (price includes it) {sel("tax_included", lists["taxes"], tax, st["tax_included"], "— pick a tax —")}</label>
<label>VAT for organisations (on top) {sel("tax_excluded", lists["taxes"], tax, st["tax_excluded"], "— pick a tax —")}</label>
{card}
<label>Journal for payments marked by hand {sel("manual_journal", lists["journals"], lambda r: r["name"], st["manual_journal"], "— not booked —")}</label>
<p class="hint">Belfry mails each invoice with its PDF to the buyer; Odoo doesn't send it.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form>"""


# ── saving ──────────────────────────────────────────────────────────────────────────────────
def stripe_refusal(key: str, hook: str, env: str) -> str:
    """The MSG key refusing this Stripe key or secret for ENV, or ""."""
    if (key and not STRIPE_KEY.match(key)) or (hook and not WEBHOOK.match(hook)):
        return "stripe_bad"
    if key and env == "live" and re.match(r"^(sk|rk)_test_", key):
        return "stripe_test_in_live"
    if key and env == "test" and re.match(r"^(sk|rk)_live_", key):
        return "stripe_live_in_test"
    return ""


def register(app: FastAPI) -> None:
    def svc(request: Request) -> Services:
        return request.app.state.services

    async def who(request: Request) -> dict[str, Any] | None:
        s = svc(request)
        sess = console.read_session(s, request.cookies.get(console.COOKIE))
        return await run_in_threadpool(console.viewer, s, sess) if sess else None

    def back(request: Request, to: str, msg: str = "", err: str = "") -> RedirectResponse:
        return flash.redirect(svc(request), to, MSG.get(msg, ""), MSG.get(err, ""))

    async def page(
        request: Request, title: str, build, members: bool = False
    ) -> HTMLResponse | RedirectResponse:
        s = svc(request)
        me = await who(request)
        if me is None:
            return RedirectResponse(f"/login?to={PATH}", status_code=303)
        # the list is for every member once a plugin of their own (Airtable) is there
        if not me["admin"] and not (members and await run_in_threadpool(airtable.available, s)):
            body = f"<h1>{E(title)}</h1><p>Only the belfry's admins see this page.</p>"
            return HTMLResponse(console.frame(title, PATH, me, body), status_code=403)
        msg, err = flash.peek(request, s)
        out = await run_in_threadpool(build, s, me, msg, err)
        return flash.clear(HTMLResponse(out, headers={"Cache-Control": "no-store"}), request)

    @app.get("/console/plugins", response_class=HTMLResponse)
    async def overview(request: Request):
        return await page(request, "Plugins", overview_html, members=True)

    @app.get("/console/plugins/stripe", response_class=HTMLResponse)
    async def stripe_page(request: Request):
        return await page(request, "Stripe", stripe_html)

    @app.get("/console/plugins/stripe/{env}/odoo", response_class=HTMLResponse)
    async def stripe_odoo_page(request: Request, env: str):
        if env not in sales.ENVS:
            return RedirectResponse(f"{PATH}/stripe", status_code=303)
        return await page(request, "Stripe", stripe_odoo_html(env))

    @app.get("/console/plugins/stripe/{env}", response_class=HTMLResponse)
    async def stripe_env_page(request: Request, env: str):
        if env not in sales.ENVS:
            return RedirectResponse(f"{PATH}/stripe", status_code=303)
        return await page(request, "Stripe", stripe_env_html(env))

    @app.get("/console/plugins/mollie", response_class=HTMLResponse)
    async def mollie_page(request: Request):
        return await page(request, "Mollie", mollie_html)

    @app.get("/console/plugins/mollie/{env}", response_class=HTMLResponse)
    async def mollie_env_page(request: Request, env: str):
        if env not in sales.ENVS:
            return RedirectResponse(f"{PATH}/mollie", status_code=303)
        return await page(request, "Mollie", mollie_env_html(env))

    @app.get("/console/plugins/odoo", response_class=HTMLResponse)
    async def odoo_page(request: Request, env: str = "live"):
        # the environment is one of two fixed words; anything else is production
        return await page(request, "Odoo", odoo_html(env if env in sales.ENVS else "live"))

    @app.get("/console/plugins/invoicing", response_class=HTMLResponse)
    async def invoicing_page(request: Request, env: str = "live"):
        return await page(request, "Invoicing", invoicing_html(env if env in sales.ENVS else "live"))

    @app.get("/console/plugins/invoicing/{env}/preview.pdf")
    async def invoicing_preview(request: Request, env: str):
        """A sample PDF invoice with the settings as saved (admins): a made-up buyer, never
        anybody's data, nothing kept."""
        from fastapi.responses import Response

        from . import salespay

        me = await who(request)
        if me is None:
            return RedirectResponse(f"/login?to={PATH}", status_code=303)
        if not me["admin"] or env not in sales.ENVS or not sales.own(svc(request)):
            body = "<h1>Invoicing</h1><p>Not found.</p>"
            return HTMLResponse(console.frame("Invoicing", PATH, me, body), status_code=404)
        pdf = await run_in_threadpool(invoicepdf.preview, svc(request), env)
        return Response(
            pdf, media_type="application/pdf", headers=salespay.pdf_headers("Sample invoice.pdf")
        )

    @app.get("/console/plugins/email", response_class=HTMLResponse)
    async def email_page(request: Request):
        return await page(request, "E-mail", email_html)

    async def admin_form(request: Request) -> tuple[dict[str, Any] | None, Any]:
        form = await request.form()
        me = await who(request)
        ok = (
            me is not None
            and me["admin"]
            and pysecrets.compare_digest(str(form.get("csrf") or ""), me["csrf"] or "x")
        )
        return (me if ok else None), form

    @app.post("/console/plugins/stripe/{env}")
    async def stripe_save(request: Request, env: str):
        to = f"{PATH}/stripe/{env}" if env in sales.ENVS else f"{PATH}/stripe"
        me, form = await admin_form(request)
        if me is None or env not in sales.ENVS:
            return back(request, to, err="expired")
        s = svc(request)
        key = str(form.get("key") or "").strip()
        hook = str(form.get("webhook") or "").strip()
        why = stripe_refusal(key, hook, env)
        if why:
            return back(request, to, err=why)
        if key:
            await run_in_threadpool(sales.set_secret, s, "stripe_key", key, env)
        if hook:
            await run_in_threadpool(sales.set_secret, s, "stripe_webhook_secret", hook, env)
        picked = await run_in_threadpool(save_provider, s, form, env)
        log.info("plugins: %s saved Stripe (%s)", me["name"] or "an admin", env)
        return back(request, to, msg="stripe" if key or hook or not picked else "provider")

    def save_provider(s: Services, form: Any, env: str) -> bool:
        """The form's ``provider`` (one of two fixed words), when it changes the pick."""
        got = str(form.get("provider") or "")
        if got not in sales.PROVIDERS or got == sales.settings(s, env)["pay_provider"]:
            return False
        sales.save_settings(s, {"pay_provider": got}, env)
        log.info("plugins: card payments (%s) go through %s", env, got)
        return True

    @app.post("/console/plugins/mollie/{env}")
    async def mollie_save(request: Request, env: str):
        to = f"{PATH}/mollie/{env}" if env in sales.ENVS else f"{PATH}/mollie"
        me, form = await admin_form(request)
        if me is None or env not in sales.ENVS:
            return back(request, to, err="expired")
        s = svc(request)
        key = str(form.get("key") or "").strip()
        if key:
            why = mollie_refusal(key, env)
            if why:
                return back(request, to, err=why)
            got = await run_in_threadpool(salesmollie.check_key, key)
            if got != "ok":
                return back(request, to, err=f"mollie_{got}")
            await run_in_threadpool(sales.set_secret, s, "mollie_key", key, env)
            log.info("plugins: %s saved Mollie (%s)", me["name"] or "an admin", env)
        picked = await run_in_threadpool(save_provider, s, form, env)
        if not key and not picked:
            return back(request, to, msg="unchanged")
        return back(request, to, msg="mollie" if key else "provider")

    async def ticket_product(s: Services, env: str, ok: str) -> str:
        """With no product picked for event tickets, Belfry finds or makes one in ENV's Odoo
        now (ticketsales.prepare). The message to show: OK, or that Odoo refused."""
        from . import ticketsales

        await run_in_threadpool(ticketsales.prepare, s, env, True)
        st = sales.settings(s, env)
        refused = st["ticket_product_refused"] and not ticketsales.odoo_product(st)
        return f"{ok}_no_ticket" if refused else ok

    @app.post("/console/plugins/stripe/{env}/odoo/{what}")
    async def stripe_sync(request: Request, env: str, what: str):
        """The Odoo sync's buttons: journal (pick, cutoff, contacts), create, confirm, cancel,
        preview, run, switch."""
        to = f"{PATH}/stripe/{env}/odoo" if env in sales.ENVS else f"{PATH}/stripe"
        me, form = await admin_form(request)
        if me is None or env not in sales.ENVS:
            return back(request, to, err="expired")
        s = svc(request)
        by = me["name"] or "an admin"

        def do() -> str:
            if what == "journal":
                since = str(form.get("since") or "").strip()
                try:
                    day = dt.date.fromisoformat(since)
                except ValueError:
                    raise stripesync.Stop("date") from None
                if day > dt.datetime.now(dt.UTC).date():
                    raise stripesync.Stop("date")
                if not str(form.get("journal") or "").strip():
                    stripesync.clear_journal(s, env)
                    log.info("plugins: %s cleared the Stripe journal (%s)", by, env)
                    return "sync_cleared"
                sales.save_settings(
                    s,
                    {"stripe_sync_since": since, "stripe_no_partners": not form.get("partners")},
                    env,
                )
                stripesync.pick_journal(s, env, str(form.get("journal") or ""))
                return "sync_journal"
            if what == "create":
                stripesync.create_journal(s, env, str(form.get("name") or ""))
                return "sync_journal"
            if what == "confirm":
                stripesync.confirm_journal(s, env)
                log.info("plugins: %s picked the Stripe journal (%s)", by, env)
                return "sync_journal"
            if what == "cancel":
                stripesync.cancel_journal(s, env)
                return "sync_cancelled"
            if what == "preview":
                stripesync.preview(s, env)
                return "sync_preview"
            if what == "run":
                stripesync.run(s, env, checked=bool(form.get("checked")))
                log.info("plugins: %s synced Stripe into Odoo (%s)", by, env)
                return "sync_done"
            if what == "switch":
                on = bool(form.get("on"))
                if on and not sales.store(s).sync(env).get("last"):
                    raise stripesync.Stop("first")
                sales.save_settings(s, {"stripe_sync": on}, env)
                log.info(
                    "plugins: %s turned the Stripe sync %s (%s)", by, "on" if on else "off", env
                )
                return "sync_on" if on else "sync_off"
            raise stripesync.Stop("expired")

        try:
            return back(request, to, msg=await run_in_threadpool(do))
        except stripesync.Stop as stop:
            if stop.cause == "confirm":
                return back(request, to, msg="sync_confirm")
            if what in ("preview", "run") and stop.cause in stripesync.CAUSES:
                # kept for the page; an admin pressing the button needs no mail
                await run_in_threadpool(stripesync.failed, s, env, stop.cause, False)
            key = stop.cause if stop.cause == "expired" else f"sync_{stop.cause}"
            return back(request, to, err=key)
        except Exception as exc:  # noqa: BLE001 — never a message: it may quote a record
            log.warning("plugins: the Stripe sync failed (%s): %s", env, type(exc).__name__)
            return back(request, to, err="sync_odoo_down")

    @app.post("/console/plugins/odoo/{env}")
    async def odoo_save(request: Request, env: str):
        to = f"{PATH}/odoo?env={env}" if env in sales.ENVS else f"{PATH}/odoo"
        me, form = await admin_form(request)
        if me is None or env not in sales.ENVS:
            return back(request, to, err="expired")
        s = svc(request)
        url = str(form.get("url") or "").strip().rstrip("/")
        db = str(form.get("db") or "").strip()
        typed = str(form.get("key") or "").strip()
        key = typed or sales.secret(s, "odoo_api_key", env)
        if not (url.startswith("https://") and db and key) or len(url) > 200 or len(db) > 100:
            return back(request, to, err="odoo_need")
        other = sales.settings(s, "test" if env == "live" else "live")
        if (other["odoo_url"] or "").rstrip("/") == url and other["odoo_db"] == db:
            return back(request, to, err="odoo_same")
        try:
            await run_in_threadpool(salesodoo.check_connection, url, db, key)
        except (OdooError, httpx.HTTPError, OSError, ValueError):
            log.info("plugins: an admin's Odoo check failed (%s)", env)
            return back(request, to, err="odoo_bad")
        was = sales.settings(s, env)
        before = stripesync.odoo_identity(s, env)
        vals: dict[str, Any] = {"odoo_url": url, "odoo_db": db}
        if ((was["odoo_url"] or "").rstrip("/"), was["odoo_db"]) != (url, db):
            # another database has other ids: the product Belfry made in the old one is not here
            vals.update(ticket_product_auto=None, ticket_product_refused=False)
            if was["ticket_product"] and was["ticket_product"] == was["ticket_product_auto"]:
                vals["ticket_product"] = None
        await run_in_threadpool(sales.save_settings, s, vals, env)
        # another database: the Stripe sync's journal belongs to the old one (docs/sales.md §15)
        await run_in_threadpool(stripesync.odoo_connection_saved, s, env, before)
        if typed:
            await run_in_threadpool(sales.set_secret, s, "odoo_api_key", key, env)
        log.info("plugins: %s set the Odoo connection (%s)", me["name"] or "an admin", env)
        return back(request, to, msg=await ticket_product(s, env, "odoo_ok"))

    @app.post("/console/plugins/odoo/{env}/picks")
    async def odoo_picks(request: Request, env: str):
        to = f"{PATH}/odoo?env={env}" if env in sales.ENVS else f"{PATH}/odoo"
        me, form = await admin_form(request)
        if me is None or env not in sales.ENVS:
            return back(request, to, err="expired")
        s = svc(request)

        def num(k: str) -> int | None:
            v = str(form.get(k) or "").strip()
            return int(v) if v.isdigit() else None

        products = {
            p["id"]: n for p in sales.products(s) if (n := num(f"product_{p['id']}")) is not None
        }
        await run_in_threadpool(
            sales.save_settings,
            s,
            {
                "company": num("company"),
                "odoo_products": products,
                "ticket_product": num("ticket_product"),
                "ticket_product_refused": False,
                "tax_included": num("tax_included"),
                "tax_excluded": num("tax_excluded"),
                # the sync's journal is the card payments' (one journal): not picked here then
                "card_journal": sales.settings(s, env)["stripe_journal"] or num("card_journal"),
                "manual_journal": num("manual_journal"),
            },
            env,
        )
        return back(request, to, msg=await ticket_product(s, env, "picks"))

    @app.post("/console/plugins/invoicing/{env}")
    async def invoicing_save(request: Request, env: str):
        """The invoicing choice of ENV, and the seller on the PDF invoices (shared)."""
        to = f"{PATH}/invoicing?env={env}" if env in sales.ENVS else f"{PATH}/invoicing"
        me, form = await admin_form(request)
        if me is None or env not in sales.ENVS:
            return back(request, to, err="expired")
        s = svc(request)

        def one(k: str, n: int) -> str:
            return " ".join(str(form.get(k) or "").split())[:n]

        mode = str(form.get("invoicing") or "")
        mode = mode if mode in sales.INVOICING else ""
        seller = {
            "inv_name": one("inv_name", 120),
            "inv_address": invoicepdf.address_lines(str(form.get("inv_address") or "")),
            "inv_country": one("inv_country", 60),
            "inv_vat": one("inv_vat", 40),
            "inv_footer": one("inv_footer", 200),
        }
        raw_prefix = str(form.get("inv_prefix") or "").strip()
        prefix = invoicepdf.clean_prefix(raw_prefix or invoicepdf.DEFAULT_PREFIX)
        if not prefix:
            return back(request, to, err="invoicing_prefix")
        raw_cc = str(form.get("mail_cc") or "").strip()
        cc = sales.mail_cc_of(raw_cc)
        if raw_cc and not cc:
            return back(request, to, err="invoicing_cc")
        if mode == "pdf" and not invoicepdf.ready(seller):
            return back(request, to, err="invoicing_seller")
        if mode == "odoo" and not sales.odoo_ready(s, env):
            return back(request, to, err="invoicing_no_odoo")
        await run_in_threadpool(
            sales.save_settings, s, {**seller, "inv_prefix": prefix, "mail_cc": cc}
        )
        await run_in_threadpool(sales.save_settings, s, {"invoicing": mode}, env)
        log.info(
            "plugins: %s set invoicing to %s (%s)", me["name"] or "an admin", mode or "none", env
        )
        return back(request, to, msg="invoicing")

    @app.post("/console/plugins/clear")
    async def clear(request: Request):
        me, form = await admin_form(request)
        to = {
            "stripe": f"{PATH}/stripe",
            "stripe/live": f"{PATH}/stripe/live",
            "stripe/test": f"{PATH}/stripe/test",
            "odoo": f"{PATH}/odoo",
            "odoo/live": f"{PATH}/odoo?env=live",
            "odoo/test": f"{PATH}/odoo?env=test",
        }.get(str(form.get("back") or ""), PATH)
        name, env = str(form.get("secret") or ""), str(form.get("env") or "")
        if me is None or name not in sales.BASE_SECRETS or env not in sales.ENVS:
            return back(request, to, err="expired")
        await run_in_threadpool(sales.set_secret, svc(request), name, None, env)
        return back(request, to, msg="cleared")


__all__ = ["register", "stripe_refusal", "overview_html"]
