# Public forms: a proof of work, and a cap a day

Anyone can type anyone's address in a public form, and the belfry then mails that address. In
December 2026 a robot used one to mail about 1,200 strangers. Three rules hold it back (code:
`formguard.py`, `webthreads.may_ask`):

1. an address nobody has proven gets one confirmation mail a day (SRV-132);
2. a form needs a **proof of work** (SRV-141): the visitor's browser computes for a fraction of a
   second, the visitor sees and does nothing;
3. a belfry mails at most `CONFIRM_MAILS_PER_DAY` confirmation links a day to addresses nobody has
   proven (SRV-141).

## Which forms mail an address nobody has proven

| Form | Proof of work | Cap a day |
|---|---|---|
| A channel's page, `POST /<slug>` | always | yes |
| `/apply`, the belfry's page | always | yes |
| `/invite/<token>`, the belfry's page | always | no: whoever has the link was invited by a member |
| `POST /api/v1/offers`, without a website session | when sent, or `FORM_PROOF_REQUIRED` | yes |
| `POST /api/v1/apply` (unsigned) | when sent, or `FORM_PROOF_REQUIRED` | yes |
| `POST /follow` (a form on the website) | when sent, or `FORM_PROOF_REQUIRED` | yes |
| `POST /api/v1/follow` (the apps' welcome screen) | no | yes (since 2026-12-28) |
| `POST /api/v1/checkout`, a free order that waits for its link | when sent, or `FORM_PROOF_REQUIRED` | yes |
| 6-digit codes: `/login/start`, `/apply/start`, `/events/<d>/apply`, `/cards/<id>/claim-start`, `/guest/save`, `/email-code` | no | no: signed calls with limits of their own per address, key and IP |

The codes are outside the cap on purpose: a day on which a hundred new people sign up would lock
the next ones out of logging in.

Limits known today: `/apply` and `/follow` are not held to one mail a day per address (`/follow`:
three; `/apply`: the cap only).

A belfry's own tests (docs/tests.md) send a proof and are not counted: their addresses never get mail.

## The proof

A **challenge** is `<expiry>.<bits>.<random>.<signature>`, 45 characters, signed by the belfry for
one form, good for 30 minutes and for one use. The **proof** is `<challenge>:<n>`, `n` a whole
number of at most 9 digits, such that the SHA-256 of that whole text starts with `bits` zero bits
(16: about 65,000 tries). It goes in the field `pow`.

The belfry's own pages do this by themselves (`static/formproof.js`, written into the page),
from the first touch of the form. A page left open too long gets a new challenge by itself. A
post without a proof that holds shows the form again, filled in, with "The page could not finish
its check. Make sure JavaScript is on, then send the form again."; nothing is mailed or stored.
Which challenges were used is kept in memory: after a restart one used in the last 30 minutes
could be used once more.

## In a website of your own

`GET https://belfry.<domain>/api/v1/form-challenge?form=offers` (no signature; the apex and the
previews may call it). `form`: `offers` | `apply` | `follow` | `checkout`, the call it is for;
anything else 422 `invalid`.

```json
{"form": "offers", "challenge": "1798000000.16.Zm9ybXMx.c2lnbmF0dXJlLW9mLWZvcm0",
 "bits": 16, "life": 1800, "required": false}
```

Then send `"pow": "<challenge>:<n>"` with the call (`/follow`: a hidden field `pow`). Take the
challenge when the person starts to fill in the form, compute right away (in a worker, or in short
slices), and take a new one after `life` seconds or after any refusal.

```js
async function proof({ challenge, bits }) {
  const text = new TextEncoder();
  for (let n = 0; ; n++) {
    const sent = challenge + ':' + n;
    const h = new DataView(await crypto.subtle.digest('SHA-256', text.encode(sent)));
    if (h.getUint32(0) >>> (32 - bits) === 0) return sent;
  }
}
```

That is the shortest version; one `await` per try makes it several times slower than
`formproof.js`, whose `first32` can be copied.

| Status | `error` | When |
|---|---|---|
| 422 | `pow_invalid` | the proof is not solved, expired, used, or another form's; also where none is required |
| 422 | `pow_needed` | none was sent and `FORM_PROOF_REQUIRED` is on |
| 429 | `too_many_today` | the cap: "Too many requests today. Please try again tomorrow." |

`pow` is optional until the belfry sets `FORM_PROOF_REQUIRED=1`; turn it on only once the website
sends it. A person with a website session needs none for `/offers`. A repeat with the same
`client_id` (docs/retries.md) is answered with the first answer and needs no new proof.

## The cap

Counted per day in UTC, kept in the register. An address that an account here holds (or a
follower who confirmed it) is not counted and never refused; a signed-in person's request on the
website mails no confirmation. The first refusal of a day leaves one log line and one mail to the
admins. "Tomorrow" starts at midnight UTC.

## Settings (`infra/.env`, then `belfry apply`)

| Setting | Default | |
|---|---|---|
| `CONFIRM_MAILS_PER_DAY` | `100` | `0`: none at all |
| `FORM_PROOF_REQUIRED` | `0` | `1`: the calls of the website and the apps need a proof too |
