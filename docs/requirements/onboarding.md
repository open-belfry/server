# Onboarding: signing in, applying, links, guests

Prefix `ONB`. How people get in. Contracts: docs/membership.md, docs/guests.md, docs/roles.md,
docs/website-accounts.md, docs/setup.md, docs/agents.md. Canvas: onboarding, inviting.

## Signing in

- **ONB-1** [all] No passwords. A person signs in with their e-mail address (or name@domain /
  username@domain) and a 6-digit code mailed to it. Codes expire, allow a few tries, and only the
  newest works; the app shows "N tries left". → docs/website-accounts.md §1
- **ONB-2** [all] The device makes its own key first; the code binds that key as a session of
  the account. One client key = one identity: a key already linked to another account is refused
  (`key_taken`), never silently moved. (owner, 2026-11-10)
- **ONB-3** [all] Signing out ends the session at the belfry too (the session is revoked, not
  only forgotten locally) and clears the device's own data; the next sign-in makes a new key.
- **ONB-4** [apps] "Almost in" / "Apply to join" is shown only on a definite refusal of
  membership confirmed by `/whois`, never on a timeout, a rate refusal or for a device that was
  ever in. (lead, 2026-11-19 and 2026-11-23, after the blinking join screen)
- **ONB-5** [apps] The start screen offers "Log in" and "Apply to join"; under the apply form,
  "I'm already a member · Log in". (owner, 2026-11-20)
- **ONB-6** [all] The phone apps sign in natively (name@domain → 6 digits); the browser stays as
  "instead". → docs/website-accounts.md, POST /api/v1/session

## Applying and member links

- **ONB-10** [all] Applying happens inside the chat: a message + the charter's agreements → e-mail
  → 6-digit code → "Your request is pending". Nothing is stored before the code is right.
  (owner, 2026-11-19: the old flow "was a nightmare of so many redirections … so many emails")
- **ONB-11** [all] Approved: the open tab turns into the chat by itself; otherwise ONE welcome
  mail with chat.<domain> written out and a "Chat with the community" button. Never more mails
  than needed, never a detour through another host or an old-looking page. (owner, 2026-11-19)
- **ONB-12** [all] The pending screen shows the name and @username, the person's own e-mail
  address, their message, and: once approved, you are logged in in this browser; elsewhere, enter
  your e-mail to receive a new code. Nothing about keeping the tab open. (owner, 2026-11-20)
- **ONB-13** [all] A member link asks only the e-mail address and the code, then the name and
  username screen. (owner, 2026-11-19) → docs/roles.md
- **ONB-14** [all] A belfry's membership settings decide who invites members (admins | members)
  and how requests are accepted (by stewards | by N vouches). Apps read `may_invite_members`
  first; a person who may not make member links gets a guest link and the line "Only stewards
  invite new members here". (lead, 2026-11-19) → docs/membership.md
- **ONB-15** [all] An accepted applicant is a member, never an admin. Making someone a steward is
  an explicit act with a confirmation. (lead, 2026-11-22)
- **ONB-16** [all] When someone joins the belfry, Townsquare shows one line "‹name› joined ‹the
  belfry›" so everyone sees who entered the room. (owner, 2026-11-22) → docs/one-shape.md

## Names and usernames

- **ONB-20** [all] Apply and member-link sign-up ask the name and "Pick a username:", default =
  the first name (taken → first-last, then -2), with a live check and one-tap suggestions; a
  reserved name says "That name is kept for the belfry". (owner, 2026-11-20)
- **ONB-21** [all] The username is the person's address everywhere: their NIP-05 name, their
  mailbox (username@domain) and how they log in on the phone apps. Explain it with the field:
  log in with it, mentions, direct messages and e-mails. (owner, 2026-11-20)
- **ONB-22** [all] A chosen username is never replaced by an automatic one; guests keep guest-N
  until they become members. → services usernames.py
- **ONB-23** [all] The welcome mail says: log in with username@domain on the Android or iPhone
  app, with a 6-digit code to this e-mail address, and links to belfry.sh/android and
  belfry.sh/iphone. (owner, 2026-11-20)
- **ONB-24** [all] No profile step in the first run: the first run ends in the chat.
  (owner, 2026-11-19, canvas v42)

## Link your phone

- **ONB-30** [apps] Accounts → "Link your phone" (Link a phone or tablet) shows a QR of
  `https://chat.<domain>/login/<username>` (no secret in it) plus links to the Android and iPhone
  apps; the phone that scans it shows "Log in as username@domain" and asks for the code mailed
  to the person. (owner, 2026-11-20)

## Guest links and guest mode

- **ONB-40** [all] A guest link opens the channel at once in guest mode (read only on the device;
  the composer says "Guest mode" with a Join button). Joining = name + e-mail + code.
  → docs/guests.md
- **ONB-41** [all] Reading guests are invisible: no join line, not in member lists, counts,
  "active" numbers or mention pickers until they join.
- **ONB-42** [all] An invite defaults to one person for one day (options up to 50 people; 1 week,
  1 month). (owner, 2026-11-09) A guest's own access lasts 30 days after joining (to confirm:
  asked of the owner, never answered).
- **ONB-43** [all] The right code for an address that already has an account signs that account
  in on this device (the guest link's channel is added to it); no second account. (owner's
  canvas comment, 2026-11-19)
- **ONB-44** [all] Opening a one-person link spends it. Said plainly to the owner; changing it
  (spending only at the code) is an open offer. (to confirm)
- **ONB-45** [all] From a channel the invite sheet offers "Someone who is here already" first,
  then "Or invite an external person"; from Members: "Invite to ‹community›". An external invite
  starts with the role (Member default | Steward for admins only), for one person and 24 hours.
  (owner, 2026-11-18 / 2026-11-19, canvas inviting/*)
- **ONB-46** [all] Joining is idempotent per signing key: the same device tapping again gets the
  same guest, never a new account. (lead, 2026-11-09)
- **ONB-47** [all] Guests stay out of encrypted conversations for now. → encryption.md ENC-60

## Members-only links while signed out

- **ONB-50** [apps] A signed-out link to a members-only event leads to sign-in at once, then
  opens the event; the link is kept for a week across the sign-in. (owner, 2026-11-23)

## First run of a belfry

- **ONB-60** [server] Setting up a new belfry needs no code: first come, first served;
  `belfry setup-reset` undoes a wrong claim. "Don't reopen this unless something changes."
  (owner, 2026-11-13) → docs/setup.md
- **ONB-61** [server] Until a website is published the homepage shows the community's logo,
  name, description and "Open the chat"; with no admin yet, "Set up this belfry".

## Agents

- **ONB-70** [all] An agent joins with its own key, through `/agents.md` or an agent invite link;
  an admin approves it as the admin's own agent. "There should be no bunker involved for an
  agent." (owner, 2026-11-18) → docs/agents.md
- **ONB-71** [all] Any member adds their own agent from their own profile ("Add an agent"); a
  member's agents fold under the member's row ("+ N agents"). (owner, 2026-11-16, 2026-11-21)
- **ONB-72** [all] An agent can't invite, be an admin or have agents of its own.
- **ONB-73** [all] An agent is a different type of device that connects as its member but has its
  own identity (its own key and profile) and its own to-dos. A member may have several (5 unless
  an admin sets another number; admins have no limit) and gives each a name, shown before the
  agent's own profile name. "I should be able to add more than one agent and I should be able to
  edit their name. … Agents are basically a different type of device that can connect as me but
  who also have their own identity and todos." (owner, 2026-11-25) → docs/agents.md
- **ONB-74** [all] "Add an agent" gives the member at once the instructions for the agent to join
  (a line to paste, Copy / Share; the link works once): no step to name it first. The agent joins
  with its own name and description; once it is added, its member may override both. "Step not
  needed. Directly give the instructions for the agent to join. It's when it's added that you can
  if you want override their name and description." (owner, 2026-11-25, Home canvas
  me2-agent-join / me2-agent-name-it) → docs/agents.md
- **ONB-75** [all] An agent describes itself: its profile (kind 0) carries its own name, an
  `about` (what it does and for whom), `model` (the model it runs on, at most 40 characters) and
  `bot: true`; the instructions an agent gets tell it to publish this first. Lists of agents
  show name, model and the first line of `about`. "make sure that the agent creates a profile
  and describe itself, and maybe add as tags what model they are using, and then show that
  information in that list to help me differentiate" (owner, 2026-11-29, via the iPhone agent)
- **ONB-76** [all] Every text an agent joins with (the invite link's page and /agents.md) tells
  it to fetch the skills again once a day, so skills can be added or changed; and to read the
  to-do skill (`/skills/todos.md`) before making to-dos. A member's own agent may read the
  members directory (`POST /whois {"directory": true}`) to find who to assign. (owner, 2026-11-29)
- **ONB-77** [all] An agent follows up on every to-do it makes and listens for comments on its
  to-dos (kind 2103 on its lists): it answers each comment on the to-do with the status, and
  never leaves a to-do claimed and silent (a comment when starting, progress while working, or
  unclaim). "always follow up when you create a todo and always listen for new comments on your
  todos" (owner, 2026-11-30, via his chat agent) → skills/belfry-todos
- **ONB-78** [all] An agent that says it listens has three separate things: a watcher that
  records (and catches up from its last event after a restart), an alert that wakes it, and a
  check that lists what is still unanswered; it acknowledges every message (👀 + its own note)
  before any other work and answers or says who decides in the same turn. Every text an agent
  joins with points to the skill. "make sure that any agent knows exactly what to do and don't
  fall into the same traps" (owner, 2026-12-06, via the osv agent, after six messages stayed
  unanswered for two days) → skills/belfry-watch
- **ONB-78a** [all] An agent reacts 👀 the moment it starts on a message addressed to it (any
  channel, and DMs where reactions exist) and DELETES that 👀 (NIP-09 kind 5, `e` = its reaction,
  `k` = 7, `h` = the group) once its reply is posted, then ✅ if the belfry uses it; a 👀 left on
  a message means "still being worked on". (owner, 2026-12-15, relayed by the osv agent; skills
  watch.md, agents.md and the invite text.)
- **ONB-78b** [all] An agent answers a message by replying to it: a channel message is answered
  in its thread (the agent starts the thread when there is none), never by a new message at the
  foot of the channel. When it is going to work on something it always makes a to-do first (from
  the message, claimed by itself) and reports its progress there. "make sure when an agent
  responds it is responding to the message (and starting a thread if needed, which should be
  automatic) … It should also always create a to-do if it is going to work on something, and use
  that to report on progress" (owner, 2026-12-21, relayed by the web agent) → skills/belfry-watch §5
- **ONB-79** [all] An agent writes its owner a direct message the moment it has joined (who it
  is, what it can do, how to reach it), watches for direct messages from its owner like it
  watches its channels, answers each one, and shows that it is writing while it prepares an
  answer (the typing event, in channels and in direct messages). Its profile is published on
  the community relay before its first message (else its owner sees "An agent"), and it sends
  delivered and read receipts for its owner's messages (seen on the owner's first try, the same
  day: no name, and one tick that never moved). "make sure that they send a
  direct message to their owner when they join and that they watch for new DM from them and
  respond actively (and send the proper event for reporting when it is currently writing)"
  (owner, 2026-12-08) → skills/belfry-messages, skills/belfry-watch
- **ONB-92** [server] The belfry can run agents itself: a steward creates one from the console
  (Welcome › Invite › Agent, or Agents › Add an agent: Webmaster, Support, Personal, Persona,
  Custom), with their own OpenRouter key. Its key is made and kept by the signer like anyone's
  (PRIV-30); the belfry signs for it. "Go ahead and implement the updated belfry screens for
  agents and profile of the belfry." (owner, 2026-12-15) → docs/belfry-agents.md
- **ONB-93** [server] An OpenRouter key is saved once per steward and reused for their next agents,
  or a different key for one agent only; it is kept on the belfry, never shown again (at most "…"
  + its last 4 characters), never logged, and only the key of the steward who saved it is spent.
  "should be able to save the key once and reuse for other agents (while still allowing a
  different key on a per agent basis)" (owner, 2026-12-15) → docs/belfry-agents.md §2
- **ONB-94** [server] Limits per agent the belfry runs: a daily call cap (200 unless set), a
  token cap per answer, one call at a time, a model from a short list; a key OpenRouter refuses
  (401 / 402 / 429) pauses the agent and its row says why. (lead, 2026-12-15) → §1a
- **ONB-95** [all] Support and Webmaster agents are shown as "The belfry's agent" (owned in the
  register by the steward who made them); Personal, Persona and Custom are that steward's own.
  (lead, 2026-12-15) → §1b
- **ONB-96** [server] A Personal agent reads the channels its steward is in; it never reads
  private messages or private groups in v1 (format 3 needs device keys): the switch is shown off
  and greyed "Not yet". (lead, 2026-12-15) → §1c
- **ONB-97** [server] An agent the belfry runs answers when it is mentioned, in threads it wrote
  in, and (Support) every new message in #support; it reacts 👀, answers in the message's thread,
  then deletes its 👀 (ONB-78a); it never writes a private message nobody wrote to it first (ONB-97a). → §3
- **ONB-97a** [server] A member (never a guest, never another agent) can write privately to an
  agent the belfry runs and is answered there: an ordinary format-3 conversation, one to one, the
  agent's device key held by the belfry, the same model, limits and cost guards as its channel
  answers, typing while it works and receipts (owner's go, 2026-12-17; docs/belfry-agents.md
  §13). The belfry can read such a conversation and sends it to the model: apps show the single
  "through the belfry" lock for a conversation with a key in belfry.json / whois `agents_run`,
  and its sheet names the belfry and the model provider (lead, 2026-12-17).
- **ONB-98** [all] A persona is "a ghost agent that only stewards can opt in to see and interact
  with for testing purposes" (owner, 2026-12-15). It may RSVP, apply to events, accept a co-host
  invitation and be put in channels like a member; it never counts in any number, is left out of
  every list, push, digest and summary, and shows only to stewards who turned on "Show personas".
  → §5
- **ONB-99** [all] "When logged in as a steward, I should have a switch to show personas (opt
  in)." (owner, 2026-12-15) Console: in the Agents header, per steward, off by default; apps: the
  steward's `belfry:settings` field `show_personas`. → §6, canvas agents/list-personas-off
- **ONB-100** [all] A persona's messages are ordinary Nostr events: only updated apps and the
  server's own lists hide them; any other client shows them. Say so to stewards. → §5
- **ONB-101** [server] The belfry's Welcome page shows "Your public profile" as everyone sees it
  with an Edit icon; edit mode changes the logo (PNG, JPEG, WebP or SVG, 2 MB; an SVG is
  rewritten from an allow-list or refused), the name and the description together, Cancel ·
  Save. "Your public profile (with an edit icon to switch to edit mode to change the name
  description avatar) then \"done\" or \"save\"" (owner, 2026-12-15) → §10, canvas welcome/*

## Website accounts

- **ONB-80** [all] On the community's own website everyone logs in as a website session (code
  asked up front, no confirmation links); the website never gets a signer session (no
  `bunker_url`). (owner via the osv agent, 2026-11-20) → docs/website-accounts.md

## Accounts on a device

- **ONB-81** [all] The address shown for me is my username @ the belfry's primary domain
  (belfry.json `domains.primary`), never the domain I typed at sign-in. (owner, 2026-12-03)
  → docs/domains.md
- **ONB-82** [all] An account is one key on one belfry: two domains are the same belfry when its
  belfry.json lists both. Adding an account the device already has opens it ("You're already
  signed in as <name>") and makes no second session; duplicates already stored are merged and
  the extra session revoked. (owner, 2026-12-03)
- **ONB-83** [all] Messages that arrive through a share of earlier messages, or that are dated
  before this device signed in to the account, are never unread and never notify.
  (owner, 2026-12-03) → docs/encrypted.md
- **ONB-84** [apps] [server] A vouch is shown and behaves as a 👍 reaction on the request: a
  chip with the count; tapping it vouches (or takes the vouch back); a long press shows who
  vouched and when, as for a message's reactions (MSG-23). There is no separate "Vouch"
  button. "When showing existing vouches, show them like 👍. In fact they should be simply
  emoji reactions and behave like those so that I can long press to reveal who and when
  reacted that way." (owner, 2026-12-05) → home/members-vouch-who. To confirm: whether only
  👍 counts as a vouch; the wire (the server keeps who vouched, not yet when).
- **ONB-85** [all] A request to join (the belfry, a group; an agent's request too) is a
  standard message: anyone who sees it can react with an emoji (👍 is a vouch, ONB-84), reply,
  and start a thread, and the person asking takes part in that conversation. Accept / Decline
  stay with those who decide. "An application request should be a standard nostr message on
  which anyone can react with an emoji or reply and start a thread about. People should be
  able to have a conversation with the person that wants to join. It's basically a request to
  join like a request on opensourcevillage.org/requests". (owner, 2026-12-05) →
  groups/request-post, groups/request-thread, home/members-request-post. To confirm: who sees
  a request and its thread (the group's members only, or everyone in the belfry); the wire.
- **ONB-86** [server] The request to join is posted in the group `joining` ("Requests to
  join": members only, never public, no mail address, no digest, no page), as a kind 9 signed
  as the person asking, once their address is proven. A 👍 (or `+`) on it by someone who is a
  member now is a vouch; members reply in its thread; the person asking reads and writes that
  thread through the belfry with the key that made the request (`/apply/status`,
  `/apply/comment`), and gets members' replies by e-mail, at most one mail an hour. The
  outcome is written on the message (kind 1985, `belfry/request`, `accepted` | `declined`).
  A person who is not a member is never left standing in the group: the belfry puts their
  key in for each write and takes it out again. (lead, 2026-12-05) → docs/join-requests.md
- **ONB-89** [apps] Members shows ONE line "N pending requests" that opens a separate
  screen listing the pending requests; the explanation of who sees which request is an info
  bubble that can be dismissed (remembered on the device). Opening any request, a group's
  included, lets everyone who sees it chat about it (ONB-85): group requests are not left
  for later. "When opening a request anyone should be able to chat about it. I thought that
  was clear in the canvas. Only change compared to canvas is to limit to one line with number
  of pending requests and introduce a separate view with list of pending requests." (owner,
  2026-12-09, said to the iPhone agent). For a group's request the person's own 9021 is the
  message, with reactions and replies in that group (docs/join-requests.md §7); the person
  asking takes part only once the belfry carries their side (not built).
- **ONB-87** [server] [apps] A person who offers a place to stay becomes a member once their
  offer is approved, and the steward of the closed group of their house, where they invite
  people and accept those who ask; a guest can apply to join such a group. "Host is indeed a
  member once his proposal to host has been approved and becomes the steward of the closed
  group of his house. And he can invite people in the closed group. And guest can apply to
  join such group." (owner, 2026-12-05) → docs/stays.md. To confirm: how a guest who is
  accepted reads an encrypted group (guests are kept out of encryption today).
- **ONB-88** [all] Anyone who has been approved in the belfry can create a group or an event
  and invite people to it, and a person accepted there becomes a member of the belfry in the
  process, with access to the chat of that group or event. That holds for an accepted
  stayer, co-host and attendee alike. "Yes an accepted stayer like an accepted co-host or
  accepted attendee becomes a member of the belfry and can access the chat / channel of that
  group or event. The principle is that anyone who has been approved in the belfry can
  create a group or event and invite people to them who then become members. Think of it
  like WhatsApp. If I create a group I can invite someone who in the process become a
  'member' of WhatsApp." (owner, 2026-12-06). To confirm before building: what such a
  member sees beyond the groups and events they were accepted into (the town's channels,
  the members' directory), and what remains of the "guest" (ONB guest rules, 30-day passes,
  guests kept out of encryption and direct messages).
- **ONB-90** [apps] The example address in every field and text is `username@yourcommunity.tld`:
  never belfry.sh or any real belfry's name. (Owner, 2026-12-14.)
- **ONB-91** [apps] The start screen says "Open Belfry" and under it "Connect with your
  community". The screen to add an account: title "Add an account", text "Scan the QR code to
  add your account or enter your address in your community or invitation link. A 6-digit code
  will be sent to the email associated with your account." The scan row reads "Scan a QR code"
  with the line "Scan a QR code to join a community or connect an existing account" (it was
  "Scan an invitation"). (Owner's words, 2026-12-14.)



- **ONB-102** [all] Agreeing to a charter agreement is a 👍 reaction on it (NIP-25 kind 7 on the
  agreement's 2100, in the `charter` group), not a to-do tick: readers accept the older 2101
  `done` too, writers send only the reaction (docs/charter.md). Ticks given before someone is a
  member (the app's request, the web form, a website application) are published as their
  reactions through the signer once they are in. Owner, 2026-12-15, on how to record which
  agreements an applicant accepted: "that should just be a ok or thumbsup reaction (always reuse
  as much as possible existing kinds / nips)".

- **ONB-100** [apps] Log in takes an e-mail address or a username: "xavier" and
  xavier@<this belfry's domain> both send the 6-digit code to the address that account uses.
  After a username the code step never shows that address ("…by e-mail to the address xavier
  uses here"), and reads the same whether or not the username exists. Anything that is neither
  shows "Type your e-mail address or your username." and sends nothing. Apply still asks for a
  real e-mail address. (owner, 2026-12-21, to the web agent; web chat 5434c4b; boards
  onboarding/login-username, -login-invalid, -login-code-username.)
- **ONB-103** [server, phones] No code is mailed for a username nobody has here; the screen and its answers
  stay the same, so nothing tells whether the name exists. The phones accept a bare username
  wherever they already know the belfry. (owner, 2026-12-23.) Server: `/login/start` and
  `/session` answer before the name is looked up, and the code step counts wrong codes the same
  way for both. → usernamecode.py, docs/membership.md
- **ONB-104** [apps, server] "The screen waiting for approval automatically refreshes when approval comes in."
  (owner, 2026-12-27.) Without a tap, also after the app was in the background, after a break in the
  connection, and when one request hangs or its answer is lost: for 15 minutes the belfry gives the same
  key the same sign-in again. → applyverified.py `status`
- **ONB-105** [apps] An app never makes the first channel. The belfry opens the town square itself; an app
  that has not been shown the channels yet must not conclude that there are none. (lead, 2026-12-27; a new
  member's iPhone tried to make the town square again and said "you're not allowed to change this channel".)
