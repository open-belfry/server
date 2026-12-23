"""UI-91: where a page says a 6-digit code was sent, it also says from which address it comes,
to look in the spam folder, and for a known mail provider offers a button that opens the inbox.

One table (``PROVIDERS``) for the server pages and their scripts: ``provider_for`` reads it in
Python, ``data`` gives the same table to a page's script as JSON. The provider is read from the
address the person typed, by an exact match of its domain: nothing is looked up, and no link is
ever built from what a person typed. The only variable part of a link is the belfry's own sender
address (``mailer.from_address``), in Gmail's search."""

from __future__ import annotations

import html
import json
import urllib.parse
from typing import Any

GMAIL = "https://mail.google.com/"

_YAHOO = (
    "com co.uk fr de es it ca in co.in com.br com.au com.ar com.mx co.jp co.id com.sg com.ph "
    "com.hk com.tw com.vn co.nz co.za ie be nl se dk no fi pl pt gr ro at ch cz hu"
)
_HOTMAIL = "com fr co.uk de es it be nl ca com.br com.ar se dk no ch at gr"
_OUTLOOK = "com fr de es it be nl co.uk com.br com.ar com.au ie pt dk at jp in"
_LIVE = "com fr co.uk de it be nl ca com.au com.mx se dk no ie"

# (label, where its inbox opens, the domains of its addresses)
PROVIDERS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Open Gmail", GMAIL, ("gmail.com", "googlemail.com")),
    (
        "Open Outlook",
        "https://outlook.live.com/mail/",
        (
            *(f"outlook.{t}" for t in _OUTLOOK.split()),
            *(f"hotmail.{t}" for t in _HOTMAIL.split()),
            *(f"live.{t}" for t in _LIVE.split()),
            "msn.com",
        ),
    ),
    (
        "Open Yahoo Mail",
        "https://mail.yahoo.com/",
        (*(f"yahoo.{t}" for t in _YAHOO.split()), "ymail.com", "rocketmail.com"),
    ),
    ("Open iCloud Mail", "https://www.icloud.com/mail", ("icloud.com", "me.com", "mac.com")),
    (
        "Open Proton Mail",
        "https://mail.proton.me/",
        ("proton.me", "protonmail.com", "protonmail.ch", "pm.me"),
    ),
    ("Open Fastmail", "https://app.fastmail.com/", ("fastmail.com", "fastmail.fm")),
)

_BY_DOMAIN = {d: i for i, (_, _, domains) in enumerate(PROVIDERS) for d in domains}


def _url(index: int, sender: str) -> str:
    """Gmail opens on a search for the mails of SENDER (the belfry's own address)."""
    url = PROVIDERS[index][1]
    if url == GMAIL and sender:
        return GMAIL + "mail/u/0/#search/" + urllib.parse.quote(f"from:{sender}", safe="")
    return url


def domain_of(address: str) -> str:
    """The lower-cased domain of a plain ``local@domain`` address, else ''."""
    a = str(address or "").strip().lower()
    local, at, domain = a.partition("@")
    if not at or not local or not domain or "@" in domain or any(c.isspace() for c in a):
        return ""
    return domain


def provider_for(address: str, sender: str = "") -> tuple[str, str] | None:
    """``(label, url)`` of the button for the person whose address is ADDRESS, or None."""
    i = _BY_DOMAIN.get(domain_of(address))
    return None if i is None else (PROVIDERS[i][0], _url(i, sender))


def data(sender: str = "") -> dict[str, Any]:
    """The same table for a page's script: ``from`` (the sender, '' when the belfry has none),
    ``open`` = the buttons as [label, url] and ``domains`` = domain → index in ``open``."""
    return {
        "from": sender,
        "open": [[label, _url(i, sender)] for i, (label, _, _) in enumerate(PROVIDERS)],
        "domains": _BY_DOMAIN,
    }


def sentence(sender: str = "") -> str:
    """What follows "Type the 6-digit code we sent to <address>." in the same paragraph."""
    return (
        f" <span data-mail-from{'' if sender else ' hidden'}>It comes from "
        f'<span class="from">{html.escape(sender)}</span>. </span>'
        "If you don't see it, look in your spam folder."
    )


def button(sender: str = "", to: str = "") -> str:
    """The line under "Send a new code" (UI-91, one link per line): hidden until the page's script (``JS``) or, when the
    server already knows the address the code went TO, the server finds a provider for it."""
    table = html.escape(json.dumps(data(sender), separators=(",", ":")), quote=True)
    found = provider_for(to, sender)
    shown = f' href="{html.escape(found[1], quote=True)}"' if found else " hidden"
    return (
        f'<a class="quiet" data-open-mail target="_blank" rel="noopener" '
        f'data-providers="{table}"{shown}>{html.escape(found[0]) if found else ""}</a>'
    )


# For a wizard's own script: `openMail(section, address)` shows the button for the address the
# person typed (or hides it); `mailFrom(section, info)` takes a newer `data()` from the server
# (the set-up wizard learns the sender only once mail is switched on).
JS = """
  function mailTable(sc) {
    const a = sc.querySelector('[data-open-mail]'); if (!a) return null;
    try { return JSON.parse(a.dataset.providers || '{}'); } catch (_) { return {}; }
  }
  function openMail(sc, address) {
    const a = sc.querySelector('[data-open-mail]'), t = mailTable(sc); if (!a || !t) return;
    const v = String(address || '').trim().toLowerCase(), at = v.split('@');
    const ok = at.length === 2 && at[0] && at[1] && !/\\s/.test(v) && t.domains
      && Object.prototype.hasOwnProperty.call(t.domains, at[1]);
    const p = ok ? (t.open || [])[t.domains[at[1]]] : null;
    a.hidden = !p;
    if (p) { a.href = p[1]; a.textContent = p[0]; }
    else { a.removeAttribute('href'); a.textContent = ''; }
  }
  function mailFrom(sc, info) {
    const a = sc.querySelector('[data-open-mail]'), s = sc.querySelector('[data-mail-from]');
    if (!info || typeof info !== 'object') return;
    if (a) a.dataset.providers = JSON.stringify(info);
    if (s) { s.hidden = !info.from; s.querySelector('.from').textContent = info.from || ''; }
  }
"""
