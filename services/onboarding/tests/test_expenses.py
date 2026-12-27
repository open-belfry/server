"""Shared expenses (docs/expenses.md) against docs/expenses-vectors.json. The cases were made by the
web chat's module; what follows works each one out again on its own, so the two check each other."""

from __future__ import annotations

import json
import pathlib

import pytest

from belfry_onboarding import expenses

V = json.loads(
    (pathlib.Path(__file__).parents[3] / "docs" / "expenses-vectors.json").read_text("utf-8")
)


def place_ok(e, people):
    if e["created_at"] > e.get("outer", e["created_at"]) + 300:  # dated ahead of its 8572
        return False
    hs = [t for t in e["tags"] if t[0] == "h"]
    if people is None:
        return len(hs) == 1
    ps = {t[1] for t in e["tags"] if t[0] == "p"}
    return not hs and ps == set(people) and e["pubkey"] in people


def counts(e, people=None):
    rec = expenses.read(e) if place_ok(e, people) else None
    if rec and people and not {*rec["payers"], *rec["shares"]} <= set(people):
        return None
    return rec


def rows(parts):
    return {p["who"]: p["amount"] for p in parts}


def current(events):
    """{id: the version that counts} by docs/expenses.md §2."""
    out = {}
    for e in events:
        if e["kind"] == 2110 and counts(e):
            edits = [
                x
                for x in events
                if x["kind"] == 1010
                and ["e", e["id"]] in x["tags"]
                and x["created_at"] >= e["created_at"]
                and counts(x)
            ]
            top = max((x["created_at"] for x in edits), default=0)
            last = min(
                (x for x in edits if x["created_at"] == top), key=lambda x: x["id"], default=e
            )
            out[e["id"]] = {**counts(last), "id": last["id"]}
            if last is e:
                out[e["id"]]["removed"] = False
    return out


def test_the_currencies_are_the_same_everywhere():
    assert expenses.UNITS == V["units"]


@pytest.mark.parametrize("c", V["read"], ids=lambda c: c["name"])
def test_which_records_count(c):
    rec = counts(c["event"], c["people"])
    if "dropped" in c:
        assert rec is None
        return
    v = c["version"]
    for k in ("type", "title", "amount", "unit", "date", "removed"):
        assert rec[k] == v[k]
    assert rec["payers"] == rows(v["payers"]) and rec["shares"] == rows(v["shares"])


@pytest.mark.parametrize("c", V["histories"], ids=lambda c: c["name"])
def test_which_version_counts(c):
    got = current(c["events"])
    assert {r["id"] for r in c["records"]} == set(got)
    for r in c["records"]:
        now = got[r["id"]]
        assert now["id"] == r["now"]["id"] and now["removed"] == r["now"]["removed"]
        assert now["amount"] == r["now"]["amount"] and now["title"] == r["now"]["title"]


@pytest.mark.parametrize("c", V["splits"], ids=lambda c: c["name"])
def test_the_odd_cents(c):
    weights = {p["who"]: p["weight"] for p in c["people"]}
    total = sum(weights.values())
    if c["shares"] is None:
        assert not weights or min(weights.values()) < 1 or c["amount"] < len(weights)
        return
    # hand out cent by cent: always to the one furthest below their exact part
    got = {k: c["amount"] * w // total for k, w in weights.items()}
    order = sorted(weights, key=lambda k: (-(c["amount"] * weights[k] % total), k != c["first"], k))
    for k in order[: c["amount"] - sum(got.values())]:
        got[k] += 1
    assert rows(c["shares"]) == got and sum(got.values()) == c["amount"]


def pay(balance):
    left, out = dict(balance), []
    while any(left.values()):
        frm = min(left, key=lambda k: (left[k], k))
        to = min(left, key=lambda k: (-left[k], k))
        n = min(-left[frm], left[to])
        out.append({"from": frm, "to": to, "amount": n})
        left[frm] += n
        left[to] -= n
    return out


@pytest.mark.parametrize("c", V["accounts"], ids=lambda c: c["name"])
def test_balances(c):
    got: dict[str, dict[str, int]] = {}
    for rec in current(c["events"]).values():
        for k, n in expenses.effect(rec).items():
            unit = got.setdefault(rec["unit"], {})
            unit[k] = unit.get(k, 0) + n
    got = {u: {k: n for k, n in b.items() if n} for u, b in got.items()}
    got = {u: b for u, b in got.items() if b}
    assert got == c["balances"]
    assert all(sum(b.values()) == 0 for b in got.values())
    assert {u: pay(b) for u, b in got.items()} == c["settle"]


@pytest.mark.parametrize("c", V["settles"], ids=lambda c: c["name"])
def test_who_pays_whom(c):
    assert pay(c["balances"]) == c["payments"]
    assert len(c["payments"]) <= max(0, len(c["balances"]) - 1)


@pytest.mark.parametrize("c", V["write"], ids=lambda c: c["name"])
def test_what_an_app_writes_counts(c):
    e = {"content": c["content"], "tags": c["tags"], "pubkey": "a" * 64}
    rec = expenses.read(e)
    assert (
        rec
        and rec["amount"] == c["draft"]["amount"]
        and rec["shares"] == rows(c["draft"]["shares"])
    )


@pytest.mark.parametrize("c", V["settings"], ids=lambda c: c["name"])
def test_whether_expenses_are_on(c):
    said = []
    for e in c["events"]:
        tags = [t for t in e["tags"] if t[0] == "expenses"]
        if len(tags) != 1 or len(tags[0]) < 3:
            continue
        _, who, unit = tags[0][:3]
        if expenses.setting_tag({"who": who, "unit": unit}) is None:
            continue
        if c["people"] is None:
            ok = e["kind"] in (9007, 9002, 39000)
        else:
            ok = e["kind"] == 30078 and ["d", "belfry:expenses"] in e["tags"] and who != "stewards"
            ok = ok and place_ok(e, c["people"])
        if ok:
            said.append((-e["created_at"], e["id"], who, unit))
    if not said:
        assert c["setting"] is None
        assert c["people"] is not None or expenses.setting(c["events"], "kitchen") is None
        return
    _, _, who, unit = min(said)
    if c["people"] is None:
        assert expenses.setting(c["events"], "kitchen") == ["expenses", who, unit]
    want = {"on": who != "off", "who": "stewards" if who == "off" else who, "unit": unit}
    assert c["setting"] == want


@pytest.mark.parametrize("c", V["silent"], ids=lambda c: c["name"])
def test_whose_copy_is_silent(c):
    e = c["event"]
    concerned = {t[1] for t in e["tags"] if t[0] in ("payer", "share")} - {e["pubkey"]}
    told = concerned if e["kind"] == 2110 else set()
    assert c["copies"] == {k: k not in told for k in c["copies"]}


def own(rec, who):
    return rec["type"] == "transfer" and bool({*rec["payers"], *rec["shares"]} & set(who))


@pytest.mark.parametrize("c", V["offers"], ids=lambda c: c["name"])
def test_who_may_settle(c):
    on = bool(c["setting"] and c["setting"]["on"])
    assert c["settle"] == (on and bool(set(c["payment"].values()) & set(c["who"])))


@pytest.mark.parametrize("c", V["rights"], ids=lambda c: c["name"])
def test_ones_own_repayment_where_only_stewards_add(c):
    added = next(e for e in c["events"] if e["kind"] == 2110)
    now = current(c["events"])[added["id"]]
    last = next(e for e in c["events"] if e["id"] == now["id"])
    s, author, viewer = c["setting"], c["author"], c["viewer"]
    assert added["pubkey"] in author["who"]

    def theirs(who):
        return own(counts(added), who) and own(now, who)

    everyone = s["who"] == "everyone"
    assert c["marked"] == (
        s["on"] and not everyone and not author["steward"] and not theirs(author["who"])
    )
    may = s["on"] and (everyone or viewer["steward"])
    mine = added["pubkey"] in viewer["who"] and theirs(viewer["who"])
    back = not now["removed"] or last["pubkey"] in viewer["who"]
    assert c["change"] == (may or (s["on"] and mine and back))


@pytest.mark.parametrize("c", V["changes"], ids=lambda c: c["name"])
def test_what_ones_own_repayment_may_become(c):
    rec, s, d = counts(c["events"][0]), c["setting"], c["draft"]
    assert own(rec, c["viewer"]["who"]) and c["events"][0]["pubkey"] in c["viewer"]["who"]
    people = {p["who"] for p in d["payers"] + d["shares"]}
    same = d["type"] == "transfer" and people == {*rec["payers"], *rec["shares"]}
    free = s["who"] == "everyone" or c["viewer"]["steward"]
    assert c["allowed"] == (s["on"] and (free or same))


def test_two_settings_of_the_same_second():
    """The lowest id counts, as on every device."""
    made = [
        {
            "id": i * 64,
            "kind": 9002,
            "created_at": 5,
            "tags": [["h", "pod"], ["expenses", w, "eur"]],
        }
        for i, w in (("b", "off"), ("a", "everyone"))
    ]
    for found in (made, made[::-1]):
        assert expenses.setting(found, "pod") == ["expenses", "everyone", "eur"]
    assert expenses.setting(made, "other") is None


def test_the_setting():
    assert expenses.setting_tag({"who": "stewards", "unit": "eur"}) == [
        "expenses",
        "stewards",
        "eur",
    ]
    for bad in (
        None,
        "eur",
        {},
        {"who": "all", "unit": "eur"},
        {"who": "off"},
        {"who": ["off"], "unit": "eur"},
        {"who": "off", "unit": "EUR"},
        {"who": "off", "unit": "zzz"},
    ):
        assert expenses.setting_tag(bad) is None


def test_what_people_are_told():
    dinner = next(c["event"] for c in V["read"] if c["name"] == "an equal expense")
    lines = expenses.told(dinner, "Ana")
    assert dinner["pubkey"] not in lines
    assert sorted(lines.values()) == [
        "Ana added 🍕 Dinner, €42.50 · you owe €14.16",
        "Ana added 🍕 Dinner, €42.50 · you owe €14.17",
    ]
    back = next(c["event"] for c in V["read"] if c["name"] == "a transfer without a title")
    assert list(expenses.told(back, "Ben").values()) == ["Ben added a transfer, €20.00 · to you"]
    named = expenses.told({**back, "content": "Ben paid Ana back"}, "Ben")
    assert list(named.values()) == ["Ben added a transfer, €20.00 · to you · Ben paid Ana back"]
    assert expenses.money(4250, "kwd") == "KWD 4.250" and expenses.money(5, "jpy") == "JPY 5"
    assert expenses.told({**dinner, "tags": dinner["tags"][1:]}, "Ana") == {}


def test_the_records_in_the_skill_count():
    """What an agent copies from skills/belfry-expenses is a record every app counts."""
    text = (
        pathlib.Path(__file__).parents[3] / "skills" / "belfry-expenses" / "SKILL.md"
    ).read_text("utf-8")
    keys = {"Ana": "a" * 64, "Ben": "b" * 64, "Chloé": "c" * 64}
    got = []
    for block in text.split("```")[1::2]:
        rows = [x[: x.index("]") + 1] for x in block.splitlines() if x.startswith("[")]
        tags = [json.loads(x) for x in rows]
        for t in tags:
            t[:] = [next((k for n, k in keys.items() if v == f"<{n}'s key>"), v) for v in t]
        rec = expenses.read({"tags": tags, "content": "", "pubkey": keys["Ana"]})
        assert rec, block
        got.append((rec["type"], expenses.effect(rec)))
    assert got == [
        ("expense", {keys["Ana"]: 2833, keys["Ben"]: -1417, keys["Chloé"]: -1416}),
        ("transfer", {keys["Ben"]: 2000, keys["Ana"]: -2000}),
    ]
