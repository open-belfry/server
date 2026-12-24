"""Google Wallet save links (docs/wallet.md §2): ``https://pay.google.com/gp/v/save/<JWT>``.

The JWT is signed with the key of a Google Cloud service account. That key could also sign a
request for Google access tokens, so nothing given to the gateway is ever signed as it is:
``check`` takes a fixed set of short fields, and everything else is built here (the class, the
object, every claim of the JWT, the one issuer, the ids).

A JWT can carry the whole ticket, but Google calls 1800 characters its safe length and an
ordinary ticket takes 2200. So the class (the event) and the object (the person's ticket) are
stored at Google first (Wallet API), which is Google's other way, and the JWT names only their
ids (about 900 characters).

The ids are derived from the belfry's domain and its own references (the event, the pass's
serial number): a belfry can only ever write its own, and storing one that is there already
(409) replaces it. So adding a ticket again gives the right one after an event moved, and
changes the card already in the wallet instead of adding a second one.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from .googleauth import Access

log = logging.getLogger(__name__)

SAVE = "https://pay.google.com/gp/v/save/"
API = "https://walletobjects.googleapis.com/walletobjects/v1/"
SCOPE = "https://www.googleapis.com/auth/wallet_object.issuer"
ISSUER = re.compile(r"[0-9]{6,25}")
# field → the most characters it may have; True: it may not be empty
TEXTS = {
    "organisation": (80, True),
    "title": (200, True),
    "when": (80, True),
    "place": (300, False),
    "hosts": (200, False),
    "door": (200, False),
    "type": (120, False),
    "name": (120, False),
}
REFS = {
    "serial": r"[0-9a-f]{32,64}",
    "event": r"[a-z0-9-]{4,60}",
    "group": r"[A-Za-z0-9._:-]{4,160}",
}
FIELDS = {*TEXTS, *REFS, "start", "end", "expires", "color", "qr", "page", "logo"}
NOTE = "The latest details are on the event's page."


def _moment(value: object) -> str | None:
    """An ISO 8601 moment with an offset, as it is; None otherwise."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", value
    ):
        return None
    try:
        dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def _address(value: object, hosts: Callable[[str], bool], limit: int) -> bool:
    if not isinstance(value, str) or len(value) > limit or not value.isascii():
        return False
    if any(c.isspace() or c in "<>\"'\\" or ord(c) < 33 for c in value):
        return False
    try:
        u = urlsplit(value)
        return u.scheme == "https" and u.netloc == (u.hostname or "") and hosts(u.netloc)
    except ValueError:
        return False


def check(domain: str, ticket: object) -> dict[str, Any] | None:
    """The fields of a ticket of DOMAIN's belfry, checked; None when anything is off (an unknown
    field too)."""
    if not isinstance(ticket, dict) or set(ticket) != FIELDS:
        return None
    for key, (most, needed) in TEXTS.items():
        v = ticket[key]
        if not isinstance(v, str) or len(v) > most or (needed and not v.strip()):
            return None
        if any(unicodedata.category(c)[0] == "C" and c != "\u200d" for c in v):
            return None  # controls, direction overrides, lone surrogates
    for key, pattern in REFS.items():
        if not isinstance(ticket[key], str) or not re.fullmatch(pattern, ticket[key]):
            return None
    for key in ("start", "end"):
        if ticket[key] is not None and _moment(ticket[key]) is None:
            return None
    if _moment(ticket["expires"]) is None:
        return None
    if not isinstance(ticket["color"], str) or not re.fullmatch(r"#[0-9a-f]{6}", ticket["color"]):
        return None
    # what the pass opens and shows is the community's own
    qr = ticket["qr"]
    if not isinstance(qr, str) or not re.fullmatch(
        rf"https://chat\.{re.escape(domain)}/events/[a-z0-9-]{{3,80}}/t/[a-z2-7]{{16}}", qr
    ):
        return None

    def own(host: str) -> bool:
        return host == domain or host.endswith("." + domain)

    if any(ticket[k] != "" and not _address(ticket[k], own, 200) for k in ("page", "logo")):
        return None
    return dict(ticket)


def _json(data: Any) -> bytes:
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()


def _said(text: str) -> dict[str, Any]:
    return {"defaultValue": {"language": "en", "value": text}}


class GooglePass:
    def __init__(
        self,
        issuer: str,
        account_json: str,
        http: httpx.AsyncClient,
        clock: Callable[[], float] = time.time,
    ):
        self.http, self.clock = http, clock
        self.issuer = ""
        self.account: dict[str, Any] = {}
        self._access: Access | None = None
        # classes at Google as last stored here: id → a digest of what they say
        self._stored: OrderedDict[str, str] = OrderedDict()
        issuer = issuer.strip()
        if not issuer or not account_json:
            return
        try:
            if not ISSUER.fullmatch(issuer):
                raise ValueError("issuer id")
            account = json.loads(account_json)
            key = serialization.load_pem_private_key(account["private_key"].encode(), None)
            if not isinstance(key, rsa.RSAPrivateKey) or "@" not in account["client_email"]:
                raise ValueError("account")
        except Exception as exc:  # noqa: BLE001 — never the material itself in a log
            log.error("wallet: Google's account can't be used (%s): it is off", type(exc).__name__)
            return
        self.issuer, self.account = issuer, account
        self._access = Access(account, SCOPE, http, clock)

    @property
    def configured(self) -> bool:
        return self._access is not None

    def _id(self, letter: str, *parts: Any) -> str:
        return f"{self.issuer}.{letter}{hashlib.sha256(_json(parts)).hexdigest()[:40]}"

    def content(self, domain: str, t: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """(the class, the object) of a checked ticket."""
        event: dict[str, Any] = {
            "issuerName": t["organisation"],
            "eventName": _said(t["title"]),
            "reviewStatus": "UNDER_REVIEW",
            "hexBackgroundColor": t["color"],
            "multipleDevicesAndHoldersAllowedStatus": "ONE_USER_ALL_DEVICES",
        }
        if t["place"]:
            where = t["place"]
            event["venue"] = {
                "name": _said(where.split(",")[0].strip() or where),
                "address": _said(where),
            }
        if t["start"]:
            event["dateTime"] = {"start": t["start"], **({"end": t["end"]} if t["end"] else {})}
        if t["logo"]:
            event["logo"] = {
                "sourceUri": {"uri": t["logo"]},
                "contentDescription": _said(t["organisation"]),
            }
        event["id"] = self._id("e", domain, t["event"])
        words = [
            # whole days: Google's own date would add midnight to them
            {"id": "when", "header": "When", "body": "" if t["start"] else t["when"]},
            {"id": "hosts", "header": "Hosted by", "body": t["hosts"]},
            {"id": "door", "header": "At the door", "body": t["door"]},
            {"id": "note", "header": "Changes", "body": NOTE},
        ]
        ticket: dict[str, Any] = {
            "classId": event["id"],
            "state": "ACTIVE",
            "barcode": {"type": "QR_CODE", "value": t["qr"]},
            "validTimeInterval": {"end": {"date": t["expires"]}},
            "groupingInfo": {"groupingId": self._id("g", domain, t["group"])},
            "textModulesData": [w for w in words if w["body"]],
        }
        if t["type"]:
            ticket["ticketType"] = _said(t["type"])
        if t["name"]:
            ticket["ticketHolderName"] = t["name"]
            ticket["barcode"]["alternateText"] = t["name"]
        if t["page"]:
            ticket["linksModuleData"] = {
                "uris": [{"id": "page", "uri": t["page"], "description": "Event page"}]
            }
        ticket["id"] = self._id("t", domain, t["serial"])
        return event, ticket

    async def _store(self, what: str, body: dict[str, Any]) -> bool:
        """BODY at Google: made, or written over the one of the same id."""
        assert self._access is not None
        method, url, tries = "POST", API + what, 0
        while tries < 3:
            tries += 1
            try:
                access = await self._access.token()
                r = await self.http.request(
                    method, url, json=body, headers={"Authorization": f"Bearer {access}"}
                )
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                log.warning("wallet: google %s: %s", what, type(exc).__name__)
                return False
            if r.status_code == 200:
                return True
            if r.status_code == 409 and method == "POST":
                method, url = "PUT", f"{API}{what}/{body['id']}"
                continue
            if r.status_code == 401 and tries == 1:
                self._access.drop()
                continue
            log.warning("wallet: google %s: answer %s", what, r.status_code)
            return False
        return False

    def jwt(self, event_id: str, ticket_id: str) -> str:
        claims = {
            "iss": self.account["client_email"],
            "aud": "google",
            "typ": "savetowallet",
            "iat": int(self.clock()),
            "origins": [],
            "payload": {"eventTicketObjects": [{"id": ticket_id, "classId": event_id}]},
        }
        return jwt.encode(claims, self.account["private_key"], algorithm="RS256")

    async def url(self, domain: str, ticket: dict[str, Any]) -> str | None:
        """The save link of a checked ticket; None when Google did not take it."""
        event, mine = self.content(domain, ticket)
        said = hashlib.sha256(_json(event)).hexdigest()
        if self._stored.get(event["id"]) != said:
            if not await self._store("eventTicketClass", event):
                return None
            self._stored[event["id"]] = said
            while len(self._stored) > 2000:
                self._stored.popitem(last=False)
        if not await self._store("eventTicketObject", mine):
            return None
        return SAVE + self.jwt(event["id"], mine["id"])
