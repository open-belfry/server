"""The console's look and its shared parts (canvas "Belfry · Console", boards console_new-*;
Xavier, 2026-12-15: "apply the same design for the belfry dashboard as well and reuse the concept
of left aligned column instead of modals. Also make sure that the toggles are properly visible in
darkmode and I found the forms hard to read / parse because everything is the same tone").

- The side menu is tinted from the belfry's branding colours (branding.colors, light and dark).
- A page with things to open is a list column (~480 px) at the left; opening one, or Add, opens a
  column (~560 px) to its right, never a modal. Each column is a real URL, drawn by the server;
  scripts only add to it. The column's head has ‹ back and ✕ close, its footer the actions.
- Forms: section headings in 12 px caps in the accent with a hairline; labels 14 px semibold,
  "optional" in quiet text; raised fields (white on #F7F7F9, #26272C on #121315); help 13 px
  muted; errors a red border and red help with an icon.
- One toggle: off = a grey track with a border and a white knob with a shadow; on = the accent.
- Save stays off until something changed ("No changes"); a button says "Saving…" while it works
  (busy.js, ``data-busy-label``).

One component each, used by every console page (agentspages, console members, setup, plugins).
Fixed words only; nothing here renders text from the URL.
"""

from __future__ import annotations

import html
import re

E = html.escape
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# the colours of the boards; the accent is the belfry's (branding), else the theme's
TOKENS = """<style>
:root{--k-acc:var(--brand,var(--accent));--k-on:var(--on-brand,var(--on-accent));
--k-knob-on:var(--brand-knob,var(--on-accent));
--k-stage:#ffffff;--k-list:#ffffff;--k-col:#F7F7F9;--k-field:#ffffff;--k-fb:#C9C9D0;
--k-ink:#16161A;--k-lab:#2C2C31;--k-mut:#5C5C63;--k-ph:#8E8E96;--k-line:rgba(60,60,67,.14);
--k-line2:#D9D9DE;--k-soft:#F2F2F7;--k-sel:#EBEBEE;--k-toff:#D1D1D8;--k-tofb:#BDBDC5;--k-knob:#ffffff;
--k-err:#C62828;--k-errb:#FBE4E2;--k-okt:#1E6B34;--k-okb:#E3F1E6;--k-wnt:#8A5A00;--k-wnb:#FBEFD5;
--k-side:color-mix(in srgb,var(--k-acc) 8%,#f3f4f3);--k-head:var(--k-acc);--k-shadow:rgba(0,0,0,.06)}
@media (prefers-color-scheme:dark){:root{
--k-stage:#111317;--k-list:#17181B;--k-col:#121315;--k-field:#26272C;--k-fb:#44454C;
--k-ink:#F5F5F7;--k-lab:#E4E4E8;--k-mut:#A3A3AC;--k-ph:#8A8A93;--k-line:rgba(255,255,255,.08);
--k-line2:#3A3A3C;--k-soft:#2C2C2E;--k-sel:#26272C;--k-toff:#4A4B52;--k-tofb:#6A6B73;--k-knob:#F2F2F5;
--k-err:#FF8A80;--k-errb:#43201F;--k-okt:#8FD19E;--k-okb:#1F3A26;--k-wnt:#F0C674;--k-wnb:#3D2F14;
--k-side:color-mix(in srgb,var(--k-acc) 14%,#17181b);--k-head:color-mix(in srgb,var(--k-acc) 78%,#fff);
--k-shadow:rgba(0,0,0,.5)}}
</style>"""

# the one toggle: a checkbox (works without script) or a role=switch button, each with a .tr
TOGGLE_STYLE = """<style>
.tr{position:relative;display:inline-block;width:44px;height:26px;border-radius:13px;flex:none;
box-sizing:border-box;background:var(--k-toff);box-shadow:inset 0 0 0 1px var(--k-tofb);
transition:background .15s,box-shadow .15s;vertical-align:middle}
.tr::after{content:"";position:absolute;left:3px;top:3px;width:20px;height:20px;border-radius:10px;
background:var(--k-knob);box-shadow:0 1px 3px rgba(0,0,0,.35),0 0 0 .5px rgba(0,0,0,.08);transition:left .15s}
[aria-checked=true] > .tr,input:checked + .tr{background:var(--k-acc);box-shadow:none}
[aria-checked=true] > .tr::after,input:checked + .tr::after{left:21px;background:var(--k-knob-on)}
.tog{position:relative;display:inline-flex;align-items:center;flex:none;cursor:pointer}
.tog input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:pointer}
.tog input:focus-visible + .tr,.sw:focus-visible > .tr{outline:2px solid var(--k-acc);outline-offset:2px}
.tog input:disabled + .tr,.sw[disabled] > .tr{opacity:.4}
.tog input:disabled{cursor:not-allowed}
.sw{display:inline-flex;align-items:center;gap:10px;background:none;border:0;padding:0;margin:0;
font:inherit;color:inherit;cursor:pointer;box-shadow:none}
.sw[disabled]{cursor:not-allowed}
</style>"""

ERR_ICON = (
    '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
    'focusable="false"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 '
    '0 0 0-3.4 0zM12 9v4M12 17h.01"/></svg>'
)
CHEV = '<path d="m9 6 6 6-6 6"/>'
BACK = '<path d="m15 6-6 6 6 6"/>'
CLOSE = '<path d="M18 6 6 18M6 6l12 12"/>'
PLUS = '<path d="M12 5v14M5 12h14"/>'
CHECK = '<path d="m5 12 5 5 9-10"/>'
SEARCH = '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'
PLUG = '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>'


def svg(path: str, size: int = 20) -> str:
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
        f'focusable="false">{path}</svg>'
    )


# select's chevron (the same grey reads in both modes)
_SELECT = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' "
    "viewBox='0 0 24 24' fill='none' stroke='%238E8E96' stroke-width='2' stroke-linecap='round' "
    "stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")"
)

STYLE = (
    TOKENS
    + TOGGLE_STYLE
    + """<style>
/* the side menu, tinted */
.shell .side{background:var(--k-side);border-right:1px solid var(--k-line);padding:16px 10px 12px}
.shell .side-top{padding:4px 8px 14px}
.shell .side-brand{font:700 16px/1.2 var(--font-sans);color:var(--k-ink)}
.shell .side .sec{font-size:12px;font-weight:500;letter-spacing:.02em;color:var(--k-mut);padding:14px 10px 4px}
.shell .side-nav a{gap:10px;padding:7px 10px;border-radius:10px;font-size:15px;color:var(--k-ink)}
.shell .side-nav a svg{width:18px;height:18px;color:var(--k-mut)}
.shell .side-nav a:hover{background:color-mix(in srgb,var(--k-acc) 10%,transparent);color:var(--k-ink)}
.shell .side-nav a[aria-current=page]{background:var(--k-acc);color:var(--k-on);font-weight:600;box-shadow:none}
.shell .side-nav a[aria-current=page] svg{color:var(--k-on)}
.shell .side-me{border-top:1px solid var(--k-line)}
.shell .side-me:hover,.shell .side-me[aria-current=page]{background:color-mix(in srgb,var(--k-acc) 10%,transparent)}
.shell .content{background:var(--k-stage);color:var(--k-ink)}
/* buttons */
.shell .btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:42px;
padding:0 20px;border-radius:99px;font-weight:600;font-size:15px;line-height:1.2;box-sizing:border-box;
background:var(--k-acc);color:var(--k-on);border:1px solid transparent;cursor:pointer;text-decoration:none}
.shell .btn:hover{background:var(--k-acc);filter:brightness(1.08)}
.shell .btn svg{width:18px;height:18px}
.shell .btn.ghost,.shell .btn2{background:var(--k-field);color:var(--k-ink);border:1px solid var(--k-line2)}
.shell .btn.ghost:hover{filter:none;background:var(--k-soft)}
.shell .btn.danger{background:transparent;color:var(--k-err);border:1px solid var(--k-err)}
.shell .btn.plus{width:44px;min-height:44px;padding:0;box-sizing:border-box}.shell .btn.plus svg{width:22px;height:22px}
.shell .btn.small{min-height:32px;padding:0 14px;font-size:14px}
.shell .btn[disabled],.shell .btn[aria-disabled=true]{opacity:.45;cursor:not-allowed;filter:none}
/* fields: raised, readable, the same everywhere in the console */
.shell .page :is(input[type=text],input[type=email],input[type=password],input[type=url],
input[type=number],input[type=date],input[type=search],input[type=tel],input:not([type]),select,textarea){
font:inherit;font-size:16px;line-height:22px;padding:10px 14px;border:1px solid var(--k-fb);
border-radius:10px;background-color:var(--k-field);color:var(--k-ink);box-shadow:0 1px 2px rgba(0,0,0,.05);box-sizing:border-box}
.shell .page :is(input,select,textarea)::placeholder{color:var(--k-ph);opacity:1}
.shell .page :is(input,select,textarea):focus{outline:none;border-color:var(--k-acc);
box-shadow:0 0 0 3px color-mix(in srgb,var(--k-acc) 28%,transparent)}
.shell .page :is(input,select,textarea)[aria-invalid=true]{border-color:var(--k-err)}
.shell .page select{-webkit-appearance:none;appearance:none;padding-right:40px;
background-image:"""
    + _SELECT
    + """;background-repeat:no-repeat;background-position:right 14px center;background-size:16px}
.shell .page textarea{min-height:96px;resize:vertical}
.rcol :is(input[type=text],input[type=email],input[type=password],input[type=url],input[type=number],
input[type=date],input[type=search],input:not([type]),select,textarea),.cform :is(input[type=text],
input[type=email],input[type=password],input[type=url],input:not([type]),select,textarea){width:100%;display:block}
/* the form's words */
.cap{margin:24px 0 12px;padding:0 0 8px;border-bottom:1px solid var(--k-line);font:600 12px/1.3 var(--font-sans);
letter-spacing:.06em;text-transform:uppercase;color:var(--k-head)}
.cbody > .cap:first-child,.cbody > form > .cap:first-child,.cbody > .intro + .cap{margin-top:4px}
.fl,.rcol label.fl{display:block;margin:16px 0 7px;font-size:14px;font-weight:600;line-height:1.3;color:var(--k-lab)}
.cap + .fl,.cap + .field > .fl{margin-top:0}
.fl .opt{font-weight:400;color:var(--k-mut);margin-left:5px}
.fl-row{display:flex;justify-content:space-between;align-items:baseline;gap:12px}
.fl-row a,.fl-row button.lnk{font-size:14px;font-weight:600;color:var(--k-acc);text-decoration:none;background:none;border:0;padding:0;cursor:pointer}
.help{margin:7px 0 0;font-size:13px;line-height:1.45;color:var(--k-mut)}
.shell [hidden]{display:none!important}
.ferr{margin:7px 0 0;font-size:13px;line-height:1.45;color:var(--k-err);display:flex;gap:6px;align-items:flex-start}
.ferr svg{flex:none;margin-top:1px}
.intro{margin:0 0 16px;font-size:15px;line-height:1.5;color:var(--k-ink)}
.needed{margin:0 0 4px;font-size:14px;color:var(--k-mut)}
.note-ok{margin:0 0 14px;padding:10px 14px;border-radius:10px;background:var(--k-okb);color:var(--k-okt);font-size:14px;font-weight:600}
.note-bad{margin:0 0 14px;padding:10px 14px;border-radius:10px;background:var(--k-errb);color:var(--k-err);font-size:14px;font-weight:600;display:flex;gap:8px}
.note-bad svg{flex:none;margin-top:2px}
.note-soft{margin:0 0 14px;padding:10px 14px;border-radius:10px;background:var(--k-soft);color:var(--k-ink);font-size:14px}
/* a row with a toggle */
.swrow{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:12px 0;border-bottom:1px solid var(--k-line)}
.swrow:last-child{border-bottom:0}
.swrow b{display:block;font-size:15px;font-weight:600;color:var(--k-ink)}
.swrow small{display:block;font-size:13px;color:var(--k-mut);margin-top:2px}
/* choice cards (radios) */
.choice{display:flex;flex-direction:column;gap:10px}
.opt-card{position:relative;display:flex;gap:14px;align-items:flex-start;padding:14px 16px;border:1px solid var(--k-line2);
border-radius:12px;background:var(--k-field);cursor:pointer;color:var(--k-ink)}
.opt-card input{position:absolute;opacity:0;pointer-events:none}
.opt-card .dot{width:18px;height:18px;border-radius:9px;border:1.5px solid var(--k-fb);flex:none;margin-top:2px;box-sizing:border-box;background:var(--k-field)}
.opt-card:has(input:checked){border:2px solid var(--k-ink);padding:13px 15px}
.opt-card:has(input:checked) .dot{border:5px solid var(--k-ink)}
.opt-card:has(input:focus-visible){outline:2px solid var(--k-acc);outline-offset:2px}
.opt-card:has(input:disabled){opacity:.55;cursor:not-allowed}
.opt-card b{display:block;font-size:15px;font-weight:600}
.opt-card small{display:block;font-size:13px;color:var(--k-mut);margin-top:2px}
.opt-card .ltile{margin-top:-2px}
.opt-card .tag{display:inline-block;margin-top:6px;font-size:12px;font-weight:600;padding:2px 7px;border-radius:6px;background:var(--k-soft);color:var(--k-lab)}
/* a field-like box of chips (channels to listen to) */
.chipbox{display:flex;flex-wrap:wrap;gap:6px;padding:8px;border:1px solid var(--k-fb);border-radius:10px;background:var(--k-field)}
.chipbox label{position:relative;display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:8px;
font-size:15px;font-weight:500;color:var(--k-mut);cursor:pointer;border:1px dashed var(--k-line2)}
.chipbox label input{position:absolute;opacity:0;pointer-events:none}
.chipbox label:has(input:checked){background:var(--k-soft);color:var(--k-ink);font-weight:600;border:1px solid transparent}
.chipbox label:has(input:checked)::after{content:"\\00d7";color:var(--k-mut);font-weight:400}
.chipbox label:not(:has(input:checked))::before{content:"+";color:var(--k-mut)}
.chipbox label:has(input:focus-visible){outline:2px solid var(--k-acc)}
/* a segmented control of links (Production · Test) */
.segs{display:flex;padding:3px;border-radius:10px;background:var(--k-soft);margin:0 0 18px}
.segs a{flex:1;text-align:center;padding:8px 0;border-radius:8px;font-size:15px;font-weight:600;color:var(--k-lab);text-decoration:none}
.segs a[aria-current=page]{background:var(--k-field);color:var(--k-ink);box-shadow:0 1px 3px rgba(0,0,0,.12)}
/* the page of columns */
.shell .page.kcols{max-width:none;padding:0;margin:0;display:flex;align-items:stretch;min-height:100vh;min-height:100dvh;position:relative}
.art{position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:0}
.art::before{content:"";position:absolute;right:-40px;bottom:-150px;width:875px;height:1240px;
background:url(/static/belfry-pencil.webp) no-repeat right bottom/contain;opacity:.5;mix-blend-mode:multiply}
@media (prefers-color-scheme:dark){.art::before{filter:invert(1);mix-blend-mode:screen;opacity:.42}}
.lcol{position:relative;z-index:1;width:480px;flex:none;box-sizing:border-box;background:var(--k-list);
border-right:1px solid var(--k-line);padding:22px 22px 40px}
.rcol{position:sticky;top:0;align-self:flex-start;z-index:2;width:560px;flex:none;height:100vh;height:100dvh;
display:flex;flex-direction:column;background:var(--k-col);border-right:1px solid var(--k-line);box-shadow:0 0 40px var(--k-shadow)}
.chead{display:flex;align-items:center;gap:6px;min-height:64px;padding:8px 14px 8px 22px;box-sizing:border-box;
border-bottom:1px solid var(--k-line);background:var(--k-col)}
.chead.has-back{padding-left:8px}
.chead .tt{flex:1;min-width:0}
.chead h2{margin:0;font:700 17px/1.25 var(--font-sans);letter-spacing:0;color:var(--k-ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chead .sub{display:block;margin-top:3px;font:600 12px/1.2 var(--font-sans);letter-spacing:.04em;text-transform:uppercase;color:var(--k-mut)}
.chead .ib{width:38px;height:38px;display:inline-grid;place-items:center;border-radius:99px;color:var(--k-mut);text-decoration:none;flex:none}
.chead .ib:hover,.chead .ib:focus-visible{background:var(--k-soft);color:var(--k-ink)}
.cbody{flex:1;overflow-y:auto;padding:22px 24px 32px;box-sizing:border-box}
.cfoot{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:72px;padding:14px 24px;
box-sizing:border-box;border-top:1px solid var(--k-line);background:var(--k-col)}
.cfoot .count{font-size:14px;color:var(--k-mut)}
.cfoot .end{margin-left:auto;display:flex;gap:10px;align-items:center}
/* the list column */
.lhead{display:flex;align-items:flex-start;justify-content:space-between;gap:14px}
.lhead > div{flex:1;min-width:0}.lhead .btn{flex:none;white-space:nowrap}
.lcol > .swrow,.lcol > form.swrow{border-bottom:0;padding:14px 0 2px}
.lhead{align-items:center}
.lhead h1{margin:2px 0 2px;font:700 28px/1.15 var(--font-sans);letter-spacing:-.01em;color:var(--k-ink)}
.lhead p{margin:0;font-size:15px;color:var(--k-mut)}
.tick-c{width:28px;height:28px;border-radius:14px;flex:none;display:grid;place-items:center;box-sizing:border-box;border:1.5px solid var(--k-fb);background:var(--k-field);color:var(--k-mut)}
.tick-c.done{border:0;background:var(--k-acc);color:var(--k-on)}
.progress-k{height:6px;border-radius:3px;background:var(--k-soft);overflow:hidden;margin:14px 0 8px}
.progress-k i{display:block;height:100%;background:var(--k-acc);border-radius:3px}
.lsub{margin:4px 0 0;font-size:15px;color:var(--k-mut)}
.lfoot{margin:22px 0 0;font-size:13px;line-height:1.5;color:var(--k-mut)}
.lfoot a{color:inherit}
.lcap{margin:22px 0 8px;font:600 12px/1.3 var(--font-sans);letter-spacing:.06em;text-transform:uppercase;color:var(--k-lab)}
.lrows{display:flex;flex-direction:column;gap:2px;margin:0 -12px}
.lrow{display:flex;align-items:center;gap:12px;padding:9px 12px;border-radius:12px;text-decoration:none;color:var(--k-ink)}
a.lrow:hover{background:var(--k-soft)}
.lrow[aria-current=page]{background:var(--k-sel)}
.lrow .tx{flex:1;min-width:0}
.lrow .tx b{display:block;font-size:15px;font-weight:600;line-height:1.3;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lrow .tx small{display:block;font-size:13px;line-height:1.3;color:var(--k-mut);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lrow .go{color:var(--k-mut);flex:none;display:inline-grid}
.lrow .go svg{width:18px;height:18px}
.ltile{width:36px;height:36px;border-radius:10px;display:grid;place-items:center;flex:none;color:#fff;
background:var(--k-acc);font-weight:700;font-size:15px;overflow:hidden}
.ltile img{width:100%;height:100%;object-fit:cover}
.ltile svg{width:18px;height:18px}
.ltile.round{border-radius:99px}
.ltile.soft{background:var(--k-soft);color:var(--k-mut);border:1px solid var(--k-line2)}
.ltile.ghost{background:#5f6168}
.tone-0{background:#2B7BEB}.tone-1{background:#2E8B57}.tone-2{background:#C2185B}.tone-3{background:#7C4DFF}
.tone-4{background:#8D5A3C}.tone-5{background:#D9534F}.tone-6{background:#00897B}.tone-7{background:#5C6BC0}
.tick-c{width:26px;height:26px;border-radius:99px;display:grid;place-items:center;flex:none;box-sizing:border-box;border:1.5px solid var(--k-line2);color:var(--k-mut)}
.tick-c.done{background:var(--k-acc);border:0;color:var(--k-on)}
.tick-c svg{width:14px;height:14px}
.chip-s{flex:none;font-size:12px;font-weight:600;line-height:1;padding:5px 8px;border-radius:7px;background:var(--k-soft);color:var(--k-lab);white-space:nowrap}
.chip-s.ok{background:var(--k-okb);color:var(--k-okt)}
.chip-s.wait{background:var(--k-wnb);color:var(--k-wnt)}
.chip-s.bad{background:var(--k-errb);color:var(--k-err)}
.chip-s.dash{background:none;border:1px dashed var(--k-fb)}
.lsearch{position:relative;margin:16px 0 6px}
.lsearch svg{position:absolute;left:14px;top:50%;transform:translateY(-50%);color:var(--k-mut)}
.shell .page .lsearch input{width:100%;padding-left:42px}
.progress-k{height:6px;border-radius:99px;background:var(--k-soft);overflow:hidden;margin:16px 0 8px}
.progress-k i{display:block;height:100%;background:var(--k-acc);border-radius:99px}
.lcol > .lscroll{margin-top:10px}
/* laptops: the page stays put; the list and the open column each scroll inside themselves,
   so the header, the menu and the drawing never leave the screen */
@media (min-width:900px){
.shell .content:has(> .page.kcols),.shell .content:has(> .page.klist){height:100vh;height:100dvh;overflow:hidden}
.shell .page.kcols,.shell .page.klist{flex:1;min-height:0;overflow:hidden}
.lcol{height:100%;overflow-y:auto}
.lcol:has(> .lscroll),.klist > div{display:flex;flex-direction:column;overflow:hidden;padding-bottom:0}
.lcol > .lscroll,.klist > div > .lscroll{flex:1;min-height:0;overflow-y:auto}
.lcol > .lscroll{margin:10px -22px 0;padding:0 22px 40px}
/* a page of one wide list (Printed cards): it scrolls to the edges, its text keeps the page's width */
.shell .page.klist{max-width:none;padding:0}
.klist > div{height:100%}
.klist .khead{padding:32px max(32px,calc(50% - 488px)) 0}
.klist > div > .lscroll{padding:0 max(32px,calc(50% - 488px)) 40px}
.rcol{position:relative;top:auto;align-self:stretch;height:auto}
}
@media (max-width:899.98px){
.shell .page.kcols{display:block;min-height:0}
.art{display:none}
.lcol{width:auto;border:0;padding:18px 16px 32px}
.kcols.open .lcol{display:none}
.rcol{position:static;width:auto;height:auto;min-height:calc(100dvh - 57px);box-shadow:none;border:0}
.cbody{overflow:visible;padding:18px 16px 24px}
.cfoot{position:sticky;bottom:0;padding:12px 16px calc(12px + env(safe-area-inset-bottom))}
.chead{position:sticky;top:57px;z-index:3}
}
/* ---- the sliding panes (static/panes.js; the same as the chat's): with the script only ---- */
.side .fold{display:none}
@media (min-width:900px){
.side{transition:none;overflow-x:hidden}.side .fold{width:44px;height:44px;flex:none}.side .fold:not([hidden]){display:inline-grid}
.shell:not(.anon){grid-template-columns:232px minmax(0,1fr)}
.shell.folded{grid-template-columns:60px minmax(0,1fr)}
.shell .side{padding:8px}.shell .side-top{padding:0 0 6px;min-height:44px}.shell .side-brand img{display:none}
.shell .side-nav a{min-height:44px;padding:0 13px;box-sizing:border-box;font-weight:500;white-space:nowrap}
.shell .side-nav a svg{flex:none}
.side-brand,.side .sec,.side-nav .lbl,.side-nav .badge,.side-me .me-name{transition:opacity .16s;white-space:nowrap}
.shell.folded :is(.side-brand,.sec,.lbl,.badge,.me-name){opacity:0}
.shell .side-me{padding:8px 6px;overflow:hidden}
}
.panes-on{display:block!important;height:100vh;height:100dvh;overflow:hidden;position:relative;
--pane-bg:var(--k-list);--pane-line:var(--k-line);--pane-shade:rgba(20,20,30,.22);--pane-grip:var(--k-acc)}
@media (prefers-color-scheme:dark){.panes-on{--pane-shade:rgba(0,0,0,.8)}}
@media (min-width:900px){.panes-on .side{position:absolute;inset:0 auto 0 0;z-index:5;width:232px;height:auto;overflow:hidden auto;
box-shadow:1px 0 0 var(--k-line),10px 0 30px -6px var(--pane-shade)}}
.panes-on .content{position:absolute;inset:0;height:auto!important;background:color-mix(in srgb,var(--k-acc) 7%,var(--k-soft))!important}
.panes-on .page.kcols{flex:1;min-height:0;height:auto;display:block;position:relative;overflow:hidden}
.panes-on .kcols.open .lcol{display:block}
.panes-on .kcols.open .lcol:has(> .lscroll){display:flex}
.panes-on .kpane > .lcol{width:auto;flex:1;min-height:0;border:0;overflow-y:auto;background:none}
.panes-on .kpane > .lcol:has(> .lscroll){overflow:hidden}
.panes-on .kpane > .rcol{position:static;width:auto;flex:1;min-height:0;height:auto;border:0;box-shadow:none}
.panes-on .cbody{overflow-y:auto}.panes-on .chead{position:static}.panes-on .cfoot{position:static}
.panes-on .chead a,.panes-on .lhead a{cursor:pointer}
</style>"""
)

# Save off until something changed, with the count ("No changes", "1 change", "3 changes")
SCRIPT = """<script>
(function(){
document.querySelectorAll('form[data-track]').forEach(function(f){
var save=document.querySelectorAll('[data-save="'+f.id+'"]'),count=document.querySelector('[data-count="'+f.id+'"]');
function val(e){return (e.type==='checkbox'||e.type==='radio')?(e.checked?'1':''):e.value;}
var els=Array.prototype.filter.call(f.elements,function(e){return e.name&&e.type!=='hidden'&&e.type!=='submit'&&e.type!=='button';});
var first=els.map(val);
function upd(){var n=0;els.forEach(function(e,i){if(val(e)!==first[i])n++;});
if(els.some(function(e){return e.type==='radio';})){var seen={};n=0;els.forEach(function(e,i){
var k=e.type==='radio'?'r:'+e.name:'i'+i;if(val(e)!==first[i]&&!seen[k]){seen[k]=1;n++;}});}
save.forEach(function(b){b.disabled=n===0;});
if(count)count.textContent=n===0?'No changes':(n===1?'1 change':n+' changes');}
f.addEventListener('input',upd);f.addEventListener('change',upd);
window.addEventListener('pageshow',function(e){if(e.persisted)upd();});upd();});
document.querySelectorAll('[data-filter]').forEach(function(inp){var list=document.getElementById(inp.getAttribute('data-filter'));
if(!list)return;inp.hidden=false;inp.parentNode.hidden=false;inp.addEventListener('input',function(){var q=inp.value.trim().toLowerCase();
list.querySelectorAll('[data-name]').forEach(function(r){r.hidden=q&&r.getAttribute('data-name').indexOf(q)<0;});});});
})();
</script>"""


def brand_style() -> str:
    """The belfry's accent per mode (branding.colors), as CSS variables; nothing when the belfry
    has no colours of its own (the theme's accent is used)."""
    from . import branding

    try:
        colors = branding.cached().get("colors") or {}
    except Exception:  # noqa: BLE001 — the theme's accent then
        return ""
    light, dark = colors.get("light") or {}, colors.get("dark") or {}
    vals = [light.get("accent"), light.get("on_accent"), dark.get("accent"), dark.get("on_accent")]
    if not all(isinstance(v, str) and HEX.match(v) for v in vals):
        return ""
    la, lo, da, do = vals
    return (
        f"<style>:root{{--brand:{la};--on-brand:{lo};--brand-knob:#ffffff}}"
        f"@media (prefers-color-scheme:dark){{:root{{--brand:{da};--on-brand:{do}}}}}</style>"
    )


# ── the parts ────────────────────────────────────────────────────────────────────────────────
def tone(text: str) -> str:
    """A steady colour class for a person's or an agent's initial."""
    return f"tone-{sum(ord(c) for c in (text or '?')) % 8}"


def initial(name: str) -> str:
    return E((name.strip()[:1] or "?").upper())


def cols(list_html: str, column_html: str = "") -> str:
    """The page: the list column, the open column (if any), the drawing behind."""
    return f'<div class="art" aria-hidden="true"></div><div class="lcol">{list_html}</div>{column_html}'


def list_head(title: str, sub: str = "", action: str = "") -> str:
    p = f'<p class="lsub">{sub}</p>' if sub else ""
    return f'<div class="lhead"><div><h1>{E(title)}</h1></div>{action}</div>{p}'


def add_button(href: str, label: str) -> str:
    return f'<a class="btn" href="{E(href)}">{svg(PLUS, 18)}{E(label)}</a>'


def plus_button(href: str, label: str) -> str:
    """The "+" alone at the top right of a list, as in the chat (UI-15); LABEL is its name for
    screen readers and its tooltip."""
    return (
        f'<a class="btn plus" href="{E(href)}" aria-label="{E(label)}" title="{E(label)}">'
        f"{svg(PLUS, 22)}</a>"
    )


def lrow(
    href: str,
    tile: str,
    title: str,
    sub: str = "",
    chip: str = "",
    current: bool = False,
    name: str = "",
) -> str:
    """One row of a list: its picture, title and line, a status, a chevron when it opens."""
    small = f"<small>{E(sub)}</small>" if sub else ""
    data = f' data-name="{E(name.lower())}"' if name else ""
    inner = f'{tile}<span class="tx"><b>{E(title)}</b>{small}</span>{chip}'
    if not href:
        return f'<div class="lrow"{data}>{inner}</div>'
    cur = ' aria-current="page"' if current else ""
    return (
        f'<a class="lrow" href="{E(href)}"{cur}{data}>{inner}'
        f'<span class="go">{svg(CHEV, 18)}</span></a>'
    )


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip-s{" " + kind if kind else ""}">{E(text)}</span>' if text else ""


def column(
    title: str,
    sub: str,
    body: str,
    *,
    close: str,
    back: str = "",
    foot: str = "",
    label: str = "",
) -> str:
    """The column to the right of a list: ‹ back to the list (static/panes.js slides it shut), or to
    the step before, then ✕ for the list; the title and its small caps line; its body; its footer."""
    shut = f'<a class="ib" href="{E(close)}" data-shut aria-label="{{}}">{{}}</a>'
    b = (
        f'<a class="ib" href="{E(back)}" aria-label="Back">{svg(BACK, 20)}</a>'
        if back
        else shut.format("Back", svg(BACK, 20))
    )
    x = shut.format("Close", svg(CLOSE, 20)) if back else ""
    s = f'<span class="sub">{E(sub)}</span>' if sub else ""
    f = f'<div class="cfoot">{foot}</div>' if foot else ""
    return (
        f'<section class="rcol" aria-label="{E(label or title)}"><div class="chead has-back">'
        f'{b}<div class="tt"><h2>{E(title)}</h2>{s}</div>{x}</div>'
        f'<div class="cbody">{body}</div>{f}</section>'
    )


def save_foot(form_id: str, label: str = "Save", busy: str = "Saving…", left: str = "") -> str:
    """The footer of a form with Save: the count of changes at the left (filled in by the
    script; Save stays off until something changed)."""
    start = left or f'<span class="count" data-count="{E(form_id)}" aria-live="polite"></span>'
    return (
        f'{start}<span class="end"><button class="btn" type="submit" form="{E(form_id)}" '
        f'data-save="{E(form_id)}" data-busy-label="{E(busy)}">{E(label)}</button></span>'
    )


def cap(text: str) -> str:
    return f'<h3 class="cap">{E(text)}</h3>'


def label(text: str, for_: str = "", optional: bool = False, right: str = "") -> str:
    opt = '<span class="opt">optional</span>' if optional else ""
    f = f' for="{E(for_)}"' if for_ else ""
    if right:
        return f'<div class="fl-row"><label class="fl"{f}>{E(text)}{opt}</label>{right}</div>'
    return f'<label class="fl"{f}>{E(text)}{opt}</label>'


def help_(text: str) -> str:
    return f'<p class="help">{E(text)}</p>' if text else ""


def error(text: str, id_: str = "") -> str:
    i = f' id="{E(id_)}"' if id_ else ""
    return f'<p class="ferr"{i} role="alert">{ERR_ICON}<span>{E(text)}</span></p>' if text else ""


def toggle(name: str, on: bool, label_: str, disabled: bool = False, value: str = "1") -> str:
    """The toggle, as a checkbox: works in a plain form."""
    return (
        f'<span class="tog"><input type="checkbox" role="switch" name="{E(name)}" value="{E(value)}"'
        f'{" checked" if on else ""}{" disabled" if disabled else ""} aria-label="{E(label_)}">'
        '<span class="tr"></span></span>'
    )


def swrow(title: str, sub: str, control: str) -> str:
    small = f"<small>{E(sub)}</small>" if sub else ""
    return f'<div class="swrow"><span><b>{E(title)}</b>{small}</span>{control}</div>'


def notes(msg: str, err: str) -> str:
    """The page's answer: fixed words chosen by the server (flash.py), never from the URL."""
    out = f'<p class="note-ok" role="status">{E(msg)}</p>' if msg else ""
    if err:
        out += f'<p class="note-bad" role="alert">{ERR_ICON}<span>{E(err)}</span></p>'
    return out


__all__ = ["STYLE", "SCRIPT", "TOKENS", "TOGGLE_STYLE", "brand_style", "cols", "column"]
