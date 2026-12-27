"""The kept record of admin changes (adminlog.py, PRIV-40)."""

from __future__ import annotations

from belfry_onboarding import adminlog, admins, console, core

from .test_own_mode import own, people, signer  # noqa: F401


def test_a_console_change_is_kept_with_who_when_and_client(own, people):
    adminlog.forget()
    bob = people["Bob"]
    partner = core.m2o_id(bob["partner"])
    console.set_admin(
        own, bob["email"], True, by="console:7", client="Belfry test", via="console"
    )
    [row] = adminlog.changes(own)
    assert row["made_admin"] is True
    assert row["actor"] == "console:7"
    assert row["target"] == f"partner:{partner}"  # a person, never their address
    assert row["client"] == "Belfry test" and row["via"] == "console"
    assert row["at"] > 0
    # the file, not this process's memory: read again after the connection is dropped
    adminlog.forget()
    assert adminlog.changes(own)[0]["actor"] == "console:7"


def test_the_admin_api_keeps_the_caller_and_taking_it_back(own, people):
    adminlog.forget()
    ana, bob = people["Ana"], people["Bob"]
    admins.change(own, ana["pubkey"], bob["pubkey"], True, client="Unit test")
    row = adminlog.changes(own)[0]
    assert row["made_admin"] is True and row["actor"] == ana["pubkey"]
    assert row["client"] == "Unit test" and row["via"] == "admins"
    # the same again changes nothing: no second row
    admins.change(own, ana["pubkey"], bob["pubkey"], True, client="Unit test")
    assert len(adminlog.changes(own)) == 1
    admins.change(own, ana["pubkey"], bob["pubkey"], False, client="Unit test", via="roles")
    rows = adminlog.changes(own)
    assert len(rows) == 2
    assert rows[0]["made_admin"] is False and rows[0]["via"] == "roles"
