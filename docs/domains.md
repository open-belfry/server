# Several domains for one belfry

Owner, 2026-12-03: "Add in the settings of the belfry the ability to add multiples domain name …
with the .org becoming the primary and .com redirecting to .org and .sh staying as is in
parallel". Requirements SRV-55 to SRV-59.

A belfry has one domain today, `BELFRY_DOMAIN`: every service has a host under it. This document
is the plan for holding several, in four steps. **Only step 1 is built.**

Code: `services/onboarding/belfry_onboarding/domainrules.py` (the rules: names, the proxy's
file, the DNS check; standard library only, also run on the host), `domains.py` (the API),
`infra/scripts/belfry` (`belfry domains`, `write_domains`), `infra/proxy/Caddyfile` (the import).
Tests: `tests/test_domains.py`.

## Roles

| Role | What it means | State |
|---|---|---|
| **Primary** | Exactly one: `BELFRY_DOMAIN`. The name in links, members' addresses (`name@domain`), mail From, new sessions. | as before |
| **Redirects** | Every page goes to the primary. Nothing else works there: no relay, no signer, no files, no mail, no API. | **built (step 1)** |
| **Still answers** | An older name of the same belfry: pages redirect to the primary; apps, relays, the signer, files and incoming mail keep working on it. | LATER (step 2), not built |

Steps 3 (switching the primary: the .org takes over from the .sh, which then "still answers")
and 4 (the apps follow a move by themselves) are LATER and not built. Until step 2 exists, a
belfry's old name cannot be given a role: there is no way yet to keep it working next to a new
primary. An old name must never stop answering by itself (SRV-59).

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

`"domains": {"primary": "<domain>", "redirects": ["…"]}` (the applied setting). `domain` and
everything else are unchanged.

## Mail on the other domains (built)

Incoming mail for `name@D`, D any of the belfry's other domains, is delivered as `name@<primary>`
(`mail.domains_in`, `mail.resolve`): members, channels, aliases and postmaster alike. Nothing is
set per address. D receives once it has an MX record naming the primary's mail host
(`D MX 10 <primary>.`; the mail front's certificate is the primary's, which is the name the MX
gives). Mail members send still leaves from `name@<primary>`.

## What steps 2 and 3 will have to change (not built)

The primary is assumed in many places as the only name: the NIP-98 URL check, the relays' AUTH
URL, CORS, the signer's own hosts, cookies with `Domain=`, mail (MX, DKIM, From, the addresses
the mail server accepts), NIP-05, universal links of the phone apps, the status-list and issuer
URLs in passes. Step 2 makes each of them accept the names that "still answer"; step 3 changes
which one is written into new links.
