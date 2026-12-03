"""The belfry's mail server for incoming mail (the ``mail-in`` service, port 25 on the host).

A thin SMTP front: every RCPT TO and every message goes to the onboarding service
(``/internal/mail/rcpt`` and ``/internal/mail/data``, mail.py) with the hook token, and its
answer is the SMTP answer. Nothing is queued here: a sending server whose mail could not be
delivered keeps it and tries again (4xx), for days.

STARTTLS uses the certificate Caddy holds for the domain (the proxy's data volume, read-only;
this service runs as Caddy's user), reloaded every six hours; without one, plain SMTP, and a
look every five minutes until there is one (a belfry that just moved to a new domain starts
before its certificate is issued). A belfry with older names (ALSO_DOMAINS, docs/domains.md)
answers each with its own certificate: the sending server names the host of the MX record it
followed (SNI), and that may still be the old one. A name without a certificate, or no name
at all, gets the domain's, else the first older name's.

    python -m belfry_onboarding.mailfront
"""

from __future__ import annotations

import asyncio
import contextlib
import glob
import logging
import os
import re
import ssl

import httpx
from aiosmtpd.smtp import SMTP, Envelope, Session

log = logging.getLogger("belfry.mailfront")

PORT = int(os.environ.get("MAIL_PORT", "2525"))
DOMAIN = os.environ.get("NIP05_DOMAIN", "localhost")
# older names of this belfry, space- or comma-separated (docs/domains.md)
ALSO = [d for d in os.environ.get("ALSO_DOMAINS", "").replace(",", " ").lower().split() if d]
BACKEND = os.environ.get("MAIL_BACKEND", "http://onboarding:8100").rstrip("/")
CERTS = os.environ.get("MAIL_CERTS", "/caddy/caddy/certificates")
MAX_BYTES = int(os.environ.get("MAIL_MAX_BYTES", "15000000"))
MAX_RCPT = 20


def token() -> str:
    path = os.environ.get("HOOK_TOKEN_FILE", "/run/secrets/hook_token")
    with open(path) as f:
        return f.read().strip()


def cert_files(domain: str | None = None) -> tuple[str, str] | None:
    domain = domain or DOMAIN
    if not re.fullmatch(r"[a-z0-9.-]+", domain) or ".." in domain:
        return None
    for crt in sorted(glob.glob(f"{CERTS}/*/{domain}/{domain}.crt")):
        key = crt[:-4] + ".key"
        if os.path.exists(key):
            return crt, key
    return None


def _context(files: tuple[str, str]) -> ssl.SSLContext:
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(*files)
    return ctx


def tls_context() -> ssl.SSLContext | None:
    """The context STARTTLS uses: the domain's certificate, or the first older name's that has
    one; a client that names an older name (SNI) gets that name's own. None: no certificate."""
    by_name: dict[str, ssl.SSLContext] = {}
    for name in [DOMAIN, *ALSO]:
        found = cert_files(name)
        if found:
            try:
                by_name[name] = _context(found)
            except (OSError, ssl.SSLError) as exc:
                log.warning("certificate of %s not usable: %s", name, exc)
    if not by_name:
        log.info("no certificate for %s under %s: plain SMTP", DOMAIN, CERTS)
        return None
    first = next(n for n in [DOMAIN, *ALSO] if n in by_name)
    ctx = by_name[first]
    if first != DOMAIN:
        log.info("no certificate for %s yet: answering with %s's", DOMAIN, first)
    if len(by_name) > 1:

        def pick(sock: ssl.SSLObject, name: str | None, _ctx: ssl.SSLContext) -> None:
            other = by_name.get((name or "").lower().rstrip("."))
            if other is not None and other is not ctx:
                sock.context = other

        ctx.sni_callback = pick
    ctx.belfry_names = sorted(by_name)  # type: ignore[attr-defined]
    return ctx


def reply(data: dict) -> str:
    code = int(data.get("code") or 451)
    message = " ".join(str(data.get("message") or "").split())[:400] or "OK"
    return f"{code} {message}"


class Handler:
    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {token()}"}

    async def handle_RCPT(self, server, session: Session, envelope: Envelope, address, options):
        if len(envelope.rcpt_tos) >= MAX_RCPT:
            return "452 4.5.3 Too many recipients"
        try:
            r = await self.http.post(
                f"{BACKEND}/internal/mail/rcpt", json={"address": address}, headers=self._headers()
            )
            r.raise_for_status()
            answer = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("rcpt %s: backend: %s", address, exc)
            return "451 4.3.0 Try again later"
        if int(answer.get("code", 451)) == 250:
            envelope.rcpt_tos.append(address)
            return "250 OK"
        return reply(answer)

    async def handle_DATA(self, server, session: Session, envelope: Envelope):
        raw = envelope.original_content or envelope.content or b""
        if isinstance(raw, str):
            raw = raw.encode("utf-8", "surrogateescape")
        headers = {
            **self._headers(),
            "Content-Type": "message/rfc822",
            "X-Peer": str((session.peer or ("",))[0]),
            "X-Helo": str(session.host_name or "")[:255],
            "X-Mail-From": str(envelope.mail_from or "")[:320],
            "X-Rcpt": ",".join(envelope.rcpt_tos),
        }
        try:
            r = await self.http.post(f"{BACKEND}/internal/mail/data", content=raw, headers=headers)
            r.raise_for_status()
            return reply(r.json())
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("data: backend: %s", exc)
            return "451 4.3.0 Try again later"


def smtp(handler: Handler, ctx: ssl.SSLContext | None = None) -> SMTP:
    """One SMTP session as mail-in serves it (the end-to-end test uses the same)."""
    return SMTP(
        handler,
        hostname=DOMAIN,
        ident="Belfry",
        data_size_limit=MAX_BYTES,
        enable_SMTPUTF8=True,
        decode_data=False,
        tls_context=ctx,
        require_starttls=False,
        # inbound only: nobody logs in here, so AUTH is not offered at all (scanners tried AUTH
        # LOGIN every few seconds on OSV; it always failed, without an authenticator)
        auth_exclude_mechanism=["LOGIN", "PLAIN"],
    )


async def listen(loop: asyncio.AbstractEventLoop, factory, port: int = PORT) -> asyncio.Server:
    """Both families: mail-in sits on the IPv6 edge network, where Docker hands IPv6 senders
    straight to the container's IPv6 address (an IPv4-only listener refused every IPv6 sender,
    Gmail first, on 2026-11-22). IPv4 alone only where the container has no IPv6 at all."""
    try:
        return await loop.create_server(factory, host=["0.0.0.0", "::"], port=port)
    except OSError as exc:
        log.warning("no IPv6 listener (%s): IPv4 only", exc)
        return await loop.create_server(factory, host="0.0.0.0", port=port)


async def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    held = {"ctx": tls_context()}
    async with httpx.AsyncClient(timeout=120.0) as http:
        handler = Handler(http)

        def factory() -> SMTP:
            return smtp(handler, held["ctx"])

        loop = asyncio.get_running_loop()
        server = await listen(loop, factory)
        log.info(
            "listening on %d for @%s (STARTTLS %s)", PORT, DOMAIN, "on" if held["ctx"] else "off"
        )
        async with server:
            while True:
                wanted = sorted(n for n in [DOMAIN, *ALSO] if cert_files(n))
                have = getattr(held["ctx"], "belfry_names", [])
                # all there: Caddy renews about every 60 days. One missing (a new domain's is
                # issued minutes after the start): look again soon
                await asyncio.sleep(6 * 3600 if have and DOMAIN in have else 300)
                if not wanted:
                    continue
                with contextlib.suppress(OSError, ssl.SSLError):
                    fresh = tls_context()  # new sessions get it; open ones keep theirs
                    if fresh is not None:
                        if held["ctx"] is None:
                            log.info("certificate found: STARTTLS on")
                        held["ctx"] = fresh


if __name__ == "__main__":
    asyncio.run(main())
