"""Shared expenses (docs/expenses.md): the little the belfry itself needs to know about them.

The apps keep the accounts: records are kind 2110 events in a channel or a group (inside an 8572 in
a private group or conversation, where the belfry reads nothing), and balances are worked out on the
device. The belfry checks a place's setting (``/group-meta`` ``expenses``) and tells the people a
new record concerns (push.py). It moves no money. Amounts are whole numbers in the currency's
smallest unit. Shared cases: docs/expenses-vectors.json (tests/test_expenses.py).
"""

from __future__ import annotations

import datetime
import re
from typing import Any

EXPENSE = 2110
WHO = ("stewards", "everyone", "off")
TITLE_MAX = 200
PEOPLE_MAX = 100
_HEX = re.compile(r"[0-9a-f]{64}")
_AMOUNT = re.compile(r"[1-9][0-9]{0,11}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SIGNS = {"eur": "€", "gbp": "£", "usd": "$"}

# ISO 4217 codes, lower case as in NIP-60's `unit`, by their number of decimals
_CODES = {
    2: """aed afn all amd aoa ars aud awg azn bam bbd bdt bmd bnd bob brl bsd btn bwp byn bzd cad
    cdf chf cny cop crc cup cve czk dkk dop dzd egp ern etb eur fjd fkp gbp gel ghs gip gmd gtq gyd
    hkd hnl htg huf idr ils inr irr jmd kes kgs khr kpw kyd kzt lak lbp lkr lrd lsl mad mdl mga mkd
    mmk mnt mop mru mur mvr mwk mxn myr mzn nad ngn nio nok npr nzd pab pen pgk php pkr pln qar ron
    rsd rub sar sbd scr sdg sek sgd shp sle sos srd ssp stn svc syp szl thb tjs tmt top try ttd twd
    tzs uah usd uyu uzs ved ves wst xcd xcg yer zar zmw zwg""",
    0: "bif clp djf gnf isk jpy kmf krw pyg rwf ugx vnd vuv xaf xof xpf",
    3: "bhd iqd jod kwd lyd omr tnd",
}
UNITS = {code: d for d, codes in _CODES.items() for code in codes.split()}


def setting_tag(value: Any) -> list[str] | None:
    """The group's tag for ``{"who", "unit"}`` as an app sends it, or None when it isn't valid."""
    if not isinstance(value, dict):
        return None
    who, unit = value.get("who"), value.get("unit")
    if not isinstance(who, str) or who not in WHO or not isinstance(unit, str):
        return None
    return ["expenses", who, unit] if unit in UNITS else None


def setting_asked(group: str) -> list[dict[str, Any]]:
    """The filters for the events that can carry GROUP's setting."""
    return [{"kinds": [39000], "#d": [group]}, {"kinds": [9007, 9002], "#h": [group]}]


def setting(found: list[dict[str, Any]], group: str) -> list[str] | None:
    """GROUP's setting tag (docs/expenses.md §5): of its 9007, its 9002s and the relay's 39000, the
    latest that carries a valid one (same second: the lowest id). None: never set."""
    for e in sorted(found, key=lambda e: (-e.get("created_at", 0), e.get("id", ""))):
        k = e.get("kind")
        if k not in (39000, 9007, 9002) or _one(e, "d" if k == 39000 else "h") != group:
            continue
        rows = [t for t in e.get("tags", []) if t and t[0] == "expenses"]
        if len(rows) == 1 and len(rows[0]) > 2:
            tag = setting_tag({"who": rows[0][1], "unit": rows[0][2]})
            if tag:
                return tag
    return None


def _one(e: dict[str, Any], k: str) -> str | None:
    found = [t for t in e.get("tags", []) if t and t[0] == k]
    return found[0][1] if len(found) == 1 and len(found[0]) > 1 else None


def _parts(e: dict[str, Any], k: str) -> dict[str, int] | None:
    rows = [t for t in e.get("tags", []) if t and t[0] == k]
    if not 1 <= len(rows) <= PEOPLE_MAX:
        return None
    out: dict[str, int] = {}
    for t in rows:
        if len(t) < 3 or not _HEX.fullmatch(t[1]) or not _AMOUNT.fullmatch(t[2]) or t[1] in out:
            return None
        out[t[1]] = int(t[2])
    return out


def read(e: dict[str, Any]) -> dict[str, Any] | None:
    """What a 2110 (or a 1010 on one) says, or None when it doesn't count (docs/expenses.md §1).
    The place (h, or a conversation's people) is the caller's to check."""
    kind, amount, unit, day = (_one(e, k) for k in ("type", "amount", "unit", "date"))
    if kind not in ("expense", "income", "transfer") or unit not in UNITS:
        return None
    if not amount or not _AMOUNT.fullmatch(amount) or not day or not _DAY.fullmatch(day):
        return None
    try:
        if datetime.date.fromisoformat(day).year < 1900:
            return None
    except ValueError:
        return None
    payers, shares = _parts(e, "payer"), _parts(e, "share")
    if not payers or not shares:
        return None
    if not sum(payers.values()) == sum(shares.values()) == int(amount):
        return None
    if kind == "transfer" and (
        len(payers) != 1 or len(shares) != 1 or payers.keys() == shares.keys()
    ):
        return None
    return {
        "type": kind,
        "title": str(e.get("content") or "").strip()[:TITLE_MAX],
        "amount": int(amount),
        "unit": unit,
        "date": day,
        "payers": payers,
        "shares": shares,
        "removed": _one(e, "removed") == "1",
    }


def effect(rec: dict[str, Any]) -> dict[str, int]:
    """What a record changes for each person: + is owed, − owes."""
    if rec["removed"]:
        return {}
    sign = -1 if rec["type"] == "income" else 1
    people = [*rec["payers"], *(k for k in rec["shares"] if k not in rec["payers"])]
    return {k: sign * (rec["payers"].get(k, 0) - rec["shares"].get(k, 0)) for k in people}


def money(n: int, unit: str) -> str:
    """4250, eur → €42.50; a currency without a short sign: CHF 42.50."""
    d = UNITS[unit]
    s = str(n).rjust(d + 1, "0")
    s = f"{s[:-d]}.{s[-d:]}" if d else s
    return f"{_SIGNS[unit]}{s}" if unit in _SIGNS else f"{unit.upper()} {s}"


def told(e: dict[str, Any], who: str) -> dict[str, str]:
    """The line each person of the new record E is told, never its author. WHO: that author."""
    rec = read(e)
    if rec is None or rec["removed"]:
        return {}
    named = {"expense": "an expense", "income": "an income", "transfer": "a transfer"}[rec["type"]]
    unit = rec["unit"]
    # a transfer's title is often a sentence of its own ("Ben paid Ana back"): it comes last
    transfer = rec["type"] == "transfer"
    head = (
        f"{who} added {named if transfer else rec['title'] or named}, {money(rec['amount'], unit)}"
    )
    last = f" · {rec['title']}" if transfer and rec["title"] else ""
    out = {}
    for k, n in effect(rec).items():
        if k == e.get("pubkey"):
            continue
        if transfer:
            line = "from you" if k in rec["payers"] else "to you"
        elif n:
            line = f"you {'are owed' if n > 0 else 'owe'} {money(abs(n), unit)}"
        else:
            line = "you are even"
        out[k] = f"{head} · {line}{last}"
    return out
