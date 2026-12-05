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
