# Encrypted conversations: one key per conversation

Status: **built** and the format in use on every belfry since 2026-12-01 (`belfry.json` `encrypted.format` 3; server, web chat, iPhone and Android read and write it). Written as a contract on 2026-11-23; sections that still read as plans are history. Replaces `docs/sealed.md` (version 1, a letterbox
key per person) for writing; version 1 stays readable. `docs/sealed-v2.md` (a copy per device)
was never built and is withdrawn. Teaching page for people: the "How encryption works" explainer.
Screens: the canvas "Encrypted conversations".

Build order set by Xavier: web, then Android, then iOS, each after his confirmation.

> Messages with people outside the belfry (any Nostr client, NIP-17 / NIP-04) are not format 3
> on their side: the belfry re-encrypts them, as it does e-mail. See
> [outside-messages.md](outside-messages.md).

## 1. In one page

- Every device (a browser, an installed app) makes its own key when it signs in. That key never
  leaves the device. It is the session's client key of today: nothing new is generated.
- The belfry publishes, for every person, the list of their devices: the devices that entered
  the 6-digit code and are still signed in. The list holds public keys and nothing else.
- A conversation is a set of people: a private message, a group message, Notes to myself (one
  person), or a **private group** (a group only invited people see).
- The device that sends makes a **conversation key**: a key pair. Its public half is the key's
  name; its private half is the shared secret. The secret is encrypted once for every device of
  every person in the conversation and stored at the belfry. A device fetches its copy the
  first time it meets a message that names the key.
- Every message is encrypted for the conversation key's public half and says which key it used.
- The next sender makes a new key when anybody's device list has changed, or when the key is
  30 days old. Two senders making a key at the same moment is fine: both keys are stored, every
  message names its own.
- A new device reads and writes new messages at once. For earlier messages it asks; one of the
  person's other devices answers once, **Share earlier messages** or **Remove this device**.
- Nothing is ever sent unencrypted in a conversation that is encrypted. What cannot be
  encrypted is held on the device with its text kept.

What it protects: the belfry, its admins and anyone reading its disks cannot read the content
of these conversations.

What it does not protect, said plainly:
- The belfry issues the device lists. A dishonest belfry, or someone who controls a person's
  mailbox, can add a device and read **new** messages from then on, never earlier ones. Every
  device of that person shows the addition, with Remove.
- The belfry sees who writes to whom, when, and how much.
- Whoever holds an unlocked device reads what that device can read.
- A device that was removed keeps what it already fetched.

## 2. Keys and names

| Key | Made by | Held by | Used for |
|---|---|---|---|
| Device key | the device, at sign-in | that device only | signing what the device sends; receiving its copies of conversation keys |
| Conversation key (pair) | the sending device | every device of the conversation | encrypting messages; the public half names the key |
| Identity key | the belfry | the belfry's signer | public posts, relay sign-in, profile. No part in encryption |

`K` = a conversation key's public half (32-byte x-only hex). `k` = its secret.

An account with **no device list** (an agent with its own key, an own-key member, the belfry's
own key and its groups key) is its own single device: its device key is its account key.

## 3. Device lists, kind 8570

Written by the belfry, signed with the **belfry key** (the key in `belfry.json`). A regular
event, never replaced, so the history stays:

```
kind 8570, pubkey = belfry
tags: ["p", <account>], ["n", "<counter, from 1>"], ["prev", <id of list n-1>] (absent for n = 1),
      ["device", <device pubkey>], … (0 to 20, sorted),
      ["device", <agent pubkey>, "reader"] (see §11)
content: ""
```

- Devices = the account's live **chat** sessions (the `chat` flag of `/api/me/sessions`) used in
  the last 30 days, newest 20.
- No names, no device types, no times: Xavier's rule, "the details of the devices of
  correspondents should never be shared". An app shows other people as a person and a count.
  A person's own device names come from their own `/api/me/sessions`.
- The belfry writes a new list at once when a session is bound or revoked, and checks every
  10 minutes for sessions that passed 30 days.
- The **current list** of an account = the valid 8570 with the highest `n` (`prev` must chain;
  a gap means "not loaded yet", ask again). Its event id is the **list id**.
- Reading: `{kinds:[8570], authors:[belfry], "#p":[accounts…]}` on the community relay, kept on
  the live subscription.
- A device that does not find itself on its own account's current list within 60 s of signing
  in tells the person ("This device isn't set up for encrypted messages yet · Try again") and
  holds what it would send.

## 4. Conversations

- **People conversation**: the set of accounts in the rumor's `p` tags plus its author (NIP-17).
  One person only = Notes to myself.
- **Private group**: a NIP-29 group whose metadata is private (`docs/one-shape.md`, Private).
  Its people = the group's member list (kind 39002) on the groups relay.
- The **device set** of a conversation = the union of the current lists of its people.
- A people conversation is encrypted with this version when its device set has 1 to 100 devices
  and the belfry's switch (§12) is on. Over 100 it is not encrypted: it simply has no lock.
- A private group is always encrypted, up to 1000 devices. Its envelope may be several events
  with the same `d` (at most 200 entries each); a device looks for its entry in all of them.
  Over 1000 the group refuses to send and tells its stewards (it never falls back).

## 5. Conversation key, kind 8571

The sending device picks the key to use, at the moment of sending, after refreshing the lists
on the current connection (wait at most 3 s, then use what is known):

- the newest key it holds for this conversation that was **made for exactly the current list
  ids** of all its people and is less than 30 days old;
- none: it makes a new pair and publishes its envelopes **before** the first message that uses it.

**Key rumor** (the thing each device receives; never published in clear):

```json
{"kind": 8571, "pubkey": <maker device>, "created_at": <now>, "content": <k hex>,
 "tags": [["K", <K>], ["p", <account>]…, ["list", <account>, <list id>]…, ["h", <group id>]?]}
```

A receiving device accepts a key rumor only when: `K` is the public half of `content`; the
maker device is on a list of one of the `p` accounts (or is such an account's key, §2); the
receiver's account is among the `p` tags; and, for a group, the `h` tag is the group the
envelope was found in. A key is only ever used for the conversation its `p` tags (or `h`) say.

**Envelopes.** One envelope per person (people conversations) or one for the whole group:

People conversation, on the community relay:
```
kind 8571, pubkey = a one-time key E, created_at = now (never backdated: §17.11; the relay refuses one more than 300 s off)
tags: ["p", <account>], ["d", <alias>]
content: JSON {<device pubkey>: nip44(conv(E secret, device pub), <seal JSON>), …}
```
where the seal is a kind 13 signed by the **maker device**, content =
nip44(conv(maker secret, device pub), key rumor JSON), and
`alias = sha256("belfry:key:" + K + ":" + account)` in hex. The alias keeps other members of the
relay from seeing which people share a key.

Private group, on the groups relay:
```
kind 8571, pubkey = the maker's account (signed through the signer, like every group post)
tags: ["h", <group id>], ["d", <K>]
content: JSON {<device pubkey>: nip44(conv(maker device secret, device pub), key rumor JSON), …},
         plus "maker": <maker device pubkey>
```

Fetching: a device that meets a message naming a key it does not hold asks
`{kinds:[8571], "#p":[me], "#d":[alias]}` (people) or `{kinds:[8571], "#h":[group], "#d":[K]}`
(group), takes its own entry, and keeps `k` in the device's store. No entry for this device =
"can't be read on this device" (§9). Nothing is pushed to devices.

Conflicts need no rule: two devices that each make a key both publish; every message names
its key; every device can fetch both.

## 6. Messages, kind 8572

The rumor is unchanged: the real event, unsigned, `pubkey` = the account. In a people
conversation kinds 14, 15, 7, 5, 1301 as today. In Notes to myself (the conversation of one
person) also the to-do kinds 2100–2103: personal to-dos (§30). In a conversation of two or more also
to-dos (§30b) and expenses (§30c). In a private group **every** event of the
group: messages, replies, reactions, edits, deletions, files, to-dos, events, polls, pins,
labels (9, 1111, 7, 1010, 5, 2100–2103, 31923, 1068, 1018, 1985, …).

Seal, kind 13: signed by the sending **device**, content =
nip44(conv(device secret, K), rumor JSON). Every holder of `k` opens it with conv(k, device pub).

People conversation, one copy per person (the sender included), community relay:
```
kind 8572, pubkey = a one-time key, created_at = now (never backdated: §17.11; the relay refuses one more than 300 s off)
tags: ["p", <account>], ["d", <alias of K for that account>], ["silent","1"] on the sender's own copy
content: nip44(conv(one-time secret, K), seal JSON)
```

Private group, one event, groups relay:
```
kind 8572, pubkey = the sender's account (through the signer), created_at = now
tags: ["h", <group id>], ["d", <K>]
content: the seal JSON
```

Opening: find `k` by the `d` tag (fetch the envelope if needed); open; verify the seal's
signature; compute the rumor's id. Accept only when
- the seal's signer is a device of `rumor.pubkey`: on its current list, or on an earlier list
  when the rumor's `created_at` is not later than 10 minutes after the list that dropped it
  (or it is that account's own key, §2);
- the rumor's people equal the key's `p` tags (people) / its `h` equals the key's (group), and
  in a group the outer event's `pubkey` equals `rumor.pubkey`.

**Dated ahead** (belfry-encryption and the lead, 2026-12-27): the relay holds only the outer 8572 to its
clock, so a rumor that sets a state (2101, a 1010 on a to-do or an expense, 2110, 31925, 30078) and whose
`created_at` is more than 300 seconds later than that of the 8572 it came in (in a people conversation: the
copy that arrived) is dropped, never corrected. Dated years ahead it would beat every later change for good.
Both dates come from the same device and a late one has a later outer date, so an honest rumor never fails.
Expenses have it from the start; the apps add it for the other kinds with their next work on this part.

The author's lists may not be loaded yet: keep the event and retry; never mark it seen on that
failure. Bad signature or a copy that does not open with the right `k`: drop.

In a private group the relay no longer orders or replaces anything by kind: the app applies
"newest per author and `d`", edits and deletions itself, on the opened rumors.

Reading: `{kinds:[8572, 8571], "#p":[me]}` and, per private group, `{kinds:[8572, 8571], "#h":[group]}`.

Typing indicators: the same framing with the ephemeral outer kind 28572 and a kind 20100 rumor,
only with a key already held (docs/typing.md §7, 2026-12-08). Before that date: none.

## 7. A new device

1. It signs in (6-digit code). The belfry writes the account's new list. From the next message
   on, every sender's key includes it. It reads and writes at once.
2. Earlier messages name keys it has no copy of. It shows "Earlier messages are on your other
   devices · Ask for them".
3. **Ask**, kind 8574, signed by the device: `["p", account]`, content "". One per device,
   again after 24 h.
4. Every other device of the account that sees a new device on the list shows one card:
   "‹its own name for the device› was added · ‹time›", Share earlier messages (the button) and
   Remove this device. There is no "Not now": the card stays until one device answers.
   A key that is one of the member's own `website` sign-ins (GET /api/me/sessions) gets no card and
   never a key pack (ENC-112).
5. **Share**: that device collects every conversation key it can open (its own store, plus the
   envelopes on the relays) and every version-1 letterbox secret it holds, and sends them in
   **key packs**, kind 8573: one-time author, `["p", account]`, `["d", <new device pubkey>]`,
   content = nip44(one-time → new device) of a seal signed by the sharing device, holding a
   JSON list of key rumors (at most 40 000 bytes a pack). The new device accepts a pack only
   from a device on its own account's list.
6. **Remove**: revokes that session (`POST /me/sessions/revoke`); the belfry writes a new list;
   the removed device is signed out and deletes its messages and keys the next time it is online.
7. **Answer**, kind 8575, signed by the answering device: `["p", account]`, `["e", <ask id>]`
   or `["device", <pubkey>]`, `["answer", "shared" | "removed"]`. The card disappears on the
   other devices. Answered once for all devices and all conversations.

Other people are not asked and cannot share: a new member of a private group, or a person who
lost every device, reads from the moment they are on the lists.

## 8. Private groups

- A person who joins reads from the first key made after they joined; nothing earlier.
- A person who leaves or is removed gets no later key.
- Membership is read from the groups relay (39002). The sender refreshes it with the lists
  before sending.
- E-mail into the group, buttons and agents: §10, §11.
- To verify before building: the groups relay accepts kinds 8571 and 8572 with an `h` tag from
  members, serves them by `#h` and `#d`, and hides a private group's events from non-members.

## 9. States a device shows

| State | When | What the person can do |
|---|---|---|
| Opening | the key is being fetched, or offline | wait |
| Can't be read on this device | the key's envelope has no copy for this device | Ask for earlier messages (§7) |
| Held | lists or membership can't be read, or this device is not on its list | Try again; the text is kept |
| Not encrypted | over 100 devices (people conversation), or messages from before | nothing is said: the conversation has no lock |

## 10. The belfry as a sender

- **E-mail in.** The mail server is a sender whose device is the belfry key (§2): it makes a
  conversation key for the conversation (or reuses the public half of the one it made while
  the lists are unchanged; it never keeps a secret), publishes the envelopes and the message
  (rumor kind 1301, or the group's inbox card), and forgets the clear text. The line in the
  app: the mail came through the belfry in clear and is stored encrypted.
- **E-mail out, reports (7679):** the sending device addresses the belfry key as one more
  person of that one message, as version 1 did with the bridge.
- **Buttons the belfry answers** (`belfry:` actions) in a private group: the press is sent a
  second time as a people-conversation message to the groups key, carrying the button and the
  message it sits on; the answer comes back into the group from the groups key as a sender.
  Buttons answered by a person's own app (RSVP, to-do) need nothing: they are group events.
- **Push:** the belfry announces a kind 8572 as it does a 1059 today (per `p`, or per member
  of the group by its notification level), without content. `["silent","1"]` as today.

## 11. A member's own agent

An agent has its own key and is its own device (§2) in conversations it is a person of.

A member may also let **their own** agent read their encrypted conversations: a setting on the
agent's profile, off by default, "Give access to my private messages and private groups".
`POST /api/v1/agents {pubkey, reads: true|false}` by the owner. On: the belfry lists the
agent's key on the owner's device list as `["device", <agent>, "reader"]`. A reader receives
key copies like a device; a seal signed by a reader is valid only for the agent's own account,
never as the owner. The owner sees it among their own devices (removing it there turns the
access off); others see the count. It reads from the moment access is given: no Share card,
no earlier messages (Xavier, 2026-11-23: "from that moment on").

## 11b. What other people see of a device change

Nothing in the conversation. "Who can read this" shows each other person with a device count
only, never expandable. (A line "Lina added a device" in the conversation is drawn as an
alternative and not chosen.) The lock shows only at the top of a conversation, never in the
Messages list. An e-mail shows "By e-mail"; the header lock explains.

## 12. Moving from version 1

- Nobody signs in again; nothing is re-encrypted.
- `belfry.json` → `"encrypted": {"format": 1 | 3}`. Apps that know this document read both
  formats always, and write the one the belfry names. Each such device says so once with a
  kind 30078 `d = belfry:device:reads` signed by the **device** key, tag `["v","3"]`; the
  console shows how many live devices have not said it, and whose.
- Switched per belfry, belfry.sh first. One way: after the switch, devices added since are
  outside every version-1 chain.
- Version-1 messages stay readable where the letterbox secret is held; §7's Share hands the
  secrets on.
- After the switch no app writes rosters, anchors, device requests or hand-overs. The §5.7
  self-join code is removed.

## 13. Limits and numbers

| | |
|---|---|
| Devices per person | 20 |
| Devices per encrypted conversation | 100 |
| Key age | 30 days |
| Sealed rumor | 40 000 bytes (larger content goes to Blossom encrypted, as today) |
| Community relay | 600 events a minute per address (was 60) |
| Grace for a dropped device's last messages | 10 minutes |

## 14. Kinds

| Kind | What | Signed by |
|---|---|---|
| 8570 | device list | the belfry |
| 8571 | conversation key envelope | one-time key (people) / the maker's account (group) |
| 8572 | encrypted message | one-time key (people) / the sender's account (group) |
| 8573 | key pack for a new device | one-time key |
| 28572 | typing in an encrypted conversation (ephemeral, docs/typing.md §7) | as 8572 |
| 8574 | ask for earlier messages | the device |
| 8575 | answer to an ask | the device |

## 15. Decided, and why

- **No "strict rule" at the belfry.** It was proposed that the belfry refuse a message made
  with a key from before a device was removed. An honest belfry already keeps a removed device
  from reading anything (its session is gone); a dishonest one would not apply the rule. So
  the rule adds nothing and is left out. What narrows the gap instead: a device encrypts at
  the moment of sending, after refreshing the lists.
- **Messages are copied per person, not per device**, each under a different one-time key and
  key alias, so members of the relay who are not in a conversation cannot tell who is in it.
- **Lists are regular events with a counter**, so a reader can check that a sender's device was
  listed when it wrote.

## 16. Readings fixed after the web's first read (2026-11-23)

Where this section and an earlier one differ, this one counts.

1. **Group envelope, small entries.** In a private group the envelope is
   `tags: ["h", group], ["d", K], ["maker", <maker device>], ["lists", <sha256 hex of the sorted
   lines "account:list id" of every member>]`, `content` = JSON `{<device pubkey>: nip44(conv(maker
   device secret, device pub), JSON {"k": <k hex>, "K": <K>, "h": <group>})}`. No per-person list
   tags, no key rumor copied per entry. An envelope event holds at most 60 000 bytes of content;
   more entries go in further events with the same `d`. The `lists` hash is for the maker's own
   "made for the current lists" check and for debugging; receivers do not verify it.
2. **The maker of a key** must be a device of one of the conversation's people: for a people
   conversation, on the list named for its account in the key rumor; for a group, on its
   account's list that was current at the envelope's `created_at`, with §6's 10-minute grace. A key
   stays valid for every message made with it, also after its maker left the lists; each message
   is still checked by §6 on its own signer.
3. **Key packs.** A version-1 letterbox secret travels as a rumor `{kind 8571, content: <secret
   hex>, tags: [["v1", <letterbox pubkey>], ["p", account]]}`. Packs hold the person's group keys
   too (their own new device has no entry in older group envelopes; "a joiner sees nothing
   earlier" is about other people). A pack is accepted when its seal is signed by a device on
   the receiver's own account's current list; no open ask is needed (Share can be tapped before
   the new device asks). A pack never replaces a key the device already holds.
4. **Lists are kept for ever** on the community relay (regular kind, never replaced or pruned by
   the belfry). A reader that must judge an old key or seal loads the account's whole chain.
5. **Device = session.** A device's public key is the session's `client_pubkey` in
   `/api/me/sessions`.
6. **A removed device learns it** from `GET /api/v1/sessions/removed`, NIP-98 signed by the
   **device** key itself: `{removed: false}` or `{removed: true, at, why, by_name?, list?}` (`by_name` = the
   removing device's name when the belfry knows it; `POST /me/sessions/revoke` takes an optional
   `by` = the caller's device pubkey). Kept 10 years (30 days until 2026-12-26: a computer that
   lay closed for months never learnt it).
   `list` (since 2026-12-26) = the account's newest device list (kind 8570) exactly as the belfry
   signed it, when it doesn't name the device; absent while the next list is on its way or the
   relay doesn't answer (ask again). An ended session can read nothing on the relay any more, so
   this is how a device that was closed when it was removed gets the proof.
   `why` (since 2026-12-26) says who ended the session: `you` = the account's own signed request
   (`POST /me/sessions/revoke`), or its own
   console; `app_off` = a steward turned the app for all communities off
   (docs/multi-app.md); `belfry` = anything else, and what isn't known. It stays as long as the
   record, also after the app is on again.
   **A device clears itself** only when `removed` is true, `why` is `you`, AND the lists it holds and the one in the
   answer, judged together as ONE chain (all signed by the belfry key it already knows, all for its
   own account), show it was dropped: a held list names it, and the newest of them all (its `n` at
   least the highest held, and higher than every list that names the device) doesn't. A fork at any
   `n`, or a newer list that doesn't parse: nothing is cleared. The answer without such a proof
   never clears anything.
   **In every other case of `removed: true`** (any other `why`, none, or no such proof, also a device
   that never held a list naming it) **it closes**: nobody but the person may destroy what a person
   keeps (found on 2026-12-26: turning the app off had cleared the only device of a trial account).
   A closed device says that it was signed out, and for `app_off` that the community no longer accepts
   the app; it offers Log in, connects and sends nothing, and opens what it keeps only when the same
   account signs in there again. That is a new session with a NEW device key: the old device key is
   thrown away and never listed again; what waited is sealed anew, or dropped with a word about it. "Closed" means hidden by the app: on a computer's disk it is not
   encrypted. (Asked of the owner on 2026-12-26:
   when `why` is `you` and the chain can't prove it, clear the device if it holds no conversation keys.)
   **By which key the lists are judged** (all apps, 2026-12-26): only by a belfry key this device already
   held when it saw itself listed, never by one that came with, or after, the answer. If the key in
   belfry.json has changed since, the device closes and clears nothing: whoever could swap that key
   could else sign both lists and wipe every device.
   **A closed device keeps asking**, with its old device key, used for this one question only: at each
   start and return to the front. So a removal by the person that is proved only later (the next list
   was still on its way, or the belfry had closed the device first) still clears it: a stolen computer
   must not stay "closed" because it asked a minute too early. The old key goes when the device is
   cleared, or before a new session is stored.
   503 = the signer can't say just now: ask again, change nothing.
   **What waited when it closed**, after the same account signs in again (2026-12-26, all apps), by the
   age since it was written: messages of every sort under a day old go, sealed anew ("N messages you
   wrote before are being sent now"); older ones stay as not sent, with Try again. Reactions (7),
   deletions (5), edits of one's own message (a 1010 whose `e` is a 14, 15, 9 or 1111 of one's own) and
   things made (2100, 2103, 2110, 1068, 9007) go
   whatever their age; with a waiting 9007 ALL its own waiting 9002s and 9000s / 9001s go too, in
   order: nobody else can have changed a group that doesn't exist yet, and with only the first it could
   arrive open although its maker had closed it. Anything that sets a state (2101, a 1010 on a to-do or an expense, 31925, votes, 30078, 9002, membership) and
   every other kind older than a day is dropped with a log record: sent with today's date it would
   beat what others did meanwhile.
7. **Writing.** Device keys and one-time keys write 8571–8575 and the device-signed 30078 on an
   authenticated connection, as one-time 1059s do today.
8. **Events, check-in, tickets in a private group** exist only inside the group, encrypted: no
   public page, no calendar outside its members' apps, no tickets, no check-in.
9. **In clear in a private group**, because the relay or the belfry must read them: 9000, 9001,
   9002, 9005, 9007, 9008, 9021, 9022, the relay's 39000–39003, labels signed by the groups key
   (roles, guest), vouch labels (1985 `belfry/vouch`), the 30078 settings the belfry reads
   (`belfry:inbox:<channel>`), the `seen:<channel>` marker. Everything else is encrypted. A
   private group has no public web page (`belfry:web` is ignored for it).
10. **The belfry writes into a private group** only two things: incoming e-mail and answers to
   buttons (§10). Announcements by e-mail and mention digests do not exist for a private group:
   their rows are hidden there. A member's agent is in a private group only as a person of it,
   or as a reader (§11).
11. **A returning device** (idle more than 30 days, still signed in) is listed again within
   10 seconds of its first signer request.
12. **Asking again:** an 8574 is sent again after 24 hours, and when another device of the
    account appears on the list. An 8575 with `["device", pubkey]` and no `e` answers the card
    for a device that never asked.
13. **Catch-up** for 8571–8573 went back two days before the last seen event when these were backdated. They no longer are (§17.11): a client's usual look-back is enough; a longer one does no harm.

## 17. Changes after Android's adversarial review (2026-11-23)

Review: `/home/xdamman/agents/belfry-android/handover-2026-11-22/ENCRYPTED-REVIEW.md`. Where this
section and an earlier one differ, this one counts.

1. **Never decide by absence.** Every account has an 8570, also an agent, an own-key member:
   the belfry lists the account's own key as `["device", <account key>, "self"]`. Only the
   belfry key and the groups key (both named in `belfry.json`) are their own device without a
   list. No list known for a person = **Held**, whatever the wait; never the account key.
2. **Once encrypted, never clear.** A people conversation this device has ever seen encrypted
   never sends unencrypted: over 100 devices it is Held, with words. Only a conversation that
   starts over 100 devices has no lock. After a conversation's first key, an unencrypted event
   in it is shown marked "Not encrypted" (people) or ignored (private group, outside §16.9's
   clear list), and never acts on anything (no reaction, edit, deletion, tick or vote counts).
3. **Idle is not removal.** A device leaves its list only when its session is revoked, signed
   out or expires. §3's "used in the last 30 days" and §16.11 are withdrawn.
4. **Twenty devices.** A twenty-first device is not listed: it shows "You have 20 devices
   signed in · Remove one to read encrypted messages here" and holds. Nothing is evicted.
5. **A person with no device** (signed out everywhere, or never signed in to the chat): a
   message for them alone is Held on the sender's device ("‹name› isn't signed in on any
   device · It will be sent when they are") and goes out when the sender's app next sees a
   device on their list. In a conversation with others it is sent for the others, and the
   sender sees "‹name› won't get this". (Wording and boards: for Xavier.)
6. **Only older devices answer.** An answer (8575), a key pack (8573) and the card's Share count
   only from a device that was on the account's list **before** the device they are about.
   A reader never sends packs or answers.
7. **Every device checks its own account's lists.** It compares each list with the one before
   and shows the card for every device added, also one added and removed while it was offline
   ("‹device› was added and removed while you were away"). (Since 2026-12-25, ENC-111: no card
   for a device that is gone again.) Two different lists with the same
   `n`, or an envelope for my account holding an entry for a key that was never on my lists, show
   a warning that does not go away by itself ("Your belfry gave out two different lists of your
   devices"). The current list is the highest `n` seen, never an earlier one; a missing older
   list does not block (`prev` serves to detect forks, not to gate reading).
8. **A device sends only with keys made by its own account's devices.** It opens messages under
   any valid key, but never adopts another person's key for sending. So a conversation has one
   current key per person who writes in it. A member cannot make others use a key that leaves a
   device out, and nobody ever sends with a key the belfry made for e-mail. A new key is made
   when a device list changed, when the people or the group's members changed, or after 30 days.
   A key dated more than 15 minutes in the future is refused.
9. **A reader is announced like a device.** When a `reader` entry appears on my list every device
   of mine shows "‹agent› can now read your private messages · Remove" (no Share). A seal, pack or
   answer signed by a reader is refused for the owner's account. Others still see only a count.
10. **Private-group membership is the belfry's word.** Said in §1's limits: the belfry (through
    the groups relay) can add a member, who then reads from the next key. The app draws
    "‹name› can read from here" from the difference between one key's people and the next, not
    from the relay's join events alone.
11. **No backdating.** 8571, 8572 and 8573 carry `created_at` = now (the belfry sees arrival times
    anyway). §16.13 is withdrawn: ordinary catch-up applies. A seal from a device no longer listed
    is accepted only when the rumor's date is before that device left plus 10 minutes.
12. **A key is declared once.** The first valid declaration of a `K` a device sees fixes its people
    (or group); a later one with other tags is ignored. Envelopes that do not open under an alias
    are skipped, never blocking the search for one that does.
13. **One way, kept by the device.** A device that has once seen `encrypted.format` 3 for a belfry
    never writes format 1 there again. 8574, 8575 and the `belfry:device:reads` event count only
    from keys on a list.
14. **"When it's for me" in a private group.** The outer 8572 may carry `["p", <account>]` for each
    person mentioned, so the belfry can push to them; nothing else of the content is exposed.
15. **Said plainly in §1.** On the web the belfry serves the code that holds the device key. The
    alias keeps other members from matching copies; it hides nothing from the belfry. In a
    private group the account's signature on the outer event proves nothing: what authenticates
    a key is the entry opened with the maker device's key, and a message, its device seal.
16. **Not taken:** a separate key for signing lists (same box, same trust); "Remove" as the
    card's main button (Xavier approved Share as the button); showing correspondents "and her
    agent" (Xavier: others' device details are never shown).

## 18. Changes after Android's second read (2026-11-23)

Where this section and an earlier one differ, this one counts.

1. **A relay rule, required before any belfry is switched to format 3.** The community relay
   serves kinds 8571, 8572 and 8573 only to a connection authenticated as the account in the
   event's `p` tag, and refuses to store one whose `created_at` is more than 5 minutes from its
   own clock. (rnostr has no such rule today: any member's connection can read anything, which is
   also true of today's 1059 wraps. It is a small relay extension, built and shipped with the
   server part.) Until that rule is live nothing is switched. §15's sentence about members not
   being able to tell who is in a conversation holds only with this rule; the alias stays as a
   second layer.
2. **Dates.** A device that is no longer listed is judged by the **outer** event's `created_at`
   (which the relay vouches for by 18.1), not by the rumor's. A rumor may be older than its outer
   event, never newer by more than 5 minutes. In a private group the outer event is dated by the
   groups relay's own rule in the same way (to verify with the other group probes).
3. **A device's first screen after sign-in** lists every device already on the account's list,
   with the date each was added and Remove: "These devices can read your messages". It is how a
   person who signs in after an intruder did learns of the intruder (by 17.6 they are the later
   device and would get no card). When the lists needed to decide "listed before" cannot be
   loaded, an answer or a pack is refused, not accepted.
4. **A group key's entries are the authenticated list of who can read.** Each entry's plaintext
   is `{"k", "K", "h", "set": <sha256 hex of the sorted device keys that have an entry>}`. A
   receiver gathers every envelope event of that `d`; when the keys it sees do not hash to
   `set` it keeps asking and shows "Can't check who can read this" in Who can read this.
   "‹name› can read from here" is drawn from the entry keys, mapped to people through the lists.
5. **`self` entries.** A `self` entry is valid only on a list with no other device entry (readers
   allowed). A list holding both is refused by everyone (Held), and the owner's devices show
   the warning that does not go away. A member whose key is in the belfry's signer never has
   a `self` entry; their devices warn if one appears.
6. **Whether a conversation is encrypted** is decided from the conversation, not from the
   device's memory: a key envelope for my account (even without an entry for this device) or an
   8572 under its alias means encrypted. Limit, said plainly: an unencrypted event dated before
   the first key looks like old history to someone who joins later.
7. **Adopting keys, by transport.** People conversation: 17.8 as written (own account's keys
   only). Private group: a device may send with the newest valid key made by another member's
   device when its authenticated entry set (18.4) is exactly the device set the sender computes
   from the current lists and members, the key is under 30 days old and not future-dated;
   otherwise it makes its own. Never a key made by the belfry key or the groups key. (So a list
   change in a large group costs one envelope, not one per writer.)
8. **Mentions** are taken from the opened rumor only; the outer `p` tags of 17.14 serve the
   belfry's push and nothing else.

## 19. Vectors

`vectors/encrypted.json` in the web chat's repository (written by belfry-webapp, generated by
`tools/vectors/gen-encrypted.mjs` with fixed keys; sha256 3d05a274…051e at its first version) is
the shared test file for every platform and for the server's list writer.

A **group key inside a key pack** (§16.3) is the rumor `{kind 8571, pubkey: <sharing device>,
content: <k hex>, tags: [["K", K], ["h", <group>]]}`. A key received this way opens messages; it
is never adopted for sending (it carries no authenticated entry set).

## 20. After Android's last read of the vectors (2026-11-23)

- **Three answers, never two.** "Which devices does this account have" answers one of: a list;
  *service key* (exactly the belfry key or the groups key of `belfry.json`: its own device);
  *no list* (Held). Code must not use one value for the last two: a seal signed with a member's
  identity key is never accepted because that member's list is missing. A vector pins it.
- **Limit, said plainly:** a group key's `set` proves which devices have an entry, not that each
  entry opens. A member who makes a key can still give one device a broken entry; that device
  shows "Can't be read on this device" until the next key. It cannot be hidden from that device,
  and it gains the member nothing but a nuisance.
- An account with a `self` entry can make people keys like any device. An answer or pack from a
  device that has since been removed does not count. "Listed before" compares the first list
  each device ever appeared on.
- A seal signed with an account's identity key while that account's list is missing is kept and
  judged again when the list arrives ("wait"); it is never accepted on the identity key.
- A `device` tag with a third element the reader does not know (`reader` and `self` are the
  known ones) is skipped as an entry; the rest of the list counts. (An older app then neither
  encrypts for that entry nor accepts its seals.)
- Vectors: sha256 c15479be…1f71 (135 checks) after this section.

## 21. Dates around a listing (2026-11-23, Android)

- A seal's signer is judged against **the list current at the outer event's `created_at`**
  (this replaces §6's "on its current list, or on an earlier list when …"): a device on the
  current list is refused for a message dated in a gap when it was off.
- **Grace at the start of a listing**: a device also counts when the first list that has it is
  dated no later than the outer date + 5 minutes (clocks may be off by the relay's 5 minutes).
  The same for a group key's maker. Vector: listed at 2000, outer 1800 → ok; outer 1600 → no.

## 22. Groups relay, checked live (2026-11-23, belfry.sh, test groups deleted after)

- zooid accepts kinds 8571 and 8572 with an `h` tag (from the groups key and from a guest of the
  group), serves them by `#h` and by `#h` + `#d`, and took an 8571 of 300 kB.
- A guest of another group, and a relay member who is not in the group, get none of a private
  group's events.
- **A relay member who is not in the group still gets its 39000 (name, metadata).** Apps hide
  private groups from non-members, but the name is readable by any member's app that asks the
  relay directly. The content is encrypted anyway; the name and the member list (39002 was not
  served to the non-member in this test, 39000 was) are not.

## 23. Private groups: files and members without a device (2026-11-23)

- **Files in a private group are encrypted before upload**, the same way as a kind 15 file in a
  private conversation (vectors/dm-files.json): AES-256-GCM on the device, ciphertext on Blossom.
  The rumor's `imeta` entry carries `url`, `m` (the original type), `x` (sha256 of the
  CIPHERTEXT, what Blossom stores), `ox` (sha256 of the original), `size`, `dim` / `blurhash` /
  `thumb` when known, plus `encryption-algorithm aes-gcm`, `decryption-key <hex>`,
  `decryption-nonce <hex>`. A reader that finds `decryption-key` decrypts and checks `ox`. A
  thumbnail, when present, is encrypted the same way under its own nonce.
- **A member whose account has no device list** (read complete, none found) gets no entry; the
  group's message is not held for them. "Who can read this" names them under "Not signed in on
  any device". A member whose list could not be READ is not skipped: the send waits and retries.

## 24. Buttons and e-mail in a private group (2026-11-23)

**A press of a `belfry:` button** in a private group:
1. The press is the usual rumor (docs/actions.md: kind 1985, `L belfry/action`, `l <button id>`,
   `e` = the message, `p` = its author, `h` = the group), sent into the group encrypted like any
   group event.
2. A second rumor, its own id, is sent as a people-conversation message to the groups key
   (a service key: its own device, §2): kind 1985 with `L belfry/action`, `l <button id>`,
   `h` = the group, `["e", <id of the press rumor in the group>, "", "press"]`,
   `["p", <groups key>]` only (the message's author is not a person of this copy),
   `["button", <id>, <label>, <style>, <action>]` copied from the message,
   `["k", "<kind of the message>"]`; `content` = the message rumor as JSON (unsigned, as opened),
   with `decryption-key` and `decryption-nonce` removed from every `imeta` (the belfry never
   learns file keys). The answer names the press in the group (`["press", <press id>]`).
3. The belfry checks: the sender is a member of the group (39002); (the embedded rumor's id is
   not recomputed: its imeta was trimmed) the button is in its tags; then the action's own rules (who may
   press) exactly as today. The message's content is believed as the presser shows it: every
   rule that matters is about the presser.
4. The answer (kind 1985, `L belfry/action-result`, as today) is sent into the group by the
   groups key as a sender (§10): an 8572 under a key the groups key makes for the group's current
   devices. Members open it and never adopt that key for sending (§17.8).

**E-mail into a private group**: the belfry, as sender (the groups key), puts the inbox card into
the group as an 8572; the app shows it as today's mail card with "By e-mail" and the header lock
explains (board group-email). Nothing else changes for the reader.

Both need the server's "groups key as a sender into a private group"; not built yet.
- (Android, after §23) **Every account with an active pass has a list, empty when it has no
  device**: the belfry writes one (`n` 1, no `device` tags) for each such account. A list with no
  devices = "not signed in on any device". "No list found at all" is treated as "could not be
  read": read once more, then skip that member for this message only.

## 25. Guests, for now (2026-11-23)

> Replaced by §32 (2026-12-15) for private groups; still in force for people conversations.

Guests are not on the community relay's whitelist, so they can neither read device lists nor
receive key envelopes there. Until that changes:
- a people conversation with a guest is not encrypted (no lock); one that was already encrypted
  holds its messages ("this encrypted conversation now includes a guest") — never clear;
- in a private group a guest member's devices get no entry, and a guest's session cannot post
  there ("Guests can't take part in private groups yet");
- a guest's session does not run the encryption at all.
Possible follow-up: the relay lets a guest's key read and write only kinds 8570–8575 (we run our
own relay build now, §18.1).

**A guest's word must be fresh** (2026-12-26, all apps): before anything private goes out the old,
unencrypted way because the person is taken for a guest, their role was asked of the belfry
(`/whois`) within the last minute; the same for every other person in the conversation who is taken for
a guest. A key the answer leaves out is not a guest. No answer: the message waits, as for an unknown
format; a receipt or a typing sign is not sent. Found in a
trial: a tab in the background still took a new member for a guest and sent four notes unencrypted.

If some unencrypted copies had already left when the answer turns to "member", the message is made
again encrypted under the SAME id. For everybody it stays one message: shown once, notified once,
and marked "Not encrypted" for good, whichever copy came first. An e-mail the belfry already has is
never made again; outside keys are not asked about.

Allowed for a sender instead (Android, from v0.29.7): a message of which any unencrypted copy has
already left, the sender's own copy included, finishes the old way, is marked "Not encrypted" for
good, and is not made again. If nothing has left, it is made encrypted under the same id. Every
reader still handles both forms.

**Reading: an unencrypted private message is never dropped** (2026-12-26, all apps; agreed with
belfry-encryption). Kinds 14, 15 and 1301 that arrive the old way are always shown, after the usual
check that the seal's signer is the message's author. The writer's device list and role are not
looked at: guests have device lists too.
- The conversation has a key and the message is dated after the first one: "Not encrypted" on it.
- This device can't tell whether the conversation has a key: the same mark. A missing mark only ever
  means "known to have no key". Can't tell: not all of this device's envelopes and encrypted messages
  are read yet (every unencrypted message is marked), or some valid ones can't be opened here (marked
  from the oldest of their dates on). Valid: for my account (its `p` tag)
  and dated before this device was first on my list. (Not "signed by a listed device": people items
  are signed by a one-time key, §4.) These kinds can't be backdated (§17.11), and a real key made
  later carries an entry for this device, so a later one it can't open marks nothing.
- The conversation is known to have no key: no mark on the messages; the conversation itself says
  that it isn't end-to-end encrypted.
- Reactions, take-backs and receipts the old way, dated after the first key, stay ignored (§17.2).
- A message dated back to before the first key reads as old history: the limit of §17 item 6.

## 26. After the full review of the web build (2026-11-23)

- In a private group, an opened rumor of a kind on §16.9's clear list (metadata, membership,
  roles, belfry labels) is DROPPED: those come only from the relay in clear.
- A group is treated as private when its metadata says so OR it has ever been encrypted on this
  device; unknown metadata holds the message.
- Events, meetings, proposals and tickets cannot be created inside a private group in this
  version ("Not available in private groups yet").
- A removed device wipes itself only when the belfry says removed AND it is absent from its
  account's current list.
- An encrypted file opens in the app only as image, video, audio or PDF; anything else downloads.
- Known limit: a group's outer event is dated by the signer and zooid has no time rule; the
  belfry decides group membership anyway (§17.10).
- Opened inside an 8572, the label spaces `belfry/pin`, `belfry/inbox`, `belfry/mail-sender`, `belfry/event-status`
  and `belfry/proposal-status` count (with the same admin / author checks as in clear: the author
  is the seal's signer); every other `belfry/*` label space inside an 8572 is dropped (roles,
  guest, vouch come in clear from the relay, §16.9). The belfry cannot read encrypted inbox
  states in a private group.
- A group that was ever encrypted on this device is written encrypted whatever the cached format
  says; with the format unknown and an encrypted object ever seen, writes hold.

## 27. Server as built (2026-11-24)

Branch `e2e-server-parts`. Everything below runs only with `ENCRYPTED_FORMAT=3` unless said;
format 1 is unchanged (the existing tests of mail, push, buttons and agents pass as they were).

- **The rules** (`services/onboarding/belfry_onboarding/enc.py`): a port of the web's
  `src/core/enc/core.ts` (enc-v3) for lists (8570 reading, chains, `listedAt`, `signsAt`), names
  (alias, lists hash, device set, people), key rumors, people and group envelopes, seals, people
  and group messages, and the receiver's checks. `tests/test_enc.py` runs the shared vectors
  (`tests/data/encrypted.json` = the web's `vectors/encrypted.json`, sha256 16efbbc8…42fe):
  sections `lists.valid`, `lists.chains`, `invalid_above`, `signs_at` (and `_gap`, `_relisted`,
  `_slow_clock`, `_behind`), `listed_at` (and `_gap`), `group_key_slow_clock`, `alias`,
  `lists_hash`, `people_of`, `people_key` (open, accept), `group_key` (find, wrong group, set,
  accept), `people_messages` (tags, open, wrong key, accept), `group_messages`. It also writes the
  vectors' people envelopes, key rumor, people messages, group envelopes (300 devices, 3 events)
  and group message from the same keys, nonces and dates and gets them **byte for byte**. Not
  ported (the server never does them): packs, asks, answers, pick key, declare, limits, files.
- **The service keys as senders.** The belfry key and the groups key are their own device (§2):
  their entry in a people envelope is the key itself, their seal is valid for themselves. As
  senders they keep **no envelope and no copy of their own** (they keep no `k`, so they could
  never open one): a person's message is one envelope and one 8572 per other person. The public
  half `K` is kept in memory for the next message while the lists (people) or the device set
  (group) are the same and the key is under 30 days old; a restart makes a new key.
- **1. Push** (`push.py`). A person's 8572 (`["p", account]`) is told like a gift wrap (type
  `dm`, "New message", no content), `["silent","1"]` skipped, and at most once per person every
  5 seconds. A private group's 8572 (`["h", group]`, groups relay): to the group's 39002 members
  only (not the community admins who aren't in it), never the sender, `mention` when the outer
  `p` names them, else `message`, by the person's level for the group; no text, no event id. A
  silent group 8572 (the groups key's answers to presses) is told to nobody. Format 3 adds kind
  8572 to the watcher's filters; on format 1 the filters are as before.
  **Deviation, and a gap:** with the relay rule of §18.1 the community relay serves a person's
  8572 only to that person's connection, so the belfry key's push subscription receives **none**
  of the members' DMs: push for person-to-person messages does not work until the relay lets the
  belfry key read private kinds (a `readers` list in `[private_kinds]`, a small change to patch
  0001, not made here). The belfry's own 8572s (mail in) are told directly when published
  (`push.announce`).
- **2. Mail out** (`mail.py` `listen_encrypted`, `handle_encrypted`). A subscription as the
  belfry key for `{kinds:[8572], "#p":[belfry]}` on the community relay. Each one: its envelope
  asked by `#p` + `#d`, the belfry's entry opened, the key rumor judged (`acceptKeyRumor`, lists
  read from the relay), the message opened and judged (`acceptPeopleMessage`: the seal signer a
  device of the author at the outer date). "wait" or a relay that doesn't answer: tried again
  (30 s, 2 min, 10 min, then every 30 min for a day); refused: dropped. Then the same checks and
  sending as a gift-wrapped 1301 (address, inbox admins, rate, Bcc, size). The old gift-wrap
  listener keeps running for older apps.
  **Deviation:** the report is the kind 7679 of today, encrypted to the sender's account key with
  no `lb`, not an 8572: the web reads reports only as kind 7679 by the belfry key
  (`dm.ts checkReports`, `openReport` → the signer), and an 8572 holding a 7679 rumor would be
  dropped by it. The report says only what the belfry did.
- **3. Mail in.** `to_member`: the rumor (kind 1301 from the belfry key, `["p", member]`, as
  today) goes to the people conversation {belfry, member}, which is what the web files it under.
  No list, an empty list, a fork or a list that can't be read: **451** (the sending server tries
  again; never delivered in clear). Over 40 000 bytes: Blossom, as today. A private group's
  shared-inbox card and the card of what went out as the channel: an 8572 by the groups key under
  a group key for the members' current devices (guests get no entry, §25; a member with no list
  after a second read is skipped, §23), its envelope first; attachments are encrypted with
  AES-256-GCM before upload (§23: `m`, `size` of the original, `x` of the ciphertext, `ox`,
  `encryption-algorithm`, `decryption-key`, `decryption-nonce` in the imeta). The original e-mail
  (`mail-original`) is already encrypted on Blossom and its key travels inside the 8572.
  **Deviation:** a member's own mail to a private group can't be posted as the member (that needs
  one of their devices): it goes to the inbox as a card when the inbox is on, else **550** "This
  private group takes no e-mail." Mail forwarding (mailforward.py) is unchanged.
- **4. Buttons** (`actions.py` `copies_job`, `handle_copy`). A subscription as the groups key for
  `{kinds:[8572], "#p":[groups key]}` on the community relay. Each copy is opened and judged as in
  2; then: kind 1985 `belfry/action` with one `["e", id, "", "press"]`, the message JSON naming
  the same `h`, kind 9 or 1111, the pressed button a `belfry:` one in its tags (its id is not
  recomputed); the group is private; the presser is in the 39002. A presser outside the group
  gets nothing (no answer: they couldn't read it). Then the action's rules as in clear (age,
  rate, handler). The answer (`belfry/action-result`, `["press", <press id>]`) goes into the
  group as an 8572 by the groups key with an outer `["silent","1"]`. Answered press ids are kept
  in `presses.sqlite` next to the register (the encrypted answer can't be looked up on the relay).
- **5. Readers** (`agents.py`, `devices.py`). `POST /api/v1/agents {pubkey, reads}` by the
  agent's own member → `{pubkey, reads}`; 403 `not_owner`, 404 `unknown` (no active pass with
  that key), 409 `not_agent`. Stored as register param `belfry.agent_reads.<agent>`; removing the
  agent clears it. The member's list gets `["device", <agent>, "reader"]` after the devices (also
  beside a `self` entry), outside the 20; `{}` lists each agent with `reads`. This part does not
  depend on the format (lists follow `DEVICE_LISTS`).

Not verified: anything against a real relay (zooid, the patched rnostr), real mail, a real
Blossom upload of a ciphertext, or a real app opening what the server wrote beyond the shared
rules.

## 28. Where the reference code is the rule (2026-11-24, from Android's port)

The web's core.ts (enc-v3) and vectors/encrypted.json are the rule where this text is behind:
- §21's grace applies at the start of every run of lists that have the device (a device listed
  again too), not only its first list.
- A seal signed by a device on no known list of the author, dated at or after the author's newest
  list, waits (the list may be behind); it is refused only after a complete read finds none.
  "A complete read" is one of the author's lists that BEGAN after this event reached the app, on an
  authenticated connection, to its EOSE. A read from earlier on the same connection proves nothing:
  the device may have been added since. The same for the maker of a key envelope, in a people
  conversation and in a private group: the app itself asks for the lists it needs, at once, and
  never waits for something else to bring them. Nothing dated by the sender decides this.
  Which refusals wait for that read: every one a newer list could turn around, and only those. (a)
  The signing device is on none of the author's lists held. (b) It is on one, but by the lists held
  it was not in force at the date given: taken off, or not yet on (it may have been listed again
  since). What no list can change is refused at once, without a read: a bad signature, a copy that
  doesn't open with the right key, other people or another group than the key's, a list of another
  account.
  Refused means never shown, counted or announced; an app may delete it or keep it unshown. While
  the lists held have a gap, nothing is refused. Waiting never asks without end: one read answers
  for everything waiting, asking again is limited per author, and an account is followed only while
  something waits for it, so a stranger's junk can't use up the places.
  (2026-12-25: found in released Android versions and in the lead's own reader, which lost messages
  this way.) An app that dropped messages under the older rule judges those of the last 30 days
  again, once, after the update.
- A list with `self` next to other devices, or above the highest valid list, is reported
  (`invalidAbove`); the runtime holds sending for that account.
- A key rumor is accepted when its maker is on one of the lists the rumor names for its people
  (dated by those lists, not by the account's current one); a key is never adopted for sending
  unless made by the sender's own account's devices (§17.8) or, in a group, its entries add up
  (§18.7).
- A key that is both a device and a reader on one list makes that list invalid.
- §6's "rumor's date" reads "the outer event's date" everywhere (§18.2, §21).

## 29. What device a session is (2026-11-30)

"List of devices should allow me to remove them. Also show date time not only date and make sure
it records and says what device it is." (Xavier, 2026-11-30; requirement ENC-17.) Most rows of a
person's own device list read "A device": a session was named by its app only ("Chat", "Belfry
for Android"). From here on every chat session says what it runs on. This is about a person's
OWN list (`GET /api/me/sessions`); the published lists of §3 carry keys only, as before.

**The name of a session.** `application_name` in the signer is `<app>` or `<app> · <device>`:

- a browser: the browser and system of the request's User-Agent, "Chat · Chrome on Mac"
  ("Chat (guest) · Safari on iPhone" for a guest). Every path that makes a browser's chat
  session does it: the e-mail-code login, applying, a guest link, saving a guest account, a
  printed card, a ticket, the sign-in page.
- a phone app: the optional body field **`device`**, sent with the call that makes the session:
  "Belfry for Android · Pixel 8". Without it: the system of the app's User-Agent when it names
  one ("Belfry for Android · Android"), else the app's name alone.

`device` is taken on `POST /api/v1/session` and `/session/verify` (verify's wins),
`/login/verify`, `/apply/start` (with a proof), `/apply/verify`, `/apply/status`,
`/guest/save/verify` (with `session_key`), `/channel-invites/<token>/join`,
`/cards/<id>/claim-start` and `/claim-verify` (a card's Confirm button is opened by any
browser: the session is named by the device that started the claim), `/events/<d>/join` and
`/apply`. The value: a string, trimmed, 1 to 40 characters, no control characters; "·" becomes
a space. Anything else is ignored without an error, as if it was not sent. A `device` sent by a
client whose session is not named after a phone app (a phone that joined as a guest:
"Chat (guest)") is kept in the register beside the session, not in its name.

**Reading a name.** `<app> · <device>` splits into the two only when the device is one of the
known browser/system labels, or when the app is exactly one of the phone apps' names ("Belfry
for iPhone", "Belfry for Android", "Belfry app"). Anything else is one app name, whole. Whether a
session is a chat session (`chat`, §3: a device) is decided on that app part and the origin the
signer recorded, never on a device label, and no other app's session is given a name that reads
as a chat client's with a device after it (apps.session_label).

**`POST /api/v1/sessions/device`**: a session names its device after the fact (this is how the
sessions made before today get a name: the app calls it once at start when its own row has no
`device`, and again when the name changes). NIP-98 signed by the session's own client key (the
device key), like `GET /api/v1/sessions/removed`.

```
body   {"device": "Pixel 8", "pubkey": "<the account's key, 64 hex>"}
       device  optional. Present: the rule above, but an unusable value is 422 here.
               Absent: the browser and system of the request's User-Agent (a browser sends {}).
       pubkey  optional, recommended: the account the session is on. Without it the belfry
               finds the account only for sessions it saw being made since device lists exist
               (2026-11-23). It is only a hint: the signer's list of that account must hold a
               live session with this client key.
200    {"application_name": "Belfry for Android", "device": "Pixel 8"}
404    no_session   the key is no live session (of that account)
409    not_chat     the session is not one of the belfry's chat clients
409    unsupported  the belfry runs on Odoo's register (no place to keep it)
422    invalid      device unusable, or nothing to say (no device, a User-Agent that tells none)
503    signer       the signer did not answer
429    slow_down    more than 30 a minute from one address
```

It names only the caller's own session and never changes the app part. The signer cannot rename
a connection, so the name is kept in the belfry's register by the session's client key (table
`session_names`), dropped when the session is revoked; it wins over a device in the signer's
name.

**`GET /api/me/sessions`** rows are unchanged in shape: `device` is the name the session gave
itself, else the device part of its name, else `""`; `created_at` and `last_activity` as before.
Only a chat session's row shows a name from the register.

**What apps show** in "Who can read this" and Me › Devices, for my own devices: the name =
`device`; when it is empty the app's name ("Belfry for Android", "Belfry for iPhone", and "Chat
in a browser" for `Chat`), never "A device". Under it: the app when the name is a device, the
date AND time it signed in (`created_at`, the viewer's time zone), and when it was last active
(`last_activity`). Each row but this device's own has Remove (§7.6). Other people's devices
stay a person and a count.


## 30. Personal to-dos (2026-12-15)

Xavier, 2026-12-15, answering whether a to-do may belong to no channel ("To-dos for you" + on
wide screens): "yes for personal todos". No new kind and no new place: a personal to-do is the
usual to-do (kind 2100 with its title, and 2101–2103 for claim / done / comments, as in a
channel) carried as a rumor inside **Notes to myself** (§4: the conversation of one person,
format 3, one 8572 copy to the account, the sender's own key). So it is end-to-end encrypted,
on every device of the person, and the belfry can't read it.

- The rumor has no `h` tag (it is in no group); 2101–2103 point at the 2100 with `e` as in a
  channel. A personal to-do is always the person's own: it is never assigned to someone else
  (no `p` other than the person) and nobody else sees it.
- Apps show it in "To-dos for you" with "Just me" where a channel's name goes, and in the
  Notes conversation as a to-do card. Moving a personal to-do into a channel = a new 2100 in
  that channel and a 2102 (done) or 5 (deleted) on the personal one: not done in this round.
- Format 1 belfries (none today) or a person with no list: no personal to-dos (the + then
  only offers channels).
- Readers that don't know it (older builds) ignore unknown rumor kinds in a people
  conversation; they show nothing, they don't break (checked: Android v0.21.0 and main drop it
  quietly). An app may mark such a dropped copy as seen (Android's `dm-seen`): the build that
  starts reading personal to-dos re-reads Notes to myself once, so to-dos made earlier from
  another device appear.
### 30b. To-dos in any private conversation (2026-12-16)

Xavier, 2026-12-16 (DM to the lead, from his key): "in a DM conversation like in any group
conversation anyone should be able to add todos assign and update them. And therefore the header
should show number of todos if any and their status and a way to pull it down to show more
details about them."

Personal to-dos are the case of a conversation of one. In any people conversation (format 3, one
8572 copy per person, §6) the same rumors 2100–2103 are carried like a message of that
conversation:
- 2100: content = title, tags `["p", <every participant's account>]` (the conversation's people;
  the same `p` set as its messages), no `h`, no `t`.
- 2101: `["e", <2100 id>]`, `["action", claim|unclaim|working|idle|done|undone|assign|unassign|
  delete]`, the conversation's `p` tags; `assign` / `unassign` add `["to", <account>]` naming a
  participant (never someone outside the conversation). `working` carries `["expiration", …]`
  as in a channel.
- A 2100 may carry `["due", <unix seconds>]`, as a channel's to-do does (docs/one-shape.md);
  the due tag lives on the 2100 only.
- 2103: `["e", <2100 id>]`, the conversation's `p` tags, content = the comment.
- Any participant adds, assigns, claims and updates. Only the author deletes. A rumor whose
  author is not a participant, or which names a `to` outside, is dropped.
- Sent with the outer `["silent","1"]` like other non-message rumors: no push for each to-do
  action. An assignment to someone else is the exception (they are told: a normal copy).
- Apps: the conversation header shows the count of open to-dos and their state, and pulls down
  to the to-do list, the same rows as a channel's (one shape, UI-79). Activity lines in the feed
  follow CH-85.
- Readers that don't know it drop it quietly (§30). Shared cases: `vectors/dm-todos.json` on
  open-belfry/chat main bc6d58d (sha256 2730084f…1fec8; a due tag that is not digits is ignored, the to-do kept), extending `personal-todos.json`.
  Rulings: `p` is exactly the conversation's people (missing or extra → dropped; a people
  conversation is defined by its `p` set); unclaim / unassign clear the assignee only when it is
  that person; apps compare kept / dropped, not the drop reason's words.

### 30c. Expenses in any private conversation (2026-12-27)

docs/expenses.md. In any people conversation of two or more: 2110 (a record), 1010 whose `e` is a 2110 (its
edits, removal), 2103 with `["k", "2110"]` (a comment) and 30078 with `["d", "belfry:expenses"]` (the
switch and the currency; a rumor by an account, not the device-signed 30078 of the relay). The rule of
§30b: `p` exactly the conversation's people, no `h`, the author one of them, else dropped. Outer
`["silent","1"]` on every copy but those of a new 2110 to the other people in it: the relay can tell whom
a new record concerns, never what it says. Dates: the rule of §6 (dated ahead), here for all four kinds.

## 31. An agent the belfry runs (2026-12-17)

An agent the belfry runs (docs/belfry-agents.md §13) is a person of a people conversation like
any account whose identity key the signer holds: its list is not `self`. Its one device is a
key the belfry made and keeps for it (the runner's), listed as an ordinary `["device", <key>]`;
its seals are signed by that key, its key rumors made by it, its envelopes and copies written
exactly as §5 and §6 say (one envelope and one copy for itself too). Readers judge it as they
judge anyone: nothing tells an app that the device is the belfry's.

The belfry reads the agent's 8571 / 8572 on the community relay as the belfry key (a `reader`
of the private kinds) and opens them with the agent's device key. So the belfry can read these
conversations, and it sends them to the agent's model: §1's "the belfry stores them and cannot
read them" does not hold for a conversation with an agent the belfry runs. One to one only;
members only (§25: guests are out). No change to any vector.

## 32. Guests, website sessions, group keys and thread keys (2026-12-15, contract, not built)

Owner, 2026-12-15, ENC-61, ENC-63, ENC-64, EV-89. Detail and wire: docs/event-applications.md
§5, §6, §10, §12.

- **Guests** are devices like members (the belfry already lists a guest's "Chat (guest)"
  sessions); an account whose only pass is a pending applicant's pass is listed too.
- **Website sessions** (the community's nsite) are devices: on the account's 8570 next to chat
  sessions (same cap of 20), signing their own seals; the belfry publishes their group events as
  the account.
- **Group key** (ENC-63): one current keypair per private group of devices, in the group
  envelope (8571) with `["role","group"]`, a counter `n` + `prev`, a `declare` signed by the
  making device and `["proof", <label>]`: a NIP-32 label (1985, `belfry/device`) signed by the
  belfry key naming that one device as a member's, so anyone checks it without anyone's device
  list; rotated by any member's device on every device or member change and every 30 days. Every
  8572 in a thread or group carries the label of its writing device.
- **Thread key** (ENC-64): made by whoever starts a thread; its 8571 (`["role","thread"]`) holds
  one entry `g:<group public key>` opened with the group's secret plus one per starter device;
  the thread's 8572s use it; every member writes with it (replaces §17.8 for threads).
- First use: an event's hosts group and its participants' threads. Then ordinary private groups,
  then people conversations (each person a group of their own devices).
- **People conversations** with a guest stay as §25 says until the public relay exists. No device
  list goes on any public relay.

## 33. The belfry identity stands in for browsers (2026-12-18; replaced by docs/member-keys.md on 2026-12-23, never built)

Owner, 2026-12-18 (ENC-98…102): "the belfry identity is used for sessions on the website since they
can't be trusted to keep a private key for long." A browser loses its key (cleared storage, a new
browser, Safari's eviction) and with it everything encrypted for it. So an account that has **no
phone app** reads through its identity key, which the belfry's signer holds; an account with a
phone app is unchanged. Per account, never per conversation, for now. No notice to members.

This uses what every released app already sends to: the `self` list (§17.1, §18.5).

1. **Which accounts.** An account whose identity key is in the signer and that has no live
   session of a phone app (`belfry-ios`, `belfry-android`) is a **bunker account**: its 8570 is
   `["device", <account key>, "self"]` alone (readers allowed, §11). Its browser sessions (chat
   and website) are **not listed**. An account with a phone app session keeps today's list
   (phone and browser sessions as devices, no `self`). §18.5's "a member whose key is in the
   signer never has a `self` entry" is replaced by this rule.
2. **Reading.** Senders hand the conversation key to the account key as for any `self` account
   (people envelope entry, group envelope entry, thread key). A browser session of a bunker
   account opens its entry by asking the signer (`nip44_decrypt` over its NIP-46 session, or the
   belfry's HTTP form of it, one call for many entries) and keeps the opened key in memory and
   in its local store; it never holds the identity key. A new browser reads every conversation,
   old ones included.
3. **Writing.** A bunker account writes as a `self` account does: the seal is signed by the
   account key and conversation keys are wrapped from it, both through the signer. One signer
   call per new key and per seal; the app batches and shows the message at once (UI-72).
4. **What the belfry can read.** Everything a bunker account can. Its conversations show the
   single lock ("Your belfry can read this", MSG-104, UI-89); a conversation shows the double
   lock only when no participant is a bunker account. The lock sheet says which.
5. **Order of the move, per belfry** (`belfry.json` `encrypted.bunker`: `false` | `true`):
   a. web chat and the websites' library can read and write as a bunker account, and still as a
      device; released everywhere;
   b. the belfry turns `bunker` on: at its next list write a non-phone account's list becomes
      `self`; before that write each live browser device of the account hands every key it holds
      to the account key (new entries / envelopes), so history follows; what no device holds
      stays unreadable;
   c. website sessions stop being devices for such accounts (§32 "website sessions are devices"
      then holds only for phone accounts).
6. **Getting a phone app.** At the first phone session the list becomes the phone device (and
   the account's browser sessions as devices again, as today), without `self`. The phone, as a
   session of the account, opens the bunker-held keys through the signer once and keeps them;
   from then the belfry can no longer read new conversation keys. Removing the last phone
   session returns the account to a bunker account only when the member says so (else it is an
   account with no device, §17.5); a browser then says "Open your phone app, or let your belfry
   keep your messages readable" (wording with the canvas).
7. **A member's choice** (ENC-101): "Only my devices" is having a phone app; a later setting may
   let a phone account add the identity for its browsers. Not built now.
8. **Signer limits.** The signer opens private-kind entries only for the account's own chat and
   website sessions, never for outside apps (PRIV-42…45 unchanged: the format-3 kinds stay
   refused to remote apps), rate-limited per session.
9. **Open for the review:** a dishonest belfry can flip a phone account's list to `self` (apps of
   a phone account already warn on a `self` entry, §18.5: keep that warning, now "when this
   account has a phone app"); whether `nip44_decrypt` of an envelope entry by the signer needs a
   narrower method than the general one; the hand-over in 5b when no browser is open; guests
   (§25, §32); agents' reader entries next to `self`.

## 34. A last look before a group event leaves (2026-12-23, found on the iPhone, then in the web)

Between the decision (clear or encrypted, who gets a key) and the publish, uploads and the signer can take
minutes. So the decision is asked again with the event signed, right before it leaves:

- **Clear:** the group is still known and still clear. Otherwise nothing is published; the next try encrypts
  the event, and a file that went up in clear for it is encrypted and uploaded again, never reused.
- **Encrypted:** the members and their devices are still the ones the key was made for. Asked before each
  envelope (8571) and before the 8572. Otherwise the next try makes it again, with a new key when someone is out.
- The same for what is sent outside the outbox (a button's press).

Web: chat `fb279cc` (`stillClear` and `publish`'s `last` in `sync.ts`, `still` in `enc/runtime.ts`).

Known limits:

- **A file already up in clear stays on the file server.** When a group becomes private after a file finished
  uploading in clear and before its post left, the post never points at that file, but the file is not deleted:
  the server keeps one copy per content, so the same file can be in another post of that person. Nothing
  points at it from this post, and its address (its sha256) can't be guessed without having the file.
- **Events already signed when they are queued are not asked again.** For groups these are the key events of
  event threads and hosts groups (web: `enc/threads.ts`), made for the people named at that moment.
- **The look is at what the device knows.** A change the relay has not delivered yet is not seen.
