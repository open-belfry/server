"""SRV-70: every system mail the belfry sends is kept for its admins, across restarts, with a
bounded retention; the console's Mail page and JSON endpoint show it to admins only, and never
a code, a link, a subject or a body."""

# ruff: noqa: F811
from __future__ import annotations

import json
from types import SimpleNamespace

from belfry_onboarding import mailer, mailmonitor

from .test_console import (  # noqa: F401 — fixtures
    CONSOLE,
    belfry,
    make_admin,
    member,
    sign_in,
    web,
)
from .test_maildebug import Server, smtp  # noqa: F401 — the fake provider and its fixture

TO = "ana.person@example.org"
OTHER = "bo.someone@example.net"


def conf(folder, host="smtp.lettermint.co", sender="belfry@commons.example"):
    return SimpleNamespace(
        community_name="Commons",
        mail_from=sender,
        nip05_domain="commons.example",
        smtp_host=host,
        smtp_port=587,
        smtp_encryption="starttls",
        smtp_user="lettermint",
        smtp_password="lm_token_1234567890",
        setup_dir=str(folder),
    )


def outcome(kind="system", result="sent", text="Message accepted", code=250, stage="data"):
    return {
        "kind": kind,
        "host": "smtp.lettermint.co",
        "result": result,
        "stage": stage,
        "code": code,
        "text": text,
    }


# ── the store ───────────────────────────────────────────────────────────────────────────────
def test_an_accepted_a_refused_and_an_unreachable_mail_are_kept(smtp, tmp_path):
    s = conf(tmp_path)
    assert mailer.Mailer(s).send(TO, "123456 is your code", ["Your code: 123456"], kind="code")
    smtp.rcpt = {OTHER: (550, f"Recipient {OTHER} not in team".encode())}
    assert not mailer.Mailer(s).send(OTHER, "Hello", ["Hi"], kind="system")
    smtp.connect = ConnectionRefusedError(111, "refused")
    assert not mailer.Mailer(s).send("cy@example.com", "Hello", ["Hi"])
    rows = mailmonitor.entries(s)
    assert [r["state"] for r in rows] == ["unreachable", "refused", "accepted"]
    assert rows[0]["error"] == "it refused the connection" and rows[0]["reply"] == ""
    assert rows[1]["recipient"] == OTHER and rows[1]["kind"] == "system"
    assert rows[1]["code"] == 550 and rows[1]["reply"].startswith("Recipient b")
    assert OTHER not in rows[1]["reply"]
    assert rows[2]["kind"] == "code" and rows[2]["provider"] == "smtp.lettermint.co"
    assert rows[2]["reply"] == "Message accepted for delivery id=abc123"


def test_a_delivery_state_is_kept_when_a_provider_gives_one(tmp_path):
    s = conf(tmp_path)
    mailmonitor.record(s, [TO], {**outcome(), "delivery": "queued"})
    row = mailmonitor.entries(s)[0]
    assert row["state"] == "accepted" and row["delivery"] == "queued"


def test_the_rows_survive_a_restart(smtp, tmp_path):
    s = conf(tmp_path)
    assert mailer.Mailer(s).send(TO, "Hello", ["Hi"])
    mailmonitor.forget()  # a restart: nothing in memory
    rows = mailmonitor.entries(conf(tmp_path))
    assert len(rows) == 1
    assert rows[0]["recipient"] == TO and rows[0]["state"] == "accepted"
    assert rows[0]["at"] > 0


def test_a_code_a_link_and_a_body_are_never_kept(smtp, tmp_path):
    s = conf(tmp_path)
    link = "https://belfry.test/t/secret-token"
    assert mailer.Mailer(s).send(
        TO,
        "123456 is your code",
        ["Your code: 123456", f"Open {link}"],
        button=(link, "Sign in"),
        kind="code",
    )
    raw = (tmp_path / mailmonitor.FILE).read_text()
    rows = mailmonitor.entries(s)
    assert rows and rows[0]["state"] == "accepted"
    for secret in ("123456", "secret-token", "is your code", "Your code", link):
        assert secret not in raw
        assert secret not in json.dumps(rows)


def test_rows_are_bounded_and_forgotten(monkeypatch, tmp_path):
    s = conf(tmp_path)
    clock = [1_700_000_000.0]
    monkeypatch.setattr(mailmonitor.time, "time", lambda: clock[0])
    for i in range(mailmonitor.KEEP + 10):
        clock[0] += 1
        mailmonitor.record(s, [f"p{i}@example.org"], outcome())
    rows = mailmonitor.entries(s)
    assert len(rows) == mailmonitor.KEEP
    assert rows[0]["recipient"] == f"p{mailmonitor.KEEP + 9}@example.org"
    assert all(r["recipient"] != "p0@example.org" for r in rows)
    kept = json.loads((tmp_path / mailmonitor.FILE).read_text())["entries"]
    assert len(kept) == mailmonitor.KEEP
    clock[0] += mailmonitor.MAX_AGE + 1
    assert mailmonitor.entries(s) == []


def test_rows_stay_visible_when_the_folder_cannot_be_written(monkeypatch, tmp_path):
    s = conf(tmp_path)
    mailmonitor.record(s, [TO], outcome())

    def broken(path, rows):
        raise OSError("read-only")

    monkeypatch.setattr(mailmonitor, "_write", broken)
    mailmonitor.record(s, [OTHER], outcome())
    assert [r["recipient"] for r in mailmonitor.entries(s)] == [OTHER, TO]
    monkeypatch.undo()
    mailmonitor.record(s, ["cy@example.com"], outcome())
    assert [r["recipient"] for r in mailmonitor.entries(s)] == ["cy@example.com", OTHER, TO]


def test_filters_recipient_kind_and_state(tmp_path):
    s = conf(tmp_path)
    mailmonitor.record(s, [TO], outcome(kind="code"))
    mailmonitor.record(s, [OTHER], outcome(kind="system", result="refused", text="550 no"))
    mailmonitor.record(
        s, [TO], outcome(kind="digest", result="failed", text="it did not answer in time", code=0)
    )
    assert [r["state"] for r in mailmonitor.entries(s)] == [
        "unreachable",
        "refused",
        "accepted",
    ]
    assert len(mailmonitor.entries(s, recipient="ANA")) == 2
    assert len(mailmonitor.entries(s, recipient="ana.person@example.org")) == 2
    assert [r["kind"] for r in mailmonitor.entries(s, kind="code")] == ["code"]
    assert [r["state"] for r in mailmonitor.entries(s, state="refused")] == ["refused"]
    both = mailmonitor.entries(s, recipient="ana", kind="digest", state="unreachable")
    assert len(both) == 1 and both[0]["recipient"] == TO


# ── the console: admins only, and the same rows ────────────────────────────────────────────
def test_the_mail_page_and_json_are_for_admins_only(web, belfry, odoo, authentik):
    alice = member(odoo, "Alice")
    sign_in(web, belfry, alice)
    page = web.get("/mail", headers=CONSOLE)
    assert page.status_code == 403 and "Only the belfry's admins" in page.text
    assert 'href="/mail"' not in page.text.split('<aside class="side"', 1)[-1]
    refused = web.get("/mail.json", headers=CONSOLE)
    assert refused.status_code == 403 and "entries" not in refused.json()
    make_admin(authentik, "alice@example.org")
    page = web.get("/mail", headers=CONSOLE)
    assert page.status_code == 200
    assert 'class="page klist"' in page.text  # UI-96, UI-105: the header stays, the list scrolls
    assert web.get("/mail.json", headers=CONSOLE).json() == {"entries": []}


def test_a_visitor_is_sent_to_sign_in(web, belfry):
    r = web.get("/mail", headers=CONSOLE, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_the_console_shows_and_filters_the_rows_without_a_code(
    web, belfry, odoo, authentik, tmp_path, smtp
):
    alice = member(odoo, "Alice")
    sign_in(web, belfry, alice)
    make_admin(authentik, "alice@example.org")
    s = belfry.settings
    s.setup_dir = str(tmp_path)
    s.smtp_host, s.smtp_port, s.smtp_encryption = "smtp.lettermint.co", 587, "starttls"
    s.smtp_user, s.smtp_password = "lettermint", "lm_token_1234567890"
    s.mail_from = "belfry@belfry.test"
    link = "https://belfry.test/t/secret-token"
    assert mailer.Mailer(s).send(
        TO, "123456 is your code", ["Your code: 123456", f"Open {link}"], kind="code"
    )
    mailmonitor.record(
        s, [OTHER], outcome(kind="system", result="refused", text="550 <script>bad</script>")
    )
    page = web.get("/mail", headers=CONSOLE)
    assert page.status_code == 200
    assert TO in page.text and OTHER in page.text
    assert "&lt;script&gt;bad&lt;/script&gt;" in page.text
    assert "<script>bad</script>" not in page.text
    assert "textContent" in page.text  # the refresh writes each answer as text, never as HTML
    for secret in ("123456", "secret-token"):
        assert secret not in page.text
    accepted = web.get("/mail?state=accepted", headers=CONSOLE)
    assert accepted.status_code == 200 and TO in accepted.text and OTHER not in accepted.text
    r = web.get("/mail.json", headers=CONSOLE)
    data = r.json()["entries"]
    assert [x["state"] for x in data] == ["refused", "accepted"]
    for secret in ("123456", "secret-token"):
        assert secret not in r.text
    assert web.get("/mail.json?state=accepted", headers=CONSOLE).json()["entries"][0][
        "recipient"
    ] == TO
    assert web.get("/mail.json?kind=system", headers=CONSOLE).json()["entries"][0][
        "recipient"
    ] == OTHER
    assert web.get("/mail.json?recipient=ana", headers=CONSOLE).json()["entries"][0][
        "recipient"
    ] == TO
