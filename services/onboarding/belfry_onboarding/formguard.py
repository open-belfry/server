"""Two guards on the public forms that make the belfry mail an address nobody has proven
(SRV-141, docs/public-forms.md).

- **Proof of work.** A form's page carries a *challenge*: ``<expiry>.<bits>.<random>.<mac>``,
  signed for that one form (HMAC), good for LIFE seconds and used once. The page's script
  (static/formproof.js) finds a number so that ``SHA-256("<challenge>:<number>")`` starts with
  that many zero bits and sends both in the hidden field ``pow``. The server keeps nothing about
  a challenge until it is used (in memory: a restart forgets which were).
  The website's and the apps' own calls (API_FORMS) get a challenge from ``GET
  /api/v1/form-challenge?form=`` and may send ``pow``; they must when FORM_PROOF_REQUIRED is on.
- **A cap a day.** At most CONFIRM_MAILS_PER_DAY confirmation mails a day (UTC) to addresses no
  account here holds. The first one refused leaves one log line and one mail to the admins.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .core import Services
from .holder_invites import ApiError

log = logging.getLogger(__name__)

BITS = 16  # about 65,000 hashes: well under a second on a phone, and it starts at the first touch
LIFE = 1800
API_FORMS = ("apply", "follow", "offers", "checkout")
PROOF = re.compile(r"(\d{10})\.(\d\d)\.([A-Za-z0-9_-]{8})\.([A-Za-z0-9_-]{22}):\d{1,9}")
NOT_PROVEN = (
    "The page could not finish its check. Make sure JavaScript is on, then send the form again."
)
FULL = "Too many requests today. Please try again tomorrow."
COUNT = "belfry.forms.unproven"  # the register's param: {"day", "n", "told"}
_SCRIPT = (Path(__file__).parent / "static" / "formproof.js").read_text()

_lock = threading.Lock()
_used: dict[str, int] = {}  # a used challenge → when it would have expired


# ── the proof of work ───────────────────────────────────────────────────────────────────────
def _mac(svc: Services, form: str, head: str) -> str:
    from . import webthreads

    key = hashlib.sha256(b"belfry-form-proof\0" + webthreads._secret(svc)).digest()
    mac = hmac.new(key, f"{form}\n{head}".encode(), hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def challenge(svc: Services, form: str) -> str:
    """45 characters: with ":" and a number of up to 9 digits, one block of SHA-256."""
    head = f"{int(time.time()) + LIFE}.{BITS:02d}.{secrets.token_urlsafe(6)}"
    return f"{head}.{_mac(svc, form, head)}"


def check(svc: Services, form: str, proof: Any) -> bool:
    """Whether PROOF is a solved challenge of FORM, not expired and not used before; it is used
    now."""
    m = PROOF.fullmatch(proof) if isinstance(proof, str) else None
    if not m:
        return False
    exp, bits, rand, mac = m.groups()
    if not hmac.compare_digest(mac, _mac(svc, form, f"{exp}.{bits}.{rand}")):
        return False
    now = time.time()
    if int(exp) < now:
        return False
    if int.from_bytes(hashlib.sha256(proof.encode()).digest(), "big") >> (256 - int(bits)):
        return False
    with _lock:
        for k in [k for k, end in _used.items() if end < now]:
            del _used[k]
        if rand in _used:
            return False
        _used[rand] = int(exp)
    return True


def field(svc: Services, form: str) -> str:
    """The hidden field of a server page's FORM and the script that fills it: goes inside the
    <form>. The script is written into the page: on the website's own domain /static is not
    this service's."""
    return (
        f'<input type="hidden" name="pow" value="" autocomplete="off" data-bits="{BITS}" '
        f'data-life="{LIFE}" data-challenge="{html.escape(challenge(svc, form))}">'
        f"<script>{_SCRIPT}</script><noscript><p>This form needs JavaScript.</p></noscript>"
    )


def api(svc: Services, form: str, data: dict[str, Any]) -> None:
    """A call from a page the belfry didn't make: ``pow`` is taken OUT of DATA. 422
    ``pow_invalid`` for one that doesn't hold, ``pow_needed`` for none where the belfry asks for
    it (FORM_PROOF_REQUIRED)."""
    proof = data.pop("pow", None)
    if proof is None or proof == "":
        if svc.settings.form_proof_required:
            raise ApiError(422, "pow_needed", NOT_PROVEN)
    elif not check(svc, form, proof):
        raise ApiError(422, "pow_invalid", NOT_PROVEN)


# ── the cap a day ───────────────────────────────────────────────────────────────────────────
class DayFull(ApiError):
    def __init__(self) -> None:
        super().__init__(429, "too_many_today", FULL)


def allow(svc: Services, email: str) -> None:
    """Before a confirmation mail to EMAIL: counted, and ``DayFull`` when today's are used up.
    An address an account here holds is not counted, nor one of a running test (selftests.py):
    nothing is mailed to it, and a day a robot used up must not read as a broken form."""
    from . import selftests, webthreads

    if selftests.quiet(email):
        return
    if not webthreads._known_address(svc, email.strip().lower()):
        count(svc)


def count(svc: Services) -> None:
    from . import webthreads

    today = dt.datetime.now(dt.UTC).date().isoformat()
    most = svc.settings.confirm_mails_per_day
    with _lock:
        try:
            c = json.loads(webthreads._param(svc, COUNT) or "{}")
        except ValueError:
            c = {}
        if c.get("day") != today:
            c = {"day": today, "n": 0}
        full = c["n"] >= most
        tell = full and not c.get("told")
        if full:
            c["told"] = True
        else:
            c["n"] += 1
        if tell or not full:
            webthreads._set_param(svc, COUNT, json.dumps(c))
    if tell:
        log.warning("forms: today's %d confirmation mails to unproven addresses are used up", most)
        threading.Thread(target=_tell, args=(svc, most), name="forms-alert", daemon=True).start()
    if full:
        raise DayFull


def _tell(svc: Any, most: int) -> None:
    """One e-mail a day to the admins (fixed text, nothing of what was typed)."""
    from . import agentrequests, webthreads

    try:
        to = [a["email"] for a in agentrequests.admins(svc) if a.get("email")]
        if not to:
            return
        community = svc.settings.community_name or "your belfry"
        webthreads._mailer(svc).send(
            to,
            f"{community}: the public forms are closed to new people until tomorrow",
            [
                f"Today the belfry mailed {most} confirmation links to addresses nobody has "
                "proven here, the most it sends in a day. Until midnight UTC a new person who "
                f'fills in a public form reads "{FULL}" People with an account notice nothing, '
                "and logging in works as always.",
                "Usually a robot is filling in a form with strangers' addresses. If these are "
                "real people, raise CONFIRM_MAILS_PER_DAY in infra/.env on the server and run "
                "'belfry apply'.",
            ],
            footer="You get this because you are an admin of " + community + ".",
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("forms: the e-mail to the admins failed: %s", type(exc).__name__)


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    @app.get("/api/form-challenge")
    async def form_challenge(request: Request, form: str = "") -> JSONResponse:
        s: Services = request.app.state.services
        if form not in API_FORMS:
            raise ApiError(422, "invalid", "form: " + ", ".join(API_FORMS) + ".")
        return JSONResponse(
            {
                "form": form,
                "challenge": challenge(s, form),
                "bits": BITS,
                "life": LIFE,
                "required": s.settings.form_proof_required,
            },
            headers={"Cache-Control": "no-store"},
        )
