# UI rules (every app)

Prefix `UI`. Bind the web chat, the iPhone app, the Android app, server-rendered pages (console,
invite pages, print views) and the canvas, unless the line says otherwise.

## Design process

- **UI-1** [all] Every change to what people see is drawn on the canvas first; it is built only
  after the owner picks (bug fixes, or when he says "build it directly", are the exceptions).
  "By default, when I ask you, you always make changes first in the canvas to iterate faster."
  (owner, 2026-11-18) → TEAM.md
- **UI-2** [all] When a board exists, the build follows it as closely as possible: layout,
  wording, sizes, order. This holds for server pages and print views too. "Please follow as close
  as possible the canvas when there is one (remember that)" (owner, 2026-11-23, after the printed
  cards page did not match its boards).
- **UI-3** [apps] Each platform adapts a board with its own native elements (an iOS sheet, a
  Material bottom sheet, a web `<dialog>`); the canvas says what and in what order, the platform
  says how. Wire formats are never invented per platform. (owner, 2026-11-18) → TEAM.md
- **UI-4** [all] Discord is the template to learn from for the chat; iMessage and WhatsApp are
  the yardstick for how native the phone apps feel ("sloppy" = non-native). (owner, 2026-11-09,
  2026-11-15)
- **UI-5** [canvas] Boards use only the demo world's people and content (Ana, Tom, Lina…), never
  a real member's name, face or address.

## Buttons, menus, forms

- **UI-10** [all] Every button and form locks the moment it is tapped and shows feedback (dim,
  spinner) until its work settles; a double tap never sends twice. Server endpoints that create
  things are idempotent anyway. (owner, 2026-11-09, after one guest's eight taps made eight
  accounts)
- **UI-11** [all] Menus (message actions, the composer's add menu, sheets of choices) are
  grouped list rows with a line icon on the left, Discord-style; never stacked full-width
  bordered buttons with emoji. (owner, 2026-11-09)
- **UI-12** [all] Text fields are at least 16 px / pt / sp (iOS zooms the page on smaller fields
  and the screen scrolls sideways). (lead, 2026-11-10)
- **UI-13** [all] No screen scrolls sideways.
- **UI-14** [all] Short labels that don't wrap ("Comment", not "Comment for the team").
- **UI-15** [all] On a list screen the "add one" action is an icon at the top right (Members,
  Groups…), not a row or a big button in the list. (owner, 2026-11-22) → canvas v185
  The console's Members too: "it should be just "+" like on chat /#/members" (owner, 2026-12-23).
  Exception, his the same day: on the console's Website page "Propose a new version" is the first row,
  "since it's where it would show up".
- **UI-16** [apps] Copying gives feedback (a check mark; on phones the success haptic).
- **UI-17** [apps] Confirmation inside the app, never the browser's `confirm()`; a dangerous
  choice that is one tap away (making someone a steward, deleting) asks first. (lead, 2026-11-10,
  2026-11-22)
- **UI-18** [apps] A server error is shown with the app's own words chosen by the `error` code;
  never the server's `message` text. → every contract's error tables

- **UI-26** [apps] A form on a phone has ONE main button, at the bottom (Create / Save changes),
  never repeated in the header. On a laptop, where a form has no bottom bar, Save sits top right.
  "remove, just at the bottom enough" (owner, Event form canvas, 2026-11-24)

## Navigation

- **UI-20** [apps] A ‹ back button never pushes a screen: it goes back one step when that step is
  ours, else replaces the screen with its parent. (lead, 2026-11-10, after back loops)
- **UI-21** [apps] Phones: a bottom bar Today · Calendar · Messages · Groups · Town; laptop and
  tablet keep the left column. (owner, 2026-11-22) → docs/one-shape.md §1. Changed on 2026-11-22:
  was Home · Calendar · Create (+) · Groups · Town. (to confirm on iPhone: TEAM.md and the
  canvas agent's notes still name the older bar.)
- **UI-22** [apps] Tapping Town always opens the main channel (`general`), never the last channel
  opened; a second tap scrolls to the newest. (owner, 2026-11-20)
- **UI-23** [apps] Profiles push as their own screen; drawer rows open screens, never sheets.
  (owner, 2026-11-15) → iphone.md for the one exception
- **UI-24** [apps] Wording in the chat: "group" (never "pod"), "Steward" (an admin), "Door" (the
  check-in role of an event), "To-do", "Members" (the directory row). The main channel shows as
  "Townsquare"; these names are display only, never written back to ids or mail aliases.
  (owner, 2026-11-14 to 2026-11-17)

## Names, not ids

- **UI-30** [all] Never show an npub, a hex key, a group id, an event id or a token as text,
  anywhere (pages, mails, apps, boards). "Also don't ever display a npub." (owner, 2026-11-18)
- **UI-31** [all] A person without a profile reads "Somebody" (an agent "An agent"); several
  unresolved people fold into "and one other" / "and N others", with keys at most in a hover
  title. Changed on 2026-11-19: was "Unknown" and a shortened npub.
- **UI-32** [all] A channel, group or event whose name has not loaded shows a neutral placeholder
  (skeleton bar), never its id; an unknown channel reference reads "#channel".
- **UI-33** [all] "Always use the custom slug if one is set as a general rule": every event link
  uses its slug; never "ev-…" in text ("Just use the name of the event"). (owner, 2026-11-18)
- **UI-34** [all] The belfry's own service keys (the belfry key, the groups key) never appear as
  a person (a host, an author). What they write for someone carries a `by` tag and shows as that
  person's. (owner, 2026-11-19, 2026-11-23) → docs/cards.md §2.2
- **UI-35** [apps] An in-app link (a channel, event, to-do, message, person, drop box) is never
  shown as a raw link: it is a preview box that opens the thing and offers its direct action.
  (owner, 2026-11-20) → vectors/references.json

## One shape for conversations

- **UI-40** [all] Everything is a channel behind the scenes: channels, groups, events, DM
  conversations, e-mail threads, to-dos, proposals and message threads share one shape: an
  expandable header, the feed, the composer. Only the header's content and quick actions differ.
  "It's important to try to stay consistent both for the way it works and looks / behave."
  (owner, 2026-11-22) → docs/one-shape.md §2
- **UI-41** [apps] The header is two lines at most: the title, then one row of one-colour icons
  with counts (zero = left out); no avatars and no message count in it. Items leave in the fixed
  order of the contract when the row is short. Each item has a spoken label. → docs/one-shape.md §2
- **UI-42** [apps] Pulled down, the thing itself is on top (the e-mails, the to-do, the event,
  the channel's description and pins) and the conversation below. Each row of the pull-down
  opens a screen; nothing unfolds as a list in place.
- **UI-43** [apps] Events, to-dos, proposals and e-mail threads have three states: tiny (the
  header), mid (the default while it needs me) and full.
- **UI-44** [apps] One hold menu on every message: reactions, Reply, Make a to-do, Copy text,
  Copy link, Pin (direct messages: reactions, Reply, Copy text only). → docs/one-shape.md §3
- **UI-45** [apps] Actions about an item (to-do made or done, RSVP, vote, meeting) show as one
  activity line in the feed with a hook that opens a small preview with its quick action.

## Look

- **UI-50** [apps] Light and dark mode. A belfry's brand colour is used as the accent only where
  it reads (4.5:1 on the page and on raised surfaces, per mode); apps never draw text or icons
  in the raw primary colour. (owner, 2026-11-21) → GET /api/v1/branding `colors`
- **UI-51** [apps] Nothing conveys state only by a subtle grey or by animation (the owner tests
  on an e-ink Android tablet); motion respects the system's reduced-motion setting.
- **UI-52** [apps] Pictures keep their size while loading (dimensions from `imeta dim`), so the
  feed never jumps.

## Offline first

- **UI-60** [apps] Everything already seen opens at once from the device's store; channels and
  conversations open instantly and never wait for the network. (owner, 2026-11-15)
- **UI-61** [apps] Every write goes through the outbox: it survives going offline and a restart,
  keeps its order per conversation, and a final refusal shows next to the item with Try again /
  Discard. Never a write that only lives in memory. (lead, 2026-11-09) → messages.md MSG-60…
- **UI-62** [apps] A profile (a person's or an agent's) shows their latest activity: the 5 to 10
  newest of: messages and replies in channels the viewer can read (first line), events created,
  RSVPs, to-dos created and completed, groups created; a tap opens the item. Never anything from
  direct messages or from channels the viewer can't read. "when I open the profile of an agent
  or anyone, I should be able to see … the latest activity … maybe the 5 or 10 latest ones."
  (owner, 2026-11-29, via the iPhone agent: iPhone first, web and Android later)
- **UI-63** [iphone] Lists of things one can remove are native rows with swipe left to reveal
  the action (and the hold menu), never a "Remove…" line under each row. "this is not the
  proper native way on iOS to show a list of items and delete them … swipe left to reveal … it
  takes too much space." (owner, 2026-11-29)
  Changed the same day by UI-65 for agents: an agent is never removed from a list.
- **UI-64** [apps] A profile shows to-dos first: when the person or agent has claimed to-dos
  (working on, assigned) or recently done ones, that section comes before anything else about
  what they do; "Recent activity" (UI-62) is a separate section after it. "If the profile has
  claimed todos or recently done todos always show them first. Then a different section for
  latest activity." (owner, 2026-11-29)
- **UI-65** [apps] An agent is removed and renamed only from the agent's own profile page; the
  Me page links to one's agents (a row per agent that opens its profile). No swipe to delete on
  the agents list, and no remove in a hold menu there: "it requires reviewing first the
  profile." (owner, 2026-11-29)
- **UI-66** [apps] A send never stays on "Sending…" without end. Each attempt has a timeout;
  when the time is up, or the relay / the belfry refuses, the item reads "Not sent" with Try
  again / Discard (UI-61). A retry follows the same rule: it either goes out or fails again
  within the timeout. Tapping a failed or still-waiting item opens "Why?": in plain words what
  step failed (no connection, the relay refused, the signer did not answer, the belfry could
  not send the e-mail…), the relay's or the belfry's own words, when, how many tries, and Copy
  details for a bug report. No secrets and no message text in those details. "There should be
  a timeout and a proper way to get more info about the reason it failed" (owner, 2026-11-30,
  after an e-mail reply on iPhone failed at once, then hung on retry).
  Since MSG-80 / MSG-81 the item shows the red ! mark instead of the words "Not sent · Try
  again · Discard · Why?", and the details open from the mark; the timeout rule stands.
- **UI-67** [apps] One device row everywhere in an app (Me → Devices, "Who can read this",
  any other list of my devices): the same component, so a fix lands in every list at once.
  The row: an icon, what the device is (phone model or "Chrome on Mac"; else the app's name,
  never "A device"), a "This device" chip, and ONE second line: when it was last seen /
  active ("active now", "active 3 days ago", with date and time available); no "Added" date.
  Removing is a red trash icon on the right of every device but this one, then the
  confirmation; not a "Remove" word and not a swipe. Other people's devices are never listed,
  only counted. "List of devices should allow me to remove them … make sure it records and
  says what device it is." "Better use the trash icon. Also make sure you reuse the same code
  for consistency so that it's also fixed everywhere at once. Only show last seen / active."
  (owner, 2026-11-30)
- **UI-68** [apps] A profile's header is short and carries no labels: face, name, address, then
  the place, the tags and the role(s) as plain text and chips, nothing else. Labels ("Place",
  "Tags", "Role") show only when editing. Below (after the to-dos of UI-64): "Recent activity"
  with the 5 latest items and "Active in" with the 5 latest channels the person is active in,
  each with a "View all" link to a list screen of all activities / all channels (only what the
  viewer may read, as UI-62). Instead of Share: a QR code button that reveals the QR code that
  opens the profile, the link under it with Copy, and a switch between sharing the profile's
  link and the e-mail address (QR and text change with it). The link names the person by
  username, never by an id (names-not-ids): `https://chat.<domain>/u/<username>`. "Show in
  the header of the profile the location, tags and roles. No need for labels. Keep it short.
  When editing you can show the labels. Show only 5 latest activities and 5 latest channels
  in which the user is active with in both cases a link to view all … Instead of the share
  button show a QR code button … with the link below with a way to copy it. Show a switch to
  switch between sharing profile url and email." (owner, 2026-11-30)
- **UI-69** [apps] A retry of an e-mail the belfry did not confirm publishes the SAME event
  again (same id), never a new one, so the belfry cannot send it twice; Discard on such an
  item warns that it may already have gone out. (lead, 2026-11-30, with UI-66)
- **UI-70** [apps] In a form with one field, Enter (Return, the keyboard's Go) does what the
  form's main button does, once the field is valid: on Log in, Enter after a valid e-mail sends
  the code. "'enter' after entering a valid email should just 'send the code'." (owner,
  2026-11-30, web Log in)
- **UI-71** [apps] [server] Everything a person does shows at once and works offline. The app
  writes the action down on the device first, shows its result, and sends it from the outbox
  when it can; nothing a person taps waits on the network. That holds for actions the belfry
  carries out too (accepting or declining a request, roles, invitations, settings): the app
  shows the decision as made and queues the call, and the server answers such a call as soon
  as it has written the decision down, doing the work behind the answer and trying again by
  itself. Only when the action finally cannot be carried out does it come back, marked, with
  "Try again". "It should be instant like everything else in the app. Remember that
  everything is event based and start with local offline record of events with an outbox /
  queue of events that still need to sync. So everything should be super responsive and work
  offline and sync when back online." (owner, 2026-12-04, after Accept on a join request
  failed and was slow on iPhone)

## Local first (a founding principle)

"You really need to think as the webapp and android and iPhone as just browsers with their own
local storage that stores all the events that they need for offline and fast rendering. All
actions are instant because they record themselves locally." (owner, 2026-12-05). Every new
screen and every review starts from these rules; UI-71 is their first statement.

- **UI-72** [apps] An app is a browser of events with its own store. Everything it shows comes
  from events kept on the device (messages, lists, settings, requests, device lists, roles,
  what the server answered last); the network only brings new events and takes away the ones
  made here. No screen waits for the network to draw, and none is empty offline when it was
  ever seen online. (owner, 2026-12-05)
- **UI-73** [apps] Every action records itself on the device first and shows at once; then it
  syncs from the outbox. That includes actions the belfry carries out and checks only the
  belfry can give ("Same for name check"): the app shows what the person asked for and keeps
  asking the belfry until it has an answer. (owner, 2026-12-05) → UI-71
- **UI-74** [apps] Something that needs the belfry's confirmation shows its state with the same
  marks as a message (MSG-80…86). The new value replaces the old one IN PLACE at once, with
  its mark beside it: clock = has not left the device, one tick = at the belfry, being
  checked; the mark can be tapped for details and goes when the belfry confirms. No extra
  line and nothing moves, except for an error: only a refusal adds a line under the value
  (the reason, Try again, or Try another for a name, and Discard, which puts the old value
  back). Never a spinner that locks the screen. With UI-80, online and answered within 2
  seconds no mark shows at all. "Better to show directly the new value with the clock then
  one tick that can be tapped on to get details instead of taking a new line… we only take
  an extra space and move the ui if there is an error so that we can retry. Same for
  changing username." (owner, 2026-12-05) → local/pattern. Changed on 2026-12-05: was "the
  new value shows UNDER the one it replaces until confirmed" (his first idea the same day).
- **UI-75** [apps] The belfry is a direct-message conversation, "because it actually is".
  Everything a device sends is the same thing, a message, whether it goes to a contact, a
  channel or the belfry (a profile update, a role change, a decision): each can be opened,
  inspected as raw JSON, and cancelled while it has not been confirmed (which undoes what
  the screen showed). The conversation with the belfry sits hidden at the top of Messages,
  revealed by pulling down, and is pinned there while something outgoing is pending.
  Pending outgoing messages show as a number on the Messages tab, told apart from the unread
  count; a refusal shows a red ! and is answered by the belfry in that conversation, in
  plain words. No secrets in what is shown. (owner, 2026-12-05, as recorded by the canvas)
  → Local first, section E (local/belfry-*). Changed twice on 2026-12-05: first a "Sync
  log" at the end of the settings, then an "Outbox" behind the person's picture on Today;
  both are withdrawn, and so is the picture menu. To confirm: the wire (today these are
  signed HTTP calls; whether they become real events to the belfry's key or are shown as
  such), and how raw JSON is shown for an encrypted message.
- **UI-76** [apps] [server] What only the belfry can make (a sign-in code, an invite link, a
  ticket for a guest) is still asked for at once and shown as waiting with the same marks;
  it fails fast with a plain reason, never with the browser's own words, and never says
  "there is no such thing" when the cause is no connection. Every call has a timeout. The
  server answers a repeated call the same way, so the outbox may send it again. (lead,
  2026-12-05, from the three apps' audits)
- **UI-77** [apps] An error line sits BELOW the buttons it belongs to, and its space is kept
  (empty) when there is no error, so nothing on the screen moves when it appears. "Error
  message needs to be below the buttons. Avoid make the UI jump. So make sure there is enough
  space reserved for such error message." (owner, 2026-12-05, on home/members-failed)
- **UI-78** [apps] A list never repeats big primary buttons on every row. The row opens the
  item and the actions live there; a swipe on the row is the shortcut (a join request: right
  = Accept, left = Decline, done at once with Undo). On a laptop, where there is no swipe,
  the row opens the request. "Let's remove the accept decline buttons from this list.
  Instead they should be once we open the actual request and we should have the classic
  swipe the row left or right to accept or decline as a shortcut. It simplifies things. It's
  never a good idea to have big primary buttons that are repeated." (owner, 2026-12-05) →
  home/members-request-open, home/members-request-swipe
- **UI-79** [canvas] [apps] A new screen is made of the components that exist (the reaction
  chips with the smiley-plus, the feed's "N replies" chip, the thread screen) before
  anything new is drawn or built. (owner, 2026-12-05, as recorded by the canvas)
- **UI-80** [apps] The waiting states of UI-74 show only when the app is offline or when the
  belfry has not answered after 2 seconds. Online, with an answer inside 2 seconds, the new
  value simply takes its place with no mark at all. A refusal
  shows whenever it comes. "Since 95% of the time people will be connected and would get an
  immediate feedback, we should avoid making the interface jump. So maybe only when offline
  or if it takes more than 2s we should show this." (owner, 2026-12-05) → local/pattern
- **UI-81** [apps] The exception to local first: at sign-up, picking a username waits for the
  belfry's check. While it checks, a grey line ("Checking name@domain…") and Continue locked;
  free = a green line and Continue works; taken = a red line with two free names to tap,
  Continue stays locked. The line's space is reserved (UI-77). Changing the username later,
  in Edit profile, stays local first (UI-74). "At sign up it's ok to wait for the response
  of the belfry." (owner, 2026-12-05) → local/signup-checking, -free, -taken
- **UI-82** [apps] Online and offline are two separate flows for a value the belfry checks
  (a username is the model). Online: the name is checked as it is typed, with throttled
  requests; a green check means "free, not saved yet"; Save is then immediate. Offline: no
  check is possible; Save queues the change as a message to the belfry (UI-75), and the profile, reopened, shows
  the new values with the clock. The username always travels as its own update, apart from
  the other profile fields, so a refused name never blocks the rest. Back online, a refused
  name looks exactly like the online "taken" state, and a red ! sits on the person's picture
  until they fix it. (owner, 2026-12-05, as recorded by the canvas) → Local first, section B
- **UI-83** [apps] Opening your belfry in Messages (UI-75) shows an event list, not a
  conversation: "a list of nostr events presented in a human readable way for easy
  debugging". Each row is one event in plain words, with Sent or Received, the event kind
  and the message marks. It shows this person's events by default; one tap switches to all
  events. Encrypted events are listed too, marked "encrypted" (and "not for you" between
  other members); their contents are never shown. The payload is hidden behind "Show event
  payload". A profile update has no separate "at the belfry" step: the belfry accepts or
  refuses it in one answer. (owner, 2026-12-05, as recorded by the canvas) →
  local/belfry-events, local/belfry-events-all
- **UI-84** [apps] One composer. Every place where a person writes (a channel, a thread, a
  reply, a comment on a to-do, an event's chat, a proposal, a private message, an e-mail
  reply) uses the same composer component on that platform, with the same abilities: text,
  pictures and files, @ people and # channel autocomplete, drafts, the outbox. A place turns an
  ability off by an explicit option when the wire cannot carry it, never by having its own
  copy. The same holds for every repeated part (rows, headers, sheets): one component, reused,
  so there is less to maintain and the behaviour is the same everywhere; a new component needs
  a reason. (Owner, 2026-12-14; strengthens UI-79.)
- **UI-100** [phones] The composer is a tall rounded field with its + inside at the left and the
  send button inside at the right, like the Claude app's; today's is too low. One component, so
  everywhere a person writes (UI-84). (owner, 2026-12-22, with a screenshot.)
- **UI-101** [web first; the phones when the owner says so] In focus the composer's lower row is:
  +, a chip, then at the right a microphone and send. The chip says what will be posted and
  where: the type in full strength (Message, To-do, Note), the place dimmed ("#requests",
  "Garden crew", "Ana"). A tap on it changes the type. (owner, 2026-12-22, with a screenshot of
  the Claude app: "Instead of model name, show where the message will be posted (use that chip to
  reflect the current type between message/todo/note and then the place".) Note is offered once
  notes exist (CH-93).
- **UI-102** [web first] The microphone records a voice message to post quickly: a tap starts, the
  row shows the time and the level, with cancel and send; send posts it. What was recorded is
  never lost (the recorder keeps it on the device until it is posted). The same audio attachment
  as today's recordings, no new wire. (owner, 2026-12-22.)
- **UI-103** [apps] One full-screen picture viewer for the whole app: messages, Files, to-dos, events,
  notes, direct messages. Swipe to the next and the previous; at the bottom left who posted it and
  when, with a link to the original post; a button to save the picture. (owner, 2026-12-22: "Make
  sure you reuse a common component for showing a full screen carousel of pictures".)
- **UI-104** [apps] In every list with times (groups, messages, channels) the times are aligned in
  one column at the right, whether or not there is something new; the number of new messages stands
  below the time, never beside it. (owner, 2026-12-22.)
- **UI-85** [all] The screen about you is "Your account" (it was "You"). In order: a "Profile"
  label above the first block; Devices; Apps (the other Nostr apps connected to this account,
  PRIV-45); then "Switch account"; then Sign out. No Community section. (Owner, 2026-12-14;
  boards to come, nothing built.)
- **UI-86** [all] Apps is its own screen: the connected apps, and a way to connect one, which
  on a phone opens the camera to scan the app's `nostrconnect://` code. When this device holds
  more than one account, scanning such a code (from Apps or from any scanner in the app) first
  shows the list of accounts and asks which one the app is for; with one account that step is
  skipped. (Owner, 2026-12-14; boards to come, nothing built.)
- **UI-87** [all] A community sets its own backdrop for the chat (the picture behind the town and
  the empty screens), in place of Belfry's pencil drawing of the belfry: one picture for light
  and one for dark, each in a wide and a tall form, set by the belfry's admins; "none" stays
  possible. Web, iPhone and Android use the same setting. Owner, 2026-12-16: "Yes for backdrop
  setting" (asked by the votc community: its valley scene instead of the pencil belfry). Canvas
  first; the setting's wire is written in a contract before any platform builds it.
  Owner, 2026-12-16, on the boards: (a) "A community should be able to set a fixed image
  backdrop, a video, a svg, or an html page which would listen to the belfry relay and do stuff
  based on events received." (b) "Allow for setting just one and derive the other 3 from it,
  while allowing to customize it for each mode." (c) "Branding for stewards of the belfry within
  the chat app since it's where it's being applied." So: kinds Belfry's drawing (default), none,
  picture, video, SVG, live page; one upload makes the other three forms, each replaceable; set
  by the belfry's stewards in the chat's Belfry settings › Branding, not in the console. A live
  page never reaches the chat's storage, keys or session and never acts as anyone (lead).
- **UI-88** [all] The belfry has a homepage of its own in the chat (a generic one, next to the
  personal home "Today"), opened by tapping the belfry's name (top of the left bar on a laptop,
  top of the Town drawer on a phone): its name, description and logo (a steward edits them
  there), a way to the backdrop settings and to the console for stewards, stats such as the
  number of members; for a member also the most active members lately and the groups and
  channels. Not signed in, it is the belfry's homepage, with Apply, Follow updates and the latest
  public updates. Owner, 2026-12-16: "I'd make it clickable to open the homepage of the Belfry
  in the chat app (… name, description, logo and edit them if logged as steward, go to the
  settings to edit backdrop, open the Belfry console, see some stats about number of members,
  and if logged in as a member, most active members lately and groups and channels. Like a
  generic homepage (whereas today is the personal homepage). If not logged in that page should
  be the homepage with the option to apply or follow updates and see latest public updates."
  Boards: Branding canvas, note n-bhome (drafts).
  The homepage sits on the belfry's backdrop (UI-87), never a cover of its own; signed out, the
  visitor can follow updates by e-mail (Owner, 2026-12-16, boards approved).
  Contract for UI-87 and UI-88: `docs/branding.md` (wire, limits, the live page's rules, the
  homepage's data per audience, the most-active switch).

- **UI-89** — One sentence says who can read a conversation, everywhere: next to the lock, as the
  lock sheet's title and as the lead of "Who can read this": **"Only <who> can read this"**
  ("Only Lina and you", "Only the 3 people here", "Only members"), or **"Your belfry can read
  this"** when the conversation is not end to end. No other wording for the same thing.
  (Owner, 2026-12-17: "sounds good", board consolidate/g-lock-wording on the canvas "Components
  to consolidate", approved.)
- **UI-90** — A header that can be opened always shows a caret: ⌄ folded, ⌃ open (Owner,
  2026-12-17: "always have a caret to suggest it can be expanded").

- **UI-91** [all] Where a screen says a 6-digit code was sent, it also says from which address
  (owner, 2026-12-18: "say from which email address it has been sent to help people find it if it
  arrived in their spam. If you detect @gmail.com, offer to open gmail (same for other popular
  email providers)"). Words: "Type the 6-digit code we sent to <their address>. It comes from
  <sender address>; if you don't see it, look in your spam folder." For a known provider a button
  "Open Gmail" (Outlook, Yahoo Mail, iCloud Mail, Proton Mail, Fastmail) opens the inbox in a new
  tab (web) or the provider's app, else its web inbox (phones). The provider is read from the
  address the person typed, on the device; nothing is looked up. The sender address comes from
  `belfry.json` `mail.from` (the address only, no name). Server pages, web chat, websites'
  sign-in, iPhone (IOS-33), Android (AND-34).
  Under the code, each way on stands on a line of its own with a › at the end: Send a new code,
  Open Gmail, Use another e-mail. (owner, 2026-12-23, on the members' pages' sign-in: "one link per
  line to send a new link or open Gmail with >"; the same on all the belfry's own sign-in pages.)
- **UI-92** [server] The set-up wizard's code step has a link "Not received?" (owner,
  2026-12-18). It opens a short list in the page's secondary style: "Sent from <sender> through
  <provider>."; the last mail for this person with its time ("accepted by <provider> (<reply>)",
  "refused by <provider>: <code> <the provider's words>", "could not reach <provider> (<why>)" or
  "No mail has been sent yet."); the sender's domain's DNS records with ✓ / ✗ and the record to
  add when one is missing; the provider's own word on the domain when it gives one; and last
  "Check your spam folder. Then 'Send a new code'." A ✗ only for a record that is certain: one
  whose name the provider sets per account (Lettermint's DKIM) points to the provider's
  dashboard instead. The provider's words are shown as text, cut at 300 characters. Only on the
  set-up wizard: a sign-in page open to anyone never shows the belfry's mail internals.
- **UI-93** [server] During set-up only: when the mail provider does not take the code mail, the
  code step says so itself, with the provider's reply ("The code was not sent: refused by … ").
  Everywhere else a code screen stays silent about delivery. (Owner, 2026-12-19: "Yes only
  during set up".)

- **UI-94** [apps] "Latest activity" is the name of the section on every profile (was "Recent
  activity", UI-62) and of a widget on Home showing my own last 5 actions, each opening its
  place; never a private conversation, never a channel the viewer cannot read. An agent's
  profile always shows its To-dos and Latest activity sections, also when empty. (owner,
  2026-12-21, to the web agent; web chat 15e6912; boards home/latest-activity-widget.)
- **UI-95** [apps] My own agent's profile shows both faces (owner and agent), "<Owner>'s agent"
  with the owner linked, its description, a Message button, and a pencil that opens an edit
  page: Name, Instructions (the word for an agent's prompt), the private-access switch, Remove.
  No "Only you see this" card. For an agent that runs outside the belfry the page says
  "Instructions: Set where <name> runs" (changed by SRV-142: its owner writes description, picture
  and instructions here too). Replaces where UI-65 put rename and remove. (owner,
  2026-12-21, to the web agent; boards home/agent-profile-mine, home/agent-edit, -elsewhere.)
  UI-94 changed the same day (web chat 0f6f55d): the Home widget shows EVERYONE's activity in the
  places the viewer can read, like a notification centre: face, "<name> <verb>" (posted, replied,
  added, took, assigned X, completed, is going, might go, voted), then the kind's icon and
  "<kind> in <place> · <when>"; the content only on hover. Profiles use the same rows.

- **UI-96** [server] On a laptop the console's page never scrolls as a whole: the menu, a list's
  header (title, action, search) and the drawing stay in view; the list scrolls inside its own
  column, and so does the column opened beside it. "scrolling down should only scroll the list
  of members and keep the header fixed. Also the Belfry illustration should be fixed … Only
  parts of it are scrollable." (owner, 2026-12-21, relayed by the web agent; Members first.)
  UI-94, added the same day: rows of the same person, the same kind of activity and the same
  place within one hour are one row with a count ("Leen added 7 to-dos", "Valley sent 4
  messages in #Tests"); the widget's five rows count such groups. (owner, 2026-12-21.)
- **UI-97** [all] On a profile screen, tapping the picture shows it large (full screen, close by
  tap or swipe down). (owner, 2026-12-21.)
- **UI-98** [apps] An address written in a message shows without `https://`, `http://` and `www.`,
  on one line, cut at the end with "…"; the site's name is always what shows first. Tapping opens,
  and copying copies, the full address. A link with its own words keeps them. (owner, 2026-12-21.)
  The phones cut after 34 characters, as text there can't be held to a line; the web cuts where
  the line ends. (lead, 2026-12-22.)
- **UI-99** [phones] Back from a screen opened in a channel's or group's pull-down menu returns to
  that channel, at the same place in the feed, with the menu still open. (owner, 2026-12-21.)
- **UI-105** [server] The fixed header of UI-96 holds for every list of the console: Members, Agents,
  Plugins, Printed cards. (owner, 2026-12-23.)
  Built 2026-12-23: what scrolls sits in one `.lscroll` (consoleui.STYLE); Printed cards, which
  is no column, keeps its title and lead and scrolls the form with the list. Phones scroll the
  whole page, as before.
- **UI-106** [apps] Only the middle of a screen scrolls, and it always gives way a little under the finger,
  also when its content is shorter than the screen, so one feels that it scrolls. The top bar and
  what stands at the foot (the text field, the bottom bar) never move or bounce. "Make sure that the
  middle part of the screen is scrollable even when not enough content like on iOS to show that this
  middle part is scrollable but not footer and header." (owner, 2026-12-23.)
- **UI-107** [apps] Going back looks like going back: the screen left slides out to the right and the
  one before comes in from the left, whichever way one goes back (the ‹ button, the phone's own
  gesture or button). (owner, 2026-12-23, on the web.)
- **UI-108** [apps] Every tap answers at once. "It takes 2s before tapping and something happening. Make sure
  there is instant feedback … It should be all super snappy since it's all offline first." (owner,
  2026-12-23, on the web.) What that means, measured with a belfry's real amount of messages on a slow
  phone: the thing tapped shows it within 100 ms; the next screen is there within 200 ms, drawn from what
  is on the device, with its movement; going back shows the screen as it was left, in the same place,
  without building it again; nothing that arrives, is decrypted or is checked meanwhile may hold up a
  tap. A change that makes these slower does not ship.
- **UI-109** [apps] Opening something slides it in from the right, everywhere the same (its counterpart is
  UI-107). (owner, 2026-12-23.)
- **UI-110** [apps] The list of groups looks like the list of conversations in Messages: the same rows (face
  or shape, name, last message in one line, time at the right, unread). (owner, 2026-12-23.)
- **UI-111** [apps, new design] Today, from the owner's use of it on an iPhone (2026-12-24 / 25):
  - "Have always a first empty todo with placeholder so that I can immediate start typing a todo
    where it will be." The first row of Your to-dos is always an empty one, in place, looking like
    the other rows (ring, words, where it goes); no + and no separate form.
  - "Add a section latest activities with a feed of latest activities across the belfry (who did
    what)." The rules of UI-94 hold: everyone's, only from places the viewer can read, never from a
    private conversation, one row per person, kind and place within an hour.
    It shows people: nothing the belfry's own keys write (belfry.json `nostr.pubkey` and `groups_key`), and
    nothing at all from where the belfry tests itself: the channel with the id `tests` and the groups whose
    id begins with `pod-tests-` (by id, never by name). Other agents stay. (lead, 2026-12-25, from the
    owner's pictures.)
  - "If a section has no content, don't show it." No line that says that nothing is there; the
    empty to-do is always there, so Today is never blank.
  In the app for several communities, and so in the phone apps that follow it (UI-132), Today has no
  empty first row: the round plus opens on a to-do there. (lead, 2026-12-31; to confirm by the owner.)
- **UI-112** [apps, new design] "In today, top right my avatar should open my profile. Then from there
  a settings icon to go to my account settings." My accounts and other belfries are reached from the
  settings. (owner, 2026-12-24)
- **UI-113** [apps, new design] The search of Contacts and of Messages is hidden and comes when the
  list is pulled down at its top. Messages has no "New message" button at the bottom: the + in its
  bar does that. (owner, 2026-12-24: "Contacts should hide by default the search", "Pulling the list
  of threads should also reveal the search … Remove the button at the bottom".)
- **UI-114** [apps, new design] "Move the list of events sent to the belfry to the settings screen as
  it is an advanced move." (owner, 2026-12-24.) Replaces the place UI-75 and UI-83 gave it (hidden at
  the top of Messages); what it shows stays. Something refused still has to be seen: the red ! moves
  from the Messages tab to my picture on Today and to that row in the settings; what only waits is
  not counted on a tab any more (lead).
- **UI-115** [web] Opened from the home screen of a phone, the app fills the screen as in the browser:
  the bottom bar and the text field stand at the bottom edge with only the room the phone itself
  asks for, once, and the text field stands right on the keyboard. (owner, 2026-12-25: "Notice the
  empty space at the bottom when using the webapp as an installed app on homescreen.")
- **UI-116** [apps, new design] The top right of a channel or conversation has no search and no bell: both
  are in the menu that comes down from the top bar (CH-133). (owner, 2026-12-25, for the iPhone.)
- **UI-117** [phones first] Several communities in one app, "following the demo of web app … I should be able
  to see all communities at once. And then switch between them if I want to focus just on one, based on each
  tab." (owner, 2026-12-25.) As in the demo: each tab shows "All communities" mixed, newest first, each
  row saying which community it is from; pulling the title down, or a long press on the tab, picks one or
  all; each tab keeps its own choice. What is written always belongs to one community, and the app says
  which before it is sent. For Android (owner, 2026-12-25, #android): "The Android app should be
  oriented on the user, not the community. So by default the tabs Today, Calendar, Contacts, Messages,
  Groups should be across all communities the user is a member of. The html demo showed the way to filter
  from the header." "And indeed, groups can stay within messages." The bar stays UI-118's. (Being built on
  Android; first a separate test app.) The header, on the boards: "Down caret should be next to All
  communities, not next to eg. Messages. And when one is selected, keep Messages on top. Just change the
  value of 'All communities'." So the tab's name is always the title, and the line under it says "All
  communities ⌄" or the chosen community's name with the same caret. (owner, 2026-12-26, review page.) A tab's number is always
  the sum of all communities, also when one is chosen. A community without a logo of its own
  (`branding.logo` in belfry.json) shows its name's first letter on its accent, or on a colour picked from
  its domain. (lead, 2026-12-26.)
- **UI-118** [apps, new design] The bottom bar's order: Today, Calendar, Contacts, Messages, Town. (owner,
  2026-12-25, in a to-do to the lead.)
- **UI-119** [all] Rows line up the same way everywhere: "Make sure the disc of todos is always top aligned
  and the number indicator of new items always right aligned in rows." A to-do's circle stands on the first
  line of its text, however many lines follow; the count of new items stands at the row's right edge.
  (owner, 2026-12-26, review page.)
- **UI-120** [all] An address with a key or an event id in it (`…/p/npub1…`) is shown with that part cut
  ("…/p/…"), in messages, previews and lists; opening and copying keep the whole address. Follows from
  "never show an npub" (UI-30…35). A bare key in a message: the person's name when this belfry knows them,
  else "…"; a bare 64-hex word (a checksum) and anything in code stay as written; an nsec is "…" everywhere.
  What is sent, saved or copied never changes. Android writes the shared cases. (lead, 2026-12-26.)
- **UI-121** [all] Parts that exist several times become one (canvas "Components to consolidate", owner,
  2026-12-27, review page): "X joined" lines (face, one sentence, time at the right); small stacks of faces
  (two sizes, five at most, then +N); a conversation's top bar shows the ICON of a channel, group or event
  and the FACE of a person; preview boxes under a message are one grey box with a small picture; lists of
  rows are the menus' grey card. Web first, then the phones.
- **UI-122** [app.openbelfry.org] The first screen for new people has the globe animation and "Connect to the
  internet of sovereign communities"; Today shows one's to-dos of all communities. "Implement only on
  app.openbelfry.org for now." (owner, 2026-12-27.)
- **UI-123** [app.openbelfry.org] There is no public list of communities: one types an address or pastes an
  invitation link. "No list". (owner, 2026-12-27.)
- **UI-124** [app.openbelfry.org] The app's icon: two or three bell towers, as it stands for several
  communities. To be drawn. (owner, 2026-12-27.)
- **UI-125** [apps] Your profile across communities. The first community you joined is your home base, and the
  profile there is your default one. In another community nothing is copied by itself: where you edit your
  profile for the first time, the app offers "Copy my profile from <first community>" (name, words, picture),
  and Save writes it there. An edit changes the community it is made in, no other. The face at the top right
  opens Me, and from there the app's settings with Update. Each community's page writes with its own key; no
  belfry learns of the others, and the picture is prepared anew for each (PRIV-56). (owner, 2026-12-28: "The very
  first [community] you join is kind of your home base. That's your default profile. And then whenever you join
  another community, you get to copy that profile. But … that shouldn't be automatic.")
- **UI-126** [apps] Adding a community takes two steps, the same as the very first start: the community (its
  address or its QR code), then your username there. (owner, 2026-12-28: "for the two-step, to add a new
  community, go ahead and ship it".) Boards: multi/add-1, add-2, add-camera-off.
- **UI-127** [apps] A top bar never has three lines. It shows the number of people and the number of agents,
  each with its own icon. ("Top bar header can never have 3 lines. Show number of people and number of agents
  (with a different icon).", owner to the web agent, 2026-12-29)
- **UI-128** [apps] A line that says an agent joined always says whose agent it is. ("When showing when an agent
  joined always show who does it belong to.", owner to the web agent, 2026-12-29)
- **UI-129** [apps] No "Invite people" in the menu under the top bar: inviting is within Members. ("In the top
  bar menu don't show invite someone. It's enough to have it within members.", owner to the web agent,
  2026-12-29)
- **UI-130** [apps] Today shows the three latest to-dos on me; "Show more" opens the whole list, with
  Yours and Open. With none on me, it shows open ones that can be claimed there. The end of my list
  leads to the open ones ("Looking for more to-dos? View open to-dos"). Live in the web app for several
  communities. (owner, 2026-12-30, through belfry-webapp; not in the owner's own words here.)
- **UI-131** [apps] Messages has no button with the number of people asking to join: Today has it.
  (owner, 2026-12-30, through belfry-webapp.)
  "Contacts should only be when one needs to select someone eg to send a message to one or multiple people
  and create a group, invite people, etc." So there is no Contacts button or row to browse: not in Messages,
  All channels, New message, the round plus or the side menu of a wide screen (the last by the lead, from
  the same sentence). The list of people opens inside the thing that needs someone
  picked; everyone stays in the town square's Members. (owner, 2026-12-31, through belfry-ios; replaces the
  button at the top of Messages of earlier that day.)
- **UI-132** [apps] app.openbelfry.org is the reference for the iPhone and Android apps: "consider
  app.openbelfry.org as the html version of the Android and iPhone apps. So changes happen there first. Then
  each agent need to see how they can implement them while respecting the native requirements." A change to
  the apps is made and tried there, then each phone brings it over with its own native parts. What one phone
  has and app.openbelfry.org hasn't is not copied across by itself. The communities' own chats get a change
  only on the owner's word. (owner, 2026-12-31.)
- **UI-133** [apps] The to-do list opens on "Nobody" only when some to-dos have no one on them. (owner,
  2026-12-31.)
- **UI-134** [apps] The places of the bottom bar have one and the same top bar: the place's name at the
  left with the community under it, the own picture at the right. Choosing something within a place (a
  channel in Town) changes nothing about where the title stands. Today has no search. The calendar's row of
  days follows the finger freely. (owner, 2026-12-31, to the iPhone agent: "Why is there a search in today?
  I can't I properly swipe the calendar horizontally? … Why is townsquare title centered but not once a
  channel is selected? Lot of inconsistencies.")
- **UI-135** [iPhone] More room above a screen's title. The to-do list is plain rows, not grouped in cards.
  Today's "Show more" is a link, not a row. (owner, 2027-01-01, to the iPhone agent, on 0.11.0: "There should
  be more margin at the top before the title of the screen. The screen list of todos shouldn't use the
  grouped rows, just rows. On today, the show more looks weird as a row. Should be maybe just a link?")
- **UI-136** [iPhone] In Town one writes with the round plus, with all channels on show and with one picked:
  no message field at the foot. The same over an event's four parts (EV-127). Groups, private conversations
  and threads keep the field (MSG-117): the owner has not named those. (owner, 2027-01-01, to the iPhone
  agent, with a picture of Town and its field: "Town square should use the new input.") The web app for
  several communities has the field in Town (docs/panes.md): whether it follows is asked.
- **UI-137** [apps] The round plus opens on one card; the other types are cards behind it, each showing only
  a few pixels of its colour. A tap anywhere on the title bar of the card in front, or on those edges, spreads
  them, so that each says its type; a tap on one brings it to the front. No cross to close it: a tap outside,
  a swipe down or Back closes it, and what was typed is kept (the ways to close: lead). (owner, 2027-01-01, on
  Android: "I should be able to tap anywhere on the title bar of an input to reveal the cards of other types.
  I'd already show the list of them behind but just a few pixels for each so we only see their color and we
  need to tap to expand and see their type." "If the plus is bottom right it doesn't make sense anymore to have
  the cross on the left to close it.")
  Changed by the owner on 2027-01-02, on the iPhone: the round plus stands at the bottom right, on the iPhone too
  ("For consistency I'd also put the plus on the right on iOS."), and so on the web. When the other cards come
  out, the card in front does not move at all; only the others rise from behind it, like a deck of cards ("The
  current card shouldn't move. Only the others should go up like a card deck."). Nothing in a card can be pulled
  to refresh ("In the cards, there shouldn't be pull to refresh.").
- **UI-138** [apps] Where a message is written there is ONE button at the right, always in the same place and
  of the same size: a microphone while there is nothing to send, send as soon as there is text or an
  attachment. Never a disabled send button, never two buttons; the field does not move or change its width.
  Only for messages (channels, groups, private conversations, threads, the plus' Message card), not for
  to-dos, events or meetings. Where a voice message can't be sent (an e-mail reply, an outside conversation)
  the button is send alone. Changes the row of MSG-117 and UI-101. (owner, 2027-01-01: "On WhatsApp and
  telegram the send button is first a microphone but turns into a send button as soon as we start typing
  something. Do the same instead of having the send button disabled before we enter anything and the mic
  removed (which makes the interface jump)." "Only relevant for messages, not for todos or events or
  meetings."; the last sentence: lead.)
- **UI-139** [apps] In the round plus' cards a question's label stays where it is, as in the header of an e-mail:
  "To" (message), "For" (to-do), "With" (meeting, event), "Where". What is chosen stands after it. Choosing
  people offers at most five suggestions, then "Someone else", which searches and also takes an e-mail address or
  name@domain typed in full; an address is no suggestion of its own and never the first one. Somebody who can't
  be reached that way is said in words (MSG-94). (owner, 2027-01-02: "it should be like an email header so the To
  label stays fixed (same with With for events, etc.) and limit to 5 suggestions and then "someone else", which
  should allow not only to search for someone but also to directly enter an email or nip05 (instead of having
  email as first entry).")
- **UI-140** [apps] A card's front has only what is needed to make the thing. Who can see it is an icon in the
  card's title bar, and so is the community it goes to (its picture); both are changed on the back of the card,
  with everything else that used to be behind "More…". The card turns over with the flip icon and back with Done;
  there is no "More…" and no second form. The icons have their words for a screen reader, and a tap on one turns
  the card. Lead: when the community or who sees it can't be known (people of several communities, EV-123), the
  card asks on its front before anything is made; and a wider audience than the one on show is never chosen
  silently. (owner, 2027-01-02: "The visibility should be just an icon in the title bar and a setting in the back
  of the card. Same for the saying / editing in which community it is. Same for More..."; the flip: owner,
  2026-12-31, "Instead of ... show a flip card icon.")
- **UI-141** [apps] Hours are chosen with the system's own time picker, opened at once; no row of proposed hours
  before it. (owner, 2027-01-02: "For setting the time also use directly the native component instead of
  proposing a few options (when creating a meeting on android)."; on every platform that has one: lead.)
- **UI-142** [apps] Turning a card of the round plus over: first the cards behind go away behind the front one,
  then the card turns. Its back stands alone, no edge of another card shows; turned to the front again, they come
  back after the turn. With reduced motion the two steps follow each other without movement. (owner, 2027-01-02:
  "The flipping animation should first hide all the cards in the back then flip the card. When in the flip view no
  need to show the rest of the stack."; the way back and reduced motion: lead.)
- **UI-143** [apps] A card of the round plus opens with the keyboard up and the cursor in its first field for
  free text. Changing to another card keeps the keyboard up, without closing in between, and puts the cursor in
  that card's first field, so that the cards stay where they are. In a message without anybody chosen the first
  field is "To"; of an event it is the address. Where the keyboard and the names of the cards don't fit together
  (the largest text, a turned phone) the keyboard may go while they are spread, and comes back with the card
  picked. (owner, 2027-01-02: "Autofocus to the first free text input and when switching card keep the keyboard
  up and refocus on the new first input so that the cards don't move too much on the screen with keyboard going up
  and down."; the last two sentences: lead.)
