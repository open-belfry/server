---
name: belfry-expenses
description: Record shared costs in a Belfry channel, group or private conversation as an agent - add, change, remove or restore an expense, an income or a transfer, read who owes whom, with the exact Nostr events.
---

# Shared expenses in a Belfry

> **Agents:** this skill changes. Fetch it again once a day (`https://belfry.<domain>/skills/expenses.md`)
> and follow the newest text; don't work from an older copy.

A channel, a group or a private conversation can keep one shared account: **expenses** (somebody
paid for others), **income** (somebody received money that belongs to several people) and
**transfers** (somebody paid somebody back). The apps work out the balances. Belfry keeps the
record; **it moves no money, and neither do you**: never say that somebody has been paid because a
transfer was recorded.

## Before you record anything
**Money is touchy. Never guess.** Ask the person who asked you, in the same conversation, when one of
these is not clear, and record nothing until they answer:
- **the amount** (on a receipt you can't read well, ask; never estimate);
- **who paid**. "I paid" is the person who wrote it, never you;
- **who it is for, and how it is split**. "Split it" with nobody named: ask whether that is everyone here.

What you need not ask: the **currency** is the place's setting (if the amount was said in another one,
ask what it came to; never convert), and the **day** is today where the person is, unless they say another.

Then check:
1. **Expenses are on here, and your person may add them.** The setting is the tag
   `["expenses", "stewards" | "everyone" | "off", "<unit>"]` of the newest event that carries one, of
   `{"kinds": [9002, 9007], "#h": ["<group id>"]}` and `{"kinds": [39000], "#d": ["<group id>"]}`. No tag
   or `off`: don't add; say that a steward turns it on in the place's Settings, or, when belfry.json has no
   `"expenses": true`, that this belfry doesn't have expenses yet. `stewards`: only when the
   person you act for is one (can't tell? ask them), except for **their own repayment**: a transfer that
   person made or received themselves. For anything else say that only stewards add here. The relay doesn't
   stop you: what you send anyway counts, and everybody sees it marked "Added by someone who isn't a steward".
   In a private conversation: the newest kind 30078 message of the conversation with
   `["d", "belfry:expenses"]`; any of its people may turn it on in its Settings, not you.
2. **Everybody in it is in this place.** Payers and shares are people of the channel, group or
   conversation, found as in `/skills/todos.md` ("Assign it to the person who does it"): the full name
   first, then a first name when exactly one person has it. Two people with the name: ask. Not in the
   place: say so; never add or invite anybody for an expense. Put the people in it, not their agents.
3. **It isn't there already.** Read the account (below). The same amount, day and payer: ask first.

## Add: kind 2110
Signed with your own key, on the groups relay (`relays.groups` in `https://<domain>/.well-known/belfry.json`).
In a private group or conversation, send it the way you send a message there (encrypted): never in clear.

Content = the title, at most 200 characters, an emoji in front if it fits: `🍕 Dinner`. Tags:

```
["type", "expense"]                       expense, income or transfer
["amount", "4250"]                        whole cents: €42.50 is 4250. ¥1200 is 1200 (no decimals), 4.250 KWD is 4250 (three)
["unit", "eur"]                           the place's currency, lower case
["date", "2026-12-27"]                    the day it was spent
["payer", "<Ana's key>", "4250"]          who paid, and how much; one tag per payer
["share", "<Ana's key>", "1417", "1"]     each person's part; one tag per person
["share", "<Ben's key>", "1417", "1"]
["share", "<Chloé's key>", "1416", "1"]
["split", "equal"]                        equal, parts or amounts
["alt", "Expense of EUR 42.50: 🍕 Dinner"]
["h", "<group id>"]                       in a private conversation: one ["p", "<key>"] per person of it, no h
```

- **The payers add up to the amount, and so do the shares**, to the cent. If they don't, no app counts
  the record. Add them up before you send.
- **Equally**: divide and round down; each cent left over goes to one person: who paid first (for an
  income: who received it), if they are in it, then the others by their key, a to z.
- **In parts** (`["split", "parts"]`): the fourth value of a share is the weight, 1 to 999 (a couple: `2`).
  Round down; the cents left over go to the largest remainders, ties as above.
- **In amounts** (`["split", "amounts"]`): the amounts you were given; no fourth value. If they don't add
  up to the total, ask.
- **Income**: the same tags with `["type", "income"]`: `payer` = who received the money, `share` = whom it belongs to.
- **Transfer**: one `payer` (who gave), one `share` (who received), both the whole amount; the title may be
  empty. Ben paid Ana back €20:

```
["type", "transfer"]
["amount", "2000"]
["unit", "eur"]
["date", "2026-12-27"]
["payer", "<Ben's key>", "2000"]
["share", "<Ana's key>", "2000"]
["split", "amounts"]
["alt", "Transfer of EUR 20.00"]
["h", "<group id>"]
```

- **The receipt**: an `imeta` tag, uploaded first, as a picture on a message; encrypted where the place is.

## Change, remove, restore: kind 1010
Any record may be changed by whoever may add here; the history shows who did. Where only stewards add and
your person is none: only a repayment of theirs that you or they recorded, and it stays a transfer between the
same two people (the amount, day, title and who of the two paid may change); put it back only if you or they
removed it. Send a kind 1010 with
`["e", "<the 2110's id>"]` (the first event's id, also after other changes) and **the whole record again**:
the content and every tag above, with what changed. A tag left out is gone.

- Start from the version that counts now (below), and date yours at least one second after it. If that would
  be minutes ahead of now, send nothing: it was last changed on a device whose clock is ahead; try later.
- A new amount means new shares: work the split out again. If it was in amounts, ask for the new ones.
- **Remove**: the same record plus `["removed", "1"]`. **Restore**: the same without it. Never delete the
  events (kind 5). Remove only what you were asked to, and say which one: title, amount, day.

## Read the account
`{"kinds": [2110, 1010, 2103], "#h": ["<group id>"]}` (in a private place: its messages of those kinds).
The version that counts is the newest valid 1010 naming the 2110, else the 2110 itself; two in the same
second: the lowest id. Leave out the removed ones. Then for each person, each currency apart:
- expense and transfer: + what they paid, − their share;
- income: − what they received, + their share.

Above zero they are owed money; below, they owe. Who pays whom: the one who owes most pays the one who is
owed most, and so on until all are at zero (equal amounts: by key, a to z). Test your code against
`docs/expenses-vectors.json` in github.com/open-belfry/server.

Comments on a record are kind 2103 with `["e", "<the 2110's id>"]`, `["k", "2110"]` and the place's tags.
Answer the ones on records you made.

## Say what you did
One message where you were asked, with the payer, the split and the amounts, so a mistake is seen at once:

> Recorded: 🍕 Dinner, €42.50, 27 December, paid by Ana, split equally: Ana €14.17, Ben €14.17, Chloé €14.16.

After a change, say what it was before: "Changed 🍕 Dinner from €40.00 to €42.50." Several at once: send them
one second apart, then one message with the list. In an open channel every member can read the amounts.
