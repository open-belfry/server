"""Authentik participants group: gates the Keycast OIDC login, derived from active passes."""

from __future__ import annotations

import datetime as dt

import pytest

from belfry_onboarding import core

from .conftest import authentik_only, seed_member

pytestmark = authentik_only  # the group is Authentik's: a belfry on its own signer has none


def test_activation_adds_the_participant_once(services, odoo, authentik):
    ids = seed_member(odoo)
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    user_pk = odoo.get("belfry.pass", ids["pass"])["authentik_user_id"]
    assert authentik.members() == {user_pk}
    # webhook replays return early and make no further group calls
    core.activate_free_pass(services, ids["pass"])
    assert [c[0] for c in authentik.group_calls] == ["add_user"]


def test_close_and_reactivate_follow_the_active_passes(services, odoo, authentik, monkeypatch):
    monkeypatch.setattr(core, "today", lambda: dt.date(2027, 1, 28))
    first = seed_member(odoo, sold_end="2027-01-26")
    core.activate_free_pass(services, first["pass"])
    second = seed_member(odoo, partner_id=first["partner"])
    core.activate_free_pass(services, second["pass"])
    bob = odoo.add("res.partner", name="Bob Example", email="bob@example.com")
    other = seed_member(odoo, partner_id=bob)
    core.activate_free_pass(services, other["pass"])
    alice_pk = odoo.get("belfry.pass", first["pass"])["authentik_user_id"]
    bob_pk = odoo.get("belfry.pass", other["pass"])["authentik_user_id"]
    assert alice_pk != bob_pk
    assert authentik.members() == {alice_pk, bob_pk}

    # the first pass expires, but Alice still holds the second
    core.expire(services)
    assert authentik.members() == {alice_pk, bob_pk}

    # a steward revokes Bob's pass: Keycast suspended and out of the group
    bob_pass = odoo.get("belfry.pass", other["pass"])["id"]
    assert core.revoke_pass(services, bob_pass, "steward") == "revoked"
    assert authentik.members() == {alice_pk}

    # revoking again re-evaluates and stays consistent
    core.revoke_pass(services, odoo.get("belfry.pass", other["pass"])["id"], "steward")
    assert authentik.members() == {alice_pk}

    assert (
        core.reactivate_pass(services, odoo.get("belfry.pass", other["pass"])["id"])
        == "reactivated"
    )
    assert authentik.members() == {alice_pk, bob_pk}


def test_two_partners_sharing_an_authentik_user_keep_it_while_one_pass_is_active(
    services, odoo, authentik
):
    # seed_member gives every new partner the same e-mail, so the second partner is
    # matched to the first partner's Authentik user
    first = seed_member(odoo)
    core.activate_free_pass(services, first["pass"])
    second = seed_member(odoo)
    core.activate_free_pass(services, second["pass"])
    user_pk = odoo.get("belfry.pass", first["pass"])["authentik_user_id"]
    assert odoo.get("belfry.pass", second["pass"])["authentik_user_id"] == user_pk

    core.revoke_pass(services, odoo.get("belfry.pass", first["pass"])["id"], "refund")
    assert authentik.members() == {user_pk}
    core.revoke_pass(services, odoo.get("belfry.pass", second["pass"])["id"], "refund")
    assert authentik.members() == set()


def test_missing_group_fails_activation_until_it_exists(services, odoo, authentik):
    group = authentik.groups.pop("belfry-participants")
    ids = seed_member(odoo)
    with pytest.raises(RuntimeError, match="belfry-participants"):
        core.activate_free_pass(services, ids["pass"])
    assert odoo.get("belfry.pass", ids["pass"])["state"] == "pending"
    authentik.groups["belfry-participants"] = group
    assert core.activate_free_pass(services, ids["pass"]) == "activated"
    assert authentik.members() == {odoo.get("belfry.pass", ids["pass"])["authentik_user_id"]}


def test_sync_backfills_and_removes_strays(services, odoo, authentik):
    ids = seed_member(odoo)
    core.activate_free_pass(services, ids["pass"])
    member = odoo.get("belfry.pass", ids["pass"])["authentik_user_id"]
    # an activation from before the group existed, and someone added by hand
    authentik.groups["belfry-participants"]["members"] = set()
    stray = authentik.users[-1]["pk"] + 1
    authentik.users.append({"pk": stray, "username": "stray", "attributes": {}})
    authentik.groups["belfry-participants"]["members"].add(stray)

    assert core.sync_participants(services) == {"members": 1, "added": [member], "removed": [stray]}
    assert authentik.members() == {member}
    assert core.sync_participants(services) == {"members": 1, "added": [], "removed": []}


def test_sync_is_best_effort_unless_strict(services, authentik, caplog):
    authentik.groups.clear()
    assert core.sync_participants(services) is None
    assert "participants group not synced" in caplog.text
    with pytest.raises(RuntimeError):
        core.sync_participants(services, strict=True)


def test_startup_syncs_the_group(services, odoo, authentik):
    from fastapi.testclient import TestClient

    from belfry_onboarding.app import create_app

    ids = seed_member(odoo)
    core.activate_free_pass(services, ids["pass"])
    authentik.groups["belfry-participants"]["members"] = set()
    with TestClient(create_app(services)):
        pass
    assert authentik.members() == {odoo.get("belfry.pass", ids["pass"])["authentik_user_id"]}
