# Groups relay: zooid

`groups-relay.<domain>` is [zooid](https://gitea.coracle.social/coracle/zooid) (MIT, Go, a
[Khatru](https://gitworkshop.dev/fiatjaf.com/nostrlib) relay with NIP-29 groups), the relay
behind the groups app (Flotilla, `infra/apps/groups`). The community relay (rnostr) has no NIP-29,
which is why Flotilla was ruled out for the chat (docs/NEXT_STEPS.md §3o); this relay sits next to
it rather than replacing it.

| Piece | Where |
| --- | --- |
| Image | `Dockerfile`: clones zooid at `ZOOID_COMMIT` (0.3.0), applies `patches/`, builds the binary; Alpine runtime with `entrypoint.sh`, which renders the one relay config (`/app/config/groups.toml`, on tmpfs) from the environment and the secret files and starts zooid. |
| Storage | Postgres, role and database `zooid` (`postgres/init.sh` on a fresh volume, `bootstrap.sh` on an older one; password `secrets/zooid_db_password`). Backed up with the rest of Postgres. |
| Keys | `secrets/groups_relay_nsec`: the relay's own key (signs the group state events 39000–39002). `secrets/groups_api_nsec`: the onboarding service's key; its pubkey `GROUPS_API_PUBKEY` (gen-secrets) is the relay's owner and the only key on zooid's `API_WHITELIST`. |
| Compose | service `groups-relay` (`--profile app`), host port 3190 locally, none in production; Caddy `groups-relay.<domain>` → `groups-relay:3334`. `GROUPS_RELAY_URL` (`ws://localhost:3190` locally, `wss://groups-relay.<domain>` from `prod-env.sh`) is the Host zooid serves the relay on. |

**Who gets in.** `policy.public_join = false` and `public_read = false`: reading and writing need
NIP-42 AUTH as a member. Members are the pubkeys of active passes, never edited by hand: the
onboarding service (`groups_members.py`) puts them on zooid's member API whenever it syncs the
community relay's whitelist (activation, revoke, expiry, start, `sync-relay`, `reconcile`), and
removes those whose pass closed. A removal neither bans the key nor deletes what it wrote. The
API answers only on the internal host name `groups-relay:3334` (`API_HOST`), which the proxy never
forwards (Caddy passes the public Host on), and only to NIP-98 requests signed by the groups API
key. The same sync copies the members' signed kind-0 profiles from the community relay through
zooid's import API (the groups key is on the community relay's whitelist for that), so group
apps show names and pictures.

**Groups.** Any member may open a group, and its creator administers it: Belfry's patch
`0001-…` adds `[groups] member_create = true` (stock zooid leaves groups to the relay owner). With
it, a relay member may send kind 9007; the author of a group's create event may send that group's
moderation events (9000–9010), is listed in its kind 39001 with those kinds as roles (Flotilla
reads them as the admin's rights) and joins it as a member. Stewards are not yet admins of every
group; the relay owner (the groups API key) is.

**Applications (patch 0004).** `[groups] applicants = true`: any signed-in key may send a NIP-29
join or leave request (9021 / 9022) for a group that exists, and nothing else, even without relay
membership or a guest pass: a Belfry event's guests apply before the belfry knows them
(`services/onboarding/belfry_onboarding/events.py`). The relay owner (the groups API key) may also
hand in such a request signed by someone else. A request from a non-member, or one tagged
`waitlist`, never admits by itself, even in an open group: an admin's 9000 does. At most 20 per
key per hour (in memory). Test: `TestApplicants_*` in `zooid/applicants_test.go`
(`TEST_DATABASE_URL=… go test ./zooid/`, e.g. against `docker run -e POSTGRES_PASSWORD=t -p
55432:5432 postgres:16-alpine`).

**Off.** Blossom (files go to Belfry's Blossom), push (NIP-9a; no push server is run), LiveKit
calls, paid membership, invite claims.

**Changing the patch.** Clone zooid at `ZOOID_COMMIT`, `git am patches/*.patch`, change, commit,
`git format-patch <commit>..HEAD -o patches/`. Its tests need Postgres:
`TEST_DATABASE_URL=postgres://… go test ./zooid/` (the patch adds
`TestGroupStore_CheckWrite_MemberCreate`).

### 0005: a page is short only when nothing readable is left (2026-12-25)

Upstream answers a REQ with the newest N events and then drops those the reader may not see. A page
could come back empty although older readable events exist, so an app that pages until an empty page
stopped too early (a guest, or a member beside busy private groups). With this patch the relay looks
further back until the page is full of readable events or the store has no more. When the database
fails in the middle, the connection is closed: an EOSE would have said "that was all".
Tests: `zooid/readable_test.go` in the patch.

### 0006: a private group stays private (2026-12-27)

ENC-114. For a group whose metadata says `private`, a 9002 without the `private` tag, or with `public`,
is refused ("restricted: a private group stays private"), whoever signs it, the groups key included. The
relay replaces a group's metadata as a whole, so an edit that only leaves the tag out would have opened
the group too. A public group may still become private. Tests: `zooid/private_test.go` in the patch.

### 0007: an encrypted group takes nothing people could read (2026-12-31)

On encryption format 3 (`ENCRYPTED_FORMAT=3`, rendered as `[groups] encrypted_private`) a group whose metadata
says `private` takes only the encryption's own kinds (8571, 8572, 28572) and what the relay or the belfry has to
read: membership and metadata (9000, 9001, 9002, 9005, 9007, 9008, 9021, 9022), a deletion without words (5), the
belfry's labels and a member's vouch (1985), the inbox setting and the read mark (30078). The one list is
`encryptedGroupKinds` in `zooid/encrypted.go`. Everything else is refused, whoever signs it: "restricted: this
group is encrypted". An event with several `h` tags is refused when any of them names a private group.

Known limits: an event without any `h` (a hand-made reaction with only `e`) belongs to no group and passes; the
answer in a 9021 and the words of a vouch stay readable; the import API (groups key only) isn't checked. Off on
format 1: `infra/scripts/smoke.sh` writes readable messages in a private group (`agentcheck.py`) and fails with it on.
Tests: `zooid/encrypted_test.go` in the patch.
