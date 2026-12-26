# One web app for all of a person's communities (app.openbelfry.org)

Asked by the owner on 2026-12-26 ("a new app on app.openbelfry.org that is basically the multi belfry
version of chat.openbelfry.org like on the html demo"); "Looks good. Go ahead." the same day, on: each
community keeps the member's key as today, and one page holds the sign-ins of all communities.
Status: CONTRACT, nothing built on the server. Nothing public before the lead's review and the owner's word.

## 1. What it is

A static page on its own origin. For each community it holds what `chat.<domain>` holds for one: the key
the browser made for that community, its database, its outbox. A separate identity per community, a
separate key per community; no community is told of another. The communities' own chats don't change.

What a community trusts when it accepts this app: the page that origin serves, for those of its members
who use it. Tampering with that page would reach all communities of a person in that browser. The app
says so in one plain sentence where someone signs in.

## 2. A community accepts it, or not

- Console → Apps: "Belfry, all communities in one app (app.openbelfry.org)", a switch for admins. **Off**
  until an admin turns it on. Kept in the register (param `belfry.multi_app`: the exact origin, or empty).
- `belfry.json` says `"multi_app": "https://app.openbelfry.org"` when on; absent when off. The app reads it
  before anything else, and says "<name> doesn't accept this app yet. Open its own chat" when absent.
- Turned off again: no new sign-in, no API answer to that origin; the sessions made there are ended.

## 3. What accepting changes on the server

- CORS of `/api/*` for that exact origin, with the paths `chat.<domain>` has (never cookies: every call is
  signed by the browser's key). The proxy's error answers and the file server's gate the same.
- The sign-in calls the chat uses (`/login/*`, `/apply/*`, guest links, cards) work unchanged. A session
  made from that origin is named "All communities · <browser> on <system>", so its owner and Devices can
  tell it from the community's own chat; it counts as a chat session (a listed device, docs/encrypted.md).
- The relays don't look at the origin: nothing to change.

## 4. Where it is served

`app.<domain>` on a belfry with the setting `MULTI_APP_HOST=1` (openbelfry.org only), from
`infra/shipped-apps/multi`, by the proxy, as the chat is; elsewhere the host answers 404. Its CSP: scripts
from itself only, connections to any https / wss (any belfry), pictures from https, never framed.
Nothing a community sends is run or styled as code: name, colours and logo are data.

## 5. Open

- Finding a community by name needs a public list each community chooses to be on: not in this version
  unless the owner asks (address or invitation link only).
- On for our six belfries: the owner's word.
