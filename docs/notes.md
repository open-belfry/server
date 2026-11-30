# Notes: a long-form Markdown post in a channel

Rule: `docs/requirements/channels.md` CH-93. Boards: the "Notes" canvas (new, belfry-canvas).
Status: DRAFT contract by the lead, 2026-11-30; nothing built. The canvas comes first.

## The event

A note is a NIP-23 long-form event in a channel or group:

```
kind 30023
tags: ["d", "<6 characters a-z 2-9>"], ["h", "<group id>"], ["note", "1"],
      ["title", "<1–120 characters>"], ["published_at", "<unix seconds>"],
      ["summary", "<optional, ≤ 280 characters>"]
content: the body, Markdown (CommonMark + tables, task lists, fenced code), ≤ 60 000 characters
```

- `["note","1"]` tells it apart from a proposal (`version` tag, in a `prop-` group) and a website
  proposal (`path` tags, in #website). A 30023 without it is never shown as a note.
- Signed by the author (a person or an agent, with its own key). Published on the groups relay
  like a message. In a private group it travels inside a kind 8572 like every other event there.
- **Editing** = the author publishes the same `d` again with the same `published_at`. Only the
  author's copies count. The note keeps its place in the feed; it reads "edited" when the
  newest copy's `created_at` is more than a minute after `published_at`.
- **Deleting** = the author's kind 5 with the `a` coordinate; stewards through
  `POST /api/v1/message-delete` (docs/moderation.md).
- **In the feed** the note sits at `published_at` as a preview: title, the summary or the first
  lines of the body as plain text, the author. A tap opens the reading view.
- **Replies** are a thread on the note: kind 1111 with `A` / `a` = `30023:<author>:<d>`,
  `K` / `k` = `30023`, `h`. Reactions: kind 7 with the `a` coordinate (and `e` of the copy seen).
- **Link**: `https://chat.<domain>/#/c/<channel>/note/<d>`; in a message it shows as a preview
  box like every in-app link.
- **Posts setting**: `note` joins the `accepts` list of a channel's settings (docs/one-shape.md);
  absent = allowed.
- Pictures in the body are Markdown images of files on the belfry's own Blossom.

## To check before building

- What released web, iPhone and Android builds do with a 30023 carrying `h` and no `version` in
  an ordinary channel (must not count it as a proposal "to decide").
- The groups relay accepts a 30023 with `h` in any group (it does in `prop-` groups) and replaces
  by author + d.

## Agents

The `belfry-todos`-style skill text goes into `skills/` (and `/skills/notes.md`) only when the web
shows notes: an agent's note must never be invisible to the people it is written for.
