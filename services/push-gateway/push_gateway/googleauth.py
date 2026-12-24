"""Google OAuth2 access tokens for a service account (FCM, Google Wallet).

The account's key signs an RS256 JWT (``aud`` = its token URI, one scope), exchanged for an access
token that is kept until five minutes before it expires; ``drop`` forgets it (after a 401).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx
import jwt


class Access:
    def __init__(
        self,
        account: dict[str, Any],
        scope: str,
        http: httpx.AsyncClient,
        clock: Callable[[], float] = time.time,
    ):
        self.account, self.scope, self.http, self.clock = account, scope, http, clock
        self._kept: tuple[float, str] = (0.0, "")

    def drop(self) -> None:
        self._kept = (0.0, "")

    async def token(self) -> str:
        expires, token = self._kept
        now = self.clock()
        if token and now < expires - 300:
            return token
        uri = self.account.get("token_uri") or "https://oauth2.googleapis.com/token"
        assertion = jwt.encode(
            {
                "iss": self.account["client_email"],
                "scope": self.scope,
                "aud": uri,
                "iat": int(now),
                "exp": int(now) + 3600,
            },
            self.account["private_key"],
            algorithm="RS256",
            headers={"kid": self.account.get("private_key_id", "")}
            if self.account.get("private_key_id")
            else None,
        )
        r = await self.http.post(
            uri,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        r.raise_for_status()
        data = r.json()
        token = data["access_token"]
        self._kept = (now + int(data.get("expires_in", 3600)), token)
        return token
