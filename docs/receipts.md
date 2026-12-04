# Receipts: the ticks under a message

Contract for web, iPhone, Android and the server. Rules: `docs/requirements/messages.md`
MSG-80…MSG-89. Boards: Messages canvas, section "Messages · sending shown with ticks".
Decided by the owner on 2026-11-30. Status: contract, nothing built yet.

## 1. The marks

Under each of MY messages, next to the time, one mark. No words.

| Mark | Meaning |
|---|---|
| clock | not yet accepted by the belfry's relay |
| one grey tick | the belfry has it (the relay answered OK) |
| two grey ticks | delivered to at least one other person |
| two ticks, the first blue | some have read it, not all |
| two blue ticks | everyone has read it |
| red ! | failed (timeout or refusal, UI-66) |

Tapping the mark opens the send details: the steps **Sent · Arrived at the belfry · Delivered ·
Read** (e-mail: **Opened**) with their times. No summary sentence; a wait or a failure says why in
one short line on the step it concerns. Tries, Try again, Discard and Copy details show only on a
failed message or one stuck on the clock after retries. In a conversation of several people the
Delivered and Read steps list names ("Read by 3 of 7").

"Everyone" = the other people of the conversation who share read receipts (§5). People whose
receipts are off are left out of the count; when nobody shares, the mark stays at two grey ticks.
Agents and reading guests never count. A person removed from the conversation stops counting.

## 2. Channels, groups, events, proposals (the groups relay, not encrypted)

One addressable event per person per group, signed by the account. Its own kind, so that builds
already on phones never fetch it (they fetch every 30078 of a group and list it in the Log):

```
kind 38576
tags: ["d", "<group id>"], ["h", "<group id>"],
      ["delivered", "<unix seconds>"],
      ["read", "<unix seconds>"]            or ["read", "off"]
      ["thread", "<root event id>", "<unix seconds>"]   (0–20, the most recently read threads)
content: ""
```

- `delivered` = `created_at` of the newest event of the group a device of mine has received.
- `read` = the value the app writes into its read state for the channel (`c` in `belfry:read`):
  the `created_at` of the newest kind 9 I have seen, mine included.
- `thread` = the same for the replies of one thread (kind 1111 under that root).
- A writer may leave its own messages out of the three values (the newest message of OTHER
  people received, and the newest of theirs at or under its read state): a receipt only ever
  answers other people's messages, and this way my own message never causes a write. Both forms
  read the same. `read` is `"0"` while nothing is read.
- A reader may keep listening to a group after all its messages there are blue.
- A message M of mine in the feed is delivered to X when X's `delivered` ≥ M.created_at, read by X
  when X's `read` ≥ M.created_at. A thread reply is read by X when X's entry for its root ≥ its
  date; delivered follows `delivered`.
- A device writes the event when a value moves forward: it first takes the highest values of the
  copy the relay holds (another device of mine may be ahead). Debounce 3 s, at most one write per
  group per 10 s, at most one group per second, only for groups with messages (kind 9 or 1111) of
  the last 7 days that are not mine. A receipt is never a reason to write a receipt. It rides the outbox like the read state; a failure is silent.
- Two devices of mine can race, and the newer copy may then carry a lower value. Readers keep,
  per author, the highest `delivered`, `read` and thread value ever seen, never only the newest
  copy; a lower value is not a step back.
- Someone who has never written a receipt for the group counts as "not delivered, not read":
  "all read" never comes early. Only `["read","off"]` takes a person out of "everyone".
- Reading: `{kinds:[38576], "#h":["<group>"]}` on the groups relay, live while the
  channel is on screen or one of my messages there of the last 7 days (kind 9, or a thread reply
  1111) is not yet blue. One subscription for the whole set, re-sent only when the set changes.
- Only events from accounts in the group's member list count.
- Every copy carries the `h` tag. The relay accepts a 38576 without it, which replaces the one
  with `h` and is then no longer served by `#h`: a writer that forgets it hides its own receipt.
  Readers ignore a 38576 whose `h` differs from its `d`.
- **More than 100 members: no receipts.** Nobody writes the event, and messages there stop at one
  grey tick. (200 people each answering every message is the relay's whole traffic.)
- Guests write theirs like members. Reading guests (no account yet) write none.
- "Not picked up yet: the phone may be off or offline" shows on the Delivered step only for a
  person who has written a receipt before (their app sends them) and has not for this message two
  minutes after the belfry took it. Never for someone whose app has sent none.
- In a group or channel, while nobody has the message yet, the steps read "Delivered · waiting" and "Read"
  (never "0 of M"). The "Not picked up yet" line then shows on the Delivered step when nobody has
  the message two minutes after the belfry took it and at least one person still waiting has
  written a receipt before.
- No Log, history or activity screen ever lists a receipt (38576, or an 8576 of §3).
- Activity lines, cards posted by the belfry and other people's messages carry no mark.

## 3. Private conversations, Notes, private groups

A receipt travels like a message of that conversation, so only its people can read it. Rumor:

```
kind 8576
tags: the conversation's own tags, exactly as on a message (the p tags; in a private group the h tag),
      ["delivered", "<unix seconds>"],
      ["read", "<unix seconds>"]            or ["read", "off"]
content: ""
```

- Format 1 (NIP-17, and version-1 sealed): wrapped as a kind 14 would be, every wrap tagged
  `["silent", "1"]`, a copy to myself so my other devices move forward too.
- Format 3: inside a kind 8572 (people: one per other person and one for myself; private group: one
  on the groups relay with `h`), the outer event tagged `["silent", "1"]`.
- "Up to" as in §2: per sender the receipt with the highest values wins; a receipt never moves a
  value back. A receipt is accepted only from a participant, and in format 3 only when its seal
  passes the same device check as a message.
- Written when a value moves forward, debounce 3 s, at most one per conversation per 10 s, and
  never when its values equal the last receipt this device sent there (kept across restarts).
- A receipt belongs to the conversation whose people are exactly its p tags plus its author; it
  never creates a conversation, and one whose set matches no conversation I have is dropped.
  A reader may instead keep such a receipt aside (at most 30 days, 500 in all) and take it in when
  the conversation appears: on a new device a receipt can be read before the messages it answers.
  It still never creates a conversation.
- Before anyone of a one-to-one conversation has sent a receipt, the steps stay plain
  ("Delivered", "Read", empty): no "waiting", no "not yet".
- Every outer event that carries a receipt (each 1059 wrap, each 8572) is tagged
  `["receipt","1"]` beside `["silent","1"]`. A copy with that tag that cannot be opened yet is
  invisible: no "Opening this message…" placeholder, no unread, not in the "can't be read on
  this device" or locked counts. It is opened later or forgotten. `silent` alone does not hide a
  waiting copy: my own copy of a real message is silent too, and a device that cannot open it
  still counts it (owner, 2026-11-22). The relay learns that the event is a receipt; it could
  tell already from its size and timing.
- Never shown as a message, never counted as unread, never pushed (the belfry skips silent wraps).
- Notes to myself: no receipts; a note shows the clock, one tick, or !.
- A conversation that is held (a device waiting, a list unknown) sends no receipt.
- Guests on format 3 send theirs the old way, as their messages go.
- **Gate (2026-11-30).** Read from the code: released iPhone and Android builds ignore an opened
  8576 in a people conversation, but list it in a private group's Log, and Android 0.11.0 shows
  a placeholder and counts unread for a copy that waits to open. So no app SENDS 8576 until the
  lead says so: after an Android release and an iPhone build with the `receipt` rule above and the
  Log rule of §2 have been out. Reading 8576 can ship any time.
  **Open since 2026-12-04** (the owner's word): apps send 8576. A private group sends its 8576
  inside the group's 8572 and no 38576 for that group. A receipt never makes a new key (no key:
  no receipt). A receipt that fails to send is silent: no mark, in no unsent count, dropped after
  its tries. Outer tags of a receipt copy: `vectors/receipt-copies.json` in open-belfry/ios.

## 4. E-mail

- One tick: the relay accepted the event that carries the kind 1301.
- Two grey ticks: the belfry's kind 7679 report says `delivered` (the mail provider accepted it for
  that recipient). `failed` = red !, with the provider's words on the Delivered step. `delayed`
  keeps one tick, with the words on the step.
- Blue: opened. The belfry puts a 1×1 picture in the HTML part of each outgoing copy:
  `<img src="https://belfry.<domain>/o/<token>.gif" width="1" height="1" alt="">`, one token per
  recipient (so each recipient gets their own copy over SMTP; headers unchanged). The first time
  the picture is fetched the belfry writes an **opened report**:

```
kind 8577, signed by the belfry key
tags: ["r", "<email-id>"], ["ephemeral-pubkey", "<hex>"]   (+ ["lb", …] exactly as the 7679)
content: NIP-44 as the 7679, of {"status": "opened", "recipient": "<address>", "opened_at": <unix>}
```

  Read like the 7679: `{kinds:[8577], authors:[belfry], "#r":[email ids]}`, and encrypted to the
  same key as the 7679 (the account's, opened through the signer; the letterbox when `lb` is set). One per recipient,
  first opening only. First tick blue when some recipients opened it, both when all did (To and
  Cc; never the sender's own address).
- A mail with no HTML part gets no picture; the apps send text + HTML.
- The sender's read receipts off (§5): the 1301 carries `["receipts", "off"]`, the belfry adds no
  picture, and the mail stops at two grey ticks.
- The endpoint answers the same picture for any token, known or not, `Cache-Control: no-store`;
  it sets no cookie and keeps no address of the opener. Tokens are kept 30 days.
- Honest limits, to say where the app explains it: many mail programs fetch pictures themselves
  (Apple Mail) or block them, so "opened" can be early or never come. "Delivered" means the
  provider took it; a later bounce is not reported yet.
- A reply sent as a channel (shared inbox): the report and the opened report go to the member who
  sent it; the mark shows on that member's devices only.
  The sent card in the channel carries `["email-id", "<id>"]`, the id those reports name.
- A mail the provider refused (`failed`): Discard and Copy details, no Try again (the same event
  changes nothing). A mail with no report two minutes after the relay took it, while online:
  it stays at one grey tick, never a red !, the Delivered step reads "The belfry has not confirmed
  yet", with Try again (the same event, UI-69) and Discard (which warns it may have gone out).

## 5. The setting

Me › Privacy › **Read receipts**, on by default. Off works both ways: my devices send
`["read", "off"]` (delivered is still sent), my e-mails carry no picture, and I see no blue on my
own messages (they stop at two grey ticks; the Read step says "Read receipts are off").

Kept across devices in one event on the community relay, NIP-44 encrypted to myself:

```
kind 30078, ["d", "belfry:settings"], content = encrypt({"v": 1, "read_receipts": true|false})
```

Encrypted NIP-44 to my own account key through the signer, on every format (as `belfry:read`).

Unknown keys are kept on rewrite. Guests keep the setting on the device only.

## 6. Kinds

| Kind | What | Signed by |
|---|---|---|
| 38576, d = the group | receipt in a group | the account |
| 8576 (rumor) | receipt in a private conversation or private group | as a message there |
| 8577 | e-mail opened report | the belfry |
| 30078 `belfry:settings` | my settings, encrypted to myself | the account |

## 7. Not in this version

Delivered while the app is closed (a push does not send a receipt: the mark moves when the app
next connects); bounces after acceptance; receipts in groups of more than 100; per-message
receipts (all marks are "up to").

## 8. Verified live (2026-11-30, belfry.sh, by the web)

The groups relay accepts kind 38576 with `h` from a member of the group, serves it by `#h` and
by `#d`, keeps one copy per author and d (the newer one), and deletes it on the author's kind 5
(`e`, `a` = `38576:<pubkey>:<d>`, `k`, `h`). A key that is not on the relay is refused and reads
nothing. So 38576 it is: no 30078 fallback. Not tested: a guest of the group.
