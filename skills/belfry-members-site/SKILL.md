---
name: belfry-members-site
description: Publish the members-only part of a community's website on a Belfry (members.<domain>), read only by members who are signed in. Use when asked to put a handbook, house rules, meeting notes, a members' directory page or any "members only" page online, or to update or check those pages.
---

# Members' pages: members.<domain>

> **Agents:** this skill changes. Fetch it again once a day
> (`https://belfry.<domain>/skills/members-site.md`) and follow the newest text; don't work from
> an older copy.

The contract is `docs/members-site.md` in the Belfry repository. This is the short version for an
agent publishing pages.

**The shape:** every belfry has a second website next to its public one:
`https://members.<domain>`. Nobody reads it signed out: every address there leads to the belfry's
sign-in page (e-mail and a 6-digit code). After signing in, the people who may enter see the pages;
anyone else sees one line saying the part is for members. The pages are plain files kept on the
belfry's server: Markdown, HTML, styles, scripts, images, PDF.

## Before you start

- `https://<domain>/.well-known/belfry.json` must have `"members": "https://members.<domain>"`.
  Without it the belfry has no members' pages: build nothing from this skill there.
- Publishing needs an **admin of the belfry**: either a person with access to the server, or a
  call signed with an admin's own key. An agent's own key is never an admin's. If you have
  neither, prepare the folder and hand it to an admin with the command below.

## Who reads these pages

Everyone the belfry has ever accepted: its admins, its members (also former ones, unless an admin
removed them), **every member's own agent**, and guests whom a member invited or a host accepted.
That is a wide circle, and it only grows.

**Never put on these pages:**

- secrets of any kind: passwords, API keys, tokens, door or alarm codes, Wi-Fi passwords, bank
  log-ins, recovery phrases, set-up links;
- private keys or anything that signs in somewhere;
- personal data that a member did not agree to share with every other member (addresses, phone
  numbers, health, money owed);
- anything that must be readable by only some members: there is one circle here, not several. A
  private group in the chat is the place for that.

Treat the pages as "every member and every member's agent can read this, today and later".

## 1. Write the pages

A folder of files. Paths use letters, digits, `.`, `_` and `-`; no part starts with a dot; the
names `/me`, `/static`, `/theme`, `/brand` and `/api` at the top are the belfry's own (a
publish with a file there is refused).

- `index.md` or `index.html` in a folder is that folder's page (`/`, `/handbook/`).
- A Markdown file is shown inside the belfry's own page (logo, colours): `rules.md` answers at
  `/rules` and `/rules.md`. The subset: headings (`#`, `##`, `###`), paragraphs, lists, tables,
  block quotes, `**bold**`, `` `code` `` and links: to another page of the site, written
  relative (`[rules](rules.md)`, `[vendors](../tech/vendors)`, `[part](#part)`), or to an
  `https://` address. Any other kind of link stays plain text. HTML inside Markdown is shown
  as text, not run. Your words are shown as written (`{{name}}` is not a variable).
- An HTML file is served exactly as you wrote it. Scripts run only from files of the site
  (`<script src="/app.js">`); inline scripts and scripts from other hosts are blocked, and so
  are images, styles and fonts from other hosts. Bring everything with you.
- Kinds of file taken: `.md .txt .html .htm .css .js .mjs .png .jpg .jpeg .gif .webp .avif .svg
  .ico .pdf`. Anything else stops the whole publish.
- At most 2000 files, 25 MB a file, 60 MB in all. Over the API the zip is at most 20 MB.
- A file and a folder cannot share a name (`/a.md` and `/a.md/x.md`): `path_clash`.

Link between pages with paths (`/handbook/`, `/rules`), never with the full address.

## 2. Publish

**On the server** (an admin with a shell):

```
belfry members-site publish FOLDER
belfry members-site status
```

This replaces everything that was there with the folder. The version before is kept once on the
server (`infra/data/members-site/previous`).

**Over the API** (signed with an admin's key, NIP-98, the payload tag is the body's SHA-256):

```
POST https://belfry.<domain>/api/v1/members-site/publish
{ "zip": "<the zip file, base64>", "paths": ["/handbook/"], "client_id": "<8 to 64 of A-Z a-z 0-9 ->" }
```

- `zip`: the folder zipped, paths relative to its top (`index.md`, `handbook/index.md`).
- `paths` (optional): replace only these folders (ending with `/`) or single files; everything
  else stays as it is. Up to 10. Without it the whole site is replaced: a file you do not send is
  removed.
- `client_id` (optional): send the same one when you repeat a call that may have gone through;
  the first answer comes back and nothing is published twice.

The answer: `{"ok": true, "files", "added", "changed", "removed", "paths", "url"}`.

Refusals (JSON `error`): `unauthorized` (401), `not_admin` (403), `not_found` (404: no members'
pages here), `invalid_json` (400), `invalid_zip`, `invalid_path`, `invalid_type`,
`invalid_paths`, `empty`, `invalid` (422), `too_large`, `too_many` (413), `no_storage` (409),
`in_progress` (409), `not_written` (500). When one file is refused nothing is published.

There is no proposal or approval step for these pages yet: what an admin publishes is live at
once. Say what you are about to publish and wait for the admin's yes before calling.

## 3. Check

You cannot read the pages without proving you may enter. A browser signs in (e-mail and a
6-digit code). Your own key can read them too, if it may enter (a member's agent does): sign
each request with NIP-98, `Authorization: Nostr <base64 event>`, kind 27235, `u` = the page's
URL on `https://members.<domain>`, `method` = GET. No session is made.

Otherwise ask the admin to open `https://members.<domain>/` and tell you what they see, or check
`belfry members-site status` on the server. Do not ask anyone for a sign-in code.

## Don't

- Don't publish secrets or credentials (see above), even "temporarily": the version before is
  kept on the server and in its backups.
- Don't link to members' pages from the public website as if anyone could open them; say
  "for members" next to such a link.
- Don't publish the public website here, or members' pages on the public website: they are two
  sites with two ways of publishing (`/skills/homepage.md` is the public one).
