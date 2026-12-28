# Expenses: shared costs, who paid what, who owes whom

**State (2026-12-27): the owner approved the new kind and gave the go to build** ("New kind ok. Just
need to document it. Go ahead and implement."). Built on branches `expenses`, not deployed: the
server's part (§10), the shared cases (`docs/expenses-vectors.json`, the same file as the web chat's
`vectors/expenses.json`) and the skill. The apps: web first, then iPhone and Android. Rules: docs/requirements/expenses.md
(EXP). Written by `belfry-expenses` on the owner's request of 2026-12-27.

What it is: next to to-dos, any channel, group or private conversation can keep a shared account
of money: **expenses** (someone paid for others), **income** (someone received money that belongs
to several people) and **transfers** (someone paid someone back). Each device works out the
balances and a short list of payments that settles them. **Belfry moves no money**: it keeps the record
and says so on the screen.

## 0. Standards first: what exists

| Looked at | What it is | Fit |
|---|---|---|
| NIPs and the registry of kinds (github.com/nostr-protocol/registry-of-kinds, checked 2026-12-27) | No NIP and no registered kind for shared expenses or bill splitting. 2100–2119 are unregistered (Belfry's to-dos already sit at 2100–2103, also unregistered). | nothing to reuse as a whole |
| Hobby projects on Nostr (Splitsats, Zaplit, splostr, Splitr) | Each picks its own kinds, unpublished. Splitsats uses 9000 / 9001 for expenses: those are NIP-29's put-user / remove-user, which Belfry's relay acts on. | must NOT be copied |
| NIP-99 `price` tag `["price", "<number>", "<ISO 4217>"]` | amount as a decimal string + ISO currency | no: a price asked, in decimals; `amount` + `unit` below fit better |
| NIP-60 wallet history (kind 7376) | "direction in / out, amount, unit", encrypted to oneself: what went in and out of one person's own Cashu wallet | the kind no (one person's wallet: no payer, no shares, nobody else reads it); its `amount` + `unit` tags yes |
| NUT-01 (Cashu), the units NIP-60 uses | `unit` = the ISO 4217 code in lower case, `amount` = whole minor units (`eur` 4250 = €42.50) | yes: exactly our rule for money |
| NIP-57 zap receipts (9735), NIP-47 wallet requests | proof or order of a Lightning payment | no: they say money moved; ours is what people say they paid |
| NIP-69 (38383), NIP-15, NIP-99 (30402) | offers to buy or sell | no: an offer, not a cost shared after the fact |
| Proposals on the NIPs repository (titles searched 2026-12-27: expense, split bill, ledger, accounting, transaction, invoice, receipt) | nothing about shared costs or bookkeeping | nothing to join |
| NIP-31 `alt` tag | a plain-text summary for clients that don't know a kind | yes: every record carries one |
| NIP-92 `imeta` + Blossom | files | yes, for the receipt photo, as on a to-do (CH-101) |
| NIP-01 replaceable rule (newest `created_at`, same second → lowest id) | which version wins | yes, for edits |
| Splitwise's API (the most used format for shared expenses) | each expense lists per person a `paid_share` and an `owed_share`; both sum to the cost | yes: our two lists below are exactly that, in minor units instead of decimal strings |
| ISO 4217 | currency codes and their number of decimals (EUR 2, JPY 0, KWD 3) | yes |

**Decided (owner, 2026-12-27: "New kind ok"):** ONE new Belfry kind (2110) next to the to-dos, built
from the standard parts above, carried exactly where to-dos are carried (in clear in a channel,
inside an 8572 in a private group or conversation), with Belfry's existing edit kind 1010 for
edits and removal, the to-do comment kind 2103 for comments, and NIP-78 for the switch in a private
conversation.

The other ways, and why not:
- *A chat message (kind 9 / 14) with tags*: every client shows it, but edits, removal and the
  balance would hang on a message format meant for text; a message edited by someone else than its
  author breaks MSG rules.
- *NIP-78 app data (30078)*: addressable per author, so a record edited by somebody else would be
  a second record. Trust by default (anyone allowed edits) needs one record many people edit.
- *Reusing the to-do kinds (2100 + tags)*: older apps would show every expense as a to-do.

## 1. The record: kind 2110

```
kind 2110
content: the title, plain text, ≤ 200 characters (may start with an emoji: "🍕 Dinner")
tags:
  ["type", "expense" | "income" | "transfer"]
  ["amount", "<minor units>"]                            e.g. "4250" with unit "eur" = €42.50 (NIP-60, NUT-01)
  ["unit", "<ISO 4217 code, lower case>"]                the place's currency when it was recorded (§5)
  ["date", "YYYY-MM-DD"]                                the day it was spent (a calendar day, no time zone)
  ["payer", <pubkey hex>, "<minor units>"]               one or more
  ["share", <pubkey hex>, "<minor units>", "<weight>"]   one per person in the split
  ["split", "equal" | "parts" | "amounts"]               how the shares were made (to reopen the editor)
  ["alt", "Expense of EUR 42.50: 🍕 Dinner"]             NIP-31, never a person's name
  imeta …                                                the receipt photo(s), NIP-92, ≤ 4
  + the place's tags: ["h", <group id>] in a channel or group; in a private conversation the
    conversation's ["p", …] set (as docs/encrypted.md §30b)
```

What the three types mean (one table, the same function everywhere):

| type | `payer` = | `share` = | balance effect |
|---|---|---|---|
| expense | who paid | who it was for | payer +, share − |
| income | who received the money | whom it belongs to | payer −, share + |
| transfer | who gave | who received (exactly one share, one payer, not the same person) | payer +, share − |

"Settle" in the app records a transfer (§6). An editor may fill in a transfer's title ("Ben paid Ana back"): it
is stored and everybody reads it, so real names only, never "You" nor a stand-in for somebody without a name
(then it stays empty and each app says who paid whom in its own words). Settle sends no title.

**Valid record** (anything else is dropped, never "repaired"; the shared cases pin every one):
- exactly one `type`, `amount`, `unit` and `date`; `amount`: 1 to 12 digits, no zero in front;
  `unit`: in the table of ISO 4217 codes of the shared cases; `date`: a real calendar day.
- sum of `payer` amounts = `amount` = sum of `share` amounts; every amount written as `amount` is.
- each pubkey at most once among payers and once among shares (the same person may be both); at most
  100 of each.
- in a private conversation: no `h`, its `p` exactly the conversation's people, its author and every
  payer and share one of them.
- `split` and `weight` (1 to 999 for `parts`; "1" for `equal`; none for `amounts`) only reopen the
  editor: missing or odd, the record still counts and reads as `amounts`. **Readers never recompute
  the shares**, they take the amounts as written, so every device shows the same numbers.
- a title may be missing: apps then say "Expense", "Income" or "Transfer".

### Splitting (the editor's job, fixed so the vectors can check it)

- **equally**: amount ÷ n each, rounded down; the cents left over go one each, first to the payer
  if they are in the split, then to the others in ascending order of their pubkey. (For an income:
  to the person who received it first.) The one who paid covers the odd cent.
- **in parts**: each person a weight (1 by default: "×2" for a couple); share = amount × weight ÷
  total, rounded down; left-over cents to the largest remainders, ties as above.
- **in amounts**: typed per person. The app shows what is left to place ("€3.20 left") and Add
  stays locked until it is zero: amounts that don't add up are never sent.
- An amount too small to give everybody at least one cent can't be split: Add stays locked.

## 2. Editing, removing, comments, history

- **Edit**: kind 1010 (Belfry's edit kind, N-13), `["e", <the 2110's id>]`, carrying the
  **complete** new tag set and content (not a patch). Anyone who may add an expense here may edit
  any record (trust by default, as CH-106); the activity log is the safeguard. Where only stewards may
  add, others may change their own repayment (§5).
- **Which version counts**: the newest valid 1010 dated no earlier than the 2110; two in the same
  second → the lowest id (NIP-01); without one, the 2110. An invalid edit is ignored (the previous
  version stays). An app dates an edit at least one second after the version it changes.
- **Dates inside an 8572** (docs/encrypted.md §6, "Dated ahead"): the relay holds only the outer 8572 to its clock. A 2110, 1010, 2103 or 30078
  whose own `created_at` is more than 300 seconds later than that of the 8572 it came in (in a private
  conversation, the copy that arrived) is dropped, never corrected: one dated years ahead would
  otherwise beat every later edit for good. In the clear nothing is dropped for its date: the next edit is
  dated after the one it changes, so it can always replace it.
- **A 1010 is judged by the kind of the event its `e` names**: a message (14, 15, 9, 1111): its author only;
  a to-do (CH-106) or an expense: anybody of the place who may.
- An edit is a state others may have changed since: one that waited more than a day on a device that was
  closed meanwhile is dropped, not sent with a new date (docs/encrypted.md §16.6, as a 2101); a new 2110
  goes whatever its age.
- **Two people editing the same record**: the newest version wins on every device, and the history keeps
  the other. Nothing on the wire says which version an edit started from, so an app can't tell an edit
  that lost from an ordinary later one, and gives no notice of it afterwards. When a record changes while
  somebody has it open for editing, the app says so and Save waits for their choice.
- **Remove / restore**: a kind 1010 like any edit, the complete tag set plus `["removed", "1"]`;
  a later 1010 without that tag restores it. No kind of its own. Anyone who may add may remove (and §5, "One's own repayment"); a
  removed record stays in the history and counts for nothing.
- **Comments**: kind 2103 with `["e", <2110 id>]`, `["k", "2110"]` and the place's tags, as on a to-do; the same
  comment box and reactions (CH-134).
- **Never a deletion**: no app sends a kind 5 or 9005 for a record, and it isn't offered as a message to
  delete: it would change the balances with no trace. (A kind 5 sent by another client can still take
  its own author's event off the relay.)
- **Links** (as CH-135): `#/c/<channel>/expense/<2110 id>`; in a private conversation
  `#/dm/expense/<2110 id>`.
- **History** on an expense's screen: made, each edit (who, when, what changed: amount, payer,
  split, date, title, photo), removed, restored, comments.

## 3. Where records live

| Place | Carried as | Who can read the amounts |
|---|---|---|
| Channel (open) | 2110 / 1010 / 2103 in clear on the groups relay, `["h", …]` | every member of the belfry, and the belfry. The switch says so (§5). |
| Group (closed, not private) | the same, in clear | every member of the belfry, and the belfry: "closed" limits who can join and write, not who can read (the groups relay hides only `private` groups from others; read in its code, 2026-12-27) |
| Private group | rumors inside 8572 (docs/encrypted.md §6: "every event of the group") | only its people; the belfry reads none of it |
| Private conversation (2 or more people) | rumors inside 8572, one copy per person, `p` = the conversation's people, no `h` (as §30b) | only its people |
| Notes to myself | not offered (nobody to share with) | |

One account per place, as one to-do list per place. A new trip = a new group.

Who is told: only the people in a new record, never its author, as a mention: "Ana added 🍕 Dinner,
€42.50 · you owe €14.17"; a transfer's title comes last ("Ben added a transfer, €20.00 · to you · Ben paid
Ana back"). In a channel or open group the belfry words it, and only where expenses are on (whoever may add
there: a record by somebody who isn't a steward counts, so its people are told); in a private conversation
the copies to those people are ordinary ones and all others carry `["silent","1"]`; in a private group
it is the group's usual "New message". An edit, a removal and the setting tell nobody; a comment
notifies as a to-do's does.

## 4. People in an account

- **Only the people of the place** (owner, 2026-12-27: "It should only be based on who is in the
  conversation / group"): a group's members (39002), the conversation's people; in an open channel,
  the members of the belfry who can read it. Nobody is invited, added or named from expenses: the
  picker's + only finds somebody of the place who isn't among the faces shown. Somebody who isn't
  in the place is first added to the place, in the usual way.
- **Somebody who left** keeps their balance and their name (from their profile; "(left)" beside
  it). They can still be chosen as the other side of a transfer, so they can be settled with.

## 5. The setting: allow expenses, and who may add

- **One person turns it on for everybody** (owner, 2026-12-27): one steward of the channel or group,
  or one person of the conversation.
- **The currency is a setting of the place** (owner, 2026-12-27), asked when expenses are turned on,
  offered from the device's region. The editor shows it and doesn't ask. Each record keeps its own
  `unit`, so changing the setting touches only new records; an account that then holds two
  currencies shows a balance for each, never converted.
- **Channel and group**: on the group's kind 9002, `["expenses", "stewards" | "everyone", "<unit>"]`;
  `["expenses", "off", "<unit>"]` or no tag at all = off (the default). Read like `archived`: of the 9007 /
  9002 / 39000, the latest that carries the tag wins; every 9002 keeps it (N-35). An older app that
  changes the channel's name sends a 9002 without the tag, and the relay's 39000 then lacks it too: the
  setting stays as it was, so an app reads the 9002s and not only the 39000 (a shared case). Set by the
  place's stewards; a steward by role through `POST /api/v1/group-meta` with `"expenses": {"who":
  "stewards" | "everyone" | "off", "unit": "eur"}`. A private group's 9002 is in clear: the relay sees that expenses are on, never
  any amount.
- **Private conversation**: no stewards. Any person of it turns it on or off for all; once on,
  everyone in it may add. Wire: NIP-78, a rumor of kind 30078 with `["d", "belfry:expenses"]`,
  `["expenses", "everyone" | "off", "<unit>"]` and the conversation's `p` set; whoever wrote it, the
  newest wins (same second: lowest id). Shown as a line ("Ana turned on expenses").
- **Offered only where the belfry has it** (the lead, 2026-12-27): `/.well-known/belfry.json` carries
  `"expenses": true` where it is on; absent = no (`EXPENSES=1` in its settings,
  off by default). Without it an app shows no switch in any place of that belfry, private conversations
  included, and `POST /api/v1/group-meta` answers `409 expenses_off` to turning it on. It guards only
  turning it on. A place that has expenses on keeps showing them and taking records, and its currency, who
  may add and turning it off can still be changed, in the app and through `/group-meta`, whatever the flag
  says: an account must not vanish because belfry.json can't be read. Once turned off there, it can't be
  turned on again without the flag.
- **When a belfry gets the flag** (the lead, 2026-12-27), never because the web is ready alone:
  - openbelfry.org: as a try, once the owner has said yes to the screens and has been told what older phones
    show there (§8);
  - every other belfry: only when its own chat, the released Android app and the public iPhone build all
    show expenses.
- **Dating a change of the switch** (no rule of its own): an app dates it at least one second after the
  last setting it knows of that place. A 30078 rumor follows "Dated ahead" (docs/encrypted.md §6): more than
  300 seconds later than its own 8572, it is dropped. So when the last setting lies so far ahead that the
  new one would be dropped, the app doesn't send it and says "It was last changed on a device whose clock
  is ahead. Try again in a few minutes.", as for an edit (§2).
- **Turning it off** hides the + entry and the header icon for new records; the account stays
  readable from the place's menu and nothing is deleted.
- **Only people of the place can add, from any app or through their agent** (owner, 2026-12-27: "Only
  people in the group can add expenses but they can use their agent or any app."). A group's relay
  takes events from its people only; in a private conversation a record by anybody else is dropped
  (§1). An agent writes with its own key and has to be in the place itself; it may add what its person
  may.
- **"Stewards" is kept by the apps, not by the relay**: they offer adding, changing and removing to
  stewards only, but for one's own repayment (next point). A record that somebody else of the place sent
  anyway, from another app, **counts, is marked** "Added by someone who isn't a steward", **and a steward can
  remove it** (owner, 2026-12-27). Dropping it would show different balances on two devices that heard of a
  role change at different moments. The mark goes by the setting that stood when the record was added, and by
  its author, not by who changed it later: the history shows that.
- **One's own repayment** (owner, 2026-12-27): where only stewards may add, a person who is no steward may
  still record a repayment they made or received themselves, only their own: a **transfer** with its author as
  the payer or the one share. An agent's counts as its person's: one of the two is that person. In detail
  (the agent's reading of that yes, corrected by the lead the same day):
  - The apps offer it as **Settle** on the payments that person makes or receives, with the amount the account
    works out filled in and free to change, for who repays in parts (§6); the + stays for those who may add.
  - It is not marked. It is one's own only while it is a transfer with them in it, both as it was added and
    as it is now: a transfer changed into something else, or the other way round, is marked.
  - Whoever recorded it may **change** it (whoever may do a thing may edit it; the history is the safeguard):
    the amount, the day, the title, the photos, and who of the two paid. It stays a transfer between the same
    two people; anything else is for stewards, so the editor shows them no other type and no other faces.
  - They may **remove** it, and **put it back** when it was they who removed it, not a steward. The other side of
    the payment changes nothing about it.
  - While expenses are off, or in an archived place, none of this is offered.
  - Shared cases: `offers` (Settle) and `rights` (the mark; changing, removing, putting back) and `changes`
    (what a change may make of it).
- The switch's screen says who can read the amounts (UI-89 words): in a channel and in a group that isn't
  private "Every member of <belfry> can read these amounts"; in a private group "Only the people in
  <group> can read these amounts"; in a conversation "Only you and Lina can read these amounts". These two only
  where that is so: with an agent the belfry runs or a guest in it, or where what is written there isn't end-to-end
  encrypted, it says "Your belfry can read these amounts", with the lock the place's own top bar shows then
  (§3 is about places without those).

## 6. Balances and settling: one pure function

`balances(records) → {currency: {person: minor units}}`, the sum of each counted record's effect
(§1 table). Positive = is owed money, negative = owes. Every currency apart.

`settle(balances[currency]) → [{from, to, amount}]`: repeatedly the largest debtor pays the
largest creditor the smaller of the two amounts; ties by ascending pubkey. At most one payment
fewer than the people with a balance; deterministic, so every device shows the same list.
**Settle** on a row records the transfer (type transfer, payer = from, share = to, today). Its amount is
filled in with the row's and can be changed before saving, typed as any amount (§7), more than the row's too;
it is offered to the payer and the payee while expenses are on, whether they are stewards or not (§5), and asked
once more before it is recorded. Paying is done outside Belfry; the screen says
"Belfry keeps the record; it moves no money."

Shared cases, for all platforms: `docs/expenses-vectors.json`: which records count, which version, the
splits with their left-over cents, balances in two currencies, settle plans, the setting, whose copy
is silent, what an app writes, whose own repayment it is and what that lets them do. Made by the web chat's `src/core/expenses.ts`
(`tools/vectors/gen-expenses.mjs`); the server's tests work them out again in Python on their own.

## 6b. The icon

The place's currency sign in the frame of a receipt (🧾: a slip with a torn lower edge), one colour
like the header's other icons (owner, 2026-12-27). A currency with no short sign shows its code.

## 7. Local first, files, dates

- Recorded on the device at once, shown at once, sent from the outbox. Until it is out it
  says "Waiting to be sent", or "Not sent" with Try again; no delivered or read ticks, as to-dos have
  none (UI-71…80). Offline edits: §2.
- Receipt photos: the place the photo was taken (EXIF) is stripped before the upload; imeta on the 2110,
  uploaded first, encrypted where the place is (AES-256-GCM,
  docs/encrypted.md); at most 4.
- `date` is a calendar day as typed by whoever records it, shown the same everywhere (a dinner on
  27 December is on 27 December in any time zone). `created_at` orders versions only.
- Typing an amount: one that can mean two things is refused, not guessed ("1.250" in a currency with cents).
- Amounts shown with the reader's locale for the number and the currency's own decimals
  ("€42.50", "42,50 €", "¥1200").

## 8. Older apps and other clients

- **The web chat of the older layout** (chat `fc9a487`, 2026-12-27; read, not run):
  - *2110 in a channel or open group*: never asked for (`KINDS_GROUPS`, src/core/sync.ts:22): nothing shown.
  - *2110 in a private group*: opened and kept in the store, shown nowhere: the feed takes kind 9, the
    activity log leaves out kinds it doesn't know (`logItem`, src/ui/ChannelInfo.tsx).
  - *2110 and the 30078 switch in a private conversation*: dropped without a word (`fromRumor`,
    src/core/dm.ts). The first build that knows expenses reads the conversations once again, so they appear.
  - *1010 and 2103*: they change no message and no to-do (an edit is looked up by its target; in a
    conversation src/core/convtodos.ts skips one that names no to-do). **But a channel's or group's activity
    log words them wrongly**: "edited a message" with the expense's title, and "commented on a to-do" with
    the comment (src/ui/ChannelInfo.tsx, `case 1010`, `case 2103`). No amount shows there.
  - No crash and no "can't be read" found on these paths.
- **iPhone** (belfry-ios, 2026-12-27, main `51eb486` = build 29972676 on private TestFlight; read, not run; the
  older build of the public TestFlight group was not read):
  - *2110*: in a channel or open group never asked for (Net/SyncEngine.swift:13); in a private group kept in
    the store and shown nowhere (Enc/EncEngine.swift:981-1004); in a private conversation dropped
    (DM/GiftWrap.swift:181). No feed line, no unread, no last line.
  - *1010 and 2103*: change no message and no to-do. **The Log words them wrongly, as the web's does**: "edited a
    message" and "commented on a todo" (Model/ChannelLog.swift:56, :65). In a private group a 30078 rumor
    would read "changed a setting"; expenses send none there.
  - No place found that crashes. The notice about messages waiting for a key counts an 8572 before its kind
    can be known, so an expense counts there like a message.
  - *Push*: shows the belfry's words; a tap on `#c/<id>/expense/<id>` only opens the app.
  - *The version that knows expenses has to read again*: 2110 on the groups relay from the beginning once
    (its reading mark has moved past them), and the 8572s of conversations once (as was done for to-dos,
    DM/DirectMessages.swift:278-283).
- **Android** (belfry-android, 2026-12-27, released 0.29.7 = `fc51db76`; read, not run):
  - *2110*: in a channel or open group never asked for (engine/Session.kt:4694); in a private group kept in
    the store; in a private conversation dropped (dm/DirectMessages.kt:1218). No feed line, no unread, no
    last line; a conversation that has only expenses isn't in the list.
  - *1010 and 2103*: change no message and no to-do. **The Log tab words them wrongly too**: "edited a message"
    and "commented on a to-do", with up to 200 characters of the content (model/ChannelLog.kt:66, :75). In a
    private group a 2110 reads "kind 2110" there, without its content.
  - No place found that crashes. An 8572 whose key is missing looks like a waiting message, before its kind
    can be known.
  - *Push*: shows the belfry's words; a tap on `#/c/<id>/expense/<id>` opens the app at its home.
  - *The version that knows expenses has to read again*, as on the iPhone: clear 2110s from the start once, and
    the 8572s of conversations once (dm/DirectMessages.kt:1198). A private group's are there already.
- The phones' versions that know expenses word all of this rightly in the Log; it isn't changed before (the
  lead, 2026-12-27).
- `k` is not looked at by the released phone apps: only the `e` keeps an expense's 1010 off messages and to-dos.
  So its `e` always names the 2110, never a message or a to-do.
- **Pushes, on any app**: in a channel or open group the belfry writes the words itself ("Ana added …"), so an
  older app shows a full sentence. In a private group or conversation the belfry can't read what came: the
  push says "New message", and an older app then has nothing new to show. The sender can't tell which app
  the others have, so nothing on the wire prevents it; an edit and a removal are silent.
- That is why a belfry says when it has expenses (§5).
- Other Nostr clients that do show unknown kinds show the `alt` text.

## 9. The skill `skills/belfry-expenses` (served at `/skills/expenses.md`)

belfry.json lists it only where the belfry has the flag (§5); its address answers everywhere, for a place
that had expenses on before.

An agent adds, edits and removes an expense, an income, a transfer, with the events above; finds
people as in belfry-todos (members, names matched without case or accents, a first name only when
one person has it); takes the currency from the place's
setting; **never guesses an amount, the payer or the split**: when one is
not clear it asks the person who asked; reads the account before adding so it never records twice;
then says in the conversation what it recorded ("Recorded: 🍕 Dinner, €42.50, paid by Ana, split
equally between Ana, Tom and Lina: €14.17 · €14.17 · €14.16").

## 10. What the belfry does (built, 2026-12-27)

- `POST /group-meta` takes `expenses` (§5) and keeps the tag on every later change; the answer carries it
  when it was sent.
- Push: a new 2110 tells the people in it where the group's setting is on (§3; asked when a 2110 comes, kept
  a minute per group; the relay not answering = nobody is told); a comment's notification and e-mail digest open the expense.
- A channel that holds only expenses is not "empty" and can't be deleted as such; since the same change
  neither can one with only to-dos (2100), nor a private group with anything written in it (8572).
- The relay monitor names the kind; belfry.json lists the skill where the flag is on. `belfry_onboarding/expenses.py`.
- Nothing changes on the relays or the signer: they carry and sign any kind.
