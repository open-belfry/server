# Privacy and security rules

Prefix `PRIV`. Rules about what never shows, never leaves, never gets fetched. Bind every part.

## What pages render

- **PRIV-1** [all] Never render text that comes from the URL. "Never ever render directly
  something from the url, remember that." (owner, 2026-11-05) Redirects carry only enumerated
  keys mapped to fixed text; unknown keys render nothing. Messages after a post ride in a signed
  cookie, not the query string.
- **PRIV-2** [apps] A link gives the app only its domain and token / id; server errors are mapped
  to fixed words by code (UI-18).
- **PRIV-3** [all] Anything people wrote is escaped in HTML mails and pages and never put in a
  URL.

## Personal data

- **PRIV-10** [all] No personal data of community members on any website, screenshot, canvas
  board, test fixture or log; use the apps' demo mode and demo people. (owner, 2026-11-01)
- **PRIV-11** [all] Never print full e-mail addresses in logs; mail logs mask them; a logged
  subject never contains a sign-in code when no mail provider is set (to confirm: flagged
  2026-11-20 as an open risk).
- **PRIV-12** [all] Profile visibility: listed (name, picture, headline public; the rest for
  villagers) | private | public. New accounts start listed; profiles that existed before
  2026-11-21 were made private once (to confirm: the owner was asked to confirm both defaults).
  → docs/website-accounts.md §2b
- **PRIV-13** [all] An event's public activity shows names only with consent; no amounts.
- **PRIV-14** [all] Others' device details are never shown (a count only). → ENC-12
- **PRIV-15** [all] Cc'd outsiders of an e-mail are addresses only: no account, no guest.

## Fetching

- **PRIV-20** [apps] Readers never fetch outside pages or pictures for a message (it would tell the
  site who reads it, from where); previews are built by the sender. → MSG-50
- **PRIV-21** [server] Whatever the belfry fetches from outside (the web sender's preview, faces)
  is SSRF-guarded: https only, public addresses only after DNS, few redirects, size and time
  caps.
- **PRIV-22** [apps] Pictures in messages are loaded only from the belfry's own Blossom.
- **PRIV-23** [apps] Apps never contact Gravatar or any other service with an e-mail address or
  its hash; the belfry asks by hash and caches (`/api/v1/avatar/<sha256>`).

## Keys and secrets

- **PRIV-30** [all] "A private key should never leave the box/machine it has been created in."
  (owner, 2026-11-23) No key export, no key import from elsewhere, no "move to my own key". The
  one place a key travels is the encrypted backup of the signer's volume.
- **PRIV-31** [all] Never print secrets: check them by length or comparison; secret files stay in
  `.secrets/` / `~/.secrets` (700/600), never pasted, logged or committed. Setup links and codes
  are handed only to the owner.
- **PRIV-32** [all] The community's website never holds a signer session (no `bunker_url`); the
  server signs the allowed things for a website session.
- **PRIV-33** [all] Sign-out revokes the session at the belfry; Forget this device revokes every
  account's session on it and clears local data.
- **PRIV-34** [all] One client key, one identity, on every path (signer connect, app approval):
  a key linked to one account is never accepted for another. (owner, 2026-11-10)
- **PRIV-35** [server] Third-party Nostr apps signing with a member's key (remote apps) may never
  ask the belfry's own hosts or relays to authenticate, moderate groups, or sign Belfry's private
  settings and labels; decrypting needs a per-app consent. Members only (every platform: PRIV-42).
  (owner, 2026-11-20) → docs/remote-apps.md
- **PRIV-36** [server] The relay surface for unknown keys stays minimal: only keys vouched for by
  an existing identity or a new sign-up get on the whitelist. (owner, 2026-11-21)
- **PRIV-37** [all] Outgoing e-mail carries a 1×1 picture per recipient so the sender sees
  "opened", unless the sender's read receipts are off. The picture endpoint answers the same for
  any token, sets no cookie and keeps nothing about who fetched it but the time of the first
  fetch. Wherever the app explains "opened" it says that mail programs may fetch or block
  pictures on their own. (owner, 2026-11-30; MSG-83)

- **PRIV-42** [all] A member uses any Nostr app that accepts a remote signer with the belfry as
  that signer: by a bunker link the belfry makes (pasted into the app) or by the app's own code
  (scanned or pasted), from the web, the iPhone and the Android app. The key never leaves the
  signer (PRIV-30). Guests and agents are excluded; a member who holds their own key connects
  the app with it. (owner, 2026-12-13; replaces "Android only" in PRIV-35) → docs/remote-apps.md
- **PRIV-43** [all] What such an app may do, per app, with a switch the member can change at
  any time: posting yes; the profile yes; follows and the other lists yes; reading private
  messages **off** unless the member turns it on for that app. What PRIV-35 refuses stays
  refused whatever the switches say, on every domain of the belfry. (owner, 2026-12-13)
- **PRIV-44** [server] A bunker link is a one-time secret: shown once, good for one app and ten
  minutes, ended by five wrong tries; only its hash is stored and it is never logged.
- **PRIV-45** [all] The member sees the list of their connected apps and links not used yet,
  each with its switches and a Remove that ends it at once. A profile changed through such an
  app is the member's profile in Belfry's apps too.
- **PRIV-46** [server] A sign-in to the members-only relay counts only when it was made for
  that relay: the relay accepts a NIP-42 AUTH only if its `relay` tag names one of the relay's
  own hosts (the current domain, every older name that still answers, the internal name the
  belfry's services use), whatever the scheme, port, path or letter case. A missing tag, one
  that cannot be read, or one naming another relay is refused with `restricted: this sign-in
  was made for another relay`, and the connection stays signed out. No signer of the belfry
  gives an outside app an AUTH for any of those hosts (PRIV-35, PRIV-43), so nothing an outside
  app can have signed opens the relay. A belfry whose relay cannot check yet keeps the interim
  rule (an AUTH for an outside app only with its private-messages switch on).
  → infra/relay/README.md, docs/remote-apps.md

## Admin actions

- **PRIV-40** [server] Admin changes (who gave or took admin, when, from which client) must leave a
  kept record. (lead, 2026-11-22: no audit trail existed when two people became admins
  unexpectedly.) Built 2026-12-21: `adminlog.py` keeps a row per change in
  `admin-changes.sqlite` next to the register (the time, given or taken, the actor, the person's
  partner id, the client and the way in); the admin API, roles, the console and setup write it.
  No page shows the record yet: it is read on the server (`adminlog.changes`).
- **PRIV-41** [server] A first-come setup that a stranger claims is undone with `belfry
  setup-reset`; the owner keeps first come, first served (ONB-60).
- **PRIV-47** [server] An OpenRouter key a steward gives the belfry is kept only in the register's
  volume (agents-secrets.json, mode 600), never returned by any API or page, never logged, never
  in a backup's listing; removing an agent deletes its own key. The same file and rules hold the
  device key of each agent the belfry runs (its private conversations, 2026-12-17). (lead,
  2026-12-15) → docs/belfry-agents.md §2, §13

## Mailboxes for mail apps

- **PRIV-48** [server] A member's mailbox (docs/imap.md) is kept only when they turn it on, and is
  stored encrypted (Dovecot mail_crypt): new mail is encrypted with the mailbox's public key; its
  private key is locked by a random mailbox secret that is stored only wrapped by the member's
  app passwords. The belfry can add mail but can read the mailbox only while one of the member's
  mail apps is logged in. (owner, 2026-12-16, "option 1") Honest limits, said wherever this is
  explained: the onboarding service sees each password at login, so a server someone has
  changed could keep it; "the belfry can't read it" holds for the disk and the backups.
- **PRIV-49** [server] App passwords are made by the belfry, shown once, named and revocable,
  stored only as a check value and a public key; several per member (at most 10). A password
  works from the moment it is made or never: the first comes with the mailbox, every later one
  only when a working password is typed into the same request; a mail-app login never completes
  another password. Every new password puts a notice mail in the member's INBOX. Wrong tries
  count against a mailbox only when they name one of its passwords (else per address, IPv6 by
  /64). (security review, 2026-12-16)
- **PRIV-50** [server] Turning mail apps off deletes the mailbox: the wrapped secrets go first
  (the mailbox can never be opened again), then the folders. The last working password can't be
  deleted on its own.
- **PRIV-51** [server] A mailbox is stored under a random name, never the member's name or key.
- **PRIV-52** [server] No plaintext login: TLS on 993 and 465, STARTTLS required on 587 before
  AUTH.
- **PRIV-53** [server] On the public website, e-mail addresses outside the belfry's own domains
  and phone numbers people wrote in a message are hidden ("[e-mail hidden]", "[phone number
  hidden]"): in the belfry's own pages of a public channel, in the JSON a community's website
  reads (`/api/v1/requests`), and in the updates of the belfry's homepage. The message itself is
  not changed: members read it whole in the chat, its author reads it whole on the website. An
  event's description is its hosts' own text and is left as written. (owner, 2026-12-22.)
- **PRIV-54** [apps] It is clear when what I write will be public. While the text field has the
  focus, a line right above it says "Public on <short address>" with an information icon; the icon
  explains that anyone on the web can read it and asks not to post private information (address,
  phone number, e-mail). In a channel that is published on the website, and when answering any
  message of it (thread, reply, comment). (owner, 2026-12-22.)

- **PRIV-55** [all] Who can read a group: only `private` limits reading. The groups relay serves an
  open or a closed group, and an open or a closed event's chat, to every member of the belfry
  (zooid `CanRead`); `closed` limits who joins and who writes. So an app says "Only the people in
  it can read it" only for a private group, and "Every member of <community> can read it"
  otherwise, in every place that says who sees something: the menu, Settings, New group (a line
  under the choice), a to-do's place, an e-mail's draft, a link. No lock for closed. (Lead,
  2026-12-25, after wrong promises were found on the web and the iPhone.)
- **PRIV-56** [phones] Nobody can see that the same phone is used in two communities. "What's important is, on the
  phone, to generate a private key for each community, so that somebody cannot link the same device to
  multiple communities." (owner, 2026-12-25.) A key per community, each made at random on its own: not
  derived from a master key (open: the owner asked which; the lead's advice is independent keys). The
  push address is the other link: today a phone gives the same one to every belfry (docs/push.md), so the
  gateway should give each belfry its own stand-in for it. Not built.
- **PRIV-57** [all] A device removed under Devices clears itself, also when it was closed at that
  moment and is opened much later (docs/encrypted.md §16.6). For that the belfry remembers a removed
  device for 10 years: its device key, the account, when, and the name of the device that removed it.
  Nothing else. Within seconds when it is open. (lead, 2026-12-26, found while testing the app for all
  communities.)
