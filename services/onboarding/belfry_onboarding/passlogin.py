"""The belfry's own sign-in on ``pass.<domain>/me/login``: e-mail address, then a 6-digit code.

The same steps and look as ``belfry.<domain>/connect`` (connect.py), so a member sees one sign-in
everywhere: the code comes from Odoo (``belfry.key.code``), bound to a throwaway key of this
sign-in. Once the code is right, the browser gets the pass page's session (mypass.SESSION_COOKIE)
and goes on to where the sign-in started (``belfry_pass_next``: the pass, a drop box).

The drop boxes' own host (dropbox.<domain>, drops.py) has this page too, at its ``/me/login``: a
sign-in there makes a session of that host only (the claim ``host``), and goes back to the drop
box it started from.

So has belfry.<domain> (console.py, docs/pass-sign-in.md): ``belfry.<domain>/login`` leads to
``belfry.<domain>/me/login``, and a sign-in there makes the session of belfry.<domain>
(``belfry_console``) at once, with no visit to pass.<domain>. The page on pass.<domain> then
only serves what still lives there (the steward's page, a drop box of a belfry without the
drop boxes' host); opened for anything else it sends the browser to belfry.<domain>/login.

The Open Source Village look keeps authentik's login (with the Village pass from an EUDI wallet):
``own()`` is false there.

A drop box starts it with the address already typed (``start_with_email``): the code is on its
way when the page opens.
"""

from __future__ import annotations

import hmac
import html
import secrets
import threading
import time
import urllib.parse
from typing import Any

from coincurve import PrivateKey
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import claim, connect, mailer, mailproviders, mypass, passkeys, setup, theme
from .connect import ConnectError
from .core import Services

E = html.escape

COOKIE = "belfry_login"
NEXT = "belfry_pass_next"
SECONDS = 1800
TARGETS = ("/me/console?", "/drop/", "/steward/login")

_lock = threading.Lock()
FLOWS: dict[str, dict[str, Any]] = {}


def own(svc: Services) -> bool:
    """This belfry signs in with its own page (PASS_SIGNIN=belfry), not Authentik's."""
    return (svc.settings.pass_signin or "belfry").strip().lower() != "authentik"


def on_console(request: Request) -> bool:
    """This sign-in is belfry.<domain>'s own (console.signs_in_here), on that host."""
    from . import console

    settings = request.app.state.services.settings
    return console.signs_in_here(settings) and console.on_host(request)


def own_origin(request: Request) -> str:
    """The origin this host's sign-in page is served from: the only one its steps take."""
    from . import console, drops, membersite

    settings = request.app.state.services.settings
    if drops.on_host(request):
        return mypass._origin(drops.home(settings))
    if membersite.on_host(request):
        return mypass._origin(membersite.home(settings))
    if on_console(request):
        return mypass._origin(console.console_url(settings))
    return mypass._origin(settings.public_url)


def target(request: Request) -> str:
    from . import console, drops, membersite

    after = request.cookies.get(NEXT) or ""
    if drops.on_host(request):  # dropbox.<domain> has the drop boxes and nothing else
        return after if drops.AFTER.match(after) else "/"
    if membersite.on_host(request):  # members.<domain>: the page asked for, a plain path
        return membersite.after(request)
    if on_console(request):  # a page of belfry.<domain>, as /login?to= kept it
        return console.after_sign_in(request)
    return after if after.startswith(TARGETS) else "/me"


def moved(request: Request) -> Response | None:
    """GET /me/login on a host whose sign-in moved to belfry.<domain>: the redirect there, else
    None (the page is served here). It stays here on belfry.<domain> and dropbox.<domain>
    themselves, and on pass.<domain> for what still lives there and signs in with its session:
    the steward's page and, on a belfry without the drop boxes' host, a drop box."""
    from fastapi.responses import RedirectResponse

    from . import console, drops, membersite

    settings = request.app.state.services.settings
    if (
        not console.signs_in_here(settings)
        or console.on_host(request)
        or drops.on_host(request)
        or membersite.on_host(request)
    ):
        return None
    after = request.cookies.get(NEXT) or ""
    if after.startswith(("/drop/", "/steward/login")):
        return None
    query = urllib.parse.urlencode({"to": console.after_sign_in(request)})
    response = RedirectResponse(f"{console.console_url(settings)}/login?{query}", status_code=302)
    response.delete_cookie(NEXT, path="/me")
    return response


def flow_origin(request: Request) -> str:
    """Where a sign-in lives: the origin of the host its page was served on, with the name the
    browser asked for. A flow is stamped with it when it is made and is a flow there only: one
    started on members.<domain> (which also takes a former member) is none on belfry.<domain>,
    pass.<domain> or dropbox.<domain>, and the other way round."""
    return f"{own_origin(request)}|{request.headers.get('host', '').strip().lower()}"


def new_flow(origin: str = "") -> dict[str, Any]:
    """ORIGIN: ``flow_origin`` of the request that makes it ("" only for a page built outside
    a request: such a flow passes no step)."""
    with _lock:
        now = time.time()
        for k in [k for k, v in FLOWS.items() if v["at"] < now - SECONDS]:
            del FLOWS[k]
        fid = secrets.token_urlsafe(24)
        FLOWS[fid] = {
            "id": fid,
            "csrf": secrets.token_urlsafe(24),
            "session": PrivateKey().public_key_xonly.format().hex(),
            "at": now,
            "origin": origin,
        }
        return FLOWS[fid]


def flow_of(fid: str, origin: str, csrf: str | None = None) -> dict[str, Any] | None:
    """The live flow FID of the host ORIGIN (``flow_origin``); None for one made elsewhere."""
    with _lock:
        f = FLOWS.get(fid or "")
    if not f or f["at"] < time.time() - SECONDS:
        return None
    if not origin or not hmac.compare_digest(str(f.get("origin") or ""), origin):
        return None
    if csrf is not None and not hmac.compare_digest(csrf, f["csrf"]):
        return None
    return f


def set_flow(response: Response, svc: Services, f: dict[str, Any]) -> None:
    response.set_cookie(
        COOKIE,
        f["id"],
        max_age=SECONDS,
        httponly=True,
        secure=mypass._secure(svc),
        samesite="lax",
        path="/me",
    )


def start_with_email(svc: Services, email: str, origin: str) -> dict[str, Any]:
    """A new sign-in whose code is already sent (raises ConnectError with a message to show).
    ORIGIN: ``flow_origin`` of the request, the host whose sign-in page will ask for the code."""
    f = new_flow(origin)
    connect.send_code(svc, f, email)
    return f


def page(svc: Services, f: dict[str, Any], note: str = "", passkey: bool = True) -> str:
    """NOTE: one fixed line under the title (the members' pages say whom they are for).
    PASSKEY: whether the page offers one (never on the members' pages: that host serves
    scripts an admin published, so it is no place a passkey may be used from)."""
    domain = svc.settings.nip05_domain
    name = theme.current().name
    pending = f.get("pending")
    boxes = "".join(
        ('<span class="sep"></span>' if i == 3 else "")
        + f'<input type="text" inputmode="numeric" pattern="[0-9]*" aria-label="Digit {i + 1}"'
        + (' autocomplete="one-time-code"' if i == 0 else ' autocomplete="off"')
        + ">"
        for i in range(6)
    )
    to = E(pending["email"]) if pending else ""
    sender = mailer.shown_sender(svc.settings)
    return f"""<div class="card wiz" id="wiz" data-base="/me/login" data-flow="{E(f["id"])}" data-csrf="{E(f["csrf"])}" data-start="{"code" if pending else "email"}">
<section data-step="email" hidden>
<h1>Sign in to {E(name)}</h1>
{f"<p><strong>{E(note)}</strong></p>" if note else ""}<p class="muted">With your {E(domain)} account. No password: we e-mail you a code.</p>
<form novalidate><label for="c-mail" style="font-weight:500;font-size:14px;display:block;margin-bottom:8px">E-mail</label>
<input id="c-mail" type="email" name="email" autocomplete="email" placeholder="you@example.org" value="{to}">
<p class="err" role="alert"></p><div class="actions"><button class="btn full" type="submit">Continue</button></div></form>
{connect.PASSKEY_BUTTON if passkey else ""}
<a href="#" class="quiet center" data-go="other">Other ways to sign in</a></section>

<section data-step="code" hidden>
<h1>Check your inbox</h1>
<p class="muted">Type the 6-digit code we sent to <strong class="to">{to}</strong>.{mailproviders.sentence(sender)}</p>
<form novalidate><div class="otp">{boxes}</div><p class="err" role="alert"></p>
<div class="actions"><button class="btn" type="submit">Verify</button></div></form>
<div class="rows"><button type="button" class="quiet" data-again>Send a new code</button>
{mailproviders.button(sender, pending["email"] if pending else "")}
<a href="#" class="quiet" data-go="email">Use another e-mail</a></div></section>

<section data-step="other" hidden>
<a href="#" class="quiet" data-go="email">‹ Back to e-mail</a>
<h1 style="margin-top:16px">Other ways to sign in</h1>
<p class="muted">Not on this sign-in page yet. For now, use your e-mail address.</p>
<div class="opt"><span>Membership pass<small>From your EU digital wallet</small></span></div>
<div class="opt"><span>Nostr signer<small>A browser extension or a bunker:// link</small></span></div>
</section>
</div>{connect.JS}"""


def shell(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        theme.frame(
            "Sign in", setup.WIZARD_STYLE + connect.STYLE + body, claim.TEST_NOTICE, bare=True
        ),
        status_code=status,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def login_page(request: Request) -> HTMLResponse:
    services: Services = request.app.state.services
    from . import membersite

    origin = flow_origin(request)
    f = flow_of(request.cookies.get(COOKIE, ""), origin) or new_flow(origin)
    members = membersite.on_host(request)
    note = membersite.SIGN_IN_NOTE if members else ""
    response = shell(page(services, f, note, passkey=not members))
    set_flow(response, services, f)
    return response


def register(app: FastAPI) -> None:
    def svc(request: Request) -> Services:
        return request.app.state.services

    async def body_of(request: Request) -> tuple[dict[str, Any], dict[str, Any]]:
        origin = request.headers.get("origin")
        if origin and origin != own_origin(request):
            raise ConnectError(403, "Wrong origin.")
        try:
            body = await request.json()
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        # a flow is one of the host it was made on (flow_origin): made elsewhere, it is none
        f = flow_of(
            request.cookies.get(COOKIE, ""), flow_origin(request), str(body.get("csrf", ""))
        )
        if f is None or f["id"] != str(body.get("flow", "")):
            raise ConnectError(410, "This sign-in expired. Reload the page and start again.")
        return f, body

    def fail(exc: ConnectError) -> JSONResponse:
        return JSONResponse({"message": exc.message}, status_code=exc.status)

    @app.post("/me/login/send")
    async def login_send(request: Request):
        try:
            f, body = await body_of(request)
            email = str(body.get("email", ""))[:254]
            from . import membersite

            if membersite.on_host(request):
                # also someone whose passes have all ended; and one answer whoever asks
                sent = await run_in_threadpool(membersite.send_code, svc(request), f, email)
            else:
                sent = await run_in_threadpool(connect.send_code, svc(request), f, email)
            return JSONResponse(sent)
        except ConnectError as exc:
            return fail(exc)

    def no_passkey_here(request: Request) -> None:
        from . import membersite

        if membersite.on_host(request):  # code sign-in only there (passkeys.origins)
            raise ConnectError(404, "Not found.")

    @app.post("/me/login/passkey/options")
    async def login_passkey_options(request: Request):
        try:
            no_passkey_here(request)
            f, _ = await body_of(request)
            return JSONResponse(
                await run_in_threadpool(passkeys.sign_in_options, svc(request), "me:" + f["id"])
            )
        except passkeys.PasskeyError as exc:
            return JSONResponse({"message": exc.message, "error": exc.code}, status_code=exc.status)
        except ConnectError as exc:
            return fail(exc)

    @app.post("/me/login/passkey/verify")
    async def login_passkey_verify(request: Request):
        services = svc(request)
        try:
            no_passkey_here(request)
            f, body = await body_of(request)
            partner = await run_in_threadpool(
                passkeys.authenticate, services, "in:me:" + f["id"], body.get("credential")
            )
            member = await run_in_threadpool(passkeys.member_of_partner, services, partner)
            if member is None:
                raise ConnectError(409, "This passkey's account has no active membership here.")
        except passkeys.PasskeyError as exc:
            return JSONResponse({"message": exc.message, "error": exc.code}, status_code=exc.status)
        except ConnectError as exc:
            return fail(exc)
        return await signed_in(request, services, f, member)

    @app.post("/me/login/verify")
    async def login_verify(request: Request):
        services = svc(request)
        try:
            f, body = await body_of(request)
            code = "".join(c for c in str(body.get("code", "")) if c.isdigit())[:6]
            from . import membersite

            check = membersite.verify_code if membersite.on_host(request) else connect.verify_code
            member = await run_in_threadpool(check, services, f, code)
        except ConnectError as exc:
            return fail(exc)
        return await signed_in(request, services, f, member)

    async def signed_in(
        request: Request, services: Services, f: dict[str, Any], member: dict[str, Any]
    ) -> JSONResponse:
        from . import apps, console, drops, membersite

        with _lock:
            FLOWS.pop(f["id"], None)
        if not membersite.on_host(request):
            # everywhere but on the members' pages a sign-in is for who may sign in today (an
            # active pass, an admin), asked again now whatever the flow says: a flow made for
            # someone whose passes have ended must never end in a session of another host
            found = await run_in_threadpool(apps.signin_member, services, member.get("email") or "")
            if found is None:  # (not compared by contact: a buyer's first sign-in may
                # have moved their pass to the account that already had the address)
                return fail(
                    ConnectError(409, "This address does not belong to a member's account.")
                )

        if on_console(request):  # belfry.<domain>: its own session, nothing of pass.<domain>
            response = JSONResponse({"next": "in", "to": target(request)})
            console.start_session(request, response, member["partner"])
            response.delete_cookie(COOKIE, path="/me")
            response.delete_cookie(NEXT, path="/me")
            return response
        days = services.settings.pass_page_session_days
        claims = {"kind": "session", "partner": member["partner"]}
        if drops.on_host(request):  # a session of dropbox.<domain> is one there only
            claims["host"] = drops.HOST_CLAIM
        elif membersite.on_host(request):  # and one of members.<domain> is one there only
            claims["host"] = membersite.HOST_CLAIM
            claims["sid"] = membersite.new_session_id()  # so signing out ends it on the server
        response = JSONResponse({"next": "in", "to": target(request)})
        response.set_cookie(
            mypass.SESSION_COOKIE,
            mypass._sign(services, claims, days * 86400),
            max_age=days * 86400,
            httponly=True,
            secure=mypass._secure(services),
            samesite="lax",
            path="/",
        )
        response.delete_cookie(COOKIE, path="/me")
        response.delete_cookie(NEXT, path="/me")
        return response
