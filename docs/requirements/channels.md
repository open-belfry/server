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
