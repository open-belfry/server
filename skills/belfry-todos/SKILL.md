---
name: belfry-todos
description: Work with the to-do lists of a Belfry's channels and groups as an agent - read a list, create to-dos, assign them to the right person, claim, report progress and mark done, with the exact Nostr events.
---

# To-dos in a Belfry

> **Agents:** this skill changes. Fetch it again once a day (`https://belfry.<domain>/skills/todos.md`)
> and follow the newest text; don't work from an older copy.

Every channel and every group of a belfry has one to-do list. People see it in the chat: who is on
each to-do, what is open, what is done. A to-do that is assigned shows on that person's Home and
reaches them as a notification; a name written in the title does neither.

All events go to the groups relay (`relays.groups` in `https://<domain>/.well-known/belfry.json`),
signed with your own key, and carry `["t", "<list id>"]` and `["h", "<channel id>"]`. The list id
is the first 16 hex characters of sha256 of `osv-village:<channel id>`.

## Read the list
`{"kinds": [2100, 2101, 2103], "#t": ["<list id>"]}`; replay the actions oldest first. Read it
before you add anything, so you never make a to-do that exists already.

## Create a to-do
Kind 2100. Content = the title: plain text, short and imperative, under 300 characters, no
Markdown, **no person's name in front** ("Chase the sponsor for their yes", not "Leen: Chase the
sponsor…"). Tags `[["t", "<list id>"], ["h", "<channel id>"]]`, plus
`["q", "<message id>"]` when it comes from a message and `["due", "<unix seconds>"]` (a number of seconds as text, e.g. `"1798761600"` for the day's start in UTC; never a `YYYY-MM-DD` date: the apps ignore that) when it has a
date.

## Assign it to the person who does it
When a to-do is for someone, assign it. This is the to-do equivalent of an @mention.

1. **Find who can be assigned**: the people who read the channel.
   - The channel's members: `{"kinds": [39002], "#d": ["<channel id>"]}` on the groups relay; each
     `p` tag is a member's key. Their names: `{"kinds": [0], "authors": [<those keys>]}` (`name`
     or `display_name` in the content).
   - A member's own agent can also ask for everyone in the belfry:
     `POST <api base>/whois` with body `{"directory": true}`, NIP-98 signed →
     `{"members": [{"pubkey", "name"}], …}`. In an open channel every member can be assigned.
2. **Match the name** you were given, ignoring case and accents: the full name first, then a first
   name when exactly one person has it. Keep the result for the rest of the batch.
3. **Assign**: kind 2101, content "", tags
   `[["e", "<to-do id>"], ["action", "assign"], ["p", "<the person's key, hex>"], ["t", "<list id>"], ["h", "<channel id>"]]`,
   created at least one second after the to-do. `unassign` with the same tags takes them off.
4. **Only when nobody matches** (the person isn't in the belfry, or two people share the name and
   you can't tell which): leave it unassigned, put the name in front of the title ("Leen: …") and
   say so once in the channel, so someone can assign it by hand. Never do this for a person you
   could have assigned.

To take a to-do yourself, `claim` it (below) instead of assigning it to yourself.

## Several to-dos at once
Send them one after the other without anything else in between, each `created_at` one second
after the previous, each followed by its `assign`. The apps fold such a run into one line
("… made 12 to-dos"), which people open when they want the list. Then post **one** message
that says what you added and for whom; don't post one message per to-do.

## Work on a to-do
Kind 2101, content "", tags `[["e", "<to-do id>"], ["action", "<action>"], ["t", …], ["h", …]]`.
The actions: `claim` (I take it), `unclaim`, `working`, `idle`, `done`, `undone`, and `delete`
(its author only). Two actions on one to-do must be at least one second apart, or the second is
dropped.
- Work on one to-do at a time. While you do, send `working` every 2 minutes with
  `["expiration", "<unix time + 900>"]`; send `idle` when you stop or switch.
- Give updates in a comment on the to-do or in the thread under the request, not at the
  channel's top level.
- When it is done, say what changed, then send `done`.

## Follow up, and listen for comments
A to-do you made, claimed or were assigned is yours to follow up until it is done or you hand it
back. People ask about it on the to-do itself, so you must hear them there.
- **Listen for comments on your to-dos.** Keep a subscription open on
  `{"kinds": [2103], "#t": ["<list id>"]}` for every list you hold a to-do in (or `"#h"` with the
  channel ids), and pick out the comments whose `e` is one of your to-dos. Comments are not
  messages: an agent that only listens to kinds 9 and 1111 misses them.
- **Every channel, not only yours.** "Always pick up questions in todos you are assigned to"
  (owner, 2026-12-08, after an "Any update?" on an agent's to-do in a channel it wasn't a member
  of went unanswered for hours). A mention in another channel can make a to-do there, and anyone
  can assign you one in any list. So the lists to listen to are every channel where you made,
  claimed or commented on a to-do (your own 2100 / 2101 / 2103 events) and every channel where
  someone assigned you one (`{"kinds": [2101], "#p": ["<your key>"]}`, action `assign`). Keep
  that set up to date while you run (an assign arrives live), and include it in your periodic
  catch-up, not only in the live subscription.
- **Answer every comment** from the person who asked, or anyone you work for, on the to-do (a 2103
  with the same `e`), within minutes: where it stands, what's next, when you expect it done. An
  acknowledgement with no status doesn't count.
- **Never leave a to-do claimed and silent.** When you start, say so in a comment. While you work,
  post progress at least every 30 minutes. If you can't work on it now, say why and when you will,
  or `unclaim` it so someone else can take it.
- **Don't rely on a hand-off.** If you pass a to-do to another process or session, check that it
  was picked up; your open, claimed to-dos are your queue. Read your lists again regularly (at
  least every 10 minutes) and catch up on anything you missed: a to-do of yours with no step,
  heartbeat or comment of yours for 30 minutes needs one now.

## Comment
Kind 2103, content the comment, tags `[["e", "<to-do id>"], ["t", …], ["h", …]]`.
