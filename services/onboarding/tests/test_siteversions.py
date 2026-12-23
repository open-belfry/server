"""The website's versions from the belfry's snapshots, and going back to one (siteversions.py)."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from belfry_onboarding import homepage, siteversions, website


def snap(n: int, at: int, paths: dict[str, str], note: str = "") -> dict:
    return {
        "id": f"{n:064x}"[::-1],
        "kind": 5128,
        "created_at": at,
        "content": note,
        "pubkey": "a" * 64,
        "tags": [["path", p, s] for p, s in paths.items()],
    }


A, B, C = "1" * 64, "2" * 64, "3" * 64
ONE, TWO = {"/index.html": A}, {"/index.html": A, "/ios/index.html": B}
THREE = {"/index.html": C, "/ios/index.html": B}


def root(paths):
    return {"kind": 15128, "tags": [["path", p, s] for p, s in paths.items()]}


def test_newest_first_with_what_each_changed():
    got = siteversions.build([snap(2, 20, TWO), snap(1, 10, ONE), snap(3, 30, THREE)], root(THREE))
    assert [v.at for v in got] == [30, 20, 10]
    assert [v.current for v in got] == [True, False, False]
    assert [v.changed_paths for v in got] == [["/index.html"], ["/ios/index.html"], ["/index.html"]]
    assert siteversions.words(got[1]) == "1 added in /ios/"


def test_only_the_newest_of_two_same_versions_is_current():
    got = siteversions.build([snap(1, 10, ONE), snap(2, 20, TWO), snap(3, 30, ONE)], root(ONE))
    assert [v.current for v in got] == [True, False, False]


def test_a_cut_history_does_not_say_what_its_oldest_changed():
    got = siteversions.build([snap(1, 10, ONE), snap(2, 20, TWO)], None, complete=False)
    assert got[-1].change is None and "isn't known" in siteversions.words(got[-1])
    assert not any(v.current for v in got)


def test_the_code_has_a_preview_codes_form():
    assert re.fullmatch(website.CODE, siteversions.code_of("f0" * 32))


@pytest.fixture
def world(monkeypatch):
    got = siteversions.build([snap(1, 10, ONE), snap(2, 20, TWO)], root(TWO))
    calls, lines = [], []
    monkeypatch.setattr(siteversions, "versions", lambda svc: got)
    monkeypatch.setattr(
        homepage, "parse_config", lambda s: homepage.Config("nsite", pubkey="a" * 64)
    )
    monkeypatch.setattr(homepage, "publish", lambda *a: calls.append(a) or {"files": 1})
    monkeypatch.setattr(website, "changelog", lambda svc, text, tags=None: lines.append(text))
    svc = SimpleNamespace(settings=SimpleNamespace(nip05_domain="example.org"))
    return svc, got, calls, lines


def test_going_back_publishes_that_list_as_a_new_version(world):
    svc, got, calls, lines = world
    siteversions.roll_back(svc, got[1].id, "Ada")
    ((_, files, _, by, note, keep),) = calls
    assert files == {} and keep == ONE and by == "Ada" and "rolled back by Ada" in note
    assert "rolled back" in lines[0]


def test_going_back_refuses_the_current_and_unknown_versions(world):
    svc, got, calls, _ = world
    for bad in (got[0].id, "f" * 64):
        with pytest.raises(homepage.HomepageError):
            siteversions.roll_back(svc, bad, "Ada")
    assert calls == []
