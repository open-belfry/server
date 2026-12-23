"""Which pages a visitor sees differently between two versions (sitediff.py)."""

from __future__ import annotations

import hashlib
import time

import pytest

from belfry_onboarding import sitediff
from belfry_onboarding.sitediff import NOTHING, compare, items, words


def h(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def nextjs(
    build: str,
    css: str,
    chunks: tuple[str, str],
    price: str = "€200",
    photo: str = "/osv-photos/village-11.avif",
    link: str = "/apply",
    module: str = "a71539c9-module__T19VSG",
) -> bytes:
    """A page as ``next build`` (static export, Turbopack) writes it."""
    a, b = chunks
    return f"""<!DOCTYPE html><!--{build}--><html lang="en"><head><meta charSet="utf-8"/>
<link rel="preload" as="image" href="{photo}"/>
<link rel="preload" href="/_next/static/media/0e54dc4a88da75bb-s.p.{a}.woff2" as="font"
 crossorigin=""/>
<link rel="stylesheet" href="/_next/static/chunks/{css}.css" data-precedence="next"/>
<script src="/_next/static/chunks/{a}.js" async=""></script>
<script src="/_next/static/chunks/turbopack-{b}.js" async=""></script>
<title>Tickets | Village</title>
<script src="/_next/static/chunks/{b}.js" noModule=""></script></head>
<body class="geist_{module}__variable antialiased"><div hidden=""><!--$--><!--/$--></div>
<nav><a class="flex" href="/"><img alt="Village" data-nimg="1" src="/logo.svg"/></a></nav>
<main><h1>Tickets</h1><p>The two weeks: {price}<!-- --> + VAT</p>
<img alt="The big room" srcSet="/_next/static/media/room.{a}.webp 1x,
 /_next/static/media/room.{a}.webp 2x"
 src="/_next/static/media/room.{a}.webp"/><img alt="Table" src="{photo}"/>
<a href="{link}">Apply →</a></main>
<script>(self.__next_f=self.__next_f||[]).push([0])</script>
<script>self.__next_f.push([1,"0:{{\\"P\\":null,\\"b\\":\\"{build}\\",\\"c\\":[\\"\\",\\"tickets\\"]}}"])</script>
</body></html>""".encode()


CSS = (
    "@font-face{{font-family:Geist;src:url(../media/0e54dc4a88da75bb-s.p.{x}.woff2)}}"
    ".geist_{m}__variable{{--font:Geist}}.btn{{color:{c}}}"
)
OLD = dict(build="x7Gh2kQp9LmZ4", css="3kyt4ku9dhink", chunks=("2lnvn2zgodg97", "0c-25jb10-7s8"))
NEW = dict(build="Rt5vWq8NbYc1D", css="068depft7kp--", chunks=("3qwcx52rd3_w6", "1m55jw5kdan_h"))
MODULES = ("a71539c9-module__T19VSG", "b82640d0-module__8Li5zG")


def build(b: dict, n: int, colour: str = "red", script: bytes = b"js", **page) -> dict[str, bytes]:
    a = b["chunks"][0]
    m = MODULES[n]
    return {
        "/index.html": nextjs(**b, module=m, price="see tickets"),
        "/tickets/index.html": nextjs(**b, module=m, **page),
        "/tickets/index.txt": b["build"].encode(),
        "/404.html": nextjs(**b, module=m, price="no"),
        "/_not-found/index.html": nextjs(**b, module=m, price=b["build"]),
        f"/_next/static/chunks/{b['css']}.css": CSS.format(x=a, c=colour, m=m).encode(),
        f"/_next/static/chunks/{a}.js": script,
        f"/_next/static/media/0e54dc4a88da75bb-s.p.{a}.woff2": b"font",
        f"/_next/static/media/room.{a}.webp": b"room",
        f"/_next/static/{b['build']}/_buildManifest.js": b["build"].encode(),
        "/osv-photos/village-11.avif": b"photo",
        "/logo.svg": b"<svg/>",
    }


def look(before: dict[str, bytes], after: dict[str, bytes]) -> sitediff.Seen:
    sides = {"before": before, "after": after}
    return compare(
        {p: h(b) for p, b in before.items()},
        {p: h(b) for p, b in after.items()},
        lambda side, path, sha: sides[side][path],
    )


def test_a_new_build_of_the_same_site_changes_nothing_visible():
    before, after = build(OLD, 0), build(NEW, 1)
    assert before["/tickets/index.html"] != after["/tickets/index.html"]
    s = look(before, after)
    assert items(s) == [] and not s.look and not s.scripts
    assert words(s) == NOTHING


@pytest.mark.parametrize(
    "page",
    [
        {"price": "€300"},
        {"photo": "/osv-photos/village-14.avif"},
        {"link": "/apply?from=tickets"},
    ],
)
def test_the_words_a_picture_or_a_link_make_a_page_changed(page):
    s = look(build(OLD, 0), build(NEW, 1, **page))
    assert items(s) == [("/tickets/", "changed")] and words(s) == "/tickets/ changed."


def test_the_same_picture_under_the_same_name_with_another_content():
    after = build(NEW, 1) | {"/logo.svg": b"<svg>new</svg>"}
    assert [a for a, _ in items(look(build(OLD, 0), after))] == [
        "/ (front page)",
        "/tickets/",
        "the “page not found” page",
    ]
    after = build(NEW, 1)
    after["/_next/static/media/room.3qwcx52rd3_w6.webp"] = b"another room"
    assert len(items(look(build(OLD, 0), after))) == 3


def test_other_styles_are_said_once_and_scripts_only_when_nothing_else_is():
    s = look(build(OLD, 0), build(NEW, 1, colour="blue"))
    assert s.look and items(s) == [] and words(s) == sitediff.LOOK
    s = look(build(OLD, 0), build(NEW, 1, colour="blue", price="€1"))
    assert words(s) == f"/tickets/ changed. {sitediff.LOOK}"
    s = look(build(OLD, 0), build(NEW, 1, script=b"other"))
    assert words(s) == f"{NOTHING} {sitediff.SCRIPTS}"
    # styles written in the page itself
    a, b = b"<style>p{color:red}</style><p>x", b"<style>p{color:blue}</style><p>x"
    s = look({"/index.html": a}, {"/index.html": b})
    assert s.look and items(s) == []


def test_pages_and_documents_that_come_and_go():
    before = build(OLD, 0) | {"/rules.pdf": b"1", "/old.html": b"x", "/villagers/_.html": b"v"}
    after = build(NEW, 1) | {"/rules.pdf": b"2", "/program/index.html": b"p"}
    assert dict(items(look(before, after))) == {
        "/rules.pdf": "changed",
        "/program/": "added",
        "/old": "removed",
        "/villagers/…": "removed",
    }


def test_names_with_a_builds_hash():
    for name in (
        "/_next/static/chunks/068depft7kp--.css",
        "/assets/index-DkLmNopQ.css",
        "/assets/index-B8Ni4645.css",
        "/assets/index.8f7d0b2c.css",
        "/assets/index-Ab_3-xYz.css",
    ):
        assert re_hash(name), name
    for name in (
        "/photos/big-mountains.webp",
        "/img-20261125.jpg",
        "/style.css",
        "/village-11.avif",
    ):
        assert sitediff.without_hash(name) == name


def re_hash(name: str) -> bool:
    return "*" in sitediff.without_hash(name)


def test_nothing_of_a_page_is_shown_and_odd_names_are_not_written():
    s = look({}, {"/<img src=x>/index.html": b"<script>alert(1)</script>", "/a`b.html": b"y"})
    assert [a for a, _ in items(s)] == ["a page with an unusual address"]
    assert "<" not in words(s) and "`" not in words(s)
    t = time.monotonic()
    assert not sitediff.PLAIN.fullmatch("/" + "a" * 5000 + "!")
    # pages made to be slow or broken to read
    for body in (b"<" * 20000, b"<!--" * 5000, b"<a " * 5000, b"<noscript>" * 5000, b"\xff\xfe<p"):
        look({"/index.html": b"x"}, {"/index.html": body})
    assert time.monotonic() - t < 10


def test_the_limits(monkeypatch):
    before, after = {"/index.html": b"a", "/b.html": b"b"}, {"/index.html": b"c", "/b.html": b"d"}
    for name, value in (("MAX_READS", 3), ("MAX_BYTES", 3), ("MAX_PAGE", 0), ("SECONDS", -1)):
        with monkeypatch.context() as m:
            m.setattr(sitediff, name, value)
            with pytest.raises(sitediff.Unknown):
                look(before, after)
    with pytest.raises(sitediff.Unknown):
        compare({"/index.html": "a"}, {"/index.html": "b"}, lambda *a: None)
    monkeypatch.setattr(sitediff, "KEPT", 3)
    s = look({}, {f"/p{i}.html": b"x" for i in range(5)})
    assert len(s.added) == 3 and s.more == 2 and words(s).endswith("added and 2 more.")
    assert sitediff.from_dict(s.as_dict()) == s
    assert sitediff.from_dict({"failed": 1}) is None and sitediff.from_dict("x") is None


def test_a_calendar_written_again_is_no_change():
    one = b"BEGIN:VEVENT\r\nDTSTAMP:20261222T094500Z\r\nSUMMARY:Lunch\r\nEND:VEVENT\r\n"
    again = one.replace(b"20261222T094500Z", b"20261223T143100Z")
    other = again.replace(b"Lunch", b"Dinner")
    files = {h(b): b for b in (one, again, other)}

    def seen(b: bytes):
        path = "/calendar.ics"
        return compare({path: h(one)}, {path: h(b)}, lambda side, p, sha: files.get(sha))

    assert seen(again).changed == []
    assert seen(other).changed == ["/calendar.ics"]
