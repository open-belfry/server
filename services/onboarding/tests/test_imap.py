"""Mail apps: IMAP mailboxes and SMTP submission (imap.py, mail.submit, docs/imap.md)."""

from __future__ import annotations

from pathlib import Path

import pytest

from belfry_onboarding import checkin, discovery, imap, mail, whois
from belfry_onboarding.holder_invites import ApiError

from .test_mail import ANA_PUB, m, message  # noqa: F401 — the fixture

BEA = "b" * 64  # a member of the closed group
GUEST = "c" * 64
AGENT = "d" * 64
OTHER = "e" * 64  # a member with no mailbox


@pytest.fixture
def im(m, monkeypatch, tmp_path):  # noqa: F811
    s = m.settings
    s.imap = True
    s.register_path = str(tmp_path / "register.sqlite")
    monkeypatch.setattr(imap, "SCRYPT_N", 2**10)
    monkeypatch.setattr(imap, "_stores", {})
    monkeypatch.setattr(imap, "_fails", {})
    monkeypatch.setattr(imap, "_folders", {})
    monkeypatch.setattr(
        whois,
        "kinds",
        lambda svc: {
            ANA_PUB: "member",
            BEA: "member",
            OTHER: "member",
            GUEST: "guest",
            AGENT: "agent",
        },
    )
    names = {"ana": ANA_PUB, "bea": BEA}
    monkeypatch.setattr(m.keycast, "pubkey_for_name", lambda n: names.get(n))
    monkeypatch.setattr(
        imap, "address_of", lambda svc, a: "ana@belfry.test" if a == ANA_PUB else ""
    )
    calls: list = []
    held: dict = {}

    def doveadm(svc, command, params):
        if command in ("mailboxList", "expunge", "mailboxDelete"):
            # Dovecot finds the mailbox through the userdb: unknown there, nothing is done
            if imap.userdb_answer(svc, {"user": params["user"]})[0] != "ok":
                raise RuntimeError("User doesn't exist")
        calls.append((command, params))
        if command == "mailboxCryptokeyGenerate":
            # what Dovecot's userdb is told while it makes the keys: asked from another thread,
            # as Dovecot asks over HTTP (a lock held across doveadm would hang here)
            import threading

            t = threading.Thread(
                target=lambda: held.update(during=imap.userdb_answer(svc, {"user": params["user"]}))
            )
            t.start()
            t.join(5)
            assert not t.is_alive(), "the userdb lookup hung while the keys were made"
        if command == "mailboxList":
            return [{"mailbox": "INBOX"}, {"mailbox": "hello@belfry.test"}]
        return []

    monkeypatch.setattr(imap, "doveadm", doveadm)
    delivered: list = []
    monkeypatch.setattr(imap, "lmtp", lambda svc, box, data: delivered.append((box, data)))
    m.imap_calls, m.imap_held, m.delivered = calls, held, delivered
    return m


def mails(im, notices=False) -> list:
    """What reached the mailboxes: the members' mail, or only the belfry's notices."""
    return [(b, d) for b, d in im.delivered if (b"postmaster@" in d) is notices]


def wait_for(cond, seconds=2.0) -> None:
    import time

    for _ in range(int(seconds / 0.02)):
        if cond():
            return
        time.sleep(0.02)


def code_of(fn) -> tuple[int, str]:
    with pytest.raises(ApiError) as exc:
        fn()
    return exc.value.status, exc.value.error


def turn_on(im, who=ANA_PUB, name="Laptop") -> dict:
    return imap.api(im, who, {"action": "on", "name": name})


# ── the secret, the passwords ───────────────────────────────────────────────────────────────
def test_the_mailbox_secret_opens_only_with_its_password(monkeypatch):
    monkeypatch.setattr(imap, "SCRYPT_N", 2**10)
    secret = b"s" * 32
    password, row = imap.make_password(ANA_PUB, "x", secret, set())
    assert len(password) == 23 and password[:5] == row["id"]
    check, priv = imap.derive(imap.normalize(password)[5:], row["salt"])
    assert check == row["check_"]
    assert imap.unwrap(row["wrap"], priv) == secret
    _, other = imap.derive("wrongwrongwrong", row["salt"])
    with pytest.raises(Exception):  # noqa: B017 — AES-GCM refuses
        imap.unwrap(row["wrap"], other)
    # typed in capitals, without dashes: the same password
    assert imap.normalize(password.upper().replace("-", " ")) == imap.normalize(password)
    # nothing in the row is the secret or the password
    assert secret not in row["wrap"] and password.encode() not in b"".join(
        v for v in row.values() if isinstance(v, bytes)
    )


# ── off by default ──────────────────────────────────────────────────────────────────────────
def test_off_nothing_happens(m, monkeypatch, tmp_path):  # noqa: F811
    m.settings.register_path = str(tmp_path / "register.sqlite")
    monkeypatch.setattr(imap, "_stores", {})
    assert m.settings.imap is False
    assert code_of(lambda: imap.api(m, ANA_PUB, {"action": "on", "name": "x"})) == (409, "imap_off")
    assert imap.document(m.settings) is None and "imap" not in discovery.document(m.settings)
    assert imap.auth_answer(m, {"user": "ana", "password": "x"}) == ("unknown", {})
    seen = []
    monkeypatch.setattr(imap, "lmtp", lambda *a: seen.append(a))
    code, _ = mail.deliver(m, message(), "203.0.113.5", "h", "bob@example.org", ["ana@belfry.test"])
    assert code == 250 and seen == []
    assert imap.after_delivery(m, [ANA_PUB], [], b"x", {}) is None
    assert not Path(tmp_path / "imap.sqlite").exists()  # no store is ever made


def test_on_the_belfry_tells_apps_where_to_connect(im):
    assert imap.document(im.settings) == {
        "host": "belfry.test",
        "imap": 993,
        "smtp": 465,
        "submission": 587,
    }
    assert discovery.document(im.settings)["imap"]["host"] == "belfry.test"


def test_the_setting_is_read_from_text(settings):
    """Docker passes "1" / "0" as text (the outage of 2026-11-23 came from a setting that did
    not take text)."""
    from belfry_onboarding.settings import Settings

    assert Settings.model_fields["imap"].default is False
    data = settings.model_dump(by_alias=True)
    for text, want in (("1", True), ("0", False), ("", False)):
        assert Settings.model_validate({**data, "IMAP": text}).imap is want


# ── the API ─────────────────────────────────────────────────────────────────────────────────
def test_members_only(im):
    assert code_of(lambda: turn_on(im, GUEST)) == (403, "guest")
    assert code_of(lambda: turn_on(im, AGENT)) == (403, "agent")
    assert code_of(lambda: turn_on(im, "f" * 64)) == (403, "not_member")


def test_turning_on_makes_keys_locked_by_a_secret_only_a_password_opens(im):
    got = turn_on(im)
    assert got["on"] is True and len(got["password"]) == 23
    assert got["server"]["imap"] == {"port": 993, "security": "tls"}
    assert got["server"]["username"] == "ana@belfry.test"
    [(command, params)] = im.imap_calls
    box = params["user"]
    assert command == "mailboxCryptokeyGenerate" and params["userKeyOnly"] is True
    assert box.startswith("m") and ANA_PUB not in box  # a random name, not the member's
    # Dovecot got the secret only while it made the keys
    state, during = im.imap_held["during"]
    assert state == "ok" and len(during["mail_crypt_private_password"]) == 64
    assert imap.userdb_answer(im, {"user": box}) == (
        "ok",
        {"home": f"/srv/mail/{box}", "quota_rule": "*:storage=2G"},
    )
    # the password opens it, and gives Dovecot the same secret
    state, fields = imap.auth_answer(im, {"user": "ana@belfry.test", "password": got["password"]})
    assert state == "ok" and fields["user"] == box
    assert fields["userdb_mail_crypt_private_password"] == during["mail_crypt_private_password"]
    st = imap.status(im, ANA_PUB)
    assert st["on"] and [p["ready"] for p in st["passwords"]] == [True]
    assert st["passwords"][0]["last_used"]
    assert code_of(lambda: turn_on(im)) == (409, "already_on")


def test_a_login_that_does_not_pass(im, monkeypatch):
    got = turn_on(im)
    pw = got["password"]
    assert imap.auth_answer(im, {"user": "ana", "password": pw})[0] == "ok"  # the bare name
    # a different last character: "x" itself would be the same password when pw ends in x
    wrong = pw[:-1] + ("y" if pw[-1] == "x" else "x")
    assert imap.auth_answer(im, {"user": "ana@belfry.test", "password": wrong})[0] == "fail"
    assert imap.auth_answer(im, {"user": "ana@elsewhere.org", "password": pw})[0] == "unknown"
    assert imap.auth_answer(im, {"user": "bea@belfry.test", "password": pw})[0] == "unknown"
    # another member's password never opens this mailbox
    bea_pw = turn_on(im, BEA)["password"]
    assert imap.auth_answer(im, {"user": "ana", "password": bea_pw})[0] == "fail"
    # no longer a member: refused
    monkeypatch.setattr(whois, "kinds", lambda svc: {ANA_PUB: "guest"})
    assert imap.auth_answer(im, {"user": "ana", "password": pw})[0] == "fail"


def test_too_many_wrong_passwords_lock_the_mailbox_for_a_while(im):
    got = turn_on(im)
    pw = got["password"]
    wrong = got["id"] + "-bbbbb-ccccc-ddddd"  # one of her passwords' ids, a wrong secret
    for i in range(imap.FAILS_PER_BOX):
        ip = f"198.51.100.{i}"
        assert imap.auth_answer(im, {"user": "ana", "password": wrong, "ip": ip})[0] == "fail"
    assert imap.auth_answer(im, {"user": "ana", "password": pw, "ip": "192.0.2.9"})[0] == "fail"


def test_made_up_passwords_never_lock_a_member_out(im):
    """Security review P2-b: a stranger's tries with ids that are none of hers count against
    the stranger's address only."""
    pw = turn_on(im)["password"]
    for i in range(imap.FAILS_PER_BOX * 3):
        made_up = {"user": "ana", "password": "aaaaa-bbbbb-ccccc-ddddd", "ip": f"203.0.113.{i}"}
        assert imap.auth_answer(im, made_up)[0] == "fail"
    assert imap.auth_answer(im, {"user": "ana", "password": pw, "ip": "192.0.2.9"})[0] == "ok"


def test_wrong_tries_count_per_address_ipv6_by_its_64(im):
    pw = turn_on(im)["password"]
    for i in range(imap.FAILS_PER_IP):
        ip = f"2001:db8:1:2::{i + 1:x}"
        assert imap.auth_answer(im, {"user": "ana", "password": "x", "ip": ip})[0] == "fail"
    # the same /64 is locked, even with the right password; another /64 is not
    locked = {"user": "ana", "password": pw, "ip": "2001:db8:1:2:ffff::1"}
    assert imap.auth_answer(im, locked)[0] == "fail"
    assert imap.auth_answer(im, {"user": "ana", "password": pw, "ip": "2001:db8:1:3::1"})[0] == "ok"
    assert imap.ip_key("::ffff:192.0.2.1") == "ip:192.0.2.1"
    assert imap.ip_key("") == "" and imap.ip_key("nonsense") == ""


def test_a_new_password_needs_a_working_one_typed_in(im):
    """Security review P1: no password is ever "waiting" to be filled at the member's next
    mail-app login (whoever can sign as the member could make one and read the mailbox)."""
    first = turn_on(im)["password"]
    assert code_of(lambda: imap.api(im, ANA_PUB, {"action": "create", "name": "Phone"})) == (
        422,
        "unlock_needed",
    )
    assert len(imap.store(im).passwords(ANA_PUB)) == 1  # nothing was made
    assert code_of(
        lambda: imap.api(im, ANA_PUB, {"action": "create", "name": "x", "unlock": "nope"})
    ) == (401, "wrong_unlock")
    second = imap.api(im, ANA_PUB, {"action": "create", "name": "Tablet", "unlock": first})
    assert second["ready"] is True
    ok, fields = imap.auth_answer(im, {"user": "ana", "password": second["password"]})
    assert ok == "ok" and fields["userdb_mail_crypt_private_password"]
    assert code_of(
        lambda: imap.api(im, ANA_PUB, {"action": "create", "name": "", "unlock": first})
    ) == (422, "invalid")


def test_a_row_without_the_key_never_works_and_no_login_fills_it(im):
    """A password row without the sealed secret (none is made any more) stays refused, and a
    working login leaves it as it is."""
    first = turn_on(im)["password"]
    st = imap.store(im)
    password, row = imap.make_password(
        ANA_PUB, "old", None, {r["id"] for r in st.passwords(ANA_PUB)}
    )
    st.add_password(row)
    assert imap.auth_answer(im, {"user": "ana", "password": password})[0] == "fail"
    assert imap.auth_answer(im, {"user": "ana", "password": first})[0] == "ok"
    assert st.password(row["id"])["wrap"] is None
    assert imap.auth_answer(im, {"user": "ana", "password": password})[0] == "fail"


def test_each_new_password_puts_a_notice_in_the_inbox(im):
    first = turn_on(im, name="Laptop")["password"]
    box = imap.store(im).box(ANA_PUB)
    wait_for(lambda: mails(im, notices=True))
    [(to, data)] = mails(im, notices=True)
    assert to == box and b"Subject: Mail apps were turned on\r\n" in data
    assert '"Laptop"' in mail.parse(data).get_content()
    imap.api(im, ANA_PUB, {"action": "create", "name": "Phone", "unlock": first})
    wait_for(lambda: len(mails(im, notices=True)) == 2)
    to, data = mails(im, notices=True)[1]
    assert to == box and b"A new mail-app password was made" in data
    assert '"Phone"' in mail.parse(data).get_content()
    assert first.encode() not in data  # never the password itself


def test_passwords_are_deleted_one_by_one_but_never_the_last_working_one(im):
    got = turn_on(im)
    assert code_of(lambda: imap.api(im, ANA_PUB, {"action": "delete", "id": got["id"]})) == (
        409,
        "last_password",
    )
    second = imap.api(im, ANA_PUB, {"action": "create", "name": "Phone", "unlock": got["password"]})
    assert imap.api(im, ANA_PUB, {"action": "delete", "id": second["id"]}) == {
        "deleted": second["id"]
    }
    assert imap.auth_answer(im, {"user": "ana", "password": second["password"]})[0] == "fail"
    assert code_of(lambda: imap.api(im, ANA_PUB, {"action": "delete", "id": "zzzzz"})) == (
        404,
        "unknown_password",
    )
    for i in range(imap.MAX_PASSWORDS - 1):
        imap.api(im, ANA_PUB, {"action": "create", "name": f"n{i}", "unlock": got["password"]})
    assert code_of(
        lambda: imap.api(im, ANA_PUB, {"action": "create", "name": "x", "unlock": got["password"]})
    ) == (409, "too_many")


def test_turning_off_deletes_the_mailbox(im):
    pw = turn_on(im)["password"]
    box = im.imap_calls[0][1]["user"]
    assert imap.api(im, ANA_PUB, {"action": "off"}) == {"on": False, "deleted": True}
    assert imap.store(im).passwords(ANA_PUB) == [] and imap.store(im).box(ANA_PUB) is None
    commands = [c for c, _ in im.imap_calls]
    assert (
        "expunge" in commands
        and ("mailboxDelete", {"user": box, "mailbox": ["hello@belfry.test"]}) in im.imap_calls
    )
    assert imap.auth_answer(im, {"user": "ana", "password": pw})[0] == "unknown"
    assert imap.userdb_answer(im, {"user": box})[0] == "unknown"
    assert code_of(lambda: imap.api(im, ANA_PUB, {"action": "off"})) == (409, "not_on")


def test_no_mailbox_when_dovecot_does_not_answer(im, monkeypatch):
    def down(svc, command, params):
        raise OSError("refused")

    monkeypatch.setattr(imap, "doveadm", down)
    assert code_of(lambda: turn_on(im)) == (503, "imap_unavailable")
    assert imap.store(im).box(ANA_PUB) is None


# ── delivery ────────────────────────────────────────────────────────────────────────────────
def _group(monkeypatch, closed=True, members=None, private=False):
    members = {ANA_PUB, BEA, GUEST, OTHER} if members is None else members
    monkeypatch.setattr(
        checkin,
        "group_state",
        lambda svc, g: checkin.GroupState(
            group=g,
            relay_admins=set(),
            creator=BEA,
            by_role=set(),
            stewards=set(),
            members=set(members),
            closed=closed,
        ),
    )
    monkeypatch.setattr(mail, "private_group", lambda svc, g: private)
    from belfry_onboarding import mailforward

    monkeypatch.setattr(mailforward, "alias", lambda svc, g: "hello")


def test_who_gets_which_copy(im, monkeypatch):
    turn_on(im)
    turn_on(im, BEA)
    _group(monkeypatch)
    raw = message(extra="X-Belfry-Folder: INBOX/../../evil\r\n")
    boxes = {imap.store(im).box(ANA_PUB): "ana", imap.store(im).box(BEA): "bea"}
    got = imap.copies(im, [ANA_PUB], ["hello-1234"], raw, {"aligned": True})
    seen = sorted((boxes[r.split("+")[0]], what) for r, _, what in got)
    # Ana: her inbox and the group's folder; Bea: the group's folder (no copy for the guest or
    # the member without a mailbox)
    assert seen == [("ana", "group"), ("ana", "inbox"), ("bea", "group")]
    for rcpt, data, what in got:
        assert b"evil" not in data and b"X-Belfry-Folder" not in data  # never a header
        if what == "group":
            # the folder travels as the LMTP recipient's detail, "@" as "="
            assert rcpt.endswith("+hello=belfry.test")
        else:
            assert "+" not in rcpt
    # unverified senders: no folder copy (v1)
    got = imap.copies(im, [], ["hello-1234"], raw, {"aligned": False})
    assert got == []


@pytest.mark.parametrize(
    "closed,private,group",
    [(False, False, "open-1"), (True, True, "priv-1"), (True, False, "ev-1234")],
)
def test_no_folder_for_open_channels_private_groups_or_events(
    im, monkeypatch, closed, private, group
):
    turn_on(im)
    _group(monkeypatch, closed=closed, private=private)
    assert imap.copies(im, [], [group], message(), {"aligned": True}) == []


def test_mail_in_hands_the_copies_over_after_it_delivered(im):
    turn_on(im)
    code, _ = mail.deliver(
        im, message(), "203.0.113.5", "h", "bob@example.org", ["ana@belfry.test"]
    )
    assert code == 250
    wait_for(lambda: mails(im))
    [(box, data)] = mails(im)
    assert box == imap.store(im).box(ANA_PUB) and b"Subject: Hello" in data


def test_the_folder_header_is_removed_even_when_folded():
    raw = (
        b"From: a@b.c\r\nX-Belfry-Folder: one\r\n  two\r\nSubject: s\r\n"
        b"x-belfry-folder: again\r\nX-BELFRY-FOLDER \t: spaced\r\n"
        b"\r\nbody X-Belfry-Folder: kept\r\n"
    )
    assert imap.strip_folder_header(raw) == (
        b"From: a@b.c\r\nSubject: s\r\n\r\nbody X-Belfry-Folder: kept\r\n"
    )


def test_a_folder_name_only_from_the_belfrys_own_list():
    box = "m" + "0" * 16
    assert imap.recipient(box, "hello@belfry.test") == box + "+hello=belfry.test"
    for bad in ("INBOX", "a/b@c.d", "x@y@z", "hello@belfry.test\r\nRCPT", "../x@y.z", ""):
        assert imap.detail_of(bad) == ""
        assert imap.recipient("mbox", bad) == "mbox"


def test_a_copy_refused_for_good_is_not_tried_again(im, monkeypatch):
    import smtplib

    tries = []

    def full(svc, box, data):
        tries.append(box)
        raise smtplib.SMTPDataError(552, b"5.2.2 Quota exceeded")

    monkeypatch.setattr(imap, "lmtp", full)
    started = []

    class Timer:
        def __init__(self, *a, **k):
            started.append(a)

        def start(self):
            pass

    monkeypatch.setattr(imap.threading, "Timer", Timer)
    imap._deliver(im, "mbox", b"x", "inbox")
    assert tries == ["mbox"] and started == []

    def down(svc, box, data):
        raise OSError("down")

    monkeypatch.setattr(imap, "lmtp", down)
    imap._deliver(im, "mbox", b"x", "inbox")
    assert len(started) == 1  # a passing failure: tried again later


def test_the_quota_setting_is_read_from_text(settings):
    from belfry_onboarding.settings import Settings

    data = settings.model_dump(by_alias=True)
    for text, want in (("500M", "500M"), ("2g", "2G"), ("", "2G"), ("1G;rm", "2G"), ("0", "2G")):
        assert Settings.model_validate({**data, "IMAP_QUOTA": text}).imap_quota == want


def test_the_folders_a_status_lists_are_kept_a_minute(im, monkeypatch):
    turn_on(im)
    asked = []
    monkeypatch.setattr(mail, "_top_channels", lambda svc: asked.append(1) or [])
    imap.status(im, ANA_PUB)
    imap.status(im, ANA_PUB)
    assert asked == [1]


def test_doveadm_never_uses_the_hook_token(m, monkeypatch):  # noqa: F811
    m.settings.imap_doveadm_key = ""
    with pytest.raises(RuntimeError):
        imap.__dict__["doveadm"](m, "mailboxList", {"user": "mbox"})
    seen = {}

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return [["doveadmResponse", [], "b"]]

    def post(url, json, headers, timeout):
        seen.update(headers)
        return Answer()

    monkeypatch.setattr(imap.httpx, "post", post)
    m.settings.imap_doveadm_key = "k" * 32
    imap.doveadm(m, "mailboxList", {"user": "mbox"})
    import base64

    assert seen["Authorization"] == "X-Dovecot-API " + base64.b64encode(b"k" * 32).decode()
    assert m.settings.hook_token.encode() not in base64.b64decode(seen["Authorization"][14:])


# ── sending ─────────────────────────────────────────────────────────────────────────────────
def test_submission_logins_and_sessions(im):
    pw = turn_on(im)["password"]
    account, _, pid, value = imap.check_login(im, "ana@belfry.test", pw, secret=False)
    assert account == ANA_PUB and value is None
    token = imap.session_token(im, account, pid)
    assert imap.session_account(im, token) == ANA_PUB
    assert imap.session_account(im, token[:-1] + ("0" if token[-1] != "0" else "1")) is None
    imap.api(im, ANA_PUB, {"action": "off"})
    assert imap.session_account(im, token) is None  # its password is gone


def test_a_mail_app_sends_only_as_its_member_or_a_group_they_answer_for(im, monkeypatch):
    sent = []
    monkeypatch.setattr(
        mail, "_try_send", lambda svc, f, rcpts, data: sent.append((f, rcpts, data)) or (250, "OK")
    )
    own = message(frm="Ana <ana@belfry.test>", to="bob@example.org")
    assert imap.send(im, ANA_PUB, "ana@belfry.test", ["bob@example.org"], own) == (250, "OK")
    assert sent[0][0] == "ana@belfry.test" and sent[0][1] == ["bob@example.org"]
    # someone else's address
    other = message(frm="Bea <bea@belfry.test>", to="bob@example.org")
    code, why = imap.send(im, ANA_PUB, "bea@belfry.test", ["bob@example.org"], other)
    assert code == 550 and why.startswith("5.7.1")
    # the envelope and the From header must agree
    code, _ = imap.send(im, ANA_PUB, "bea@belfry.test", ["bob@example.org"], own)
    assert code == 550
    assert len(sent) == 1


def test_a_reply_as_a_group_is_posted_in_its_thread(im, monkeypatch):
    monkeypatch.setattr(mail, "_try_send", lambda svc, f, rcpts, data: (250, "OK"))
    monkeypatch.setattr(mail, "channel_exists", lambda svc, c: c == "hello-1234")
    monkeypatch.setattr(
        mail, "channel_id", lambda svc, local: "hello-1234" if local == "hello" else None
    )
    monkeypatch.setattr(mail, "inbox_on", lambda svc, c: True)
    monkeypatch.setattr(mail, "group_admins", lambda svc, c: {ANA_PUB})
    monkeypatch.setattr(mail, "thread_of", lambda svc, c, refs: {"id": "f" * 64} if refs else None)
    cards = []
    monkeypatch.setattr(
        mail,
        "sent_card",
        lambda svc, ch, sender, msg, rcpts, reply_to, via="": cards.append((ch, sender, reply_to, via)),
    )
    raw = message(
        frm="Hello <hello@belfry.test>",
        to="marie@example.org",
        extra="In-Reply-To: <m0@example.org>\r\n",
    )
    assert imap.send(im, ANA_PUB, "hello@belfry.test", ["marie@example.org"], raw)[0] == 250
    assert cards == [("hello-1234", ANA_PUB, "f" * 64, "mail-client")]
    # a member who does not run the group may not answer as it
    monkeypatch.setattr(mail, "group_admins", lambda svc, c: set())
    assert imap.send(im, ANA_PUB, "hello@belfry.test", ["marie@example.org"], raw)[0] == 550
    assert len(cards) == 1


def test_one_from_and_a_sender_that_is_hers(im, monkeypatch):
    """Security review P3: a second From header is refused; a Sender naming anyone but the
    address it is sent as, or her own, is removed."""
    sent = []
    monkeypatch.setattr(
        mail, "_try_send", lambda svc, f, rcpts, data: sent.append(data) or (250, "OK")
    )
    two = message(
        frm="Ana <ana@belfry.test>", to="bob@example.org", extra="From: ceo@bank.example\r\n"
    )
    code, why = imap.send(im, ANA_PUB, "ana@belfry.test", ["bob@example.org"], two)
    assert code == 550 and why.startswith("5.7.1")
    two_senders = message(
        frm="Ana <ana@belfry.test>",
        to="bob@example.org",
        extra="Sender: ana@belfry.test\r\nSender: x@y.z\r\n",
    )
    assert imap.send(im, ANA_PUB, "ana@belfry.test", ["bob@example.org"], two_senders)[0] == 550
    other = message(
        frm="Ana <ana@belfry.test>", to="bob@example.org", extra="Sender: ceo@bank.example\r\n"
    )
    assert imap.send(im, ANA_PUB, "ana@belfry.test", ["bob@example.org"], other)[0] == 250
    assert b"ceo@bank.example" not in sent[-1]
    hers = message(
        frm="Ana <ana@belfry.test>", to="bob@example.org", extra="Sender: ana@belfry.test\r\n"
    )
    assert imap.send(im, ANA_PUB, "ana@belfry.test", ["bob@example.org"], hers)[0] == 250
    assert b"Sender: ana@belfry.test" in sent[-1]
    assert len(sent) == 2


def test_submission_caps_connections_per_address(monkeypatch):
    """Security review P3: at most PER_IP connections at once from one address (IPv6 by its
    /64); an idle connection is closed sooner than aiosmtpd's 5 minutes."""
    import asyncio

    from belfry_onboarding import mailsubmit

    monkeypatch.setattr(mailsubmit, "_open", {})
    monkeypatch.setattr(mailsubmit, "PER_IP", 2)

    class Transport:
        def __init__(self, ip):
            self.ip, self.out, self.closed = ip, b"", False

        def get_extra_info(self, name, default=None):
            return (self.ip, 1234) if name == "peername" else default

        def write(self, data):
            self.out += data

        def close(self):
            self.closed = True

        def is_closing(self):
            return self.closed

    async def run():
        handler = mailsubmit.Handler(None)
        made = []
        for ip in ("2001:db8::1", "2001:db8::2", "2001:db8::3", "2001:db8:0:1::1"):
            proto = mailsubmit.smtp(handler, None, False)
            t = Transport(ip)
            proto.connection_made(t)
            made.append((proto, t))
        assert [t.closed for _, t in made] == [False, False, True, False]
        assert made[2][1].out.startswith(b"421 ")
        assert made[0][0]._timeout_duration == mailsubmit.IDLE_SECONDS
        for proto, _t in made:
            proto.connection_lost(None)
        await asyncio.sleep(0)
        assert mailsubmit._open == {}

    asyncio.run(run())
    assert mailsubmit.peer_key(("::ffff:192.0.2.7", 1)) == "192.0.2.7"
