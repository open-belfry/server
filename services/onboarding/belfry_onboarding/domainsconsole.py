"""The console page "Domains" (belfry.<domain>/domains, admins): the belfry's primary domain and
the ones that redirect to it (docs/domains.md, step 1). Built to the boards console/domains-*
(list, add, check-checking / -notyet / -cert / -ready, detail-redirect, remove, detail-primary):
their layout and their words. Every change goes through domains.py; nothing is decided here.

Pages (on the console host; /console/… inside the service):

- ``/domains``: the list. ``/domains/add``: the form (Redirects; "Also answers" is shown greyed,
  it comes later).
- ``/domains/<name>``: a domain. The primary and a redirect that works get the detail page; a
  redirect on its way gets ``/domains/<name>/check``, which shows where it stands:
  ``notyet`` (its DNS does not point here: the records to set, Check again), ``checking`` (asked,
  the server is applying it), ``cert`` (applied, https://<name>/ does not answer yet: the
  certificate), ``ready``.
- ``/domains/<name>/remove``: asks first, and says what stops working.

Forms work without script: a POST, a redirect, and a fixed message picked by key, carried in the
signed flash cookie (flash.py). No page shows text from its address: the name in a path is only
ever looked up in the belfry's own list, and a name that is not there gets the list back.
Script only adds: the check page asks ``/domains/<name>/status`` every few seconds while a
domain is on its way and reloads when its state changes, sends "Check again" by itself every 10
minutes while the page is open, and the Copy buttons.
"""

# ruff: noqa: E501 — the page's CSS and HTML lines
from __future__ import annotations

import logging
import secrets as pysecrets
import time
from html import escape as E
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import console, domainrules, domains, flash
from .core import Services

log = logging.getLogger(__name__)

PATH = "/domains"
NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

# What a page says after a form, by key (never text from the request).
MSG = {
    "removed": "The domain was removed.",
    "expired": "This page expired. Try again.",
    "gone": "That domain isn't on the list.",
    "format": "That isn't a domain name. Type it like example.org, without www or https://.",
    "primary": "That is this belfry's own domain.",
    "under_primary": "Names under this belfry's own domain can't be added.",
    "overlap": "That name is already covered by one of this belfry's domains.",
    "exists": "That domain is on the list already.",
    "limit": "A belfry holds at most ten other domains.",
    "role": "A domain can only be added as Redirects for now.",
    "also": "An older name of this belfry is changed on the server: belfry domains.",
    "unsupported": "This belfry can't change its domains from here. "
    "Use belfry domains on the server.",
}

INTRO = (
    "The names people can reach this belfry at. One is the primary: links, members' addresses "
    "and e-mail use it."
)

_IC = {
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>',
    "chev": '<path d="M9 5l7 7-7 7"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "warn": '<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17h.01"/>',
}


def ic(name: str, cls: str = "") -> str:
    return f'<svg class="ic{" " + cls if cls else ""}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{_IC[name]}</svg>'


# The boards' sizes and radii in the theme's colours (the boards' greys are the base theme's
# own); the three state colours (ready, waiting, danger) are the boards', light and dark.
STYLE = """<style>
.dz{--d-acc:var(--ok,#1E7B3A);--d-accbg:#E4F0E6;--d-warn:#8A5300;--d-warnbg:#FFF1D6;--d-bad:#B3261E;
font-size:15px;line-height:22px}
@media (prefers-color-scheme:dark){.dz{--d-accbg:#173022;--d-warn:#F3C46B;--d-warnbg:#3A2C10;--d-bad:#FF8A80}}
.dz .ic{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;flex:none}
.dz .pnl{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:24px;max-width:950px;box-sizing:border-box}
.dz .pnl.w640{max-width:690px} .dz .pnl.w720{max-width:720px}
.dz .crumb{font-size:14px;color:var(--fg-muted);display:inline-flex;align-items:center;gap:4px;margin-bottom:6px;text-decoration:none}
.dz .crumb:hover{color:var(--fg)} .dz .crumb .ic{width:14px;height:14px}
.dz h1{font-size:26px;line-height:32px;margin:0 0 6px;font-weight:700}
.dz h1.hr{display:flex;gap:10px;align-items:center;flex-wrap:wrap;overflow-wrap:anywhere}
.dz .lead{color:var(--fg-muted);font-size:15px;line-height:22px;margin:0 0 18px;max-width:720px}
.dz .dl{border:1px solid var(--border);border-radius:14px;overflow:hidden}
.dz .r{display:flex;align-items:center;gap:14px;padding:14px 16px;position:relative;color:inherit;text-decoration:none}
.dz .r+.r{border-top:1px solid var(--border)}
.dz a.r:hover{background:var(--surface-deep)}
.dz .r .rt{flex:1;min-width:0}
.dz .r .t{font-size:16px;font-weight:600;display:flex;align-items:center;gap:8px;flex-wrap:wrap;overflow-wrap:anywhere}
.dz .r .s{display:block;font-size:14px;line-height:20px;color:var(--fg-muted);margin-top:2px}
.dz .r .chev{width:16px;height:16px;color:var(--fg-muted)}
.dz .role{font-size:12px;font-weight:700;padding:2px 8px;border-radius:999px;letter-spacing:.01em;white-space:nowrap}
.dz .role.pri{background:var(--fg);color:var(--surface)}
.dz .role.red{background:var(--surface-deep);color:var(--fg-muted)}
.dz .role.also{background:#FBE7C6;color:#7A4A00}
.dz .cmd{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;background:var(--surface-deep);border-radius:6px;padding:2px 6px;overflow-wrap:anywhere}
.dz .st{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600}
.dz .st.s-ok{color:var(--d-acc)} .dz .st.s-wait{color:var(--d-warn)} .dz .st.s-mut{color:var(--fg-muted)}
.dz .st .ic{width:15px;height:15px;stroke-width:2.6}
.dz .spin{width:15px;height:15px;border-radius:50%;border:2.5px solid var(--border);border-top-color:var(--d-acc);box-sizing:border-box;flex:none;display:inline-block;animation:dz-spin .9s linear infinite}
@keyframes dz-spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.dz .spin{animation:none}}
.dz .bt,.dz button.bt{width:auto;display:inline-flex;align-items:center;justify-content:center;gap:8px;height:40px;padding:0 16px;border-radius:10px;border:1px solid var(--border-strong);background:var(--surface);color:var(--fg);font:inherit;font-size:15px;font-weight:600;white-space:nowrap;box-sizing:border-box;text-decoration:none;cursor:pointer;margin:0;box-shadow:none}
.dz .bt.pri{background:var(--accent);color:var(--on-accent);border-color:var(--accent)}
.dz .bt.dan{color:var(--d-bad)}
.dz .bt.red{background:#B3261E;border-color:#B3261E;color:#fff}
.dz .bt .ic{width:16px;height:16px}
.dz .bt:focus-visible,.dz a.r:focus-visible,.dz .cp:focus-visible,.dz .crumb:focus-visible{outline:2px solid var(--fg);outline-offset:2px}
.dz .top{display:flex;align-items:flex-start;gap:16px} .dz .top .g{flex:1}
.dz .acts{display:flex;gap:10px;margin-top:12px;flex-wrap:wrap} .dz .acts form{margin:0;display:contents}
.dz .ph-add{display:none;margin-top:14px}
.dz .fld{display:flex;flex-direction:column;gap:6px;margin-bottom:18px}
.dz .fld label,.dz .fld .lb{font-size:14px;font-weight:600;margin:0}
.dz .fld input[type=text]{height:46px;border:1px solid var(--border-strong);border-radius:10px;padding:0 14px;font:inherit;font-size:16px;background:var(--surface);color:var(--fg);box-sizing:border-box;width:100%;margin:0}
.dz .fld input[type=text]:focus{border-color:var(--fg);box-shadow:0 0 0 3px var(--surface-deep);outline:0}
.dz .fld .h{font-size:13px;color:var(--fg-muted)}
.dz .opt{margin:0 0 8px;display:flex;gap:12px;align-items:flex-start;padding:12px 14px;border:1px solid var(--border);border-radius:12px;cursor:pointer;font-weight:400}
.dz .opt:has(input:checked){border-color:var(--fg)}
.dz .opt.off{opacity:.5;cursor:default}
.dz .opt input{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}
.dz .opt:has(input:focus-visible){outline:2px solid var(--fg);outline-offset:2px}
.dz .opt .rad{width:20px;height:20px;border-radius:10px;border:2px solid var(--border-strong);box-sizing:border-box;flex:none;margin-top:1px;position:relative}
.dz .opt:has(input:checked) .rad{border-color:var(--fg)}
.dz .opt:has(input:checked) .rad::after{content:"";position:absolute;inset:3px;border-radius:50%;background:var(--fg)}
.dz .opt b{font-size:15px;display:flex;gap:8px;align-items:center}
.dz .opt .ot>span{display:block;font-size:14px;line-height:20px;color:var(--fg-muted)}
.dz .later{font-size:14px;line-height:20px;font-weight:700;color:var(--d-warn);background:var(--d-warnbg);border-radius:6px;padding:1px 6px;letter-spacing:.03em}
.dz .box{border-radius:12px;padding:14px 16px;margin:12px 0;color:var(--fg)}
.dz .box.b-wait{background:var(--d-warnbg)} .dz .box.b-ok{background:var(--d-accbg)} .dz .box.b-mut{background:var(--surface-deep)}
.dz .box.b-bad{background:color-mix(in srgb,var(--d-bad) 12%,transparent)}
.dz .box .tt{font-weight:700;font-size:15px;display:flex;align-items:center;gap:8px;margin-bottom:4px}
.dz .box.b-wait .tt{color:var(--d-warn)} .dz .box.b-ok .tt{color:var(--d-acc)} .dz .box.b-bad .tt{color:var(--d-bad);margin:0}
.dz .box p{margin:0;font-size:14px;line-height:20px;overflow-wrap:anywhere}
.dz .recs{border:1px solid var(--border);border-radius:10px;overflow:hidden;margin:10px 0;background:var(--surface)}
.dz .rec{display:grid;grid-template-columns:1.3fr .5fr 1fr 36px;gap:8px;align-items:center;padding:9px 12px;font-family:var(--font-mono,ui-monospace,Menlo,monospace);font-size:13px;overflow-wrap:anywhere}
.dz .rec+.rec{border-top:1px solid var(--border)}
.dz .rec.h{font-family:inherit;font-size:12px;font-weight:600;color:var(--fg-muted);background:var(--surface-deep)}
.dz .rec .ty-ph{display:none}
.dz .cp,.dz button.cp{width:30px;height:30px;border-radius:8px;border:1px solid var(--border-strong);display:flex;align-items:center;justify-content:center;color:var(--fg-muted);background:none;padding:0;margin:0;cursor:pointer;box-shadow:none}
.dz .cp[hidden]{display:none} .dz .cp .ic{width:14px;height:14px} .dz .cp.done{color:var(--d-acc);border-color:var(--d-acc)}
.dz .kv{border:1px solid var(--border);border-radius:14px;overflow:hidden;margin-bottom:14px}
.dz .kv .r{padding:12px 16px;align-items:flex-start}
.dz .kv .k{font-size:14px;color:var(--fg-muted);width:150px;flex:none}
.dz .kv .v{flex:1;font-size:15px;min-width:0;overflow-wrap:anywhere}
.dz .kv .v small{display:block;font-size:13px;color:var(--fg-muted);line-height:18px;margin-top:2px}
.dz .small{font-size:13px;margin:12px 0 0}
.dz .dz-shade{position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:50}
.dz .sheet{position:fixed;z-index:51;left:50%;top:50%;transform:translate(-50%,-50%);width:min(560px,calc(100vw - 32px));background:var(--surface);border-radius:18px;padding:24px;box-shadow:0 20px 60px rgba(0,0,0,.25);box-sizing:border-box}
.dz .sheet h2{margin:0 0 8px;font-size:21px;line-height:27px;overflow-wrap:anywhere}
.dz .sheet p{margin:0 0 14px;font-size:15px;line-height:21px;color:var(--fg-muted);overflow-wrap:anywhere}
.dz .sheet .bts{display:flex;flex-direction:row-reverse;justify-content:flex-start;gap:10px;margin-top:18px}
.dz .sheet form{margin:0;display:contents}
@media (max-width:899.98px){
.page:has(.dz){padding:14px 14px 16px}
.dz .pnl{padding:18px 16px;border-radius:14px;max-width:none}
.dz h1{font-size:23px;line-height:29px}
.dz .r{padding:12px 14px;gap:12px} .dz .r .t{font-size:15px} .dz .r .s{font-size:13px;line-height:18px}
.dz .rec{grid-template-columns:1fr 36px;gap:2px 8px;font-size:12.5px}
.dz .rec.h,.dz .rec .ty{display:none} .dz .rec .ty-ph{display:inline}
.dz .rec .n2{grid-column:1} .dz .rec .cp{grid-row:1/span 2;grid-column:2}
.dz .kv .k{width:auto;font-size:13px} .dz .kv .r{flex-direction:column;align-items:flex-start;gap:2px}
.dz .bt{height:44px}
.dz .acts{flex-direction:column} .dz .acts .bt,.dz .bt.wide{width:100%}
.dz .wd-add{display:none} .dz .ph-add{display:block}
.dz .sheet{left:0;right:0;top:auto;bottom:0;transform:none;width:auto;border-radius:20px 20px 0 0;padding:22px 18px calc(40px + env(safe-area-inset-bottom));box-shadow:0 -10px 40px rgba(0,0,0,.2)}
.dz .sheet h2{font-size:19px;line-height:25px}
.dz .sheet .bts{flex-direction:column;gap:0;margin-top:0} .dz .sheet .bts .bt{width:100%;margin-top:8px}
}
</style>"""

# Only adds to what the pages do by themselves (see the module's note).
SCRIPT = """<script>
(function(){var z=document.querySelector('.dz');if(!z)return;
z.querySelectorAll('.cp').forEach(function(b){b.hidden=false;b.addEventListener('click',function(){
var v=b.getAttribute('data-copy')||'';function ok(){b.classList.add('done');setTimeout(function(){b.classList.remove('done')},1500)}
if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(v).then(ok,function(){})}
else{var t=document.createElement('textarea');t.value=v;document.body.appendChild(t);t.select();
try{document.execCommand('copy');ok()}catch(e){}t.remove()}})});
var c=z.querySelector('[data-state]');if(!c)return;var s=c.getAttribute('data-state'),u=c.getAttribute('data-status');
if(s==='checking'||s==='cert'){setInterval(function(){fetch(u,{credentials:'same-origin',headers:{Accept:'application/json'}})
.then(function(r){return r.ok?r.json():null}).then(function(j){if(j&&j.state!==s)location.reload()}).catch(function(){})},5000)}
if(s==='notyet'){var f=document.getElementById('dz-again');if(f)setTimeout(function(){
if(f.requestSubmit)f.requestSubmit();else f.submit()},600000)}
})();
</script>"""

ROLE = {
    "primary": '<span class="role pri">Primary</span>',
    "redirect": '<span class="role red">Redirects</span>',
    "also": '<span class="role also">Also answers</span>',
}


def st(kind: str, text: str) -> str:
    mark = {"ok": ic("check"), "wait": ic("warn"), "spin": '<span class="spin"></span>', "mut": ""}[
        kind
    ]
    cls = {"ok": "s-ok", "wait": "s-wait"}.get(kind, "s-mut")
    return f'<span class="st {cls}">{mark}{E(text)}</span>'


# ── what a domain's page needs to know ──────────────────────────────────────────────────────
def state_of(row: dict[str, Any]) -> str:
    """A row of ``rows`` → primary | notyet | checking | cert | ready | removing."""
    if row["role"] == "primary":
        return "primary"
    if row.get("waiting"):
        return "notyet"
    if row.get("pending") == "add":
        return "checking"
    if row.get("pending") == "remove":
        return "removing"
    if row.get("ready"):
        return "ready"
    # applied and not answering: the certificate, unless its DNS went elsewhere since
    return "notyet" if row.get("dns") == "not_yet" else "cert"


def rows(settings: Any) -> list[dict[str, Any]]:
    """The list (domains.listing) and, after it, the names that wait for their DNS. Blocking."""
    out = domains.listing(settings)["domains"]
    for name, rec in domains.waiting(settings).items():
        out.append(
            {
                "role": "redirect",
                **domains.check(settings, name),
                "ready": False,
                "waiting": True,
                "checked": rec.get("checked"),
            }
        )
    return out


def find(settings: Any, name: str) -> dict[str, Any] | None:
    """The row of NAME as the belfry knows it, or None: a name from an address is only ever
    looked up, never shown."""
    name = domainrules.normal(name)
    return next((r for r in rows(settings) if r["name"] == name), None)


def summary(settings: Any) -> str:
    """The Setup page's line (HTML): the primary, and what redirects to it."""
    p = E(domains.primary(settings))
    older = domains.also(settings)
    if older:  # after a move: the old name is what an admin looks for here
        return f"<b>{p}</b>; {E(older[0])} also answers."
    others = domains.redirects(settings)
    if not others:
        return f"<b>{p}</b>"
    if len(others) == 1:
        return f"<b>{p}</b>, and {E(others[0])} that redirects to it."
    return f"<b>{p}</b>, and {len(others)} others that redirect to it."


def ago(then: Any, now: float | None = None) -> str:
    try:
        d = max(0, int((now or time.time()) - float(then)))
    except (TypeError, ValueError):
        return ""
    if d < 60:
        return "just now"
    if d < 3600:
        n = d // 60
        return f"{n} minute{'s' if n != 1 else ''} ago"
    n = d // 3600
    return f"{n} hour{'s' if n != 1 else ''} ago"


def mail_rows(svc: Services) -> list[tuple[str, str]]:
    """The primary's two mail rows, from what the belfry already knows (the mail check of the
    status page, the mail settings). What it can't know is said plainly, never guessed."""
    from . import mailcheck

    p = E(domains.primary(svc.settings))
    try:
        checks = mailcheck.status_rows(svc)
    except Exception:  # noqa: BLE001
        checks = []
    if not checks:
        got = (
            st("mut", "Not checked")
            + "<small>This belfry isn't checking its incoming mail.</small>"
        )
    elif all(c.get("up") for c in checks):
        got = st("ok", "Yes") + f"<small>Mail to anyone@{p} arrives</small>"
    else:
        got = st("wait", "Not now") + "<small>The mail check is failing: see Status.</small>"
    provider, sender = console.mail_state(svc.settings)
    if provider:
        sent = st("mut", "Set up") + f"<small>Through {E(provider)}, as {E(sender)}</small>"
    else:
        sent = st("wait", "Not yet") + "<small>No mail provider yet: Setup › E-mail.</small>"
    return [("Receives mail", got), ("Can send mail", sent)]


def sessions_line(n: int | None) -> str:
    """The list row's last words (board domains-after: "12 sessions still use it."); "" when
    this belfry keeps no count."""
    if n is None:
        return ""
    if n == 0:
        return "No sessions use it any more."
    return "1 session still uses it." if n == 1 else f"{n} sessions still use it."


def also_mail(svc: Services, name: str) -> str:
    """The "Receives mail" value of an older name, from its MX record: only what DNS says."""
    from . import mailcheck

    p = domains.primary(svc.settings)
    try:
        hosts = []
        for r in mailcheck.RESOLVE(name, "MX"):
            parts = r.split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].rstrip("."):
                hosts.append(parts[1].rstrip(".").lower())
        if not hosts:
            return st("wait", "No") + (
                f"<small>{E(name)} has no MX record. To receive mail there: "
                f"{E(name)} MX 10 {E(p)}.</small>"
            )
        mine = {a for v in mailcheck._addresses(p).values() for a in v}
        for h in hosts:
            if h in (name, p) or mine & {a for v in mailcheck._addresses(h).values() for a in v}:
                return st("ok", "Yes") + f"<small>Mail to anyone@{E(name)} still arrives</small>"
        return st("wait", "No") + f"<small>The MX record of {E(name)} names another server.</small>"
    except Exception:  # noqa: BLE001 — DNS not answering: not known, never guessed
        return st("mut", "Not known")


# ── the pages ───────────────────────────────────────────────────────────────────────────────
def _note(msg: str, err: str) -> str:
    out = ""
    if err:
        out += (
            f'<div class="box b-bad" role="alert"><div class="tt">{ic("warn")}{E(err)}</div></div>'
        )
    if msg:
        out += (
            f'<div class="box b-ok" role="status"><div class="tt">{ic("check")}{E(msg)}</div></div>'
        )
    return out


def _crumb(to: str, text: str) -> str:
    return f'<a class="crumb" href="{to}">{ic("back")}{text}</a>'


def _wrap(who: dict[str, Any], inner: str, width: str = "") -> str:
    body = f'{STYLE}<div class="dz"><div class="pnl{" " + width if width else ""}">{inner}</div></div>{SCRIPT}'
    return console.frame("Setup", "/setup", who, body, panels=True)


def _row_state(row: dict[str, Any]) -> str:
    s = state_of(row)
    return {
        "primary": st("ok", "Ready"),
        "ready": st("ok", "Ready"),
        "notyet": st("wait", "Doesn't point here yet"),
        "checking": st("spin", "Checking…"),
        "cert": st("spin", "Making the certificate…"),
        "removing": st("mut", "Being removed…"),
    }[s]


def list_html(svc: Services, who: dict[str, Any], msg: str = "", err: str = "") -> str:
    p = domains.primary(svc.settings)
    items = ""
    for r in rows(svc.settings):
        if r["role"] == "primary":
            sub = "Links, members' addresses and e-mail use this name."
        elif r["role"] == "also":
            line = sessions_line(domains.still_using(svc, r["name"]))
            sub = f"Pages send people to {E(p)}; apps, files and mail still work here." + (
                f" <b>{line}</b>" if line else ""
            )
        else:
            sub = f"Every page goes to {E(p)}."
        items += (
            f'<a class="r" href="{PATH}/{E(r["name"])}"><span class="rt"><span class="t">{E(r["name"])}'
            f'{ROLE[r["role"]]}</span><span class="s">{sub}</span></span>'
            f"{_row_state(r)}{ic('chev', 'chev')}</a>"
        )
    add = f'<a class="bt pri%s" href="{PATH}/add">{ic("plus")}Add a domain</a>'
    inner = (
        f"{_crumb('/setup', 'Setup')}"
        f'<div class="top"><div class="g"><h1>Domains</h1></div><span class="wd-add">{add % ""}</span></div>'
        f'<p class="lead">{INTRO}</p>{_note(msg, err)}<div class="dl">{items}</div>'
        f'<div class="ph-add">{add % " wide"}</div>'
    )
    return _wrap(who, inner)


def add_html(svc: Services, who: dict[str, Any], err: str = "") -> str:
    p = E(domains.primary(svc.settings))
    inner = f"""{_crumb(PATH, "Domains")}<h1>Add a domain</h1>
<p class="lead">Buy the name first, at any registrar. We check it points here before adding it.</p>{_note("", err)}
<form method="post" action="{PATH}/add"><input type="hidden" name="csrf" value="{E(who["csrf"])}">
<div class="fld"><label for="dz-name">Domain</label><input id="dz-name" type="text" name="name" required maxlength="253"
autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" inputmode="url" autofocus aria-describedby="dz-name-h">
<div class="h" id="dz-name-h">Without www or https://</div></div>
<div class="fld" style="margin-bottom:6px"><span class="lb" id="dz-role">What it does</span></div>
<div role="radiogroup" aria-labelledby="dz-role">
<label class="opt"><input type="radio" name="role" value="redirect" checked><span class="rad"></span><span class="ot"><b>Redirects</b><span>Every page goes to {p}. Nothing else.</span></span></label>
<label class="opt off"><input type="radio" name="role" value="also" disabled><span class="rad"></span><span class="ot"><b>Also answers <span class="later">LATER</span></b><span>A name of this belfry that works fully (apps, files, mail) while its pages lead to the primary.</span></span></label>
</div>
<div class="acts" style="margin-top:16px"><button class="bt pri">Check and add</button><a class="bt" href="{PATH}">Cancel</a></div></form>"""
    return _wrap(who, inner, "w640")


def _records(name: str, records: list[dict[str, str]]) -> str:
    out = '<div class="recs"><div class="rec h"><span>Name</span><span>Type</span><span>Value</span><span></span></div>'
    for r in records:
        shown = name if r["name"] == "@" else f"*.{name}"
        out += (
            f'<div class="rec"><span>{E(shown)}</span><span class="ty">{E(r["type"])}</span>'
            f'<span class="n2"><span class="ty-ph">{E(r["type"])} · </span>{E(r["value"])}</span>'
            f'<button type="button" class="cp" hidden data-copy="{E(r["value"])}" '
            f'aria-label="Copy {E(r["value"])}">{ic("copy")}</button></div>'
        )
    return out + "</div>"


def _count(n: int) -> str:
    return {1: "this record", 2: "these two records", 4: "these four records"}.get(
        n, f"these {n} records"
    )


def check_html(svc: Services, who: dict[str, Any], row: dict[str, Any], err: str = "") -> str:
    """A redirect domain on its way: the boards check-notyet / -checking / -cert / -ready."""
    name, p, csrf = E(row["name"]), E(domains.primary(svc.settings)), E(who["csrf"])
    s = state_of(row)
    head = (
        f'{_crumb(PATH, "Domains")}<h1 style="overflow-wrap:anywhere">{name}</h1>'
        f'<p class="lead" style="margin-bottom:6px">{ROLE["redirect"]} &nbsp;Every page goes to {p}.</p>{_note("", err)}'
    )
    wait = '<noscript><meta http-equiv="refresh" content="10"></noscript>'
    if s == "checking":
        body = (
            f'<div class="box b-mut"><div class="tt"><span class="spin"></span>Checking {name}…</div>'
            f"<p>Setting it up on the server. This takes a few minutes.</p></div>{wait}"
        )
    elif s == "notyet":
        records = row.get("records") or []
        checked = ago(row.get("checked"))
        last = f"Last checked {checked}. " if checked else ""
        body = (
            f'<div class="box b-wait"><div class="tt">{ic("warn")}Doesn\'t point here yet</div>'
            f"<p>At the company where you bought {name}, set {_count(len(records))}, then come "
            "back. It can take from a few minutes to a few hours.</p></div>"
            + (_records(row["name"], records) if records else "")
            + f'<div class="acts"><form method="post" action="{PATH}/{name}/check" id="dz-again">'
            f'<input type="hidden" name="csrf" value="{csrf}"><button class="bt pri">Check again</button></form>'
            f'<form method="post" action="{PATH}/{name}/remove"><input type="hidden" name="csrf" value="{csrf}">'
            '<button class="bt">Remove it</button></form></div>'
            f'<p class="lead small">{last}This page checks again every 10 minutes while it is open.</p>'
        )
    elif s == "cert":
        here = (
            f'<div class="box b-ok"><div class="tt">{ic("check")}Points here</div>'
            f"<p>{name} and *.{name} reach this belfry.</p></div>"
            if row.get("dns") == "points_here" and row.get("wildcard")
            else f'<div class="box b-ok"><div class="tt">{ic("check")}Points here</div><p>{name} reaches this belfry.</p></div>'
            if row.get("dns") == "points_here"
            else ""
        )
        body = (
            f'{here}<div class="box b-mut"><div class="tt"><span class="spin"></span>Making the certificate…</div>'
            f"<p>So browsers trust it (the lock). It can take a minute. You can leave this page.</p></div>{wait}"
        )
    else:  # ready
        body = (
            f'<div class="box b-ok"><div class="tt">{ic("check")}Ready</div><p>Try it: '
            f'<a href="https://{name}/" rel="noopener" style="color:inherit">{name}</a> opens {p}. '
            f"Links people already have keep working.</p></div>"
            f'<a class="bt wide" href="{PATH}">Back to Domains</a>'
        )
    status = f"{PATH}/{name}/status"
    inner = f'<div data-state="{s}" data-status="{status}">{head}{body}</div>'
    return _wrap(who, inner, "w720")


def _kv(pairs: list[tuple[str, str]]) -> str:
    return (
        '<div class="kv">'
        + "".join(
            f'<div class="r"><span class="k">{k}</span><span class="v">{v}</span></div>'
            for k, v in pairs
        )
        + "</div>"
    )


def _added(settings: Any, name: str) -> str:
    rec = domains.added(settings, name)
    try:
        t = time.gmtime(float(rec["at"]))
    except (KeyError, TypeError, ValueError):
        return ""
    day = f"{t.tm_mday} {time.strftime('%b', t)}"
    by = str(rec.get("by") or "").strip()
    return f"{day} by {E(by)}" if by else day


def detail_html(
    svc: Services, who: dict[str, Any], row: dict[str, Any], confirm: bool = False
) -> str:
    """The boards detail-redirect (and remove, with CONFIRM) and detail-primary."""
    settings = svc.settings
    name, p = E(row["name"]), E(domains.primary(settings))
    if row["role"] == "primary":
        try:
            here = bool(domainrules.RESOLVE(row["name"]))
        except Exception:  # noqa: BLE001
            here = False
        https = console.console_url(settings).startswith("https://")
        pairs = [
            (
                "What it does",
                f"Primary<small>Links, members' addresses (name@{p}), the From of e-mails, new sign-ins.</small>",
            ),
            ("Points here", st("ok", "Yes") if here else st("mut", "Not known")),
            ("Certificate", st("ok", "Ready") if https else st("mut", "Not known")),
            *mail_rows(svc),
        ]
        foot = (
            '<p class="lead" style="font-size:14px;margin:0">The primary can\'t be removed. '
            "Make another domain the primary first.</p>"
        )
        over = ""
    elif row["role"] == "also":
        # board domains-detail-still. Its two buttons (Make it the primary again, Remove) are
        # commands on the server for now: said in words, no button that does nothing
        if row.get("dns") == "points_here":
            here_v = st("ok", "Yes")
        elif row.get("dns") == "not_yet":
            here_v = st("wait", "No") + f"<small>{name} doesn't point at this belfry.</small>"
        else:
            here_v = st("mut", "Not known")
        n = domains.still_using(svc, row["name"])
        pairs = [
            (
                "What it does",
                f"Also answers<small>The old name: its pages send people to {p}; apps, files and "
                f"incoming mail keep working. The chat at chat.{name} keeps working as it is."
                "</small>",
            )
        ]
        if n is not None:
            count = "1 session" if n == 1 else f"{n} sessions"
            pairs.append(
                (
                    "Still used by",
                    f"{count}<small>Apps not updated yet, or browsers that haven't signed in "
                    "again. Falls as people move.</small>",
                )
            )
        pairs += [
            ("Points here", here_v),
            (
                "Certificate",
                st("ok", "Ready") if row.get("ready") else st("spin", "Making the certificate…"),
            ),
            ("Receives mail", also_mail(svc, row["name"])),
            (
                "Can send mail",
                st("mut", f"As {domains.primary(settings)}")
                + f"<small>Mail written from name@{name} leaves as name@{p}.</small>",
            ),
        ]
        foot = (
            '<p class="lead" style="font-size:14px;margin:0">Making it the primary again, or '
            "removing it, is done on the server: "
            f'<span class="cmd">belfry domains primary {name}</span>, '
            f'<span class="cmd">belfry domains remove {name}</span>. Removing it stops apps, '
            "files and mail on this name.</p>"
        )
        over = ""
    else:
        if row.get("dns") == "points_here":
            names = f"{name} and *.{name}" if row.get("wildcard") else name
            here_v = st("ok", "Yes") + f"<small>{names}</small>"
        elif row.get("dns") == "not_yet":
            here_v = st("wait", "No") + f"<small>{name} doesn't point at this belfry.</small>"
        else:
            here_v = st("mut", "Not known")
        pairs = [
            (
                "What it does",
                f"Redirects<small>Every page goes to {p}. Nothing else: no mail, no apps.</small>",
            ),
            ("Points here", here_v),
            ("Certificate", st("ok", "Ready") + "<small>Renewed by itself</small>"),
        ]
        when = _added(settings, row["name"])
        if when:
            pairs.append(("Added", when))
        foot = f'<a class="bt dan wide" href="{PATH}/{name}/remove">Remove {name}</a>'
        over = ""
        if confirm:
            over = (
                f'<a class="dz-shade" href="{PATH}/{name}" aria-label="Cancel" tabindex="-1"></a>'
                f'<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="dz-rm"><h2 id="dz-rm">Remove {name}?</h2>'
                f"<p>Links to {name} stop working. The name stays yours at your registrar; you "
                "can add it again later.</p>"
                f'<div class="bts"><form method="post" action="{PATH}/{name}/remove">'
                f'<input type="hidden" name="csrf" value="{E(who["csrf"])}">'
                f'<button class="bt red">Remove</button></form>'
                f'<a class="bt" href="{PATH}/{name}">Cancel</a></div></div>'
            )
    inner = f'{_crumb(PATH, "Domains")}<h1 class="hr">{name}{ROLE[row["role"]]}</h1>{_kv(pairs)}{foot}{over}'
    return _wrap(who, inner)


def tidy(typed: str) -> str:
    """What people paste into the field: a scheme, www. or a final slash are taken off (the
    field says "Without www or https://"); everything else is for the rules to judge."""
    name = domainrules.normal(typed)
    for scheme in ("https://", "http://"):
        name = name.removeprefix(scheme)
    if name.endswith("/") and name.count("/") == 1:
        name = name[:-1]
    return name.removeprefix("www.")


def register(app: FastAPI) -> None:
    def svc(request: Request) -> Services:
        return request.app.state.services

    async def who(request: Request) -> dict[str, Any] | None:
        s = svc(request)
        sess = console.read_session(s, request.cookies.get(console.COOKIE))
        return await run_in_threadpool(console.viewer, s, sess) if sess else None

    def to(request: Request, path: str, msg: str = "", err: str = "") -> RedirectResponse:
        return flash.redirect(svc(request), path, MSG.get(msg, ""), MSG.get(err, ""))

    def refused(me: dict[str, Any] | None) -> HTMLResponse | RedirectResponse | None:
        if me is None:
            return RedirectResponse(f"/login?to={PATH}", status_code=303)
        if not me["admin"]:
            body = "<h1>Domains</h1><p>Only the belfry's admins see this page.</p>"
            return HTMLResponse(console.frame("Domains", "/setup", me, body), status_code=403)
        return None

    def page(request: Request, html: str) -> HTMLResponse:
        return flash.clear(HTMLResponse(html, headers=NO_STORE), request)  # type: ignore[return-value]

    def same_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        if not origin:
            return True
        url = console.console_url(svc(request).settings).rstrip("/")
        return origin == "/".join(url.split("/")[:3])

    async def admin_form(request: Request) -> tuple[dict[str, Any] | None, Any]:
        form = await request.form()
        me = await who(request)
        ok = (
            me is not None
            and me["admin"]
            and same_origin(request)
            and pysecrets.compare_digest(str(form.get("csrf") or ""), me["csrf"] or "x")
        )
        return (me if ok else None), form

    def by(me: dict[str, Any]) -> str:
        return me.get("name") or me.get("email") or "an admin"

    @app.get("/console/domains", response_class=HTMLResponse)
    async def domains_page(request: Request):
        me = await who(request)
        if (no := refused(me)) is not None:
            return no
        s = svc(request)
        msg, err = flash.peek(request, s)
        return page(request, await run_in_threadpool(list_html, s, me, msg, err))

    @app.get("/console/domains/add", response_class=HTMLResponse)
    async def domains_add_page(request: Request):
        me = await who(request)
        if (no := refused(me)) is not None:
            return no
        s = svc(request)
        _msg, err = flash.peek(request, s)
        return page(request, await run_in_threadpool(add_html, s, me, err))

    @app.post("/console/domains/add")
    async def domains_add(request: Request):
        me, form = await admin_form(request)
        if me is None:
            return to(request, f"{PATH}/add", err="expired")
        s = svc(request)
        name = tidy(str(form.get("name") or ""))
        role = str(form.get("role") or "redirect")
        try:
            await run_in_threadpool(domains.ask, s.settings, name, role, by(me))
        except domains.Refusal as exc:
            key = str(exc.extra.get("reason") or exc.error)
            return to(request, f"{PATH}/add", err=key if key in MSG else "format")
        log.info("domains: %s asked for by partner %s", name, me["partner"])
        return RedirectResponse(f"{PATH}/{name}/check", status_code=303)

    async def known(request: Request, name: str) -> tuple[Any, dict[str, Any] | None]:
        """(a refusal or the viewer, the row of NAME or None)."""
        me = await who(request)
        if (no := refused(me)) is not None:
            return no, None
        return me, await run_in_threadpool(find, svc(request).settings, name[:260])

    @app.get("/console/domains/{name}", response_class=HTMLResponse)
    async def domains_detail(request: Request, name: str):
        me, row = await known(request, name)
        if not isinstance(me, dict):
            return me
        if row is None:
            return to(request, PATH, err="gone")
        s = state_of(row)
        if s == "removing":
            return RedirectResponse(PATH, status_code=303)
        if s not in ("primary", "ready") and row["role"] != "also":
            return RedirectResponse(f"{PATH}/{row['name']}/check", status_code=303)
        return page(request, await run_in_threadpool(detail_html, svc(request), me, row))

    @app.get("/console/domains/{name}/check", response_class=HTMLResponse)
    async def domains_check_page(request: Request, name: str):
        me, row = await known(request, name)
        if not isinstance(me, dict):
            return me
        if row is None or state_of(row) in ("primary", "removing"):
            return to(request, PATH, err="" if row else "gone")
        if row["role"] == "also":  # an older name has no "on its way" page
            return RedirectResponse(f"{PATH}/{row['name']}", status_code=303)
        _msg, err = flash.peek(request, svc(request))
        return page(request, await run_in_threadpool(check_html, svc(request), me, row, err))

    @app.get("/console/domains/{name}/status")
    async def domains_status(request: Request, name: str):
        me = await who(request)
        if me is None or not me["admin"]:
            return JSONResponse({"error": "not_admin"}, status_code=403, headers=NO_STORE)
        row = await run_in_threadpool(find, svc(request).settings, name[:260])
        return JSONResponse({"state": state_of(row) if row else "gone"}, headers=NO_STORE)

    @app.post("/console/domains/{name}/check")
    async def domains_check(request: Request, name: str):
        """Check again: a name that waits for its DNS is asked for once more."""
        me, _form = await admin_form(request)
        if me is None:
            return to(request, PATH, err="expired")
        s = svc(request)
        row = await run_in_threadpool(find, s.settings, name[:260])
        if row is None:
            return to(request, PATH, err="gone")
        if row.get("waiting"):
            try:
                await run_in_threadpool(domains.ask, s.settings, row["name"], "redirect", by(me))
            except domains.Refusal as exc:
                key = str(exc.extra.get("reason") or exc.error)
                return to(request, PATH, err=key if key in MSG else "gone")
        return RedirectResponse(f"{PATH}/{row['name']}/check", status_code=303)

    @app.get("/console/domains/{name}/remove", response_class=HTMLResponse)
    async def domains_remove_page(request: Request, name: str):
        me, row = await known(request, name)
        if not isinstance(me, dict):
            return me
        if row is None:
            return to(request, PATH, err="gone")
        if state_of(row) != "ready" or row["role"] == "also":
            return RedirectResponse(f"{PATH}/{row['name']}", status_code=303)
        return page(request, await run_in_threadpool(detail_html, svc(request), me, row, True))

    @app.post("/console/domains/{name}/remove")
    async def domains_remove(request: Request, name: str):
        me, _form = await admin_form(request)
        if me is None:
            return to(request, PATH, err="expired")
        s = svc(request)
        row = await run_in_threadpool(find, s.settings, name[:260])
        if row is None:
            return to(request, PATH, err="gone")
        if row["role"] == "primary":
            return to(request, PATH, err="primary")
        if row["role"] == "also":
            return to(request, PATH, err="also")
        try:
            if row.get("waiting"):
                await run_in_threadpool(domains.stop_waiting, s.settings, row["name"])
            else:
                await run_in_threadpool(domains.remove, s.settings, row["name"], by(me))
        except domains.Refusal as exc:
            return to(request, PATH, err=exc.error if exc.error in MSG else "gone")
        log.info("domains: %s removed by partner %s", row["name"], me["partner"])
        return to(request, PATH, msg="removed")


__all__ = ["register", "summary", "list_html", "add_html", "check_html", "detail_html"]
