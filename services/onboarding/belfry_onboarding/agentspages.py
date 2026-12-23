"""belfry.<domain>/agents and the invite windows (docs/belfry-agents.md §7–§11; canvas
"Belfry · Welcome and Agents", boards agents/*, agent/*, invite/*).

- ``GET /console/agents``: requests first (a row opens; Approve / Decline only inside, UI-78),
  then the agents: the belfry's own and members' agents that run elsewhere. "Show personas"
  in the header, per steward, off by default.
- ``GET /console/agents/requests/{id}``: one request.
- ``GET /console/agents/run/{pass id}``: one agent's settings; ``…/save``, ``/pause``,
  ``/resume``, ``/remove``.
- ``POST /console/agents/create``: JSON, the Agent window's Create.
- ``POST /console/agents/personas``: the steward's switch.
- ``POST /console/agents/support-channel``: makes #support (open) when there is none.
- ``POST /console/invite-qr``: the QR of a link the steward just got (this belfry's hosts only).

The Agent window, the Member window and the Steward window are one component each, used by
this page and by the Welcome page (``windows``). Fixed words; nothing from the URL is shown.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
from html import escape as E
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import belfryagents as ba
from . import console, flash, personas
from . import consoleui as ui
from .core import Services, m2o_id

log = logging.getLogger(__name__)

PATH = "/agents"
NEW = f"{PATH}/new"
OPENROUTER_KEYS = "https://openrouter.ai/keys"

# the extra icons these boards draw (stroke icons, like console.ICONS)
ICONS = {
    "pencil": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m14 6 4 4"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/>',
    "qr": '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/>'
    '<rect x="3" y="14" width="7" height="7"/><path d="M14 14h3v3h-3zM20 14v.01M14 20h.01M17 '
    '17h3v3"/>',
    "chev": '<path d="m9 6 6 6-6 6"/>',
    "back": '<path d="m15 6-6 6 6 6"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "shield": '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>',
    "bot": console.ICONS["agents"],
    "globe": console.ICONS["website"],
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7M12 17h.01"/>',
    "check": '<path d="m5 12 5 5 9-10"/>',
    "plus": console.ICONS["plus"],
    "close": console.ICONS["close"],
    "ghost": '<path d="M5 21V10a7 7 0 0 1 14 0v11l-3-2-2 2-2-2-2 2-2-2z"/><path d="M9 10h.01M15 '
    '10h.01"/>',
}


def icon(name: str, size: int = 18) -> str:
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
        f'focusable="false">{ICONS[name]}</svg>'
    )


# the windows of the Welcome page (welcomepage.py); the console's pages use consoleui's columns
STYLE = (
    ui.TOKENS
    + ui.TOGGLE_STYLE
    + """<style>
.ag{max-width:880px}
.ag-head{display:flex;align-items:flex-start;gap:16px;justify-content:space-between;flex-wrap:wrap}
.ag-head h1{margin:0 0 4px}.ag-head p{margin:0;color:var(--fg-muted)}
.ag-tools{display:flex;gap:10px;align-items:center}
.ag h2.cap{font-size:.78rem;letter-spacing:.06em;text-transform:uppercase;color:var(--fg-muted);
margin:26px 0 8px;font-family:var(--font-sans)}
.ag-list{border:1px solid var(--border);border-radius:14px;background:var(--surface);overflow:hidden}
.ag-row{display:flex;gap:14px;padding:14px 16px;align-items:flex-start;color:inherit;
text-decoration:none;border-top:1px solid var(--border)}
.ag-row:first-child{border-top:0}
a.ag-row:hover{background:var(--surface-deep)}
.ag-pic{width:42px;height:42px;border-radius:12px;background:var(--surface-deep);display:flex;
align-items:center;justify-content:center;flex:none;font-weight:700;overflow:hidden}
.ag-pic img{width:100%;height:100%;object-fit:cover}
.ag-pic.ghost{border:1.5px dashed var(--fg-muted);background:none}
.ag-main{flex:1;min-width:0}
.ag-main b{font-size:1rem}.ag-main p{margin:2px 0 0}
.ag-meta{font-size:.85rem;color:var(--fg-muted);display:flex;gap:6px 14px;flex-wrap:wrap;margin-top:4px}
.st{font-size:.8rem;font-weight:600;padding:1px 8px;border-radius:99px;margin-left:8px;
background:var(--surface-deep);color:var(--fg-muted)}
.st.run{color:#1b7f3b}.st.bad{color:#c62828}.st.wait{color:var(--accent)}
.persona{font-size:.75rem;font-weight:600;padding:1px 7px;border-radius:99px;margin-left:6px;
border:1px dashed var(--fg-muted);color:var(--fg-muted)}
.ag-chev{color:var(--fg-muted);align-self:center}
.ag-hidden{padding:12px 16px;color:var(--fg-muted);font-size:.92rem;border-bottom:1px solid var(--border)}
.ag-empty{text-align:center;padding:40px 16px}.ag-empty h2{margin:0 0 6px}
.ag-add-mini{display:none}
@media (max-width:700px){.ag-add-wide{display:none}.ag-add-mini{display:inline-flex}}
.icon-plain{border:0;background:none;color:var(--fg);cursor:pointer;padding:8px;border-radius:99px}
/* windows */
.win{border:1px solid var(--border);border-radius:18px;padding:0;width:min(560px,calc(100vw - 24px));
background:var(--surface);color:var(--fg)}
.win::backdrop{background:rgba(0,0,0,.4)}
.win .wh{display:flex;align-items:flex-start;gap:10px;padding:18px 20px 4px}
.win .wh h2{margin:0;font-size:1.25rem;flex:1}.win .wh p{margin:4px 0 0;color:var(--fg-muted)}
.win .wb{padding:10px 20px 20px}
.win [hidden]{display:none!important}
.win .foot{display:flex;gap:8px;justify-content:flex-end;margin-top:16px;flex-wrap:wrap}
.win .err{min-height:22px;margin:10px 0 0;color:#c62828;font-weight:600;font-size:.92rem}
.win .muted{color:var(--fg-muted)}
.win .card{display:flex;gap:12px;align-items:center;border:1px solid var(--border);border-radius:14px;
padding:14px;margin:0 0 10px;background:var(--surface);width:100%;text-align:left;color:var(--fg);
cursor:pointer;font:inherit}
.win .card:hover,.win .card.on{border-color:var(--fg)}
.win .card .bi{width:40px;height:40px;border-radius:12px;background:var(--surface-deep);display:flex;
align-items:center;justify-content:center;flex:none}
.win .card b{display:block}.win .card span.s{display:block;font-size:.88rem;color:var(--fg-muted)}
.win .card .tag{margin-left:auto;font-size:.8rem;color:var(--fg-muted);white-space:nowrap}
.win .linkline{display:flex;gap:8px;align-items:center;border:1px solid var(--border);border-radius:12px;
padding:6px 6px 6px 12px;background:var(--surface-deep)}
.win .linkline input{flex:1;min-width:0;border:0;background:none;font:inherit;color:var(--fg);padding:0}
.win .qr{display:flex;justify-content:center;padding:14px}.win .qr svg{width:200px;height:200px}
.win .swline{display:flex;gap:12px;align-items:flex-start;justify-content:space-between;margin:0 0 14px}
.win .swline b{display:block}.win .swline span{font-size:.88rem;color:var(--fg-muted)}
.win label.f{display:block;font-weight:600;margin:14px 0 6px}
.win label.f small{font-weight:400;color:var(--fg-muted);margin-left:6px}
.win input:not([type=checkbox]):not([type=radio]):not([type=file]),.win select,.win textarea{
width:100%;box-sizing:border-box;border:1px solid var(--border);border-radius:10px;padding:9px 12px;
font:inherit;font-size:16px;background:var(--surface);color:var(--fg)}
.win .linkline input{border:0!important;padding:0!important;background:none!important}
.win textarea{min-height:90px}
.ag-form input:not([type=checkbox]):not([type=radio]),.ag-form select,.ag-form textarea{width:100%;
box-sizing:border-box;border:1px solid var(--border);border-radius:10px;padding:9px 12px;font:inherit;
font-size:16px;background:var(--surface);color:var(--fg)}
.icon-plain:focus:not(:focus-visible){outline:0}
.win .chips{display:flex;gap:6px;flex-wrap:wrap}
.win .chip{display:inline-flex;gap:6px;align-items:center;border:1px solid var(--border);border-radius:99px;
padding:4px 10px;font-size:.9rem;cursor:pointer}
.win .chip input{margin:0}
.win .note{font-size:.88rem;color:var(--fg-muted);margin:8px 0 0}
.win .created{text-align:center;padding:10px 0}
.win .created .ag-pic{width:64px;height:64px;margin:0 auto 10px;border-radius:18px}
.btn.ghost{background:var(--surface);color:var(--fg);border:1px solid var(--border)}
@media (max-width:700px){.win{width:100vw;max-width:100vw;margin:auto 0 0;border-radius:18px 18px 0 0}}
.ag-form label{display:block;font-weight:600;margin:16px 0 6px}
.ag-form label.chip{display:inline-flex;font-weight:400;margin:0}
.ag-form .chips{display:flex;gap:6px;flex-wrap:wrap}
.ag-form .chip{gap:6px;align-items:center;border:1px solid var(--border);border-radius:99px;padding:4px 10px}
.ag-form label.radio{display:flex;gap:8px;align-items:center;font-weight:400;margin:6px 0}
.ag-form label small{font-weight:400;color:var(--fg-muted);margin-left:6px}
.ag-form textarea{min-height:110px}
.ag-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px;align-items:center}
.ag-actions form{margin:0}
.ag-danger{color:#c62828}
</style>"""
)


def _json_script(element_id: str, data: Any) -> str:
    """DATA as JSON inside a script element, with nothing that could close it."""
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return f'<script type="application/json" id="{element_id}">{text}</script>'


# ── the windows ──────────────────────────────────────────────────────────────────────────────
def agent_data(svc: Services, who: dict[str, Any]) -> dict[str, Any]:
    chans = ba.channels(svc)
    first = ba.first_name(who.get("name") or "")
    return {
        "csrf": who.get("csrf") or "",
        "community": (svc.settings.community_name or "").strip(),
        "first": first,
        "types": {
            k: {
                "label": t["label"],
                "about": t["about"],
                "listens": t["listens"],
                **ba.defaults(svc, k, who.get("name") or ""),
            }
            for k, t in ba.TYPES.items()
        },
        "channels": [{"id": cid, "name": name} for cid, name in chans],
        "models": [{"id": m, "name": ba.model_name(m)} for m in ba.models(svc.settings)],
        "suggested": svc.settings.agents_model,
        "saved": bool(ba.own(svc) and ba.saved_key(svc, int(who["partner"]))),
        "own": ba.own(svc),
    }


def agent_window(svc: Services, who: dict[str, Any]) -> str:
    """The Agent window (agent/choice … agent/created): one component, Welcome and Agents."""
    prompt = console.agent_prompt(svc.settings)
    pick = "".join(
        f'<button type="button" class="card" data-type="{k}"><span class="bi">'
        f"{icon('ghost' if k == 'persona' else 'bot')}</span><span><b>{E(t['label'])}</b>"
        f'<span class="s">{E(t["about"])}</span></span><span class="tag">'
        + E(
            {"*": "Everywhere you are", "website": "#website", "support": "#support"}.get(
                t["listens"], "Stewards who opt in" if k == "persona" else ""
            )
        )
        + "</span></button>"
        for k, t in ba.TYPES.items()
    )
    return f"""<dialog class="win" id="agent-win" aria-labelledby="aw-title">
<div class="wh"><h2 id="aw-title">Invite an agent</h2>
<button type="button" class="icon-plain" data-close aria-label="Close">{icon("close")}</button></div>
<div class="wb">
<section data-step="choice"><p class="muted">An agent answers in your channels like a member, and
says it is an agent.</p>
<button type="button" class="card" data-go="prompt"><span class="bi">{icon("copy")}</span><span>
<b>Copy a prompt</b><span class="s">For an agent you already run elsewhere. It asks to join; you let
it in as your own personal agent.</span></span></button>
<button type="button" class="card" data-go="pick"><span class="bi">{icon("plus")}</span><span>
<b>Create a new agent</b><span class="s">The belfry runs it for you, with your OpenRouter key.
Start from a suggestion or your own.</span></span></button></section>
<section data-step="prompt" hidden><p class="muted">Give this to your agent. It asks to join; you
let it in as your own personal agent.</p>
<div class="linkline"><input type="text" readonly value="{E(prompt)}" aria-label="The prompt">
<button type="button" class="btn ghost" data-copy>Copy</button></div>
<p class="note">Its request shows under Agents › Asking to join.</p>
<div class="foot"><button type="button" class="btn" data-close>Done</button></div></section>
<section data-step="pick" hidden><p class="muted">Step 1 of 2 · What it does</p>{pick}
<div class="foot"><button type="button" class="btn ghost" data-go="choice">Back</button>
<button type="button" class="btn" data-next disabled>Next</button></div></section>
<section data-step="settings" hidden><p class="muted">Step 2 of 2 · Settings</p>
<form id="aw-form" novalidate>
<label class="f" for="aw-name">Name</label><input id="aw-name" name="name" maxlength="{ba.NAME_MAX}">
<label class="f" for="aw-desc">Description</label>
<input id="aw-desc" name="description" maxlength="{ba.DESCRIPTION_MAX}"
placeholder="What it does, in one line">
<label class="f" for="aw-prompt">Initial prompt <small>its first instructions; you can change them
later</small></label>
<textarea id="aw-prompt" name="prompt" maxlength="{ba.PROMPT_MAX}"
placeholder="Tell it who it is and what to do…"></textarea>
<label class="f">Listens to</label><div class="chips" id="aw-chans"></div>
<div id="aw-all" hidden><p>All channels you are in</p>
<div class="swline"><span><b>Read my private messages and private groups</b>
<span>Not yet: off for every agent for now.</span></span>
<button type="button" class="sw" role="switch" aria-checked="false" disabled
aria-label="Read my private messages and private groups"><span class="tr"></span></button></div></div>
<p class="note" id="aw-persona" hidden>A persona is a ghost: members never see it or its messages.
Stewards see it only after turning on "Show personas" in their settings.</p>
<div id="aw-nosupport" hidden><p class="note">There is no #support channel yet.</p>
<button type="button" class="btn ghost" id="aw-mksupport">Create #support</button></div>
<label class="f" for="aw-model">Model</label><select id="aw-model" name="model"></select>
<label class="f" for="aw-key">OpenRouter API key</label>
<div id="aw-saved" hidden><p>Your saved key <button type="button" class="icon-plain"
id="aw-other">Use a different key</button></p>
<p class="note">The key you saved with your first agent. A different key here is for this agent
only.</p></div>
<div id="aw-new"><p class="note"><a href="{OPENROUTER_KEYS}" target="_blank" rel="noopener">Get a
key</a></p><input id="aw-key" name="key" type="password" autocomplete="off" spellcheck="false">
<div class="swline" id="aw-keep-line"><span><b>Save it for my next agents</b>
<span>Each new agent can use it, or its own key.</span></span>
<button type="button" class="sw" role="switch" aria-checked="true" id="aw-keep"
aria-label="Save it for my next agents"><span class="tr"></span></button></div></div>
<p class="note">The key is yours: OpenRouter bills you for what the agent uses. It is kept on the
belfry and never shown again.</p>
<p class="err" role="alert" id="aw-err"></p>
<div class="foot"><button type="button" class="btn ghost" data-go="pick">Back</button>
<button type="submit" class="btn" id="aw-create">Create the agent</button></div></form></section>
<section data-step="created" hidden><div class="created"><div class="ag-pic">{icon("bot", 28)}</div>
<h3 id="aw-made"></h3><p class="muted" id="aw-where"></p></div>
<div class="foot"><a class="btn ghost" id="aw-open" href="/agents">Open its profile</a>
<a class="btn" href="/agents">Go to Agents</a></div></section>
</div></dialog>{_json_script("agent-data", agent_data(svc, who))}"""


def link_window(kind: str, csrf: str, apply_url: str = "", apply_qr: str = "") -> str:
    """The Steward window (``admin``) or the Member window (``member``)."""
    member = kind == "member"
    title = "Invite a member" if member else "Invite a steward"
    about = (
        "A member joins the community: channels, events, to-dos and the members' list."
        if member
        else "A steward runs the belfry with you: members, agents, the website and these settings."
    )
    skip = (
        f"""<div class="swline"><span><b>Skip the application</b>
<span data-off>Off: they ask to join and a steward answers.</span>
<span data-on hidden>On: the link lets one person in at once, without a steward.</span></span>
<button type="button" class="sw" role="switch" aria-checked="false" data-skip
aria-label="Skip the application"><span class="tr"></span></button></div>
<div data-apply><div class="linkline"><input type="text" readonly value="{E(apply_url)}"
aria-label="The address"><button type="button" class="icon-plain" data-copy aria-label="Copy">
{icon("copy")}</button><button type="button" class="icon-plain" data-qr aria-label="QR code">
{icon("qr")}</button></div><div class="qr" data-qrbox hidden>{apply_qr}</div>
<p class="note">Or let them scan it from your screen.</p>
<p class="note">The same address for everyone. Requests arrive in Members.</p></div>"""
        if member
        else ""
    )
    return f"""<dialog class="win" id="{kind}-win" aria-labelledby="{kind}-title">
<div class="wh"><div><h2 id="{kind}-title">{title}</h2><p>{about}</p></div>
<button type="button" class="icon-plain" data-close aria-label="Close">{icon("close")}</button></div>
<div class="wb">{skip}<form class="getlink" method="post" action="/members/link"
{"hidden " if member else ""}data-link><input type="hidden" name="csrf" value="{E(csrf)}">
<input type="hidden" name="as" value="{kind}">
<p class="note" data-before>The link is for one person. It can be opened for a week.</p>
<div data-out hidden><div class="linkline"><input type="text" readonly aria-label="The link">
<button type="button" class="btn ghost" data-copy>Copy</button><button type="button"
class="icon-plain" data-qr aria-label="QR code">{icon("qr")}</button></div>
<div class="qr" data-qrbox hidden></div><p class="note">Or let them scan it from your screen.</p>
<p class="note">For one person. It can be opened for a week.</p></div>
<p class="err" role="alert"></p>
<div class="foot"><button type="submit" class="btn" data-get>Get a link</button>
<button type="button" class="btn ghost" data-close>Done</button></div></form>
<div class="foot" data-done><button type="button" class="btn" data-close>Done</button></div>
</div></dialog>"""


SCRIPT = """<script>
(function(){
function q(s,r){return (r||document).querySelector(s);}
function qa(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));}
function copyBtn(b,get){b.addEventListener('click',function(){var t=get();
navigator.clipboard.writeText(t).then(function(){var old=b.innerHTML;if(b.classList.contains('btn')){
b.textContent='Copied';setTimeout(function(){b.innerHTML=old;},1500);}});});}
function sw(b,on){b.setAttribute('aria-checked',on?'true':'false');}
function swOn(b){return b.getAttribute('aria-checked')==='true';}
function wire(d){qa('[data-close]',d).forEach(function(b){b.addEventListener('click',function(){d.close();});});
d.addEventListener('click',function(e){if(e.target===d)d.close();});}
qa('[data-open]').forEach(function(b){b.addEventListener('click',function(){
var d=document.getElementById(b.getAttribute('data-open'));if(d){d.dispatchEvent(new Event('reset'));d.showModal();}});});
/* member and steward windows */
qa('dialog.win[id$="-win"]').forEach(function(d){if(d.id==='agent-win')return;wire(d);
var skip=q('[data-skip]',d),apply=q('[data-apply]',d),f=q('form[data-link]',d),done=q('[data-done]',d);
if(apply){copyBtn(q('[data-copy]',apply),function(){return q('input',apply).value;});
q('[data-qr]',apply).addEventListener('click',function(){var b=q('[data-qrbox]',apply);b.hidden=!b.hidden;});}
if(skip){skip.addEventListener('click',function(){var on=!swOn(skip);sw(skip,on);apply.hidden=on;f.hidden=!on;
done.hidden=on;q('[data-off]',d).hidden=on;q('[data-on]',d).hidden=!on;});}
if(!skip&&done)done.hidden=true;
var out=q('[data-out]',f),inp=q('input',out),err=q('.err',f),get=q('[data-get]',f),box=q('[data-qrbox]',f);
copyBtn(q('[data-copy]',out),function(){return inp.value;});
q('[data-qr]',out).addEventListener('click',function(){if(!box.hidden){box.hidden=true;return;}
fetch('/invite-qr',{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json'},
body:JSON.stringify({csrf:f.csrf.value,url:inp.value})}).then(function(r){return r.json();})
.then(function(j){if(j.svg){box.innerHTML=j.svg;box.hidden=false;}});});
f.addEventListener('submit',function(e){e.preventDefault();if(get.disabled)return;get.disabled=true;
var t=get.textContent;get.textContent='Getting a link\\u2026';err.textContent='';
fetch(f.action,{method:'POST',body:new FormData(f),headers:{'Accept':'application/json'}})
.then(function(r){return r.json().catch(function(){return {};});})
.then(function(j){if(j.url){inp.value=j.url;out.hidden=false;box.hidden=true;box.innerHTML='';
q('[data-before]',f).hidden=true;t='Get another link';}
else{err.textContent=j.message||'The link could not be made. Try again.';}})
.catch(function(){err.textContent='No connection. Try again.';})
.finally(function(){get.disabled=false;get.textContent=t;});});});
/* the agent window */
var d=document.getElementById('agent-win');if(!d)return;wire(d);
var data=JSON.parse(q('#agent-data').textContent),type='',form=q('#aw-form',d),err=q('#aw-err',d),
useOther=!data.saved;
function step(n){qa('section[data-step]',d).forEach(function(s){s.hidden=s.getAttribute('data-step')!==n;});
var h={choice:'Invite an agent',prompt:'Copy a prompt',pick:'Create a new agent',created:'Created'}[n];
q('#aw-title',d).textContent=n==='settings'?'Create a new agent \\u00b7 '+data.types[type].label:h;}
d.addEventListener('reset',function(){step('choice');});
qa('[data-go]',d).forEach(function(b){b.addEventListener('click',function(){step(b.getAttribute('data-go'));});});
copyBtn(q('[data-step=prompt] [data-copy]',d),function(){return q('[data-step=prompt] input',d).value;});
var next=q('[data-next]',d);
qa('[data-step=pick] .card',d).forEach(function(c){c.addEventListener('click',function(){
qa('[data-step=pick] .card',d).forEach(function(x){x.classList.remove('on');});c.classList.add('on');
type=c.getAttribute('data-type');next.disabled=false;});});
var models=q('#aw-model',d);data.models.forEach(function(m){var o=document.createElement('option');o.value=m.id;
o.textContent=m.name+(m.id===data.suggested?' \\u00b7 suggested':'');models.appendChild(o);});
function hasSupport(){return data.channels.some(function(c){return c.id==='support';});}
function fill(){var t=data.types[type];form.name.value=t.name;form.description.value=t.description;
form.prompt.value=t.prompt;models.value=data.suggested;err.textContent='';
var chips=q('#aw-chans',d);chips.innerHTML='';var all=t.listens==='*';
q('#aw-all',d).hidden=!all;chips.hidden=all;q('#aw-persona',d).hidden=type!=='persona';
q('#aw-nosupport',d).hidden=!(type==='support'&&!hasSupport());
data.channels.forEach(function(c){var l=document.createElement('label');l.className='chip';
var i=document.createElement('input');i.type='checkbox';i.value=c.id;i.checked=c.id===t.listens;
l.appendChild(i);l.appendChild(document.createTextNode('#'+c.name));chips.appendChild(l);});
q('#aw-saved',d).hidden=!data.saved||useOther;q('#aw-new',d).hidden=data.saved&&!useOther;
q('#aw-keep-line',d).hidden=data.saved;form.key.value='';}
next.addEventListener('click',function(){useOther=!data.saved;fill();step('settings');});
q('#aw-other',d).addEventListener('click',function(){useOther=true;fill();});
var keep=q('#aw-keep',d);keep.addEventListener('click',function(){sw(keep,!swOn(keep));});
q('#aw-mksupport',d).addEventListener('click',function(){var b=this;b.disabled=true;
fetch('/agents/support-channel',{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json'},
body:JSON.stringify({csrf:data.csrf})}).then(function(r){return r.json();}).then(function(j){
if(j.ok){data.channels.push({id:'support',name:'support'});fill();}else{err.textContent=j.message||'That did not work. Try again.';}})
.catch(function(){err.textContent='No connection. Try again.';}).finally(function(){b.disabled=false;});});
var create=q('#aw-create',d);
form.addEventListener('submit',function(e){e.preventDefault();if(create.disabled)return;
var t=data.types[type],chans=t.listens==='*'?['*']:qa('#aw-chans input:checked',d).map(function(i){return i.value;});
var body={csrf:data.csrf,type:type,name:form.name.value,description:form.description.value,
prompt:form.prompt.value,channels:chans,model:models.value,
key_choice:(data.saved&&!useOther)?'saved':'own',key:form.key.value,save_key:!data.saved&&swOn(keep)};
create.disabled=true;create.textContent='Creating\\u2026';err.textContent='';
qa('input,textarea,select,button',form).forEach(function(x){x.dataset.was=x.disabled?'1':'';x.disabled=true;});
fetch('/agents/create',{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json'},
body:JSON.stringify(body)}).then(function(r){return r.json().catch(function(){return {};});})
.then(function(j){if(j.ok){q('#aw-made',d).textContent=j.name;q('#aw-where',d).textContent=j.listens;
q('#aw-open',d).href=j.settings_url;if(body.key_choice==='own'&&body.save_key)data.saved=true;step('created');}
else{err.textContent=j.message||'That did not work. Try again.';}})
.catch(function(){err.textContent='No connection. Try again.';})
.finally(function(){qa('input,textarea,select,button',form).forEach(function(x){x.disabled=x.dataset.was==='1';});
create.disabled=false;create.textContent='Create the agent';});});
})();
</script>"""


def windows(svc: Services, who: dict[str, Any], which: tuple[str, ...]) -> str:
    """The windows WHICH (``agent``, ``admin``, ``member``) and their script."""
    parts = []
    if "agent" in which:
        parts.append(agent_window(svc, who))
    if "admin" in which:
        parts.append(link_window("admin", who.get("csrf") or ""))
    if "member" in which:
        url = apply_url(svc)
        parts.append(link_window("member", who.get("csrf") or "", url, console.join_qr(url)))
    return STYLE + "".join(parts) + SCRIPT


def apply_url(svc: Services) -> str:
    site = (svc.settings.site_url or "").rstrip("/")
    if not site and svc.settings.nip05_domain:
        site = f"https://{svc.settings.nip05_domain}"
    return f"{site}/apply" if site else ""


def own_link(svc: Services, url: str) -> bool:
    """A link on one of this belfry's own hosts (the QR is drawn only for those)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    site = (svc.settings.site_url or "").strip()
    domain = (urlsplit(site).hostname or "") if site else (svc.settings.nip05_domain or "")
    domain = domain.lower()
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and bool(domain)
        and (host == domain or host.endswith("." + domain))
        and len(url) <= 600
    )


# ── the Agents page ──────────────────────────────────────────────────────────────────────────
def _when(stamp: str) -> str:
    day = (stamp or "")[:10]
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if day == today:
        return "today"
    yesterday = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
    if day == yesterday:
        return "yesterday"
    try:
        return time.strftime("%-d %B", time.strptime(day, "%Y-%m-%d"))
    except ValueError:
        return "earlier"


def _initial(name: str) -> str:
    return E((name.strip()[:1] or "A").upper())


def _admin_name(svc: Services, email: str) -> tuple[str, str]:
    """(name, member since month) of the admin a request asked for."""
    from . import agentrequests

    for a in agentrequests.admins(svc):
        if a["email"] == email:
            since = ""
            rows = svc.odoo.search_read(
                "belfry.pass",
                [["partner_id", "=", int(a.get("partner") or a.get("partner_id") or 0)]],
                ["date_start"],
            )
            starts = sorted(str(r.get("date_start") or "") for r in rows if r.get("date_start"))
            if starts:
                try:
                    since = time.strftime("%B", time.strptime(starts[0][:10], "%Y-%m-%d"))
                except ValueError:
                    since = ""
            return str(a.get("name") or ""), since
    return "", ""


def _listens_text(svc: Services, agent: dict[str, Any], names: dict[str, str]) -> str:
    if agent.get("persona"):
        return "Stewards who opt in"
    chans = agent.get("channels") or []
    if ba.EVERYWHERE in chans:
        return f"All {ba.first_name(ba.owner_partner_name(svc, agent))}'s channels"
    return " ".join("#" + names.get(c, c) for c in chans)


def _whose(svc: Services, agent: dict[str, Any]) -> str:
    if agent.get("persona"):
        return "The stewards' agent"
    if agent.get("type") in ba.BELFRYS:
        return "The belfry's agent"
    return f"{ba.owner_partner_name(svc, agent) or 'A steward'}'s agent"


def _state(agent: dict[str, Any]) -> str:
    """The status of an agent the belfry runs, as the list's chip."""
    if agent.get("state") == "running":
        if agent.get("persona"):
            return ui.chip("Persona", "dash")
        return ui.chip("Running", "ok")
    if agent.get("why"):
        return ui.chip(ba.WHY.get(agent["why"], "Paused"), "bad")
    return ui.chip("Paused")


# the tile of each kind of agent (boards console_new-agents*): its icon and colour
TYPE_TILE = {
    "webmaster": ("globe", "tone-0"),
    "support": ("help", "tone-1"),
    "personal": ("person", "tone-3"),
    "persona": ("ghost", "ghost"),
    "custom": ("bot", "tone-4"),
}


def _tile(kind: str, picture: str = "") -> str:
    ic, cls = TYPE_TILE.get(kind, ("bot", "tone-2"))
    inner = f'<img src="{E(picture)}" alt="">' if picture else icon(ic, 18)
    return f'<span class="ltile {cls}" aria-hidden="true">{inner}</span>'


def elsewhere(svc: Services) -> list[dict[str, Any]]:
    """Members' own agents (they run elsewhere): name, owner's name, since, channels."""
    rows = svc.odoo.search_read(
        "belfry.pass",
        [["tier", "=", "agent"], ["state", "=", "active"]],
        ["partner_id", "keycast_pubkey", "agent_owner", "belfry_run", "date_start"],
    )
    out = []
    for r in rows:
        if r.get("belfry_run") or not r.get("keycast_pubkey"):
            continue
        who = svc.odoo.read_one("res.partner", int(m2o_id(r.get("partner_id")) or 0), ["name"])
        owner = svc.odoo.read_one("res.partner", int(r.get("agent_owner") or 0), ["name"])
        out.append(
            {
                "pubkey": r["keycast_pubkey"],
                "name": (who or {}).get("name") or "An agent",
                "owner": (owner or {}).get("name") or "",
            }
        )
    return out


def _elsewhere_channels(svc: Services, keys: list[str]) -> dict[str, list[str]]:
    from . import followers

    out: dict[str, list[str]] = {}
    got = followers._relay(svc)
    if got is None or not keys:
        return out
    relay, sign = got
    try:
        lists = relay.query([{"kinds": [39002], "#p": keys, "limit": 500}], sign)
    except Exception:  # noqa: BLE001 — no channels shown then
        return out
    for e in lists:
        d = next((t[1] for t in e.get("tags", []) if t[:1] == ["d"] and len(t) > 1), "")
        if not d or d.startswith(("ev-", "pod-", "prop-", "ws-")) or d == "joining":
            continue
        for t in e.get("tags", []):
            if t[:1] == ["p"] and len(t) > 1 and t[1] in keys:
                out.setdefault(t[1], []).append(d)
    return out


def list_html(svc: Services, who: dict[str, Any], current: str = "") -> str:
    """The list column: Add an agent, Show personas, the requests, then the agents."""
    show = personas.steward_shows(svc, int(who["partner"]))
    names = dict(ba.channels(svc))
    waiting = svc.odoo.agent_requests("pending")
    run = [a for a in ba.all_agents(svc) if a.get("state")]
    run = [a for a in run if ba.active(svc, a)]
    hidden = 0 if show else sum(1 for a in run if a.get("persona"))
    if not show:
        run = [a for a in run if not a.get("persona")]
    away = elsewhere(svc)
    csrf = E(who.get("csrf") or "")
    toggle = (
        f'<form method="post" action="/agents/personas" class="swrow"><input type="hidden" '
        f'name="csrf" value="{csrf}"><input type="hidden" name="show" value="{"" if show else "1"}">'
        '<span><b>Show personas</b></span><button class="sw" type="submit" role="switch" '
        f'aria-checked="{"true" if show else "false"}" aria-label="Show personas">'
        '<span class="tr"></span></button></form>'
    )
    head = ui.list_head(
        "Agents", "Helpers that answer in your channels.", ui.add_button(NEW, "Add an agent")
    )
    if not waiting and not run and not away and not hidden:
        return f"""{head}{toggle}<div class="ag-empty"><h2>No agents yet</h2>
<p>Create one the belfry runs for you, or invite one you already run.</p>
<p><a class="btn" href="{NEW}">Add an agent</a></p></div>"""
    reqs = ""
    if waiting:
        rows = []
        for r in waiting:
            owner, _since = _admin_name(svc, r.get("route") or "")
            asks = f"Asks to join as {owner}'s agent" if owner else "Asks to join as your agent"
            href = f"{PATH}/requests/{int(r['id'])}"
            rows.append(
                ui.lrow(
                    href,
                    _tile("request"),
                    r.get("name") or "An agent",
                    asks,
                    ui.chip("Waiting", "wait"),
                    current == href,
                )
            )
        reqs = f'<p class="lcap">Asking to join · {len(waiting)}</p><div class="lrows">{"".join(rows)}</div>'
    rows = []
    for a in run:
        href = f"{PATH}/run/{int(a['pass_id'])}"
        sub = a.get("description") or _listens_text(svc, a, names)
        rows.append(
            ui.lrow(
                href,
                _tile(
                    "persona" if a.get("persona") else a.get("type") or "", a.get("picture") or ""
                ),
                a["name"],
                sub,
                _state(a),
                current == href,
            )
        )
    away_chans = _elsewhere_channels(svc, [a["pubkey"] for a in away])
    for a in away:
        chans = " ".join(
            "#" + names.get(c, c) for c in sorted(set(away_chans.get(a["pubkey"], [])))
        )
        owner = f"{a['owner']}'s agent" if a["owner"] else "A member's agent"
        sub = f"{owner} · runs elsewhere" + (f" · {chans}" if chans else "")
        rows.append(ui.lrow("", _tile("away"), a["name"], sub, ui.chip("Running", "ok")))
    community = (svc.settings.community_name or "").strip() or "this belfry"
    hidden_line = ""
    if hidden:
        hidden_line = (
            '<p class="help ag-hidden">1 persona hidden. Turn on Show personas to see it.</p>'
            if hidden == 1
            else f'<p class="help ag-hidden">{hidden} personas hidden. Turn on Show personas to '
            "see them.</p>"
        )
    on = (
        f'<p class="lcap">On {E(community)} · {len(run) + len(away)}</p>{hidden_line}'
        f'<div class="lrows">{"".join(rows)}</div>'
    )
    return f'{head}{toggle}<div class="lscroll">{reqs}{on}</div>'


def page_html(svc: Services, who: dict[str, Any], msg: str = "", err: str = "") -> str:
    """The Agents page with no column open."""
    return ui.cols(ui.notes(msg, err) + list_html(svc, who))


# ── the columns ──────────────────────────────────────────────────────────────────────────────
TYPE_TAG = {"*": "Everywhere you are", "website": "#website", "support": "#support"}


def new_column(picked: str = "") -> str:
    """Step 1 of 2: what it does (board console_new-agents-create-1). A plain GET form: Next
    opens step 2 for the kind picked."""
    cards = ""
    for k, t in ba.TYPES.items():
        tag = TYPE_TAG.get(t["listens"], "Stewards who opt in" if k == "persona" else "")
        tag_html = f'<span class="tag">{E(tag)}</span>' if tag else ""
        cards += (
            f'<label class="opt-card"><input type="radio" name="type" value="{k}"'
            f'{" checked" if k == picked else ""} required><span class="dot"></span>{_tile(k)}'
            f"<span><b>{E(t['label'])}</b><small>{E(t['about'])}</small>{tag_html}</span></label>"
        )
    body = f"""<form id="ag-pick" method="get" action="{NEW}"><div class="choice">{cards}</div></form>
<p class="help ag-elsewhere">An agent you already run elsewhere? <a href="{NEW}?type=prompt">Copy a
prompt for it</a>: it asks to join and you let it in.</p>"""
    foot = '<span class="end"><button class="btn" type="submit" form="ag-pick">Next</button></span>'
    return ui.column(
        "Create a new agent", "Step 1 of 2 · What it does", body, close=PATH, foot=foot
    )


def prompt_column(svc: Services) -> str:
    """For an agent run elsewhere: the prompt to give it."""
    prompt = console.agent_prompt(svc.settings)
    body = f"""<p class="intro">Give this to your agent. It asks to join; you let it in as your own
personal agent.</p>{ui.label("The prompt", "ag-prompt-copy")}
<textarea id="ag-prompt-copy" readonly rows="4">{E(prompt)}</textarea>
<p class="help">Its request shows here, under Asking to join.</p>"""
    foot = (
        '<span class="end"><button class="btn" type="button" data-copy-from="ag-prompt-copy">'
        "Copy</button></span>"
    )
    return ui.column(
        "Copy a prompt", "For an agent you run elsewhere", body, close=PATH, back=NEW, foot=foot
    )


def _field_err(field: str, err_field: str, message: str) -> tuple[str, str]:
    """(attributes, error line) for a field: red when the answer named it."""
    if field != err_field or not message:
        return "", ""
    return ' aria-invalid="true"', ui.error(message)


def settings_form_column(
    svc: Services,
    who: dict[str, Any],
    kind: str,
    values: dict[str, Any] | None = None,
    err_field: str = "",
    err: str = "",
) -> str:
    """Step 2 of 2: the settings (boards console_new-agents-create-2, -creating). Posts to
    ``/agents/new``; an answer that refuses comes back here with what was typed and the field
    in red."""
    t = ba.TYPES[kind]
    data = {**ba.defaults(svc, kind, who.get("name") or ""), **(values or {})}
    chans = ba.channels(svc)
    saved = bool(ba.saved_key(svc, int(who["partner"])))
    all_ = t["listens"] == ba.EVERYWHERE
    picked = data.get("channels")
    if not isinstance(picked, list):
        picked = [t["listens"]]
    message = err if err_field else ""
    general = err if not err_field else ""
    a_name, e_name = _field_err("name", err_field, message)
    a_desc, e_desc = _field_err("description", err_field, message)
    a_prompt, e_prompt = _field_err("prompt", err_field, message)
    _a, e_chans = _field_err("channels", err_field, message)
    a_key, e_key = _field_err("key", err_field, message)
    _a, e_model = _field_err("model", err_field, message)
    if all_:
        listens = (
            '<p class="help">All channels you are in.</p>'
            '<input type="hidden" name="channels" value="*">'
        )
    else:
        boxes = "".join(
            f'<label><input type="checkbox" name="channels" value="{E(cid)}"'
            f"{' checked' if cid in picked else ''}>#{E(name)}</label>"
            for cid, name in chans
        )
        listens = f'<div class="chipbox" role="group" aria-label="Listens to">{boxes}</div>'
    persona_note = (
        ui.help_("Members never see a persona. Stewards see it with Show personas on.")
        if kind == "persona"
        else ""
    )
    support = ""
    if kind == "support" and "support" not in dict(chans):
        support = """<p class="help">There is no #support channel yet.</p>
<p><button class="btn ghost small" type="submit" form="ag-support">Create #support</button></p>"""
    opts = "".join(
        f'<option value="{E(m)}"{" selected" if m == (data.get("model") or svc.settings.agents_model) else ""}>'
        f"{E(ba.model_name(m))}{' · suggested' if m == svc.settings.agents_model else ''}</option>"
        for m in ba.models(svc.settings)
    )
    choice = data.get("key_choice") or ("saved" if saved else "own")
    if saved:
        key_part = f"""{ui.label("OpenRouter API key", "ag-keychoice", right='<button type="button" class="lnk" data-other-key>Use a different key</button>')}
<select id="ag-keychoice" name="key_choice"><option value="saved"{" selected" if choice == "saved" else ""}>Your saved key</option>
<option value="own"{" selected" if choice == "own" else ""}>A different key, for this agent only</option></select>
<p class="help">The key you saved with your first agent.</p>
<div class="ag-own">{ui.label("The other key", "ag-key")}
<input id="ag-key" name="key" type="password" autocomplete="off" spellcheck="false" placeholder="Paste the key"{a_key}>{e_key}</div>"""
    else:
        key_part = f"""{ui.label("OpenRouter API key", "ag-key", right=f'<a href="{OPENROUTER_KEYS}" target="_blank" rel="noopener">Get a key</a>')}
<input type="hidden" name="key_choice" value="own">
<input id="ag-key" name="key" type="password" autocomplete="off" spellcheck="false" placeholder="Paste the key"{a_key}>{e_key}
<p class="help">The key is yours: OpenRouter bills you for what the agent uses. It is kept on the
belfry and never shown again.</p>
{ui.swrow("Save it for my next agents", "Each new agent can use it, or its own key.", ui.toggle("save_key", data.get("save_key", True) is not False, "Save it for my next agents"))}"""
    private = (
        ui.cap("Access")
        + ui.swrow(
            "Private messages",
            "Not yet: off for every agent for now.",
            ui.toggle("private", False, "Read my private messages and private groups", True),
        )
        if all_
        else ""
    )
    csrf = E(who.get("csrf") or "")
    body = f"""{ui.notes("", general)}<form id="ag-create" method="post" action="{NEW}" class="cform">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="type" value="{kind}">
<p class="needed">All fields are needed unless marked optional.</p>
{ui.cap("About it")}
{ui.label("Name", "ag-name")}<input id="ag-name" name="name" maxlength="{ba.NAME_MAX}" value="{E(str(data.get("name") or ""))}"{a_name}>{e_name}
{ui.label("Description", "ag-desc", optional=True)}<input id="ag-desc" name="description" maxlength="{ba.DESCRIPTION_MAX}" value="{E(str(data.get("description") or ""))}" placeholder="What it does, in one line"{a_desc}>{e_desc}
{ui.cap("What it does")}
{ui.label("Initial prompt", "ag-prompt")}<textarea id="ag-prompt" name="prompt" maxlength="{ba.PROMPT_MAX}" rows="4" placeholder="Tell it who it is and what to do…"{a_prompt}>{E(str(data.get("prompt") or ""))}</textarea>
{e_prompt or ui.help_("Its first instructions. You can change them later.")}
{ui.label("Listens to")}{listens}{e_chans}{persona_note}{support}
{ui.cap("Model and key")}
{ui.label("Model", "ag-model")}<select id="ag-model" name="model">{opts}</select>{e_model}
{key_part}{private}</form>
<form id="ag-support" method="post" action="/agents/support-channel/form" hidden><input type="hidden" name="csrf" value="{csrf}"></form>"""
    foot = (
        f'<a class="btn ghost" href="{NEW}?picked={kind}">Back</a><span class="end">'
        '<button class="btn" type="submit" form="ag-create" data-busy-label="Creating…">'
        "Create the agent</button></span>"
    )
    return ui.column(
        f"Create a new agent · {t['label']}",
        "Step 2 of 2 · Settings",
        body,
        close=PATH,
        back=f"{NEW}?picked={kind}",
        foot=foot,
    )


def request_column(svc: Services, who: dict[str, Any], r: dict[str, Any]) -> str:
    owner, since = _admin_name(svc, r.get("route") or "")
    asks = f"Asks to join as {owner}'s agent" if owner else "Asks to join as your agent"
    csrf = E(who.get("csrf") or "")
    says = (
        (ui.cap("What it says") + f'<p class="intro">"{E(r["about"])}"</p>')
        if r.get("about")
        else ""
    )
    whose = (
        ui.cap("Whose")
        + f'<p class="intro">{E(owner)}'
        + (f" · member since {E(since)}" if since else "")
        + "</p>"
        if owner
        else ""
    )
    body = (
        f'<p class="intro">{E(asks)}. It runs elsewhere; it asked {E(_when(r.get("create_date") or ""))}.</p>'
        f"{says}{whose}"
    )
    foot = ""
    if r.get("state") == "pending":
        rid = int(r["id"])
        body += "".join(
            f'<form id="rq-{action}" method="post" action="/agents/{rid}/{action}">'
            f'<input type="hidden" name="csrf" value="{csrf}"></form>'
            for action in ("approve", "decline")
        )
        foot = (
            '<button class="btn ghost" type="submit" form="rq-decline">Decline</button>'
            '<span class="end"><button class="btn" type="submit" form="rq-approve">Approve'
            "</button></span>"
        )
    return ui.column(r.get("name") or "An agent", "Asks to join", body, close=PATH, foot=foot)


def settings_column(
    svc: Services, who: dict[str, Any], a: dict[str, Any], msg: str = "", err: str = ""
) -> str:
    """One agent the belfry runs: its settings, Pause / Resume, Remove."""
    csrf = E(who.get("csrf") or "")
    names = ba.channels(svc)
    creator = ba.owner_partner_name(svc, a) or "a steward"
    whose = _whose(svc, a)
    sub = (
        f"{whose} · created by {creator} · runs on this belfry"
        if a.get("type") in ba.BELFRYS or a.get("persona")
        else f"{whose} · runs on this belfry"
    )
    pid = int(a["pass_id"])
    if ba.EVERYWHERE in (a.get("channels") or []):
        chans = f'<p class="help">All {E(ba.first_name(creator))}\'s channels.</p>'
    else:
        boxes = "".join(
            f'<label><input type="checkbox" name="channels" value="{E(cid)}"'
            f"{' checked' if cid in a.get('channels', []) else ''}>#{E(name)}</label>"
            for cid, name in names
        )
        chans = f'<div class="chipbox" role="group" aria-label="Listens to">{boxes}</div>'
    opts = "".join(
        f'<option value="{E(m)}"{" selected" if m == a.get("model") else ""}>'
        f"{E(ba.model_name(m))}{' · suggested' if m == svc.settings.agents_model else ''}</option>"
        for m in ba.models(svc.settings)
    )
    saved = bool(ba.saved_key(svc, int(a.get("owner") or 0)))
    mine = a.get("key") == "own"
    hint = f" ({E(ba.key_hint(ba.key_of(svc, a)))})" if mine else ""
    key_part = f"""{ui.label("OpenRouter API key", "as-keychoice")}
<select id="as-keychoice" name="key_choice"><option value="saved"{"" if mine else " selected"}{"" if saved else " disabled"}>Your saved key</option>
<option value="own"{" selected" if mine else ""}>A different key{hint}</option></select>
<div class="ag-own">{ui.label("The other key", "as-key", optional=mine)}
<input id="as-key" type="password" name="key" autocomplete="off" spellcheck="false" placeholder="{"Leave empty to keep it" if mine else "Paste the key"}"></div>
<p class="help">Kept on the belfry and never shown again.</p>"""
    running = a.get("state") == "running"
    body = f"""{ui.notes(msg, err)}<p class="intro">{E(sub)}</p>
<form id="as-form" class="cform" method="post" action="{PATH}/run/{pid}/save" data-track>
<input type="hidden" name="csrf" value="{csrf}">
{ui.cap("About it")}
{ui.label("Name", "as-name")}<input id="as-name" name="name" maxlength="{ba.NAME_MAX}" value="{E(a["name"])}" required>
{ui.label("Description", "as-desc", optional=True)}<input id="as-desc" name="description" maxlength="{ba.DESCRIPTION_MAX}" value="{E(a.get("description") or "")}">
{ui.cap("What it does")}
{ui.label("Initial prompt", "as-prompt")}<textarea id="as-prompt" name="prompt" rows="5" maxlength="{ba.PROMPT_MAX}">{E(a.get("prompt") or "")}</textarea>
{ui.help_("Its instructions. A change applies to its next answer.")}
{ui.label("Listens to")}{chans}
{ui.cap("Model and key")}
{ui.label("Model", "as-model")}<select id="as-model" name="model">{opts}</select>
{key_part}</form>
{ui.cap("State")}
<form method="post" action="{PATH}/run/{pid}/{"pause" if running else "resume"}" class="swrow">
<input type="hidden" name="csrf" value="{csrf}"><span><b>{"Running" if running else "Paused"}</b>
<small>{"It answers in its channels." if running else "It does not answer until you resume it."}</small></span>
<button type="submit" class="btn ghost small">{"Pause" if running else "Resume"}</button></form>
{ui.cap("Leave")}
<details class="ag-remove"><summary class="swrow"><span><b>Remove {E(a["name"])}</b>
<small>It stops answering and leaves its channels.</small></span><span class="btn danger small">Remove</span></summary>
<div class="note-soft"><p><b>Remove {E(a["name"])}?</b> It stops answering and leaves its channels.
Its messages stay. Its key is deleted from the belfry.</p>
<form method="post" action="{PATH}/run/{pid}/remove"><input type="hidden" name="csrf" value="{csrf}">
<button type="submit" class="btn danger small" data-busy-label="Removing…">Remove</button></form></div></details>"""
    return ui.column(
        a["name"],
        ("Running" if running else "Paused") + " · " + ("Persona" if a.get("persona") else whose),
        body,
        close=PATH,
        foot=ui.save_foot("as-form"),
    )


COLUMN_STYLE = """<style>
.ag-empty{text-align:center;padding:40px 8px}.ag-empty h2{margin:0 0 6px;font-size:18px}
.ag-empty p{color:var(--k-mut)}
.ag-hidden{margin:0 0 6px}
.ag-elsewhere{margin-top:18px}
.cform:has(select[name=key_choice] option[value=saved]:checked) .ag-own{display:none}
details.ag-remove > summary{list-style:none;cursor:pointer;border-bottom:0}
details.ag-remove > summary::-webkit-details-marker{display:none}
details.ag-remove[open] > summary .btn{visibility:hidden}
.ag-remove .note-soft p{margin:0 0 12px}
</style><script>
(function(){
document.querySelectorAll('[data-other-key]').forEach(function(b){b.addEventListener('click',function(){
var s=document.querySelector('select[name=key_choice]');if(!s)return;s.value='own';
s.dispatchEvent(new Event('change',{bubbles:true}));var k=document.querySelector('.ag-own input');if(k)k.focus();});});
document.querySelectorAll('[data-copy-from]').forEach(function(b){b.addEventListener('click',function(){
var t=document.getElementById(b.getAttribute('data-copy-from'));if(!t)return;
navigator.clipboard.writeText(t.value).then(function(){var w=b.textContent;b.textContent='Copied';
setTimeout(function(){b.textContent=w;},1500);});});});
})();
</script>"""


# fixed words for the flash (flash.py)
SAVED = "Saved."
# the fields of step 2 an answer may name (the rest show at the top)
FIELDS = ("name", "description", "prompt", "channels", "model", "key")
CREATED = "Created. It answers in its channels now."
PAUSED = "Paused."
RESUMED = "Running again."
REMOVED = "Removed."
NOT_ADMIN = "Only stewards change agents. Sign in again if you are one."
GONE = "That agent is gone."
CHECK = {
    "name": "Check the name: 1 to 60 characters.",
    "description": "The description is too long: at most 200 characters.",
    "prompt": "The prompt is too long: at most 4000 characters.",
    "channels": "Choose at least one channel.",
    "model": "Choose a model from the list.",
    "key": "Paste your OpenRouter key.",
    "type": "Choose what it does.",
}


def _form_error(exc: ba.AgentError) -> str:
    if exc.code == "invalid":
        return CHECK.get(exc.field, ba.MESSAGES["invalid"])
    return ba.MESSAGES.get(exc.code, "That did not work. Try again.")


def make_support(svc: Services) -> None:
    """#support, open, made by the groups key (agent/no-support)."""
    from . import followers

    got = followers._relay(svc)
    if got is None:
        raise RuntimeError("no groups relay")
    relay, sign = got
    if relay.query([{"kinds": [39000], "#d": ["support"], "limit": 1}], sign):
        return
    followers._publish(relay, sign, 9007, [["h", "support"]])
    followers._publish(
        relay,
        sign,
        9002,
        [
            ["h", "support"],
            ["name", "support"],
            ["about", "Questions about how to use the belfry."],
            ["open"],
        ],
    )
    from . import mail

    with mail._lock:
        mail._cache.pop("channels:", None)


# ── routes ───────────────────────────────────────────────────────────────────────────────────
def register(app: FastAPI) -> None:
    def svc(request: Request) -> Services:
        return request.app.state.services

    async def viewer(request: Request) -> dict[str, Any] | None:
        s = svc(request)
        sess = console.read_session(s, request.cookies.get(console.COOKIE))
        return await run_in_threadpool(console.viewer, s, sess) if sess else None

    async def steward(request: Request, csrf: str) -> dict[str, Any] | None:
        who = await viewer(request)
        if (
            who is None
            or not who["admin"]
            or not csrf
            or not secrets.compare_digest(str(csrf), str(who.get("csrf") or ""))
        ):
            return None
        return who

    def page(request: Request, who: dict[str, Any], title: str, body: str, status: int = 200):
        return flash.clear(
            HTMLResponse(
                console.frame(title, PATH, who, body, layout="cols"),
                status_code=status,
                headers={"Cache-Control": "no-store"},
            ),
            request,
        )

    def plain(who: dict[str, Any], body: str, status: int = 200) -> HTMLResponse:
        return HTMLResponse(console.frame("Agents", PATH, who, body), status_code=status)

    async def gate(request: Request, here: str) -> tuple[dict[str, Any] | None, Response | None]:
        s = svc(request)
        who = await viewer(request)
        if who is None:
            return None, flash.redirect(s, f"/login?to={PATH}")
        if not who["admin"]:
            return None, plain(
                who, "<h1>Agents</h1><p>Only the belfry's stewards see this page.</p>", 403
            )
        if not ba.own(s):
            body = "<h1>Agents</h1><p>Agents need the belfry's own register (REGISTER=belfry).</p>"
            return None, plain(who, body)
        return who, None

    async def with_column(
        request: Request,
        who: dict[str, Any],
        here: str,
        column: str,
        title: str = "Agents",
        status: int = 200,
    ):
        """The list with the column COLUMN open to its right."""
        s = svc(request)
        lst = await run_in_threadpool(list_html, s, who, here)
        return page(request, who, title, COLUMN_STYLE + ui.cols(lst, column), status)

    @app.get("/console/agents", response_class=HTMLResponse)
    async def agents_page(request: Request) -> Response:
        who, stop = await gate(request, PATH)
        if stop is not None:
            return stop
        s = svc(request)
        msg, err = flash.peek(request, s)
        body = await run_in_threadpool(page_html, s, who, msg, err)
        return page(request, who, "Agents", COLUMN_STYLE + body)

    @app.get("/console/agents/new", response_class=HTMLResponse)
    async def new_page(request: Request, type: str = "", picked: str = "") -> Response:
        """Step 1 (no type, or ?picked= to come back to it), the prompt (?type=prompt) or step 2
        (?type=<kind>). The kind only picks fixed words; nothing of it is shown."""
        who, stop = await gate(request, PATH)
        if stop is not None:
            return stop
        s = svc(request)
        if type == "prompt":
            column = await run_in_threadpool(prompt_column, s)
        elif type in ba.TYPES:
            column = await run_in_threadpool(settings_form_column, s, who, type)
        else:
            column = new_column(picked if picked in ba.TYPES else "")
        return await with_column(request, who, NEW, column)

    @app.post("/console/agents/new", response_class=HTMLResponse)
    async def new_create(request: Request) -> Response:
        """Step 2's Create, as a plain form. Refused: step 2 again with what was typed."""
        s = svc(request)
        form = await request.form()
        who = await steward(request, str(form.get("csrf") or ""))
        if who is None:
            return flash.redirect(s, PATH, err=NOT_ADMIN)
        kind = str(form.get("type") or "")
        if kind not in ba.TYPES:
            return flash.redirect(s, NEW)
        data: dict[str, Any] = {
            k: form.get(k) for k in ("name", "description", "prompt", "model", "key", "key_choice")
        }
        data["type"] = kind
        data["channels"] = [c for c in form.getlist("channels") if isinstance(c, str)]
        if ba.TYPES[kind]["listens"] == ba.EVERYWHERE:
            data["channels"] = [ba.EVERYWHERE]
        data["save_key"] = form.get("save_key") == "1"
        typed = {k: v for k, v in data.items() if k != "key"}
        if kind == "support" and "support" not in dict(ba.channels(s)):
            column = await run_in_threadpool(
                settings_form_column, s, who, kind, typed, "", ba.MESSAGES["no_support"]
            )
            return await with_column(request, who, NEW, column, status=409)
        by = await run_in_threadpool(console.partner_pubkey, s, who["partner"])
        try:
            agent = await run_in_threadpool(
                ba.create, s, int(who["partner"]), who.get("name") or "", by, data
            )
        except ba.AgentError as exc:
            field = exc.field if exc.field in FIELDS else ""
            column = await run_in_threadpool(
                settings_form_column, s, who, kind, typed, field, _form_error(exc)
            )
            return await with_column(request, who, NEW, column, status=exc.status)
        return flash.redirect(s, f"{PATH}/run/{int(agent['pass_id'])}", msg=CREATED)

    @app.post("/console/agents/support-channel/form")
    async def support_channel_form(request: Request, csrf: str = Form("")) -> Response:
        s = svc(request)
        who = await steward(request, csrf)
        if who is None:
            return flash.redirect(s, PATH, err=NOT_ADMIN)
        try:
            await run_in_threadpool(make_support, s)
        except Exception as exc:  # noqa: BLE001 — fixed words
            log.warning("agents: #support not made: %s", type(exc).__name__)
            return flash.redirect(s, f"{NEW}?type=support", err="That did not work. Try again.")
        return flash.redirect(s, f"{NEW}?type=support")

    @app.get("/console/agents/requests/{rid}", response_class=HTMLResponse)
    async def request_page(request: Request, rid: int) -> Response:
        who, stop = await gate(request, PATH)
        if stop is not None:
            return stop
        s = svc(request)
        r = next((x for x in s.odoo.agent_requests() if int(x["id"]) == int(rid)), None)
        if r is None:
            return flash.redirect(s, PATH, err="That request is gone.")
        column = await run_in_threadpool(request_column, s, who, r)
        return await with_column(request, who, f"{PATH}/requests/{int(rid)}", column)

    @app.get("/console/agents/run/{pass_id}", response_class=HTMLResponse)
    async def settings_page(request: Request, pass_id: int) -> Response:
        who, stop = await gate(request, PATH)
        if stop is not None:
            return stop
        s = svc(request)
        a = await run_in_threadpool(ba.by_pass, s, pass_id)
        if a is None or not a.get("state"):
            return flash.redirect(s, PATH, err=GONE)
        msg, err = flash.peek(request, s)
        column = await run_in_threadpool(settings_column, s, who, a, msg, err)
        return await with_column(request, who, f"{PATH}/run/{int(pass_id)}", column, a["name"])

    @app.post("/console/agents/run/{pass_id}/save")
    async def settings_save(request: Request, pass_id: int) -> Response:
        s = svc(request)
        form = await request.form()
        who = await steward(request, str(form.get("csrf") or ""))
        here = f"{PATH}/run/{int(pass_id)}"
        if who is None:
            return flash.redirect(s, PATH, err=NOT_ADMIN)
        a = await run_in_threadpool(ba.by_pass, s, pass_id)
        if a is None or not a.get("state"):
            return flash.redirect(s, PATH, err=GONE)
        data: dict[str, Any] = {
            k: form.get(k) for k in ("name", "description", "prompt", "model", "key")
        }
        data["channels"] = [c for c in form.getlist("channels") if isinstance(c, str)]
        if ba.EVERYWHERE in (a.get("channels") or []):
            data["channels"] = [ba.EVERYWHERE]
        choice = form.get("key_choice")
        if choice in ("saved", "own"):
            data["key_choice"] = choice
        try:
            await run_in_threadpool(
                ba.update, s, a, data, console.partner_pubkey(s, who["partner"])
            )
        except ba.AgentError as exc:
            return flash.redirect(s, here, err=_form_error(exc))
        return flash.redirect(s, here, msg=SAVED)

    async def _state_change(request: Request, pass_id: int, csrf: str, what: str) -> Response:
        s = svc(request)
        who = await steward(request, csrf)
        if who is None:
            return flash.redirect(s, PATH, err=NOT_ADMIN)
        a = await run_in_threadpool(ba.by_pass, s, pass_id)
        if a is None or not a.get("state"):
            return flash.redirect(s, PATH, err=GONE)
        if what == "remove":
            await run_in_threadpool(ba.remove, s, a)
            return flash.redirect(s, PATH, msg=REMOVED)
        await run_in_threadpool(ba.set_state, s, a, what == "resume")
        return flash.redirect(
            s, f"{PATH}/run/{int(pass_id)}", msg=RESUMED if what == "resume" else PAUSED
        )

    @app.post("/console/agents/run/{pass_id}/pause")
    async def pause(request: Request, pass_id: int, csrf: str = Form("")) -> Response:
        return await _state_change(request, pass_id, csrf, "pause")

    @app.post("/console/agents/run/{pass_id}/resume")
    async def resume(request: Request, pass_id: int, csrf: str = Form("")) -> Response:
        return await _state_change(request, pass_id, csrf, "resume")

    @app.post("/console/agents/run/{pass_id}/remove")
    async def remove(request: Request, pass_id: int, csrf: str = Form("")) -> Response:
        return await _state_change(request, pass_id, csrf, "remove")

    @app.post("/console/agents/personas")
    async def personas_switch(
        request: Request, csrf: str = Form(""), show: str = Form("")
    ) -> Response:
        s = svc(request)
        who = await steward(request, csrf)
        if who is None:
            return flash.redirect(s, PATH, err=NOT_ADMIN)
        await run_in_threadpool(personas.set_steward_shows, s, who["partner"], show == "1")
        return flash.redirect(s, PATH)

    async def json_body(request: Request) -> dict[str, Any]:
        try:
            data = json.loads(await request.body() or b"{}")
        except ValueError:
            data = None
        return data if isinstance(data, dict) else {}

    def refused(code: str, status: int, field: str = "") -> JSONResponse:
        out = {"error": code, "message": ba.MESSAGES.get(code, "That did not work. Try again.")}
        if field:
            out["field"] = field
            if code == "invalid":
                out["message"] = CHECK.get(field, out["message"])
        return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})

    @app.post("/console/agents/create")
    async def create(request: Request) -> JSONResponse:
        s = svc(request)
        data = await json_body(request)
        who = await steward(request, str(data.get("csrf") or ""))
        if who is None:
            return refused("not_admin", 403)
        if not ba.own(s):
            return refused("unsupported", 409)
        if data.get("type") == "support" and "support" not in dict(ba.channels(s)):
            return refused("no_support", 409)
        by = await run_in_threadpool(console.partner_pubkey, s, who["partner"])
        try:
            agent = await run_in_threadpool(
                ba.create, s, int(who["partner"]), who.get("name") or "", by, data
            )
        except ba.AgentError as exc:
            return refused(exc.code, exc.status, exc.field)
        names = dict(ba.channels(s))
        community = (s.settings.community_name or "").strip() or "this belfry"
        if agent.get("persona"):
            listens = "Only stewards who turn on Show personas see it."
        elif ba.EVERYWHERE in agent["channels"]:
            listens = f"It now listens in every channel you are in and answers there as an agent of {community}."
        else:
            where = ", ".join("#" + names.get(c, c) for c in agent["channels"])
            listens = f"It now listens in {where} and answers there as an agent of {community}."
        return JSONResponse(
            {
                "ok": True,
                "name": agent["name"],
                "listens": listens,
                "settings_url": f"{PATH}/run/{int(agent['pass_id'])}",
                "agents_url": PATH,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/console/agents/support-channel")
    async def support_channel(request: Request) -> JSONResponse:
        s = svc(request)
        data = await json_body(request)
        who = await steward(request, str(data.get("csrf") or ""))
        if who is None:
            return refused("not_admin", 403)
        try:
            await run_in_threadpool(make_support, s)
        except Exception as exc:  # noqa: BLE001 — fixed words
            log.warning("agents: #support not made: %s", type(exc).__name__)
            return JSONResponse(
                {"error": "relay", "message": "That did not work. Try again."}, status_code=503
            )
        return JSONResponse({"ok": True})

    @app.post("/console/invite-qr")
    async def invite_qr(request: Request) -> JSONResponse:
        s = svc(request)
        data = await json_body(request)
        who = await steward(request, str(data.get("csrf") or ""))
        if who is None:
            return refused("not_admin", 403)
        url = data.get("url")
        if not isinstance(url, str) or not own_link(s, url):
            return JSONResponse({"error": "invalid", "message": "Not a link of this belfry."}, 422)
        return JSONResponse({"svg": console.join_qr(url)}, headers={"Cache-Control": "no-store"})


__all__ = ["register", "windows", "agent_window", "link_window", "page_html", "own_link"]
