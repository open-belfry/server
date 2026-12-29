# Expenses (EXP)

Shared costs in any channel, group or private conversation: expenses, income, transfers, splits,
balances, who pays whom. Contract: docs/expenses.md. The owner gave the go to build on 2026-12-27 ("Go
ahead and implement."); rules marked "(to confirm)" are the agent's own reading, his to change.

The owner's request (2026-12-27): "a new type like todo but "expenses" to provide the equivalent
of a tricount feature to help any group share expenses and keep track of how much each has
contributed and owe to each other."

## What it is
- **EXP-1** [all] Expenses are a type next to to-dos and behave like them: an icon with a count in
  the place's top bar, a row in its menu, their own screen, a preview of each record in the feed.
  Not the layout of the app that inspired it. "It should behave pretty much like the todos app …
  Don't use the exact same layout." (owner, 2026-12-27) → docs/expenses.md, canvas expenses/*
- **EXP-2** [all] They work in a channel, a group and a private conversation. "Should work in a
  private conversion or group conversation or any channel." (owner, 2026-12-27) One account per
  place: "a new trip is a new group." (owner, 2026-12-27) Not in Notes to myself. → §3
- **EXP-5** [apps] The icon is the place's currency sign in the frame of a receipt. "Use the currency
  as icon is ok but maybe in a receipt 🧾 type of frame." (owner, 2026-12-27) → §6b
- **EXP-3** [all] Three kinds of record, the same record with another type: expense, income,
  transfer. "Add ability to record expense income or transfer." (owner, 2026-12-27) → §1
- **EXP-4** [all] Belfry moves no money, and the screens say so where settling is offered.
  (lead, 2026-12-27) → §6

## Money
- **EXP-10** [all] Amounts are whole numbers in the currency's smallest unit, never decimals on
  the wire; the currency is its ISO 4217 code. (lead, 2026-12-27) → §1
- **EXP-11** [all] The currency is a setting of the place, not a question in each record: "Currency
  should be a setting." (owner, 2026-12-27) A record keeps the currency it was made in; if the
  setting changes, a balance per currency, never converted by Belfry. → §5, §6
- **EXP-12** [all] A split is equally, in parts or in amounts. "Add the option to split equally
  between selected participants or in parts or amounts." (owner, 2026-12-27) Left-over cents go by
  one fixed rule (the payer first, then by key order); readers never recompute shares. → §1
- **EXP-13** [apps] Amounts that don't add up can't be sent: the editor shows what is left to
  place and Add stays locked. → §1
- **EXP-14** [all] Balances and the payments that settle them come from one pure function, the
  same on every platform, checked by shared vectors (vectors/expenses.json). "Settle" records a
  transfer. → §6

## People
- **EXP-20** [apps] Payers and participants are picked with the meeting's way: faces to tap, the
  picked ones ticked, a + for anyone else. The same component, never a copy (UI-79, UI-84). "Make
  use of the avatars and the same way to select participants than for meetings." (owner,
  2026-12-27) → web: src/ui/Meeting.tsx PeoplePicker, to be shared
- **EXP-21** [all] Somebody who left keeps their balance and their name, and can still be settled
  with. → §4
- **EXP-22** [all] Only people of the place can be in an expense; nobody is invited or added from
  expenses. "Don't invite from the expenses app. It should only be based on who is in the
  conversation / group" (owner, 2026-12-27). So no names without an account. → §4

## Who may
- **EXP-30** [all] Expenses are off by default; a place's settings turn them on, then ask who may
  add: stewards (default) or everyone. "If toggle on, then as a setting ask who can post an
  expense (default stewards but could also be everyone)." (owner, 2026-12-27) → §5
- **EXP-31** [all] One person turns it on for all: "only one admin of the group or one of the
  conversation participants need to turn it on for all." (owner, 2026-12-27) In a private
  conversation everyone in it may then add. → §5
- **EXP-32** [all] Whoever may add may edit and remove any record; every change is in its history,
  and a removed record can be restored. Trust by default, as CH-106. (in the contract he gave the go for) → §2
- **EXP-33** [all] Only people of the place can add, from any app or through their agent: "Only people in
  the group can add expenses but they can use their agent or any app." (owner, 2026-12-27) A record by
  anybody else is dropped. → §5
- **EXP-35** [apps] Where only stewards may add, a record another person of the place sent from another
  app still counts, marked, so every device shows the same totals; a steward can remove it. (owner,
  2026-12-27: "Yes to expenses", said to this rule) → §5
- **EXP-37** [all] Where only stewards may add, a person who is no steward may still record a repayment
  they made or received themselves, only their own (owner, 2026-12-27: "Yes to expenses", said to this
  rule). It isn't marked. They may change and remove it, as long as it stays a transfer between the same two
  people; Settle fills in the amount and lets it be changed, for who repays in parts. (the lead, 2026-12-27) → §5
- **EXP-36** [all] An app offers to turn expenses on only at a belfry whose belfry.json says
  `"expenses": true`; a place that has them on keeps them whatever it says. (the lead, 2026-12-27) → §5
- **EXP-34** [apps] The switch says who can read the amounts, in UI-89's words: every member of the
  belfry in a channel and in any group that isn't private, a closed one included. → §5

## Privacy and the rest
- **EXP-40** [all] In a private group or conversation every record, edit, removal, comment and
  receipt photo is end-to-end encrypted like its messages; the belfry reads none of it. → §3
- **EXP-41** [apps] Local first: recorded on the device, shown at once, sent from the outbox; it says
  when it is waiting to be sent or not sent, and has no delivered or read ticks, like a to-do
  (UI-71…80). → §7
- **EXP-42** [all] The date of an expense is a calendar day, the same in every time zone. → §7
- **EXP-43** [all] Older apps show no expense in the feed, change no message or to-do, and don't break. What
  they do show (two wrongly worded lines in a channel's activity log, and in private places a push "New
  message" with nothing new behind it) is listed in the contract. Other Nostr clients show the `alt`
  text. → §8
- **EXP-50** [all] An agent adds, edits and removes records with skills/belfry-expenses; it never
  guesses an amount, the payer or the split, asks when one is not clear, and says what
  it recorded. "Make sure there is a skill to make it easy for an agent to add or edit or remove
  expenses income transfer." (owner, 2026-12-27) → §9
- **EXP-51** [apps] The people an expense offers, as payer or to share it, are people only, never agents.
  ("Only show people not agent when assigning an expense in the interface.", owner to the web agent, 2026-12-29)
