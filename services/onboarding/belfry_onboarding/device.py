"""A short label for the device that opened a session ("Safari on iPhone"), from its User-Agent.

Stored after the app's name in the signer's connection name ("Chat · Safari on iPhone") so the
member can tell their sessions apart; never more than a browser and a system.

A phone app says what it runs on itself (the ``device`` field of the call that makes its
session: "Pixel 8"): free text, kept after the app's name only when that name is one of the
phone apps' own ("Belfry for Android · Pixel 8"). For any other name the device part is a known
browser/system label or nothing, so no name an app or an admin chose reads as another app's
(``split``; discovery.chat_session decides on the app part). A device a session names for
itself afterwards is kept in the register (sessionnames.py), never in the name.
"""

from __future__ import annotations

import contextvars
import re
from typing import Any

DEVICE_MAX = 40  # characters of a device a client names
NAME_MAX = 60  # what the signer clients keep of a connection's name (create_bunker)

SEP = " · "

_BROWSERS = (
    (r"EdgA?/|Edg/", "Edge"),
    (r"OPR/|Opera", "Opera"),
    (r"SamsungBrowser/", "Samsung Internet"),
    (r"Firefox/|FxiOS/", "Firefox"),
    (r"CriOS/|Chrome/|Chromium/", "Chrome"),
    (r"Safari/", "Safari"),
)
_SYSTEMS = (
    (r"iPhone", "iPhone"),
    (r"iPad", "iPad"),
    (r"Android", "Android"),
    (r"Windows", "Windows"),
    (r"Mac OS X|Macintosh", "Mac"),
    (r"CrOS", "ChromeOS"),
    (r"Linux", "Linux"),
)


def label(ua: str | None) -> str:
    ua = (ua or "")[:400]
    browser = next((n for p, n in _BROWSERS if re.search(p, ua)), "")
    system = next((n for p, n in _SYSTEMS if re.search(p, ua)), "")
    if browser and system:
        return f"{browser} on {system}"
    return browser or system


def system(ua: str | None) -> str:
    """Only the system of a User-Agent ("Android"): what a phone app's own requests tell."""
    ua = (ua or "")[:400]
    return next((n for p, n in _SYSTEMS if re.search(p, ua)), "")


def clean(value: Any) -> str:
    """The device a client named, as it is kept: a string, trimmed, 1 to 40 characters, no
    control characters, the separator replaced by a space. "" for anything else (never an
    error: older apps send nothing)."""
    if not isinstance(value, str):
        return ""
    text = re.sub(r" {2,}", " ", value.replace(SEP.strip(), " ")).strip()
    if not 1 <= len(text) <= DEVICE_MAX or not _free(text):
        return ""
    return text


def _free(text: str) -> bool:
    """A device part a phone app's name may carry: printable, no separator."""
    return bool(text) and text.isprintable() and SEP.strip() not in text


def join(app: str, d: str) -> str:
    """APP and the device D as one connection name, never longer than the signer keeps (a cut
    name must still split into the same app)."""
    d = d[: max(0, NAME_MAX - len(app) - len(SEP))].strip() if d else ""
    return f"{app}{SEP}{d}" if d else app


def name(app: str, ua: str | None) -> str:
    return join(app, label(ua))


def split(full: str | None) -> tuple[str, str]:
    """(app, device) from a stored connection name; device is "" for older names.

    The device part is one of the known browser/system labels; only after one of the phone
    apps' own names (apps.native_names) it may be the free text the app sent. Anything else
    is one name, whole: "Evil · Chat" is the app "Evil · Chat"."""
    full = full or ""
    app, sep, d = full.rpartition(SEP)
    if sep and d in _KNOWN:
        return app, d
    if sep and app in _native() and len(d) <= DEVICE_MAX and _free(d.strip()):
        return app, d.strip()
    return full, ""


def _native() -> set[str]:
    from .apps import native_names

    return native_names()


# ── what the request that makes a session said ──────────────────────────────────────────────
_heard: contextvars.ContextVar[tuple[str, str]] = contextvars.ContextVar("device", default=("", ""))


def heard(agent: Any, hint: Any = None) -> None:
    """Called by an endpoint that may make a session: the request's User-Agent and the body's
    ``device``. Kept for this request only (its task, and the worker thread its work runs in);
    the code that names the session reads it back with ``current``."""
    _heard.set((str(agent or "")[:400], clean(hint)))


def current() -> tuple[str, str]:
    """(User-Agent, the device the client named) of this request; ("", "") outside one."""
    return _heard.get()


_KNOWN = (
    {f"{b} on {s}" for _, b in _BROWSERS for _, s in _SYSTEMS}
    | {n for _, n in _BROWSERS}
    | {n for _, n in _SYSTEMS}
)
