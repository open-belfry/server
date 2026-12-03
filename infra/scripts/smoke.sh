#!/usr/bin/env bash
# End-to-end smoke test on the belfry's own register (docs/sales.md §3-4): a fresh key orders a
# free pass (NIP-98), the address is confirmed from the mail, the person signs in with an e-mail
# code and gets a bunker on their key, publishes on the community relay (a stranger is refused),
# uploads to Blossom, shows the pass at the door; replays make no second pass; an admin revokes
# the pass and the signer, the relay whitelist and the door close.
#
# Needs: the stack up with the app profile, bootstrap done (make up bootstrap up-app). Leaves a
# free product "smoke-free" (off sale) and a test person with a revoked pass in the register: the
# belfry then has people, so /setup no longer opens for anyone (belfry smoke refuses before it).
#
# Mails are read from Mailpit (MAILPIT_URL, the local stack's). Where none answers (a public
# deployment) the confirmation link and the bunker are made inside the onboarding container
# instead, and the e-mail code sign-in is not tested. On a server (belfry smoke):
#   ONB_URL=https://pass.<domain> MAP="" infra/scripts/smoke.sh
set -euo pipefail

INFRA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a; . "$INFRA_DIR/.env"; set +a
ONB_URL=${ONB_URL:-http://localhost:8100}
MAILPIT_URL=${MAILPIT_URL:-http://localhost:8025}
# The Python steps run inside the onboarding container: MAP rewrites the public hosts to the
# Compose network for the transport only (signed URLs and relay tags stay the public ones).
MAP=${MAP-localhost:8100=onboarding:8100,localhost:3080=keycast-relay:8080,localhost:3090=relay:8080,localhost:3100=blossom-gate:80}
COMPOSE=(docker compose -f "$INFRA_DIR/docker-compose.yml")
[[ "${SIGNER:-}" == belfry ]] && COMPOSE+=(-f "$INFRA_DIR/docker-compose.signer.yml")
COMPOSE+=(--profile app)

pass=0; fail=0
ok()   { echo "  ok   $*"; (( pass += 1 )) || true; }
bad()  { echo "  FAIL $*" >&2; (( fail += 1 )) || true; }
note() { echo "  note $*"; }
step() { printf '\n== %s\n' "$*"; }
die()  { echo "abort: $*" >&2; exit 1; }

# python inside the onboarding container: coincurve, websockets and the service's own code
py() { "${COMPOSE[@]}" exec -T -e MAP="$MAP" onboarding python -c "$HELPER" "$@"; }
HELPER='
import base64, datetime as dt, hashlib, json, os, sys, time, urllib.request, urllib.error
from types import SimpleNamespace as N
from coincurve import PrivateKey
from belfry_onboarding.nip46check import HostMap, sign_event
from belfry_onboarding.settings import Settings
cmd, *a = sys.argv[1:]

class Key:  # a key held right here: the buyer, the app, the stranger
    def __init__(self, sk): self.sk = bytes.fromhex(sk); self.pubkey = PrivateKey(self.sk).public_key_xonly.format().hex()
    def sign(self, kind, content="", tags=None):
        return sign_event(self.sk, {"kind": kind, "created_at": int(time.time()), "tags": tags or [], "content": content})

def reg():
    from belfry_onboarding.register import Register
    s = Settings(); return N(settings=s, odoo=Register(s.register_path, s))

if cmd == "nip98":  # secret url method body: the Authorization header
    tags = [["u", a[1]], ["method", a[2]], ["payload", hashlib.sha256(a[3].encode()).hexdigest()]]
    print("Nostr " + base64.b64encode(json.dumps(Key(a[0]).sign(27235, "", tags)).encode()).decode())
elif cmd == "pubkey":
    print(Key(a[0]).pubkey)
elif cmd == "product":  # id on|off: a free week pass from today, on sale only while the test runs
    from belfry_onboarding import sales
    t = dt.date.today()
    sales.save_product(reg(), {"id": a[0], "name": "Smoke test pass", "tier": "week", "prices": [{"amount": 0}],
        "valid_from": t.isoformat(), "valid_until": (t + dt.timedelta(days=6)).isoformat(), "vat_rate": 0, "on_sale": a[1] == "on"})
elif cmd == "order":  # order id: the order, its pass and how many passes its person has
    from belfry_onboarding import sales
    svc = reg(); o = sales.store(svc).order(a[0]) or {}
    p = svc.odoo.read_one("belfry.pass", o["pass_id"], ["state", "keycast_pubkey", "partner_id", "claim_token", "cashu_amount", "cashu_token"]) if o.get("pass_id") else {}
    p = p or {}; pid = p.get("partner_id"); pid = pid[0] if isinstance(pid, list) else pid
    print(json.dumps({"state": o.get("state"), "pass_id": o.get("pass_id"), "pass": p.get("state"), "partner": pid,
        "pubkey": p.get("keycast_pubkey"), "claim": p.get("claim_token"), "tokens": p.get("cashu_amount"), "cashu": p.get("cashu_token"),
        "passes": len(svc.odoo.search_read("belfry.pass", [["partner_id", "=", pid]], ["id"])) if pid else 0}))
elif cmd == "confirm-token":  # order email: what the confirmation mail links to (no Mailpit)
    from belfry_onboarding import sales
    print(sales.store(reg()).confirm_token(a[0], 0, a[1], "order"))
elif cmd == "bunker":  # partner client_pubkey: what the sign-in gives an app (no Mailpit)
    from belfry_onboarding import community
    from belfry_onboarding.app import build_services
    svc = build_services(Settings())
    print(svc.keycast.create_bunker(community.member_token(svc, int(a[0]))[1], "Smoke test", a[1])["bunker_url"])
elif cmd == "admin":  # method path: an admin endpoint with the hook token (the proxy denies /admin/*)
    tok = open("/run/secrets/hook_token").read().strip()
    try: print(urllib.request.urlopen(urllib.request.Request(f"http://localhost:8100{a[1]}?token={tok}", method=a[0])).read().decode())
    except urllib.error.HTTPError as e: print(e.read().decode())
elif cmd == "qr":  # the code the pass page shows at the door
    from belfry_onboarding import mypass
    print(mypass.qr_token(N(settings=Settings()), int(a[0]))[0])
elif cmd == "mint":  # token: its state at the mint
    from belfry_onboarding.clients.mint import MintClient
    s = Settings(); print(MintClient(s.mint_url, s.mint_public_url, s.mint_unit).token_state(a[0]))
elif cmd == "relay":  # relay bunker client stranger [blossom]: publish as the member and as a stranger
    from belfry_onboarding.agentcheck import Relay, Signer, tiny_png
    relay, bunker, client, stranger, *blossom = a
    hm, out, member = HostMap(os.environ.get("MAP", "")), {}, None
    def publish(signer):
        try:
            r = Relay(relay, hm, signer, 20)
            try:
                ev = signer.sign(1, "smoke test"); r.publish(ev)
                return "ok" if any(e["id"] == ev["id"] for e in r.query({"ids": [ev["id"]]})) else "not stored"
            finally: r.close()
        except Exception as exc: return str(exc)[:160]
    try:
        member = Signer(bunker, hm, 20, client_key=bytes.fromhex(client))
        if not member.pubkey: raise RuntimeError(member.client.call("get_public_key", []).get("error"))
        out["pubkey"], out["member"] = member.pubkey, publish(member)
    except Exception as exc: out["signer"] = str(exc)[:160]
    if stranger: out["stranger"] = publish(Key(stranger))
    if blossom and "member" in out:
        import httpx
        png = tiny_png(); sha = hashlib.sha256(png).hexdigest()
        auth = member.sign(24242, "Upload", [["t", "upload"], ["x", sha], ["expiration", str(int(time.time()) + 300)]])
        r = httpx.put(hm(blossom[0].rstrip("/") + "/upload"), content=png, headers={"Content-Type": "image/png",
            "Authorization": "Nostr " + base64.b64encode(json.dumps(auth).encode()).decode()})
        out["blossom"] = "ok" if r.is_success and r.json().get("sha256") == sha else f"{r.status_code} {r.text[:120]}"
    if member: member.close()
    print(json.dumps(out))
'

OUT=$(mktemp); trap 'rm -f "$OUT"' EXIT
post() { # url body [authorization] -> HTTP status; the answer in $OUT
  curl -sS -o "$OUT" -w '%{http_code}' -X POST "$1" -H 'Content-Type: application/json' --data-binary "$2" ${3:+-H "Authorization: $3"}
}
mail_text() { # address subject-word: the newest such mail, as text (waits up to 20 s)
  local id i
  for i in $(seq 1 20); do
    id=$(curl -sS "$MAILPIT_URL/api/v1/search?query=$(jq -rn --arg q "to:$1 subject:$2" '$q|@uri')" | jq -r '.messages[0].ID // empty')
    [[ -n "$id" ]] && break; sleep 1
  done
  [[ -n "$id" ]] && curl -sS "$MAILPIT_URL/api/v1/message/$id" | jq -r .Text | tr -d '\r'
}

EMAIL="smoke-$(date +%s)@example.org"
BUYER=$(openssl rand -hex 32); CLIENT=$(openssl rand -hex 32); STRANGER=$(openssl rand -hex 32)
MAILPIT=1; curl -fsS -o /dev/null --max-time 5 "$MAILPIT_URL/api/v1/messages?limit=1" 2>/dev/null || MAILPIT=

step "1. the stack answers"
[[ "$(curl -sS "$ONB_URL/health" | jq -r .status)" == ok ]] && ok "onboarding /health" || die "onboarding not healthy at $ONB_URL"
DISC=$(curl -sS "$ONB_URL/.well-known/belfry.json")
API=$(jq -r '.api.base // empty' <<<"$DISC"); RELAY=$(jq -r '.relays.community // empty' <<<"$DISC")
BLOSSOM=$(jq -r '.blossom // empty' <<<"$DISC")
CONSOLE=$(jq -r '.console // empty' <<<"$DISC"); CONSOLE=${CONSOLE:-$ONB_URL/console}  # no console host locally
[[ -n "$API" && -n "$RELAY" && "$(jq -r .pass <<<"$DISC")" == http* ]] \
  && ok "belfry.json: pass $(jq -r .pass <<<"$DISC"), api $API, relay $RELAY, blossom ${BLOSSOM:-none}" || die "belfry.json: $DISC"
[[ -n "$MAILPIT" ]] && ok "Mailpit at $MAILPIT_URL" || note "no Mailpit at $MAILPIT_URL: mails are not read, the e-mail code sign-in is skipped"

step "2. a free pass through the checkout, signed by a fresh key; the address confirmed from the mail"
# a free product anyone could order: off sale again however the test ends
py product smoke-free on; trap 'rm -f "$OUT"; py product smoke-free off' EXIT
BODY=$(jq -nc --arg e "$EMAIL" '{product:"smoke-free", name:"Smoke Test", email:$e}')
AUTH=$(py nip98 "$BUYER" "$API/checkout" POST "$BODY")
CODE=$(post "$API/checkout" "$BODY" "$AUTH"); ORDER=$(jq -r '.order // empty' "$OUT")
[[ "$CODE" == 201 && "$(jq -r .state "$OUT")" == confirm ]] && ok "POST /checkout -> 201, order $ORDER waits for its address" || die "checkout -> $CODE $(cat "$OUT")"
if [[ -n "$MAILPIT" ]]; then
  CONFIRM=$(mail_text "$EMAIL" Confirm | sed -n 's|^Confirm: .*/sales/confirm/\([A-Za-z0-9_-]*\).*|\1|p')
  [[ -n "$CONFIRM" ]] && ok "the confirmation mail arrived" || die "no confirmation mail to $EMAIL in Mailpit"
else
  CONFIRM=$(py confirm-token "$ORDER" "$EMAIL")
fi
[[ "$(curl -sS "$CONSOLE/sales/confirm/$CONFIRM")" == *"Yes, this was me"* && "$(py order "$ORDER" | jq -r .state)" == confirm ]] \
  && ok "the link shows the order and changes nothing (mail scanners open links)" || bad "confirmation page"
[[ "$(curl -sS -d answer=yes "$CONSOLE/sales/confirm/$CONFIRM")" == *"your pass is ready"* ]] && ok "\"Yes, this was me\" -> the pass is ready" || bad "confirming"
ST=$(py order "$ORDER"); PASS_ID=$(jq -r .pass_id <<<"$ST"); PUB=$(jq -r .pubkey <<<"$ST")
[[ "$(jq -r '.state + " " + .pass' <<<"$ST")" == "active active" && ${#PUB} == 64 ]] && ok "order active, pass $PASS_ID active on key ${PUB:0:12}…" || die "after confirming: $ST"

step "3. sign-in with an e-mail code: a bunker on the member's key, bound to the app's key"
APP=sh.belfry.app://connect; CLIENT_PUB=$(py pubkey "$CLIENT")
if [[ -n "$MAILPIT" ]]; then
  VERIFIER=$(openssl rand -hex 32)
  CHALLENGE=$(printf %s "$VERIFIER" | openssl dgst -sha256 -binary | base64 | tr '+/' '-_' | tr -d '=')
  PAGE=$(curl -sS "$CONSOLE/connect/authorize?client_id=belfry-ios&redirect_uri=$APP&state=smoke&code_challenge=$CHALLENGE&code_challenge_method=S256")
  FLOW=$(jq -nc --arg f "$(grep -o 'data-flow="[^"]*"' <<<"$PAGE" | cut -d'"' -f2)" --arg c "$(grep -o 'data-csrf="[^"]*"' <<<"$PAGE" | cut -d'"' -f2)" '{flow:$f, csrf:$c}')
  CODE=$(post "$CONSOLE/connect/send" "$(jq -c --arg e "$EMAIL" '. + {email:$e}' <<<"$FLOW")")
  [[ "$CODE" == 200 ]] && ok "a code is sent to $(jq -r .to "$OUT")" || die "connect/send -> $CODE $(cat "$OUT")"
  MCODE=$(mail_text "$EMAIL" code | grep -oE '\b[0-9]{6}\b' | head -n1)
  [[ -n "$MCODE" ]] && ok "the code arrived" || die "no sign-in code mail to $EMAIL"
  CODE=$(post "$CONSOLE/connect/verify" "$(jq -c --arg c "$MCODE" '. + {code:$c}' <<<"$FLOW")")
  GRANT=$(jq -r '.to // empty' "$OUT" | sed -n 's/.*[?&]code=\([^&]*\).*/\1/p')
  [[ "$CODE" == 200 && -n "$GRANT" ]] && ok "the right code signs in" || die "connect/verify -> $CODE $(cat "$OUT")"
  TOKEN=$(jq -nc --arg c "$GRANT" --arg v "$VERIFIER" --arg u "$APP" --arg k "$CLIENT_PUB" \
    '{grant_type:"authorization_code", code:$c, code_verifier:$v, client_id:"belfry-ios", redirect_uri:$u, client_pubkey:$k}')
  CODE=$(post "$CONSOLE/connect/token" "$TOKEN"); BUNKER=$(jq -r '.bunker_url // empty' "$OUT")
  [[ "$CODE" == 200 && "$BUNKER" == bunker://* && "$(jq -r .pubkey "$OUT")" == "$PUB" ]] && ok "token -> bunker URL on the pass's key" || die "connect/token -> $CODE $(cat "$OUT")"
  [[ "$(post "$CONSOLE/connect/token" "$TOKEN")" == 400 ]] && ok "the code is spent: the same token request again -> 400" || bad "second token request -> $(cat "$OUT")"
else
  note "no Mailpit: the bunker is made in the signer directly (what a right code gives)"
  BUNKER=$(py bunker "$(jq -r .partner <<<"$ST")" "$CLIENT_PUB")
fi

step "4. the relay lets the member in and refuses a stranger; Blossom; tokens; the door"
R=$(py relay "$RELAY" "$BUNKER" "$CLIENT" "$STRANGER" "$BLOSSOM")
[[ "$(jq -r .pubkey <<<"$R")" == "$PUB" ]] && ok "the bunker signs as the member (NIP-46)" || bad "bunker: $R"
[[ "$(jq -r .member <<<"$R")" == ok ]] && ok "member: AUTH (NIP-42), note published and read back" || bad "member on the relay: $R"
[[ "$(jq -r .stranger <<<"$R")" != ok ]] && ok "stranger refused: $(jq -r .stranger <<<"$R")" || bad "a stranger's note was stored"
[[ -z "$BLOSSOM" || "$(jq -r .blossom <<<"$R")" == ok ]] && ok "Blossom upload signed through the bunker" || bad "Blossom: $(jq -r .blossom <<<"$R")"
[[ "$(jq -r .tokens <<<"$ST")" == 350 && "$(py mint "$(jq -r .cashu <<<"$ST")")" == unspent ]] && ok "350 village tokens minted for the week, unspent at the mint" || bad "tokens: $(jq -r .tokens <<<"$ST")"
CODE=$(curl -sS -o "$OUT" -w '%{http_code}' "$ONB_URL/claim/$(jq -r .claim <<<"$ST")/offer")
[[ "$CODE" == 200 && "$(jq -r '.credential_offer // empty' "$OUT")" == openid-credential-offer* ]] && ok "pass certificate: the claim link gives a credential offer" || bad "claim offer -> $CODE $(head -c 200 "$OUT")"
QR=$(py qr "$PASS_ID")
CHECK=$(curl -sS -H 'Accept: application/json' "$ONB_URL/check/$QR")
[[ "$(jq -r .valid <<<"$CHECK")" == true ]] && ok "door: the pass's QR code is valid ($(jq -r .tier <<<"$CHECK") until $(jq -r .date_end <<<"$CHECK"))" || bad "/check: $CHECK"

step "5. replays change nothing"
[[ "$(post "$API/checkout" "$BODY" "$AUTH")" == 401 ]] && ok "the same signed checkout again -> 401" || bad "replayed checkout -> $(cat "$OUT")"
CODE=$(post "$API/checkout" "$BODY" "$(py nip98 "$BUYER" "$API/checkout" POST "$BODY")")
[[ "$CODE" == 200 && "$(jq -r .order "$OUT")" == "$ORDER" ]] && ok "the same order newly signed -> 200, the same order" || bad "order again -> $CODE $(cat "$OUT")"
[[ "$(curl -sS -o /dev/null -w '%{http_code}' -d answer=yes "$CONSOLE/sales/confirm/$CONFIRM")" == 404 ]] && ok "the confirmation again -> 404" || bad "second confirmation accepted"
ST2=$(py order "$ORDER")
[[ "$(jq -r .passes <<<"$ST2")" == 1 && "$(jq -r .pubkey <<<"$ST2")" == "$PUB" && "$(jq -r .tokens <<<"$ST2")" == 350 ]] && ok "still one pass, the same key, tokens once" || bad "after the replays: $ST2"

step "6. an admin revokes the pass: signer, relay and door close"
[[ "$(py admin POST "/admin/passes/$PASS_ID/revoke" | jq -r .result)" == revoked ]] && ok "POST /admin/passes/$PASS_ID/revoke -> revoked" || bad "revoke"
R=$(py relay "$RELAY" "$BUNKER" "$CLIENT" "")
[[ "$(jq -r .member <<<"$R")" != ok ]] && ok "the bunker no longer signs: $(jq -r '.signer // .member' <<<"$R")" || bad "the revoked key still publishes"
WL=$("${COMPOSE[@]}" exec -T relay cat /rnostr/config/rnostr.toml)
[[ "$WL" == *pubkey_whitelist* && "$WL" != *"$PUB"* ]] && ok "the key is off the relay's whitelist" || bad "the key is still on the relay's whitelist"
[[ "$(curl -sS -H 'Accept: application/json' "$ONB_URL/check/$QR" | jq -r .valid)" == false ]] && ok "door: the QR code is no longer valid" || bad "/check after the revocation"
[[ "$(py admin POST "/admin/passes/$PASS_ID/revoke" | jq -r .result)" != revoked && "$(py order "$ORDER" | jq -r .passes)" == 1 ]] && ok "revoking again changes nothing" || bad "second revocation"

printf '\n%d ok, %d failed\n' "$pass" "$fail"
[[ $fail -eq 0 ]]
