"""Wallet tickets for every belfry (docs/wallet.md §2).

- ``GET /v1/wallet`` → ``{"apple": {"pass_type", "team"} | null, "google": {"issuer"} | null}``,
  anyone: what this gateway can make.
- ``POST /v1/wallet/apple`` ``{"domain", "manifest"}`` → ``{"signature": "<base64 DER>"}``
  (applepass.py): file names and hashes only, never the ticket.
- ``POST /v1/wallet/google`` ``{"domain", "ticket": {…}}`` → ``{"url"}`` (googlepass.py): the
  gateway builds what it signs, and stores the ticket at Google first.

Both are signed (NIP-98) with the belfry key that DOMAIN's own belfry.json names (belfries.py).
Errors: 400 ``invalid``, 401 ``unauthorized``, 403 ``not_your_domain`` | ``blocked``, 429
``rate``, 502 ``upstream`` (Google did not take the ticket), 503 ``not_configured``. A log line
has the domain and the result, never a name, a code, a link or a manifest.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import applepass, belfries, googlepass, nip98
from .settings import Settings

log = logging.getLogger("push_gateway.wallet")

MAX_BODY = 16 * 1024
ALL = "all"


def _err(status: int, error: str, message: str = "") -> JSONResponse:
    return JSONResponse({"error": error, **({"message": message} if message else {})}, status)


def _client(request: Request) -> str:
    """The address Caddy saw (it writes the last entry of the header itself)."""
    last = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
    return last or (request.client.host if request.client else "?")


def register(
    app: FastAPI, settings: Settings, replays: nip98.Replays, clock: Callable[[], float]
) -> None:
    from .app import Limits

    # the same windows as the pushes': "token" is every belfry together here
    limits = Limits(settings.wallet_total_hour, settings.wallet_per_belfry_hour, clock)
    blocked = settings.blocked

    async def asked(
        request: Request, path: str, service: Any, second: str
    ) -> tuple[str, Any] | JSONResponse:
        """(the domain, the SECOND field) of a request by that domain's belfry, else the
        refusal."""
        body = await request.body()
        if len(body) > MAX_BODY:
            return _err(400, "invalid", "body too large")
        try:
            key = nip98.check(
                request.headers.get("authorization"), settings.url(path), body, replays, clock()
            )
        except nip98.AuthError as exc:
            return _err(401, "unauthorized", str(exc))
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict) or set(data) != {"domain", second}:
            return _err(400, "invalid", f'send {{"domain", "{second}"}}')
        domain = data["domain"]
        if not belfries.valid_domain(domain):
            return _err(400, "invalid", "domain")
        if key in blocked:
            log.info("wallet: %s: blocked", domain)
            return _err(403, "blocked")
        if not service.configured:
            return _err(503, "not_configured")
        if not await app.state.belfries.owns(domain, key, _client(request)):
            log.info("wallet: %s: asked with another key", domain)
            return _err(403, "not_your_domain", "sign with the key your belfry.json names")
        if not limits.take(key, ALL):
            log.warning("wallet: %s: over the limit", domain)
            return _err(429, "rate")
        return domain, data[second]

    @app.get("/v1/wallet")
    async def offers() -> JSONResponse:
        a, g = app.state.wallet_apple, app.state.wallet_google
        return JSONResponse(
            {
                "apple": {"pass_type": a.pass_type, "team": a.team} if a.configured else None,
                "google": {"issuer": g.issuer} if g.configured else None,
            },
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.post("/v1/wallet/apple")
    async def apple(request: Request) -> JSONResponse:
        service = app.state.wallet_apple
        got = await asked(request, "/v1/wallet/apple", service, "manifest")
        if isinstance(got, JSONResponse):
            return got
        domain, manifest = got
        problem = applepass.manifest_problem(manifest)
        if problem:
            log.warning("wallet: apple %s: refused, not a manifest (%s)", domain, problem)
            return _err(400, "invalid", f"manifest: {problem}")
        signature = service.sign(manifest)
        log.info("wallet: apple %s: ok", domain)
        return JSONResponse({"signature": base64.b64encode(signature).decode()})

    @app.post("/v1/wallet/google")
    async def google(request: Request) -> JSONResponse:
        service = app.state.wallet_google
        got = await asked(request, "/v1/wallet/google", service, "ticket")
        if isinstance(got, JSONResponse):
            return got
        domain, raw = got
        ticket = googlepass.check(domain, raw)
        if ticket is None:
            log.warning("wallet: google %s: refused, not a ticket", domain)
            return _err(400, "invalid", "ticket")
        url = await service.url(domain, ticket)
        log.info("wallet: google %s: %s", domain, "ok" if url else "not taken by Google")
        return JSONResponse({"url": url}) if url else _err(502, "upstream")
