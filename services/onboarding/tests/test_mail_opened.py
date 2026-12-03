"""E-mail "opened" (mailopened.py, docs/receipts.md §4): one copy per recipient with its own
picture, the endpoint that answers it, and the opened report (kind 8577)."""

# ruff: noqa: F811 — the fixtures m, inbox and m3 come from test_mail and test_mail_enc
from __future__ import annotations

import email
import email.policy
import hashlib
import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import followers, mail, mailopened
from belfry_onboarding.app import create_app
from belfry_onboarding.nip46check import conversation_key, nip44_decrypt
from belfry_onboarding.register import Register

from .conftest import odoo_only
from .test_mail import ANA, ANA_PUB, BELFRY_PUB, dsn_of, inbox, m  # noqa: F401 — fixtures
from .test_mail_enc import DEV_PUB, device_list, m3  # noqa: F401
from .test_mail_enc import outgoing as encrypted_wrap

HOST = {"Host": "belfry.belfry.test"}
IMG = re.compile(
    r'<img src="https://belfry\.belfry\.test/o/([0-9a-f]{32})\.gif" width="1" height="1" alt="">'
)
HTML = "<html><body><p>Thanks, café!</p></body></html>"
PDF = b"%PDF-1.4 not really\n" + bytes(range(256))


def mime(
    frm="Ana <ana@belfry.test>",
    to="bob@example.org, Cleo <cleo@example.org>",
    html: str | None = HTML,
    cte="quoted-printable",
    charset="utf-8",
    attach=True,
) -> str:
    """What the apps send: text + HTML (and a file), as a string for the 1301's content."""
    msg = email.message.EmailMessage(policy=email.policy.SMTP)
    msg["From"] = frm
    msg["To"] = to
    msg["Cc"] = "dan@example.org"
    msg["Subject"] = "Re: Hello"
    msg["Message-ID"] = "<out1@belfry.test>"
    msg["Date"] = "Mon, 30 Nov 2026 10:00:00 +0000"
    msg.set_content("Thanks, café!\n", charset="utf-8", cte="quoted-printable")
    if html is not None:
        msg.add_alternative(html, subtype="html", charset=charset, cte=cte)
    if attach:
        msg.add_attachment(PDF, maintype="application", subtype="pdf", filename="a.pdf")
    return msg.as_bytes().decode("utf-8")


RCPTS = ("bob@example.org", "cleo@example.org", "dan@example.org", "spy@example.org")


def wrap(raw: str, email_id="e1", frm="ana@belfry.test", rcpts=RCPTS, extra=()):
    rumor = {
        "kind": 1301,
        "pubkey": ANA_PUB,
        "created_at": int(time.time()),
        "content": raw,
        "tags": [
            ["email-id", email_id],
            ["mail-from", frm],
            *[["rcpt-to", r] for r in rcpts],
            *extra,
        ],
    }
    return mail.gift_wrap(ANA.secret, rumor, BELFRY_PUB)


@pytest.fixture
def mo(m, tmp_path, monkeypatch):
    """The belfry's own register (the tokens' table lives there) and its own host."""
    m.settings.console_url = "https://belfry.belfry.test"
    m.odoo = Register(tmp_path / "register.sqlite", m.settings)
    sent: list[tuple[str, list[str], bytes]] = []
    monkeypatch.setattr(
        mail,
        "smtp_send",
        lambda svc, frm, rcpts, data: sent.append((frm, rcpts, data)) or (250, "OK"),
    )
    m.sent = sent
    return m


def rows(svc) -> list[dict]:
    reg = svc.odoo
    got = reg._db.execute(f"SELECT {reg.MAIL_OPEN_FIELDS} FROM mail_opens ORDER BY rowid")
    return reg._mail_open_rows(got.fetchall())


def parts(data: bytes):
    msg = email.message_from_bytes(data, policy=email.policy.default)
    return msg, {p.get_content_type(): p for p in msg.walk() if not p.is_multipart()}


def opened_of(svc, email_id, secret=ANA.secret) -> list[dict]:
    out = []
    for e in svc.relay.events:
        if e["kind"] == 8577 and ["r", email_id] in e["tags"]:
            assert e["pubkey"] == BELFRY_PUB and not any(t[0] == "p" for t in e["tags"])
            temp = mail.tag(e, "ephemeral-pubkey")
            out.append(
                json.loads(
                    nip44_decrypt(conversation_key(secret, bytes.fromhex(temp)), e["content"])
                )
            )
    return out


# ── the copies ──────────────────────────────────────────────────────────────────────────────
def test_each_recipient_gets_a_copy_with_a_picture_of_its_own(mo):
    raw = mime()
    mail.handle_wrap(mo, wrap(raw))
    assert [(frm, rcpts) for frm, rcpts, _ in mo.sent] == [
        ("ana@belfry.test", [r]) for r in RCPTS
    ]  # To, Cc and the envelope-only (Bcc) recipient alike
    tokens = []
    before, before_parts = parts(raw.encode())
    for _, _, data in mo.sent:
        msg, got = parts(data)
        html = got["text/html"].get_content()
        [token] = IMG.findall(html)
        tokens.append(token)
        # just before </body>, the rest of the HTML as it was (the é too)
        assert re.sub(r"\s+", "", IMG.sub("", html)) == re.sub(r"\s+", "", HTML)
        assert re.search(r'alt="">\s*</body></html>\s*$', html)
        # the headers, the plain text and the file are the sender's
        for h in ("From", "To", "Cc", "Subject", "Message-ID", "Date"):
            assert str(msg[h]) == str(before[h])
        assert msg["Bcc"] is None
        assert msg.get_content_type() == before.get_content_type() == "multipart/mixed"
        assert [p.get_content_type() for p in msg.walk()] == [
            p.get_content_type() for p in before.walk()
        ]
        assert got["text/plain"].as_bytes() == before_parts["text/plain"].as_bytes()
        assert got["application/pdf"].as_bytes() == before_parts["application/pdf"].as_bytes()
        assert got["application/pdf"].get_content() == PDF
        assert "<img" not in got["text/plain"].get_content()
        # the HTML part keeps its charset and its transfer encoding
        assert got["text/html"]["Content-Transfer-Encoding"] == "quoted-printable"
        assert got["text/html"].get_content_charset() == "utf-8"
    assert len(set(tokens)) == len(RCPTS)
    # kept: the hash of each token, never the token
    kept = rows(mo)
    assert [r["recipient"] for r in kept] == list(RCPTS)
    assert [r["hash"] for r in kept] == [hashlib.sha256(t.encode()).hexdigest() for t in tokens]
    assert all(
        r["sender"] == ANA_PUB and r["email_id"] == "e1" and r["lb"] == "" and not r["opened_at"]
        for r in kept
    )
    dump = "\n".join(mo.odoo._db.iterdump())
    assert not any(t in dump for t in tokens)
    # one delivery report for the e-mail, as before
    report = dsn_of(mo, "e1")
    assert report["status"] == "delivered" and report["recipient"] == ", ".join(RCPTS)
    mail.handle_wrap(mo, wrap(raw))  # the relay sends the wrap again: nothing leaves twice
    assert len(mo.sent) == len(RCPTS) and len(rows(mo)) == len(RCPTS)


@pytest.mark.parametrize(
    ("cte", "charset"),
    [
        ("base64", "utf-8"),
        ("8bit", "utf-8"),
        ("quoted-printable", "iso-8859-1"),
        ("base64", "utf-16"),
    ],
)
def test_the_html_part_keeps_its_encoding_and_charset(mo, cte, charset):
    mail.handle_wrap(mo, wrap(mime(cte=cte, charset=charset), rcpts=("bob@example.org",)))
    [(_, _, data)] = mo.sent
    _, got = parts(data)
    part = got["text/html"]
    assert part["Content-Transfer-Encoding"] == cte and part.get_content_charset() == charset
    html = part.get_content()
    assert "café" in html and len(IMG.findall(html)) == 1
    assert re.search(r'</p>\s*<img [^>]*alt="">\s*</body></html>', html)
    assert got["application/pdf"].get_content() == PDF


def test_html_without_a_body_tag_gets_it_at_the_end(mo):
    mail.handle_wrap(mo, wrap(mime(html="<p>Thanks!</p>"), rcpts=("bob@example.org",)))
    html = parts(mo.sent[0][2])[1]["text/html"].get_content()
    assert html.startswith("<p>Thanks!</p>") and IMG.search(html.strip().splitlines()[-1])


def test_a_text_only_mail_leaves_as_one_untouched(mo):
    raw = mime(html=None, attach=False)
    mail.handle_wrap(mo, wrap(raw))
    [(frm, rcpts, data)] = mo.sent
    assert rcpts == list(RCPTS) and b"<img" not in data and b"/o/" not in data
    assert rows(mo) == []
    assert dsn_of(mo, "e1")["status"] == "delivered"


def test_receipts_off_leaves_as_one_untouched(mo):
    mail.handle_wrap(mo, wrap(mime(), extra=[["receipts", "off"]]))
    [(frm, rcpts, data)] = mo.sent
    assert rcpts == list(RCPTS) and b"/o/" not in data and rows(mo) == []
    # only "off" turns it off
    mail.handle_wrap(mo, wrap(mime(), "e2", rcpts=("bob@example.org",), extra=[["receipts", "on"]]))
    assert len(mo.sent) == 2 and len(rows(mo)) == 1


@odoo_only
def test_without_the_own_register_or_the_own_host_nothing_is_added(m, monkeypatch):
    sent = []
    monkeypatch.setattr(
        mail, "smtp_send", lambda svc, frm, rcpts, data: sent.append((rcpts, data)) or (250, "OK")
    )
    m.settings.console_url = "https://belfry.belfry.test"
    mail.handle_wrap(m, wrap(mime()))  # Odoo keeps the people: no table
    assert [r for r, _ in sent] == [list(RCPTS)] and b"/o/" not in sent[0][1]


def test_a_signed_mail_is_left_alone(mo):
    signed = (
        "From: Ana <ana@belfry.test>\r\nTo: bob@example.org\r\nSubject: s\r\n"
        'Content-Type: multipart/signed; protocol="application/pgp-signature"; boundary="b"\r\n\r\n'
        "--b\r\nContent-Type: text/html\r\n\r\n<html><body>x</body></html>\r\n"
        "--b\r\nContent-Type: application/pgp-signature\r\n\r\nsig\r\n--b--\r\n"
    )
    mail.handle_wrap(mo, wrap(signed, rcpts=("bob@example.org",)))
    assert b"/o/" not in mo.sent[0][2] and rows(mo) == []


def test_what_the_provider_refused_is_in_the_one_report(mo, monkeypatch):
    def send(svc, frm, rcpts, data):
        if rcpts == ["cleo@example.org"]:
            return 550, "No such user"
        return 250, "OK"

    monkeypatch.setattr(mail, "smtp_send", send)
    mail.handle_wrap(mo, wrap(mime()))
    report = dsn_of(mo, "e1")
    assert report["status"] == "delivered"
    assert "cleo@example.org: 550 No such user" in report["details"]
    assert "bob@example.org" not in report["details"]
    # failed only when every copy was refused
    monkeypatch.setattr(mail, "smtp_send", lambda *a: (550, "Blocked"))
    mail.handle_wrap(mo, wrap(mime(), "e2", rcpts=RCPTS[:2]))
    report = dsn_of(mo, "e2")
    assert report["status"] == "failed" and report["smtp_code"] == 550
    assert "bob@example.org: 550 Blocked; cleo@example.org: 550 Blocked" == report["details"]
    # one recipient: the provider's words, as they always were
    mail.handle_wrap(mo, wrap(mime(), "e3", rcpts=RCPTS[:1]))
    assert dsn_of(mo, "e3")["details"] == "Blocked"


# ── the picture is fetched ──────────────────────────────────────────────────────────────────
def token_for(mo, rcpt: str) -> str:
    data = next(d for _, r, d in mo.sent if r == [rcpt])
    return IMG.findall(parts(data)[1]["text/html"].get_content())[0]


def test_the_first_fetch_writes_one_opened_report(mo, caplog):
    mail.handle_wrap(mo, wrap(mime()))
    token = token_for(mo, "cleo@example.org")
    before = int(time.time())
    with TestClient(create_app(mo)) as c, caplog.at_level("INFO"):
        r = c.get(f"/o/{token}.gif", headers=HOST)
        assert r.status_code == 200 and r.content == mailopened.GIF
        assert r.headers["content-type"] == "image/gif"
        assert r.headers["cache-control"] == "no-store" and "set-cookie" not in r.headers
        [body] = opened_of(mo, "e1")
        assert set(body) == {"status", "recipient", "opened_at"}
        assert body["status"] == "opened" and body["recipient"] == "cleo@example.org"
        assert before <= body["opened_at"] <= time.time()
        # built like the 7679
        [e] = [e for e in mo.relay.events if e["kind"] == 8577]
        [dsn] = [e for e in mo.relay.events if e["kind"] == 7679]
        assert [t[0] for t in e["tags"]] == [t[0] for t in dsn["tags"]] == ["r", "ephemeral-pubkey"]
        # again, by the mail program or its proxy: the same picture, nothing new
        again = c.get(f"/o/{token}.gif", headers=HOST)
        assert (again.status_code, again.content, dict(again.headers)) == (
            r.status_code,
            r.content,
            dict(r.headers),
        )
        assert len(opened_of(mo, "e1")) == 1
        # a HEAD is no opening
        other = token_for(mo, "bob@example.org")
        assert c.head(f"/o/{other}.gif", headers=HOST).status_code == 200
        assert len(opened_of(mo, "e1")) == 1
        c.get(f"/o/{other}.gif", headers=HOST)
        assert sorted(b["recipient"] for b in opened_of(mo, "e1")) == [
            "bob@example.org",
            "cleo@example.org",
        ]
    [row] = [r for r in rows(mo) if r["recipient"] == "cleo@example.org"]
    assert row["opened_at"] == body["opened_at"] and row["told"] == 1
    # the log says that a mail was opened, never whose or which
    said = [rec.getMessage() for rec in caplog.records if rec.name.startswith("belfry_onboarding")]
    assert "mail: opened" in said
    assert not any(token in s or "example.org" in s for s in said)


def test_an_unknown_token_gets_the_same_picture_and_nothing_is_written(mo):
    mail.handle_wrap(mo, wrap(mime(), rcpts=("bob@example.org",)))
    token = token_for(mo, "bob@example.org")
    events = len(mo.relay.events)
    with TestClient(create_app(mo)) as c:
        known = c.get(f"/o/{token}.gif", headers=HOST)
        mine = len(mo.relay.events)
        assert mine == events + 1
        for name in (
            "0" * 32 + ".gif",
            token[:-1] + ".gif",
            token.upper() + ".gif",
            "nothing",
            "a/b/../c.gif",
            "x" * 5000 + ".gif",
            "%3Cscript%3E.gif",
        ):
            r = c.get(f"/o/{name}", headers=HOST)
            assert (r.status_code, r.content) == (200, mailopened.GIF)
            assert dict(r.headers) == dict(known.headers)
            assert b"script" not in r.content
        assert len(mo.relay.events) == mine
    assert [bool(r["opened_at"]) for r in rows(mo)] == [True]


def test_with_odoo_the_endpoint_still_answers_the_picture(m):
    m.settings.console_url = "https://belfry.belfry.test"
    with TestClient(create_app(m)) as c:
        r = c.get("/o/" + "ab" * 16 + ".gif", headers=HOST)
    assert (r.status_code, r.content) == (200, mailopened.GIF)
    assert r.headers["cache-control"] == "no-store"


def test_a_report_the_relay_missed_is_told_by_the_tick(mo, monkeypatch):
    mail.handle_wrap(mo, wrap(mime(), rcpts=("bob@example.org",)))
    token = token_for(mo, "bob@example.org")
    real = mail._publish
    monkeypatch.setattr(mail, "_publish", lambda svc, e: (_ for _ in ()).throw(OSError("down")))
    row = mailopened.seen(mo, token + ".gif")
    assert row and mailopened.tell(mo, row) is False and opened_of(mo, "e1") == []
    monkeypatch.setattr(mail, "_publish", real)
    mailopened.tick(mo)  # the first try may still be running: not yet
    assert opened_of(mo, "e1") == []
    mo.odoo._db.execute("UPDATE mail_opens SET opened_at = opened_at - 120")
    mailopened.tick(mo)
    [body] = opened_of(mo, "e1")
    assert body["opened_at"] == row["opened_at"] - 120
    mailopened.tick(mo)
    assert len(opened_of(mo, "e1")) == 1
    assert mailopened.seen(mo, token + ".gif") is None  # and a later fetch is still nothing


def test_tokens_are_kept_thirty_days(mo):
    mail.handle_wrap(mo, wrap(mime(), rcpts=RCPTS[:2]))
    old, new = token_for(mo, "bob@example.org"), token_for(mo, "cleo@example.org")
    day = 86400
    mo.odoo._db.execute(
        "UPDATE mail_opens SET created = ? WHERE recipient = 'bob@example.org'",
        (int(time.time()) - 30 * day - 60,),
    )
    mo.odoo._db.execute(
        "UPDATE mail_opens SET created = ? WHERE recipient = 'cleo@example.org'",
        (int(time.time()) - 29 * day,),
    )
    assert "mail_opened" in followers.tick.__code__.co_varnames  # part of the background round
    mailopened.tick(mo)
    assert [r["recipient"] for r in rows(mo)] == ["cleo@example.org"]
    assert mailopened.seen(mo, old + ".gif") is None
    assert mailopened.seen(mo, new + ".gif")["recipient"] == "cleo@example.org"


# ── sealed reports, format 3, a channel's reply ─────────────────────────────────────────────
def test_the_opened_report_is_sealed_to_the_letterbox_like_the_delivery_report():
    from coincurve import PrivateKey

    lb = PrivateKey(b"\x09" * 32)
    lb_pub = lb.public_key_xonly.format().hex()
    e = mail.opened_event(b"\x01" * 32, ANA_PUB, lb_pub, "e9", "bob@example.org", 1_800_000_000, 5)
    dsn = mail.report_event(b"\x01" * 32, ANA_PUB, lb_pub, "e9", ["bob@example.org"], 250, "OK", 5)
    assert e["kind"] == 8577 and dsn["kind"] == 7679 and e["pubkey"] == dsn["pubkey"] == BELFRY_PUB
    assert e["created_at"] == 5 and ["lb", lb_pub] in e["tags"] and ["r", "e9"] in e["tags"]
    assert [t[0] for t in e["tags"]] == [t[0] for t in dsn["tags"]]
    temp = mail.tag(e, "ephemeral-pubkey")
    body = json.loads(nip44_decrypt(conversation_key(lb.secret, bytes.fromhex(temp)), e["content"]))
    assert body == {"status": "opened", "recipient": "bob@example.org", "opened_at": 1_800_000_000}
    # the letterbox the delivery report used is kept with the token
    from types import SimpleNamespace

    assert mail.report_lb(SimpleNamespace(lb=lb_pub, ready=True)) == lb_pub
    assert mail.report_lb(SimpleNamespace(lb=lb_pub, ready=False)) == mail.report_lb(None) == ""


def test_a_sealed_senders_token_keeps_the_letterbox(mo, monkeypatch):
    from types import SimpleNamespace

    from coincurve import PrivateKey

    from belfry_onboarding import sealed

    lb = PrivateKey(b"\x09" * 32)
    lb_pub = lb.public_key_xonly.format().hex()
    monkeypatch.setattr(mail, "unwrap_out", lambda svc, w: mail.unwrap(mail._belfry(svc).secret, w))
    monkeypatch.setattr(
        sealed, "chain_for", lambda svc, who, strict=False: SimpleNamespace(lb=lb_pub, ready=True)
    )
    mail.handle_wrap(mo, wrap(mime(), rcpts=("bob@example.org",)))
    assert [r["lb"] for r in rows(mo)] == [lb_pub]
    row = mailopened.seen(mo, token_for(mo, "bob@example.org") + ".gif")
    assert mailopened.tell(mo, row) is True
    [e] = [e for e in mo.relay.events if e["kind"] == 8577]
    assert ["lb", lb_pub] in e["tags"]
    [body] = opened_of(mo, "e1", lb.secret)
    assert body["recipient"] == "bob@example.org"


def test_an_encrypted_mail_of_format_3_gets_the_picture_too(m3, tmp_path, monkeypatch):
    m3.settings.console_url = "https://belfry.belfry.test"
    events = m3.relay.events
    m3.odoo = Register(tmp_path / "register.sqlite", m3.settings)
    assert m3.relay.events is events
    m3.relay.events.append(device_list(ANA_PUB, [DEV_PUB]))
    sent = []
    monkeypatch.setattr(
        mail,
        "smtp_send",
        lambda svc, frm, rcpts, data: sent.append((frm, rcpts, data)) or (250, "OK"),
    )
    msg = encrypted_wrap(m3)
    # the web's rumor, with an HTML body this time
    rumor = enc_rumor(m3, msg)
    mail.handle_mail(m3, ANA_PUB, {**rumor, "content": mime(to="bob@example.org")}, msg["id"], True)
    [(frm, rcpts, data)] = sent
    assert rcpts == ["bob@example.org"]
    [token] = IMG.findall(parts(data)[1]["text/html"].get_content())
    m3.sent = sent
    [row] = rows(m3)
    assert (row["sender"], row["email_id"], row["lb"]) == (ANA_PUB, "o1", "")
    assert mailopened.tell(m3, mailopened.seen(m3, token + ".gif")) is True
    [body] = opened_of(m3, "o1")  # to the account key, as the 7679 of a format-3 mail
    assert body["status"] == "opened" and body["recipient"] == "bob@example.org"


def enc_rumor(m3, msg) -> dict:
    from belfry_onboarding import enc

    return enc.open_for(m3, mail._belfry(m3).secret, msg)


def test_a_reply_sent_as_a_channel_is_reported_to_the_member_who_sent_it(mo, inbox):
    raw = mime(frm="Ana for Garden <garden@belfry.test>", to="marie@example.org")
    mail.handle_wrap(
        mo,
        wrap(
            raw,
            "g1",
            "garden@belfry.test",
            ("marie@example.org", "dan@example.org"),
            [["e", "c" * 64]],
        ),
    )
    assert [(f, r) for f, r, _ in mo.sent] == [
        ("garden@belfry.test", ["marie@example.org"]),
        ("garden@belfry.test", ["dan@example.org"]),
    ]
    assert dsn_of(mo, "g1")["status"] == "delivered"
    # the card in the channel: one, with the sender's words and no picture
    [card] = inbox
    assert card["client"] == "belfry-mail-out" and "/o/" not in json.dumps(card)
    found = {t[0]: t[1:] for t in card["tags"]}
    assert found["mail-to"] == ["marie@example.org, dan@example.org"]
    # opened: told to Ana (her account key), not to the channel
    assert {r["sender"] for r in rows(mo)} == {ANA_PUB}
    token = token_for(mo, "marie@example.org")
    with TestClient(create_app(mo)) as c:
        c.get(f"/o/{token}.gif", headers=HOST)
    [body] = opened_of(mo, "g1")
    assert body["recipient"] == "marie@example.org"
    assert len(inbox) == 1
