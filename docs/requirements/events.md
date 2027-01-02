# Events, tickets, check-in

Prefix `EV`. Contracts: docs/checkin.md (roles, tickets, prices, check-in, invitations, the
website's event page), docs/sales.md §10 (tickets through the checkout), docs/requests.md
(activity), events.py docstring, work/events-design/PROTOCOL.md. Canvas: events.

## What an event is

- **EV-1** [all] Belfry is its own event tool (a Luma alternative): an event is a NIP-52 event
  with its own chat (a group), photos and people; there is no separate events app.
  (owner, 2026-11-10)
- **EV-2** [all] Every event has a short address: its slug when one is set, else its 6-character
  id. Links and pages use the slug; ids never show as text. → ui-rules.md UI-33
- **EV-3** [all] An event screen has the header at three levels (opens at half): Chat · Photos ·
  People. (owner, 2026-11-15)
- **EV-4** [apps] Calendar lists upcoming events; "Invited" lists any event with an invitation for
  me until I answer.
- **EV-5** [all] Past means now ≥ the end; an event without an end lasts one hour; an all-day
  event ends at the start of the day after its last day, in the event's time zone.
  (lead, 2026-11-20, after a member's report)
- **EV-6** [all] Events, meetings, proposals and tickets can't be made inside a private group in
  this version ("Not available in private groups yet").

## Creating and editing an event (Event form canvas, draft)

- **EV-60** [apps] Three distinct links on an event, named the same everywhere (form, event screen,
  mails): "Join online" (the call link), "Event website" (the event's own outside site), and the
  page on the community's website (`<domain>/events/<slug>`). "we need to make it clearer the
  difference between the online url … versus the official website of the event, versus the custom
  url on the public website" (owner, 2026-11-24). → Event form canvas Vo1xJ8QzZQ4PPqWbD2UmkF
  → Server: the Event website is the tag `["website", "<https url>"]`, `website` in
  `GET /api/v1/events/<link>`, "Event website" on the public page and in the mails; the Join
  online link stays the `r` tag (built 2026-11-24, docs/checkin.md "An event's links, and what
  people going are told")
- **EV-61** [apps, server] The form asks the Event website first; pasting it fills in the rest
  (cover, title, dates, place, description) from that page, fetched and cached by a belfry service,
  with "Fetching event details…" while it works; the person checks and changes anything. The Join
  online link is never taken from a site. "ask for event website at the top and automatically fetch
  details with a new service on the belfry to fetch and cache event details based on their URL by
  scraping them. It should show a loading indicator" (owner, Event form v6, 2026-11-24; boards approved v16)
- **EV-63** [apps] Saving changes to an event: the switch "Tell the N people going" (a line in the
  event's chat + an e-mail) starts ON when the date, time, place or Join online link changed, OFF
  for any other change (title, description, cover, Event website, tickets, co-hosts); the host can
  always flip it. "turn off by default unless there is a change of date time or location or online
  url" (owner, Event form canvas evform-edit-confirm, 2026-11-24)
- **EV-64** [apps, server] The Join online link is for people going only; the app shows it from 1
  hour before the start, and the server e-mails it to them 1 hour before (lead's ruling on the
  canvas's open point, 2026-11-24, to confirm with the owner).
- **EV-62** [apps] The description comes after the links that follow from Where (owner, Event form
  v6, 2026-11-24).
- **EV-65** [apps, server] Saving an edit asks first, listing what changed, with a switch "Tell the
  N people going" (a line in the event's chat and an e-mail); the switch starts on only when the
  date, the time, the place or the Join online link changed. The e-mail lists only what changed
  ("Starts 11:00 (was 10:00)", "Join online: a new link"). People going get the Join online link by
  e-mail 1 hour before. (owner, Event form canvas evform-edit-confirm / evmail-change /
  evmail-rsvp, 2026-11-24, approved) → Server: `["notify", "1"]` and `["changed", field]` on the
  version, the change mail and the 1-hour link mail (built 2026-11-24, docs/checkin.md "An event's
  links, and what people going are told"); the chat line is the apps'.

## Hosts and invitations

- **EV-10** [all] "Host" = the event's or meeting's maker only; co-hosts by role read "Co-host";
  belfry admins are never shown as hosts because they are admins. (owner, 2026-11-22)
- **EV-11** [all] Co-hosts are invited and answer the invitation; a host may remove someone
  before the start. A meeting's ✕ (remove) is only for its maker or an admin.
- **EV-12** [all] People invited to an event are told once (push following their Mentions switch,
  and one mail); the chat shows one system line for the invitation. → docs/checkin.md
  "Inviting people to an event"
- **EV-13** [apps] After an RSVP only the answer shows on the card; tap for details. RSVP never
  counts twice.
- **EV-14** [all] "Only the person who created the event and the person invited as co-hosts
  should be admins of the event and seen as co-hosts. Any co-host can remove any co-host."
  (owner, 2026-11-26) The belfry's admins (the relay's 39001) don't edit, invite, check in or
  change roles on an event they neither made nor were invited to; the creator can't be removed.
  Server built 2026-11-26 (docs/checkin.md §1 "An event's hosts"); web first, iPhone and Android
  later (IOS-30, AND-30).

## Tickets and prices

- **EV-15** [all] "Agents should by default not show as a host." (owner, 2026-12-15, relayed by
  the votc agent; confirmed to the lead the same day) An event an agent made shows its co-hosts
  as "Hosted by", or the agent's owner when it has none; never the agent. The agent keeps its
  creator's powers. Server: events.shown_hosts / `hosted_by`; apps showing the creator follow.
- **EV-16** [server] "Agents of admins should also be able to give an event or group a plain
  address." (owner, 2026-12-15, relayed by the votc agent) A belfry admin's own agent picks an
  address without the random end, like its owner; it loses that with its owner's admin role.
- **EV-17** [all] "Don't allow visitors to read, I like what you have before, where they need to
  be accepted to join the conversation." (owner, 2026-12-15, on the canvas board
  events/public-page-visibility) On an event's public page (visibility public or link) a visitor
  sees none of the event's conversation, not even a teaser: a closed card "The conversation opens
  for you when a host accepts your RSVP" with "RSVP to join". The server already serves the
  conversation only to people in the event's group (`GET /events/<link>/chat`, 403 `not_in`).
- **EV-20** [all] A ticket is shown as a QR ("Show my ticket"), kept on the device; the phone
  turns the brightness up. Hosts don't see "Show my ticket" for their own event.
  (owner, 2026-11-15 / 2026-11-24)
- **EV-21** [all] A priced ticket is never self-served: joining refuses it; it is bought through
  the belfry's checkout (when an admin turned "Sell event tickets through the checkout" on) or
  settled by a host admitting the person. Belfry handles no money of its own.
  (lead, 2026-11-18 / 2026-11-19) → docs/checkin.md "Ticket prices", docs/sales.md §10
- **EV-22** [all] Prices may be dated (early-bird rows; the first current one wins), with or
  without VAT included; a ticket with only past/future dated prices is "not on sale".
- **EV-23** [all] A ticket may require another ticket (a day RSVP needs the full ticket); the
  refusal says so. → docs/checkin.md "Tickets that need another ticket"
- **EV-24** [apps] The Buy button opens the checkout of the belfry's own domain only, in the
  browser.
- **EV-25** [server] Test purchases: an order is a test exactly when its e-mail is a tester's
  proven address; a test never creates an account, never takes places or codes, and its
  admission is marked. → docs/sales.md §9

## Check-in

- **EV-30** [all] Check-in is done by hosts, co-hosts and people with the Door role; it opens at
  the event's start (to confirm: the owner was asked "at the start vs 15 minutes before").
- **EV-31** [all] Scanning a ticket shows a card with a Check in button; nothing is checked in
  automatically. Undo is possible.

## Public pages

- **EV-40** [all] A public event has a public page `https://<domain>/events/<slug>` (with .ics,
  cover and link previews); a members-only event's page says so and leads to sign-in.
- **EV-41** [all] The community's own website may render the event page itself and use the
  belfry's API for the chat, photos, links and participants; a person is shown by name, picture
  and role only, never a key. (owner via osv, 2026-11-20) → docs/website-accounts.md §6b
- **EV-42** [all] An event's public activity shows a person's name only with their consent
  (`public_name`); never amounts, never test orders. → docs/requests.md §5
- **EV-43** [all] "The entire flow needs to happen on the website with the ability to chat or
  upload pictures from the website" (owner via osv, 2026-11-19): RSVP, tickets, sign-up by
  e-mail, chat and photos on the event's page. (canvas drafts events/public-page; partly built:
  to confirm what is still open.)

## Promises

- **EV-50** [server] A checkout that offers "erase my data after the event" must have the
  export-and-erase run built before that event ends (OSV 2027: before 5 Feb 2027). (lead,
  2026-11-18; to confirm whether built)

## Applying with questions (owner, 2026-12-07, relayed; not built)

- **EV-66** [all] The hosts of an event can define questions to ask of people who apply, and for
  each question who sees the answer: all attendees, or only the hosts / stewards. Answers for
  the hosts only are sent, encrypted, to a group of the event's co-hosts, created if needed.
  The whole thing is documented so that anyone can build their own interface for applicants.
  The only new screen in the Belfry apps is the list of pending requests to review, if it does
  not already exist. First use: one event's family sign-up on a community website.
- **EV-67** [all] (owner, 2026-12-07, said to the lead; not built) Answers for the hosts only
  are encrypted by the applicant's own client (the browser or app holds a key), end to end, the
  same way a message to a private group is encrypted: for a public key, never by sharing a
  secret. The belfry carries them and can never read them. The hosts' group is not deleted
  after the event. People can apply until the event ends, and perhaps up to two days after.
- **EV-67a** [all] (owner, 2026-12-15, to the lead) The private answers are encrypted for the
  group of the event's hosts. A co-host who is a guest is a co-host like any other and reads
  them. **A co-host added later reads the whole thread** (changed 2026-12-15 with the owner's
  answer 5: "an existing host can also re-encrypt for the new co-host"; any host's device does it
  when the hosts' group key changes). Before: "earlier answers only when a host shares them".
  → docs/event-applications.md §6
- **EV-67b** [all] (owner, 2026-12-15, to the lead) An application can be updated by its author:
  new versions are accepted until the event ends. After applying, the person gets one e-mail
  with the weeks/tickets and the PUBLIC answers only (the belfry never reads the private ones),
  saying the private answers are stored encrypted, with a way to sign in and change them. The
  applicant's own client keeps the private answers readable for the applicant (a copy encrypted
  for them), so editing never needs the belfry to read them.
- **EV-67c** [all] (owner, 2026-12-15, to the lead) A skill teaches agents to build such an
  application process on a belfry and to handle personal data (what goes where, what never to
  put in a prompt, a log, a join request or a clear e-mail).
- **EV-68** [server] (owner, 2026-12-07, said to the lead) An offer in kind asks for 25, 50, 75
  or 100 % off (one step per volunteer shift: 1 shift 25 %, 4 shifts a free pass). This
  replaces 20, 40, 60, 100 (2026-12-05); offers made at an older step are approved at it.
  (docs/sales.md §12)
- **EV-69** [server] (owner, 2026-12-07, said to the lead) The reward for offering a place to
  stay is measured in person-nights (two people for one night count like one person for two
  nights). The steps and what each gives are not decided yet.
- **EV-70** [all] A new person who applies to an event confirms a 6-digit code sent to their
  address right after sending the application; nothing is kept before the code is right; the
  account they get is saved (it has their proven address). (Owner, 2026-12-09.) (server:
  docs/checkin.md "Applying to an event"; the web chat's screens to follow, the phone apps
  only apply signed in.)
- **EV-71** [server] A buyer can pay, in one order, for their own ticket and for extra passes
  to give away (a given ticket, or "any day" among the event's day tickets). Each extra pass
  becomes a single-use invitation link once the order is paid; whoever uses it gives a name
  and an address and gets the pass with nothing to pay. Extra passes take a place only when
  used; an unused one is a donation, never refunded. Whoever uses a link sees only the buyer's
  first name. A buyer may also buy only passes to give away, with no ticket of their own
  (they have one already, or their approved request covers it): nothing is admitted or held
  for them, never with a discount. (docs/sales.md §16)
- **EV-72** [server] The website can thank the people who bought passes to give away for an
  event: a public list with how many passes each bought (two weeks / day) and how many were
  used, and totals. A buyer is named only with their consent (`public_name`), else counted
  anonymously; never an address, an amount or an order. Test, unpaid and refunded orders never
  count. (docs/sales.md §17)
- **EV-73** [all] Discount codes for an event's tickets. A host of the event (its creator or a
  co-host, EV-14) makes them; never a belfry admin who is not a host, never through the console.
  A code takes a percentage OR a fixed amount off each ticket (never below zero), for all of the
  event's tickets or chosen ones, with any of: a limit on the number of tickets, a limit on the
  total value given, an expiry date and time; the first limit reached closes it. The code is
  chosen by the host or made at random, unique on the belfry, case does not matter. One person
  may use it any number of times within the limits. It never combines with another reduction
  (an approved offer, a grant, a given-away pass): an order carries one reduction or none. Event
  tickets only, never the belfry's own products. The hosts see each code's use: who used it,
  tickets, value given, what is left; they pause or delete it. A use is held while its order
  waits for payment and released if the order is cancelled or never paid. Owner, 2026-12-16:
  "codes can't be combined, belfry admins can't issue them, they have to be issued by one
  co-host. … any amount of times within limits … event tickets only … hosts". Contract:
  docs/sales.md §18 (not built).
- **EV-74** [all] An event's questions are answered at checkout too (the website's and the
  apps'), and the answers go into a private conversation between the buyer and the event's hosts
  (end-to-end encrypted, docs/event-applications.md), which the buyer sees with their other
  direct messages. Owner, 2026-12-16 (for CHAOSScon's dietary question): "both, at checkout one
  should be able to answer those questions and those questions should be sent as part of a
  conversation between that user and the hosts, so the user should be able to see that as part
  of their direct messages."
  Built on the server 2026-12-17: any ticket whose holder is asked something (the event's
  questions, or the ticket's own `prompt`), free and joined tickets included; the same thread as
  an application's, one per person and event; the checkout names the thread, the answers never
  pass through the belfry. → docs/event-applications.md §4b, docs/sales.md §20
- **EV-109** [server] The QR code of a pass (a 2-week or 3-day pass) also checks its holder in at
  the door of a day it opens, when that day is theirs (the free day ticket that `requires` the
  pass). So one card in a wallet is enough; the day's own code keeps working. On a day they did
  not pick, the pass's code asks first (EV-118). (lead, 2026-12-24, from the osv agent's question
  about which code counts.) → docs/checkin.md §3
- **EV-118** [all] Checking someone in takes a ticket of the parent event (the owner, 2026-12-24):
  "Keep it generic … when checking in somebody, it should accept a ticket from a parent event (in
  that case, it should show clearly what ticket it is and confirm to sign up that person and check
  them in for this event)." The scanner says who it is and which ticket they showed, and asks; one
  yes signs them up and checks them in. Any ticket of the event this one is part of counts, and of
  an event a ticket of this one requires; one level up only. Whoever may check people in here may
  say yes, also when the event is full (the scanner says so). A pass that opens N tickets has one
  less, and none left is a refusal that names the days. Someone signed up already goes straight in.
  → docs/checkin.md §3 "A ticket of the parent event"
- **EV-119** [all] A host can download the attendees as a CSV file: "Add the option to download a csv
  of all attendees with their email and answers" (the owner, 2026-12-25). Hosts = the creator and the
  co-hosts (EV-14), not the stewards at the door. The file is made on the host's device; the belfry
  gives the addresses only when that file is asked for (docs/checkin.md §3), and the app doesn't keep
  them.
- **EV-110** [all] The start and end dates of a ticket's price and of a discount code are always
  inclusive (the owner, 2026-12-24): "until 31 December" is valid for all of 31 December. On the
  wire `until` stays exclusive, so it is written as the midnight after that day, by date and in the
  event's own time zone (the device's only when the event has none), and shown as the day of
  `until` minus one second. A form with dated prices says which days have no price at all.
- **EV-75** [all] Discount codes (EV-73), the lead's choices the owner approved with the boards
  (2026-12-16): the code field sits in a "Your order" step between Buy and payment; no code on a
  ticket the hosts must approve; a paused code tells the buyer "This code is paused"; when a buyer
  already has an approved reduction, that reduction applies and a code is refused ("This order
  already has a reduction.").
- **EV-76** [all] A ticket is given (the buyer admitted) only once it is paid, individuals and
  professionals alike; an invoice sent and not yet paid only holds the place (as the server
  does: ticketsales HOLDING). Owner, 2026-12-16, on the old events canvas: "remove, should
  only be when paid."
- **EV-77** [server] Invoicing is a choice in the belfry's sales settings: (1) the belfry makes a
  PDF invoice itself (setup: a Cc e-mail address, a preview), or (2) Odoo (setup: the Odoo
  connection, a preview). Owner, 2026-12-16: "Show instead different options for invoicing:
  Generate a PDF invoice (setup -> cc email address, preview) / Use Odoo (setup -> odoo
  connection settings, preview)". Built 2026-12-17, server and console (docs/sales.md §19,
  SRV-115…119): Plugins → Invoicing, per environment, with the seller's details, the copy
  address and a preview of the PDF invoice; the Odoo choice links to the Odoo connection (no
  preview of an Odoo invoice). With neither chosen and no Odoo, the buyer gets a receipt as
  before (docs/sales.md §11). The page follows the console's existing pages: no board yet.

## Applications (owner, 2026-12-15, said to the lead)

- **EV-78** [all] "applications should just be sent to co-hosts, nothing to the chat of the
  event which should be only for approved people who have paid." Applying records the
  application at the belfry and tells the event's hosts (creator + co-hosts by role, EV-14)
  only; nothing is posted in the event's group (no 9021, no 9000). A pending applicant sees
  what anyone outside sees, plus their own application. → docs/event-applications.md
- **EV-79** [all] "Add also a link 'My application' to check the status of the application
  which is in itself a thread that can have comments and reactions." Each application is a
  thread between the applicant and the hosts: comments and emoji reactions, from the website
  and the apps; the applicant is mailed when a host writes, the hosts when the applicant
  writes. Not end-to-end encrypted: the belfry can read it, as the public requests.
- **EV-80** [all] Getting in: a free ticket: approval lets the person into the event's chat. A
  priced ticket the checkout sells: approval only lets them pay; they are let in when paid. A
  priced ticket the checkout does not sell: the host settles it and the approval lets them in
  (EV-21). A priced ticket that takes no application: in on payment, as before.
- **EV-81** [server] Applications sent before 2026-12-15 (join requests in the event's group)
  stay as they are and are answered as before.
- **EV-82** [apps] The apps apply through `POST /events/<d>/apply` (members too, never their
  own 9021 in the group) and show the hosts the applications from
  `GET /events/<link>/applications`, deciding with `/decide`.
- **EV-83** [server] Deciding an application needs a host's own key (an app); a host's website
  session may read, comment and react, never decide.

- **EV-84** [all] An application is a private conversation between the applicant and the
  event's hosts (creator + co-hosts): its own private group, end-to-end encrypted like any
  private group (the answers, the comments, the reactions); the belfry can't read it. Owner,
  2026-12-15: "application is basically a private thread with the co-hosts (so a dedicated
  group) so it should be encrypted, same for responses." Replaces the readable thread of EV-79.
- **EV-85** [web] Hosts approve and decline from the community's website too (status, the list,
  Approve / Decline); the encrypted conversation opens in the web chat. Owner, 2026-12-15:
  "approving or declining should be able to do from the website as well." Replaces EV-83.
- **EV-86** [all] Co-hosts ask the participants questions, part of applying like the
  agreements: a short answer, a long answer, or a list of options (one or several answers),
  each with a "required" switch. A question added later, or to someone already approved, is
  asked in their private conversation; hosts see who hasn't answered. Answers live only in the
  encrypted conversation. Owner, 2026-12-15: "Add the option for co-hosts to ask a question to
  the participants which should be part of the application process (like agreements), People
  who have not responded (or questions that come after one has been approved). A question is
  either a simple input, a textarea, or a list of options (with one or multiple answers
  possible) and a toggle for required. Those questions should be part of the private
  conversation between the participant / applicant and the co-hosts."
- **EV-87** [all] Questions may ask private details (phone, diet, allergies, arrival…): the
  answers are end-to-end encrypted. The conversations are NOT deleted automatically after the
  event (owner, 2026-12-15, answering "may the questions ask private details?" yes, and "delete
  each conversation 30 days after the event?" no).
- **EV-88** [all] The applicant can withdraw their application (found missing by the iPhone
  build; part of the owner's brief of 2026-12-15). Declined and withdrawn people stay in the
  conversation with the hosts and keep writing (owner, 2026-12-15: yes); they may apply again. → docs/event-applications.md §4, §9
- **EV-89** [all] The community's website is an app of its own: a website session's browser key
  is a device of the account (on its device list), and the website encrypts and decrypts the
  conversation with the hosts itself, with the web chat's encryption code as a library, like
  any app (website trust accepted by the owner, 2026-12-15; no trust levels between apps). Owner,
  2026-12-15: "the website is an app on its own and should be able to directly encrypt for the
  private group of co-hosts." Replaces "the conversation opens in the web chat" of EV-85.
  → docs/event-applications.md §7, §10
- **EV-90** [all] The hosts' questions are asked of every participant, whatever their ticket:
  applicants and holders of open, bought or gifted tickets alike; a holder without an
  application gets a conversation group with the hosts too. Owner, 2026-12-15: "Questions are for
  all participants regardless of their ticket (for now…)". → docs/event-applications.md §3, §11
- **EV-91** [all] Questions are per event for now, and the format already allows them per ticket:
  a question may carry the list of tickets it is for (none = all); apps ignore it for now. Owner,
  2026-12-15: "per event for now, but make sure the format allows for both."
  → docs/event-applications.md §11
- **EV-92** [server, website] A host of an event (its creator or a co-host, EV-14) edits its
  title, its description and its questions from the community's website, signed in there: the
  belfry publishes what the chat would, signed as that host. The website never gets more than a
  host has: a belfry admin who is no host is refused, as is anyone who holds their own key
  (they edit in the chat), and a website preview never reaches it. Owner, 2026-12-18: "Go for
  hosts editing on the website". → docs/website-accounts.md §6d

- **EV-93** [apps] A meeting's video link can be replaced (owner, 2026-12-18): "When creating a
  meeting, when adding a video link, it should allow me to customize the url so that I can replace
  the default jitsi with a zoom or Google meet link." Adding a video link proposes the belfry's
  default (Jitsi) in an editable field; any https link is accepted and stored in the same place as
  today (no new tag); editable later by whoever may edit the meeting. Web first; iPhone IOS-32,
  Android AND-33.

- **EV-94** [apps] An application's group, as people see it (owner, 2026-12-18): named
  "<Name>'s application to <event>"; its picture is the applicant's avatar with an application
  badge; it carries the tags #applications and #<event slug>. Groups shows filter chips, not
  tabs: All, My groups, then the tags in use (no "Active"). Opening the group, from anywhere,
  shows the application first, as a note with a preview box that opens the answers. Name, picture
  and tags are worked out on the device from the application's record: never written into the
  group's metadata, which every member of the belfry can read (encrypted.md §22). A hosts' group
  reads "Hosts of <event>" by the same rule (lead's addition, to confirm).

- **EV-95** [apps] A parent event (owner, 2026-12-18): "Add the ability to set an event as a
  parent event and when creating a ticket, give the option to make it conditional to have a ticket
  to parent event (if one has been set)." A host sets, on an event, the event it is part of. Wire:
  the child's `["a", "<kind>:<pubkey>:<d>", "", "parent"]` tag (one at most; a plain `a` tag to a
  calendar event, as OSV's day events carry, reads as the parent too); the ticket's condition is
  the existing `["requires", "<parent a>"]` tag (docs/checkin.md "Tickets that need another
  ticket"), enforced by the belfry already. One level only: a parent has no parent. Web first.
- **EV-96** [apps] An application's group (and a hosts' group) explains itself where the empty
  state used to be: "<Name> applied to <event>. View application · View event. This group is for
  the co-hosts of this event to talk privately with the applicant." (hosts' group: "…for the
  co-hosts of <event>."). No "Invite people" button there (inviting stays in Members), no
  "Group in Townsquare" row in its pull-down. The member count in the header is the group's own
  people (the applicant and the hosts), the same number Members shows. (owner, 2026-12-21, on
  iOS; Android: opening such a group goes straight to its chat with the same context, and a tap
  on the top bar opens the pull-down menu as on iOS.)
- **EV-97** [apps] An application's group and a hosts' group belong to their event, never to the
  Townsquare: lists show "in <event>" and the way up leads to the event. The event comes from the
  application's record (EV-94). A group whose parent isn't known shows no parent; `general` is
  never assumed. (owner, 2026-12-21: "They should be in the event they refer to.")
- **EV-98** [apps] A new meeting asks one thing about video: a switch "Video call". When it is on,
  the link shows below it, already filled in and editable. Never a line saying that a video link was
  added. (owner, 2026-12-22.)
- **EV-99** [all] A pass can open a number of tickets of other events: a 3-day pass opens any
  three of a village's twelve days. The number is on the days' tickets (`["requires", "<event>",
  "<ticket>", "<n>"]`); the belfry counts and refuses one more, a cancelled day comes back, a day
  that is over stays used, and a host can always let someone in by hand. (owner, 2026-12-24, on
  the 3-day pass: "Yes go ahead.") → docs/checkin.md "A pass that opens N tickets"
- **EV-100** [server, website] A person gives a free ticket back themselves until the event starts
  and unless they are checked in; the place is free again and a pass that opened it has that day
  back, so a day can be changed for another. (lead, 2026-12-24, part of EV-99.)
  → docs/checkin.md "Giving a free ticket back"
- **EV-111** [all] The holder of an event ticket can add it to Apple Wallet or Google Wallet.
  (owner, 2026-12-24: "add the ability to add the ticket for an event to Apple Wallet or Google
  Wallet, so that it's easy for the user to show their QR code for easy check-in. And sync with the
  OSV agent to also add the option to add to your wallet on the website of the open source
  village.") → docs/wallet.md
- **EV-112** [server] The QR code in the wallet is the one the apps show: every scanner and the
  check-in work unchanged. (lead, 2026-12-24.)
- **EV-113** [apps, website] The buttons show only where the ticket's `wallet` has the link: Apple's on
  an iPhone, Google's on Android, both on a computer. A belfry that can't make them shows
  nothing. The official badges or plain words, never an imitation. (lead, 2026-12-24.)
- **EV-114** [server] The card says the community, the event, when (in the event's time zone, a whole
  day without a time), where, the type of ticket and its holder; its back who hosts it and the
  event's page. Never a ticket number nor the code in words. (lead, 2026-12-24, approved boards.)
- **EV-115** [server] A person's card for an event is one card: adding it again replaces it, also
  after the ticket changed type, and the old one still opens the door. Every day's ticket is a card
  of its own, stacked with its pass; the pass's back says that its code works on every day they
  picked (EV-109). (lead, 2026-12-24.)
- **EV-116** [server] The ticket stays with the belfry and the person as far as each wallet allows:
  the shared gateway signs Apple's card without seeing it; Google keeps what is on its card, and a
  page with Google's button says so. The ticket's code is in no log. (lead, 2026-12-24.)
- **EV-117** [server] The gateway signs wallet tickets only for the belfry of the domain they name,
  and nothing but tickets. (lead, 2026-12-24.)
- **EV-101** [server, website] A ticket is upgraded by paying only the difference: from a day pass
  to a 3-day pass or to the 2-week pass, and from the 3-day pass to the 2-week pass. What was
  really paid comes off, before VAT; all the day passes together; nothing is paid back. The days
  the person had stay theirs. A normal invoice for the difference says what it is; refunds around
  an upgrade are flagged for the admins. (owner, 2026-12-24: "Yes go ahead. Also offer the option
  to upgrade and pay only the difference (from a day pass to a 3 day pass or to a 2 week pass, or
  from a 3-day pass to a 2-week pass).") → docs/sales.md §22
- **EV-120** [web first] The chat's order screen lets a person buy tickets for others too: "Yes, just add
  quantity." (owner, 2026-12-26, review page.) One quantity, − 1 +, beside the ticket: the first is the
  buyer's own, each further one becomes a link to give away, shown after paying (EV-71). Someone who has
  this ticket already buys only links. The event's own discount codes go with it
  (docs/sales.md §18.6); the discount of someone's own approved request doesn't, and the screen says so
  before paying.
- **EV-121** [apps] Calendar starts with a row of days that moves sideways, back to earlier days
  too. The first day on show decides what the list below starts with; events after the last day on
  show are still listed. An event that is still running stands under the first day on show. An
  invitation without an answer is a ring on its day. Live in the web app for several communities;
  not in the communities' own chats, iPhone or Android. (owner, 2026-12-30, through
  belfry-webapp: "a first row of upcoming days swipable horizontally (also left to go back to
  previous days). Date range should filter events being shown below (just ignore end of date range
  as we want to be able to see events happening later than visible date range)")
  A tap on a day selects it: the row stays where it is and the list begins at that day, whose heading
  is there also without an event, with "No event" and, for a day that is not over, a link to create
  one on that day. Moving the row lets go of the day. (owner, 2026-12-30, through belfry-webapp:
  "Tapping on a day in the calendar view should select it and show the date subtitle even if there is
  no event")
- **EV-126** [apps] Calendar's row of days moves only sideways, and Calendar has no pull to refresh. The
  list's headings are dates, never "This week", "Next week" or "Later". A picked day always shows its own
  heading, with a link to add an event. Calendar opens on all communities together. (owner, 2027-01-01, to
  the iPhone agent: "Calendar should only move and be swipable horizontally. Remove the pull down to refresh there. Also when
  selecting any date I expect to see that date instead of 'later' (and remove that btw) with a link to add
  an event. By default it should be 'All communities' combined.")
- **EV-127** [iPhone] An event is one page, without a drawer pulled from the top: scrolling down turns its
  header into a compact one. Who hosts is one line, me included ("Hosted by you and Lina"); no second line
  saying I am a co-host. (owner, 2027-01-01, to the iPhone agent: "Event view is also weird. Remove this
  concept of drawer from the top. Just as people scroll down it should transition to a compact version of
  the event info. Don't use two lines for the co-hosts and adding I'm a co-host. Use the new input method
  there as well.") The new input is the round plus (UI-136), over all four parts, the chat
  included.
- **EV-128** [apps] Adding an event offers two clearly separate ways: paste the address of an event that
  exists, "or", create a new one. No date or time is shown at that step. (owner, 2027-01-01: "When adding an
  event it should be more clear that you can either paste the url of an existing event -or- create a new event
  (don't show the date time)")
- **EV-130** [apps] A new meeting's "Where" is a fixed label with two chips, "In person" and "Online"; one or both
  can be on. In person asks for the place, filled in with the last one used in that community (kept on the
  device: lead). Online asks for the video link, filled in with a new Jitsi room, always editable; the last link is
  never remembered. (owner, 2027-01-02: "the Where label should also be fixed with chips "in person" "online" so
  both can be selected. When in person is selected ask for the place (remember the last one used per community),
  when online is selected ask for video link (Jitsy by default but always editable, don't remember last one).")
- **EV-129** [apps] The event's screen is being redesigned on a canvas (owner, 2027-01-01): "we need a better
  way to show the long form description with all details and an automatic compacting to a short version below
  which we can show the list of tabs (those tabs labels can only take one line …). Do a canvas on that event
  screen and interactions. The top bar header should only be used for the menu related to that screen."
  Nothing of it is built before the owner has seen the boards, except that a tab's label takes one line.
- **EV-122** [apps] In the app for all communities an event is added from the round plus: first the
  address of its web page, then a preview with Edit details, or Create a new event. When nothing can be
  read, the details are filled in by hand. The word is Add, not Create. Live on app.openbelfry.org
  since 2026-12-31; not in the communities' own chats, iPhone or Android. (owner, 2026-12-30, through
  belfry-webapp: "First only ask the question about the website url with a next button. Because if there
  is one, then it goes quick (show a preview to confirm or edit details)."; 2026-12-31, through
  belfry-webapp: "Go ahead and implement that. Ignore and delete the new canvas for adding events, the
  canvas with input types is much better including for adding events.")
- **EV-123** [apps for several communities] An event exists ONCE, also when several communities are in it, so
  that its details are changed once: "the event should be there once but published on multiple relays. So that
  we can update the event details once. But indeed there should be a way to have a global chat for the event
  and one per relay/community. … I could see a public event organized by community 1 where different
  communities are invited. All the data of that event should be in community 1 relay, but the data from
  community 2 members should also be in the relay of community 2." (owner, 2026-12-31.) This replaces one event
  per community and the list with several ticks (2026-12-30). The design is being worked out with the owner;
  until it is built an event goes to one community.
  How its communities are chosen: "The community should be defined like for creating a group. An event is after
  all a group with a date time location. So it is when you select attendees/invitees that you get to filter
  them by community and that the event gets assigned one or multiple communities (like for a new group). Don't
  ask for the channel from that view. If it's an open event/meeting it should just be in the townhall of the
  different communities attached to the event." (owner, 2026-12-31, through belfry-webapp.)
- **EV-124** [apps] Changing an event's questions never overwrites another host's (found by Friedger,
  chat PR 5; web live 2026-12-31; the phones when they get the editor). The questions are one form
  (kind 30168) that is replaced whole, so an app reads it from the relay, signed in, before the
  editor opens and again right before saving. If a read is incomplete, or the form is no longer
  the one the editor opened with, nothing is saved: the app says why and offers a way forward
  (try again, or close and open it again).
- **EV-125** [apps] An open event or meeting also appears as a card in the town square of its community
  (owner, 2026-12-31: "If it's an open event/meeting it should just be in the townhall", then "yes" to the
  card). It is the event card channels already have. A closed or private one, and one made in a private
  group, is never posted there. One card per event: changing the event doesn't post another.
  app.openbelfry.org first (UI-132).
