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

- **ENC-30** [all] Never decide by absence: no list known for a person = Held, whatever the wait;
  "which devices does this account have" is always one of three answers (a list / a service key /
  no list), never two. (Android review, 2026-11-23) → encrypted.md §17.1, §20
- **ENC-31** [all] Once encrypted, never clear: a conversation a device has ever seen encrypted
  never sends unencrypted; what can't be encrypted is held on the device with its text kept and
  words that say why. An unencrypted event in an encrypted conversation is marked "Not
  encrypted" and never acts on anything.
- **ENC-32** [all] A device out of the list never sends into an encrypted conversation. Format 3:
  the composer stays; what it sends is held with "This device isn't set up for encrypted messages
  yet · Try again" (docs/encrypted.md §3); no version-1 lock UI on a format-3 belfry. Version 1:
  the composer was replaced by the locked line. (lead, 2026-11-22 / 2026-11-24)
- **ENC-33** [apps] The states, with words, never a blank or a spinner without end: Opening ·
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
  a guest's session doesn't run encryption. (owner, 2026-11-23) → encrypted.md §25

## Withdrawn (do not bring back)

- **ENC-90** Withdrawn on 2026-11-23: §5.7 "a device adds itself" of version 1 (flag never turned
  on).
- **ENC-91** Withdrawn on 2026-11-23: sealed v2 (a copy per device, belfry-signed lists).
- **ENC-92** Withdrawn on 2026-11-23: the "strict rule" (belfry refusing messages under a key made
  before a device was removed): an honest belfry already blocks a removed device, a dishonest one
  would ignore it.
- **ENC-93** Withdrawn: idle removal of devices (§3 "used in the last 30 days").
