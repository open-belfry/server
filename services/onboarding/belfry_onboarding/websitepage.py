"""The console's Website page for the belfry's admins (WEBSITE_VERSIONS, SRV-143,
docs/website-versions.md): one line per version. First "Propose a new version", then the ones
proposed since the last publish, the one online and the ones before it. A line opens its version
beside the list (on a phone under the line): pictures, what a visitor sees differently, an address
of its own, and Deploy or Roll back; the first one opens the form there. Everybody else, and a
belfry with the setting off, has the page as it was (console.website_html).

Everything is a link or a form and works without script; the script (SCRIPT) only swaps the page's
middle instead of loading it whole, and keeps the text for the agent in step with the form.
Nothing changes by a GET: Deploy and Roll back lead to a question, its answer is a form with the
console's token. Every form that publishes says which live version (and which files) the person was
looking at, and is refused when that is no longer so.

What "Propose a new version" could take besides a preview or an nsite, the address of any other
website to show under a path (a proxy), has its place in ``check`` and is not built: on the website's own
origin somebody else's page could read the keys people's browsers keep there
(docs/website-versions.md, "Not built").
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from . import (
    consoleui,
    flash,
    homepage,
    membersite,
    sitediff,
    siteproposals,
    siteshots,
    siteversions,
    website,
)
from .core import Services

log = logging.getLogger(__name__)

E = html.escape
PATH = "/website"
LISTED = 60  # paths written out per place; the rest is counted
PLACES = 8
AFTER_PARAM = "belfry.website_after"  # the belfry's tests after the last way back

STYLE = """<style>
.wv .btn{border-radius:10px;min-height:44px;padding:0 18px;font-size:15px}
.wv .btn.ghost{padding:0 16px}
.wv .khead{padding-bottom:18px}
.whead{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px}
.whead h1{margin:0;font:700 28px/1.15 var(--font-sans);letter-spacing:-.02em;color:var(--k-ink)}
.whead a.site{font-size:15px;color:var(--k-ink)}
.wv .khead [class^=note-]{margin:14px 0 0}
.wcols{display:flex;gap:22px;align-items:flex-start}
.wleft{flex:1 1 0;min-width:0}
.wside{flex:1.05 1 0;min-width:0}
.wlist{border:1px solid var(--k-line2);border-radius:12px;overflow:hidden;background:var(--k-list)}
.witem + .witem{border-top:1px solid var(--k-line2)}
.witem.open{background:var(--k-soft)}
.wrow{display:flex;align-items:center;gap:10px;padding-right:12px}
.wrow > a.who{flex:1;min-width:0;display:flex;align-items:center;gap:12px;min-height:56px;padding:6px 0 6px 12px;box-sizing:border-box;
color:var(--k-ink);text-decoration:none;font-size:14px;line-height:1.35}
.wrow > a.who:focus-visible,.wthumbs a:focus-visible{outline:2px solid var(--k-acc);outline-offset:-2px}
.wrow .pic{width:62px;height:40px;border-radius:5px;flex:none;background:var(--k-sel);overflow:hidden;display:grid;place-items:center;color:var(--k-acc)}
.wrow .pic img{width:62px;height:40px;object-fit:contain;display:block}
.wrow .tx{flex:1;min-width:0}.wrow .tx b,.wrow .tx small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wrow .tx b{font-weight:600}.wrow .tx small{color:var(--k-mut);font-size:13px}
.wrow .now{flex:none;padding:4px 10px;border-radius:99px;background:var(--k-okb);color:var(--k-okt);font-size:13px;font-weight:600}
.wrow .off,.wrow .new{flex:none;font-size:13px;color:var(--k-mut)}.wrow .new{font-weight:600;padding-right:10px}
.wslim{padding:6px 12px 16px}
.wopen{display:flex;flex-direction:column;gap:14px}
/* a picture is always whole: --r its width by its height, --w its width (fit_of) */
.wopen{--mh:min(440px,55vh)}
.wopen .main{display:flex;justify-content:center}
.wopen .main img{display:block;max-width:100%;max-height:var(--mh);border-radius:12px;box-shadow:0 0 0 1px var(--k-line2)}
.wopen .main img.fit{width:min(100%,var(--w),calc(var(--mh)*var(--r)));height:auto;max-height:none;aspect-ratio:var(--r)}
.wopen .nopic{display:grid;place-items:center;aspect-ratio:16/7;border-radius:12px;background:var(--k-sel);color:var(--k-mut);padding:0 16px;text-align:center}
.wthumbs{display:flex;gap:8px;overflow-x:auto;padding:3px}
.wthumbs a{flex:none;border-radius:7px;overflow:hidden;box-shadow:0 0 0 1px var(--k-line2);line-height:0;min-width:44px;display:grid;place-items:center;background:var(--k-sel)}
.wthumbs a[aria-current=true]{box-shadow:0 0 0 2px var(--k-acc)}
.wthumbs img{display:block;height:56px;width:auto;max-width:120px;object-fit:contain}.wthumbs img.fit{width:min(120px,calc(56px*var(--r)))}
.wopen h2,.wpub h2{margin:0;font:650 19px/1.3 var(--font-sans);color:var(--k-ink);overflow-wrap:anywhere}
.wmeta{display:flex;flex-direction:column;gap:8px;font-size:14px;color:var(--k-mut)}
.wmeta p{margin:0}.wmeta .said{color:var(--k-ink)}
.wchips{display:flex;flex-wrap:wrap;gap:6px}
.wchips span{padding:3px 9px;border-radius:7px;background:var(--k-sel);color:var(--k-ink);font-size:13px;overflow-wrap:anywhere}
.wchips .more{background:none;color:var(--k-mut);padding-left:2px}
.wmeta > details > summary{cursor:pointer;font-size:13px;padding:4px 0}
.wacts{display:flex;flex-wrap:wrap;gap:10px;align-items:center}.wacts form{margin:0}
.wgone{margin:0;font-size:14px;color:var(--k-wnt)}
.wplaces{margin:2px 0 0;padding:0;list-style:none;font-size:14px}
.wplaces summary,.wplaces .one{display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline;padding:4px 0;cursor:pointer}
.wplaces .one{cursor:default}
.wplaces b{font-weight:600;color:var(--k-ink);overflow-wrap:anywhere}
.wfiles{margin:2px 0 8px 14px;padding:0;list-style:none;font:12.5px/1.65 ui-monospace,Menlo,monospace;overflow-wrap:anywhere}
.wfiles i{font-style:normal;display:inline-block;width:5.5em;font-family:var(--font-sans)}
.wmore{display:flex;justify-content:center;margin:16px 0 0}
.wmem{margin:22px 0 0;font-size:14px;color:var(--k-mut)}.wmem summary{cursor:pointer;padding:6px 2px}
.wmem .box{border:1px solid var(--k-line2);border-radius:12px;padding:4px 16px 14px;margin-top:6px}
.wpub{border:1px solid var(--k-line2);border-radius:14px;background:var(--k-col);padding:20px;color:var(--k-ink)}
.wpub .bar{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}
.wpub .bar a{width:44px;height:44px;margin:-8px -10px -8px 0;display:grid;place-items:center;color:var(--k-mut)}
.wpub form.f{display:flex;flex-direction:column;gap:18px;margin:0}
.wpub fieldset{border:0;margin:0;padding:0;min-width:0}.wpub legend{padding:0 0 8px;font-weight:600;font-size:15px}
.wpub label.l{display:block;font-weight:600;font-size:15px;padding-bottom:6px}
.wpub .opts{display:flex;flex-wrap:wrap;gap:12px}.wpub .opt-card{flex:1 1 200px;box-sizing:border-box}
.wpub .opt-card small{overflow-wrap:anywhere}
.wpub input[type=text]{width:100%}
.wpub .h{font-size:13px;color:var(--k-mut);padding-top:6px;overflow-wrap:anywhere}
.wagent{margin-top:22px;padding-top:18px;border-top:1px solid var(--k-line2);display:flex;flex-direction:column;gap:10px}
.wagent .t{display:flex;align-items:center;justify-content:space-between;gap:12px}
.wagent h3,.wpub h3{margin:0;font:600 15px/1.35 var(--font-sans);color:var(--k-ink)}
.wagent .say{white-space:pre-line;overflow-wrap:anywhere;padding:12px 14px;border-radius:10px;background:var(--k-field);border:1px solid var(--k-line2);font-size:14px;line-height:1.5}
.wtip{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;padding:12px 14px;border-radius:10px;background:var(--k-wnb);font-size:15px}
.wtip > div{flex:1 1 220px}
.wwarn{padding:12px 14px;border-radius:10px;background:var(--k-wnb);color:var(--k-ink);font-size:14px;line-height:1.45}
.wwarn p{margin:0}.wwarn b{color:var(--k-wnt)}.wwarn p + p{margin-top:4px;overflow-wrap:anywhere}
.wask{border:1px solid var(--k-line2);border-radius:14px;background:var(--k-list);padding:20px;max-width:640px;box-sizing:border-box}
@media (min-width:1080px){
.wslim{display:none}
.klist > .wv > .lscroll{overflow:hidden;padding-bottom:0}
.wcols{height:100%;align-items:stretch}
.wleft,.wside{overflow-y:auto;padding-bottom:40px;box-sizing:border-box}
}
@media (max-width:1079.98px){
.wcols{display:block}.wside{display:none}
.wslim .wpub{padding:16px}
}
</style>"""

# Links of the page marked ``data-in`` are fetched and their middle put in place; anything that
# goes wrong is the plain link again. Then the form: where it will be, the text for the agent.
SCRIPT = """<script>(function(){
var box=function(){return document.getElementById('wbody')};if(!box())return;
function swap(href,push){return fetch(href,{credentials:'same-origin'}).then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){var n=new DOMParser().parseFromString(t,'text/html').getElementById('wbody');if(!n)throw 0;
var l=document.querySelector('.wleft'),y=l?l.scrollTop:0;box().innerHTML=n.innerHTML;
l=document.querySelector('.wleft');if(l)l.scrollTop=y;var s=document.querySelector('.wside');if(s)s.scrollTop=0;
if(push)history.pushState({w:1},'',href);
var o=document.querySelector('.witem.open');if(o)o.scrollIntoView({block:'nearest'});say()})
.catch(function(){location.href=href})}
document.addEventListener('click',function(e){
if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
var t=e.target.closest('.wthumbs a');
if(t){e.preventDefault();var w=t.closest('.wopen'),i=w.querySelector('.main img'),s=t.querySelector('img');
if(i){i.src=s.src;i.alt=s.alt;i.className=s.className;i.style.cssText=s.style.cssText}
w.querySelectorAll('.wthumbs a').forEach(function(a){a.setAttribute('aria-current',a===t)});return}
var a=e.target.closest('a[data-in]');if(a){e.preventDefault();swap(a.getAttribute('href'),true);return}
var c=e.target.closest('[data-copy]');if(c){navigator.clipboard.writeText(c.closest('.wpub').querySelector('.say').textContent)
.then(function(){c.textContent='Copied';setTimeout(function(){c.textContent='Copy'},2000)})}});
window.addEventListener('popstate',function(){swap(location.pathname+location.search,false)});
function say(){document.querySelectorAll('.wpub').forEach(function(b){var f=b.querySelector('form.f'),p=b.querySelector('.place'),o=b.querySelector('.say'),
r=f.querySelector('input[name=where]:checked'),h=r.getAttribute('data-host'),v='/'+f.elements.path.value.trim().replace(/^\\/+/,'');
p.textContent='This version will be at '+h+(v==='/'?' and replace the whole site.':v);
if(o)o.textContent=r.getAttribute('data-say').replace('{only}',v==='/'?'':'Change only '+v+', nothing else.\\n')})}
['input','change'].forEach(function(n){document.addEventListener(n,function(e){if(e.target.closest('.wpub form.f'))say()})});
function cp(){document.querySelectorAll('[data-copy][hidden]').forEach(function(b){b.hidden=false})}cp();say();
new MutationObserver(cp).observe(box(),{childList:true,subtree:true});
})();</script>"""


# ── the parts ───────────────────────────────────────────────────────────────────────────────
def places_html(change: website.Change | None) -> str:
    """What changed, by place: "/tickets/ : 3 files changed", unfolding to the files."""
    if change is None:
        return '<p class="meta">The version before it isn’t known, so what it changed isn’t either.</p>'
    if change.none:
        return '<p class="meta">No file is different.</p>'
    groups: dict[str, list[tuple[str, str]]] = {}
    for word, paths in (
        ("Changed", change.changed),
        ("Added", change.added),
        ("Removed", change.removed),
    ):
        for p in paths:
            top = p.split("/", 2)[1] if p.count("/") > 1 else ""
            groups.setdefault(f"/{top}/" if top else "/", []).append((p, word))
    rows = []
    names = sorted(groups, key=lambda g: (g != "/", g))
    for g in names[:PLACES]:
        files = sorted(groups[g])
        n = {w: [p for p, x in files if x == w] for w in ("Changed", "Added", "Removed")}
        said = siteversions.change_words(website.Change(n["Added"], n["Changed"], n["Removed"], {}))
        li = "".join(f"<li><i>{w}</i> {E(p)}</li>" for p, w in files[:LISTED])
        if len(files) > LISTED:
            li += f"<li>and {len(files) - LISTED} more</li>"
        label = "/ (front page)" if g == "/" else g
        rows.append(
            f"<li><details><summary><b>{E(label)}</b><span>{E(said)}</span></summary>"
            f'<ul class="wfiles">{li}</ul></details></li>'
        )
    if len(names) > PLACES:
        n_ = sum(len(groups[g]) for g in names[PLACES:])
        rows.append(
            f'<li class="one"><b>{len(names) - PLACES} more places</b>'
            f"<span>{E(website._files(n_))}</span></li>"
        )
    return f'<ul class="wplaces">{"".join(rows)}</ul>'


def _open(url: str, words: str) -> str:
    return (
        f'<a class="btn ghost" href="{E(url)}" target="_blank" rel="noopener">{E(words)}'
        f"{consoleui.svg(OUT, 15)}</a>"
    )


def _hidden(**values: str) -> str:
    return "".join(f'<input type="hidden" name="{k}" value="{E(v)}">' for k, v in values.items())


def _pictures(d: siteversions.Details) -> list[dict[str, str]]:
    if d.shots:
        return d.shots
    return [_shot(d.shot)] if d.shot.startswith("https://") else []


def _shot(url: str) -> dict[str, str]:
    """The picture the belfry took itself: its size is known."""
    return {"url": url, "dim": f"{siteshots.WIDTH}x{siteshots.HEIGHT}"}


def fit_of(pic: dict[str, str]) -> str:
    """The attributes that give a picture its place before it is loaded, from its ``dim``; without
    one it is only kept within the limits."""
    m = re.fullmatch(r"([1-9][0-9]{0,4})x([1-9][0-9]{0,4})", str(pic.get("dim") or ""))
    if not m:
        return ""
    return f' class="fit" style="--r:{int(m[1]) / int(m[2]):.4f};--w:{m[1]}px"'


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


OUT = '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'
CHIPS = 4  # addresses shown in an opened version; the rest is counted


def _tz(settings: Any) -> dt.tzinfo:
    try:
        return ZoneInfo(settings.digest_tz)
    except Exception:  # noqa: BLE001 — an odd name of a time zone
        return dt.UTC


def when(settings: Any, ts: int) -> str:
    """The time of today, else the day too ("16:20", "22 Dec 18:41"), in the community's own
    time zone."""
    zone = _tz(settings)
    t, now = dt.datetime.fromtimestamp(ts, zone), dt.datetime.now(zone)
    if t.date() == now.date():
        return t.strftime("%H:%M")
    return t.strftime("%-d %b %H:%M" if t.year == now.year else "%-d %b %Y %H:%M")


def said_when(settings: Any, ts: int) -> str:
    t = when(settings, ts)
    return f"today {t}" if len(t) == 5 else t


def what_html(change: website.Change | None, seen: sitediff.Seen | None) -> str:
    """What a visitor sees differently: the addresses, then the build's files folded. Only the
    files, by place, as long as that isn't known."""
    if change is None or change.none:
        return places_html(change)
    all_ = len(change.added) + len(change.changed) + len(change.removed)
    if seen is None:
        return (
            f"<p>{E(_capital(siteversions.change_words(change)))}.</p><details><summary>Which files"
            f"</summary>{places_html(change)}</details>"
        )
    got = sitediff.items(seen)
    out = ""
    if got:
        mark = {"changed": "", "added": " · new", "removed": " · removed"}
        chips = "".join(f"<span>{E(a)}{mark[w]}</span>" for a, w in got[:CHIPS])
        n = len(got) - CHIPS if len(got) > CHIPS else 0
        n += seen.more
        if n:
            chips += f'<span class="more">and {n} more</span>'
        out = f'<div class="wchips">{chips}</div>'
    said = [] if got or seen.look else [sitediff.NOTHING]
    if not got and not seen.look and seen.scripts:
        said.append(sitediff.SCRIPTS)
    if seen.look:
        said.append(sitediff.LOOK)
    if said:
        out += f'<p class="said">{E(" ".join(said))}</p>'
    told = {*seen.changed, *seen.added, *seen.removed}
    n = all_ - len(told & {*change.added, *change.changed, *change.removed})
    more = ""
    if len(got) > CHIPS:
        rest = "".join(
            f'<li class="one"><b>{E(a)}</b><span>{w}</span></li>' for a, w in got[CHIPS:]
        )
        more = f'<details><summary>{len(got) - CHIPS} other page{"" if len(got) - CHIPS == 1 else "s"}</summary><ul class="wplaces">{rest}</ul></details>'
    if n:
        rest_ = website.Change(
            [p for p in change.added if p not in told],
            [p for p in change.changed if p not in told],
            [p for p in change.removed if p not in told],
            {},
        )
        more += (
            f"<details><summary>{n} technical file{'' if n == 1 else 's'}</summary>"
            f"{places_html(rest_)}</details>"
        )
    return out + more


# ── one line, one opened version ────────────────────────────────────────────────────────────
@dataclass
class Line:
    """A line of the list, a version that was online or one that is proposed."""

    code: str
    title: str
    at: int
    by: str  # "Proposed by Ada", in the opened version
    who: str  # "Ada", in the list
    state: str  # "new" | "live" | "old" | "same" | "gone" | "fixed" (can't be put online here)
    url: str
    pics: list[dict[str, str]] = field(default_factory=list)
    also: str = ""  # who put it online, in the opened version
    change: website.Change | None = None
    seen: sitediff.Seen | None = None
    note: str = ""  # why it has no button
    proposal: siteproposals.Proposal | None = None

    @property
    def do(self) -> str:
        return {"new": "Deploy", "old": "Roll back"}.get(self.state, "")

    @property
    def href(self) -> str:
        return f"{PATH}/{'deploy' if self.state == 'new' else 'back'}/{self.code}"


def version_line(
    svc: Services, v: siteversions.Version, d: siteversions.Details, state: str
) -> Line:
    named = siteversions.words(v)
    if v.change and v.paths and len(v.change.added) == len(v.paths):
        named = "The first version"
    elif d.seen:
        named = sitediff.title(d.seen)
    if d.author:
        by, also = f"Proposed by {d.author}", f"put online by {d.by}"
    elif d.back:
        by, also = f"Rolled back by {d.by}", ""
    else:
        by, also = f"Published by {d.by}", ""
    note = "Some files of this version are gone." if state == "gone" else ""
    if state == "same":
        note = "The same files as what is online now."
    return Line(
        v.code,
        _capital(d.summary or named),
        v.at,
        by,
        d.author or d.by,
        state,
        siteversions.url(svc, v),
        _pictures(d),
        also,
        v.change,
        d.seen,
        note,
    )


def proposal_line(svc: Services, p: siteproposals.Proposal) -> Line:
    return Line(
        p.code,
        _capital(p.title),
        p.at,
        f"Proposed by {p.by}",
        p.by,
        "new",
        website.long_preview_url(svc, *p.site),
        [s for s in p.shots if s["url"].startswith("https://")],
        proposal=p,
    )


GREY = "onerror=\"this.style.visibility='hidden'\""  # what is behind it is the grey block


def row_html(settings: Any, x: Line, is_open: bool, inner: str, more: str) -> str:
    href = f"{PATH}?v={x.code}{more}"
    pic = f'<img src="{E(x.pics[0]["url"])}" alt="" loading="lazy" {GREY}>' if x.pics else ""
    end = ""
    if x.state == "live":
        end = '<span class="now">Online</span>'
    elif x.proposal:
        end = '<span class="new">New</span>'
    elif x.state in ("same", "gone"):
        end = f'<span class="off">{"Same as now" if x.state == "same" else "Files gone"}</span>'
    slim = f'<div class="wslim">{inner}</div>' if is_open else ""
    return f"""<div class="witem{" open" if is_open else ""}"><div class="wrow"><a class="who" href="{href}" data-in aria-expanded="{"true" if is_open else "false"}">
<span class="pic">{pic}</span><span class="tx"><b>{E(x.title)}</b><small>{E(when(settings, x.at))} · {E(x.who)}</small></span></a>{end}</div>{slim}</div>"""


def add_html(is_open: bool, inner: str) -> str:
    """The first line: where a version that is proposed shows up."""
    slim = f'<div class="wslim">{inner}</div>' if is_open else ""
    return f"""<div class="witem add{" open" if is_open else ""}"><div class="wrow"><a class="who" href="{PATH}?new=1" data-in aria-expanded="{"true" if is_open else "false"}">
<span class="pic">{consoleui.svg(consoleui.PLUS, 22)}</span><span class="tx"><b>Propose a new version</b></span></a></div>{slim}</div>"""


def open_html(settings: Any, x: Line, pic: int, extra: str = "") -> str:
    """The opened version. EXTRA: a line of its own above the buttons (the tests' result)."""
    if x.pics:
        i = pic if 0 <= pic < len(x.pics) else 0
        big = x.pics[i]
        shown = f'<span class="main"><img src="{E(big["url"])}" alt="{E(big.get("alt") or website.DEFAULT_ALT)}"{fit_of(big)} {GREY}></span>'
        if len(x.pics) > 1:
            thumbs = "".join(
                f'<a href="{PATH}?v={x.code}&amp;p={n}" aria-current="{"true" if n == i else "false"}">'
                f'<img src="{E(p["url"])}" alt="{E(p.get("alt") or website.DEFAULT_ALT)}"{fit_of(p)} loading="lazy"></a>'
                for n, p in enumerate(x.pics)
            )
            shown += f'<div class="wthumbs">{thumbs}</div>'
    else:
        nothing = x.seen is not None and not x.seen.pages and not x.seen.look
        shown = f'<div class="nopic">{"No pictures: nothing visible changed." if nothing else "No pictures."}</div>'
    also = f", {x.also}" if x.also else ""
    known = x.change is not None or x.proposal is None
    do = (
        f'<a class="btn{"" if x.state == "new" else " ghost"}" href="{x.href}">{x.do}</a>'
        if x.do
        else ""
    )
    note = f'<p class="wgone">{E(x.note)}</p>' if x.note else ""
    return f"""<div class="wopen">{shown}<h2>{E(x.title)}</h2>
<div class="wmeta"><p>{E(x.by)}, {E(said_when(settings, x.at))}{E(also)}</p>{what_html(x.change, x.seen) if known else ""}</div>{note}{extra}
<div class="wacts">{do}{_open(x.url, "Open the preview" if x.proposal else "Open this version")}</div></div>"""


# ── "Publish a new version" ─────────────────────────────────────────────────────────────────
@dataclass
class Draft:
    """What the form holds, and what was found about it (``check``)."""

    path: str = ""
    ref: str = ""
    error: str = ""
    site: tuple[str, str] | None = None
    scope: list[str] | None = None
    change: website.Change | None = None
    seen: sitediff.Seen | None = None
    live: str = ""  # the hash of what is online
    files: str = ""  # …and of the files that would go in
    going: dict[str, str] = field(default_factory=dict)  # those files
    servers: list[str] = field(default_factory=list)
    shots: list[dict[str, str]] = field(default_factory=list)
    made: int = 0  # when the site it names was published


def _members_on(settings: Any) -> bool:
    return bool(membersite.home(settings)) and membersite.folder(settings) is not None


PROPOSED = "Proposed. Deploy it when you are ready."
ONLY_THESE = "Only a preview link or an nsite for now."
COPIED = (
    "Its pages are copied when you propose it, so exactly this version can be deployed now, "
    "and rolled back to later."
)


def agent_words(svc: Services) -> str:
    """What a person gives their agent; ``{only}`` stands for the line about the path. Fixed
    words and the belfry's own addresses."""
    from . import pages

    return (
        f"Make a new version of {website.domain(svc)} and propose it in #website.\n{{only}}"
        f"Follow {pages.skills_base(svc.settings)}/skills/homepage.md (read it again each time).\n"
        "Use your own key, never mine. Add one line on what changed, and screenshots.\n"
        "A steward puts it online."
    )


def propose_html(svc: Services, d: Draft, csrf: str, has_agent: bool, n: str) -> str:
    """The form, in the page twice (beside the list, and under its line on a phone): N keeps
    their ids apart. Where has one choice: the members only website can't hold a
    version that waits (docs/website-versions.md, "Not built")."""
    host = website.domain(svc)
    say = agent_words(svc)
    path = "/" + d.path.strip().lstrip("/")
    only = "" if path == "/" else f"Change only {path}, nothing else.\n"
    place = f"{host} and replace the whole site." if path == "/" else host + path
    err = consoleui.error(d.error, f"w-err{n}") if d.error else ""
    bad = f' aria-invalid="true" aria-describedby="w-err{n}"' if d.error else ""
    tip = ""
    if not has_agent:
        tip = """<div class="wtip"><div><b>Pro tip: add a website agent.</b> Ask it for a change in #website; it makes the new version and proposes it here.</div>
<a class="btn ghost" href="/agents">Add a website agent</a></div>"""
    return f"""<section class="wpub" aria-label="Propose a new version"><div class="bar"><h2>Propose a new version</h2><a href="{PATH}" data-in aria-label="Close">{consoleui.svg(consoleui.CLOSE, 20)}</a></div>
<form class="f" method="post" action="{PATH}/propose">{_hidden(csrf=csrf)}
<fieldset><legend>Where</legend><div class="opts"><label class="opt-card"><input type="radio" name="where" value="site" data-host="{E(host)}" data-say="{E(say)}" checked><span class="dot"></span><span><b>Public website</b><small>{E(host)}</small></span></label></div></fieldset>
<div><label class="l" for="w-path{n}">Path</label><input type="text" id="w-path{n}" name="path" value="{E(path)}" maxlength="200" autocapitalize="none" autocorrect="off" spellcheck="false">
<div class="h place">This version will be at {E(place)}</div></div>
<div><label class="l" for="w-ref{n}">URL of the preview to deploy</label><input type="text" id="w-ref{n}" name="ref" value="{E(d.ref)}" maxlength="400" required placeholder="https://…" autocapitalize="none" autocorrect="off" spellcheck="false"{bad}>
<div class="h">{COPIED}</div></div>
{err}<div class="wacts"><button class="btn" type="submit" data-busy-label="Copying its pages…">Propose</button><a class="btn ghost" href="{PATH}" data-in>Cancel</a></div></form>
<div class="wagent"><div class="t"><h3>Or give this to your agent</h3><button type="button" class="btn ghost" data-copy hidden aria-live="polite">Copy</button></div>
<div class="say">{E(say.replace("{only}", only))}</div>{tip}</div></section>"""


NO_REF = ONLY_THESE
EARLIER = "That is an earlier version of this website: roll back to it from the list."
NOT_OWN = "The website isn't served from the belfry's own site, so nothing can be put online there."


def read_ref(svc: Services, text: str) -> tuple[str, str]:
    """(pubkey, site name) of what was typed; ValueError with fixed words."""
    text = (text or "").strip()
    if re.fullmatch(rf"{website.NPUB}(?:/{website.NAME})?", text):
        text = "nsite:" + text
    if not text or len(text) > 400 or re.search(r"\s", text):
        raise ValueError(NO_REF)
    got = website.parse_ref(text, website.domain(svc), svc)
    if got is None:
        code = website.host_code(svc, urlsplit(text).hostname or "") if "://" in text else None
        raise ValueError(EARLIER if code and siteversions.by_code(svc, code) else NO_REF)
    return got


def _messages_shots(svc: Services, site: tuple[str, str]) -> list[dict[str, str]]:
    """The pictures of the newest message in #website that offers that site."""
    from . import actions, followers

    try:
        got = followers._relay(svc)
        if got is None:
            return []
        relay, sign = got
        found = relay.query([{"kinds": [9], "#h": [website.CHANNEL], "limit": 200}], sign) or []
        for e in sorted(found, key=lambda e: e["created_at"], reverse=True):
            if actions.website_target(svc, e) == site and (shots := website.screenshots_of(svc, e)):
                return shots
    except Exception as exc:  # noqa: BLE001 — proposed without pictures
        log.info("website page: #website not readable: %s", type(exc).__name__)
    return []


LOOK_SECONDS = 10.0  # somebody is waiting for the page


def _seen(
    svc: Services, d: Draft, live: dict[str, str], servers: list[str]
) -> sitediff.Seen | None:
    """What a visitor would see differently with D's files online."""
    after = {p: h for p, h in live.items() if not website.in_scope(p, d.scope)}
    return siteversions.see(svc, live, {**after, **d.going}, servers, LOOK_SECONDS)


async def check(svc: Services, d: Draft) -> Draft:
    """Read what the form names and what it would do; ``error``, in fixed words, when it can't
    be proposed. Nothing is written."""
    try:
        d.site = await run_in_threadpool(read_ref, svc, d.ref)
        if not siteversions.can_go_back(svc):
            raise ValueError(NOT_OWN)
        proposed, d.servers, d.made = await website.source_of(svc, *d.site)
        d.scope = website.parse_paths(_paths(d.path, proposed))
        live = await _checked(svc, d, proposed)
        if d.change and d.change.none:
            raise ValueError("That changes nothing: the files are the same as online now.")
        d.seen = await run_in_threadpool(_seen, svc, d, live, d.servers)
        d.shots = await run_in_threadpool(_messages_shots, svc, d.site)
    except website.PathsError:
        d.error = (
            "The path starts with /, and names a page (/tickets), a folder (/tickets/) or one "
            "file (/tickets/index.html)."
        )
    except homepage.HomepageError:
        d.error = "That version could not be read. Is it published?"
    except ValueError as exc:
        d.error = _capital(str(exc))
    return d


def _paths(typed: str, proposed: dict[str, str]) -> list[str] | None:
    """What ``Path`` means: nothing or / is the whole site; /tickets is the page a visitor knows
    by that address, a folder or a file with .html in that version."""
    path = typed.strip()
    if path in ("", "/"):
        return None
    if path.endswith("/") or "." in path.rsplit("/", 1)[-1]:
        return [path]
    found = [f"{path}/"] if any(p.startswith(f"{path}/") for p in proposed) else []
    if f"{path}.html" in proposed:
        found.append(f"{path}.html")
    return found or [f"{path}/"]


async def _checked(svc: Services, d: Draft, proposed: dict[str, str]) -> dict[str, str]:
    """What the files PROPOSED would do to what is online, which is returned. ValueError when
    they can't be put online."""
    d.going = {p: h for p, h in proposed.items() if website.in_scope(p, d.scope)}
    if len(d.going) > website.MAX_FILES:
        raise ValueError(f"That version has more than {website.MAX_FILES} files.")
    live = await website.live_paths(svc)
    head, body = website.outcome(proposed, live, d.scope)
    if head.startswith(website.CANT):
        raise ValueError(body)
    d.live = homepage.aggregate_hash(live) if live else ""
    d.change = website.diff(live or {}, proposed, d.scope)
    d.files = homepage.aggregate_hash(d.going)
    return live or {}


# ── the members only website ────────────────────────────────────────────────────────────────
def members_html(svc: Services) -> str:
    """The version of the members only website that is live and the one kept from before,
    folded under the list."""
    if not _members_on(svc.settings):
        return ""
    kept = membersite.kept_versions(svc.settings)
    if not kept:
        return ""
    rows = ""
    for k in kept:
        at = _capital(said_when(svc.settings, k["at"])) if k["at"] else "Earlier"
        end = (
            f'<a class="btn ghost" href="{PATH}/members-back">Roll back</a>'
            if k["previous"]
            else consoleui.chip("Online", "ok")
        )
        rows += consoleui.swrow(at, website._files(k["files"]), end)
    home = membersite.home(svc.settings)
    return f"""<details class="wmem"><summary>Members only website</summary><div class="box">{rows}
<div class="wacts" style="margin-top:12px">{_open(home, "Open it")}</div></div></details>"""


# ── the tests after going back ──────────────────────────────────────────────────────────────
def _after(svc: Services) -> dict[str, Any]:
    from .webthreads import _param

    try:
        got = json.loads(_param(svc, AFTER_PARAM) or "{}")
    except (ValueError, TypeError):
        return {}
    return got if isinstance(got, dict) else {}


def after_html(svc: Services, current: siteversions.Version | None) -> str:
    """How the belfry's tests went after the last way back, while that version is live."""
    got = _after(svc)
    if not current or got.get("version") != current.id:
        return ""
    state, link = got.get("state"), '<a href="/tests">Tests</a>'
    if state == "running":
        return f'<p class="note-soft">The belfry’s tests are running on this version. The result comes here and in {link}.</p>'
    if state == "passed":
        return f'<p class="note-ok">The belfry’s tests passed after going back. {link}</p>'
    if state == "failed":
        names = ", ".join(str(n) for n in got.get("failed") or [])
        return f'<p class="note-bad">{consoleui.ERR_ICON}<span>After going back, the belfry’s tests failed: {E(names)}. {link}</span></p>'
    return ""


async def test_after(app: Any, version: str) -> None:
    """Run the belfry's tests on the version just gone back to and keep how they went. Never
    undoes anything. Not where the tests don't run before a website version either."""
    from . import selftests
    from .webthreads import _set_param

    svc = app.state.services
    if not version or not selftests.wanted_before(svc, "website"):
        return

    def keep(**what: Any) -> None:
        _set_param(svc, AFTER_PARAM, json.dumps({"version": version, **what}))

    try:
        await run_in_threadpool(keep, state="running")
        got = await selftests.run(app, None, "the belfry, after going back to an earlier website")
        failed = [r.title or r.name for r in got if r.status == selftests.FAILED]
        state = "failed" if failed else ("passed" if got else "")
        await run_in_threadpool(keep, state=state, failed=failed)
    except Exception:  # noqa: BLE001 — a broken runner is not a failed test
        log.exception("website page: the tests after going back stopped")
        await run_in_threadpool(keep, state="")


# ── the pages ───────────────────────────────────────────────────────────────────────────────
@dataclass
class View:
    """What a page shows, read once."""

    lines: list[Line]
    more: bool = False
    current: siteversions.Version | None = None
    live: str = ""  # the hash of what is online
    trouble: str = ""
    words: str = ""  # instead of a list
    agent: bool = True
    back: bool = False  # the website is the belfry's own site: it can be changed here


def load(svc: Services, most: int) -> View:
    view = View([], back=siteversions.can_go_back(svc))
    vs: list[siteversions.Version] = []
    root = None
    try:
        vs, view.more = siteversions.versions(svc, most)
        root = siteversions.live_root(svc)
    except Exception as exc:  # noqa: BLE001 — the relay is away: said, never a broken page
        log.warning("website page: not readable: %s", type(exc).__name__)
        view.trouble = "The versions could not be read just now. Reload in a minute."
        return view
    known = siteversions.details(svc, vs) if vs else {}
    gone = siteversions.missing(svc, {h for v in vs for h in v.paths.values()}) if vs else set()
    siteversions.want(svc, vs, known)
    siteshots.want(svc, vs, known)
    back = view.back
    live = homepage.manifest_paths(root) if root else {}
    view.live = homepage.aggregate_hash(live) if live else ""
    view.current = next((v for v in vs if v.current), None)

    if not back:
        mode = homepage.parse_config(svc.settings).mode
        view.words = {
            "start": "The address shows the join page.",
            "proxy": "The address shows another website.",
        }.get(mode, "The address shows a site published with another key.")
    elif not vs and root is None:
        view.words = "Nothing published yet: the address shows a placeholder."
    if back:
        since = view.current.at if view.current else (root["created_at"] if root else 0)
        try:
            found = siteproposals.read(svc, since)
            view.lines = [proposal_line(svc, p) for p in found.waiting]
            view.agent = found.agent
        except Exception as exc:  # noqa: BLE001 — the versions are there all the same
            log.warning("website page: proposals not readable: %s", type(exc).__name__)
            view.trouble = "New versions proposed in #website could not be read just now."
    for v in vs:
        if v.current and back:
            state = "live"
        elif gone.intersection(v.paths.values()):
            state = "gone"
        elif live and v.paths == live:
            state = "same"
        else:
            state = "old" if back else "fixed"
        view.lines.append(version_line(svc, v, known[v.id], state))
    return view


_looked: dict[tuple[str, str], tuple[float, Draft]] = {}
LOOKED_SECONDS = 60.0


async def look(svc: Services, p: siteproposals.Proposal, live: str, fresh: bool = False) -> Draft:
    """What putting P online would do (``check``), kept for a moment: opening a line again
    doesn't read its files again."""
    key = (p.event["id"], live)
    held = _looked.get(key)
    if held and not fresh and time.monotonic() - held[0] < LOOKED_SECONDS:
        return held[1]
    d = Draft(site=p.site, scope=p.scope)
    if p.bad_paths:
        d.error = "It names a path that isn't valid, so it can't be put online."
        return d
    try:
        proposed, d.servers, d.made = await website.source_of(svc, *p.site)
        now = await _checked(svc, d, proposed)
        d.seen = await run_in_threadpool(_seen, svc, d, now, d.servers)
    except (ValueError, homepage.HomepageError) as exc:
        words = str(exc) if isinstance(exc, ValueError) else "Its files could not be read."
        d.error = _capital(words)
        return d
    if len(_looked) > 50:
        _looked.clear()
    _looked[key] = (time.monotonic(), d)
    await run_in_threadpool(_picture, svc, p, d, now)
    return d


def _picture(svc: Services, p: siteproposals.Proposal, d: Draft, live: dict[str, str]) -> None:
    """A picture of a proposed version that came without any, behind the page (siteshots.py): of
    the website as it would be."""
    if p.shots:
        return
    rest = {f: h for f, h in live.items() if not website.in_scope(f, d.scope)}
    v = siteversions.Version(
        p.event["id"], p.at, "", {**rest, **d.going}, d.change, servers=d.servers
    )
    shot = str((siteversions._kept(svc).get(v.id) or {}).get("shot") or "")
    known = siteversions.Details(shot=shot, seen=d.seen, asked=True)
    siteshots.want(svc, [v], {v.id: known})


NAMING_SECONDS = 6.0


async def name_lines(svc: Services, lines: list[Line], live: str) -> None:
    """Proposals nobody described are called by what they change from what is online now, and
    shown with the picture the belfry took of them."""
    until = time.monotonic() + NAMING_SECONDS
    mine = [x for x in lines if x.proposal]
    kept = await run_in_threadpool(siteversions._kept, svc) if mine else {}
    for x in mine:
        assert x.proposal is not None
        shot = str((kept.get(x.proposal.event["id"]) or {}).get("shot") or "")
        if not x.pics and shot.startswith("https://"):
            x.pics = [_shot(shot)]
        if x.proposal.title == siteproposals.UNTITLED and time.monotonic() < until:
            d = await look(svc, x.proposal, live)
            if d.seen:
                x.title = _capital(sitediff.title(d.seen))


def page_html(
    svc: Services,
    me: dict[str, Any],
    msg: str,
    err: str,
    view: View,
    opened: Line | None,
    most: int,
    pic: int,
    draft: Draft | None,
) -> str:
    from . import console

    s = svc.settings
    domain = website.domain(svc)
    more = f"&amp;n={most}" if most > siteversions.PAGE else ""
    inner = ""
    if opened:
        extra = after_html(svc, view.current) if opened.state == "live" else ""
        inner = open_html(s, opened, pic, extra)
    if msg == PROPOSED and opened and opened.proposal:  # said on the version itself
        inner, msg = consoleui.notes(msg, "") + inner, ""
    if draft:
        inner = propose_html(svc, draft, me["csrf"], view.agent, "-in")
    rows = add_html(draft is not None, inner) if view.back else ""
    rows += "".join(row_html(s, x, x is opened, inner, more) for x in view.lines)
    listed = f'<div class="wlist">{rows}</div>' if rows else ""
    if view.words:
        listed = f'<p class="note-soft">{E(view.words)}</p>{listed}'
    if view.more and most < siteversions.MOST:
        n = min(siteversions.MOST, most + siteversions.PAGE)
        listed += (
            f'<p class="wmore"><a class="btn ghost" href="{PATH}?n={n}" data-in>Show more</a></p>'
        )
    if draft:
        side = f'<div class="wside">{propose_html(svc, draft, me["csrf"], view.agent, "")}</div>'
    else:
        side = f'<div class="wside" aria-live="polite">{inner}</div>'
    body = f"""{STYLE}<div class="wv"><div class="khead"><header class="whead"><div><h1>Website</h1><a class="site" href="https://{E(domain)}" target="_blank" rel="noopener">{E(domain)}</a></div></header>
{consoleui.notes(msg, err or view.trouble)}</div><div class="lscroll" id="wbody"><div class="wcols">
<div class="wleft">{listed}{members_html(svc)}</div>{side}</div></div></div>{SCRIPT}"""
    return console.frame("Website", PATH, me, body, panels=True)


def _confirm(me: dict[str, Any], title: str, inner: str, action: str, hidden: str, go: str) -> str:
    from . import console

    body = f"""{STYLE}<div class="wv"><div class="khead"><header class="whead"><h1>{E(title)}</h1></header></div><div class="lscroll">
<article class="wask"><div class="wopen">{inner}
<div class="wacts"><form method="post" action="{E(action)}">{_hidden(csrf=me["csrf"])}{hidden}
<button class="btn" type="submit" data-busy-label="One moment…">{E(go)}</button></form><a class="btn ghost" href="{PATH}">Cancel</a></div>
</div></article></div></div>"""
    return console.frame("Website", PATH, me, body, panels=True)


def confirm_html(svc: Services, me: dict[str, Any], code: str) -> str | None:
    """The question before rolling back; None when that can't be done."""
    v = siteversions.by_code(svc, code)
    root = siteversions.live_root(svc)
    if v is None or v.current or not siteversions.can_go_back(svc):
        return None
    if siteversions.missing(svc, set(v.paths.values())):
        return None
    d = siteversions.details(svc, [v])[v.id]
    live = homepage.manifest_paths(root) if root else {}
    change = website.diff(live, v.paths, None)
    seen = siteversions.see(svc, live, v.paths, seconds=LOOK_SECONDS)
    what = f"<h2>{E(_capital(d.summary))}</h2>" if d.summary else ""
    return _confirm(
        me,
        f"Put the version of {said_when(svc.settings, v.at)} back online?",
        f"""{what}<div class="wmeta"><p>What visitors will see differently from now:</p>{what_html(change, seen)}
<p>Nothing is deleted: what is online now stays in the list.</p></div>""",
        f"{PATH}/back/{v.code}",
        _hidden(live=(root or {}).get("id", "")),
        "Yes, roll back",
    )


TAKES_OFF = (
    "The website changed since this version was made. Deploying it takes those changes off again:"
)


def takes_off(svc: Services, p: siteproposals.Proposal, d: Draft) -> str:
    """What changed on the website since P was made and would be changed again by putting P
    online, in words; "" when nothing did, or when it can't be known. P was made against the
    version online when its site was published; for one from the page's form, whose site is the
    belfry's copy, that is what was noted then (``base``)."""
    if d.seen is None:
        return ""
    try:
        if p.made_here:
            kept = siteversions._kept(svc).get(p.event["id"]) or {}
            was = siteversions.find(svc, str(kept.get("base") or ""))
        else:
            was = siteversions.online_at(svc, d.made)
        root = siteversions.live_root(svc)
        live = homepage.manifest_paths(root) if root else {}
        if was is None or was.paths == live or homepage.aggregate_hash(live) != d.live:
            return ""
        since = siteversions.see(svc, was.paths, live, seconds=LOOK_SECONDS)
    except Exception as exc:  # noqa: BLE001 — only a warning is missing
        log.warning("website page: changes since not read: %s", type(exc).__name__)
        return ""
    if since is None:
        return ""
    again = {*d.seen.changed, *d.seen.added, *d.seen.removed}
    both = sitediff.Seen(
        [f for f in since.changed if f in again],
        [f for f in since.added if f in again],
        [f for f in since.removed if f in again],
        look=since.look and d.seen.look and d.scope is None,
    )
    return sitediff.words(both) if both.pages or both.look else ""


def confirm_deploy_html(
    svc: Services, me: dict[str, Any], x: Line, d: Draft, takes: str = ""
) -> str:
    """The question before putting a proposed version online. TAKES: ``takes_off``."""
    warn = (
        f'<div class="wwarn" role="note"><p><b>{TAKES_OFF}</b></p><p>{E(takes)}</p></div>'
        if takes
        else ""
    )
    whole = (
        "The rest of the website stays as it is." if d.scope else "It replaces the whole website."
    )
    return _confirm(
        me,
        "Put this version online?",
        f"""{warn}<h2>{E(x.title)}</h2><div class="wmeta"><p>{E(x.by)}, {E(said_when(svc.settings, x.at))}</p>
<p>What visitors will see differently from now:</p>{what_html(d.change, d.seen)}
<p>{whole} What is online now stays in the list.</p></div>""",
        x.href,
        _hidden(live=d.live, files=d.files),
        "Yes, deploy",
    )


async def page(
    request: Request, me: dict[str, Any], draft: Draft | None = None, err: str = ""
) -> HTMLResponse:
    svc: Services = request.app.state.services
    msg, said = flash.peek(request, svc)
    q = request.query_params if request.method == "GET" else {}
    raw = q.get("n", "")
    most = int(raw) if re.fullmatch(r"[0-9]{1,3}", raw) else siteversions.PAGE
    most = max(siteversions.PAGE, min(siteversions.MOST, most))
    pic = int(q.get("p", "")) if re.fullmatch(r"[0-9]", q.get("p", "")) else 0
    if draft is None and q.get("new") == "1":
        draft = Draft()
    view = await run_in_threadpool(load, svc, most)
    opened = None
    await name_lines(svc, view.lines, view.live)
    if not view.back:
        if draft:
            err, draft = err or draft.error, None
    if draft is None and view.lines:
        opened = next((x for x in view.lines if x.code == q.get("v", "")), view.lines[0])
        if opened.proposal:
            d = await look(svc, opened.proposal, view.live)
            opened.change, opened.seen = d.change, d.seen
            if d.error:
                opened.state, opened.note = "fixed", d.error
    out = await run_in_threadpool(
        page_html, svc, me, msg, err or said, view, opened, most, pic, draft
    )
    return flash.clear(HTMLResponse(out, headers={"Cache-Control": "no-store"}), request)


ADMINS = "Only admins can change the website."
_tasks: set[Any] = set()


def register(app: FastAPI, admin_form: Any, who: Any, back: Any) -> None:
    """The routes, under the console (belfry.<domain>/website/…). ADMIN_FORM checks the
    person and the form's token, like every form of the console."""

    def svc(request: Request) -> Services:
        return request.app.state.services

    def off(request: Request) -> bool:
        return not siteversions.on(svc(request).settings)

    async def admin_page(request: Request) -> dict[str, Any] | None:
        me = await who(request)
        return me if me and me["admin"] and not off(request) else None

    async def admin_posts(request: Request, csrf: str) -> dict[str, Any] | None:
        return None if off(request) else await admin_form(request, csrf)

    def fresh(request: Request) -> None:
        hp = getattr(request.app.state, "homepage", None)
        if hp is not None:
            hp._site = None  # shown now, not after the manifest cache expires

    @app.get("/console/website/back/{code}", response_class=HTMLResponse)
    async def back_ask(code: str, request: Request):
        me = await admin_page(request)
        if me is None:
            return back(PATH, err=ADMINS)
        try:
            out = await run_in_threadpool(confirm_html, svc(request), me, code)
        except Exception as exc:  # noqa: BLE001
            log.warning("website page: not readable: %s", type(exc).__name__)
            return back(PATH, err="The versions could not be read just now.")
        if out is None:
            return back(PATH, err="The website can't be rolled back to that version.")
        return HTMLResponse(out, headers={"Cache-Control": "no-store"})

    @app.post("/console/website/back/{code}")
    async def back_do(code: str, request: Request, csrf: str = Form(""), live: str = Form("")):
        me = await admin_posts(request, csrf)
        if me is None:
            return back(PATH, err=ADMINS)
        s = svc(request)

        def work() -> dict[str, Any]:
            v = siteversions.by_code(s, code)
            if v is None:
                raise homepage.HomepageError("No such version of the website.")
            return siteversions.roll_back(s, v.id, me["name"] or "an admin", live)

        try:
            out = await run_in_threadpool(work)
        except homepage.HomepageError as exc:
            return back(PATH, err=str(exc))
        except Exception as exc:  # noqa: BLE001 — the relay or the file server is away
            log.warning("website page: going back failed: %r", exc)
            return back(PATH, err="That did not work: the website is as it was. Try again.")
        fresh(request)
        log.info("console: %s rolled the website back to version %s", me["email"], code)
        task = asyncio.get_running_loop().create_task(test_after(request.app, out["snapshot"]))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
        return back(PATH, msg="Done: the website is that version again.")

    async def proposed(s: Services, code: str) -> tuple[Line, Draft] | None:
        view = await run_in_threadpool(load, s, siteversions.PAGE)
        x = next((x for x in view.lines if x.proposal and x.code == code), None)
        if x is None or x.proposal is None:
            return None
        d = await look(s, x.proposal, view.live, fresh=True)
        await name_lines(s, [x], view.live)
        return x, d

    NOT_WAITING = "That version isn't waiting any more. Look at the list again."

    @app.get("/console/website/deploy/{code}", response_class=HTMLResponse)
    async def deploy_ask(code: str, request: Request):
        me = await admin_page(request)
        if me is None:
            return back(PATH, err=ADMINS)
        found = await proposed(svc(request), code)
        if found is None:
            return back(PATH, err=NOT_WAITING)
        x, d = found
        if d.error:
            return back(PATH, err=d.error)
        takes = await run_in_threadpool(takes_off, svc(request), x.proposal, d)
        out = await run_in_threadpool(confirm_deploy_html, svc(request), me, x, d, takes)
        return HTMLResponse(out, headers={"Cache-Control": "no-store"})

    @app.post("/console/website/deploy/{code}")
    async def deploy_do(
        code: str,
        request: Request,
        csrf: str = Form(""),
        live: str = Form(""),
        files: str = Form(""),
    ):
        me = await admin_posts(request, csrf)
        if me is None:
            return back(PATH, err=ADMINS)
        s = svc(request)
        siteproposals.forget()  # somebody else may have answered it since
        found = await proposed(s, code)
        if found is None:
            return back(PATH, err=NOT_WAITING)
        x, d = found
        if d.error:
            return back(PATH, err=d.error)
        try:
            await siteproposals.deploy(s, x.proposal, me, files, live)  # type: ignore[arg-type]
        except (homepage.HomepageError, ValueError) as exc:
            return back(PATH, err=str(exc))
        except Exception as exc:  # noqa: BLE001 — the relay or the file server is away
            log.warning("website page: deploy failed: %r", exc)
            return back(PATH, err="That did not work: the website is as it was. Try again.")
        fresh(request)
        log.info("console: %s put website proposal %s online", me["email"], code)
        return back(PATH, msg="Done: it is online.")

    @app.get("/console/website/members-back", response_class=HTMLResponse)
    async def members_ask(request: Request):
        me = await admin_page(request)
        if me is None:
            return back(PATH, err=ADMINS)
        s = svc(request).settings
        kept = await run_in_threadpool(membersite.kept_versions, s) if _members_on(s) else []
        if len(kept) < 2:
            return back(PATH, err="There is no version kept from before.")
        whens = [said_when(s, k["at"]) if k["at"] else "earlier" for k in kept]
        inner = f"""<h2>Now: {E(whens[0])} → then: {E(whens[1])}</h2>
<div class="wmeta"><p>{website._files(kept[0]["files"])} now → {website._files(kept[1]["files"])} after going back. The version shown now is kept, so this can be undone.</p></div>"""
        return HTMLResponse(
            _confirm(
                me,
                "Roll back the members only website?",
                inner,
                f"{PATH}/members-back",
                _hidden(live=membersite.live_id(s)),
                "Yes, roll back",
            ),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/console/website/members-back")
    async def members_do(request: Request, csrf: str = Form(""), live: str = Form("")):
        me = await admin_posts(request, csrf)
        s = svc(request).settings
        if me is None or not _members_on(s):
            return back(PATH, err=ADMINS)
        try:
            await run_in_threadpool(membersite.go_back, s, live)
        except membersite.PublishError as exc:
            return back(PATH, err=exc.message)
        log.info("console: %s rolled back the members' pages", me["email"])
        return back(PATH, msg="Done: the members only website is that version again.")

    @app.post("/console/website/propose", response_class=HTMLResponse)
    async def propose_form(
        request: Request, csrf: str = Form(""), path: str = Form(""), ref: str = Form("")
    ):
        me = await admin_posts(request, csrf)
        if me is None:
            return back(PATH, err=ADMINS)
        s = svc(request)
        d = await check(s, Draft(path.strip()[:250], ref.strip()[:400]))
        if d.error:
            return await page(request, me, d)

        def work() -> str:
            _vs, _more = siteversions.versions(s, siteversions.PAGE)
            root = siteversions.live_root(s)
            since = next((v.at for v in _vs if v.current), root["created_at"] if root else 0)
            words = sitediff.words(d.seen) if d.seen else ""
            made = siteproposals.propose(s, me, d.going, d.servers, d.scope, words, d.shots, since)
            was = siteversions.online_at(s, d.made)  # what it was made against (takes_off)
            siteversions.record(s, made, base=was.id if was else "")
            return made

        try:
            made = await run_in_threadpool(work)
        except homepage.HomepageError as exc:
            d.error = str(exc)
        except Exception as exc:  # noqa: BLE001 — the relay or the file server is away
            log.warning("website page: not proposed: %r", exc)
            d.error = "That did not work, so nothing was proposed. Try again."
        if d.error:
            return await page(request, me, d)
        log.info("console: %s proposed a version of the website", me["email"])
        code = siteversions.code_of(made)
        return back(f"{PATH}?v={code}", msg=PROPOSED)
