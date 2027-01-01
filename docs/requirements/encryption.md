# End-to-end encryption

Prefix `ENC`. The current design is **format 3, one key per conversation**: docs/encrypted.md
(read §16–§28: where a later section and an earlier one differ, the later counts). Version 1
(docs/sealed.md, a letterbox key per person) stays readable; docs/sealed-v2.md was never built
and is withdrawn. Canvas: "Encrypted conversations" https://claude.ai/artifact/JrubHFFVtgRHFCGp1ePTqq.
Teaching page: the "How encryption works" explainer (private preview).

## What it protects, said plainly

- **ENC-1** [all] The belfry, its admins and anyone reading its disks cannot read the content of
  private messages, Notes and private groups. (owner, 2026-11-20: DMs must not be readable by the
  belfry's admins)
- **ENC-2** [all] Apps and pages say plainly what it does not protect: the belfry issues the
  device lists, so a dishonest belfry or someone holding a person's mailbox can add a device and
  read NEW messages from then on (every device of that person shows the addition, with Remove);
  the belfry sees who writes to whom, when, how much; a removed device keeps what it fetched.

## Keys and devices

- **ENC-10** [all] Every device (browser, app) makes its own key at sign-in; that key never leaves
  the device. The identity key stays in the belfry's signer and plays no part in encryption.
  → privacy.md PRIV-30
- **ENC-11** [all] "We need to trust any device that entered the 6-digit": a device that signed in
  with the code is on the person's device list at once and reads and writes NEW messages at
  once; nobody has to approve it first. (owner, 2026-11-23)
- **ENC-12** [all] The belfry publishes each person's device list: device public keys only.
  "The details of the devices of correspondants should never be shared for privacy": others see
  a person and a device count; only my own devices have names (from my own sessions).
  (owner, 2026-11-23)
- **ENC-13** [all] For earlier messages a new device asks; my other devices show ONE card: the
  addition, with "Share earlier messages" (the button) or "Remove this device". No hand-over by
  the other person's devices in v1. (owner, 2026-11-23) Changed by the owner on 2026-12-07 (not built): the
  card has a third choice, "No need": it closes the card on every device of mine and the new
  device keeps only new messages. Order: Share earlier messages / No need / Remove this device.
  Wording by the owner the same day: body "It can only read new conversations. If this wasn't
  you, remove it."; the button reads "Share previous conversations". To confirm by the owner:
  the new device also reads new messages in conversations that already exist, so "new
  messages" may be the truer word.
- **ENC-18** [all] (Owner, 2026-12-07; replaces the "Earlier messages… Ask for them" line; not
  built) A new device says one thing about what it cannot open: "N earlier messages can't be
  decrypted" (in a conversation: that conversation's count), then where to go: with one other
  device, "Open Belfry on <that device> to share the encryption key with this device."; with
  several, "…on one of your other devices…", linking to Devices. No "Ask for them" button: the
  new device asks by itself at sign-in, and the count is what the device can count itself
  (messages addressed to it whose key it does not hold).
- **ENC-14** [all] Withdrawn on 2026-11-24: the "These devices can read your messages" first screen
  / card after sign-in. Instead, Notes to myself's header carries the subline "Encrypted for your N
  devices"; tapping the header opens Who can read this. "I'd just remove this message altogether.
  I'd just have as a subline in the header of notes to myself 'encrypted for your x devices'"
  (owner, 2026-11-24). Who can read this and Me › Devices still list every device with Remove.
- **ENC-15** [all] At most 20 devices per person (a 21st is not listed and says "Remove one to read
  encrypted messages here"; nothing is evicted); at most 100 devices per encrypted conversation.
  Idle is never removal: a device leaves the list only when its session is revoked, signed out
  or expires.
- **ENC-16** [all] A member's own agent may read their encrypted conversations only through a
  setting on the agent's profile, off by default ("Give access to my private messages and private
  groups"), and only "from that moment on". (owner, 2026-11-23)
- **ENC-17** [all] My own list of devices says what each one is, when it signed in and lets me
  remove it: "List of devices should allow me to remove them. Also show date time not only date
  and make sure it records and says what device it is." (owner, 2026-11-30) Every chat session
  records its device when it is made (a browser: its browser and system; a phone app: the
  `device` it sends) and a session made before names itself at the next start
  (`POST /api/v1/sessions/device`). A row shows the device, else the app's name ("Belfry for
  Android", "Chat in a browser"), never "A device"; the date and time it signed in; when it was
  last active; Remove. Names are for the owner only: the published lists stay keys (ENC-12).
  → encrypted.md §29

## Conversations and keys

- **ENC-20** [all] The sender makes a conversation key (a key pair; the public half names it),
  stores a copy of the secret for every listed device of every person, and each message names
  its key. A new key when a device list or the people changed, or after 30 days. Two keys made
  at once are fine. (owner's model, 2026-11-23)
- **ENC-21** [all] A device sends only with keys made by its own account's devices (private groups:
  the contract's exception), never with a key the belfry made for e-mail.
- **ENC-22** [all] Private groups are encrypted too, everything in them except what the relay or
  the belfry must read in clear (membership, metadata, roles); a joiner reads only from joining.
  (owner, 2026-11-23) → encrypted.md §16.9
- **ENC-23** [all] Mail into a private conversation or private group still works: the belfry
  encrypts it as a sender and forgets the clear text; the app says it came by e-mail.
  (owner, 2026-11-23)
- **ENC-24** [all] Buttons keep working in private groups; the belfry never learns file keys.

- **ENC-25** [apps] (Owner, 2026-12-07) A message is always sealed: no "Not sealed" mark under a
  message and no unsealed state to show ("In which scenario would that happen? I don't see any.
  It should always be sealed. So remove that."). To confirm by the owner: whether the "Not
  encrypted" mark of a conversation that cannot be encrypted (ENC-60, guests) and the unsealed
  Notes line go too.
- **ENC-26** [apps] (Owner, 2026-12-07) A one-to-one conversation shows nothing about the other
  person's devices: no "signed in on a new device" line, no offer to share history with them
  ("That's the problem of the other person. Not yours."). Their earlier messages are their own
  devices' business (ENC-13).
- **ENC-27** [all] (Owner, 2026-12-07; under discussion, boards are drafts, not built) In a private
  group a new member sees only the messages from when they joined (the default since
  2026-11-23); a member can share the earlier ones with them, and everyone in the group is told
  who shared. Open: any member or stewards only; everything or a range; a line in the group or
  also a notification. The contract needs a manual history share for groups before any app
  builds this.

- **ENC-28** [all] (Owner, 2026-12-07; not built) A newly added device cannot remove other
  devices for 24 hours: only a device added more than 24 hours ago shows the trash icon and
  "Sign out every other device". To confirm by the owner: the person whose only other device is
  lost or stolen (they would wait 24 hours to remove it).
- **ENC-29** [apps] (Owner, 2026-12-07) The person never sees the internals of encryption ("to
  check how to lock it", "new device isn't ready", "can't check them like others"): only what
  matters to them, e.g. "Not sent yet: the belfry can't be reached." Permission actions (Allow
  and the like) are instant for the person; waiting on the belfry is never shown as "not allowed
  yet" (UI-71).
- **ENC-30** [all] (Owner, 2026-12-07) A message goes to whichever devices of the recipient are
  ready; a device that is not ready yet is not the sender's problem and never holds the message.
- **ENC-31** [all] (Owner, 2026-12-07; the second way is not built and changes ENC-13's "no
  hand-over by the other person's devices") When a conversation's key changed, the line offers
  both ways: "Open Belfry on <my other device> to share the new key with this device, or wait
  for <the other person> to share it with you" (a group: anyone in the conversation), with a
  "Why?" that explains when keys change. The same for history after losing every device: the
  people I chatted with can share it.
- **ENC-32** [apps] (Owner, 2026-12-07) The app knows whether I have other devices, so it never
  asks "No other device?": Start fresh is titled "No more access to your other devices?", lists
  them with the trash icon, and offers to remove the ones I can't reach any more.

- **ENC-33** [apps] (Owner, 2026-12-07) Wherever the app says "your devices" it gives the number:
  with more than one, "your 2 devices", linking to the list of devices; with only one, it names
  the device ("Only this iPhone"). Notes to myself: "Encrypted for your 2 devices."

## Never decide by absence, never fall back

- **ENC-94** (until 2026-12-17 a second ENC-30) [all] Never decide by absence: no list known for a person = Held, whatever the wait;
  "which devices does this account have" is always one of three answers (a list / a service key /
  no list), never two. (Android review, 2026-11-23) → encrypted.md §17.1, §20
- **ENC-95** (until 2026-12-17 a second ENC-31) [all] Once encrypted, never clear: a conversation a device has ever seen encrypted
  never sends unencrypted; what can't be encrypted is held on the device with its text kept and
  words that say why. An unencrypted event in an encrypted conversation is marked "Not
  encrypted" and never acts on anything.
- **ENC-96** (until 2026-12-17 a second ENC-32) [all] A device out of the list never sends into an encrypted conversation. Format 3:
  the composer stays; what it sends is held with "This device isn't set up for encrypted messages
  yet · Try again" (docs/encrypted.md §3); no version-1 lock UI on a format-3 belfry. Version 1:
  the composer was replaced by the locked line. (lead, 2026-11-22 / 2026-11-24)
- **ENC-97** (until 2026-12-17 a second ENC-33) [apps] The states, with words, never a blank or a spinner without end: Opening ·
  Can't be read on this device (Ask for earlier messages) · Held (Try again; text kept) · Not
  encrypted (no lock). A locked view names the device that can unlock it and when it was asked.
- **ENC-34** [all] Every device checks its own account's lists and shows a card for every device
  added (also one added and removed while offline); two different lists of the same number show a
  warning that doesn't go away by itself.
- **ENC-35** [all] No backdating: key and message events carry the time of sending; the relay
  refuses one more than 5 minutes off.

## What is never done in encrypted conversations

- **ENC-40** [apps] Link previews in sealed (v1), format-3 conversations and private groups: only
  built by the sender's phone (it fetches the page itself) and attached inside the message with
  the picture AES-GCM encrypted; readers never fetch; the web sends none there (a browser can't
  fetch the page). → docs/link-previews-v2.md (lead's ruling, 2026-11-24)
- **ENC-41** [all] Typing in a format-3 conversation is itself encrypted: the ephemeral kind
  28572, framed as a message, only ever with a conversation key the device already holds (never
  a new key, never an envelope for it). None in version-1 sealed conversations or Notes. (owner,
  2026-12-08, asking that agents report when they are writing; replaces the lead's "no typing in
  encrypted conversations" of 2026-11-21) → docs/typing.md §7. Agents send it now; the apps show
  and send it when the owner says so.
- **ENC-42** [all] Events, tickets, check-in and proposals exist only outside private groups in
  this version; announcements by e-mail and mention digests don't exist for a private group.

## Rollout

- **ENC-50** [team] Order set by the owner: a canvas of every screen first, then the web proven
  working, then Android, then iOS, "asking his confirmation between each step". (owner,
  2026-11-23)
- **ENC-51** [all] Switched per belfry (`belfry.json` `encrypted.format` 1 | 3), belfry.sh first
  (the trial, 2026-11-24); apps read both formats before any switch and write the one the belfry
  names. One way: a device that has seen format 3 for a belfry never writes format 1 there again.
- **ENC-52** [server] A switch needs first: the relay rule (key and message kinds served only to
  the account in `p`), device lists on, and the phones warned (they go quiet for new private
  messages there until they build format 3; the owner accepted this for belfry.sh).
- **ENC-53** [all] Version-1 messages stay readable where the device holds the letterbox secret;
  after the switch no app writes v1 rosters, anchors, requests or hand-overs; the §5.7 self-join
  code is removed.

## Guests

- **ENC-60** [all] Guests stay out of encrypted conversations for now: a conversation with a guest
  is not encrypted (one that already was holds: "this encrypted conversation now includes a
  guest"), guests can't post in private groups ("Guests can't take part in private groups yet"),
  a guest's session doesn't run encryption. (owner, 2026-11-23) → encrypted.md §25 **Replaced by
  ENC-61 on 2026-12-15.**
- **ENC-61** [all] Guests take part in encrypted conversations like members: their sessions are
  devices with lists, they make and use keys, they read and write. Owner, 2026-12-15: "No reason
  why a guest couldn't be part of an encrypted conversation." Groups and threads (ENC-63, ENC-64)
  need no one else's device list from the members relay, so guests take part there now. People
  conversations with a guest stay unencrypted (held when already encrypted) until the public
  relay exists (owner, 2026-12-15: wait for it). No device list goes on any public relay.
  → encrypted.md §32, event-applications.md §10
- **ENC-62** Replaced on 2026-12-15 by ENC-63 and ENC-64 (it said: one shared key per conversation
  group, made only by a host's device).
- **ENC-63** [all] Every private group of devices has one current shared keypair, its group key,
  wrapped for every device of every member. It rotates at every change of its members' devices
  and on a schedule (30 days), and any member's device in any app may rotate it. Its current
  public half is always findable, with proof: announced by the device that made it, vouched for
  by a belfry-signed label naming that one device as a member's (never anyone's device list:
  ENC-26); never signed or held by the belfry. Owner, 2026-12-15: "Each member device has its own nsec/npub pair, but there
  should be mostly only one shared nsec/npub per group of devices that rotates at every change in
  the list of devices or on a schedule. In any case, the idea is that it's always clear what's the
  latest npub of the group so anyone can start a new thread with the group". Applies to an
  event's hosts group first; to every private group next. → event-applications.md §5, §12
- **ENC-64** [all] Whoever starts a thread with a person or a group, from any app, makes the
  thread's key: wraps it once for the group's current public key and for their own devices, and
  writes the thread with it; the group's members open it with the group key and from then on read
  and write the thread with it. Owner, 2026-12-15: "The first person to initiate the conversation
  (in this case the applicant) generates a shared nsec as metadata and encrypts the message for
  the npub of the co-hosts group. The members of that private group then receive the shared nsec
  that they can use to decrypt and encrypt the messages for this thread." and "Forget about chat
  or phone apps, any app. So anyone starting a thread with anyone or any group should be able to
  generate a secret (shared nsec)." No trust levels between apps ("that complexity is not
  warranted"). → event-applications.md §6

## Withdrawn (do not bring back)

- **ENC-90** Withdrawn on 2026-11-23: §5.7 "a device adds itself" of version 1 (flag never turned
  on).
- **ENC-91** Withdrawn on 2026-11-23: sealed v2 (a copy per device, belfry-signed lists).
- **ENC-92** Withdrawn on 2026-11-23: the "strict rule" (belfry refusing messages under a key made
  before a device was removed): an honest belfry already blocks a removed device, a dishonest one
  would ignore it.
- **ENC-93** Withdrawn: idle removal of devices (§3 "used in the last 30 days").

## The belfry identity for browsers (2026-12-18)

- **ENC-98** (replaced by ENC-105, 2026-12-23) [all] A browser can't be trusted to keep a private key for long. An account with no
  phone app reads and writes its encrypted conversations through its identity key in the belfry's
  signer; a new browser session reads everything, old conversations included. Contract:
  docs/encrypted.md §33.
- **ENC-99** (replaced by ENC-105, 2026-12-23) [all] An account with a phone app is unchanged: its devices hold the keys and the
  belfry can't read. Per account, not per conversation, for now. No notice to members.
- **ENC-100** [apps] Nothing changes on screen except the lock: single lock ("Your belfry can read
  this") when any participant reads through the belfry, double lock when none does; the lock sheet
  says how this conversation is encrypted.
- **ENC-101** [all] Member-to-member messages in the standard Nostr form (NIP-17 through the
  bunker) are to be revisited later; not part of this change.
- **ENC-102** [team] Order: contract reviewed by the encryption agent, then server and web (votc
  first), phones after the web is proven.
- **ENC-103** [server] The belfry acts on its own only with its own key (owner, 2026-12-18:
  "Belfry can only act on its own when using its own private nsec"). Anything signed or opened
  with a member's key comes from that member through one of their open sessions. Existing server
  parts that use a member's key with no session open are to be listed and brought to the owner
  (outside messages opened on arrival, a member's e-mail posted in a channel as the member, an
  accepted applicant's agreement ticks); nothing changed yet.
- **ENC-104** [server] Under ENC-103 (owner, 2026-12-18): (a) an outside Nostr message is not
  opened as it arrives; it waits for one of the member's sessions. (b) A member's e-mail posted
  as the member: only when the member turned on an account setting "let the belfry sign for
  e-mails sent from my address" (off by default: owner, 2026-12-23); otherwise it is posted by the
  belfry, naming them. (c) An
  applicant signs their own charter agreements when they tick the boxes, through their session;
  the belfry never signs them at acceptance. Not built; with the encryption change.

## The belfry holds members' keys, as their remote signer (2026-12-23)

"Applications are fine to share with the hosts' identities on the belfry so that they can always
recover with an email login. Sending to the devices it's high security only for private groups
between existing members and on demand. When a new cohost comes, like for any other group, existing
members get the option to share history with the new member. The belfry keeps the private key of each
member and should be trusted. We just need to make sure it can only access it as a bunker/remote
signer so whenever a valid session is asking to sign something. The belfry can never use such private
key of a user on its own. Every use needs to be logged and linked to a session that has been
approved." (owner, 2026-12-23.) Contract: docs/member-keys.md. Not built.

- **ENC-105** [all] By default what is encrypted for a person is encrypted for their identity key, which the
  belfry's signer holds: whoever signs in with the 6-digit code reads their messages, old ones
  included. Replaces ENC-98 and ENC-99 (which made it depend on having a phone app).
- **ENC-106** [server] The signer uses a member's key only when an approved, open session of that member
  asks for that very use, and proves it with its own signature. No other part of the belfry can: not a
  job, not an admin, not the server's own code. Whatever the belfry does by itself it signs with its
  own key and names the person (ENC-103).
- **ENC-107** [server, apps] Every use of a member's key is logged and tied to the session that asked: when,
  which session, what kind of use, whether it was refused; never the content. The member can see it.
- **ENC-108** [apps] High security (only the members' own devices hold the keys; the belfry can't open it)
  is chosen on demand, for a private group between existing members. Never the default.
- **ENC-109** [all] Applications to an event are encrypted for the hosts' identities, never their devices, so
  a host always gets them back by signing in.
- **ENC-110** [all] Someone who joins a group (a co-host included) reads from then on; the members already
  there get the option to share the earlier messages with them. Nothing is shared without a member
  choosing it. (Changes event-applications.md §6, where it happened by itself.)

- **ENC-111** [all] No card for a device that was added and removed again while this device was away
  (the owner, 2026-12-25, on "A new device was added and removed while you were away": "This button
  ok doesn't work. But also I don't think that that message should exist."). It mostly told people
  about their own browser that signed in and out. The card for a device that is still there stays
  ("asks for your earlier messages"), and so does the warning about two different lists. This changes
  ENC-34's "also one added and removed while offline" and docs/encrypted.md §17.7.
- **ENC-112** [all] The card about a new device says what it is, and offers only what makes sense. (owner,
  2026-12-25, on his iPhone: "it feels like I've already shared the history on that new device … I need
  to know what device it is. And from which location, if possible.") What had happened: the "new device"
  was his own sign-in on the community's website, which the app could not tell.
  - The card names the device and its app or place: "Chrome on Mac", "Safari on iPhone, on
    opensourcevillage.org". The names come from the member's own `GET /api/me/sessions`
    (`sessions` and, for the website, `website`), never from the published list.
  - A sign-in on the website is never offered earlier messages and never gets a key pack: it only
    reads application threads. It asks nothing; the list of devices shows it, with Remove
    (`POST /api/me/sessions/revoke` with its `client_pubkey`).
  - A key that both lists name counts as a website sign-in: no Share, no key pack.
  - A key that neither list names is asked for again; until it is known: "A device this app can't name",
    Remove, no Share.
  - Answered on one device, the card goes on all of them; each belfry is answered apart, so the card
    names the community where the app shows several.
- **ENC-113** [server, apps] Where a device signed in (city and country, roughly) is shown to its owner
  only. The address (IP) it was read from is not kept, the lookup is made on the belfry itself, never by
  an outside service, and other people never see it. (owner, 2026-12-25: "from which location, if
  possible"; how: lead. Not built.)
- **ENC-114** [server, apps] A private group never becomes public: opening it to everyone always makes a new
  group. The private one stays as it is, with its history, and can link to the new one; the belfry refuses
  the change (409 `always_private`). A public group can still become private. (owner, 2026-12-27: "Yes,
  always a new group".)
- **ENC-115** [all] A conversation with a guest is to be end-to-end encrypted like any other: "It's just that
  it has to happen over the public relay (and say so in the details of the encryption)". (owner, 2026-12-27.)
  So there is no "not encrypted because of a guest" mark to design. NOT built: it needs the public relay
  (SRV-78), and a way for a guest to learn which devices to encrypt for without publishing anyone's device
  list (ENC-26, ENC-61). Until then such a conversation shows no lock, as today.
- **ENC-116** [all] Nobody has to handle a belfry's key: "I shouldn't have to add the belfry key to my
  devices." The belfry is the member's remote signer, and uses a member's key only for something signed by
  an approved device of that member (ENC-105…107). (owner, 2026-12-27. What an app does when a community's
  own key changes is still open.)
- **ENC-117** [all] Any group of more than two people uses Belfry's own group format, private, closed or open,
  inside a belfry and across several. No NIP-17 groups. (owner, 2026-12-28, replacing two answers of the same
  day: "groups are not really well spread on Nostr, so it doesn't matter that much to follow the Nostr format
  for groups … for groups of more than 2 people, we should have our own format".)
  - Only an OPEN group is unencrypted: "unless the group is open, to always encrypt the group, the content of
    the group". This changes PRIV-55 for closed groups, which every member of the belfry can read today.
  - The group's members decide how people come in (they apply, or are invited) and whether a newcomer gets the
    history: "It should be under the full control of the members of the group".
  - Each group has a description and a kind of manifest; learn from chorus.community first.
  - The group's stewards decide, the other members vouch by reacting. Closed groups that exist stay as they are;
    their stewards can turn encryption on. No guests in an encrypted closed group until guests can hold keys.
    Event chats stay as they are. (owner, same day: "Yrs only stewards and others vouch (react)", "Ok", "Ok".)
  Go given for the web chat on openbelfry.org and app.openbelfry.org only (owner, same day: "Go ahead and update
  webapp and app"). Contract being written: docs/closed-groups.md. Groups across belfries need ENC-106 and
  ENC-107 first.
- **ENC-118** [all] What is encrypted for members' identity keys is not described as readable by the belfry.
  (owner, 2026-12-28, on the lock words "Your belfry can read this": "Update. It's not true that your belfry
  can read it. Only people who have access to your private key can read it. And it is kept safe on the
  belfry. It's like having your key in a key box in the belfry. Sure people can destroy the box and get your
  key. But that would leave a trace and it's not the intent.") That an administrator could in theory reach a
  key is a footnote in the docs, not a line in the apps (owner, same day). The new words are not chosen yet:
  UI-89, MSG-104 and docs/expenses.md §5 change with them. Two limits until then: "would leave a trace" is
  written nowhere as a fact before ENC-106 and ENC-107 are built; and where the belfry's own software opens
  the message to do its work (an outside Nostr person, e-mail, an agent the belfry runs) the words must still
  say so (the lead, to be confirmed by the owner).
- **ENC-119** [server] The groups relay refuses anything readable in a private group, whoever sends it: an old or
  faulty app gets an error instead of posting in the clear. (owner's yes, 2026-12-31; infra/groups-relay/README.md,
  patch 0007.)
- **ENC-120** [all] Sharing earlier messages with a device is the whole answer: the card goes away on every
  device, and nothing more is shown that asks for an OK, on the device that shared or on the one that
  received. A device that failed to share says so on the same card, with Try again. The card about a NEW
  device stays as it is until it is answered (ENC-112). (owner, 2027-01-01, on Android: "after sharing past
  messages with another device, there is no need for another message that requires a ok."; the failure: lead.)

