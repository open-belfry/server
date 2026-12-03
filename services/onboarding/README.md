# Belfry onboarding service

The belfry's own register of people, passes and invites (`register.py`, one SQLite file), and the
glue between it, Authentik (login), the signer (Keycast or Belfry's own), the community relay, the
token mint and the walt.id issuer and verifier. It opens a membership or a sold pass as a working
pass, closes passes on revocation or expiry, and serves the participant-facing
pages around the pass: the claim page (pass into the wallet), the tokens page, the pass on the
phone, the door check, the steward pages and the bridge that lets participants sign in with
their pass.

Its state lives in the register (`belfry.pass`, `res.partner`, `belfry.invite`, …: the Odoo model
names it kept). Python 3.12, FastAPI.

## Layout

| Path | What |
| --- | --- |
| `belfry_onboarding/settings.py` | configuration from the environment |
| `belfry_onboarding/register.py` | the register: people, passes, invites and the rest, in one SQLite file |
| `belfry_onboarding/core.py` | activation, revocation, reactivation, `reconcile`, `expire`, sign-in links, tokens, key changes, `restore-keys` |
| `belfry_onboarding/app.py` | HTTP routes |
| `belfry_onboarding/clients/` | Odoo (JSON-RPC, for `register-import` only), Authentik and Keycast (REST), the mint (Cashu), Issuer2 and Verifier2 |
| `belfry_onboarding/claim.py` | claim page and offers, tokens page, status list, door, the landing page, shared HTML |
| `belfry_onboarding/credentials.py` | the pass claims, Token Status List, type metadata, reading a verified presentation |
| `belfry_onboarding/bridge.py` | sign-in with the pass: an OIDC provider over Verifier2 (`../../docs/pass-sign-in.md`) |
| `belfry_onboarding/mypass.py` | the pass on the phone (`/me`) and its door check (`/check`) |
| `belfry_onboarding/steward.py` | the steward pages (`/steward`): invites, passes, reports |
| `belfry_onboarding/reports.py` | reports from the village apps and the list of hidden content |
| `belfry_onboarding/pages.py`, `content/*.md` | the text pages (privacy notice, terms, refund policy, community rules, help): edit the Markdown in `content/` |
| `belfry_onboarding/blossom.py` | the upload check for the file server |
| `belfry_onboarding/holder_invites.py` | invites by e-mail or as a code for a pass holder or their agent (`/api/invites`, NIP-98) |
| `belfry_onboarding/discovery.py` | what an app needs to connect: `/.well-known/belfry.json`, `/api/me`, CORS of `/api/*` |
| `belfry_onboarding/salesodoo.py`, `clients/odoo_json2.py` | the invoice, payment and credit note of each sold pass in the Odoo of the organisation that sells them, over its JSON-2 API (`../../docs/sales.md`) |
| `belfry_onboarding/email_code.py` | an app's own key proves an e-mail address with a mailed 6-digit code (`/api/email-code`) |
| `belfry_onboarding/relay.py`, `relay_whitelist.py` | publishing to the community relay; its whitelist from the active passes |
| `belfry_onboarding/stripe_sig.py`, `nostr.py` | Stripe signature check; npub encoding |
| `belfry_onboarding/testwallet.py`, `nip46check.py` | a scripted wallet and a NIP-46 client, used by the smoke test |
| `belfry_onboarding/agent.py`, `agentcheck.py` | an agent acting for a pass holder through their bunker URL: one action per call (`me`, `invite`, `invites`, `status`, `revoke`), and the smoke test's run through every step |
| `tests/` | unit tests on a real register, with in-memory fakes of Authentik, Keycast, the seller's Odoo and the mint |

## Run

```
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest                                   # unit tests, no services needed
ruff check . && ruff format --check .
uvicorn belfry_onboarding.app:app --port 8100 --http h11
```

In the stack the service runs as the Compose service `onboarding` (`make up-app`). Its command
line, for cron jobs and operators (`docker compose exec onboarding python -m belfry_onboarding …`):

| Command | What |
| --- | --- |
| `reconcile` | mint missing tokens, sync the participants group (every few minutes) |
| `expire` | expire passes past their end date (nightly) |
| `sync-relay` | rewrite the relay whitelist from the active passes (also at start and after every change) |
| `sync-participants` | make the Authentik group `belfry-participants` match the active passes |
| `publish-starter-events` | publish missing profiles, follow lists and relay lists of active passes; never overwrites |
| `login-link <pass id>` | a new one-time sign-in link for that pass, mailed to its holder |
| `add-steward <e-mail> [name]` | create or find the Authentik user, add it to `belfry-stewards` and give the steward a free pass |
| `steward-passes` | give every member of `belfry-stewards` their free pass (idempotent; run on deploys) |
| `register-import [--force]` | copy an Odoo register (`ODOO_URL`, `ODOO_DB`, `ODOO_USER`, `ODOO_API_KEY`) into the belfry's own, once |
| `restore-keys` | recreate every participant's signer account after losing the signer's data (custody seed needed) |

`--http h11` matters: walt.id's Java client sends `Upgrade: h2c` over plain HTTP, which the
default HTTP parser mishandles.

## Configuration

Every variable is listed with a comment in `infra/.env.example`; Compose passes them in.

| Area | Variables |
| --- | --- |
| Register | `REGISTER_PATH`, `MAIL_FROM`; `ODOO_URL`, `ODOO_DB`, `ODOO_USER`, `ODOO_API_KEY` for `register-import` only |
| Authentik | `AUTHENTIK_URL`, `AUTHENTIK_PUBLIC_URL` (origin of the sign-in links), `AUTHENTIK_TOKEN`, `AUTHENTIK_SOURCE_SLUG` (`pass-bridge`), `AUTHENTIK_USER_PATH`, `AUTHENTIK_PARTICIPANTS_GROUP` (`belfry-participants`), `LOGIN_LINK_DAYS` (7) |
| Keycast | `KEYCAST_URL`, `KEYCAST_ADMIN_TOKEN`, `KEYCAST_SERVICE_TOKEN`, `KEYCAST_TENANT_DOMAIN` (sent as `Host`: Keycast picks the tenant from it) |
| Relay | `RELAY_URL` (publishing; empty: no profiles are published), `COMMUNITY_RELAY_PUBLIC_URL` (written into relay lists), `NIP05_DOMAIN`, `RELAY_CONFIG_PATH` and `RELAY_CONFIG_TEMPLATE` (whitelist sync; empty: off), `RELAY_EXTRA_PUBKEYS` |
| Tokens | `MINT_URL`, `MINT_PUBLIC_URL`, `MINT_UNIT` (`osv`), `TOKENS_PER_DAY` (50), `WALLET_PUBLIC_URL` |
| Pass certificate | `ISSUER_URL`, `ISSUER_PUBLIC_URL`, `ISSUER_PROFILE`, `OFFER_EXPIRY_SECONDS`, `VERIFIER_URL`, `PUBLIC_URL`, `STATUS_LIST_URL`, `STATUS_LIST_TTL`, `ISSUER_JWK_PATH`, `ISSUER_X5C_PATH`; without issuer and verifier the claim, door and bridge routes answer 503 |
| Pass sign-in | `BRIDGE_CLIENT_ID`, `BRIDGE_CLIENT_SECRET`, `BRIDGE_JWK_PATH` |
| Steward pages | `STEWARD_OIDC_CLIENT_ID`, `STEWARD_OIDC_CLIENT_SECRET`, `STEWARD_SESSION_SECRET`, `STEWARD_SESSION_HOURS` (12), `STEWARD_GROUP`; without the secrets `/steward` answers 503 |
| Pass on the phone | `PASS_PAGE_OIDC_CLIENT_ID`, `PASS_PAGE_OIDC_CLIENT_SECRET`, `PASS_PAGE_SECRET`, `PASS_PAGE_SESSION_DAYS` (14); without the secrets `/me` and `/check` answer 503 |
| Links on pages | `APPS_PUBLIC_URL`, `CHAT_PUBLIC_URL`, `CALENDAR_PUBLIC_URL`, `BRAND_DIR` |
| Discovery, API | `COMMUNITY_NAME`, `GROUPS_RELAY_URL`, `BUNKER_PUBLIC_RELAYS`, `BLOSSOM_PUBLIC_URL` (listed in `/.well-known/belfry.json`), `API_CORS_ORIGINS` (origins, comma separated or `*`, whose pages may call `/api/*`; empty: none) |
| Shared secrets | `HOOK_TOKEN` (Keycast's webhook and the admin routes), `PASS_INFO_TOKEN` (Keycast and the apps), `STRIPE_WEBHOOK_SECRET` (the sales hook's fallback when the console has none) |
| Event | `EVENT_START`, `EVENT_END`, `BLOSSOM_HOSTS`, `LOG_LEVEL` |

## Endpoints

| Method, path | Auth | What |
| --- | --- | --- |
| `GET /` | none | the start page: what the village is, how to join (an invite from someone already in), links for participants; with `SITE_URL` it is served there (the apex) and other hosts forward |
| `GET /feedback`, `POST /feedback` | none (the `/me` session names the participant) | feedback with an optional screenshot, stored in the register (`belfry.feedback`) and mailed to the stewards; `?from=` the page it is about |
| `POST /me/invites`, `POST /me/invites/<id>/revoke` | `/me` session | invites for friends (register param `belfry.invites_per_participant`, default 3, open or used), listed on `/me` |
| `GET /health` | none | `{"status":"ok"}` |
| `GET /.well-known/belfry.json` | none (CORS for every origin) | the community's name, relays, file server, mint, sign-in, APIs, apps and skills: an app asks for the domain only |
| `GET /api/me` | NIP-98 | where the signing key stands: `member`, `steward`, NIP-05 name, `email` and its passes with the tokens each brought (also one ordered with this key, not yet paid); a key without a pass gets `member: false` |
| `POST /api/email-code`, `POST /api/email-code/verify` | NIP-98, any key | the service mails a 6-digit code (10 minutes, five tries, five codes per address and ten per key in 30 minutes); the right code records the key on the address's contact (`belfry_verified_pubkey`, the contact created if needed), never over a key the contact holds (`409 other_key`) |
| `/api/invites`, `/api/invites/<id>`, `POST /api/invites/<id>/revoke` | NIP-98, key with an active pass | invites by e-mail, or as a code without `email` (nothing mailed), for a pass holder or their agent (`holder_invites.py`); stewards' are unlimited |
| `GET /skill.md`, `/skills/<name>.md` | none | the agent skills in `skills/` with the deployment's domain filled in (`open-source-village`, `belfry-steward`) |
| `GET /avatar/<pubkey>.png`, `.svg` | none | the default avatar drawn from the key (`avatar.py`), named as `picture` in the starter profile; cached for a year |
| `POST /hooks/keycast/key-changed?token=` | `HOOK_TOKEN` | Keycast reports a participant who moved to their own key: the pass and the relay whitelist follow |
| `POST /admin/reconcile?token=`, `POST /admin/sync-relay?token=` | `HOOK_TOKEN` | as the commands above |
| `POST /admin/passes/<id>/revoke?token=`, `POST /admin/passes/<id>/login-link?token=` | `HOOK_TOKEN` | revoke a pass; mint a new sign-in link |
| `GET /admin/partners/<id>/pass` | `PASS_INFO_TOKEN` | the partner's pass for Keycast's "Your pass" card |
| `GET /admin/active-passes` | `PASS_INFO_TOKEN` | pass id and public key of every active pass (polls, village apps) |
| `POST /admin/reports` | `PASS_INFO_TOKEN` | a participant's report of content, forwarded by the village server after its NIP-98 check (`reports.py`): checked (the reporter holds an active pass, known app, kind and reason, a valid reference), stored as `belfry.report` in the register and mailed to every member of the stewards group |
| `GET /admin/moderation/hidden` | `PASS_INFO_TOKEN` | what stewards hid after a report: event ids, offer coordinates and the pubkeys of directory entries; the village apps do not show them |
| `GET /claim/<token>`, `GET /claim/<token>/offer` | claim token from the activation mail | the claim page: a fresh credential offer as QR code and link (JSON for wallets and tests); 410 when the pass is not active |
| `GET /tokens/<token>` | claim token | the village tokens of the pass: into the wallet, or as text for any Cashu wallet |
| `GET /me`, `/me/qr`, `/me/login`, `/me/callback`, `POST /me/logout` | Authentik sign-in (application `belfry-pass`) | the pass on the phone: tier, dates and a QR code renewed every 30 s |
| `GET /check/<token>` | the token (signed, valid 90 s) | door check for that QR code with any camera: valid or not, tier, dates, never a name; reads the pass state live and says when a code was already scanned |
| `GET /door`, `POST /door/sessions`, `GET /door/sessions/<id>` | none (keep the page at the door) | door check of a wallet presentation: asks for the tier only |
| `/bridge/*` | OIDC client secret and PKCE | sign-in with the pass for Authentik (`../../docs/pass-sign-in.md`) |
| `GET /status/1` | none | the Token Status List (`application/statuslist+jwt`): one bit per pass, 1 = revoked or expired, built from the register on every request |
| `GET /vct/village-pass/v1` (also under `/.well-known/vct/…`) | none | the pass's type metadata (name, logo, colours for wallets) |
| `GET /issuer-metadata`, `/issuer-shim/*` | none | compatibility layer in front of Issuer2 for wallets on an older OpenID4VCI draft, and the gate that only lets authorization-code flows through with a claim page's `issuer_state` |
| `GET /blossom/auth` | `Authorization: Nostr <event>` | forward-auth for the file server: 200 when the upload signature is valid and its key holds an active pass |
| `/steward`, `/steward/*` | Authentik sign-in (application `belfry-steward`, group `belfry-stewards`), CSRF token per form | steward pages: invites (create, copy, revoke), passes (new sign-in link, revoke) |
| `GET /privacy`, `/terms`, `/refunds`, `/rules`, `/help` | none | the text pages, rendered from `content/*.md`; `[TO FILL: …]` is highlighted, `/help` lists the apps from `COMMUNITY_APPS` |
| `GET /brand/*` | none | the shared brand files (`brand/`) |

## How the operations work

**Activation** (`activate_free_pass`: an accepted invite, an admin, a steward's own pass, a paid
order from `sales.py`) runs only for a `pending` pass. It is idempotent: a repeated call finds the
existing Authentik user (by member number attribute, then e-mail) and the existing signer account
(by `odoo-partner-<id>`), so nothing is created twice. In order:

1. Member number (`OSV-0042`) and pass dates: a membership has no end, a sold pass keeps its
   `sold_start` and `sold_end`, a guest's lasts its days.
2. Authentik user (username = member number in lower case, no password), added to the group
   `belfry-participants`, which is what lets it use the signer and the pass page.
3. Signer account through Keycast's preload API, with the key derived from the custody seed and
   the partner id; the public key becomes the pass's npub. A participant who joined with their own
   key (`own_pubkey` on the pass, its proof checked again here) gets an account without a key, and
   the partner's custody becomes `self`.
4. Relay whitelist with the new key, then the participant's profile (name and NIP-05 name, nothing
   else), follow list and relay lists, signed through the signer and published. Not for a
   participant who holds their own key: Belfry cannot sign for it, and their own profile counts.
5. Village tokens (50 per pass day) minted and stored on the pass.
6. A one-time Authentik sign-in link (valid `LOGIN_LINK_DAYS`), the claim token and the status
   list index, written on the pass together with `state = active` in one write; then the
   activation mail.

If any step fails, the pass stays `pending` and activating it again completes it.
Profiles and the token mint are best effort; the rest is strict.

**Revocation and expiry** set the pass state, remove the key from the relay whitelist, suspend the
signer account unless the partner holds another active pass, and remove the Authentik user from
`belfry-participants` unless it holds another active pass (checked per Authentik user, because two
partners with the same e-mail share one). The status list bit flips on the next request, so wallet
passes fail at the door after at most `STATUS_LIST_TTL` seconds. Reactivation reverses all of it.

**Reconcile** mints tokens a pass is missing and syncs the participants group.

**Pass certificates.** The claim page asks Issuer2 for a fresh pre-authorized offer on every load
(nothing is stored). The credential's visible claim is the tier; display name, member number and
npub can be disclosed selectively; validity comes from the pass dates; the status claim points at
`/status/1`. The door and the bridge accept only credentials signed by Belfry's own issuer
certificate (`infra/issuer/README.md`).

**Key changes.** When a participant moves to their own key (Keycast's self-custody page), Keycast
calls `/hooks/keycast/key-changed`; the pass gets the new npub and the whitelist follows. Polls and
the village apps key on the pass, so nothing else changes.

## Known limits

- Bridge state (sign-ins in progress) is in memory: run one instance.
- The activation tries to pre-link the pass sign-in source to the Authentik user; Authentik's API
  refuses that, so the first sign-in with the pass links it by username instead.
- Whether a signer suspension stops an app authorization that was already cached has not been
  verified; revocation also removes the relay access and the Authentik group, which close the apps
  in any case.
