# The website's versions (SRV-143)

`belfry.<domain>/website`, for the belfry's admins, with `WEBSITE_VERSIONS=1` in `infra/.env`.
Off (empty or `0`, the default), and for everybody who is no admin: the page as it was.
Code: `siteversions.py` (the versions), `websitepage.py` (the page), `siteshots.py` (pictures).

## What a version is

Every publish leaves a snapshot under the belfry's key: NIP-5A kind 5128, the whole list of files
(`path` → sha256). A version is one of those, read from the community relay, its signature checked.
No kind or tag was added.

- **What it changed**: its list compared with the version before it, by place (`/tickets/`: 3 files
  changed), unfolding to the paths.
- **What a visitor sees**: said first ("/tickets/ changed, /program/ added"), the files folded under
  it ("58 technical files"). See the next section.
- **Its address**: `https://<code>.preview.<domain>/`, the code being eight base32 characters of the
  snapshot's id. It serves exactly that version's files, checked against their hashes, whatever is
  published later. `/v/<code>` and the proxy's question for a certificate
  (`/internal/preview-host`) know it too. As a reference to publish (`parse_ref`) it means nothing.
- **Who, why, pictures**: a snapshot has no place for them, so they are kept in the register
  (`belfry.website_versions`, the last 300), written by every publish even with the setting off.
  For older versions the name comes from the snapshot's own words, the summary and pictures from the
  belfry's "Website updated" message in #website (within five minutes after it).
- **A picture of its own**: a version without any gets one of the first page it changed, 1280×800,
  taken once in the tests' browser (docs/tests.md §8) when the belfry has it, behind the page, at
  most 30 a day, kept on the file server. The browser gets the files from the service itself, so no
  certificate is made for it.

What versions from before this can't show: the summary and pictures when no message was posted
(published from the server, or #website gone); any name but "an admin" when the snapshot's words
don't say; the files, when a version was approved before 2026-12-23 from an author's own file server
(they were never copied: "Some files of this version are gone.", no way back).

## What a visitor sees

A generator (Next.js, Vite) renames its scripts and styles with every build, so nearly every file is
another one. `sitediff.py` reads each page that differs, before and after, with the standard
library's parser, and compares only: the title, the words, the pictures and where links go. A picture
counts by its content when the site has it, whatever its name. Scripts, styles, preloads, build ids and
names like `/_next/static/…` or `name-<hash>.js` don't count. PDFs and other documents count as
pages of their own. When nothing of that differs: "Nothing visible changed (a new build)."

It can't tell what styles and scripts do, and says so:

- styles that say something else once the build's names are out: "The look of the whole site may have
  changed.", once. (With a tool that writes one stylesheet for all pages, like Tailwind, a page using a
  new style is enough.)
- nothing visible changed but the scripts are others: "Some of its scripts are different, so what a page
  does may have changed." A page drawn by its scripts (an account page) changes only there.

Worked out once per version: when it is published, or behind the page for older ones (until then the
page shows the files). Kept in the register next to who and why, 150 pages by name at most. Limits for
one comparison: 1200 files, 60 MB, 2 MB a page, 60 seconds; beyond them, or when a file is gone, the
page keeps showing the files (three tries). The same words are in the question before Deploy or Roll back,
and in the "Website updated" message in #website.

## The page

The first line is "Propose a new version", where the version it makes shows up. Then one line per
version: its picture, a title (the summary, else what it changed for a visitor), when and who
("15:31 · Ada"), and at the right "New" (proposed) or "Online". First the versions proposed since
the one online was published, then that one, then the ones before it. No line has a button: it opens
that version (the first one the form) beside the list, on a phone under the line. The opened version
says who proposed it and who put it online, and has Deploy or Roll back, which leads to a question that
says what will change; its answer is what changes the website. Everything is a link or a form and works
without script.

Pictures are shown whole, never cut, at most 440 pixels (or 55% of the window) high, so the buttons
stay in view. The size in the picture's `dim` keeps its place free while it loads; a proposal's
`imeta` should have one.

**The warning before Deploy.** When the website changed since a proposed version was made, the question
starts with it: "The website changed since this version was made. Deploying it takes those changes off
again:" and the pages. Made means: when the site it names was published, and what was online then is the
newest snapshot (kind 5128) of that moment. For a version from the page's form, whose site is the
belfry's copy, that snapshot is noted when it is proposed (`base` in the register). Only pages that
Deploy would change are named. It is a guess by dates: a version that already holds those changes and
changes the same page further is warned about too. When it can't be known (no snapshot from before,
files gone), nothing is said.

## Proposed versions

`siteproposals.py` reads the three ways a version is proposed, together, kept for 15 seconds:

| way | not listed any more when | Deploy |
| --- | --- | --- |
| a message in #website with a `belfry:website-publish` button | the belfry gave its closing answer | publishes, then gives that answer: the button is finished for everyone |
| a proposal (kind 30023, carded in #website) | its status is Passed, Rejected or Closed, or it was published | the admin's own "passed" label, signed by them, and the publish `website.watch` would do. An admin whose key the belfry doesn't keep does it in the chat |
| the older kind-1 note | the belfry replied "Approved by …" | `console.approve_website` |

One per site and author, the newest. Deploy refuses when the files, or what is online, are others than
in the question.

**"Propose a new version"** (Where, Path, "URL of the preview to deploy") takes a preview link of this
belfry (both forms), or `npub1…/name` / `nsite:…`; anything else: "Only a preview link or an nsite for
now." It writes nothing when something is wrong. Else it copies that version's files (of the path) to
the belfry's own file server, each checked against its hash, lists them as a named site of the
belfry's own key (kind 35128, `d` = `prop-` and eight characters made from the files and the path) and
posts the usual message with the button in #website, with a `by` tag naming the person. So what is
deployed later is that copy, whatever becomes of the original. The same files for the same path are
the same proposal; at most 20 wait at a time. The website is the belfry's *root* site (kind 15128) and
versions are its snapshots (kind 5128): a named site is never read as either.

A path without a slash at its end is the page a visitor knows by that address: `/tickets` is
`/tickets/` and `/tickets.html`, whichever that version has.

**The tip about a website agent** shows when no agent of this belfry has offered a version in the
newest 300 messages of #website.

## Rolling back

"Roll back" asks first (what changes from now), then publishes that list of files again as a **new**
version, and says so in #website. One publish at a time, whoever asks (`website.publishing`). Refused
when the live site is another than the one the person was shown, when a file is gone, or when that
version is the website already. The belfry's tests don't stop it, they run right after (when
`TESTS_BEFORE` has `website`) and the page shows how they went.

| | |
| --- | --- |
| `GET /website?v=<code>&n=20` | the page, one version open, `n` versions (10 to 500); `new=1`: the form |
| `GET`, `POST /website/back/<code>` | the question; rolling back (`csrf`, `live`) |
| `GET`, `POST /website/deploy/<code>` | the question; putting a proposed version online (`csrf`, `live`, `files`) |
| `POST /website/propose` | `csrf`, `path`, `ref` |
| `GET`, `POST /website/members-back` | rolling back the members only website |

## The file server

What can take an old version's files away (`infra/blossom/config.yml`):

- **retention**: files nobody asked for are removed after a while: pictures and PDF after a year,
  audio and video after three months; pages, styles, scripts and fonts after five years;
- **deleting**: `removeWhenNoOwners` removes a file when everyone who uploaded it deleted it. A
  publish skips files the server already has, so a file its author uploaded there first belongs to
  the author alone, and goes when they delete it.

## Not built: proposing for the members only website

Its pages are files on this server (membersite.py): the live version and one from before, no place for
one that waits; and the button's action (`belfry:website-publish`) puts a version on the public
website. It would take: a `waiting` folder next to those two, with its own bound; an action of its own
for the button (`belfry:members-publish`, a new name in docs/actions.md that the three apps must
know); and previews behind the members' sign-in, because a preview, and a copy on the file server, can
be opened by anyone who has the address. Until then "Where" has the public website only.

## Not built: an address to show

"An address to show" under a path (a proxy to another website) is left out on purpose. The website's
origin keeps the keys of people's sessions (docs/website-accounts.md): a page of somebody else served
there could read them and act as those people. Ways to do it safely, simplest first:

1. **a redirect** from the path to the other address: nothing of theirs runs here;
2. **an origin of its own**, `<name>.<domain>`, proxied there, with the path redirecting to it: needs
   a name in the proxy, cookies never set for the whole domain, and that name left out of every list of
   our own origins (CORS, `previews`, the console);
3. a frame with `sandbox` and no `allow-same-origin`: breaks many sites, and most refuse to be framed.
