# Messages: direct messages, notes, files, typing, link previews, sending

Prefix `MSG`. Contracts: docs/one-shape.md (Messages list, Notes, replies), docs/typing.md,
docs/link-previews-v2.md, docs/encrypted.md, docs/mail.md, the apps' SPEC (connection manager,
DM files: vectors/dm-files.json). Canvas: Messages https://claude.ai/artifact/R8UHkCSh7gQDxbyC5LEqSZ.
Encryption rules are in encryption.md.

## The Messages list

- **MSG-1** [apps] Every row is a face, the name in bold and one line (an e-mail thread's subject,
  else the last message); never an envelope icon (a small envelope may mark the corner).
  (owner, 2026-11-22)
- **MSG-2** [apps] No lock and no "Not encrypted" in the list; the lock shows only at the top of
  a conversation. (owner, 2026-11-23)
- **MSG-3** [apps] The Messages header shows my own address (username@domain).
  (owner, 2026-11-23)
- **MSG-4** [apps] A DM header shows the other person's face. A DM conversation has the same
  shape as any channel. → ui-rules.md UI-40

## Notes to myself

- **MSG-10** [apps] "Notes to myself" is the first row of Messages on every platform, always, also
  empty; it can't be unpinned, archived or deleted, never counts as unread, never notifies.
  "add as a default pinned thread in messages a message to yourself for personal notes. And
  explain it's encrypted only for your own devices. No one can read them." (owner, 2026-11-22/23)
- **MSG-11** [all] Notes are the direct conversation whose only participant is me; no typing
  events there. A note on a device that is not yet able to encrypt is kept on the device and
  sent once it can, never sent in clear on an account that can encrypt.
- **MSG-12** [apps] The fixed line when encrypted: "Encrypted for your own devices. Nobody else
  can read your notes, not the belfry's admins either." Where it is not end-to-end encrypted (an
  agent, an own-key account): "Private to your account. Not end-to-end encrypted on this
  account." — never the "nobody else" sentence there. Notes never show "Locked".

## Replies, reactions, menus

- **MSG-20** [all] Reply in a DM starts a thread under the root message (kind 14 with an `e` root);
  older apps show it in line. → docs/one-shape.md §3
- **MSG-21** [all] Reactions work in DMs and on thread replies. → vectors dm-reactions.json,
  reply-reactions.json
- **MSG-22** [apps] The DM hold menu has reactions, Reply, Copy text only: no Pin, no Make a
  to-do, no Copy link in this version (a DM has no address).
- **MSG-23** [all] Holding a reaction under a message (long press; on a laptop, also a right
  click) shows who reacted with that emoji and when: one row per person (picture, name, the time
  of their reaction), newest first, the viewer as "You"; when the message has several emojis the
  list can be switched between them. A tap on the reaction still adds or removes the viewer's
  own. Channels, groups, events, threads and direct messages alike. No wire change: the
  reaction events (kind 7, their author and date) are what is shown; in an encrypted
  conversation the list comes from the decrypted reactions on the device. "I should be able to
  long press on an emoji reaction to see the list of people who reacted with that emoji and
  when." (owner, 2026-11-29: web and iPhone now, Android later)
- **MSG-24** [all] A channel's stewards delete anything in it: a message, a whole thread (its
  first message and every reply), a to-do, an e-mail card, an event or group card. The author
  deletes their own. Belfry admins can too. The app asks first; what is deleted is gone for
  everyone and the channel's Activity log says who deleted whose message (never its text). Where:
  on the web the ⋯ menu that shows when hovering a message, like Discord (on a touch screen the
  hold menu); on iPhone a swipe to the left on the message reveals Delete, like in Mail (and it
  is in the hold menu); Android in its hold menu; and an open thread has Delete in its own ⋯ for
  its author and for stewards. Direct messages: only one's own, as today. "allowing stewards of
  a channel to delete a message or a thread or anything from the channel. And on iOS … swipe
  left to reveal … like one can do in the email app … on web app … the ... menu, when you hover
  … like on Discord … when you open the thread, there should also be a place to delete if you
  are the author or if you are an admin, a steward." (owner, 2026-11-29) → docs/moderation.md

## Files and pictures

- **MSG-30** [all] Pictures, files and audio recordings in DMs; one file per message event, a
  caption and several files grouped; up to 25 MB (guests 5 MB); a video is sent as a file.
  (owner, 2026-11-21) → vectors/dm-files.json
- **MSG-31** [all] Files in private conversations are encrypted on the device before upload; the
  belfry stores only ciphertext.
- **MSG-32** [all] Pictures show inline, never as a file link, when their type is an image
  (jpeg, png, gif, webp, heic/heif, or untyped with a picture extension). "Images should be
  displayed inline instead of linked as a file" (owner, 2026-11-22). Mailed pictures too.
- **MSG-33** [apps] An encrypted file opens in the app only as image, video, audio or PDF;
  anything else downloads.

## Typing

- **MSG-40** [all] "Lina is typing…" in DMs and in every channel, group, event chat, proposal and
  thread. (owner, 2026-11-21) → docs/typing.md
- **MSG-41** [apps] Sent at most every 4 s, shown for 6 s, best effort (never queued, never
  retried, never delays a message); never a notification, sound or unread count.
- **MSG-42** [apps] A device setting "Show others when I'm typing", on by default.
- **MSG-43** [apps] No typing events in Notes, in version-1 sealed conversations, in archived
  channels or from reading guests. In a format-3 conversation typing travels encrypted (ENC-41,
  docs/typing.md §7); an app that has not built that sends and shows none there, and never
  sends the clear kind 20100 into a private group.

## Link previews

- **MSG-50** [all] Link previews are built by the SENDER: the sender's app makes the preview while
  composing (picture, site, title, description), shows it above the field with ✕, and attaches it
  to the message. "Good idea. In fact for all" (owner, 2026-11-24). → docs/link-previews-v2.md
- **MSG-51** [all] Readers never fetch anything for a preview: not the outside page, not the
  belfry's preview endpoint. A message without a preview shows a plain link. The picture is only
  taken from the belfry's own Blossom.
- **MSG-52** [all] One preview per message: the first outside https link, never the belfry's
  own domain or subdomains (those get in-app cards, UI-35).
- **MSG-53** [all] In encrypted conversations a phone may attach a preview whose picture is
  encrypted like any photo there; the web sends none there (it can only fetch through the
  belfry, which would learn the link). → webapp.md WEB-10. Changed on 2026-11-24: v1 previews
  were fetched by readers through the belfry, which leaked links from sealed DMs for about an
  hour.
- **MSG-54** [apps] Sender-side fetching follows the safety rules (https, 443, no private
  addresses, 3 redirects, 5 s, 512 kB, images re-encoded small). → link-previews-v2.md

## Sending

- **MSG-60** [apps] One connection manager per app owns every socket: foreground check, keep-alive
  about every 30 s, a timeout drops the socket, quick retries. (owner, 2026-11-21, after a DM
  stuck on "sending…")
- **MSG-61** [apps] Direct messages never wait behind other queued items; the outbox has one lane
  per conversation, group and relay.
- **MSG-62** [apps] Send states are shown ("Still sending…", failed with Try again); a per-send
  timing trace sits in Diagnostics, with no secrets in it.
- **MSG-63** [apps] A permanent refusal (upload 4xx other than 401/408/429) fails that message;
  it never stalls the queue.
- **MSG-64** [apps] Catch up when the tab or app comes back to the foreground (a fresh
  subscription from the last event). (owner, 2026-11-23)
- **MSG-65** [apps] Metadata and the charter are always read without `since`; after a
  late authentication the subscription is sent again; "complete" and "absent" only count from
  an answer received after authentication. (lead, 2026-11-19) → iOS SPEC 19.42

## Ticks: sent, delivered, read

- **MSG-80** [apps] Under each of my own messages: the time and ONE mark, no words. Clock = not
  yet at the belfry; one grey tick = arrived at the belfry; two grey ticks = delivered to at
  least one other person; two ticks with the first blue = some have read it; two blue ticks =
  everyone has read it; red ! = failed. The WhatsApp convention, "because that's what people
  are used to". The same in private conversations, groups, channels and e-mail threads, on web,
  iPhone and Android. "Don't show the verbal status update for sending. Use the WhatsApp ticks
  reference." "Full ticks when delivered to at least one person. And only the first tick blue
  when some have read it. Two blue ticks when all read it." (owner, 2026-11-30) → docs/receipts.md
- **MSG-81** [apps] Tapping the mark opens the send details: the steps Sent · Arrived at the
  belfry · Delivered · Read (e-mail: Opened), each with its time. The first step is "Sent",
  never "Written". No summary sentence: a wait or a failure says why in one short line on the
  step it concerns. Tries, Try again, Discard and Copy details show only after an error or
  retries; a clean send shows only the steps. "Tapping on them should show the details."
  "Remove the text version summary above. Remove the tries below and copy details. Only show
  those when there has been an error and retries." "Written isn't a clear state. It should be
  Sent". (owner, 2026-11-30)
- **MSG-82** [apps] Tries count every attempt, the person's own Try again included; a failed
  message always names the step that failed and the relay's or the belfry's own words. A
  message inherited from an older build without a send job is given one or shown as failed
  with the reason, never left as "Not being sent right now" with 0 tries. (owner, 2026-11-30:
  "Number of tries is wrong since I tried again at least once.")
- **MSG-83** [all] E-mail: one tick = the belfry got it; two = delivered (the mail provider
  accepted it); blue = opened, known from a 1×1 picture the belfry adds to the outgoing mail.
  "it's fine since the recipient can decide on their own side if they want to allow such
  tracking pixel." (owner, 2026-11-30) See PRIV-37.
- **MSG-84** [apps] Read receipts are a setting under Me › Privacy, on by default; off works
  both ways (I send none, I see no blue, my e-mails carry no picture). People with receipts
  off are left out of "everyone". (owner, 2026-11-30)
- **MSG-85** [all] Receipts are "up to" marks (delivered up to, read up to), never one event per
  message; a group of more than 100 people has none and stops at one tick; agents and reading
  guests never count; Notes to myself has no delivered or read. (lead, 2026-11-30)
- **MSG-86** [apps] A receipt in a private conversation or private group travels encrypted like
  a message there, is never shown, never counted as unread and never pushed. (lead, 2026-11-30)

## E-mail as messages

- **MSG-70** [all] Mail to username@domain lands in the member's Messages; members answer from the
  chat; mail threads group by In-Reply-To / References, else subject. → docs/mail.md
- **MSG-71** [all] A member's own mail into a channel is posted as the member only when it passes
  DKIM or SPF aligned with its From.
- **MSG-87** [server] [apps] An e-mail sent from the address linked to a member's account to
  another member (`name@<domain>`) is that member's own message: it shows in the SENDER's
  Messages too, as the thread with the person they wrote to, like anything else they sent.
  "I sent an email from [my outside address] to [a member]@[the belfry]. I expect to see a
  new thread in my messages in the … belfry with it since that email has been sent with the
  email linked to my account in the bunker." (owner, 2026-12-05). Only for mail proven to
  come from that address (DKIM / SPF aligned, as for a member's mail to a channel). Not
  built: today the mail reaches the recipient only. To confirm: the wire.

## Owner's canvas comments of 2026-12-07 (boards drawn, not built)

- **MSG-88** [apps] In groups and channels the sender's small avatar shows beside other people's
  messages.
- **MSG-89** [apps] A reply that left by e-mail is a green bubble with "· by e-mail" after the
  time.
- **MSG-90** [apps] The failed-message sheet says "Attempts" (not "Tries", MSG-82) and has a
  "Belfry status" row that opens the belfry's status page. Server note: the status page is at
  belfry.<domain>/status today; <domain>/status does not exist.
- **MSG-91** [apps] One short card for a device that cannot open messages, reused everywhere: "N
  earlier messages can't be decrypted · Open Belfry on one of your other devices…" (ENC-18). It
  replaces the long waiting banners and lists, and also covers an older device that lacks the
  newest key. "Too long… avoid duplication. Reuse."
- **MSG-92** [apps] A long message (over about 600 characters or 12 lines) that this device has
  already shown opens shortened to 8 lines with "Show more" / "Show less"; the first time it is
  seen it shows whole. Kept per device; channels, threads and conversations between people;
  e-mails are untouched. (Xavier to the iPhone agent, 2026-12-07: "Make sure that long messages
  are shortened with show more unless it's the first time we see it." Built on iPhone; web and
  Android to follow on his word.)
- **MSG-93** [apps] Scrolling a conversation up puts the keyboard away, in a thread as in a
  channel. (Xavier, 2026-12-07; built on iPhone.)

- **MSG-94** [apps] New message takes a name, name@domain or an e-mail address (owner, 2026-12-08,
  to the phone agents: direct messages with a name@domain and e-mail "like iOS"). Any name@domain
  is looked up by NIP-05 first; a bare domain means its "_" name. A key that does not come from
  one of this belfry's own names is a direct-message target only when this belfry knows it as a
  member, agent or guest (what the device knows, then /whois): not known, a name@domain becomes
  an e-mail, and a bare domain or a typed key is answered with "Messages to people outside this belfry aren't possible yet.";
  no answer from the belfry, "This address could not be checked just now. Try again.", never a
  guess. A failed lookup at one of our own names never becomes an e-mail. (The membership check
  is the lead's ruling: an outside key cannot read this belfry's relay, so a message to it would
  never arrive, and their answer could not come in. TEMPORARY: the owner asked the iPhone agent
  the same day to "accept nip05 addresses to start a proper nostr dm conversation (user@domain
  or just domain)", his example a domain outside the belfry. That needs outside direct messages
  (delivery to the outsider's relays, a way in for their answers), proposed 2026-12-04, not
  decided, not built.)