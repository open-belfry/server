"""Markdown of a note (docs/notes.md, "On the web") as HTML: CommonMark's blocks and inline
marks, tables, task lists, strikethrough, fenced code. The text is written by any member and is
shown to anyone, so the shape of this module is its safety:

- every tag and attribute put out is a constant of this file; every word of the text goes
  through ``html.escape`` (``_text``), raw HTML included, which therefore reads as text;
- a link's address is only ever what ``link`` returned for it, a picture's what ``image``
  returned; both get the address as a browser would read it (entities and escapes undone);
- nothing backtracks over the whole text or recurses with it: blocks nest ``DEPTH`` deep, a
  table has ``COLUMNS`` columns, a reference is used ``REFERENCES`` times. 60 000 characters of
  anything render in well under a second and to a bounded page.

pages.render (the renderer of the theme's and the members' pages) knows no pictures, fenced code,
task lists, nested lists or emphasis, and takes a quadratic time on a long run of ``[``: it stays
what it is, for the texts it was made for."""

from __future__ import annotations

import html
import re
from bisect import bisect_left
from collections.abc import Callable
from typing import Any

DEPTH = 10  # quotes and lists inside each other; deeper marks are text
COLUMNS = 40
REFERENCES = 300
RUN = 60  # a longer run of * or _ is text
REL = "nofollow ugc noopener"

_BECH = "023456789acdefghjklmnpqrstuvwxyz"
# a key or an event named in the text, with or without ``nostr:``: never shown as it is
REF = re.compile(
    rf"(?:nostr:)?(?<![a-z0-9])((npub|nprofile|note|nevent|naddr|nsec|nrelay)1[{_BECH}]{{20,5000}})",
    re.I,
)
_HEX = re.compile(r"[0-9a-f]{64}", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u2028\u2029]")
_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_ITEM = re.compile(r"^( {0,3})([-*+]|\d{1,9}[.)])(?: |$)")
_TASK = re.compile(r"^\[([ xX])\] ")
_ATX = re.compile(r"^ {0,3}(#{1,6})(?= |$)")
_SETEXT = re.compile(r"^ {0,3}(=+|-+) *$")
_CELL = re.compile(r"^:?-+:?$")
_PIPE = re.compile(r"(?<!\\)\|")
_DEF = re.compile(
    r"^ {0,3}\[([^\[\]]{1,200})\]: *(?:<([^<>\s]{1,1000})>|([^\s<>]{1,1000}))"
    r"(?: +(?:\"([^\"]{0,300})\"|'([^']{0,300})'))? *$"
)
_SPECIAL = re.compile(r"[\\`*_~\[\]!<&\n]|https?://", re.I)
_TICKS = re.compile(r"`+")
_ENTITY = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z][a-zA-Z0-9]{1,31});")
_URL = re.compile(r"https?://[^\s<>\"`|\\]{1,2000}", re.I)
_AUTO = re.compile(
    r"<(?:((?:https?://|mailto:)[^\s<>]{1,2000})|([\w.+%-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}))>",
    re.I,
)
_DEST = re.compile(
    r"\([ \n]{0,20}+(?:<([^<>\n]{0,2000})>|((?:\\.|[^\s()\\<]|\((?:\\.|[^\s()\\])*+\)){0,2000}+))"
    r"(?:[ \n]{1,20}+(?:\"((?:\\.|[^\"\\]){0,500}+)\"|'((?:\\.|[^'\\]){0,500}+)'))?[ \n]{0,20}+\)"
)
_LABEL = re.compile(r"\[([^\[\]]{0,200})\]")
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
_PUNCT = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_TAG = re.compile(r"<[^<>]*>")
_IMG = re.compile(r'<img [^<>]*?(?: title="([^"<>]*)")?>')


def plain(rendered: str) -> str:
    """The words of what ``render`` made, on one line (a description of the page)."""
    return " ".join(html.unescape(_TAG.sub(" ", rendered)).split())


class _Mark:
    """A run of ``*``, ``_`` or ``~~`` that may open or close emphasis."""

    __slots__ = ("ch", "n", "size", "opens", "closes", "before", "after")

    def __init__(self, ch: str, n: int, opens: bool, closes: bool):
        self.ch, self.n, self.size = ch, n, n
        self.opens, self.closes = opens, closes
        self.before: list[str] = []  # closing tags, in order
        self.after: list[str] = []  # opening tags, innermost first


def _pair(marks: list[_Mark]) -> None:
    """CommonMark's emphasis over the marks of one stretch of text, each looked at once."""
    stack: list[_Mark] = []
    floor: dict[tuple[str, bool, int], int] = {}  # below it no opener fits such a closer
    for d in marks:
        while d.closes and d.n > 0:
            key = (d.ch, d.opens, d.size % 3)
            j = len(stack) - 1
            while j >= floor.get(key, 0):
                o = stack[j]
                odd = (o.closes or d.opens) and (o.size + d.size) % 3 == 0
                if o.ch == d.ch and not (odd and (o.size % 3 or d.size % 3)):
                    break
                j -= 1
            else:
                floor[key] = len(stack)
                break
            o = stack[j]
            use = 2 if o.n >= 2 and d.n >= 2 else 1
            tag = "s" if d.ch == "~" else ("strong" if use == 2 else "em")
            o.n -= use
            d.n -= use
            o.after.append(f"<{tag}>")
            d.before.append(f"</{tag}>")
            del stack[j + (1 if o.n else 0) :]
            for k, v in floor.items():
                floor[k] = min(v, len(stack))
        if d.opens and d.n > 0:
            stack.append(d)


def _join(nodes: list[Any]) -> tuple[str, str]:
    """(HTML, the same without links in it) of the nodes of one stretch of text."""
    _pair([n for n in nodes if isinstance(n, _Mark)])
    full, flat = [], []
    for n in nodes:
        if isinstance(n, _Mark):
            word = "".join(n.before) + n.ch * n.n + "".join(reversed(n.after))
            full.append(word)
            flat.append(word)
        else:
            full.append(n[0])
            flat.append(n[1])
    return "".join(full), "".join(flat)


class _Renderer:
    def __init__(
        self,
        link: Callable[[str], str | None],
        image: Callable[[str], str | None],
        name: Callable[[str], str],
        hide: Callable[[str], str],
        words: Callable[[str], str | None],
    ):
        self.link, self.image, self.name, self.hide, self.words = link, image, name, hide, words
        self.refs: dict[str, tuple[str, str]] = {}
        self.used = 0
        self.ids: dict[str, int] = {}

    # ── words ───────────────────────────────────────────────────────────────────────────────
    def _text(self, s: str) -> str:
        """Words of the text as HTML: the only way they get into the page."""
        out, at = [], 0
        for m in REF.finditer(s):
            out.append(html.escape(self.hide(s[at : m.start()])))
            out.append(html.escape(self.name(m.group(1).lower())))
            at = m.end()
        out.append(html.escape(self.hide(s[at:])))
        return "".join(out)

    def _address(self, url: str) -> str:
        """A web address as words: no key and no long id in it."""
        said = self.words(url)
        if said is not None:
            return html.escape(said)
        return html.escape(_HEX.sub("…", REF.sub("…", self.hide(url))))

    def _anchor(self, url: str, words: str) -> str | None:
        """WORDS (HTML without links) as a link to URL, None when it is no address to link."""
        href = self.link(url)
        if not href:
            return None
        return f'<a href="{html.escape(href)}" rel="{REL}">{words}</a>'

    # ── inline ──────────────────────────────────────────────────────────────────────────────
    def inline(self, s: str) -> str:
        nodes: list[Any] = []
        buf: list[str] = []
        brackets: list[
            tuple[int, bool, int]
        ] = []  # (its node, a picture's, where its label starts)
        dead = 0  # link openers below this one can't make a link: one was made inside them
        ticks: dict[int, list[int]] | None = None

        def flush() -> None:
            if buf:
                word = self._text("".join(buf))
                nodes.append((word, word))
                buf.clear()

        i, end = 0, len(s)
        while i < end:
            m = _SPECIAL.search(s, i)
            if m is None:
                buf.append(s[i:])
                break
            buf.append(s[i : m.start()])
            i = m.start()
            c = s[i]
            if c == "\n":
                if s[max(0, i - 2) : i] == "  ":
                    flush()
                    nodes.append(("<br>\n", " "))
                else:
                    buf.append("\n")
                i += 1
            elif c == "\\":
                nxt = s[i + 1 : i + 2]
                if nxt == "\n":
                    flush()
                    nodes.append(("<br>\n", " "))
                    i += 2
                elif nxt and nxt in _PUNCT:
                    buf.append(nxt)
                    i += 2
                else:
                    buf.append(c)
                    i += 1
            elif c == "`":
                if ticks is None:
                    ticks = {}
                    for t in _TICKS.finditer(s):
                        ticks.setdefault(len(t.group(0)), []).append(t.start())
                size = _TICKS.match(s, i).end() - i  # type: ignore[union-attr]
                at = ticks.get(size, [])
                k = bisect_left(at, i + size)
                if k < len(at):
                    code = s[i + size : at[k]].replace("\n", " ")
                    if code[:1] == code[-1:] == " " and code.strip():
                        code = code[1:-1]
                    flush()
                    word = f"<code>{self._text(code)}</code>"
                    nodes.append((word, word))
                    i = at[k] + size
                else:
                    buf.append(s[i : i + size])
                    i += size
            elif c == "&":
                e = _ENTITY.match(s, i)
                buf.append(html.unescape(e.group(0)) if e else c)
                i = e.end() if e else i + 1
            elif c == "<":
                a = _AUTO.match(s, i)
                if a is None:
                    buf.append(c)
                    i += 1
                    continue
                url = a.group(1) or "mailto:" + a.group(2)
                word = self._address(a.group(1) or a.group(2))
                flush()
                nodes.append((self._anchor(url, word) or word, word))
                i = a.end()
            elif c in "hH":
                u = _URL.match(s, i)
                if u is None or (i and (s[i - 1].isalnum() or s[i - 1] == "_")):
                    buf.append(s[i : m.end()])
                    i = m.end()
                    continue
                url = u.group(0).rstrip(".,:;!?'*_~]")
                while url.endswith(")") and url.count("(") < url.count(")"):
                    url = url[:-1].rstrip(".,:;!?'*_~]")
                if "]" in url and brackets:  # the end of a label: [https://a](https://b)
                    url = url[: url.index("]")]
                if len(url) <= len(m.group(0)):
                    buf.append(s[i : m.end()])
                    i = m.end()
                    continue
                word = self._address(url)
                flush()
                nodes.append((self._anchor(url, word) or word, word))
                i += len(url)
            elif c == "!" and s[i + 1 : i + 2] != "[":
                buf.append(c)
                i += 1
            elif c in "![":
                mark = "![" if c == "!" else "["
                flush()
                nodes.append((mark, mark))
                i += len(mark)
                brackets.append((len(nodes) - 1, c == "!", i))
            elif c == "]":
                got = None
                if brackets:
                    at_node, picture, start = brackets.pop()
                    if picture or len(brackets) >= dead:
                        got = self._target(s, start, i)
                    dead = min(dead, len(brackets))
                if got is None:
                    buf.append(c)
                    i += 1
                    continue
                url, title, i = got
                flush()
                full, flat = _join(nodes[at_node + 1 :])
                del nodes[at_node:]
                if picture:
                    nodes.append(self._picture(url, title, flat))
                    continue
                flat = flat if flat.strip() else self._address(url)
                nodes.append((self._anchor(url, flat) or full or flat, flat))
                dead = len(brackets)
            else:  # * _ ~
                j = i
                while j < end and s[j] == c:
                    j += 1
                n = j - i
                before, after = s[i - 1 : i] if i else " ", s[j : j + 1] or " "
                left = not after.isspace() and (
                    after.isalnum() or before.isspace() or not before.isalnum()
                )
                right = not before.isspace() and (
                    before.isalnum() or after.isspace() or not after.isalnum()
                )
                opens, closes = left, right
                if c == "_":
                    opens = left and (not right or not before.isalnum())
                    closes = right and (not left or not after.isalnum())
                if n > RUN or (c == "~" and n != 2) or not (opens or closes):
                    buf.append(s[i:j])
                else:
                    flush()
                    nodes.append(_Mark(c, n, opens, closes))
                i = j
        flush()
        return _join(nodes)[0]

    def _target(self, s: str, start: int, at: int) -> tuple[str, str, int] | None:
        """Where the label s[START:AT] leads: (address, title, where the text goes on)."""
        m = _DEST.match(s, at + 1)
        if m:
            url = m.group(1) if m.group(1) is not None else m.group(2)
            return self._clean(url), self._clean(m.group(3) or m.group(4) or ""), m.end()
        if not self.refs:
            return None
        n = _LABEL.match(s, at + 1)
        label = (n.group(1) if n else "") or (s[start:at] if at - start <= 200 else "")
        ref = self.refs.get(" ".join(label.lower().split()))
        if ref is None or self.used >= REFERENCES:
            return None
        self.used += 1
        return ref[0], ref[1], n.end() if n else at + 1

    @staticmethod
    def _clean(raw: str) -> str:
        """An address or a title as it is meant: its escapes and entities undone."""
        return _CONTROL.sub("", html.unescape(_ESCAPED.sub(r"\1", raw))).strip()

    def _picture(self, url: str, title: str, alt: str) -> tuple[str, str]:
        alt = _TAG.sub("", alt)
        src = self.image(url)
        if src:
            cap = f' title="{self._text(title)}"' if title else ""
            tag = f'<img src="{html.escape(src)}" alt="{alt}" loading="lazy"{cap}>'
            return tag, tag
        # a picture kept elsewhere is never loaded (it would tell its server who reads here)
        words = alt if alt.strip() else "picture"
        return self._anchor(url, words) or words, words

    # ── blocks ──────────────────────────────────────────────────────────────────────────────
    def document(self, text: str) -> str:
        text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
        lines, fence, free = [], "", True
        for raw in text.split("\n"):
            line = raw.expandtabs(4) if "\t" in raw else raw
            f = _FENCE.match(line)
            if fence:
                if f and f.group(2).startswith(fence) and not f.group(3).strip():
                    fence = ""
            elif f and not (f.group(2)[0] == "`" and "`" in f.group(3)):
                fence = f.group(2)
            elif free and (d := _DEF.match(line)):
                label = " ".join(d.group(1).lower().split())
                url = self._clean(d.group(2) or d.group(3))
                self.refs.setdefault(label, (url, self._clean(d.group(4) or d.group(5) or "")))
                continue
            free = not line.strip()
            lines.append(line)
        return self.blocks(lines, 0)

    @staticmethod
    def _rule(line: str) -> bool:
        s = line.replace(" ", "")
        return len(s) >= 3 and s[0] in "-*_" and s == s[0] * len(s) and not line.startswith("    ")

    def _starts(self, line: str, depth: int) -> bool:
        """LINE begins a block that ends the paragraph before it."""
        if line.startswith("    "):
            return False
        s = line.lstrip(" ")
        if s[:1] == "#":
            return bool(_ATX.match(line))
        if s[:3] in ("```", "~~~"):
            return s[0] == "~" or "`" not in s.lstrip("`")
        if self._rule(line):
            return True
        if depth >= DEPTH:
            return False
        if s[:1] == ">":
            return True
        m = _ITEM.match(line)
        return (
            bool(m) and m.group(2) in ("-", "*", "+", "1.", "1)") and bool(line[m.end() :].strip())
        )

    def _heading(self, level: int, text: str) -> str:
        words = self.inline(text)
        # GitHub's way: the id a link to #part of the same note names
        base = re.sub(r"[^\w -]", "", plain(words).lower()).strip().replace(" ", "-")[:80]
        if not base:
            return f"<h{level}>{words}</h{level}>"
        n = self.ids.get(base, 0)
        self.ids[base] = n + 1
        mark = html.escape(base + (f"-{n}" if n else ""))
        return f'<h{level} id="{mark}">{words}</h{level}>'

    def blocks(self, lines: list[str], depth: int, tight: bool = False) -> str:
        out: list[str] = []
        i, end = 0, len(lines)
        while i < end:
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            if line.startswith("    "):
                code = []
                while i < end and (lines[i].startswith("    ") or not lines[i].strip()):
                    code.append(lines[i][4:])
                    i += 1
                out.append(self._code(code))
                continue
            f = _FENCE.match(line)
            if f and not (f.group(2)[0] == "`" and "`" in f.group(3)):
                indent, fence, code = len(f.group(1)), f.group(2), []
                i += 1
                while i < end:
                    s = lines[i].strip()
                    if s.startswith(fence) and s == s[0] * len(s):
                        i += 1
                        break
                    row = lines[i]
                    code.append(row[min(indent, len(row) - len(row.lstrip(" "))) :])
                    i += 1
                out.append(self._code(code, strip=False))
                continue
            if a := _ATX.match(line):
                words = line[a.end() :].strip()
                bare = words.rstrip("#")
                if not bare or bare.endswith(" "):
                    words = bare.strip()
                out.append(self._heading(len(a.group(1)), words))
                i += 1
                continue
            if self._rule(line):
                out.append("<hr>")
                i += 1
                continue
            if depth < DEPTH and line.lstrip(" ").startswith(">"):
                inner: list[str] = []
                while i < end:
                    s = lines[i].lstrip(" ")
                    if s.startswith(">") and not lines[i].startswith("    "):
                        inner.append(s[2:] if s[1:2] == " " else s[1:])
                    elif s and inner[-1].strip() and not self._starts(lines[i], depth):
                        inner.append(s)  # the paragraph in the quote goes on
                    else:
                        break
                    i += 1
                out.append(f"<blockquote>{self.blocks(inner, depth + 1)}</blockquote>")
                continue
            if depth < DEPTH and _ITEM.match(line):
                block, i = self._list(lines, i, depth)
                out.append(block)
                continue
            if "|" in line and i + 1 < end and "-" in lines[i + 1]:
                got = self._table(lines, i, depth)
                if got is not None:
                    out.append(got[0])
                    i = got[1]
                    continue
            para, level = [line.lstrip(" ")], 0
            i += 1
            while i < end and lines[i].strip():
                if h := _SETEXT.match(lines[i]):
                    level = 1 if h.group(1)[0] == "=" else 2
                    i += 1
                    break
                if self._starts(lines[i], depth):
                    break
                para.append(lines[i].lstrip(" "))
                i += 1
            text = "\n".join(para).rstrip()
            if level:
                out.append(self._heading(level, text))
                continue
            words = self.inline(text)
            if m := _IMG.fullmatch(words):  # a picture on its own: its title is the caption
                cap = f"<figcaption>{m.group(1)}</figcaption>" if m.group(1) else ""
                out.append(f"<figure>{words}{cap}</figure>")
            else:
                out.append(words if tight else f"<p>{words}</p>")
        return "\n".join(out)

    def _code(self, rows: list[str], strip: bool = True) -> str:
        while strip and rows and not rows[-1].strip():
            rows.pop()
        return f"<pre><code>{self._text(chr(10).join(rows))}</code></pre>"

    def _list(self, lines: list[str], i: int, depth: int) -> tuple[str, int]:
        first = _ITEM.match(lines[i])
        assert first is not None
        ordered = first.group(2)[0].isdigit()
        kind = first.group(2)[-1]
        items: list[list[str]] = []
        loose, end = False, len(lines)
        while i < end:
            m = _ITEM.match(lines[i])
            if m is None or m.group(2)[-1] != kind or self._rule(lines[i]):
                break
            if m.group(2)[0].isdigit() != ordered:
                break
            mark = len(m.group(1)) + len(m.group(2))
            rest = lines[i][mark:]
            pad = len(rest) - len(rest.lstrip(" "))
            pad = pad if 1 <= pad <= 4 and rest.strip() else 1
            offset = mark + pad
            item = [rest[pad:]]
            i += 1
            blanks = 0
            while i < end:
                row = lines[i]
                if not row.strip():
                    blanks += 1
                    i += 1
                    continue
                if row.startswith(" " * offset):
                    loose = loose or blanks > 0
                    item += [""] * blanks + [row[offset:]]
                elif blanks or _ITEM.match(row) or self._starts(row, depth):
                    break
                else:
                    item.append(row.lstrip(" "))
                blanks = 0
                i += 1
            again = _ITEM.match(lines[i]) if i < end else None
            if blanks and again and again.group(2)[-1] == kind:
                loose = True
            items.append(item)
        parts, tasks = [], False
        for item in items:
            box = ""
            if t := _TASK.match(item[0]):
                tasks = True
                on = " checked" if t.group(1) != " " else ""
                item[0] = item[0][t.end() :]
                box = f'<input type="checkbox" disabled{on}>'
            body = self.blocks(item, depth + 1, tight=not loose)
            if box:
                parts.append(f'<li class="task">{box}<div>{body}</div></li>')
            else:
                parts.append(f"<li>{body}</li>")
        cls = ' class="tasks"' if tasks else ""
        if not ordered:
            return f"<ul{cls}>{''.join(parts)}</ul>", i
        start = int(first.group(2)[:-1])
        at = f' start="{start}"' if start != 1 else ""
        return f"<ol{at}{cls}>{''.join(parts)}</ol>", i

    @staticmethod
    def _cells(row: str) -> list[str]:
        row = row.strip()
        row = row[1:] if row.startswith("|") else row
        row = row[:-1] if row.endswith("|") and not row.endswith("\\|") else row
        return [c.strip().replace("\\|", "|") for c in _PIPE.split(row)]

    def _table(self, lines: list[str], i: int, depth: int) -> tuple[str, int] | None:
        marks = self._cells(lines[i + 1])
        if len(marks) > COLUMNS or not all(_CELL.match(c) for c in marks):
            return None
        head = self._cells(lines[i])
        if len(head) != len(marks):
            return None
        sides = [
            ' class="mid"'
            if c[0] == c[-1] == ":" and len(c) > 1
            else (' class="end"' if c[-1] == ":" else "")
            for c in marks
        ]

        def row(tag: str, cells: list[str]) -> str:
            # a short row stays short: filling it up would let a small text make a huge page
            cols = zip(cells, sides, strict=False)
            return (
                "<tr>" + "".join(f"<{tag}{a}>{self.inline(c)}</{tag}>" for c, a in cols) + "</tr>"
            )

        body = []
        top = row("th", head)
        i += 2
        while i < len(lines) and lines[i].strip() and not self._starts(lines[i], depth):
            body.append(row("td", self._cells(lines[i])))
            i += 1
        rows = f"<tbody>{''.join(body)}</tbody>" if body else ""
        return f'<div class="table"><table><thead>{top}</thead>{rows}</table></div>', i


def render(
    text: str,
    *,
    link: Callable[[str], str | None],
    image: Callable[[str], str | None],
    name: Callable[[str], str],
    hide: Callable[[str], str] = lambda s: s,
    words: Callable[[str], str | None] = lambda url: None,
) -> str:
    """TEXT as HTML. LINK: an address → the address to link, None for no link (its words stay).
    IMAGE: an address → the picture to show, None for a picture that is not shown. NAME: a
    ``npub1…`` and the like → the words in its place. HIDE runs over every stretch of words.
    WORDS: what an address reads as, None for itself."""
    return _Renderer(link, image, name, hide, words).document(text)
