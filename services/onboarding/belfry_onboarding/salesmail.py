"""The mails of selling passes (sales.py), through an outbox: a mail is queued once per (kind,
reference), written from the order as it is when it leaves, and marked sent only when the mail
provider took it. The tick retries what failed (MAIL_TRIES at most). At most
MAILS_PER_ADDRESS_DAY sales mails a day go to one address; the others wait (MAIL_DAYS at most).

To an address that is not proven yet only these go: the receipt (with its confirmation link),
the order's confirmation (a free order), the invoice and its reminder, a corrected invoice
(only when an admin sends it), an offer's answer.
A confirmation link is only ever mailed to the address it confirms.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from .core import Services

log = logging.getLogger(__name__)

Mail = tuple[str, list[str], tuple[str, str] | None, list[tuple[str, bytes, str]]]


def _money(c: int) -> str:
    return f"€{c / 100:,.2f}"


def _first(name: str) -> str:
    return (name or "").split(" ")[0] or "there"


def _mailer(svc: Services) -> Any:
    from .mailer import Mailer

    return getattr(svc.odoo, "mailer", None) or Mailer(svc.settings)


def confirm_url(svc: Services, oid: str, partner_id: int, address: str, kind: str) -> str:
    from . import console, sales

    token = sales.store(svc).confirm_token(oid, partner_id, address, kind)
    return f"{console.console_url(svc.settings)}/sales/confirm/{token}"


def not_me_line(svc: Services, o: dict[str, Any], address: str) -> str:
    """For every mail about an unpaid order: a link that cancels that order, for the owner of
    an address someone else typed."""
    url = confirm_url(svc, o["id"], 0, address, "cancel")
    return f"If you didn't order this, cancel it here: {url}"


CANCEL_KINDS = (
    "invoice",
    "own_invoice",
    "transfer",
    "reminder",
    "order_confirm",
)  # the mails with the cancel link


def _cancel_mailed(svc: Services, m: dict[str, Any]) -> None:
    """The address got a mail with this order's cancel link: from now on the order counts
    toward that address's limit (its owner can cancel it)."""
    from . import sales

    st = sales.store(svc)
    o = st.order(m["ref"].split(":")[0])
    if o and o["email"].strip().lower() == m["address"] and not o.get("cancel_mailed"):
        st.update(o["id"], cancel_mailed=True)


def queue(svc: Services, kind: str, ref: str, address: str) -> None:
    """Queue a mail (once per kind and reference) and try to send it now."""
    from . import sales

    st = sales.store(svc)
    if not address or not st.queue_mail(kind, ref, address):
        return
    for m in st.due_mails():
        if m["kind"] == kind and m["ref"] == ref:
            _deliver(svc, m)


def deliver_due(svc: Services) -> int:
    """The tick: mails that could not leave yet."""
    from . import sales

    n = 0
    for m in sales.store(svc).due_mails():
        n += 1 if _deliver(svc, m) else 0
    return n


def _deliver(svc: Services, m: dict[str, Any]) -> bool:
    """Send one mail, claimed first (the tick and a request never both send it). Kept due and
    tried again: over the address's daily limit (hourly), with no mail provider (hourly, until
    one is set), after a failure (each tick, then hourly after MAIL_TRIES); given up after
    MAIL_DAYS."""
    from . import sales

    st = sales.store(svc)
    if not st.claim_mail(m["id"]):
        return False
    now = time.time()
    old = now - m["created"] > sales.MAIL_DAYS * 86400
    hourly = int(now) + 3600
    if st.sent_to(m["address"]) >= sales.MAILS_PER_ADDRESS_DAY:
        if old:
            st.mail_done(m["id"], "limited", tried=False)
            log.warning("sales: a %s mail gave up: too many mails to its address", m["kind"])
        else:
            st.mail_done(m["id"], "due", tried=False, next_at=hourly)
        return False
    try:
        built = BUILD[m["kind"]](svc, m["ref"], m["address"])
    except NotYet:  # the invoice's PDF is not there yet: a try, no trace
        built = False
    except Exception:  # noqa: BLE001 — counted as a try
        log.exception("sales: the %s mail could not be written", m["kind"])
        built = False
    if built is None:  # nothing to say any more (the order moved on)
        st.mail_done(m["id"], "dropped", tried=False)
        return False
    if built:
        built = _mark_test(svc, m, built)
    mailer = _mailer(svc)
    if built and not getattr(mailer.s, "smtp_host", ""):
        # no mail provider yet: kept, tried again hourly until one is set
        subject, lines, button, files = built
        mailer.send(
            m["address"], subject, lines, button=button, attachments=files, cc=cc_of(svc, m)
        )
        st.mail_done(
            m["id"], "no_provider" if old else "due", tried=False, next_at=None if old else hourly
        )
        return False
    ok = False
    if built:
        subject, lines, button, files = built
        ok = mailer.send(
            m["address"], subject, lines, button=button, attachments=files, cc=cc_of(svc, m)
        )
    if ok:
        st.mail_done(m["id"], "sent")
        if m["kind"] in CANCEL_KINDS:
            _cancel_mailed(svc, m)
        if m["kind"] == "invoice_reissued":
            _reissue_mailed(svc, m)
        return True
    if old:
        st.mail_done(m["id"], "failed")
        log.warning("sales: a %s mail gave up after %s days", m["kind"], sales.MAIL_DAYS)
    elif m["tries"] + 1 >= sales.MAIL_TRIES:
        st.mail_done(m["id"], "due", next_at=hourly)
    else:
        st.mail_done(m["id"], "due")
    return False


def cc_of(svc: Services, m: dict[str, Any]) -> str | None:
    """The sales setting ``mail_cc``, copied on every mail of this outbox to a buyer (all of
    BUILD's kinds, a test order's too). Never on the example of a corrected invoice (it goes to
    an admin only, ``<order>:<round>:x<n>``), nor to the copy's own address."""
    from . import invoicepdf, sales

    if m["kind"] == "invoice_reissued" and len(str(m["ref"]).split(":")) > 2:
        return None
    if m["kind"] not in invoicepdf.MAIL_KINDS:
        # the belfry's own PDF invoices (SRV-98): the copy gets the invoices only, exactly as
        # the buyer gets them. An order of that kind, or (a mail that is no order's) a belfry
        # that invoices that way now
        oid = str(m["ref"]).split(":")[0]
        o = _order(svc, oid) if sales.ORDER_RE.match(oid) else None
        if invoicepdf.own(o) if o is not None else sales.invoicing(svc) == "pdf":
            return None
    cc = sales.settings(svc).get("mail_cc") or ""
    return cc if cc and cc != str(m["address"]).strip().lower() else None


TEST_LINE = (
    "TEST ORDER: made through the test environment (the card provider's test mode). "
    "No real money."
)


def _mark_test(svc: Services, m: dict[str, Any], built: Mail) -> Mail:
    """A test order's mails say so, in their subject and first line (fixed text)."""
    from . import sales

    if m["kind"] not in (
        "receipt",
        "order_confirm",
        "invoice",
        "invoice_pdf",
        "invoice_reissued",
        "own_invoice",
        "own_credit",
        "transfer",
        "reminder",
    ):
        return built
    o = _order(svc, str(m["ref"]).split(":", 1)[0])
    if sales.env_of(o) != "test":
        return built
    subject, lines, button, files = built
    return f"[TEST] {subject}", [TEST_LINE, *lines], button, files


# ── what each mail says ─────────────────────────────────────────────────────────────────────
def _order(svc: Services, oid: str) -> dict[str, Any] | None:
    from . import sales

    return sales.store(svc).order(oid.split(":")[0])


def _receipt(svc: Services, oid: str, address: str) -> Mail | None:
    from . import sales

    o = _order(svc, oid)
    if o is None or o["state"] != "active":
        return None
    name = _mailer(svc).name
    lines = [f"Hello {_first(o['name'])},", f"Your {o['product_name']} for {name} is ready."]
    if sales.gifts_only(o):  # passes to give away only (gifts.py): nothing for the buyer
        lines[1] = f"Your passes to give away for {name} are ready."
    pinv = (o.get("pdf_invoice") or {}) if o.get("invoicing") == "pdf" else {}
    if o["total"]["gross"]:
        inv = (o.get("invoice") or {}).get("number") or pinv.get("number")
        lines.append(
            f"Paid: {_money(o['total']['gross'])}" + (f" (invoice {inv})." if inv else ".")
        )
    elif (o.get("upgrade") or {}).get("credit"):
        lines.append("Nothing to pay: what you paid already covers it.")
    elif o.get("upgrade") and not o.get("discount"):
        lines.append("Nothing to pay: your approved request covered it.")
    elif o.get("discount"):
        lines.append("Nothing to pay: your code covered it.")
    if sales.booked(o) or not o["total"]["gross"] or pinv.get("number"):
        lines += discount_lines(o)  # without Odoo, the receipt's own lines say it
    if o.get("valid_from") or o.get("valid_until"):
        lines.append(f"Valid {o.get('valid_from') or 'now'} to {o.get('valid_until') or '—'}.")
    files = _pdf(svc, o, address)
    # no Odoo, so no invoice: the mail itself is the receipt of what was paid
    own = bool(o["total"]["gross"]) and not sales.booked(o) and not pinv.get("number")
    if pinv.get("number"):
        # the belfry's own invoice (docs/sales.md §19): a card order's left when it was paid,
        # on its own with its PDF; a transfer's went at the checkout. Never a second invoice
        if pinv.get("paid_when_issued"):
            lines.append(OWN_INVOICE_APART)
    elif own:
        lines[2:3] = receipt_lines(svc, o)
    elif o["total"]["gross"] and not (o.get("invoice") or {}).get("move_id"):
        # the invoice is slow (after_invoice mails it, paid, with its PDF, once it exists)
        lines.append(INVOICE_FOLLOWS)
    elif o["total"]["gross"] and not files:
        lines.append(PDF_FOLLOWS)
    if o.get("gift_of") or o.get("extras"):
        from . import gifts

        if o.get("gift_of") and (giver := gifts.from_name(svc, o)):
            lines.insert(2, f"A gift from {giver}: nothing to pay.")
        lines += gifts.mail_lines(svc, o)  # the passes to give away, one link each
    pid = o.get("partner_id")
    if pid and sales.is_unverified(svc, pid):
        row = svc.odoo.read_one("res.partner", pid, ["belfry_pending_email"]) or {}
        pending = (row.get("belfry_pending_email") or "").strip().lower()
        if pending and pending == address == o["email"].strip().lower():
            lines.append(
                "One more step: confirm this is your address. Then you can sign in from any "
                "device with it. If you didn't order this, the same link lets you say so."
            )
            url = confirm_url(svc, o["id"], pid, pending, "receipt")
            return (
                f"Your {o['product_name']}: "
                + ("receipt, and confirm your e-mail" if own else "confirm your e-mail"),
                lines,
                (url, "Confirm your e-mail"),
                files,
            )
    if o.get("ticket") and not sales.gifts_only(o):  # an event ticket: no pass, the event
        lines.append("Sign in with your address to see the event and your ticket.")
        lines += _wallet_line(svc, o)
        return f"Your {o['product_name']}" + (": receipt" if own else ""), lines, None, files
    lines.append("Sign in with your address to see your pass in the apps.")
    return f"Your {o['product_name']}" + (": receipt" if own else ""), lines, None, files


def _wallet_line(svc: Services, o: dict[str, Any]) -> list[Any]:
    """The buyer's ticket for their phone's wallet (wallet.py), in the receipt to an address
    that is proven theirs: the links are the ticket itself."""
    from . import events, wallet

    try:
        ev = events.load(svc, str(o.get("event") or ""))
    except Exception as exc:  # noqa: BLE001 — the receipt goes out without them
        log.info("sales: no wallet links in a receipt: %s", type(exc).__name__)
        return []
    pubkey = str(o.get("ticket_pubkey") or "")
    return wallet.mail_line(svc, ev, pubkey) if ev and pubkey else []


def _rate(o: dict[str, Any]) -> str:
    rates = {float(x.get("vat_rate") or 0) for x in o.get("lines") or []}
    if len(rates) > 1:
        return "mixed"  # lines of different VAT rates (passes to give away, gifts.py)
    return f"{float(o.get('vat_rate') or 0):g}"


def discount_lines(o: dict[str, Any]) -> list[str]:
    """An event's discount code on an order (docs/sales.md §18.7), VAT included."""
    d = o.get("discount") or {}
    if not d.get("gross") or o.get("upgrade"):
        return []  # an upgrade's one line says it (upgrades.line)
    return [f"Discount (code {d['code']}): −{_money(int(d['gross']))}"]


def receipt_lines(svc: Services, o: dict[str, Any]) -> list[str]:
    """Belfry's own receipt of a paid order that has no invoice (no Odoo connected): what was
    bought, the amount with the VAT as the ticket (or the product) states it, how and when it
    was paid, the order's reference, who received it, and the billing details as the buyer
    gave them (not checked). A receipt: never called an invoice."""
    tot, paid = o["total"], o.get("paid") or {}
    out = [f"Receipt {o.get('reference') or o['id']}, from {_mailer(svc).name}."]
    if o.get("lines"):
        # several lines: the buyer's own ticket and the passes to give away (gifts.py)
        out.append(f"Event: {o.get('event_title') or ''}")
        for x in o["lines"]:
            # at full price; an event code's discount on its own line below
            gross = (x.get("full") or x["total"])["gross"]
            out.append(f"{x['count']} × {x['name']}: {_money(gross)}")
    elif o.get("ticket"):
        out.append(f"Event: {o.get('event_title') or ''}")
        out.append(f"Ticket: {o.get('ticket_title') or o['product_name']}")
    else:
        out.append(f"For: {o['product_name']}")
    if tot["percent_off"]:
        out.append(f"Discount: {tot['percent_off']}%")
    out += discount_lines(o)
    if tot["vat"]:
        rate = _rate(o)
        out.append(
            f"Amount: {_money(tot['net'])} + "
            + ("VAT " if rate == "mixed" else f"{rate}% VAT ")
            + f"{_money(tot['vat'])} = {_money(tot['gross'])}"
        )
    else:
        out.append(f"Amount: {_money(tot['gross'])}")
    day = (paid.get("at") or o.get("activated") or "")[:10]
    if paid.get("how") == "card":
        how = "Paid by card"
    elif o.get("pay") == "invoice":
        how = "Paid by bank transfer"
    else:
        how = "Payment received"
    out.append(how + (f" on {day}." if day else "."))
    b = o.get("billing") or {}
    if b.get("kind") == "organisation":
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
        out.append("Billed to: " + ", ".join(x for x in parts if x))
    return out


INVOICE_FOLLOWS = "Your invoice follows by e-mail."
OWN_INVOICE_APART = "Your invoice comes in an e-mail of its own, with its PDF."
PDF_FOLLOWS = "The PDF of your invoice follows in a separate e-mail."


class NotYet(Exception):
    """A mail that can't be written yet (its invoice has no PDF yet): tried again."""


def _pdf_ref(o: dict[str, Any]) -> str:
    return f"{o['id']}:{int(o.get('invoice_round') or 1)}"


def _pdf(svc: Services, o: dict[str, Any], address: str = "") -> list[tuple[str, bytes, str]]:
    """The order's invoice PDF from Odoo, when it has an invoice (else nothing). When it has
    one but Odoo gave no PDF: flagged, and the PDF is queued as a mail of its own to
    ``address`` (the tick asks Odoo again until it has it), so no invoice goes without it."""
    from . import sales, salesodoo

    inv = o.get("invoice") or {}
    if not inv.get("move_id"):
        return []
    pdf = salesodoo.invoice_pdf(svc, int(inv["move_id"]), sales.env_of(o))
    if pdf:
        return [(f"{inv['number'].replace('/', '-')}.pdf", pdf, "application/pdf")]
    st = sales.store(svc)
    o = st.order(o["id"]) or o
    st.update(o["id"], flags=sales._flag(o, "invoice_pdf_missing"))
    if address:
        st.queue_mail("invoice_pdf", _pdf_ref(o), address)  # sent by the tick, not now
    return []


def _invoice_pdf(svc: Services, ref: str, address: str) -> Mail | None:
    """The invoice's PDF on its own, after a mail that had to leave without it. Not written
    (NotYet, tried again) while Odoo has no PDF; dropped when that invoice is gone."""
    from . import sales, salesodoo

    o = _order(svc, ref)
    inv = (o or {}).get("invoice") or {}
    if o is None or not inv.get("move_id") or ref != _pdf_ref(o) or inv.get("credited"):
        return None
    pdf = salesodoo.invoice_pdf(svc, int(inv["move_id"]), sales.env_of(o))
    if not pdf:
        raise NotYet(ref)
    st = sales.store(svc)
    st.update(o["id"], flags=[f for f in o.get("flags") or [] if f != "invoice_pdf_missing"])
    paid = o["state"] in ("paid", "active")
    return (
        f"Invoice {inv['number']}",
        [
            f"Hello {_first(o['name'])},",
            f"Here is invoice {inv['number']} for your {o['product_name']}: "
            f"{_money(o['total']['gross'])}" + (" (paid)." if paid else "."),
        ],
        None,
        [(f"{inv['number'].replace('/', '-')}.pdf", pdf, "application/pdf")],
    )


def _order_confirm(svc: Services, oid: str, address: str) -> Mail | None:
    o = _order(svc, oid)
    if o is None or o["state"] != "confirm" or o["email"].strip().lower() != address:
        return None
    name = _mailer(svc).name
    url = confirm_url(svc, o["id"], 0, address, "order")
    return (
        f"Confirm your {o['product_name']}",
        [
            f"Hello {_first(o['name'])},",
            f"Someone asked for a {o['product_name']} for {name} with this address. "
            "Confirm it to get your pass.",
            f"The link works until {o['hold_until'][:16].replace('T', ' ')} (UTC). If it "
            "wasn't you, the same link lets you say so, or ignore this mail.",
            not_me_line(svc, o, address),
        ],
        (url, "Confirm"),
        [],
    )


def _held(o: dict[str, Any]) -> str:
    return f"Your place is held until {o['hold_until'][:10]}."


def _invoice(svc: Services, ref: str, address: str) -> Mail | None:
    """The invoice: its number, amount, how to pay (the bank page when bank details are set,
    else the card link), the PDF from Odoo when it could be fetched."""
    from . import sales

    o = _order(svc, ref)
    inv = (o or {}).get("invoice") or {}
    if o is None or not inv.get("number"):
        return None
    name = _mailer(svc).name
    paid = o["state"] in ("paid", "active")
    lines = [
        f"Hello {_first(o['name'])},",
        f"Thank you for your order of a {o['product_name']} for {name}.",
        f"Invoice {inv['number']}: {_money(o['total']['gross'])}" + (" (paid)." if paid else "."),
    ]
    button = None
    if not paid:
        if sales.bank_ready(svc):
            lines.append(
                "To pay by bank transfer, use the communication "
                f"{inv.get('communication') or inv['number']}. " + _held(o)
            )
            button = (sales.pay_url(svc, o["id"]), "How to pay")
        elif sales.card_link(svc, o):
            lines.append(_held(o))
            button = (sales.card_link(svc, o), "Pay by card")
        else:
            lines.append(_held(o))
        if address == o["email"].strip().lower():
            lines.append(not_me_line(svc, o, address))
    files = _pdf(svc, o, address)
    if not files:
        lines.append(PDF_FOLLOWS)
    return f"Invoice {inv['number']}", lines, button, files


def _own_document(svc: Services, o: dict[str, Any], kind: str) -> list[tuple[str, bytes, str]]:
    from . import invoicepdf

    got = invoicepdf.pdf_of(svc, o, kind)
    if got is None:
        raise NotYet(o["id"])
    return [(got[0], got[1], "application/pdf")]


def _own_invoice(svc: Services, ref: str, address: str) -> Mail | None:
    """The belfry's own invoice (invoicepdf.py, docs/sales.md §19), always with its PDF: paid
    (a card order: nothing to do), or with how to pay it by transfer. Dropped when that
    invoice is not the order's current one any more."""
    from . import sales

    o = _order(svc, ref)
    inv = (o or {}).get("pdf_invoice") or {}
    if o is None or not inv.get("number") or ref != f"{o['id']}:{inv.get('round')}":
        return None
    if inv.get("credited"):
        return None
    name = _mailer(svc).name
    paid = o["state"] in ("paid", "active")
    lines = [
        f"Hello {_first(o['name'])},",
        f"Here is invoice {inv['number']} for your {o['product_name']} for {name}: "
        f"{_money(o['total']['gross'])}.",
    ]
    button = None
    if paid:
        lines.append("It is paid: nothing to do. Keep the PDF for your records.")
    elif o["state"] != "pending":
        return None  # ended unpaid: its credit note says so
    else:
        if sales.bank_ready(svc):
            lines.append(
                "To pay by bank transfer, use the communication "
                f"{o.get('reference') or inv['number']}. " + _held(o)
            )
            button = (sales.pay_url(svc, o["id"]), "How to pay")
        else:
            lines.append(_held(o))
        lines.append("Your ticket or pass is yours once the payment has arrived.")
        if address == o["email"].strip().lower():
            lines.append(not_me_line(svc, o, address))
    return f"Your invoice {inv['number']}", lines, button, _own_document(svc, o, "invoice")


OWN_CREDIT_WHY = {
    "unpaid": "Your order of a {what} ended without a payment",
    "refunded": "Your {what} was refunded",
}


def _own_credit(svc: Services, ref: str, address: str) -> Mail | None:
    """The credit note that cancels the belfry's own invoice (the order ended unpaid, or was
    refunded), with its PDF."""
    o = _order(svc, ref)
    inv = (o or {}).get("pdf_invoice") or {}
    if o is None or ref != f"{o['id']}:{inv.get('round')}":
        # an order paid after it ended: its cancelled invoice is in the history
        inv = next(
            (
                h
                for h in (o or {}).get("history") or []
                if h.get("credit_number") and ref == f"{o['id']}:{h.get('round')}"
            ),
            {},
        )
    if o is None or not inv.get("credit_number"):
        return None
    from . import invoicepdf, sales

    row = sales.store(svc).document(inv["credit_number"])
    if row is None:
        raise NotYet(ref)
    why = OWN_CREDIT_WHY.get(row["data"].get("reason") or "", OWN_CREDIT_WHY["unpaid"])
    return (
        f"Credit note {inv['credit_number']}",
        [
            f"Hello {_first(o['name'])},",
            why.format(what=o["product_name"])
            + f", so invoice {inv['number']} is cancelled by the credit note "
            f"{inv['credit_number']}, attached. Nothing to pay.",
        ],
        None,
        [(invoicepdf.filename(inv["credit_number"], "credit"), row["pdf"], "application/pdf")],
    )


def _transfer(svc: Services, oid: str, address: str) -> Mail | None:
    """How to pay an order that has no invoice (no Odoo) by bank transfer: the amount, the
    order's reference as the communication, until when the place is held."""
    from . import sales

    o = _order(svc, oid)
    if o is None or sales.booked(o) or o["state"] != "pending" or not o["total"]["gross"]:
        return None
    if not sales.bank_ready(svc):
        return None
    name = _mailer(svc).name
    lines = [
        f"Hello {_first(o['name'])},",
        f"Thank you for your order of a {o['product_name']} for {name}.",
        f"To pay {_money(o['total']['gross'])} by bank transfer, use the communication "
        f"{o['reference']}. " + _held(o),
    ]
    if address == o["email"].strip().lower():
        lines.append(not_me_line(svc, o, address))
    return (
        f"How to pay for your {o['product_name']}",
        lines,
        (sales.pay_url(svc, o["id"]), "How to pay"),
        [],
    )


def _reminder(svc: Services, oid: str, address: str) -> Mail | None:
    """The one reminder, 2 days before the hold ends: for an invoice, and for a card order
    (no invoice yet: its card link, and the transfer instead), with the cancel link."""
    from . import sales

    o = _order(svc, oid)
    inv = (o or {}).get("invoice") or {}
    if o is None or o["state"] not in ("pending", "invoiced") or not o["total"]["gross"]:
        return None
    if not inv.get("number") and o.get("pay") != "card" and sales.booked(o):
        return None
    card = sales.card_link(svc, o)
    if sales.bank_ready(svc):
        button = (sales.pay_url(svc, o["id"]), "How to pay")
    elif card:
        button = (card, "Pay by card")
    else:
        button = None
    inv = inv if inv.get("number") else (o.get("pdf_invoice") or {})
    what = (
        f"(invoice {inv['number']}, {_money(o['total']['gross'])})"
        if inv.get("number")
        else f"({_money(o['total']['gross'])})"
    )
    return (
        f"Your place is held until {o['hold_until'][:10]}",
        [
            f"Hello {_first(o['name'])},",
            f"Your {o['product_name']} is not paid yet {what}.",
            f"{_held(o)} After that the order ends. A transfer made before then still counts: "
            "it can take a few days to show.",
            *([not_me_line(svc, o, address)] if address == o["email"].strip().lower() else []),
        ],
        button,
        [],
    )


def _offer_answer(svc: Services, ref: str, address: str) -> Mail | None:
    from . import sales

    f = sales.store(svc).offer(ref)
    if f is None or f["state"] not in ("accepted", "declined"):
        return None
    name = _mailer(svc).name
    thanks = "request" if sales.offer_kind(f) == "sponsored" else "offer"
    what = f" {sales.offer_what(f)}" if f.get("ticket") else ""  # the ticket and its event
    from . import stays

    several = len(stays.codes_of(f)) > 1
    if f.get("code") and stays.is_stay(f):
        # a host's reward (docs/stays.md §4): no code to type, it applies when they buy
        lines = [
            f"Hello {_first(f['name'])},",
            f"Thank you for offering a place to stay. {name} gives you "
            f"{stays.reward_words(f.get('reward') or stays.reward(svc, f) or {})}.",
            "There is no code to type: it applies by itself when you buy, signed in with this "
            "address.",
            *_house_lines(svc, f),
        ]
    elif f.get("code") and several:
        lines = [
            f"Hello {_first(f['name'])},",
            f"Thank you for your {thanks}. {name} gives you {f['decided_percent']}% off each of "
            f"these tickets, once each: {sales.offer_what(f).split(': ', 1)[-1]}.",
            "There is no code to type: it applies by itself when you buy them, signed in with "
            "this address.",
        ]
    elif f.get("code"):
        lines = [
            f"Hello {_first(f['name'])},",
            f"Thank you for your {thanks}. {name} gives you {f['decided_percent']}% off{what}.",
            f"Your personal code: {f['code']}",
            f"Type it when you get your {'ticket' if f.get('ticket') else 'pass'}. It works once.",
        ]
    else:
        lines = [
            f"Hello {_first(f['name'])},",
            f"Thank you for your {thanks}. {name} can't take it this time.",
        ]
    if f.get("note"):
        lines.append(f["note"])
    if f.get("code") and (several or stays.is_stay(f)):
        lines.append("The answer is in your request's thread too. What it gives is only yours.")
    else:
        lines.append(
            "The answer is in your request's thread too, without the code: the code is only in "
            "this mail, and works only for you."
        )
    button = (f["my_url"], "Open your request") if f.get("my_url") else None
    subject = f"Your {thanks} to {name}"
    if f.get("title"):  # short, and says which request (older offers kept no title)
        answer = "is approved" if f.get("code") else "has an answer"
        subject = f"Your request {answer}: {sales.title_in_subject(f['title'])}"
    return subject, lines, button, []


def _house_lines(svc: Services, f: dict[str, Any]) -> list[str]:
    """For a host, once their house's group is made: that they are a member and its steward,
    and the chat's link to it (theirs alone)."""
    from . import stays

    url = stays.group_url(svc, f)
    if not url:
        return []
    return [
        f"You are a member of {_mailer(svc).name} now, and the steward of the group of your "
        f"house, {f['place']['name']}: you invite people into it and accept those who ask.",
        f"Your house's group: {url}",
    ]


def _stay_house(svc: Services, ref: str, address: str) -> Mail | None:
    """The link to the house's group, when it was made after the approval's mail had left."""
    from . import sales

    f = sales.store(svc).offer(ref)
    lines = _house_lines(svc, f) if f and f["state"] == "accepted" else []
    if not lines:
        return None
    button = (f["my_url"], "Open your request") if f.get("my_url") else None
    return (
        f"Your house's group: {sales.title_in_subject(f['place']['name'])}",
        [f"Hello {_first(f['name'])},", *lines],
        button,
        [],
    )


# ── a corrected invoice (docs/sales.md §14) ─────────────────────────────────────────────────
# What was wrong with the invoice that is replaced, by the key an admin picked (fixed texts).
REISSUE_WHY = {
    "vat_twice": "charged VAT twice by our mistake",
    "mistake": "had a mistake",
}
EXAMPLE = "[Example] "


def _reissue_of(o: dict[str, Any] | None, ref: str) -> dict[str, Any] | None:
    """The reissue a mail's reference (``<order>:<round>[:x<n>]``) is about, when it is still
    the one that made the order's current invoice."""
    from . import salesodoo

    rec = salesodoo.reissued(o)
    parts = ref.split(":")
    if rec is None or len(parts) < 2 or parts[1] != str(rec.get("round")):
        return None
    return rec


def _invoice_reissued(svc: Services, ref: str, address: str) -> Mail | None:
    """The corrected invoice: one paragraph, and both PDFs (the credit note that cancels the
    old invoice, and the new invoice). Never without both: not written (NotYet, tried again)
    while Odoo lacks one. The example an admin asks for (a reference ending in ``:x<n>``) is
    this very mail, its subject marked."""
    from . import sales, salesodoo

    o = _order(svc, ref)
    rec = _reissue_of(o, ref)
    if o is None or rec is None:
        return None
    env = sales.env_of(o)
    files = []
    for label, number, move_id in (
        ("Credit note", rec["credit_number"], rec["credit_move_id"]),
        ("Invoice", rec["new_number"], rec["new_move_id"]),
    ):
        pdf = salesodoo.invoice_pdf(svc, int(move_id), env)
        if not pdf:
            raise NotYet(ref)
        files.append((f"{label} {number.replace('/', '-')}.pdf", pdf, "application/pdf"))
    paid = o["state"] in ("paid", "active")
    wrong = REISSUE_WHY.get(rec.get("why") or "", REISSUE_WHY["mistake"])
    text = (
        f'Your invoice {rec["old_number"]} for "{o["product_name"]}" {wrong}. '
        f"Attached: the credit note {rec['credit_number']} that cancels it, and the correct "
        f"invoice {rec['new_number']} for your records. "
    )
    button = None
    lines = [f"Hello {_first(o['name'])},"]
    if paid:
        lines.append(text + "No action needed. It's already paid.")
    else:
        lines.append(text + f"To pay: {_money(o['total']['gross'])}.")
        inv = o.get("invoice") or {}
        if sales.bank_ready(svc):
            lines.append(
                "To pay by bank transfer, use the communication "
                f"{inv.get('communication') or inv['number']}. " + _held(o)
            )
            button = (sales.pay_url(svc, o["id"]), "How to pay")
        else:
            lines.append(_held(o))
    closing = sales.settings(svc).get("mail_closing")
    if closing:
        lines.append(closing)
    example = EXAMPLE if len(ref.split(":")) > 2 else ""
    # no invoice number in the subject (the owner, 2026-12-09)
    return (f"{example}Corrected invoice: {o['product_name']}", lines, button, files)


def reissue_notify(svc: Services, oid: str, notify: str, by: str = "") -> None:
    """Mail the corrected invoice of an order whose invoice was reissued (salesodoo.reissue).
    ``admin:<address>``: the example, to that address only, as often as asked. ``buyer``: to
    the address the invoices go to, once, and only after an example of this order's mail was
    sent. Refused with a ``code`` (``sales.Refused``): ``none`` (no reissue to mail),
    ``address``, ``no_example``, ``already``."""
    from . import sales, salesodoo

    st = sales.store(svc)
    with sales._order_lock(oid):
        o = st.order(oid)
        rec = salesodoo.reissued(o)
        if o is None or rec is None:
            raise salesodoo._no("none", "this order's invoice was not reissued")
        base = f"{oid}:{rec['round']}"
        when = sales.iso(sales.now())
        if notify.startswith("admin:"):
            address = notify[len("admin:") :].strip().lower()
            if not sales.EMAIL.match(address):
                raise salesodoo._no("address", "no address to send the example to")
            n = int(rec.get("examples_asked") or 0) + 1
            ref = f"{base}:x{n}"
            rec = {**rec, "examples_asked": n, "example_by": by[:100], "example_asked": when}
        elif notify == "buyer":
            if not rec.get("example_sent"):
                raise salesodoo._no("no_example", "send an example of this mail first")
            if rec.get("buyer_asked") or st.mail_state("invoice_reissued", base) is not None:
                raise salesodoo._no("already", "the buyer was mailed already")
            address, ref = sales.invoice_address(o), base
            rec = {**rec, "buyer_by": by[:100], "buyer_asked": when}
        else:
            raise ValueError("unknown notify")
        st.update(oid, reissued=[*o["reissued"][:-1], rec])
    log.info(
        "sales: order %s: the corrected invoice %s",
        oid,
        "goes to the buyer" if notify == "buyer" else "goes to an admin as an example",
    )
    queue(svc, "invoice_reissued", ref, address)


def _reissue_mailed(svc: Services, m: dict[str, Any]) -> None:
    """The mail left: the order says so (an example sent is what opens "Send to the buyer")."""
    from . import sales

    st = sales.store(svc)
    oid = m["ref"].split(":")[0]
    with sales._order_lock(oid):
        o = st.order(oid)
        rec = _reissue_of(o, m["ref"])
        if o is None or rec is None:
            return
        key = "example_sent" if len(m["ref"].split(":")) > 2 else "buyer_sent"
        rec = {**rec, key: sales.iso(sales.now())}
        st.update(oid, reissued=[*o["reissued"][:-1], rec])


BUILD = {
    "invoice_reissued": _invoice_reissued,
    "stay_house": _stay_house,
    "receipt": _receipt,
    "order_confirm": _order_confirm,
    "invoice": _invoice,
    "invoice_pdf": _invoice_pdf,
    "own_invoice": _own_invoice,
    "own_credit": _own_credit,
    "transfer": _transfer,
    "reminder": _reminder,
    "offer_answer": _offer_answer,
}


def offer_answer(svc: Services, f: dict[str, Any]) -> None:
    queue(svc, "offer_answer", f["id"], f["email"])
