"""The rules of a belfry's other domains (docs/domains.md), in one place: which names are
accepted, where a name points in DNS, and the proxy's file for the ones that redirect.

Standard library only. The onboarding service imports it (domains.py: the API), and the host's
``belfry`` command runs it as a script (as it does smtpprobe.py), so both apply the same rules:

    domainrules.py normalize PRIMARY "NAMES" ["ALSO"]   the redirect setting, checked (next to the
                                                  domains that also answer): one line
    domainrules.py normalize-also PRIMARY "ALSO" ["NAMES"]   the same for ALSO_DOMAINS
    domainrules.py caddy PRIMARY "NAMES" ["ALSO" [push]]    the proxy's file (empty: no names)
    domainrules.py hosts PRIMARY ["ALSO" [push [ODOO_PREFIX]]]   every host that asks for a
                                                  certificate: the primary's, then the
                                                  older names'
    domainrules.py signer PRIMARY "ALSO" [push|- ["NAMES"]]   three lines: the other domains'
                                                  hosts for the signer (API, relays, file server)
    domainrules.py check PRIMARY NAME             points_here | not_yet | unknown, then the records

``normalize`` and ``caddy`` exit 2 with ``<reason>: <name>`` on stderr for a name that is not
accepted. ``check`` exits 0 (points here), 3 (not yet) or 4 (unknown).

A redirect domain D of the primary P gets four hosts and nothing else (each needs a certificate):
D and www.D go to https://P, chat.D to https://chat.P, belfry.D to https://belfry.P, path and
query kept. The redirects are temporary (302): a domain's role may change, and browsers keep a
permanent redirect for good.

A domain that **also answers** (ALSO_DOMAINS: an older name of the same belfry, docs/domains.md
"The primary switch") keeps every host an app, a relay client, an agent or a mail program knows:
its pages redirect like a redirect domain's (but the chat, which keeps being served on
chat.<old>: a browser's session and device key cannot move), and its machine paths and hosts are
passed back into
the proxy for the primary's own host (``reverse_proxy`` to the proxy itself, ``Host`` = the
primary's), so no routing exists twice. The service behind sees ``Host: x.<primary>`` and
``X-Forwarded-Host: x.<also>``.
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
ALSO_MAX = 3  # domains that also answer (older names) per belfry

# The hosts of a domain that also answers. Pages go to the same host of the primary; the paths
# listed are for machines (apps, agents, other servers) and are passed on instead.
#   "" is the domain itself. "*" = every path (a relay, the file server: nothing there is a page).
ALSO_HOSTS: dict[str, tuple[str, ...]] = {
    # NIP-05 (nostr.json), belfry.json, the mail bridge's names
    "": ("/.well-known/*",),
    "www": (),
    # the chat itself keeps being served there (CHAT below): a browser's session and its
    # device key for encrypted conversations live in that origin and cannot be moved
    "chat": ("*",),
    # the API (old phone apps, agents), mail pictures (/o/), Stripe's and other hooks, the skills
    # and the agents' instructions
    "belfry": (
        "/api/*",
        "/o/*",
        "/hooks/*",
        "/skills/*",
        "/skill.md",
        "/agents.md",
        "/.well-known/*",
    ),
    # the same site under its older host, and what passes point at (status list, type metadata)
    "pass": (
        "/api/*",
        "/o/*",
        "/hooks/*",
        "/skills/*",
        "/skill.md",
        "/agents.md",
        "/.well-known/*",
        "/status/*",
        "/vct/*",
    ),
    # the apps' sign-in and signing over HTTP (appsignin.py; SIGNER=belfry)
    "apps": ("/api/oauth/*", "/api/auth/oidc/logout", "/api/nostr"),
    "preview": (),
    "login": (),
    "relay": ("*",),
    "groups-relay": ("*",),
    "bunker": ("*",),
    "blossom": ("*",),
    "git": ("*",),
    "mint": ("*",),
}
ALSO_REGEXP = {  # one more matcher for a host: the agents' instructions of an invitation
    "belfry": r"^/invite/[A-Za-z0-9_-]+\.md$",
    "pass": r"^/invite/[A-Za-z0-9_-]+\.md$",
}
PUSH_HOST = "push"  # only on a belfry that runs the push gateway (PUSH_GATEWAY=1)
# every site of the primary in infra/proxy/Caddyfile (each asks for a certificate); "shop" is
# ODOO_HOST_PREFIX
PRIMARY_HOSTS = (
    "",
    "www",
    "belfry",
    "chat",
    "pass",
    "apps",
    "login",
    "preview",
    "relay",
    "groups-relay",
    "bunker",
    "blossom",
    "git",
    "mint",
    "push",
    "issuer",
    "verifier",
    "wallet",
    "calendar",
    "vote",
    "people",
    "market",
    "photos",
    "programme",
    "groups",
    "shop",
)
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
    "nested",  # under a domain that also answers (or an also-domain under another name)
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


# ── domains that also answer ────────────────────────────────────────────────────────────────
def under(name: str, parent: str) -> bool:
    """NAME is PARENT or a host under it."""
    return bool(name and parent) and (name == parent or name.endswith("." + parent))


def validate_also(name: str, primary: str, others: list[str] | tuple[str, ...] = ()) -> str:
    """NAME (already normal) as one more domain that also answers next to OTHERS (the other
    also-domains), or Refused. Every host under such a name is the belfry's, so no two of the
    belfry's names may sit under one another."""
    primary = normal(primary)
    if len(name) > 253 or not _NAME.match(name):
        raise Refused("format", name[:253])
    if name == primary:
        raise Refused("primary", name)
    if under(name, primary):
        raise Refused("under_primary", name)
    if under(primary, name):
        raise Refused("nested", name)
    if name in others:
        raise Refused("duplicate", name)
    if any(under(name, o) or under(o, name) for o in others):
        raise Refused("nested", name)
    if len(others) >= ALSO_MAX:
        raise Refused("limit", name)
    return name


def plan(primary: str, also_text: str, redirect_text: str, strict: bool = False):
    """``(also, redirects)``: the two settings checked together, the also-domains first (a
    redirect domain may not be, or sit under or over, a domain that also answers). STRICT: Refused
    for the first name that is not accepted; else such names are left out."""
    also: list[str] = []
    for n in parse(also_text):
        try:
            also.append(validate_also(n, primary, also))
        except Refused:
            if strict:
                raise
    redirects: list[str] = []
    for n in parse(redirect_text):
        try:
            if len(n) > 253 or not _NAME.match(n):
                raise Refused("format", n[:253])
            if n in also:
                raise Refused("duplicate", n)
            if any(under(n, a) or under(a, n) for a in also):
                raise Refused("nested", n)
            redirects.append(validate(n, primary, redirects))
        except Refused:
            if strict:
                raise
    return also, redirects


def also_hosts(name: str, push: bool = False) -> list[str]:
    """The hosts a domain that also answers has (each with its own certificate)."""
    prefixes = [*ALSO_HOSTS, *([PUSH_HOST] if push else [])]
    return [f"{p}.{name}" if p else name for p in prefixes]


RELAY_HOSTS = ("relay", "groups-relay", "bunker", "git")  # hosts that ask for NIP-42 AUTH


def signer_hosts(
    also: list[str], push: bool = False, redirects: list[str] | tuple[str, ...] = ()
) -> tuple[list[str], list[str], list[str]]:
    """``(api, relays, blossom)``: the hosts of the belfry's other domains, for the signer's
    lists of the belfry's own hosts (SIGNER_OWN_*_HOSTS, services/signer/src/limits.rs): an
    outside app's connection is never given a NIP-98 signature for any of them (the hosts of a
    redirect domain included), a NIP-42 one for the relays, a Blossom one for the file server.
    The signer knows one domain by itself; every host that answers under another name is listed
    instead."""
    api = [h for d in also for h in also_hosts(d, push)] + [h for d in redirects for h in hosts(d)]
    relays = [f"{p}.{d}" for d in also for p in RELAY_HOSTS]
    blossom = [f"blossom.{d}" for d in also]
    return api, relays, blossom


def primary_hosts(primary: str, odoo_prefix: str = "shop") -> list[str]:
    """Every host of the primary the proxy has a site for (infra/proxy/Caddyfile)."""
    out = []
    for p in PRIMARY_HOSTS:
        p = (odoo_prefix or "shop") if p == "shop" else p
        out.append(f"{p}.{primary}" if p else primary)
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


# The way back in: the proxy itself, over its own HTTPS port on the loopback, asked for the
# primary's host. The request then runs through that host's own site block (its limits, its
# closed paths, its upstream), so nothing is routed twice. The certificate is the proxy's own and
# the connection never leaves the container: its name is given (SNI picks the site) and not
# checked (a local check with Caddy's own CA, or a certificate not issued yet, must not make the
# old name fail differently from the new one). HTTP/1.1, so WebSockets pass. Behind the host's
# nginx the port is 8443, whose PROXY-protocol wrapper lets a loopback connection without a
# header through.
ALSO_SNIPPET = (
    "(belfry_also) {\n"
    "\treverse_proxy https://127.0.0.1:{$CADDY_HTTPS_PORT:443} {\n"
    "\t\theader_up Host {args[0]}\n"
    "\t\ttransport http {\n"
    "\t\t\ttls_server_name {args[0]}\n"
    "\t\t\ttls_insecure_skip_verify\n"
    "\t\t\tversions 1.1\n"
    "\t\t}\n"
    "\t}\n"
    "}\n"
)


def _chat_site(name: str, primary: str) -> str:
    """chat.<older name>: the chat is served there as it is on the primary, the whole host
    passed on. Two things of the answer are the primary's and are made this host's: the
    Content-Security-Policy's connections (the chat on this origin talks to this name's hosts,
    and to the primary's when it reads them from belfry.json: both are allowed, nothing of the
    original is taken away), and a Location that names the primary's chat (none does today)."""
    p = primary.replace(".", "\\.")
    return (
        f"chat.{name} {{\n\ttls {{$CADDY_TLS_ARG}}\n\theader -Server\n"
        "\treverse_proxy https://127.0.0.1:{$CADDY_HTTPS_PORT:443} {\n"
        f"\t\theader_up Host chat.{primary}\n"
        "\t\theader_down Content-Security-Policy \"connect-src 'self'\" "
        f"\"connect-src 'self' https://*.{name} wss://*.{name} https://{name}\"\n"
        f"\t\theader_down Location ^https://chat\\.{p}/ https://chat.{name}/\n"
        "\t\ttransport http {\n"
        f"\t\t\ttls_server_name chat.{primary}\n"
        "\t\t\ttls_insecure_skip_verify\n"
        "\t\t\tversions 1.1\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )


def _also_site(host: str, target: str, paths: tuple[str, ...], regexp: str = "") -> str:
    head = f"{host} {{\n\ttls {{$CADDY_TLS_ARG}}\n\theader -Server\n"
    if paths == ("*",):
        return head + f"\timport belfry_also {target}\n}}\n"
    if not paths:
        return head + f"\tredir https://{target}{{uri}} 302\n}}\n"
    body = (
        f"\t@machine path {' '.join(paths)}\n"
        f"\thandle @machine {{\n\t\timport belfry_also {target}\n\t}}\n"
    )
    if regexp:
        body += (
            f"\t@machine_more path_regexp {regexp}\n"
            f"\thandle @machine_more {{\n\t\timport belfry_also {target}\n\t}}\n"
        )
    return head + body + f"\thandle {{\n\t\tredir https://{target}{{uri}} 302\n\t}}\n}}\n"


def caddy(
    primary: str, names: list[str], also: list[str] | tuple[str, ...] = (), push: bool = False
) -> str:
    """The proxy's site blocks for the redirect domains NAMES and the domains that ALSO answer
    (both checked by the caller); "" for none. One site per host of an also-domain: a host whose
    certificate fails does not hold the others back."""
    primary = normal(primary)
    if not names and not also:
        return ""
    out = []
    if names:
        out.append(
            "# The belfry's other domains (docs/domains.md): every page goes to the primary.\n"
            "# Written by `belfry apply` from REDIRECT_DOMAINS; do not edit.\n"
        )
    for d in names:
        out.append(
            f"\n# {d} -> {primary}\n"
            + _site(f"{d}, www.{d}", primary)
            + _site(f"chat.{d}", f"chat.{primary}")
            + _site(f"belfry.{d}", f"belfry.{primary}")
        )
    if also:
        out.append(
            ("\n" if names else "")
            + "# Domains that also answer (docs/domains.md, ALSO_DOMAINS): older names of this\n"
            "# belfry. Pages go to the primary; what apps, agents and other servers call is "
            "passed\n"
            "# back into this proxy for the primary's own host. Written by `belfry apply`; do not\n"
            "# edit.\n" + ALSO_SNIPPET
        )
    for d in also:
        out.append(f"\n# {d} also answers for {primary}\n")
        prefixes = [*ALSO_HOSTS, *([PUSH_HOST] if push else [])]
        for p in prefixes:
            host = f"{p}.{d}" if p else d
            # www is the website's other name on the primary too: straight to it
            target = primary if p in ("", "www") else f"{p}.{primary}"
            paths = ("*",) if p == PUSH_HOST else ALSO_HOSTS[p]
            if p == "chat":
                out.append(_chat_site(d, primary))
                continue
            out.append(_also_site(host, target, paths, ALSO_REGEXP.get(p, "")))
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
    if argv and argv[0] in ("normalize", "normalize-also", "caddy") and 3 <= len(argv) <= 5:
        primary, first, second = argv[1], argv[2], argv[3] if len(argv) > 3 else ""
        also_text, names_text = (first, second) if argv[0] == "normalize-also" else (second, first)
        try:
            also, names = plan(primary, also_text, names_text, strict=True)
        except Refused as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if argv[0] == "normalize":
            print(" ".join(names))
        elif argv[0] == "normalize-also":
            print(" ".join(also))
        else:
            sys.stdout.write(caddy(primary, names, also, push=len(argv) > 4 and argv[4] == "push"))
        return 0
    if argv and argv[0] == "signer" and 3 <= len(argv) <= 5:
        also, names = plan(argv[1], argv[2], argv[4] if len(argv) > 4 else "")
        for part in signer_hosts(also, len(argv) > 3 and argv[3] == "push", names):
            print(" ".join(part))
        return 0
    if argv and argv[0] == "hosts" and 2 <= len(argv) <= 5:
        primary = normal(argv[1])
        if len(primary) > 253 or not _NAME.match(primary):
            print(f"format: {primary[:253]}", file=sys.stderr)
            return 2
        also, _ = plan(primary, argv[2] if len(argv) > 2 else "", "")
        push = len(argv) > 3 and argv[3] == "push"
        for h in primary_hosts(primary, argv[4] if len(argv) > 4 else "shop"):
            print(h)
        for d in also:
            for h in also_hosts(d, push):
                print(h)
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
