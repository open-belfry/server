# Event screen, tickets, check-in, roles in a group

Built 2026-11-15 (server: `services/onboarding/belfry_onboarding/checkin.py`, tests
`tests/test_checkin.py`; web chat: `src/ui/EventScreen.tsx`, `src/ui/CheckIn.tsx`,
`src/core/checkin.ts`). The events themselves (NIP-52 event, its NIP-29 group `ev-<d>`, ticket
types as kind 30402, a ticket = a 9000 with a `ticket` tag) are described in `events.py`'s module
docstring and in the events protocol note (work/events-design/PROTOCOL.md in the belfry agent's
workspace).

Xavier's request (2026-11-15): opening an event shows a header with the event and my RSVP, half
pulled down, that can be pulled further down (who organises, who comes, the description) or up
(the chat); a switch between Chat, Photos and People; "Get tickets" or "Show my ticket"; the
ticket's QR opens the event with a check-in card for the event's host, co-hosts and stewards; on
the day those see "Check people in" (scan, or pick from the list). People lists show no tag icon;
tapping a person opens their profile, where a group's admins set the person's role in that group.

All calls are NIP-98 signed, under `https://belfry.<domain>/api/v1/`. Errors are
`{"error": "<code>", "message": …}`; clients show a fixed text per code, never the message.

## 1. Roles in a group (a channel, a group, an event)

| Role | What it is | UI word |
| --- | --- | --- |
| `admin` | an open channel / group: the relay's 39001, plus everyone put in with the admin role (below). A closed group: only its creator and its stewards by role (below, "Who runs a closed group"). An event (`ev-`, `ws-`): only its creator and its co-hosts by role (below, "An event's hosts") | Admin; in an event the creator is "Host", the others "Co-host" |
| `steward` | events only: may check people in and see the attendee list | Steward |
| `member` | everyone else in the group | Member; in an event "Attendee" |

**Admins by role.** zooid (the groups relay) has no per-group admins: its 39001 lists the relay
owner, the keys with the `moderategroups` method (the community's admins, patch 0003) and the
group's creator, and it refuses moderation events from anyone else. A per-group admin is
therefore a Belfry convention on top of the relay's events: the latest 9000/9001 for that key in
the group is a 9000 whose `p` tag carries `admin` (`["p", <key>, "admin"]`, as co-host links
always did). A 9000 tagged `["role", "member"]`, or a 9001, ends it. A ticket's 9000 (no `role`
tag) does not. The server (`checkin.role_admins`, used by `events.hosts_of` and
`mail.group_admins`) and the chat (`model.ts`) read it the same way. What such an admin does on
the relay goes through the belfry, signed by the groups key (decisions on applications,
check-in, roles, deleting a message or a thread: `POST /message-delete`,
[moderation.md](moderation.md)); moderation events they sign themselves (a 9000, a 9002 metadata edit) are
refused by the relay. A relay patch would lift that; not done (see "Open" below).

**Who runs a closed group (2026-12-09).** The owner: a belfry steward (a belfry admin) is not
automatically a steward of a closed group, as they are not of an event (requirements MOD-9,
MOD-10; MOD-11 is the lead's ruling, to confirm by the owner). A **closed group** is any group
that is not an event's and whose metadata carries `closed`: a group by application (`pod-…`),
a closed channel, a private group (`closed` + `private`). Two kinds of action:

- **Running it** belongs to the group's **own stewards** only: its **creator** (the author of
  its first 9007, or, when the groups key made it for someone, a printed card or an approved
  stay, the key in its `by` tag) and the **stewards by role** (the latest 9000/9001 per key is
  a 9000 with `["p", key, "admin"]`). The relay's 39001 counts for nothing here: it names every
  belfry admin. A belfry steward runs a closed group only by being one of those.
- **Keeping the belfry safe** stays with the belfry's stewards everywhere they can see, next
  to the group's own stewards.

| In a closed group | Its own steward (creator, steward by role) | A belfry steward who is neither | A member of it |
| --- | --- | --- | --- |
| Settings: `POST /group-meta` name, about, picture, `closed`, `private`, `prompt`, `vouches` | yes | 403 `not_allowed` | 403 |
| Requests to join: `POST /group-requests/decide` (admission by vouches is unchanged, [membership.md](membership.md)) | yes | 403 `not_allowed` | 403 |
| Roles: `POST /group-roles` `admin` / `member` | yes | 403 `not_allowed` (but see "No steward left") | 403 |
| Inviting: `POST /channel-invites`, `POST /channel-guests` | yes | 403 `not_allowed` | yes (whoever has the channel, 2026-11-10) |
| Forwarding its mail, checking an address: `POST /mail-forward`, `POST /mail-alias` `check` | yes | 403 `not_allowed` | 403 |
| Choosing its address: `POST /mail-alias` `alias` | only when also a belfry admin | 403 `not_allowed` | 403 |
| Shared inbox on / off (the 30078 `belfry:inbox:<channel>` the server reads), answering as the channel by e-mail | yes | not counted / refused | no |
| Its printed card, who joined by it: `GET /groups/<id>/card` | yes | 403 `not_allowed` | 403 |
| Remove a message: `POST /message-delete` | yes | **yes** | own messages |
| Remove a person: `POST /group-roles` `removed` (never the creator: 409 `always_admin`; never its last steward: 409 `last_admin`) | yes | **yes** | 403 |
| Archive / unarchive: `POST /group-meta` with `archived` and nothing else | yes | **yes** | 403 |
| Delete it while nobody wrote in it: `POST /group-delete` | yes | **yes** | 403 |
| Retire its printed card (its link brings nobody in any more): `POST /cards/<id>/retire` | yes | **yes** | 403 |

**No steward left** (MOD-11, the lead's ruling, to confirm by the owner). When none of a closed
group's own stewards holds an active pass on this belfry any more (the creator left, the
group was made by the belfry's own key for nobody, the relay keeps no 9007 for it), a belfry
steward may appoint **one of the group's members** as steward (`POST /group-roles` `admin`;
the person must be in the group and hold an active pass: 409 `not_in_group`, 409 `not_member`;
the usual 409 `agent`, 409 `guest_not_saved`), and nothing else: not themselves unless they are
a member of the group, no settings, no requests. Once a steward with a pass exists, the
appointing power is gone.

In a closed group the belfry's admins are no longer "always admins": only the creator is (409
`always_admin`), so a belfry admin who joined a closed group is a member like any other, can be
made steward of it, made member again, or taken out by its stewards. A belfry steward is not a
member of a closed group and joins it like anyone.

**Open channels and open groups are unchanged**: the relay's 39001, the creator, the admins by
role and the belfry's admins run them. A belfry steward who closes an open channel they did not
make hands it to its own stewards from then on (and may need the rule above to get one).
**Events are unchanged** (below).

One place decides (`checkin.runs`, `checkin.keeps_safe`, `checkin.orphaned`;
`GroupState.running` is the set of people who run a group; `mail.group_admins` returns it).

**What an app reads to show or hide controls.** Everything is computable on the device: the
group's `closed` tag (39000), its creator (first 9007, `by` when the groups key signed it), the
stewards by role (latest 9000/9001 per key), belfry.json `admins`. Run-controls (settings,
requests, roles, invite-as-steward, mail, card) show for creator ∪ stewards by role when the
group is closed, and as before when it is open; the safety controls (delete a message, remove a
person, archive, delete) also show for belfry admins. The server says the same, and the one
thing a device can't know (whether a steward still has a pass), through
`POST /api/v1/group-powers {"channel"}` (NIP-98, anyone with an active pass or a belfry admin):

```json
{"channel": "pod-garden", "closed": true, "runs": false, "safety": true, "appoint": false,
 "stewards": ["<hex>", "…"]}
```

`runs`: the caller runs it (any group, an event included: its hosts). `safety`: the caller has
the safety actions (for an event: only its hosts here; a belfry admin still deletes a message
there, [moderation.md](moderation.md)). `appoint`: the caller is a belfry steward who may
appoint a steward now ("No steward left"). `stewards`: who runs it; empty for a caller who is
neither in the group nor a belfry admin. Errors: 403 `not_allowed`, 404 `not_found`,
422 `invalid`. `POST /mail-alias`'s `may_set` follows the rule too.

**Known limits.** The rule is enforced by the server's endpoints and by the apps, not by the
relay: zooid (patch `moderategroups`) still accepts a 9000 / 9001 / 9002 / 9005 / 9008 that a
belfry admin signs and sends to the relay directly, and its 39001 still lists them for every
group. In particular a 9000 with `["p", key, "admin"]` makes a steward by role whoever signed
it, so a belfry admin who signs one for themselves on the relay becomes a steward of the group
in the server's eyes too (it leaves a signed trace in the group). The server-read settings signed on the device (the shared inbox) count only from the group's own
stewards; the web page setting (`belfry:web:<channel>`) and pins still count from a belfry
admin, in closed groups too. A private group's messages can't be seen by a belfry steward who
is not in it: there the safety actions are archiving, deleting an empty group, removing a
person, and deleting a message whose id they were given.

**An event's hosts (2026-11-26).** Xavier: "Only the person who created the event and the person
invited as co-hosts should be admins of the event and seen as co-hosts. Any co-host can remove
any co-host." (requirements EV-14). For an event group (`ev-<d>`, older `ws-`) the admins, hosts
and co-hosts are exactly:

- the **creator**: the author of the group's first 9007, or, when the groups key made it for
  someone (a printed card), the key in its `by` tag; when no 9007 is seen, the author of the
  event's oldest version;
- the **co-hosts by role**: the latest 9000/9001 per key is a 9000 with `["p", key, "admin"]`
  (co-host links, accepted co-host invitations, `POST /group-roles` `admin`, the migration below).

The relay's 39001 (the relay owner, the community's admins, the groups key) counts for nothing
here: a belfry admin who neither made the event nor was invited hosts nothing. This one set
(`events.hosts_of` → `Event.hosts`, `checkin.GroupState.admins`, `mail.group_admins`) decides
everything about the event: which version is the event (the newest by a host), status labels,
tickets and their deletions, `PUT /<d>/slug`, `/decide`, `/group-roles`, `/group-meta`,
co-host links and invitations, meeting guests, `may_check_in` (hosts, co-hosts and stewards;
not a belfry admin who doesn't host), and the API's `hosts`, `hosted_by`, `me.host`, `me.roles`.
Each entry of `hosts` and `hosted_by` is `{"pubkey", "name", "slug"}`; `slug` is the person's
profile page (`/villagers/<slug>`) only when the caller may open it (the rule of
`GET /villagers/<slug>`), else null, so a page never links to a 403 (2026-12-15).
Any host (the creator or a co-host) changes any co-host's role, removal included; the creator
can't be made member / steward or removed (409 `always_admin`), so an event always keeps a host.
The apps' "Remove as co-host" sets role `member` (still attending: ticket / RSVP and the chat
kept); role `removed` takes the person out of the event (the profile's "Remove from ‹event›").
Relay-level moderation by the belfry's admins (their own 9000/9001/9005 on zooid) is untouched.
Channels and groups keep the rules above.

**Migration (once, at start).** So that edits made under the old rule keep counting: for every
event whose newest version by an old-rule host (39001 ∪ creator ∪ by role) is signed by someone
who is now neither the creator nor a co-host by role, the server makes that person a co-host by
role: a 9000 `["h", ev-<d>] ["p", key, "admin"] ["role", "admin"] ["migrated", "hosts"]` by the
groups key, one log line per person (key cut to 8 characters). Done once per belfry (param
`hosts-migration-2026-11-26` in events.sqlite); a run that can't publish is tried again at the
next start (`checkin.migrate_event_hosts`). Known case: OSV's `h9ptvr`, last edited by a belfry
admin.

**Stewards.** Kind 1985 by the groups key in the group: `["L","belfry/group-role"]`,
`["l","steward","belfry/group-role"]` (or `"none"` to clear), `["p", key]`, `["h", group]`,
`["by", caller]`. The latest per `p` wins; labels by any other key count for nothing.

`POST /group-roles {"channel": "<group id>", "pubkey": "<hex>", "role": "admin"|"steward"|"member"}`
by an admin of the group or a belfry admin (for an event: by one of its hosts only) →
`{"role": "<now>"}`.

- admin: a 9000 `["h", g] ["p", key, "admin"] ["role", "admin"] ["by", caller]`; a steward label
  is cleared;
- member: when they were an admin by role, a 9000 `["p", key, "member"] ["role", "member"]`; a
  steward label is cleared;
- steward: (demoted first when an admin) the steward label.

- removed (`"role": "removed"`): a 9001 by the groups key `["h", g] ["p", key] ["by", caller]`
  (for an event this also takes the ticket back, as a host's removal does), a steward label
  cleared. `always_admin` for the creator, the community's admins and the relay's keys (for an
  event: the creator only); `last_admin` when the person is the last admin (never for an event
  whose creator is known). Answer `{"role": "removed"}`. Admins by role
  can't publish a 9001 on the relay themselves: clients use this call (and the direct 9001 only
  when the belfry answers 404 without an error code, i.e. it predates this call).

Errors: 403 `not_allowed`; 409 `not_in_group` (not in the group's 39002 / latest 9000, holds no
ticket and has no RSVP for the event); 409 `last_admin`; 409 `guest_not_saved` (an admin needs an
account with an e-mail); 409 `agent`; 409 `events_only` (steward outside `ev-` / `ws-`); **409
`always_admin`** (added: the group's creator, the community's admins and the relay's own keys are
admins of the group by the relay itself and can't be made member or steward); 422 `invalid`;
503 `relay`.

### A group's name and description: `POST /group-meta`

zooid also refuses a 9002 (edit metadata) from an admin by role (checked with a Go test against
the pinned zooid). And each 9002 *replaces* the whole metadata (its 39000), so a 9002 with only a
name drops `closed`, `prompt`, `vouches`, `picture`.

`POST /group-meta {"channel", "name"?, "about"?, "picture"?, "closed"?, "prompt"?, "vouches"?}` by
an admin of the group (any kind, including by role) or a belfry admin (for an event: one of its
hosts only; for a closed group: its own stewards only, a belfry admin who is none of them
sends `archived` alone: "Who runs a closed group"). The server takes the
group's current metadata (the relay's latest 39000, without `d`), replaces only the fields sent
(`name` 1–100 characters, `about` up to 2000, `picture` an https:// URL or "" to remove,
`closed` true/false → `closed` / `open`, `prompt` "" to remove, `vouches` 0–5, 0 removes) and
publishes it as a 9002 by the groups key. Answer `{"channel", "name", "about", "closed",
"archived"}`.
Errors: 403 `not_allowed`, 404 `not_found` (no metadata), 422 `invalid`, 503 `relay`.

Since 2026-11-16 it also takes `"archived": true | false` (docs/archive.md): an archived group
refuses every other change here, and `/group-roles`, with 409 `archived`; `general` is never
archived (409 `always_open`).

Clients publish their own 9002 when they can (the relay's 39001, the creator, a community admin)
and use this call otherwise: the web chat's channel / group settings, an event's edit (name,
cover) and its tickets (closing the group when a ticket needs an application).

Also through the belfry for admins by role on the web: approving / declining an event's
applications (`/events/<d>/decide`, existing) and "Make co-host" (`/group-roles`). Not covered:
accepting someone into a closed group (pod) by an admin by role: the web hides Accept / Decline
for them (they can still vouch); the relay-level admins accept.

### Inviting a member to co-host (2026-11-21)

A host invites someone already in the community to co-host without sending a link
(`cohost.py`). Co-host **links** (`POST /channel-invites {"channel": "ev-<d>", "role": "host"}`,
guests.py) stay for people who aren't members yet: a guest is told to use one.

All NIP-98, on belfry.<domain>/api/v1, the belfry's own register only (with Odoo 409
`unsupported`). CORS: the chat's host (and approved apps) only, never the apex (published
websites) nor preview.<domain> (`discovery._chat_only`).

- `POST /events/<d>/cohost-invites {"pubkey": "<hex>"}` by a host: the creator or a co-host by
  role (since 2026-11-26 not the relay's 39001 nor a belfry admin who doesn't host it). A
  steward can't. → `{"invite": {"id",
  "by": {"name", "slug", "picture"}, "at", "state": "pending"}}`; while that invitation is
  pending, asking again answers the same one with `"already": true` (and sends no new push). A
  declined, accepted-then-removed or lapsed invitation is replaced by a new one (new `id`).
  The target needs an active pass that is not a guest's or an agent's. Errors: 403
  `not_allowed`, 404 `unknown` (no such event), 409 `already_host` (the creator or a co-host
  already, or yourself), 409 `not_member` (a guest: `"guest": true`, send a co-host link; an
  agent; nobody known), 409 `event_over`, 409 `cancelled`, 409 `archived`, 422 `invalid`.
- Push type `cohost_invite` to the invitee's phones (docs/push.md §4): title "<Inviter> invited
  you to co-host", body = the event's title, `channel` = `ev-<d>`, `url` = the event in the chat.
  Not sent when the person set `ev-<d>` to `off` in their notification settings. No e-mail.
- `POST /events/<d>/cohost-invites/answer {"accept": true | false}` by the invitee. Accept →
  `{"state": "accepted", "host": true}` after the same 9000 a co-host link publishes (by the
  groups key: `["h", "ev-<d>"] ["p", <key>, "admin"] ["invited-by", <inviter>]`,
  `guests._make_host`). Decline → `{"state": "declined"}`, nothing on the relay. Errors: 404
  `no_invite` (nothing pending), 409 `event_over`; on accept also 409 `cancelled`, `archived`,
  `not_member`, 503 `relay`. "Ignore" is the app's own: nothing is sent.
- `POST /events/<d>/cohost-invites/withdraw {"pubkey"}` by a host → `{"withdrawn": true}` (the
  invitation is deleted); 404 `no_invite`.
- `GET /events/<link>`, in `me`: `cohost_invite` = `{"id", "by", "at"}` while the viewer has a
  pending invitation, else null; for hosts also `cohost_invites` = `[{"pubkey", "person": {"name",
  "slug", "picture"}, "by", "state": "pending" | "declined" | "accepted", "at"}]` (`at` = when
  answered, else when sent; `pubkey` is for withdrawing, never to be shown).

- `GET /me/cohost-invites` (NIP-98 by the invitee, 2026-12-15) → `{"invites": [{"id", "d",
  "link", "title", "start", "url", "by": {"name", "slug", "picture"}, "at"}]}`: every pending
  invitation of the caller, soonest event first, so an app shows them where people look (the
  calendar) and not only on the event's page, which an invitee outside the event's group may
  never open. Accepting or declining stays `…/cohost-invites/answer` on each event.

Storage: register table `cohost_invites`, one row per (event `d`, key). A pending invitation
lapses when the event is over or 30 days after it was sent: it reads as gone (not listed, not
answerable) and may be sent again.

### Inviting people to an event (2026-11-22)

A host invites people to an event, or to a meeting (a meeting is an event), on the event itself.
Nothing is asked of the belfry: the host's app publishes two things.

- **The invitation**: a new version of the NIP-52 event (kind 31922 / 31923, same `d`) with one
  tag per invited person, `["p", "<pubkey hex>", "", "invited"]`, next to all its other tags. A
  later version without the tag takes the person off the list. It counts only on the version
  the belfry reads as the event (`events.load`): the newest one signed by the event's maker, an
  admin of `ev-<d>` (relay list or by role) or a belfry admin.
- **The line in the event's chat**: a kind 9 in `ev-<d>` with `["h", "ev-<d>"]`, one
  `["p", "<pubkey hex>"]` per person invited with it, and `["invited", "event"]`. Apps that know
  the tag draw a system line "<host> invited <names>"; only a line by the maker, a co-host by
  role or a belfry admin counts (any other is shown as an ordinary message, or not at all). The
  belfry does not read this line: it is for the apps.

The belfry's events watcher (`events.invite`, every round of the followers tick) tells each
invited person **once per (event, person)**:

- push type `event_invite` (docs/push.md §4): title "<Host> invited you", body = the event's
  title and when, `channel` = `ev-<d>`, `url` = the event in the chat;
- one e-mail "<Host> invited you to <title>": when (in the event's time zone), where if it has
  a place, a button to the event in the chat. Only to the contact's proven address (never an
  event form's unproven `event_email`, never a pending address). An agent gets the push only.

"<Host>" is the name of whoever signed that version (a person without a name reads
"Somebody"; never a key).

Who is told: someone with an active pass (member, guest, agent) who is not the event's maker
nor the signer of that version, holds no ticket of the event and has not answered it (no
kind 31925 RSVP of theirs for it). Not for a cancelled event, nor one that is over. Someone
without a pass is told once they have one, if they are still invited then.

Never twice: (`d`, key) is kept in `events.sqlite` (table `sent`, key `invite:<d>:<key>`), so a
later version, a restart, or being taken off and put back sends nothing more. Someone who had
answered already when the belfry looked is kept as told too.

No flood: the first time the watcher meets an event (key `invite-seen:<d>`), if its current
version is more than an hour old, the people it invites are kept as told without anything
sent (meetings carried these tags before the belfry told anyone; the same after a long stop).

Limits: the watcher looks at events with a version of the last 120 days, as the reminder does.
There is no setting of its own: the push follows the person's Mentions switch and the event's
level (`off` = none); the e-mail is always sent.

### An event's links, and what people going are told (2026-11-24)

Event form canvas (evmail-rsvp, evmail-change, evform-edit-confirm, evview-*), EV-60 and EV-63.
Built in `events.py` and `eventmails.py` (tests `tests/test_event_mails.py`).

**Three links, never mixed up.**

- **Join online** = the `r` tag(s) on the NIP-52 version (https only), the call link. Unchanged:
  `GET /api/v1/events/<link>` gives `links` only to hosts, ticket holders, the group's members
  and the community's members (`online` true/false for everyone); the public page
  `<domain>/events/<slug>` never shows it (it says "online").
- **Event website** = new tag `["website", "<https url>"]`: the event's own outside site (a
  conference site). Read only when it starts with `https://`, has a host with a dot, is at most
  2000 characters and has no space, control character, `<`, `>`, `"` or `\`
  (`events.website_of`); anything else counts as none. `GET /api/v1/events/<link>` returns
  `website` (string or `null`) to whoever may read the event (members-only events stay
  members-only). The public page shows "Event website: <address>" as a link with
  `rel="noopener nofollow"`.
- **Our page** = `<domain>/events/<slug>`, as before.

**The RSVP mail** (to a guest who got a place; members are not mailed, as before): subject
"You're going to <title>"; "You're going to <title>.", "When: …", "Where: <place>", "Join
online: we'll e-mail you the link 1 hour before." (a timed event with an `r` link; an all-day
one: "the link is in the event."), "Event website: <address>" (a link); button "Open the event
page" to `<domain>/events/<slug>` for a public or by-link event, else "Open the event" to the
chat; under it "<page address> · Add to calendar (.ics attached)", and `event.ics` attached.
The call link itself is never in this mail.

**Who is going** (change and link mails): ticket holders and people whose RSVP is Going, less
anyone whose own latest RSVP is not Going (`People.going_keys`, the "N going" count), with an
address (`_email_of`: the event pass's address, else the contact's). Never the signer of the
version, for a change mail. The mails greet "Hi <name>," when the person has a profile name.

**A change: tags on the new version.** The app saves a new version (same `d`, newer
`created_at`, signed by someone who may edit the event: `events.load`'s rule) with:

- `["notify", "1"]`: tell the people going ("Tell the N people going" in the Save sheet; the
  app turns it on by default only when the date, the time, the place or the Join online link
  changed). Without it nobody is mailed.
- `["changed", "<field>"]` (zero or more; start, end, location, online, title, website…): a
  hint for apps. The belfry does not trust it: it computes the change from the versions.

The watcher (`eventmails.changes`, every round) keeps, per event, the id of the version it last
saw as the event (`events.sqlite` params, `change.base.<d>`). When the event's version is a new
one, upcoming, not cancelled, carries `notify=1` and was made less than an hour ago, it compares
it with that last-seen version (the first time: the host version just before it) and lists only
what changed, in this order and these words:

- "Starts: 11:00 (was 10:00)" (the date too when the day changed: "Friday 29 January 2027, 11:00
  (was Thursday 28 January 2027, 10:00)"), "Ends: …" the same way;
- "Where: <new> (was <old>)";
- "Join online: A new link: <address>" (a link: the mail goes to people going only), or "No online
  link any more";
- "Title: <new> (was <old>)";
- "Event website: <address>", or "none any more".

A description, cover, tickets or co-hosts alone send nothing. Subject: "<title> now starts at
11:00" when the start moved (all-day: "<title> is now on <date>"), else "<title> has changed".
The mail: "<title> changed:", the lines, the page button (as the RSVP mail), then "Sent to
everyone going, by <host>. The calendar file is updated." (`<host>` = the signer's name, else
"Somebody"; never a key), with the updated `event.ics`. Once per (version, person): key
`change:<version id>:<pubkey>` in table `sent`. A version more than an hour old when first seen
(a restart after a long stop) sends nothing; several saves between two rounds make one mail
about the newest one, compared with what people were last told about. No push (the reminder has
none either); the line in the event's chat is the app's.

**The Join online link, one hour before** (`eventmails.join_links`): for a timed, not cancelled
event with an `r` link, in the hour before its start, everyone going gets, once (key
`joinlink:<d>:<pubkey>`): subject "In 1 hour: <title>"; "<title> starts at 10:00
(<zone>).", "Join online: <address>" (a link), button "Join online" (the link), then a link to the
event's page. Someone who starts going within the hour gets it at the next round. The day-before
reminder ("Tomorrow: <title>", holders, 30 h before) is unchanged.

## 2. Tickets and their QR

Who holds a ticket: a 9000 with a `ticket` tag (not taken back by a later 9001); on an event that
has only the implicit free ticket (no ticket types), also every key whose own RSVP says going
(`accepted`), with ticket `<d>:free` (decision: so a free event can be checked in too).

Ticket code: `base32(HMAC-SHA256(secret, "belfry-ticket:<d>:<pubkey>")[:10])`, lowercase, 16
characters; the secret is `PASS_PAGE_SECRET`, else `HOOK_TOKEN`. The same every time; another
event's code never matches.

`GET /events/<link>`: the viewer block (`me`, also sent as `viewer`) gains

- `ticket_code` (mine, or null), `ticket_url` = `https://chat.<domain>/events/<link>/t/<code>`
  (what the QR holds);
- `wallet` (2026-12-24, [wallet.md](wallet.md)): the same ticket for the phone's wallet, plain links
  to open, each `null` when it can't be made (no ticket, event over or cancelled, no gateway):

  ```json
  "ticket_code": "abcdefgh234567ab",
  "ticket_url": "https://chat.<domain>/events/garden-day/t/abcdefgh234567ab",
  "wallet": {
    "apple": "https://belfry.<domain>/api/v1/events/ab12cd/t/abcdefgh234567ab/ticket.pkpass",
    "google": "https://belfry.<domain>/api/v1/events/ab12cd/t/abcdefgh234567ab/google"}
  ```
- `checked_in`: unix time or null;
- `roles`: subset of `["host", "cohost", "steward"]` (the community's admins, who administer
  every group, are not listed as co-hosts unless they were invited);
- `may_check_in`: host, co-host or steward (since 2026-11-26 no longer any other admin of the
  group nor a belfry admin who doesn't host it).

Caddy (chat host): `/events/<link>/t/<code>` → 302 `/#/events/<link>/t/<code>`; the phone apps
take it as a universal / app link (`/events/*` is already in apple-app-site-association).

## 3. Check-in

- `POST /events/<d>/attendees {}` → `{"people": [{"pubkey", "name", "ticket", "ticket_title",
  "rsvp", "checked_in", "role"}], "going": n, "checked_in": n}`: the ticket holders, sorted by
  name; `role` is `host` / `cohost` / `steward` / `member`; `rsvp` is their own RSVP, `accepted`
  when they gave none.
  `{"emails": true}` (EV-119): each person also has `email`, the address the belfry writes to about
  this event (the one typed when applying, which may be unproven, else the account's), `""` when
  there is none. Only for the creator and the co-hosts, else 403 `not_host` (the stewards at the door
  get the plain list). Ask for it only when a host downloads the file, and never keep it on the
  device: the plain list is the one to store.
- `POST /events/<d>/checkin {"code"}` or `{"pubkey"}`, optional `"undo": true` →
  `{"person": {…}, "already": bool}`. `already` = it was in that state (then `checked_in` is the
  time of the first check-in). Errors: 404 `no_ticket` (also for another event's code or a code
  of the wrong shape), 409 `sign_up` and `requires_used_up` ("A ticket of the parent event",
  below), 403 `not_allowed`, 422 `invalid`, 503 `relay`.
  The code of a pass is taken at the day events it opens too (EV-109): when somebody holds a
  ticket of this event that `requires` a ticket of another event, their code for that other event
  is theirs here as well. The label is written in this event's group, as always.
- `"peek": true` (with a code or a pubkey): who it is and whether they are in
  (`already` = checked in), nothing recorded. For the card a ticket URL opens.
- Recorded as kind 1985 by the groups key in the group: `["L","belfry/ticket"]`,
  `["l","checked-in"|"not-checked-in","belfry/ticket"]`, `["p", key]`, `["h","ev-<d>"]`,
  `["by", caller]`. The latest per `p` wins; only the groups key's labels count.
- The server does not restrict the time. Clients show "Check people in" on the event header from
  00:00 local on the first day to the end of the last day, and always in the People tab's menu
  for those who may.

### A ticket of the parent event (2026-12-24, EV-118)

At a talk that is part of a two-week event, someone shows their 2-week pass. The scanner says so
and asks; a yes signs them up for the talk and checks them in.

**Which codes.** The code of anyone who holds a ticket, of any kind, of the event this one is part
of (the event's `a` tag; EV-95), or of an event that a ticket of this one `requires`. One level up:
not the parent's parent, not a sibling, not a child. A parent that is over is fine. A cancelled
parent is 404 `no_ticket`. Someone who is signed up here already is checked in at once, as before.

**1. The scan**, `POST /events/<d>/checkin {"code"}` → **409**, nothing recorded:

```json
{
  "error": "sign_up",
  "message": "Lina Moreau has a 3-day pass of Open Source Village 2027 and is not signed up for this event.",
  "person": {"pubkey": "<hex>", "name": "Lina Moreau", "ticket": "", "ticket_title": "",
             "rsvp": null, "checked_in": null, "role": "member"},
  "from": {"event_link": "opensourcevillage2027", "event_title": "Open Source Village 2027",
           "ticket_title": "3-day pass", "limit": 3, "used": 1,
           "days": [{"event_link": "2027-day001", "event_title": "Day 1",
                     "start": "2027-01-25T09:00:00Z"}]},
  "full": false
}
```

Show the person, `from.ticket_title` of `from.event_title`, and "Sign up and check in" / Cancel.
`message` can be shown as it is. `limit`, `used` and `days` are there when the ticket they would
get here is one of the N their pass opens (EV-99): "2 of 3 days left". `full: true`: the ticket has
no place left; say so, the host decides. `from.test: true`: a tester's test ticket.

**2. The yes**, the same call with `"sign_up": true` → **200**, a check-in plus two fields:

```json
{
  "person": {"pubkey": "<hex>", "name": "Lina Moreau", "ticket": "2027-day002:three",
             "ticket_title": "Day RSVP", "rsvp": "accepted", "checked_in": 1801000000,
             "role": "member"},
  "already": false,
  "signed_up": true,
  "full": false
}
```

Safe to repeat: with the same `client_id` the same answer; without one, a plain check-in with
`already: true`. `sign_up: true` on a code that needs no question is a plain check-in too, but an
app sends it only after the person at the door said yes. Give the yes its own `client_id`: never
the one of a peek.

**A pass with nothing left** → 409 `requires_used_up`, for the scan, the peek and the yes:

```json
{
  "error": "requires_used_up",
  "message": "3-day pass: its 3 days are used: Mon 25, Tue 26, Fri 29 Jan.",
  "person": {"…": "as above"},
  "event_link": "opensourcevillage2027", "event_title": "Open Source Village 2027",
  "ticket_title": "3-day pass", "limit": 3, "used": 3,
  "days": [{"event_link": "…", "event_title": "…", "start": "…"}]
}
```

**`"peek": true`** (the card a ticket's address opens) → 200 with the scan's facts:
`{"person", "already": false, "sign_up": true, "from", "full", "message"}`, nothing recorded. An
app that knows `sign_up` offers "Sign up and check in" there and sends the **code** with
`"sign_up": true`; `{"pubkey"}` is for people who are signed up already (404 `no_ticket` else).

**The ticket they get** (never one that says they bought something):

1. the free ticket that `requires` the ticket they showed;
2. else a free ticket that needs no other ticket: an open one first, else one that takes an
   application or is for members (the yes at the door is the hosts' approval);
3. else (no ticket types, only priced ones, or only ones for other passes) the plain `<d>:free` of
   an event without ticket types, shown as "RSVP". It takes no place of a priced ticket.

It is the usual 9000 by the groups key (`ticket`, `["paid", "free"]`, `["by", <who scanned>]`, and
`["test", "1"]` when the ticket shown is a test one), so the lists, the counts, `/site/me` and
giving the ticket back work. A guest gets the guest pass of the event's group. No "You're going"
mail: they are standing at the door. When the event asks questions, their conversation with the
hosts is made after the answer. Undoing the check-in leaves them signed up.

**Who.** Whoever may check people in at this event. A cancelled event signs nobody up (409
`cancelled`); one that is over does.

**Apps that don't know `sign_up`.** They sign nobody up. After a scan they show their general
error ("That did not work. Try again."). After a peek: the name and "not checked in yet" with their
Check in button, which then answers an error (web: "Not a ticket for this event").

## 4. The web chat (as built: village-app branch `checkin`)

Files: `src/ui/Events.tsx` (the event screen), `src/ui/CheckIn.tsx` (ticket, check-in, ticket
card), `src/core/checkin.ts` (roles, labels, API calls, error words), `src/core/scan.ts` (QR from
the camera), `src/core/demoevent.ts` (demo data). Browser test: `site/.shots/chat/checkin.cjs` in
the belfry agent's workspace (58 checks, including a fake camera showing a ticket's QR).

- **The event screen.** One header at three levels: bar (date + my status chip), half (where it
  opens: cover, when — the time zone only when not mine —, where → OpenStreetMap / the online link,
  my control, "N people ask to come · Review" for hosts, "Check people in" for host / co-host /
  steward / admins from 00:00 on the first day to the end of the last, "N going · M maybe" with
  faces) and full (also Hosted by, Going, Maybe, tickets, the description, URL + Share + QR, and
  for hosts Edit / Invite a co-host / Guest list). Drag the header or its handle down / up; tap
  the title to fold to the bar or open half; on ≥900 px the handle is a chevron (half ↔ full) and
  a wheel or touch scroll in the content folds the header to the bar.
- **My control.** No ticket types: Going / Maybe / Can't go (and "Show my ticket" as a small
  button once going: the implicit ticket has a code too). Ticket types: "Get tickets" until I
  hold one, then "Show my ticket" + the RSVP row. Applied / waitlist / declined: the state and
  Withdraw.
- **Chat · Photos · People** show once I'm in (in the group, holding a ticket, a host, or having
  answered the plain RSVP); before that the header and the start of the description. Photos: the
  group's images newest first (3 columns on a phone), tap → the viewer, "Add photos" (a kind 9 with
  the images, as the composer sends them). People: Hosts (Host / Co-host / Steward), Going (ticket
  type as the second line), Maybe; a ✓ for who is checked in, only for those who check in; a
  message button per row; tap → the profile opened from the event.
- **Show my ticket.** Full screen on white, QR of `ticket_url`, my name (none rather than "You"),
  the ticket type, the event and its time, "Checked in at HH:MM" once done; screen kept on with
  the Wake Lock API where the browser allows it (no web API raises the brightness).
- **Check people in.** Camera on top (45 % of the height; a 132 px note when there is no camera);
  a frame is read every 250 ms; a text that is a URL ending `/t/<16 base32>` sends only the code;
  vibrate, result card for 2 s (green / amber / red), the same text ignored for 3 s; then
  "N of M checked in", a search field, the ticket holders (name, ticket type, "in at", a check);
  tap → check in (locks), tap a checked one → "Undo check-in?". The list follows the relay's
  labels live, so every checker's phone updates.
- **A ticket URL** (`chat.<domain>/events/<link>/t/<code>`): for those who may check in, a card
  (asked with `peek`) shows the person, their ticket and whether they are in, with a "Check in"
  button (locks while it runs; then green with Undo). Nothing happens by itself: a link can be
  opened by accident or by a link preview. The check-in screen's camera still checks in at once; the code leaves the address at once
  (`location.replace`), never shows on screen. Signed in without the right: the event only. Not
  signed in: `https://<domain>/events/<link>`.
- **Profiles.** Opened from a group (`#/u/<npub>/in/<group>`): "In <group>" with the role there,
  a radio list for that group's admins and the belfry's (Member / Admin, or Attendee / Co-host /
  Steward for an event; the creator is "Host", read only) and "Remove from <group>" (a 9001,
  confirmed, through `/group-roles` "removed"). The belfry-wide "Role in <community>" now shows to members too (read only); admins
  get the picker and "Edit roles…" (→ Belfry settings → Roles).
- **People lists.** Channel members have no label chips any more: face, name, the role (or guest /
  place) as the second line; tap → the profile with that channel. The Members screen has an
  "Invite someone" button (person-plus) for whoever may invite members (`mayInviteMembers`),
  opening the invite sheet on "Joins as: Member" in #general (else the first open channel in the
  admins' order).

## Public events for guests

`GET https://belfry.<domain>/api/v1/events?visibility=public&from=<unix>&cancelled=1` (no auth;
2026-11-16) → `{"events": [...]}`, each exactly what `GET /api/v1/events/<link>` answers an
anonymous viewer (`me` null). Only `visibility` public (another value: 422 `invalid`), start or
end at or after `from` (default now − 1 day; not a number: 422 `invalid`), cancelled ones only
with `cancelled=1`, soonest first, at most 100; 503 `relay` (with `Retry-After: 5`) when a relay
can't be read, here and for `GET /api/v1/events/<link>`: never an empty list or a "no such
event" for what could not be read (docs/website-accounts.md "Retries"). The same query as the apex `/events` page (events of the last 400 days). CORS as
for every `/api/*` (the chat's origin is allowed). Cached 60 s by clients.

## Open

- A zooid patch (0005) letting per-group admins moderate on the relay and listing them in 39001
  would make clients that only read 39001 see co-hosts too. Not done: a relay rebuild on every box.

## Applying to an event (2026-12-09: someone new confirms a code)

`POST /api/v1/events/<d>/apply`, NIP-98. For a ticket that takes an application (`closed`,
or a price to ask for) or a full one (the waitlist). Rule EV-70.

**Since 2026-12-15 an application is recorded at the belfry for the hosts only and is a
thread** (docs/event-applications.md, EV-78 … EV-83): nothing goes to the event's group, a
member applies here too (no more `publish_yourself`), `answer` replaces the signed `request`
(still accepted: its content is the answer, it is not handed in), and someone new may send
`answer` in the first call so that the right code records the application at once. What
follows describes the code step, which is unchanged; where it says a 9021 is handed in, read
"recorded".

**Refusals, always first** (before any mail, before anything is stored): 404 `not_found` (no
such event), 409 `cancelled`, 410 `ended`, 404 `no_ticket`, 403 `members_only`, 409
`not_on_sale`, 409 `requires`, 409 `use_join` (the ticket is open and has places), 409
`use_chat` (a website session), 409 `unsupported` (not the belfry's own register), 429
`too_many`. A key that holds a ticket of the event already: 200 `{"already": true, "ticket"}`.

**A key that has an account** (a member, a guest, or someone whose application to an event
waits): unchanged, no code. A member gets 409 `publish_yourself` (their own 9021 goes to the
group). Anyone else sends `{"ticket", "request"}`, `request` being their signed kind 9021 (`h`
= the event's group, `ticket`, `waitlist` when the ticket is full, at most 2000 characters, at
most 10 minutes old; 422 `request_needed` / `bad_request`) → 200 `{"applied": true,
"waitlist", "ticket"}`; the hosts are mailed. 503 `relay` when it can't be handed in.

**A key nobody knows** (someone new): two calls.

1. `POST /events/<d>/apply` `{"ticket", "name", "email"}` → **202 `{"state": "code_sent"}`**. A
   6-digit code is mailed to the address; the mail names the event by its own title. Nothing is
   written to the register: no contact, no pass, no account in the signer. What was sent
   (ticket, name) is kept only with the code, bound to the event, the address and the signing
   key; the code works for 10 minutes and five tries, and only the newest one works. Errors:
   422 `name_needed`, 422 `email_needed`, 422 `invalid` (not an e-mail address), 429 `too_many`
   (the limits of `/apply/start`: 20 code mails an hour from one address of the network, 5 per
   e-mail address and 10 per key in 30 minutes). The answer never says whether the address has
   an account. With a `client_id` a repeat is answered 202 again and mails no second code
   (docs/retries.md).
2. `POST /events/<d>/apply/verify` `{"email", "code", "client"?, "device"?}`, signed by the
   same key. Errors: 422 `wrong_code` with `tries_left`; 410 `expired` (also: a code of another
   key, another address or another event); and the refusals above, checked again for the
   account the application will be on. Then:
   - **nobody has the address here** → the guest account: a contact with the name and the
     proven address as its own e-mail (so the account is saved: `/login/start` and
     `/login/verify` sign them in again, also while the application waits), a pending guest
     pass of the event's group (`event_email` = the same address, where the event's mails go),
     an identity in the signer and a session bound to the signing key. 200 `{"pubkey",
     "bunker_url", "new": true, "needs_request": true, "waitlist", "ticket", "saved": true}`.
     The application follows as for an account: the identity signs its 9021 and sends it to
     `/apply` (above).
   - **an account has the address** (a member, a saved guest, or someone whose application to
     an event waits) → no new account: the signing key becomes a session of that account, as
     the guest code does (docs/guests.md "An address that has an account"), and the
     application is that account's. 200 `{"signed_in": true, "bunker_url", "pubkey", "npub",
     "nip05", "new": false, "saved": true, …}` with one of: `"already": true, "ticket"` (the
     account holds a ticket of the event); `"applied": true, "waitlist", "ticket"` (its request
     waits already); `"needs_request": true, "member", "waitlist", "ticket"` (the account signs
     its 9021 next: a guest's goes to `/apply`, a member's straight to the group). A guest
     account gets a pending guest pass of the event's group on its own contact; the name typed
     on the form is not written on an existing account. Errors: 409 `own_key` (with `nip05`:
     the account holds its own key and signs in with its own signer), 409 `key_taken` (the
     signing key is another account's session), 503 `signer`.
   - **the answer got lost**: the same key with the same code again, while that code would
     still have worked, gets the same answer (the same account, a session for the same key);
     nothing is made twice. Any other code: 410 `expired`. This call takes no `client_id`
     replay (its answer is a session).

The old first answer (200 with `bunker_url` and `needs_request` straight from `/apply`, the
address kept unproven on the pass) is gone. People who applied that way before keep their
account as it is: no address on the contact until they save it (`/guest/save`).

## Ticket prices

A ticket type (kind 30402) may carry NIP-99's price tag: `["price", "<amount>", "<currency>"]`.
The amount is a decimal string (dot, at most two decimals, above zero); the currency is an ISO
4217 code (`EUR`), `HOUR` for hours, or the host's own label (1–12 letters, digits, spaces).
No tag, or an amount of zero, means free. A tag that can't be read still counts as priced.

A priced ticket is never self-served. `POST /events/<d>/join` answers 409 `payment`; the person
asks through the application path (`/apply`, or a member's own 9021 with the `ticket` tag), and a
host admitting them (their own 9000, or `/decide`) is the host saying the price is settled: that
9000 carries `["paid", "paid"]`. `GET /events/<link>` gives each ticket `price` (`{amount,
currency}` or null) and `needs_payment`. The public page shows the price instead of "Free".

Belfry takes the money for a ticket only when the belfry's admins turned on "Sell event tickets
through the checkout" (docs/sales.md §10; off by default) and the price is in the sales currency
(`EUR`): the ticket is then bought with `POST /api/v1/checkout {"ticket": "<the ticket's d
tag>", …}`, by card or by bank transfer (against an invoice when the belfry has an Odoo
connected, else with Belfry's own receipt: docs/sales.md §11), and the paid order admits the buyer with the same
9000 (`["paid", "paid"]`, `["by", "checkout"]`, by the groups key; `["paid", "offer"]` when an
approved request covered all of the price, docs/sales.md §10). Otherwise (the switch off,
a price in hours or in an own label, a `closed` ticket) the person and the host settle it
between them as above. Each ticket in `GET /events/<link>` says which it is:

- `left`: places left (null when unlimited), counting the checkout's unpaid orders that hold one;
- `can_pay`: this viewer could buy it through the checkout now (without a viewer: anyone could);
- `checkout_url`: the page where it is bought, when the admins set one and `can_pay` is true
  (else null);
- `upgrade`: what this viewer would pay with what they hold already (docs/sales.md §22), or null;
- `needs_payment`: unchanged (the ticket has a price).

`/join` on a priced ticket still answers 409 `payment`, with `"checkout": true` in the body
when `can_pay` is true for the caller. On the public page a ticket that can be bought links to
its `checkout_url`. A tester's ticket (a test order; its 9000 carries `["test", "1"]`) takes no
place.

### VAT and prices for a while

- `["vat", "<rate>"]` or `["vat", "<rate>", "included"]`: the VAT on a price in money (an ISO
  currency; ignored for hours and own labels). Without `included` the price is before VAT and is
  shown as "€50 + 21% VAT"; with it, "€50 incl. 21% VAT". No `vat` tag = no VAT stated.
- `["price_at", "<amount>", "<currency>", "<from>", "<until>"]`, any number of them: a price for
  a while. `from` / `until` are unix seconds, either may be empty. `until` is exclusive: for "until 31
  December" write the midnight after it, in the event's time zone (EV-110). The first `price_at` (in tag
  order) whose time it is gives the current price; otherwise the plain `price` tag does. A ticket
  with `price_at` tags only, none of them current, is not on sale: `/join` and `/apply` answer
  409 `not_on_sale`. An unreadable `price_at` makes the ticket priced with no readable amount.
- `GET /events/<link>`: a ticket's `price` is `{amount, currency, vat, vat_included, until}` (the
  current one; `until` = when it ends or the next one starts, or null), `prices` lists every row
  (`{amount, currency, from, until}`), `on_sale` says whether it can be asked for now.

## Tickets that need another ticket (2026-11-20)

A ticket type (kind 30402) may carry **one** tag

```
["requires", "<event>", "<ticket>"?, "<n>"?]
```

- `<event>`: the required event, as its `a` coordinate (`31922:<pubkey>:<d>` or
  `31923:<pubkey>:<d>`) or as its d alone. A coordinate must be the event's real one (its kind
  and its creator), else the tag can't be read.
- `<ticket>` (optional): one ticket type of that event, as its d (`<event d>:<id>`) or its id.
  Without it any ticket of the event will do.
- `<n>` (optional, 2026-12-24, EV-99): `"1"` to `"99"`, only with a `<ticket>`: how many tickets
  that need this same ticket one person may have ("A pass that opens N tickets", below).
  Without it: as many as there are.

**Meaning.** Only a key that holds that ticket **now** may take this one: admitted to the
required event with a ticket (the group's 9000 with the `ticket` tag) and not taken out since
(a later 9001). An RSVP alone is not a ticket. An admission made by a tester's test order
(`["test", "1"]`) counts only while its holder still is a tester. The check is made when the
ticket is handed out, not afterwards: someone who loses the required ticket later keeps this one.

**Unreadable = nobody.** A tag with a value that is neither a coordinate nor a d, a coordinate
that is not the event's, a ticket that is not one of that event's (or was deleted), an event
that can't be found, a number that is not `"1"` to `"99"`, a number without a ticket, a fifth
value, or more than one `requires` tag on the ticket: nobody qualifies.

**Where it is enforced** (409 `requires`, with `event_link`, `event_title` and, when the tag
names a ticket, `ticket_title`, so a page can say which ticket is needed; all three are absent
or null for an unreadable tag):

- `POST /events/<d>/join` (a free ticket taken directly), for the caller's account. A key
  nobody knows holds nothing: it is refused before any guest is made.
- `POST /events/<d>/apply`, also for the waitlist.
- `POST /checkout {"ticket"}` (docs/sales.md §10), for the account the order is on: the
  signed-in account, or the tester a test order is for. A browser key with no account is
  refused: the buyer logs in first (docs/website-accounts.md).
- `POST /offers {"ticket"}` (a request for the ticket in kind or sponsored), for the same
  account; and again at the checkout that uses the approval.

Not enforced: a host admitting someone themselves (their own 9000 on the relay, or `/decide`):
that is the host's word, as for a price. At the door (EV-118, §3) a pass that is used up is
refused. Places count as for any ticket.

**`GET /events/<link>`.** Each ticket gains `requires`: `null`, or `{"event_link",
"event_title", "ticket"?, "ticket_title"?}` (`event_link`: the required event's address, its
slug or its id; `ticket`: the required ticket's d; `{"event_link": null, "event_title": null}`
for an unreadable tag). When the request is signed (NIP-98, also by a website session, which
reads as its account) each ticket also gains `eligible`: `true` when it needs nothing or the
viewer holds what it needs. `can_pay` is false for a viewer who is not eligible.

### A pass that opens N tickets (2026-12-24, EV-99)

A 3-day pass of a two-week event: each day is an event of its own, with a free ticket

```
["requires", "31923:<pubkey>:<village d>", "<village d>:three", "3"]
```

Whoever holds the ticket `<village d>:three` may take three of the tickets that need it, over
all events.

- **What counts**: every ticket the person holds now whose `requires` names that same ticket,
  whatever number that tag carries. A day that is over, or where they were checked in, still
  counts. A cancelled (or deleted) event does not. The number that decides is the one on the
  ticket being asked for.
- **Refusal**: 409 `requires_used_up` wherever `requires` is asked (join, apply, checkout,
  offers, the waitlist), with `event_link`, `event_title`, `ticket_title` (the pass), `limit`,
  `used` and `days`: `[{"event_link", "event_title", "start"}]`, soonest first. Someone without
  the pass gets 409 `requires`, as before.
- **A host admitting by hand** (their own 9000, `/decide`) is not refused; that day counts.
- **A priced ticket** that needs such a pass is checked at the order. If the pass is used up
  between the order and the payment, the buyer is admitted and the order is flagged
  `pass_used_up`: a payment is never lost.
- **`GET /events/<link>`**: `requires` gains `limit`; signed, also `used` and `days` (0 and `[]`
  for someone without the pass). `eligible` is false once the pass is used up, except on the
  ticket the viewer holds already. A tag without a number adds none of these.
- **Counted once.** The count and the admission are made one person at a time, over all events
  (one lock in the onboarding process, which is one process per belfry: a second one would need
  another lock). The relay can show an admission late, so the belfry also keeps its own note of
  each ticket it hands out (`picks` in events.sqlite) and counts both; a note ends when the
  relay shows that the person was taken out since, or holds another ticket of that event.

### Giving a free ticket back: `POST /events/<link>/leave` (2026-12-24, EV-100)

NIP-98 by an account's key or a website session, body `{}` or `{"client_id"}` →
`{"left": true, "ticket": "<d>", "days_left": 1}` (`days_left`: how many more the pass opens now;
only for a ticket whose `requires` has a number, and left out when it could not be read). The
groups key publishes the 9001 a removal publishes (`h`,
`p`, `["by", <the person>]`): they are out of the event's group, the place is free, and a pass
that opened this ticket has it back. They can take it again.

| | |
|---|---|
| 404 `not_found` | no such event |
| 409 `not_in` | they hold no ticket of it (an answer "Going" alone is not one) |
| 409 `priced` | the ticket was not free: its 9000's `paid` is anything but `free` (without a `paid` tag: the ticket has a price now) |
| 409 `checked_in` | they were checked in |
| 409 `started` | the event has begun (a whole day: its first day, in the event's time zone) |
| 503 `relay` | the relay did not answer: nothing changed |

After it: `me.declined` stays false (they left, nobody turned them down); their own earlier
"Going" no longer counts; an application approved for this ticket reads `withdrawn`; the event's
announcements stop; a co-host stays co-host, without the ticket. A guest's pass of the event's
group stays until its date, as when a host takes someone out. A kind 9022 a person sends the
relay themselves does **not** give the ticket back (it never did): only this call does.
CORS: the community's website and the chat, not a preview.

## The website's event page

The event's conversation, photos, links and participants for the website
(`GET|POST /events/<link>/chat`, `/photos`, `/links`, `/participants`): docs/website-accounts.md §6b.

When the community's published website has the file `/events/_.html`, `https://<domain>/events/<link>`
answers with that file (status 200) instead of the belfry's own page, for an event that exists
and is public or by link. The belfry puts the event's link-preview tags (`og:title`,
`og:description`, `og:image`, canonical, the calendar link, `noindex` for a by-link event) in
the file's `<head>`; the page reads the link from the address and asks
`GET /api/v1/events/<link>` (signed by a website session when there is one,
docs/website-accounts.md). Still the belfry's: `/events` (the list), `/events/<link>.ics`,
`/events/<link>/cover`, the redirect from an event's id or old name to its address, an unknown
event (404), a members-only event (the note that sends to the chat). Removing the file from the
website gives the belfry's page back. On `preview.<domain>` a proposed site shows its own
`/events/_.html` through the website's general rule (docs/website-accounts.md), without the tags.

`me` / `viewer` of `GET /events/<link>` also carries `ticket_title`: the title of the ticket
the viewer holds (`"Ticket"` when that ticket is gone, `null` without one).
