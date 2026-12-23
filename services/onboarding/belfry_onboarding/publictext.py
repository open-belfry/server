"""What people write that the public website must not show (PRIV-53): e-mail addresses outside
the belfry's own domains, and phone numbers. The message itself is never changed: members read
it whole in the chat, and its author reads it whole on the website.

Only for text shown to someone who has not proven to be its author. A guess, by shape: it can
miss a number written in words, and it leaves alone what only looks like one (dates, prices,
bank accounts, long ids inside a link)."""

from __future__ import annotations

import re
from collections.abc import Iterable

MAIL = "[e-mail hidden]"
PHONE = "[phone number hidden]"

_MAIL = re.compile(
    r"(?:mailto:)?(?<![\w.+%@-])([\w.+%-]{1,64})@([a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63})+)", re.I
)
# links that are a phone number: whole, whatever follows
_PHONE_LINK = re.compile(
    r"tel:\+?[\d().\s-]{6,20}\d|(?:https?://)?(?:wa\.me|(?:api|chat)\.whatsapp\.com/send/?\?phone=|"
    r"t\.me|signal\.me/\#p)/?\+?\d{7,15}\S*",
    re.I,
)
# left alone: other links, Nostr addresses, dates, bank accounts
_KEEP = re.compile(
    r"https?://\S+|nostr:\S+|\b(?:npub|note|nevent|naddr|nprofile)1[a-z0-9]+|"
    r"\b20\d\d[-./](?:0?[1-9]|1[0-2])[-./](?:0?[1-9]|[12]\d|3[01])\b|"
    r"\b(?:0?[1-9]|[12]\d|3[01])[-./](?:0?[1-9]|1[0-2])[-./](?:20)?\d\d\b|"
    r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b|\b[0-9a-f]{16,}\b",
)
_SEP = r"[   ./()-]{0,3}"
_PHONE = re.compile(
    # +43 660 3632215, 0043 660…, (+32) 470…, also with a word right behind it
    rf"(?<![\w+])\(?(?:\+|00){_SEP}[1-9](?:{_SEP}\d){{6,14}}(?!\d)|"
    # 0470 12 34 56, 02/123.45.67, 0660-3632215: 9 to 12 digits from a 0
    rf"(?<![\w+.,/-])\(?0[1-9](?:{_SEP}\d){{7,10}}(?!\w)|"
    # (555) 123-4567, 555-123-4567
    r"(?<![\w+.,/-])(?:\(\d{3}\) ?|\d{3}[-. ])\d{3}[-. ]\d{4}(?!\w)"
)

# a Markdown link whose address was hidden: its words stay
# (possessive: what stands between two brackets is read once, however long the text is)
_EMPTY_LINK = re.compile(
    r"\[([^\[\]]*+(?:\[[^\[\]]*+\])?+[^\[\]]*+)\]\(\[(?:e-mail|phone number) hidden\]\)"
)


def hide(text: str, own: Iterable[str] = ()) -> str:
    """TEXT without the addresses outside OWN (the belfry's domains, and what is under them)
    and without phone numbers."""
    if not text:
        return text
    mine = [d.lower().strip(".") for d in own if d]

    def mail(m: re.Match[str]) -> str:
        host = m.group(2).lower()
        return m.group(0) if any(host == d or host.endswith("." + d) for d in mine) else MAIL

    text = _PHONE_LINK.sub(PHONE, _MAIL.sub(mail, text))
    out, at = [], 0
    for m in _KEEP.finditer(text):  # what is kept splits the text: a number never spans it
        out += [_PHONE.sub(PHONE, text[at : m.start()]), m.group(0)]
        at = m.end()
    out.append(_PHONE.sub(PHONE, text[at:]))
    return _EMPTY_LINK.sub(r"\1", "".join(out))
