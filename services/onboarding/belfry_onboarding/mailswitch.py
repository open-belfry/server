"""Whether a channel takes e-mail at all: "Reachable by e-mail" (CH-128, docs/mail.md).

One switch per channel, group or event chat. Off: mail to any of its addresses is refused with a
permanent 550 (at RCPT, and again at DATA), nothing is posted, copied or forwarded, and nobody
answers as the channel. Its addresses stay its own (``mail.channel_id`` does not look here: no
username or other channel takes them) and its alias, shared inbox and forward are kept.

- The setting is the belfry's, like the address: register param ``belfry.mail_on.<channel>``,
  "1" or "0", changed through ``POST /api/mail-alias`` (mailalias.py). REGISTER=belfry only: with
  Odoo every channel takes mail, as before.
- Never set: ON for a channel older than the switch, OFF for a later one. "Older" = its first
  kind 9007 on the groups relay is dated before ``belfry.mail_switch.since``, the moment this
  belfry first started with the switch (``start``). Not known (no 9007, the relay not
  answering, no such moment yet): ON, mail that works today is never lost. Also ON for a later
  channel somebody set up for mail: a chosen address, a forward, or its shared inbox.
- Cost per mail: the params are SQLite reads, so a change counts at once; a channel's creation
  never changes and is kept in memory; the shared inbox is asked only for a later channel that
  was never set (``mail.inbox_on``, kept a minute).
"""

from __future__ import annotations

import logging
import time

from .core import Services

log = logging.getLogger(__name__)

PARAM = "belfry.mail_on."  # + channel → "1" | "0"
SINCE = "belfry.mail_switch.since"  # when this belfry first started with the switch
UNKNOWN_SECONDS = 60  # a creation the relay does not know is asked again after this

_made: dict[str, int] = {}  # channel → when it was made
_unknown: dict[str, float] = {}  # channel → when the relay last knew no creation


def own(svc: Services) -> bool:
    from .register import Register

    return isinstance(svc.odoo, Register)


def forget() -> None:
    """Tests: what is kept in memory."""
    _made.clear()
    _unknown.clear()


def start(svc: Services) -> None:
    """At every start: the first one writes down when the switch went live here, before any
    default channel is made (app.py)."""
    if own(svc) and not svc.odoo.param(SINCE, ""):
        svc.odoo.set_param(SINCE, str(int(time.time())))
        log.info("mail: channels made from now on take no e-mail until it is turned on")


def _since(svc: Services) -> int:
    value = str(svc.odoo.param(SINCE, "") or "")
    return int(value) if value.isdigit() else 0


def made_at(svc: Services, channel: str) -> int | None:
    """When CHANNEL was made (its first kind 9007), None when that can't be told."""
    from . import followers, mail

    if channel in _made:
        return _made[channel]
    asked = _unknown.get(channel)
    if asked is not None and time.monotonic() - asked < UNKNOWN_SECONDS:
        return None
    try:
        got = followers._relay(svc)
        if got is None:
            return None
        relay, sign = got
        found = relay.query([{"kinds": [9007], "#h": [channel], "limit": 50}], sign) or []
    except Exception as exc:  # noqa: BLE001 — not known: the channel keeps taking mail
        log.info("mail: creation of %s not read: %s", channel, type(exc).__name__)
        return None
    dates = [
        int(e.get("created_at") or 0)
        for e in found
        if e.get("kind") == 9007 and mail.tag(e, "h") == channel
    ]
    if not dates:
        _unknown[channel] = time.monotonic()
        return None
    _unknown.pop(channel, None)
    _made[channel] = min(dates)
    return _made[channel]


def is_on(svc: Services, channel: str, fresh: bool = False) -> bool:
    """Whether CHANNEL is reachable by e-mail. FRESH: the shared inbox as the relay says it now
    (what the settings screen shows), not up to a minute ago."""
    if not own(svc):
        return True
    said = str(svc.odoo.param(PARAM + channel, "") or "")
    if said in ("0", "1"):
        return said == "1"
    since = _since(svc)
    made = made_at(svc, channel) if since else None
    if made is None or made < since:
        return True
    from . import mail, mailalias, mailforward

    if mailalias.custom(svc, channel) or mailforward.load(svc, channel):
        return True
    return (mail.inbox_now if fresh else mail.inbox_on)(svc, channel)


def turn(svc: Services, channel: str, on: bool) -> None:
    if own(svc):
        svc.odoo.set_param(PARAM + channel, "1" if on else "0")


def drop(svc: Services, channel: str) -> None:
    """Nothing is kept about CHANNEL (a test's group that goes away)."""
    if own(svc):
        svc.odoo.drop_param(PARAM + channel)
    _made.pop(channel, None)
    _unknown.pop(channel, None)


__all__ = ["start", "is_on", "turn", "drop", "made_at", "forget"]
