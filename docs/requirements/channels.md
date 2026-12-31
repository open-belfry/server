# Channels, groups, followers, summaries

Prefix `CH`. Contracts: docs/one-shape.md, docs/archive.md, docs/membership.md, docs/followers.md,
docs/push.md, docs/mail.md, docs/roles.md, docs/charter.md, docs/actions.md. Canvas: channels,
home.

## The list (Town)

- **CH-1** [apps] No "follow" for the menu: the Town list = channels pinned for everyone, then
  channels I pinned, then channels where I was mentioned, posted or reacted in the last 30 days
  (opening one doesn't count), by newest activity. Computed on the device. (owner, 2026-11-22)
  → docs/one-shape.md §1
- **CH-2** [all] The main channel (`general`, shown "Townsquare") is always first in everyone's
  list; its Settings say "Townsquare is always first in everyone's menu" instead of a disabled
  control.
- **CH-3** [apps] "Add a channel" (＋ on Channels): typing filters the known channels, "Create"
  comes last. Any member may create a channel. There is no "All channels" screen. A channel not
  in my list opens as a preview; writing or reacting brings it in. (owner, 2026-11-22)
- **CH-4** [apps] Members is a row of the list with its count and "N requests waiting for you";
  pending requests (agents, people, my groups) show at the top of the members directory. There
  is no separate Requests row. (owner, 2026-11-15)
- **CH-5** [apps] Belfry admins order channels and categories (hold and drag); the order is
  shared by everyone. → `belfry:channel-order`

## Header

- **CH-5** [apps] Under a channel's, group's or topic's description in the header, "More" shows
  only when the description is too long and was cut off. "only show more if the description is
  too long and had to be cut off" (owner, Cards v73, 2026-11-24)

## Pins

- **CH-10** [all] Pin for everyone (belfry admins) and Pin for me (anyone); a person's own pins
  are private (encrypted to themselves). Guests keep their pins on the device. (owner, 2026-11-22)
- **CH-11** [all] Pinned messages in a channel are pinned by channel or community admins; each
  person may hide one ("Got it, hide").

## Settings

- **CH-20** [all] A channel's Settings, top to bottom: Name and Description; Who can read it;
  Posts; E-mail; Pin. Nothing about notifications there. (owner, 2026-11-22)
- **CH-21** [all] Every member has the channel's Settings row with "Pin for me" and "Notify me
  of everything"; admins see the rest.
- **CH-22** [all] Who can read it: Members only (default for new channels) / Public (asks first) /
  Closed (people apply; channels and groups, never `general`). A Private group has no Public
  choice. (owner, round 6, 2026-11-18)
- **CH-23** [all] Posts: switches for Messages, Threads, Events, Proposals, all on by default, at
  least one stays on; with Messages off the composer offers only the kinds that are on.
- **CH-24** [all] E-mail: the channel's address is shown to whoever may edit the channel and
  editable only by the belfry's admins, with a live check; it is not shown in the pull-down.
  "E-mails from anyone" (shared inbox) and "Forward e-mails" sit under it.
- **CH-25** [all] Settings of different channels never conflict or override each other: every
  per-channel setting is stored under the channel's own name (one replaceable event per channel,
  never one shared by all). (owner, 2026-11-22, after one channel's inbox switch turned another
  off and mail was lost)
- **CH-26** [apps] Saving settings returns at once and rides the outbox; a final refusal shows a
  red mark by the channel's name with Try again / Discard. A switch shows Loading until the
  admin list has arrived.

## Groups

- **CH-30** [all] "There is a clear distinction between the membership in the belfry and just
  joining a subgroup that somebody has created." (owner, 2026-11-14) → docs/membership.md
- **CH-31** [all] A new group asks only its name, what it works on, and who can join: Open ("Any
  member can join"), Closed ("Members apply to join"), Private ("Only invited people"). The
  question and how requests are accepted (by stewards / by vouches) live in the group's Settings,
  for Closed only. (owner, 2026-11-22)
- **CH-32** [all] A Private group is shown to nobody who is not in it, the belfry's stewards
  included: no card, no list entry, no Apply. Everything in it is encrypted once format 3 is on
  (encryption.md). (owner, 2026-11-22 / 2026-11-23)
- **CH-33** [all] After creating a group the creator may pick people from a grid of the belfry's
  members (not guests) to add.
- **CH-34** [all] A group's roles: Steward (admin) · Member; in an event also Door (check-in).
  Admins of a group = the relay's list, the creator, and people given the role; the server acts
  for admins by role.

## Archived and deleted

- **CH-40** [all] Archive is the soft delete: out of the channel list, pickers, unread counts and
  push; read only with a banner and Unarchive; an "Archived" row at the end of the list. Never
  `general`, never events or proposals. (owner, 2026-11-16) → docs/archive.md
- **CH-41** [all] A deleted group's card says "This group has been deleted" and opens nothing. A
  group is called deleted only on the relay's complete answer, never while its own creation is
  queued or just made, never by absence before authentication.

## Followers and e-mail summaries

- **CH-50** [all] Anyone with a proven address can follow a channel, topic, group or event by
  e-mail: ASAP (its announcements), Weekly (a full summary, the default) or Monthly. "Ask whether
  you want a weekly or monthly summary by email. Default to weekly." (owner, 2026-11-23)
  → docs/followers.md
- **CH-51** [server] A summary lists up to 20 new messages (name, time, the first ~200
  characters, "Open in the chat"), then "and N more"; "N new people started following"; nothing
  sent for an empty period.
- **CH-52** [server] Only people who may read the channel get its full summary; anyone else gets
  its announcements only. Private groups get no summary and no mention digest.
- **CH-53** [all] Announcements are messages tagged as such by one of the channel's admins;
  others' tags are ignored.
- **CH-95** [all] An announcement looks different from a message in the feed, and is featured
  at the top of its channel by itself (nobody pins it). Once a person has seen it, it leaves
  the top for that person; it stays in the feed with its own look. "An announcement should have
  a different look and feel and be automatically featured at the top. Once seen, it can
  disappear from the top." (owner, 2026-12-01) Boards: to draw, DRAFT FOR THE OWNER. Not built.
- **CH-54** [all] Every mail has the frequency, the two others and unsubscribe as links to a page
  with a button, and one-click List-Unsubscribe.

## Notifications

- **CH-60** [all] Per channel: one sheet "Notify me about #x": Everything / When it's for me
  (default) / Nothing, plus "Also e-mail me its announcements". (owner, round 6, 2026-11-18)
  → docs/push.md
- **CH-61** [apps] The bell top right of a channel opens the notification sheet of CH-60 (the
  same one as the Notifications row in the pull-down), where the kind of notification is
  chosen; it does not toggle anything by itself. The bell is filled when the choice is
  Everything. "the bell top right should open the drawer to decide the type of notification
  (same as the notification menu in the pull down)" (owner, 2026-11-30; before: the bell
  switched "Notify me of everything" on and off).
- **CH-62** [apps] Ask for notification permission at a moment that explains it (after a first
  hello, or a "Turn on notifications" row), never at launch.
- **CH-63** [all] A notification carries no message text and no ids the gateway could read; my
  own copies and notes never notify (`silent`). Tapping opens the place at the message.

## E-mail threads (shared inbox)

- **CH-70** [all] Shared-inbox mail groups into threads; the feed shows one row per thread; the
  thread shows each mail framed. (owner, 2026-11-16)
- **CH-71** [all] Reply all is the only reply: the sender plus the mail's To and Cc (never Bcc,
  never the belfry's own addresses); replies leave from the channel's plain address.
  (owner, 2026-11-22)
- **CH-72** [all] "Answered" is set automatically when a reply is delivered; a newer incoming mail
  reopens the thread. Team-only drafts read "Internal draft". Cc'd outsiders are addresses only,
  never accounts. (owner, 2026-11-22)
- **CH-73** [all] An outsider's mail reads like a guest's message tagged "guest, by e-mail"; the
  composer switches between "Reply to ‹name›" (default, by e-mail from the channel's address) and
  "Comment" (team only). (owner, round 6, 2026-11-18)
- **CH-74** [all] A member's own mail to a channel is a normal message with a small "via e-mail".
- **CH-75** [all] Faces for e-mail correspondents come from the belfry's avatar proxy by hash, else
  initials; apps never ask Gravatar themselves. → privacy.md PRIV-23

## To-dos, proposals, charter

- **CH-80** [all] Any message can become a to-do; a to-do opens as a conversation; claim / assign
  / unassign; a due date and description are optional, shown first in its pull-down, never in
  the header. → docs/one-shape.md §3
- **CH-81** [all] A to-do in #issues is "Working on now" when claimed and "Up next" when assigned
  (to confirm: proposed to the owner 2026-11-19).
- **CH-82** [all] A proposal channel shows the proposal on top like an event: status, text, vote
  buttons, folding to one bar with Vote. (owner, round 6) Its tabs are Chat · Files · Votes;
  the middle tab reads Photos when the attachments are pictures. There is no Versions tab:
  with more than one version the header line shows the version number, which opens the list of
  versions; with one version no number shows. "Instead of versions it should be Files or
  Photos based on attachments. If there is more than one version just show version number in
  the header which would link to the list of versions." (owner, 2026-12-07, on the canvas)
  Changed on 2026-12-07: was tabs Chat · Versions · Votes (what the apps show today).
- **CH-83** [all] The charter is a list of agreements each person ticks for themselves; a changed
  agreement asks everyone again for that rule only; a new rule never blocks posting (a Home
  reminder only). (owner, 2026-11-16) → docs/charter.md
- **CH-84** [all] A to-do for someone is assigned to them (kind 2101 `assign` + `p`), by people
  and by agents alike: it is the to-do's @mention. A name in front of the title ("Lina: …") is
  only for a person who can't be found in the belfry. "Prefixing should only be done when they
  cannot find the user" (owner, 2026-11-29) → skills/belfry-todos
- **CH-85** [all] A run of similar activity lines by one author folds into one line that opens
  on a tap: "Lina's agent made 27 to-dos", "Tom marked 4 to-dos done", join lines the same.
  Folded from FOUR in a row: "when there is only one two or three no need to batch" (owner,
  2026-11-30); nothing between them but lines of the same kind. The only control is the caret
  at the start of the run, which opens and folds it; no "Fold the N lines" button at the
  bottom ("Just the caret to expand or fold at the beginning of the batch is enough", owner,
  2026-11-30). An opened run folds again when the channel is left (lead's reading). "We need
  to be able to collapse so many of those similar activities and then expand on request"
  (owner, 2026-11-29). Boards approved 2026-11-30 with these two changes. Web and iPhone
  first; Android: AND-32.
- **CH-86** [all] Any activity line takes emoji reactions like a message (a to-do made, taken,
  done; someone joined): kind 7 with `e` = the line's own event and `k` = its kind. A folded
  run shows the reactions of its lines together. "if somebody has done a to-do … we should be
  able to celebrate that with emojis" (owner, 2026-11-29). Web and iPhone first; Android: AND-32.

## Buttons on messages

- **CH-87** [apps] A to-do that is done shows no way to take it over, assign or unassign it. Its
  screen shows the timeline instead: when it was made, edited, assigned (to whom, by whom),
  taken and done, each with its date. Reopening it brings the assign rows back. "When a todo
  is done, it shouldn't show the ability to reassign, instead, just show the timeline (when was
  it created / edited / assigned / done)" (owner, 2026-11-30, web to-do screen)
- **CH-90** [all] A message may carry up to 4 buttons; a press is signed by the person; the
  handler answers done or an error a person can read. Buttons the belfry handles show the app's
  own fixed confirmation text. → docs/actions.md
- **CH-91** [all] The website changes only through a proposal in #website that an admin passes
  (an "Approve and publish" button); a proposal may be scoped to a path and the belfry says
  exactly what would change before approval. → docs/actions.md, skills/belfry-homepage
- **CH-92** [all] A new inbound e-mail in a group or channel (a shared-inbox thread) is assigned
  exactly like a to-do: "Assign to me" / "Assign to…" on the thread, "Take it over" /
  "Reassign…" when someone has it, and on iPhone the same swipe right on its row (Me, then
  Someone else…, then the people list with Me first). Who has it shows on the row and in the
  thread header like a to-do's assignee. Wire: the existing inbox label (kind 1985
  `belfry/inbox`, `l assigned`, `e` = the thread's root, `p` = who has it; latest wins).
  "Reuse the same assignment mechanism for new inbound emails in a group or channel" (owner,
  2026-11-30) → docs/mail.md
- **CH-96** [all] (Owner, 2026-12-07 relayed, 2026-12-08 to the iPhone agent and confirmed to the
  lead) An e-mail to a channel from a sender who is not verified never shows directly in the
  channel: "for unverified senders, don't show them in the channel but only within an unverified
  channel menu". For all belfries, on every app.
  - **Unverified** = an e-mail thread in which no e-mail carries `belfry-auth` = `pass` (DKIM or
    SPF aligned with the From domain, SRV-54) and that the channel never answered by e-mail. A
    member's own mail is never an inbox card, so never unverified.
  - Such a thread is out of the feed, out of "E-mails N open", out of the E-mails list and out
    of the channel's unread count. It sits only under the row "Unverified senders" (with a count)
    in the channel's menu. (Owner, 2026-12-08) "Only stewards see the row": the channel's
    stewards and the belfry's admins; nobody else sees the row, the list or such an e-mail.
  - Opened there: the e-mail, why it is here, and two actions: **Not spam** and **Delete**
    (`POST /message-delete` with the thread). No reply, no conversation.
  - (Owner, 2026-12-08) In the list, "swiping right should mark it as not spam. And swiping left
    to delete it as usual" (CH-98: no wrap, Delete without a question).
  - **Not spam** puts the thread among the channel's e-mails like any other (feed, E-mails list,
    unread from then on, replies). It is for that thread only: the sender is not trusted, their
    next new e-mail is checked again. On the wire (docs/mail.md "Unverified senders"): a kind
    1985 label `belfry/mail-sender` = `accepted` on the thread's first e-mail, counted only from
    a steward of the channel, a belfry admin or the groups key. Instant, through the outbox.
  - The belfry tells nobody about an unverified card (no notification; the weekly and monthly
    summaries never carried e-mail cards). Built on the server 2026-12-08: `push.message`, and a
    private group's card goes out `silent`. Marking Not spam notifies nobody either.
- **CH-97** [apps] (Owner, 2026-12-07) Inbound e-mail has ONE design, on its own canvas, with
  reused components: one e-mail preview (how a mail looks when it lands in a channel or group)
  and one e-mail thread view, the same everywhere. The thread makes clear what is the internal
  conversation about the mail and what is the proper response to its sender. No duplicate design
  for the same thing (UI-79).
- **CH-94** [ios] A shared inbox's e-mail thread in the channel feed swipes: left = Close, and at
  the full swipe Delete; right = "Me", then "Someone else…" (the people list), the labels of CH-92. Delete shows
  only to the channel's stewards and belfry admins, always asks first, and removes the thread for
  everyone (`POST /message-delete`, MSG-24); for everyone else a full left swipe closes. (owner,
  2026-11-30, via the iPhone agent; Delete rule by the lead)
- **CH-93** [all] A note: a long-form Markdown post (NIP-23, kind 30023) with a title and a body,
  added from the same place as other posts. On the web it opens a modal with a minimalist
  Markdown editor (title, body). In the feed a note shows as a small preview; a click opens it
  directly in a reading view made for focus. Agents can add notes too: the skills say how.
  "Add the option to add a note as a long form markdown Nostr note. This should open a modal on
  the web with a minimalist markdown editor with title, body. Make sure it's part of the skill
  so that agents know how to add a note with markdown. The note should have a small preview and
  then on click we should see it directly in a nice reading focus mode." (owner, 2026-11-30)
  → docs/notes.md, the Notes canvas
  A note has an address of its own: `members.<domain>/<username>/notes/<slug>`, or
  `<domain>/<username>/notes/<slug>` when it is public. Publishing offers the two: **Members
  only** (the default) or **Public**. (owner, 2026-12-22, on the Notes canvas: "When publishing
  the note there should be the option to publish for members only (default) or make it public.")
  The editor's title names the audience, and on a phone a tap on it changes it: "New note in
  #kitchen" (members only) or "New public note". (owner, same day: "New note in #channel or New
  public note (with a way to change visibility)".)
- **CH-98** [apps] (Owner, 2026-12-07; changes CH-94's Delete question) Swipes on an e-mail
  thread: a label never wraps; Delete asks no question and the row slides out to the left;
  Close changes the status in place and the list does not move; the person stays on the same
  view. Lead's addition, to confirm by the owner: Delete shows "Undo" for 8 seconds and is only
  sent when that ends (UI-78), because it removes the thread for the whole team.
- **CH-99** [apps] (Owner, 2026-12-08, to the canvas agent: "instead of generic email icon
  repeated all the time, use the avatar or generic avatar of the sender and/or favicon of the
  email domain."; go and the grey avatar confirmed to the lead the same day.) An inbound e-mail
  never shows a generic mail icon as its face. Every e-mail row, card and thread header shows
  the SENDER: a member's picture (the member whose address it is), else the face the belfry
  serves for the address (`GET /api/v1/avatar/<sha256 of the address>`, PRIV-21, PRIV-23: an
  app never asks the sender's domain or Gravatar itself), else their initial on a colour.
  The face follows the e-mail's own proof, not the thread's place: picture or initials only for
  a sender with `belfry-auth` pass (a card: its own; a row or header: any e-mail of that sender
  in the thread with pass). Every other sender gets the grey generic avatar, also after "Not
  spam" (CH-96) or a reply: a forged From never borrows a member's picture (lead's ruling, from
  the web's build). Boards: Inbound e-mail v20, One shape v18. Built: web, Android main.
  LATER: the sender's domain favicon as a small badge, only for a verified sender on a domain
  that is not a common mail provider; it needs the belfry to fetch and serve it like faces.

- **CH-100** [apps] (Owner, 2026-12-08, to the web agent, from screenshots of two public channels.)
  The header's line under the name of a PUBLIC channel or group starts with the globe, then its
  short public address as a link (domain/slug, opens the public page), then the active count and
  photos as before; a long address is cut with "…". Members-only channels are unchanged. The
  pull handle under a header is opaque (the page's background): nothing of the feed shows
  through it. Web: chat 1327039. iPhone and Android: not asked yet.

- **CH-101** [all] (Lead, 2026-12-14, from UI-84.) Every note a person writes carries pictures,
  files and mentions the way a channel message (kind 9) does, whatever its kind: a comment on a
  to-do (2103), a thread reply (1111), a reply on a request. Files: the address in the text plus
  one `imeta` tag per file (NIP-92), as on a kind 9. People: `nostr:npub…` in the text plus one
  `p` tag per person (NIP-27), as on a kind 9. Channels: the reference in the text, as on a
  kind 9. Nothing new is invented; an app that does not know the tags on such a kind still shows
  the text. A to-do comment keeps its 2000-character limit. Mentions on these notes notify like
  mentions in a message.
  In a private conversation between people (kind 14 / 15, its threads, Notes) a mention is the
  `nostr:npub…` in the text only, never a `p` tag: there every `p` is a participant. A private
  group is a group: `p` tags as in a channel.
  Link previews: such a note carries the sender-built preview tags exactly as a kind 9 does, and
  readers show them the same way, under the same limits (never in an encrypted conversation or a
  private group; `["preview","none"]` when dismissed).
  A to-do itself (2100) carries its photos, files and audio the same way: `imeta` tags on the
  2100, uploaded to Blossom first; never a separate 2103 made for the file. Where the to-do is
  encrypted (a people conversation, a private group, Notes: the 2100 travels inside an 8572), the
  file is encrypted before upload and its `imeta` has the extra fields of docs/encrypted.md §23
  (`ox`, `encryption-algorithm`, `decryption-key`, `decryption-nonce`). An older app shows the
  to-do's text only. (Lead, 2026-12-17, for the To-dos column composer.)


- **CH-102** [all] A to-do may belong to no channel: a personal to-do, only for its maker,
  end-to-end encrypted in Notes to myself (docs/encrypted.md §30). The + of "To-dos for you"
  offers "Just me" first, then channels. Owner, 2026-12-15: "yes for personal todos".

- **CH-103** [all] In every private conversation (a DM or a group DM), as in a channel, any
  participant adds to-dos, assigns them to a participant and updates them. The header shows the
  number of open to-dos and their state, and pulls down to their details (docs/encrypted.md §30b).
  Agents always use to-dos for the work they do in a conversation: claim, `working` while on it,
  done with a line on what changed, so the person can follow what is in progress and what is
  done (skills/belfry-todos, belfry-messages). Owner, 2026-12-16: "in a DM conversation like in
  any group conversation anyone should be able to add todos assign and update them. And
  therefore the header should show number of todos if any and their status and a way to pull it
  down to show more details about them. And agents should always make use of them when they are
  working on something so that we can follow the tasklist and what is being currently being
  worked on and what has been done."

- **CH-104** [all] A to-do marked done stays in the to-do lists (a conversation's pulled list,
  a channel's To-dos, To-dos for you) until midnight of the day it was done, in the viewer's
  time zone, under "Done today"; after that only its activity line and its own screen keep it.
  Owner, 2026-12-16: "Done todos shown till midnight sounds good to me."

- **CH-105** [all] Next to a person's or an agent's face in a to-do header, "3/11" means 3 to-dos
  done today out of the 11 assigned to them today; the ring around the face fills with it.
  Owner, 2026-12-16: "3/11 counts 3 todos done today out of 11 assigned." One To-dos component
  is used everywhere (group, direct message, a person's profile, an agent, a channel), filtered
  by person or Nobody (To-dos column canvas, approved 2026-12-16).
- **CH-106** [all] Trust by default: anyone who may do a to-do may edit it (title, text, pictures,
  files, due date, who is on it), not only its author; every change shows in the to-do's activity.
  The general rule: who can do a thing can change it, the log is the safeguard. Owner, 2026-12-17:
  "everyone should be able to edit a todo since there is an activity log of all changes anyway.
  We should trust by default as a general rule." Web first.
- **CH-107** [all] A new to-do starts on nobody. Deleting a to-do stays with its author and the
  place's stewards (editing is everyone's, CH-106). Owner, 2026-12-17.
- **CH-108** [all] A to-do's description is its own field: one `["description", <text>]` tag (at most 2000 characters, the first such tag counts) on
  the 2100 and on each 1010 version (absent = none), as the iPhone app already writes it. Owner,
  2026-12-17: "Description field". Moving a to-do waits for a proper design.
- **CH-109** [all] A to-do can be moved to another place (a channel, a group, a private
  conversation, or to nobody's: a personal to-do). Owner, 2026-12-17: "Go with your proposal for
  moving todos. Once moved we shouldn't be able to add new comments on it on its old location."
  - It stays the same to-do: title, description, files, due date, who is on it and whether it is
    done come along, and every link to it opens it in its new place for those who can read that
    place.
  - In the old place a line stays, "moved to <place>", with the old comments readable there and
    nothing more: no new comment, no edit, no claim, no tick. Apps show no composer there, and
    ignore any comment or change dated after the move.
  - New activity happens in the new place. The old comments are not copied.
  - Anyone who may do the to-do (CH-106) and may write in the new place may move it.
  - Moving out of an encrypted conversation asks first: "This to-do will leave this encrypted
    conversation. People in <place> will be able to read it." The old comments stay encrypted
    where they were.
  - Wire (no new kind): in the new place a kind 2100 with everything of the latest version plus
    `["moved-from", <old place, "" for a personal to-do>, <the to-do's first id>]`; in the old
    place a kind 2101 with status `moved` and `["moved-to", <new place>, <the new 2100's id>]`,
    left out naming the place when the old place's readers may not all know it exists (a private
    conversation or private group: `["moved-to", "", ""]`, the line then reads "moved"). The new
    2100 is sent first; the old place's 2101 is the authority there and is retried from the
    outbox. A to-do moved twice keeps the FIRST id in `moved-from`. Web first; the phones later.
  - The wire as built and fixed by shared vectors (open-belfry/chat `vectors/todo-move.json`,
    sha256 9ae5f7f5…3940; web chat 9f24085, 2026-12-17). A place is `h:<group id>`, `private`
    (in `moved-from` only) or `""`; a place is named only when it is a channel or group that is
    neither private nor closed. Old place: kind 2101 `["e", <old 2100>]`, `["action","moved"]`,
    `["moved-to", <place>, <new id>]`; the earliest valid one wins (date, then id), and every
    2101 / 2103 / 1010 of that to-do dated after it is ignored there (the same second still
    counts). New place: kind 2100 with `["moved-from", <place>, <first id>]`; who is on it and
    done are sent again as 2101s tagged `["moved","1"]`, which apps that know moves don't show
    as lines. An invalid tag makes an ordinary to-do. A move into a channel is queued: the new
    2100 first, then the state, then the old place's 2101; never refused for being offline.
- **CH-110** [all] The to-dos list's faces (owner, 2026-12-20): the first face is **Nobody**,
  then you, then the other people. Nobody is picked when the list opens. Tapping the picked
  face again unpicks it and shows everything: there is no "Showing … · Show all" bar.
- **CH-111** [all] The composer at the foot of a to-dos list, and a to-do's comment box, have
  the + to attach a picture or a file (owner, 2026-12-20). Wire (lead, an existing tag, as
  CH-101): the files ride as `imeta` on the to-do's kind 2100, in a channel or group as in a
  conversation, uploaded like a message's files (sealed in a private group); a comment's on its
  2103. This replaces the lead's ruling of 2026-12-19 (no + in channels).
- **CH-112** [phones] Swiping a to-do to the right (owner, 2026-12-20): first level **Me**;
  pulled further, the people to-dos were given to recently, and always **Other…**, which opens
  the list of everyone. A quick way to give any to-do to me or the most likely people, and
  still to anybody. "Recently" is worked out on the device from the 2101 assignments it holds.
  **Everybody** counts as one of the recent choices, in its place by time like a person: once a
  to-do was given to everybody, the next swipe offers it (channels and groups only, CH-118; not
  on a to-do that is everybody's already). (owner, 2026-12-22.)
- **CH-113** [all] An open to-do (owner, 2026-12-20): one feed where the timeline (made, taken,
  given, done, moved) and the discussion are interleaved by time; no separate sections. No big
  header and no big "Assign to me" / "Reassign" buttons under the top bar: the top bar already
  shows who is on it, and tapping the top bar offers those two choices.
  Shapes (lead, 2026-12-20; vectors `todo-files.json` in open-belfry/ios, `dm-todos.json`): in
  a channel or group the 2100 has one `imeta` per file and each file's address on its own line
  after the title (as a kind 9); in a private conversation the rumor 2100 has the title alone
  and one `imeta` per file with `x`, `ox`, `encryption-algorithm`, `decryption-key`,
  `decryption-nonce` (the web's shape), and a comment there (rumor 2103) carries its files the
  same way. Readers, everywhere: files come from `imeta`; an `imeta` file's address is never
  shown in the title or the text; a to-do that is only files is titled with the first file's
  name.

- **CH-114** [apps] The + on "To-dos for you" shows a visible place picker. It starts on the
  channel or group open beside Today, else the town square; the list is Recent (places I was
  last active in), then Just me, then every other place. Replaces CH-102's "Just me by
  default". (owner, 2026-12-21, to the web agent; web chat 0f6f55d; boards branding/wide-today-pick*.)
- **CH-115** [apps] Assigning shows at once: the to-do's sub-line changes to the new person the
  moment it is picked (local record first, UI-71), dimmed until the event has reached the
  belfry, then normal. Same for Unassign and Everybody. (owner, 2026-12-21.)
  The same change shows in the same moment everywhere the to-do is shown: its row, the list it
  is in, its own screen, its card in the conversation, and the counts under the faces. One given
  to everybody counts under every face until that person has done it, so each number goes up at
  once. This holds for any change to a to-do (title, description, who, done) and never waits for
  the belfry. (owner, 2026-12-22: "as soon as I assign one to everybody, I should immediately see
  at the top, below each avatar, the number going up.")
- **CH-116** [phones] An open to-do: the top bar reads "To-do: <beginning of the title>", left
  aligned with everything under it; the assign actions (Assign to me, Give to someone…, Put it
  back to Nobody, Start / Stop working on it, Mark as done, Open it again) live in the ⋯ menu on
  the right, not in a menu behind a tap on the header. Replaces CH-113's "a tap offers" on
  phones. (owner, 2026-12-21, iOS and Android.)
- **CH-117** [all] The assign sheet: left-aligned top bar; first Unassigned, then Everybody,
  then Me, then everyone else, each with "<done> of <assigned> done": the to-dos of this place
  given to them and how many of those they finished (worked out on the device). (owner,
  2026-12-21.)
- **CH-118** [all] Everybody: a to-do given to everybody shows in the list of every person of the
  place until that person marks it done for themselves; opening it, the timeline shows who did
  it and when. Wire (no new tag: the charter's `each`, docs/charter.md): kind 2101
  `["action","assign"]` with `["each","1"]` and no `p`; a person's own 2101 `done` / `undone`
  counts for that person only; it is done for the place when everyone who read the place at the
  time has done it, and "Mark as done for everyone" is not offered. Unassign / a later `assign`
  with a `p` ends it. (owner, 2026-12-21; the reuse of `each` is the lead's choice, to confirm.)
  As built (shared cases: belfry-ios `vectors/todo-everybody.json`, sha256 fc493a81…c18b2): while
  it is everybody's it has no assignee; only a person's own `done` / `undone` marks or unmarks
  them; it ends with an `assign` with a `p`, a `claim` (on the claimer), or an `unassign` with
  `["each","1"]` and no `p` (on nobody), and every mark is dropped; giving a done to-do to
  everybody opens it again with no marks. Channels and groups only (not a conversation's to-dos).
- **CH-126** [all] In one person's to-dos (mine, or the face picked), the ones given to that
  person by name come first, then the ones given to everybody: "this one is for you" is the
  stronger signal. It holds inside each section (working on now, up next, done today); within
  each half the usual order stays. Everywhere such a list shows: a place's To-dos, My to-dos,
  Today, a profile. (owner, 2026-12-22.)
  Details (lead, same day): an open Everybody to-do sits in "Up next", after the person's own;
  "Open" holds only nobody's. A face stays in the row when that person's only to-do here is given
  to everybody: the row holds me, whoever has a to-do here by name, and whoever had one by name
  among the to-dos shown. The assign sheet's "x of y done" (CH-117) counts to-dos given by name.
- **CH-127** [apps] The Files screen shows either **Images** or **Files**; there is no All. A drop
  box link is made from ⋯; the app keeps no list of earlier ones. (owner, 2026-12-22; changes
  CH-122.)
- **CH-128** [apps] A group's or channel's Settings have one switch, "Reachable by e-mail". Only when
  it is on does anything else about e-mail show: the address and the other options. (owner,
  2026-12-22.) Off = mail to it is refused; its name stays its own and its other settings are kept. Never
  set: on for the channels that existed when this went live, off for later ones. (lead.)
- **CH-129** [apps] In an application's group every link stands on a line of its own with a › at the
  end, never two on a line. (owner, 2026-12-22, on the approved boards.)
- **CH-130** [apps] An open to-do: the top bar's second line says who it is on, when it is due and
  where it is; the due date is not repeated under the title. When it is on me, its next steps are
  buttons on the screen: Start, or Pause and Done while I work on it; they are not only in ⋯. The
  field at the foot takes a comment, a picture, a file or a note. (owner, 2026-12-22; changes
  CH-116 and CH-125 on these points.) The web's bar takes the same shape, and its assign actions move into ⋯ as
  on the phones (CH-116). Given to everybody: "Everybody · 2 of 4 done · due Fri 25 Dec · in
  #garden", the count dropped first when there is no room; one button, Done, for my own part while
  I haven't done it; no Start or Pause; "Open it again" in ⋯. (lead, 2026-12-23.) Working on it
  runs out only for an agent without a heartbeat for 5 minutes; a person stays on it until Pause,
  Done or a new assignee.
- **CH-131** [apps] The to-do list and an open to-do stay clean (owner, 2026-12-23; changes CH-116,
  CH-125 and CH-130 where they differ). A row has no "…"; its › is right aligned. On an open to-do
  "Show more" only opens a description that is too long, nothing else. The menu is not a drawer
  from the bottom: it comes down from under the top bar, as a channel's does, and a tap on the top
  bar opens and closes it. "Set a due date" is in it, and "Edit to-do". Only in edit mode do the
  field for the description and the ways to add a file show. Boards first.
  His changes on the boards (owner, same day): the caret stands at the right end of the top bar;
  "Put it back to Nobody" has the dotted circle of the Nobody face; the to-do's own circle is a
  bit bigger on its screen; Done never stands alone as a button: Start, Pause or Resume is always
  beside it when the to-do is mine.
  After trying it on his phone (owner, same day): "Edit to-do" is the first item of the menu; the
  due date is set on the edit screen, not in the menu; there is no "Assign to me": one item,
  "Assign to someone…" (was "Give to someone…"), whose list has Me. In a list of to-dos each row's
  circle is level with the first line and a bit bigger.
  In the row of faces above a list, Nobody is a face like the others and scrolls away with them; it
  is never held in place. (owner, same day.)
- **CH-132** [all] A to-do for everybody has its status per person. Everyone may start, pause, resume
  and mark it done, each for themselves; every one of those is a line in the to-do's timeline. Only
  giving it to one person by name ends "everybody". "Leen starting on it doesn't mean that I started
  working on it. And Leen marking it as done doesn't mean it's done for me." (owner, 2026-12-23.)
  Wire, nothing new: starting and resuming is the person's own 2101 `working`, pausing their
  `idle`, as on any to-do; `done` / `undone` as in CH-118. Never `claim`: that takes the to-do for
  one person and ends "everybody". Per person the newest of their working / idle / done / undone
  counts (then the lowest id); `done` ends their start, `undone` leaves them not started. Counted
  only while the to-do is everybody's, dropped with the other marks when that ends. A person's
  start stays until Pause or Done (CH-130); an agent's still needs its heartbeat. My own row and
  screen show only my own status (Start, Pause or Resume, beside Done); others' steps show in the
  timeline, with who it was.
- **CH-133** [apps] A channel's, a group's and a conversation's top bar works as an open to-do's (CH-131):
  a caret at its right end and nothing else there; a tap on the bar or the caret brings the menu down
  from under it, another tap closes it. No drawer: no handle to pull, no levels in between. Search
  and Notifications leave the bar and are rows of the menu (Notifications says the choice:
  Everything, For me, Nothing; it opens the sheet of CH-60). The menu starts with the description and
  who can read it. While it is open nothing under the bar repeats what a row says. "Learn from the
  todos interface. Drop this drawer idea from the top. Just use a down caret and move the search and
  notifications to the menu." (owner, 2026-12-23; replaces CH-61's bell and the pull handle of
  CH-100.) An event's page too (owner, same day: "remove the bell top right on an event like for channels.
  Remove the drawer there too. It was a wrong good idea. There should be just the down caret top right"):
  what the drawer showed (when, where, who hosts, RSVP or ticket, the description) stands at the top of
  the event's screen and scrolls away with it. An e-mail thread keeps its own until he says otherwise.
  Quieter still (owner, same day, on the web: "It's still too busy"): a channel's bar has no lock ("a
  channel is not locked"; the lock is for what is encrypted; a public channel keeps its globe), and
  the number of open to-dos is an icon with its count on the bar's second line, as in a group. So the
  line "54 to-dos" under the bar is gone; that line is only for something that waits for me (a vote,
  an event I haven't answered, a new pin).
- **CH-119** [Android] The to-do list as on iOS: Nobody is the first face, a swipe on a row
  assigns (CH-112), and the field for a new to-do sits at the bottom of the list. (owner,
  2026-12-21.)
- **CH-120** [Android] The left menu shows the first five groups or channels of a section, then
  "Show more", as on iOS; each group shows its own name (never a default or an id: UI-30).
  (owner, 2026-12-21; for groups replaced by CH-124.)
- **CH-121** [apps] In a thread (and anywhere a message shows a face), a tap on the avatar opens
  that person's profile. (owner, 2026-12-21.)
- **CH-122** [apps] The Files screen: the title bar's ⋯ holds "New drop box link" (no row for it
  in the list; existing links stay reachable from ⋯); filter chips All · Images · Files; images are
  a grid of equal square cells, cropped to fill, edge to edge with a hairline gap, newest first;
  opening one shows it large and a swipe left or right goes to the next in the same order. (owner,
  2026-12-21, on iPhone.)
- **CH-123** [all] A group carries hashtags its stewards set in its Settings (up to 10). Wire: the
  standard `["t", "<word>"]` tags on its kind 9002 / 39000, as `/group-meta` `tags` for a steward by
  role (lower case, no `#`, spaces as `-`, 30 characters). The current metadata is what counts. The
  Groups screen filters with chips like the Messages list: All, Applications (only when there are
  any), then the other tags in use. Metadata, tags included, can be read by every member of the
  belfry, a private group's too: the settings say so. An application's group keeps its tags off the
  wire (EV-94). (owner, 2026-12-21; `t` on the metadata is the lead's choice, to confirm.)
- **CH-124** [all] Groups are listed on the Groups screen only, never in the left menu (nested,
  loose or at its end). Inside a channel a group shows only when it was created from that channel
  or shared in it: its card in the conversation, and the channel's own list of groups. A group
  whose channel or event isn't known is on the Groups screen like any other. (owner, 2026-12-22:
  "groups should only be in the groups screen. Not on the left. They should only show up in a
  channel whenever they are shared or created from that channel.") The count on Groups (bottom bar;
  the laptop's left column) is how many of my groups have something unread, not the sum of their
  messages. (lead, same day.) A guest, who has no Groups screen, keeps the groups they were let
  into in their menu. "Shared" is the group's card posted in the channel (its `pod` tag); a pasted
  link shows its box in the conversation only. (lead, same day.)
- **CH-125** [apps] An open to-do on a phone is one scrolling screen, no drawer and no levels. The
  top bar's second line says who is on it, the place it is in and how many pictures and files it
  has; none of these is repeated under the title. An Everybody to-do reads "Everybody · 2 of 4
  done · in #garden" there (CH-118's count; "2 done" in an open channel); whether I did it is what
  the tick says, not the line. The tick is the only disc, level with the title's
  first line. "Show more" / "Show less" sits under the to-do's text and files, never in the ⋯
  menu: it opens in place the rest of a long text, "Add a picture or a file", the message it came
  from, "Edit the to-do" and "Change the due date". The due date is the line under the title. Android's screen is the reference. (owner, 2026-12-22, to the Android agent,
  then on the iPhone's TestFlight build: "The show more or less has no place in the ... menu. Like
  for Android the assigned to and place should be in subtext of the top bar.")

- **CH-134** [apps] "I should be able to add an emoji to any message including a comment on a todo." A comment
  (2103) is reacted to like any message: kind 7, `e` = the comment, `k` = "2103", in the place of the to-do
  (`h` in a channel; a rumor of the conversation in a private one). (owner, 2026-12-25.)
- **CH-135** [apps] "I should also be able to get the direct url to any message or any todo." Every message,
  thread reply, comment and to-do has Copy link in its menu, in a private conversation too; there the link
  opens only for the people of the conversation, and says so to anybody else without naming what it is.
  (owner, 2026-12-25.)
  The addresses, the same in every app (lead, 2026-12-25; ids are never shown as text, UI-30):
  - a comment on a to-do: `#/c/<channel>/todo/<to-do id>/c/<comment id>`; the comment not found: the to-do.
  - in a private conversation: `#/dm/m/<rumor id>`, `#/dm/todo/<to-do id>`,
    `#/dm/todo/<to-do id>/c/<comment id>`. Never the conversation's own address: it names the other
    people by their keys, and means another conversation to the person at the other end. The ids are
    those of the inner messages, the same for everybody in the conversation.
  - not found on this device: "This link opens only for the people in that conversation. If you are one of
    them, the message may not have reached this device yet." The same words for everybody.
  - links written before (`#/dm/<conv>/todos/<id>`) keep opening; no app writes them any more.
- **CH-136** [apps] "I should be able to tap on a todo preview in any feed to open it. The preview should show the
  current status (who is on it if any, is it started, paused, done?)." Live: it changes when the to-do does.
  (owner, 2026-12-25, in a to-do to the lead.)
- **CH-137** [Android first] A group's + offers a meeting, an event and a to-do, next to pictures, files and
  recordings, and neither an announcement nor a proposal: "I should be able to add a meeting or event or
  todo in a group. Don't show announcement and proposal." Channels keep both. In a private group events and
  meetings can't be made yet (docs/encrypted.md): shown greyed with the reason. (owner, 2026-12-26, on
  Android's test app 4.)
- **CH-138** [Android first] Tapping a group opens its chat at once, with no page in between. The number of
  people in a header counts people only, from the relay's member list: agents are counted apart ("1 person ·
  6 agents"), and someone who wrote but isn't a member isn't counted. (owner, 2026-12-26: "Number of people
  in top header is wrong.")
- **CH-139** [apps] What is done about a to-do shows where the to-do lives: in a channel, in the community's
  town square (the feed of all channels, not only the channel's own); in a group, in that group's feed. A
  comment (2103) gets a line too, which changes CH-85's list ("never a line for a comment"). "I just added a
  comment in a todo and then marked it as done. I expect to see those two activities in the townsquare of the
  community it was in (unless the todo was in a group in which case I expect it to be in the feed of that
  group)." (owner, 2026-12-31.) Not built: the web and app.openbelfry.org show only messages in the town
  square, and no app gives a comment a line. Go from the owner the same evening ("10. Yes"):
  app.openbelfry.org first (UI-132). The lines are the activity lines of CH-85, folded from four, a comment
  reads "<Name> commented on <to-do>: <its first words>", a tap opens the to-do, and a line never makes
  anything unread. (the last sentence: lead, as proposed to the owner.)
- **CH-140** [apps] Proposals are taken out of every + for now ("Remove proposals for now"). Those that exist
  stay readable and can be voted on; proposals for the website in #website are not touched. An announcement
  is for stewards only, "as a way to post a pinned message with special visibility and notification to all
  members" (its look: CH-95). Changes CH-137's "Channels keep both". app.openbelfry.org first (UI-132).
  (owner, 2026-12-31.)
- **CH-141** [apps] An announcement stays at the top until a steward unpins it, and each person can take it
  away for themselves: "Add a cross so people can dismiss it for themselves." (owner, 2026-12-31.) Seeing it
  is not enough to make it leave. The cross hides it only for that person, on all their devices; the message
  stays in its channel. Kept in the person's own encrypted settings, never visible to others.
  (the last two sentences: lead.)
