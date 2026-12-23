# Applications to an event: an encrypted thread with the hosts

Status: **contract; server part built on this branch** (fourth revision, 2026-12-15: the
belfry's device labels instead of device lists, no `no_key` fallback; the shape of the label
agreed with the web; 2026-12-17: §4b, the questions at checkout, EV-74; the rules of
2026-12-15 renumbered EV-78 … EV-91 because main took EV-73 … EV-77). Rules:
`docs/requirements/events.md` EV-78 … EV-91, `docs/requirements/encryption.md` ENC-61, ENC-63,
ENC-64 (ENC-62 is replaced). Replaces the first version of this document (a thread the belfry
could read, built on this branch in `eventapps.py`, never deployed): what stays from it is marked
**kept**, what goes **gone**, what is new **new**.

> "The first person to initiate the conversation (in this case the applicant) generates a shared
> nsec as metadata and encrypts the message for the npub of the co-hosts group. The members of
> that private group then receive the shared nsec that they can use to decrypt and encrypt the
> messages for this thread." (owner, 2026-12-15)
>
> "Each member device has its own nsec/npub pair, but there should be mostly only one shared
> nsec/npub per group of devices that rotates at every change in the list of devices or on a
> schedule. In any case, the idea is that it's always clear what's the latest npub of the group
> so anyone can start a new thread with the group" (owner, 2026-12-15)
>
> "Forget about chat or phone apps, any app. So anyone starting a thread with anyone or any group
> should be able to generate a secret (shared nsec)." (owner, 2026-12-15)

## 1. In one page

- **Two layers of keys** (ENC-63, ENC-64):
  - **a group key**: every private group of devices (here: the event's hosts) has one current
    shared keypair. Its secret is wrapped for every device of every member; it changes whenever
    the group's devices change, and on a schedule. Its current public half is always findable,
    with proof that a member's device made it.
  - **a thread key**: whoever starts a thread (here: the applicant) makes a keypair for it, wraps
    its secret once for the group's current public key and once for each of their own devices,
    and writes the thread with it. The group's members open that one wrap with the group's
    secret, then read and write the thread with the thread key.
- **Any app** may do any of it: the web chat, the phone apps, the community's website, an agent.
  A website session's browser key is a device like any other (EV-89). No trust levels between
  apps (owner: "that complexity is not warranted").
- For an event: **the hosts group** (`pod-hosts-…`: creator + co-hosts by role) has the group
  key; **each participant's thread** (`pod-apply-…`: the participant + the hosts, on the groups
  relay for storage and access) is encrypted with a thread key the participant made. The
  applicant needs only the hosts group's current public key: no device lists.
- Everything said in a thread is **end-to-end encrypted**: answers to the hosts' questions,
  messages, reactions, files. The belfry never holds a group key or a thread key.
- **Nothing goes into the event's group `ev-<d>`** until the person is let in (free ticket:
  approval; priced: payment) (**kept**). The belfry records only who applied, to which ticket,
  the state, the charter agreements accepted (`agreed`, **kept**), when.
- **Questions** for every participant (EV-86, EV-90): draft **NIP-101 forms** (kind 30168 with the
  event, kind 1069 answers inside the thread), with an optional ticket scope per question
  (EV-91), unused for now.
- Hosts **approve and decline** from any app (EV-85). The applicant can **withdraw** (EV-88).
  Declined and withdrawn people keep writing. Nothing is deleted automatically (EV-87).
- **Guests take part** (ENC-61): a new applicant is a guest; so may be a co-host.
- Applications of the old kind (9021s in `ev-` groups) keep working (§13).

Own register only (409 `unsupported` with Odoo). Format 3 only (409 `unsupported` at format 1).

## 2. The relay groups

Two kinds of NIP-29 groups on the groups relay, both made and kept by the groups key, both
`closed` + `private`, both refusing every change by hand (409 `managed` on `/group-roles`,
`/group-meta`, `/group-powers`, invites, guest links, cards, archive, delete), whoever asks.

| | The hosts group | A participant's thread |
|---|---|---|
| Id | `pod-hosts-<8>` | `pod-apply-<8>` |
| Members | the event's hosts (9000 `admin`) | the participant (9000, no role) + the hosts (9000 `admin`) |
| Holds | the group key's announcements and envelopes (§5); the hosts' own conversation (EV-66: "a group of the event's co-hosts") | the thread key's envelopes and the thread (§6) |
| Made | at the event's first question or first application | at the application, or when a ticket holder is asked the questions (§3) |
| 9002 name | "Hosts" | "Application" |

- `<8>`: 8 random characters `abcdefghijkmnpqrstuvwxyz23456789`, never derived from the event or
  the person (zooid serves a private group's 39000 to every relay member, encrypted.md §22). No
  tag on the metadata names the event, ticket or person.
- **Why a relay group per thread is still needed**: the groups relay's access control is per
  group (`h`). Putting the participant into the hosts group would let them fetch every other
  participant's thread (encrypted, but who applied and when would show) and would make them a
  member of the hosts' group of devices. A group per thread is the smallest thing that keeps
  each participant to their own thread with the relay doing the refusing. The belfry reads
  nothing in either.
- Why `pod-`: every app lists groups by that prefix and keeps them out of the Town list; a new
  prefix would show in the Town list of every released app (precedent: `pod-house-`, stays.md).
  Apps that know this contract show these groups under the event ("Hosts", "My application",
  the hosts' list), not in Groups. Released builds: Android v0.21.0 and main show them in Groups
  for their members only (checked from code); iOS and web being checked.
- The event behind a group: in the belfry's record and the API (§9), and in the `a` tags of the
  answers (§11). Nothing in clear on a relay links them.

## 3. Membership, kept in sync by the belfry

| What happens | The groups key does |
|---|---|
| An event gets its first question or application | makes the hosts group; 9000 admin every host |
| An application is recorded | makes the participant's thread group; 9000 the participant and every host |
| Someone buys or gets a ticket without applying and is asked something (§4b: checkout by an account, paid order, `/join`; the round for the rest) | makes their thread group |
| The first question is published | makes a thread group for every current holder without one |
| A co-host is added (by role, `checkin.py`, an accepted co-host invitation) | 9000 admin in the hosts group and in every thread group of the event |
| A co-host is removed | 9001 in all of them |
| Withdrawn, declined, approved, paid, let in, event cancelled or deleted | nothing: everyone stays and keeps writing |

A sync pass in the followers tick repairs drift (reads `events.hosts_of`, the holders, each
group's 39002). Membership changes the group key (§5), which is how the encryption follows.

## 4. Applying

The participant's app (any app) does:

1. `GET /events/<link>` → `tickets[]`, `questions` (§11).
2. Shows the ticket's `prompt`, the hosts' questions, the charter's agreements.
3. `POST /events/<d>/apply {"ticket", "agreed"?, "client_id"?}` (+ `"name"`, `"email"` without an
   account, EV-70). No answers in this call (`answer` / `request` → 422 `private_answers`).
   Someone new: 202 `code_sent`, then `POST /events/<d>/apply/verify {"email", "code", "client"?,
   "device"?, "site"?}` → the account (pending guest pass), this device bound to it (a chat
   session, or a site session with `"site": true`), on its device list. Answer, both ways:
   `{"applied": true, "application", "thread": "pod-apply-…", "hosts": "pod-hosts-…",
   "waitlist", "ticket"}`.
4. `GET /groups/<hosts>/key` (§9) → the hosts group's current key announcement, checked (§5).
5. Makes the **thread key** (§6), wraps it for the hosts' group key and for its own devices,
   publishes the envelope, then sends the answers (one kind 1069, §11) as the thread's first
   message (8572, outer `["silent","1"]`), then `POST /events/<link>/application/sent` (the
   app's word: sets `answers_sent_at`, pushes the hosts "<Name> sent their answers").
   - **The hosts group has no key yet**: step 4 answers `{"no_key": true}` and nothing else (no
     device of a host is ever shown to a participant, ENC-26). The app **holds** the thread key
     and the answers on the device ("Your answers are ready. They'll be sent as soon as a host
     opens the app.") and asks again (on open, then every 15 minutes while open). The belfry
     asks the hosts (push and mail, at most once a day per event) to open an app. Events made
     or saved by an app that knows this contract have a key from the start (§5 "The first
     key"); this wait is **known and only for older events**.

Applying again while `pending` changes the ticket, the waitlist flag, `agreed` (**kept**); answers
change by a new 1069 (EV-67b, until the event ends). After `declined` or `withdrawn` it becomes
`pending` again in the same thread. While `approved`, `paid` or `in`: `{"already": true}`.

A ticket holder who never applied starts at step 4 when asked (§11 "a question added later").

### 4b. Without applying: at checkout, or joining (EV-74, built 2026-12-17)

Owner, 2026-12-16: "at checkout one should be able to answer those questions and those questions
should be sent as part of a conversation between that user and the hosts, so the user should be
able to see that as part of their direct messages."

Any ticket whose holder is asked something gets this, free and "Going" (`/join`) included. **What
is asked** = the event's own questions (its 30168 form, §11) plus the ticket's own existing
question (its `prompt`, answered under id `prompt`); no per-ticket question format. Nothing asked:
no thread, no `questions` field, nothing changes.

- **(a) When the thread is made, and where its ids come from.** No new call.
  - `POST /checkout {"ticket", …}` by an account (a signed-in app, a website session): the
    thread is made **at the checkout**, before any payment, and the order's answer carries
    `"questions": {"event": <link>, "thread": "pod-apply-…", "hosts": "pod-hosts-…"}` (201, and
    200 on a repeat). `GET /checkout/<order>` carries the same.
  - `POST /checkout` by a browser key nobody knows (the account is only made when the order is
    paid, docs/sales.md §10): no `questions` at first; the thread is made **with the ticket**,
    and `GET /checkout/<order>` carries `questions` once `state` is `active` (with the
    `bunker_url` of the new account, which is the thread's participant). The app keeps the
    answers on the device until then.
  - `POST /events/<d>/join` (an open ticket, free): the answer carries `thread` and `hosts`
    next to `ticket` and `pubkey`, like `/apply`.
  - A pass given away and taken (`POST /checkout {"ticket", "invite"}`), a tester's order: with
    the ticket, as the browser key above.
  - Anyone else who holds a ticket (admitted by a host, a ticket from before the questions): the
    round gives them a thread (§3); they find it in `GET /events/<link>` → `me.thread`,
    `me.hosts`, `me.conversation_url`, or `GET /events/<link>/application`.
- **(b) The answers** go exactly as an application's: §4 steps 4 and 5 (`GET
  /groups/<hosts>/key`, the thread key, one kind 1069 as the thread's first message, outer
  `["silent","1"]`), then the same `POST /events/<link>/application/sent` (the hosts get the push
  "<Name> sent their answers", once). The checkout never takes them: `answer`, `answers` or
  `responses` in a `POST /checkout` of a ticket → 422 `private_answers`.
- **(c) One thread per person and event**, always a `pod-apply-…` group (9002 name
  "Application" for now), the participant + all the hosts, one conversation. Someone who applied
  has theirs already: the checkout (after approval) and `/join` return **that one**, never a
  second. Someone who never applied gets the same kind of group with **no application record**:
  `GET /events/<link>/application` answers the record with `"kind": "holder"`: `event`, `thread`,
  `hosts`, `conversation_url`, `answers_sent_at`, `person`, and `state` `"in"` once they hold a
  ticket, `null` before (their order waits to be paid). No `id`, `ticket`, `can_pay`: nothing to
  decide, nothing to withdraw (`/application/withdraw` → 404 `none`).
- **The hosts** are members of each thread on the relay; `GET /events/<link>/applications` lists
  the people with a thread and no application under `"holders": [the holder record + "pubkey"]`,
  next to `applications` and `earlier`.
- An order on an account that is never paid leaves its thread (nobody leaves a thread, §3).

## 5. The group key (ENC-63)

### What it is

A keypair `G` (public half `Gp`, secret `Gs`) for one private group's devices: the devices of all
its members (their 8570 lists; readers included; guests' and website sessions too). One current
`G` per group, numbered `n` = 1, 2, … .

### The device label: the belfry's word that a device is a member's

The belfry signs, with the **belfry key** (the key that signs the 8570 lists), a NIP-32 label
naming **one** device:

```
kind 1985, pubkey = the belfry key
tags: ["L", "belfry/device"], ["l", "member-device", "belfry/device"],
      ["p", <account>], ["device", <device pubkey>], ["list", <account>, "<n of the list it is on>"],
      ["h", <group>]
content: ""
```

- Issued only for a device on its account's **current** list, and only when the account is a
  member of `<group>` (the groups relay's 39002, or 39001 for an admin).
- Same trust as the 8570 the belfry already signs; it adds no power, and it names one device: a
  reader learns that this one device writes for this member, never how many devices anyone has
  or which (ENC-26). Members' own devices still read their own lists.
- A device gets its own label from `GET /api/v1/devices/proof?group=<g>` (NIP-98 by the device's
  own key, §9). `GET /groups/<g>/key` returns no label of its
  own: the announcement carries its maker's (below).
- **Readers check**: the belfry's signature; `device` == the signer it vouches for (the
  `declare` of an announcement, the `maker` of a thread envelope, the seal of a message); `p` is
  the account that signed the outer event and a member of the group per the relay's 39002 /
  39001; `h` == the group; the label's `list` n is not older than the newest list of that account
  the reader knows **dated at or before the event the label proves** (else `proof_behind`; a
  later list never makes an older message unreadable). `GET /groups/<g>/key` serves the
  announcement only: readers check the label it carries (a fresh label would be dated after
  the declare it proves).
- **A label's age** is measured from the date of the event it proves (the `declare`'s date for an
  announcement, the envelope's or the message's own date): the label is at most **37 days**
  before it and at most **15 minutes** after it (else `proof_old`). Verdict codes as in
  `vectors/groupkeys.json` (`shape`, `future`, `declare`, `proof`, `proof_device`,
  `proof_account`, `proof_group`, `proof_old`, `proof_behind`, `not_member`, `entry`).
- The label rides on **announcements, thread envelopes and every 8572** of a thread or a group,
  as `["proof", <label JSON>]`.

### Announcement and envelope: one event, format 3's group envelope extended

```
kind 8571, pubkey = the maker's account (through its session, or as the account by the belfry
for a website session, §7), groups relay
tags: ["h", <group>], ["d", <Gp>], ["role", "group"], ["n", "<n>"], ["prev", <id of n-1>] (absent for n = 1),
      ["maker", <maker device>], ["proof", <the maker device's label, JSON>]
content: JSON {
  <device pubkey>: nip44(conv(maker device secret, device pub), {"k": Gs, "K": Gp, "h": group, "n": n}),   ← one per device
  "maker": <maker device>,
  "declare": <event kind 8571 signed by the MAKER DEVICE: tags [["h", group], ["d", Gp], ["n", n], ["prev", …]], content "", created_at = now>
}
```

The entries are today's group envelope (encrypted.md §5, §16.1). New: `role`, `n`, `prev`,
`declare`, `proof`. The `["lists", hash]` tag of §16.1 is gone from these envelopes.

### How anyone checks it (members and outsiders alike)

1. `declare` is signed by `maker`, and names the same `h`, `d`, `n`, `prev`.
2. `proof` is a valid device label (above) for `maker`, in this group.
3. Members only: the entries match exactly the devices of the members' lists (§18.4); a member's
   device also checks its own entry opens to `Gs` whose public half is `Gp`.

**The current group key** = among valid announcements, those that **chain**: `n` = 1, one the
reader holds, or one whose `prev` is a chaining announcement of `n` − 1 (a held key chains its
successor even when the relay no longer serves it). Among them the highest `n`, then the
**lowest event id**. When nothing chains: the highest `n`, then the lowest id. A fork (two
chaining candidates with different `prev`s) is reported, as list forks (ENC-34).

**Stale**: an announcement whose `declare` is more than **37 days** old (`now − at`). A
participant does not start a thread with it: it holds (§6 `held`) and the belfry asks the hosts;
a member's device rotates it. `GET /groups/<g>/key` serves it with `"stale": true` and asks the
hosts. The belfry serves only announcements whose maker it still lists (it never vouches for a
device it no longer lists), each as stored, with the label it carries.

**Who signs, and why**: the making **device** (the `declare`), vouched for by the **belfry's
label**. The belfry never holds `Gs` and cannot make an announcement valid without a device: to
forge one it would have to put a device of its own on a member's list, which every device of that
member shows (ENC-34), the same limit format 3 has today (encrypted.md §1).

### The first key

- An app that knows this contract, when a host creates or saves an event, asks the belfry for the
  hosts group (`POST /events/<d>/hosts-group`, §9) and makes `n` = 1 at once from that host's
  device.
- Events made before, or by an app that does not know this: no key until a host's app that knows
  it opens. The belfry asks the hosts (§4); participants hold their answers meanwhile.

### Rotation

- **Any member's device, in any app**, rotates when it sees: a member added or removed (39002), a
  device added or removed on any member's list, or the current key older than **30 days**. It
  waits a random 0–20 s, reads the newest announcement again, and publishes `n + 1` only if
  nobody did.
- Two at once: same `n`, both valid; the lowest id is current. A device that sees it lost
  re-wraps for the winner what it had wrapped for its own (§6) and drops its key for new wraps.
- A removed device or member is never in a later `G`; what they fetched stays theirs.
- Where readers find it: members on the groups relay (`{kinds:[8571], "#h":[group]}` with
  `role group`); anyone else through the belfry (`GET /groups/<group>/key`, §9), which serves it
  as stored and cannot forge it (it could only serve an older one: the 37-day rule bounds that).

## 6. The thread key (ENC-64)

### Starting a thread

The starter (any app, any person: here the participant) makes a keypair `T` (`Tp`, `Ts`) and
publishes, in the thread's relay group, **one envelope**:

```
kind 8571, pubkey = the starter's account, groups relay
tags: ["h", <thread group>], ["d", <Tp>], ["role", "thread"], ["maker", <starter device>],
      ["for", <hosts group>, <Gp>, "<n>"], ["proof", <the starter device's label, JSON>]
content: JSON {
  "g:<Gp>": nip44(conv(starter device secret, Gp), {"k": Ts, "K": Tp, "h": <thread group>}),
  <each of the starter's own devices>: nip44(conv(starter device secret, device pub), same),
  "maker": <starter device>
}
```

- Own devices: from the starter's own list (`GET /me/devices`, §9: any session kind may read its
  own account's list).
- **No group key yet** (`held`): the starter publishes the envelope **without** `for` and
  without a `g:` entry, wrapped only for its own devices, and writes nothing the hosts can read.
  Once the hosts' key `n` = 1 exists, it publishes one more envelope for the same `T` with only
  the `g:<Gp>` entry and `for` (`held_wrapped`). A host's devices are never wrapped one by one
  (ENC-26). Vectors: `held`, `held_wrapped`, `held_note`.
- A group member opens `g:<Gp>` with `conv(Gs, starter device)` using the `G` named by `for`.
- Checks (every reader): the envelope's `proof` is a valid label for its `maker`, the starter's
  account, in the thread group (above); the thread group's `h` matches; `Tp` is the public half
  of `Ts`; at most one `g:` entry, present exactly when `for` is.

### Writing in the thread

Every message of the thread is format 3's group message unchanged: kind 8572, `["h", <thread
group>]`, `["d", <Tp>]`, content = a seal (kind 13) signed by the sending **device**, encrypted
for `Tp` (encrypted.md §6). Typing 28572, receipts, files: as in any private group. **Every
member writes with `T`**, whoever made it (this replaces §17.8's "only your own account's keys"
for threads).

Every 8572 in a thread or a group also carries `["proof", <label JSON>]` for its writing device
(the seal's signer). A reader checks the seal's signer is a device of the rumor's author: against
the label (anyone), or against the author's 8570 (members, who read lists). The participant
never needs a host's list.

### When the group key changes

- **A device or member added** (new `G`): any member's device publishes one more envelope for the
  same `T` (`role thread`, same `d`), with the `g:<new Gp>` entry only. The new co-host then reads
  the whole thread, from its start (EV-67a as changed: owner's answer 5, "an existing host can
  also re-encrypt for the new co-host").
- **A device or member removed**: the thread key **changes**: any member's device makes `T2`,
  wraps it for the new `Gp` and the participant's devices, publishes the envelope with
  `["prev-thread", <Tp>]`; later messages use `T2`. The removed one keeps what they fetched and
  can no longer fetch (9001 on the relay).
- **The participant's devices change**: same two rules, on the participant's side (an added
  device gets an envelope for the current `T`; a removed one makes the thread key change).

### Many threads

A thread group holds one current thread key at a time; several are kept for its history. For a
participant: one thread per event (their `pod-apply-` group). The same mechanism serves any
thread started with any group or person (§12, ENC-64 in general).

## 7. The website and other apps

- The community's website is an app (EV-89): a website session's browser key is a device
  (§10). With the web chat's encryption core as a library it applies, starts the thread, reads and
  writes it, and re-wraps a thread key for a newer group key (that needs no list). Making or
  rotating a group key needs every member's list, which a website session can't read in this
  version: a host's website leaves that to the host's other apps (§15 Q3).
- What the website can't reach itself (it has no signer session and no relay connection as the
  account) goes through the belfry, which never sees inside: `GET /site/groups/<group>/events`
  (reading), `POST /site/groups/<group>/events` (the belfry wraps the website's device-signed
  content in the group event signed as the account), `GET /groups/<group>/key` and `GET
  /devices/proof` (signed with the website session's key).
- Website trust is accepted (owner, 2026-12-15): the website's code is the community's; no trust
  levels between apps.

## 8. Deciding, payment, mails and push

**Kept** from the second revision:

- `POST /events/<d>/decide {"application"? | "pubkey"?, "action", "ticket"?, "paid"?,
  "client_id"?}` by a host's account key or website session. Free → 9000 in `ev-<d>`; priced and
  sold by the checkout → `approved`, may pay, 9000 when paid; priced, not sold → 9000 with
  `["paid", "paid"]`. Decline: pass revoked, one mail without a reason. The belfry checks no
  required question (the hosts' app warns).
- Mails and push never quote a thread: new application → hosts at once, behind the answer: the
  applicant does not wait for them ("<Name> applied to
  <event>", button to the thread); answers sent → hosts, push only; a non-silent 8572 in a thread
  → the other side, push at level "all", mail at most hourly by `replies`; approved priced / free
  / declined mails as before; withdrawn → hosts, push only.
- **New**: a rotation or re-wrap 8571 is never pushed.

## 9. Server endpoints

All under `belfry.<domain>/api/v1`, CORS for the apex. NIP-98 by the account key or a site session
acting as its account, unless said.

| Who | Call | Body | Answer | |
|---|---|---|---|---|
| anyone | `POST /events/<d>/apply` | `{"ticket", "agreed"?, "name"?, "email"?, "client_id"?}` | 200 `{"applied", "application", "thread", "hosts", "waitlist", "ticket"}` · 202 `code_sent` · 422 `private_answers` | changed |
| the code's key | `POST /events/<d>/apply/verify` | `{"email", "code", "client"?, "device"?, "site"?}` | as EV-70 + `application`, `thread`, `hosts` | changed |
| a participant of the event, or a member of the group | `GET /groups/<group>/key` | – | 200 `{"announcement": <8571>, "stale": bool}` · 200 `{"no_key": true}` · 403 `not_allowed` · 404 `not_found` | **new** |
| a device key (chat, phone, website session) | `GET /devices/proof?group=<g>` | – | 200 `{"proof": <label>}` · 403 `not_member` · 404 `not_listed` | **new** |
| a host of the event | `POST /events/<d>/hosts-group` | `{"client_id"?}` | 200 `{"group": "pod-hosts-…"}` | **new** |
| any session | `GET /me/devices` | – | 200 `{"list": <the account's current 8570>}` | **new** |
| buyer | `POST /checkout` (docs/sales.md §10, §20) | `{"ticket", …}` | the order + `questions: {"event", "thread", "hosts"}` when asked something and the order is on an account · 422 `private_answers` | changed (EV-74) |
| buyer | `GET /checkout/<order>` | – | the order + `questions` (at the latest once `active`) | changed (EV-74) |
| anyone | `POST /events/<d>/join` | as before | as before + `thread`, `hosts` when asked something | changed (EV-74) |
| participant (applicant, buyer or holder with a thread) | `POST /events/<link>/application/sent` | `{"client_id"?}` | 200 `{"answers_sent_at"}` · 404 `none` | new |
| applicant | `POST /events/<link>/application/withdraw` | `{"client_id"?}` | 200 `{"state": "withdrawn"}` · 409 `already_in` | new |
| participant | `GET /events/<link>/application` | – | the record (`kind` application or holder, §4b) · 404 `none` | changed |
| participant | `GET /me/applications` | – | `{"applications": [...]}` | kept |
| host | `GET /events/<link>/applications[/<id>]` | `?state=` | records (+ `pubkey` for one), `earlier`, `holders` (§4b) | changed |
| host | `POST /events/<d>/decide` | §8 | as before | changed |
| host (site session or account key; apex only) | `PUT /events/<link>/questions` | `{"fields": [...], "client_id"?}` (docs/website-accounts.md §6d) | 200 `{"questions"}` as `GET /events/<link>` gives it: the belfry signs the 30168 as the host; no "New question" line | new (EV-92) |
| site session, member of the group | `GET /site/groups/<group>/events` | `?kinds=&since=&until=&limit=` (kinds 8571, 8572; also 39000, 39001, 39002: the group's metadata as the relay signed it, raw) | `{"events": [...]}` | new |
| site session, member of the group | `POST /site/groups/<group>/events` | `{"kind": 8571 \| 8572 \| 28572, "tags", "content", "client_id"?}` | 201 `{"id", "event": <the signed event>}` | new |

- `GET /groups/<group>/key` serves only `pod-hosts-` groups in this version, to: a member of the
  group, or an account with a record (application, thread or ticket) for the group's event. It returns
  the current announcement as the relay holds it (the belfry reads it as the groups key; it can't
  open an entry; it checks `declare` and the maker's label as any reader would), with
  the label it carries. Never a device list. No valid announcement: `{"no_key": true}`, and the hosts
  are asked (push + mail, once a day per event).
- `GET /devices/proof`: the caller's key is a device (a chat session's client key, a phone's, or a
  website session's key); its account is found from the belfry's own records; the label is made
  only while that device is on the account's current list and the account is in the group.
- `POST /site/groups/…/events`: tags must hold `["h", group]` and `["d", …]`; the belfry checks
  membership and the kind, never the content.

**The record** (an application; a holder's is in §4b): as the second revision (`id`, `kind` application | holder, `event`, `ticket`,
`waitlist`, `state` pending | approved | paid | in | declined | withdrawn, `agreed`,
`answers_sent_at`, `created`, `updated`, `decided_at`, `person`, `can_pay`, `checkout_url`), with
`thread` and `hosts` (group ids) and `conversation_url` (`https://chat.<domain>/#/c/<thread>`).
Hosts also get `pubkey`, `email_known`.

**Gone** (never live): from the first version `answer` storage, comments, reactions and their
endpoints, tables and mails; from the second revision `POST /device-lists`, "only hosts make keys", "Sharing earlier
keys" (now §6's automatic re-wrap); from the third the `proof` with every member's list and the
`no_key` fallback with the hosts' lists.

**Errors**: **kept** plus 409 `managed`, 409 `already_in`, 422 `private_answers`, 403
`not_allowed`, 403 `not_member`, 409 `unsupported` (no own register or format 1), 429
`too_many` (site group events).

## 10. Guests, website sessions, devices

- **ENC-61** (owner: "No reason why a guest couldn't be part of an encrypted conversation."):
  guests are members of groups and threads like anyone; they make and use keys.
- **Device lists** (8570, members relay, belfry-signed, unchanged format):
  - written for every account with an active pass (guests included: "Chat (guest)" is a chat
    session), and **new**: for an account whose only pass is a pending applicant's pass;
  - **new**: an account's live **site sessions** are devices, next to chat sessions, same cap of
    20 (`devices.entries_for` reads the site-session store; `devices.schedule` at site login,
    logout, idle prune, pass closed, the 10-session cap; `sitesessions.site_account` accepts a
    pending applicant's pass; `/sessions/removed` answers for a site key; `/api/me/sessions` shows
    them so Remove works).
- A participant reads no one's list: their own comes from `GET /me/devices`; a host's devices
  are vouched for one at a time by labels (§5), never listed.
- Hosts read the participant's list on the members relay as today.
- No device list goes on any public relay; people conversations with a guest wait for the public
  relay (owner, 2026-12-15).
- Web chat guards that change: a guest's session runs the encryption; group and thread entries
  include guests; "Guests can't take part in private groups yet" goes; the people-conversation
  guard (`runtime.ts` ~373) stays.

## 11. The questions wire

**Kept** from the second revision, unchanged:

- **NIP-101 "Forms on Nostr"** (draft, PR #1190, open; checked in formstr-hq/nostr-forms): kind
  30168 template, one `["field", id, "text" | "option", label, options JSON, settings JSON]` per
  question, settings `{"renderElement": "shortText" | "paragraph" | "radioButton" |
  "checkboxes", "required": bool}`; answers kind 1069 with `["a", "30168:<author>:<d>"]` and
  `["response", id, value, "{}"]` (several options joined by `;`). Read by Formstr only. NIP-88
  polls don't fit (options only).
- One 30168 per event (`d` = the event's id, newest by a current host counts), for every
  participant (EV-90). **Ticket scope** (EV-91): `"tickets": [<ticket d>…]` in a field's settings
  JSON; absent = everyone; apps ignore it for now. Four types, field ids 4–8 `[a-z0-9]`, the
  ticket's `prompt` answered under id `prompt`. Served in `GET /events/<link>` → `questions`.
- The answers: one kind 1069 rumor in the thread (`["a", form]`, `["e", form version]`, `["a",
  event]`, `["ticket", d]`, `["response", …]…`), every answer each time, newest counts, outer
  `["silent","1"]`. Old apps drop the unknown kind quietly (Android checked; iOS and web being
  checked).
- **A question added later**: a host's app publishes the new version, then posts "New question
  from the hosts" (kind 9 with `["a", form]`) in every thread of the event. A holder without a
  thread gets one from the belfry first (§3) and starts it when they answer (§4 step 4).
- "Hasn't answered N questions": computed by the hosts' apps from the current form and the
  participant's newest 1069. Rulings (shared with the web, `vectors/forms.json`): a newer 1069
  **replaces** the earlier one whole (no merging per field; the same second: the lowest id); a
  1069 answers the event's form when one of its `a` tags is `30168:<any author>:<the event's
  id>` (a host who republishes the form changes its author, not what earlier answers answer); a
  required field is unanswered when its response is missing, empty or whitespace only, an option
  the form doesn't have, or (checkboxes) an empty set.

## 12. Mapping onto format 3, and the general rule

| Format 3 today (encrypted.md) | This contract |
|---|---|
| 8570 device lists, belfry-signed, members relay | unchanged; + site sessions and pending applicants |
| 8571 group envelope: `h`, `d` = K, one entry per device | **group key** = the same envelope + `role group`, `n`, `prev`, `declare`, `proof` |
| — | **thread key** = the same envelope kind with `role thread`, `for`, and an entry keyed `g:<Gp>` opened with the group's secret |
| `["lists", hash]` on a group envelope | gone; `["proof", <belfry label for the maker>]` instead |
| — | every 8572 in a thread or group carries `["proof", <label for the writing device>]` |
| 8572 group message, seal by the device, `d` = K | unchanged, `d` = the thread key |
| one current key **per writer**; send only with your own account's keys (§17.8) | one current group key per group; every member sends with the thread's key |
| a sender reads every member's list before each send | only a rotating device reads lists; a starter needs the group's announcement; device keys are vouched for one at a time by labels |
| a new member reads from the next key a writer makes | a new member reads the thread from its start once re-wrapped (§6) |
| 8572 / 8571 / 8573 / 8574 / 8575 / 28572 / 8576 | unchanged |

No new kind: two new values of a `role` tag, and new fields in the envelope's content.

**Should it be the rule for all private groups?** Yes, as the owner says (ENC-63 is general):
every private group gets a group key; its own conversation is then simply a thread whose key is
the group key itself (messages `d` = `Gp`), and anything started with the group from outside is a
thread wrapped for `Gp`. People conversations (DMs) can later follow the same shape: each person
is a group of their own devices with a group key, and a DM is a thread wrapped for each person's
`Gp`, which removes reading device lists from DMs. **Recommended order**: event threads first
(new, nothing to migrate), then ordinary private groups (old keys stay readable, new messages use
the group key), then DMs (needs a personal group key per person: the larger change).

## 13. Applications of the old kind

**Kept**: 9021s in `ev-` groups and their pending passes stay; `/decide {"pubkey"}` answers them;
`earlier` in the hosts' list; released apps that publish their own 9021 still make one. No thread.

## 14. Where it runs, and migration

The first readable version (5c602c1: `answer` stored at the belfry, comments, reactions, mails
quoting them) **was never live**: it never reached main, no belfry ran it and no released app
uses it. It is removed, not kept beside this one.

- **How an app knows**: `/.well-known/belfry.json` carries `"event_applications": "thread"` exactly
  where applications are records with threads. Absent: the join request path (a 9021 with the
  answer). An app that gets 422 `private_answers` reads belfry.json again and goes the thread way.
- **A belfry with its own register and format 3** (all five boxes): **every** application is a
  record with a thread, with or without questions. Groups are made at the first application of
  an event; `/apply`, the code form, `/apply/verify` and a website session's apply refuse
  `answer` / `request` (422 `private_answers`); the record carries `thread`, `hosts`,
  `conversation_url`. Nothing said is stored at the belfry: no answer column, no comments, no
  reactions, no comment mails.
- **A belfry on Odoo or at format 1**: the join request path of main, unchanged: someone new
  proves their address (EV-70) and their identity signs a 9021 that the belfry hands to the
  event's group (`request` in the body, its content the answer); a member publishes their own
  9021 (`/apply` answers 409 `publish_yourself`); a website session's account signs it through
  the signer; the hosts are mailed; `/decide {"pubkey"}` answers it. No record, no groups; the
  record endpoints answer 409 `unsupported`.
- **What lives on main stays**: 9021s already in `ev-` groups are listed under `earlier` and
  answered by `/decide {"pubkey"}` (§13).
- New columns on `applications` (added in place on boxes that had the table): `kind`,
  `answers_sent_at`, `withdrawn_at`, `decided_via` (the interface a host decided from when it
  was not an app: `airtable`, as the `via` tag on the 9000 / 9001, docs/airtable.md); new tables `event_groups`, `event_group_members` in
  `events.sqlite`.
- Website sessions count as devices, and an applicant whose only pass waits has a device list,
  **only while that account is in a hosts or thread group** (so no account's list changes before
  it takes part in an encrypted thread).
- `POST /site/groups/<g>/events` is limited to 30 an hour per account (as the event chat), then
  429 `too_many`.

## 15. Still open

1. **Rollback**: the belfry can serve an older announcement (never a forged one); the 37-day
   label rule bounds it to keys at most that old, which may include a removed device. Shorter =
   smaller window, more rotations.
2. **Older events wait**: a participant of an event with no hosts key yet holds their answers
   until a host opens an app that knows this contract (§4).
3. **A host who only uses the website** can't make or rotate the hosts' group key (it needs the
   members' lists). Later: the belfry could serve a group's members' lists to a member's website
   session (members may read them; never to participants).

## 16. Risks, and the build order

**Technical risks**

- **Announcement forgery.** Needs a device the belfry vouches for (its label) of a member of the
  group. A dishonest belfry can make one only by putting a device of its own on a member's list,
  visible on that member's devices (ENC-34): the same limit as format 3. It can serve an older
  announcement (§15 Q1). It cannot sign one as the groups key, and a non-member or the
  participant cannot make one.
- **Two devices rotating at once.** Same `n`: lowest id wins for every reader; different `prev`s:
  the one chaining to what the reader holds wins, the other is reported; the random wait makes it
  rare; the loser re-wraps its threads for the winner.
- **A participant starts before the hosts group has a key.** The participant's app holds the
  thread key and the answers; the belfry asks the hosts; new events have a key from creation. A
  known wait for older events only.
- **A thread whose starter's own list is not readable yet** (a pending applicant just after the
  code): the app waits for its own device on `GET /me/devices` (at most 60 s) before wrapping for
  its own devices; its current device is always wrapped.
- **Website as a device**: its keys live in the community's own website code (accepted).
- **The groups relay serves a private group's 39000 to any relay member**: ids and names
  ("Hosts", "Application") show; nothing about the event or the person.

**Build order**

1. Shared vectors (N-0), **final** on open-belfry/chat branch `event-applications` (not on chat main yet, which still has the older 2beaa459…): `vectors/groupkeys.json`
   (sha256 858875d2…a8c9: labels, announcement checks, chains, ties, staleness, held and
   held-wrapped thread envelopes, re-wrap, thread-key change) and `vectors/forms.json` (sha256
   156ff43e…ce32c20: 30168 → fields, scope, 1069 replacement, "hasn't answered"). Written by the
   web core (groupkeys.ts, forms.ts). The server keeps pinned copies in
   `services/onboarding/tests/data/` and passes the parts it runs byte for byte (label signing
   and reading, announcement checks, the current key, staleness, the form).
2. Server (this branch): records without answers, the hosts group and the thread groups and their
   sync, `POST /events/<d>/hosts-group`, `GET /groups/<g>/key`, `GET /devices/proof`, `GET
   /me/devices`, site group events, site sessions and pending applicants as devices, withdraw,
   `/decide` from site sessions. On a belfry with its own register and format 3 every
   application is threaded; elsewhere the join request (9021) path of main (§14).
3. Web core + web chat. 4. The websites. 5. Phones (owner's word). 6. Later: ordinary private
   groups on group keys, then DMs.

- Hosts also read, on a decided application: `decided_by` {name, picture, slug} (a person, never a key) and `decided_via` (`"airtable"` or null).
