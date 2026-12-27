# Members' pages: members.<domain>

The members-only part of a community's website. The owner, 2026-12-21: "Make sure there is a
default members only website on members.domain that requires you to connect as a member of the
belfry, a member being defined as someone that has ever been accepted / invited by someone else
already a member of the belfry."

Served by the belfry (`services/onboarding/belfry_onboarding/membersite.py`). Rules: SRV-133 to
SRV-138. For an agent: `skills/belfry-members-site` (`https://belfry.<domain>/skills/members-site.md`).

Status: built on the server. Never run on a live belfry or in a real browser yet. No app links to
it; no page of the public website links to it by itself.

## The host

```
https://members.<domain>
```

| Path | What |
| --- | --- |
| `/me/login`, `/me/login/send`, `/me/login/verify` | the sign-in of this host: e-mail and 6-digit code, under the line "This part of the website is for members." No passkey here |
| `/me/logout` (POST) | signs this browser out of this host, and ends the session on the server |
| `/theme/…`, `/static/…`, `/brand/…` | the look of the belfry's own pages |
| anything else under `/me`, and everything under `/api` | 404. These names are the service's own on this host |
| any other path, signed out | 303 to `/me/login`. No content, and nothing of the address asked for, is shown. A plain path is remembered (a cookie of the sign-in) and opened after signing in; a query is dropped |
| any other path, signed in, may not enter | 403, one fixed page: "This part is for members of <name>." and a link to `https://chat.<domain>/apply` |
| any other path, signed in, may enter | the published pages (below), or the default page while nothing is published |
| any other path, with a NIP-98 authorization of a key that may enter | the same pages, for that request only; no session is made |
| anything that is not GET or HEAD | 404 |

The host has no API, no pass, no console and no hand-over to them: no other route of the
service answers there (`membersite.handle` answers every request itself, but the three sign-in
paths and the look). `/docs`, `/steward`, `/hooks/…` and the like are, on this host, only
addresses of pages that may or may not have been published.

**Off** (`MEMBERS_URL` empty, or `PASS_SIGNIN=authentik`): the proxy still knows the name, so
the service answers 404 "Not found" for every path and method asked of
`members.<any of the belfry's domains>`, before any route. The same holds for
`dropbox.<domain>` on a belfry without the drop boxes' host. The proxy shuts the same doors
itself on both hosts (internal paths, the steward's page, the sign-in limit), so this does not
rest on the service alone.

Every answer of the pages carries `Cache-Control: private, no-store`, `X-Robots-Tag: noindex`,
`Referrer-Policy: no-referrer` and its own Content-Security-Policy: everything from this host
only, **no inline scripts** (a published page runs scripts from files of the site), inline styles
allowed, no framing. The sign-in page gets the proxy's policy for the belfry's own pages.

## Signing in

The same page as the belfry's other sign-ins (`passlogin.py`), served on this host, without the
passkey button: the host serves scripts an admin published, so it is no origin a passkey may be
used from (`passkeys.origins`, the same reason as for the apex), and the passkey steps answer
404 there. The session it makes is a session of this host only:

- the cookie is host-only and its signed content says `"host": "members"` and carries an id
  (`sid`); signing out writes that id down (in memory and in `.signed-out.json` in the pages'
  folder, until the session would have ended), so a copy of the cookie is worth nothing after;
- the belfry takes a session with that mark on members.<domain> only, and takes no session
  without it there. A session of pass.<domain>, dropbox.<domain> or belfry.<domain> is no session
  here, and the other way round (the mark is checked before any other rule reads the request).

Who gets a code here: whoever signs in anywhere else on the belfry (an active pass, an admin),
**and** someone whose passes have all ended but who may enter (a former member): this host is
the only one where they still sign in.

**One answer, whoever asks.** The send step answers `200 {"to": <the address as typed>}` at
once for every address: one nobody has, somebody never accepted, a former member, a member.
Who the address belongs to is looked up, and the code mailed, behind the answer
(`membersite.send_code`); "too many codes" is not told either. The code step then answers a
wrong code the way the register does for a code that was sent ("That code is not right (4
tries left)" down to "That code expired"), also when none was. So the page never tells whether
an address is a former member's. (The belfry's other sign-in pages still say "No member has
this address": they only ever knew today's members.)

**A sign-in belongs to its host.** Every sign-in flow is stamped with the origin and host of
the page that made it (`passlogin.flow_origin`); each later step, on any host, refuses a flow
made elsewhere (410, as an expired one). A flow started here, where a former member gets a
code, cannot be finished on belfry.<domain>, pass.<domain> or dropbox.<domain>. And whatever a
flow says, a sign-in that ends on any host but this one asks once more whether the address may
sign in today (`apps.signin_member`: an active pass, an admin); if not, no session.

Somebody who gets hold of a members session reads the members' pages as that person, and nothing
else.

**A key instead of a session (NIP-98).** An agent, or any key that may enter, reads the pages by
signing the request itself: `Authorization: Nostr <base64 of the event>`, kind 27235, `u` = the
page's URL on this host (a query included when asked), `method` = GET (or HEAD). The key is looked
up in the passes that carry it (an agent's own key on its agent pass), and `may_enter` decides;
the answer is the same page a session gets (or the fixed page when the key may not enter). No
cookie is set and nothing is remembered: every request signs again. A missing or wrong
authorization is 401. Only the key of a pass that still counts reads: the key of a pass someone
closed (a lost or replaced key, a removal) gets the fixed page, even when its person may still
enter otherwise.

## Who gets in

One function, `membersite.may_enter(svc, partner_id)`. The owner's definition is recursive
("accepted / invited by someone else already a member"), and so is the function: an inviter
counts when they are, or **ever were**, a member in this sense (followed six steps deep; a
circle of invitations lets nobody in). What happens to an inviter or a host afterwards changes
nothing for the people they brought in: only a person's **own** removal puts that person out.

| Who | In? | Read from the register |
| --- | --- | --- |
| An admin of the belfry | in | the console's own check, for this very contact: `res.partner.belfry_steward` on a belfry with its own signer (`stewards.is_steward`); with Authentik, an active membership and the address in the stewards group. Another contact that merely carries an admin's address is no admin |
| A member (invited by a member's link, added by an admin, accepted application, printed card that makes members, a membership the belfry sold) | in | a `belfry.pass` whose `tier` is not `guest`, state `active` |
| A former member | in | the same pass, state `expired`, or `revoked` with a bookkeeping reason (`became a member`, `signed in with their own account`, `moved to the account of the same address`) |
| A member's own agent, or an agent invited as a guest | in while its pass is active; out as soon as it ends (its member left, it was removed, it expired) | a pass of tier `agent`, or a guest pass with `guest_agent`, state `active` |
| A guest invited by a member (guest link of a channel, "add to this channel", a meeting's guest held by a member, a printed card's guest when the person who started the card counts) | in, also after the guest pass ended, and also after the inviter was removed | a pass of tier `guest` whose `guest_inviter` is a key of a person who is or ever was a member in this table's sense |
| A guest a host accepted for an event | in, also after the host was removed | a row of `applications` (events.sqlite) for one of the person's keys, state `approved`, `paid` or `in`, whose `decided_by` is a key of a person who is or ever was a member |
| An inviter or host "who ever was a member" | (for their guests) | as the rows above, and a pass an admin or steward closed still says they had been accepted before. A pass closed for money or for an unknown reason never counted |
| Someone who wrote on a public page or opened a request | out | a guest pass with an empty `guest_inviter` (`web_guest`) |
| A ticket taken or bought with no host's decision; a pass given away by a buyer's link | out | a guest pass with `guest_event`, no inviter, no approved application |
| An applicant to the belfry not accepted yet | out | no pass |
| An applicant to an event not accepted yet; an invitation not confirmed yet | out | a `pending` pass |
| The reader of a printed card's topic (no e-mail) | out | cannot sign in; the pass has no inviter who may enter unless the card's starter may |
| Someone an admin or steward removed | out themselves; the people they invited or accepted stay in | any pass `revoked` with `revoke_reason` `removed by an admin`, `steward`, `agent removed by a steward` or `removed by its member`, and no pass that is active today. Let in again (a new active pass): in |
| A pass closed for money (refund, chargeback, credit note) or for an unknown reason | does not count | `revoked` with any other `revoke_reason` |

Cases the register cannot decide, read strictly (out, or no change):

- A host's yes to an **old-style join request** to an event (a 9021 on the groups relay answered
  with a 9000) leaves no record at the belfry and looks like a free ticket somebody took: out.
  Applications recorded at the belfry (docs/event-applications.md) count.
- Being **let into a channel or group** by its steward makes no pass: the person keeps the
  standing their own passes give.
- Being **removed from one channel or group** (a 9001) is not known to the register: no change.
- A person whose passes had all ended **before** an admin removed them in the console: that
  removal closes active passes only and leaves no mark, so they still count as accepted once.
- A **former admin** (the flag was taken away) leaves no trace of having been one: the guests
  they invited count only if the former admin also held a pass.
- A **membership the belfry sold** counts as a member tier although nobody "accepted" the buyer
  in person: selling it is the belfry's acceptance. (To confirm by the owner.)

The answer is kept for 30 seconds per person: a removal shows within that time. When the
register cannot be read, nobody is let in.

On a belfry whose register is Odoo, guests and agents do not exist; only member-tier passes and
admins count. (The host needs the belfry's own sign-in, so in practice its own register.)

## Known limits

- A host who **removes an accepted attendee from an event** does not take them out of the
  members' pages: the stored application stays `approved`. Not built.
- **Old-style approvals** that live only on the relay (a 9021 answered with a 9000) leave no
  record at the belfry: such a guest stays out. Not built.
- The page's answer for a sign-in is the same for every address, but an observer who can read
  the mailbox of an address of course knows whether a code came.
- On a belfry whose register is Odoo the wrong-code count of the code step may differ between
  a real code and none (the count is the own register's: 5 tries, 10 minutes).

## The pages

Files kept on the box under `infra/data/members-site/` (mounted in the service as
`/belfry-members-site`, setting `MEMBERS_SITE_DIR`). `infra/data` is in every backup
(`infra/scripts/backup.sh`).

```
versions/v-<time>-<random>/…   one folder per published version (two are kept)
current  -> versions/v-…       a link: the version that is live
previous -> versions/v-…       a link: the one before the last publish; one version back, no more
published.json                 when, and how many files
.lock                          one publish at a time, the server's command and the API alike
.signed-out.json               sessions that signed out, until they would have ended
```

A publish writes the whole new version into a folder of its own and then switches `current`
in one step (`os.replace` of the link). A request resolves the link once and reads that one
version to its end: a reader gets the old version or the new one, never a mix, never nothing.

| Request | Answer |
| --- | --- |
| `/`, `/folder/` | the folder's `index.html` as it is, else its `index.md` rendered |
| `/folder` | 302 to `/folder/` (built from the checked parts of the path, never from the address as asked) |
| `/path/file.ext` | the file, by its kind; a `.md` file is rendered |
| `/path/name` with a file `name.md` | that file, rendered |
| `/<username>/notes/<slug>` with nothing published there | a member's note (docs/notes.md, `notes.py`), or 404 |
| anything else | 404, a page of the belfry |

- A path is made of parts of `A-Z a-z 0-9 . _ -`, none starting with a dot and none empty
  (`//x`, `/a//b` are 404). Anything else, a link on disk, a file outside the folder or a kind
  of file not in the list is a 404.
- Markdown is rendered inside the belfry's own page (logo, colours, footer) with the renderer of
  the theme pages (`pages.render`): headings, paragraphs, lists, tables, quotes, bold, code,
  links. HTML inside Markdown is shown as text.
- Links in Markdown: a relative link to another page or file of the site (`rules.md`,
  `../tech/vendors`, `/handbook/`, `#part`) and an `https://` address become links. Anything
  else (`javascript:`, `data:`, `mailto:`, `http://`, `//host`) stays the text it is.
- Published words are shown as written: `{{name}}` is no variable there, and the renaming the
  theme pages get (the first belfry's name → this one's) never runs over them.
- Files are sent in pieces as they are read, never held whole in memory.
- Kinds of file: `.md .txt .html .htm .css .js .mjs .png .jpg .jpeg .gif .webp .avif .svg .ico .pdf`.
- Pictures come from this host only (`img-src 'self' data:`), on the framed pages too: the
  frame's logo is a file of the service on this host (`/theme/…`), so nothing more is needed.
- `/me`, `/static`, `/theme`, `/brand` and `/api` (any case) are the service's own names on this
  host: no page can live there, and a publish with such a path is refused (`invalid_path`).

**The default page**, while nothing is published: the community's name, "Members' pages", one
paragraph saying this is the members-only part of the website and nothing has been published
yet. A belfry admin also sees "How to publish": the command and the skill's link.

## Publishing

No proposal or approval step in this version (later: proposals in #website as for the public
website). What an admin publishes is live at once.

### On the server

```
belfry members-site publish DIR     # replaces everything; the version before is kept once
belfry members-site status
```

The folder goes to the service as an archive (read up to what a version may weigh: 60 MB of
files, 25 MB a file); the service checks every path and kind of file and is the only one that
writes the data folder. A publish by the command and one over the API never interleave (a lock
on a file of the folder). Dotfiles and dot-folders are left out; a file of
another kind stops the publish.

### Over the API

```
POST https://belfry.<domain>/api/v1/members-site/publish        (also /api/members-site/publish)
Authorization: Nostr <NIP-98 event, with the payload tag>        a belfry admin's key
{ "zip": "<base64 of a zip file>", "paths": ["/handbook/"], "client_id": "…" }
```

- `zip`: at most 20 MB, at most 2000 files, 25 MB a file and 60 MB in all once unpacked. The
  request itself is refused by its `Content-Length` (about 27 MB) before anything is read and
  before the signature is looked at; without that header the read stops at the same line.
  Parsing, decoding and unpacking run off the service's main loop. Every
  entry's path is checked (the parts above; not absolute, no `..`, no leading dot, no link); one
  bad entry and nothing is published.
- `paths` (optional, up to 10): folders ending with `/` or single files, as the public website's
  scoped publish. Only those change: there, the zip's files replace what was (a file not sent is
  removed); the rest of the site stays; files of the zip outside the scope are ignored.
- `client_id` (optional, docs/retries.md): a repeat gets the first answer.

Answer: `{"ok": true, "files", "added", "changed", "removed", "paths", "url"}`.

| Status | `error` | When |
| --- | --- | --- |
| 401 | `unauthorized` | no or bad NIP-98 |
| 403 | `not_admin` | the key is not a belfry admin's |
| 404 | `not_found` | the belfry has no members' pages (`MEMBERS_URL` empty) |
| 400 | `invalid_json` | no `zip` |
| 422 | `invalid_zip`, `empty`, `invalid_path`, `invalid_type`, `invalid_paths`, `invalid` | the zip, a path (also one under `/me`, `/static`, `/theme`, `/brand`, `/api`), a kind of file, `paths`, `client_id` |
| 422 | `path_clash` | a file would sit where a folder is (`/a.md` kept and `/a.md/x.md` sent, or both in one zip) |
| 413 | `too_large`, `too_many` | sizes and counts |
| 409 | `no_storage`, `in_progress` | no folder for the pages; the first try still runs |
| 500 | `not_written` | the disk refused |

CORS as every `/api/*` call. An admin's agent cannot publish with its own key (it is not an
admin's): it prepares the folder and an admin publishes.

## belfry.json

```json
{ "members": "https://members.<domain>", "skills": { "members_site": "https://belfry.<domain>/skills/members-site.md" } }
```

`members` is present only when the belfry has the host.

## Settings

| Setting | Default | |
| --- | --- | --- |
| `MEMBERS_URL` | `https://members.<BELFRY_DOMAIN>` on a public deployment (`infra/docker-compose.prod.yml`); empty in a local run | the host. Set it empty in `infra/.env` to turn it off: the host then answers 404 for everything, belfry.json has no `members`, the publish API answers 404, and no request is touched. Needs `PASS_SIGNIN=belfry`. |
| `MEMBERS_SITE_DIR` | `/belfry-members-site` in Compose (`infra/data/members-site` on the box); empty elsewhere | where the pages are kept. Empty: the default page, and publishing answers `no_storage`. |

The proxy serves `members.<domain>` in every case (`infra/proxy/Caddyfile`). DNS: the name is
covered by the `*.<domain>` record every belfry has; the proxy asks for its certificate when it
starts with this file. A belfry that moves to another domain (docs/domains.md) gets the host on
its new primary name; older names have none.

## Not built

- Proposals and approval for members' pages; a line in a channel when they change.
- Reading the pages with a key (NIP-98) instead of a browser session: an agent cannot fetch them
  by itself today, although a member's agent counts as someone who may enter.
- Any link to the host from the apps, the console or the default homepage.
- Different circles of readers (a page for some members only).
- Restoring `previous` by a command (an admin with a shell points the link `current` at it).
- A passkey on this host (on purpose: see "Signing in").
- A record of who published what: the API writes one log line (the count of files, no name);
  `published.json` in the folder keeps the time and the counts of the last publish.

## From the console's Website page

With `WEBSITE_VERSIONS=1` (docs/website-versions.md) a belfry admin sees the live version and the one
kept from before it at `belfry.<domain>/website`, folded under the list, with "Roll back"
(`membersite.go_back`: it swaps the two, so it can be undone the same way). Publishing is by the
command or the API, as above.
