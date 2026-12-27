"""Which key speaks for a belfry's domain (docs/wallet.md §2).

A wallet ticket carries the community's name and domain, so only that community's own belfry may
have one made: the NIP-98 signature must be by the ``nostr`` key its
``https://<domain>/.well-known/belfry.json`` names (or, while the root domain points elsewhere,
``https://belfry.<domain>/.well-known/belfry.json``).

The domain comes from whoever asks, so the read is guarded as the onboarding service's link
previews are (linkpreview.py): https on port 443, a real public name, every address it has public,
the connection made to the address that was checked (the certificate for the name), no redirects,
a small body, a short time. An answer is kept an hour; one that does not name the asking key is
read again after a minute at the earliest (a belfry that changed its key).
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import socket
import time
from collections import OrderedDict, deque
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)

DOMAIN = re.compile(r"^(?=.{4,120}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")
PRIVATE_TLDS = {"localhost", "local", "internal", "test", "example", "invalid", "onion", "lan"}
KEEP = 3600  # seconds an answer is believed
AGAIN = 60  # seconds before a domain is read again for a key it did not name
STALE = 86400  # a known answer outlives a belfry that does not answer for this long
MAX_BYTES = 256 * 1024
TIMEOUT = 5.0
MAX_KNOWN = 2000


class Unknown(Exception):
    """The domain's belfry could not be read."""


async def resolve(host: str) -> list[str]:
    """The addresses of HOST (tests replace this)."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return sorted({str(i[4][0]) for i in infos})


def public_ip(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_private
    )


def valid_domain(domain: object) -> bool:
    return (
        isinstance(domain, str)
        and bool(DOMAIN.fullmatch(domain))
        and domain.rsplit(".", 1)[-1] not in PRIVATE_TLDS
    )


class Belfries:
    def __init__(
        self,
        http: httpx.AsyncClient,
        lookups_per_minute: int = 30,
        clock: Callable[[], float] = time.time,
    ):
        self.http, self.clock = http, clock
        self.per_minute = lookups_per_minute
        self._known: OrderedDict[str, tuple[float, str]] = OrderedDict()  # domain → (read, key)
        self._tried: OrderedDict[str, float] = OrderedDict()
        self._asked: dict[str, deque[float]] = {}  # client address → its lookups
        self._slots = asyncio.Semaphore(8)

    async def owns(self, domain: str, key: str, client: str) -> bool:
        """Whether KEY is the belfry key of DOMAIN. CLIENT: who asks, for the limit on lookups."""
        now = self.clock()
        at, known = self._known.get(domain, (0.0, ""))
        if known and now - at < KEEP and known == key:
            return True
        if now - self._tried.get(domain, 0.0) >= AGAIN and self._may_look(client, now):
            self._tried[domain] = now
            self._tried.move_to_end(domain)
            while len(self._tried) > MAX_KNOWN:
                self._tried.popitem(last=False)
            try:
                known, at = await self.read(domain), now
                self._known[domain] = (at, known)
                self._known.move_to_end(domain)
                while len(self._known) > MAX_KNOWN:
                    self._known.popitem(last=False)
            except Unknown as exc:
                log.info("wallet: %s not read: %s", domain, exc)
        return bool(known) and now - at < STALE and known == key

    def _may_look(self, client: str, now: float) -> bool:
        if len(self._asked) > MAX_KNOWN:
            self._asked = {k: d for k, d in self._asked.items() if d and d[-1] > now - 60}
        d = self._asked.setdefault(client, deque())
        while d and d[0] <= now - 60:
            d.popleft()
        if len(d) >= self.per_minute:
            return False
        d.append(now)
        return True

    async def read(self, domain: str) -> str:
        """The belfry key DOMAIN names, or Unknown."""
        why = "no answer"
        for host in (domain, f"belfry.{domain}"):
            try:
                async with self._slots, asyncio.timeout(TIMEOUT * 2):
                    return await self._read(host)
            except Unknown as exc:
                why = str(exc)
            except (httpx.HTTPError, OSError, ValueError) as exc:  # a timeout is an OSError
                why = type(exc).__name__
        raise Unknown(why)

    async def _read(self, host: str) -> str:
        addresses = await resolve(host)
        if not addresses or not all(public_ip(a) for a in addresses):
            raise Unknown("not a public address")
        ip = next((a for a in addresses if ":" not in a), addresses[0])
        literal = f"[{ip}]" if ":" in ip else ip
        body = b""
        async with self.http.stream(
            "GET",
            f"https://{literal}/.well-known/belfry.json",
            headers={"Host": host, "Accept": "application/json"},
            extensions={"sni_hostname": host},
            follow_redirects=False,
            timeout=TIMEOUT,
        ) as r:
            if r.status_code != 200:
                raise Unknown(f"answer {r.status_code}")
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise Unknown("too long")
        data = json.loads(body)
        nostr = data.get("nostr") if isinstance(data, dict) else None
        key = nostr.get("pubkey") if isinstance(nostr, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise Unknown("names no key")
        return key
