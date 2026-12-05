# Offers that cover several tickets, and a place to stay (ONB-87)

Status: **built** on the server (2026-12-05; `services/onboarding/belfry_onboarding/stays.py`,
tests `tests/test_stays.py`), §5 excepted; not deployed, never run against a live relay. Where
the build differs from the text below: "Differences from the contract", at the end. Asked by the owner through the community
website's agent and to the lead: several days on one request; a host's reward shown and
applied without a code; "Host is indeed a member once his proposal to host has been approved
and becomes the steward of the closed group of his house. And he can invite people in the
closed group. And guest can apply to join such group." Builds on `docs/sales.md` §4 (offers),
§10 (tickets), §12 (steps), `docs/requests.md`.

## 1. One request, several tickets

`POST /offers` takes `tickets`: a list of 1 to 14 ticket ids (the 30402's `d`), instead of the
single `ticket` (still accepted; `ticket` = `tickets[0]` in answers for old readers). Every
ticket is checked as `ticket` is today. Approval at N% gives ONE grant: N% off each listed
ticket, once each. The request's card, mails and `GET /requests` items say "3 day tickets"
with their events' titles; `tickets` is in the item.

## 2. Grants: what an approval is worth

An approved offer holds `grants`: `[{"percent", "tickets": [ids] | null, "product": id | null,
"uses": n, "used": [order ids]}]`. Today's approval is one grant with `uses` 1 on its ticket
or product; §1 makes one grant per listed ticket; a host's reward (§4) is one grant over a set
of tickets with `uses` = person-nights, or one on the full pass.

A grant is used **without a code** by its owner: an order by the offer's author (their key,
a site session of their account, or a checkout with the request's thread key, as `offer` on
`POST /checkout` today) for a ticket or product a grant covers gets the best unused grant.
The personal code of today is still mailed and still works for the single-ticket case.
`GET /events/<link>` for a signed caller: each ticket in `tickets` gains
`"discount": {"percent", "request": <number>}` when a grant of theirs covers it, and
`GET /products` items the same; `GET /checkout/<order>` shows `total.percent_off` as today.
A test order never uses a grant up; a cancelled or expired order gives its use back.

## 3. A place to stay: the request

`POST /offers` with `"label": "stay"` (kind `in_kind`) and:

- `days`: the nights they can host (ISO dates, 1 to 30, each once),
- `place`: `{"name": 1–60 characters, "bed": "couch" | "room", "people": 1–10 (default 1),
  "zip": ≤ 12 characters}`.

No `ticket`, `tickets` or `percent`: 422 `invalid` when sent. The **zip is never public**: not
in the message, not in `GET /requests`, only for admins in the console and for the author.
The public card says the place's name, couch or room, how many people, the nights.

**Reward.** person-nights = nights × people. The belfry's sales setting `stay_reward` says
what that is worth: `{"full_from": 4, "full": {"percent": 100, "ticket": <id> | "product":
<id>}, "night": {"percent": 40, "tickets": [ids]}}` → at least `full_from` person-nights: the
`full` grant, once; fewer: `night.percent` off any of `night.tickets`, person-nights times.
Without the setting: 409 `stays_off`. The answer and `GET /requests/<id>` carry
`"reward": {"percent", "what": "full" | "night", "count", "tickets" | "product"}`; it is
what an approval will grant, and the admin who approves sees it on the card. An admin may
still approve another amount from the console.

## 4. Approved: a member, and the steward of their house

When a stay offer is approved (button, console or API):

1. the reward's grant is made (§2), and the approval mail says what it is worth and that it
   applies when they buy, signed in with this address;
2. **the author becomes a member** on the account they asked with (the existing path that
   makes a guest a member on the same key: default role, username from their name, the
   welcome mail once); a member already stays as they are;
3. **the house's group is made**: a closed, private group named after the place (id
   `pod-house-<6 random characters>`: a group as the apps know one, so it shows under Groups), the author its steward (the group's admin, as
   `POST /group-roles` makes one), with `["house", "1"]` on its
   metadata (and nothing naming the request: a private group's metadata is readable by members). As steward they invite people and accept those who ask (the existing group
   mechanisms). It is a private group: encrypted, hidden from non-members, never public.
4. `GET /requests/<id>` for the author (`me`) gains `"group_url"`: the chat's link to the
   group; the approval mail carries it too. Nobody else is ever given the group or its id.

Declined or withdrawn before approval: nothing is made. Approving twice makes nothing twice.

## 5. Not built yet (waiting for the owner)

How a **guest** who asks to stay reaches the house's group: guests are kept out of encrypted
conversations today, so a guest the host accepts could not read it. Until that is decided,
people ask the host in the request's public thread, and the host invites them from the chat
(a member link or a guest link, as for any group).

## 6. As built: what the answers carry

- `POST /offers`, `GET /offers/<id>`: `tickets` (the ids, when the request listed them),
  `place` (without `zip`; with it for the author: a website session's answer, and
  `GET /offers/<id>`), `reward`; for the author of an approved one also `grants` and, once the
  group is made, `group_url`.
- `GET /requests` items and `GET /requests/<id>`: `tickets` (ids, else null), `ticket_list`
  (`[{"ticket", "ticket_title", "event_link", "event_title"}]`, else null), `place` (never the
  zip, else null), `reward` (else null). `percent_asked` of a stay offer is the reward's percent.
  `me` (the author) gains `offer`, `state`, `grants`, and for a host `place` (with their zip) and
  `group_url`.
- `GET /events/<link>` and `GET /products`, signed (NIP-98; a website session acts as its
  account): `discount: {"percent", "request"}` on what an unused grant of the caller covers;
  the key is absent otherwise. A signed `GET /products` is `no-store`; unsigned it is the public,
  cached list as before.
- The message of the request (kind 9 in the requests channel): one `["ticket", id]` tag per
  listed ticket; for a stay `["place", name, bed, people]`, `["offer-label", "stay"]`,
  `["offer-days", …]`, `["percent", <the reward's>]`, and two buttons of `belfry:offer-decide`:
  `offer-<the reward's percent>` ("Approve") and `offer-no`. A request with several tickets or
  a place carries `["offer-lead", line]`: the first line of the message's text ("2 tickets:
  …", "A place to stay: <name> · a room for 2 people · 3 nights. On approval: …"), which is
  not the person's text: `body` in the API leaves it out and their edits keep it.
- The house's group: kind 9007 `[["h", "pod-house-xxxxxx"], ["closed"], ["private"], ["by", host]]`,
  9002 with `name` = the place's name, `closed`, `private`, `["house", "1"]`,
  `by` (no tag naming the request); 9000 `["p", host, "admin"]`, `["role", "admin"]`; all by the
  groups key. Nothing else is published about it (no line in the town square, no first message:
  a private group is encrypted by the apps).
- Console, `belfry.<domain>/sales` → Offers in kind → "A place to stay: what it is worth": the
  rule as JSON (empty = off). Saved only when it has the shape of §3, percents 20 to 100, and
  every ticket and the product exist. A stay offer's row shows the place with its zip and what
  an approval gives.

## 7. Differences from the contract

1. **A grant is a row of the codes table**, bound to the author's key and address like the
   personal code always was; the offer keeps `codes` (and `code` = the first, for old readers)
   and `grants` is computed from them. Why: the codes already have the lock that counts uses,
   a test order's own count (`test_used`), and the use an unpaid order gives back; a second
   ledger next to them could give one approval twice (once by its code, once by its grant).
   Seen from outside it is the contract's shape, except that `used` lists live orders only (a
   test order's use is not in it, as it takes none).
2. **§1 says "ONE grant", §2 "one grant per listed ticket"**: built as §2 (one grant per ticket,
   `uses` 1 each).
3. **Several tickets or a place: no code in the mail.** The single-ticket and product mails are
   unchanged (the code is mailed and works); the others say that it applies by itself.
4. **A stay is recognised by `place`**, not by `label: "stay"` alone: the label with a
   `product` or a `ticket` and a `percent` is the offer in kind of `docs/sales.md` §12, which
   existing forms send and which keeps working. `place` without `label: "stay"` is 422.
5. **Applying a grant needs no `offer` in the body**, but then only the two proofs that need no
   header: the key that made the request, or an account whose proven address is the request's.
   The thread key (`X-Thread-Key`) proves an author only together with `"offer": <id>`, as
   today (a thread key says nothing without the thread it belongs to).
6. **The reward's shape is the rule's, the percent the admin's.** The card's button approves at
   the percent the rule gave when the request was made; the console may send another (20 to
   100). If the rule changed in between, the shape (full / night, which tickets) is the rule's
   at approval. With the rule removed, approving answers 409 `stays_off` and nothing changes.
7. **The reward rule's percents are 20 to 100** (the range an approval takes), `full_from` 1 to
   300, `night.tickets` 1 to 31.
8. **`reward` for a full pass says `"product": id`; for a full ticket `"tickets": [id]`.**
9. **The Odoo register**: `POST /offers` answers 409 `unsupported` there, as it always did, so
   no stay offer can exist to approve; `stays.settle` does nothing without the own register.
10. **The group's link** uses the chat's address (`chat.<domain>/#/c/<id>`). A belfry that
    runs the older app suite (`OSV_APPS=1`) has no such address for a group: `group_url` is
    then the chat's home, or absent.
11. **When the group can't be made at once** (no account for the address yet, the signer or
    the relay down), the approval and its grant stand, the mail leaves without the link, the
    sales tick tries again every 15 minutes (once a day after 20 failures, never given up), and
    a second mail ("Your house's group: …") brings the link. The group's id is written on the
    offer before anything is published, and a second run publishes no second creation.
12. **Who the account is**: the one the request's thread was posted by; else the key that
    signed the request, when it is an account; else the account of the proven address, made
    then (the way a thread from the web makes one, as a guest of the requests channel) and
    turned into a member (`roles.make_member`: default role, username, welcome mail).
13. **Not built**: §5; a multi-ticket request counts on the first ticket's event only in
    `GET /events/<link>/activity`; the console shows the rule as JSON, with no pick-lists.

## 8. Not verified

Fakes only. Never run against zooid: that it takes a 9007 with `closed` and `private` from the
groups key, keeps the `house` and `request` tags on the 39000, and hides the group. Known from
before: zooid serves a private group's 39000 (its name, and so these two tags) to any relay
member; only its messages are hidden. The apps list groups by the `pod-` prefix: whether a
`pod-house-` id is a group for them (ids starting with `pod-`).
