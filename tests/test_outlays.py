"""Shared-login two-person outlays, exercised through public HTTP routes."""

from decimal import Decimal

import pytest

BASE = "/budget/outlays"


def create(client, **overrides):
    data = dict(
        name="Fælles udlæg", person1="Anna", person2="Bo", opened_on="2026-01-01"
    )
    data.update(overrides)
    return client.post(BASE + "/add", data=data, follow_redirects=False)


def record(client, url, **overrides):
    data = dict(
        kind="expense",
        payer="1",
        amount="100",
        occurred_on="2026-02-01",
        note="Dagligvarer",
    )
    data.update(overrides)
    return client.post(url + "/entries/add", data=data, follow_redirects=False)


def ledger(client, url):
    response = client.get(url)
    assert response.status_code == 200
    return response.context["ledger"]


def test_default_change_and_names_do_not_rewrite_expense_splits(authenticated_client):
    c = authenticated_client
    url = create(c, default_share1="60").headers["location"]
    assert record(c, url).status_code == 303
    assert ledger(c, url).expected1 == 6000
    response = c.post(
        url + "/edit",
        data=dict(
            name="Ferie",
            person1="Alma",
            person2="Bo",
            opened_on="2026-01-01",
            default_share1="25",
        ),
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert record(c, url).status_code == 303
    result = ledger(c, url)
    assert result.person1 == "Alma"
    assert result.default_share1 == 2500
    assert [e.share1 for e in result.entries] == [6000, 2500]
    assert result.expected1 == 8500


def test_settlements_are_partial_and_can_reverse_after_new_expenses(
    authenticated_client,
):
    c = authenticated_client
    url = create(c).headers["location"]
    record(c, url, amount="100")
    assert (
        record(
            c, url, kind="settlement", payer="2", amount="20", occurred_on="2026-02-02"
        ).status_code
        == 303
    )
    result = ledger(c, url)
    assert (result.balance, result.paid1, result.paid2) == (3000, 10000, 0)
    assert (result.expected1, result.expected2) == (5000, 5000)
    assert result.settled1 == 0 and result.settled2 == 2000
    assert (
        record(c, url, payer="2", amount="100", occurred_on="2026-02-03").status_code
        == 303
    )
    assert ledger(c, url).balance == -2000
    assert (
        record(
            c, url, kind="settlement", payer="1", amount="20", occurred_on="2026-02-04"
        ).status_code
        == 303
    )
    result = ledger(c, url)
    assert result.balance == 0
    assert result.paid1 == result.paid2 == 10000
    assert result.settled1 == result.settled2 == 2000


@pytest.mark.parametrize(
    "overrides",
    [
        dict(payer="1", amount="10", occurred_on="2026-02-02"),
        dict(payer="2", amount="50,01", occurred_on="2026-02-02"),
        dict(payer="2", amount="10", occurred_on="2026-01-31"),
    ],
)
def test_invalid_settlement_direction_overpayment_or_date_is_atomic(
    authenticated_client, overrides
):
    c = authenticated_client
    url = create(c).headers["location"]
    record(c, url)
    before = ledger(c, url)
    assert record(c, url, kind="settlement", **overrides).status_code == 400
    assert ledger(c, url) == before


def test_edit_expense_replays_history_and_preserves_settlement_validity(
    authenticated_client,
):
    c = authenticated_client
    url = create(c).headers["location"]
    record(c, url)
    record(c, url, kind="settlement", payer="2", amount="40", occurred_on="2026-03-01")
    before = ledger(c, url)
    endpoint = f"{url}/entries/{before.entries[0].id}/edit"
    for changes in [
        dict(amount="60"),
        dict(occurred_on="2026-04-01"),
        dict(payer="2"),
        dict(share1="90"),
    ]:
        data = dict(
            kind="expense",
            payer="1",
            amount="100",
            occurred_on="2026-02-01",
            note="Rettet",
            share1="50",
        )
        data.update(changes)
        assert c.post(endpoint, data=data, follow_redirects=False).status_code == 400
        assert ledger(c, url) == before
    data = dict(
        kind="expense",
        payer="1",
        amount="200",
        occurred_on="2026-02-02",
        note="Rettet æøå",
        share1="60",
    )
    assert c.post(endpoint, data=data, follow_redirects=False).status_code == 303
    result = ledger(c, url)
    assert result.balance == 4000
    assert result.entries[0].note == "Rettet æøå"
    assert result.entries[0].occurred_on == "2026-02-02"
    settlement_url = f"{url}/entries/{result.entries[1].id}/edit"
    data = dict(
        kind="settlement",
        payer="2",
        amount="30",
        occurred_on="2026-03-02",
        note="Delvis",
    )
    assert c.post(settlement_url, data=data, follow_redirects=False).status_code == 303
    assert ledger(c, url).balance == 5000


def test_delete_replays_history_and_deleting_ledger_removes_only_its_entries(
    authenticated_client, db_module
):
    c = authenticated_client
    url = create(c).headers["location"]
    other = create(c, name="Andet").headers["location"]
    record(c, url)
    record(c, other)
    record(c, url, kind="settlement", payer="2", amount="40", occurred_on="2026-03-01")
    before = ledger(c, url)
    assert (
        c.post(
            f"{url}/entries/{before.entries[0].id}/delete", follow_redirects=False
        ).status_code
        == 400
    )
    assert ledger(c, url) == before
    assert (
        c.post(
            f"{url}/entries/{before.entries[1].id}/delete", follow_redirects=False
        ).status_code
        == 303
    )
    assert ledger(c, url).balance == 5000
    assert c.post(url + "/delete", follow_redirects=False).status_code == 303
    assert c.get(url).status_code == 404
    assert len(ledger(c, other).entries) == 1
    with db_module.get_connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM outlay_entries WHERE user_id=?", (c.user_id,)
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize(
    "fields",
    [
        dict(person1=" bo ", person2="Bo"),
        dict(person1="Straße", person2="STRASSE"),
        dict(default_share1="60", default_share2="50"),
        dict(default_share1="101"),
        dict(default_share1="-1"),
        dict(default_share1="33,333"),
        dict(default_share1="NaN"),
        dict(default_share1="1e1"),
        dict(default_share1=""),
        dict(person1=""),
        dict(person2="x" * 121),
        dict(opened_on="2026-02-30"),
        dict(name="x" * 121),
    ],
)
def test_invalid_metadata_creates_nothing(authenticated_client, db_module, fields):
    c = authenticated_client
    assert create(c, **fields).status_code == 400
    with db_module.get_connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM outlay_ledgers WHERE user_id=?", (c.user_id,)
            ).fetchone()[0]
            == 0
        )


@pytest.mark.parametrize(
    "fields",
    [
        dict(share1="60", share2="50"),
        dict(share1="-1"),
        dict(share1="100,01"),
        dict(share1="0,001"),
        dict(share1=""),
        dict(share1="NaN"),
        dict(payer="3"),
        dict(kind="unknown"),
        dict(amount="0"),
        dict(amount="-1"),
        dict(amount="1,001"),
        dict(amount="1000000001"),
        dict(occurred_on="2025-12-31"),
        dict(occurred_on="20260201"),
        dict(note="x" * 501),
    ],
)
def test_invalid_record_is_transactional(authenticated_client, fields):
    c = authenticated_client
    url = create(c).headers["location"]
    before = ledger(c, url)
    assert record(c, url, **fields).status_code == 400
    assert ledger(c, url) == before


def test_advanced_demo_shows_outlays_with_history_and_simple_demo_is_empty(client):
    client.cookies.set("budget_session", "demo")
    client.cookies.set("demo_level", "advanced")
    result = client.get("/budget/goals").context["outlays"]
    assert len(result) >= 1
    example = ledger(client, f"{BASE}/{result[0].id}")
    assert {e.kind for e in example.entries} == {"expense", "settlement"}
    assert example.balance != example.difference
    client.cookies.set("demo_level", "simple")
    assert client.get("/budget/goals").context["outlays"] == []
    assert client.get(f"{BASE}/{result[0].id}").status_code == 404


def test_shared_account_wording_and_overview(authenticated_client):
    c = authenticated_client
    url = create(c).headers["location"]
    response = c.get("/budget/goals")
    assert "Lån, opsparinger og udlæg" in response.text
    assert "Kontoens fælles overblik" in response.text
    for phrase in (
        "Dine lån",
        "Dine opsparinger",
        "Kun dine egne poster",
        "dit budget",
        "din indkomst",
        "dine udgifter",
    ):
        assert phrase not in response.text
    assert [o.name for o in response.context["outlays"]] == ["Fælles udlæg"]
    assert url in response.text
    from tests.test_goals import create as create_goal

    goal_url = create_goal(c).headers["location"]
    assert "KUN DIG" not in c.get(goal_url).text


@pytest.mark.parametrize(
    "path",
    [
        "/1",
        "/add",
        "/1/edit",
        "/1/delete",
        "/1/entries/add",
        "/1/entries/1/edit",
        "/1/entries/1/delete",
    ],
)
def test_all_outlay_routes_require_authentication(client, path):
    response = (client.get if path == "/1" else client.post)(
        BASE + path, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/budget/login"


@pytest.mark.parametrize(
    "suffix",
    ["", "/edit", "/delete", "/entries/add", "/entries/1/edit", "/entries/1/delete"],
)
def test_owner_isolation_on_every_outlay_route(authenticated_client, db_module, suffix):
    from src import api

    c = authenticated_client
    url = create(c).headers["location"]
    record(c, url)
    before = ledger(c, url)
    other = db_module.create_user("intruder", "testpass123")
    api.SESSIONS[api.hash_token("intruder")] = other
    c.cookies.set("budget_session", "intruder")
    data = dict(
        name="Changed",
        person1="Anna",
        person2="Bo",
        opened_on="2026-01-01",
        kind="expense",
        payer="1",
        amount="1",
        occurred_on="2026-02-01",
    )
    response = (
        c.post(url + suffix, data=data, follow_redirects=False)
        if suffix
        else c.get(url)
    )
    assert response.status_code == 404
    assert c.get("/budget/goals").context["outlays"] == []
    api.SESSIONS[api.hash_token("owner")] = c.user_id
    c.cookies.set("budget_session", "owner")
    assert ledger(c, url) == before


@pytest.mark.parametrize("suffix", ["/edit", "/delete"])
def test_entry_is_scoped_to_parent_ledger(authenticated_client, suffix):
    c = authenticated_client
    url = create(c).headers["location"]
    second = create(c).headers["location"]
    record(c, url)
    entry_id = ledger(c, url).entries[0].id
    response = c.post(
        f"{second}/entries/{entry_id}" + suffix,
        data=dict(kind="expense", payer="1", amount="1", occurred_on="2026-02-01"),
        follow_redirects=False,
    )
    assert response.status_code == 404
    assert len(ledger(c, url).entries) == 1


@pytest.mark.parametrize(
    "path",
    [
        "/add",
        "/1/edit",
        "/1/delete",
        "/1/entries/add",
        "/1/entries/1/edit",
        "/1/entries/1/delete",
    ],
)
def test_demo_blocks_every_outlay_mutation(client, path):
    client.cookies.set("budget_session", "demo")
    client.cookies.set("demo_level", "advanced")
    before = client.get("/budget/goals").context["outlays"]
    assert client.post(BASE + path, follow_redirects=False).status_code == 303
    assert client.get("/budget/goals").context["outlays"] == before


def test_outlays_and_settlements_are_independent_of_budget(authenticated_client):
    c = authenticated_client
    before = c.get("/budget/api/chart-data").json()
    url = create(c).headers["location"]
    record(c, url)
    record(c, url, kind="settlement", payer="2", amount="30", occurred_on="2026-02-02")
    assert c.get("/budget/api/chart-data").json() == before


def test_metadata_start_date_correction_is_atomic(authenticated_client):
    c = authenticated_client
    url = create(c).headers["location"]
    record(c, url)
    before = ledger(c, url)
    data = dict(
        name="Changed",
        person1="Anna",
        person2="Bo",
        opened_on="2026-03-01",
        default_share1="75",
    )
    assert c.post(url + "/edit", data=data, follow_redirects=False).status_code == 400
    assert ledger(c, url) == before
    data["opened_on"] = "2026-01-15"
    assert c.post(url + "/edit", data=data, follow_redirects=False).status_code == 303
    assert ledger(c, url).opened_on == "2026-01-15"
    assert ledger(c, url).entries[0].share1 == 5000


def test_rounding_conserves_every_ore_and_cumulative_totals_can_exceed_input_cap(
    authenticated_client,
):
    c = authenticated_client
    url = create(c).headers["location"]
    for amount, share, expected in [
        ("0,01", "50", 1),
        ("0,01", "49,99", 0),
        ("0,03", "50", 2),
        ("1000000000", "33,33", 33330000000),
        ("1000000000", "66,67", 66670000000),
    ]:
        assert record(c, url, amount=amount, share1=share).status_code == 303
        result = ledger(c, url)
        e = result.entries[-1]
        assert e.expected1 == expected
        assert result.expected1 + result.expected2 == result.paid1 + result.paid2
    assert result.paid1 == 200000000005


def test_schema_initialization_is_additive_and_idempotent(
    authenticated_client, db_module
):
    from tests.test_goals import create as create_goal

    c = authenticated_client
    goal_url = create_goal(c).headers["location"]
    goal_before = c.get(goal_url).context["goal"]
    url = create(c).headers["location"]
    record(c, url)
    before = ledger(c, url)
    db_module.init_db()
    db_module.init_db()
    assert ledger(c, url) == before
    assert c.get(goal_url).context["goal"] == goal_before
    with db_module.get_connection() as conn:
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name='goals'"
        ).fetchone()[0]
        assert "CHECK(kind IN ('loan','savings'))" in sql


def test_backdated_expense_cannot_invalidate_later_settlement(authenticated_client):
    c = authenticated_client
    url = create(c).headers["location"]
    record(c, url)
    assert (
        record(
            c, url, kind="settlement", payer="2", amount="40", occurred_on="2026-03-01"
        ).status_code
        == 303
    )
    before = ledger(c, url)
    assert (
        record(c, url, payer="2", amount="100", occurred_on="2026-02-15").status_code
        == 400
    )
    assert ledger(c, url) == before


def test_same_day_entries_use_id_order_and_future_manual_records_count(
    authenticated_client,
):
    c = authenticated_client
    url = create(c).headers["location"]
    assert record(c, url, amount="100", occurred_on="2099-01-01").status_code == 303
    assert (
        record(
            c, url, kind="settlement", payer="2", amount="50", occurred_on="2099-01-01"
        ).status_code
        == 303
    )
    result = ledger(c, url)
    assert result.balance == 0
    assert result.entries[0].id < result.entries[1].id
    assert (
        c.post(
            f"{url}/entries/{result.entries[0].id}/delete", follow_redirects=False
        ).status_code
        == 400
    )


def test_create_shared_ledger_defaults_to_equal_split(authenticated_client):
    c = authenticated_client
    response = create(c)
    assert response.status_code == 303
    result = ledger(c, response.headers["location"])
    assert result.name == "Fælles udlæg"
    assert (result.person1, result.person2) == ("Anna", "Bo")
    assert result.default_share1 == 5000
    assert result.balance == 0
    assert result.entries == []


@pytest.mark.parametrize(
    "payer,share,expected1,balance",
    [
        ("1", None, 51, 50),
        ("2", None, 51, -51),
        ("1", "60", 61, 40),
        ("2", "33,33", 34, -34),
        ("1", "0", 0, 101),
        ("2", "100", 101, -101),
    ],
)
def test_expense_allocates_exact_ore_with_split_snapshot(
    authenticated_client, payer, share, expected1, balance
):
    c = authenticated_client
    url = create(c).headers["location"]
    fields = {} if share is None else {"share1": share}
    assert record(c, url, payer=payer, amount="1,01", **fields).status_code == 303
    result = ledger(c, url)
    assert result.paid1 == (101 if payer == "1" else 0)
    assert result.paid2 == (101 if payer == "2" else 0)
    assert result.expected1 == expected1
    assert result.expected2 == 101 - expected1
    assert result.balance == balance
    assert result.difference == result.paid1 - result.paid2
    assert result.entries[0].share1 == (
        5000 if share is None else int(Decimal(share.replace(",", ".")) * 100)
    )
