# Several domains for one belfry

Owner, 2026-12-03: "Add in the settings of the belfry the ability to add multiples domain name …
with the .org becoming the primary and .com redirecting to .org and .sh staying as is in
parallel". Requirements SRV-55 to SRV-59.

A belfry has one primary domain, `BELFRY_DOMAIN`: every service has a host under it. It can
hold others. Built: domains that **redirect** (step 1), domains that **also answer** (step 2,
older names) and **the primary switch** (step 3: the belfry moves to a new name). Not built:
the apps following a move by themselves (step 4), and giving a domain the "also answers" role
from the console (it is a command on the server).

Code: `services/onboarding/belfry_onboarding/domainrules.py` (the rules: names, the proxy's
file, the DNS check; standard library only, also run on the host), `domains.py` (the API),
`infra/scripts/belfry` (`belfry domains`, `write_domains`), `infra/proxy/Caddyfile` (the import).
Tests: `tests/test_domains.py`.

## Roles

| Role | What it means | State |
|---|---|---|
| **Primary** | Exactly one: `BELFRY_DOMAIN`. The name in links, members' addresses (`name@domain`), mail From, new sessions. | as before |
| **Redirects** | Every page goes to the primary. Nothing else works there: no relay, no signer, no files, no mail, no API. | **built (step 1)** |
| **Also answers** | An older name of the same belfry: pages redirect to the primary; apps, relays, the signer, files and incoming mail keep working on it. | **built** (`ALSO_DOMAINS`; set on the server) |

An old name must never stop answering by itself (SRV-59): the switch below puts it among the
names that also answer. Step 4 (the apps follow a move by themselves: they read `moved` in
belfry.json) is LATER on the apps' side; the server already says it.

## Step 1: domains that redirect

For a redirect domain D of the primary P, four hosts answer, each with its own certificate, and
nothing else under D does:

| Host | Goes to |
|---|---|
| `D`, `www.D` | `https://P{uri}` |
| `chat.D` | `https://chat.P{uri}` |
| `belfry.D` | `https://belfry.P{uri}` |

Path and query are kept. The redirect is **302**, temporary: a domain's role may change (step
2), and browsers keep a permanent redirect for good.

### The setting

`REDIRECT_DOMAINS` in `infra/.env`: names separated by spaces (commas are accepted). Set through
`belfry config` as `BELFRY_REDIRECT_DOMAINS` (empty: none), by `belfry domains add|remove`, or by
the API below, which hands it to the host like an added app (the setup folder's `pending.env`,
then `belfry setup-apply`). `belfry setup-reset` puts it back with the other settings a first
admin changed.

A name is accepted when it is a plain lowercase domain name (letters, digits, dashes, at least
one dot, a letter-only or `xn--` last label; no scheme, path, port or address) and is not:

| Reason key | Refused because |
|---|---|
| `format` | not a plain domain name |
| `primary` | it is the primary |
| `under_primary` | it is under the primary (those hosts are the belfry's services) |
| `overlap` | one of its four hosts is another redirect domain's (`chat.example.com` next to `example.com`), or the primary itself |
| `nested` | it sits under, or over, a domain that also answers |
| `duplicate` | listed already |
| `limit` | there are ten already |

`belfry config` refuses a setting with such a name. The service and `belfry apply` never fail on
a hand-edited `.env`: the service leaves the bad names out, apply writes no redirects and warns.

### The proxy

`belfry apply` writes `infra/data/apps/_domains/redirects.caddy` (in the proxy:
`/srv/apps/_domains/`, the mount the installed apps already use) from the setting, before the
proxy starts or reloads, and the Caddyfile imports `/srv/apps/_domains/*.caddy` at its top
level. No names: no file, and the import matches nothing (Caddy logs a warning, no error). The
file is a fixed template filled with checked names. When the proxy is running, apply then asks
it to validate its configuration; if that fails with the file and passes without, the file is
put aside as `redirects.caddy.refused` and apply warns.

Removing a domain removes its blocks at the next apply; its certificates stay in Caddy's storage
unused.

Certificates: Caddy asks for one per host once the name's DNS points at the box, and keeps
retrying quietly for a host whose DNS does not (a domain without the `*` record gets its apex
only; `www.`, `chat.` and `belfry.` follow when the record is set).

Behind the host's nginx (`install.sh --nginx`): TLS for any name reaches the proxy (the stream
map's `default`), so the redirects and their certificates (TLS-ALPN challenge) work. Plain
`http://D` is answered by nginx's port-80 server for the belfry only when that server is the
box's default one (it is when the belfry is the only site); on a server shared with another
site, `http://D` may land on that site. `https://D` is not affected. Not changed here: the
nginx files are written by install.sh as root, `belfry apply` does not run as root.

### DNS: a domain is accepted only when it points here

`domainrules.check(name, primary)` asks DNS (A and AAAA, 5 seconds at most, off the event loop)
for the primary, the name and `chat.<name>`:

- `points_here`: the name has at least one address and every address it has is one of the
  primary's;
- `not_yet`: anything else, with `records`: the primary's A and AAAA values, each for `@` (the
  domain itself) and `*` (every name under it);
- `unknown`: DNS could not be asked, or the primary itself has no address.

`wildcard` says whether `chat.<name>` points here too. A domain is added when its apex points
here; a missing wildcard does not refuse it (the list shows it).

### API

`belfry.<domain>/api/v1/domains`, NIP-98, the belfry's admins only (403 `not_admin`).

- `GET /domains` → `{"primary", "domains": [{"name", "role": "primary" | "redirect", "dns",
  "wildcard", "records" (only when `not_yet`), "ready", "pending"?: "add" | "remove"}]}`.
  `ready`: the name is in the applied setting and `https://<name>/` answers a redirect to the
  primary (asked from the service, 4 s, kept 60 s). `pending`: asked, and the host has not
  applied it yet (remembered for an hour at most).
- `POST /domains {"add": "<name>", "role": "redirect"}` → 202 `{"queued": true, …the list}`.
  422 `invalid` with `reason` (a key of the table above, or `role`), 409 `exists`, 409 `limit`,
  409 `dns` with `records`, 503 `dns_unknown`, 409 `unsupported` (no setup folder).
- `POST /domains {"remove": "<name>"}` → 202 the same; 409 `primary`, 404 `not_found`.
- `POST /domains {"check": "<name>"}` → `{"name", "dns", "wildcard", "records"?}`; changes
  nothing. Only a plain domain name is ever looked up (422 `invalid` otherwise).

Answers carry fixed words chosen by key, never the text that was sent.

### The console page

`belfry.<domain>/domains` (`domainsconsole.py`, tests `tests/test_domains_console.py`), for the
belfry's admins, reached from Setup (row "Domains", after Homepage). Built to the boards
`console/domains-*`. It calls the functions above; nothing is decided in the page.

| Address | Shows |
|---|---|
| `/domains` | the list: the primary, the redirects, each with its state |
| `/domains/add` | the form. "Redirects" only; "Also answers" is shown greyed (LATER) |
| `/domains/<name>` | the primary's page (DNS, certificate, mail) or a working redirect's (what it does, DNS, certificate, added by) |
| `/domains/<name>/check` | a redirect on its way: `notyet` (the records to set, Check again, Remove it), `checking` (asked, the server is applying it), `cert` (applied, `https://<name>/` does not answer yet), `ready` |
| `/domains/<name>/remove` | asks first, and says what stops working |
| `/domains/<name>/status` | JSON `{"state"}` for the check page's script |

- A name whose DNS does not point here yet is **kept waiting** (`domains.ask`,
  `domains-waiting.json` in the setup folder) so the page can show the records and check again.
  It is in no setting and nothing answers for it; the API's `add` still refuses it (409 `dns`).
- Forms work without script: POST, redirect, and a fixed message picked by key in the signed
  flash cookie. Every POST needs the console session's csrf and the console's own origin.
- No page shows text from its address: a name in a path is looked up in the belfry's list, and
  one that is not there gets the list back with "That domain isn't on the list."
- Script only adds: while a domain is `checking` or `cert` the check page asks `/status` every
  5 s and reloads when the state changes (without script: a 10 s refresh); on `notyet` it sends
  "Check again" by itself every 10 minutes **while the page is open** (there is no timer on the
  server, and nobody is told when the page is closed); the Copy buttons.
- The primary's mail rows say only what the belfry knows: "Receives mail" from the mail check
  of the status page (not checked / yes / failing), "Can send mail" from the mail settings
  (provider and sender; the belfry cannot tell whether the provider verified the domain).

### On the server

```
belfry domains                       the primary and the redirects
belfry domains add NAME [--no-check] check the name and its DNS, then config + apply
belfry domains remove NAME
```

### belfry.json

`"domains": {"primary": "<domain>", "redirects": ["…"], "also": ["…"]}` (the applied settings).
`domain` and everything else are the primary's. Asked through an older name, the document also
has `"moved": {"from": "<that name>", "to": "<domain>"}`.

## Mail on the other domains (built)

Incoming mail for `name@D`, D any of the belfry's other domains, is delivered as `name@<primary>`
(`mail.domains_in`, `mail.resolve`): members, channels, aliases and postmaster alike. Nothing is
set per address. D receives once it has an MX record naming the primary's mail host
(`D MX 10 <primary>.`; the mail front's certificate is the primary's, which is the name the MX
gives). Mail members send still leaves from `name@<primary>`.

## Domains that also answer (older names)

`ALSO_DOMAINS` in `infra/.env`: at most three names, checked like the others; every host under
such a name is the belfry's, so none of the belfry's names may sit under another (`nested`).
Tests: `tests/test_domains_switch.py`.

```
belfry domains add NAME --also [--no-check]     NAME's DNS must point here, apex and *
belfry domains role NAME also|redirect
belfry domains remove NAME
belfry domains hosts [NAME]                     every host that asks for a certificate
```

The console lists such a name ("Also answers", with "N sessions still use it") and shows its
page (boards `console/domains-after`, `domains-detail-still`); it does not add, change or
remove one: the Add form's "Also answers" stays greyed, the API's `role` is `redirect` only
(422 `role`), and removing one answers 409 `also`. The detail page names the commands instead
of showing buttons. Its "Can send mail" row says what is true ("As <primary>": mail written
from the old name leaves from the new one), which is not the board's "Yes".

### The proxy: a shim, nothing routed twice

For an older name O of the primary P, `belfry apply` adds site blocks to the same generated file
(`domainrules.caddy`), one per host, each with its own certificate (a host whose certificate
fails does not hold the others back; no block mixes names of two domains):

| Host of O | Pages | Passed on (machines) |
|---|---|---|
| `O` | → `https://P{uri}` | `/.well-known/*` (nostr.json, belfry.json) |
| `www.O` | → `https://P{uri}` | |
| `chat.O` | **none redirect** | everything: the chat keeps being served on `chat.O` (below) |
| `belfry.O` | → `https://belfry.P{uri}` | `/api/*`, `/o/*` (mail pictures), `/hooks/*` (Stripe), `/skills/*`, `/skill.md`, `/agents.md`, `/invite/<token>.md`, `/.well-known/*` |
| `pass.O` | → `https://pass.P{uri}` | the same, and `/status/*`, `/vct/*` |
| `apps.O` | → `https://apps.P{uri}` | `/api/oauth/*`, `/api/auth/oidc/logout`, `/api/nostr` (apps that sign in or sign over HTTP) |
| `preview.O`, `login.O` | → the same host of P | |
| `relay.O`, `groups-relay.O`, `bunker.O`, `blossom.O`, `git.O`, `mint.O` | | everything |
| `push.O` | | everything; only with `PUSH_GATEWAY=1` |

Not generated: the hosts of services a belfry in Belfry mode does not run (shop., wallet.,
calendar., vote., people., market., photos., programme., groups.) and issuer. / verifier. (see
"Not handled").

"Passed on" is `reverse_proxy https://127.0.0.1:{$CADDY_HTTPS_PORT:443}` with `Host` and the TLS
server name set to the primary's host: the request goes back into the proxy and through that
host's own site block (its limits, closed paths and upstream). The certificate is the proxy's
own and the connection never leaves the container, so its name is given and not checked. HTTP/1.1,
so WebSockets pass. Behind the host's nginx the port is 8443; its PROXY-protocol wrapper lets a
loopback connection without a header through (tried). The service behind sees
`Host: x.P` and `X-Forwarded-Host: x.O` (with the port when it is not 443). A request for `x.O`
is only ever handed on as `x.P`: nothing loops. Closed paths stay closed: no admin-only or
internal path is among the machine paths (the second hop comes from the loopback, which the
admin network allows).

**`chat.O` keeps serving the chat** (lead, 2026-12-03): a browser's session and its device key
for encrypted conversations live in that origin; a redirect would leave them behind for good.
The whole host is passed on to `chat.P`'s site: the page, `/assets`, the service worker,
`/g/`, `/join/`, `/login/`, `/events/`, `/u/` (their redirects are relative: they stay on
`chat.O`), `/theme/*`, the phone apps' link files. The chat there takes its hosts from its own
host (`belfry.O`, `relay.O`, …: all passed on) and may take the primary's from belfry.json, so
the shim widens the answer's Content-Security-Policy: `connect-src 'self'` becomes
`connect-src 'self' https://*.O wss://*.O https://O`, followed by everything the primary's
policy had. A `Location` naming `https://chat.P/` would be rewritten to `chat.O` (none is sent
today). On the service's side the chat of an older name is the chat (`apps.home_uri`: approved
as the belfry's own, its sessions are chat sessions and devices), and a passkey belongs to the
name it was made under (`passkeys.rp_id`: the older name for a request that came in through
it). People on `chat.O` are not moved by themselves: links and mails lead to `chat.P`.

`X-Forwarded-Host` is used for one thing: picking among the belfry's own configured names
(`domains.arrived`). A header naming anything else is as if it were not there.

### What the service accepts under an older name

| What | Where | Behaviour |
|---|---|---|
| NIP-98 URLs | `holder_invites.authenticate`, `wallet_tokens` (`domains.same`) | the URL may be the endpoint's on any older name; a redirect domain's or another site's is refused |
| Outside apps (remote signer, HTTP signing) | `remoteapps.own_hosts`; the signer's `SIGNER_OWN_*_HOSTS` lists, written into `.env` as `SIGNER_ALSO_*` at every apply | never a NIP-98, NIP-42 or Blossom signature for the belfry's hosts on any of its domains (no Rust change: the hosts are listed) |
| Sign-in by address | `sessions.domains` (POST /session), `applyverified.own_address` (login), `agentrequests`, `mailalias.clean` | `name@O` is `name@P` |
| NIP-05 | `/.well-known/nostr.json` (the onboarding service; it never looks at the host) | answered the same on O; existing profiles keep `name@O` and verify; new and changed ones say `name@P` |
| Mail in | `mail.domains_in`, `mail.resolve` | `name@O` is the same mailbox |
| Mail out | `mail.outgoing` (`mail.home_address`) | a member's mail from `name@O` is theirs, and leaves as `name@P` (envelope, From, Message-ID) |
| Forwarding guards | `mailforward._domains` | O is "this belfry" for the loop guards |
| Files | `blossom.authorize`, `website._blossom_hosts` | an authorisation naming `blossom.O` is accepted; old addresses are still "own" |
| Stored addresses | `sales._own_url`, `ticketsales`, `webthreads._own_page`, `apps.chat_names` | a checkout or page address kept from before, and sessions named `chat.O · …`, are still the belfry's |
| CORS | `discovery.allowed_origin` | `https://chat.O` (the chat served there) |
| belfry.json | `discovery` | `domains.also`; `"moved": {"from": "O", "to": "P"}` only in the answer asked through O |
| Notifications | `push.for_device`, register table `push_domains` | a device is told `domain` and `url` under the name it registered at (stamped at start for devices from before; the oldest older name once the belfry has moved) |
| Who still uses it | `domains.note_use`, register table `domain_seen` | one row per signing key and older name, the last day it made an accepted signed call through it; written at most once a day per key; counted over 30 days |
| STARTTLS | `mailfront.tls_context` | each name its own certificate (SNI); the primary's missing (just moved): the older name's; none: plain SMTP and a look every five minutes |

## The primary switch

```
belfry domains hosts NEW                       the hosts that will ask for a certificate
belfry domains primary NEW [--yes] [--no-check] [--no-backup-check]
belfry domains primary OLD                     the way back (the same code)
```

A rename plus an alias. Refused, in words, unless: NEW is a plain name next to the belfry's
others; its DNS points here for the apex **and** `*` (`--no-check` skips); a backup of the last
24 hours is in `~/belfry-backups` or a `BACKUP_TARGET` folder (`--no-backup-check` skips); the
belfry is in Belfry mode: `REGISTER=belfry`, `SIGNER=belfry`, `PASS_SIGNIN` not `authentik`, no
`OSV_APPS`, no `EXTRA_APPS`. It prints what changes and what does not, and asks for NEW typed
back (`--yes` skips). Then it writes the settings, records the move
(`infra/data/setup/domains-switch.json`: from, to, at, by, history), and runs `belfry apply`
(not with `BELFRY_NO_APPLY=1`).

`belfry config` still refuses a changed `BELFRY_DOMAIN` (it names this command).

### Where the name is stored, and what the switch does

| Thing | Where the name is | The switch |
|---|---|---|
| Every site of the proxy | `BELFRY_DOMAIN` (the proxy's environment) | set to NEW; the proxy starts again and asks for one certificate per host (26: `belfry domains hosts NEW`). OLD's certificates stay in Caddy's storage and keep being renewed for the shim's hosts |
| Public addresses of the services | `.env`: `SITE_URL`, `CONSOLE_URL`, `ONBOARDING_PUBLIC_URL`, `NIP05_DOMAIN`, `COMMUNITY_RELAY_URL`, `GROUPS_RELAY_URL`, `BUNKER_PUBLIC_RELAYS`, `BLOSSOM_PUBLIC_DOMAIN`, `BLOSSOM_PUBLIC_URL`, `CHAT_PUBLIC_URL`, `GIT_DOMAIN`, `GIT_PUBLIC_URL`, `MINT_PUBLIC_URL`, `KEYCAST_*`, `ISSUER_*`, `VERIFIER_*`, `STATUS_LIST_URL`, the OSV apps' `*_PUBLIC_URL` | written again for NEW by `infra/scripts/prod-env.sh`, as install.sh does |
| The other domains | `ALSO_DOMAINS`, `REDIRECT_DOMAINS` | OLD goes first into `ALSO_DOMAINS`; NEW leaves both lists |
| The signer's own hosts | `SIGNER_OWN_DOMAIN` (from `NIP05_DOMAIN`), `SIGNER_ALSO_*` | NEW; OLD's hosts listed (every apply) |
| New sessions' bunker URL | `BUNKER_PUBLIC_RELAYS` | `wss://bunker.NEW`; stored URLs name `bunker.OLD` and go through the shim |
| The bunker relay's own URL | `RELAY_URL` of keycast-relay (= `BUNKER_PUBLIC_RELAYS`) | NEW. It refuses a NIP-42 AUTH for another URL: see "Not verified" |
| The community relay | nothing (rnostr takes an AUTH for any host; its info lines carry the community's name only) | nothing |
| The groups relay | `GROUPS_RELAY_URL` → `host` in the config its entrypoint writes at every start; the schema (`osv_groups`), the relay's key and the data do not carry it | `groups-relay.NEW`; for `groups-relay.OLD` it takes the expected AUTH URL from `X-Forwarded-Host` (tried on belfry.sh) |
| The file server | `BLOSSOM_PUBLIC_DOMAIN` (`publicDomain`), `BLOSSOM_HOSTS` | NEW for new uploads; old addresses answer through the shim |
| The git server | `GIT_DOMAIN`, `GIT_PUBLIC_URL` | NEW; `git.OLD` is passed on. See "Not verified" |
| Mail sender | `MAIL_FROM` | `x@OLD` becomes `x@NEW` (said, and the provider must have NEW verified first); any other address is kept |
| Mail in | `NIP05_DOMAIN` and `ALSO_DOMAINS` of mail-in and the service | both names' mail is accepted; certificates by SNI |
| The push gateway (only `PUSH_GATEWAY=1`) | `PUBLIC_URL` of the gateway | **kept**: `PUSH_PUBLIC_URL=https://push.OLD` is written, because every belfry and every released app signs for that address; `push.OLD` is passed on for good |
| The gateway other belfries call | `PUSH_GATEWAY_URL` (default `https://push.belfry.sh` in docker-compose.yml) | not touched |
| ACME account e-mail | `ACME_EMAIL` | not touched (an address, not a host; listed when it names OLD) |
| Anything else in `.env` that names OLD | e.g. `API_CORS_ORIGINS`, `HOMEPAGE=https://…` | not touched; the command lists the keys |
| Setup folder | `first-admin.json`, `version.json`, `status.json`, `mounts.json` hold nothing the belfry routes by; `mailcheck.json` / `mailcheck-target.json` hold the domain | the service writes the mail check's files again at its next round; `domains-switch.json` is new |
| systemd units | none carries the domain (paths only) | nothing |
| The host's nginx (`install.sh --nginx`) | `/etc/nginx/stream.d/belfry.conf`, `sites-available/belfry`, written as root | not touched: TLS for NEW reaches the proxy through the map's `default`; said by the command |
| The website (nsite), the theme, installed apps | none (the chat reads its domain from its host) | nothing |
| The register | members' e-mail addresses and their mailboxes do not change; `belfry.mail_alias*`, sales and page settings may hold OLD addresses | nothing: they are still accepted as the belfry's own |
| Profiles (kind 0 `nip05`) | on the relay | nothing by itself: `python -m belfry_onboarding nip05-move [--dry-run]` |

### DNS and mail records

- NEW: `A`/`AAAA` for `@` and `*` → the box; `MX 10 NEW.`; the mail provider's records for
  sending (SPF / DKIM / its return path) **before** the switch when `MAIL_FROM` is at OLD.
- OLD: unchanged. Its `MX` may keep naming OLD's own host (the mail front answers that name with
  OLD's certificate) or name NEW.

### For people

- Phones: stay signed in. The apps keep calling OLD's hosts; notifications keep naming OLD.
  Links to `chat.NEW` open in the browser until an app release claims that host.
- Browsers: `chat.OLD` keeps working as it is, signed in, with its device key. Links,
  invitations and mails lead to `chat.NEW`, another origin: someone who opens one signs in there
  (the e-mail code) and that browser is a new device there. The console and the website of OLD
  redirect.
- Passkeys were made for OLD (`passkeys.rp_id`): they keep working on `chat.OLD` and do not
  work on NEW. How many there are,
  before a move (in the onboarding container):
  `python -c "from belfry_onboarding.settings import Settings; from belfry_onboarding.app import build_services; print(len(build_services(Settings()).odoo.search_read('belfry.passkey', [], ['partner_id'])))"`

### Not handled, not verified

- **Wallet passes** (EUDI): the issuer's certificate keeps OLD's name (gen-issuer-pki.sh never
  replaces one), `ISSUER_PUBLIC_URL` and the pass type (`<pass host>/vct/…`) become NEW's.
  Passes issued under OLD are not accepted at NEW's door check. No shim for issuer. / verifier.
- **The bunker relay** answers "Relay URL mismatch" to a NIP-42 AUTH that names another URL
  than its own. Whether a client of `wss://bunker.OLD` is ever asked to AUTH there, and whether
  the relay reads `X-Forwarded-Host`, was not tried.
- **The git server** (ngit-grasp): whether it accepts a NIP-98 or an AUTH for `git.OLD` when it
  runs as `git.NEW`; repository announcements that list `git.OLD` clone addresses.
- **The file server**: whether blossom-server itself compares an upload's `server` tag with its
  `publicDomain` (the gate in front of it accepts `blossom.OLD`).
- Nothing here ran against real apps, relays or Let's Encrypt. The proxy part ran locally with
  Caddy's own CA and echo upstreams, both with and without the PROXY-protocol listener, on a
  stock Caddy with the rate-limit lines taken out of the Caddyfile.
