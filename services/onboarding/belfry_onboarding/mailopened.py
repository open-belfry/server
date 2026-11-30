"""E-mail "opened" (docs/receipts.md §4): the picture in a member's outgoing mail.

A member's e-mail with an HTML part leaves as one copy per recipient, each with a 1×1 picture
``https://belfry.<domain>/o/<token>.gif`` at the end of that part (``copies``, called by
mail.outgoing). The first time a copy's picture is fetched the belfry writes an opened report,
kind 8577, to the sender, sealed exactly as their delivery report was (mail.opened_event).

What is kept, in the belfry's own register (table ``mail_opens``, 30 days): the sha256 of the
token, who sent the mail, its e-mail id, the recipient's address, the letterbox the delivery
report was sealed to, when it was made and when it was first opened. Never the token, and nothing
about who fetched the picture. The endpoint answers the same picture for any token, sets no
cookie, and neither renders nor logs anything from the URL.

Without the belfry's own register (Odoo) there is no table: no picture is added and the mail
leaves as it always did.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import logging
import quopri
import re
import secrets
import time
from email.message import EmailMessage
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

log = logging.getLogger(__name__)

KEEP_DAYS = 30
SETTLE = 60  # seconds an opening waits before the tick tells it again (the first try is running)
# the smallest transparent GIF, 1×1
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
_BODY_END = re.compile(rb"</body\s*>", re.I)
_BODY_END_TEXT = re.compile(r"</body\s*>", re.I)
_WIDE = ("utf-16", "utf_16", "utf-32", "utf_32", "utf-7", "utf_7", "ucs-2", "ucs-4")


def _table(svc: Any) -> Any | None:
    """The register when it is the belfry's own (the table lives there); None with Odoo."""
    reg = getattr(svc, "odoo", None)
    return reg if callable(getattr(reg, "mail_open_take", None)) else None


def base(svc: Any) -> str:
    """https://belfry.<domain>, or "" when this belfry has no such host."""
    from .console import console_url

    url = console_url(svc.settings)
    return url if url.startswith("https://") else ""


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def picture(url: str) -> str:
    return f'<img src="{url}" width="1" height="1" alt="">'


# ── the MIME side ───────────────────────────────────────────────────────────────────────────
def html_part(msg: EmailMessage) -> EmailMessage | None:
    """The HTML body of MSG: its first text/html part that is not an attachment. None when
    there is none, or when the mail is signed or encrypted as a whole (a changed part would
    break it)."""
    found = None
    for part in msg.walk():
        kind = part.get_content_type()
        if kind in ("multipart/signed", "multipart/encrypted"):
            return None
        if found is None and kind == "text/html" and part.get_content_disposition() != "attachment":
            found = part
    return found  # type: ignore[return-value]


def _with(body: bytes, charset: str, tag: str) -> bytes:
    """BODY (the decoded HTML, in CHARSET) with TAG just before ``</body>``, on a line of its
    own; at the end when there is no body tag."""
    if charset.lower().startswith(_WIDE):
        text = body.decode(charset)
        nl = "\r\n" if "\r\n" in text else "\n"
        ends = list(_BODY_END_TEXT.finditer(text))
        if ends:
            at = ends[-1].start()
            return (text[:at] + nl + tag + nl + text[at:]).encode(charset)
        return (text + ("" if text.endswith("\n") else nl) + tag + nl).encode(charset)
    raw = tag.encode("ascii")
    nl_ = b"\r\n" if b"\r\n" in body else b"\n"
    found = list(_BODY_END.finditer(body))
    if found:
        at = found[-1].start()
        return body[:at] + nl_ + raw + nl_ + body[at:]
    return body + (b"" if body.endswith(b"\n") else nl_) + raw + nl_


def stamp(msg: EmailMessage, url: str) -> bool:
    """Put the picture URL in MSG's HTML part, in place. Only that part's body changes: its
    headers, charset and transfer encoding stay, and so does every other part. False (and MSG
    untouched) when there is no such part or it cannot be read."""
    part = html_part(msg)
    if part is None:
        return False
    cte = str(part.get("Content-Transfer-Encoding") or "7bit").strip().lower()
    if cte not in ("7bit", "8bit", "binary", "base64", "quoted-printable"):
        return False
    charset = part.get_content_charset() or "us-ascii"
    try:
        body = part.get_payload(decode=True)
        if not isinstance(body, bytes):
            return False
        new = _with(body, charset, picture(url))
        if cte == "base64":
            payload = base64.encodebytes(new).decode("ascii")
        elif cte == "quoted-printable":
            payload = quopri.encodestring(new.replace(b"\r\n", b"\n")).decode("ascii")
        else:
            # as the parser keeps an 8-bit body: its bytes, untouched
            payload = new.decode("ascii", "surrogateescape")
    except (LookupError, ValueError):
        return False
    part.set_payload(payload)
    return True


# ── one copy per recipient ──────────────────────────────────────────────────────────────────
def wanted(svc: Any, msg: EmailMessage, rumor: dict[str, Any], email_id: str) -> bool:
    """Does this mail get the picture? Not with receipts off (``["receipts", "off"]`` on the
    1301), without an HTML part, without the belfry's own register or its own host."""
    if not email_id or _table(svc) is None or not base(svc):
        return False
    off = any(
        isinstance(t, list) and len(t) > 1 and t[0] == "receipts" and t[1] == "off"
        for t in rumor.get("tags", [])
    )
    return not off and html_part(msg) is not None


def copies(
    svc: Any, msg: EmailMessage, sender: str, email_id: str, lb: str, rcpts: list[str], policy
) -> list[tuple[str, bytes]] | None:
    """(recipient, the mail with that recipient's own picture) for each of RCPTS (an address
    named twice gets one). Each token is drawn here and only its hash is kept. None when the
    picture cannot be added: the mail then leaves as one, as it always did."""
    reg = _table(svc)
    url = base(svc)
    if reg is None or not url:
        return None
    out: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    rows: list[tuple[str, str]] = []
    for rcpt in rcpts:
        if rcpt.lower() in seen:
            continue
        seen.add(rcpt.lower())
        token = secrets.token_hex(16)  # 128 bits
        own = copy.deepcopy(msg)
        if not stamp(own, f"{url}/o/{token}.gif"):
            return None
        out.append((rcpt, own.as_bytes(policy=policy)))
        rows.append((digest(token), rcpt))
    try:
        for token_hash, rcpt in rows:
            reg.mail_open_add(token_hash, sender, email_id, rcpt.lower()[:320], lb)
    except Exception as exc:  # noqa: BLE001 — never in the way of a mail
        log.warning("mail: opened: tokens not kept, the mail leaves without pictures: %r", exc)
        return None
    return out


# ── the picture is fetched ──────────────────────────────────────────────────────────────────
def seen(svc: Any, name: str) -> dict[str, Any] | None:
    """The picture NAME (``<token>.gif``) was fetched. Its row when this is the first fetch of
    a token the belfry made; None for anything else. The same work either way."""
    token_hash = digest(str(name)[:200].removesuffix(".gif"))
    reg = _table(svc)
    if reg is None:
        return None
    try:
        row = reg.mail_open_take(token_hash, int(time.time()))
    except Exception as exc:  # noqa: BLE001 — the picture is answered all the same
        log.warning("mail: opened: not recorded: %r", type(exc).__name__)
        return None
    if row:
        log.info("mail: opened")
    return row


def tell(svc: Any, row: dict[str, Any]) -> bool:
    """Publish the opened report (kind 8577) of ROW; True once the relay has it."""
    from . import mail

    try:
        event = mail.opened_event(
            mail._belfry(svc).secret,
            row["sender"],
            row.get("lb") or "",
            row["email_id"],
            row["recipient"],
            int(row["opened_at"]),
            int(time.time()),
        )
        mail._publish(svc, event)
        reg = _table(svc)
        if reg is not None:
            reg.mail_open_told(row["hash"])
        return True
    except Exception as exc:  # noqa: BLE001 — tried again by the tick
        log.warning("mail: opened: the report is not out yet: %s", type(exc).__name__)
        return False


def tick(svc: Any) -> None:
    """Every round of the background loop (followers.tick): rows older than 30 days go, and an
    opening whose report did not reach the relay is told again."""
    reg = _table(svc)
    if reg is None:
        return
    now = int(time.time())
    reg.mail_opens_prune(now - KEEP_DAYS * 86400)
    for row in reg.mail_opens_untold():
        if int(row["opened_at"] or 0) <= now - SETTLE:
            tell(svc, row)


class _NoPictureLines(logging.Filter):
    """The server's access log names each request's path: a picture's path holds its token."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        return not (isinstance(args, tuple) and len(args) > 2 and str(args[2]).startswith("/o/"))


def register(app: FastAPI) -> None:
    headers = {"Cache-Control": "no-store"}
    logging.getLogger("uvicorn.access").addFilter(_NoPictureLines())

    @app.api_route("/o/{name:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def opened_picture(request: Request, name: str) -> Response:
        """Always the same picture, for any name. Nothing of the URL is shown or logged."""
        task = None
        if request.method == "GET":
            svc = request.app.state.services
            row = await run_in_threadpool(seen, svc, name)
            if row:
                task = BackgroundTask(tell, svc, row)  # after the answer has left
        return Response(GIF, media_type="image/gif", headers=headers, background=task)


__all__ = ["copies", "wanted", "stamp", "seen", "tell", "tick", "register", "GIF"]
