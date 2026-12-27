# One web app for all of a person's communities (app.openbelfry.org)

Asked by the owner on 2026-12-26 ("a new app on app.openbelfry.org that is basically the multi belfry
version of chat.openbelfry.org like on the html demo"); "Looks good. Go ahead." the same day, on: each
community keeps the member's key as today, and one page holds the sign-ins of all communities.
Status: built (`multiapp.py`, tests/test_multi_app.py) and live at https://app.openbelfry.org since
2026-12-26.

## 1. What it is

A static page on its own origin. For each community it holds what `chat.<domain>` holds for one: the key
the browser made for that community, its database, its outbox. A separate identity per community, a
separate key per community; no community is told of another. The communities' own chats don't change.

What a community trusts when it accepts this app: the page that origin serves, for those of its members
who use it. Tampering with that page would reach all communities of a person in that browser. The app
says so in one plain sentence where someone signs in.

## 2. A community accepts it, or not

- Console → Apps → For this belfry: "All communities in one app", with the address and one sentence
  ("Members can use this community together with their others, on a page run by openbelfry.org. That page
  then holds their sign-ins."). Add / Remove, for admins. **On** from the start, until an admin removes it
  (the owner, 2026-12-27: "Make all belfries accept by default the app.openbelfry.org"); a removal stays.
  Kept in the register (param `belfry.multi_app`: the exact origin, `off`, or empty while nobody chose).
  Only the project's own address is on by itself; another `MULTI_APP_ORIGIN` needs an admin.
- One address can be accepted, the setting `MULTI_APP_ORIGIN` (default `https://app.openbelfry.org`;
  `https://<host>` and nothing after it, anything else and the app can't be added). The console never asks
  for an address. A belfry that accepted one address has not accepted another: when the setting changes, the
  switch is off and the old sessions end.
- `belfry.json` says `"multi_app": "https://app.openbelfry.org"` when on; the field is absent when off. The
  app reads it before anything else, and says "<name> doesn't accept this app yet. Open its own chat".
- While off, a call of that origin to `/api/*` runs nothing: the preflight answers 204 (never kept, so
  turning it on works at once) and the call `403 {"error": "app_off", "message"}`, readable by the page. This
  holds whatever `API_CORS_ORIGINS` says (`*` included) and whether or not an admin approved the address as an
  outside app.
- Removed: the sessions with this app's name are ended in the background; the console says how many ("The
  sessions made there are being ended." when the count takes more than a few seconds or somebody's sessions
  could not be read). What could not be ended is tried again (after a minute, then less often, at most an hour apart), over a restart too, until a look
  that began at least a minute after the switch finds everything read and ended (a sign-in under way at that
  moment is caught by it). Param `belfry.multi_app.ending`.

## 3. What accepting changes on the server

- CORS of `/api/*` for that exact origin (no trailing slash, port, http or sub-domain), with the paths
  `chat.<domain>` has: also starting a group from a printed card and co-host invitations, which the website
  and its previews don't get. Never with credentials.
- The console, the drop boxes, the members' pages and every page that reads a cookie compare the origin with
  their own and refuse this one. Passkeys too (`passkeys.origins`): a passkey belongs to the community's domain.
- The proxy's own error answers on `/api/*` (429, 502 …) carry CORS headers for that origin, on or off: they
  say nothing but the status. The file server's gate already answers every origin.
- The sign-in calls the chat uses (`/login/*`, `/apply/*`, guest links, cards, event applications) work
  unchanged. A chat session made by a request of that origin is named "All communities · <browser> on
  <system>", instead of "Chat · …" or "Chat (guest) · …". It is a chat session everywhere (`chat: true` in
  `/api/v1/me/sessions`, a listed device, docs/encrypted.md). No other app is ever given the name. A printed
  card started there and confirmed from the mail in another browser: the session is the waiting page's, and so
  is the name; after the switch went off, the button answers `410 expired`.
- `return_url` of a checkout may be on that host, a path only, as on the belfry's own domain.
- `POST /api/v1/session` (the phone apps' sign-in) does not know it as an app: use `/login/*`.
- The relays don't look at the origin: nothing to change.

What the origin is worth: a browser sets it, so it keeps other pages out. A program can send any. It decides
which page may read an answer and what a session is called, never who somebody is: every call is signed. For
the same reason ending the sessions goes by their name: it ends what the app made as it is, not what a page
that lies about itself could have made elsewhere. The owner sees every session under Devices.

The session a **buyer without an account** gets after a checkout is called "Tickets" wherever it was made, as
before; it is not a chat session and removing the app does not end it.

## 4. Where it is served

`app.<domain>` on a belfry with `MULTI_APP_HOST=1` in `infra/.env` (openbelfry.org only). `belfry apply` then
copies `infra/shipped-apps/multi` to `infra/data/apps/multi` as it was built (no community's name or
stylesheet put in) and writes the proxy's site, `infra/data/apps/_multi/app.caddy`, which imports the
Caddyfile's snippet `multi_app`. Elsewhere there is no file, so no site: no certificate is asked for, and
`https://app.<domain>` does not answer at all (no 404: there is no certificate to say it with). It is never
at `<domain>/multi/`, never on an Apps page, and `belfry app install multi` is refused.

The page is a shell, `index.html`, with each community's chat in a frame of the same origin, `frame.html`.

As the chat: a build's files under `/assets/` may be cached for good, one that is gone is a 404 and never the
page; everything else, `index.html` and `frame.html` included, is asked for again every time (`no-cache`); a
path that is no file is `index.html`, never `frame.html`. The CSP, one header per answer: scripts from itself
only, connections to any https / wss (any belfry), pictures and media from https, frames of itself only
(`frame-src 'self'`). It can be framed by itself only: `frame.html` says `frame-ancestors 'self'`, everything
else `'none'`. Nothing a community sends is run or styled as code: name, colours and logo are data.

The frames share the origin, so the browser keeps nothing apart between two communities' frames (storage,
databases, each other's page): that is the app's own work.

`MULTI_APP_ORIGIN` goes to the onboarding service and the proxy, `MULTI_APP_HOST` is read by the `belfry`
command only. `belfry apply` puts a wrong `MULTI_APP_ORIGIN` back to the default: the proxy's configuration
holds it, and one it can't read is every site down.

## 5. Open

- Finding a community by name needs a public list each community chooses to be on: not in this version
  unless the owner asks (address or invitation link only).
- On for our six belfries: the owner's word.

## Turning it off never destroys anything (2026-12-26)

The sessions made in the app end with `why: "app_off"` (docs/encrypted.md §16.6): the app closes that
community, keeps what it holds, and opens it again when the same account signs in after the community
accepts the app again. Only the person's own Remove clears it, and says first what is lost.
