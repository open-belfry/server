# Event tickets in Apple Wallet and Google Wallet

Status: server and gateway built 2026-12-24 (EV-111 to EV-117), not yet run against Apple's or
Google's real services. The apps and the website read `wallet` (section 1).

The owner, 2026-12-24: "add the ability to add the ticket for an event to Apple Wallet or Google
Wallet, so that it's easy for the user to show their QR code for easy check-in."

The QR code in the wallet is the ticket's own link (`ticket_url`, [checkin.md](checkin.md) §2), so
scanning and checking in work exactly as they do from the apps. Nothing changes at the door.

## 1. What apps and websites read

Every answer that carries the ticket's `ticket_url` also carries `wallet`:

```json
"wallet": {
  "apple": "https://belfry.<domain>/api/v1/events/<d>/t/<code>/ticket.pkpass",
  "google": "https://belfry.<domain>/api/v1/events/<d>/t/<code>/google"
}
```

Each is a link to open as it is, or `null`: this belfry can't make that one, there is no ticket, or
the event is over or cancelled. Show a button only for a link that is there: Apple's on an iPhone,
Google's on Android, both on a computer.

- `GET /events/<link>` (signed): in `me` and `viewer`, next to `ticket_url`.
- `GET /site/me`: in each of `tickets`.
- `GET /checkout/<order>`: `ticket_url` and `wallet` for the buyer's own ticket, once the order has
  admitted them (before that, and for an order of passes to give away only, neither field is
  there). Never on `invites`.
- `GET /requests/<id>`: `me.wallet`, once the author took their ticket with the approval.
  `me.ticket_url` keeps its own meaning there: the page where they go to take it.
- The mails "You're going to <event>" and the receipt to a proven address carry the same links.

**The two addresses.** They open by a plain tap, so they are not signed: the ticket's secret code in
the address is the permission, as in `ticket_url`. Never put them on a public page.

- `…/ticket.pkpass` → 200 `application/vnd.apple.pkpass`, `attachment; filename="ticket.pkpass"`.
  Safari on an iPhone shows Apple's "Add" sheet. Open it with a plain link, never with `fetch`.
- `…/google` → 303 to `https://pay.google.com/gp/v/save/…`.
- 404: a page with fixed words, the same whether the code is nobody's, the ticket was given back,
  or the event is over or cancelled. 429: 40 a minute per address. 503: the gateway, Google or the
  relay did not answer; trying again is right.

All answers are `no-store` and `noindex`. `GET /api/v1/wallet/logo.png` (public) is the community's
logo on a white square, which Google fetches.

**What is on the card** (boards wallet/pass-front, pass-day, pass-back). Front: the community's logo
and name; DATE "Sat 9 Jan" (DAY for a whole-day event); the title; WHEN and PLACE; TICKET and
HOLDER; the QR code with the holder's name under it. Back: the event's page, "The latest details
are on the event's page.", the address, who hosts it, "Show this QR code at the door.", the type of
ticket, the community. Never a ticket number or the code in words.

- Dates are in the event's own time zone. A whole day has no time: "Mon 25 Jan 2027"; several:
  "25 Jan – 5 Feb 2027". The card counts as expired half a day after the end.
- A pass that opens days (EV-99) says on its back "This code works on every day you picked."
  (EV-109). Each day's ticket is a card of its own too; the days and their pass are stacked
  together (the event they are part of, else the one their ticket needs).
- The colour is the branding's accent for light mode, with words that read on it. The logo is the
  branding's when it is a PNG, JPEG or WebP picture; else the community's initial, as in its mails
  (an SVG logo can't be used: Wallet takes pictures only).
- On an iPhone the card comes up on the lock screen around the start; near the place too when the
  event has coordinates (its `g` tag, 7 characters or more).

**Adding it again** replaces the card: same event, same person, same number
(`serialNumber` = HMAC of the event and the person; not the code, and no way to it). So someone
who moves from a 3-day pass to a 2-week pass keeps a card that works at the door (the code is the
same), and adding the ticket again shows the new type.

## 2. The gateway

A pass must be signed with the publisher's Apple certificate or Google account. They live on one
server, in the gateway that sends the push notifications ([push.md](push.md) §2,
`PUSH_GATEWAY_URL`, by default `https://push.belfry.sh`). A belfry with no gateway offers no wallet.

- `GET /v1/wallet` (public) → `{"apple": {"pass_type", "team"} | null, "google": {"issuer"} | null}`.
  A belfry keeps the answer 15 minutes and refreshes it in the background: reading a ticket never
  waits for the gateway. While the gateway is down the last answer counts for a day.
- `POST /v1/wallet/apple` `{"domain", "manifest": "<text>"}` → `{"signature": "<base64 DER>"}`.
  A detached PKCS #7 signature (SHA-256, signing time, Apple's intermediate included). The
  manifest holds the pass's file names and their SHA-1 hashes: Apple's documentation still asks
  for SHA-1 there ("Building a Pass", read 2026-12-24); only Wallet *orders* use SHA-256. The
  gateway signs nothing that is not exactly such a manifest: known file names only, `pass.json`
  among them, 40 hex digits each, at most 8 kB.
- `POST /v1/wallet/google` `{"domain", "ticket": {…}}` → `{"url"}`. The fields, all required, as
  text: `organisation`, `title`, `when`, `place`, `hosts`, `door`, `type`, `name`, `serial`,
  `event`, `group`, `start` and `end` (ISO with an offset, or `null` for whole days), `expires`,
  `color`, `qr`, `page`, `logo` (`""` when none). `qr` must be a ticket link of `chat.<domain>`;
  `page` and `logo` addresses of `<domain>`. The gateway builds everything it signs: with the
  account's key one could also ask Google for access tokens, so no text or hash is ever signed.

  The gateway stores the event (class) and the ticket (object) at Google through the Wallet API,
  and the link's JWT names only their ids. A link that carries the whole ticket is about 2200
  characters for an ordinary one, over the 1800 Google calls safe. Ids come from the domain and
  the belfry's own references, so a belfry can only write its own, and storing one again
  replaces it.

**Who may ask.** NIP-98 by the key that `https://<domain>/.well-known/belfry.json` names (or
`https://belfry.<domain>/…` while the root domain points elsewhere). It is read over public
addresses only, without redirects, and kept an hour. Errors: 400 `invalid`, 401 `unauthorized`,
403 `not_your_domain` or `blocked`, 429 `rate` (1000 an hour per belfry key, 10 000 in all),
502 `upstream`, 503 `not_configured`.

**A limit to know.** For Apple the gateway sees no words, so it can't tell what a belfry writes on
a pass signed with the publisher's certificate. The log says which domain asked;
`WALLET_BLOCKED_KEYS` stops one.

`/health` says `wallet_apple`, `wallet_google` and `wallet_apple_until`, the last day of Apple's
certificate. It lasts about a year; after it, new passes stop until it is renewed (cards already
in wallets stay).

### Settings (on the gateway's server only, all optional)

| Secret or setting | `belfry config` | What |
|---|---|---|
| `pass_signing_key` | `BELFRY_PASS_SIGNING_KEY_FILE` | RSA key, PEM, no password |
| `pass_signing_cert` | `BELFRY_PASS_SIGNING_CERT_FILE` | the Pass Type ID certificate, then Apple's intermediate (WWDR G4), PEM |
| `GOOGLE_WALLET_ISSUER_ID` | `BELFRY_GOOGLE_WALLET_ISSUER_ID` | the issuer id, a number |
| `google_wallet_service_account` | `BELFRY_GOOGLE_WALLET_SERVICE_ACCOUNT_FILE` | a service account of its own (JSON), not the push one |
| `WALLET_BLOCKED_KEYS` | `BELFRY_WALLET_BLOCKED_KEYS` | belfry keys refused |

The pass type and the team are read from the certificate. Apple alone, Google alone or neither
work. A certificate that does not fit its key, or has no intermediate, turns Apple off with one
line in the log. The secrets are in `infra/secrets`, so in the belfry's encrypted backup.

### Setting up Google (once, by the publisher)

1. Make an issuer account at https://pay.google.com/business/console/ and open "Google Wallet
   API". Note the **Issuer ID**.
2. In https://console.cloud.google.com choose or make a project, then enable the API:
   https://console.cloud.google.com/apis/library/walletobjects.googleapis.com
3. Make a service account: https://console.cloud.google.com/iam-admin/serviceaccounts/create (no
   role needed). Then Keys → Add key → Create new key → JSON.
4. Back in the Pay & Wallet Console: Users → Invite a user → the service account's e-mail address,
   access level **Developer**.
5. On the gateway's server: `belfry config` with the issuer id and the JSON file.
6. The account starts in demo mode: only its own users and test accounts can add tickets, marked
   "[TEST ONLY]". Complete the Business Profile, then Google Wallet API → **Request publishing
   access**.

## 3. The official buttons

Not in the repository. Apple's badge comes with a licence that an authorised person of a Developer
Program member accepts on Apple's site, not transferable, so it can't be published in an open
source repository on their behalf (https://developer.apple.com/wallet/add-to-apple-wallet-guidelines/).
Google offers its buttons to download and forbids changing or imitating them, but says nothing on
republishing them (https://developers.google.com/wallet/generic/resources/brand-guidelines).

Once the owner has accepted Apple's terms, the untouched English SVG files go in
`brand/wallet/add-to-apple-wallet.svg` and `brand/wallet/add-to-google-wallet.svg` on a server; they
are then served at `https://belfry.<domain>/brand/wallet/…`. Until then use plain words, "Add to
Apple Wallet" and "Add to Google Wallet", never a home-made badge. Mails need PNG versions (mail
apps don't show SVG). Rules: Apple, clear space of a tenth of its height; Google, at least 48 high,
8 of clear space, not smaller than the buttons beside it.

## 4. Privacy

- **Apple's card**: made on the belfry. The gateway sees the domain, file names and hashes. The
  file goes to the person's phone; Apple syncs Wallet through the person's iCloud.
- **Google's card**: the ticket's content (event, place, hosts, ticket type, the person's name, the
  QR code) goes through the gateway to Google when the person taps the link, and **Google keeps it
  on its servers**. A website should say so next to the button.
- The code is never logged: not by the belfry, not by the proxy, not by the gateway, whose log has
  a domain and a result.
- Whoever has the link has the ticket, as with `ticket_url`. Two mails carry it: "You're going",
  which goes to the address typed with the ticket even before it is proven, and the receipt, only
  once the address is proven. A sales copy address (`mail_cc`) receives the receipt's links too.

## 5. Not built: updating a card already in a wallet

A card says what was true when it was added; its back sends people to the event's page.

- **Apple** needs a web service on the belfry (`webServiceURL` and an `authenticationToken` in each
  pass; endpoints to register a device, list changed passes, give the latest one and
  unregister), a table of devices per pass, and an empty APNs push for topic
  `pass.sh.belfry.ticket`, signed with the pass certificate, so sent by the gateway. Cards added
  before it exists have no address to ask, and stay as they are.
- **Google** needs less: the gateway already writes over a card stored before. The belfry would ask
  it to store the class again when an event changes, and to set `state` to `INACTIVE` for a ticket
  given back or a cancelled event. Today the event's data at Google is refreshed only when
  someone adds a ticket of it.
