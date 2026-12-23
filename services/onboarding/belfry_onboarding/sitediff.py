"""Which pages of the website a visitor sees differently between two versions
(docs/website-versions.md, "What a visitor sees").

A site made by a generator gets new names for its scripts and styles with every build, and every
page that names them is another file, so counting files says nothing. Here each page is read
before and after, and only what a visitor gets from it is compared: its title, its words, its
pictures and where its links go. A picture (or a file a link offers) counts by its content when
the site has it, whatever it is called; scripts, styles, preloads and build ids don't count.

What that can't tell is said apart, once: styles that are other styles once the names of this
build are out of them (``look``), and scripts that are other scripts (``scripts``: a page can be
drawn by its scripts).

The pages are read with the standard library's parser and never shown.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

MAX_READS = 1200  # files read for one comparison
MAX_BYTES = 60_000_000
MAX_PAGE = 2_000_000  # one page or stylesheet
SECONDS = 60.0
KEPT = 150  # pages kept by name; the rest is counted

# Files a visitor opens by themselves, not a page and not a part of one.
DOCUMENTS = (
    ".pdf .md .ics .csv .epub .zip .doc .docx .odt .xls .xlsx .ods .ppt .pptx .odp .mp3 .m4a "
    ".mp4 .webm"
).split()
PLAIN = re.compile(r"/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*(?:[A-Za-z0-9_-][A-Za-z0-9._-]*)?")
# what Next.js writes next to its 404 page; nobody is ever sent there
NOT_A_PAGE = re.compile(r"/_not-found(?:/index)?\.html")

# (side: "before" | "after", path, sha256) → the file, None when it can't be had
Get = Callable[[str, str, str], bytes | None]


class Unknown(Exception):
    """Can't be worked out: too much to read, or a file that isn't there."""


@dataclass
class Seen:
    changed: list[str] = field(default_factory=list)  # paths of the files
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    more: int = 0  # pages beyond KEPT
    look: bool = False
    scripts: bool = False

    @property
    def pages(self) -> int:
        return len(self.changed) + len(self.added) + len(self.removed) + self.more

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def from_dict(d: Any) -> Seen | None:
    if not isinstance(d, dict) or "changed" not in d:
        return None
    lists = {
        k: [p for p in d.get(k) or [] if isinstance(p, str)]
        for k in ("changed", "added", "removed")
    }
    more = d.get("more")
    return Seen(
        **lists,
        more=more if isinstance(more, int) else 0,
        look=bool(d.get("look")),
        scripts=bool(d.get("scripts")),
    )


# ── what a page shows ───────────────────────────────────────────────────────────────────────
_HIDDEN = {"script", "style", "template", "noscript"}
_INLINE = set(
    "a abbr b bdi bdo cite code data em i kbd mark q s small span strong sub sup time u".split()
)
_ASSET = re.compile(
    r"\.(?:js|mjs|css|map|json|woff2?|ttf|otf|png|jpe?g|gif|webp|avif|svg|ico)$", re.I
)


def _hashy(word: str) -> bool:
    """WORD is a build's own name for a file: eight characters or more mixing letters and
    digits, or small and capital letters."""
    if len(word) < 8 or not re.fullmatch(r"[A-Za-z0-9_-]+", word):
        return False
    letters, digits = re.search(r"[A-Za-z]", word), re.search(r"[0-9]", word)
    return bool(letters and digits) or bool(re.search(r"[a-z][A-Z].*[A-Z]|[A-Z]{2,}[a-z]", word))


def without_hash(path: str) -> str:
    """PATH without what a build puts in the name of a file."""
    if "/_next/" in path:
        return "/_next/*" + posixpath.splitext(path)[1].lower()
    folder, name = posixpath.split(path)
    stem, ext = posixpath.splitext(name)
    if _hashy(stem) and "-" not in stem:
        stem = "*"
    # name-<hash>, name.<hash>: the hash may hold a - or _ of its own (Vite), so the last 8 too
    stem = re.sub(r"[._-]([A-Za-z0-9]+)(?=[._-]|$)", lambda m: "-*" if _hashy(m[1]) else m[0], stem)
    if len(stem) > 9 and stem[-9] in "-." and _hashy(stem[-8:]):
        stem = stem[:-9] + "-*"
    return posixpath.join(folder, stem + ext)


class _Page(HTMLParser):
    def __init__(self, address: str, files: dict[str, str]):
        super().__init__(convert_charrefs=True)
        self.address, self.files = address, files
        self.out: list[str] = []
        self.styles: list[str] = []
        self.skip: list[str] = []

    def _file(self, value: str, picture: bool) -> str:
        """What stands for an address of the page: the content of a picture or a document the
        site has; else the address, its build's names taken out."""
        value = value.strip()
        if value[:5].lower() == "data:":
            return "data:" + hashlib.sha256(value.encode()).hexdigest()
        try:
            u = urlsplit(value)
            if u.path == "/_next/image":  # the picture behind Next's resizer
                inner = parse_qs(u.query).get("url", [""])[0]
                return (
                    self._file(inner, picture) if inner and "/_next/image" not in inner else value
                )
            if u.scheme or u.netloc:
                return value
            path = unquote(urlsplit(urljoin(self.address, value)).path)
        except ValueError:
            return value
        sha = self.files.get(path)
        ext = posixpath.splitext(path)[1].lower()
        if sha and (picture or ext in DOCUMENTS or _ASSET.search(path)):
            return sha
        return without_hash(value) if _ASSET.search(path) else value

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.append(tag)
            return
        if tag in _HIDDEN:
            self.skip.append(tag)
            return
        if tag not in _INLINE:
            self.out.append(" ")
        a = {k: v or "" for k, v in attrs}
        if tag in ("img", "source", "video", "audio", "iframe", "embed", "image"):
            for k in ("src", "poster", "href", "xlink:href"):
                if a.get(k):
                    self.out.append(f"\x01{k}={self._file(a[k], tag != 'iframe')}\x02")
            if a.get("srcset"):
                # "a.webp 1x, b.webp 2x": the sizes of one picture
                for part in re.split(r",\s+", a["srcset"]):
                    if part.split():
                        self.out.append(f"\x01srcset={self._file(part.split()[0], True)}\x02")
            if a.get("alt"):
                self.out.append(f"\x01alt={a['alt']}\x02")
        elif tag in ("a", "area", "form"):
            to = a.get("href") or a.get("action")
            if to:
                self.out.append(f"\x01to={self._file(to, False)}\x02")
        elif tag in ("input", "textarea", "button"):
            if a.get("type", "").lower() == "hidden":
                return
            for k in ("placeholder", "value"):
                if a.get(k):
                    self.out.append(f"\x01{k}={a[k]}\x02")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # <script/> has no end of its own in HTML; React writes <img/> and <path/>
        if tag not in _HIDDEN:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag not in _INLINE:
            self.out.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.out.append(data)
        elif self.skip[-1] == "style":
            self.styles.append(data)


def read_page(body: bytes, path: str, files: dict[str, str]) -> tuple[str, list[str]]:
    """(a hash of what a visitor gets from that page, its own styles). FILES: the site's."""
    p = _Page(path.removesuffix("index.html"), files)
    p.feed(body.decode("utf-8", "replace"))
    p.close()
    text = re.sub(r"\s+", " ", "".join(p.out)).strip()
    return hashlib.sha256(text.encode()).hexdigest(), p.styles


_URL = re.compile(r"url\(\s*([\"']?)([^\"')]{1,500})\1\s*\)")
# the names CSS modules make from a file and a hash: geist_a71539c9-module__T19VSG__variable
_MODULE = re.compile(r"(?:_[0-9a-f]{6,8}-module)?__[A-Za-z0-9_-]{5,8}(?=__|[^A-Za-z0-9_-])")


def read_style(css: str, path: str, files: dict[str, str]) -> str:
    """A hash of what a stylesheet says, its build's names taken out."""

    def file(m: re.Match[str]) -> str:
        if m[2][:5].lower() == "data:":
            return m[0]
        try:
            at = unquote(urlsplit(urljoin(path, m[2])).path)
        except ValueError:
            return m[0]
        return f"url({files.get(at) or without_hash(at)})"

    css = _MODULE.sub("__*", _URL.sub(file, css))
    css = re.sub(r"/\*# sourceMappingURL=[^*]*\*/", "", css)
    return hashlib.sha256(re.sub(r"\s+", " ", css).strip().encode()).hexdigest()


def read_calendar(body: bytes) -> list[bytes]:
    """A calendar without the moment it was written, which every build puts in anew."""
    return [x for x in body.splitlines() if not x.upper().startswith(b"DTSTAMP")]


# ── two versions ────────────────────────────────────────────────────────────────────────────
def compare(
    before: dict[str, str], after: dict[str, str], get: Get, seconds: float | None = None
) -> Seen:
    """What a visitor sees differently in AFTER (path → sha256). Unknown when it can't be told,
    or not in SECONDS."""
    until = time.monotonic() + (SECONDS if seconds is None else seconds)
    left = [MAX_READS, MAX_BYTES]

    def read(side: str, path: str, sha: str) -> bytes:
        left[0] -= 1
        if left[0] < 0 or time.monotonic() > until:
            raise Unknown("too much to read")
        body = get(side, path, sha)
        if body is None or len(body) > MAX_PAGE:
            raise Unknown("a file can't be read")
        left[1] -= len(body)
        if left[1] < 0:
            raise Unknown("too much to read")
        return body

    out = Seen()
    was: set[str] = set()
    now: set[str] = set()
    for p in sorted(set(before) | set(after), key=lambda p: (p.count("/"), p)):
        a, b = before.get(p), after.get(p)
        if a == b or NOT_A_PAGE.fullmatch(p):
            continue
        ext = posixpath.splitext(p)[1].lower()
        if ext in DOCUMENTS or ext in (".html", ".htm"):
            if a is None:
                out.added.append(p)
            elif b is None:
                out.removed.append(p)
            elif ext == ".ics":
                if read_calendar(read("before", p, a)) != read_calendar(read("after", p, b)):
                    out.changed.append(p)
            elif ext in DOCUMENTS:
                out.changed.append(p)
            else:
                one, own = read_page(read("before", p, a), p, before)
                two, own2 = read_page(read("after", p, b), p, after)
                if one != two:
                    out.changed.append(p)
                was |= {read_style(s, p, before) for s in own}
                now |= {read_style(s, p, after) for s in own2}
        elif ext == ".css":
            if a:
                was.add(read_style(read("before", p, a).decode("utf-8", "replace"), p, before))
            if b:
                now.add(read_style(read("after", p, b).decode("utf-8", "replace"), p, after))
    out.look = was != now and bool(before)
    out.scripts = bool(before) and _scripts(before) != _scripts(after)
    room = KEPT
    for name in ("changed", "added", "removed"):
        paths = getattr(out, name)
        setattr(out, name, paths[:room])
        out.more += max(0, len(paths) - room)
        room = max(0, room - len(paths))
    return out


def _scripts(files: dict[str, str]) -> set[str]:
    return {
        sha
        for p, sha in files.items()
        if p.endswith((".js", ".mjs"))
        and not p.endswith(
            ("/_buildManifest.js", "/_ssgManifest.js", "/_clientMiddlewareManifest.js")
        )
    }


# ── in words ────────────────────────────────────────────────────────────────────────────────
NOTHING = "Nothing visible changed (a new build)."
LOOK = "The look of the whole site may have changed."
SCRIPTS = "Some of its scripts are different, so what a page does may have changed."


NOT_FOUND = "the “page not found” page"


def address(path: str) -> str:
    """How a visitor knows that file: /tickets/index.html is /tickets/. An odd name (it comes
    from somebody's list of files) is only described."""
    if not PLAIN.fullmatch(path):
        return "a page with an unusual address"
    if path in ("/404.html", "/404/index.html"):
        return NOT_FOUND
    if path == "/index.html":
        return "/ (front page)"
    if path.endswith("/_.html"):
        return path.removesuffix("_.html") + "…"  # one page for every address under it
    if path.endswith("/index.html"):
        return path.removesuffix("index.html")
    return path.removesuffix(".html").removesuffix(".htm")


def items(s: Seen) -> list[tuple[str, str]]:
    """[("/tickets/", "changed"), …], each address once."""
    out: dict[str, str] = {}
    for word in ("changed", "added", "removed"):
        for p in getattr(s, word):
            out.setdefault(address(p), word)
    return sorted(out.items(), key=lambda i: i[0] == NOT_FOUND)  # last: nobody goes there


def title(s: Seen) -> str:
    """A name for a version nobody described, from what it changed."""
    if items(s):
        return words(replace(s, look=False)).rstrip(".")
    return "New styles" if s.look else "A new build"


def words(s: Seen, most: int = 4) -> str:
    """One or two sentences, plain text: "/tickets/ changed, /program/ added."."""
    got = items(s)
    said = []
    if got:
        text = ", ".join(f"{a} {w}" for a, w in got[:most])
        rest = len(got) - most if len(got) > most else 0
        rest += s.more
        said.append(text + (f" and {rest} more" if rest else "") + ".")
    elif not s.look:
        said.append(NOTHING)
        if s.scripts:
            said.append(SCRIPTS)
    if s.look:
        said.append(LOOK)
    return " ".join(said)
