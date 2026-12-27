# Sending a call twice (`client_id`)

An app sends its calls from an outbox. An answer can get lost, so the same call may arrive
twice. Every call an outbox may repeat takes an optional `client_id` in its JSON body
(SRV-69): the belfry does the work once and answers a repeat with the first answer.

## The rule

- `client_id`: 8 to 64 characters of `A-Z a-z 0-9 -`, made by the app, one per thing it wants
  done (kept with the outbox item, the same on every try). Anything else is 422 `invalid`.
- The belfry keeps the **first 2xx answer** of (the key that signed, the method and the
  concrete path, the `client_id`) for **24 hours**. A repeat gets that answer again, same
  status and body, with the header `X-Belfry-Replayed: 1`; nothing is done a second time.
- A repeat while the first try still runs: 409 `in_progress`. Ask again.
- An error (4xx, 5xx) is never kept: the same `client_id` runs again.
- An answer that carries a session (`bunker_url`) is never kept: the register holds no way
  into an account. A repeat of such a call runs again; see the table for what it finds.
- The answer is given only to the key that signed the first call. The same `client_id` from
  another key, or on another path (another event, another card), is another call.
- The body is not compared: the same `client_id` with another body still gets the first
  answer. A new intention is a new `client_id`.
- `client_id` is taken out of the body before anything reads it: it is in no event and no
  record. Without one, every call behaves exactly as before.
- Send it with **writes**. Some paths also read (`/agents` with `{}`, `/applications` with
  `{"list": true}`, `/mail-forward` with only `{"channel"}`): a `client_id` there would give
  the same reading back for a day.
- Kept in the register (table `retries`, it survives a restart); in memory with an Odoo
  register.

The signature is a separate matter. Each NIP-98 authorization is taken once: its event id is
remembered and a second use is 401 `unauthorized`, "this authorization was used already"
(`holder_invites.py`, `SeenEvents.first_use`, called by `authenticate`). So every try is
signed again, at sending time; two authorizations signed in the same second with the same
tags have the same id and the second is refused. `client_id` is what makes the two tries one
call.

Code: `retries.py` (`repeatable` on the handler, `begin` once the signer is known). The
website's calls have had the same rule since 2026-11-21 (`retries.once`,
docs/website-accounts.md "Retries").

## Calls that take `client_id`

All under `/api/v1/…` on `belfry.<domain>`, signed with NIP-98 unless said otherwise.

| Call | A repeat without `client_id` | With it |
|---|---|---|
| `POST /roles` (new role) | 409 `taken`: the label exists ¹ | the role, again |
| `POST /roles/<id>` | the same 200 | same |
| `POST /roles/<id>/delete` | 404 `unknown_role` ¹ | the first answer |
| `POST /member-roles` | the same 200 | same |
| `POST /places` | the place that is there (same name and country) ¹ | same |
| `POST /meeting-guests`, name only | **a second account** of that name, a second guest pass ¹ | the same person |
| `POST /meeting-guests`, with an e-mail | the same account, found by its address | same |
| `POST /meeting-guests/transfer` | 409 `has_email` ¹ | `{"transferred": true}`, one mail ¹ |
| `POST /mail-forward`, an address, while it waits | **a second mail**; the first link stops working | one mail ¹ |
| `POST /mail-forward`, `resend` | **one more mail** each time (3 an hour, then 429) ¹ | one mail ¹ |
| `POST /mail-forward`, off | the same 200 | same |
| `POST /channel-invites` | **a second link** ¹ | the same link ¹ |
| `POST /channel-guests` | 200 `{"already": true}` | the first answer |
| `POST /channel-invites/<token>/join` | the same account; for a new guest a new session each time | the first answer; a new guest's answer carries a session and runs again (same account ¹) |
| `POST /guest-invites/<token>/accept` | not checked | the first answer |
| `POST /invites` | not checked | the first answer |
| `POST /guest/save` | **a new code**; the first one stops working | one mail, the first code works ¹ |
| `POST /guest/save/verify` | 410 `expired`: the code was used ¹ | the first answer ¹ (not when it signed the device in: that answer carries a session) |
| `POST /apply` (the chat's form, not signed) | **a second application**, more mails | one application ¹; kept per e-mail address |
| `POST /apply/start` | **a new code**; the first one stops working | the first answer |
| `POST /applications`, `decide` | the same 200 while the work runs, then 409 `decided` | the first answer (the handler answers before its work: the replay says the same) |
| `POST /applications`, `vouch` | the same 200; 409 `decided` once accepted | the first answer |
| `POST /applications`, `apply` | 409 `pending` | the first answer |
| `POST /agent-requests`, `decide` | 409 `decided` | the first answer |
| `POST /agents`, add | 409 `taken` | the first answer |
| `POST /agents`, remove | 404 `not_agent` | the first answer |
| `POST /agents`, name, description, picture, reads, limit | the same 200 | same |
| `POST /agents/<pubkey>/instructions` | the same 200, the date unmoved | same ¹ |
| `POST /agents-run/<pubkey>` (model, prompt) | the same 200 | the first answer, also when someone changed it since |
| `POST /admins` | the same 200 | same |
| `POST /username` | the same 200 | same |
| `POST /welcome` | the same 200 for 24 hours, then 409 `already_set` | same |
| `POST /message-delete` | not checked | the first answer |
| `POST /events/<d>/join` | 200 `{"already": true}` ¹; someone new: the same account, a new session ¹ | the first answer ¹; someone new: runs again, same account ¹ |
| `POST /events/<link>/leave` | 409 `not_in` ¹ | the first answer ¹ |
| `POST /events/<d>/apply`, the signed request | 200 `applied`, and **the hosts are mailed again** | the first answer |
| `POST /events/<d>/apply`, someone new | **a new code**; the first one stops working | the first answer (202 `code_sent`), one mail |
| `POST /events/<d>/decide` | approve: `{"already": true}`; decline: a second 9001, no second mail | the first answer |
| `POST /events/<link>/edit` | the same 200: values equal to the current ones publish nothing ¹ | the first answer, also when someone changed the event since ¹ |
| `PUT /events/<link>/questions` | the same 200: the same questions publish nothing ¹ (a question sent without an id gets a new one each time: a second form) | the first answer ¹ |
| `POST /events/<d>/checkin` | 200 with `already: true` | the first answer |
| `POST /group-roles` | the same 200; `removed`: 409 `not_in_group` | the first answer |
| `POST /group-meta` | the same 200; `archived: true`: 409 `archived` | the first answer |
| `POST /group-requests/decide` | approve: `{"already": true}`; decline: 409 `no_request` | the first answer |
| `POST /group-delete` | runs again: 404 `not_found` or 403 `not_allowed` once the relay dropped the group (not seen on a real relay; a test relay that keeps the group deletes it twice ¹) | `{"deleted": true}` ¹ |
| `POST /cards/<id>/claim` | 409 `claimed` | the first answer |
| `POST /cards/<id>/retire` | 200 `{"state": "retired"}` | same |
| `POST /remote-apps` (connect) | 201 with a new id; the app is acknowledged again | the same id |
| `POST /push/devices`, add | 200 with a new id | the same id |
| `POST /website/publish` | the same site, **one more line** in #website | one line |

¹ run in `tests/test_client_ids.py` (the two host edits: `tests/test_site_event_edit.py`; an
agent's instructions: `tests/test_agent_care.py`; leaving an event: `tests/test_passes.py`). The others were read in the code, not run.

## Not covered

- `POST /apply/verify`, `/login/verify`, `/cards/<id>/claim-verify`, `/claim-confirm`,
  `/session/verify`: their answer is a session. A repeat spends a code that was used (410).
- `POST /events/<d>/apply/verify`: its answer is a session too, so no `client_id` replay; but
  the same key with the same code again, while the code would still have worked, is answered
  the same way and makes nothing twice (docs/checkin.md "Applying to an event").
- `POST /cards/<id>/claim-start`, `/login/start`: a repeat mails a new code.
- The calls that set a state and say so again when repeated (`/membership`, `/mail-alias`,
  `/notifications`, `/me/follows`, `/branding`, `/me/sessions/revoke`,
  `/remote-apps/<id>/disconnect`, `/push/devices` remove through the same path).
