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

- **SRV-70** [server] (Owner, 2026-12-07, relayed; not built) The console offers the belfry's
  admins, and only them, a way to monitor every e-mail the belfry sends, to debug a mail that
  did not arrive. To confirm by the owner: what a row shows (time, recipient, kind, the
  provider's answer, the delivery state where the provider gives one; never a code or the body
  of a code mail), how long rows are kept, and that the record survives a restart.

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
