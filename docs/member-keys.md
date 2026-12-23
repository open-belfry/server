# Members' keys: the belfry as their remote signer

Status: **DRAFT contract** (lead, 2026-12-23), from the owner's words of that day
(docs/requirements/encryption.md, ENC-105…110). Nothing here is built. It replaces encrypted.md §33.
Second version, after belfry-encryption's review of the first (same day).

## 1. What is true today

- The signer (`services/signer`) holds each member's key. The server talks to it with ONE service
  token, and with it may sign, encrypt or decrypt as any member at any time (`POST
  /accounts/<id>/sign | encrypt | decrypt`). No session is asked for, and no use is logged beyond a
  line for a refused bunker request.
- About thirty places in the server get a member's signer that way (`community.member_token`,
  `member_signer`). Most act for a request the member just made; some act alone (§4).
- `/accounts/<id>/export`, `/own-key` and `/derive` still exist. PRIV-30 forbids export.

So ENC-106 and ENC-107 are NOT true today. This contract makes them true, before anything more is
encrypted for identity keys.

## 2. Every use carries the session's own proof

A session is a key pair made on the person's device (the chat's or an app's client key, the browser
key of a website, drop-box or members' pages session), a guest's included, approved by the 6-digit
code, a passkey or another session, and kept by the signer as a **connection** of that account. What
proves the approval is kept with it; where the signer can check it alone (a passkey's answer, the
other session's signed call) it does. For the e-mail code it has only the server's word.

- **Over NIP-46** (chat and apps): unchanged. The request is signed by the session's key, and the
  signer already checks that the key is a live connection of that account.
- **An outside app** (docs/remote-apps.md): its request reaches the hub in remoteapps.py, which hands
  the signer the app's own signed kind 24133 event. The signer checks that the key is a live outside
  connection of that account, applies limits.rs and the member's consents itself, and logs. An outside
  app's profile change is also published here: the one second use the table allows.
- **Over the server's API** (website and drop-box sessions, and events the server must build): the call
  is a POST signed by the session (NIP-98, kind 27235, with the `payload` hash, always; a GET never
  authorizes a use). The server hands the signer that event AND the raw body. The signer checks the
  signature, the hash, that the key is a live connection of THIS account, and the time (±60 s; 401
  `clock`, the app tries again with a fresh one). Then it works out from the address and the body, with
  one fixed reader per address, exactly what may be signed (the whole template) or opened (those
  ciphertexts), signs or opens that and nothing else, and logs. The readers exist in Rust and Python
  and pass the same vectors, as limits.rs does. A proof's id is kept until its window is over, with
  what is left of its uses.
- The signer is called before the answer. Work behind the answer (SRV-67) keeps the signed event or
  the opened result, never a proof to use later. An event the relay dates within 5 minutes that could
  not go out waits for the member's next request.
- What the client can build itself (chat, phones) goes over NIP-46, not this way.
- The service token alone signs, encrypts and decrypts nothing any more. It keeps making accounts,
  binding a session, listing and revoking; so does the token per member.
- `/export` goes, and `/derive` once nothing uses it. `/own-key` changes who can read: it goes too.
  `/import` stays closed outside a migration.

What this gives, honestly: a mistake in the server can no longer use a member's key. A break-in in the
server still can open a NEW session for any member, because the server sends and checks the e-mail
codes, and then use the key through it. That is not silent: the signer writes every new connection in
the member's log, with how it was approved, and the session shows in their Devices. Whoever controls
the whole machine, the signer included, can do anything; no design on one server prevents that. The
page about encryption says all three.

## 3. The log

In the signer's own database, append only: no endpoint changes or deletes a row, and each carries the
hash of the one before (a guard against the server, not against someone who holds the signer's disk).
A row: time, account, connection, way in (NIP-46, outside app, or the address's PATTERN, never the
address: it holds group and event ids), method and kind, allowed or refused and why. Never content, and
never the other person, not even as a hash: with a few hundred members that could be reversed into a map
of who talks to whom.

What a member sees, under Devices, per session: when it was opened and how it was approved; per day, how
many times it signed and opened, by kind; every refusal; every session opened or ended. Admins see totals
for the whole belfry and an alert when a use without a session is refused; never one person's counts.
Kept 90 days (to confirm by the owner).

## 4. What the server does alone today, and what becomes of it

| Today | Becomes |
|---|---|
| an outside Nostr message is opened on arrival | it waits, encrypted, until a session of the member asks (ENC-104a) |
| a member's e-mail is posted in a channel signed as them | posted by the belfry, naming them; signed as them only with their setting on, and then by a standing permission of theirs, logged as such (ENC-104b) |
| an accepted applicant's charter ticks and first profile are signed for them | signed by their own session when they tick, or at their first session |
| a request, a comment or an order signed as the person behind a website form | with the website session's or the applicant key's own signed call (§2) |
| profile changes that follow a username change, a nip05 move | in the call the member made; a move of the whole belfry waits for each member's next session |
| a member's answer to an outside Nostr person is signed as them by the server | the answer carries the session's proof, or the device signs it over NIP-46 |
| members' outside addresses (kinds 0, 10050, 10002) published when outside messages are turned on | at each member's first session after |
| a file sent through a drop box, reposted as the signed-in sender | with the drop box session's own call, else by the belfry, naming them |
| profiles republished in a loop (core.py, setup.py) | at each member's next session |
| usernames.py, welcome.py, applyverified.py | with the call the person just made, as a proof |
| an edit made through the link in a thread author's e-mail is signed as them | the author's session, else the belfry, naming them |
| agents the belfry runs | they have their own keys and are the belfry's own: the runner is their session |

To check one by one while building; a place not in this table is brought to the lead.

## 5. Reading by identity

- An account's list (8570) gains its identity with a NEW marker: `["device", <account key>, "identity"]`, for
  every member and guest. Not `self`: every released reader (web, Android, iPhone, server) refuses a list
  where `self` is not alone, so nobody could write to anybody the day it appeared. They skip a marker they
  don't know. It also tells the lock "the belfry keeps a key" apart from an account that holds its own.
  Senders that know it wrap conversation keys for it too.
- Until everybody's app knows it: a message from an old app isn't readable by a new session, and old apps
  refuse a seal signed by an identity, so devices go on sealing with their device key.
- A new session asks the signer to open what was wrapped for the identity (narrow methods: open an
  envelope entry, open a pack, seal, wrap; never a general decrypt for outside apps).
- The lock says who could read: "Your belfry keeps a key that can open this. It uses it only when you
  ask, from a session you opened."
- **High security** (ENC-108): a private group made with "Only our devices": its key is never wrapped for
  an identity; today's device rules hold there. It is chosen when the group is made and never changes.
  A conversation between two members can be started that way too. (Proposal, §8: conversations that were
  made for devices only count as high security.)
- **Conversations that exist when this is switched on**: to confirm by the owner (§8).

## 6. An event's hosts (replaces parts of event-applications.md §5 and §6)

- The hosts' group keeps its key pair `G`, the address people write to. `Gs` is wrapped for each host's
  **identity key**, never for devices: no host's device is named or counted anywhere.
- The maker of `G` is a host's account; its announcement is signed by that account. Device labels are no
  longer needed for announcements; messages keep them until the web and the phones no longer read them.
- `G` changes when a host is added or removed, and every 30 days. A host's new device changes nothing.
  (Added too: with the same `G` a newcomer would open every earlier application, which ENC-110 leaves to
  the hosts.) A host's session makes it (ENC-103): until one opens, the newcomer reads nothing new and,
  after 37 days, new applicants are held; the belfry then asks the hosts by e-mail.
- Readers still check that the maker is a host by the relay's member list, and the announcement keeps
  `n`, `prev` and the 37-day limit, the only bound on serving an older `G`.
- **A new co-host** reads what comes after they joined. The hosts already there see "Share the earlier applications
  with Lina?" (Share · Not now); Share wraps the earlier keys for the current `G`, keeping each key's own
  `prev-thread` tag.
- An applicant's thread key `T` is wrapped for `G` and for the applicant's identity, so they too get their
  application back by signing in.
- Lost devices are no longer a case: Android's proposals A and B are not needed.

## 7. Order

1. The signer: website and drop-box sessions become connections like the others (today only the server
   knows them); proof with every use, the log, no more export; the server's places moved over, one by
   one, the old way refused at the end. votc first.
2. The members' view of the log.
3. Applications by identity (§6): web and the websites' library, then the phones.
4. Reading by identity for conversations and groups: first every reader that knows `identity` is released
   and installed (server, web, iPhone, Android), then the server writes it, per belfry. High security
   with it.

## 8. To confirm by the owner

- Existing private conversations of people who use a phone app were promised "only your devices". Proposal:
  they stay as they are, with their double lock; new ones follow the default.
- How long the log is kept (proposal: 90 days).

## 9. The addresses that may use a key over the API (first step)

Only for callers with no NIP-46 session: website and drop-box sessions, and someone whose code was just
checked. Everything else goes over NIP-46, or the belfry signs as itself.

| Address | Signs | Its reader |
|---|---|---|
| `POST /site/groups/<group>/events` | 8571, 8572, 28572 | tags and content are in the body |
| `POST /events/<link>/chat` | 9 | from the text |
| `POST /requests/<ref>/comments`, `/edit`, `/react` | 1111, 1010, 7 | from the text |
| `POST /site/profile` | 0, 30078 `belfry:profile` | the body must carry the whole event: today the server merges it with the relay's copy |
| `POST /events/<link>/edit`, `PUT /events/<link>/questions` | 31923, 30168 | the whole event in the body, as above |
| `POST /events/<d>/apply/verify`, `POST /apply/verify` | the new account's 0 and its charter ticks | the session is born in this call: the signer first binds the code's key, then takes the same call as the proof |

To look at while building: `apps.py` publish; and what a waiting applicant writes under their request
(`/apply/comment`, ONB-86), which is in use today and has no session of a member: either the applicant's
key becomes a connection of that account, or the belfry posts it, naming them.
