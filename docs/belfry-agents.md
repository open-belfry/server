# Agents the belfry runs, personas, and the Welcome page

Built from the canvas "Belfry · Welcome and Agents" (claude.ai artifact
`754c02eb-8b1a-4dcd-9dc5-bae56112cbdb`; boards `welcome/*`, `invite/*`, `agent/*`, `agents/*`).
The owner, 2026-12-15: "Go ahead and implement the updated belfry screens for agents and profile
of the belfry. When logged in as a steward, I should have a switch to show personas (opt in)."
Persona, his words on agent/pick the same day: "a ghost agent that only stewards can opt in to see
and interact with for testing purposes". The OpenRouter key, on agent/settings-personal: "should
be able to save the key once and reuse for other agents (while still allowing a different key on
a per agent basis)".

Requirements: ONB-92 … ONB-101 (`docs/requirements/onboarding.md`, Agents), PRIV-47, MSG-110.
Code: `belfryagents.py` (the agents and their settings), `agentrunner.py` (the runner),
`agentdms.py` (its private conversations, §13), `agentprofile.py` (its profile in the apps,
§14), `openrouter.py` (the only place that talks to
OpenRouter), `personas.py` (who is a persona, and
the hiding), `agentspages.py` (the console pages), `welcomepage.py`, `svgclean.py`.

Needs the belfry's own register (REGISTER=belfry) and its own signer or Keycast (the agent's key
is made by the signer). With Odoo the pages say so and nothing is created.

## 1. The lead's decisions on the canvas's open questions (2026-12-15)

a. **Where it runs, the limits.** The belfry runs its agents inside the onboarding service: one
   background thread (`agentrunner.running`), like the other loops. It calls OpenRouter's chat
   completions API (`https://openrouter.ai/api/v1/chat/completions`, OpenAI-compatible, tool
   calling). Per agent: a daily call cap (`AGENTS_DAILY_CALLS`, default 200), at most
   `AGENTS_MAX_TOKENS` tokens per answer (default 800), one call at a time (the runner is one
   thread). The model is chosen per agent from a short list (`AGENTS_MODELS`, space or comma
   separated OpenRouter ids) with a default (`AGENTS_MODEL`, default
   `anthropic/claude-haiku-4.5`). On HTTP 401 / 402 / 429 from OpenRouter the agent pauses itself
   and its row says why (Key refused / No credit left / Too many calls). The cap reached: paused
   for the day ("Daily limit reached"), back by itself the next day (UTC). Only the key of the
   steward who saved it is ever spent.
b. **Whose.** Support and Webmaster are "The belfry's agent" in every list; in the register they
   are owned (`agent_owner`) by the steward who created them. Personal, Persona and Custom are
   that steward's own ("<Name>'s agent"). Stewards have no agent limit (as before).
c. **Personal reads** the channels its steward is in (computed again every round). Its steward's
   own private messages and private groups stay OFF in v1 (that would make the agent a reader
   of the steward's device list, docs/encrypted.md §11). The switch on agent/settings-personal
   is drawn disabled with "Not yet". A conversation WITH the agent is another thing: §13.
d. **Members creating agents from the chat**: not in v1. Only stewards, in the console.

## 2. What an agent the belfry runs is

- **Its identity**: a contact (`res.partner`, the agent's name) with an account in the signer,
  made like anyone's (`core.preload_account`, username `agent-<contact id>`, falling back as
  usual). Its private key is made and kept by the signer and never leaves the box (PRIV-30); the
  runner signs as it through the signer (`community.member_signer`).
- **Its pass**: tier `agent`, `agent_owner` = the steward's contact, `date_end` 2099-12-31,
  `belfry_run: true`; a persona also has `persona: true`. On the relay whitelist like every
  member's agent (core.active_pubkeys), in belfry.json `agents` (agent → its owner's key).
- **Its profile**: a kind 0 signed by its key, published on the community relay and on the groups
  relay: `name`, `about` (the description), `picture` when given, `bot: true`, `model` (the
  model id, at most 40 characters, ONB-75).
- **Its channels**: put in each listening channel with a kind 9000 by the groups key
  (`["p", key, "member"]`, `["agent", "1"]`, `["invited-by", <steward key>]`). Personal follows
  its steward (`agents.mirror` does it every 10 minutes, as for every member's agent).
- **Its settings**: register param `belfry.runagent.<agent pubkey>`, JSON
  `{"type", "description", "prompt", "channels", "model", "key": "saved" | "own", "state":
  "running" | "paused", "why": "" | "key_refused" | "no_credit" | "rate_limited" | "cap",
  "created", "pass_id", "partner_id", "owner"}`. `type` is `webmaster` | `support` | `personal` |
  `persona` | `custom`. `channels` is a list of group ids, or `["*"]` for Personal ("All channels
  you are in"). Where it listens is shown with each channel's name, never its id.
- **Its OpenRouter key**: `agents-secrets.json` next to the register (mode 600, written
  atomically), `{"saved": {"<steward contact id>": key}, "agents": {"<agent pubkey>": key},
  "devices": {"<agent pubkey>": device key}}` (the last: §13). An
  agent with `"key": "saved"` uses its owner's saved key; `"own"` its own entry. Never returned by
  any API or page, never logged; a page shows "Your saved key" or "A key for this agent only"
  and at most `…` + the last 4 characters. Removing an agent deletes its own key; a steward's
  saved key stays until they save another.

## 3. The runner (`agentrunner.py`)

Every `AGENTS_POLL_SECONDS` (default 15; "0" turns the runner off), for each running agent:

1. Reads the groups relay as the groups key: kinds 9 and 1111 with `#h` = its channels, since
   the last event it saw (register param `belfry.runagent.seen.<pubkey>`; a new agent starts at
   its creation time and never answers history).
2. Keeps a message when it is for the agent:
   - it mentions the agent (`["p", agent]` or `nostr:npub…` of the agent in the text);
   - a reply (1111) in a thread the agent wrote in (its own messages, the last 200 threads, param
     `belfry.runagent.threads.<pubkey>`);
   - Support only: every new top-level message (kind 9) in `#support`.
   Never its own messages, nor any agent's (tier `agent` or a guest agent).
3. For each kept message, in order, one at a time: the daily cap; 👀 (kind 7, `["e", id]`,
   `["p", author]`, `["k", kind]`, `["h", group]`); a typing event (kind 20100 with `h` (+ `e` =
   the thread's root), `["expiration", now+6]`, docs/typing.md); the context (§4); one call to
   OpenRouter; the tools it asked for; the 👀 deleted (kind 5, `["e", reaction]`, `["k","7"]`,
   `["h", group]`, ONB-78a).
4. A failure leaves the 👀 in place (so people see it is still waiting) and the message is not
   tried again (the seen mark moves on); a key refusal pauses the agent.

Every event is signed as the agent through the signer and published on the groups relay (NIP-42
AUTH as the agent). The same round looks at the agent's private conversations (§13).

## 4. What the model gets, and its tools

- **System**: a fixed preface (it is an agent of <community>, it says so, it never claims to be a
  person, it answers briefly, it never shares keys or addresses), the type's instructions, then
  the steward's prompt.
- **Context**: the last 30 messages of the thread (a reply) or of the channel (a top-level
  message), oldest first, as `<Name>: <text>`, names from profiles (`community.names_for`), never
  keys. Then the message to answer.
- **Tools** (OpenAI-style function calling):
  - `reply(text)`: the answer, a kind 1111 in the message's thread (NIP-22 tags as the web chat
    writes them: `E`/`K`/`P` = the thread's root, `e`/`k`/`p` = the message), `h` = the group.
    Support's first answer to a top-level message is also a thread reply (one shape for all).
  - `react(emoji)`: a kind 7 on the message (one emoji, at most 8 characters).
  - Persona only: `rsvp(event, answer)` (`going` | `maybe` | `no`: `events.join` for going, the
    NIP-52 RSVP otherwise is not written by the server: `maybe` / `no` are refused with a fixed
    message to the model), `apply(event, ticket, answer)` (`events.apply`), `answer_cohost(event,
    accept)` (`cohost.answer`). `event` is the event's link or slug as people write it; each acts
    as the persona's key through the existing server functions.
  A plain text answer with no tool call is posted as `reply`. At most 4 tool calls per answer.
- **Never**: a private message nobody wrote to it first, files, changing settings, inviting.

## 5. Personas

A persona is an agent with `persona: true` on its pass. It may do what a member does, for
testing: RSVP and join events, apply, be invited as co-host and accept (cohost.py treats it as a
member; `checkin` lets it be a host), be put in channels. It can't invite, be a belfry admin or
have agents (ONB-72 stays).

**Hidden**:
- belfry.json `personas` = `[hex, …]` (only when there is one): apps leave these keys out of
  lists, counts and notifications unless the viewer is a steward who turned "Show personas" on.
- What the server leaves out (personas.py, `personas.keys` / `hide` / `shown_to`):
  - asked with `personas=1` (query) or `"personas": true` (body) by a belfry steward or admin,
    they are shown: whois `{"directory": true}` (+ `"personas": [hex]` then), GET
    /api/v1/events/<link> `hosted_by` and `going`;
  - never: mention digests (a persona's mention is never mailed), push (nobody is pushed about a
    persona's message), followers' weekly / monthly summaries, the villagers list;
  - the console's Monitor and Agents page: by the steward's console switch (§6).
  - Already without them: event participants (eventchat leaves every agent out), patrons (a
    persona never buys), the applications list (a persona never applies to the belfry).
- A persona keeps a visible marker for stewards: lists in the console show "Persona" next to its
  name.

**Honest limit**: personas are hidden only by updated apps and by the server's own lists. Their
messages are ordinary events: any Nostr client, and an app build older than this, shows them.

## 6. "Show personas"

- **Console** (canvas v10, agents/list and agents/list-personas-off): a switch "Show personas" in
  the Agents page header, per steward, off by default (register param
  `belfry.show_personas.<steward contact id>` = "1"). Off: personas are left out of the console's
  lists, and the Agents page says "1 persona hidden. Turn on Show personas to see it." (or "N
  personas hidden. Turn on Show personas to see them."). On: persona rows carry a "Persona"
  marker.
- **The apps**: the steward's own encrypted settings event, kind 30078 `d` = `belfry:settings`
  (NIP-44 to self, docs/receipts.md), field `show_personas` (boolean, default false). Apps show
  personas only when it is true AND the viewer is a belfry steward. The apps implement it later.

## 7. Console routes (belfry.<domain>; stewards only, the console session and its csrf)

| Route | What |
|---|---|
| `GET /welcome` | "Your public profile" (view mode) + Invite (Agent · Steward · Member) |
| `POST /welcome` | form or `Accept: application/json`: `name`, `description`, `logo` (file), `logo_default` → JSON `{"ok": true}` / `{"error", "message"}`; else the flash and 303 |
| `POST /members/link` | (unchanged) `as` = `admin` \| `member` → `{"url"}` |
| `POST /invite-qr` | `{csrf, url}` → `{"svg"}` for a link the steward just got (a link of this belfry's own hosts only, else 422) |
| `GET /agents` | requests first, then the agents (§8); `?` nothing read from the URL |
| `GET /agents/requests/{id}` | one request: what it says, whose, Approve · Decline |
| `POST /agents/{id}/approve`, `/decline` | (as before) |
| `POST /agents/create` | JSON (§9) |
| `GET /agents/run/{pass id}` | an agent's settings |
| `POST /agents/run/{pass id}/save` | JSON: `name`, `description`, `prompt`, `channels`, `model`, `key_choice` (`saved` \| `own`), `key` |
| `POST /agents/run/{pass id}/pause`, `/resume`, `/remove` | form, csrf → 303 + flash |
| `POST /agents/personas` | form, csrf, `show` = `1` \| `` → the steward's switch, 303 |
| `POST /agents/support-channel` | JSON `{csrf}` → creates `#support` (open, by the groups key) → `{"ok": true}` |

## 8. The Agents page

"Agents" / "Helpers that answer in your channels. Each says it is an agent, and whose." / Add an
agent (top right; `+` on a phone). "Asking to join · N" then "On <community> · N". A request row:
picture (initial), name, "Waiting for approval", "Asks to join as <Name>'s agent.", "<Name>'s
agent · Runs elsewhere · Asked <when>"; it opens the request (Approve / Decline only there,
UI-78). An agent row: picture, name, state (Running · Paused · Key refused · No credit left · Too
many calls · Daily limit reached), description, whose ("The belfry's agent" / "<Name>'s agent" /
"The stewards' agent" for a persona), where it runs ("Runs on this belfry" / "Runs elsewhere"),
where it listens (#channel names, "All <Name>'s channels", "Stewards who opt in" for a persona).
Agents that run elsewhere (members' own) open nothing in v1. Personas are listed only with "Show
personas" on. Empty: "No agents yet" / "Create one the belfry runs for you, or invite one you
already run." + Add an agent.

## 9. `POST /agents/create`

Body (JSON): `csrf`, `type`, `name` (1–60), `description` (0–200), `prompt` (0–4000), `channels`
(list of group ids; Personal and Persona as drawn), `model` (one of the list), `key_choice`
(`saved` \| `own`), `key` (the OpenRouter key when typed), `save_key` (bool, first time default
true). Order: check the form → check the key with OpenRouter (`GET /api/v1/key`, Bearer) when a key
is typed → nothing is created when it is refused → make the identity (§2) → put it in its
channels → its profile → its settings and key → `{"ok": true, "name", "listens", "profile_url",
"agents_url"}`.

Errors (fixed words): 403 `not_admin`; 422 `invalid` + `field` (`name`, `description`, `prompt`,
`channels`, `model`, `type`); 422 `key_needed` ("Paste your OpenRouter key."); 422 `key_refused`
("OpenRouter refused this key. Check it, or make a new one."); 503 `openrouter` ("OpenRouter did
not answer. Try again."); 409 `no_support` ("There is no #support channel yet."); 409
`unsupported` (no own register); 503 `signer` ("The belfry could not make its key just now. Try
again.").

## 10. The Welcome page

- View mode: "Welcome" / "This is how <community> looks to everyone: on its homepage, in the chat
  and in its e-mails." / Open the homepage / "Your public profile" with an Edit icon; the logo (the
  default mark until one is set), the name, the description (the placeholder in grey italics:
  "Say in a line or two what your community is and who it is for.").
- Edit mode (same panel): logo with Change (PNG, JPEG, WebP or SVG, 2 MB at most), Name,
  Description with "Shown on the homepage, in the chat and in e-mails · N/280"; Cancel · Save.
  Save locks ("Saving…"), then view mode and "Saved" top right. Refused: edit mode stays with
  what was typed; the reason under the buttons in a reserved space, in fixed words.
- **The name** is saved as the belfry's setting `BELFRY_NAME` (setup's pending.env, applied by
  the host unit like the setup page's name) and at once in the belfry key's kind 0 `name`. The page
  shows the pending name until it is applied.
- **SVG**: kept only when `svgclean.clean` can rewrite it from an allow-list (elements of shapes,
  paths, text, gradients, groups; attributes of geometry and paint; `href` only to `#id`); any
  `script`, `foreignObject`, event handler, external reference, `style` element, entity or
  DOCTYPE, or anything it doesn't know → refused ("That SVG could not be checked. Use a PNG
  instead."). Stored as `image/svg+xml` on Blossom.
- Invite: three buttons Agent · Steward · Member, each opens a window (a sheet on a phone, a
  `<dialog>`). Member: "Skip the application", off by default: `https://<domain>/apply` with Copy
  and a QR button; on: Get a link (`POST /members/link`, `as=member`) → the link, Copy / Copied,
  Get another link. Steward: Get a link (`as=admin`), then the link with Copy and QR, Get another
  link. Agent: the Agent window (§11).

## 11. The Agent window (one component: Welcome and Agents › Add an agent)

"Invite an agent" / "An agent answers in your channels like a member, and says it is an agent." /
**Copy a prompt** ("For an agent you already run elsewhere. It asks to join; you let it in as
your own personal agent.") or **Create a new agent** ("The belfry runs it for you, with your
OpenRouter key. Start from a suggestion or your own.").

Step 1 of 2 · What it does: Webmaster (#website), Support (#support), Personal (Everywhere you
are), Persona (Stewards who opt in), Custom. Step 2 of 2 · Settings: Name, Description, Initial
prompt, Listens to (+ Add a channel), Model, OpenRouter API key (first time: the field + "Save it
for my next agents" on; later "Your saved key" + "Use a different key"); Back · Create the agent
("Creating…"). Created: its picture and name, "It now listens in #x and answers there as an agent
of <community>." / Open its profile · Go to Agents.

## Differences from the boards

- **Steward window**: the board shows a link already made; here the window opens with "Get a
  link" (a link is an invitation: none is made until the steward asks), as Member with skip on.
- **The Agent window's "Open its profile"** opens the agent's settings page in the console (the
  console has no profile page of others; the chat's profile address needs its npub in the URL,
  never shown as text).
- **The model list** shows the setting's ids with a readable name where known
  (`anthropic/claude-haiku-4.5` → "Claude Haiku 4.5"); the board's "Claude Sonnet 5.5 ·
  suggested" is whatever `AGENTS_MODEL` is, marked "suggested".
- **The runner polls** the groups relay every 15 s instead of holding a live subscription: one
  thread for every agent, restarts cleanly, catches up from its seen mark. Answers come up to
  ~15 s after the message.
- **Persona's rsvp**: only `going` (a ticket through `events.join`); `maybe` / `no` are NIP-52
  RSVPs the server doesn't write for anyone yet.
- **Personal's private messages switch** is drawn as a switch; here it is shown disabled with
  "Not yet" (decision c).
- **The agents list's "Runs elsewhere" rows** (members' own agents) don't open settings: the
  belfry has none of theirs. Their member manages them from their profile.
- **The request page's "Wants to read #kitchen"**: an agent's request carries no channels
  (docs/agents.md: name, about, for), so that line is left out. "Asks to join as <Name>'s agent"
  names the steward it asked for (`for`), else "Asks to join as your agent" (whoever approves
  becomes its owner).
- **Description limit**: the board counts to 280; the belfry's profile accepted 500 before. The
  page counts to 280 and refuses more; a longer description saved earlier is kept until edited.
- **Places on a ticket**: a persona holding a ticket still takes a place (`taken`); only the
  shown numbers (`going`) leave it out.
- **The Welcome page's "Saved" without JavaScript**: the page posts the form and comes back with
  "Saved" top right; with JavaScript it stays and switches back to view mode (the board).
- **The agents of members (Runs elsewhere)** show "Running" (the belfry can't know whether a
  program elsewhere runs); their channels are read from the groups relay's member lists.

## 12. The owner changes the prompt from the chat (2026-12-16)

Xavier: "I should be able to edit the prompt of my agent on their profile page" (asked of the web
chat). `agentprompt.py`:

- `GET /api/v1/agents/<pubkey>/prompt` → `{"prompt", "max": 4000, "editable": true}`.
- `POST` the same path with `{"prompt"}` (0–4000 characters, trimmed; `client_id` accepted,
  ignored: setting the same value twice gives the same result) → the same answer.
- NIP-98 by the agent's OWNER (the member whose agent the belfry runs, `owner_key`); stewards keep
  the console page. Errors: `401`, `403 not_owner`, `404 not_run_here` (an agent this belfry does
  not run, e.g. one run elsewhere with a link: its instructions are docs/agents.md's, on
  `/agents/<pubkey>/instructions`), `422 invalid`,
  `400 invalid_json`.
- The runner builds its instructions at each answer, so a new prompt counts from the agent's
  next answer.

## 13. A private conversation with an agent the belfry runs (2026-12-17)

The owner's go, 2026-12-17: a member can have a direct conversation with an agent the belfry
runs. `agentdms.py`, called from the runner's round; tests `tests/test_agent_dms.py`.

**No new kind, tag or format.** The agent is an ordinary person of a format-3 conversation
(docs/encrypted.md): 8570 list, 8571 envelopes, 8572 copies, 28572 typing, 8576 receipts, as an
app writes them. What is specific is only where its device is:

- **Its device** is a key the belfry makes for it (`belfryagents.device`), kept in
  `agents-secrets.json` under `"devices": {"<agent pubkey>": "<secret hex>"}` (mode 600, never
  returned, never logged, deleted with the agent). The belfry lists it on the agent's 8570 as an
  ordinary `["device", <key>]` (`devices.entries_for`), made at creation; an agent made before
  this gets it at the runner's next round. The agent's identity key stays in the signer and has
  no part in encryption, as for every member (docs/encrypted.md §2); a private conversation
  needs no signer call at all.
- **Reading.** The community relay serves kinds 8571–8573 only to the AUTHed `p` account or to
  its configured `readers` (infra/relay, patch 0003). The belfry key is a reader (it sends the
  push for these kinds): the runner reads `{"kinds": [8572], "#p": [<agent>], "since": <mark>}`
  and the envelopes `{"kinds": [8571], "#p": [<agent>], "#d": [<alias>]}` **AUTHed as the belfry
  key**, and opens them with the agent's device key (`enc.open_for(account=, reader=)`), judging
  the key rumor and the message as an app does (§5, §6, §21). It publishes with the same AUTH
  (the events themselves are signed by one-time keys, as the mail server's are).
- **Who is answered.** A kind 14 rumor whose people are exactly the agent and its author, from
  a **member** (whois: never a guest, never an agent). A persona answers belfry stewards only.
  A conversation of three or more, a file (kind 15), a reaction, a to-do: read, not answered.
  One answer per person per round, to their newest message (the earlier ones are in the context).
- **The answer.** The same guards as a channel answer (`agentrunner.spend_key`: the daily cap,
  the steward's OpenRouter key, pauses on 401 / 402 / 429), the same model and token limit, the
  same instructions plus one line saying it is a private conversation with one member. Context:
  the last 30 messages of that conversation (both sides: the agent keeps a silent copy of what
  it sends, and an envelope for its own device), as `<Name>: <text>`, never a key. Tools:
  `reply(text)` = a kind 14 rumor with `["p", member]` (+ `["e", root, "", "root"]` when the
  message sits in a thread), `react(emoji)` = a kind 7 rumor on the message. No persona tools.
- **Keys.** The agent's device makes one conversation key per conversation and set of lists
  (docs/encrypted.md §5, §17.8), envelopes for the member's devices and its own; only the public
  half `K` is kept (register param `belfry.runagent.dmkeys.<agent>`), so a restart reuses it; `k`
  is found again in the agent's own envelope when a copy has to be opened.
- **Receipts** (docs/receipts.md §3): one 8576 with `delivered` and `read` = the message's date,
  just before the model is called, at most one per conversation per 10 s, never making a key.
- **Typing** (docs/typing.md §7): a 28572 at once and every 4 s while the model works, with a
  key already held, none to itself; `["status","stop"]` when no answer follows.
- **The first exchange**: the agent has no key yet, and neither a receipt nor typing may make
  one. So the first answer of a conversation (or after the member's device list changed) comes
  without the bubble; the receipt follows the reply.
- **The mark**: register param `belfry.runagent.dmseen.<agent>` = `{"at", "ids"}` (the outer
  date looked at up to, and the ids of that second). A first look starts now: never the past. A
  copy whose key or lists aren't there yet is looked at again for 15 minutes. A failed answer is
  not tried again (as in a channel).
- **Needs** `ENCRYPTED_FORMAT=3`, `DEVICE_LISTS=1`, the belfry key, the relay image with
  `readers`. Otherwise nothing is listed and nothing is read. A paused agent keeps its device on
  its list: messages to it wait with one tick.
- **What apps read.** belfry.json `agents_run` = the keys of the agents this belfry runs
  (sorted, next to `agents`; left out when there is none), and `POST /api/v1/whois` answers
  carry `"agents_run": [hex, …]` for those among the keys asked (always present, maybe empty).
  An agent in it takes private messages once its 8570 list has a device: the web shows
  "Message" on its profile like on any member's agent.
  Next to it, in both, `"agents_run_models": {hex: {"model", "model_name", "provider"}}` for
  the same keys (whois: always present, maybe empty; belfry.json: only with `agents_run`):
  the model's id, the name people read (`belfryagents.model_name`) and the provider the belfry
  reaches it through ("OpenRouter"). `agents_run` itself is unchanged for released apps. The
  agent's whole profile: §14.
- **The lock** (MSG-104, MSG-110, the approved-draft boards). The belfry holds this agent's
  device key and sends the conversation to the model provider, so a conversation with a key in
  `agents_run` is not end to end although its events are format 3: apps show the **single
  lock** and the "Through your belfry" sheet, never the double lock. The sheet lists as
  readers: **you**, **the agent by its own name** with its model and provider under the name
  ("<Agent name>" / "<model name> through OpenRouter", from `agents_run_models`), and **the
  belfry**. The provider and the model are never listed as readers of their own: an agent is
  like any other user (the owner, 2026-12-17: "An agent is like any other user. So yes. But
  use the agent name."). Every other conversation keeps its lock as before.
- Never logged: a message's text, a key.

## 14. The agent's profile in the apps (2026-12-17)

The owner, 2026-12-17: "when opening the agent profile show its model and prompt with ability
to edit if steward". MSG-110. `agentprofile.py`, tests `tests/test_agent_profile.py`.

- `GET /api/v1/agents-run/<pubkey hex>`, NIP-98 by anyone holding an active pass here (as
  whois: members, guests, agents) →
  `{"pubkey", "name", "model": <id>, "model_name": <the name people read>, "provider":
  "OpenRouter", "prompt": <its instructions, as the steward wrote them>, "may_edit": bool,
  "running": bool}`. `may_edit` is true for a belfry steward; `running` is false while the
  agent is paused, whatever the reason (the reason is not given here).
- `POST` the same path with `{"model"?, "prompt"?, "client_id"?}` by a belfry steward → the
  same shape, `may_edit: true`. Only what is sent changes. `model`: one of the belfry's models
  (`AGENTS_MODELS`); `prompt`: text of 0–4000 characters, trimmed. A new model is published in
  the agent's kind 0 (`model`) at once; a new prompt counts from its next answer. Nothing else
  of the agent moves (its name, channels and key stay the console's). `client_id` as
  docs/retries.md: the first 2xx answer is given again for 24 hours.
- Errors: `401`; `403 not_here` (a key with no active pass); `404 unknown` (a key not in
  `agents_run`, and a persona for anyone who is not a belfry steward); `403 not_allowed` (POST
  by someone who is not a steward); `422 invalid` + `field` (`model` | `prompt`; also a bad
  `client_id`, without `field`); `400 invalid_json`.
- The prompt returned is the steward's text only, not the fixed preface and the type's
  instructions the runner puts before it (§4).
- Never returned: the OpenRouter key, which key the agent spends (saved or its own), its last
  characters, or why it is paused (PRIV-47).
- Everyone who can open the profile sees the model and the prompt; stewards see them editable.
  The owner's own route for the prompt alone (§12) stays for released apps.

For a steward (`may_edit` true) the answers of both calls also carry `"models": [{"id", "name"}]`:
the belfry's models to pick from, in the console's order, with the agent's own.
