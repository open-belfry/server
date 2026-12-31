# Selling passes

A belfry on its own register can sell passes: products with dated prices, codes that take a
percentage off, a checkout that pays by card (Stripe) or by bank transfer against an invoice, and
invoices kept in an Odoo the community already has (Odoo Online works: only standard records over
its JSON-2 API, no module to install). Decided by Xavier on 2026-11-17 for Open Source Village
2027; first user: opensourcevillage.org.

**Odoo is optional** (Xavier, 2026-11-20): a belfry with no Odoo connected sells too, with
Belfry's own receipt instead of an invoice: §11. Everything below about invoices, credit notes
and Odoo's bank reconciliation applies to an environment that has an Odoo connected.

Status: **built** (2026-11-17, `sales.py`, `salesodoo.py`, `salesstripe.py`, `salespay.py`,
`salesconsole.py`; tests `tests/test_sales*.py`). Tested against fakes only: the real Odoo
Online, Stripe and VIES were never called (see §8). Nothing takes money until an admin has
entered the Odoo connection, the bank details and the Stripe key in the console.

## 1. Pieces

| Piece | Where | Needs |
|---|---|---|
| Products, prices, codes, orders | Belfry's register | nothing |
| Invoices, VAT, payments, credit notes | the community's Odoo (JSON-2) | Odoo connection (optional: §11) |
| Card payments | Stripe Checkout, the community's own account | Stripe key + webhook secret |
| Bank transfers | `/pay` page + Odoo's bank reconciliation (without Odoo: an admin's "Mark paid") | bank details |

A product with a price can be sold when there is a way to pay it (Stripe, or the bank details)
and, **when an Odoo is connected**, its picks are complete (a product and both taxes: invoice
numbers and VAT live there). Free products and codes worth 100% work with nothing set.

## 2. Settings (console, admins only): belfry.<domain>/sales and belfry.<domain>/plugins

Since 2026-11-18 the **connections** (Odoo with its picks, Stripe) are on the **Plugins** page
(`plugins.py`; Stripe, Odoo and E-mail, each its own page), each with a **Production** and a
**Test** section (§9). `/sales` keeps the bank, products, codes, offers and orders, and links to
Plugins. What was saved before keeps working unchanged as Production (same params and secret
names; no migration).

Secrets are typed into the console, never sent in chat or shown again (only "set" / "not set"
and the last 4 characters); an admin can clear one.

Where they are kept: the non-secret settings in the register (params `belfry.sales.settings`
and `belfry.sales.products`), the secrets (Odoo API key, Stripe key, webhook secret) in
`sales-secrets.json` next to the register (mode 600, written atomically by the service; never
in an answer, a log line, an error text or `register-import`). Both live in the `register-data`
volume, so they are in the (encrypted) backups. Where the console left a field empty, the
server's `ACCOUNTING_*` / `STRIPE_WEBHOOK_SECRET` settings are used instead. The Status page and
`belfry status` say only whether paid passes can be sold and which of Odoo / bank / Stripe are
set.

- **Odoo**: URL, database, API key → "Check" (reads the companies the key sees; nothing is
  saved when it fails). Then pick: company, the product each Belfry product is invoiced as, the
  VAT tax with the price including it (people) and the one on top (organisations), the journal
  for card payments and the one for payments marked by hand (empty: not booked, the order says
  so), and whether Odoo also mails its invoice PDF. The lists come from Odoo.
- **Bank**: account holder, IBAN (checked mod 97), BIC.
- **Stripe**: restricted secret key, webhook signing secret. The page shows the webhook URL to
  enter at Stripe (`https://belfry.<domain>/hooks/stripe`, and `…/hooks/stripe/test` for the
  Test section) and the events to select. Production refuses a test key (`sk_test_` /
  `rk_test_`), Test refuses a live one (`sk_live_` / `rk_live_`), with a fixed message.
- **Event tickets** (on `/sales`): the switch "Sell event tickets through the checkout"
  (setting `tickets`, off by default) and "Where people buy tickets" (setting `checkout_url`);
  on Plugins → Odoo, "Event tickets are invoiced as" (setting `ticket_product`, one per
  environment; with nothing picked Belfry finds or makes a service product "Event ticket" in
  that Odoo and shows it selected). See §10.
- **Products**: id (slug), name, description, pass tier, role, valid from / until (the pass's
  dates), prices `[{until?: date, amount}]` in order (the first whose `until` hasn't passed
  applies; amount = price excluding VAT for organisations, including VAT for people — the same
  number, as belfry_pass does), VAT rate, how many exist (optional), on sale yes / no.
- **Codes**: make codes (percent 1–100, product or any, uses, expires, note; N at once), see
  who used them, revoke.
- **Offers** (in kind) and **Orders**: lists with their state; an order can be cancelled or
  marked paid by hand (reason required, the admin's name recorded).
- **Waiting for a transfer**, at the top of the orders: every order in state `invoiced` that
  isn't paid, the one whose hold ends soonest first, with the buyer's name, the amount, the
  invoice number and communication, `hold_until` and "N days left" (whole days, rounded up),
  and the same "Mark paid" action (reason required) right there.
- An order whose buyer asked `erase_after_event` says so in its state column; once its pass is
  active and the request is on the contact, "Clear the erase request" (reason required) clears
  it on the contact (`belfry_erase_after_event_cleared` keeps who, why and when).

**What an app may add to that address** (2026-12-31). An app with an order screen of its own (Android's "Your
order") opens `checkout_url` with two more values, both optional:

- `count`: 1 to 20, all tickets of the order, the buyer's own included. For 3: one for the buyer and two to give
  away, sent as `ticket` plus `items: [{"ticket": …, "count": 2}]` (§16).
- `code`: a discount code (§18), checked by the page itself.

They are a wish, not an order: the page shows both with the total before anybody pays, and the buyer can change
them. A page that can't follow one of them says so, and a page that doesn't know the ticket says that too and
never preselects another one. Open Source Village's page reads both, but doesn't meet those last two points yet:
an upgrade drops `count`, an approved request's discount drops `code`, and an unknown ticket ends on the list with
the 2-week pass chosen (no public event there sells such a ticket today).

## 3. Who is buying: a key made in the browser

Like Luma, the buyer types an e-mail and isn't asked to confirm it during checkout. The page
makes a key in the browser and signs every call with it (NIP-98). There are no unsigned writes.

- The browser key is a **session key**, not the person's identity: when the pass becomes
  active, Belfry creates the account in the signer as for every member and binds that key as its
  first session (the mechanism guest links use: `create_bunker(client_pubkey=…)`). The order's
  state answer then carries `bunker_url`, so the page that paid is signed in.
- The key stays in that browser's storage. Losing it loses nothing: the e-mail gets in.
- The account's e-mail is **unverified** until its owner proves it: by the "Confirm your
  e-mail" link in the receipt, or by the first sign-in with an e-mail code (which is the same
  proof). An unverified account has **one** address: a later order signed by that account must
  use it (else 409 `email_mismatch`). A confirmation link is bound to its contact and its
  address, is only ever mailed to that address, and proves nothing else. Its page shows what was
  bought, for how much and when, with "Yes, this was me" and "This wasn't me" (which ends the
  account's sessions, drops the address and flags the order for the admins). Until then:
  - it holds the pass, shows its ticket, and uses the chat from the browser that paid;
  - it is not found by e-mail anywhere (invites, "already a member", member lookups), has no
    username of its choice and no mailbox, cannot invite, cannot be made admin;
  - mails to the address are only the receipt, the invoice and the confirmation.
- If the address already belongs to an account, the order is still taken under a new unverified
  contact (the checkout must not reveal who is a member). On confirmation the pass moves to the
  existing account and the temporary one is closed, as a saved guest's does (guests.md).
- A member or guest who is signed in signs with their own session: the pass goes on their
  account, nothing unverified.
- **A free product without a code** makes no account from nothing: the order waits in state
  `confirm` (48 hours) for the link mailed to the address; confirming it opens the pass on an
  account whose address is proven (or on the account that already has that address). No
  browser session is bound in that case (`bunker_url` stays empty: whoever clicks the mail may
  not hold the browser); the buyer signs in with an e-mail code. A 100% code still opens the
  pass at once: the code is the gate.
- An order nobody pays leaves no account: the contact is made only when the pass opens.
- Settled while building: the unproven address is kept in `belfry_pending_email`, never in
  `email`, so every lookup by e-mail misses it by construction; the receipt's link shows a
  button and only its POST confirms (mail scanners open links); the sign-in by e-mail code
  (connect.py, pass.<domain>/me/login) is the one place that looks pending addresses up. Until
  then the account keeps its member number as username, and the sign-in by name@domain
  (sessions.py) answers `no_email`. A signed-in guest without an address gets the typed one as
  pending on their own contact.

**Logged in on the website (2026-11-20, [website-accounts.md](website-accounts.md)).** A key
that is a *site session* of an account buys and asks as that account: `POST /checkout`,
`GET /checkout/<order>`, `POST /checkout/<order>/pay`, `POST /offers`, `GET /offers/<id>` and
`POST /codes/check` then act with the account's own key. The address is the account's proven
one (a body naming another: 409 `email_mismatch`), a free order opens at once and an offer's
thread is posted at once (no `confirm` state, no confirmation mail), the pass or the ticket goes
on the account, and the answer never carries a `bunker_url`. A ticket with a `requires` tag
(docs/checkin.md) is sold, and asked for with `POST /offers`, only to an account that holds the
ticket it needs: 409 `requires` (with `event_link`, `event_title`, `ticket_title`).

## 4. API (https://belfry.<domain>/api/v1, CORS open to the apex)

CORS (discovery.py, `api_cors` middleware; not Caddy): the apex `https://<domain>` (and
`chat.<domain>`, `API_CORS_ORIGINS`, approved apps) may call every `/api/*` path. The website's
previews, `https://preview.<domain>`, show anyone's draft site, so they get CORS **only** on the
buyer's sales endpoints: `GET /products`, `POST /codes/check`, `POST /checkout`,
`GET /checkout/<order>`, `POST /checkout/<order>/pay`, `GET /billing`, `POST /offers`,
`GET /offers/<id>` (and their preflights), plus reading events and the public requests
(`GET /events`, `/events/<link>`, `/events/<link>/activity`, `/requests`, `/requests/<id>`:
[requests.md](requests.md)). Same methods and headers as the apex
(`GET, POST, PUT`; `Authorization, Content-Type, X-Thread-Key`), never
`Access-Control-Allow-Credentials`:
these calls are signed per request (NIP-98) by the page's own key, no cookie is involved.
`POST /codes`, `POST /offers/<id>/decide` (admins), `POST /requests/<id>/comments` and `/edit` (a request's
author, from the real site) and every other endpoint refuse the
preview's preflight (403) and answer without CORS headers.

Unknown fields in a request body are ignored (`/checkout`, `/offers` and the others read only
the fields named here); a body that isn't a JSON object is 400 `invalid_json`.

`GET /products` — no auth.

```json
{"currency": "EUR", "can_sell": true, "products": [
  {"id": "village-2027", "name": "Two-week pass", "description": "…", "tier": "participant",
   "valid_from": "2027-06-01", "valid_until": "2027-06-14",
   "price": {"amount": 200.0, "vat_rate": 21, "until": "2026-12-31"},
   "next_price": {"amount": 300.0, "from": "2027-01-01"}, "left": 180}]}
```

`POST /codes/check` — NIP-98. `{"product", "code"}` → `{"percent": 50, "left": 3}` or 404
`unknown_code`. 10 an hour per key.

`POST /checkout` — NIP-98 (any key).

```json
{"product": "village-2027", "name": "Ada", "email": "ada@example.org", "code": "…",
 "pay": "card" | "invoice",
 "billing": {"kind": "person" | "organisation", "name": "…", "vat": "BE0…", "street": "…",
             "street2": "…", "zip": "…", "city": "…", "region": "…", "country": "BE",
             "invoice_email": "…"},
 "return_url": "https://<domain>/tickets/thanks",
 "erase_after_event": false}
```

→ 201

```json
{"order": "o_…", "state": "confirm" | "pending" | "invoiced" | "active",
 "total": {"net": 165.29, "vat": 34.71, "gross": 200.0, "percent_off": 0},
 "invoice": {"number": "INV/2026/0042", "communication": "+++123/4567/89012+++", "url": "…"},
 "card_url": "https://checkout.stripe.com/…",
 "pay_url": "https://belfry.<domain>/pay/o_…",
 "hold_until": "2026-11-24T16:00:00Z",
 "erase_after_event": false}
```

- `erase_after_event` (optional, default `false`): the buyer ticked "Send me all my data and
  erase it all from your server as soon as the event is over". It must be a JSON boolean when
  present (`"true"`, `1`, `null`… → 422 `invalid`). Kept on the order; when the pass opens it is
  copied onto the person's contact: `belfry_erase_after_event: true`,
  `belfry_erase_after_event_order` (the order id) and `belfry_erase_after_event_at` (when it was
  asked). Once true it stays true: a later order without it never clears it, only an admin
  does (console). Asking again for the same open order with `true` adds it; `false` never takes
  it back. A code that answers an offer in kind that asked it carries it to the order. When the
  pass moves to the existing account of the same address, the request goes along. The answer
  (and `GET /checkout/<order>`) always carries it. **Only recorded: the run that exports the
  person's data to them and erases it after the event is not built yet.**
- `public_name` (optional, default `false`): the buyer agrees that their name shows on the
  event's public activity (`GET /events/<link>/activity`, [requests.md](requests.md)). A JSON
  boolean or 422 `invalid`. Kept on the order; asking again for the same open order with
  `true` adds it, `false` never takes it back. Without it the activity says nobody's name.
  The answer (and `GET /checkout/<order>`) always carries it.

- `return_url` must be `https://` with the hostname exactly the belfry's domain or a subdomain
  of it, no port, user info, query, fragment, backslash, whitespace or control characters;
  Belfry rebuilds it from its parts. Anything else is ignored and Belfry's own thanks page
  (`belfry.<domain>/sales/thanks`) is used. Belfry adds only `?order=<id>`.
- `invoice.url` is Belfry's own page of the order, `https://belfry.<domain>/pay/<order>`
  (number, amount, until when the place is held, how to pay). Never a link into Odoo. The
  invoice PDF is fetched from Odoo by Belfry and attached to Belfry's own mail to the order's
  address (or `invoice_email`); Odoo itself sends nothing.
- `pay` defaults to `card`. The answer also carries `product`, and `bunker_url` once active (to
  the key that made the order).
- Odoo's invoice is the truth for the amounts: after the invoice is posted, `total` is Odoo's
  (rounding, a fiscal position); when it differs from Belfry's own sum the order is flagged
  for the admins.
- Total 0 with a code (100%), or a free product bought by a signed-in member with a proven
  address: state `active` at once, no invoice, no payment. A free product without a code from
  anyone else: state `confirm` until the mailed link is confirmed (see §3).
- **An invoice is made only once it is needed** (Xavier, 2026-11-17: "otherwise we will create
  too many invoices that will never be paid"):
  - `pay: card` → no invoice at checkout: `invoice` is `null` until paid. `card_url` is a
    Stripe Checkout session made from the order (Belfry's own total in cents, the order id in
    `client_reference_id` and the metadata, the product's name as the line). Once paid: the
    pass opens, then the invoice is made and posted in Odoo, the payment registered on it, and
    the receipt carries its PDF. When Odoo's total differs from what was paid, the order is
    flagged `odoo_total`; the buyer is never asked again. An unpaid card order that ends has no
    invoice, so no credit note.
  - `pay: invoice` → the invoice is made at checkout and mailed with its PDF and the link to
    `/pay/<order>` (transfer details).
  - `pay_url` (`/pay/<order>`) is returned whenever bank details are set. For a card order
    without an invoice it shows "Pay by transfer instead: get the invoice", which makes the
    invoice then.
- **Changing how to pay** an open order: `POST /checkout/<order>/pay {"pay": "invoice" |
  "card"}` (NIP-98, the order's key) → the order's answer. card → invoice makes the invoice
  then (a new card session follows for the invoice's amount). invoice → card makes a card
  session for the existing invoice's amount; the payment goes on that invoice. Asking
  `POST /checkout` again for the same open order with another `pay` does the same. Errors:
  409 `not_open`, `no_transfer` (no bank details), `no_card` (no Stripe key).
- **Billing** (all fields optional unless said; whitespace collapsed; too long →
  422 `invalid_billing`): `name` ≤ 120, `street` ≤ 200, `street2` ≤ 200, `zip` ≤ 20 (optional
  for every country, people and organisations alike: no country rule), `city` ≤ 100,
  `region` ≤ 100 (free text: a state, province, county…), `country` = two letters (any ISO
  3166 alpha-2 code; not checked against a list), `invoice_email` an address ≤ 254. An
  organisation needs `name`, `country` and `city` (422 `invalid_billing`), as before.
  `GET /billing` returns these same fields, `street2` and `region` included.
- **`vat`** — what it means depends on the billing country:
  - an organisation in an EU country (AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU
    LV MT NL PL PT RO SE SI SK), or in GB with a Northern Ireland number (`XI…`): an EU VAT
    number, as before: spaces, dots and dashes dropped, upper case, two letters then 2–14
    letters or digits (else 422 `invalid_vat`), then checked on VIES before the invoice is made
    (VIES says no → 422 `invalid_vat`; VIES down → accepted and flagged `vies_down` for the
    admins). Greece's numbers start with EL (billing country GR).
  - an organisation anywhere else: its own tax id (EIN, ABN, GSTIN, UID, RFC…) kept as typed
    (whitespace collapsed): 2–32 characters, letters, digits, spaces and `. - /`, starting and
    ending with a letter or digit (else 422 `invalid_vat`, "That tax id is not valid."). Never
    sent to VIES, never `invalid_vat` for its format otherwise, and never used to find an
    existing Odoo contact.
  - a person: not used on the invoice; the old shape check still applies when one is sent.
- The invoice's contact in Odoo is never found by an e-mail address (the buyer's isn't
  proven): a person gets the Odoo contact Belfry stored on their account, else a new one; an
  organisation is matched by its VAT number only when VIES said it is valid, else a new one.
- A new contact gets `street`, `street2`, `zip`, `city`, `country_id` (by code) and, for
  `region`, the `res.country.state` of that country whose code or name is the region (any
  case) as `state_id`; no such state (or the search fails) → the region is appended to the city
  line ("Springfield, Kerala"). A missing state never fails the order.
- An organisation's number goes into the contact's `vat`. Odoo's VAT check (base_vat) may
  refuse a number it doesn't know for that country: on a refusal (Odoo 4xx) the contact is
  made with the number in `company_registry` instead, and if that is refused too, without it.
  The order records where it went (`tax_id_on`: `vat` | `company_registry` | `note`); in the
  last two cases the invoice's note (`narration`) says "Tax ID: <number>" ("VAT: …" for an EU
  number), so it prints on the invoice either way. Odoo down (no answer) is not a refusal: the
  tick retries as for every step.
- **The tax on the invoice line** is one of the two picked in the console, never chosen by
  country: a person (Belgian or not) gets "VAT for people (price includes it)" (`tax_included`),
  every organisation — Belgian, EU with a valid VIES number, or outside the EU — gets "VAT for
  organisations (on top)" (`tax_excluded`). Belfry's own total uses the product's VAT rate the
  same way. Belfry applies no reverse charge and no exemption for any buyer and sets no fiscal
  position (admission to an event is taxed where it takes place). Whether the community's Odoo
  maps the tax through an automatic fiscal position (e.g. "EU private / intra-community /
  non-EU" on the contact's country) is Odoo's setting: if it did, Odoo's total would differ and
  the order is flagged `odoo_total` (§8).
- Instead of `product`, the body may name an event's ticket: `"ticket": "<the ticket's d tag>"`
  (§10, with its own errors).
- Errors: `unknown_product`, `not_on_sale`, `sold_out`, `unknown_code`, `code_used`,
  `invalid_email`, `invalid_billing`, `invalid_vat`, `cannot_sell` (no way to pay, or the
  connected Odoo's picks are incomplete), `no_transfer` (409: `pay: invoice` with no Odoo and
  no bank details: §11),
  `email_mismatch` (409: an unverified account ordering for another address), `too_many`
  (429), `accounting` (Odoo refused), `test_not_set_up` (409: a tester's paid order while the
  test environment can't sell; §9).
- Limits (`too_many`): 5 open orders per key; 5 unpaid orders per address, counting only the
  orders whose cancel link was mailed to that address (the refusal tells the address's owner to
  cancel the ones that aren't theirs with the link in the mails sent to it; a card order that
  sent no mail yet counts only toward the IP limits) and 20 orders an hour per address; 30 orders made an hour per IP, and 60 refused
  checkouts an hour per IP (wrong code, invalid VAT…) counted apart; for a product with
  limited places, 10 unpaid orders per IP; 10 code checks an hour per key. An IPv6 address
  counts as its /64; an IP is kept only as a keyed hash. At most 5 sales mails a day go to one
  address (the others wait).
- Every mail about an unpaid order (the invoice, the reminder, a free order's confirmation)
  carries "If you didn't order this, cancel it here": a page that shows the order and cancels
  it with one button (flag `not_me`). Paid orders can't be cancelled that way.
- Asking again with the same key, product and e-mail while an order is open (or became active
  in the last 24 hours: a retried request) returns that order, with 200.
- `unknown_code` is 404, `code_used` and the other refusals 409, `accounting` 502 (a
  `pay: invoice` order whose invoice Odoo refused: cancelled, its code's use given back). Odoo
  not answering is no error: the order is kept `pending` and the tick makes the invoice later.

(2026-12-24) Once the order has admitted its buyer to an event, `GET /checkout/<order>` also has
their own ticket: `"ticket_url"` (its QR's link) and `"wallet": {"apple", "google"}`
([wallet.md](wallet.md) §1); never for the passes to give away.

`GET /checkout/<order>` — NIP-98 by the key that made it → the same shape with the current
state (`confirm` →) `pending` → `invoiced` → `paid` → `active`, or `cancelled` / `expired`
(an ended order that still gets paid comes back to `active`) and, once active,
`bunker_url` when the key isn't signed in yet. Asking may also retry a waiting step (at most
once every 10 seconds per order; a buyer's polling never counts as a failure) and makes a new
card session when Stripe's (24 hours) expired. Another key gets 404.

`GET /billing` — NIP-98, a verified account only → the billing details saved at its last order.

**Offers in kind are public requests** (Xavier, 2026-11-17: "be clear that those requests are
public (show a link to /requests which should look like github issues)"). They live in the
belfry's **requests channel**: a channel whose web page is on and public (webthreads.py: the
"issues" template at `<domain>/<slug>`), picked in the console (a hint says to make a channel
`requests` with the slug `requests` when there is none). No requests channel → `POST /offers`
answers 409 `no_requests_channel` and `GET /products` says `"offers": false`.

**Types** (2026-11-21; the wire is in [requests.md](requests.md) §1, §4b, §4c). `POST /offers`
takes `"type"`: `enquiry` | `sponsoring` | `talk` | `workshop` | `meetup` | `in_kind` |
`sponsored_ticket` (`workshop` since 2026-11-21, a plain type exactly like `talk`);
anything else 422 `invalid`. Left out: as before, the type follows `kind` (`in_kind`, or
`sponsored_ticket` for `sponsored`). The answers of `POST /offers` and `GET /offers/<id>` carry
`type`; the thread's message carries `["request-type", <type>]`; the record keeps `type`.

- `in_kind`, `sponsored_ticket`: an offer as described below. `kind` may be left out (it
  follows the type) and must agree with it when sent; `label` only with `in_kind` (with
  `sponsored_ticket`: 422 `invalid`).
- `enquiry`, `sponsoring`, `talk`, `workshop`, `meetup`: a **plain request**. Body: `name`, `email`,
  `title`, `offer` (the text, 1–2000 characters), `public_name`, `days`?, `erase_after_event`?;
  `product`, `ticket`, `percent`, `kind` and `label` must be absent (or null), else 422
  `invalid`. Same confirmation by mail (or none for a website session), same limits, but a
  public plain request does not count in "3 open per key". No percent, no code, no approval
  (`POST /offers/<id>/decide`: 409 `no_decision`), no offer-decide buttons: its card carries
  one button, Close (`belfry:request-close`, docs/actions.md), and its `state` is `confirm`,
  then `open` | `closed`. In the answers `kind` and `product` are null and **`percent` is
  null** (present, never 0). Without a `title` the thread is titled "<name>: <the type's
  name>". In the chat the card reads: the title in bold, a line with the type's plain name
  ("General enquiry", "Sponsoring", "Talk", "Workshop", "Meetup"), then the text; that line is
  not part of `body` in the API and stays through the author's edits. (A talk's line read
  "Talk or workshop" until 2026-11-21: cards written then keep it, it is still read as the
  type line, and those threads stay type `talk`.) Organisers close and
  reopen it in the console (Sales → the requests' list) or with the card's button.

**Retries and the relay** (2026-11-21; [website-accounts.md](website-accounts.md) "Retries").
`POST /offers` takes an optional `"client_id"` (8–64 of `A-Z a-z 0-9 -`, else 422 `invalid`):
the same id again within 24 hours, signed by the same account (with no account: the same
signing key), answers the first 201 again with `X-Belfry-Replayed: 1`: no second request, no
second mail, nothing counted; 409 `in_progress` while the first still runs; an error is never
kept. The id is not stored on the offer and is in no event. When the groups relay can't be
read or does not take the thread: 503 `relay` with `Retry-After: 5` (before 2026-11-21 an
unreadable relay could read as 409 `no_requests_channel`). A try that fails at posting has
still counted towards the three requests a day of its key and its address.

`POST /offers` — NIP-98 (any key). `{"product" | "ticket", "name", "email", "offer": "…",
"percent", "title"?, "kind"?, "erase_after_event"?, "public_name"?, "label"?, "days"?}` (exactly one of
`product` and `ticket`, else 422 `invalid`; `ticket` = an event ticket's d tag: §10 "A ticket
against a contribution"; `kind`: `in_kind` (the default) or `sponsored`, anything else 422
`invalid`: what the public list says the request is, nothing more; `percent` 50–100, 50 when
left out;
the website's form shows 50% by
default; `erase_after_event` as for `/checkout`: a JSON boolean or 422 `invalid`, kept on the
offer, carried to the order made with the offer's code; `public_name` as for `/checkout`: the
requester's name may show on the event's activity; `label`: `volunteer` | `food` | `workshop` |
`other`; `days`: up to 31 dates `YYYY-MM-DD`, kept sorted, each once; anything else for
`label` or `days` is 422 `invalid`; `title`: the request's title in the person's own words,
see below) → 201
`{"offer": "f_…", "state": "confirm", "kind", "product", "erase_after_event", "public_name",
"label", "days", "title"}` (`product` is null for a ticket's offer, which has `ticket`, `event` and
`event_link` instead). `label` and `days` are also tags on the thread's message (`["offer-label", label]`,
`["offer-days", day, …]`); the thread's HTML page and the console show them. It goes through the requests page's own path for a thread
from outside: the confirmation mail must be answered (the address must be theirs) before
anything is public; the page's limits apply, and 3 a day per key and per IP, 3 open per key.
The form and the confirmation mail say in plain words that the request and the name will be
public; the e-mail address is never shown on the public page (members can read it in the chat when the card falls back to the groups key). Once the link is pressed: a thread titled
"<name>: <percent>% off <product> in kind" with the offer as its text, tagged `["offer", id]`,
`["product", id]`, `["percent", n]`, `["p", <the requester's key>]`, and four buttons for the
belfry's admins (docs/actions.md, `belfry:offer-decide`: what was asked, the two steps nearest to it, Decline). Members
answer in the thread in the chat; the requester comments with their link; replies are mailed
back to them (webthreads.py).

**The person's own title** (2026-11-19). `"title"` (optional): one line, 1–120 characters once
trimmed (line breaks and tabs become spaces, control characters are taken out); longer, empty
or not a string: 422 `invalid`. When given it **is** the thread's title, as written: no name,
percent, product or ticket is added to it (they stay the offer's own fields and the message's
tags: `percent`, `product` / `ticket`, `offer-kind`, `offer-label`, `offer-days`; the
thread's text is the offer's text, as before). Without it the generated title above stays.
The answers of `POST /offers` and `GET /offers/<id>` carry `title` (offers made before this
have none), and so do the requests' JSON ([requests.md](requests.md)). The mails' subjects
name the request and stay short (the title is cut at 80 characters with "…"): "Confirm your
request: <title>", then "Your request is approved: <title>" (declined: "Your request has an
answer: <title>"). The author can change the title and the text later
([requests.md](requests.md) §4): the offer then says what the thread says (`title`, and the
text the console shows); an approval given before stays, and the console's row says "edited
after approval".

`GET /offers/<id>` by the same key → `{"offer", "type", "state": "confirm" | "open" | "accepted" |
"declined" (a plain request: "confirm" | "open" | "closed"), "kind", "product", "ticket"?, "event"?, "event_link"?, "erase_after_event",
"public_name", "label", "days", "title"?, "url"?, "my_url"?, "percent"?}`: `url` is the public thread, `my_url` the
requester's own link (to comment), only in this answer and in their mail.

The requests as JSON for the community's own website (the list, one thread with its timeline,
the author's comment, an event's public activity), and handing the page `/<slug>` over to the
website: **[requests.md](requests.md)**.

Deciding: the belfry's admins only, in the console (any percent 50–100 or no, with a note) or
with the card's buttons in the chat. A decision posts a public reply in the thread ("Approved:
75% off." or "Not this time.", with the note); the personal code goes **only** in the private
mail to the requester. That code is bound to the requester's key **and** address: the checkout
takes it from that key, or from an account proven with that address; one use, that product
(or that ticket: §10). The requester can also name the offer itself at the checkout instead of
typing the code: `POST /checkout {"offer": "f_…", …}` (§10; it works for a product's offer
too).
Admins over the API: `POST /offers/<id>/decide {"percent": 0|50–100, "note"}`.

`POST /codes` — NIP-98, admins. `{"percent", "product"?, "uses": 1, "count": 1, "expires"?,
"note"?}` → the codes. A sponsor paying for N passes is an order by hand in Odoo and N codes
made here (no sponsor checkout in this version).

## 5. Paying

- **Hold**: an unpaid order holds its place for **7 days** (`hold_until`), then expires: its
  invoice, if it has one, gets a credit note; the code's use is given back. One reminder is mailed 2 days before;
  it and `/pay/<order>` say until when the place is held.
- **Paid after it ended** (a card payment that comes late, a transfer reconciled after day 7):
  the order **reopens**: the pass opens, a new invoice is made when the first was credited (the
  old number and its credit note stay in the order's history; whether it was credited is read
  from Odoo, never only from Belfry's own record) or when it never had one (a card order),
  the payment is registered on it, and the order is flagged `paid_late` (and `oversold` when no place was left:
  they paid, they get the pass, the admins see it). An admin can do the same by hand: "Reopen
  and mark paid" (reason required) on an expired or cancelled order. Only the order's current
  invoice counts for closing a pass on a credit note.
- **Card**: `checkout.session.completed` (and `checkout.session.async_payment_succeeded`) at
  `https://belfry.<domain>/hooks/stripe` (signature checked with the console's webhook secret,
  deduplicated on the event id; amount, currency and reference (the order id, or the invoice's
  number when the order had one) must match the order, else it is flagged and nothing opens) →
  pass active → the invoice made (when the order had none) and the payment registered on it in
  the card journal (after the pass: Odoo being down never keeps a paid pass shut; the tick
  retries the books, and the receipt goes without the PDF if the invoice is an hour late).
  Each card session's amount is kept: when the total changed to Odoo's (a transfer invoice made
  later) a fresh session is made, and an older one still paid for its own amount is accepted and
  flagged `paid_old_amount`. The payment booked in Odoo is the amount Stripe took. A completed
  session for an order already paid (by another session, or by a transfer Odoo saw first) is
  flagged `paid_twice` ("Paid twice: refund one in Stripe") and changes nothing else; every
  payment, by any route, expires the order's other open session. A session without a reference
  is never accepted. Card orders get the same one reminder 2 days before the hold ends. Stripe refusing to make a session leaves the transfer (flag on the
  order). A payment that arrives after the order ended reopens it (above).
- **Transfer**: Belfry reads the open orders' invoices from Odoo every 15 minutes (in one call;
  when that fails, one by one, flagging the one that can't be read); when Odoo's reconciliation
  says paid → pass active. An admin can also mark an order paid by hand (reason required); an
  order paid before it had an invoice still gets one, with the payment on it.
- A step that fails (Odoo, Stripe or the signer down) is retried every 15 minutes; only the
  tick counts the failures, and a success resets the count. After 30: a paid order never gives
  up opening its pass (it goes on hourly, flagged `slow`); any other step stops, flagged
  `stuck`. The console's "Try again" (on every flagged order) starts it over. Mails are marked
  sent only once the mail provider took them (claimed first, so the tick and a request never
  both send one); retried each tick, hourly after 8 failures, given up after 3 days; with no
  mail provider yet, kept and tried hourly until one is set (3 days at most).
- **A copy of the buyers' mails** (2026-12-13, SRV-77): the sales setting `mail_cc` (one
  e-mail address; console Sales → "Mails to buyers", next to the closing line `mail_closing`;
  else the environment variable `SALES_MAIL_CC`, read as text; empty or not one address = off)
  is copied on every mail of this outbox, all to a buyer: receipts (with the links of passes to
  give away), the order's confirmation, invoices and their PDF, corrected invoices with their
  credit note, transfer details, reminders, the answer to a request, a stay's house. A `Cc:`
  header and an SMTP recipient of the same message; a test order's mails too. Not copied: the
  `[Example]` of a corrected invoice (it goes to an admin only), a mail to the copy's own
  address, and every mail that is not a sale's (codes, sign-in, admins' alerts). The logs show
  the copy's address masked, like any other.
- **Active** = `core.activate_free_pass`-style activation with the product's tier, role and
  dates, the receipt mail (with the confirm-your-e-mail link when unverified) and the usual
  welcome.
- **Refunds**: by hand in Stripe and Odoo. When the invoice gets a full credit note
  (`payment_state` `reversed`), Belfry closes the pass at its next read.
- The pass is made with the product's tier, its dates (`valid_from`, else today; `valid_until`,
  else no end) and its role, when that role exists.

## 6. The /pay page: belfry.<domain>/pay

Transfer details for the belfry's bank account: account holder, IBAN, BIC, amount and
communication, each with a copy button, and an EPC (SEPA) QR code for banking apps (a Belgian
structured communication `+++…+++` goes in the QR's structured field, anything else in the
message field, exactly as given).

- `/pay/<order>`: an order's own page (the API's `invoice.url`): its invoice number, amount and
  until when the place is held; the bank details when they are set, the card link when there is
  one. It works without bank details too. A card order without an invoice shows "Pay by
  transfer instead: get the invoice" (a POST form carrying the page's token).
- `/pay?amount=12.50&communication=…`: a free-standing request. `amount` must be a number;
  `communication` at most 140 characters of letters, digits, spaces and `+ / - . , : ( )`;
  anything else → the page without them. A `description` is shown **only** when the link is
  signed by the belfry (`&sig=`, made with `belfry pay-link` or `POST /api/v1/pay-links` by an
  admin): Belfry never shows free text taken from an unsigned URL.
- No bank details set → `/pay?…` is 404.
- `POST /api/v1/pay-links {"amount"?, "communication"?, "description"?}` (admins) → 201
  `{"url"}`; `belfry pay-link --amount … --communication … --description …` on the server.
- Paid or ended orders show no bank details on `/pay/<order>`.

## 7. Not in this version

The export-and-erase run behind `erase_after_event` (the flag is recorded on the order and the
contact; nothing exports or erases anything yet).

Sponsor checkout (N passes in one order), partial payments, automatic refunds, other currencies
than the one in settings, Mollie, selling on a belfry that keeps its register in Odoo (it sells
through Odoo as before), the phone apps (they open the website).

### An invoice always comes with its PDF

Every order that has an Odoo invoice gets that invoice as a PDF by e-mail. The receipt of a card
order waits for the invoice and carries it. When the receipt had to leave first (Odoo slow or
down), it says "Your invoice follows by e-mail." and the paid invoice is mailed on its own, with
its PDF, once it exists. When an invoice exists but Odoo gives no PDF, the mail leaves with "The
PDF of your invoice follows in a separate e-mail.", the order is flagged `invoice_pdf_missing`,
and the tick asks Odoo again (mail kind `invoice_pdf`, given up after 3 days) and mails the PDF
alone; the flag is cleared then.

## 8. Not tested against the real services

Everything above runs against fakes in the tests. Unproven until tried live:

- Odoo Online over JSON-2: the invoice PDF (`invoice_pdf_report_id`, made by
  `account.move.send.wizard` with `sending_methods: []`, read from `ir.attachment.datas`), the
  `account.payment.register` and `account.move.reversal` wizards with these contexts,
  `payment_reference` filled in at posting (needs the journal's communication standard set to
  Belgian for `+++…+++`), the company scoping of the pick-lists, `price_include` on taxes.
- Stripe: the session form fields, `Idempotency-Key`, expiring a session, the restricted key's
  permissions, the events' exact shape.
- VIES's REST answer for a number and when a member state is down.
- Odoo's refusal of a non-conforming `vat` (base_vat) coming back as a 4xx over JSON-2 (the
  fallback to `company_registry` / the note relies on it), `company_registry` existing on
  `res.partner` in that Odoo version, the note printing on the invoice PDF, `=ilike` on
  `res.country.state`, and whether an automatic fiscal position remaps the explicit
  `tax_ids` Belfry sends for a foreign contact.
- The product for event tickets (§10): `product.product` created over JSON-2 with `name`,
  `type: "service"`, `sale_ok`, `purchase_ok`, `list_price`, `taxes_id: [[6, 0, []]]` (Odoo 19:
  `type` is the field; older versions used `detailed_type`); that a user without the right
  gets a 4xx (403); that a search on `product.product` by `name` / `type` / `sale_ok` /
  `company_id` works and leaves archived products out; an invoice line with an empty
  `tax_ids` staying untaxed (no default tax put back by Odoo).
- The browser key binding (Keycast patch 0022) and an EPC QR read by real banking apps.
- Reissuing an invoice (§14): see "What the fakes cannot prove" there.

## 9. Testing with testers: the test environment (2026-11-18)

Xavier: "for Stripe and Odoo, have two sections for test environment and production environment.
And there should be a role "tester" that should make use of the stripe test and odoo test."

**Environments.** Each order has `env`: `live` or `test`, fixed when it is made and stored on
the order (orders made before have none: live). Everything afterwards uses that order's
environment only: the Stripe key and session, the webhook, the Odoo invoice, the 15-minute tick
(each environment's open invoices read from its own Odoo), credit notes, reopening, mark paid,
the invoice PDF, mails.

| | Production (`live`) | Test (`test`) |
|---|---|---|
| Odoo URL, database, company, products, taxes, journals | param `belfry.sales.settings` (as before), `ACCOUNTING_*` fallback | param `belfry.sales.settings.test`, no fallback |
| Odoo API key | secret `odoo_api_key` (as before) | secret `test_odoo_api_key` |
| Stripe key, webhook secret | `stripe_key`, `stripe_webhook_secret` (as before), `STRIPE_*` fallback | `test_stripe_key`, `test_stripe_webhook_secret` |
| Webhook | `https://belfry.<domain>/hooks/stripe` | `https://belfry.<domain>/hooks/stripe/test` |

Shared: the currency, the bank details, the invoice reference prefix, the requests channel.
Secrets stay in `sales-secrets.json` (mode 600); the console shows set / not set and the last 4.
The test Odoo must be another URL + database than production's ("another database").

**Which orders are test orders.** An order is `test` exactly when the checkout's e-mail address
(lower-cased, trimmed) is the **proven** address (`res.partner.email`, never a pending one) of a
**tester** (docs/roles.md) who holds an active pass. Nothing in the request body or URL can ask
for test mode. A normal buyer is never affected by test settings.

**What a test order does and doesn't do** (test cards are public, so knowing a tester's address
must give nobody anything):

- It never creates a contact, never binds the signing browser key as a session, never returns
  `bunker_url`. The order's `partner_id` is always the tester's; `account` is the tester's only
  when the signing key is already an active session of the tester's account (then it behaves as
  any signed-in member's order), else `null`.
- On activation the pass opens on the tester's own account only, marked `belfry_test: true`,
  and only while that person still is a tester with that address (else the order stops,
  flagged `tester_gone`, and nothing opens). The product's role is not written (a tester's role
  never changes). Receipts and invoices go to the tester's address; every sales mail of a test
  order starts with "[TEST]" and a fixed line.
- A free product without a code waits for the confirmation link mailed to the tester's address,
  as for anyone; a 100% code opens the pass on the tester's account at once.
- The test Odoo never gets (or stores on the account) the tester's production Odoo contact
  (`belfry_odoo_partner`): each test invoice gets its own test contact.
- No places: test orders don't count in `left` / `sold_out` for real buyers, and a code's use by
  a test order goes in `test_used`, never `used` (a code still has to be valid for it).
- Paid orders need the test environment to be able to sell (the test Stripe key or the bank
  details; and, when a test Odoo is connected, its picks): else **409 `test_not_set_up`**,
  never a fall back to production. **A test Odoo is optional** (§11): without one a tester's
  order goes through Stripe's test mode (or a transfer an admin marks paid), gets a receipt and
  no invoice, and production's Odoo is never used for it.
- `pay: invoice` / transfer: the invoice is made in the test Odoo; "Mark paid" works as usual;
  the `/pay/<order>` page shows "Test order: no real money."

**Webhooks.** `/hooks/stripe/test` checks the test signing secret and takes only events with
`livemode: false`; `/hooks/stripe` takes `livemode: true` (and test-mode events only while
production's own key is a test key, as a belfry that tried Stripe before environments existed
had). An event for an order of the other environment answers `wrong_env` and changes nothing;
the wrong mode answers `wrong_mode`. Test events are deduplicated apart (`test:<id>`).

**API.** Every order answer (`POST /checkout`, `GET /checkout/<order>`, …) carries `"test":
true | false`: the buying page shows a banner when true. New error: 409 `test_not_set_up`.
Testers: 409 `tester` on `POST /admins` and `POST /member-roles`; `POST /whois` answers
`"testers"`.

**Console.** `/sales` lists test orders apart ("Test orders", a TEST mark) and products show
"N test" next to the places taken. `/plugins` says what the test environment still misses and how
many testers there are.

Not tested against the real Stripe test mode or a real test Odoo database (fakes only, as §8).

## 10. Event tickets (2026-11-19)

An event's ticket type with a price (a kind 30402 with a `price` tag, docs/checkin.md "Ticket
prices") can be paid through this checkout: by card or against an invoice, exactly like a
product. When the order is paid, the buyer is admitted to the event. Code: `ticketsales.py`;
tests `tests/test_ticket_sales.py` (fakes only: §8 applies).

**The switch.** `/sales` → "Event tickets" → "Sell event tickets through the checkout"
(setting `tickets` in `belfry.sales.settings`; **off** by default). While off, a ticket
checkout answers 409 `tickets_off`, and a priced ticket stays what it was: settled between the
person and the hosts. A **tester's** order (§9: the checkout's e-mail is a tester's proven
address) goes through while the switch is off, provided the test environment can sell tickets
(else 409 `test_not_set_up`).

**What must be set** (per environment): Stripe or the bank details; and, when an Odoo is
connected in that environment, the VAT tax the sale uses (below). With no Odoo connected
nothing else is needed (§11). Missing → 409 `cannot_sell` (a tester's order: 409
`test_not_set_up`), whose `message` names what is missing and where in the console.

**The Odoo product a ticket is invoiced as is never what blocks a sale** (Xavier, 2026-11-20).
It is, in this order: the admin's pick, "Event tickets are invoiced as" on Plugins → Odoo
(`ticket_product`); the server's `ACCOUNTING_PRODUCTS` fallback (`ticket` or `*`); the one Odoo
product every Belfry product is invoiced as when they all share one. When none of these gives
a product, or the one they give no longer exists in Odoo (deleted or archived), Belfry makes
sure one exists (`salesodoo.ensure_ticket_product`), per environment:

1. the product it found or made earlier in this Odoo (setting `ticket_product_auto`), while it
   still exists;
2. else a product for sale of type service named exactly `Event ticket` (in the picked
   company or shared);
3. else it **creates** one: `product.product` with `name: "Event ticket"`, `type: "service"`,
   `sale_ok: true`, `purchase_ok: false`, `list_price: 0`, `taxes_id: []` (no default tax). The
   invoice line carries the ticket's own name ("<ticket> · <event>"), price and tax, so
   invoices look the same as with a picked product.

What it finds or makes is saved as `ticket_product` (and `ticket_product_auto`), so Plugins →
Odoo shows it selected under "Event tickets are invoiced as", with a line saying Belfry made
it. An admin's explicit pick always wins; picking "— Belfry's own “Event ticket” —" (nothing)
gives Belfry's own back. **When**: at the first ticket checkout that finds no product
(`ticketsales.prepare`, before the order is made), again with every ticket invoice (which
also checks that the product still exists: one read), and when an admin saves the Odoo
connection ("Check") or its picks. Opening a page or reading an event creates nothing. Saving
the connection with another URL or database forgets `ticket_product_auto` (another database
has other ids).

**If Odoo refuses to create the product** (its API key's user may not create products; Odoo
answers 4xx): the setting `ticket_product_refused` is kept, the checkout answers 409
`cannot_sell` with "Odoo did not let Belfry create the product “Event ticket” …: create a
service product in Odoo and pick it …", `can_pay` is false, and Plugins → Odoo says the same.
Odoo is asked again at most every 5 minutes at a checkout, and at once when an admin saves the
connection or the picks; a pick clears it. Odoo not answering (down) is no refusal: a card
order is taken, and the product is made with its invoice.

**The VAT taxes are never created by Belfry**, and only the one a sale uses is required:

- a ticket with a `vat` tag bought by a person needs "VAT for people (price includes it)"
  (`tax_included`); bought by an organisation it needs "VAT for organisations (on top)"
  (`tax_excluded`). The missing one is named in the refusal. `can_pay` asks for the people's.
- a ticket **without** a `vat` tag needs none: when the tax its buyer's kind would use is not
  picked, the invoice line carries no tax (`tax_ids: []`) and Odoo's total is Belfry's. When
  that tax is picked, it is used as before (next section).

**`POST /checkout`** takes `"ticket": "<the 30402's d tag>"` instead of `product`, e.g.
`"h9ptvr:day0128"` (the part before the first `:` is the event's d). Everything else is as in
§4: `name`, `email`, `pay`, `billing`, `erase_after_event`, `return_url`; the same answers
(`order`, `state`, `total`, `invoice`, `card_url`, `pay_url`, `hold_until`, `test`), the same
7-day hold, limits, mails, `GET /checkout/<order>` and `POST /checkout/<order>/pay`. The answer
carries `"ticket": "<d>"` and `"product": null`. Asking again with the same key, ticket and
address returns the open order (200), as for a product.

Errors, in the order they are checked:

| | |
|---|---|
| 422 `invalid` | both `product` and `ticket`, or `ticket` not a string |
| 422 `invalid` | `code` and `offer` together |
| 404 `not_found`, 403 `not_author`, 409 `not_approved` | `offer`: no such offer; the request does not prove its author; not approved (below) |
| 404 `unknown_ticket` | no such event, or no such ticket of it by one of its hosts (the rule `GET /events/<link>` shows tickets by) |
| 409 `event_over` | the event is cancelled or over |
| 409 `free` | the ticket has no price (it is taken with `/join`) |
| 409 `not_on_sale` | dated prices and none of them now, or a price tag that can't be read |
| 409 `currency` | the price is not in the sales currency (`EUR`): hours and own labels are never sold here |
| 409 `needs_application` | the ticket is `closed`: the hosts admit by application |
| 409 `tickets_off` | the switch is off and this is not a tester's order |
| 403 `members_only` | a members' ticket (or a members' event) and the key is no member or host |
| 409 `already` | this account holds a ticket of the event, or this key paid for another ticket of it |
| 409 `sold_out` | no place left |
| 404 `unknown_code`, 409 `code_used` | the `code` (or the offer's) is not for this ticket and this buyer; its one use is taken |
| 409 `test_not_set_up`, `cannot_sell` | as in §4, for tickets |

**Price.** The ticket's current price when the order is made (`price_at` rows, else `price`),
fixed on the order. VAT follows the ticket's `vat` tag:

- `["vat", "21"]`: the price is before VAT. 50 → net 50.00, VAT 10.50, total 60.50, for a
  person and for an organisation alike.
- `["vat", "21", "included"]`: the price includes it. 50 → net 41.32, VAT 8.68, total 50.00.
- On the invoice, a person's line is the total with the console's "VAT for people (price
  includes it)" tax, an organisation's line is the net with "VAT for organisations (on top)"
  (§4). The sums are made the way Odoo makes them, so an organisation paying a price that
  includes VAT can differ by one cent from the ticket's price (net rounded, then VAT on it).
- No `vat` tag: Belfry's total is the price, with no VAT in its own sum, as for a product
  whose VAT rate is 0. The invoice uses the console's tax for that kind of buyer **when it is
  picked** (they are never chosen per sale): for a person Odoo finds the VAT inside the same
  total; for an organisation Odoo adds it on top, so Odoo's total is higher, the order follows
  Odoo's for a `pay: invoice` order and is flagged `odoo_total` (a card order is paid at
  Belfry's total and flagged). When that tax is not picked, the line has no tax at all.
  **Hosts selling to organisations should state the VAT on the ticket.**
- The rate on the ticket is not checked against the rate of the Odoo taxes: when they differ,
  Odoo's total differs and the order is flagged `odoo_total`.

**Places.** A ticket with a `quantity` has that many places. Taken: the people who hold the
ticket in the event's group, plus the orders `pending`, `invoiced` or `paid` (not yet admitted)
for it. An order that expires or is cancelled frees its place. A tester's test order holds no
place, and the tester's admission (its 9000 carries `["test", "1"]`) counts for none.

**Paid → admitted.** At the point where a product's pass opens, the groups key publishes in
the event's group the same event a host approving an application publishes: kind 9000 with
`["h", "ev-<d>"]`, `["p", <the buyer's key>, "member"]`, `["ticket", "<ticket d>"]`,
`["paid", "paid"]`, `["a", <the event>]`, `["by", "checkout"]` (and `["e", <their open
application>]` when they had one). "Show my ticket" and the check-in QR work from that
(docs/checkin.md). Then the invoice and the payment on it, and the receipt, as in §5.

**A ticket gives the event only: no membership pass is made.** Who gets the ticket:

- a signed-in member or guest (the request is signed by their account's key): that account. A
  guest of other channels gets a guest pass of the event's group, as `/join` gives.
- a browser key nobody knows: what an event's guest gets (a contact, a guest pass of the
  event's group until 30 days after the event, an account in the signer named `guest-<n>`),
  made only now, with the browser key bound as its first session (`bunker_url` in the order's
  answer) and the address **unverified** (§3: `belfry_pending_email`; the receipt carries the
  confirm link; the sign-in by e-mail code proves it too). The address is also the guest pass's
  `event_email`: the event's own mails (reminder, cancellation) go there. A browser key that
  applied to this event before gets its ticket on that same guest.
- when the address is confirmed and belongs to another account already: **everything** the
  temporary guest has moves to that account's key (since 2026-12-24; before, one order only):
  each event ticket it holds, bought, given, free or picked with a pass (a new 9000 for each), and
  all its orders, also open and ended ones, so that a late payment admits the account that is
  left. The temporary guest is closed and leaves the groups. A contact with that address and **no
  active pass** (last year's guest) gets its account back for it, with the key it had and none of
  its old sessions. Not when its key is not here (they held their own), nor when a pass of
  theirs was ever closed by an admin or a steward, or for money (a refund, a chargeback): then the
  account they bought with stays and takes the address, and in the second case their orders are
  flagged `address_of_removed`, with the earlier contact's name in the console.
  Where both hold a ticket of one event, **the better one stays**: a paid one before a free one,
  else the dearer by list price before VAT, equal: the account's own; the order of the other is
  flagged `already_admitted`. A ticket the guest no longer held is flagged `pass_closed`. A
  check-in made as the guest does not move.
- a tester's test order: the tester's own account only; nothing is created, no key is bound.

**Ended unpaid**: nobody is admitted, the place is free again (credit note as in §5 when it had
an invoice). **Paid after it ended**: reopened and admitted (flags `paid_late`, `oversold`;
`event_over` when the event is over or cancelled by then: refund by hand).

**A refund after admission** (the invoice credited in full in Odoo): the person is **not**
taken out of the event. The order is flagged `refunded_admitted` in the console; a host removes
them from the event if they shouldn't come. Other flags: `already_admitted` (the person held a
ticket of this event before this order was paid: refund one).

**`GET /events/<link>`** (docs/checkin.md): each ticket has `left` (places, counting the
orders that hold one; null when unlimited), `can_pay` (this viewer could buy it through the
checkout now: priced, on sale, in the sales currency, not `closed`, places left, the event not
over, allowed for them when it is members-only, tickets can be invoiced (Odoo connected, the
a way to pay; and with an Odoo connected: the tax a person's invoice needs picked when the
ticket states VAT, and Odoo did not refuse to let Belfry make the product), and the switch is on
**or** the viewer is a tester with the test environment set up; without a viewer: the switch)
and `checkout_url` (below; null when `can_pay` is false or no template is set).
`needs_payment` is unchanged. `POST /events/<d>/join` on a priced ticket stays 409 `payment`,
with `"checkout": true` in the body when `can_pay` is true for the caller.

**Where people buy tickets** (`checkout_url`, `/sales` → "Event tickets"): a template for the
page of the community's website that runs the checkout, e.g.
`https://opensourcevillage.org/tickets?event={link}&ticket={id}`. Checked when saved: `https`,
the host is the belfry's own domain or a subdomain of it (no port, no user info, no fragment),
at most 500 characters of URL characters, and no placeholder other than `{link}` (the event's
address: its slug, else its d) and `{id}` (the ticket's d tag), neither of them in the host.
Both are URL-encoded when filled. When set, the public page `https://<domain>/events/<link>`
makes each ticket whose `can_pay` (without a viewer) is true a link to the filled address, and
when every ticket of the event has a price its main button ("Get tickets") goes to the first
of them; otherwise the page is as before. The page never shows anything from the request URL.

**A ticket against a contribution** (offers for tickets; tests `tests/test_ticket_offers.py`).
A community that sells its passes as tickets takes requests on them the way §4 takes them on
products:

- `POST /offers {"ticket": "<the 30402's d tag>", …}` instead of `product`. The ticket must be
  one the checkout could sell: 404 `unknown_ticket`, 409 `event_over`, `free`, `currency`,
  `needs_application` (the rules above). It need **not** be on sale now, and the switch need
  not be on: a request can be made before sales open. `"kind": "sponsored"` marks a request
  for a sponsored pass (shown as such in `GET /requests`, the console and the activity's
  stats; nothing else differs).
- The thread's title, unless the person gave their own (`title`, §4): "<name>: <percent>% off
  <ticket> · <event>", followed by ", <date>" when the event is on one day (written as the
  event's page writes dates). Its tags: `["offer",
  id]`, `["ticket", <d>]` (instead of `product`), `["percent", n]`, `["p", key]`,
  `["offer-kind", "sponsored"]` when it is one, and the admins' buttons.
- The offer keeps `ticket` and `event` (the event's d); `GET /offers/<id>` gives them with
  `event_link` (the event's slug, else its d) and `kind`.
- **Approved**: the same personal code as for a product (the requester's key and address, one
  use, the approved percent), for **that ticket alone**. The mail names the ticket and the
  event; its button opens the thread (the website's own page when the channel was handed over).
- **`POST /checkout` with `ticket`** takes that `code`. Any other code (a product's, one for
  any product, another ticket's, someone else's) is 404 `unknown_code`, as a wrong code is for
  a product. Or `"offer": "<offer id>"` instead of `code`: the server uses the approved offer's
  code itself. Allowed when the request proves the offer's author: the NIP-98 key is the key
  that made the offer, **or** the header `X-Thread-Key` carries the key of the offer's own
  thread link (requests.md §2). Else 403 `not_author`; 404 `not_found` for no such offer; 409
  `not_approved` (waiting, or declined); 409 `code_used` once an order holds it; 422 `invalid`
  with `code` too. An offer for another ticket: 404 `unknown_code`.
- The percent is taken off the ticket's price as this buyer is invoiced: for a person off the
  total with its VAT, for an organisation off the net, the VAT on top of what is left (50 +
  21% at 50% off: net 25.00, VAT 5.25, total 30.25 for both).
- **100%**: nothing to pay; the order is active at once and the person is admitted, exactly as
  a 100% code opens a product's pass: no confirmation mail first, a new person's address stays
  unverified until its link or a sign-in proves it. It goes through **while the switch is off**
  (nothing is sold). Below 100% the switch and `cannot_sell` apply as for any ticket.
- The admission's 9000 carries `["paid", "offer"]` when the offer covered all of it, `["paid",
  "paid"]` when something was paid. Nothing reads the tag's value to decide: holding the
  ticket (the 9000 with its `ticket` tag) is what "Show my ticket" and the check-in go by.
- An approved offer takes a place like any order: 409 `sold_out` when none is left (the
  approval is not used up by that). A tester's order with it is a test order: no place, none
  of the code's real uses.
- The order keeps `offer` (the offer's id), also when the code was typed.

Not in this version: several tickets in one order, codes for tickets made by hand in the
console (only an approved offer's), `POST /codes/check` for a ticket, a ticket that also gives
a membership pass (a two-week ticket giving a village pass for its dates is an open question),
removing someone automatically on a refund, tickets in the phone apps (they show the server's
message), tickets on a belfry that keeps its register in Odoo (`REGISTER=odoo`; not to be
confused with a belfry on its own register that has no Odoo connected for invoices: §11).

## 11. Without Odoo (2026-11-20)

Most belfries have no Odoo. The checkout works without one, for **event tickets and for
products (passes) alike**: the order machinery is the same, so both were done. Per environment:
an order is `books: "odoo"` when its environment had an Odoo connected (URL, database and key)
when the order was made, else `books: "none"`; fixed on the order (orders made before this
existed are Odoo's). Connecting an Odoo later changes nothing for the orders already made.

**What can be sold.** `can_sell` (and a ticket's `can_pay`) needs only a way to pay: the
Stripe key of that environment, or the bank details. `ticketsales.missing` then asks only for
"connect Stripe … or set the bank account". The switch "Sell event tickets through the
checkout" still decides for tickets.

**An order without Odoo** goes `pending` → `paid` → `active` (or `cancelled` / `expired`):
never `invoiced`, no invoice, payment or credit-note step, and nothing ever asks an Odoo.

- `POST /checkout` answers as in §4 with `invoice: null` throughout and a new field
  **`reference`**: the order's own reference, `ORDER XXXX-XXXX` (from the order id). It is the
  communication of a bank transfer and the reference on the receipt.
- `pay: card` → a Stripe Checkout session from Belfry's total (as a card order with Odoo).
  `checkout.session.completed` at the environment's hook → paid → the pass opens / the buyer is
  admitted. Signature, deduplication on the event id, the amount / currency / reference check,
  `paid_twice`, `paid_old_amount`, `stripe_mismatch`: all as in §5.
- `pay: invoice` (the API's word for "by bank transfer") → the order waits (`pending`); a
  mail "How to pay for your …" goes to the address (amount, the reference as the
  communication, until when the place is held, the cancel link) and `pay_url`
  (`/pay/<order>`) shows the bank details and the EPC QR with the reference as the
  communication. **Nothing reconciles a transfer: an admin marks the order paid** in the
  console ("Waiting for a transfer" lists these orders too, with the reference and "No invoice
  (no Odoo)"; reason required, the admin's name recorded). With no bank details: 409
  `no_transfer` (also from `POST /checkout/<order>/pay`).
- A card order with no Stripe key (bank details only) is a transfer order: same mail, same
  page. A card order's `/pay/<order>` offers "Pay by transfer instead" when bank details are
  set; the card session stays valid.
- **Money safety**: an order becomes `paid` only by Stripe's verified event for it or by an
  admin's "Mark paid" / "Reopen and mark paid". Nothing else marks one paid.
- **Receipt.** When the order is active the buyer gets Belfry's receipt by mail (never called
  an invoice, no PDF): "Receipt ORDER XXXX-XXXX, from <community>", the event and the ticket
  (or the product), the discount when there is one, the amount ("€50.00 + 21% VAT €10.50 =
  €60.50" when the ticket or the product states VAT, else the amount alone, with no word
  about VAT), "Paid by card on <date>" / "Paid by bank transfer on <date>", and for an
  organisation "Billed to: <name>, VAT / tax id <number>, <address>". The community is named
  as the mails name it; Belfry holds no legal details of the community (company number,
  address), so the receipt says nothing about them. The confirm-your-e-mail link rides in it
  as in §3. Subject: "Your <name>: receipt".
- **Billing and organisations.** The billing fields are accepted and stored as in §4 and
  printed on the receipt. **Nothing is validated beyond the format checks**: the VAT number
  of an EU organisation is **not** sent to VIES (there is no invoice to put it on; `vies_down`
  and `invalid_vat`-by-VIES never happen), `vat_valid` stays false. The amount follows the
  same rule as with Odoo: a person pays the price with its VAT in it, an organisation the
  price plus VAT (a ticket: as its `vat` tag says, §10). A receipt is not a VAT invoice: an
  organisation that needs one asks the community.
- **Hold, reminder, expiry**: as in §5 (7 days, one reminder 2 days before, then `expired`;
  the code's use and the place come back). No credit note. **Paid after it ended**: reopened
  (`paid_late`, `oversold`, `event_over`), by a late Stripe event or by "Reopen and mark paid".
- **Codes and offers**: unchanged; 100% opens at once and needs nothing set.
- **Refunds.** Belfry moves no money and, without Odoo, can't see a refund. The admin refunds
  by hand (in Stripe, or by transfer) and then presses **"Mark refunded"** on the order in
  the console (reason required; only on a paid order without Odoo): a pass closes (flag
  `refunded`); a ticket's holder stays in the event and the order is flagged
  `refunded_admitted`, as a full credit note does with Odoo (§10). Stripe's refund events are
  not read.
- **Testers** (§9): each environment is asked apart. Production with Odoo and a test
  environment with only Stripe's test key works (test orders get a receipt, production's Odoo
  is never used), and the reverse too. With neither a test Stripe key nor a test Odoo, the
  shared bank details alone make the test environment able to sell: a tester's order is then
  a transfer order an admin marks paid (no money moves).
- **Console.** `/sales` says "No Odoo connected: nothing is invoiced…", lists the transfer
  orders under "Waiting for a transfer", shows the reference where the invoice number would
  be, and offers "Mark refunded". Plugins → Odoo says it is optional.

What still needs Odoo: an invoice (number, PDF), VIES, the reconciliation of bank transfers,
booking payments in a journal, noticing a refund by its credit note.

**Changed for belfries without Odoo**: a product with a price that was `cannot_sell` before is
now sold as soon as a Stripe key or the bank details are set (`GET /products` → `can_sell:
true`). Nothing changes for an environment with an Odoo connected.

## 12. The steps of an offer in kind (2026-12-07)

`POST /offers` `percent` is one of **25, 50, 75, 100** (the owner, 2026-12-07: one step per
volunteer shift, 1 shift 25 % up to 4 shifts a free pass; this replaces 20, 40, 60, 100, the
rule of 2026-12-05). 20, 40 and 60, the steps of before, are still accepted, and an offer made
at one of them is approved at it. Anything else: 422 `invalid`. Without `percent` an old
caller gets 50.
The card's buttons in the chat are what was asked (primary), the two steps nearest to it, and
Decline (ids `offer-<n>`, `offer-no`); the console and `POST /offers/<id>/decide` take 0 or
any amount from 20 to 100. `label` also takes `stay` (a place to stay offered to a villager),
shown as "Place to stay".

## 13. Several tickets, grants, a place to stay (2026-12-05)

`docs/stays.md`. In short: `POST /offers` takes `tickets` (1 to 14 ids) instead of `ticket`; an
approval is a list of grants, used at `POST /checkout` by the author with no code typed (the
key that made the request, or an account proven with its address; `offer` still works, and so
does the mailed code of a single ticket or product); `GET /events/<link>` and a signed
`GET /products` show `discount` on what a grant covers; `label: "stay"` with `place` and `days`
is a place to stay, worth what the sales setting `stay_reward` says (409 `stays_off` without
it), and approved its author becomes a member and the steward of a private group named after
the place. A code may now be for a set of tickets (`tickets` on the code's row): only a
host's reward makes one.


## 14. Reissuing an invoice (2026-12-07)

An invoice that was sent is never edited. When one is wrong, an admin reissues it: Odoo gets a
credit note that cancels it and a new invoice, and the buyer is mailed both, after the admin has
seen an example of that mail (SRV-71). First use: three invoices of people that charged VAT
twice (the line carried the price with VAT in it and the tax picked was one Odoo adds on top:
73.21 invoiced for 60.50 paid; new invoices are right since e1a6563).

**In the console** (belfry.<domain>/sales, the order's row; admins only, csrf, fixed messages):

1. **Reissue invoice…** opens what it will do (a credit note and a new invoice in Odoo, no mail
   yet) and asks what was wrong: "VAT was charged twice" or "Another mistake". The form names
   the invoice it is about: sent twice, the second is refused (`reissue_changed`).
2. After it ran, the row shows `replaces <old> → credit note <cn> → <new>` and two buttons.
   **Send me an example** mails the signed-in admin's own address, as often as wanted.
   **Send to the buyer** is disabled, and refused by the server, until an example of THIS
   order's mail has left; it asks to confirm, and works once.
3. When a step failed half-way the row says how far it got and offers **Continue the reissue**.

`POST /console/sales/reissue` with `id`, `do` = `run` | `example` | `buyer`, and for `run` the
invoice's `number` and `why` (`vat_twice` | `mistake`).

**In Odoo** (`salesodoo.reissue(svc, order, notify=, by=, why=, expect=)`), for an order that is
`invoiced` (not paid yet) or `active`, of either environment (a test order: the test Odoo):

1. Odoo is asked about the current invoice. It must be posted, have no credit note, and have
   **no payment on it** (`payment_state` `not_paid` and nothing reconciled). Otherwise nothing
   is made and nothing is written.
2. A full credit note through Odoo's reversal wizard, reason "Replaced by a corrected invoice",
   posted. It must close the invoice: Odoo reconciles the two when it posts the credit note;
   when it did not, Belfry reconciles their open receivable lines; when the invoice is still
   open after that, the reissue stops (`not_reconciled`) until an admin reconciles them in Odoo.
3. The order's invoice round goes up by one, the old invoice goes to `history` (`credited`),
   and the new invoice is made and posted by the same code as any invoice today, with the
   round's ref (`<prefix><order>-<round>`) and for the same Odoo contact as the old one.
4. The order points to the new invoice (`invoice`: move, number, communication) and records
   `reissued`: a list of `{at, by, why, round, old_number, credit_number, new_number,
   old_move_id, credit_move_id, new_move_id, old_gross, new_gross}`, and later the mails:
   `examples_asked`, `example_asked`, `example_by`, `example_sent`, `buyer_asked`, `buyer_by`,
   `buyer_sent`. No address is kept there. `odoo_total` is cleared when the new total is what
   was paid (a paid order; its `total` never changes) or what Belfry computes for the order (an
   unpaid one, whose `total` follows the new invoice as it followed the old).
5. A paid order (by card, or marked by an admin) has its payment booked on the NEW invoice by
   the usual step (`register_payment`: the journal picked for cards or for the rest; retried by
   the tick), or stays flagged `payment_not_booked` when no journal is picked. An unpaid order
   keeps waiting for its transfer, now for the new invoice; its open card link, which named the
   old invoice and its amount, is expired.

The tick leaves an order alone while its invoice is being replaced: the credit note closes no
pass and takes nobody out of an event.

**The mail** (kind `invoice_reissued`, through the outbox): subject `Corrected invoice:
<product>` (no invoice number; the owner, 2026-12-09), one paragraph ("Your invoice <old> for
"<product>" charged VAT twice by our mistake. Attached: the credit note <cn> that cancels it, and
the correct invoice <new> for your records. No action needed. It's already paid."; for
`mistake`: "had a mistake"; not paid yet: "To pay: <amount>." and how, instead of the last two
sentences), then the community's own closing line when the sales setting `mail_closing` (one
line, 200 characters) is set, with both PDFs attached, named `Credit note <cn>.pdf` and
`Invoice <new>.pdf`. Never without both: while Odoo has no
PDF of one of them the mail waits and is tried again, like `invoice_pdf`. The example is the
same mail with `[Example] ` before the subject, to the admin's address only
(`notify="admin:<address>"`); the buyer's goes to where the order's invoices go
(`notify="buyer"`). A test order's are marked `[TEST]` as its other mails. Mailing is a step
of its own (`salesmail.reissue_notify`): it never redoes anything in Odoo.

**Idempotent.** What is under way is on the order (`reissue`: the old invoice, the step, then
the credit note); each step first looks for what it made (the credit note by the invoice it
reverses, the new invoice by its ref). A run that stopped anywhere is continued by the next one
and never makes a second credit note or a second new invoice; a repeat after it is done makes
nothing. Odoo not answering changes nothing that the next run does not pick up.

**Refused**, with nothing made: an order without Odoo (`books: none`), one with no posted
invoice, one that ended or whose pass closed, an invoice with a credit note already, and an
invoice with a payment on it in Odoo, in full or in part. That last one is never guessed: an
admin first takes the payment off the invoice in Odoo (and deletes it, or books it on the new
invoice by hand afterwards: a payment left "outstanding" in Odoo plus the one Belfry books on
the new invoice would count the money twice).

**What the fakes cannot prove** (not run against a real Odoo):
- `account.move.reversal` created with `reason` and `journal_id` and the context
  `active_model` / `active_ids` / `active_id`, then `refund_moves`, answering an action whose
  `res_id` is the draft credit note (else it is found by `reversed_entry_id`); `action_post`
  on it. The same calls as the credit note of an order that ended unpaid.
- That posting a credit note made this way reconciles it with its invoice (Odoo 17 and later
  do, in `_post`), leaving the invoice `payment_state: reversed` with `amount_residual` 0. The
  fallback: `account.move.line` searched by `move_id in [invoice, credit note]`,
  `account_id.account_type = asset_receivable`, `reconciled = false`, then `reconcile` on those
  ids over JSON-2 (and that its answer can be returned).
- That an invoice with part of a payment says `payment_state: partial` (or `in_payment` /
  `paid`) and a lower `amount_residual`, which is what the refusal reads.
- The credit note's PDF: fetched like an invoice's (`invoice_pdf_report_id`, made by
  `account.move.send.wizard` with `sending_methods: []` for the credit note's move).
- `partner_id` read from the old invoice as `[id, name]`.
- `account.payment.register` on the new invoice, as for any invoice.

## 15. Stripe in an Odoo journal (2026-12-08)

Asked by the owner on 2026-12-08 (SRV-72…SRV-76). Built against fakes; **never run against a
real Stripe account or a real Odoo** (see "Not verified" below). Code: `stripesync.py`, the pages
in `plugins.py`, tests `tests/test_stripe_sync.py`. The design follows what
github.com/commonshub/chb learned doing the same for Commons Hub Brussels.

The owner's decisions (2026-12-08): Odoo is a safe store, so who paid goes there; contacts are
made unless the admin opts out; the test environment has its own sync page, "a safe space to
experiment"; everything in the Stripe account is synced, also when the account is shared with
other projects; one journal for the sync and for card payments; synced "every hour and at each
payout / new tx".

**The pages** (belfry.<domain>/plugins/stripe; admins only, csrf, fixed messages):

- `/plugins/stripe`: a summary and no form. Per environment (Production, Test) two rows with
  their state: "Keys" and "Odoo sync".
- `/plugins/stripe/live` and `/plugins/stripe/test`: that environment's restricted key and
  webhook signing secret (the form that was on the main page; `POST /console/plugins/stripe/{env}`
  is unchanged and now returns here).
- `/plugins/stripe/live/odoo` and `/plugins/stripe/test/odoo`: that environment's sync. It has
  no connection of its own: it uses the Odoo plugin's (`salesodoo.client_for(svc, env)`) and
  says "Connect Odoo first" when there is none. No environment variable is added. The page
  shows counts, dates and the journal's name, never who paid.

`POST /console/plugins/stripe/{env}/odoo/{what}`, `what` =

- `journal` (`journal`, `since`, `partners`): the journal by its name as the autocomplete shows
  it ("Name (CODE)", bank journals of that Odoo), the day to sync from (not in the future), and
  "Create contacts in Odoo" (ticked by default). An empty `journal` clears the pick: the sync
  is off and `card_journal` stays as it is;
- `create` (`name`, at most 60 characters): a bank journal with that name, made only on this
  press; Odoo derives its code; a journal that has the name already is picked instead. Refused
  when the Stripe account's currency is not the Odoo company's;
- `confirm` / `cancel`: see "One journal";
- `preview`: reads Stripe and Odoo and keeps what a run would add (a count, by kind, the first
  and last day, a total, what would be left out and why, and how many payments did not come
  from this belfry's checkout). Makes nothing, no contact either;
- `run` ("Sync now"; `checked` for the first one): refused (`no_preview`) until a preview of
  the same journal, cutoff and Stripe account was made. The **first** run of an environment is
  refused (`check`) without the ticked box "I checked in Odoo that a payment registered in
  this journal waits in an outstanding account…": the double count below is not verified;
- `switch` (`on`): "Keep in sync". Refused until one run by hand has been made.

**One journal.** The journal the sync fills is also the one card payments are registered in
(`card_journal`, read by `salesodoo.register_payment`, which is unchanged), so Odoo can match a
payment with its line. A pick that changes `card_journal` is kept aside (the Store's
`pending`) and the page asks, naming the journal, and the one card payments are booked in
today when there is one: "From now on the card payments of new orders are registered in it
too". Only `confirm` saves both. Orders paid before are not touched (nothing is booked back).
On Plugins → Odoo the card journal is then shown as text with a link here, and saving the
other picks there keeps it.

**Settings** (per environment, in `ODOO_KEYS`): `stripe_journal`, `stripe_journal_name`,
`stripe_account` (the Stripe account the journal's lines come from, set at the first run),
`stripe_sync` (default off), `stripe_sync_since` (saved when the journal is picked or made: the
first of that month when the admin gave no day; never worked out again, so a new month does not
move it), `stripe_no_partners` (default false: contacts are made), `stripe_odoo` (which Odoo
database the journal was picked in: a hash of its URL and database name). The state of the sync (the preview, the last run's counts, a cause, the `due` mark)
is the Store's table `stripe_sync`: counts, dates and fixed words only. Picking another journal
turns the switch off and forgets the account and the preview.

**The journal is the one that was picked, or nothing is written.** A journal's id means nothing
in another database. Before every preview and run the journal is read again: when the Odoo
connection is another database than at the pick (`stripe_odoo`), or the journal under that id
is gone or is no bank journal any more, the pick is forgotten (the switch off, the preview and
"first run done" cleared). The reason is kept in the Store (`forgotten`) and shown on the sync
page and on the summary ("Needs attention: turned off, pick the journal again") until a
journal is picked again, and the admins are mailed once when the switch was on
(`odoo_changed`). The same journal renamed in Odoo, or with another code, is not a change: its
new name is kept and the sync carries on. Saving another URL or database on Plugins → Odoo
forgets the pick at once, with the same notice on the page.
`card_journal` is left as it is in both cases. A pick waiting for its confirmation is
confirmed only while that journal still has that id and that name in that database.

**One run at a time.** A run takes its environment's row in the Store's `stripe_sync_runs`
(one statement) with a token of its own, and gives a sign of life before every lot. A second
press, the tick, or a journal change meanwhile answers "A sync is running" at once, and the
page shows "A sync is running since …". Only a run that gave no sign of life for 30 minutes is
taken for dead (after a restart the page can say "running" that long). A run that finds it
lost its row to another one stops at once, writes no state, and frees nothing: only the owner
gives the row back.

**What a run does in Odoo** (standard records over JSON-2, no module):

1. `GET /v1/account`: the key's account. Another account than `stripe_account` stops the run
   (`wrong_account`); another currency than the company's stops it (`currency`).
2. `GET /v1/balance_transactions` from the cutoff (midnight in `DIGEST_TZ`), `expand[]=data.source`,
   100 a page, a 429 retried. A press reads from the cutoff; the tick reads from 35 days before
   the newest transaction it has synced, so a refund or a dispute Stripe adds late is found.
   Everything in the account is taken, whoever's checkout made it.
3. Each balance transaction is one `account.bank.statement.line` in the journal, dated that day
   in `DIGEST_TZ`, with `unique_import_id` `stripe:<account>:<transaction>` (as Stripe writes its
   ids: they are case-sensitive). Amounts are Stripe's smallest units turned into the
   currency's own decimals (none for JPY and the other zero-decimal currencies, three for
   KWD, BHD, JOD, OMR, TND), exactly, never a division by 100:
   - `charge`, `payment`, `refund`, `payment_refund`: the **gross** amount, and a second line
     `…:fee` of minus Stripe's fee when there is one (a refund gives the fee back: a plus);
   - anything else (`payout`, `stripe_fee`, `adjustment`, a dispute…): one line at the **net**
     amount.
   The label (`payment_ref`) is the invoice number and "order <id>" when the payment was made by
   this belfry's checkout (salesstripe puts both in the payment's metadata), "Stripe payout
   <day>" for a payout, else Stripe's description, else the customer's name, else "Stripe
   <type> <source id>". `narration` is JSON: the account, the transaction, its type, amounts in
   cents, the source id, the order, and for a payment `customerName` and `customerEmail`.
4. **Contacts** (unless `stripe_no_partners`): a payment's line gets `partner_id`: the belfry
   order's own Odoo contact when the order has one; else the oldest contact whose e-mail is
   exactly the payer's (case ignored); else a new one, with the name and the address only.
   Never matched by name (two people with one name would get each other's payments), and a
   payment without an address gets no contact. Fee and payout lines have none. With a Stripe
   account shared with other projects, **their customers become contacts in this Odoo too**.
5. Before anything is made, every import id is looked up in Odoo (200 at a time). One that
   exists is left as it is (never rewritten, never deleted); one that exists in another journal
   is counted ("already in another journal"). Each lot is looked up **again right before it is
   made**, after its contacts and after the run's sign of life: the sync does not rely on Odoo
   refusing a second line with the same id (the tests' Odoo accepts duplicates, and none is
   made).
6. A line dated on or before the company's lock date (`fiscalyear_lock_date`, `hard_lock_date`)
   is not made and is counted; the cutoff does not move, so it is due again when the accountant
   reopens.
7. Lines are made 100 at a time; when Odoo refuses a hundred they are made one by one and the
   refused ones are counted. Until Odoo has taken a first line they go one at a time, and
   contacts are made lot by lot for the lines about to be made: an Odoo that refuses every
   line stops the run after three (`odoo_refused`: a failed run, the first-run box is asked
   again, at most three contacts were made). A line Odoo refuses while others go in, or that
   is the only one left, is **that line's failure, not the run's**: the run succeeds, the line
   is counted and named by Stripe's transaction id in the last run ("Refused by Odoo, tried
   again at each sync"), and it stays due. The tick tries it again for 35 days after the
   newest transaction; a press always does. Odoo not answering stops the run, and nothing
   more is made for ten minutes (`settling`): Odoo may still be writing the lot it did not
   answer for. More than 50,000 transactions since the cutoff is refused (`too_many`), never
   cut.

**By itself.** Nothing runs after a deploy, and with the switch off the tick asks nothing of
Stripe or Odoo. `sales.tick` (every 15 minutes) syncs an environment whose switch is on, whose
journal is picked, whose Odoo is connected and that was synced once by hand: **once an hour**,
and at the next tick after Stripe's webhook was heard for that environment. The webhook sets a
`due` mark in the Store (it survives a restart; one mark, one sync) for any event with a valid
signature and the environment's `livemode`, also of a type the checkout ignores, to which it
keeps answering 200 `ignored` at once; it never syncs inside the request. The checkout's two
events are sent already; to sync right after a payout or a refund the admin adds `payout.paid`
and `charge.refunded` to the same webhook at Stripe (the environment's page says so).
The mark is set after the event was handled and can never change the hook's answer (an error
there is logged by its type only). A webhook heard while a run is going keeps its mark.
A failure is kept as a cause shown on the page with "Try again". What passes by itself (Stripe
or Odoo not answering, a run still going, the ten minutes after Odoo went silent) is tried
again at the next tick, then after 30 minutes, then every hour. A refusal (the key's rights,
another account, Odoo refusing) is tried once more at the next tick, then every 6 hours. The
admins are mailed by the tick only (a press mails nothing), when the same cause was met at
**two tries in a row**, and at most **once a day per cause**: one timeout, or a connection that
comes and goes, mails nobody. "A sync is running" and the ten minutes' wait are never mailed. An unexpected error is shown and
logged in fixed words and by its type, never with its message.

**The Stripe key.** Checkout needs Checkout Sessions: Write, as before. The sync also needs
Read on Balance, Balance transaction sources, Charges and Payouts; the environment's page says
so. With a key that lacks them the sync stops (`rights`) and the checkout is not touched
(tested).

**Personal data.** Who paid goes to Odoo only (the line's note, label and contact). The Store,
the log, the admins' mail and the console's pages hold counts, dates and fixed words.

**Not in this version:**

- Statements. Lines are made without one, which Odoo allows. Closing a statement on each
  automatic payout (chb's model) is a later change, once the lines are proven right.
- The counterpart account of each line (chb rewrites it by category) and reconciliation: left
  to Odoo.
- A comparison of Stripe's balance with the journal's; a count of the contacts a run would
  make, in the preview.
- An account in another currency than the company's; several Stripe accounts in one journal.
- A lot Odoo answers with a server error every time stops the run at that lot each time (only
  a refusal, a 4xx, is tried line by line): it shows as "Odoo did not answer" until fixed.

**Not verified** (no test Stripe key with these rights and no test Odoo were at hand; the first
real run is in a test environment, and in production stays a preview until the owner's word):

- the exact names of the restricted key's permissions, and that `GET /v1/account` and the
  expanded `source` (with `billing_details`) answer with them;
- `account.bank.statement.line.create` over JSON-2 with `vals_list`, that `unique_import_id` and
  `partner_id` are writable there and `unique_import_id` searchable, and that Odoo 19 derives a
  bank journal's code when none is given;
- that Odoo refuses a second line with the same `unique_import_id`: the sync does not need it;
- **the double count**: what Odoo does with a payment registered in this journal when the
  journal has no outstanding receipts account. If it books it on the bank account at once, the
  synced line counts the money twice. The first run asks the admin to have checked this.

## 16. Extra passes to give away (2026-12-12)

A buyer pays once for their own ticket and for extra passes they give to other people. Once
the order is paid, each extra pass is a single-use invitation link. Code: `gifts.py`; rule
EV-71.

### Buying

`POST /api/v1/checkout` (NIP-98, as in §10) takes, next to `ticket` (the buyer's own):

```json
{"ticket": "<30402 d>", "name": "…", "email": "…",
 "items": [{"ticket": "day", "count": 2}, {"ticket": "<30402 d>", "count": 1}]}
```

- `ticket` of an item: a ticket's `d` tag, or `"day"` = any one of the sales setting
  `day_tickets`, picked later by whoever uses the link. Without `day_tickets`: 409
  `no_day_tickets`. The day tickets on sale must all have the same price, else 409
  `day_prices`; an "any day" pass is sold at that price.
- `count` 1 to 50 per item, at most 50 extra passes in all; the same ticket twice adds up.
  Anything else: 422 `invalid`. `items` with a `product` instead of a `ticket`: 422 `invalid`.
- Never with a discount: `items` with `code` or `offer`, or when the buyer's own approved
  request would cover the ticket (§13), is 422 `items_with_code`.
- The tickets named in `items` are of one event: 422 `items_event` otherwise (`"day"` passes
  go with any).
- An extra pass is checked as on sale (409 `not_on_sale`, `unknown_ticket`…) but takes **no
  place**: places are taken when a link is used. The buyer's own ticket takes its place as
  before.
- The order has **lines**: the buyer's own ticket, then one per item, each at its ticket's
  price rules of now, with its own VAT; the order's total is their sum. Stripe Checkout gets
  one line item per line ("2 × Day pass (any day)"); an Odoo invoice one invoice line per line
  (the "Event ticket" product, quantity = count); without Odoo the receipt lists the lines. A
  transfer works the same.
- The answer, and `GET /checkout/<order>`, gain
  `items: [{ticket, count, unit, vat, total}]` (the extra lines, in euros).
- `POST /checkout` takes `client_id` (docs/retries.md): a repeat gets the first answer (an
  answer that carries a session runs again and finds its own order).

### The links in the event's answer (2026-12-26, EV-120)

`GET /events/<link>`, signed, gives the viewer `me.gifts`: the entries of `/site/me`'s `gifts`
(docs/website-accounts.md) for this event, on the viewer's account or signed by their key. Absent
when there are none. A link is worth a ticket: an app never logs it nor shows it to anyone else.

A total before paying: a line is `count` × the ticket's price for one, VAT added and rounded **per
ticket** for a person. An app may show that sum, and makes the order only when the person presses
Pay; when the answer's `total.gross` differs, it shows that one and asks again.

### Passes to give away only (2026-12-13)

`items` **without** `ticket` buys only passes for other people: for a buyer who has their
ticket already (with `ticket` they would get 409 `already`), whose own approved request covers
it (422 `items_with_code` with `ticket`: send the passes apart, without it), or who doesn't
come.

```json
{"name": "…", "email": "…", "items": [{"ticket": "day", "count": 3}]}
```

- The order has only the extra lines. It is known by its first ticket named (else the day
  ticket an "any day" pass is sold at): its event, the switch (409 `tickets_off`),
  `not_on_sale`, test or live, the console's `checkout_url` and Odoo's ticket product are
  that ticket's, as for any ticket order. Its name: "3 passes to give away · <event>".
- Nothing is for the buyer: no `already`, members-only or `requires` check on them, no
  approved request of theirs looked up (never a discount on passes to give away), no place
  taken, nobody admitted when it is paid, no account made for a browser key. The key that
  signed owns the order and its codes, as with a ticket. The order is stored with
  `own: false`; the answer has `"own": false` and no `ticket`.
- Bought again: with a `client_id`, the same passes ordered after an order of them was paid are a
  new order (only a repeat of the same `client_id` is the first answer). Without one, the order
  of the last 24 hours is answered, as before.
- It is not the buyer's ticket either: it never makes a later order of theirs `already`, never
  counts them among the event's people.
- `code` / `offer` with `items`: 422 `items_with_code`, as always. A `product` with `items`:
  422 `invalid`.
- The same key, address and items again while the order is open: that order (200), as for any.
- The receipt says "Your passes to give away … are ready" and lists the links.

### The links

When the order is paid (Stripe, Mark paid, an Odoo invoice paid, a late payment reopening it),
one code per extra pass is made, once (table `gift_invites` in sales.sqlite: 12 characters
of `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, found by their SHA-256; the order, the ticket or
`"day"`, used_at, used_by, the order made with it). A paid signal that comes again makes
nothing more.

`GET /checkout/<order>` (the buyer) then has
`invites: [{code, ticket, url, used, used_at}]`. `url` is the console's checkout address
(`checkout_url`) filled with `{link}` (the event; for `"day"` the buyer's event), `{id}` (the
ticket's d, or `day`) and the new `{invite}` (the code); a template without `{invite}` gets
`invite=<code>` added. No template: `url` is null and the receipt gives the code. The paid
receipt lists one link per line, saying which pass each gives. A buyer who is logged in on the
website finds the same links on every device in `gifts` of `GET /site/me`
(docs/website-accounts.md).

`GET /api/v1/checkout/invite/<code>` — no signature, CORS as the other public sales reads
(apex and previews), 60 a minute per address:

```json
{"ticket": "<d> | day", "event": "<event's link>", "title": "Two weeks · …",
 "day": false, "used": false, "from": "<the buyer's first name>"}
```

Only the first name of the buyer: never the rest of the name, never an address. An unknown
code, or one of an order that is not paid (or cancelled since): 404 `unknown_invite`.

### Using a link

`POST /api/v1/checkout` (NIP-98 by the browser's key, like any buyer) with
`{"ticket", "invite": "<code>", "name", "email", "client_id"?}`. `pay`, `billing`, `code` and
`items` are ignored (`items`: 422 `items_with_code`).

- A `"day"` code: `ticket` is one of `day_tickets`; any other code: `ticket` is the code's.
  Else 409 `invite_ticket`.
- Admitted at once with nothing to pay: an order of its own (total 0, `gift_from` = the
  buyer's order), a guest of the event's group like any ticket's buyer (same account rules,
  site sessions, unproven address), its 9000 with `["paid", "gift"]`. Its receipt says whose
  gift it was (first name).
- A place is taken now: 409 `sold_out` when none is left (the code stays usable).
- Once: the code is taken in the same transaction that makes the order; two tries at once,
  one wins. A used code: 409 `invite_used`; the same key asking again gets its order (200).
- Also 404 `unknown_invite`, 409 `not_on_sale`, `event_over`, `already`, `email_mismatch`
  (§10's checks).
- A code of a test order (a tester's, §9) admits as a test: `["test", "1"]`, no place, for
  whoever uses it (a real guest account is made for them).

### Never refunded

An unused link is a donation: nothing is refunded and the order's total stays. Unpaid orders
end as before (expiry, credit note on the whole invoice) and never have codes. Cancelling a
paid order stops its unused codes.

### Console

Sales → Orders shows each extra line and, once paid, the codes, used or not (with the order
made by each). Sales → Tickets has the `day_tickets` field (ticket ids separated by spaces);
the environment variable `SALES_DAY_TICKETS` (the same, as text: commas, spaces or a JSON list)
is used when the console has none.

### Old orders

An order without `lines` is one line, as before: invoices, Stripe sessions, receipts and
reissues are unchanged for it (tested).

**Not verified** against the real Stripe and Odoo: several line items in one Checkout session,
and an invoice of several lines with quantities (the fakes accept both).

## 17. Patrons (2026-12-13)

Who bought passes to give away (§16) for an event, for the website to thank them. Code:
`patrons.py`; rule EV-72.

`GET /api/v1/patrons?event=<the event's link or d>`: no signature; CORS for the apex and the
previews like the other public sales reads; 120 a minute per address (429 `too_many`); the
answer is kept 60 seconds per event (`Cache-Control: public, max-age=60`).

```json
{"patrons": [{"name": "…", "picture": "https://…", "two_week": 1, "day": 3, "given": 1}],
 "anonymous": {"patrons": 1, "passes": 3},
 "totals": {"patrons": 3, "passes": 11, "given": 1, "left": 10}}
```

- **Which orders**: paid or active, live (never a tester's), with passes to give away of that
  event or of its day events (the events whose `a` tag points to it, as in the event's
  activity). An "any day" pass counts for the order's event. Never an unpaid, cancelled or
  expired order, nor one refunded (by hand, `refunded`, or a ticket refunded after admission,
  `refunded_admitted`): such an order is left out whole, also when some of its links were used.
- **day / two_week**: a pass for any day, or for one of the sales setting `day_tickets`, is
  `day`; any other ticket `two_week`.
- **One row per buyer**: their orders merged by account, else by address (lowercased). The
  merging key is never in the answer. When any one of the buyer's orders gave the
  `public_name` consent, the merged row is public.
- **The name**: an organisation's name when an order was billed to one; else the profile's
  name (kind 0 `display_name` / `name`) when the buyer has an account; else the name given at
  checkout. A name that looks like an address or a key is no name: the row counts under
  `anonymous`. **The picture**: the kind 0 `picture` of the buyer's account only (an `https://`
  address), never for an organisation, never Gravatar or anything made from an address.
- Buyers without consent are counted in `anonymous` (`patrons`, `passes`), never named.
- `given` = links used; `totals.left` = passes not used yet (passes − given).
- Never an address, an amount, an order, a code or a key.
- Sorted by passes (two_week + day), most first, then by name.
- Errors: 404 `unknown_event` (no such event, no `event`, or an event that is not public),
  409 `unsupported` (Odoo as the register), 503 `relay` / `unavailable`.

## 18. Discount codes for an event (contract, 2026-12-16)

A host of an event makes codes that take a percentage or an amount off that event's tickets.
Rules EV-73, EV-75. Code: `evcodes.py` (host API, the math) next to `sales.py` (the checkout);
tests `tests/test_event_codes.py`. Built 2026-12-16; the notes marked "As built" below are
where the code made this section more exact. Never run against a real Stripe or Odoo 19.

### 18.1 Who

- **Hosts only**: `cohost.is_host(ev, caller)` = the event's creator and its co-hosts by role
  (EV-14). A belfry admin who is not a host gets 403 `not_host` like anyone else. Nothing in
  the console makes, edits or lists event codes.
- Own register only (409 `unsupported` with Odoo as the register). Codes can be made while the
  sales switch is off; they only work once tickets are sold (§10).
- A code stays when its maker stops being a host: the event's other hosts see it and can
  pause or delete it. (Child events still count only while the maker hosts them, 18.2.)

### 18.2 Stored

A row of the existing `codes` table (its primary key makes a code unique on the belfry, against
every older code too). Fields of an event code:

```json
{"code": "SUMMER25", "event": "<event d>", "product": "event:<event d>",
 "kind": "percent", "value": 25, "currency": null,
 "scope": null, "max_tickets": 40, "max_value": null, "expires_at": 1767225599,
 "state": "active", "made_by": "<host hex>", "made_at": 1765900000, "note": "",
 "taken": {"o_…": {"tickets": 2, "value": 15000, "gross": 15000, "at": 1765901000,
                   "state": "held"}},
 "test_taken": {}}
```

- `kind` `percent` (`value` 1–100, whole) or `amount` (`value` in cents, `currency` = the sales
  setting's currency at creation). Never both.
- `scope`: null = every ticket of the event and of its child events, else a list of
  `<event d>:<ticket d>` (a ticket of the event or of one of its children). (Not the stays
  field `tickets`, which holds `ticket:<d>` ids and means something else.)
- **Child events**: kind 31922 / 31923 events whose `a` tag points at the code's event AND
  whose hosts (EV-14) include the code's `made_by`. Checked when the code is made (for chosen
  tickets) and again at each use: a child the maker no longer hosts, or that no longer points
  at the event, is out of the code from then on. Limits (`max_tickets`, `max_value`) are one
  count across the event and its children.
- `max_tickets` (1–10 000), `max_value` (cents, in the same units as `value`, see 18.4),
  `expires_at` (unix seconds): each optional; the first one reached closes the code.
- `state` `active` | `paused` | `deleted`. A deleted row stays: the code is never made again.
- `taken`: one entry per live order holding or having used the code, `held` while it waits for
  payment, `paid` once paid. `test_taken` the same for testers' orders (§9): never counted in
  the limits nor shown to hosts.
- `product: "event:<d>"` matches no product or ticket id, so every older code path
  (`_usable`, `POST /codes/check` with `product`) refuses an event code as `unknown_code`.
  The console's code list leaves out rows with `event`.

**Normalisation**: `norm_code` as today (spaces removed, upper case, so case never matters). A
chosen code must then match `^[A-Z0-9][A-Z0-9-]{4,31}$`, 5 to 32 characters, never short
enough to guess (422 `invalid_code`); taken by any row
in `codes`, of any kind or state: 409 `code_taken`. No code given: `new_code()`
(`XXXX-XXXX-XXXX`, the existing alphabet).

### 18.3 Host API

All NIP-98 on `belfry.<domain>/api/v1`, `<link>` = the event's slug or `d`. Errors JSON with a
fixed `error` (SRV-40). 404 `unknown_event`, 403 `not_host`, 409 `unsupported` on every call.

`POST /events/<link>/codes` — create. Takes `client_id` (docs/retries.md).

```json
{"code": "summer25", "kind": "percent", "value": 25,
 "tickets": ["2026-j5l6m3:b6d3db"], "max_tickets": 40, "max_value": null,
 "expires_at": 1767225599, "note": "for the newsletter", "client_id": "k3j…"}
```

`kind: "amount"` takes `value` in euros as prices are typed (`50`, `"12.50"`; `sales.cents`
rules, > 0); `max_value` likewise (euros for both kinds: it counts the price's own units).
`expires_at` must be in the future (at most five years ahead); `note` at most 200 characters;
`tickets` at most 100 entries, each a ticket's full d tag (`<event d>:<ticket id>`).
→ 201 the code (shape in 18.10; amounts in euros). Errors: 422 `invalid`
(a field; the answer names it in `field`), 422 `invalid_code`, 422 `unknown_ticket` (a `tickets` entry not
`<event d>:<ticket d>` of this event or of a child the caller hosts), 409 `code_taken`, 409 `event_over` (ended or cancelled), 429
`too_many` (30 creates an hour per key; 200 codes per event).

`GET /events/<link>/codes` — `{"codes": [ … ]}`, newest first; deleted ones only with
`?deleted=1`.

`GET /events/<link>/codes/<CODE>` — the code plus who used it:

```json
{"code": "SUMMER25", …, "uses": [
  {"name": "Lina Moreau", "tickets": 2, "off": 16.0, "state": "paid", "at": 1765901000},
  {"name": "Somebody", "tickets": 1, "off": 8.0, "state": "held", "at": 1765902000}]}
```

A use = one order. `name` = the buyer's profile name when they have an account, else the name
given at checkout; one that looks like an address or a key reads "Somebody". `off` = what the
code took off that order, counted like the code's `used.value` (the ticket price's own terms) (the approved board events/codes-detail shows
it). Never an address, an order id, a key, or what the person paid.

`POST /events/<link>/codes/<CODE>` `{"state": "paused" | "active"}` — pause / resume; the
same state again is the same 200. A deleted code: 409 `deleted`.

`POST /events/<link>/codes/<CODE>/delete` — `{"deleted": true}`, again the same. Neither pause
nor delete changes an order: held uses keep their discount until the order is paid or ends,
paid ones stay counted.

### 18.4 The discount

For each ticket the code applies to (one unit at a time, 18.6):

1. `A` = the ticket's price now, as the 30402 states it (its `price` / `price_at` amount:
   before VAT when the ticket says `["vat", rate]`, VAT included with `"included"`, §10).
2. `off` = `round_half_up(A × value / 100)` for a percent code, `value` for an amount code;
   then `off = min(off, A, max_value − value taken)`. Never below zero.
3. The ticket is priced from `A − off` exactly as `ticketsales.amounts` / `unit` price `A`
   today: the VAT split comes after (a person pays with VAT, an organisation before VAT).
4. The code's `value` counts `off` (the price's own units); the order also records `gross` =
   what the buyer pays less, VAT included.

`A − off = 0` for every ticket of the order = the free path that exists (step `activate`,
nothing to pay), with two differences from an approved offer: the address is confirmed first
(state `confirm`, as a free product without a code: a code shared with many must not make
accounts from nothing) unless the signing key's account has that address proven; and the sales
switch counts (409 `tickets_off`; only a 100% offer goes through with it off). The admission's
9000 carries `["paid", "code"]` when the code covered the whole order, else `["paid", "paid"]`.

### 18.5 Buyer side

`POST /codes/check` takes a ticket and any code that works in `POST /checkout`'s `code`
(NIP-98). It runs the ticket's own refusals first, in the checkout's order (unknown ticket,
over, not on sale, `needs_application`, `tickets_off`, `members_only`, `already`…), so a page
never offers a code where the checkout refuses the ticket. Rate limit: 10 **refusals** of a
code an hour per key (unknown, expired, paused, used up…) AND, since a new key costs nothing,
per IP (IPv6 as its /64) on the checkout's own counter of refused tries
(`FAILS_PER_IP_HOUR`); a code that answers ok may be checked again without counting; the
ticket's own refusals don't count. As built: the same counts cover `POST /checkout` with an
event code, checked after a retry of an existing order is answered (a buyer at the limit
still gets their own order back); a checkout with an older code keeps the older limit.

```json
{"ticket": "b6d3db", "code": "summer25", "count": 1}
```
```json
{"kind": "percent", "value": 25, "currency": null,
 "price": {"amount": 300.0, "vat": 21, "vat_included": false},
 "price_after": {"amount": 225.0, "vat": 21, "vat_included": false},
 "tickets": 1, "expires_at": 1767225599, "tickets_left": 38}
```

`ticket` is the ticket's full d tag (`<event d>:<ticket id>`), as in `POST /checkout` (the
short ids in these examples stand for it). `count` (1–51, default 1) = how many tickets the order
will have; `tickets` = how many of them the code covers. `"own": false` = only passes to give
away (§16): the buyer's own refusals (`already`, `members_only`, `requires`) don't count; an
older mailed code is 422 `items_with_code`. `tickets_left` only when the code has `max_tickets`; the value left is never
shown. `{"product", "code"}` works as before for belfry products.

**Old mailed codes** (an approved offer's code, a grant, §12 / §13) keep working in the same
`code` field of `POST /checkout`, with their own rules (bound to the requester, one ticket).
`/codes/check` with a `ticket` answers them in the same shape: `kind: "percent"`, `value` =
their percent, `price`, `price_after`, `tickets` = 1 (what they cover), `expires_at` from their
date (end of that day, UTC: the checkout reads their date in UTC) or null, no `tickets_left`. Their refusals keep
`unknown_code` / `code_used`.

`POST /checkout` (§10, §16) takes the event code in `code`, with `ticket` and/or `items`.
`GET /checkout/<order>` and the answer gain `"discount": {"code": "SUMMER25", "tickets": 2,
"amount": 60.5}` (euros, VAT included: what was taken off the total).

Refusals, the same in both calls, checked in this order:

| Code | When |
|---|---|
| 404 `unknown_code` | no such code, deleted, or a code of another event that is not this ticket's event's parent |
| 409 `not_combinable` | the body also names `offer` or `invite`, or the buyer has an unused grant of their own for the ticket (`"grant": true`); one reduction per order |
| 409 `paused` | paused |
| 409 `expired` | `expires_at` passed; the answer carries `expires_at` (unix seconds) |
| 409 `not_for_ticket` | no ticket of the order is in the code's scope, or the ticket's event is no longer a child of the code's event made by a host of it ("day" passes never are), or the code takes off nothing (a percent of a price so small it rounds to 0 cents) |
| 409 `currency` | an amount code and a ticket in another currency |
| 409 `used_up` | `max_tickets` or `max_value` reached (held uses count) |

Older codes keep `unknown_code` / `code_used`. Every other refusal of §10 / §16 is unchanged,
and comes first: the ticket's own refusals (`tickets_off`, `members_only`, `needs_application`
for a ticket the hosts must approve, EV-75, `already`…) before any of the code's. With `items`,
a code that exists but is an offer's or a grant's is still 422 `items_with_code`; a code that
doesn't exist is 404 `unknown_code`. A code with `product` (no ticket) is `unknown_code`.

**One reduction**: an event code never goes with an approved offer or a grant (§13) nor with a
pass given away (`invite`: today `gifts.redeem` ignores `code`; it must refuse it first). A
typed event code no longer skips the own-grant lookup: when the buyer has an unused grant of
their own for that ticket (`stays.own_grant` with their key or proven address), the code is
refused with 409 `not_combinable` ("This order already has a reduction.") and the grant stays
theirs, untouched. `/codes/check` gives the same 409 `not_combinable` with `"grant": true` in
the answer, so the page can say ahead that their approved request already covers the ticket.

### 18.6 Several tickets, limits, holds

- Units in order: the buyer's own ticket, then each `items` line, one unit at a time. A unit
  gets the discount when its ticket is in scope and the code still has room (tickets and
  value); `"day"` units never (their ticket is picked when the link is used). Event codes are
  the one discount that goes with `items` (§16's `items_with_code` stays for offers and grants).
- The last unit may get a part (`max_value` reached). No unit gets anything: 409 `used_up`.
  Units past a limit are sold at full price; the answer says how many were covered.
- A line whose units are not all priced the same is split into lines of equal units (at most
  three: full discount, a part, none), so the invoice, Stripe and gift links stay per line.
- Taken under `_checkout_lock` and the store's transaction together with the order: two buyers
  never take the last use. `taken[order] = held` at checkout, `paid` when paid; `_give_back`
  removes it when the order is cancelled or expires. Paid late (§5 reopen): written back even
  past a limit, flag `code_over` on the order. A refund leaves the use counted.
- A retry of the same order (same key, ticket, address, items, code) gets that order. An open
  unpaid order of the same key, ticket AND address with another code, or none, is cancelled
  (place and use released) and replaced, while nothing of it went out to be paid; one with
  `pay: "invoice"`, a transfer `reference`, an invoice or a Stripe session is never replaced:
  409 `order_open`. Orders of another address are left alone. As built: this applies when the
  new request or the open order has an event code; between two orders with no event code the
  checkout behaves as before (§10). The replaced order is cancelled only once the new one is
  sure to be made (the room is counted without its use); its calls out (Stripe, Odoo) happen
  after the checkout's lock.
- On the order (as built): `code`, `event_code: true`, `discount` {`code`, `tickets`, `value`
  (cents, the price's own units), `gross` (cents, VAT included)}, and `lines` (even for one
  ticket): each line keeps `unit` at full price, a discounted one adds `off` (per unit, in the
  line's units), `off_value`, `full` (the line at full price) and `code`. The answer's `items`
  (passes to give away, §16) keep `unit` at full price and add `off` (euros, per unit) on a
  discounted line; `total` is what is paid.
- `expires_at` and `paused` count at checkout only: an order holding the code keeps it.

### 18.7 Invoice, card, receipt

- **Odoo**: the ticket lines at full price as today (`discount` 0), plus one line per VAT rate
  of the discounted lines: the ticket product, name `Discount SUMMER25`, quantity 1,
  `price_unit` = −(the units' reductions as Odoo's line takes them: VAT included for a person,
  before VAT for an organisation, the same `on_top` rule), the same tax. Odoo's total stays
  the truth (`odoo_total` flag on a cent's difference).
- **Stripe**: Checkout takes no negative line: each line goes at its discounted amount, named
  `<ticket> · code SUMMER25`; when lines don't add up, one line of the total (as today).
- **Receipt / confirmation mail**: each ticket line at full price, `Discount (code SUMMER25):
  −€60.50`, the total. The invoice PDF is Odoo's.

### 18.8 Who else sees what

- Belfry admins: the console's Orders show the code on an order as they do today (`code`
  column), nothing else; no code management.
- `GET /events/<link>` gains `"codes": true` when the event has an active code (its own, or of
  an event it points at made by one of its hosts), else `false`, so a page shows a code field
  only then. Never the codes themselves.

### 18.9 Not in v1

Codes for the belfry's own products; editing a code's value, scope or limits (make another);
a limit per person; several codes on one order; codes on `/join` or `/apply`; a code giving
back its use on a refund; the host screens in the apps (web chat first, from boards); codes
in links (`?code=` prefilling is the website's own business, nothing on the server).

### 18.10 Example

```
POST /api/v1/events/opensourcevillage2027/codes
{"kind": "amount", "value": "50", "tickets": ["2026-j5l6m3:b6d3db"], "max_value": "500"}
→ 201 {"code": "K7QM-2HXP-9RTA", "kind": "amount", "value": 50.0, "currency": "EUR",
       "tickets": ["2026-j5l6m3:b6d3db"], "max_tickets": null, "max_value": 500.0, "expires_at": null,
       "state": "active", "note": "", "made_at": 1765900000,
       "used": {"tickets": 0, "value": 0.0, "orders": 0, "held": 0},
       "left": {"tickets": null, "value": 500.0}, "closed": null}

POST /api/v1/checkout
{"ticket": "b6d3db", "code": "k7qm-2hxp-9rta", "name": "Ada", "email": "ada@example.org",
 "billing": {"kind": "person", …}, "items": [{"ticket": "b6d3db", "count": 2}]}
  ticket 300 + 21% VAT; three units, 50 off each before VAT
→ 201 {…, "total": {"net": 75000, "vat": 15750, "gross": 90750},
       "discount": {"code": "K7QM-2HXP-9RTA", "tickets": 3, "amount": 181.5}}
  the code now: used {"tickets": 3, "value": 150.0, "held": 3}, left {"value": 350.0}
```

`closed` in a host's row: null, `paused`, `expired`, `used_up` or `deleted`.

## 19. PDF invoices made by the belfry (2026-12-17)

Owner, 2026-12-16 and -17 (EV-76, EV-77, SRV-98, SRV-99, SRV-115…119): invoicing is a choice.
A belfry makes its invoices itself, as PDFs, for every buyer (people and organisations), with
its own logo; or it uses Odoo (§2–§10, §14), unchanged. Code: `invoicepdf.py`, the `documents`
table in `sales.sqlite`, `plugins.py` (the page). Own register only.

### 19.1 The choice

Per environment (production, test), on **Plugins → Invoicing** (`belfry.<domain>/plugins/invoicing`):

| stored `invoicing` | what a new order gets (`sales.invoicing(svc, env)`) |
|---|---|
| `pdf`, and the seller's details are set | the belfry's own PDF invoice |
| `odoo`, or nothing chosen, and an Odoo is connected | Odoo's invoice, as before |
| anything else | a receipt by mail and no invoice (§11), as before |

So nothing changes on a belfry until an admin chooses PDF. The way is **fixed on the order**
when it is made (`invoicing: "pdf"`, with `books: "none"`: §11's states, Mark paid, Mark
refunded and the 7-day hold all apply); changing the choice later touches no existing order.
An order of this kind never asks Odoo, even when one is connected, and an organisation's VAT
number is kept as typed: VIES is not asked (it is only for Odoo's invoices).

The setup, on the same page (shared by both environments, like the bank details):

- **who the invoices are from**: legal name, address (up to four lines), country: required to
  choose PDF; VAT or company number: optional (settings `inv_name`, `inv_address`,
  `inv_country`, `inv_vat`);
- **the number's prefix** (`inv_prefix`, default `INV`, 1–10 capital letters and digits);
- **a footer note** (`inv_footer`, optional, one line): the place for a legal mention of the
  seller's own (a VAT exemption, a registration);
- **the copy address** (`mail_cc`, the one of §17's "Mails to buyers");
- the bank holder, IBAN and BIC are the existing ones of the Sales page;
- **Preview the PDF invoice**: a sample drawn with the settings as saved and a made-up buyer
  ("Sample Buyer Ltd"), marked SAMPLE; nothing kept, no number taken. The Odoo choice links to
  the Odoo connection; there is no preview of an Odoo invoice.

Saving is refused with a fixed message when PDF is chosen without the seller's details, when
Odoo is chosen with none connected in that environment, for a prefix that is none, or a copy
address that is not one address.

### 19.2 The document

One A4 page (more when the lines need them), drawn with fpdf2 and the bundled Inter fonts, as
the printed cards are: the belfry's logo (the branding logo, else the theme's, else the
default mark) and name; the seller; the buyer (name, the billing address and VAT / tax id
when given, the e-mail address); number, date, the order's reference; the lines; the totals;
then either "Paid on <date> by card / by bank transfer" or how to pay by transfer (holder,
IBAN, BIC, the communication = the order's reference `ORDER XXXX-XXXX`, and until when the
place is held); the footer note.

**Amounts are the order's own.** Each line is the order's line (`sales.lines_of`): a person's
unit price includes VAT, an organisation's is before VAT, exactly as the checkout computed
them (`tax_included` / `tax_excluded`, §9), and the totals are `order.total`. Nothing is
computed again by country, no reverse charge is applied, no legal mention is added: a seller
who needs one writes it in the footer note. What a code took off shows as a line of its own
under the line it reduced ("Discount 50%", "Discount (code …)"), as on Odoo's invoices
(§18.7); a pass to give away (§16) is a line marked "(to give away)". Without VAT on any
line, the VAT columns are left out.

The same content gives the same bytes (the PDF's dates are the issue date; nothing random).

### 19.3 Numbers, and what is kept

`<PREFIX>/<year>/<00001>`: one sequence per belfry, environment and year (UTC), **without a
gap**. The number is the highest of its sequence plus one, read and written in the one
transaction that also stores the document: a document that fails to draw takes no number, and
two orders never share one. A number is never reused; nothing deletes or changes a row.
Changing the prefix changes how later numbers read, not the sequence. Credit notes have their
own sequence, `<PREFIX>-CN/<year>/…`. The test environment has its own two,
`TEST-<PREFIX>/…` and `TEST-<PREFIX>-CN/…`, and its documents carry a red band "TEST · not a
real invoice".

**Kept: the PDF's bytes and the data it was drawn from** (`documents`: number, env, kind,
year, seq, order, round, issued, data, pdf; one document per order, round and kind). The
bytes rather than something to draw again from, because an issued invoice must never change:
a later change of logo, seller details, fonts or of this code would otherwise change old
invoices. Every download and every attachment is that stored file. `sales.sqlite` is in the
register volume, so in the backups. The order carries `pdf_invoice` {number, issued, round,
paid_when_issued, credited, credit_number, credit_issued}; Odoo's `invoice` stays empty.

### 19.4 When

| | invoice | mails |
|---|---|---|
| card | when the payment is confirmed (`mark_paid`), "Paid on … by card" | "Your invoice <number>" with the PDF; the usual pass / ticket mail says "Paid: … (invoice <number>)" and that the invoice comes on its own |
| bank transfer | at the checkout, with how to pay | "Your invoice <number>" with the PDF, the communication and the cancel link (it replaces "How to pay for…"); when an admin marks it paid: the pass / ticket mail, "Paid: … (invoice <number>)", **no second invoice** |
| free (a 100% code, a free product) | none | as before |

The ticket or pass is given only once the order is paid (EV-76), as for every order. A paid
card order whose invoice could not be made (a fault while drawing) still opens: its buyer
gets the receipt form of the mail, and the tick (`invoicepdf.round_`) issues and mails the
invoice afterwards. Paying by transfer needs the bank details, as before (409 `no_transfer`
without them).

**Ending and refunds.** An invoiced order that ends unpaid (the hold ends, the buyer or an
admin cancels) gets a **credit note** that cancels its invoice in full, mailed with its PDF
("Credit note <number>"); so does an order an admin marks refunded. A payment that arrives
after the end reopens the order (§11) with a **new invoice** (the next round); the cancelled
invoice and its credit note stay in the order's `history` and in the console.

**Reissue (§14) stays Odoo's.** It is refused for these orders with a fixed message: an own
invoice never changes; to correct one, mark the order refunded (credit note) and sell again.

### 19.5 The copy (SRV-98)

For an order invoiced this way, the copy address gets the invoice and credit-note mails only,
as Cc of the buyer's own mail, so exactly what the buyer receives. Receipts, confirmations,
reminders, passes to give away and answers to requests go to the buyer alone. Mails that are
no order's (answers to requests) follow the production choice. Orders invoiced by Odoo or not
at all keep §17's rule (a copy of every mail).

### 19.6 API and pages

- `GET /api/v1/checkout/<order>` → `invoice: {"number", "communication", "url", "pdf"}`:
  `url` is the order's page as before, `pdf` the invoice as a file,
  `belfry.<domain>/pay/<order>/invoice.pdf?t=<token>` (an HMAC of the order's id: the link is
  only in the order's signed answer, never in a mail or on the page).
- `GET /api/v1/checkout/<order>/invoice.pdf`, signed like the order's own GET (NIP-98 by the
  buyer's key or a site session): 200 `application/pdf`; 404 `not_found`, 404 `no_invoice`.
- The order's page (`/pay/<order>`) names the invoice next to the reference.
- Console, Sales: an order's row and "Waiting for a transfer" show "Invoice <number>" and a
  link per document, `belfry.<domain>/sales/document?number=…` (admins).
- Files are served `Cache-Control: no-store`, `X-Robots-Tag: noindex`.

```
POST /api/v1/checkout {"product": "village-2027", "name": "Ada", "email": "ada@example.org",
                       "pay": "invoice"}
→ 201 {"order": "o_…", "state": "pending", "reference": "ORDER 7K2M-9QXA",
       "invoice": {"number": "INV/2026/00012", "communication": "ORDER 7K2M-9QXA",
                   "url": "https://belfry.example.org/pay/o_…",
                   "pdf": "https://belfry.example.org/pay/o_…/invoice.pdf?t=…"}, …}
```

### 19.7 Not verified, and limits

- Tests run against fakes only: no real mail client has opened the mail or the attachment, no
  real Stripe payment has triggered an invoice, no PDF was checked by an accountant or against
  any country's list of required mentions.
- VAT numbers are not validated in this mode; the seller's own number is printed as typed.
- One currency (EUR, the order's). The year of a number is the UTC year of issue.
- Partial refunds and corrections of a paid invoice other than "refund in full" are not built.
- Event tickets with a place count: places follow §10 as before; nothing here changes them.

## 20. The event's questions at checkout (EV-74, 2026-12-17)

An event's hosts may ask questions of everyone who comes (docs/event-applications.md §11), and a
ticket that takes an application has its own (`prompt`). The buyer answers them at checkout; the
answers go into the buyer's private, end-to-end encrypted conversation with the hosts, which the
buyer finds among their messages. The belfry never reads them: **the checkout carries where the
answers go, never the answers**.

- `GET /events/<link>` → `questions` (the form) and each ticket's `prompt`: what to ask.
- `POST /checkout {"ticket", …}` and `GET /checkout/<order>` answer, for a ticket whose buyer is
  asked something, `"questions": {"event": "<link>", "thread": "pod-apply-…", "hosts":
  "pod-hosts-…"}`:
  - at once when the order is on an account (a signed-in app, a website session: §2), before any
    payment;
  - for a browser key nobody knows, once the order is `active` (the account is made then; the
    answer also has its `bunker_url`); the page keeps the answers until then.
  Absent: nothing is asked, an order of passes to give away only (§16), a cancelled or expired
  order, a belfry on Odoo or at format 1.
- The buyer's app then sends the answers as an applicant does (docs/event-applications.md §4
  steps 4 and 5, §4b): the hosts' key from `GET /groups/<hosts>/key`, a thread key, one kind 1069
  in the thread, then `POST /events/<link>/application/sent`. A website session does it through
  `POST /site/groups/<thread>/events`.
- `answer`, `answers` or `responses` in the body of a ticket's `POST /checkout` → 422
  `private_answers`.
- One thread per person and event: an approved applicant who pays gets their application's
  thread back in `questions`, never a second one.
- Whoever takes a pass given away (§16) gets `questions` on their own order the same way.

### 20.1 An app making the order itself (the chat's order screen)

A signed-in account's app may make the order with `POST /checkout` itself, send the answers into
the thread, and only then open the payment page. As the code stands:

- **One ticket for oneself.** There is no quantity: `ticket` is always one, and an account that
  holds a ticket of the event gets 409 `already`. `items: [{ticket, count}]` are passes to give
  away (§16), each an invite link for another person.
- **Body**: `{ticket, code?, pay?, return_url?, client_id}`. `pay` is `card` (default) or
  `invoice`. A signed-in account with a proven address may leave out `email` and `name`: its own
  are used. A key nobody here knows must send `email` (422 `invalid_email`). Never answers in the
  body (422 `private_answers`).
- **`return_url`**: https, the belfry's own domain or a subdomain, a plain path: no query, no
  fragment (a `#/…` route is dropped without an error and the belfry's thanks page is used). The
  payment page returns to `<return_url>?order=<id>`.
- **Answer**: `order`, `state`, `total {net, vat, gross, percent_off}` in euros (`gross` is what
  is paid; the total before a code is `gross + discount.amount`), `discount {code, tickets,
  amount}` for an event code, `card_url` (the payment page, while pending and something is due),
  `pay_url` (the transfer page, when bank details exist), `questions {event, thread, hosts}`.
- **`questions`** is absent when the event asks nothing, for a host of the event, and when the
  relay could not be reached at that moment: absent means "nothing to send, or not yet"; posting
  the same order again tries again. For an order on an account the thread is made before the
  answer returns, on the unpaid order: answers can be sent before paying. `GET /checkout/<order>`
  reports the thread and never makes it.
- **Coming back**: nothing on `GET /events/<link>` shows a pending order and no call lists
  orders. The app keeps the order id and reads `GET /checkout/<order>` (same key), or posts the
  identical checkout again (same ticket, same code): it gets the open order back with a current
  `card_url`. The same `client_id` within 24 h replays the FIRST answer as it was (an old
  `card_url`, an old state): read the order after it.
- **`POST /codes/check`** `{ticket, code, count?}` → `kind`, `value`, `currency`, `price`,
  `price_after`, `tickets`, `expires_at`, `tickets_left` (when the code has a limit); refusals
  `unknown_code`, `paused`, `expired`, `used_up`, `not_for_ticket`, `currency`, `not_combinable`,
  `code_used`, and the ticket's own.

## 21. Mollie, a card provider next to Stripe (2026-12-18)

Built against fakes; never run against a real Mollie (no key existed). Code: `salesmollie.py`,
`sales.card_provider` / `provider_of` / `card_link` / `make_card` / `close_cards`, the pages in
`plugins.py`. Rules: SRV-120…124.

### 21.1 One provider per environment

- `pay_provider` (`"stripe"` | `"mollie"` | `""`), per environment (with the Odoo keys:
  production's in `belfry.sales.settings`, Test's in `belfry.sales.settings.test`).
- `card_provider(env)`: the one picked while it is connected; nothing picked: Stripe when its
  key is set, else Mollie, else none (no card). With both connected and none picked it stays
  Stripe, as before Mollie existed.
- An order keeps the provider of its first card payment (`o.stripe.id` or `o.mollie.id`):
  picking the other one later never touches an open order (`provider_of`).
- Unless that provider is no longer connected **and** its payment is closed or expired: then
  the order moves to the environment's current provider (its card link opens a payment
  there). No provider connected: no `card_url`.
- The choice shows on both plugins' environment pages only when both are connected.

### 21.2 The payment

- `POST https://api.mollie.com/v2/payments` (JSON, `Authorization: Bearer <key>`,
  `Idempotency-Key: belfry-<order>-<attempt>`; Mollie keeps idempotency keys one hour).
- `amount` `{currency, value: "200.00"}` (the order's gross; two decimals: only the currencies
  with cents in `salesmollie.CURRENCIES` are taken, any other refuses the payment with
  `card_failed`), `description` (the product or the lines, the invoice number, the
  discount code; 255 at most), `redirectUrl` = `cancelUrl` = the order's return rule
  (`return_url` or the thanks page, `?order=<id>`), `webhookUrl` = `https://belfry.<domain>/hooks/mollie`
  (`/hooks/mollie/test` for Test), `metadata` `{belfry_order, invoice?}`. No `method`: Mollie's
  checkout offers the methods turned on for the profile.
- **No `lines`.** They are optional (required only for pay-later methods: Klarna, in3,
  Billie…), and when a line carries `vatRate` Mollie refuses any `vatAmount` that is not
  `totalAmount × rate / (100 + rate)` after its own rounding; Belfry's VAT is the invoice's,
  so one cent of difference would refuse the payment. Lines without VAT can come later.
- Kept on the order: `mollie {id, checkout, expires_at, attempt, made_for, invoice, closed?}`,
  `mollie_amounts {tr_…: minor}`; the table `mollie_payments (id, order_id, env)` lists every
  payment the belfry made (the hook's door list).
- Mollie refusing (a 4xx but 408/409/429): flag `card_failed`, the order waits for a transfer,
  as with Stripe. Mollie down: the step stays for the tick.

### 21.3 The card link

A Mollie payment lives 15 minutes (cards, iDEAL) to an hour (Bancontact); a Stripe session 24
hours. Our mails carry the card link, so a Mollie order's `card_url` is
`https://belfry.<domain>/pay/<order>/card?t=<page token>` (`salespay.page_token`):
- the open payment's checkout when it has more than a minute left, is for the order's current
  amount and invoice, and its address is https on mollie.com;
- else a new payment (the old one cancelled when Mollie allows it), at most 30 per IP and 10
  per order an hour (the IP's limit checked first), and only while the order's step is
  `wait`, `card` or `stuck` (an order on its way to an invoice or a transfer is never moved);
  past that, without a key, or for an ended, paid or unknown order: `/pay/<order>`.
- A wrong token goes to `/pay/<order>`. Stripe orders keep Stripe's session address.

Buyer-facing: nothing changes in the API or the apps; `card_url` is a belfry address that
redirects to Mollie.

### 21.4 The hook

Mollie posts `id=tr_…` (form-encoded), unsigned, and calls again on failure (10 times in about
26 hours); it calls the same address for a status change, a refund and a chargeback.
- The answer never tells whether an id is the belfry's or what became of it: every handled
  call is `200 {"ok": true}`. Not an id: `400 {"error": "invalid"}`. Over 120 calls a minute
  from one IP: `429 {"error": "rate_limited"}`.
- An id the belfry did not make in this environment, or whose order is gone or of the other
  environment: nothing asked of Mollie, nothing of the body logged.
- More than 20 reads of one payment an hour (hook and polls together), no key, or Mollie
  refusing the key (401/403, e.g. while it is changed): `503 {"error": "unavailable"}` so that
  Mollie calls again; the last two also flag the order `mollie_unread`. Mollie down:
  `500 {"error": "failed"}`. Only Mollie's 404 (no such payment) is final.
- Else `GET /v2/payments/<id>` with the environment's key.
- `mode` must be the environment's (`live` / `test`): else `wrong_mode`.
- `paid`: amount and currency must be what that payment was made for, `metadata` the order's
  (else flag `mollie_mismatch`); then `sales.mark_paid(how="card", ref=tr_…, session=tr_…)`,
  exactly as Stripe's event: `paid_twice` for a second payment of a paid order,
  `paid_old_amount` for an older payment's own amount. The order is read again under its lock
  and `paid.session` compared after `mark_paid`, so two payments at once are told apart. A
  payment of an order that ended reopens it (`paid_late`), as with Stripe. Idempotent.
- `expired`, `failed`, `canceled` of the open payment: marked closed (the link makes a new one).
  `open`, `pending`, `authorized`: nothing.
- `amountRefunded` > 0: flag `mollie_refunded`; `amountChargedBack` > 0: flag `charged_back`.
  Nothing closes by itself; the admins mark it refunded in the console. Stripe has neither flag
  yet (follow-up: the same two from Stripe's `charge.refunded` and `charge.dispute.created`).

### 21.5 When Mollie's call never comes

The hook is not the only way a payment is seen: the buyer coming back to their order (`GET
/checkout/<order>`, the return page) and the tick read the open payment of a `pending` or
`invoiced` order from Mollie and handle it the same way, at most once a minute per order and
50 orders a tick.

### 21.6 Console

`/plugins/mollie` (summary: Production and Test, the API key's state) and
`/plugins/mollie/live`, `/plugins/mollie/test`: the API key (write-only, its last 4), Cancel
next to Save, no Clear. Production takes only `live_…`, Test only `test_…`; the key is checked
with `GET /v2/methods` before it is saved (401/403: "did not take that key"; anything else:
"could not be reached"; nothing saved either way). Nothing to set up at Mollie for the
webhook: each payment carries it. Secrets `mollie_key`, `test_mollie_key` in
`sales-secrets.json`; no fallback from the server's environment (infra's `mollie_api_key` is
the old Odoo payment provider's).

### 21.7 Not in this version

- **Mollie in an Odoo journal** (stripesync.py's equivalent). It would take: Mollie's
  settlements API (`GET /v2/settlements`, each settlement's payments, refunds, chargebacks and
  capture list, and its costs per method) read with an organization access token (OAuth or a
  personal access token with `settlements.read`, `payments.read`, `refunds.read`; an API key
  can't read settlements); one statement line per payment, refund, chargeback and fee line,
  with `unique_import_id` `mollie:<org>:<id>`, the statement closed per settlement; the same
  journal pick, preview and first-run guard as §15.
- `lines`, a chosen `method`, `locale`, `billingAddress`, recurring payments, refunds made from
  the console.

### 21.8 Not verified (no Mollie key existed)

- The answer to `POST /v2/payments` without `method`: whether `expiresAt` is set (when
  missing, 15 minutes is assumed), and the `_links.checkout.href` host.
- `DELETE /v2/payments/<id>` answering 200 or 204 (both are taken).
- Whether Mollie calls the hook for `pending` and for a cancel on the method's own page.
- `GET /v2/methods` as the key check with a fresh account's key.

## 22. Upgrading a ticket: paying the difference (2026-12-24)

Someone who holds a cheaper ticket pays the difference to a better one: from a day pass to a
3-day pass or to the 2-week pass, from the 3-day pass to the 2-week pass. Code: `upgrades.py`;
rule EV-101; tests `tests/test_upgrades.py` (fakes only: §8 applies).

### 22.1 What can be upgraded to what

No tag says it: it follows from the tickets. A ticket **T** (priced, on sale, one the checkout
sells) can be upgraded to by someone who holds a priced ticket **P**, when

- P is another ticket of the **same event**; or
- P is a ticket of an event that has a **free ticket which `requires` T by name**
  (docs/checkin.md): a day pass of a day that T opens. A tag that names only the event, not the
  ticket, does not count.

And P costs **less** than T: list prices now, before VAT, in the same currency, with the VAT
stated the same way (same rate, same "included"). A P that is no longer on sale is compared at
the last price it had, with its VAT read as T states its own. A P whose ticket the hosts deleted
leads nowhere. Never from a test ticket to a live order or the reverse, and never from
a ticket of a cancelled event. Someone who holds a ticket of T's own event that is not such a P
(a free one, a dearer one) has no upgrade to T.

### 22.2 The sum

- **Credit** of a ticket = what was really paid for it, before VAT: after its codes, and
  without what a contribution or a sponsor covered. For a pass someone gave away: what the
  giver paid for that pass. For a ticket that was itself an upgrade: the difference paid then
  and what it credited, less any of that money that went back since. Let in by a host with no order: 0. An order that was refunded, or that
  Mollie says was refunded (even in part) or charged back: 0.
- One payment is credited once: known by its order, whoever's account holds the ticket now. An
  upgrade that was refunded no longer counts as having used it.
- Everything the person holds that qualifies is credited **together** (two day passes; a 3-day
  pass and a day pass bought on top).
- **To pay** = T's price now, less a code or their own approved request if there is one, less
  the credit, plus the VAT. Never below 0: **nothing is ever paid back**, and the part of a
  credit that was not needed is not kept for later.

- **Prices that include their VAT**, for a person: the amounts are subtracted as they are said,
  VAT included: from 100 to 200 is 100.00 to pay (82.64 + 17.36). For an organisation, and for
  prices before VAT, the subtraction is before VAT.

Example: 3-day pass €100 + 21%, 2-week pass €200 + 21%: 200 − 100 = 100, + €21 VAT = €121.
With a code of 10%: 200 − 20 − 100 = 80, + €16.80 = €96.80.

### 22.3 `POST /checkout {"ticket": T, "upgrade": true, …}`

Signed by the account that holds P: a website session, or the account's own key. Everything else
is an order of T (§10): `pay`, `billing`, `code`, `offer`, `client_id`, the 7-day hold, places
(it holds a place of T while it waits), limits, mails. The answer, and `GET /checkout/<order>`,
gain

```json
"upgrade": {"from": [{"event_link": "village-2027", "event_title": "The village",
                      "ticket_title": "3-day pass"}],
            "price": 200.0, "credit": 100.0, "to_pay": 100.0, "currency": "EUR", "vat": "21"}
```

(sums before VAT; `price` is T's list price, so with a code `to_pay` is less than `price` −
`credit`; `vat` null without one). `total` is what is paid. Errors besides §10's:

| | |
|---|---|
| 422 `invalid` | `upgrade` is not a boolean, or goes with no `ticket`, with `items` or with `invite` |
| 409 `not_verified` | the account's e-mail address is not confirmed yet (someone who bought without logging in): what it holds may still move to another account with that address. `GET /events/<link>` gives it no `upgrade` either |
| 409 `no_upgrade` | the signer holds nothing that leads to T, or is a key with no account |
| 409 `too_many_days` | they have more days than T opens; with `limit`, `used`, `days` (docs/checkin.md) |
| 409 `upgrade_pending` | an upgrade by invoice or transfer credits one of these tickets already and waits to be paid (or was paid this moment); with `order`: pay that one, cancel it with the link in its mail, or wait for its 7 days |
| 409 `already` | they hold T |

**An unpaid card order gives way.** A new upgrade order replaces the person's open one that credits
one of the same tickets, when that one is by card and nothing was invoiced: it is cancelled
("replaced by a new order"), its place and its code's use come back, and its Stripe session or
Mollie payment is closed. So someone who left the card page can pick another ticket at once. The
same ticket asked again, with the same code or none, is still the same order, as long as it would
say the same: another day bought since, or a refund, makes a new one (409 `upgrade_pending` when
the old one is by invoice or transfer). If the replaced
order is paid after all (a card page that could not be closed in time), it is a late payment
(§5): admitted or flagged, never credited twice without a word (§22.6).

Without `upgrade`, nothing changes: a second ticket of the same event is 409 `already`.

**Nothing to pay**: the order is active at once, with no payment, no invoice and no confirmation
mail, as a 100% code. The switch (§10) must be on, or the buyer a tester.

### 22.4 Paid → admitted

The groups key publishes T's admission as for any ticket order (`["paid", "paid"]`, `["by",
"checkout"]`). A person holds the ticket of their newest admission, so in the same event P's place
is free again. Then each of their days becomes a day of T: a new admission on that day's event
with its free ticket that `requires` T, so the count of T, the list at the door and
`GET /site/me` agree. That goes for

- the days they had bought (the day pass; its place is free again), and
- the days picked with the pass they had (3-day → 2-week). A day whose event has no ticket for T
  stays as it was picked, and counts for nothing.

A day moved this way is held with a free ticket: **a day that was bought may be swapped after the
upgrade**, given back (`/leave`) and another one picked, like any day of the pass (the lead,
2026-12-24). The free ticket's own number of places is not looked at: they had the
day. A check-in stays. Nobody is mailed "you're going" again for a day they had.

### 22.5 The invoice

An ordinary invoice (Odoo's, or the belfry's PDF, §19; without either the receipt) for the
difference alone, in one line: "2-week pass, upgrade from 3-day pass · The village (already paid:
€100.00 before VAT)", with "; code SPRING: −€20.00" when there was one. VAT on the difference. The
earlier invoice stands: no credit note. Stripe and Mollie get one amount, with the same name
without the brackets. The event code's use counts as for any order.

### 22.6 When something changed, and refunds

A payment is never lost, and nothing is undone by itself. Flags on Sales → Orders:

- `upgrade_changed`: when it was paid, a credited ticket was no longer held, its money had gone
  back, or another upgrade had used it. They are admitted with T all the same, unless they hold a
  ticket of the event that this order did not start from (then also `already_admitted`: refund
  one). A day they were taken out of is not given again. When an order that was replaced (§22.3)
  is paid after all, both say it: the credit was used in both, so part of the money goes back by
  hand. Whichever comes first, the person ends with the better ticket.
- `upgrade_source_refunded` on the upgrade and `refunded_upgraded` on the earlier order: the
  earlier order (or the giver's, for a pass given away) was refunded or credited after the upgrade
  used it, also when Mollie says so. An upgrade of that upgrade is flagged too.
- **Known limit: a refund made at Stripe itself.** Belfry does not learn of it: its hook acts on
  `checkout.session.completed` and `checkout.session.async_payment_succeeded` only, and
  `charge.refunded`, when an admin added it, only makes the Odoo journal sync run (§15). Until an
  admin presses "Mark refunded", or credits the invoice in Odoo, such a payment is still credited.
- The upgrade refunded: `refunded_admitted`, as for any ticket. They keep T.

The order row shows what was credited, from which order.

### 22.7 On the event

Signed `GET /events/<link>`: each ticket has `upgrade` (the object above, without a code) when the
viewer could order it that way now, else null. It is only given with `can_pay` true. `can_pay`
itself is as before: it does not look at the tickets the viewer holds, so for someone who holds a
ticket of the event, show "Upgrade" only where `upgrade` is not null.

Not in this version: the phone apps and the web chat (they show the server's messages), a page of
the belfry's own for it, upgrades of a product (a membership pass), and moving one ticket of a
person who holds none for themselves (passes bought to give away).

