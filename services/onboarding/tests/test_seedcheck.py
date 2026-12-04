from __future__ import annotations

from types import SimpleNamespace

import pytest

from belfry_onboarding import seedcheck


class Signer:
    def __init__(self):
        self.seed = "unlocked"
        self.down = False

    def health(self):
        if self.down:
            raise ConnectionError("no")
        return {"status": "ok", "seed": self.seed}


@pytest.fixture
def svc(monkeypatch):
    seedcheck.reset()
    sent: list[tuple] = []
    monkeypatch.setattr(
        "belfry_onboarding.agentrequests.admins",
        lambda _svc: [{"email": "ada@example.org"}, {"email": ""}],
    )
    box = SimpleNamespace(
        settings=SimpleNamespace(signer="belfry", community_name="T"),
        keycast=Signer(),
        odoo=SimpleNamespace(
            mailer=SimpleNamespace(send=lambda to, subject, lines, **kw: sent.append((to, subject)))
        ),
        sent=sent,
    )
    yield box
    seedcheck.reset()


def test_an_unlocked_seed_says_nothing(svc):
    assert seedcheck.check(svc) is None and seedcheck.status_rows(svc) == []
    assert svc.sent == []


def test_a_locked_seed_is_a_row_and_one_mail_after_two_checks(svc):
    svc.keycast.seed = "locked"
    assert seedcheck.check(svc, now=0) is None and svc.sent == []  # once is not enough
    assert seedcheck.status_rows(svc) == []
    assert seedcheck.check(svc, now=300) == "locked"
    assert seedcheck.check(svc, now=600) == "locked"
    assert len(svc.sent) == 1 and svc.sent[0][0] == ["ada@example.org"]
    assert "nobody can join" in svc.sent[0][1]
    (row,) = seedcheck.status_rows(svc)
    assert row["name"] == "New members" and row["up"] is False
    assert "since 01 Jan 00:00 UTC" in row["detail"] and "locked" in row["detail"]
    # unlocked: the row goes; locked again later: told again
    svc.keycast.seed = "unlocked"
    assert seedcheck.check(svc) is None and seedcheck.status_rows(svc) == []
    svc.keycast.seed = "locked"
    seedcheck.check(svc)
    seedcheck.check(svc)
    assert len(svc.sent) == 2


def test_a_signer_that_does_not_answer_is_not_a_locked_seed(svc):
    svc.keycast.down = True
    for _ in range(3):
        assert seedcheck.check(svc) is None
    assert seedcheck.status_rows(svc) == [] and svc.sent == []
    # and it does not clear a lock that was seen
    svc.keycast.down = False
    svc.keycast.seed = "locked"
    seedcheck.check(svc)
    seedcheck.check(svc)
    svc.keycast.down = True
    assert seedcheck.check(svc) == "locked" and len(seedcheck.status_rows(svc)) == 1


def test_keycast_has_no_such_state(svc):
    svc.settings.signer = "keycast"
    svc.keycast.seed = "locked"
    assert seedcheck.check(svc) is None and seedcheck.check(svc) is None
    assert seedcheck.status_rows(svc) == []


def test_a_seed_that_is_not_a_seed(svc):
    svc.keycast.seed = "malformed"
    seedcheck.check(svc)
    seedcheck.check(svc)
    assert "cannot be read" in seedcheck.status_rows(svc)[0]["detail"]
