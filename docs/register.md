# The belfry's own register

A belfry keeps who is who in its **own register** (`services/onboarding/belfry_onboarding/register.py`):
one SQLite file in the `register-data` volume, owned by the onboarding service. It is the only
register. (Decided 2026-11-08 to make Odoo optional; the Odoo register, `REGISTER=odoo` with the
add-on `belfry_pass`, was removed on 2026-12-03 once no belfry ran it.)

## What the register keeps

People (name, e-mail, member number, key custody, verified key), passes (state, dates, keys,
wallet claim, one-time sign-in links), invites (from admins, from members, by e-mail),
applications, e-mail codes, reports, feedback and followers. It speaks the same small RPC as Odoo
(`OdooApi`), so the rest of the service is unchanged. Ids never get reused: the bunker derives every
key from `odoo-partner-<id>` (the name is historical), so a moved belfry keeps every key.

What it does not keep: invoices, payments, tiers and prices. Volunteering is asked for on the requests page.

Selling passes is separate from the register's RPC: products, prices and codes, orders with
invoices in the community's own Odoo (Odoo Online works), Stripe or bank transfer
(`docs/sales.md`; `sales.py`, `sales.sqlite` and `sales-secrets.json` next to `register.sqlite`).

## Membership

A membership is free and has no invoice (`tier` `member`, no end date: 2099-12-31, no tokens).

- An admin's membership: `belfry_steward_pass`, opened by `core.activate_free_pass`.
- An invite link (`https://belfry.<domain>/invite/<token>`: `CONSOLE_URL`, else `PUBLIC_URL`;
  `invite.py`): name and e-mail, a confirmation link by mail, then the membership opens
  (accounts, key, welcome mail).
- The welcome mail (`register.py` `_mail_welcome`), sent when a free membership starts on a
  belfry with its own sign-in (`PASS_SIGNIN=belfry`, the default): subject "Welcome to
  <community>"; "Hi <first name>,"; "You're a member now. Your address here is
  <username>@<domain>."; a button "Chat with the community" → `https://chat.<domain>/` and the
  line "or go to chat.<domain>"; "You can now log in with <username>@<domain> on the Android or
  iPhone app." with Android → `https://belfry.sh/android` and iPhone app →
  `https://belfry.sh/iphone` (`register.ANDROID_APP`, `IOS_APP`; the text part writes the links
  in brackets); "We send a 6-digit code to this e-mail address, <their e-mail>, each time you
  log in on a new device. No password." The username is the one they have when the mail is
  sent: for someone who came with a member link the mail waits for `POST /welcome` (their name
  and username), at most ten minutes (`welcome.py`, pass field `welcome_hold`,
  `belfry_welcome_release`). An account without a username of its own gets the mail without the
  address. No sign-in link, nothing pointing at `login.<domain>` or
  `pass.<domain>`. A guest with an address gets the same shape for their channel ("Open
  #channel"). Old mails' `/signin/<token>` and `/welcome/<token>` links answer a 303 to
  `https://chat.<domain>/` there. With `PASS_SIGNIN=authentik` (the first belfry's old setup)
  the mail keeps its one-time sign-in link and `signin.py` mints authentik's.
- System mails (sign-in links, codes, invites, alerts, digests) go through the mail provider
  (`SMTP_*`, `MAIL_FROM`; `mailer.py`).

## Running it

- Nothing to choose: the Compose stack sets `REGISTER=belfry` for the onboarding service.
- Back up the `register-data` volume (`sqlite3 register.sqlite ".backup …"`); it also holds
  `events.sqlite`, `sales.sqlite` and `sales-secrets.json` (the sales secrets: back it up
  encrypted, as `backup.sh` does).

## Moving a belfry off Odoo

For a belfry that still has its people in Odoo. Run it on a version from before 2026-12-03 (the
last one with the Odoo container), then update.

1. With Odoo still running: `belfry compose exec onboarding python -m belfry_onboarding register-import`
   (copies people, passes, invites, applications, reports, feedback, followers with their ids;
   no billing links, no files).
2. Check the counts against Odoo.
3. `BELFRY_REGISTER=belfry belfry config`, then `belfry apply` (or update: newer versions run no
   Odoo). Odoo stops; its volume (`odoo-data`) and its database in Postgres stay until deleted.
