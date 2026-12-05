"""Offers that cover several tickets, grants, and a place to stay (docs/stays.md)."""

# ruff: noqa: F811
from __future__ import annotations

import json

from coincurve import PrivateKey
from fastapi.testclient import TestClient

from belfry_onboarding import events, mailer, places, sales, stays, webrequests, webthreads
from belfry_onboarding.app import create_app

from .test_events import D
from .test_guests import published, rsvc  # noqa: F401 — fixtures
from .test_roles import call, person, pk, world  # noqa: F401 — fixtures
from .test_sales import buy, shop  # noqa: F401 — fixtures
from .test_sales_console import CSRF, signed_in
from .test_sales_odoo import seller  # noqa: F401 — fixtures
from .test_sales_offers import body, offers, press  # noqa: F401 — fixtures
from .test_sales_stripe import stripe  # noqa: F401 — fixtures
from .test_testers import TESTER, envs, make_tester  # noqa: F401 — fixtures
from .test_ticket_sales import DAY, admissions, fair, order, tk  # noqa: F401
from .test_webrequests import H, ask, get, reqs  # noqa: F401 — fixtures
from .test_webthreads import WEB_IDENTITY

EVE = f"{D}:eve"
FULL = f"{D}:full"
ZIP = "ZP-9431"
PLACE = {"name": "Garden house", "bed": "room", "people": 2, "zip": ZIP}
NIGHTS = ["2027-01-25", "2027-01-26"]
RULE = {
    "full_from": 4,
    "full": {"percent": 100, "ticket": FULL},
    "night": {"percent": 40, "tickets": [DAY, EVE]},
}


def tickets(w, ada):
    tk(w, ada, "day", "Day ticket", ["price", "50", "EUR"])
    tk(w, ada, "eve", "Evening", ["price", "10", "EUR"])
    tk(w, ada, "full", "Full ticket", ["price", "200", "EUR"])


def rule(rsvc):
    rsvc.settings.osv_apps = False  # the belfry's own chat: a group has a link there
    sales.save_settings(rsvc, {"stay_reward": stays.clean_reward(rsvc, json.dumps(RULE))})


def stay(c, relay, key, **more):
    form = {"product": None, "label": "stay", "days": NIGHTS, "place": PLACE, **more}
    return ask(c, relay, key, **form)


def kim(c, key, **more):
    return order(c, key, **{"email": "kim@example.org", "name": "Kim Cook", **more})


def seen(c, key=None):
    r = (
        call(c, key, f"/events/{D}", method="GET")
        if key
        else c.get(f"/api/v1/events/{D}", headers=H)
    )
    return {t["id"]: t for t in r.json()["tickets"]}


def grant_of(rsvc, fid, n=0):
    f = sales.store(rsvc).offer(fid)
    return sales.store(rsvc).code(stays.codes_of(f)[n])


# ── §1, §2: several tickets, grants ─────────────────────────────────────────────────────────
def test_one_request_for_several_tickets_is_a_grant_per_ticket(fair, reqs, keycast):
    rsvc, w, ada, *_ = fair
    relay = reqs[1]
    tickets(w, ada)
    sales.save_settings(rsvc, {"tickets": True})
    me, other = PrivateKey(), PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        # the list is checked like the one ticket
        for bad in ([], [DAY, DAY], [DAY, 3], "x", [DAY] * 15):
            r = call(
                c,
                me,
                "/offers",
                {"name": "K", "email": "k@example.org", "offer": "x", "tickets": bad},
            )
            assert r.status_code == 422 and r.json()["error"] == "invalid", bad
        r = call(
            c,
            me,
            "/offers",
            {"name": "K", "email": "k@example.org", "offer": "x", "tickets": [DAY, f"{D}:nope"]},
        )
        assert r.status_code == 404 and r.json()["error"] == "unknown_ticket"
        fid, card, k = ask(c, relay, me, product=None, tickets=[DAY, EVE], percent=40)
        f = sales.store(rsvc).offer(fid)
        assert f["tickets"] == [DAY, EVE] and f["ticket"] == DAY
        assert ["ticket", DAY] in card["tags"] and ["ticket", EVE] in card["tags"]
        assert ["subject", "Kim Cook: 40% off 2 tickets"] in card["tags"]
        one = get(c, "/requests/1").json()
        assert one["tickets"] == [DAY, EVE]
        assert [(t["ticket"], t["ticket_title"], t["event_title"]) for t in one["ticket_list"]] == [
            (DAY, "Day ticket", "Garden day"),
            (EVE, "Evening", "Garden day"),
        ]
        assert "2 tickets: Day ticket · Garden day; Evening · Garden day" in card["content"]
        assert one["ticket"] == DAY and one["body"] == "I cook for 40 people on two evenings."
        assert "discount" not in seen(c, me)["day"]  # nothing before the approval
        mailer.SENT.clear()
        sales.decide_offer(rsvc, fid, 40, "", "Ada")
        webrequests.forget()
        text = body(mailer.SENT[-1])
        assert "40% off each of these tickets" in text and "no code to type" in text
        f = sales.store(rsvc).offer(fid)
        assert len(f["codes"]) == 2 and not any(code in text for code in f["codes"])
        # the author sees the discount on each ticket; nobody else does
        mine = seen(c, me)
        assert mine["day"]["discount"] == {"percent": 40, "request": 1}
        assert mine["eve"]["discount"] == {"percent": 40, "request": 1}
        assert "discount" not in mine["full"]
        assert all("discount" not in t for t in seen(c, other).values())
        assert all("discount" not in t for t in seen(c).values())
        # someone else, who knows the request's number, its id and the address: nothing
        r = order(c, other, email="kim@example.org")
        assert r.status_code == 201 and r.json()["total"]["percent_off"] == 0
        sales.cancel(rsvc, r.json()["order"], "test")
        r = order(c, other, email="kim@example.org", offer=fid)
        assert r.status_code == 403 and r.json()["error"] == "not_author"
        assert not grant_of(rsvc, fid)["used"] and not grant_of(rsvc, fid, 1)["used"]
        # the author, with no code and no offer named: each ticket once
        r = kim(c, me)
        assert r.status_code == 201, r.text
        assert r.json()["total"]["percent_off"] == 40
        first = r.json()["order"]
        assert sales.store(rsvc).order(first)["offer"] == fid
        r = kim(c, me, ticket=EVE)
        assert r.status_code == 201 and r.json()["total"]["percent_off"] == 40
        assert grant_of(rsvc, fid)["used"] == [first]
        assert grant_of(rsvc, fid, 1)["used"] == [r.json()["order"]]
        # a second order of the same ticket: the full price
        r = kim(c, me, email="kim2@example.org")
        assert r.status_code == 201 and r.json()["total"]["percent_off"] == 0
        assert grant_of(rsvc, fid)["used"] == [first]
        sales.cancel(rsvc, r.json()["order"], "test")
        r = kim(c, me, email="kim3@example.org", offer=fid)
        assert r.status_code == 409 and r.json()["error"] == "code_used"
        assert "discount" not in seen(c, me)["day"]
        got = get(c, "/requests/1", **{"X-Thread-Key": k}).json()["me"]
        assert got["redeemed"] is True
        assert [(g["tickets"], g["uses"], len(g["used"])) for g in got["grants"]] == [
            ([DAY], 1, 1),
            ([EVE], 1, 1),
        ]
        # a cancelled order gives its use back
        sales.cancel(rsvc, first, "test")
        assert grant_of(rsvc, fid)["used"] == []
        assert seen(c, me)["day"]["discount"] == {"percent": 40, "request": 1}
        r = kim(c, me)
        assert r.status_code == 201 and r.json()["total"]["percent_off"] == 40
        assert "me" not in get(c, "/requests/1").json()
        assert not any(code in json.dumps(got) for code in f["codes"])


def test_a_test_order_never_uses_a_grant_up(fair, reqs, keycast):
    rsvc, w, ada, *_ = fair
    relay = reqs[1]
    tickets(w, ada)
    make_tester(rsvc)
    t = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        fid, _card, _k = ask(
            c, relay, t, product=None, tickets=[DAY, EVE], email=TESTER, name="Tess", percent=100
        )
        sales.decide_offer(rsvc, fid, 100, "", "Ada")
        r = order(c, t, email=TESTER)
        assert r.status_code == 201, r.text
        assert r.json()["test"] is True and r.json()["total"]["percent_off"] == 100
        g = grant_of(rsvc, fid)
        assert g["used"] == [] and g["test_used"] == [r.json()["order"]]
        assert stays.grants(rsvc, sales.store(rsvc).offer(fid))[0]["used"] == []


def test_a_products_approval_applies_without_a_code_and_shows_in_products(fair, reqs, keycast):
    rsvc, _w, _ada, *_ = fair
    relay = reqs[1]
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        fid, _card, _k = ask(c, relay, me)
        sales.decide_offer(rsvc, fid, 100, "", "Ada")
        webrequests.forget()
        rows = call(c, me, "/products", method="GET").json()["products"]
        assert {p["id"]: p.get("discount") for p in rows} == {
            "village-2027": {"percent": 100, "request": 1},
            "friend": None,
        }
        for r in (call(c, PrivateKey(), "/products", method="GET"), get(c, "/products")):
            assert all("discount" not in p for p in r.json()["products"])
        r = buy(c, me, email="kim@example.org")
        assert r.status_code == 201 and r.json()["total"]["percent_off"] == 100
        assert grant_of(rsvc, fid)["used"] == [r.json()["order"]]
        rows = call(c, me, "/products", method="GET").json()["products"]
        assert all("discount" not in p for p in rows)


# ── §3: a place to stay ─────────────────────────────────────────────────────────────────────
def test_a_place_to_stay_is_checked_and_its_zip_is_never_public(fair, reqs, world, keycast):
    rsvc, w, ada, *_ = fair
    relay = reqs[1]
    tickets(w, ada)
    me = PrivateKey()
    base = {
        "name": "Kim Cook",
        "email": "kim@example.org",
        "offer": "Near the tram.",
        "label": "stay",
    }
    full = {**base, "days": NIGHTS, "place": PLACE}
    with TestClient(create_app(rsvc)) as c:
        r = call(c, me, "/offers", full)
        assert r.status_code == 409 and r.json()["error"] == "stays_off"
        rule(rsvc)
        for bad in (
            {**full, "ticket": DAY},
            {**full, "tickets": [DAY]},
            {**full, "percent": 40},
            {**full, "product": "village-2027"},
            {**full, "label": "food"},
            {**full, "kind": "sponsored"},
            {**full, "type": "talk"},
            {**base, "place": PLACE},
            {**full, "days": []},
            {**full, "days": [f"2027-03-{n:02d}" for n in range(1, 32)]},
            {**full, "place": {**PLACE, "bed": "tent"}},
            {**full, "place": {**PLACE, "name": ""}},
            {**full, "place": {**PLACE, "name": "x" * 61}},
            {**full, "place": {**PLACE, "people": 11}},
            {**full, "place": {**PLACE, "people": True}},
            {**full, "place": {**PLACE, "zip": "1" * 13}},
            {**full, "place": "here"},
        ):
            r = call(c, me, "/offers", bad)
            assert r.status_code == 422 and r.json()["error"] == "invalid", bad
        r = call(c, PrivateKey(), "/offers", full)
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["place"] == {"name": "Garden house", "bed": "room", "people": 2}
        assert got["reward"] == {"percent": 100, "what": "full", "count": 1, "tickets": [FULL]}
        assert got["label"] == "stay" and got["days"] == NIGHTS and ZIP not in r.text
        # 4 person-nights: the full grant; fewer: a day ticket's, once per person-night
        fid, card, k = stay(c, relay, me)
        f2, card2, _k2 = stay(
            c,
            relay,
            PrivateKey(),
            email="lou@example.org",
            name="Lou",
            place={**PLACE, "people": 1},
        )
        assert sales.store(rsvc).offer(fid)["place"]["zip"] == ZIP
        assert ["place", "Garden house", "room", "2"] in card["tags"]
        assert ["offer-label", "stay"] in card["tags"] and ["offer-days", *NIGHTS] in card["tags"]
        assert ["subject", "Kim Cook: a place to stay, Garden house"] in card["tags"]
        assert "Garden house · a room for 2 people · 2 nights" in card["content"]
        assert "100% off the full ticket" in card["content"]
        assert "40% off a day ticket, 2 times" in card2["content"]
        assert [b[1] for b in card["tags"] if b[0] == "button"] == ["offer-100", "offer-no"]
        rows = get(c, "/requests").json()
        one = get(c, "/requests/1").json()
        assert one["place"] == {"name": "Garden house", "bed": "room", "people": 2}
        assert (
            one["reward"]["what"] == "full"
            and one["body"] == "I cook for 40 people on two evenings."
        )
        two = get(c, "/requests/2").json()
        assert two["reward"] == {"percent": 40, "what": "night", "count": 2, "tickets": [DAY, EVE]}
        assert two["percent_asked"] == 40 and one["percent_asked"] == 100
        # the author reads their own zip; the admins see it in the console
        mine = get(c, "/requests/1", **{"X-Thread-Key": k}).json()
        assert mine["me"]["place"]["zip"] == ZIP and mine["me"]["grants"] == []
        assert call(c, me, f"/offers/{fid}", method="GET").json()["place"]["zip"] == ZIP
        sales.decide_offer(rsvc, f2, 40, "", "Ada")
        webrequests.forget()
        g = grant_of(rsvc, f2)
        assert g["tickets"] == ["ticket:" + DAY, "ticket:" + EVE] and g["uses"] == 2
        assert g["percent"] == 40 and g["bound_email"] == "lou@example.org"
        again = get(c, "/requests/2").json()
    # never public: no relay event, no public answer, no mail to anyone, no card
    public = json.dumps([relay.events, w.grp.events, w.comm.events, rows, one, two, again, got])
    assert ZIP not in public
    assert not any(ZIP in m.as_string() for m in mailer.SENT)
    rsvc.settings.pass_page_oidc_client_secret = "x"
    rsvc.settings.pass_page_secret = "p" * 32
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, world[4])
        page = c.get("/sales", headers=H).text
        assert f"zip {ZIP}" in page and "an approval gives 100% off the full ticket" in page


def test_the_reward_rule_is_a_setting_checked_when_saved(fair, reqs, world):
    rsvc, w, ada, *_ = fair
    tickets(w, ada)
    rsvc.settings.pass_page_oidc_client_secret = "x"
    rsvc.settings.pass_page_secret = "p" * 32
    with TestClient(create_app(rsvc), base_url="https://belfry.belfry.test") as c:
        signed_in(c, rsvc, world[4])

        def save(text):
            c.post("/sales/stays", data={"csrf": CSRF, "stay_reward": text}, headers=H)
            return sales.settings(rsvc)["stay_reward"]

        for bad in (
            "nonsense",
            "[]",
            json.dumps({**RULE, "more": 1}),
            json.dumps({**RULE, "full_from": 0}),
            json.dumps({**RULE, "full": {"percent": 10, "ticket": FULL}}),
            json.dumps({**RULE, "full": {"percent": 100, "ticket": FULL, "product": "friend"}}),
            json.dumps({**RULE, "full": {"percent": 100, "ticket": f"{D}:nope"}}),
            json.dumps({**RULE, "full": {"percent": 100, "product": "nope"}}),
            json.dumps({**RULE, "night": {"percent": 40, "tickets": []}}),
            json.dumps({**RULE, "night": {"percent": 40, "tickets": [DAY, f"{D}:nope"]}}),
        ):
            assert save(bad) is None, bad
        assert save(json.dumps(RULE)) == RULE
        assert "Garden" not in c.get("/sales", headers=H).text  # no offers: only the form
        pass_rule = {**RULE, "full": {"percent": 100, "product": "village-2027"}}
        assert save(json.dumps(pass_rule)) == pass_rule
        f = {"place": PLACE, "days": NIGHTS, "state": "open"}
        assert stays.reward(rsvc, f) == {
            "percent": 100,
            "what": "full",
            "count": 1,
            "product": "village-2027",
        }
        assert save("") is None and stays.reward(rsvc, f) is None


# ── §4: approved: a member, and the steward of their house ──────────────────────────────────
def houses(w, kind):
    return [
        e
        for e in w.grp.events
        if e["kind"] == kind
        and any(t[0] == "h" and t[1].startswith("pod-house-") for t in e["tags"])
    ]


def test_an_approved_host_is_a_member_and_the_steward_of_their_house(
    fair, reqs, keycast, monkeypatch
):
    rsvc, w, ada, *_ = fair
    relay = reqs[1]
    tickets(w, ada)
    rule(rsvc)
    me = PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        fid, card, k = stay(c, relay, me)
        assert houses(w, 9007) == []  # nothing before the approval
        # no account can be made just now: the approval stands, its house waits
        mailer.SENT.clear()
        from belfry_onboarding import actions, apps

        monkeypatch.setattr(apps, "admin_pubkeys", lambda svc: {pk(ada)})
        monkeypatch.setattr(actions, "_name", lambda svc, key: "Ada")
        res = press(rsvc, card, "offer-100", pk(ada))
        assert res.status == "ok" and res.text == "Approved by Ada."
        f = sales.store(rsvc).offer(fid)
        assert f["state"] == "accepted" and f["house"]["tries"] == 1 and not f["house"].get("done")
        assert f["reward"] == {"percent": 100, "what": "full", "count": 1, "tickets": [FULL]}
        text = body(mailer.SENT[-1])
        assert "100% off the full ticket" in text and "no code to type" in text
        assert "pod-house-" not in text and f["code"] not in text
        g = grant_of(rsvc, fid)
        assert g["product"] == "ticket:" + FULL and g["uses"] == 1 and g["percent"] == 100
        assert houses(w, 9007) == []
        webrequests.forget()
        mine = get(c, "/requests/1", **{"X-Thread-Key": k}).json()["me"]
        assert "group_url" not in mine and len(mine["grants"]) == 1
        # the round: the account of the proven address, a member on that key, then the group;
        # the relay refuses the group's name once
        monkeypatch.setattr(webthreads, "web_identity", WEB_IDENTITY)
        real = events.publish
        fail = {"n": 1}

        def flaky(svc, kind, tags, content=""):
            if kind == 9002 and fail["n"]:
                fail["n"] -= 1
                return False
            return real(svc, kind, tags, content)

        monkeypatch.setattr(events, "publish", flaky)
        assert stays.round(rsvc) == 0
        h = sales.store(rsvc).offer(fid)["house"]
        assert h["member"] is True and h["group"].startswith("pod-house-") and not h.get("made")
        assert len(h["group"]) == len("pod-house-") + 6 and h["tries"] == 2
        pubkey = h["pubkey"]
        assert places.member_key(rsvc, pubkey) is not None  # a member on the same key
        assert len(houses(w, 9007)) == 1
        mailer.SENT.clear()
        assert stays.round(rsvc) == 1
        h2 = sales.store(rsvc).offer(fid)["house"]
        assert h2["done"] is True and h2["group"] == h["group"] and h2["pubkey"] == pubkey
        # approving twice, and more rounds: nothing twice
        r = press(rsvc, card, "offer-100", pk(ada))
        assert r.status == "error"
        assert stays.round(rsvc) == 0 and stays.settle(rsvc, fid) is True
        (made,) = houses(w, 9007)
        group = h["group"]
        assert ["closed"] in made["tags"] and ["private"] in made["tags"]
        assert ["by", pubkey] in made["tags"]
        (meta,) = houses(w, 9002)
        for tag in (
            ["h", group],
            ["name", "Garden house"],
            ["closed"],
            ["private"],
            ["house", "1"],
        ):
            assert tag in meta["tags"], tag
        assert not [t for t in meta["tags"] if t[0] == "request"]  # never names the request
        (admin,) = houses(w, 9000)
        assert ["p", pubkey, "admin"] in admin["tags"] and ["role", "admin"] in admin["tags"]
        # never announced: nothing but the group's own three events names it
        named = [
            e for e in [*w.grp.events, *w.comm.events, *relay.events] if group in json.dumps(e)
        ]
        assert sorted(e["kind"] for e in named) == [9000, 9002, 9007]
        # its link: for the author alone (the mail that follows, their own views)
        url = f"https://chat.belfry.test/#/c/{group}"
        late = [m for m in mailer.SENT if "Your house's group" in m["Subject"]]
        assert len(late) == 1 and late[0]["To"] == "kim@example.org" and url in body(late[0])
        webrequests.forget()
        mine = get(c, "/requests/1", **{"X-Thread-Key": k}).json()
        assert mine["me"]["group_url"] == url
        assert call(c, me, f"/offers/{fid}", method="GET").json()["group_url"] == url
        for public in (get(c, "/requests/1"), get(c, "/requests")):
            assert group not in public.text and "group_url" not in public.text
        r = call(c, PrivateKey(), "/requests/1", method="GET")
        assert group not in r.text and "me" not in r.json()
        # the full ticket, with no code: theirs once (the tickets' switch is off: nothing sold)
        r = kim(c, me, ticket=FULL)
        assert r.status_code == 201, r.text
        assert r.json()["total"]["percent_off"] == 100 and r.json()["state"] == "active"
        r = kim(c, PrivateKey(), ticket=FULL)
        assert r.status_code == 409 and r.json()["error"] == "tickets_off"


def test_approved_at_once_the_mail_carries_the_group_and_a_decline_makes_nothing(
    fair, reqs, keycast, monkeypatch
):
    rsvc, w, ada, *_ = fair
    relay = reqs[1]
    tickets(w, ada)
    rule(rsvc)
    sales.save_settings(rsvc, {"tickets": True})
    me, lou = PrivateKey(), PrivateKey()
    with TestClient(create_app(rsvc)) as c:
        fid, _card, _k = stay(c, relay, me, place={**PLACE, "people": 1})
        f2, _card2, _k2 = stay(c, relay, lou, email="lou@example.org", name="Lou")
        monkeypatch.setattr(webthreads, "web_identity", WEB_IDENTITY)
        mailer.SENT.clear()
        sales.decide_offer(rsvc, f2, 0, "", "Ada")
        assert houses(w, 9007) == [] and "house" not in sales.store(rsvc).offer(f2)
        # an admin approves another amount from the console's form: the rule's shape, theirs
        sales.decide_offer(rsvc, fid, 60, "", "Ada")
        f = sales.store(rsvc).offer(fid)
        assert f["house"]["done"] is True and len(houses(w, 9007)) == 1
        assert f["reward"] == {"percent": 60, "what": "night", "count": 2, "tickets": [DAY, EVE]}
        text = body(mailer.SENT[-1])
        assert "60% off a day ticket, 2 times" in text
        assert f"https://chat.belfry.test/#/c/{f['house']['group']}" in text
        assert not [m for m in mailer.SENT if "Your house's group" in m["Subject"]]
        assert stays.round(rsvc) == 0 and len(houses(w, 9007)) == 1
        # two person-nights: two day tickets at 60%, a third at the full price
        webrequests.forget()
        assert seen(c, me)["day"]["discount"] == {"percent": 60, "request": 1}
        a = kim(c, me)
        b = kim(c, me, ticket=EVE)
        assert a.json()["total"]["percent_off"] == 60 and b.json()["total"]["percent_off"] == 60
        assert "discount" not in seen(c, me)["day"]
        g = grant_of(rsvc, fid)
        assert g["used"] == [a.json()["order"], b.json()["order"]] and g["uses"] == 2
        r = kim(c, me, email="kim2@example.org")
        assert r.json()["total"]["percent_off"] == 0
        # the rule is gone: an open request can't be approved, and nothing is made
        f3, _c3, _k3 = stay(c, relay, PrivateKey(), email="mo@example.org", name="Mo")
        sales.save_settings(rsvc, {"stay_reward": None})
        try:
            sales.decide_offer(rsvc, f3, 100, "", "Ada")
            raise AssertionError("approved without a rule")
        except Exception as exc:  # noqa: BLE001
            assert getattr(exc, "error", "") == "stays_off"
        assert sales.store(rsvc).offer(f3)["state"] == "open"
