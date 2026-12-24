"""Signing Apple Wallet passes (docs/wallet.md §2): a detached PKCS #7 signature of a pass's
manifest with the publisher's pass certificate.

The gateway never sees the ticket: a manifest is the names of the pass's files and their SHA-1
hashes (Apple's format: "a dictionary of the SHA1 hashes for each of the source files"; the
signature itself is made with SHA-256). ``manifest_problem`` lets nothing else through: this
certificate signs passes, not texts.

The pass type and the team are read from the certificate (its subject's UID and OU), so they
always match what Apple checks them against.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

log = logging.getLogger(__name__)

MAX_MANIFEST = 8192  # a pass of ours is under 1 kB
# the files a pass may have (no localisations: Belfry's passes are in one language)
FILE = re.compile(r"(?:icon|logo|thumbnail|strip|background|footer)(?:@[23]x)?\.png|pass\.json")
SHA1 = re.compile(r"[0-9a-f]{40}")


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a name twice")
    return out


def manifest_problem(text: object) -> str | None:
    """Why TEXT is not exactly a pass's manifest, or None."""
    if not isinstance(text, str) or not text or len(text) > MAX_MANIFEST or not text.isascii():
        return "size"
    try:
        data = json.loads(text, object_pairs_hook=_once)
    except (ValueError, RecursionError):
        return "json"
    if not isinstance(data, dict) or "pass.json" not in data:
        return "not a manifest"
    for name, digest in data.items():
        if not FILE.fullmatch(name):
            return "file name"
        if not isinstance(digest, str) or not SHA1.fullmatch(digest):
            return "hash"
    return None


class ApplePass:
    def __init__(self, key_pem: str, cert_pem: str, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.pass_type = self.team = ""
        self._key: rsa.RSAPrivateKey | None = None
        self._cert: x509.Certificate | None = None
        self._chain: list[x509.Certificate] = []
        if not key_pem or not cert_pem:
            return
        try:
            self._load(key_pem, cert_pem)
        except Exception as exc:  # noqa: BLE001 — never the material itself in a log
            why = str(exc) if type(exc) is Refused else type(exc).__name__
            log.error("wallet: Apple's pass certificate can't be used (%s): it is off", why)

    def _load(self, key_pem: str, cert_pem: str) -> None:
        key = serialization.load_pem_private_key(key_pem.encode(), None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise Refused("the key is not RSA")
        certs = x509.load_pem_x509_certificates(cert_pem.encode())
        numbers = key.public_key().public_numbers()
        mine = [c for c in certs if _public(c) == numbers]
        if len(mine) != 1:
            raise Refused("no certificate of this key")
        cert, chain = mine[0], [c for c in certs if c is not mine[0]]
        if not any(c.subject == cert.issuer for c in chain):
            raise Refused("Apple's intermediate certificate (WWDR) is missing")

        def named(oid: x509.ObjectIdentifier) -> str:
            found = cert.subject.get_attributes_for_oid(oid)
            return str(found[0].value) if found else ""

        pass_type, team = named(NameOID.USER_ID), named(NameOID.ORGANIZATIONAL_UNIT_NAME)
        if not pass_type.startswith("pass.") or not team:
            raise Refused("not a Pass Type ID certificate")
        self._key, self._cert, self._chain = key, cert, chain
        self.pass_type, self.team = pass_type, team
        left = cert.not_valid_after_utc - self._now()
        if left < dt.timedelta(days=45):
            log.warning("wallet: Apple's pass certificate ends in %d days: renew it", left.days)

    def _now(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.clock(), dt.UTC)

    @property
    def until(self) -> str | None:
        """The last day the certificate signs, or None."""
        return self._cert.not_valid_after_utc.date().isoformat() if self._cert else None

    @property
    def configured(self) -> bool:
        c = self._cert
        return c is not None and c.not_valid_before_utc <= self._now() < c.not_valid_after_utc

    def sign(self, manifest: str) -> bytes:
        """The DER of the detached signature. The caller has checked the manifest."""
        assert self._key is not None and self._cert is not None
        builder = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(manifest.encode("ascii"))
            .add_signer(self._cert, self._key, hashes.SHA256())
        )
        for c in self._chain:
            builder = builder.add_certificate(c)
        # the signed attributes hold the content type, the digest and the signing time
        return builder.sign(
            serialization.Encoding.DER,
            [
                pkcs7.PKCS7Options.DetachedSignature,
                pkcs7.PKCS7Options.Binary,
                pkcs7.PKCS7Options.NoCapabilities,
            ],
        )


class Refused(ValueError):
    pass


def _public(c: x509.Certificate) -> Any:
    k = c.public_key()
    return k.public_numbers() if isinstance(k, rsa.RSAPublicKey) else None
