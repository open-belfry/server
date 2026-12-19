# Airtable: a host's own base, kept in step with their events

Status: **version 1 built on branch `airtable`** (2026-12-17); tested against an in-process fake
of the Airtable calls only, **never against the real Airtable**. Rules: SRV-100 … SRV-104 in
`requirements/server.md`. Code: `belfry_onboarding/airtable.py` (the plugin, the round, the
API), `belfry_onboarding/airtablepage.py` (the console page), tests `tests/test_airtable.py`.

> "a steward user should be able to connect an airtable base to sync list of users and their
> application status per event (that the steward is a co-host of) with the ability to change the
> status in airtable as another interface (exactly as if I'd ask my agent to do it for me, it
> should be recorded as my airtable did it "Xavier via airtable") and also the list of answers."
> (owner, 2026-12-17)

## 1. Two switches

- **The belfry's**: an app a belfry admin adds or removes on the console's Apps page, like Sales
  and Printed cards (`features.py` `airtable`: "Airtable: hosts keep an Airtable base in step
  with their events"). A new belfry does not have it. Off: `belfry.<domain>/plugins/airtable`, its forms
  and `POST /api/v1/airtable` answer **404**, the menu does not show it, the round does nothing
  (connections and tokens stay, unused, until it is added again).
- **The member's**: any member (an active pass that is not a guest's or an agent's,
  `whois.kinds`) who hosts at least one event (creator or co-host, `events.Event.hosts`) connects
  **one** base. Guests `403 guest`, agents `403 agent`, anyone else `403 not_member`.
- **Own register only**: a belfry on Odoo answers `409 unsupported`.

## 2. Connecting

The member gives an Airtable **personal access token** and the **base** (its id `app…` or any
address of the base: only the id, `app` + 14 letters and digits, is taken from it).

The token needs these **scopes**, and the base added to it (airtable.com/create/tokens):

| Scope | For |
|---|---|
| `data.records:read` | reading the rows (a status changed in Airtable) |
| `data.records:write` | writing, updating and removing rows |
| `schema.bases:read` | finding the two tables and the base's name |
| `schema.bases:write` | making the two tables and any field they miss |

The member must be at least a creator of the base (Airtable asks it for schema writes).

Before anything is saved the belfry checks the token against Airtable: `GET /v0/meta/whoami`,
`GET /v0/meta/bases` (the base's name, to show it), then makes the tables (§3). Refused (401 /
403): `422 token_refused`; no such base: `422 base_not_found`; Airtable not answering:
`503 airtable_unavailable`; nothing is kept.

**The token is a secret** (SRV-101): kept in `airtable-secrets.json` next to the register (mode
600, written atomically, keyed by the member's key), never in the register, an answer, a log
line or an error. Shown back as "saved" and its last 4 characters at most. Disconnect deletes it.
The rest (base, switches, last results, what the belfry last wrote per row) is in
`airtable.sqlite` next to the register.

## 3. What goes to Airtable

Two tables, made by the belfry when missing (fields it misses are added; nothing it finds is
changed or removed). Names are fixed.

**`Belfry applications`**: one row per person per switched-on event the member hosts.

| Field | Type | What |
|---|---|---|
| Name | single line text (primary) | the person's name (their profile), "Someone" without one |
| Event | single line text | the event's title |
| Username | single line text | `name@<domain>` when their profile's NIP-05 is one of this belfry's |
| Ticket | single line text | the ticket's title |
| Status | single select | Pending, Approved, Declined, Going, Waitlist (below) |
| Applied at | date and time (UTC) | their latest application (9021) |
| Decided by | single line text | "Ada", or "Ada via Airtable" (§4) |
| Answer | long text | the application's text (the 9021's content: the answer to the ticket's question) |
| Updated at | date and time (UTC) | when the belfry last changed the row |
| Sync note | single line text | a fixed sentence when a change made in Airtable was done or put back |
| Belfry id | single line text | `<event d>:<pubkey>`: the belfry's key for the row |

Status, from `events.people`: a ticket held whose type asks (closed, or priced) **Approved**; a
ticket taken freely, or a member's own RSVP "going" on an event with only the implicit ticket,
**Going**; an open application **Pending**, or **Waitlist** when it says `waitlist`; taken out
by a host **Declined**.

Applications recorded at the belfry (docs/event-applications.md: own register and format 3, no
9021 in the group) are rows too, from the record: `pending` → **Pending** (or **Waitlist**),
`approved` (may pay, not in yet) → **Approved**, `declined` and `withdrawn` → **Declined**; in the
event → Approved / Going as any holder. Applied at = the record's; Decided by = the record's
host, "via Airtable" from its `decided_via`. Answer stays empty (the answers are in the encrypted
thread, §8). A decision goes through `events.decide`, which answers the record; Approved for
someone who withdrew is refused (theirs to apply again).

**`Belfry answers`**: one row per person, event and question: Name, Event, Question (the
ticket's prompt), Answer, At, Belfry id (`<d>:<pubkey>:<ticket id>`). Only applications with a
text.

**Only what a host already sees in the apps.** No e-mail address (the hosts' own attendee list
has none). Nothing of events the member does not host. `Belfry id` cannot be hidden through
Airtable's API: the field's description says it may be hidden, and the member hides it in their
view if they like.

Rows **go away** at the next round when: the person is no longer listed for the event (withdrew),
or was removed from the belfry (they have passes and none is active or pending, unless the hosts
declined them; a key with no pass at all, an outside Nostr key that applied, stays); the event is
switched off; the member no longer hosts it. A row without a `Belfry id` (made by the member) is
never touched. If two hosts write into one base, each removes only rows of events it keeps or rows
it wrote itself. Disconnecting leaves the tables as they are.

### The members list (a steward's)

> "Stewards of the belfry should also be able to sync the list of members of the belfry with
> their email address and name and roles and profile data. Add that as an option with toggle
> above the list of events." (owner, 2026-12-19)

A third table, `Belfry members`, made in the base only when its switch is turned on. The switch
is among the connection's own (`d` = `@members`, which no event has), and only a **steward**
(an admin of the belfry, `apps.admin_pubkeys`) may turn it on: `403 not_steward` for anyone
else. A steward connects a base even when they host no event.

One row per member, as the console's Members page lists them to a steward: active passes,
without guests, agents and testers. Fields: Name, **Email**, Username (name@domain, when they
have one), Role (the role's label, `roles.py`), Member number, Member since, About, Website,
Picture (the three from their profile, kind 0; a link is kept only when it is `https://`), and
the key `Belfry id` (`@members:<the register's contact number>`). This is the one place an
e-mail address goes to Airtable; the event tables never carry one. An address that is not
proven yet is never sent: the register keeps it apart (`belfry_pending_email`), and a contact
with one waiting has an empty Email.

Read-only: nothing changed in Airtable comes back, and a changed cell is written over at the
next round. Each round asks again whether the owner is a steward; when not, the rows are
removed and the page says "You are no longer a steward: the members were removed from your
base." Turned off: the rows are removed (the empty table stays). Profiles that can't be read:
the rows stay as they are this round.

## 4. A status changed in Airtable is the host deciding

Each round reads the rows. Where `Status` differs both from the belfry's and from what the belfry
last wrote there, the member changed it in Airtable:

- **Approved**, for someone Pending, Waitlist or Declined: the belfry approves;
- **Declined**, for someone Pending, Waitlist, Approved or Going with a ticket: the belfry declines
  (a member's own RSVP is theirs: refused);
- anything else (Going, Pending, Waitlist, empty, a new option): refused.

An allowed change runs `events.decide`, the very code of `POST /events/<d>/decide`, acting as
the connection's owner, who must host the event **at that moment** (the event is read again just
before). The groups key publishes the 9000 / 9001 with `["by", <owner>]` and **`["via",
"airtable"]`** (as `["via", "mail-client"]` on a sent card: no new kind, no new format). The
watcher then mails the person as for any decision. The row then shows the new status, "Decided
by: <Name> via Airtable" and the Sync note "Approved through Airtable." / "Declined through
Airtable.".

A refused change is put back to the belfry's status with a fixed Sync note (`airtable.NOTE`). A
change the belfry makes (in the apps) goes to Airtable at the next round. **The belfry is the
truth; Airtable is another interface.**

Wording of who decided: the server words it in Airtable's "Decided by" and its log. The apps word
the activity lines and the guest list themselves from the 9000 / 9001: they should read `via`
too and say "<Name> via Airtable" (to do in the web chat, iOS and Android).

## 5. The round

- Every 2 minutes (`airtable.running`, its own loop in the service), for every connection with
  at least one event switched on and a token Airtable did not refuse; **one connection at a
  time**. "Sync now" runs one round for the member (`409 busy` while one runs for them).
- Under 4 calls a second per base (`GAP` 0.26 s; Airtable allows 5), 10 records per call. A 429:
  wait 30 s, try again, at most 3 tries a call; then the round stops and the next one tries.
- 401 / 403 from Airtable: the connection is marked "Airtable refused the token. Save a token
  again." and gets no more rounds until its owner connects again with a token Airtable accepts.
  It never loops hot.
- Another failure: each switched-on event shows "Airtable did not take the changes; tried again
  at the next round."
- An event that can't be read: its rows stay as they are this round.

## 6. The page: `belfry.<domain>/plugins/airtable`

A column of the console's Plugins page (`plugins.py`), where a belfry's other plugins are. The
first place, `belfry.<domain>/airtable`, sends there. Plugins is the admins' page; once the
belfry has the Airtable app, every member sees Plugins in the menu, with Airtable as its only
row (the belfry's own plugins, Stripe, Odoo, Invoicing, E-mail and the testers, stay the
admins': 403). The row's chip is the viewer's own connection: Not connected, Connected, Needs
attention.

The column keeps the two levels apart, in this order (owner, 2026-12-17: "it should be clear
what data I'm actually sharing… it's basically the equivalent of adding an agent that will sync
airtable for me"):

1. **On this belfry**: an admin added the app; that makes it available and shares nothing, the
   belfry has no Airtable account. An admin also reads how many members connected a base (a
   count: never their bases, tokens or rows) and where to remove the app (Apps).
2. **Your connection**: not connected, "nothing of yours goes to Airtable" and the connect form
   (token as a password field, base, the scopes to tick). Connected: the base's name, "Token
   saved, ending in abcd", the last round, **Sync now**, **Disconnect** (asks first).
3. **Members** (stewards only): one toggle, "Members of the belfry", above the events, with
   the warning that it sends every member's e-mail address to the base.
4. **Events to sync**: the events the member hosts, each with a **toggle** (the console's one
   toggle, `consoleui`: a switch that saves at once) and its last result ("In step · 12 people").
5. **What Airtable gets**: the fields of a row in a person's words, what is sent now ("Now: 2
   events, 37 people", from the last round), that whoever can open the base sees it, and what is
   never sent (e-mail addresses, events turned off or not hosted, the rest of the belfry,
   end-to-end encrypted answers).
6. **What Airtable may do in your name**: the one thing, Status to Approved or Declined on a
   pending row, recorded as "<Name> via Airtable".

Fixed sentences only, chosen by key (`airtablepage.MSG`, signed flash cookie); nothing from the
URL, the form or Airtable is written back except the base's name and the events' titles. Every
button and toggle locks while its action runs (busy.js).

## 7. The API: `POST belfry.<domain>/api/v1/airtable` (NIP-98)

| `action` | body | answer |
|---|---|---|
| `status` (or none) | | the status below |
| `connect` | `{token, base}` | the status |
| `disconnect` | | the status |
| `event` | `{d, on: true \| false}` | the status |
| `event` | `{d: "@members", on}` | the members list (stewards; `403 not_steward`) |
| `sync` | | the status, after one round |

Status: `{available: true, connected, base: {id, name} | null, token: {saved: true, last4} |
null, refused, round_at, events: [{d, title, start, on, last: {at, ok, text, people} | null}]}`.

Errors (`{error, message}`): `404 not_found` (the belfry has no Airtable app), `409 unsupported`,
`403 guest | agent | not_member`, `422 invalid`, `409 no_events`, `422 token_refused`,
`422 base_not_found`, `503 airtable_unavailable`, `409 not_connected`, `404 unknown_event`,
`409 busy`.

## 8. Known limit, and version 2

The new event questions (branch `event-applications`) are **end-to-end encrypted**: the belfry
can't read those answers, so version 1 sends only what the server reads today (the 9021's text).
Owner, 2026-12-17: the Airtable connection may act as one of the owner's devices so the belfry
can read the encrypted answers of the events that owner hosts. **Version 2**, after
event-applications is on main: a server-held device key per connection, listed as a "reader" on
the owner's device list, shown in the owner's Devices as "Airtable", removed on Disconnect
(contract to come from the lead).

## 9. Never run against the real Airtable

Everything here was tested against `tests/test_airtable.py`'s fake (whoami, bases, tables,
fields, list / create / update / delete records, 401, 404, 429). Not checked for real: Airtable's
exact answers to a token missing one scope (the fake answers 401 / 403 as the docs say), whether
the base's default primary field type and the `dateTime` options are taken as sent, the record
limit of 10 per call, and a select option made by `typecast` when someone renamed an option.
