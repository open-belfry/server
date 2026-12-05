# A request to join is a message (ONB-85, ONB-84)

Status: **server built** (2026-12-05, `joinrequests.py`, tests `tests/test_join_requests.py`);
no app uses it yet. Never run against a real relay or signer: see §8. Where the build differs
from the first contract the text below says what is built, and §9 lists the differences.
Rules: `docs/requirements/onboarding.md` ONB-84, ONB-85, ONB-86; `ui-rules.md` UI-71, UI-78. First part: requests to join **the belfry**. A group's own
requests (9021) and agents' requests follow the same shape later (§7).

The owner, 2026-12-05: "an application request should be a standard nostr message on which
anyone can react with an emoji or reply and start a thread about. People should be able to
have a conversation with the person that wants to join. It's basically a request to join like
a request on opensourcevillage.org/requests".

## 1. Where requests live

Every belfry (own register) has a group **`joining`** on the groups relay: members only, open
to every member (as any channel), never public, never archived or deleted, name "Requests to
join". The belfry makes it at start when it is missing (the groups key's 9007 + 9002 with
`name`, `about`, `open`; checked again on every round and before a request is posted) and
keeps it out of mail (no address: `joining@` reaches nothing, the name is reserved as a
username and as an alias, a shared-inbox setting for it is never reached), out of the
followers' digests and summaries and the mentions digest, and out of the website (a page
setting for it is ignored; a printed card can't name it). Push is as for any channel. Apps do not list it among
the channels of the Town (as `charter`): Members shows its content. An app that does not know
it yet shows it as an ordinary channel, which works: its members can react and reply there.

## 2. The request

When a person's request becomes a waiting request (their address is proven:
`POST /apply/verify`; a saved guest's `{"apply": …}`; the old form's application once made),
the belfry posts ONE message in `joining`:

- kind 9, `h` = `joining`, content = what they wrote (their motivation; empty allowed),
- tags `["request", "join"]`, `["application", "<id>"]`, `["name", "<the name they gave>"]`,
  `["username", "<the one they ask for>"]` when given. Never the e-mail address.
- plus `["client", "belfry-join"]`.
- signed **as the person**: an applicant with a proven address gets their account at this
  moment: their **contact** (the one that has the address, else a new one; the contact carries
  the address as proven) and **its key in the signer**. No pass, NO session and no way to read
  a relay. The key is the one they have as a member: accepting opens the membership on the
  same contact (`applicant_partner` on the application), and the signer derives a contact's
  key from the contact. A saved guest already has an account: their own key signs.
- **in the group for the write only.** So that the relay takes what the belfry signs for
  someone who is not a member, the groups key puts their key in (9000, `["p", key,
  "member"]`, `["reading", "1"]`, `["request", "join"]`: no join line), the event is
  published, and the groups key takes it out again (9001 with the same two tags). Nobody who
  is not a member is left standing in `joining`: a saved guest holds a session, and it must
  not read other people's requests. A 9001 that failed is tried again by the round.
- a new contact also gets a profile (kind 0 with the name they gave, published in the same
  write, best effort), so that an app that reads the group as a channel shows who asks.

The application keeps the message's id (`request_event`) and its author (`request_author`).
Posting is part of what makes the request "waiting": when the relay cannot take it, verify
answers 503 `relay` (the signer: 503 `signer`) and nothing is stored. **The code is used by
then**, so the 503 carries `"proof"`: the browser sends the form again to
`POST /apply/start` with it (no second code; good for 15 minutes, for that key and address).
An older app asks for a new code. The contact made at the first try is the one that signs at
the next. A guest's `{"apply": …}` answers 503 the same way and keeps nothing. One request,
one message: a repeat finds it.

**The old form** (`/apply`, `POST /api/apply`): nobody proved the address, so there is no
account to sign with and none is made. The **groups key** posts the message (the same tags,
plus `["form", "1"]`), best effort: the application is in either way. When the owner of the
address later proves it (`/apply/verify`), their own words are posted as their own message,
the form's message is deleted by the groups key (9005) and the 👍 it had are kept on the
application.

A saved guest who holds their own key (the signer can't sign for them), and a belfry without
a groups relay: the request has no message and is shown from the list alone.

## 3. Reactions, replies, the thread

Members react with any emoji (kind 7, `h`, `e` = the request, `p`, `k` "9") and reply in its
thread (kind 1111, `E`/`e` = the request, `K`/`k` "9"), as on any message. **A 👍 (or `+`) by
someone who is a member now is a vouch** (ONB-84): the belfry counts those from the relay
(per person, their 👍 that is still there: one deleted by its author with a kind 5, or by an
admin with a 9005, no longer counts; an empty reaction is `+`, a skin tone is left out)
together with the vouches kept on the application. Other emoji are reactions and nothing
more: a member who adds ❤️ after their 👍 still vouches.

The belfry reads the group once for every request (`kinds` 7, 1111, 5, 9005, 1010, 1985 with
`#h` = `joining`) and keeps the answer 15 seconds; what it publishes itself is in the kept
answer at once. A relay that can't be read costs one try per 15 seconds: the list, the
watcher and a vouch then work with the vouches kept on the applications alone (no 503: the
list must open).

`POST /applications {"vouch": id, "on"?}` keeps working: the belfry publishes the 👍 as that
member through the signer (kind 7, `h`, `e`, `p`, `k` "9"; nothing is kept on the application
then: the reaction is the vouch), or deletes it (kind 5 by the member, `e` = their 👍), so old
and new apps show the same chip. When it can't publish (the request has no message, the
member holds their own key, the signer or the relay is down) the vouch is kept on the
application as before. A member who holds their own key takes a 👍 back in their app: the
belfry can't delete it for them. `vouches`,
`vouched`, `vouches_by` (`at` = the reaction's time) in the list come from the same count.
While the belfry accepts by vouches, enough 👍 accept the request as before (`settle`, run by
the watcher and after a vouch).

## 4. The person asking takes part

They have no session, so the belfry carries their side, proven by the **applicant key** that
made the request (NIP-98, as `/apply/status`):

- `POST /apply/status {}` → as today, plus `"thread"`: `{"id", "comments": [{"id", "name",
  "text", "at", "mine": bool, "edited_at"?}], "reactions": [{"emoji", "count"}]}`. Names only
  (the register's), never keys; someone it has no name for is "Somebody". `thread` is absent
  when the request has no message, when the relay can't be read just now (the status still
  answers: no 503 here), and 7 days after a decline.
- `POST /apply/comment {"text", "client_id"?}` (1 to 2000 characters) → `{"comment": {…}}`:
  posted as the person in the request's thread (a kind 1111 signed through the signer).
  20 an hour per request (429 `too_many`); 404 `not_found` (no request for this key); 409
  `decided` once the request is answered; 409 `no_thread` (a request without a message);
  422 `invalid`; 503 `relay` / `signer`. `client_id` as everywhere (`docs/retries.md`).
- A saved guest who asked from the app uses the same two calls with their own key:
  `/apply/status` answers `{"state": "pending", "name", "motivation", "thread"}`,
  `{"state": "declined", "thread"?}` or `{"state": "approved", "signed_in": false}`.

Members' replies reach the person by e-mail too, at most one mail an hour per request ("N new
replies to your request to join …": who wrote and what, up to ten), with a button to
`chat.<domain>`, where the waiting screen is. Sent by the service's round (every 5 minutes),
only while the request waits and only to a proven address (never to an old form's).

## 5. Deciding

`POST /applications {"decide", "approve"}` is unchanged (it answers at once, the work follows:
`docs/membership.md`). When the work is done the belfry writes the outcome on the message:
a kind 1985 by the groups key, `L` `belfry/request`, `l` `accepted` | `declined`, `e` = the
request, `p` = its author, `h`, `["by", <the key of the admin who decided, or "vouches">]`
(never an e-mail address). Written right after the work (`membership.work`, `settle`); when
that fails, by the round, for 7 days. The old form's `invited` is `accepted` on the message.
Accepted: the membership opens on the contact that signed the request, so the member has the
same key, keeps what they wrote, and reads the thread in the app from then on. Declined: the
thread stays, marked declined; the person's access to it (§4) ends 7 days later. There is no
guest account to close: they never had a pass or a session, and their key stands in no
group. Their contact stays, as the declined application's name and address always did.

`POST /applications {"list"}` rows gain `"event"`: the request message's id (absent for a
request made before this), so an app shows the row from the message and its thread.

## 6. What stays as it was

The e-mail to the admins, push `membership_request`, the waiting screen's states, `failed` and
`working`, `client_id`. A request made before this has no message: it is shown from the list
alone, as today, and vouched through the API.

## 7. Later, same shape

- A group's request: the person's own 9021 is the message; reactions and replies in that
  group; the person's side through the belfry when they cannot read or write the group.
- An agent's request: the agent's own key is the author.

## 8. Not proven on a real relay

Tests run against a relay stand-in that takes everything. On zooid these are assumptions:

- that a key the groups key put in with a 9000 may write kind 9, 1111 and 0 in the group at
  once, and that the events stay after the 9001;
- that the relay takes an AUTH signed through the signer for such a key;
- that a member writes kind 7 and kind 5 in an open group they never joined (as the belfry
  already does for members' messages from mail and the website);
- that a kind 5 carries `h` (or that the relay drops what it deletes): the belfry reads
  deletions with `#h` = `joining` only;
- that apps draw no "joined" / "left" line for a 9000 / 9001 tagged `reading`.

## 9. Where the build differs from the first contract

1. **No guest pass for an applicant** (the contract: "a guest's, as on the website's requests:
   `webthreads.web_identity`"). A guest pass with a saved address is an account for every
   lookup by address: the e-mail-code sign-in (chat, phone apps, cards, guest save), mail from
   that address posting in channels as a member, the directory. Each would have handed someone
   not yet accepted a session, in a group that holds every request. The contact and its key
   are enough to sign; nothing else knows them. So accepting takes the path it always took
   (`application_pass`, a new member pass), on the contact that signed.
2. **In the group for the write only** (the contract: admitted as a reading guest). See §2.
3. **The old form's message is the groups key's**: no proven address, no account.
4. **`proof` on a 503 of verify**: the code is spent when the post fails.
5. **Vouches**: "their 👍 that is still there", not "the latest reaction per person" (a second
   emoji would have taken the vouch back).
6. **Nothing to close after a decline** (no pass); the 7 days are the thread's.
