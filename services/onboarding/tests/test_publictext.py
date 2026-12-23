"""E-mail addresses and phone numbers hidden on the public website (PRIV-53, publictext.py)."""

# ruff: noqa: F811
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from belfry_onboarding import domains, publictext
from belfry_onboarding.app import create_app

from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import world  # noqa: F401 — fixtures
from .test_sales import shop  # noqa: F401 — fixtures
from .test_sales_offers import SITE, offers  # noqa: F401 — fixtures
from .test_webrequests import MEMBER, get, plain, reply, reqs  # noqa: F401 — fixtures

M, P = publictext.MAIL, publictext.PHONE
OWN = ["belfry.test", "old.test"]


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("text me on whatsapp +43 660 5550199", f"text me on whatsapp {P}"),
        ("0043 660 5550199.", f"{P}."),
        ("+43 660 5550199data, 0043 660 5550199x", f"{P}data, {P}x"),
        ("(+32) 470 12 34 56 ok", f"{P} ok"),
        ("+43(0)660 5550199", P),
        ("0470/12.34.56, thanks", f"{P}, thanks"),
        ("0470 12 34 56", P),
        ("02 123 45 67", P),
        ("(555) 123-4567 or 555-123-4567", f"{P} or {P}"),
        ("https://wa.me/436605550199?text=hi", P),
        ("[call me](tel:+436605550199)", "call me"),
        (
            "b@example.org, a@belfry.test, x@mail.old.test",
            f"{M}, a@belfry.test, x@mail.old.test",
        ),
        ("[me](mailto:bob@example.org)", "me"),
        ("bob@notbelfry.test", M),
    ],
)
def test_hidden(text, shown):
    assert publictext.hide(text, OWN) == shown


@pytest.mark.parametrize(
    "text",
    [
        "2027-01-25 to 2027-02-05",
        "25/01/2027 - 26/01/2027",
        "01.02.2027 10:00",
        "09:00 to 18:30, 2.6 km, 40% off",
        "€ 200 300 000",
        "BE68 5390 0754 7034",
        "https://example.org/a/status/1234567890123",
        "25 26 27 28 29 30 January",
        "nostr:npub1qqqqqqq0123456789",
        "@fosdem@fosstodon.org",
        "",
    ],
)
def test_left_alone(text):
    assert publictext.hide(text, OWN) == text


def test_the_api_and_the_page_hide_them_and_the_chat_event_does_not(reqs, monkeypatch):
    rsvc, relay, ada = reqs
    monkeypatch.setitem(SITE, "domains", domains.names(rsvc.settings))
    ours = f"hello@{domains.primary(rsvc.settings)}"
    text = f"**A room, ask bob@example.org**\n\nCall 0470 12 34 56 or {ours}"
    root = plain(relay, 1, text)
    comment = reply(relay, root, MEMBER, "whatsapp +43 660 5550199", 2)
    with TestClient(create_app(rsvc)) as c:
        listed, one = get(c, "/requests"), get(c, "/requests/1")
        assert listed.status_code == one.status_code == 200
        page = c.get(f"/requests/{root['id']}", headers={"Host": "belfry.test"})
        rows = c.get("/requests", headers={"Host": "belfry.test"})
    for r in (listed, one, page, rows):
        for secret in ("bob@", "12 34 56", "5550199"):
            assert secret not in r.text
    d = one.json()
    assert d["title"] == f"A room, ask {M}"
    assert P in d["body"] and ours in d["body"]
    assert next(x for x in d["timeline"] if x["type"] == "comment")["text"] == f"whatsapp {P}"
    assert P in page.text
    assert "5550199" in json.dumps(comment)  # what the chat reads is untouched
