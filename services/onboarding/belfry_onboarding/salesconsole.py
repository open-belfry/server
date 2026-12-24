"""``belfry.<domain>/sales``: selling passes, for the belfry's admins (docs/sales.md §2).

Bank, products, codes, offers and orders (live and test apart). The Odoo and Stripe connections,
for production and for testing, are on belfry.<domain>/plugins (plugins.py). Every form carries
the console's csrf and answers with a fixed message (flash.py); nothing on the page comes from
its URL.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import logging
import re
import secrets as pysecrets
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import console, flash, sales, salespay, stays
from .core import Services

log = logging.getLogger(__name__)
E = html.escape
PATH = "/sales"

STYLE = """<style>
.sales h2{margin:28px 0 6px;font-size:1.15rem}
.sales .state{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 4px}
.sales .chip{border:1px solid var(--border);border-radius:999px;padding:3px 10px;font-size:13px}
.sales .chip.ok{color:var(--ok,#15803d);border-color:currentColor}
.sales .card{border:1px solid var(--border);border-radius:12px;padding:14px;margin:10px 0}
.sales form.f{display:grid;gap:10px;max-width:560px}
.sales form.f label{display:grid;gap:4px;font-size:14px;font-weight:500}
.sales form.f .two{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.sales input[type=text],.sales input[type=password],.sales input[type=date],.sales input[type=number],.sales textarea,.sales select{width:100%;box-sizing:border-box;font:inherit;font-size:16px;padding:8px 10px;border:1px solid var(--border);border-radius:8px;background:var(--bg,transparent);color:inherit}
.sales textarea{min-height:70px}
.sales .hint{font-size:13px;color:var(--fg-muted);margin:0}
.sales .actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.sales .ghost{background:transparent;color:inherit;border:1px solid var(--border)}
.sales code{font-size:13px;word-break:break-all}
.sales details{border:1px solid var(--border);border-radius:12px;padding:10px 14px;margin:8px 0}
.sales details summary{font-weight:600}
.sales table td form{display:inline}
.sales .flags{font-size:12px;color:#92400e}
.sales .waiting .card p{margin:4px 0}
.sales .test-mark{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.05em;padding:1px 6px;border-radius:6px;background:#fef3c7;color:#78350f}
@media (max-width:600px){.sales form.f .two{grid-template-columns:1fr}}
</style>"""

FLAGS = {
    "vies_down": "VAT not checked (VIES down)",
    "odoo_total": "Odoo's invoice total differs from Belfry's (or from what was paid)",
    "card_failed": "no card session",
    "stripe_mismatch": "a Stripe payment that doesn't match",
    "mollie_mismatch": "a Mollie payment that doesn't match",
    "mollie_refunded": "refunded at Mollie: mark it refunded here if it should end",
    "charged_back": "charged back: the bank took the money back through Mollie",
    "mollie_unread": "Mollie's payment could not be read (its key?): check it at Mollie",
    "payment_not_booked": "payment not booked in Odoo",
    "paid_late": "paid after it ended",
    "oversold": "no place was left",
    "not_me": "the address's owner said it wasn't them",
    "invoice_pdf_missing": "invoice mailed without its PDF",
    "odoo_read_failed": "Odoo could not read its invoice",
    "stuck": "a step gave up: look at it, then Try again",
    "slow": "its pass is slow to open: still trying every hour",
    "pass_closed": "its pass was closed",
    "paid_twice": "Paid twice: refund one at the card provider",
    "paid_old_amount": "paid through an older card session, for its own amount",
    "tester_gone": "its tester is no tester any more: nothing opened",
    "refunded_admitted": "refunded after they were admitted to the event: "
    "remove them from the event yourself if they shouldn't come",
    "already_admitted": "they had a ticket of this event already: refund one",
    "pass_used_up": "the pass this ticket needs had opened all its tickets already: look at it",
    "address_of_removed": "their address is of someone who was removed, or got their money back",
    "upgrade_changed": "an upgrade: what it credited had changed when it was paid. Look at it",
    "upgrade_source_refunded": "an upgrade: a payment it credited was refunded since",
    "refunded_upgraded": "refunded, though an upgrade credited this payment",
    "event_over": "paid after the event ended or was cancelled",
    "refunded": "refunded: its pass was closed",
}

CLOSES = {"close": "request_closed", "reopen": "request_reopened"}  # do → the message's key

MSG = {
    "picks": "Saved.",
    "bank": "Bank details saved.",
    "bank_bad": "That IBAN or BIC is not valid.",
    "product": "Product saved.",
    "product_gone": "Product deleted.",
    "codes": "Codes made: they are at the top of the list.",
    "revoked": "Code revoked.",
    "decided": "Answer sent.",
    "request_closed": "Request closed.",
    "request_reopened": "Request reopened.",
    "request_same": "Nothing changed: the request was that already.",
    "request_unknown": "That request can't be closed here.",
    "cancelled": "Order cancelled.",
    "paid": "Order marked paid.",
    "reopened": "Order reopened and marked paid.",
    "retried": "Tried again: the order shows how it went.",
    "odoo_wait": "Odoo did not answer, so nothing changed. Try again in a moment.",
    "reason": "Give a reason.",
    "not_open": "This order is not open any more.",
    "expired": "The form expired; try again.",
    "refunded": "Order marked refunded.",
    "erase_cleared": "The request to erase their data after the event is cleared.",
    "tickets": "Saved.",
    "mails": "Saved.",
    "mail_cc_bad": "That copy address is not one e-mail address.",
    "stay_reward": "Saved: what a place to stay is worth.",
    "stay_reward_off": "Saved: no offers of a place to stay are taken.",
    "stay_reward_bad": "That is not a reward rule. Its shape: "
    '{"full_from": 4, "full": {"percent": 100, "ticket": "…"}, '
    '"night": {"percent": 40, "tickets": ["…"]}} ("product" instead of "ticket" for a pass; '
    "percent 20 to 100).",
    "stay_reward_unknown": "A ticket or the product of that rule does not exist here.",
    "stay_reward_unread": "The tickets could not be read just now, so nothing changed. Try again.",
    "reissued": "Done: the credit note and the corrected invoice are in Odoo. Nobody was "
    "mailed. Send yourself an example next.",
    "reissue_example": "An example is on its way to your own address. Nothing went to the buyer.",
    "reissue_buyer": "The corrected invoice, with the credit note, is on its way to the buyer.",
    "reissue_no_books": "This order has no invoice in Odoo.",
    "reissue_own": "This order's invoice is the belfry's own PDF: it can't be reissued here. "
    "It never changes once issued; marking the order refunded cancels it with a credit note.",
    "reissue_state": "Only an invoiced order that is still open, or an active one, can have "
    "its invoice reissued.",
    "reissue_no_invoice": "This order has no posted invoice.",
    "reissue_not_posted": "That invoice is not posted in Odoo, so nothing changed.",
    "reissue_changed": "This order's invoice was reissued already: look at its row.",
    "reissue_why": "Pick what was wrong with the invoice.",
    "reissue_paid": "Odoo has a payment on that invoice (in full or in part), so nothing "
    "changed. Take the payment off the invoice in Odoo first, then reissue it.",
    "reissue_credited": "That invoice has a credit note in Odoo already, so nothing changed.",
    "reissue_not_reconciled": "The credit note is posted, but Odoo did not reconcile it with "
    "the invoice. Reconcile the two in Odoo, then press Continue on this order.",
    "reissue_refused": "Odoo refused a step. Nothing was mailed; the order's row shows how far "
    "it got, and Continue takes it from there.",
    "reissue_wait": "Odoo did not answer. Nobody was mailed. Try again in a moment: it takes "
    "up where it stopped.",
    "reissue_none": "This order's invoice was not reissued.",
    "reissue_address": "Your account has no e-mail address to send the example to.",
    "reissue_no_example": "Send yourself an example of this order's mail first.",
    "reissue_already": "The buyer was mailed already.",
    "checkout_url_bad": "That address can't be used: https, on this belfry's own domain, with "
    "only {link} and {id} as placeholders.",
}


def _opt(value: Any, label: str, current: Any) -> str:
    sel = " selected" if str(value) == str(current or "") else ""
    return f'<option value="{E(str(value))}"{sel}>{E(label)}</option>'


def _select(name: str, rows: list[dict[str, Any]], label_of, current: Any, empty: str) -> str:
    opts = _opt("", empty, current) + "".join(_opt(r["id"], label_of(r), current) for r in rows)
    return f'<select name="{E(name)}">{opts}</select>'


def _money(c: int) -> str:
    return f"€{c / 100:,.2f}"


def _prices_text(p: dict[str, Any]) -> str:
    return "\n".join(
        f"{pr['amount'] / 100:g}" + (f" until {pr['until']}" if pr.get("until") else "")
        for pr in p.get("prices") or []
    )


def parse_prices(text: str) -> list[dict[str, Any]]:
    """Lines like ``200 until 2026-12-31`` then ``300``."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.fullmatch(r"(\d+(?:[.,]\d{1,2})?)(?:\s+until\s+(\d{4}-\d{2}-\d{2}))?", line)
        if not m:
            raise ValueError("Prices: one per line, like “200 until 2026-12-31”, then “300”.")
        out.append({"amount": m.group(1).replace(",", "."), "until": m.group(2)})
    return out


def days_left(hold_until: str | None, today: dt.datetime | None = None) -> str:
    """The "N days left" (whole days, rounded up) until the place is no longer held."""
    if not hold_until:
        return "no end set"
    try:
        end = sales.parse_iso(hold_until)
    except ValueError:
        return ""
    secs = (end - (today or sales.now())).total_seconds()
    if secs <= 0:
        return "the hold has ended"
    n = int(-(-secs // 86400))
    return "less than a day left" if secs < 86400 else f"{n} day{'s' if n != 1 else ''} left"


def billing_line(b: dict[str, Any] | None) -> str:
    """The billing details in one escaped line: organisation, tax id, address, country."""
    b = b or {}
    if b.get("kind") != "organisation" and not any(
        b.get(k) for k in ("name", "street", "city", "country")
    ):
        return ""
    city = " ".join(x for x in (b.get("zip"), b.get("city")) if x)
    parts = [
        b.get("name"),
        ("VAT / tax id " + b["vat"]) if b.get("vat") else "",
        b.get("street"),
        b.get("street2"),
        city,
        b.get("region"),
        b.get("country"),
    ]
    return E(" · ".join(x for x in parts if x))


def waiting_for_transfer(svc: Services) -> list[dict[str, Any]]:
    """Orders with an invoice and no payment yet, and the orders without an invoice (no Odoo)
    whose buyer pays by transfer; the one whose hold ends soonest first."""
    rows = [o for o in sales.store(svc).orders(("invoiced",)) if not o.get("paid")]
    rows += [
        o
        for o in sales.store(svc).orders(("pending",))
        if not sales.booked(o) and o.get("pay") == "invoice" and o["total"]["gross"]
    ]
    return sorted(rows, key=lambda o: (o.get("hold_until") is None, o.get("hold_until") or ""))


def _change_form(csrf: str, o: dict[str, Any]) -> str:
    """Mark paid / cancel an open order (reason required, the admin's name recorded)."""
    return f"""<details><summary>Change</summary><form method="post" action="{PATH}/order" class="f">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{E(o["id"])}">
<label>Reason <input type="text" name="reason" required></label>
<div class="actions"><button class="btn" type="submit" name="do" value="paid">Mark paid</button>
<button class="btn ghost" type="submit" name="do" value="cancel">Cancel the order</button></div></form></details>"""


REISSUE_WHY = {  # what was wrong, as the admin picks it (the buyer's words: salesmail)
    "vat_twice": "VAT was charged twice",
    "mistake": "Another mistake",
}


def gifts_html(svc: Services, o: dict[str, Any]) -> str:
    """An order's other lines (passes to give away, gifts.py) and, once paid, their codes,
    used or not; a pass given away says from which order."""
    from . import gifts

    out = ""
    if o.get("gift_from"):
        out += f'<br><span class="hint">given by order {E(o["gift_from"])}</span>'
    if up := o.get("upgrade"):
        said = ", ".join(
            f"{E(x['ticket_title'])} {_money(x['credit'])}"
            + (f" (order {E(x['order'])})" if x["order"] else " (admitted by a host)")
            for x in up["from"]
        )
        out += f'<br><span class="hint">credited, before VAT: {said}</span>'
    if not o.get("extras"):
        return out
    for x in o.get("lines") or []:
        if not x.get("own"):
            out += f'<br><span class="hint">+ {int(x["count"])} × {E(x["name"])} to give away · {_money(x["total"]["gross"])}</span>'
    rows = gifts.console_rows(svc, o)
    if rows:
        used = sum(1 for r in rows if r.get("used_at"))
        items = "".join(
            f"<li><code>{E(r['code'])}</code> · {E(r.get('name') or r['ticket'])} · "
            + (
                f"used {E(str(r['used_at'])[:10])} (order {E(r.get('redeemed') or '')})"
                if r.get("used_at")
                else "unused"
            )
            + "</li>"
            for r in rows
        )
        out += f"<details><summary>Passes given: {used} of {len(rows)} used</summary><ul>{items}</ul></details>"
    return out


def documents_html(o: dict[str, Any]) -> str:
    """The belfry's own PDF invoices and credit notes of an order (invoicepdf.py), each a link
    to the document as it was issued."""
    from urllib.parse import quote

    from . import invoicepdf

    return "".join(
        f'<br><a href="{PATH}/document?number={quote(number, safe="")}" target="_blank" '
        f'rel="noopener">{"Credit note" if kind == "credit" else "Invoice"} {E(number)} (PDF)</a>'
        for kind, number in invoicepdf.numbers(o)
    )


def _when(iso: str | None) -> str:
    return E((iso or "")[:16].replace("T", " "))


def reissue_html(csrf: str, o: dict[str, Any]) -> tuple[str, str]:
    """An order's reissue (docs/sales.md §14): what shows under its invoice number, and its
    forms. Before: "Reissue invoice…" with what it will do. Under way (a step failed):
    Continue. After: old → credit note → new, "Send me an example", and "Send to the buyer"
    once an example of this order's mail was sent."""
    from . import salesodoo

    hidden = (
        f'<input type="hidden" name="csrf" value="{csrf}">'
        f'<input type="hidden" name="id" value="{E(o["id"])}">'
    )
    run, rec = o.get("reissue"), salesodoo.reissued(o)
    if run:
        credit = (run.get("credit") or {}).get("number")
        note = f"<br><span class=flags>Being reissued: {E(run['old']['number'])}" + (
            f" → credit note {E(credit)}" if credit else ""
        )
        note += " → the corrected invoice is not made yet</span>"
        act = f"""<form method="post" action="{PATH}/reissue">{hidden}
<button class="btn ghost" type="submit" name="do" value="run">Continue the reissue</button></form>"""
        return note, act
    if rec:
        note = (
            f"<br><span class=hint>replaces {E(rec['old_number'])} → credit note "
            f"{E(rec['credit_number'])} → {E(rec['new_number'])}"
        )
        if rec.get("example_sent"):
            note += f"<br>example sent {_when(rec['example_sent'])}"
        if rec.get("buyer_sent"):
            note += f"<br>sent to the buyer {_when(rec['buyer_sent'])}"
        elif rec.get("buyer_asked"):
            note += "<br>the buyer's mail is waiting to leave"
        note += "</span>"
        act = f"""<form method="post" action="{PATH}/reissue">{hidden}
<button class="btn ghost" type="submit" name="do" value="example">Send me an example</button></form>"""
        if not rec.get("buyer_asked"):
            ready = bool(rec.get("example_sent"))
            act += f"""<form method="post" action="{PATH}/reissue" onsubmit="return confirm('Mail the credit note and the corrected invoice to the buyer?')">{hidden}
<button class="btn ghost" type="submit" name="do" value="buyer"{"" if ready else " disabled"}>Send to the buyer</button></form>"""
            if not ready:
                act += '<p class="hint">Send yourself an example first.</p>'
        return note, act
    if not salesodoo.can_reissue(o):
        return "", ""
    number = (o.get("invoice") or {}).get("number") or ""
    why = "".join(_opt(k, v, "vat_twice") for k, v in REISSUE_WHY.items())
    act = f"""<details><summary>Reissue invoice…</summary><form method="post" action="{PATH}/reissue" class="f">{hidden}
<input type="hidden" name="number" value="{E(number)}">
<p class="hint">In Odoo: a credit note cancels invoice {E(number)} in full, and a new invoice is made and posted for this order as invoices are computed today. The order then shows the new invoice. No mail is sent yet: you send yourself an example first, then the buyer gets both documents. Refused when Odoo has a payment on the invoice.</p>
<label>What was wrong <select name="why">{why}</select></label>
<div class="actions"><button class="btn" type="submit" name="do" value="run">Make the credit note and the new invoice</button></div></form></details>"""
    return "", act


def waiting_html(svc: Services, csrf: str) -> str:
    rows = waiting_for_transfer(svc)
    if not rows:
        return ""
    cards = ""
    for o in rows:
        inv = o.get("invoice") or {}
        number = inv.get("number") or ""
        comm = inv.get("communication") or number
        hold = o.get("hold_until") or ""
        if sales.booked(o):
            ref = f"Invoice {E(number) if number else '(no number yet)'}" + (
                f" · communication <code>{E(comm)}</code>" if comm and comm != number else ""
            )
        elif own_number := (o.get("pdf_invoice") or {}).get("number"):
            # the belfry's own PDF invoice: the order's reference is the communication
            ref = (
                f"Invoice {E(own_number)} · communication "
                f"<code>{E(o.get('reference') or '')}</code>"
            )
        else:  # no Odoo: no invoice, the order's own reference is the communication
            ref = f"No invoice (no Odoo) · communication <code>{E(o.get('reference') or '')}</code>"
        what = o["product_name"] if o.get("ticket") else o["product"]
        cards += f"""<div class="card"><p><b>{E(o["name"])}</b> · {_money(o["total"]["gross"])} · {E(what)}{" <span class=test-mark>TEST</span>" if sales.env_of(o) == "test" else ""}</p>
{f'<p class="hint">{bl}</p>' if (bl := billing_line(o.get("billing"))) else ""}
<p class="hint">{ref}</p>
<p class="hint">Held until {E(hold[:16].replace("T", " ")) if hold else "—"} · {E(days_left(hold))}</p>
<form method="post" action="{PATH}/order" class="f">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{E(o["id"])}">
<label>Reason <input type="text" name="reason" required placeholder="seen on the bank statement of …"></label>
<div class="actions"><button class="btn" type="submit" name="do" value="paid">Mark paid</button></div></form></div>"""
    return f"""<div class="waiting"><h2 id="waiting">Waiting for a transfer</h2>
<p class="hint">Not paid yet: the hold that ends soonest first. {"Odoo's bank reconciliation marks invoiced ones paid by itself; mark one paid here when you saw the money." if sales.odoo_ready(svc) or sales.odoo_ready(svc, "test") else "Mark one paid here when you saw the money on the bank statement: nothing else does."}</p>
{cards}</div>"""


def product_form(csrf: str, p: dict[str, Any] | None) -> str:
    p = p or {}
    new = not p
    pid = (
        '<label>Id <input type="text" name="id" required pattern="[a-z0-9][a-z0-9-]*" '
        'placeholder="village-2027"></label>'
        if new
        else f'<input type="hidden" name="id" value="{E(p["id"])}">'
    )
    on = " checked" if p.get("on_sale", True) else ""
    qty = "" if p.get("quantity") is None else str(p.get("quantity"))
    return f"""<form method="post" action="{PATH}/product" class="f">
<input type="hidden" name="csrf" value="{csrf}">{pid}
<label>Name <input type="text" name="name" required value="{E(p.get("name", ""))}"></label>
<label>Description <textarea name="description">{E(p.get("description", ""))}</textarea></label>
<div class="two"><label>Pass tier <input type="text" name="tier" value="{E(p.get("tier", "member"))}"></label>
<label>Role (optional) <input type="text" name="role" value="{E(p.get("role") or "")}"></label></div>
<div class="two"><label>Pass from <input type="date" name="valid_from" value="{E(p.get("valid_from") or "")}"></label>
<label>Pass until <input type="date" name="valid_until" value="{E(p.get("valid_until") or "")}"></label></div>
<label>Prices <textarea name="prices" required placeholder="200 until 2026-12-31&#10;300">{E(_prices_text(p))}</textarea></label>
<p class="hint">One per line, in euros. A person pays this with VAT in it; an organisation pays it plus VAT.</p>
<div class="two"><label>VAT rate (%) <input type="text" inputmode="decimal" name="vat_rate" value="{E(str(p.get("vat_rate", 21)))}"></label>
<label>How many (empty: no limit) <input type="text" inputmode="numeric" name="quantity" value="{E(qty)}"></label></div>
<label style="display:flex;gap:8px;align-items:center"><input type="checkbox" name="on_sale" value="1"{on}> On sale</label>
<div class="actions"><button class="btn" type="submit">{"Add the product" if new else "Save"}</button></div></form>"""


def page_html(svc: Services, who: dict[str, Any], msg: str, err: str) -> str:
    csrf = E(who["csrf"])
    st = sales.settings(svc)
    s = sales.summary(svc)
    note = (f'<p class="ok">{E(msg)}</p>' if msg else "") + (
        f'<p class="bad">{E(err)}</p>' if err else ""
    )

    def chip(ok: bool, text: str) -> str:
        return f'<span class="chip{" ok" if ok else ""}">{E(text)}</span>'

    state = (
        '<div class="state">'
        + chip(s["can_sell"], "Can sell paid passes" if s["can_sell"] else "Free passes only")
        + chip(s["odoo"], "Odoo")
        + chip(s["bank"], "Bank")
        + chip(s["stripe"], "Stripe")
        + chip(s["mollie"], "Mollie")
        + "</div>"
        + '<p class="hint">The Odoo, Stripe and Mollie connections, for production and for testing, are on '
        '<a href="/plugins">Plugins</a>.</p>'
        + (
            '<p class="hint">Invoices are the belfry\'s own PDFs (<a href="/plugins/invoicing">'
            "Invoicing</a>): a bank transfer is marked paid here by hand, and a refund is made by "
            "hand and marked here, which cancels the invoice with a credit note.</p>"
            if sales.invoicing(svc) == "pdf"
            else ""
            if s["odoo"]
            else '<p class="hint">No Odoo connected: nothing is invoiced. A paid order gets '
            "Belfry's own receipt by mail (not an invoice), a bank transfer is marked paid here "
            "by hand, and a refund is made by hand and marked here.</p>"
        )
    )
    # ── bank
    bank = f"""<h2>Bank</h2><div class="card"><form method="post" action="{PATH}/bank" class="f">
<input type="hidden" name="csrf" value="{csrf}">
<label>Account holder <input type="text" name="holder" value="{E(st["bank_holder"])}"></label>
<label>IBAN <input type="text" name="iban" value="{E(salespay.iban_spaced(st["bank_iban"]))}"></label>
<label>BIC <input type="text" name="bic" value="{E(st["bank_bic"])}"></label>
<div class="actions"><button class="btn" type="submit">Save</button>{'<a href="/pay">See the pay page</a>' if s["bank"] else ""}</div></form></div>"""
    # ── the mails to buyers (salesmail.py)
    saved = sales._param(svc, sales.SETTINGS_PARAM)
    raw_cc = sales.mail_cc_of(saved.get("mail_cc")) if isinstance(saved, dict) else ""
    env_cc = "" if raw_cc else st["mail_cc"]  # SALES_MAIL_CC, shown as the fallback
    mails = f"""<h2 id="mails">Mails to buyers</h2><div class="card"><form method="post" action="{PATH}/mails" class="f">
<input type="hidden" name="csrf" value="{csrf}">
<label>Closing line <input type="text" name="mail_closing" maxlength="200" value="{E(st["mail_closing"])}"></label>
<p class="hint">One line of your own under a corrected invoice's mail. Empty: none.</p>
<label>Copy to (Cc) <input type="email" name="mail_cc" value="{E(raw_cc)}" placeholder="{E(env_cc or "an address that gets a copy")}"></label>
<p class="hint">{"With the belfry's own PDF invoices, only the invoices and credit notes are copied to this address, exactly as the buyer gets them" if sales.invoicing(svc) == "pdf" else "Every mail to a buyer (receipts, invoices, corrected invoices, reminders, passes to give away, answers to their requests) is copied to this address"}. Empty: no copy{" (the server's own setting is used: " + E(env_cc) + ")" if env_cc else ""}.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form></div>"""
    # ── products
    prods = ""
    for p in sales.products(svc):
        pub = sales.public_product(svc, p)
        price = _money(sales.cents(pub["price"]["amount"])) if pub else "no price now"
        left = sales.left(svc, p)
        sold = sales.taken(svc, p["id"])
        tests = sales.taken_by_tests(svc, p["id"])
        status = "on sale" if p.get("on_sale") else "off sale"
        prods += f"""<details><summary>{E(p["name"])} · {E(price)} · {sold} taken{f", {left} left" if left is not None else ""}{f" · {tests} test" if tests else ""} · {status}</summary>
{product_form(csrf, p)}
<form method="post" action="{PATH}/product/delete" onsubmit="return confirm('Delete this product?')"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="id" value="{E(p["id"])}"><p><button class="btn ghost" type="submit">Delete</button></p></form></details>"""
    products = f"""<h2>Products</h2>{prods or '<p class="hint">No products yet.</p>'}
<details><summary>Add a product</summary>{product_form(csrf, None)}</details>"""
    # ── event tickets (ticketsales.py)
    from . import ticketsales

    if not st["tickets"]:
        can = ""
    elif ticketsales.can_sell(svc):
        can = '<p class="ok">Tickets with a price in ' + E(st["currency"]) + " can be bought.</p>"
    else:
        can = (
            f'<p class="bad">Not yet. {E(ticketsales.missing(svc))} '
            '(<a href="/plugins">Plugins</a>)</p>'
        )
    tickets = f"""<h2 id="tickets">Event tickets</h2><div class="card">
<form method="post" action="{PATH}/tickets" class="f"><input type="hidden" name="csrf" value="{csrf}">
<label><input type="checkbox" name="tickets" value="1"{" checked" if st["tickets"] else ""}> Sell event tickets through the checkout</label>
<p class="hint">An event's ticket with a price in {E(st["currency"])} is then paid by card or by transfer, like a pass; once paid, the buyer is admitted to the event. Off: the hosts settle the price themselves. Testers can try it while it is off.</p>{can}
<label>Where people buy tickets <input type="text" name="checkout_url" value="{E(st["checkout_url"])}" placeholder="https://{E(svc.settings.nip05_domain)}/tickets?event={{link}}&amp;ticket={{id}}"></label>
<p class="hint">The page of your website that runs the checkout. The public event page links each ticket that can be bought to it, with {{link}} = the event's address and {{id}} = the ticket's id. Empty: no links. A pass given away is sent there with {{invite}} = its code (added as invite=… when the address has no {{invite}}).</p>
<label>Day tickets <input type="text" name="day_tickets" value="{E(" ".join(st["day_tickets"]))}" placeholder="the ids of the day tickets, separated by spaces"></label>
<p class="hint">A pass given away "for any day" becomes one of these tickets, picked by whoever uses it. They must all have the same price. Empty: no passes for any day.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form></div>"""
    # ── codes
    popts = _opt("", "any product", "") + "".join(
        _opt(p["id"], p["name"], "") for p in sales.products(svc)
    )
    crow = ""
    # an event's codes are its hosts' (evcodes.py): never listed here
    for c in [c for c in sales.store(svc).codes() if not c.get("event")][:200]:
        r = sales.code_row(c)
        users = len(c["used"])
        act = (
            "revoked"
            if r["revoked"]
            else f"""<form method="post" action="{PATH}/code/revoke"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="code" value="{E(r["code"])}"><button class="btn ghost" type="submit">Revoke</button></form>"""
        )
        crow += (
            f"<tr><td><code>{E(r['code'])}</code></td><td>{r['percent']}% off</td>"
            f"<td>{E(c.get('ticket_name') or r['product'] or 'any product')}</td><td>used {users} of {r['uses']}</td>"
            f"<td>{'until ' + E(r['expires']) if r['expires'] else ''}</td><td>{E(r['note'])}</td><td>{act}</td></tr>"
        )
    codes = f"""<h2>Codes</h2><details><summary>Make codes</summary>
<form method="post" action="{PATH}/codes" class="f"><input type="hidden" name="csrf" value="{csrf}">
<div class="two"><label>Percent off <input type="text" inputmode="numeric" name="percent" value="100"></label>
<label>For <select name="product">{popts}</select></label></div>
<div class="two"><label>Uses each <input type="text" inputmode="numeric" name="uses" value="1"></label>
<label>How many codes <input type="text" inputmode="numeric" name="count" value="1"></label></div>
<div class="two"><label>Expires (optional) <input type="date" name="expires"></label>
<label>Note <input type="text" name="note" placeholder="who it's for"></label></div>
<div class="actions"><button class="btn" type="submit">Make</button></div></form></details>
{f'<table class="list"><tr><th>Code</th><th>Off</th><th>For</th><th>Used</th><th>Expires</th><th>Note</th><th></th></tr>{crow}</table>' if crow else '<p class="hint">No codes yet.</p>'}"""
    # ── offers
    orow = ""
    states: dict[str, str] | None = None  # open / closed per thread, read once when needed
    for f in sales.store(svc).offers()[:100]:
        plain = sales.plain_offer(f)
        if plain and f["state"] == "open":
            # a plain request (an enquiry, sponsoring, a talk, a workshop, a meetup): open or closed
            if states is None:
                from . import webthreads

                try:
                    states = webthreads._states(svc, f["channel"])
                except Exception:  # noqa: BLE001 — the relay: shown as open
                    states = {}
            closed = states.get(f.get("card") or "", "open") == "closed"
            act = f"""<form method="post" action="{PATH}/request" class="f"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="id" value="{E(f["id"])}"><input type="hidden" name="do" value="{"reopen" if closed else "close"}">
<p>{"closed" if closed else "open"}</p><div class="actions"><button class="btn" type="submit">{"Reopen" if closed else "Close"}</button></div></form>"""
        elif f["state"] == "open":
            steps = (0, 50, 60, 70, 75, 80, 90, 100)
            if stays.is_stay(f):  # the rule's own amount first among the answers
                steps = tuple(sorted({*steps, 20, 40, int(f["percent"])}))
            choices = "".join(
                _opt(v, "no" if v == 0 else f"{v}% off", f["percent"]) for v in steps
            )
            act = f"""<form method="post" action="{PATH}/offer" class="f"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="id" value="{E(f["id"])}"><label>Answer <select name="percent">{choices}</select></label>
<label>Note (optional; public in the thread) <input type="text" name="note"></label><div class="actions"><button class="btn" type="submit">Send the answer</button></div></form>"""
        elif f["state"] == "confirm":
            act = '<p class="hint">Waiting for them to confirm their address: not public yet.</p>'
        else:
            act = (
                f"<p>{E(f['state'])}"
                + (f", {f.get('decided_percent')}% off" if f.get("decided_percent") else "")
                + (
                    ' · <span class="hint">edited after approval</span>'
                    if f["state"] == "accepted" and sales.edited_after_decision(f)
                    else ""
                )
                + "</p>"
            )
        chat = sales.offer_chat_link(svc, f)
        link = f' · <a href="{E(chat)}">the thread in the chat</a>' if chat else ""
        if plain:
            asks = sales.TYPE_NAMES[sales.offer_type(f)]
        elif stays.is_stay(f):
            # the admins see the zip (never public), and what an approval grants
            r = stays.reward_view(svc, f)
            asks = sales.offer_what(f) + (
                f" · zip {f['place']['zip']}" if f["place"].get("zip") else ""
            )
            asks += f" · {'gets' if f['state'] == 'accepted' else 'an approval gives'} " + (
                stays.reward_words(r) if r else "nothing (no reward rule is set)"
            )
            house = f.get("house") or {}
            if f["state"] == "accepted" and not house.get("done"):
                asks += " · their membership and their house's group are still being made"
        else:
            asks = f"{sales.offer_what(f)} · asks {f['percent']}% off"
        more = "".join(
            f" · {E(x)}"
            for x in (
                "sponsored" if not plain and sales.offer_kind(f) == "sponsored" else "",
                f.get("label") or "",
                ", ".join(f.get("days") or []),
            )
            if x
        )
        orow += f"""<div class="card"><p><b>{E(f["name"])}</b> · <span class="hint">{E(f["email"])} · {E(asks)}{more} · {E(f["created"][:10])}</span>{link}</p>
{f"<p><b>{E(f['title'])}</b></p>" if f.get("own_title") else ""}<p>{E(f["offer"])}</p>{act}</div>"""
    chans = sales.public_channels(svc)
    current = st.get("requests_channel") or ""
    if chans:
        pick = _select(
            "channel",
            [{"id": c["channel"], "label": f"{c['name']} (/{c['slug']})"} for c in chans],
            lambda r: r["label"],
            current,
            "— none: no offers in kind —",
        )
        chooser = f"""<form method="post" action="{PATH}/requests" class="f"><input type="hidden" name="csrf" value="{csrf}">
<label>Requests channel {pick}</label>
<p class="hint">Offers in kind are public there, like issues: the request and the person's name; their e-mail address is never shown on the public page. Members answer in the thread; only admins decide.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form>"""
    else:
        chooser = (
            '<p class="hint">To take offers in kind, make a channel named <b>requests</b>, turn on '
            "its web page with the slug <b>requests</b> and make it public (the channel's settings "
            "in the chat). It then shows here.</p>"
        )
    rule = st.get("stay_reward")
    stay_form = f"""<details id="stays"{" open" if rule else ""}><summary>A place to stay: what it is worth</summary>
<form method="post" action="{PATH}/stays" class="f"><input type="hidden" name="csrf" value="{csrf}">
<label>Reward rule (JSON) <textarea name="stay_reward" rows="4" spellcheck="false" placeholder='{{"full_from": 4, "full": {{"percent": 100, "ticket": "…"}}, "night": {{"percent": 40, "tickets": ["…"]}}}}'>{E(json.dumps(rule) if rule else "")}</textarea></label>
<p class="hint">Someone who offers a place to stay hosts nights × people "person-nights". From <code>full_from</code> of them: the <code>full</code> grant, once (a ticket's id, or <code>"product"</code> for a pass). Fewer: <code>night.percent</code> off any of <code>night.tickets</code>, once per person-night. Ticket ids are the ones of the events' tickets. Approved, the host becomes a member and the steward of a private group named after their place. Empty: no offers of a place to stay.</p>
<div class="actions"><button class="btn" type="submit">Save</button></div></form></details>"""
    offers = (
        f'<h2 id="offers">Offers in kind</h2>{chooser}{stay_form}'
        f"{orow or '<p class=hint>No offers yet.</p>'}"
    )
    # ── orders
    rrow = trow = ""
    for o in sales.store(svc).orders(limit=300):
        test = sales.env_of(o) == "test"
        flags = ", ".join(FLAGS.get(x, x) for x in o.get("flags") or [])
        inv = (o.get("invoice") or {}).get("number") or ""
        act = ""
        if o["state"] in ("pending", "invoiced"):
            act = _change_form(csrf, o)
        elif o["state"] in ("cancelled", "expired") and o["total"]["gross"] > 0:
            # a transfer made in time but seen after the hold ended (or a cancel by mistake)
            act = f"""<details><summary>Change</summary><form method="post" action="{PATH}/order" class="f">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{E(o["id"])}">
<label>Reason <input type="text" name="reason" required></label>
<p class="hint">{"The pass opens; a new invoice is made if the first was credited." if sales.booked(o) else "They paid: the pass opens (or they are admitted to the event)."}</p>
<div class="actions"><button class="btn" type="submit" name="do" value="reopen">Reopen and mark paid</button></div></form></details>"""
        if o.get("flags") or o.get("step") == "stuck" or o.get("next_try_at"):
            act += f"""<form method="post" action="{PATH}/order"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="id" value="{E(o["id"])}"><button class="btn ghost" type="submit" name="do" value="retry">Try again</button></form>"""
        if (
            o["state"] == "active"
            and not sales.booked(o)
            and o["total"]["gross"] > 0
            and not o.get("closed")
        ):
            # no Odoo, so no credit note to read: an admin says when it was refunded
            act += f"""<details><summary>Refunded</summary><form method="post" action="{PATH}/order" class="f">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{E(o["id"])}">
<label>Reason <input type="text" name="reason" required placeholder="refunded in Stripe on …"></label>
<p class="hint">Belfry moves no money: refund it yourself (Stripe, or a transfer), then mark it here. {"Nobody is taken out of the event by this." if o.get("ticket") else "The pass closes."}</p>
<div class="actions"><button class="btn ghost" type="submit" name="do" value="refunded">Mark refunded</button></div></form></details>"""
        erase = ""
        if o.get("erase_after_event"):
            erase = "<br><span class=flags>Erase their data after the event (asked)</span>"
            if o["state"] == "active" and sales.erase_of(svc, o.get("partner_id")):
                act += f"""<details><summary>Clear the erase request</summary><form method="post" action="{PATH}/order" class="f">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="id" value="{E(o["id"])}">
<label>Reason <input type="text" name="reason" required placeholder="they asked to keep their account"></label>
<div class="actions"><button class="btn ghost" type="submit" name="do" value="keep_data">Clear</button></div></form></details>"""
        renote, react = reissue_html(csrf, o)
        act += react
        renote += documents_html(o)
        what = E(o["product_name"] if o.get("ticket") else o["product"]) + gifts_html(svc, o)
        if o.get("address_of"):  # address_of_removed: which contact that was
            was = svc.odoo.read_one("res.partner", int(o["address_of"]), ["name"]) or {}
            erase += f"<br><span class=hint>That was: {E(was.get('name') or 'Somebody')}</span>"
        row = (
            f"<tr><td>{E(o['created'][:10])}{'<br><span class=test-mark>TEST</span>' if test else ''}</td><td>{E(o['name'])}<br><span class='hint'>{E(o['email'])}</span>"
            f"{f'<br><span class=hint>{bl}</span>' if (bl := billing_line(o.get('billing'))) else ''}</td>"
            f"<td>{what}</td><td>{_money(o['total']['gross'])}</td><td>{'invoice ' + E(inv) if inv else E(o.get('reference') or '')}{renote}</td>"
            f"<td>{E(o['state'])}{f'<br><span class=flags>{E(flags)}</span>' if flags else ''}{erase}</td><td>{act}</td></tr>"
        )
        if test:
            trow += row
        else:
            rrow += row
    head = "<tr><th>Date</th><th>Who</th><th>Product</th><th>Total</th><th>Invoice / reference</th><th>State</th><th></th></tr>"
    orders = f"""{waiting_html(svc, csrf)}<h2>Orders</h2>{f'<table class="list">{head}{rrow}</table>' if rrow else '<p class="hint">No orders yet.</p>'}"""
    if trow:
        orders += f"""<h2 id="test-orders">Test orders</h2>
<p class="hint">Orders of testers: through Stripe's test mode and the test Odoo, no real money. They take no places and count in no totals.</p>
<table class="list test">{head}{trow}</table>"""
    body = f"""{STYLE}<div class="sales"><h1>Sales</h1>
<p class="muted">Passes and event tickets people buy: free with a code, or paid by card or bank transfer{" against an invoice in your Odoo" if s["odoo"] else ""}.</p>
{note}{state}{products}{tickets}{codes}{offers}{orders}{bank}{mails}</div>"""
    return console.frame("Sales", PATH, who, body)


def register(app: FastAPI) -> None:
    def svc(request: Request) -> Services:
        return request.app.state.services

    async def who(request: Request) -> dict[str, Any] | None:
        s = svc(request)
        sess = console.read_session(s, request.cookies.get(console.COOKIE))
        return await run_in_threadpool(console.viewer, s, sess) if sess else None

    async def admin_form(request: Request) -> tuple[dict[str, Any] | None, Any]:
        form = await request.form()
        me = await who(request)
        ok = (
            me is not None
            and me["admin"]
            and pysecrets.compare_digest(str(form.get("csrf") or ""), me["csrf"] or "x")
        )
        return (me if ok else None), form

    def back(request: Request, msg: str = "", err: str = "", at: str = "") -> RedirectResponse:
        return flash.redirect(
            svc(request), PATH + (f"#{at}" if at else ""), MSG.get(msg, ""), MSG.get(err, err)
        )

    @app.get("/console/sales", response_class=HTMLResponse)
    async def page(request: Request):
        s = svc(request)
        me = await who(request)
        if me is None:
            return RedirectResponse("/login?to=/sales", status_code=303)
        if not me["admin"]:
            body = "<h1>Sales</h1><p>Only the belfry's admins see this page.</p>"
            return HTMLResponse(console.frame("Sales", PATH, me, body), status_code=403)
        if not sales.own(s):
            body = (
                "<h1>Sales</h1><p>This belfry keeps its register in Odoo: it sells through "
                "Odoo, not here.</p>"
            )
            return HTMLResponse(console.frame("Sales", PATH, me, body))
        msg, err = flash.peek(request, s)
        html_ = await run_in_threadpool(page_html, s, me, msg, err)
        return flash.clear(HTMLResponse(html_, headers={"Cache-Control": "no-store"}), request)

    @app.get("/console/sales/document")
    async def document(request: Request, number: str = ""):
        """One of the belfry's own invoices or credit notes, as it was issued (admins)."""
        from fastapi.responses import Response

        from . import invoicepdf

        s = svc(request)
        me = await who(request)
        if me is None:
            return RedirectResponse("/login?to=/sales", status_code=303)
        row = None
        if me["admin"] and sales.own(s) and len(number) <= 40:
            row = await run_in_threadpool(sales.store(s).document, number)
        if row is None:
            body = "<h1>Sales</h1><p>Not found.</p>"
            return HTMLResponse(console.frame("Sales", PATH, me, body), status_code=404)
        name = invoicepdf.filename(row["number"], row["kind"])
        return Response(
            row["pdf"], media_type="application/pdf", headers=salespay.pdf_headers(name)
        )

    def admin_only(fn):
        async def run(request: Request):
            me, form = await admin_form(request)
            if me is None:
                return back(request, err="expired")
            return await fn(request, me, form)

        run.__name__ = fn.__name__
        return run

    @app.post("/console/sales/bank")
    @admin_only
    async def bank(request: Request, me: dict[str, Any], form: Any):
        holder = " ".join(str(form.get("holder") or "").split())[:70]
        iban = salespay.clean_iban(str(form.get("iban") or ""))
        bic = str(form.get("bic") or "").strip().upper()
        if not holder or not salespay.iban_ok(iban) or (bic and not salespay.bic_ok(bic)):
            return back(request, err="bank_bad")
        await run_in_threadpool(
            sales.save_settings,
            svc(request),
            {"bank_holder": holder, "bank_iban": iban, "bank_bic": bic},
        )
        return back(request, msg="bank")

    @app.post("/console/sales/tickets")
    @admin_only
    async def tickets(request: Request, me: dict[str, Any], form: Any):
        from . import ticketsales

        s = svc(request)
        try:
            url = ticketsales.clean_checkout_url(s, form.get("checkout_url"))
        except ValueError:
            return back(request, err="checkout_url_bad", at="tickets")
        on = form.get("tickets") == "1"
        days = sales.day_tickets_of(str(form.get("day_tickets") or ""))
        await run_in_threadpool(
            sales.save_settings, s, {"tickets": on, "checkout_url": url, "day_tickets": days}
        )
        log.info(
            "sales: %s turned ticket sales %s", me["name"] or "an admin", "on" if on else "off"
        )
        return back(request, msg="tickets", at="tickets")

    @app.post("/console/sales/mails")
    @admin_only
    async def mails(request: Request, me: dict[str, Any], form: Any):
        raw = str(form.get("mail_cc") or "").strip()
        cc = sales.mail_cc_of(raw)
        if raw and not cc:
            return back(request, err="mail_cc_bad", at="mails")
        closing = " ".join(str(form.get("mail_closing") or "").split())[:200]
        await run_in_threadpool(
            sales.save_settings, svc(request), {"mail_cc": cc, "mail_closing": closing}
        )
        log.info("sales: %s saved the mails to buyers", me["name"] or "an admin")
        return back(request, msg="mails", at="mails")

    @app.post("/console/sales/product")
    @admin_only
    async def product(request: Request, me: dict[str, Any], form: Any):
        try:
            data = {
                "id": form.get("id"),
                "name": form.get("name"),
                "description": form.get("description"),
                "tier": form.get("tier"),
                "role": form.get("role"),
                "valid_from": form.get("valid_from"),
                "valid_until": form.get("valid_until"),
                "prices": parse_prices(str(form.get("prices") or "")),
                "vat_rate": form.get("vat_rate") or 21,
                "quantity": form.get("quantity"),
                "on_sale": form.get("on_sale") == "1",
            }
            await run_in_threadpool(sales.save_product, svc(request), data)
        except ValueError as exc:
            # the message is one of clean_product's fixed sentences
            return back(request, err=str(exc))
        return back(request, msg="product")

    @app.post("/console/sales/product/delete")
    @admin_only
    async def product_delete(request: Request, me: dict[str, Any], form: Any):
        try:
            await run_in_threadpool(sales.delete_product, svc(request), str(form.get("id") or ""))
        except ValueError as exc:
            return back(request, err=str(exc))
        return back(request, msg="product_gone")

    @app.post("/console/sales/codes")
    @admin_only
    async def codes(request: Request, me: dict[str, Any], form: Any):
        from .holder_invites import ApiError

        try:
            await run_in_threadpool(
                sales.make_codes,
                svc(request),
                form.get("percent"),
                str(form.get("product") or "") or None,
                form.get("uses") or 1,
                form.get("count") or 1,
                str(form.get("expires") or "") or None,
                str(form.get("note") or ""),
                me["name"] or "an admin",
            )
        except ApiError as exc:
            return back(request, err=exc.message)
        return back(request, msg="codes")

    @app.post("/console/sales/code/revoke")
    @admin_only
    async def code_revoke(request: Request, me: dict[str, Any], form: Any):
        await run_in_threadpool(sales.revoke_code, svc(request), str(form.get("code") or ""))
        return back(request, msg="revoked")

    @app.post("/console/sales/requests")
    @admin_only
    async def requests_channel(request: Request, me: dict[str, Any], form: Any):
        s = svc(request)
        channel = str(form.get("channel") or "")
        ok = {c["channel"] for c in await run_in_threadpool(sales.public_channels, s)}
        if channel and channel not in ok:
            return back(request, err="expired")
        await run_in_threadpool(sales.save_settings, s, {"requests_channel": channel})
        return back(request, msg="picks", at="offers")

    @app.post("/console/sales/stays")
    @admin_only
    async def stay_reward(request: Request, me: dict[str, Any], form: Any):
        s = svc(request)
        try:
            rule = await run_in_threadpool(
                stays.clean_reward, s, str(form.get("stay_reward") or "")
            )
        except stays.RewardError as exc:
            return back(request, err=str(exc.args[0]), at="stays")
        await run_in_threadpool(sales.save_settings, s, {"stay_reward": rule})
        log.info(
            "sales: %s %s the reward for a place to stay",
            me["name"] or "an admin",
            "set" if rule else "removed",
        )
        return back(request, msg="stay_reward" if rule else "stay_reward_off", at="stays")

    @app.post("/console/sales/offer")
    @admin_only
    async def offer(request: Request, me: dict[str, Any], form: Any):
        from .holder_invites import ApiError

        try:
            await run_in_threadpool(
                sales.decide_offer,
                svc(request),
                str(form.get("id") or ""),
                form.get("percent"),
                str(form.get("note") or ""),
                me["name"] or "an admin",
            )
        except ApiError as exc:
            return back(request, err=exc.message, at="offers")
        return back(request, msg="decided", at="offers")

    @app.post("/console/sales/request")
    @admin_only
    async def request_close(request: Request, me: dict[str, Any], form: Any):
        """Close or reopen a plain request (docs/requests.md): the label on its thread, by the
        belfry for this admin."""
        from . import sitesessions
        from .holder_invites import ApiError

        s = svc(request)
        fid, do = str(form.get("id") or ""), str(form.get("do") or "")
        f = sales.store(s).offer(fid) if sales.OFFER_RE.match(fid) else None
        if f is None or not sales.plain_offer(f) or not f.get("card") or do not in CLOSES:
            return back(request, err="request_unknown", at="offers")

        def run() -> bool:
            acct = sitesessions.account(s, me["partner"]) if sitesessions.own(s) else None
            by = acct["pubkey"] if acct else ""
            return sales.close_request(s, f["channel"], f["card"], do == "close", by)

        try:
            changed = await run_in_threadpool(run)
        except ApiError as exc:
            return back(request, err=exc.message, at="offers")
        return back(request, msg=CLOSES[do] if changed else "request_same", at="offers")

    @app.post("/console/sales/reissue")
    @admin_only
    async def reissue(request: Request, me: dict[str, Any], form: Any):
        """Reissue an order's invoice (docs/sales.md §14): ``run`` makes the credit note and
        the new invoice in Odoo and mails nobody; ``example`` mails the signed-in admin's own
        address; ``buyer`` mails the buyer, once an example was sent."""
        from . import salesmail, salesodoo

        s = svc(request)
        oid, do = str(form.get("id") or ""), str(form.get("do") or "")
        o = sales.store(s).order(oid) if sales.ORDER_RE.match(oid) else None
        if o is None or do not in ("run", "example", "buyer"):
            return back(request, err="expired")
        by = me["name"] or "an admin"
        if o.get("invoicing") == "pdf":
            # the belfry's own PDF invoices are not reissued (docs/sales.md §19)
            return back(request, err="reissue_own")
        try:
            if do == "run":
                await run_in_threadpool(
                    lambda: salesodoo.reissue(
                        s,
                        o,
                        by=by,
                        why=str(form.get("why") or "vat_twice"),
                        expect=str(form.get("number") or "") or None,
                    )
                )
            else:
                notify = "buyer" if do == "buyer" else f"admin:{me['email']}"
                await run_in_threadpool(salesmail.reissue_notify, s, oid, notify, by)
        except sales.Refused as exc:
            code = "reissue_" + str(getattr(exc, "code", "refused"))
            log.warning("sales: order %s: reissue (%s) refused: %s", oid, do, code)
            return back(request, err=code if code in MSG else "reissue_refused")
        except Exception as exc:  # noqa: BLE001 — Odoo did not answer: run again later
            log.warning("sales: order %s: reissue waits: %s", oid, type(exc).__name__)
            return back(request, err="reissue_wait")
        log.info("sales: order %s: reissue (%s) by an admin", oid, do)
        return back(request, msg={"run": "reissued"}.get(do, f"reissue_{do}"))

    @app.post("/console/sales/order")
    @admin_only
    async def order(request: Request, me: dict[str, Any], form: Any):
        s = svc(request)
        oid = str(form.get("id") or "")
        reason = " ".join(str(form.get("reason") or "").split())[:200]
        o = sales.store(s).order(oid) if sales.ORDER_RE.match(oid) else None
        if o is not None and form.get("do") == "retry":
            try:
                await run_in_threadpool(sales.try_again, s, oid)
            except Exception:  # noqa: BLE001 — the order says what is still wrong
                log.exception("sales: order %s: try again failed", oid)
            log.info("sales: order %s tried again by an admin", oid)
            return back(request, msg="retried")
        if not reason:
            return back(request, err="reason")
        by = me["name"] or "an admin"
        if o is not None and form.get("do") == "keep_data":
            if not o.get("partner_id"):
                return back(request, err="not_open")
            await run_in_threadpool(sales.clear_erase, s, o["partner_id"], by, reason)
            return back(request, msg="erase_cleared")
        if o is not None and form.get("do") == "refunded":
            if sales.booked(o) or o["state"] != "active":
                return back(request, err="not_open")
            await run_in_threadpool(sales.mark_refunded, s, oid, reason, by)
            log.info("sales: order %s marked refunded by an admin", oid)
            return back(request, msg="refunded")
        if o is not None and form.get("do") == "reopen" and o["state"] in ("cancelled", "expired"):
            try:
                await run_in_threadpool(sales.reopen_paid, s, oid, reason, by)
            except Exception:  # noqa: BLE001 — Odoo didn't say whether the invoice stands
                log.warning("sales: order %s: reopening waits for Odoo", oid)
                return back(request, err="odoo_wait")
            log.info("sales: order %s reopened and marked paid by hand", oid)
            return back(request, msg="reopened")
        if o is None or o["state"] not in ("pending", "invoiced"):
            return back(request, err="not_open")
        if form.get("do") == "paid":
            await run_in_threadpool(sales.mark_paid, s, oid, "hand", reason, by)
            log.info("sales: order %s marked paid by hand", oid)
            return back(request, msg="paid")
        await run_in_threadpool(sales.cancel, s, oid, reason, by)
        log.info("sales: order %s cancelled by an admin", oid)
        return back(request, msg="cancelled")


__all__ = ["register", "page_html", "parse_prices"]
