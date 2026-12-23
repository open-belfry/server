"""The tests' browser (docs/tests.md §8): a headless Chromium in its own container (compose
profile ``tests-browser``), driven over the DevTools protocol by the test agent (testagent.py).

One run = one private window (a browser context of its own: no cookie, no storage of another
run), closed at the end. Every request the page makes is held (``Fetch``) and let through only
when it goes to one of the belfry's own names: the browser can read and do nothing elsewhere,
so no payment page of a provider ever opens.

``Browser`` is what the agent's tools need; ``connect`` gives the real one, tests give a fake.
Everything is synchronous (the run has a thread of its own); the WebSocket goes through
wsync.connect like every other in this service.
"""

from __future__ import annotations

import base64
import json
import logging
import socket
import time
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlsplit, urlunsplit

import httpx

from . import wsync

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 1100, 800
CALL_SECONDS = 30.0
LOAD_SECONDS = 15.0
SETTLE = 0.6
TEXT_MAX = 3000
MAX_MESSAGE = 32 * 1024 * 1024  # a screenshot comes as one message


class NotSetUp(Exception):
    """This belfry has no tests' browser (TESTS_BROWSER_URL is empty)."""


class Unreachable(Exception):
    """The tests' browser did not answer."""


class BrowserError(Exception):
    """Something the agent asked could not be done; said in plain words, for the agent."""


class Browser(Protocol):
    def open(self, url: str) -> dict[str, Any]: ...

    def click(self, text: str) -> dict[str, Any]: ...

    def type(self, field: str, text: str) -> dict[str, Any]: ...

    def press_enter(self) -> dict[str, Any]: ...

    def view(self) -> dict[str, Any]: ...

    def wait(self, seconds: float) -> None: ...

    def screenshot(self) -> bytes: ...

    def close(self) -> None: ...


# What the agent is told of a page: its address, title and words, the fields it can fill and
# the things it can click (by their words).
VIEW_JS = (
    """(() => {
const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
const lab = e => ((e.labels && e.labels[0] && e.labels[0].innerText) || e.getAttribute('aria-label')
  || e.placeholder || e.name || e.id || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
const fields = [...document.querySelectorAll(
  'input:not([type=hidden]):not([type=submit]):not([type=button]),textarea,select')]
  .filter(vis).slice(0, 30).map(e => lab(e) + ((e.type === 'checkbox' || e.type === 'radio')
    ? (e.checked ? ' [ticked]' : ' [not ticked]')
    : (e.value ? ' = ' + String(e.value).slice(0, 40) : '')));
const words = e => (e.innerText || e.value || e.getAttribute('aria-label') || '').trim()
  .replace(/\\s+/g, ' ').slice(0, 50);
const buttons = [...new Set([...document.querySelectorAll(
  'button,a[href],[role=button],input[type=submit],input[type=button],summary')]
  .filter(vis).map(words).filter(Boolean))].slice(0, 60);
return JSON.stringify({url: location.href, title: document.title,
  text: (document.body ? document.body.innerText : '').replace(/\\n{3,}/g, '\\n\\n').slice(0, """
    + str(TEXT_MAX)
    + """),
  fields, buttons});
})()"""
)

# The middle of the thing to click, found by its words: the same words first, then words that
# start with them, then words that hold them.
CLICK_JS = """(want => {
const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
const words = e => (e.innerText || e.value || e.getAttribute('aria-label') || '').trim()
  .replace(/\\s+/g, ' ').toLowerCase();
const all = [...document.querySelectorAll(
  'button,a[href],[role=button],[role=switch],[role=tab],input[type=submit],input[type=button],summary,label')]
  .filter(vis);
const w = want.trim().replace(/\\s+/g, ' ').toLowerCase();
const hit = all.find(e => words(e) === w) || all.find(e => words(e).startsWith(w))
  || all.find(e => words(e).includes(w));
if (!hit) return '';
hit.scrollIntoView({block: 'center'});
const r = hit.getBoundingClientRect();
return JSON.stringify({x: r.left + r.width / 2, y: r.top + r.height / 2});
})(%s)"""

# The field to type in, found by its label; emptied and given the focus.
FIELD_JS = """((want, text) => {
const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
const lab = e => ((e.labels && e.labels[0] && e.labels[0].innerText) || e.getAttribute('aria-label')
  || e.placeholder || e.name || e.id || '').trim().replace(/\\s+/g, ' ').toLowerCase();
const all = [...document.querySelectorAll(
  'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=checkbox]):not([type=radio]),textarea,select')]
  .filter(vis);
const w = want.trim().replace(/\\s+/g, ' ').toLowerCase();
const hit = all.find(e => lab(e) === w) || all.find(e => lab(e).startsWith(w))
  || all.find(e => lab(e).includes(w)) || (all.length === 1 ? all[0] : null);
if (!hit) return '';
hit.scrollIntoView({block: 'center'});
if (hit.tagName === 'SELECT') {
  const t = text.trim().toLowerCase();
  const o = [...hit.options].find(
    o => o.text.trim().toLowerCase() === t || o.value.toLowerCase() === t);
  if (!o) return 'no-option';
  hit.value = o.value;
  hit.dispatchEvent(new Event('input', {bubbles: true}));
  hit.dispatchEvent(new Event('change', {bubbles: true}));
  return 'select';
}
hit.focus();
const proto =
  hit.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto, 'value').set.call(hit, '');
hit.dispatchEvent(new Event('input', {bubbles: true}));
return 'input';
})(%s, %s)"""


def _by_address(base: str) -> str:
    """BASE with its host as an IP address: Chromium's DevTools server answers only requests
    whose Host is an address or localhost, never a name such as the container's."""
    u = urlsplit(base)
    host, port = u.hostname or "", u.port or 9222
    try:
        info = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise Unreachable(type(exc).__name__) from None
    four = [i[4][0] for i in info if i[0] == socket.AF_INET]
    six = [i[4][0] for i in info if i[0] == socket.AF_INET6]
    if four:
        return f"{u.scheme}://{four[0]}:{port}"
    if six:
        return f"{u.scheme}://[{six[0]}]:{port}"
    raise Unreachable("no address")


def connect(
    settings: Any, allowed: Callable[[str], bool], make: Callable[..., Any] | None = None
) -> CdpBrowser:
    """A private window in the tests' browser. ALLOWED(host): whether a request may go there
    (the belfry's own names). NotSetUp when this belfry has none, Unreachable when it does
    not answer. MAKE: another kind of window (siteshots.py)."""
    base = (getattr(settings, "tests_browser_url", "") or "").strip().rstrip("/")
    if not base:
        raise NotSetUp
    at = _by_address(base)
    try:
        r = httpx.get(at + "/json/version", timeout=10.0)
        ws_url = str(r.json()["webSocketDebuggerUrl"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise Unreachable(type(exc).__name__) from None
    # the browser names itself by the address it listens on: ours is the one we reached it at
    w, a = urlsplit(ws_url), urlsplit(at)
    ws_url = urlunsplit(("ws", a.netloc, w.path, w.query, ""))
    try:
        ws = wsync.connect(ws_url, open_timeout=10, max_size=MAX_MESSAGE)
    except Exception as exc:  # noqa: BLE001 — whatever the socket says
        raise Unreachable(type(exc).__name__) from None
    browser = (make or CdpBrowser)(ws, allowed)
    try:
        browser.start()
    except Exception as exc:  # noqa: BLE001
        browser.close()
        raise Unreachable(type(exc).__name__) from None
    return browser


class CdpBrowser:
    def __init__(self, ws: Any, allowed: Callable[[str], bool]):
        self.ws, self.allowed = ws, allowed
        self.n = 0
        self.session = ""
        self.context = ""
        self.target = ""
        self.loaded = False
        self.refused = ""  # the host of a page that was not let through

    # ── the wire ────────────────────────────────────────────────────────────────────────────
    def _send(self, method: str, params: dict[str, Any] | None = None, top: bool = False) -> int:
        self.n += 1
        msg: dict[str, Any] = {"id": self.n, "method": method, "params": params or {}}
        if self.session and not top:
            msg["sessionId"] = self.session
        self.ws.send(json.dumps(msg))
        return self.n

    def _read(self, seconds: float) -> dict[str, Any] | None:
        try:
            raw = self.ws.recv(timeout=max(0.01, seconds))
        except TimeoutError:
            return None
        try:
            msg = json.loads(raw)
        except ValueError:
            return None
        return msg if isinstance(msg, dict) else None

    def _call(
        self, method: str, params: dict[str, Any] | None = None, top: bool = False
    ) -> dict[str, Any]:
        want = self._send(method, params, top)
        until = time.monotonic() + CALL_SECONDS
        while time.monotonic() < until:
            msg = self._read(until - time.monotonic())
            if msg is None:
                continue
            if msg.get("id") == want:
                if "error" in msg:
                    raise BrowserError("The browser refused that.")
                return msg.get("result") or {}
            self._event(msg)
        raise BrowserError("The browser did not answer in time.")

    def _pump(self, seconds: float, until_loaded: bool = False) -> None:
        """Let the page go on for SECONDS: its requests are judged, its events noted."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and not (until_loaded and self.loaded):
            msg = self._read(min(0.25, end - time.monotonic()))
            if msg is not None:
                self._event(msg)

    def _event(self, msg: dict[str, Any]) -> None:
        method, p = msg.get("method"), msg.get("params") or {}
        if method == "Fetch.requestPaused":
            url = str((p.get("request") or {}).get("url") or "")
            u = urlsplit(url)
            ok = u.scheme in ("data", "blob", "about") or (
                u.scheme in ("http", "https") and self.allowed(u.hostname or "")
            )
            if ok:
                self._send("Fetch.continueRequest", {"requestId": p.get("requestId")})
            else:
                if p.get("resourceType") == "Document":
                    self.refused = u.hostname or "elsewhere"
                self._send(
                    "Fetch.failRequest",
                    {"requestId": p.get("requestId"), "errorReason": "BlockedByClient"},
                )
        elif method == "Page.loadEventFired":
            self.loaded = True
        elif method == "Page.javascriptDialogOpening":
            self._send("Page.handleJavaScriptDialog", {"accept": True})

    # ── a window of its own ─────────────────────────────────────────────────────────────────
    def start(self) -> None:
        self.context = self._call("Target.createBrowserContext", {"disposeOnDetach": True})[
            "browserContextId"
        ]
        self.target = self._call(
            "Target.createTarget",
            {
                "url": "about:blank",
                "browserContextId": self.context,
                "width": WIDTH,
                "height": HEIGHT,
            },
        )["targetId"]
        self.session = self._call(
            "Target.attachToTarget", {"targetId": self.target, "flatten": True}
        )["sessionId"]
        self._call("Page.enable")
        self._call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
        self._call(
            "Emulation.setDeviceMetricsOverride",
            {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": False},
        )

    def close(self) -> None:
        try:
            if self.target:
                self._call("Target.closeTarget", {"targetId": self.target}, top=True)
            if self.context:
                self._call(
                    "Target.disposeBrowserContext", {"browserContextId": self.context}, top=True
                )
        except Exception:  # noqa: BLE001 — the socket closes anyway
            pass
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass

    # ── what the agent does ─────────────────────────────────────────────────────────────────
    def _js(self, expression: str) -> Any:
        got = self._call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        return (got.get("result") or {}).get("value")

    def _settle(self) -> None:
        """After something that may load a page: a moment, then until the page is whole."""
        self._pump(1.0)
        end = time.monotonic() + 8.0
        while time.monotonic() < end:
            try:
                if self._js("document.readyState") == "complete":
                    break
            except BrowserError:
                pass  # between two pages
            self._pump(0.4)
        self._pump(SETTLE)

    def open(self, url: str) -> dict[str, Any]:
        self.loaded, self.refused = False, ""
        got = self._call("Page.navigate", {"url": url})
        self._pump(LOAD_SECONDS, until_loaded=True)
        if self.refused:
            raise BrowserError(
                "That address is not one of this belfry's own: only its own sites open here."
            )
        if got.get("errorText"):
            raise BrowserError("The page did not open.")
        self._pump(SETTLE)
        return self.view()

    def view(self) -> dict[str, Any]:
        self._pump(0.05)
        try:
            data = json.loads(self._js(VIEW_JS) or "{}")
        except (ValueError, TypeError):
            data = {}
        return data if isinstance(data, dict) else {}

    def click(self, text: str) -> dict[str, Any]:
        spot = self._js(CLICK_JS % json.dumps(str(text)))
        if not spot:
            raise BrowserError("Nothing to click with those words is on the page.")
        at = json.loads(spot)
        self.refused = ""
        base = {"x": at["x"], "y": at["y"], "button": "left", "clickCount": 1}
        self._call("Input.dispatchMouseEvent", {**base, "type": "mouseMoved"})
        self._call("Input.dispatchMouseEvent", {**base, "type": "mousePressed"})
        self._call("Input.dispatchMouseEvent", {**base, "type": "mouseReleased"})
        self._settle()
        if self.refused:
            raise BrowserError("That leads away from this belfry's own sites: it was not opened.")
        return self.view()

    def type(self, field: str, text: str) -> dict[str, Any]:
        how = self._js(FIELD_JS % (json.dumps(str(field)), json.dumps(str(text))))
        if not how:
            raise BrowserError("No field with that name is on the page.")
        if how == "no-option":
            raise BrowserError("That list has no such choice.")
        if how == "input":
            self._call("Input.insertText", {"text": str(text)})
        self._pump(0.3)
        return self.view()

    def press_enter(self) -> dict[str, Any]:
        key = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "text": "\r"}
        self.refused = ""
        self._call("Input.dispatchKeyEvent", {**key, "type": "keyDown"})
        self._call("Input.dispatchKeyEvent", {**key, "type": "keyUp"})
        self._settle()
        return self.view()

    def wait(self, seconds: float) -> None:
        self._pump(max(0.0, min(float(seconds), 10.0)))

    def screenshot(self) -> bytes:
        got = self._call("Page.captureScreenshot", {"format": "jpeg", "quality": 70})
        return base64.b64decode(got.get("data") or "")


__all__ = ["Browser", "BrowserError", "CdpBrowser", "NotSetUp", "Unreachable", "connect"]
