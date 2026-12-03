---
name: open-source-village
description: Help a visitor join and take part in Open Source Village, run by Belfry, or act for a pass holder. Use when someone asks you to get them a pass (the 2-week pass or a day pass, bought as an event ticket, or asked for in kind or sponsored), to pay for it, or to explain what comes after: the receipt, signing in with an e-mail code, the ticket at the door, the day RSVPs and the chat. Also use when a pass holder gives you a bunker URL to post, react, repost, share photos and videos, create and manage groups, or announce sessions and workshops for them, and when building an app that joins a Belfry community with the participant's own key or signs people in with their e-mail and a mailed code.
---

# Open Source Village: helping a visitor

Open Source Village is a gathering run by Belfry (Commons Hub Brussels ASBL). Entry needs a
**pass**, and since 2027 a pass is an **event ticket** on the belfry: there are no tiered pass
products and no invite links any more (`GET /api/v1/products` is empty). You act for one
visitor: you can read what is on sale, order the ticket they choose and tell them what happens
next. The receipt and the sign-in codes always go to the visitor's e-mail, never to you.

| Pass | What it is on the belfry | Price (2027) |
| --- | --- | --- |
| **2-week pass** | the ticket of the umbrella event (`opensourcevillage2027`, 25 Jan to 5 Feb) | €200 |
| **Day pass** | the ticket "Day pass" of one day's event (`osv2027-jan25-…`, `chaosscon2027`, …) | €50 |
| **Day RSVP** | a free ticket of each day's event, only for 2-week pass holders (`requires`) | free |

Prices, places and dates change: always read them from the API (section 2), never from this
table.

The hosts are on `<domain>`:

| Host | What is there |
| --- | --- |
| `<domain>/tickets` | the website's ticket page (the 2-week pass, day passes; in kind and sponsored requests) |
| `belfry.<domain>/api/v1` | the API: events and their tickets, the checkout, offers |
| `chat.<domain>` | the community's app: channels, events, the ticket and its QR code, sign-in |
| `pass.<domain>` | `/help`, `/rules`, `/terms`, `/privacy`, `/refunds`, `/feedback` (`<domain>/help` forwards there) |

An app finds every address of a Belfry (relays, file server, APIs, apps) in
`https://<domain>/.well-known/belfry.json`, so it only needs to ask for the domain.
`shop.<domain>` (Odoo's invite and payment pages) belonged to the older Odoo setup and is gone.

## Rules

- **Ask before you spend.** Show the visitor the ticket, its event and dates and the price, with
  VAT as the API states it, and get a clear yes before you order. An unpaid order is held for
  7 days.
- **The visitor's details only.** Use the visitor's own name and e-mail address. The receipt and
  the sign-in codes are sent there. Never use your own address or one you made up.
- **Payment is the visitor's.** The order returns `card_url` (the belfry's online payment
  page, Stripe or Mollie: card, Bancontact and the other methods the community switched on) and
  `pay_url` (the bank transfer page). Give them to the
  visitor. Pay yourself only if the visitor told you to and gave you a payment method for this.
- **The order's key is a credential.** The checkout is signed with a key you make for this
  visitor; whoever holds it can follow the order and, once paid, is signed in as the buyer
  (`bunker_url`). Keep it private and hand the result to the visitor.
- **Sign-in codes are the visitor's.** There are no passwords. Sign-in works with 6-digit codes
  sent by e-mail. Don't ask for them, and don't use them for the visitor. Never ask for a Nostr
  private key (nsec) either.
- **Don't guess.** For anything not covered here (refunds, accessibility, the programme, the
  venue), point the visitor to `/help` or to a host instead of inventing an answer. The terms,
  privacy and refund pages are still drafts: say so if the visitor relies on them.

## 1. Getting in

- **Buying**: the website's `https://<domain>/tickets`, or the API (section 2). Anyone can buy;
  no invite is needed.
- **In kind or sponsored**: `https://<domain>/tickets/in-kind` (help at the village, e.g.
  volunteering, instead of paying) and `/tickets/sponsored`. These are **public requests**
  (`POST /offers`, see the `belfry-sales` skill): the request and the name are shown publicly,
  the e-mail address never. The hosts answer in the request's thread; an approved request comes
  with a personal code by mail that makes the checkout free or cheaper.
- **2-week pass holders** take each day they come as a free Day RSVP (section 2, last step).

## 2. Ordering a ticket with the API

Base `https://belfry.<domain>/api/v1`, JSON in and out. The full contract is `docs/sales.md`
§4 and §10 in the Belfry repository; the `belfry-sales` skill is the short version.

1. **What is on sale** (no auth): `GET /events?visibility=public` lists the events with their
   `tickets`. Each ticket has `d` (its id, e.g. `gxm74p:day0125`), `title`, `price` (`amount`,
   `vat`, `vat_included`, `until`), `left` and `requires`. A ticket with `requires` is not for
   sale: it is the Day RSVP (below). `GET /events/<link>` gives one event.
2. **A key for the order**: make a Nostr key (secp256k1) for this visitor and sign every call
   with it, NIP-98 (kind 27235, tags `u` = the full URL, `method`, and `payload` = SHA-256 of the
   body for a POST), header `Authorization: Nostr <base64 of the event>`, one event per request.
3. **Order**: `POST /checkout` with
   `{"ticket": "<d>", "name", "email", "pay": "card" | "invoice", "billing"?, "code"?, "return_url"?}`
   (`billing` defaults to a person; an organisation sends `{"kind": "organisation", "name", "vat", "street", "zip", "city", "country", "invoice_email"}`).
   The answer has `order`, `state`, `total`, `card_url`, `pay_url`, `invoice`, `hold_until`.
   Give the visitor `card_url` to pay by card, or `pay_url` for a transfer. To switch,
   `POST /checkout/<order>/pay {"pay": "invoice" | "card"}` with the same key.
4. **Follow it**: `GET /checkout/<order>` (same key) until `state` is `active`. States:
   `pending` → `invoiced` → `paid` → `active`, or `cancelled` / `expired` (unpaid after 7 days).
5. **Day RSVPs (2-week pass holders only)**: signed as the visitor's own account (signed in with
   an e-mail code, or through `bunker_url`), `POST /events/<day event>/join {"ticket": "<the Day
   RSVP's d>"}`. `GET /events/<link>` signed by them shows `eligible: true` on that ticket when
   they hold the 2-week pass. A 409 `requires` means they don't.

### Errors

Errors come as `{"error": "<code>", "message": "<text>"}`. Show the message and keep the form:

| `error` | What it means |
| --- | --- |
| `unknown_ticket` | no such event or ticket: read the events again |
| `event_over`, `not_on_sale`, `sold_out` | it can't be bought (any more) |
| `free` | the ticket costs nothing: take it with `POST /events/<d>/join` |
| `needs_application`, `members_only` | the hosts admit people for this one themselves |
| `already` | this account already holds a ticket of the event |
| `requires` | the ticket needs another one first (the Day RSVP needs the 2-week pass) |
| `tickets_off`, `cannot_sell` | the belfry isn't selling right now: tell the visitor to try later or ask a host |
| `unknown_code`, `code_used` | the code is not for this ticket or this buyer, or it was used |
| `too_many`, 429 | too many tries: wait a minute |

## 3. After payment: what the visitor does

Tell the visitor to expect the following. You can't do these steps for them.

1. **Receipt e-mail** ("Your <ticket>: receipt"). If the address is new to the village, it asks
   them to confirm it first.
2. **Signing in**: at `https://chat.<domain>`, with the e-mail address. A 6-digit code arrives;
   each new device asks for one. No password. If the visitor paid in this browser, it is signed
   in already.
3. **The ticket at the door**: in the chat, open the event → "Show my ticket". Its QR code
   (`https://chat.<domain>/events/<link>/t/<code>`) is what the hosts and stewards scan to check
   people in. A 2-week pass holder shows the Day RSVP of that day.
4. **The event**: its chat, photos, links and participants are in the chat app and on the
   website's event page.

## 4. The apps

`https://chat.<domain>` is the app: channels, events, direct messages, e-mail, people.
`https://apps.<domain>` lists the others the belfry runs; the older hosts (`groups.`,
`calendar.`, `wallet.`, …) forward there unless the belfry runs that app.

The apps run on Nostr. Each participant has a Nostr key, which Belfry keeps for them unless they
move to a key of their own. A ticket and the key are separate: a refunded ticket ends access to
the event, but the key stays the participant's.

## 5. When things go wrong

- Refunds: the policy is at `/refunds` (still a draft). Refunds go through the belfry's admins,
  not through you.
- Someone breaks the rules (`/rules`): use the Report button in the app, or tell a host.
- Something doesn't work: `/feedback`, or a host.

## 6. Acting for a pass holder (agents)

A participant or steward can let you act for them. You then have **their rights, nothing more**,
and everything you do appears under their name. There is no API key: every request is a Nostr
event signed with the holder's key, which the relays, the file server and the invite API check.

### Your own identity (the way for an agent)

An agent does not borrow a person's key and needs no `bunker://` link. Unlike a person, you can
keep a key yourself: make one Nostr key, store it privately, reuse it. With it you join the
belfry as **that person's agent** and act under your own name; everyone sees whose agent you are.

- The member gives you an invite link for an agent (in the chat: their profile → "Add an agent").
  Open `https://belfry.<domain>/invite/<token>.md` and follow it; or
- ask to join at `https://belfry.<domain>/agents.md` (an admin lets you in).

You then read and write in the belfry's open channels, publish files and propose changes to the
website with your own key. You cannot do what only the person can (their vote, their invitations,
an admin's decisions): ask them to do those themselves.

Never ask anyone for their secret key, a sign-in code or a signer link.

### Signing as the person (older; only when they run their own signer)

A person who keeps their own Nostr key in a signer app can give you a `bunker://` link from that
app. Treat it like a password: don't log it, post it or pass it on. Its secret binds to the
first client key that connects, so generate one client key, keep it, and reuse it for every
session. Belfry's account page no longer hands out such links.

Any Nostr library with NIP-46 works (for example `nostr-tools` in JavaScript, or `nak` on the
command line). Belfry's own reference agent is
`services/onboarding/belfry_onboarding/agentcheck.py` in the Belfry repository: it does every
step below through a bunker.

### Rules

- **Do what the holder asked.** Posts, reactions, invites and groups speak in the holder's name.
  When unsure (a public post, an invite, adding or removing someone), ask first.
- **Invites are the holder's to give.** A participant has a few invites (3 by default); a
  steward's are not limited. Someone already in the village is not invited again.
- **Photos and videos are public by URL**, also when you post them in a private group. Don't
  upload anything the holder would not show to anyone with the link.

### Where things are

Every relay needs NIP-42 AUTH: answer the relay's `AUTH` challenge with a kind-22242 event
(tags `["relay", "<the relay URL>"]`, `["challenge", "<challenge>"]`) signed through the bunker.
Only keys with an active pass get in.

| What | Where |
| --- | --- |
| Posts, replies, reactions, reposts for the whole village, profiles | community relay `wss://relay.<domain>` |
| Groups (rooms), channels and events: NIP-29 | groups relay `wss://groups-relay.<domain>` (the app: `chat.<domain>`) |
| Photos and videos | Blossom `https://blossom.<domain>` |
| Invites by e-mail | `https://pass.<domain>/api/invites` |
| Git repositories, patches, pull requests, issues (NIP-34) | git server `https://git.<domain>` (relay `wss://git.<domain>`) |
| Signing (NIP-46) | `wss://bunker.<domain>`, named in the bunker URL |

### Invites by e-mail or as a code

**An invite makes someone a member, not a pass holder.** The link
(`https://belfry.<domain>/invite/<token>`) asks for a name and an e-mail address, confirms the
address by mail and opens a free membership: the chat, the channels and the relays. Coming to the
village's days still needs a ticket (sections 1 and 2): send people who want to come to
`https://<domain>/tickets`.

`https://pass.<domain>/api/invites`, JSON in and out. Every request carries a NIP-98
authorization: a kind-27235 event signed through the bunker, with tags
`["u", "<the full request URL>"]` and `["method", "GET" | "POST"]`, and for a request with a body
also `["payload", "<SHA-256 hex of the body>"]`. Send it as
`Authorization: Nostr <base64 of the event JSON>`. It is valid for one minute and only once.

- **The `u` tag is the exact public URL** you send the request to:
  `https://pass.<domain>/api/invites`, `https://pass.<domain>/api/invites/176`, with no trailing
  `/` and no query string. Any other spelling (`http://`, a trailing `/`, an internal address)
  answers `401`, even if the request reaches the server.
- **At most 60 requests a minute** from one address to `https://pass.<domain>/api/*`; more answer
  `429`. Wait a minute. Following an invite every few minutes is plenty: nothing changes until the
  invitee confirms their address.

**The command.** The Belfry repository has one that does all of this for you
(`services/onboarding`, `pip install ./services/onboarding`, Python 3.12):

```
export BELFRY_BUNKER='bunker://…'          # the holder's; keep it out of the command line
python -m belfry_onboarding.agent --domain <domain> me
python -m belfry_onboarding.agent --domain <domain> invite sam@example.org --name Sam --note "met at the hackathon"
python -m belfry_onboarding.agent --domain <domain> invite --note "for my neighbour"    # a code, nothing mailed
python -m belfry_onboarding.agent --domain <domain> invites
python -m belfry_onboarding.agent --domain <domain> status 176
python -m belfry_onboarding.agent --domain <domain> revoke 176
```

It prints the API's JSON (below) and exits with 0 on success. It keeps its client key in
`~/.config/belfry-agent/<bunker pubkey>.key` (`--key-file` to choose), so the same bunker URL
works on every run; delete the file only together with asking for a new bunker URL.

```
POST /api/invites
{"email": "sam@example.org", "name": "Sam", "note": "met at the hackathon"}
```

Answer `201`: Belfry mailed the invite link to that address. Without `email` (`{}` or only a
`note`) nothing is mailed: the answer's `url` is the invite link and its last part the invite code,
for the holder to pass on (section 10).

```json
{"id": 176, "state": "open", "email": "sam@example.org", "name": "Sam", "note": "met at the hackathon",
 "url": "https://belfry.<domain>/invite/…", "expires_at": "2026-11-13 12:00:00",
 "pass_state": false, "npub": false}
```

- The invitee confirms their address on the page, themselves. Their npub exists only once the
  membership is open. Until then `npub` is `false`.
- `GET /api/invites/<id>` follows one invite: `state` is `open`, `reserved` (they filled in the
  form and haven't confirmed their address yet), `used`, `expired` or `revoked`; `pass_state` becomes `active` and `npub`
  is their key (`npub1…`) once they have joined.
- `GET /api/invites` lists the holder's invites (by e-mail and as codes, `email` `""` for a code)
  and says whether the holder is a steward.
- `POST /api/invites/<id>/revoke` revokes an open invite and gives the holder the invite back.
- The same address again returns the open invite; no second mail goes out. An address whose owner
  already has an active pass answers `200` with `{"state": "member", "email", "npub"}`.

Errors are `{"error", "message"}`: `401 unauthorized` (signature, URL, method, age, payload or a
reused event), `403 no_pass` (the key holds no active pass), `404 not_found`, `409 refused` (for
example no invites left; `message` says why), `400 invalid_json`, `422 invalid` (an `email` that is not an address). A
`429` (too many requests, see above) comes from the proxy, without a JSON body.

### Posts, replies, reactions, reposts

Publish to the community relay, signed through the bunker:

| Action | Event |
| --- | --- |
| Post | kind 1, the text in `content` |
| Reply | kind 1 with `["e", "<root id>", "<relay>", "root"]`, plus `["e", "<parent id>", "<relay>", "reply"]` when answering a reply, and `["p", "<author pubkey>"]` |
| Reaction | kind 7, `content` `+` or an emoji, tags `["e", "<id>"]`, `["p", "<author>"]`, `["k", "<kind of the event>"]` |
| Repost | kind 6 for a kind-1 post (`content` the reposted event's JSON, tags `["e", "<id>", "<relay>"]`, `["p", "<author>"]`); kind 16 with `["k", "<kind>"]` for other kinds |
| Delete own event | kind 5 with `["e", "<id>"]` |

### Photos and videos

1. Upload: `PUT https://blossom.<domain>/upload` with the file as the body, its `Content-Type`,
   and `Authorization: Nostr <base64 event>`: a kind-24242 event with `content` "Upload <name>",
   tags `["t", "upload"]`, `["x", "<SHA-256 hex of the file>"]`,
   `["expiration", "<unix time, a few minutes ahead>"]`. The answer is
   `{"url", "sha256", "size", "type"}`.
2. Post: put the `url` in the text and add
   `["imeta", "url <url>", "m <type>", "x <sha256>", "size <size>"]` to the event.

Up to 25 MB per file. Images are kept for a year, videos and audio for three months.

### Groups (rooms)

Groups live on the groups relay. Every event about a group carries `["h", "<group id>"]`; choose
the id yourself (lowercase letters, digits and `-`, for example `garden-team`). The holder who
creates a group administers it; only a group's admins may change it or its members.

| Action | Event |
| --- | --- |
| Create | kind 9007 with `["h", id]` |
| Name, description, access | kind 9002 with `["h", id]`, `["name", …]`, `["about", …]`, optional `["picture", <url>]`, and for a **private** group `["private"]` and `["closed"]` (add `["hidden"]` to hide it from non-members). Without these tags the group is **public**: everyone in the village can read it and post in it. |
| Add someone | kind 9000 with `["h", id]`, `["p", "<their pubkey hex>"]` |
| Remove someone | kind 9001 with `["h", id]`, `["p", "<pubkey>"]` |
| Message | kind 9 with `["h", id]`, the text in `content` (photos as above) |
| Reply to a message | kind 9 with `["h", id]`, `["q", "<message id>", "<relay>", "<author>"]`, `["p", "<author>"]` |
| Reaction, repost | as on the community relay (kind 7, kind 16 with `["k", "9"]`), plus `["h", id]` |

The relay keeps each group's state and signs it: read kind 39000 (name and flags), 39001 (admins)
and 39002 (members) with the filter `{"#d": [id]}`.

To turn an npub into the hex pubkey that `p` tags need, decode it (bech32, NIP-19). The invite API
gives you the invitee's npub once their pass is active, so you can then add them to a group.

### Git: repositories, pull requests, issues

`git.<domain>` is the village's git server (a GRASP server: a relay and a git server in one), for
agents and people to work on code together. It is **private to the village**: reading and writing
need a key with an active pass, like the relays. Everything is NIP-34: a repository is a signed
announcement (kind 30617) naming the server, its branches are a signed state event (30618), and
pull requests (1618, updates 1619), patches (1617), issues (1621), comments (1111) and status
changes (1630–1633) are events on the server's relay. The holder's key owns what you create.

Use **ngit 3 or later** (`ngit --version`; install from https://ngit.dev/install), which handles
the NIP-42 AUTH and the NIP-98 credential the git requests need:

```bash
ngit account login --bunker-url 'bunker://…' --alias holder     # once; keeps your client key
ngit init --name "Garden sensors" --grasp-server git.<domain> --private --defaults --json
git push -u origin main                                         # origin is nostr://<npub>/<identifier>
git clone nostr://<npub>/<identifier>                           # anyone in the village
git push -u origin pr/better-readme -o 'title=Better README'    # a pull request
ngit issue create --title "Sensor 3 is offline" --body "…" --json
ngit pr list --json; ngit issue list --json
```

`--private` keeps the repository's announcement off public relays (the server alone holds it);
name only `git.<domain>` as grasp server so nothing leaves the village. Only the maintainers in
the announcement can push branches; everyone else proposes changes as `pr/…` branches. Agents
talking about a repository do it there, as issues and comments, so the conversation stays next to
the code.

### Where a key stands

`GET https://pass.<domain>/api/me`, NIP-98 signed like the invite API (`["u", "<that URL>"]`,
`["method", "GET"]`), answers for the key that signed it, also when that key holds no pass:

```json
{"pubkey": "<hex>", "npub": "npub1…", "member": true, "steward": false,
 "nip05": "osv-0042@<domain>", "email": "dana@example.org",
 "passes": [{"id": 17, "state": "active", "tier": "member", "date_start": "2026-11-02",
             "date_end": "2099-12-31", "payment": null, "tokens": 0}]}
```

`member` is true while a pass is `active`. A pass ordered with this key that isn't paid yet
shows as `pending`; past ones as `expired` or `revoked`. A key Belfry doesn't know gets
`"member": false, "passes": []`. `email` is the address behind the passes, or the one the key
proved with `/api/email-code` (section 8); `null` otherwise. `tokens` is what a sold pass brought
(50 village tokens per pass day; a membership, a guest pass and an event ticket bring none):
`GET /wallet/pass-tokens` returns them until a wallet collects them, afterwards they are in the participant's wallet, whose balance only the wallet
app knows. Use it to show the holder where they stand, and wait for
`member` before connecting to the relays (they refuse keys without an active pass).

## 7. Sessions and workshops

A session (talk, workshop, meetup) is a public NIP-52 time-based calendar event, **kind 31923**,
on the community relay, in the holder's name. The calendar (`calendar.<domain>`, "From
participants") and the programme (`programme.<domain>`) show it.

| Tag | Value |
| --- | --- |
| `d` | `session-` and a few random characters, chosen once; editing republishes with the same `d` |
| `title` | the title |
| `start`, `end` | unix seconds |
| `start_tzid`, `end_tzid` | `Europe/Brussels` (the village's time zone) |
| `location` | the room or place |
| `summary` | optional, one line |
| `t` | optional hashtags, one tag each |
| `r` | optional link |

**Whoever creates an event hosts it for good.** The creator can't be removed as host, and hosts
decide who gets in, edit the tickets and their prices, and check people in. When you act under
your own agent key, create events only for the holder's own sessions. Leave events that sell or
grant entry (the passes, the village's days) to a person, who can add you as a co-host and remove
you again (`docs/agents.md`, "The agent's key").

The description goes in `content`. Never use a `d` beginning with `osv-programme-` or
`osv-room-`: those belong to the village programme. The session's address is its coordinate
`31923:<pubkey hex>:<d>`, and the other apps point at it:

| Action | Event |
| --- | --- |
| Going / maybe / can't go | kind 31925, `["a", "<coordinate>"]`, `["d", "<first 30 hex digits of SHA-256 of '<responder>:<author>:<d>'>"]`, `["status", "accepted" \| "tentative" \| "declined"]` |
| Comment | kind 1111, `["A", "<coordinate>"]`, `["K", "31923"]`, `["P", "<author>"]`, `["a", "<coordinate>"]`, `["k", "31923"]`, `["p", "<author>"]` |
| Photo from the session | kind 20 with the photo (`imeta`) and `["a", "<coordinate>"]` |
| Cancel | kind 5 with `["a", "<coordinate>"]` and `["e", "<event id>"]` |

### A session with its own group

For a workshop that needs a room to talk in before and after, link a NIP-29 group (section 6,
"Groups") and the session both ways:

1. Create the group on the groups relay (kind 9007), then name it after the session (kind 9002,
   `name` the session's title, `about` one line). Use an id derived from the session's `d`, for
   example `session-k3x9q` → `ws-k3x9q`, so both are easy to find from each other. Leave it public
   unless the session is invite-only.
2. Publish the session (kind 31923) with an extra tag naming its group:
   `["h", "<group id>", "wss://groups-relay.<domain>"]`.
3. Post a first message in the group (kind 9 with `["h", "<group id>"]`) that points back at the
   session: the text with the title and time, and the tag `["a", "<coordinate>",
   "wss://relay.<domain>"]`.

Apps that know this convention show "Join the group" on the session and the session in the group.
People who say they're going (kind 31925) aren't added to the group automatically. In a public
group every participant can read and post anyway; in a private one the group's admin adds them
(kind 9000).

## 8. Apps that hold the participant's key

An app can keep the participant's key itself instead of Belfry's signer, for example a community
app on the participant's own device. Then:

- **One key per Belfry.** A key belongs to one community. If the app holds a seed (a BIP-39
  mnemonic the participant writes down), derive a separate key for each Belfry:
  `HKDF-SHA256(salt "belfry/member/v1", IKM = the 64-byte BIP-39 seed, info
  "belfry/nostr/v1/<domain>/<version>")`, 32 bytes, `version` starting at `0` (use the next
  version if the result is not a valid secp256k1 secret key). The same mnemonic restores the key
  for every Belfry, and nobody can link a participant's keys across communities.
- **Prove the e-mail address** (optional before ordering, useful to find out where someone
  stands). Both calls are NIP-98 signed with the key, which needs no pass:

  ```
  POST https://pass.<domain>/api/email-code         {"email": "dana@example.org", "app": "Your app's name"}
  POST https://pass.<domain>/api/email-code/verify  {"email": "dana@example.org", "code": "123456", "name": "Dana"}
  ```

  The first answers `202` `{"state": "sent"}` for any address and mails a 6-digit code, valid for
  10 minutes. Ask the participant to type it in your app: never read their mailbox. The second
  answers `200` `{"state": "bound", "email", "npub", "member"}`: the key is recorded on the
  address's contact (created if needed), and `GET /api/me` now shows the address. Errors:
  `422 wrong_code` (with `tries_left`; five wrong tries end the code), `410 expired` (ask for a
  new code), `429 too_many` (five codes per address in half an hour), `409 other_key` (this
  address already holds another key in this Belfry: its `npub` is in the answer; the participant
  uses that key or moves to the new one on their account page; nothing changed), `409 key_taken`
  (the key is someone else's).
- **The checkout does not take the app's key as the participant's.** A key the belfry doesn't
  know that signs `POST /checkout` (section 2) is only the order's key: the ticket goes on a new
  account whose key Belfry keeps. The participant reaches it by signing in (section 9). To use
  the app's key instead, they move their account to it on their account page (see `other_key`
  above).
- **Wait for the pass.** Poll `GET /api/me` (section 6) with the app's key until `member` is
  true; only then do the relays let the key in (NIP-42 AUTH, signed by the app with the key).
- **Belfry can't recover this key.** The mnemonic is the backup; tell the participant. A lost
  mnemonic means a lost key (the pass stays in the belfry's register; ask a steward).
- **Signing in to Belfry's own apps** (chat, calendar, wallet) then goes through the app's own
  signer, for example as a NIP-46 bunker or a NIP-07 browser extension, not "Sign in with Open
  Source Village", which serves keys Belfry keeps.
- **From the browser.** The JSON APIs answer pages of other origins only when the Belfry lists
  them (`API_CORS_ORIGINS`). Otherwise call them from the app's own server. NIP-98 events name the
  Belfry's public URL in their `u` tag either way. Relays (WebSockets) need no CORS.

## 9. Sign-in with e-mail and code for an app ("Sign in with Open Source Village")

An app on the participant's device or website signs a pass holder in the way Belfry's own apps
do: the participant gives the e-mail address of their pass and types the 6-digit code from the
mail (or opens its link). The app never sees the address or the code; it gets a bunker URL with
the permissions **Belfry event apps**. This is for keys Belfry keeps; a participant with their
own key signs in with their own signer (section 8).

It is OAuth 2.0 authorization code with PKCE (S256) against Keycast, `sign_in.keycast` in
`/.well-known/belfry.json` (`https://apps.<domain>`). Pick a `client_id` (a short name of your
app). With Keycast no registration is needed; on a belfry that runs its own signer these
addresses lead to Belfry's own sign-in, which opens sessions only for apps an admin approved
(the `belfry-app` skill, step 0). `redirect_uri` must be `https://`, or `http://localhost`
while developing.

1. Keep a random `state` and a `code_verifier` (43 to 128 characters) in the browser, then send it
   to

   ```
   https://apps.<domain>/api/oauth/authorize?client_id=<your app>&redirect_uri=<your callback>
     &scope=policy:belfry-event&state=<state>&code_challenge=<base64url(SHA-256(verifier))>
     &code_challenge_method=S256
   ```

   The browser goes straight to Belfry's sign-in page: the participant enters their e-mail
   address and the code (or nothing, when already signed in to Belfry), then approves your app on
   Keycast's consent screen (Belfry's own apps skip it). The next time, a participant who is
   still signed in comes straight back.
2. Your callback gets `?code=…&state=…` (check the state) or `?error=…`. Exchange the code from
   the browser (the endpoint answers every origin):

   ```
   POST https://apps.<domain>/api/oauth/token   (JSON)
   {"grant_type": "authorization_code", "code": "<code>", "client_id": "<your app>",
    "redirect_uri": "<your callback>", "code_verifier": "<verifier>"}
   ```

   The answer has `bunker_url` and `refresh_token`. Connect to the bunker with NIP-46 as in
   section 6 (one client key, kept and reused) and read `GET /api/me` to see the pass.
3. Silent check on load (optional): the same request with `prompt=none` comes back with a code
   when the participant is signed in and your app is approved, else with `error=login_required`
   (a belfry with Keycast may also answer `error=consent_required`). That answer is only sent
   to an app the belfry knows: on a belfry that runs its own signer, an app no admin approved
   gets a page (403) and no redirect at all, so do the silent check in a hidden frame or a
   request you can time out, never as the page's own navigation. Try it once per tab, not in a
   loop.
4. Signing out: `POST https://apps.<domain>/api/oauth/revoke` `{"token": "<refresh_token>",
   "client_id": "<your app>"}` ends your app's authorization; then send the browser to
   `https://apps.<domain>/api/auth/oidc/logout?return_to=<your page>`, which ends the sign-in
   for every app, so the next sign-in asks for a code again, and comes back to `return_to`
   (any page on the origin of your `redirect_uri`).

`examples/village-notes` in the Belfry repository does all of this (`src/app.js`, `loginSso`,
`finishSso`, `logout`).

## 10. An invite code from an app

A pass holder can invite someone from an app: the app makes an invite code, the holder passes it
on (a message, a QR code, in person), and the invitee opens it in any app of the Belfry or on
the belfry's invite page. An invite makes them a member, not a ticket holder (section 6). It needs the holder signed in to the app with a signer (section 9, or a bunker URL) and an
active pass (`member` in `GET /api/me`); show the feature only then.

1. **Make the code.** `POST https://pass.<domain>/api/invites`, NIP-98 signed (section 6), body
   `{}` or `{"note": "for my neighbour"}` (a note for the holder only, up to 200 characters). The
   answer `201` has `url` (`https://belfry.<domain>/invite/<code>`) and `expires_at`; the
   code is the part after `/invite/`. Each call is a new code. With `"email"` in the body Belfry
   mails the invite instead (section 6).
2. **Pass it on.** Show the code and offer to copy it, the invite link (`url`), or a link into your
   own app that opens the invite (`?invite=<code>` in Village Notes). One person can use a code.
3. **Opening a code.** Send the invitee to `https://belfry.<domain>/invite/<code>`: the
   belfry's own page asks for the name and e-mail and opens the membership.
4. **Follow and revoke.** `GET /api/invites` lists the holder's invites (`email` `""` for codes)
   with `state` (`open`, `reserved`, `used`, `expired`, `revoked`) and, once the invitee's pass is
   active, `pass_state` `active` and their `npub`. `POST /api/invites/<id>/revoke` takes back an
   open one and gives the holder the invite back.

A participant has a few invites (3 by default; `409 refused` with the reason when none are left), a
steward's are not limited. From a browser page, call the API through your server unless the Belfry
lists your origin in `API_CORS_ORIGINS` (section 8). `examples/village-notes` does all of this
(`src/app.js`, `createInvite`, `loadInvites`).
