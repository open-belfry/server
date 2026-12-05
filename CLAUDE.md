# Belfry server

The server of Belfry: a community's own digital belfry (identities, channels and direct messages, files, mail, events, website), run by the community itself. See `README.md` for the parts.

## Current status

Belfry runs four live belfries from `main`, all updated together (`docs/requirements/server.md`
SRV-10). A default install (`install.sh`) runs Belfry's own signer (`SIGNER=belfry`), Belfry's
own register in SQLite (`REGISTER=belfry`, no Odoo), the community relay (rnostr), the groups
relay (zooid, NIP-29), Blossom, mail in and out, the console at `belfry.<domain>`, the web chat
at `chat.<domain>` and the community's website as an nsite on the apex. The iPhone and Android
apps are separate repositories and talk to the same API and relays.

Where to look first:
- **The rules**: `docs/requirements/*.md`. They are newer than any other document here; when a
  contract disagrees with a requirement, the newer decision of the owner wins (tell the lead).
- **The contracts**: `docs/*.md`, one per feature. Some are dated records of how a feature was
  built; the code is the last word.
- **Encryption**: format 3, one key per conversation (`docs/encrypted.md`), on every belfry since
  2026-12-01. `docs/sealed.md` (format 1) is history, still readable; `docs/sealed-v2.md` was
  never built.
- **Retries**: every call an app's outbox may repeat takes a `client_id` (`docs/retries.md`).
- **Deploying**: `infra/DEPLOY.md`, and SRV-10…SRV-22 (one box first, settings as text,
  fast-forward only).
- **Public documentation**: https://openbelfry.org/docs (kept by the belfry-docs agent from this
  repository).

History, not current: `docs/NEXT_STEPS.md`, `slice-1-onboarding.md`, `identity-membership-plan.md`,
`real-user-test.md`, `plan-user-test-followups.md` and `docs/research/` describe the first
deployment (Open Source Village: Odoo as the registry, Keycast, Authentik, EUDI pass,
Cashu tokens). Read them for why things are as they are, never for what runs.

## Key rules

- **Identity and membership stay separate.** A person's Nostr key is their identity; their
  membership (role, passes) is the belfry's record. Ending a membership never touches the key.
- **A private key never leaves the machine that made it** (PRIV-30). The signer holds identity
  keys; each device makes its own key at sign-in; no key export, no import, no "move to my own
  key". The only place a key travels is the encrypted backup of the signer's volume.
- **The register is the belfry's own** (SRV-1). Odoo is an optional add-on (`--odoo`) for
  invoicing; it is never required.
- **Local and offline first** (UI-71…UI-83): the apps are browsers of a store of events kept on
  the device; every action records itself first and goes through an outbox; server calls that
  decide things answer at once and do the work behind the answer (SRV-67).
- **Wire formats are never invented by one platform** (N-0): a new kind, tag or endpoint is
  written in a contract with shared vectors before it ships. Prefer an existing NIP (N-00).
- **API rules** (SRV-40…42): fixed JSON `error` codes, CORS also on errors, `503 relay` instead of
  an empty 200, NIP-98 on every signed call, idempotent creates.
- **Privacy** (`docs/requirements/privacy.md`): never render text from the URL; never print
  secrets or full e-mail addresses; no personal data of members in code, tests, logs or pages.
- **Names, not ids** (UI-30…35): no npub, key or id is ever shown as text.
- **No community's look in the code** (SRV-3): one base theme; any other look is a theme folder.

## The first plan (history)

Written for the first deployment; older than the requirements. Read it for why, never for what runs.

- Live plan (source of truth): Claude Doc "Belfry Identity & Membership Plan", https://claude.ai/artifact/VUoFGX4mFvZUCPXqKe2amj
- Local snapshot: `docs/identity-membership-plan.md` (may be out of date)
- Research notes (read when working on that area):
  - `docs/research/signing-server.md`: why Keycast (Divine's fork) over OpenBunker and other signers
  - `docs/research/authentik-openid4vp.md`: how to add EUDI pass sign-in to Authentik via an OpenID4VP-to-OIDC bridge

Before relying on details from the snapshot, re-read the live doc with the Claude Docs tools (doc id `e6a176e1-49c1-4710-8453-bf70a5e0957e`, tab body node `d86c921a-66eb`). If it changed, refresh the snapshot and update its rev. Record decisions made while coding back in the doc's "Open decisions and risks" section, not only here.
