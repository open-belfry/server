# Answers for the hosts only (EV-66, EV-67)

Status: **proposal** (2026-12-09), nothing built. Rules: `docs/requirements/events.md` EV-66,
EV-67. Encryption: `docs/encrypted.md` (format 3), which this reuses without changing it.

First use: the Open Source Kids Village family registration on opensourcevillage.org. Parents
must be able to give the number of kids, their ages and photo consent without anyone but the
event's hosts being able to read it: not the other families in the event's group, not the
stewards who are not hosts, not the belfry or the relay operator.

## 1. In one page

- Every event that asks private questions has a **hosts' group**: a private group of its hosts
  (`ev-<d>-hosts`), made by the belfry when the first private question is saved and kept after
  the event (EV-67). Its members are the event's hosts and co-hosts; the belfry adds and
  removes them as the event's hosts change. Families are never in it.
- Like every private group it has a **group key** (`docs/encrypted.md` §5): a key pair made by a
  host's device, its secret given to every host's device, never to the belfry.
- **The event publishes the group key's public half** `K`, signed by a host:
  `["hosts_key", <K>, <hosts' group id>]` on the event (31923). That is the only thing an
  applicant needs.
- The applicant's own client (the chat app, the website's page in the browser, any app) encrypts
  the private answers **for `K`**, with a one-time key, and puts the result in the join request
  (the 9021) it sends. The belfry and the relays carry it and can never read it (EV-67).
- Hosts' apps open it with the group's secret, exactly as they open a message of the group.

## 2. The event: `hosts_key`

```
["hosts_key", <K: 32-byte x-only hex>, <hosts' group id>]
```

On the event's latest version (31923), at most one. Written by a host's app:
- when the event first gets a private question (after the hosts' group has its first key);
- when the hosts' group gets a new key because its **members** changed (a host added or
  removed, a host's device list changed). Not every 30 days: the 30-day renewal of
  `docs/encrypted.md` §5 does not apply to this group's published key, so a form already open
  in a browser stays valid. A host's device keeps every `k` it ever held for the group, so
  answers sealed for an older `K` stay readable.

Who may be trusted for `K`: the event's own signature. The belfry also shows it in
`GET /events/<link>` as `"hosts_key": {"key", "group"}` (null when none), read from the event,
never made by the belfry.

## 3. A question

A ticket's questions, on the ticket (30402), one tag each, in order:

```
["question", <id: [a-z0-9_]{1,24}>, <text>, <who: "all" | "hosts">, <type>?]
```

`type`: `text` (default), `number`, `yes_no`. The existing `prompt` tag stays, read as one
`text` question for all. A `hosts` question on an event with no `hosts_key` is not shown to
applicants (the apps tell the host "the hosts' key is being set up").

## 4. The join request

The 9021 is unchanged for questions for all: their answers are the `content`, as today
(`<question>: <answer>` lines when there are several). The answers for the hosts go in one tag:

```
["sealed", <K>, <E: the one-time public key>, <nip44(conv(e, K), plaintext)>]
```

`e` is a key made for this one request and forgotten right after. `plaintext` is JSON:

```json
{"v": 1, "event": "<d>", "ticket": "<d>:<id>", "by": "<the applicant's account pubkey>",
 "answers": {"kids": "2", "ages": "7, 10", "photos": "yes"}}
```

Hosts' apps accept the answers only when `event`, `ticket` and `by` match the 9021 that carries
them (`by` = the 9021's `pubkey`), so a sealed tag copied into someone else's request is refused.
At most 4000 bytes of plaintext. One `sealed` tag per request.

Opening (any holder of `k` for `K`): `nip44_decrypt(conv(k, E), payload)`. No seal and no device
list are involved: the applicant is not a member of the hosts' group, and the request is signed
by the applicant's account already.

## 5. Where it goes

The 9021 goes to the event's group, as today: the belfry, the hosts' apps and the guest list
read applications there. Its `content` holds only the answers for all; the `sealed` tag is
opaque to everyone else in the group.

## 6. From a website

`POST /events/<d>/apply` by a site session (`docs/website-accounts.md` §5): `{"ticket",
"answer"?, "sealed"?: [<K>, <E>, <payload>]}`. The page encrypts in the browser with the
`hosts_key` of `GET /events/<link>` and the account's pubkey of `GET /site/me`; the belfry
checks the shape (`K` = the event's `hosts_key`, `E` a valid key, payload at most 6000
characters) and has the signer sign the 9021 with the tag as given. It never sees the answers.

## 7. Hosts' apps

- The guest list shows each application's private answers, opened on the device, under the
  public ones; "Answers for the hosts" with a lock. A request whose `sealed` can't be opened on
  this device: "Can't be read on this device", as for a group message.
- The event form: a question has a switch "Only the hosts see the answers".
- The first host's app that finds a private question and no `hosts_key` makes the hosts' group
  key (as for any private group) and republishes the event with the tag.

## 8. What it protects, said plainly

- Nobody but the hosts' devices can read the private answers: not the other families, not
  stewards who are not hosts, not the belfry, not the relay operators, not a later host who was
  added after the answer was sent (they get keys made after they joined; to show them older
  answers a host's device shares the old `k`, `docs/encrypted.md` §7).
- A dishonest belfry could add a device to a host's list and so receive the next group key, as
  for any private group (`docs/encrypted.md` §1). Every device of that host shows the addition.
- The belfry sees who applied, when, and roughly how long the private answers are.
- A website page could be changed to send the answers elsewhere before encrypting them: the
  website's own code is trusted with the answers, as any client is.

## 9. Open points

1. The hosts' group, or a named stewards' group (e.g. `pod-kids-village-stewards`) as the
   readers, chosen per event?
2. Applying until the event's end, or up to two days after (EV-67)?
3. Guests in the hosts' group (`docs/encrypted.md` §25): a guest co-host gets no entry, so they
   can't read the answers until guests can hold group keys.
