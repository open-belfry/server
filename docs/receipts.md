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

One replaceable event per person per group, signed by the account:

```
kind 30078
tags: ["d", "belfry:receipt:<group id>"], ["h", "<group id>"],
      ["delivered", "<unix seconds>"],
      ["read", "<unix seconds>"]            or ["read", "off"]
      ["thread", "<root event id>", "<unix seconds>"]   (0–20, the most recently read threads)
content: ""
```

- `delivered` = `created_at` of the newest event of the group a device of mine has received.
- `read` = `created_at` of the newest feed event I have seen (the same moment the app clears the
  channel's unread state).
- `thread` = the same for the replies of one thread (kind 1111 under that root).
- A message M of mine in the feed is delivered to X when X's `delivered` ≥ M.created_at, read by X
  when X's `read` ≥ M.created_at. A thread reply is read by X when X's entry for its root ≥ its
  date; delivered follows `delivered`.
- A device writes the event when a value moves forward: it first takes the highest values of the
  copy the relay holds (another device of mine may be ahead). Debounce 3 s, at most one write per
  group per 10 s, at most one group per second, only for groups with events of the last 7 days
  that are not mine. It rides the outbox like the read state; a failure is silent.
- Reading: `{kinds:[30078], "#d":["belfry:receipt:<group>"]}` on the groups relay, live while the
  channel is on screen or one of my recent messages there is not yet blue.
- Only events from accounts in the group's member list count.
- **More than 100 members: no receipts.** Nobody writes the event, and messages there stop at one
  grey tick. (200 people each answering every message is the relay's whole traffic.)
- Guests write theirs like members. Reading guests (no account yet) write none.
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
- Written when a value moves forward, debounce 3 s, at most one per conversation per 10 s.
- Never shown as a message, never counted as unread, never pushed (the belfry skips silent wraps).
- Notes to myself: no receipts; a note shows the clock, one tick, or !.
- A conversation that is held (a device waiting, a list unknown) sends no receipt.
- Guests on format 3 send theirs the old way, as their messages go.
- **Before any app sends 8576**: iPhone and Android state what their released builds do with an
  unknown rumor kind in a conversation (must be: ignore). If a released build shows it, sending
  waits for a release that ignores it.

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

  Read like the 7679: `{kinds:[8577], authors:[belfry], "#r":[email ids]}`. One per recipient,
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

## 5. The setting

Me › Privacy › **Read receipts**, on by default. Off works both ways: my devices send
`["read", "off"]` (delivered is still sent), my e-mails carry no picture, and I see no blue on my
own messages (they stop at two grey ticks; the Read step says "Read receipts are off").

Kept across devices in one event on the community relay, NIP-44 encrypted to myself:

```
kind 30078, ["d", "belfry:settings"], content = encrypt({"v": 1, "read_receipts": true|false})
```

Unknown keys are kept on rewrite. Guests keep the setting on the device only.

## 6. Kinds

| Kind | What | Signed by |
|---|---|---|
| 30078 `belfry:receipt:<group>` | receipt in a group | the account |
| 8576 (rumor) | receipt in a private conversation or private group | as a message there |
| 8577 | e-mail opened report | the belfry |
| 30078 `belfry:settings` | my settings, encrypted to myself | the account |

## 7. Not in this version

Delivered while the app is closed (a push does not send a receipt: the mark moves when the app
next connects); bounces after acceptance; receipts in groups of more than 100; per-message
receipts (all marks are "up to").
