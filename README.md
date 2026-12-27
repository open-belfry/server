# Belfry server

Belfry gives a community its own digital belfry: a server the community runs itself, holding
its members' identities, channels and direct messages, files, mail, events and website. People
use it from a web chat and from native iPhone and Android apps. Everything people do is a
signed Nostr event on the belfry's own relays; the apps work offline first, and private
conversations are end-to-end encrypted.

This repository is the server: the services, the configuration of the relays and the proxy,
the installer, and the contracts and rules every app follows.

## Install

On a fresh server (Ubuntu 24.04 / 26.04 or Debian 12 / 13, amd64; 2 GB of RAM runs a small
community with swap, 4 GB is comfortable) with DNS for `<domain>` and `*.<domain>` pointing at it:

```bash
curl -fsSL https://raw.githubusercontent.com/open-belfry/server/main/install.sh | sudo bash
```

It asks for the domain and the community's name, sets up Docker, the firewall and Belfry's
proxy, and starts everything. Then open `https://belfry.<domain>/setup`: while the belfry has no
admin, the first person to open it becomes the admin (`belfry setup-reset` undoes a stranger's
claim). `--dry-run` shows the plan and changes nothing. Agents can do the whole install:
`skills/belfry-install/SKILL.md`. Updating, settings and backups: `infra/DEPLOY.md`.

## What runs

One Docker Compose project on one machine.

| Part | What it does | Where |
|---|---|---|
| Onboarding service | the belfry's API (`belfry.<domain>/api/v1`), sign-in by e-mail code, the register, the console, membership and requests, mail handling, push watcher, the website's publishing | `services/onboarding` |
| Signer | holds every member's identity key and signs for their devices (NIP-46); keys never leave it | `services/signer` |
| Community relay | members-only Nostr relay (rnostr): profiles, direct messages, encryption keys and device lists, personal settings | `infra/relay` |
| Groups relay | NIP-29 relay (zooid, with Belfry's patches): channels, groups, event chats | `infra/groups-relay` |
| Bunker relay | carries the signer's NIP-46 messages | `infra/docker-compose*.yml` |
| Files | Blossom server for pictures and files, with Belfry's gate | `infra/blossom` |
| Mail | mail in for members and channels (`mail-in`), mail out through a provider | `services/onboarding`, `docs/mail.md` |
| Push gateway | sends notifications to the phone apps and signs event tickets for Apple and Google Wallet (runs only on the belfry that publishes the apps) | `services/push-gateway` |
| Proxy | TLS, one hostname per service, the community's website (an nsite) on the apex | `infra/proxy` |
| Web chat | the shipped build of the chat, served at `chat.<domain>` | `infra/shipped-apps/chat` (source: open-belfry/chat) |
| Git | the community's code at `/git` | `infra/git` |

The register (who is a member, roles, requests) is the belfry's own, in SQLite. The phone apps
are separate repositories: [open-belfry/ios](https://github.com/open-belfry/ios) and
[opencollective/belfry-android](https://github.com/opencollective/belfry-android).

## Documentation

- **https://openbelfry.org/docs**: the documentation: principles, requirements, infrastructure,
  how-tos, every Nostr kind with examples, the HTTP API. *(Not published yet: until then, the
  files below.)*
- `docs/requirements/*.md`: the product rules, with ids (`MSG-80`), for every part.
- `docs/*.md`: the contracts, one per feature (kinds, tags, endpoints).
- `skills/*/SKILL.md`: instructions for agents, served by every belfry at
  `https://belfry.<domain>/skills/<name>.md`.
- `infra/DEPLOY.md`: running a belfry on a server.

When a document and the code disagree, the code is what runs; tell the maintainers so the
document gets fixed.

## Optional and older parts

Not part of the core; kept for the deployments that use them or for migration.

- **Odoo** (register and invoicing add-on): `install.sh --odoo`. Without it, Odoo does not start.
- **EUDI wallet pass** (issuer and verifier, `infra/issuer`) and **Cashu tokens** (`infra/mint`):
  built for the first deployment. *Not verified: the base compose file still starts them on a
  default install; whether anything uses them there was not checked.*
- **The first deployment's apps** (calendar, wallet, polls, directory, groups): only with
  `OSV_APPS=1` or when an admin adds them.
- **Keycast and Authentik**: replaced by Belfry's own signer and sign-in (the default since
  2026-11-23). Their code is kept only to migrate a belfry that still runs them
  (`docs/own-signer.md`).

There is no key export and no "move to your own key": a private key never leaves the machine
that made it.

## Run it locally

Needs Docker with Compose v2, `make`, `curl`, `jq`, `python3`, `openssl` and about 6 GB of RAM:
`make up`, `make bootstrap`, `make up-app`, then `make smoke`. Details: `infra/README.md`.
*(Not verified: whether the local stack and the smoke test still follow the defaults of a
production install, own signer and own register.)*

## Contributing

Read `CONTRIBUTING.md` before you open a pull request (people and coding agents alike): start
from today's `main`, find the rule, one subject per pull request.

## Licence

GNU Affero General Public License, version 3 (`LICENSE`): use, change and share it freely; whoever
runs a changed version for others offers them its source. `services/signer` says MIT in its own
`Cargo.toml` and stays so; code from other projects (patches for Keycast, the relays) keeps its own
licence. What you contribute is under the same licence.
