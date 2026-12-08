"""``belfry.<domain>/plugins``: the services a belfry plugs into, for its admins (docs/sales.md §2
and §9). Three plugins, each with its own page:

- **Stripe** (``/plugins/stripe``): a summary with no form. Production and Test each have their
  own page (``/plugins/stripe/live``, ``/plugins/stripe/test``) with their restricted key, webhook
  signing secret and webhook URL (``/hooks/stripe`` and ``/hooks/stripe/test``). Production
  refuses a test key (``sk_test_`` / ``rk_test_``), Test refuses a live one.
  ``/plugins/stripe/odoo`` sets up the sync of Stripe into a journal of the Odoo plugin's
  database (stripesync.py, docs/sales.md §15): the journal by name, a cutoff, a preview first.
- **Odoo** (``/plugins/odoo``): Production and Test, each a complete connection (URL, database,
  API key, "Check") and its own picks read from that database (company, products, taxes,
  journals): a test database has other ids, so nothing Odoo-specific is shared.
- **E-mail** (``/plugins/email``): the mail provider (Lettermint or Resend), the same form as the
  Setup page (setup.mail_row); it saves through ``POST /setup``. No test environment.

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

from . import console, flash, sales, salesconsole, salesodoo, stripesync, testers
from .clients.odoo import OdooError
from .core import Services

log = logging.getLogger(__name__)
E = html.escape
PATH = "/plugins"
ENV_TITLE = {"live": "Production", "test": "Test"}
STRIPE_KEY = re.compile(r"^(rk|sk)_(test|live)_[A-Za-z0-9]{8,200}$")
WEBHOOK = re.compile(r"^whsec_[A-Za-z0-9]{8,200}$")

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
    "sync_saved": "Saved. Run a preview to see what would be added.",
    "sync_journal": "The journal is picked. Run a preview to see what would be added.",
    "sync_preview": "The preview is below. Nothing was added.",
    "sync_done": "Synced. What was added is below.",
    "sync_on": "Keep in sync is on.",
    "sync_off": "Keep in sync is off.",
    "sync_date": "Give the day to sync from, not in the future.",
    "sync_first": "Sync once by hand before turning this on.",
    **{f"sync_{k}": v for k, v in stripesync.CAUSES.items()},
    "expired": "The form expired; try again.",
}

STYLE = """<style>
.plugins .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:16px 0}
.plugins .pcard{display:flex;flex-direction:column;gap:6px;padding:16px;border:1px solid var(--border);border-radius:14px;
background:var(--surface);color:inherit;text-decoration:none}
.plugins .pcard:hover,.plugins .pcard:focus-visible{border-color:var(--accent)}
.plugins .pcard strong{font-size:1.05rem}
.plugins .st{font-size:.9rem;color:var(--fg-muted)} .plugins .st.ok{color:var(--ok,#15803d)} .plugins .st.warn{color:#92400e}
.plugins .env{border:1px solid var(--border);border-radius:14px;padding:4px 16px 16px;margin:16px 0}
.plugins .env.test{border-style:dashed}
.plugins .env h2{display:flex;align-items:center;gap:8px}
.plugins .badge{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.05em;padding:2px 7px;border-radius:6px}
.plugins .badge.live{background:color-mix(in srgb,var(--ok,#15803d) 16%,transparent);color:var(--ok,#15803d)}
.plugins .badge.test{background:#fef3c7;color:#78350f}
.plugins .missing{margin:6px 0 0;padding-left:18px;font-size:.92rem}
.plugins .prows{display:flex;flex-direction:column;gap:10px;margin:12px 0 20px}
.plugins .prow{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 16px;border:1px solid var(--border);
border-radius:14px;background:var(--surface);color:inherit;text-decoration:none}
.plugins .prow:hover,.plugins .prow:focus-visible{border-color:var(--accent)}
.plugins .prow .go{white-space:nowrap;color:var(--fg-muted)}
.plugins .preview{border:1px solid var(--border);border-radius:10px;padding:2px 14px 10px;margin:12px 0}
.plugins .newj{margin:14px 0} .plugins .newj summary{cursor:pointer}
</style>"""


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


def odoo_status(svc: Services) -> tuple[str, str]:
    live, test = not odoo_missing(svc, "live"), not odoo_missing(svc, "test")
    if live and test:
        return "Live, with a test database", "ok"
    if live:
        return "Live", "ok"
    if sales.odoo_ready(svc, "live") or sales.odoo_ready(svc, "test"):
        return ("Test only", "warn") if test else ("Needs attention: picks missing", "warn")
    return "Not set up", ""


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
        '<a href="/members">Members</a> (+, then Tester).</p>'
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


# ── pages ───────────────────────────────────────────────────────────────────────────────────
def _note(msg: str, err: str) -> str:
    return (f'<p class="ok">{E(msg)}</p>' if msg else "") + (
        f'<p class="bad">{E(err)}</p>' if err else ""
    )


def _secret_line(svc: Services, name: str, env: str) -> str:
    st = sales.secret_state(svc, name, env)
    if not st["set"]:
        return '<span class="chip">not set</span>'
    tail = f" ··· {E(st['last4'])}" if st["last4"] else ""
    where = " (from the server's settings)" if st["from"] == "environment" else ""
    return f'<span class="chip ok">set{tail}</span><span class="hint">{where}</span>'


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


def _env_head(env: str) -> str:
    return f'<h2>{ENV_TITLE[env]} <span class="badge {env}">{"LIVE" if env == "live" else "TEST"}</span></h2>'


def overview_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    cards = ""
    for path, name, about, (text, kind) in (
        ("stripe", "Stripe", "Card payments", stripe_status(svc)),
        ("odoo", "Odoo", "Invoices, VAT and payments (optional)", odoo_status(svc)),
        ("email", "E-mail", "The belfry's mail provider", email_status(svc)),
    ):
        cards += (
            f'<a class="pcard" href="{PATH}/{path}"><strong>{E(name)}</strong>'
            f'<span class="hint">{E(about)}</span><span class="st {kind}">{E(text)}</span></a>'
        )
    body = f"""{salesconsole.STYLE}{STYLE}<div class="sales plugins"><h1>Plugins</h1>
<p class="muted">The services this belfry plugs into. Stripe and Odoo each have a production and a test environment.</p>
{_note(msg, err)}<div class="cards">{cards}</div>
<h2>Testers</h2>{tester_note(svc)}</div>"""
    return console.frame("Plugins", PATH, who, body)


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
        return "Off: no journal picked", ""
    name = st["stripe_journal_name"] or "the journal picked"
    if state.get("error"):
        return f"Needs attention · {name}", "warn"
    last = state.get("last") or {}
    if not last:
        return f"{name} · never synced", ""
    on = "On" if st["stripe_sync"] else "Off (by hand)"
    return f"{on} · {name} · last synced {last['at'][:10]}", "ok" if st["stripe_sync"] else ""


def _row(href: str, title: str, badge: str, state: tuple[str, str], action: str) -> str:
    text, kind = state
    return (
        f'<a class="prow" href="{href}"><span><strong>{E(title)}</strong>{badge}<br>'
        f'<span class="st {kind}">{E(text)}</span></span><span class="go">{E(action)} ›</span></a>'
    )


def stripe_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    """The Stripe plugin's main page: what is set up, nothing to fill in."""
    rows = ""
    for env in sales.ENVS:
        state = _stripe_env_state(svc, env)
        badge = f' <span class="badge {env}">{"LIVE" if env == "live" else "TEST"}</span>'
        rows += _row(
            f"{PATH}/stripe/{env}",
            ENV_TITLE[env],
            badge,
            state,
            "Change" if state[1] == "ok" else "Set up",
        )
    sync = sync_state(svc, "live")
    body = f"""{salesconsole.STYLE}{STYLE}<div class="sales plugins"><p><a href="{PATH}">‹ Plugins</a></p><h1>Stripe</h1>
<p class="muted">Card payments through your own Stripe account.</p>{_note(msg, err)}
<h2>Environments</h2><div class="prows">{rows}</div>
<h2>Odoo sync</h2><p class="hint">Stripe's payments, fees and payouts as bank statement lines of a journal in your Odoo.</p>
<div class="prows">{_row(f"{PATH}/stripe/odoo", "Odoo sync", "", sync, "Change" if sync[1] == "ok" else "Set up")}</div></div>"""
    return console.frame("Stripe", PATH, who, body)


def stripe_env_html(env: str):
    """The page that sets up one Stripe environment (its key, its webhook secret)."""

    def build(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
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
            '<p class="st warn">This is a test key: production takes real payments only with a live key.</p>'
            if env == "live" and sales.secret(svc, "stripe_key") and _test_key(svc, "live")
            else ""
        )
        part = f"""<section class="env {env}" id="{env}">{_env_head(env)}<p class="hint">{E(about)}</p>{warn}
<form method="post" action="{PATH}/stripe/{env}" class="f">
<input type="hidden" name="csrf" value="{csrf}">
<label>Restricted key <input type="password" name="key" autocomplete="off" placeholder="{ph}"></label>
<div class="actions">{_secret_line(svc, "stripe_key", env)}</div>
<label>Webhook signing secret <input type="password" name="webhook" autocomplete="off" placeholder="whsec_…"></label>
<div class="actions">{_secret_line(svc, "stripe_webhook_secret", env)}</div>
<p class="hint">At Stripe{" (in test mode)" if env == "test" else ""}, add the webhook <code>{E(hook)}</code> with the events
<code>checkout.session.completed</code> and <code>checkout.session.async_payment_succeeded</code>.</p>
<p class="hint">The restricted key needs <strong>Checkout Sessions: Write</strong> to take payments. For the
<a href="{PATH}/stripe/odoo">Odoo sync</a> it also needs <strong>Read</strong> on Balance, Balance transaction sources,
Charges and Payouts; without them payments still work and only the sync stops.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form>
<div class="actions" style="margin-top:8px">{_clears(svc, csrf, ("stripe_key", "stripe_webhook_secret"), env, f"stripe/{env}")}</div></section>"""
        body = f"""{salesconsole.STYLE}{STYLE}<div class="sales plugins"><p><a href="{PATH}/stripe">‹ Stripe</a></p><h1>Stripe: {ENV_TITLE[env]}</h1>
{_note(msg, err)}{part}</div>"""
        return console.frame("Stripe", PATH, who, body)

    return build


def _money(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def _skips(skipped: dict[str, Any]) -> str:
    return "".join(
        f"<li>{int(n)} line{'s' if int(n) != 1 else ''} {E(stripesync.REASONS[k])} "
        f"{'was' if int(n) == 1 else 'were'} not added</li>"
        for k, n in skipped.items()
        if k in stripesync.REASONS and n
    )


def _sync_section(svc: Services, csrf: str, env: str) -> str:
    st = sales.settings(svc, env)
    head = _env_head(env)
    if not sales.odoo_ready(svc, env):
        return f"""<section class="env {env}" id="{env}">{head}<p>Odoo is not connected for this environment.
<a href="{PATH}/odoo#{env}">Connect Odoo</a> first: the sync uses that connection.</p></section>"""
    try:
        names = stripesync.journals(svc, env)
    except stripesync.Stop:
        return f"""<section class="env {env}" id="{env}">{head}
<p class="bad">Odoo did not answer just now; the journals show when it does.</p></section>"""
    state = sales.store(svc).sync(env)
    act = f"{PATH}/stripe/odoo/{env}"
    hidden = f'<input type="hidden" name="csrf" value="{csrf}">'
    opts = "".join(f'<option value="{E(j["label"])}">' for j in names)
    current = st["stripe_journal_name"] if st["stripe_journal"] else ""
    since = st["stripe_sync_since"] or stripesync._cutoff(svc, env)
    out = f"""<section class="env {env}" id="{env}">{head}
<form method="post" action="{act}/journal" class="f">{hidden}
<label>Journal <input type="text" name="journal" list="journals-{env}" autocomplete="off" value="{E(current)}" placeholder="Type a journal's name"></label>
<datalist id="journals-{env}">{opts}</datalist>
<label>Sync from <input type="date" name="since" value="{E(since)}"></label>
<p class="hint">Stripe's transactions from this day on are added. Earlier ones stay out.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form>
<details class="newj"><summary>Create a new journal</summary>
<form method="post" action="{act}/create" class="f">{hidden}
<label>Name <input type="text" name="name" maxlength="{stripesync.NAME_MAX}" placeholder="Stripe"></label>
<p class="hint">A bank journal with this name is made in your Odoo when you press the button; Odoo gives it its code.
If a journal has that name already, it is picked.</p>
<div class="actions"><button class="btn ghost" type="submit">Create the journal</button></div></form></details>"""
    if not st["stripe_journal"]:
        return out + "</section>"
    if state.get("error") in stripesync.CAUSES:
        out += f'<p class="st warn">{E(stripesync.CAUSES[state["error"]])}</p>'
    seen = state.get("preview") or {}
    ready = stripesync.previewed(svc, env)
    if ready and seen.get("done"):
        pass  # the run below says what was added
    elif ready:
        span = f" from {E(seen['from'])} to {E(seen['to'])}" if seen.get("count") else ""
        other = (
            f"<li>{int(seen['others'])} payment{'s' if int(seen['others']) != 1 else ''} in this Stripe account "
            "did not come from this belfry's checkout. If the account is shared with another project, "
            "its payments are added too.</li>"
            if seen.get("others")
            else ""
        )
        out += f"""<div class="preview"><p><strong>Preview:</strong> {int(seen["count"])} line{"s" if int(seen["count"]) != 1 else ""} would be added{span},
total {_money(int(seen["total"]))}. Nothing was added.</p><ul class="missing">{_skips(seen.get("skipped") or {})}{other}</ul></div>"""
    else:
        out += '<p class="hint">Run a preview first: it reads Stripe and Odoo and adds nothing.</p>'
    out += f"""<div class="actions"><form method="post" action="{act}/preview" class="inline">{hidden}<button class="btn ghost" type="submit">Preview</button></form>
<form method="post" action="{act}/run" class="inline">{hidden}<button class="btn" type="submit"{"" if ready else " disabled"}>Sync now</button></form></div>"""
    last = state.get("last") or {}
    if last:
        out += f"""<p><strong>Last sync:</strong> {E(last["at"][:16].replace("T", " "))} UTC · {int(last["added"])} line{"s" if int(last["added"]) != 1 else ""} added.</p>
<ul class="missing">{_skips(last.get("skipped") or {})}</ul>"""
    on = st["stripe_sync"]
    out += f"""<form method="post" action="{act}/switch" class="f">{hidden}<input type="hidden" name="on" value="{"" if on else "1"}">
<p><strong>Keep in sync:</strong> {"on. New transactions are added every 15 minutes." if on else "off. Lines are added only when you press Sync now."}</p>
<div class="actions"><button class="btn ghost" type="submit"{"" if (on or last) else " disabled"}>{"Turn off" if on else "Turn on"}</button></div></form>
<p class="hint">Lines already in Odoo are never changed or deleted. To match card payments with these lines, pick this journal as
"Journal for card payments" on <a href="{PATH}/odoo#{env}">Plugins → Odoo</a>, and check in Odoo that a registered payment
in this journal waits in an outstanding account and is not booked on the bank account at once.</p></section>"""
    return out


def stripe_odoo_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    csrf = E(who["csrf"])
    parts = _sync_section(svc, csrf, "live")
    if sales.odoo_ready(svc, "test"):
        parts += _sync_section(svc, csrf, "test")
    body = f"""{salesconsole.STYLE}{STYLE}<div class="sales plugins"><p><a href="{PATH}/stripe">‹ Stripe</a></p><h1>Stripe: Odoo sync</h1>
<p class="muted">Every payment, refund, fee and payout of your Stripe account as a bank statement line of one journal in your Odoo.
A payment is booked in full, with Stripe's fee as its own line. No name or e-mail address is sent.</p>
{_note(msg, err)}{parts}</div>"""
    return console.frame("Stripe", PATH, who, body)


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
    return f"""<form method="post" action="{PATH}/odoo/{env}/picks" class="f">
<input type="hidden" name="csrf" value="{csrf}">
<label>Company {sel("company", lists["companies"], lambda r: r["name"], st["company"], "— the key's default —")}</label>
{prod_rows}
<label>Event tickets are invoiced as {sel("ticket_product", tickets, lambda r: r["display_name"], st["ticket_product"], "— Belfry's own “Event ticket” —")}</label>{ticket_hint}
<label>VAT for people (price includes it) {sel("tax_included", lists["taxes"], tax, st["tax_included"], "— pick a tax —")}</label>
<label>VAT for organisations (on top) {sel("tax_excluded", lists["taxes"], tax, st["tax_excluded"], "— pick a tax —")}</label>
<label>Journal for card payments {sel("card_journal", lists["journals"], lambda r: r["name"], st["card_journal"], "— not booked —")}</label>
<label>Journal for payments marked by hand {sel("manual_journal", lists["journals"], lambda r: r["name"], st["manual_journal"], "— not booked —")}</label>
<p class="hint">Belfry mails each invoice with its PDF to the buyer; Odoo doesn't send it.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form>"""


def odoo_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    csrf = E(who["csrf"])
    parts = ""
    for env in sales.ENVS:
        st = sales.settings(svc, env)
        about = (
            "Real invoices, VAT and payments (Odoo Online works)."
            if env == "live"
            else "A separate Odoo database for testers' orders: its own connection and its own "
            "picks, since a test database has other ids."
        )
        picks = _picks_form(svc, csrf, env) if sales.odoo_ready(svc, env) else ""
        parts += f"""<section class="env {env}" id="{env}">{_env_head(env)}<p class="hint">{E(about)}</p>
<form method="post" action="{PATH}/odoo/{env}" class="f">
<input type="hidden" name="csrf" value="{csrf}">
<label>URL <input type="text" name="url" inputmode="url" placeholder="https://yourorg.odoo.com" value="{E(st["odoo_url"] or "")}"></label>
<label>Database <input type="text" name="db" value="{E(st["odoo_db"] or "")}"></label>
<label>API key <input type="password" name="key" autocomplete="off" placeholder="leave empty to keep the one set"></label>
<div class="actions">{_secret_line(svc, "odoo_api_key", env)}</div>
<div class="actions"><button class="btn" type="submit">Check</button></div></form>
<div class="actions" style="margin-top:8px">{_clears(svc, csrf, ("odoo_api_key",), env, "odoo")}</div>
{picks}</section>"""
    body = f"""{salesconsole.STYLE}{STYLE}<div class="sales plugins"><p><a href="{PATH}">‹ Plugins</a></p><h1>Odoo</h1>
<p class="muted">Invoices, VAT and payments live in your Odoo. Optional: without Odoo a paid order gets Belfry's own receipt by mail and no invoice, and bank transfers are marked paid by hand on the Sales page.</p>{_note(msg, err)}{parts}</div>"""
    return console.frame("Odoo", PATH, who, body)


def email_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    from . import setup

    st = setup.state(svc.settings)
    if not st.get("available"):
        form = (
            "<p>This belfry has no setup folder: set the mail provider on the server with "
            "<code>belfry config</code>.</p>"
        )
    else:
        _done, row = setup.mail_row(st, who["csrf"], "mail", back=f"{PATH}/email")
        form = f'{setup.SETUP_STYLE}<div class="list">{row}</div>'
        if st["pending"] or st["applying"]:
            form = (
                '<p class="note">Applying the changes: the belfry restarts what changed, which '
                "can take a few minutes.</p>" + form
            )
    body = f"""{salesconsole.STYLE}{STYLE}<div class="sales plugins"><p><a href="{PATH}">‹ Plugins</a></p><h1>E-mail</h1>
<p class="muted">The service that sends the belfry's mail (sign-in codes, invites, receipts). There is no test environment for e-mail.</p>
{_note(msg, err)}{form}</div>"""
    return console.frame("E-mail", PATH, who, body)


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

    async def page(request: Request, title: str, build) -> HTMLResponse | RedirectResponse:
        s = svc(request)
        me = await who(request)
        if me is None:
            return RedirectResponse(f"/login?to={PATH}", status_code=303)
        if not me["admin"]:
            body = f"<h1>{E(title)}</h1><p>Only the belfry's admins see this page.</p>"
            return HTMLResponse(console.frame(title, PATH, me, body), status_code=403)
        msg, err = flash.peek(request, s)
        out = await run_in_threadpool(build, s, me, msg, err)
        return flash.clear(HTMLResponse(out, headers={"Cache-Control": "no-store"}), request)

    @app.get("/console/plugins", response_class=HTMLResponse)
    async def overview(request: Request):
        return await page(request, "Plugins", overview_html)

    @app.get("/console/plugins/stripe", response_class=HTMLResponse)
    async def stripe_page(request: Request):
        return await page(request, "Stripe", stripe_html)

    @app.get("/console/plugins/stripe/odoo", response_class=HTMLResponse)
    async def stripe_odoo_page(request: Request):
        return await page(request, "Stripe", stripe_odoo_html)

    @app.get("/console/plugins/stripe/{env}", response_class=HTMLResponse)
    async def stripe_env_page(request: Request, env: str):
        if env not in sales.ENVS:
            return RedirectResponse(f"{PATH}/stripe", status_code=303)
        return await page(request, "Stripe", stripe_env_html(env))

    @app.get("/console/plugins/odoo", response_class=HTMLResponse)
    async def odoo_page(request: Request):
        return await page(request, "Odoo", odoo_html)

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
        log.info("plugins: %s saved Stripe (%s)", me["name"] or "an admin", env)
        return back(request, to, msg="stripe")

    async def ticket_product(s: Services, env: str, ok: str) -> str:
        """With no product picked for event tickets, Belfry finds or makes one in ENV's Odoo
        now (ticketsales.prepare). The message to show: OK, or that Odoo refused."""
        from . import ticketsales

        await run_in_threadpool(ticketsales.prepare, s, env, True)
        st = sales.settings(s, env)
        refused = st["ticket_product_refused"] and not ticketsales.odoo_product(st)
        return f"{ok}_no_ticket" if refused else ok

    @app.post("/console/plugins/stripe/odoo/{env}/{what}")
    async def stripe_sync(request: Request, env: str, what: str):
        """The Odoo sync's buttons: journal (pick + cutoff), create, preview, run, switch."""
        to = f"{PATH}/stripe/odoo"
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
                stripesync.pick_journal(s, env, str(form.get("journal") or ""))
                if sales.settings(s, env)["stripe_sync_since"] != since:
                    sales.save_settings(s, {"stripe_sync_since": since}, env)
                return "sync_journal"
            if what == "create":
                stripesync.create_journal(s, env, str(form.get("name") or ""))
                log.info("plugins: %s made or picked the Stripe journal (%s)", by, env)
                return "sync_journal"
            if what == "preview":
                stripesync.preview(s, env)
                return "sync_preview"
            if what == "run":
                stripesync.run(s, env)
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
            if what in ("preview", "run") and stop.cause in stripesync.CAUSES:
                # kept for the page; an admin pressing the button needs no mail
                await run_in_threadpool(stripesync.failed, s, env, stop.cause, False)
            key = stop.cause if stop.cause == "expired" else f"sync_{stop.cause}"
            return back(request, to, err=key)

    @app.post("/console/plugins/odoo/{env}")
    async def odoo_save(request: Request, env: str):
        to = f"{PATH}/odoo"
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
        vals: dict[str, Any] = {"odoo_url": url, "odoo_db": db}
        if ((was["odoo_url"] or "").rstrip("/"), was["odoo_db"]) != (url, db):
            # another database has other ids: the product Belfry made in the old one is not here
            vals.update(ticket_product_auto=None, ticket_product_refused=False)
            if was["ticket_product"] and was["ticket_product"] == was["ticket_product_auto"]:
                vals["ticket_product"] = None
        await run_in_threadpool(sales.save_settings, s, vals, env)
        if typed:
            await run_in_threadpool(sales.set_secret, s, "odoo_api_key", key, env)
        log.info("plugins: %s set the Odoo connection (%s)", me["name"] or "an admin", env)
        return back(request, to, msg=await ticket_product(s, env, "odoo_ok"))

    @app.post("/console/plugins/odoo/{env}/picks")
    async def odoo_picks(request: Request, env: str):
        to = f"{PATH}/odoo"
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
                "card_journal": num("card_journal"),
                "manual_journal": num("manual_journal"),
            },
            env,
        )
        return back(request, to, msg=await ticket_product(s, env, "picks"))

    @app.post("/console/plugins/clear")
    async def clear(request: Request):
        me, form = await admin_form(request)
        to = {
            "stripe": f"{PATH}/stripe",
            "stripe/live": f"{PATH}/stripe/live",
            "stripe/test": f"{PATH}/stripe/test",
            "odoo": f"{PATH}/odoo",
        }.get(str(form.get("back") or ""), PATH)
        name, env = str(form.get("secret") or ""), str(form.get("env") or "")
        if me is None or name not in sales.BASE_SECRETS or env not in sales.ENVS:
            return back(request, to, err="expired")
        await run_in_threadpool(sales.set_secret, svc(request), name, None, env)
        return back(request, to, msg="cleared")


__all__ = ["register", "stripe_refusal", "overview_html"]
