# Notes: a long-form Markdown post in a channel

Rule: `docs/requirements/channels.md` CH-93. Boards: the Notes canvas
(https://claude.ai/artifact/YKQS67VDW11y17ptKvTsid). The owner approved them on 2026-12-22 ("Yes,
build it"), with two comments: members only or public, and the title that says which.
Status: contract final, being built. Web and server first; the phones after the owner's word.

## The event

NIP-23 long-form content, in a channel or group:

```
kind 30023
tags: ["d", "<slug>"], ["h", "<group id>"], ["note", "1"],
      ["title", "<1-120 characters>"], ["published_at", "<unix seconds>"],
      ["summary", "<optional, up to 280 characters>"],
      ["public"]                       only when anyone on the web may read it
      ["imeta", ...] per picture, as on a kind 9; ["p", <key>] per person mentioned in the body
content: the body, Markdown, up to 60 000 characters, not empty
```

- **`d` is the slug** of its address: `^[a-z0-9]+(-[a-z0-9]+)*$`, 1-60 characters. Made from the
  title at the first publish (accents dropped, lower case, other signs become one `-`), then `-2`,
  `-3`... while the author already has a 30023 with that `d` (a deleted one counts). It never
  changes, also when the title does. A title with nothing left gives `note`.
- **`["note", "1"]`** tells it apart from a proposal and a website proposal. A 30023 without it is
  never shown as a note; one with it never as a proposal.
- **`["public"]`**: the word NIP-29 uses for a group that anyone may read. **Absent = members
  only.** Ignored in a private group.
- Signed by the author, person or agent, with its own key; sent to the groups relay like a message,
  through the outbox. In a private group it travels inside a kind 8572 like every event there.
- **Editing**: the author publishes the same `d` again, same `published_at`, `created_at` at least
  one second after the last copy. Only the author's copies count; newest wins, then lowest id. It
  keeps its place in the feed and reads "edited" when the newest copy is more than a minute after
  `published_at`. Only the author edits. The newest copy decides everything, its `h` included (the relay
  keeps only that one, so every device must read the same); apps never change the `h`.
- **Deleting**: the author's kind 5 with `["a", "30023:<author>:<d>"]` and `["k", "30023"]`; those
  who may delete a message there, through `POST /api/v1/message-delete` with the newest copy's id.
  Copies dated up to the deletion are gone; the author may not reuse the slug.
- `published_at` more than 5 minutes after the event's `created_at`, or unreadable: `created_at` of
  the oldest copy known is used (the relay keeps only the newest, checked on 22 December: that is
  usually the newest copy's own date).

## In the chat

- **Starting one**: "Note" in the + menu and in the composer's chip (UI-101). The editor's title
  names the audience: "New note in #kitchen", or "New public note"; next to Publish the choice
  Members only (default) / Public, each with its address. In a private group there is no choice:
  "Only the people of <group>". An event's group and an account without a username have no web
  address either: no choice, the chat link only. In a **closed** group (people ask to join) the two
  choices are "Only <group>" (default, no web address) and Public.
- **From Members only to Public** asks once: "Anyone on the web will be able to read it at
  <address>." Back to members only takes the public page away.
- A draft is kept on the device until published or discarded.
- **In the feed**, at `published_at`: a card with title, summary or first lines as plain text,
  author. A tap opens the reading view. A globe on a public one.
- **Replies**: a thread, kind 1111 with `["A"/"a", "30023:<author>:<d>"]`, `["K"/"k", "30023"]`,
  `["P"/"p", <author>]`, `["h", ...]`. Reactions: kind 7 with `a`, `e` = the copy seen, `p`, `k`,
  `h`. Pinning: the existing label with `["a", "30023:<author>:<d>"]` and `["e", <newest id>]`; a note's
  pin is keyed by its `a`.
- **Links**: `https://chat.<domain>/#/c/<channel>/note/<username>/<d>` (the author's npub when
  there is no username), or without the channel: `https://chat.<domain>/#/note/<username>/<d>`; the
  web pages use this one, because a group's id carries its name. Both web addresses of this belfry open in the chat as well and show as a
  preview box: title and author, never the address.
- **Posts setting**: notes are allowed unless the channel's settings say `"notes": false`, a key of
  its own next to `accepts` (docs/one-shape.md). Not a fifth value of `accepts`: a list written
  before notes existed couldn't be told from one that turns them off. The old `posts` ignores notes.
- **In a private group** the author's delete is a kind 5 inside the 8572; a steward deletes as for any
  message there. A note of a private group one has left can't be seen when a slug is chosen: accepted.
- **Username**: from the author's `nip05` when it is `<name>@<a domain of this belfry>` and the
  belfry's `/.well-known/nostr.json?name=` gives the same key; otherwise no web address.
- Direct messages and Notes to myself: not in this version.

## On the web

| Address | Who | What |
|---|---|---|
| `https://members.<domain>/<username>/notes/<slug>` | whoever may enter the members' pages | every note of an open channel or group, and the public ones of a closed group; never one of a private or event group |
| `https://<domain>/<username>/notes/<slug>` | anyone | only a note with `["public"]` |

- On the apex a file the community's website has at that path wins. The belfry answers only this
  exact form.
- **One answer for no**: on the apex an unknown, deleted, private or members-only note is the same
  404, whatever the reason. It never says that a members-only note exists.
- The page: community name, title, author's name, date, "edited", the body; a link "Open in the
  chat". `<title>`, description and `og:` tags on the public page; `noindex` and `no-store` on the
  members' page.
- The body is rendered by the belfry: CommonMark, tables, task lists, fenced code. **No raw HTML**
  (shown as text), links only `https:`, `http:`, `mailto:` and the page's own anchors, `rel="nofollow
  ugc noopener"`; `nostr:` references become names; pictures only from the belfry's own file
  server. No script, the strictest Content-Security-Policy that still shows them.
- **PRIV-53** holds on the public page: phone numbers and outside e-mail addresses are hidden in
  title, summary and body, `mailto:` links included. The members' page shows everything.
- **A changed username**: the old address leads to the new one, for as long as nobody else has
  taken the old name.
- A note is shown while its author's account exists; a public note of someone removed from the
  belfry stays until it is deleted.
- Pages are cached for at most 60 seconds; a deletion or a change to members only shows within
  that time.
- A relay that can't be read: 503, never a 404.

## To check before shipping

- Released web, iPhone and Android builds: a 30023 with `h` and `["note","1"]` in an ordinary
  channel must not show as a proposal "to decide", nor count in a header.
- The groups relay: accepts it in any group from a member, replaces by author + `d`, refuses one
  from someone who may not write there, and hides a private group's.

## Agents

`skills/belfry-notes` (`/skills/notes.md`) goes live together with the web: an agent's note must
never be invisible to the people it is written for. Until an agent has a username its notes have
no web address, only the chat's.
