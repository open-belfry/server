# Expenses: shared costs, who paid what, who owes whom (DRAFT, 2026-12-27)

**State: draft for the owner. Nothing here is built, and the new kinds below are a proposal to be
decided with him (N-00) before anything is designed in.** Rules: docs/requirements/expenses.md
(EXP). Written by `belfry-expenses` on the owner's request of 2026-12-27.

What it is: next to to-dos, any channel, group or private conversation can keep a shared account
of money: **expenses** (someone paid for others), **income** (someone received money that belongs
to several people) and **transfers** (someone paid someone back). Each device works out the
balances and the fewest payments that settle them. **Belfry moves no money**: it keeps the record
and says so on the screen.

## 0. Standards first: what exists

| Looked at | What it is | Fit |
|---|---|---|
| NIPs and the registry of kinds (github.com/nostr-protocol/registry-of-kinds, checked 2026-12-27) | No NIP and no registered kind for shared expenses or bill splitting. 2100–2119 are unregistered (Belfry's to-dos already sit at 2100–2103, also unregistered). | nothing to reuse as a whole |
| Hobby projects on Nostr (Splitsats, Zaplit, splostr, Splitr) | Each picks its own kinds, unpublished. Splitsats uses 9000 / 9001 for expenses: those are NIP-29's put-user / remove-user, which Belfry's relay acts on. | must NOT be copied |
| NIP-99 `price` tag `["price", "<number>", "<ISO 4217>"]` | amount as a decimal string + ISO currency | the currency code yes; a decimal amount no (we keep whole minor units, so another tag name avoids misreading) |
| NIP-31 `alt` tag | a plain-text summary for clients that don't know a kind | yes: every record carries one |
| NIP-92 `imeta` + Blossom | files | yes, for the receipt photo, as on a to-do (CH-101) |
| NIP-01 replaceable rule (newest `created_at`, same second → lowest id) | which version wins | yes, for edits |
| Splitwise's API (the most used format for shared expenses) | each expense lists per person a `paid_share` and an `owed_share`; both sum to the cost | yes: our two lists below are exactly that, in minor units instead of decimal strings |
| ISO 4217 | currency codes and their number of decimals (EUR 2, JPY 0, KWD 3) | yes |

**Recommendation (to decide with the owner):** two new Belfry kinds next to the to-dos, built
from the standard parts above, carried exactly where to-dos are carried (in clear in a channel,
inside an 8572 in a private group or conversation), with Belfry's existing edit kind 1010 for
edits and the to-do comment kind 2103 for comments.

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
  ["amount", "<minor units>", "<ISO 4217 code>"]       e.g. ["amount", "4250", "EUR"] = €42.50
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

"Settle" in the app records a transfer (§6). Nothing else is special about it.

**Valid record** (anything else is dropped, never "repaired"; vectors pin every case):
- `amount`: digits only, 1 to 12 of them, > 0; the code is 3 capital letters in the ISO 4217
  table of the vectors. Several currencies in one place are fine: one balance per currency, no
  conversion.
- sum of `payer` amounts = `amount` = sum of `share` amounts; every amount digits only, > 0.
- each pubkey at most once among payers and once among shares (the same person may be both).
- payers and shares: at most 100 people each.
- `date`: a real calendar day.
- `weight`: digits 1–6 for `parts`; "1" for `equal`; "" for `amounts`. Only the editor uses it:
  **readers never recompute the shares**, they take the amounts as written, so every device shows
  the same numbers whatever its rounding.
- in a private conversation, every pubkey is a person of the conversation (or a stand-in, §4).

### Splitting (the editor's job, fixed so the vectors can check it)

- **equally**: amount ÷ n each, rounded down; the cents left over go one each, first to the payer
  if they are in the split, then to the others in ascending order of their pubkey. (For an income:
  to the person who received it first.) Rule chosen: the one who paid covers the odd cent.
- **in parts**: each person a weight (1 by default: "×2" for a couple); share = amount × weight ÷
  total, rounded down; left-over cents to the largest remainders, ties as above.
- **in amounts**: typed per person. The app shows what is left to place ("€3.20 left") and Add
  stays locked until it is zero: amounts that don't add up are never sent.

## 2. Editing, removing, comments, history

- **Edit**: kind 1010 (Belfry's edit kind, N-13), `["e", <the 2110's id>]`, carrying the
  **complete** new tag set and content (not a patch). Anyone who may add an expense here may edit
  any record (trust by default, as CH-106); the activity log is the safeguard.
- **Which version counts**: the newest `created_at` among the 2110 and its valid 1010s; the same
  second → the lowest id (NIP-01). An invalid edit is ignored (the previous version stays).
- **Two people editing offline**: the newest wins on every device. The one whose edit lost sees
  it in the log as "replaced by Ana's edit" and, on their device, the notice of MSG rules ("Changed
  by somebody since your edit": send yours again or leave it).
- **Remove / restore**: kind 2111, `["e", <2110 id>]`, `["action", "remove" | "restore"]`, the
  place's tags. Anyone who may add may remove; a removed record stays in the log and can be
  restored (newest action wins, ties lowest id). Removed records count for nothing.
- **Comments**: kind 2103 with `["e", <2110 id>]` and the place's tags, as on a to-do; the same
  comment box and reactions (CH-134).
- **History** on an expense's screen: made, each edit (who, when, what changed: amount, payer,
  split, date, title, photo), removed, restored, comments.

## 3. Where records live

| Place | Carried as | Who can read the amounts |
|---|---|---|
| Channel (open) | 2110 / 1010 / 2111 / 2103 in clear on the groups relay, `["h", …]` | every member of the belfry, and the belfry. The switch says so (§5). |
| Group (closed, not private) | the same, in clear | the belfry and whoever the relay lets read the group |
| Private group | rumors inside 8572 (docs/encrypted.md §6: "every event of the group") | only its people; the belfry reads none of it |
| Private conversation (2 or more people) | rumors inside 8572, one copy per person, `p` = the conversation's people, no `h` (as §30b) | only its people |
| Notes to myself | not offered (nobody to share with) | |

One account per place, as one to-do list per place. A new trip = a new group.

Push: the 2110 itself is a normal copy (people in it are told "Ana added 🍕 Dinner · you owe
€14.17"); 1010, 2111 and 2103 are `["silent","1"]` like the to-do actions, except a comment, which
notifies like a to-do comment.

## 4. People in an account

- Payers and shares are chosen among the people of the place: a group's members (39002), the
  conversation's people. In a channel, any member of the belfry.
- **Somebody who left** keeps their balance and their name (from their profile; "(left)" beside
  it). They can still be chosen as the other side of a transfer, so they can be settled with.
- **Somebody without an account** (open question to the owner): the recommendation is a
  **stand-in**, a name that lives only in this account: `["person", <random 32-byte hex>, "<name>"]`
  on the record that first uses it, after which that hex is used in `payer` / `share` like a key.
  A stand-in can later be linked to a real person ("This is Lina": kind 2111 `["action","link"]`,
  `["person", <stand-in>, <pubkey>]`), after which their records count for that person. No
  account is made, nobody is added to the conversation, nothing changes who can read it. (The
  meeting's "Add someone" makes an account and adds them to the meeting's chat: right for a
  meeting, wrong for a private conversation.)

## 5. The setting: allow expenses, and who may add

- **Channel and group**: on the group's kind 9002, `["expenses", "stewards" | "everyone"]`;
  `["expenses", "off"]` or no tag at all = off (the default). Read like `archived`: of the 9007 /
  9002 / 39000, the latest that carries the tag wins; every 9002 keeps it (N-35). Set by the
  place's stewards. A private group's 9002 is in clear: the relay sees that expenses are on, never
  any amount.
- **Private conversation**: there are no stewards. Proposal: any person of the conversation turns
  it on or off; once on, everyone in it may add. Wire: a rumor kind 2112 `["expenses", "everyone"
  | "off"]` with the conversation's `p` set, newest wins, shown as a line ("Ana turned on
  expenses").
- **Turning it off** hides the + entry and the header icon for new records; the account stays
  readable from the conversation's menu and nothing is deleted.
- **The relay doesn't enforce who may add.** Proposal: apps hide the ways to add for whoever may
  not, and a record by somebody who may not, at the time it is shown, still counts (so every
  device shows the same totals) with a small mark "Added by someone who can't add expenses here",
  and a steward can remove it (logged). Judging and dropping instead would let two devices that
  know a role change at different moments show different balances.
- The switch's screen says who can read the amounts (UI-89 words): in an open channel "Every
  member of <belfry> can read these amounts"; in a group "The people of this group and your belfry
  can read these amounts"; private: "Only the people here can read these amounts".

## 6. Balances and settling: one pure function

`balances(records) → {currency: {person: minor units}}`, the sum of each counted record's effect
(§1 table). Positive = is owed money, negative = owes. Every currency apart.

`settle(balances[currency]) → [{from, to, amount}]`: repeatedly the largest debtor pays the
largest creditor the smaller of the two amounts; ties by ascending pubkey. At most one payment
fewer than the people with a balance; deterministic, so every device shows the same list.
**Settle** on a row records the transfer (type transfer, payer = from, share = to, amount, today),
which the payer or the payee may send. Paying is done outside Belfry; the screen says
"Belfry keeps the record; it moves no money."

Shared cases (to write in step 5, all platforms): `vectors/expenses.json`: valid / dropped
records, the three split rules with their left-over cents, edits and same-second ties, remove /
restore, stand-ins and links, balances in two currencies, settle plans.

## 7. Local first, files, dates

- Recorded on the device at once, shown at once, sent from the outbox; ticks as for messages
  (UI-71…80). Offline edits: §2.
- Receipt photos: imeta on the 2110, uploaded first, encrypted where the place is (AES-256-GCM,
  docs/encrypted.md); at most 4.
- `date` is a calendar day as typed by whoever records it, shown the same everywhere (a dinner on
  27 December is on 27 December in any time zone). `created_at` orders versions only.
- Amounts shown with the reader's locale for the number and the currency's own decimals
  ("€42.50", "42,50 €", "¥1200").

## 8. Older apps and other clients

- Belfry apps that don't know 2110: in a channel they don't ask for it and show nothing; inside an
  8572 they drop the unknown rumor quietly (as checked for personal to-dos, §30). People on an
  older app see no expenses; nothing breaks.
- Other Nostr clients that do show unknown kinds show the `alt` text.

## 9. The skill `skills/belfry-expenses` (written in step 5)

An agent adds, edits and removes an expense, an income, a transfer, with the events above; finds
people as in belfry-todos (members, names matched without case or accents, a first name only when
one person has it); **never guesses an amount, a currency, the payer or the split**: when one is
not clear it asks the person who asked; reads the account before adding so it never records twice;
then says in the conversation what it recorded ("Recorded: 🍕 Dinner, €42.50, paid by Ana, split
equally between Ana, Tom and Lina: €14.17 · €14.17 · €14.16").
