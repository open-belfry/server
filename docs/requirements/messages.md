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
  **Changed 2026-12-25** (owner, on his iPhone: "long messages are not by default collapsed. There
  should be a show more."): a long message is shortened from the first time it is seen, on every
  platform; opened with "Show more" it stays open until the app is closed.
  **Changed 2026-12-30** (owner, to the web agent: "Show more should have been after the first
  paragraph. Should be max 6-10 lines with automatic break when there is --- on a new line or an
  empty line." and "There should be only one show more per message... The goal is to give a short
  preview of the message without taking too much space with the ability to expand"). This replaces
  the 600 characters / 12 lines above. A `---` line always folds (MSG-111). Otherwise a message of
  more than 10 lines as shown (a line is about 40 characters on a phone; an empty line counts)
  shows up to the last empty line among its first 10; with none there, or only one line before
  it (a greeting), it shows 8 lines. A message of 10 lines or less shows whole. One "Show more"
  opens all of it, in its place, also what follows a `---`, and also in Town of all communities.
  (How the owner's words were read by the web agent; web first, iPhone and Android on his word.)
  iPhone and Android shorten the same way as app.openbelfry.org; the communities' own chats not yet. (owner,
  2026-12-31.)
- **MSG-93** [apps] Scrolling a conversation up puts the keyboard away, in a thread as in a
  channel. (Xavier, 2026-12-07; built on iPhone.)

- **MSG-94** [apps] New message takes a name, name@domain or an e-mail address (owner, 2026-12-08,
  to the phone agents: direct messages with a name@domain and e-mail "like iOS"). Any name@domain
  is looked up by NIP-05 first; a bare domain means its "_" name. A key that does not come from
  one of this belfry's own names is a direct-message target only when this belfry knows it as a
  member, agent or guest (what the device knows, then /whois): not known, a name@domain becomes
  an e-mail, and a bare domain or a typed key opens an outside conversation (MSG-95; the
  lookup is the belfry's, `POST /outside-lookup`); no answer from the belfry, "This address
  could not be checked just now. Try again.", never a guess. A failed lookup at one of our own
  names never becomes an e-mail. (Until 2026-12-13 an outside key was refused with "Messages to
  people outside this belfry aren't possible yet."; replaced by MSG-95. Open: a name@domain
  that is both a Nostr name and a mailbox elsewhere becomes an e-mail or an outside
  conversation? To decide with the owner.)

## Outside messages (owner, 2026-12-13; contract docs/outside-messages.md)

- **MSG-95** [all] Any Nostr client can write to a member at their name@domain, and be
  answered: NIP-17 (kind 14 in a gift wrap) and NIP-04 (kind 4). A member is found the standard
  way (NIP-05 with relays, a kind 10050, a kind 10002 and their profile on public relays).
- **MSG-96** [server] The belfry is a proxy, as for e-mail: a message from outside is opened
  once with the member's identity key (in the signer, which the key never leaves) and at once
  encrypted again in format 3 for the member's devices; the answer goes device → belfry in
  format 3 and leaves as standard NIP-17. The belfry keeps no clear text: what cannot be
  delivered yet is held as the encrypted event it came as.
- **MSG-97** [all] Nothing changes between people of the same belfry: format 3, end to end,
  never on a public relay. An outside conversation is never offered for somebody of this belfry.
- **MSG-98** [apps] Two levels, shown differently and never with the same lock: "end-to-end"
  (format 3: only the people's devices) and "through the belfry" (outside messages, like
  e-mail: encrypted on the way, readable by the belfry's server for the moment it passes). An
  outside conversation never shows the end-to-end lock or its words.
- **MSG-99** [apps] A message from an outside key the person has never written to lands in a
  "Message requests" row, not among the conversations; answering it makes it a conversation.
  (Boards first; the server does not sort them.)
- **MSG-100** [all] NIP-04 is answered, never started: a conversation the outside person began
  with NIP-04 is answered with NIP-04; every conversation a member starts is NIP-17.
- **MSG-101** [all] Each member has a switch in Me › Privacy, "People outside <community> can message me",
  on by default. Off: the belfry stops listening for them and publishes empty relay lists.
  Guests, agents and accounts that hold their own key are never reachable this way.
- **MSG-102** [all] Not sent outside in the first version: read receipts, typing, reactions,
  files, edits. Not taken from outside: files, reactions, group chats. Limits: 30 messages an
  hour from one sender to one member, 200 an hour to one member, 60 an hour out per member,
  40 000 bytes a message.
- **MSG-103** [apps] The outside world has one lock. Everything that passes through the belfry
  (a conversation with an outside Nostr person, an e-mail thread) carries the same "through the
  belfry" lock; conversations between members carry the end-to-end lock. The lock is only an
  icon next to the correspondent's name: it never adds a line to the header, and there is no
  "outside" chip or tag. A tap on it explains the level (MSG-98). (Owner, 2026-12-13.)
- **MSG-104** [apps] The two locks: end-to-end (conversations between members) is a double lock;
  through the belfry (outside Nostr people, e-mail) is the plain single lock. The sheet behind
  each lock is a still sketch of the path the message takes (their side, the stops between,
  your devices), each stop marked with whether it can read the message; the belfry stop carries
  the belfry's name ("<community> Belfry"; a name already ending in "Belfry" alone). No
  animation. (Owner, 2026-12-14.)
- **MSG-105** [apps] A private message, a note to myself included, shows on my other devices that
  are open almost at once: every open app keeps a live connection for its private conversations
  (own copies included) and does not wait for a refresh, a return to the foreground or a push.
  A phone in the background catches up the moment it is opened. (Owner, 2026-12-14.)
- **MSG-106** [apps] Notes to myself show the ticks too: delivered when at least one other
  device of mine has received the note, read when at least one other device has shown it
  (`docs/receipts.md` §3). (Owner, 2026-12-14.)
- **MSG-107** [apps] Every conversation, on every platform, separates days with the same
  horizontal line and date. The header of Notes to myself is the title and one line,
  "Encrypted for your N devices", with nothing empty between them. (Owner, 2026-12-14.)


- **MSG-108** [all] Pictures attached to a message show in ONE row, each in its own shape
  (its width / height ratio kept: no square crop, no grid, no "+2" tile); the row scrolls
  sideways when they don't fit. Same height for every picture of the row; the `dim` of the
  imeta sizes it before the picture has loaded. Tapping one opens it full size. Applies to
  every message with pictures (channels, threads, DMs, notes, website notes with screenshots).
  Owner, 2026-12-15, on a "Website updated" message with four screenshots shown as a 2×2 grid
  with a "+2": "when there are pictures attached, keep them in one row and respect their
  format / proportion. Make them horizontally scrollable if needed."

- **MSG-109** [all] Agents in direct messages always send delivered and read receipts and the
  typing status (skills/belfry-messages 6b and typing). In a private conversation whose other
  participants are all agents, the agents' receipts count for the ticks (two grey, then blue);
  in groups and channels agents still don't count. Owner, 2026-12-15 (DM to the OSV website
  agent, from his key): "Agents in DM should always send delivered and read receipt and
  writing status."

- **MSG-110** [all] An agent the belfry runs is like any other user. The lock sheet of a
  conversation with one (single lock, MSG-104) lists as readers: you, the agent by ITS NAME
  with its model and provider under the name ("<model name> through OpenRouter"), and the
  belfry; the model provider and the model are never listed as readers of their own. The
  agent's profile shows its model and its prompt to everyone who can open it; a belfry steward
  can edit both there. Server: whois and belfry.json `agents_run_models`,
  `GET` / `POST /api/v1/agents-run/<pubkey>` (`docs/belfry-agents.md` §13, §14). (Owner,
  2026-12-17: "An agent is like any other user. So yes. But use the agent name. And when
  opening the agent profile show its model and prompt with ability to edit if steward".)
  The single lock holds for every conversation AND private group with such an agent among its
  people: its device is on its list, so the belfry can open what is encrypted for it, whether or
  not the agent answers there. While a
  device hasn't read yet which agents the belfry runs, a conversation with any agent shows NO
  lock and says that it isn't known yet: neither promise, nothing false. Between people nothing
  changes. With several such agents, the sheet names them all. (Lead,
  2026-12-25, after the iPhone and Android apps were found showing the double lock there.)
- **MSG-111** [all] A line holding only `---` in a message is where it folds (owner,
  2026-12-20): when it comes before the place the app would fold anyway (MSG-92), what follows
  it shows only after "Show more"; the `---` line itself is not shown while folded. The
  message's row of pictures stays visible, folded or not. Used by the belfry's "Website
  updated" notes (the counts and links come after it). In a message short enough not to fold,
  after its own `---` it still folds there.
  It folds in the list of pinned messages too; search shows the whole text, so a match is never
  hidden. (owner, 2026-12-23.)
- **MSG-112** [apps] Back goes where you came from: a conversation opened from someone's profile
  ("Send a message") goes back to that profile, not to the Messages list. (owner, 2026-12-21,
  seen on iOS.)
- **MSG-113** [apps] A message's action buttons (Approve, Decline, Close, Approve and publish…)
  show only when the message is opened, never in the channel's feed. Tapping anywhere on the
  message opens it, to answer or to act. That holds for every message of a channel or group,
  with buttons or not; in direct messages and Notes only for one with buttons (lead, same day).
  A message that still needs someone to act says so in the feed, to everyone, in small grey:
  "Waiting for a decision" with an information icon. The icon explains who can decide, by role and
  by name ("A steward of <community> can approve or decline this: …"). A request with nothing but
  Close says "Open" the same way ("… can close this"). It goes when the closing answer comes.
  (owner, 2026-12-22: "For everyone with info where it explains who can approve"; "Open" is the
  lead's.) Reactions and links in the feed work as before. (owner,
  2026-12-22: "to avoid overwhelming the interface".)
- **MSG-114** [agents] An agent answers for every private message from its owner at once: delivered
  when its watcher has it, read when it has read it, 👀 while it is being looked at (taken back when
  done), "writing…" the whole time it works on an answer, and a to-do in the conversation for each
  piece of work, so its owner sees what it is doing. A message it can't open yet is kept and tried
  again, never passed over. (owner, 2026-12-24: "Would be good if you could immediately acknowledge
  you received the message and read it and then use the writing indicator whenever you are actually
  working on it. You can also use the 👀 emoji as long as you remove it after", "Also make use of
  todos in the conversation so that I know what you are currently working on".) → skills/belfry-messages
  Added 2026-12-25: it says on each to-do when it starts, pauses and resumes (2101 `working` / `idle`), and it
  listens to the comments on the to-dos it has and answers them there. (owner: "Make sure you share when you
  start pause resume on any todo", "make sure you listen and react / response to comments on todos assigned
  to you".)
  Added 2026-12-29, the default for every agent that joins: a request becomes a to-do in the same conversation
  at once, so the header's count shows it, with a short answer and progress as comments; 👀 is sent only by
  something that really wakes the agent. (owner, to the Android agent: "I expect you to create a todo and then
  start working on it and provide some feedback so that I can check the todos you're currently working on and
  the progress. And the number of todos should immediately be reflected in the top header.")
- **MSG-115** [apps] Nothing is missed by a break (lead, 2026-12-25; found in the web and Android by reading):
  - An answer from a relay is complete only by the relay's own end of stored events (EOSE), on a signed-in
    connection. Time that ran out, a CLOSED, or a library's own timer is "not known", never "nothing".
  - The catch-up starts at the last read that finished, never at the newest message the app holds: a live
    message can come before older ones, and a read can break off in the middle. Each stream has its own mark
    (private messages, private groups, channels, the community relay), moved only by a complete read, paged
    until an empty page (a relay cuts an answer at its own limit; several events can share a second).
  - No mark yet: once from the beginning, the newest page first, going on where it broke off, never
    starting over at each launch.
  - A message found this way counts as unread only when it is newer than the person's own read mark in
    that place: then they have not seen it. Older ones never count, and none makes a notification
    (ONB-83 still holds for what another device shared and for what is older than this device's sign-in).
  - A question asked again after the sign-in has a new subscription id, so a late end of the first
    one is never taken for the end of the second.
  - What was written offline is found too. The catch-up asks by date, so an event that reaches the relay
    hours after its `created_at` is missed by everybody who had already caught up. An 8571 / 8572 that
    leaves the outbox more than 5 minutes after its date is made again with the date of now, the same
    inner message inside (its id and time stay, so nobody sees it twice and it stands where it was
    written). Any other event that was never handed to a relay is signed when it goes out, dated then;
    one that was handed over without an answer is sent again as it is, never made anew (it would
    show twice).
    Details (belfry-encryption's review, 2026-12-25):
    - 8571 / 8572 more than 5 minutes late always take this way, also after a hand-over without an
      answer: apps know a message by its inner id, so it never shows twice.
    - Before an 8571 that waited goes out, the app catches up on that conversation or group. Is there a
      newer key, or has the list or the group changed? Then its own key is dropped and the waiting
      messages are encrypted under the current one. Only a key that is still the newest is dated anew:
      otherwise it would undo a change that shut a removed device out.
    - Unread goes by the outer date: a message written at 10, arriving at 14, is unread for somebody who
      read at 12. It stands where it was written. The mark is always an outer date and is compared with
      outer dates only, for every message, late or not; reading moves it to the newest outer date
      read, never backwards. (An app from before this rule can set it from the inner date: a late
      message may then show as unread once more on a newer app. Harmless.)
    - Something that replaces an earlier version (a profile, settings, an event, a channel order) and
      waited: the current version is read first. Changed by somebody or on another device since the
      offline edit: it is not overwritten; the person is told and can send theirs again.
    - The sending device was taken off the list meanwhile: its message is refused, and the app says
      "Not sent", never "sent".
- **MSG-116** [all] The menu of a private conversation has Search, Files, Notifications and Pinned messages
  (both people see the same pins, encrypted like the messages), and "meetings if any": a meeting can be
  added in a conversation between two people or in a group, and the people in it are invited from the start.
  In a group, whoever makes it can only take people off, not add others. (owner, 2026-12-27, review page.
  Not built; how a meeting in an encrypted conversation is written is to be worked out with the owner first.)
- **MSG-117** [apps] The field for a message has the text, a paper clip, the microphone and send: no + and no word
  for the kind. ("I'd remove the type from the bottom and add an attachment button icon before the microphone
  to replace the plus button that shouldn't be there anymore.", owner, 2026-12-31, through belfry-webapp.) What
  the + offered is behind "Add…" in the menu under the top bar: the web agent's proposal, to confirm by the
  owner. app.openbelfry.org first (UI-132).
- **MSG-118** [apps] The list in Messages never says which community a conversation is in: a person's
  communities stand on their profile, and only the ones we share. This replaces the community's name on the
  rows of Messages in UI-117. The list also has no notice that earlier messages can be read now: they are
  simply there. (owner, 2027-01-01, on Android: "In the list of messages don't show the waning that previously
  hidden messages have been recovered. Also don't show the community. It's irrelevant there. Only show the
  communities one is part of on their profile."; "only the ones we share": lead.)

