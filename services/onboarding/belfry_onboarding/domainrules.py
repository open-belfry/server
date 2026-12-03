"""The rules of a belfry's other domains (docs/domains.md), in one place: which names are
accepted, where a name points in DNS, and the proxy's file for the ones that redirect.

Standard library only. The onboarding service imports it (domains.py: the API), and the host's
``belfry`` command runs it as a script (as it does smtpprobe.py), so both apply the same rules:

    domainrules.py normalize PRIMARY "NAMES"      the setting, checked: one line, space-separated
    domainrules.py caddy PRIMARY "NAMES"          the proxy's file (empty output: no names)
    domainrules.py check PRIMARY NAME             points_here | not_yet | unknown, then the records

``normalize`` and ``caddy`` exit 2 with ``<reason>: <name>`` on stderr for a name that is not
accepted. ``check`` exits 0 (points here), 3 (not yet) or 4 (unknown).

A redirect domain D of the primary P gets four hosts and nothing else (each needs a certificate):
D and www.D go to https://P, chat.D to https://chat.P, belfry.D to https://belfry.P, path and
query kept. The redirects are temporary (302): a domain's role may change, and browsers keep a
permanent redirect for good.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

MAX = 10  # redirect domains per belfry
PREFIXES = ("www", "chat", "belfry")  # the hosts of a redirect domain besides itself
DNS_SECONDS = 5.0

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_NAME = re.compile(rf"^(?:{_LABEL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{1,59}})$")

# why a name is refused: fixed keys, the words belong to whoever shows them
REASONS = (
    "format",  # not a plain domain name (a scheme, a path, a port, no dot, an address…)
    "primary",  # the belfry's own domain
    "under_primary",  # a name under the belfry's own domain
    "overlap",  # one of its four hosts is already another domain's, or the primary itself
    "duplicate",  # listed already
    "limit",  # more than MAX
)


class Refused(ValueError):
    """A name that is not accepted: ``reason`` is one of REASONS."""

    def __init__(self, reason: str, name: str = ""):
        super().__init__(f"{reason}: {name}" if name else reason)
        self.reason = reason
        self.name = name


def normal(name: str) -> str:
    """A name as typed, tidied: blanks off, lower case, no final dot. Nothing else is forgiven."""
    name = (name or "").strip().lower()
    return name[:-1] if name.endswith(".") and not name.endswith("..") else name


def hosts(name: str) -> list[str]:
    """The hosts a redirect domain answers on."""
    return [name, *(f"{p}.{name}" for p in PREFIXES)]


def validate(name: str, primary: str, others: list[str] | tuple[str, ...] = ()) -> str:
    """NAME (already normal) as one more redirect domain next to OTHERS, or Refused."""
    primary = normal(primary)
    if len(name) > 253 or not _NAME.match(name):
        raise Refused("format", name[:253])
    if name == primary:
        raise Refused("primary", name)
    if primary and name.endswith("." + primary):
        raise Refused("under_primary", name)
    if name in others:
        raise Refused("duplicate", name)
    mine = set(hosts(name))
    if primary in mine or any(mine & set(hosts(o)) for o in others):
        raise Refused("overlap", name)
    if len(others) >= MAX:
        raise Refused("limit", name)
    return name


def parse(text: str) -> list[str]:
    """The setting's names (space- or comma-separated), tidied, unchecked."""
    return [normal(n) for n in re.split(r"[\s,]+", text or "") if n.strip()]


def checked(text: str, primary: str) -> list[str]:
    """The setting's names, each one accepted next to the ones before it; or Refused."""
    out: list[str] = []
    for n in parse(text):
        out.append(validate(n, primary, out))
    return out


def accepted(text: str, primary: str) -> list[str]:
    """The same, leaving out what is not accepted (a hand-edited setting must not stop a
    service from starting)."""
    out: list[str] = []
    for n in parse(text):
        try:
            out.append(validate(n, primary, out))
        except Refused:
            continue
    return out


# ── the proxy's file ────────────────────────────────────────────────────────────────────────
def _site(names: str, target: str) -> str:
    return (
        f"{names} {{\n"
        "\ttls {$CADDY_TLS_ARG}\n"
        "\theader -Server\n"
        f"\tredir https://{target}{{uri}} 302\n"
        "}\n"
    )


def caddy(primary: str, names: list[str]) -> str:
    """The proxy's site blocks for NAMES (checked by the caller); "" for none."""
    primary = normal(primary)
    if not names:
        return ""
    out = [
        "# The belfry's other domains (docs/domains.md): every page goes to the primary.\n"
        "# Written by `belfry apply` from REDIRECT_DOMAINS; do not edit.\n"
    ]
    for d in names:
        out.append(
            f"\n# {d} -> {primary}\n"
            + _site(f"{d}, www.{d}", primary)
            + _site(f"chat.{d}", f"chat.{primary}")
            + _site(f"belfry.{d}", f"belfry.{primary}")
        )
    return "".join(out)


# ── DNS ─────────────────────────────────────────────────────────────────────────────────────
def _addresses(name: str) -> set[str]:
    """The A and AAAA addresses of NAME; empty when it has none; OSError when DNS can't say."""
    try:
        found = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        if exc.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)):
            return set()
        raise
    return {str(ipaddress.ip_address(row[4][0].split("%")[0])) for row in found}


RESOLVE: Callable[[str], set[str]] = _addresses  # tests: a fake DNS


def _resolve_all(names: list[str], resolve: Callable[[str], set[str]]) -> list[set[str]] | None:
    """Every name's addresses, together, within DNS_SECONDS; None when one could not be read.
    The lookups run in threads that are left behind on a timeout (they end by themselves)."""
    pool = ThreadPoolExecutor(max_workers=len(names), thread_name_prefix="domains-dns")
    try:
        futures = [pool.submit(resolve, n) for n in names]
        try:
            return [set(f.result(timeout=DNS_SECONDS)) for f in futures]
        except (OSError, FutureTimeout, ValueError):
            return None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def records(addresses: set[str]) -> list[dict[str, str]]:
    """What to set at the domain's DNS provider: the primary's addresses, for the domain itself
    (``@``) and for every name under it (``*``)."""
    out = []
    for a in sorted(addresses, key=lambda x: (ipaddress.ip_address(x).version, x)):
        kind = "A" if ipaddress.ip_address(a).version == 4 else "AAAA"
        out += [{"type": kind, "name": n, "value": a} for n in ("@", "*")]
    return out


def points_here(found: set[str], here: set[str]) -> bool:
    """It has an address, and every address it has is one of the primary's."""
    return bool(found) and found <= here


def check(
    name: str, primary: str, resolve: Callable[[str], set[str]] | None = None
) -> dict[str, object]:
    """Where NAME points: ``{"dns": "points_here" | "not_yet" | "unknown", "wildcard": bool,
    "records": [...]}`` (``records`` unless the state is unknown; ``wildcard``: chat.NAME points
    here too, so the names under it are set). Never raises; takes at most DNS_SECONDS."""
    name, primary = normal(name), normal(primary)
    got = _resolve_all([primary, name, f"chat.{name}"], resolve or RESOLVE)
    if got is None or not got[0]:
        return {"dns": "unknown", "wildcard": False}
    here, apex, under = got
    return {
        "dns": "points_here" if points_here(apex, here) else "not_yet",
        "wildcard": points_here(under, here),
        "records": records(here),
    }


# ── as a script (the host's `belfry` command) ───────────────────────────────────────────────
def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] in ("normalize", "caddy"):
        try:
            names = checked(argv[2], argv[1])
        except Refused as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if argv[0] == "normalize":
            print(" ".join(names))
        else:
            sys.stdout.write(caddy(argv[1], names))
        return 0
    if len(argv) == 3 and argv[0] == "check":
        got = check(argv[2], argv[1])
        print(got["dns"])
        for r in got.get("records") or []:  # type: ignore[union-attr]
            print(f"{r['type']} {r['name']} {r['value']}")
        if got["dns"] == "points_here" and not got["wildcard"]:
            print("wildcard_missing")
        return {"points_here": 0, "not_yet": 3}.get(str(got["dns"]), 4)
    print(__doc__.split("\n\n")[2], file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
