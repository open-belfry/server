"""One picture of a version of the website that came without any (docs/website-versions.md): the
first page it changed, at 1280×800, taken once in the tests' browser (testbrowser.py) and kept on
the belfry's own Blossom server.

The version is not asked over the network: the browser's requests for its address are answered
here from the version's own files (homepage.Pinned, every hash checked), so no certificate is
made for it and the picture can't be of anything else. Requests to the belfry's other names go
through, as in the tests; everything else is refused.

One worker, behind the page, never more than PER_DAY pictures a day.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import mimetypes
import threading
import time
from typing import Any
from urllib.parse import unquote, urlsplit

from . import homepage, sitediff, siteversions, testbrowser
from .core import Services

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 1280, 800
PER_DAY = 30
AGAIN = 600.0  # after a browser that did not answer
_state: dict[str, Any] = {"busy": False, "day": "", "taken": 0, "not_before": 0.0}
_lock = threading.Lock()


def page_of(v: siteversions.Version, seen: sitediff.Seen | None = None) -> str:
    """The address of the first page V changed for a visitor (SEEN; any changed page when that
    isn't known): the nearest to the root; "/" when it changed no page."""
    c = seen or v.change
    pages = [p for p in [*c.changed, *c.added] if p.endswith(".html")] if c else []
    pages = [p for p in pages if not p.endswith(("/" + homepage.PAGE_FOR_ANY, "/404.html"))]
    if not pages:
        return "/"
    first = min(pages, key=lambda p: (p.count("/"), not p.endswith("/index.html"), p))
    return first.removesuffix("index.html")


class Window(testbrowser.CdpBrowser):
    """A private window in which HOST is that version and nothing else."""

    host = ""
    site: homepage.Pinned

    def _event(self, msg: dict[str, Any]) -> None:
        p = msg.get("params") or {}
        req = p.get("request") or {}
        u = urlsplit(str(req.get("url") or ""))
        if msg.get("method") != "Fetch.requestPaused" or u.hostname != self.host:
            super()._event(msg)
            return
        status, headers, body = 404, {"Content-Type": "text/plain"}, b"Not found"
        if req.get("method") == "GET":
            wanted = unquote(u.path) or "/"
            paths = self.site._site.paths  # type: ignore[union-attr]
            path = next((c for c in homepage.candidate_paths(wanted) if c in paths), None)
            path = path or homepage.fallback_path(wanted, paths)
            if path:
                try:
                    body = asyncio.run(_blob(self.site, paths[path]))
                    kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
                    status = 200
                    headers = {
                        "Content-Type": kind,
                        "Content-Security-Policy": homepage.NSITE_CSP,
                    }
                except homepage.HomepageError:
                    pass
        self._send(
            "Fetch.fulfillRequest",
            {
                "requestId": p.get("requestId"),
                "responseCode": status,
                "responseHeaders": [{"name": k, "value": x} for k, x in headers.items()],
                "body": base64.b64encode(body).decode(),
            },
        )


async def _blob(site: homepage.Pinned, sha: str) -> bytes:
    try:
        return (await site.blob(sha, site._site.servers))[0]  # type: ignore[union-attr]
    finally:  # each request has an event loop of its own: so has the client
        client, site._client = site._client, None
        if client is not None:
            await client.aclose()


def take(svc: Services, v: siteversions.Version, seen: sitediff.Seen | None = None) -> bytes:
    """The picture (a JPEG)."""
    from .testagent import own_host

    window = testbrowser.connect(svc.settings, lambda host: own_host(svc, host), Window)
    try:
        address = siteversions.url(svc, v)
        window.host = urlsplit(address).hostname  # type: ignore[attr-defined]
        window.site = homepage.Pinned(svc.settings, v.paths, v.servers, v.id)  # type: ignore[attr-defined]
        window._call(
            "Emulation.setDeviceMetricsOverride",
            {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": False},
        )
        window.open(address.rstrip("/") + page_of(v, seen))
        window.wait(1.5)
        return window.screenshot()
    finally:
        window.close()


def _one(svc: Services, v: siteversions.Version, seen: sitediff.Seen | None) -> bool:
    """Take and keep V's picture. False: the browser doesn't answer, leave the others too."""
    from . import drops

    try:
        body = take(svc, v, seen)
        if not body:
            raise testbrowser.BrowserError("empty")
        tag = drops.upload(svc, [("", "image/jpeg", body)])[0]
        shot = next(x[4:] for x in tag if x.startswith("url "))
    except (testbrowser.NotSetUp, testbrowser.Unreachable):
        _state["not_before"] = time.monotonic() + AGAIN
        return False
    except Exception as exc:  # noqa: BLE001 — this version stays without a picture
        log.warning("website versions: no picture: %s", type(exc).__name__)
        shot = "none"
    siteversions.record(svc, v.id, shot=shot)
    return True


def want(svc: Services, vs: list[siteversions.Version], known: dict[str, Any]) -> bool:
    """Take the pictures VS lack, behind the answer. False: nothing to do, or not now."""
    if not (getattr(svc.settings, "tests_browser_url", "") or "").strip():
        return False
    # after what it changed was worked out (siteversions.want): the picture is of that page
    ready = [v for v in vs if known[v.id].asked or not v.change or v.change.none]
    todo = [v for v in ready if not known[v.id].shots and not known[v.id].shot]
    with _lock:
        if not todo or _state["busy"] or time.monotonic() < _state["not_before"]:
            return False
        _state["busy"] = True

    def work() -> None:
        try:
            for v in todo:
                day = time.strftime("%Y-%m-%d", time.gmtime())
                if _state["day"] != day:
                    _state.update(day=day, taken=0)
                if _state["taken"] >= PER_DAY:
                    return
                _state["taken"] += 1
                if not _one(svc, v, known[v.id].seen):
                    return
        finally:
            _state["busy"] = False

    threading.Thread(target=work, name="website-pictures", daemon=True).start()
    return True
