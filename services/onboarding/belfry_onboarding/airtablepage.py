"""``belfry.<domain>/plugins/airtable``: a member connects their own Airtable base (airtable.py,
docs/airtable.md §6). A column of the Plugins page (plugins.py), in four parts that keep the two
levels apart:

- **On this belfry**: an admin added the Airtable app (Apps). That makes it available and shares
  nothing: the belfry has no Airtable account of its own.
- **Your connection**: the member's own token and base (token "saved", its last 4 at most),
  "Sync now", "Disconnect". It works like an agent of theirs: for them, with their rights.
- **Members** (stewards only): one toggle, the members list with e-mail addresses.
- **Events to sync**: the events they host, a toggle each, and each one's last round.
- **What Airtable gets** and **What Airtable may do in your name**: the fields sent, what is
  never sent, and the one thing a change in Airtable does.

Every form carries the console's csrf; every answer is a fixed sentence chosen here (flash.py),
never text from the URL or from Airtable. Buttons and toggles lock while their action runs
(busy.js). The belfry without the Airtable app: 404.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import secrets as pysecrets
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import airtable, console, consoleui, flash, plugins
from .core import Services

log = logging.getLogger(__name__)
E = html.escape
PATH = "/plugins/airtable"
TITLE = "Airtable"

MSG = {
    "connected": "Connected. Turn on the events to keep in step.",
    "disconnected": "Disconnected. The tables stay in your base; the belfry no longer writes to them.",
    "on": "Turned on: the next round fills its rows.",
    "off": "Turned off: its rows are removed at the next round.",
    "synced": "Done: your base is in step.",
    "expired": "The form expired; try again.",
    "invalid": "Paste the token and the base (its id, app…, or its address).",
    "no_events": "Connect Airtable once you host an event.",
    "token_refused": "Airtable refused the token or the base: check the token's scopes and that "
    "the base is added to it.",
    "base_not_found": "Airtable has no such base for this token.",
    "airtable_unavailable": "Airtable did not answer. Try again.",
    "not_connected": "Connect an Airtable base first.",
    "unknown_event": "That is not an event you host.",
    "not_steward": "Only stewards send the members list.",
    "busy": "A round is running. Try again in a moment.",
    "failed": "That did not work. Try again.",
}

# what one row carries, in a person's words (the fields are airtable.FIELDS)
SENT = (
    "their name and their username on this belfry",
    "the ticket they asked for or hold",
    "their status: Pending, Approved, Declined, Going or Waitlist",
    "when they applied, and who decided",
    "their answer to the ticket's question",
)
MEMBER_SENT = (
    "their name and their e-mail address",
    "their username, their role, their member number and since when they are a member",
    "their profile: what they wrote about themself, their website, their picture's address",
)
NEVER = (
    "the e-mail address of someone who applied to an event",
    "events you turned off, and events you do not host",
    "messages, groups, payments and anything else of the belfry",
    "answers that are end-to-end encrypted: the belfry cannot read them itself",
)

STYLE = """<style>
.at ul.pts{margin:6px 0 0;padding-left:18px;font-size:14px;line-height:1.55}
.at ul.pts.no{color:var(--k-mut)}
.at form.swrow{margin:0}
.at .base b{font-size:15px}
</style>"""


def _when(ts: Any) -> str:
    if not ts:
        return ""
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%-d %b %Y, %H:%M UTC")


def _pts(items: tuple[str, ...], cls: str = "") -> str:
    lis = "".join(f"<li>{E(i)}</li>" for i in items)
    return f'<ul class="pts{" " + cls if cls else ""}">{lis}</ul>'


def _connect_form(csrf: str) -> str:
    ui = consoleui
    return f"""<form class="cform" method="post" action="{PATH}/connect" autocomplete="off">
<input type="hidden" name="csrf" value="{E(csrf)}">
{ui.label("Personal access token", "at-token")}
<input id="at-token" type="password" name="token" required autocomplete="off" spellcheck="false">
{ui.help_("Make one at airtable.com/create/tokens with the scopes data.records:read, data.records:write, schema.bases:read and schema.bases:write, and add only this base to it. Kept on the server, never shown again.")}
{ui.label("Base", "at-base")}
<input id="at-base" type="text" name="base" required autocomplete="off" spellcheck="false" placeholder="app… or the base's address">
{ui.help_("The base's id (it starts with app) or its address: only the id is kept.")}
<div class="actions"><button class="btn" type="submit" data-busy-label="Checking…">Connect</button></div></form>"""


def _belfry_part(svc: Services, who: dict[str, Any]) -> str:
    """The belfry's side: the app an admin added, which by itself shares nothing."""
    out = (
        '<p class="hint">An admin added Airtable to this belfry. That only makes it available: '
        "the belfry has no Airtable account of its own and sends nothing anywhere. Each member "
        "who hosts an event may connect one base of their own, below.</p>"
    )
    if who.get("admin"):
        n = len(airtable.store(svc).owners()) if airtable.own(svc) else 0
        count = (
            "No member has connected a base yet."
            if not n
            else f"{n} member{'s have' if n != 1 else ' has'} connected a base."
        )
        out += (
            f'<p class="hint">{E(count)} As an admin you see this count, never their bases, '
            'their tokens or their rows. Remove the app on <a href="/apps">Apps</a>: every '
            "connection then stops.</p>"
        )
    return out


def _sharing_part(
    name: str, events_on: int, people: int | None, members: dict[str, Any] | None = None
) -> str:
    """MEMBERS: the members list's state for a steward (airtable.status), None for anyone else."""
    ui = consoleui
    if events_on:
        now = f"Now: {events_on} event{'s' if events_on != 1 else ''}"
        if people is not None:
            now += f", {people} {'person' if people == 1 else 'people'}"
        now += "."
    else:
        now = "Now: nothing, no event is turned on."
    listed = ""
    if members is not None:
        r = members.get("last") or {}
        if not members.get("on"):
            mnow = "Now: off, no member's e-mail address is in your base."
        elif r.get("ok") and r.get("people") is not None:
            n = int(r["people"])
            mnow = f"Now: on, {n} member{'s' if n != 1 else ''} with their e-mail address."
        else:
            mnow = "Now: on."
        listed = (
            '<p class="hint">As a steward, if you turn on <strong>Members of the belfry</strong>: '
            "one row per member, as the Members page shows them to you. Guests, agents and "
            "testers are not listed.</p>"
            + _pts(MEMBER_SENT)
            + f'<p class="hint"><strong>{E(mnow)}</strong> This is the one place e-mail '
            "addresses go. The list is read-only there: a change made in Airtable is written "
            "over.</p>"
        )
    return (
        ui.cap("What Airtable gets")
        + '<p class="hint">For each event you turn on, one row per person who applied or holds '
        "a ticket: what you already see as a host.</p>"
        + _pts(SENT)
        + f'<p class="hint"><strong>{E(now)}</strong> Whoever can open your base at Airtable '
        "sees these rows: that is yours to manage there.</p>"
        + listed
        + '<p class="hint">Never sent:</p>'
        + _pts(NEVER, "no")
        + ui.cap("What Airtable may do in your name")
        + '<p class="hint">One thing: setting <strong>Status</strong> to Approved or Declined on '
        "a pending row decides for you, exactly as if you did it in the app, and is recorded as "
        f"“{E(name)} via Airtable”. Only for the events turned on, only while you host them. "
        "Any other change is put back, with the reason in the row's Sync note.</p>"
    )


def column_html(svc: Services, who: dict[str, Any], owner: str, msg: str, err: str) -> str:
    ui = consoleui
    name = who.get("name") or "you"
    note = ui.notes(msg, err)
    head = (
        '<p class="intro">Keep an Airtable base of your own in step with the events you host. '
        "It works like an agent of yours: it acts for you, with your rights as a host, on the "
        "events you pick.</p>"
    )
    top = note + head + ui.cap("On this belfry") + _belfry_part(svc, who)
    if not airtable.own(svc):
        return top + '<p class="hint">Airtable needs the belfry’s own register.</p>'
    mine = ui.cap("Your connection")
    if not owner:
        return top + mine + '<p class="hint">Airtable is for the belfry’s members.</p>'
    st = airtable.status(svc, owner)
    csrf = who["csrf"]
    hidden = f'<input type="hidden" name="csrf" value="{E(csrf)}">'
    steward = bool(st["members"]["allowed"])
    members = st["members"] if steward or st["members"]["on"] else None
    if not st["connected"]:
        if not st["events"] and not steward:
            body = '<p class="hint">You host no event yet. Once you do, connect a base here.</p>'
        else:
            body = (
                '<p class="hint">Not connected: nothing of yours goes to Airtable.</p>'
                + _connect_form(csrf)
            )
        return top + mine + body + _sharing_part(name, 0, None, members)
    base = st["base"] or {}
    tok = st["token"] or {}
    shown = f"Token saved, ending in {tok['last4']}" if tok.get("last4") else "Token saved"
    again = (
        f'<p class="bad">{E(airtable.RESULT["refused"])} Nothing is sent until you save a '
        f"token again.</p>{_connect_form(csrf)}"
        if st["refused"]
        else ""
    )
    last = f"Last round: {_when(st['round_at'])}." if st["round_at"] else "No round yet."
    conn = f"""<p class="base"><b>{E(base.get("name") or "Your Airtable base")}</b></p>
<p class="hint">{E(shown)} · {E(last)} A round runs every 2 minutes.</p>{again}
<div class="actions"><form class="inline" method="post" action="{PATH}/sync">{hidden}<button class="btn" type="submit" data-busy-label="Syncing…"{" disabled" if st["refused"] else ""}>Sync now</button></form>
<form class="inline" method="post" action="{PATH}/disconnect" onsubmit="return confirm('Disconnect this base? Its tables stay in Airtable; the belfry stops writing to them.')">{hidden}<button class="btn ghost" type="submit" data-busy-label="Disconnecting…">Disconnect</button></form></div>"""
    rows = ""
    events_on, people, counted = 0, 0, True
    for ev in st["events"]:
        r, on = ev["last"], ev["on"]
        if on:
            events_on += 1
            if r and r["ok"] and r.get("people") is not None:
                people += int(r["people"])
            else:
                counted = False
        if not on:
            sub = "Not in Airtable"
        elif not r:
            sub = "Waiting for the next round"
        else:
            sub = r["text"]
            if r["ok"] and r.get("people") is not None:
                sub += f" · {int(r['people'])} {'person' if r['people'] == 1 else 'people'}"
            sub = f"{_when(r['at'])} · {sub}"
        label = f"Sync {ev['title']}"
        rows += (
            f'<form method="post" action="{PATH}/event" class="swrow">{hidden}'
            f'<input type="hidden" name="d" value="{E(ev["d"])}">'
            f'<input type="hidden" name="on" value="{"0" if on else "1"}">'
            f"<span><b>{E(ev['title'])}</b><small>{E(sub)}</small></span>"
            f'<button class="sw" type="submit" role="switch" aria-checked="{"true" if on else "false"}" '
            f'aria-label="{E(label)}"><span class="tr"></span></button></form>'
        )
    evs = ui.cap("Events to sync") + (
        rows or '<p class="hint">You host no event now: nothing is sent.</p>'
    )
    mem = ""
    if members is not None:  # a steward, or someone who was one and still has it on
        r, on = members["last"], members["on"]
        if not on:
            sub = "Names, e-mail addresses, roles and profiles · not in Airtable"
        elif not r:
            sub = "Waiting for the next round"
        else:
            sub = r["text"]
            if r["ok"] and r.get("people") is not None:
                sub += f" · {int(r['people'])} member{'s' if r['people'] != 1 else ''}"
            sub = f"{_when(r['at'])} · {sub}"
        mem = (
            ui.cap("Members") + f'<form method="post" action="{PATH}/event" class="swrow">{hidden}'
            f'<input type="hidden" name="d" value="{E(airtable.MEMBERS_D)}">'
            f'<input type="hidden" name="on" value="{"0" if on else "1"}">'
            f"<span><b>Members of the belfry</b><small>{E(sub)}</small></span>"
            f'<button class="sw" type="submit" role="switch" aria-checked="{"true" if on else "false"}" '
            'aria-label="Sync the members of the belfry"><span class="tr"></span></button></form>'
            '<p class="hint">For stewards. It sends every member\'s e-mail address to your '
            "base: whoever can open the base at Airtable reads them.</p>"
        )
    share = _sharing_part(name, events_on, people if counted else None, members)
    return top + mine + conn + mem + evs + share


def page_html(svc: Services, who: dict[str, Any], owner: str, msg: str, err: str) -> str:
    body = column_html(svc, who, owner, msg, err)
    column = consoleui.column(
        TITLE, "Your own base", f'{STYLE}<div class="pl at">{body}</div>', close=plugins.PATH
    )
    return plugins._page(svc, who, TITLE, "airtable", column)


def register(app: FastAPI) -> None:
    from .holder_invites import ApiError

    def svc(request: Request) -> Services:
        return request.app.state.services

    async def who(request: Request) -> dict[str, Any] | None:
        s = svc(request)
        sess = console.read_session(s, request.cookies.get(console.COOKIE))
        return await run_in_threadpool(console.viewer, s, sess) if sess else None

    def back(request: Request, msg: str = "", err: str = "") -> RedirectResponse:
        return flash.redirect(svc(request), PATH, MSG.get(msg, ""), MSG.get(err, ""))

    def missing(me: dict[str, Any] | None) -> HTMLResponse:
        body = "<h1>Not found</h1><p>There is no such page here.</p>"
        return HTMLResponse(console.frame("Not found", PATH, me, body), status_code=404)

    @app.get("/console/plugins/airtable", response_class=HTMLResponse)
    async def airtable_page(request: Request):
        s = svc(request)
        me = await who(request)
        if not await run_in_threadpool(airtable.available, s):
            return missing(me)
        if me is None:
            return RedirectResponse(f"/login?to={PATH}", status_code=303)
        owner = await run_in_threadpool(airtable.key_of_partner, s, int(me["partner"]))
        msg, err = flash.peek(request, s)
        out = await run_in_threadpool(page_html, s, me, owner, msg, err)
        return flash.clear(HTMLResponse(out, headers={"Cache-Control": "no-store"}), request)

    @app.get("/console/airtable")
    async def airtable_moved(request: Request):
        """Where the page was in its first days."""
        if not await run_in_threadpool(airtable.available, svc(request)):
            return missing(await who(request))
        return RedirectResponse(PATH, status_code=303)

    async def member_form(request: Request) -> tuple[str, Any, Any]:
        """(the member's key or "", the form, a 404 when the app is off)."""
        s = svc(request)
        if not await run_in_threadpool(airtable.available, s):
            return "", None, missing(await who(request))
        form = await request.form()
        me = await who(request)
        if me is None or not pysecrets.compare_digest(
            str(form.get("csrf") or ""), me["csrf"] or "x"
        ):
            return "", form, None
        owner = await run_in_threadpool(airtable.key_of_partner, s, int(me["partner"]))
        return owner, form, None

    async def act(request: Request, fn: Any, done: str, *args: Any) -> Any:
        owner, form, off = await member_form(request)
        if off is not None:
            return off
        if not owner:
            return back(request, err="expired")
        s = svc(request)
        try:
            await run_in_threadpool(airtable.check, s, owner)
            await run_in_threadpool(fn, s, owner, *[a(form) for a in args])
        except ApiError as exc:
            return back(request, err=exc.error if exc.error in MSG else "failed")
        return back(request, msg=done(form) if callable(done) else done)

    @app.post("/console/plugins/airtable/connect")
    async def airtable_connect(request: Request):
        return await act(
            request,
            airtable.connect,
            "connected",
            lambda f: str(f.get("token") or ""),
            lambda f: str(f.get("base") or ""),
        )

    @app.post("/console/plugins/airtable/disconnect")
    async def airtable_disconnect(request: Request):
        return await act(request, airtable.disconnect, "disconnected")

    @app.post("/console/plugins/airtable/event")
    async def airtable_event(request: Request):
        return await act(
            request,
            airtable.switch,
            lambda f: "on" if f.get("on") == "1" else "off",
            lambda f: str(f.get("d") or ""),
            lambda f: f.get("on") == "1",
        )

    @app.post("/console/plugins/airtable/sync")
    async def airtable_sync(request: Request):
        return await act(request, airtable.sync_now, "synced")


__all__ = ["register", "page_html"]
