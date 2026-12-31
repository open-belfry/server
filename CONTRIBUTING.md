# Contributing to the Belfry server

Thank you for helping. Belfry runs live communities from `main`: what merges here reaches every
belfry with the next deploy. These rules are what reviews keep asking for; follow them and your
pull request can be merged as it is. They are written for people and for coding agents alike.

## Before you write anything

1. **Start from today's `main`**, not from an older clone or another pull request. Pull right
   before you begin and again before you open the pull request.
2. **Find the rule.** Every feature has one in `docs/requirements/*.md` (an id like `SRV-70`,
   `CHG-9`, `PRIV-40`). Read it, and the contract it points to (`docs/<feature>.md`). No rule, or a
   rule that says "to confirm by the owner": open an issue and ask first.
3. **Check it isn't built already**, perhaps another way. Search the docs and the code for the
   rule's id and for what it does. Several pull requests have been closed because the feature
   was live.
4. **A design that changes what people see is approved first** (on the design canvas). Say in
   the pull request whether it was, and where.
5. **New wire formats are agreed first**: a new Nostr kind, tag, `belfry.json` field or endpoint
   is written in a contract and agreed with the maintainer before it is built. Prefer an existing
   NIP.

## One pull request, one subject

- **One subject per pull request.** A fix you needed on the way is its own pull request.
- **Never copy the same fix into several pull requests.** If two of yours need it, open it once
  and say in the others that they wait for it.
- No generated or build files (`*.tsbuildinfo`, caches, lock files you didn't mean to change).
- Small is better: a reviewer reads every line.

## What every change must respect

- **Public means public.** A query whose result is shown to the public (the website, the issues
  and proposals pages) is limited to its own channel (`#h`) and checks `h` on what comes back.
  Text the public reads goes through `publictext` (PRIV-53). Ask: what does an outsider, a guest,
  a removed member get?
- **People's choices hold.** Profile visibility (`listed`, `private`, `public`), mutes and
  privacy settings are read before anything about a person is shown.
- **Never render text from the URL.** Never load a picture or script from an outside address on
  a belfry's page.
- **Private keys never leave the machine that made them.** The belfry signs as itself, never as
  its members.
- **Names, never ids**: no key, npub or id is shown to people.
- **It runs on a server with 1–2 GB of memory**: nothing grows without a bound (a table, a file,
  a log), and no new service when an existing one can do it.
- Anything touching keys, encryption, sign-in or sessions gets a second reading; say so in the
  description.

## Tests

- Add tests that would fail if your feature broke, including what must *not* happen (a private
  item never shows, a stranger's edit changes nothing).
- Run the test files you touched, one file per process, in both signer modes:

  ```
  cd services/onboarding
  BELFRY_TEST_SIGNER=keycast python -m pytest -q tests/test_<name>.py
  BELFRY_TEST_SIGNER=belfry  python -m pytest -q tests/test_<name>.py
  ```

- The `Tests` workflow runs them all on your pull request. Never write "all green" or "verified"
  without the link to that run.

## The description

Say, in plain words:

1. **The rule** it builds (its id) and whether its design was approved.
2. **What it does for people**: who sees what, before and after.
3. **What it risks**: what becomes visible, to whom, what is stored and for how long.
4. **What you did not test** (a live belfry, a phone, a browser).
5. **Screenshots** when it changes a screen, made with demo data, never a real member's.

## Licence

Belfry is under the AGPL-3.0 (`LICENSE`). By opening a pull request you agree that your
contribution is under the same licence.
