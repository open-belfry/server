# Collective Belfry

Belfry runs access and identity for **Open Source Village**, a week-long gathering. It sells and
checks passes, gives every participant a login and a Nostr identity, and hosts the community apps
participants use during the event: chat, calendar, polls, a directory, a marketplace, photos and a
wallet for village tokens.

Participant-facing pages say "Open Source Village, run by Belfry". Belfry is the operator.

## What a participant does

Open Source Village keeps who is who in the belfry's own register (`docs/register.md`) and sells
its passes as **event tickets**: the 2-week pass is a ticket of the umbrella event, a day pass a ticket of
one day's event, a 2-week pass holder takes a free "Day RSVP" for each day they come.

1. **Buys a ticket** at `<domain>/tickets` (anyone, no invite), or asks for one in kind or
   sponsored there. Payment by card (Stripe) or bank transfer (`docs/sales.md` §10).
2. **Is admitted** to the event's group once the order is paid; a new buyer gets a guest account
   for that event. A receipt comes by e-mail.
3. **Signs in** at `chat.<domain>` with the e-mail address and a 6-digit code.
4. **Shows the ticket's QR code** from the chat at the door; the event's hosts, co-hosts and
   stewards check people in (`docs/checkin.md`).

Who admits people to an event is decided per event by its hosts: the person who created it and
the co-hosts they invited (`docs/checkin.md` §1), not the belfry's admins.

Refunds, chargebacks and expiry close the pass: the login, the signer, the relay and the pass
certificate stop working. Participants can take their Nostr key into their own custody at any
time.

## Install

On a fresh VM (4 GB RAM at least, 8 GB for real use) with DNS for `<domain>` and `*.<domain>`
pointing at it:

```bash
curl -fsSL https://belfry.sh/install.sh | sudo bash
```

It asks for the domain and the community's name, sets up Docker, ufw and Belfry's own proxy
(Caddy; nginx in front only with `--nginx`) and starts everything. It then prints the setup page
(`https://belfry.<domain>/setup`): while the belfry has no admin it needs no code, the first
person to open it becomes the admin, and it asks for the mail provider (`docs/setup.md`; `belfry
setup-reset` undoes a stranger's claim). Agents ask to join at `https://belfry.<domain>/agents.md`
(`docs/agents.md`). Online payments (Stripe, Mollie) are set in the console, Plugins.
`infra/DEPLOY.md` explains it, and the installation by hand.

## The parts

| Part | What it does | Software |
| --- | --- | --- |
| Register and sales | who holds which pass; tickets, orders and payments; invoices optionally booked in the organisation's own Odoo | the onboarding service's own register (SQLite, `docs/register.md`, `docs/sales.md`), Stripe or Mollie |
| Onboarding service | turns a paid invoice into accounts; claim, door and pass pages; steward pages; status list | Python, `services/onboarding` |
| Login | e-mail magic links, sign-in with the pass, single sign-on for the apps | Authentik |
| Signer | holds participants' Nostr keys, signs for the apps (HTTPS or NIP-46) | Keycast with Belfry's patches, `infra/keycast` |
| Community relay | Nostr relay that only participants with an active pass can read and write | rnostr, `infra/relay` |
| Files | photo and file uploads for participants | Blossom, `infra/blossom` |
| Pass certificates | the pass as an SD-JWT VC in EUDI wallets, door checks | walt.id Issuer2 and Verifier2, `infra/issuer` |
| Village tokens | tokens without monetary value, passed between participants | Cashu mint (cdk-mintd), `infra/mint` |
| Community apps | chat, calendar, wallet (patched upstream apps); polls, directory, marketplace, photos (Belfry's own) | `infra/apps/*`, `services/vote`, `services/village` |
| Proxy | TLS, one hostname per service, rate limits, admin pages only over a private network | Caddy, `infra/proxy` |

Everything runs as one Docker Compose project on one machine.

## Repository layout

| Path | What |
| --- | --- |
| `infra/` | Compose stack, configuration, patched upstream builds, scripts (`infra/README.md`) |
| `services/onboarding/` | the onboarding service |
| `services/vote/` | anonymous polls (Semaphore) |
| `services/village/` | directory, marketplace and photos |
| `brand/` | the Open Source Village look: colours, fonts, logos, app icons, app bar |
| `docs/` | how things work, the plan, background research (`docs/README.md`) |

## Run it locally

Needs Docker with Compose v2, `make`, `curl`, `jq`, `python3`, `openssl` and about 6 GB of RAM.

```
make up            # generate secrets, start the core services (the first run builds the
                   # patched signer, about 15 minutes)
make bootstrap     # Keycast admin and policy, Authentik's blueprints, tokens
make up-app        # build and start the onboarding service and the apps
make smoke         # end-to-end test: a free pass ordered, confirmed, signed in, relay, door, revoked
```

Details, ports and logins: `infra/README.md`. Running it on a server: `infra/DEPLOY.md`.

## Documentation

`docs/README.md` lists every document. The main entry points:

- `infra/README.md`: the stack, its services and the scripts.
- `infra/DEPLOY.md`: a public deployment, the admin network, the custody seed, backups.
- `docs/pass-sign-in.md`: signing in with the pass from an EUDI wallet.
- `docs/identity-membership-plan.md`: the plan behind the system.
