"""Loans/savings public HTTP seam: money, history and ownership."""

import pytest

BASE = "/budget/goals"


def test_store_creation_owns_parsing_and_rejects_invalid_goals(db_module):
    from src.db import goals as store

    owner = db_module.create_user("store-owner", "testpass123")
    form = dict(
        kind="loan",
        name="  Cykellån  ",
        opening="1.234,56",
        target="",
        opened_on="2026-01-01",
    )
    goal_id = store.add_goal(owner, form)
    goal = store.get_goal(owner, goal_id)
    assert goal.name == "Cykellån"
    assert goal.opening == goal.balance == 123456
    assert goal.target == 0
    for overrides in [
        dict(kind="other"),
        dict(name=" "),
        dict(name="x" * 121),
        dict(opening="0"),
        dict(opening="1,001"),
        dict(opening="1000000001"),
        dict(opened_on="2026-02-30"),
        dict(kind="savings", target="0"),
    ]:
        with pytest.raises(ValueError):
            store.add_goal(owner, form | overrides)
        assert store.list_goals(owner) == [goal]


def test_store_entry_validation_is_atomic(db_module):
    from src.db import goals as store

    owner = db_module.create_user("store-owner", "testpass123")
    goal_id = store.add_goal(
        owner,
        dict(
            kind="savings",
            name="Cykel",
            opening="10",
            target="100",
            opened_on="2026-01-01",
        ),
    )
    form = dict(kind="deposit", amount="0,01", occurred_on="2026-02-01", note="  Øre  ")
    entry_id = store.add_entry(owner, goal_id, form)
    before = store.get_goal(owner, goal_id)
    assert before.balance == 1001
    assert before.entries[0].amount == 1
    assert before.entries[0].note == "Øre"
    for overrides in [
        dict(amount="0"),
        dict(amount="-1"),
        dict(amount="1,001"),
        dict(amount="1000000001"),
        dict(amount="NaN"),
        dict(amount=None),
        dict(kind="repay"),
        dict(occurred_on="2026-02-30"),
        dict(occurred_on="2025-12-31"),
        dict(note="x" * 501),
        dict(kind="withdraw", amount="10,02"),
    ]:
        for write in (
            lambda overrides=overrides: store.add_entry(
                owner, goal_id, form | overrides
            ),
            lambda overrides=overrides: store.edit_entry(
                owner, goal_id, entry_id, form | overrides
            ),
        ):
            with pytest.raises(ValueError):
                write()
            assert store.get_goal(owner, goal_id) == before
    store.edit_entry(owner, goal_id, entry_id, form | dict(amount="0.10"))
    assert store.get_goal(owner, goal_id).balance == 1010
    store.edit_entry(owner, goal_id, entry_id, form | dict(amount="1000000000"))
    assert store.get_goal(owner, goal_id).balance == 100000001000


@pytest.mark.parametrize(
    "kind,positive,negative",
    [("loan", "borrow", "repay"), ("savings", "deposit", "withdraw")],
)
def test_store_history_corrections_and_ownership(db_module, kind, positive, negative):
    from src.db import goals as store

    owner = db_module.create_user("store-owner", "testpass123")
    other = db_module.create_user("store-other", "testpass123")
    metadata = dict(
        kind=kind,
        name="Historik",
        opening="1",
        target="100",
        opened_on="2026-01-01",
    )
    goal_id = store.add_goal(owner, metadata)
    second_id = store.add_goal(owner, metadata)
    funding = dict(kind=positive, amount="2", occurred_on="2026-02-01")
    funding_id = store.add_entry(owner, goal_id, funding)
    spending = dict(kind=negative, amount="3", occurred_on="2026-02-01")
    store.add_entry(owner, goal_id, spending)
    before = store.get_goal(owner, goal_id)
    assert before.balance == 0
    assert [e.kind for e in before.entries] == [positive, negative]
    for write in (
        lambda: store.delete_entry(owner, goal_id, funding_id),
        lambda: store.edit_entry(
            owner, goal_id, funding_id, funding | dict(amount="1")
        ),
        lambda: store.edit_entry(
            owner, goal_id, funding_id, funding | dict(occurred_on="2026-03-01")
        ),
        lambda: store.add_entry(
            owner, goal_id, spending | dict(occurred_on="2026-01-15")
        ),
        lambda: store.edit_goal(owner, goal_id, metadata | dict(opening="0,01")),
        lambda: store.edit_goal(
            owner, goal_id, metadata | dict(opened_on="2026-03-01")
        ),
    ):
        with pytest.raises(ValueError):
            write()
        assert store.get_goal(owner, goal_id) == before
    for write in (
        lambda: store.add_entry(other, goal_id, funding),
        lambda: store.edit_goal(other, goal_id, metadata),
        lambda: store.delete_goal(other, goal_id),
        lambda: store.edit_entry(other, goal_id, funding_id, funding),
        lambda: store.delete_entry(other, goal_id, funding_id),
        lambda: store.edit_entry(owner, second_id, funding_id, funding),
        lambda: store.delete_entry(owner, second_id, funding_id),
    ):
        with pytest.raises(LookupError):
            write()
        assert store.get_goal(owner, goal_id) == before
        assert store.get_goal(owner, second_id).entries == []
    store.edit_goal(owner, goal_id, metadata | dict(kind="other", name="Rettet"))
    after = store.get_goal(owner, goal_id)
    assert after.kind == kind
    assert after.name == "Rettet"
    assert after.entries == before.entries


def test_store_concurrent_repayments_cannot_overpay(db_module):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from src.db import goals as store

    owner = db_module.create_user("store-owner", "testpass123")
    goal_id = store.add_goal(
        owner,
        dict(
            kind="loan",
            name="Lån",
            opening="1",
            opened_on="2026-01-01",
        ),
    )
    start = Barrier(2)

    def repay():
        start.wait(timeout=10)
        try:
            store.add_entry(
                owner,
                goal_id,
                dict(
                    kind="repay",
                    amount="1",
                    occurred_on="2026-02-01",
                ),
            )
        except ValueError:
            return "rejected"
        return "saved"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: repay(), range(2)))
    assert sorted(results) == ["rejected", "saved"]
    goal = store.get_goal(owner, goal_id)
    assert goal.balance == 0
    assert len(goal.entries) == 1


def create(client, **overrides):
    data = dict(
        kind="loan",
        name="Cykellån",
        opening="1.234,56",
        target="",
        opened_on="2026-01-01",
    )
    data.update(overrides)
    return client.post(BASE + "/add", data=data, follow_redirects=False)


def test_read_models_are_typed_dataclasses(authenticated_client):
    from dataclasses import is_dataclass

    c = authenticated_client
    url = create(c).headers["location"]
    entry(c, url)
    goal = c.get(url).context["goal"]
    assert is_dataclass(goal)
    assert is_dataclass(goal.entries[0])


def test_start_date_correction_and_cumulative_totals(authenticated_client):
    c = authenticated_client
    url = create(c, opening="1000000000").headers["location"]
    assert entry(c, url, kind="borrow", amount="1000000000").status_code == 303
    assert c.get(url).context["goal"].balance == 200000000000
    before = c.get(url).context["goal"]
    data = dict(name="Cykellån", opening="1000000000", opened_on="2026-03-01")
    assert c.post(url + "/edit", data=data, follow_redirects=False).status_code == 400
    assert c.get(url).context["goal"] == before
    data["opened_on"] = "2026-01-15"
    assert c.post(url + "/edit", data=data, follow_redirects=False).status_code == 303
    assert c.get(url).context["goal"].opened_on == "2026-01-15"


def test_create_loan_with_exact_opening_balance(authenticated_client):
    c = authenticated_client
    response = create(c)
    assert response.status_code == 303
    detail = c.get(response.headers["location"])
    assert detail.status_code == 200
    goal = detail.context["goal"]
    assert goal.name == "Cykellån"
    assert goal.balance == 123456
    assert goal.borrowed == 123456
    assert goal.repaid == 0
    assert goal.progress == 0


def entry(client, url, **overrides):
    data = dict(
        kind="repay", amount="234,56", occurred_on="2026-02-01", note="Første afdrag"
    )
    data.update(overrides)
    return client.post(url + "/entries/add", data=data, follow_redirects=False)


def test_loan_repayments_and_additional_borrowing(authenticated_client):
    c = authenticated_client
    url = create(c).headers["location"]
    assert entry(c, url).status_code == 303
    assert (
        entry(c, url, kind="borrow", amount="500", occurred_on="2026-03-01").status_code
        == 303
    )
    goal = c.get(url).context["goal"]
    assert goal.balance == 150000
    assert goal.borrowed == 173456
    assert goal.repaid == 23456
    assert round(goal.progress, 2) == 13.52
    assert len(goal.entries) == 2
    assert goal.entries[0].note == "Første afdrag"


def test_savings_deposits_withdrawals_can_exceed_target(authenticated_client):
    c = authenticated_client
    url = create(
        c, kind="savings", name="Sommerferie", opening="", target="2.000"
    ).headers["location"]
    assert entry(c, url, kind="deposit", amount="2.500").status_code == 303
    assert entry(c, url, kind="withdraw", amount="100").status_code == 303
    goal = c.get(url).context["goal"]
    assert goal.opening == 0
    assert goal.target == 200000
    assert goal.balance == 240000
    assert goal.progress == 120


@pytest.mark.parametrize(
    "amount",
    [
        "NaN",
        "Infinity",
        "-1",
        "0",
        "1,001",
        "1.2345",
        "1000000001",
        "1e3",
        "",
        "1,2,3",
        "12.34,56",
    ],
)
def test_invalid_money_is_rejected_without_creating_loan(authenticated_client, amount):
    response = create(authenticated_client, opening=amount)
    assert response.status_code == 400
    assert "Beløb" in response.text


@pytest.mark.parametrize(
    "overrides",
    [
        dict(name=" "),
        dict(name="x" * 121),
        dict(kind="other"),
        dict(opened_on="2026-02-30"),
        dict(opened_on="20260101"),
        dict(opened_on=""),
        dict(kind="savings", target="0"),
    ],
)
def test_invalid_goal_fields_rejected(authenticated_client, overrides):
    assert create(authenticated_client, **overrides).status_code == 400


@pytest.mark.parametrize(
    "kind,overrides",
    [
        ("loan", dict(amount="1.234,57")),
        ("loan", dict(kind="deposit")),
        ("loan", dict(occurred_on="2025-12-31")),
        ("loan", dict(occurred_on="2026-02-30")),
        ("loan", dict(note="x" * 501)),
        ("loan", dict(amount="0,001")),
        ("savings", dict(kind="withdraw", amount="1.234,57")),
        ("savings", dict(kind="repay")),
    ],
)
def test_invalid_entry_is_atomic(authenticated_client, kind, overrides):
    c = authenticated_client
    url = create(c, kind=kind, target="2.000").headers["location"]
    assert entry(c, url, **overrides).status_code == 400
    assert c.get(url).context["goal"].entries == []


def test_correct_mistaken_entry(authenticated_client):
    c = authenticated_client
    url = create(c).headers["location"]
    entry(c, url)
    e = c.get(url).context["goal"].entries[0]
    response = c.post(
        f"{url}/entries/{e.id}/edit",
        data=dict(
            kind="repay", amount="200,05", occurred_on="2026-02-02", note="Rettet æøå"
        ),
        follow_redirects=False,
    )
    assert response.status_code == 303
    goal = c.get(url).context["goal"]
    assert goal.balance == 103451
    assert goal.entries[0].note == "Rettet æøå"


@pytest.mark.parametrize(
    "kind,positive,negative",
    [("loan", "borrow", "repay"), ("savings", "deposit", "withdraw")],
)
def test_deleting_funding_cannot_break_history(
    authenticated_client, kind, positive, negative
):
    c = authenticated_client
    url = create(c, kind=kind, target="2.000", opening="100").headers["location"]
    entry(c, url, kind=positive, amount="500")
    entry(c, url, kind=negative, amount="500", occurred_on="2026-03-01")
    entries = c.get(url).context["goal"].entries
    assert (
        c.post(
            f"{url}/entries/{entries[0].id}/delete", follow_redirects=False
        ).status_code
        == 400
    )
    assert len(c.get(url).context["goal"].entries) == 2
    assert (
        c.post(
            f"{url}/entries/{entries[1].id}/delete", follow_redirects=False
        ).status_code
        == 303
    )
    assert c.get(url).context["goal"].balance == 60000


def test_metadata_correction_preserves_valid_history(authenticated_client):
    c = authenticated_client
    url = create(c, kind="savings", opening="500", target="2.000").headers["location"]
    entry(c, url, kind="withdraw", amount="400")
    data = dict(name="Ny cykel", opening="300", target="3.000", opened_on="2026-01-01")
    assert c.post(url + "/edit", data=data, follow_redirects=False).status_code == 400
    assert c.get(url).context["goal"].opening == 50000
    data["opening"] = "500"
    assert c.post(url + "/edit", data=data, follow_redirects=False).status_code == 303
    goal = c.get(url).context["goal"]
    assert goal.name == "Ny cykel"
    assert goal.target == 300000
    assert goal.balance == 10000


def test_overview_only_lists_logged_in_users_goals(authenticated_client, db_module):
    from src import api

    c = authenticated_client
    own = create(c).headers["location"]
    other = db_module.create_user("other", "testpass123")
    api.SESSIONS[api.hash_token("other-session")] = other
    c.cookies.set("budget_session", "other-session")
    create(c, name="Hemmelig opsparing", kind="savings", target="3.000")
    c.cookies.clear()
    api.SESSIONS[api.hash_token("owner-session")] = c.user_id
    c.cookies.set("budget_session", "owner-session")
    page = c.get(BASE)
    assert page.status_code == 200
    assert [g.name for g in page.context["goals"]] == ["Cykellån"]
    assert "Hemmelig" not in page.text
    assert own in page.text


def test_advanced_demo_has_readonly_loan_and_savings(client):
    client.cookies.set("budget_session", "demo")
    client.cookies.set("demo_level", "advanced")
    goals = client.get(BASE).context["goals"]
    assert {g.kind for g in goals} == {"loan", "savings"}
    for goal in goals:
        detail = client.get(f"{BASE}/{goal.id}")
        assert detail.status_code == 200
        assert detail.context["demo_mode"] is True
        assert detail.context["goal"].entries
        assert entry(client, f"{BASE}/{goal.id}").status_code == 303
    assert create(client).status_code == 303
    assert client.get(BASE).context["goals"] == goals
    client.cookies.set("demo_level", "simple")
    assert client.get(BASE).context["goals"] == []


def test_delete_goal_removes_its_history_only(authenticated_client, db_module):
    c = authenticated_client
    url = create(c).headers["location"]
    entry(c, url)
    second = create(c, name="Andet lån").headers["location"]
    assert c.post(url + "/delete", follow_redirects=False).status_code == 303
    assert c.get(url).status_code == 404
    assert c.get(second).status_code == 200
    with db_module.get_connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM goal_entries WHERE user_id=?", (c.user_id,)
            ).fetchone()[0]
            == 0
        )


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/1",
        "/add",
        "/1/edit",
        "/1/delete",
        "/1/entries/add",
        "/1/entries/1/edit",
        "/1/entries/1/delete",
    ],
)
def test_all_routes_require_authentication(client, path):
    response = (client.get if path in ("", "/1") else client.post)(
        BASE + path, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/budget/login"


@pytest.mark.parametrize(
    "suffix",
    ["", "/edit", "/delete", "/entries/add", "/entries/1/edit", "/entries/1/delete"],
)
def test_other_users_cannot_access_or_mutate_goal(
    authenticated_client, db_module, suffix
):
    from src import api

    c = authenticated_client
    url = create(c).headers["location"]
    entry(c, url)
    before = c.get(url).context["goal"]
    other = db_module.create_user("intruder", "testpass123")
    api.SESSIONS[api.hash_token("intruder-session")] = other
    c.cookies.set("budget_session", "intruder-session")
    data = dict(
        kind="repay",
        name="Stolen",
        opening="100",
        amount="1",
        occurred_on="2026-04-01",
        opened_on="2026-01-01",
    )
    response = (
        c.post(url + suffix, data=data, follow_redirects=False)
        if suffix
        else c.get(url)
    )
    assert response.status_code == 404
    c.cookies.clear()
    api.SESSIONS[api.hash_token("owner-return")] = c.user_id
    c.cookies.set("budget_session", "owner-return")
    assert c.get(url).context["goal"] == before


@pytest.mark.parametrize("suffix", ["/edit", "/delete"])
def test_entry_id_must_belong_to_the_specified_goal(authenticated_client, suffix):
    c = authenticated_client
    url = create(c).headers["location"]
    second = create(c).headers["location"]
    entry(c, url)
    e = c.get(url).context["goal"].entries[0]
    response = c.post(
        f"{second}/entries/{e.id}" + suffix,
        data=dict(kind="repay", amount="1", occurred_on="2026-02-01"),
        follow_redirects=False,
    )
    assert response.status_code == 404
    assert len(c.get(url).context["goal"].entries) == 1


@pytest.mark.parametrize(
    "kind,positive,negative",
    [("loan", "borrow", "repay"), ("savings", "deposit", "withdraw")],
)
def test_backdating_or_reducing_funding_cannot_break_history(
    authenticated_client, kind, positive, negative
):
    c = authenticated_client
    url = create(c, kind=kind, target="1000", opening="100").headers["location"]
    entry(c, url, kind=positive, amount="500", occurred_on="2026-02-01")
    entry(c, url, kind=negative, amount="500", occurred_on="2026-03-01")
    before = c.get(url).context["goal"]
    e = before.entries[0]
    for data in [
        dict(kind=positive, amount="300", occurred_on="2026-02-01"),
        dict(kind=positive, amount="500", occurred_on="2026-04-01"),
    ]:
        assert (
            c.post(
                f"{url}/entries/{e.id}/edit", data=data, follow_redirects=False
            ).status_code
            == 400
        )
        assert c.get(url).context["goal"] == before
    assert (
        entry(c, url, kind=negative, amount="200", occurred_on="2026-01-15").status_code
        == 400
    )
    assert c.get(url).context["goal"] == before


@pytest.mark.parametrize(
    "path", ["/1/edit", "/1/delete", "/1/entries/1/edit", "/1/entries/1/delete"]
)
def test_demo_blocks_all_mutations(client, path):
    client.cookies.set("budget_session", "demo")
    client.cookies.set("demo_level", "advanced")
    before = client.get(BASE).context["goals"]
    assert client.post(BASE + path, follow_redirects=False).status_code == 303
    assert client.get(BASE).context["goals"] == before


def test_ledgers_do_not_change_budget_totals(authenticated_client):
    c = authenticated_client
    before = c.get("/budget/api/chart-data").json()
    url = create(c).headers["location"]
    entry(c, url)
    savings = create(c, kind="savings", target="1.000", opening="100").headers[
        "location"
    ]
    entry(c, savings, kind="deposit", amount="25")
    assert c.get("/budget/api/chart-data").json() == before


@pytest.mark.parametrize(
    "amount,expected",
    [("0,01", 1), ("0.10", 10), ("1.234,56", 123456), ("1000000000", 100000000000)],
)
def test_valid_money_keeps_exact_precision(authenticated_client, amount, expected):
    c = authenticated_client
    response = create(c, opening=amount)
    assert response.status_code == 303
    assert c.get(response.headers["location"]).context["goal"].balance == expected
