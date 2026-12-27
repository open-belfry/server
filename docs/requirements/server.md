# Server and deploys

Prefix `SRV`. The belfry server (`open-belfry/server`, branch `main`; until 2026-11-30
`commonshub/collective-belfry`, branches `belfry-sh` and `belfry-setup`) and the four boxes. Runbook: docs/runbook.md; signer: docs/own-signer.md.

## What a belfry is

- **SRV-1** [server] A belfry runs on infrastructure the community runs itself: login by e-mail
  code, an identity per member held by the belfry's signer, a members-only relay, a groups relay,
  file storage (Blossom), mail in and out, the chat and the console. Odoo is an optional add-on
  (`REGISTER=belfry` keeps the register in SQLite). (owner, 2026-11-08)
- **SRV-2** [server] Belfry's own signer is the default for new installs (`SIGNER=belfry`);
  Keycast and Authentik are gone from all four boxes; their data is kept until cleanup (not
  before 2026-11-29, after a fresh backup and a second clean verify), then their code is removed.
  (owner, 2026-11-23)
- **SRV-3** [server] No community's look is in the code: one base theme; any other look is a
  theme folder. (lead, 2026-11-09)
- **SRV-4** [server] An open first-run setup is first come, first served. → onboarding.md ONB-60

## Deploying

- **SRV-10** [server] Every release goes to ALL FOUR boxes: opensourcevillage.org, belfry.sh,
  enspiral.eu, belfry.brussels. "Also update belfry.brussels, let's keep them on all in sync for
  now." (owner, 2026-11-23) → TEAM.md "Deploying". Changed on 2026-11-23: was three boxes, before
  that OSV only. Security fixes always go to all four.
- **SRV-11** [server] Deploy to ONE box first and check its health (status page, chat page serves
  the new build, onboarding answers), then the others; a loop never continues past a failed
  apply. (lead, after the 2026-11-23 outage)
- **SRV-12** [server] A new setting must accept its value as TEXT from the environment, as the
  compose file passes it ("1", not 1); instantiate the settings from the real env before
  deploying. (lead, 2026-11-23: a typed setting stopped onboarding on all four boxes)
- **SRV-13** [server] Pushes to `main` of `open-belfry/server` are fast-forward only, built on top
  of origin (others push too); history is never rewritten. (Until 2026-11-30 the branches were
  `belfry-sh` / `belfry-setup` of `commonshub/collective-belfry`.)
- **SRV-14** [server] On a box: update = fetch + `reset --hard origin/main` as user belfry,
  then `belfry apply`. Applies queue behind a lock; never start a second one; a box can take
  many minutes and is not hung.
- **SRV-15** [server] Never touch `infra/apps/chat` (the source of another image); the shipped chat
  build lives in `infra/shipped-apps/chat` with its commit in `.build`.
- **SRV-16** [server] Caddyfile changes are tried in a local `caddy:2` container and validated on
  a box (`caddy validate`) before pushing; a Caddyfile-only change re-tags the current proxy
  image instead of rebuilding it.
- **SRV-17** [server] A change that restarts the relay or changes its image follows the per-box
  order of the runbook (the relay image comes from `RELAY_IMAGE` in each box's `.env`; set the
  new image BEFORE an apply renders a template it alone understands).
- **SRV-18** [server] After a deploy, tell the platform agents and the owner what went out and
  what was not tried by a real person.

## Disk, memory, images

- **SRV-20** [server] No image build on a box or on the team machine with less than 2.5 GB of free
  disk; prune old tags first, but keep the tree-tagged images of the current code (pruning them
  forces a long signer / proxy rebuild) and the rollback images until cleanup.
- **SRV-21** [server] Heavy builds (Rust signer, relay) are made once on one box and copied to
  the others (`docker save | load`), never rebuilt on each.
- **SRV-125** [server] A belfry installs on a 2 GB machine. The installer refuses under 1400 MB
  of memory, warns from 1400 to 3499 MB (it runs for a small community, with swap) and makes
  sure such a machine has at least 2 GB of swap; 4 GB is comfortable. With Odoo (`--odoo`) or
  the old signer (`--keycast`) the floor stays 3500 MB.
- **SRV-126** [server] A server with less than 3500 MB of memory never compiles a Rust image
  (the signer, Keycast, the git server; the community relay is never built by an install):
  neither the installer nor `belfry apply`. It downloads each image of its code; when one of
  those cannot be downloaded it stops and names the image, and the services keep running as
  they are. The small images (onboarding, proxy, groups relay) may still be built there, one at
  a time, when no published image matches the code.
- **SRV-127** [server] The wallet pass's issuer, its verifier and the token mint run only where
  something uses them: with Open Source Village's apps (`OSV_APPS=1`), with the wallet added
  (`EXTRA_APPS`), or on the old signer (its pass pages and wallet sign-in). Elsewhere `belfry
  apply` stops and removes their containers and keeps their volumes and keys; the status page
  has no row for them, and `issuer.`, `verifier.` and `mint.<domain>` answer 404. Postgres
  stays on every belfry: the groups relay's database is there.
- **SRV-128** [server] A new install runs Belfry's build of the community relay (`RELAY_IMAGE` =
  the published image of its code) with device lists on and encryption format 3 (`DEVICE_LISTS=1`,
  `ENCRYPTED_FORMAT=3`). The installer writes the three into `infra/.env` once; the compose
  files' defaults stay the old ones and an existing belfry's values are never touched (its
  relay's data must be exported and imported before its image changes).
- **SRV-22** [server] The team machine is low on memory: lean builds, one test file per process
  when memory is short; never Gradle or Xcode-sized builds there.

## Backups and data

- **SRV-30** [server] Every box has a nightly encrypted backup (register, signer volume, relay
  data); each first backup is decrypt-checked. The decryption identities stay off the boxes.
  Backups are still on the box itself: moving them off-box is open (the owner gives the
  destination).
- **SRV-31** [server] Migrations never delete the old data: they keep it next to the new one
  with a written rollback (relay export, old signer data, Odoo dump).
- **SRV-32** [server] A promise made in the product (e.g. "erase my data after the event") is a
  server requirement with a deadline. → events.md EV-50

## API rules

- **SRV-40** [server] Every endpoint answers JSON errors with a fixed `error` code (apps show their
  own words), and CORS, also on 5xx; a relay that can't be read is `503 relay` with Retry-After,
  never an empty or wrong 200, and never cached.
- **SRV-41** [server] Endpoints that create things are idempotent (per signing key, or with a
  `client_id`); a repeat answers the first result.
- **SRV-42** [server] NIP-98 for every signed call; endpoints that hand out sessions answer only
  the chat and approved apps, never the community's website or its previews.
- **SRV-43** [server] Rate limits on anything that sends mail or looks up short ids (codes: 20 mails
  an hour per address of the network; cards 30 a minute).
- **SRV-44** [server] Mail never delivered in clear to an encrypted inbox: answer 451 (the sender
  retries) when the device list can't be read. Every refused mail is logged with the reason,
  without the address.
- **SRV-45** [server] A mail health check runs from the host every 5 minutes on IPv4 and IPv6, and
  `belfry mailcheck` at the end of every apply; admins are alerted after two failed rounds.
- **SRV-46** [server] The belfry fetches outside content only with the SSRF guard. → privacy.md
  PRIV-21
- **SRV-54** [server] The belfry never relays mail whose sender is not proven: a channel's forward
  copies only mail that is DKIM- or SPF-aligned with From, never one that fails DMARC or shows a
  plain sign of phishing; at most 30 forwards per channel per hour; every held copy is logged
  with its reason and counted for the channel's admins. Mail that fails DMARC where the From
  domain asks to quarantine or reject is refused at SMTP time. "It's reasonable to refuse emails
  that fail the basic dkim and dmarc authentication tests." (owner, 2026-11-29, relayed by the
  osv session after a relayed phishing mail got OSV's sending paused) → docs/mail.md

## Domains

- **SRV-55** [server] A belfry has exactly one primary domain: the name in links, members'
  addresses, mail From and new sessions. It can hold other domains, each with a role. "Add in
  the settings of the belfry the ability to add multiples domain name … with the .org becoming
  the primary and .com redirecting to .org and .sh staying as is in parallel" (owner,
  2026-12-03) → docs/domains.md
- **SRV-56** [server] Roles: **primary**; **redirects** (every page goes to the primary, nothing
  else works there); **still answers** (an older name of the same belfry: pages redirect, apps,
  relays, signer, files and incoming mail keep working; "Also answers" in the console). All
  three are built; an older name is given its role on the server, not in the console.
  (owner, 2026-12-03)
- **SRV-57** [server] A domain that redirects answers on four hosts only: the domain and `www.`
  go to the primary, `chat.` to the primary's chat, `belfry.` to the primary's console, path and
  query kept, with a TEMPORARY redirect (302): a role may change and browsers keep a permanent
  one. (lead, 2026-12-03)
- **SRV-58** [server] A domain is accepted only when its DNS points at the belfry: it has an
  address and every address it has is one of the primary's. Otherwise the answer names the
  records to set. At most ten; never a name under the primary. (lead, 2026-12-03)
- **SRV-59** [server] An old name of a belfry never stops answering by itself: a belfry's primary
  is not switched before the old name can "still answer". The switch itself puts the old name
  among the names that also answer. (owner, 2026-12-03)
- **SRV-60** [server] Mail to `name@<another domain of the belfry>` is mail to `name@<domain>`:
  the same members, channels and aliases. A domain receives once its MX points at the belfry.
  Answers leave from the primary's address. (owner, 2026-12-03: "Make sure that I'm reachable at
  <my name>@openbelfry.org and that there is an email hello@openbelfry.org")
- **SRV-61** [server] A belfry moves to a new domain with one command on the server
  (`belfry domains primary NAME`), and back with the same command. The new name is the primary
  and "should just work"; the old one is "still there for existing users": apps, agents, relays,
  files, NIP-05 and mail keep working on it, its pages redirect. (owner, 2026-12-03) →
  docs/domains.md "The primary switch"
- **SRV-66** [server] The chat of the old name keeps being served there and never redirects:
  a browser's session and its device key for encrypted conversations live in that origin, and
  losing them cannot be undone. People there are not moved by themselves. (The owner had found
  a redirect acceptable; lead's decision, 2026-12-03)
- **SRV-62** [server] After a move: `name@<old>` signs in, receives mail and verifies (NIP-05)
  as before; new and changed profiles say `name@<new>`; existing profiles are changed only by a
  command an operator runs (`nip05-move`), never by themselves. A member's mail written from
  `name@<old>` leaves as `name@<new>`. (lead, 2026-12-03)
- **SRV-63** [server] A phone app is told about its belfry under the name it signed in at:
  notifications to a device that knows the belfry by an older name carry that name. The push
  gateway keeps the address it is known by when its own belfry moves. (lead, 2026-12-03)
- **SRV-64** [server] The console says how many sessions still use an older name: signing keys
  seen on signed calls that came in through it in the last 30 days. (board console/domains-after)
- **SRV-65** [server] An outside app is never given a signature for one of the belfry's own
  hosts, on any of its domains: primary, older names, and the ones that redirect. (lead,
  2026-12-03)

## The signer and sessions

- **SRV-50** [server] A session's client key is bound at creation; one client key = one identity
  on every path; revoking a session frees nothing silently. → privacy.md PRIV-34
- **SRV-51** [server] A device's key goes on the relay whitelist when the server binds it and
  comes off at revoke. (owner, 2026-11-21)
- **SRV-52** [server] The bunker relay allows a page's first burst of signer messages (100/s per
  connection). (lead, 2026-11-23, after the blinking join screen)
- **SRV-53** [server] Device lists (kind 8570) are written by the belfry at every session bind and
  revoke; they are never pruned. → encryption.md
- **SRV-67** [server] An admin's answer to a join request (accept or decline) is written down
  and answered at once; the account, the membership and the mails follow behind it and are
  tried again on failure (five tries), after which the request is back with the admins marked
  `failed`. The person asking stays "pending" until it is really done. → UI-71,
  docs/membership.md (lead, 2026-12-04)
- **SRV-68** [server] The belfry says when nobody can join: a signer that cannot read the
  custody seed is a "New members" row on the status page and one e-mail to the admins
  (seedcheck.py). A domain move never changes where the seed is kept. (lead, 2026-12-04:
  openbelfry.org could not take new members for a day and a half after its move)
- **SRV-69** [server] Every call an app's outbox may repeat takes an optional `client_id` and
  answers a repeat with the first answer (`X-Belfry-Replayed: 1`): nothing is made, mailed or
  decided twice. Kept 24 hours, for the key that signed; an answer that carries a session is
  never kept. → docs/retries.md (lead, 2026-12-05)

- **SRV-70** [server] (Owner, 2026-12-07, relayed; built 2026-12-21) The console offers the
  belfry's admins, and only them, a way to monitor every e-mail the belfry sends, to debug a
  mail that did not arrive. A row shows the time (UTC), the recipient, the kind, the provider,
  the provider's answer and the state: accepted, refused or unreachable (and the delivery state
  where the provider gives one); never a code, a link, a subject or the body of a code mail.
  Rows are kept 30 days, 500 at most, in SETUP_DIR, so the record survives a restart
  (`docs/mail.md`).

## Invoices

- **SRV-71** [server] An invoice that was sent is never edited: it is corrected by a credit note
  and a new invoice. The buyer is mailed both, with one line saying why; an example of that mail
  goes to an admin first, and the buyer's only once an admin sends it. → docs/sales.md §14
  (owner, 2026-12-07, after three invoices that charged VAT twice)

## Stripe in Odoo

- **SRV-72** [server] (Owner, 2026-12-08; built against fakes, not yet run on a real Odoo) The
  console's Stripe page is a summary without forms. Each environment (Production, Test) has its
  own page for its key and its own page for the sync of Stripe into Odoo
  (`/plugins/stripe/<env>/odoo`): the test one is the safe place to try. `docs/sales.md` §15.
- **SRV-73** [server] The Stripe sync has no connection of its own: it uses the Odoo plugin's,
  per environment, and no setting is shared through the server's environment. It asks for a
  journal by name (autocomplete) and can make one, only on an admin's press.
- **SRV-74** [server] The sync writes nothing an admin has not seen: a preview comes before the
  first run, it is off after every deploy until an admin turns it on, it never rewrites or
  deletes a line, and it writes nothing on or before Odoo's lock date. A refusal is a state on
  the page and one mail per cause. Turned on, it runs every hour and after each payment or
  payout Stripe tells the belfry about.
- **SRV-75** [server] (Owner, 2026-12-08: "odoo should be considered as a safe store so it's ok
  to store PII there") Who paid goes to Odoo with the line, and as its contact unless the admin
  opts out: the order's own contact, else the one with that e-mail address, else a new one;
  never matched by name. It goes nowhere else: not the store, the log, a mail or a page.
- **SRV-76** [server] (Owner, 2026-12-08: "One journal not two"; "it should sync everything")
  The journal Stripe is synced into is the journal card payments are registered in; changing
  it is confirmed by an admin who is told what changes, and never books anything back. All of
  the Stripe account is synced, also what other projects were paid through it.
- **SRV-77** [server] An admin may set one address that gets a copy (Cc) of every sales mail to
  a buyer (receipts, invoices, corrected invoices, reminders, passes to give away, answers to
  requests); never of an admin's example or of mails that are not a sale's. (docs/sales.md §5)

- **SRV-78** [server] (Owner, 2026-12-14: "relay.domain should be the default public one, that's
  the convention across nostr … I'd rather create a new relay for members only".) A belfry has
  two relays with separate storage. `relay.<domain>` is to be the open relay: anyone reads and
  writes without signing in, it refuses every kind of the members' side, and it keeps events
  from unrecognised keys for 30 days at most. A recognised key is one an existing key has
  vouched for or invited. The members-only relay is `relay.members.<domain>`. The move is in
  stages, per belfry: (1) the members-only relay answers under both names (built first);
  (2) apps, the server and agents take its address from `belfry.json`, never from
  "relay." + domain; (3) only then `relay.<domain>` is handed to the open relay. Stage 3 needs
  the owner's word per belfry.
  Apps (stage 2; owner's go 2026-12-14): each app reads the members-only relay's address from
  `belfry.json` `relays.community`, accepts it only as `wss://` on one of the belfry's own
  hosts, starts using a changed address at once (not at a later launch), and falls back to
  `wss://relay.members.<domain>` when the file cannot be read.
  The guard (owner, 2026-12-14: "ok for the guard"): while a belfry is in transition, its open
  relay refuses every event signed by a recognised key and every kind of the members' side, so
  an app still on the old name is refused and nothing of the members' leaks. Members post
  publicly there only once the transition is declared over for that belfry.
## The Monitor

(Owner, 2026-12-14: "Build the new belfry.domain/monitor as per the canvas. Web only.")

- **SRV-79** [server] The Monitor explains every event at three levels. `belfry.<domain>/monitor` lists
  what arrives on the belfry's relays, live. Each event is first one plain line (who did what),
  then what it means (its kind in words, author, relay, what it replies to, who it mentions, the
  app that made it), then the technical details (signature, copy buttons, tags in words, the raw
  event). Tabs Events, Authors and Kinds; filters by author and by kind. Why: a member should be
  able to see what their belfry does without knowing Nostr, and still reach the raw event.
- **SRV-80** [server] One table of kinds. Each kind has one icon, one name, one line of plain words and a
  link to where it is defined (a NIP, or Belfry's own documentation; an unknown kind says "Look
  it up"). The table lives in one place (`monitor.KINDS`) and the stream, the Kinds tab and the
  detail view all read it. A new kind in a contract gets its row there.
- **SRV-81** [server] The Monitor shows a member nothing they could not read themselves. The server reads
  the relay with the belfry's key, which is served more than a member is (everyone's kinds
  8571–8573). So the server decides, before anything is sent to the browser, what of each event
  may leave: private-conversation kinds (8571, 8572, 8573, and their short-lived typing signals)
  leave only as "one more of this kind": never an id, author, recipient, tag, date or JSON, only
  a count line. Other encrypted events a member can fetch (a gift wrap, app data encrypted to
  its owner, a kind Belfry does not know) are listed without their content: the content is not
  sent to the page at all, the raw event shows a fixed marker in its place and says so.
  When in doubt about a kind, count only.
- **SRV-82** [server] For signed-in members only. Guests and signed-out visitors get no page, no stream
  and no names. Filters come from the address as a 64-character key and a kind number, checked
  strictly; the page shows the name and the kind's label looked up from them, never the text of
  the address (PRIV: never render URL text). Names, not ids (UI-30…35): a key or an event id is
  never text on the page; the technical details offer Copy buttons that answer "Copied".
- **SRV-83** [server] Everything in an event is untrusted. It reaches the page as text only, never as
  markup; no link is ever built from an event (links come from the kinds table); the app's name
  from a `client` tag is plain text of at most 40 characters; long contents and tags are cut on
  the server. "Signature: Checked" appears only when the server verified both the id and the
  signature of that event; otherwise the page says it does not match. The page loads no library
  and talks to no host but its belfry (PRIV-23).
- **SRV-84** [server] Bounded, and one card per relay there is. The page keeps at most 500 events (the
  oldest go); when it opens, the server sends the newest 200 and the last hour (up to 500), and
  Authors and Kinds are counted from those plus what arrives. The relay cards are drawn from a
  list of sources (name, address, members or public): today one, the members-only relay; the
  public relay of SRV-78 gets its card, its column and its "unknown keys" note when it exists as
  a second source, not before.
- **SRV-85** [server] Drop boxes live on their own host: a drop box's link is
  `https://dropbox.<domain>/<token>` (docs/dropbox.md; belfry.json `dropbox`). That host answers
  the drop boxes and their own sign-in and nothing else: no API, no pass, no way into the
  console; a session made there is a session there only. The older links
  (`https://<domain>/drop/<token>`, `https://pass.<domain>/drop/<token>`) redirect for good,
  printed QR codes included. This is the first step of retiring pass.<domain>: its pages move to
  hosts named for what they do, and pass.<domain> ends as redirects. Only on a belfry with its
  own sign-in; one on Authentik keeps its drop boxes on pass.<domain>.
- **SRV-86** [server] People sign in to belfry.<domain> on belfry.<domain>: `/login` leads to that
  host's own `/me/login` (e-mail and 6-digit code, or a passkey) and the session is made there,
  with no visit to pass.<domain>. belfry.json `sign_in.login` names that page. Its steps take
  requests from that origin only and are limited like every other sign-in (30 a minute per
  address). After a sign-in the browser goes on to a page of belfry.<domain> and nowhere else.
  On pass.<domain>, `/me/login` and `/me/console` send a browser to belfry.<domain>/login;
  the sign-in page stays there only for what still signs in with the pass page's session (the
  steward's page; a drop box on a belfry without dropbox.<domain>). Updating a belfry signs
  nobody out; a sign-in under way at that moment is started again once and never loops. Only on
  a belfry with its own sign-in page: one on Authentik signs in through pass.<domain> as before.
- **SRV-87** [server] A page lives on the host named for what it does, and the website's host
  sends each of the service's pages to that host (one table, `homes.py`): the changelog
  (rendered on belfry.<domain>/changelog, which every page's footer links), the monitor,
  feedback, members' default pictures, invitations, the pages mails link to, the skills and the
  API on belfry.<domain>; old sign-in links on the chat; drop boxes on dropbox.<domain>
  (SRV-85). Nothing is sent to pass.<domain> unless it lives there: the pass itself and the
  first deployment's pages (Authentik's return, the wallet's certificates and status list, the
  door, the steward's page), and the old application form until it is retired. A new member's
  default picture is kept in their profile at its belfry.<domain> address. Only on a belfry with
  its own sign-in page.
- **SRV-88** [server] Every preview of a proposed website is on an address of its own:
  `<code>.preview.<domain>`. No cookie decides what is shown and nothing redirects to a shared
  address, so the address bar says which preview it is, the link can be passed on, and two
  previews can be open side by side (Xavier, 2026-12-15: "each preview is always available on
  their own unique URL"). Older preview links redirect to it. A host exists only for a site
  whose key this belfry knows (its own key, an account); the certificate is made at the first
  visit and only for such a host.
- **SRV-89** [server] A belfry's mails take the community's own look, without Belfry's name: when
  the belfry has a theme folder of its own (a `theme.json` in infra/data/theme), every mail it
  sends (codes and other system mails, follow confirmations, announcements, summaries, mention
  digests) uses its colours (the light, or only, `:root` variables of `custom.css`), its logo
  (`logo.png`; an SVG-only theme shows the name in text, mail apps don't show SVG) and its
  `theme.json` footer line instead of Belfry's. A belfry without one keeps today's mails
  unchanged (Xavier, 2026-12-16). One mail frame for all of them (`mailtheme.py`).

## Mail apps (IMAP and SMTP)

- **SRV-90** [server] A belfry setting lets members read and send their mail with an ordinary mail
  app (IMAP 993, SMTP 465 / 587). Off by default (`IMAP=0`): no container, no port, nothing in
  belfry.json, mail-in unchanged. When on, each member turns it on for themselves; members only,
  never guests or agents. (owner, 2026-12-16) → docs/imap.md
- **SRV-91** [server] A member's mailbox holds their own address's mail and one folder per closed
  group they are in that takes e-mail, named after the group's address; only mail from proven
  senders goes to a group folder; no open channels, private groups, events or older mail (v1).
- **SRV-92** [server] Mail sent from a mail app leaves from the member's own address, or from a
  group's address when they may answer as the group (the chat's rule: its shared inbox on, and
  they are among its admins: a closed group's own stewards, an open channel's admins incl. the
  belfry's, an event's hosts); any other From is refused, so is a second From header; a Sender
  naming anyone else is removed. A mail sent as a group is posted in the group's chat like a
  reply from the app.
- **SRV-93** [server] Each member has their own copy: read, unread and deletions are theirs alone;
  no flag sync with the chat in v1.
- **SRV-94** [server] Copies to mailboxes are made after mail-in's answer: a sending server's
  answer never depends on the mailbox service.
- **SRV-95** [server] Turning mail apps on for a belfry needs ports 993, 465 and 587 open in the
  box's firewall (devops); the mailbox volume is in the backups.
- **SRV-96** [server] The mailbox service's passdb and userdb ask the onboarding service on the
  internal network only (hook token); never reachable from outside. LMTP and doveadm listen only
  on the internal network, doveadm with its own key. A folder is chosen only by the belfry (the
  LMTP recipient's detail), never by a header. Each mailbox has a size limit (`IMAP_QUOTA`,
  default 2G). Submission caps connections per address and closes idle ones.
- **SRV-97** [server] The console has a Tests section: end-to-end tests of key features, run before
  a new version of the website goes live or the belfry is updated. Defaults: anyone can subscribe
  to public updates; anyone can apply to join (with the questions, if any); anyone can buy a
  ticket or apply to an event (Stripe and Odoo when set up, questions when set up). More tests are
  added by describing them to a test agent (one's own agent, or a belfry-run agent with an
  OpenRouter key). Every test is a thread; every run is a message by the agent with a status tag
  and optional screenshots. Owner, 2026-12-17. Contract: docs/tests.md.
  Owner, 2026-12-17 (answers): the threads live in a stewards-only `tests` channel; tests run by
  themselves before an update and before a website publish, and by hand; each test has a
  "blocking" option (on by default, set when making or editing it): a failed blocking test stops
  the update or publish, a failed non-blocking one only warns.
  Owner, 2026-12-17 (second answers): the `tests` channel is closed, not encrypted; a test's
  visitors are ghosts like personas (the apply test never posts a real request members see); the
  ticket test may create its own tester when the belfry has none; a skipped test never blocks;
  only stewards may let an update or publish go past a failed blocking test; the test agent
  (browser, screenshots, tests described in words) is built now. The gate is on at
  opensourcevillage.org, votc.commonshub.dev and openbelfry.org first.
  Built 2026-12-17 (docs/tests.md §5, §8): the console page to the boards; "Update anyway" /
  "Publish anyway" for stewards on the stopped state (asks first; logged with who); described
  tests kept in the register with their thread; the belfry's test agent (OpenRouter key of the
  steward who added the test, a headless browser in the optional `tests-browser` container,
  hard limits per run, own domains only, never a real order); a steward's own agent asked in
  the thread (skills/belfry-tests, `POST /api/v1/tests/mailbox`).
- **SRV-98** [server] (EV-77) The invoice Cc gets invoices only: a copy of exactly what the buyer
  receives. Owner, 2026-12-17.
- **SRV-99** [server] (EV-77) PDF invoices are for every buyer, people and companies; the logo on
  them is the belfry's logo. Owner, 2026-12-17.
- **SRV-100** [server] Airtable is an app a belfry admin adds on the console's Apps page
  (`features.py` `airtable`). Without it, every Airtable page, form and endpoint answers 404 and
  the round does nothing. Own register only (409 `unsupported` on Odoo). Owner, 2026-12-17.
  Contract: docs/airtable.md.
- **SRV-101** [server] A member (not a guest, not an agent) who hosts an event connects one
  Airtable base of their own with a personal access token. The token is a secret: checked against
  Airtable before it is saved, kept in `airtable-secrets.json` (mode 600) keyed by the member,
  never in the register, an answer, a log line or an error; shown back as its last 4 at most.
  Owner, 2026-12-17.
- **SRV-102** [server] Only what a host already sees in the apps goes to Airtable, and only of
  the events the connection's owner hosts at that moment: no e-mail address. A person no longer
  listed, or removed from the belfry, loses their rows at the next round. Owner, 2026-12-17.
- **SRV-103** [server] A status changed to Approved or Declined in Airtable is the owner deciding:
  the same code as `POST /events/<d>/decide`, acting as the owner (who must host the event then),
  the 9000 / 9001 tagged `["by", <owner>]` and `["via", "airtable"]`; who decided reads
  "<Name> via Airtable". Any other change is put back with a fixed note. The belfry is the truth.
  Owner, 2026-12-17.
- **SRV-104** [server] The Airtable round: every 2 minutes, one connection at a time, under 4
  calls a second per base, 10 records a call, 30 s back-off on 429; a token Airtable refuses (401 /
  403) stops its connection until its owner saves a token again. Owner, 2026-12-17.
- **SRV-105** [server] Airtable's page is `belfry.<domain>/plugins/airtable`, with the belfry's
  other plugins; a member who is not an admin sees Plugins with Airtable only. The page says
  apart what the belfry did (an admin added the app: nothing is shared by that) and what is the
  member's own connection, which works like an agent of theirs; it lists what Airtable gets,
  what it never gets and what a change in Airtable does in the member's name. The events to
  sync are toggles. Owner, 2026-12-17.
- **SRV-115** [server] (EV-77) How a belfry invoices is chosen per environment (production,
  test) on Plugins → Invoicing: its own PDF invoices, or Odoo. Nothing chosen: Odoo when one is
  connected, else a receipt and no invoice, as before. The way is fixed on each order when it
  is made: an order never changes its way afterwards. PDF invoices need the seller's legal
  name, address and country; they never ask Odoo and never ask VIES. Owner, 2026-12-17;
  docs/sales.md §19.
- **SRV-116** [server] The belfry's own invoices are numbered `<PREFIX>/<year>/<00001>` without
  a gap: one sequence per belfry, environment and year, the number taken in the same
  transaction that keeps the document, never reused. Credit notes (`<PREFIX>-CN/…`) and the
  test environment (`TEST-<PREFIX>/…`, the page says TEST) have their own sequences.
  (Owner, 2026-12-17)
- **SRV-117** [server] An issued invoice never changes: the PDF's bytes and what it says are
  kept as issued, and every download (the buyer's, an admin's, the mail's attachment) is that
  stored file. A mistake is corrected by a credit note, never by editing; nothing deletes a
  document. The amounts and the tax treatment on it are the order's own, never computed again.
  (Owner, 2026-12-17)
- **SRV-118** [server] (EV-76) When the own invoice is issued: a card order's when it is paid,
  mailed with its PDF ("Your invoice <number>"); a bank transfer's at the checkout, with how
  to pay, and the ticket or pass only once it is marked paid, followed by a short confirmation
  and no second invoice. A free order has none. An invoiced order that ends unpaid, or that is
  marked refunded, gets a credit note that cancels its invoice in full; paid after all, it
  gets a new invoice. (Owner, 2026-12-17)
- **SRV-119** [server] (SRV-98) With the belfry's own invoices the copy address (Cc) receives
  the invoice and credit-note mails only, exactly as the buyer gets them, never the receipts,
  confirmations, reminders or passes to give away. The buyer downloads their invoice with the
  order's own proof (signed, or the link in the order's signed answer); admins from the order's
  row. (Owner, 2026-12-17)
- **SRV-120** [server] Mollie is a card provider next to Stripe, for everything Stripe pays
  (products, event tickets, passes to give away, discount codes), in production and test. One
  provider takes an environment's new card payments: the one an admin picked on its plugin
  page while it is connected; nothing picked, Stripe when it is connected, else Mollie. An
  order that started paying keeps its provider whatever is picked later, unless that one is no
  longer connected and its payment closed or expired: it then moves to the current one. The buyer-facing API
  does not change: `card_url` stays the address to pay by card. Owner, 2026-12-18;
  docs/sales.md §21.
- **SRV-121** [server] Mollie's hook (`/hooks/mollie`, `/hooks/mollie/test`) is unsigned, so it
  trusts nothing it is sent: an id the belfry did not make in that environment is answered
  200 with no call out and nothing logged of the body; for one it made, the payment is read
  from Mollie with that environment's key and only Mollie's answer counts (mode, amount,
  currency, order). Its answer is the same for every id (`{"ok": true}`); a payment of ours
  that can't be read (no key, the key refused) is answered 503 and flags the order, so Mollie
  calls again; only Mollie's 404 is final. The hook is limited per IP and per payment, and the
  buyer's return and the tick read open payments too. Owner, 2026-12-18.
- **SRV-122** [server] A Mollie order's `card_url` is the belfry's own link
  (`/pay/<order>/card?t=<the order page's token>`), because a Mollie payment lives 15 minutes
  to an hour. It sends the buyer only to a checkout address Mollie returned for that order
  (https, on mollie.com), never to anything from the request; an ended or paid order goes to
  its own page; new payments made through the link are limited per order and per IP.
  Owner, 2026-12-18.
- **SRV-123** [server] A refund or chargeback Mollie reports on an order's payment flags the
  order (`mollie_refunded`, `charged_back`) for the admins; nothing closes or refunds by
  itself. Owner, 2026-12-18.
- **SRV-124** [server] The Mollie key is checked with Mollie before it is saved (refused, or
  Mollie unreachable: nothing saved); production takes only a `live_` key and Test only a
  `test_` key; it is kept write-only in `sales-secrets.json`, like Stripe's. Owner, 2026-12-18.

- **SRV-110** [server] A fourth default test, "Outside e-mail reaches a group and the reply goes
  out": mail from an outside ghost address to a group's address is taken by the same code as
  real inbound mail and shows as the group's e-mail card; a reply from the group's address
  leaves through the outgoing path with the right From, To, In-Reply-To and References; the
  outsider's follow-up lands in the same thread. Blocking by default. Nothing reaches a real
  mailbox, no member is notified, and the test removes what it made (a group of its own, for
  the run). Owner, 2026-12-17. Contract: docs/tests.md §1.
- **SRV-111** [server] The tests have ghost people, a member and a steward, to try signed-in
  things: never in Members, a directory, whois, a count, a mention picker or the statistics,
  never mailed or pushed; made when first needed, reused, removed with one command
  (`belfry tests ghosts remove`). The ghost steward has a steward's say only while a test acts
  as it. Owner, 2026-12-17. Contract: docs/tests.md §11.
- **SRV-112** [server] A test agent that reaches its limits (steps, time, tokens, cost) or stops
  on an error that is not its own judgement is recorded as skipped, with the reason: never
  failed, never stopping an update. Only an assertion the agent itself judged false is a failed
  test. Owner, 2026-12-17.
- **SRV-113** [server] The tests run before every deploy: `belfry apply` runs them against what
  is running whenever the checkout's commit differs from the one applied last (an apply of
  settings only runs nothing). A failed blocking test stops the apply, unless `--anyway` /
  `BELFRY_APPLY_ANYWAY=1` or a steward's `belfry tests allow deploy`. A tests' command that
  crashes, does not answer or takes more than five minutes never stops an apply; a first
  install is not tested before. `TESTS_BEFORE` gains `deploy` (default `website update
  deploy`; `all`; `off` for none; an explicit older value keeps its meaning).
  Owner, 2026-12-17. Contract: docs/tests.md §12.
- **SRV-114** [server] The tests run again right after every deploy, on the new code. A failure
  never rolls anything back: the stewards are told once per apply (one mail to the admins, the
  runs' messages in the stewards' `tests` channel, a row on the console's Status).
  Owner, 2026-12-17. Contract: docs/tests.md §12.

- **SRV-129** [all] A belfry can be set up before its root domain points to it (owner,
  2026-12-18: "it's good as part of the installation process to not take over immediately the
  root domain so that we can configure everything, preview the new website, and then change the
  root domain and www."; "teach the apps to also look in belfry.domain"). `belfry.<domain>`
  answers `/.well-known/belfry.json` and `/.well-known/nostr.json` exactly as the root does. An
  app that is given a domain reads `https://<domain>/.well-known/belfry.json` first; when that
  does not answer with a belfry.json (no answer, an error, not JSON, or JSON without `relays`),
  it reads `https://belfry.<domain>/.well-known/belfry.json`. Same order for a name lookup
  (`nostr.json?name=`). The root wins whenever it answers.
- **SRV-130** [all] What happened to each of the belfry's own mails is logged and remembered
  (owner, 2026-12-18, stuck on the set-up's code step: "Could you add as part of that setup
  process a link 'Not received?' to expand and show some debug information? Surely there must be
  a proper error message from lettermint.co"). Every attempt to hand a system mail to the mail
  provider leaves one log line and one record: the time, the kind of mail, the provider, and
  whether it was accepted (with the provider's reply), refused (its code and words, and at which
  stage) or could not be reached (why, in fixed words). Never a full address, a subject or a
  body in the log. The last record per recipient is kept for an hour, in memory, and shown to
  the person who claimed the set-up (UI-92); to nobody who is not signed in.
- **SRV-131** — While a belfry is being updated (`belfry apply` runs), a page whose service does
  not answer says "Updating · This belfry is being updated. Try again in a minute" and reloads by
  itself, instead of an error. Belfry's own page only; a community's own error page is unchanged.
  (Owner, 2026-12-19: "Sure".)

- **SRV-132** [server] A public form never makes the belfry mail a stranger twice: an address
  nobody has proven here gets at most ONE confirmation mail a day, until its link is pressed
  (an address an account already holds is not held back). Threads nobody confirmed are deleted
  when their link's life (2 days) is over, and the one-a-day notes after a day; only a hash of
  the address is kept for the rule. "For new unknown email addresses, it should indeed only
  send one max per day until it is confirmed or there is an open notification received … clean
  up the 1200 waiting submissions and expire new ones." (owner, 2026-12-21, after a bot used
  /contact on one belfry to mail about 1,200 strangers in five days.) Not built: lifting the
  wait when the mail was opened (system mails carry no open picture). → webthreads.may_ask, purge
- **SRV-141** [server] Two more guards on public forms (owner, 2026-12-23: "Only proof of work and cap
  per day"): the page's script computes a small proof of work and sends it in a hidden field, the
  visitor sees and does nothing, and a form posted without it is refused; and a belfry mails at
  most a set number of confirmation mails a day to addresses nobody has proven. Not wanted now:
  pausing a form when nobody confirms, and leaving the visitor's words out of the mail.
  The website's own calls may send the proof and must where `FORM_PROOF_REQUIRED` is on; the cap
  is `CONFIRM_MAILS_PER_DAY` (100). → docs/public-forms.md, formguard.py

## The members' pages

- **SRV-133** [server] Every belfry has a members-only website at `https://members.<domain>`, on
  by default: "Make sure there is a default members only website on members.domain that requires
  you to connect as a member of the belfry, a member being defined as someone that has ever been
  accepted / invited by someone else already a member of the belfry." (owner, 2026-12-21.)
  Signed out, every address there leads to the belfry's own sign-in page (e-mail and 6-digit
  code) and shows nothing else: no content, nothing from the address. `MEMBERS_URL` empty turns
  it off entirely: the name then answers 404 for everything (and so does `dropbox.<domain>`
  without the drop boxes' host), never the service's other routes. → membersite.py,
  docs/members-site.md
- **SRV-134** [server] Who gets in is one rule in one place (`membersite.may_enter`): the
  belfry's admins; anyone who holds or has held a membership (any pass that is not a guest's,
  a member's own agent included); a guest invited by someone who is or ever was a member in
  this sense, or accepted by such an event's host. What happens to the inviter afterwards
  changes nothing for the guest: only a person's own removal puts them out. Not: accounts nobody accepted (a visitor who wrote on the website or
  opened a request, a ticket taken or bought without a host's decision, an applicant not yet
  accepted, a card's reader with no e-mail). Someone an admin or a steward removed no longer
  gets in, unless they were let in again; a membership that simply ended still counts. Where
  the register cannot tell, the stricter reading holds (docs/members-site.md lists the cases).
  An agent reads the pages with its own key (NIP-98), as a person's browser does with its
  session (built 2026-12-21).
- **SRV-135** [server] A session of members.<domain> is a session there only, and no other
  host's session is one there (as SRV-85 for the drop boxes). The host carries no API, no pass
  and no way into the console. A former member can still sign in there, and nowhere else: a
  sign-in flow belongs to the host it was started on and is refused on every other, and a
  sign-in that ends on any other host asks again who may sign in today. No passkey on that
  host (it serves published scripts). Its send step answers the same for every address.
  Signing out ends the session on the server.
- **SRV-136** [server] Someone signed in who may not enter sees one fixed page ("This part is
  for members of <name>.") with the way to ask to join; never a page's content, name or
  existence.
- **SRV-137** [server] The pages are files on the belfry's own server, in its backup: static
  files and Markdown shown in the belfry's own page. Never cached by anything shared, never
  indexed, scripts only from the site's own files. With nothing published, a default page says
  so, and tells an admin how to publish.
- **SRV-138** [server] A belfry admin publishes the members' pages: from the server
  (`belfry members-site publish DIR`) or over the API (a zip, at most 20 MB and 2000 files,
  every path and kind of file checked, 60 MB unpacked, optionally only some folders). A new
  version replaces the old one in one step for every reader. The version before is kept once. No proposal or approval step yet. Nothing secret belongs there: every member and
  every member's agent can read it (skills/belfry-members-site).

- **SRV-140** [server] Members' pages are published the way the website is, no other process: "It
  should be the same than for the website. Post as nsite on the relay.members.domain and then link
  to it from members.domain/:username/:slug or if you are a steward of the belfry you can promote
  one to members.domain/:slug." (owner, 2026-12-23.) So any member, or a member's agent, publishes
  an nsite on the members-only relay and it is at `members.<domain>/<username>/<slug>`; a steward
  can promote one to `members.<domain>/<slug>`. Replaces SRV-138's zip and command. NOT built: the
  contract comes first.
- **SRV-142** [server, apps] An agent that runs outside the belfry: its owner can give it a description
  and a picture, and write its instructions, at the belfry; the agent reads the instructions from
  there. (owner, 2026-12-23: "Yes, build both".) They are the belfry's own record beside the name
  its owner gave; the agent's own signed profile is not touched. Changes UI-95's "Set where <name>
  runs". Built on the server 2026-12-23: docs/agents.md "Description, picture and instructions".
  Only the owner writes; the instructions are read by the agent, its owner and the stewards (as
  the prompt of an agent the belfry runs). (Stewards reading: to confirm by the owner.)

- **SRV-143** [server] The console's Website page (`belfry.<domain>/website`) shows the current version of the
  website and the ones before it. For each: when, by whom, which paths it changed, pictures of it, a link
  that opens that very version in a new tab, and a button to go back to it. "Publish a new version" is
  folded and opens on a click: where (the main domain by default, or `members` for members only), which
  path (the whole site by default), and what (an nsite, or an address to show). "Propose a better overview
  of current version and previous versions of the website. For each, be clear about the path updated, show
  preview images, and offer a link to open in a new tab that particular version and offer a button to
  rollback to that version." (owner, 2026-12-23, to the web agent.) First on opensourcevillage.org only.
  Going back publishes the older version again as a new one: history is only ever added to.
  Changed the same day by his pick of a design: "One line per version + screenshots, then click to
  expand, with preview link and rollback button or deploy button. Only show new version that have been
  proposed after the last published version." "… also shows for each version row who proposed it, and
  cta on the right should be deploy or rollback if it was deployed before. … Just make sure it says
  'Public website' instead of just 'The website', and 'Members only website'." The form beside it:
  "Start with the path (since first question is domain, second question should be the path, then 3rd
  question the url of the preview to deploy. … Instead of see what changes, 'Propose' (and instead of
  Publish a new version, it should be 'Propose a new version'), so that it's clear that this becomes a
  new proposed version that can be deployed and rolled back to in the future." And: "include
  instructions that could be copied to an agent. Add also a protip to add a website agent (if there is
  none already)." (owner, 2026-12-23, relayed by the web agent.)
  "Be clear about the path updated": each version says which pages a visitor sees differently, with
  the files of the build folded under them (sitediff.py).
  Changed again by the owner once he used it (2026-12-23): "looks like a zoom issue for the main image.
  Also don't use a button to rollback on every row. Propose a new version should be the first row since
  it's where it would show up. … Don't repeat "Proposed by" on every row. Say Online and not Online now
  to save space." So: pictures whole, never cropped; Deploy and Roll back only on the opened version.
  Before Deploy the page warns when the website changed since that version was made, and names the
  pages (lead, same day).
  Built 2026-12-23 behind the setting `WEBSITE_VERSIONS` (off by default): docs/website-versions.md.
  Not built: proposing for the members only website, and "an address to show" (a proxy), which needs
  an origin of its own first (same page). The belfry's tests don't stop rolling back; they run after
  it and the page shows how they went.

- **SRV-139** [server, apps] The file server takes the files people ordinarily share: pictures,
  audio, video, PDF, text, CSV, calendar and contact files, office documents (Microsoft and
  OpenDocument), and zip / gzip / 7z archives, up to 25 MB; programs are not taken. When a file is
  refused, the app says why (its type, or its size), never "no connection": ask first with the
  file server's preflight (BUD-06, `HEAD /upload`). (lead, 2026-12-21, from a member's report.)

- **SRV-144** [server, web] One web app holds all of a person's communities ("a new app on
  app.openbelfry.org that is basically the multi belfry version of chat.openbelfry.org", owner,
  2026-12-26). Every belfry accepts it by default ("Make all belfries accept by default the
  app.openbelfry.org", owner, 2026-12-27); its admins can remove it on the console's Apps page, and that
  stays. One exact address, and the page says in a sentence that openbelfry.org's page then holds the
  members' sign-ins. `belfry.json` `multi_app` says it is on. → docs/multi-app.md §2
- **SRV-145** [server] While it is off, a call from that app runs nothing and is told so
  (`403 app_off`), whatever other setting would let its address in. While it is on it may do what the
  community's own chat may, never more: no cookies, no console, no passkeys; and the website and its
  previews gain nothing by it. (lead, 2026-12-26) → docs/multi-app.md §3
- **SRV-146** [server] A sign-in made in that app is named "All communities · <browser> on <system>", so
  its owner can tell it from the community's own chat; no other app can take the name. Turning the app off
  signs everyone out there, and touches no other sign-in. (lead, 2026-12-26) → docs/multi-app.md §2, §3
- **SRV-147** [server] The app is served by one belfry (`MULTI_APP_HOST=1`), on a host of its own; the
  others neither install it nor ask for a certificate for it. (lead, 2026-12-26) → docs/multi-app.md §4
