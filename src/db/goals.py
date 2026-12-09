"""Independent loan and savings ledgers.

Writes accept form mappings (money in kroner), validate them and store integer
øre exactly once. Callers need no pre-parsing. Owned history changes are replayed
and saved together in a BEGIN IMMEDIATE transaction, or rejected unchanged.
"""

from dataclasses import asdict, dataclass, field, replace
from typing import TypedDict

from ..goal_validation import goal_fields, money, text_field, valid_date
from .connection import get_connection, transaction


@dataclass
class GoalEntry:
    id: int
    kind: str
    amount: int
    occurred_on: str
    note: str
    user_id: int = 0
    goal_id: int = 0

    @property
    def form_data(self):
        return asdict(self)


@dataclass
class Goal:
    id: int
    kind: str
    name: str
    opening: int
    target: int
    opened_on: str
    user_id: int = 0
    balance: int = 0
    borrowed: int = 0
    repaid: int = 0
    progress: float = 0
    entries: list[GoalEntry] = field(default_factory=list)


def create_tables(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS goals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('loan','savings')), name TEXT NOT NULL,
        opening INTEGER NOT NULL, target INTEGER NOT NULL DEFAULT 0, opened_on TEXT NOT NULL
    )""")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_goals_owner ON goals(user_id, id)")
    cur.execute("""CREATE TABLE IF NOT EXISTS goal_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, goal_id INTEGER NOT NULL,
        kind TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount > 0),
        occurred_on TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        FOREIGN KEY(goal_id) REFERENCES goals(id)
    )""")
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_goal_entries_owner ON goal_entries(user_id, goal_id, occurred_on, id)"
    )


def summary(goal, entries=()) -> Goal:
    goal = Goal(**dict(goal))
    goal.entries = [GoalEntry(**dict(row)) for row in entries]
    goal.borrowed = goal.opening + sum(
        e.amount for e in goal.entries if e.kind == "borrow"
    )
    goal.repaid = sum(e.amount for e in goal.entries if e.kind == "repay")
    goal.balance = goal.borrowed - goal.repaid
    goal.progress = 100 * goal.repaid / goal.borrowed if goal.borrowed else 0
    if goal.kind == "savings":
        goal.balance = goal.opening + sum(
            e.amount * (1 if e.kind == "deposit" else -1) for e in goal.entries
        )
        goal.progress = 100 * goal.balance / goal.target
    return goal


def _get_goal(conn, user_id, goal_id) -> Goal:
    row = conn.execute(
        "SELECT * FROM goals WHERE user_id=? AND id=?", (user_id, goal_id)
    ).fetchone()
    if row is None:
        raise LookupError("Ikke fundet")
    entries = conn.execute(
        "SELECT * FROM goal_entries WHERE user_id=? AND goal_id=? ORDER BY occurred_on,id",
        (user_id, goal_id),
    ).fetchall()
    return summary(row, entries)


def list_goals(user_id) -> list[Goal]:
    with get_connection() as conn:
        ids = conn.execute(
            "SELECT id FROM goals WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        return [_get_goal(conn, user_id, row["id"]) for row in ids]


def get_goal(user_id, goal_id) -> Goal:
    with get_connection() as conn:
        return _get_goal(conn, user_id, goal_id)


def validate_history(goal: Goal, entries: list[GoalEntry]):
    balance = goal.opening
    allowed = ("borrow", "repay") if goal.kind == "loan" else ("deposit", "withdraw")
    for e in sorted(entries, key=lambda e: (e.occurred_on, e.id)):
        valid_date(e.occurred_on)
        if e.kind not in allowed:
            raise ValueError("Posteringstypen passer ikke til lån eller opsparing.")
        if e.occurred_on < goal.opened_on:
            raise ValueError("Dato må ikke være før startdatoen.")
        balance += e.amount * (1 if e.kind in ("borrow", "deposit") else -1)
        if balance < 0:
            raise ValueError(
                "Posteringen giver negativ saldo i historikken. Et lån kan ikke overbetales."
            )


class _EntryFields(TypedDict):
    kind: str
    amount: int
    occurred_on: str
    note: str


def _entry_fields(form) -> _EntryFields:
    return _EntryFields(
        kind=form.get("kind"),
        amount=money(form.get("amount")),
        occurred_on=valid_date(form.get("occurred_on")),
        note=text_field(form.get("note", ""), "Note", 500),
    )


def add_entry(user_id, goal_id, form):
    fields = _entry_fields(form)
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        goal = _get_goal(conn, user_id, goal_id)
        candidate = GoalEntry(
            id=max((e.id for e in goal.entries), default=0) + 1,
            **fields,
        )
        validate_history(goal, [*goal.entries, candidate])
        return conn.execute(
            "INSERT INTO goal_entries(user_id,goal_id,kind,amount,occurred_on,note) VALUES (?,?,?,?,?,?)",
            (
                user_id,
                goal_id,
                candidate.kind,
                candidate.amount,
                candidate.occurred_on,
                candidate.note,
            ),
        ).lastrowid


def edit_entry(user_id, goal_id, entry_id, form):
    fields = _entry_fields(form)
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        goal = _get_goal(conn, user_id, goal_id)
        if not any(e.id == entry_id for e in goal.entries):
            raise LookupError("Ikke fundet")
        candidate = GoalEntry(id=entry_id, **fields)
        validate_history(
            goal, [e if e.id != entry_id else candidate for e in goal.entries]
        )
        conn.execute(
            "UPDATE goal_entries SET kind=?,amount=?,occurred_on=?,note=? WHERE user_id=? AND goal_id=? AND id=?",
            (
                candidate.kind,
                candidate.amount,
                candidate.occurred_on,
                candidate.note,
                user_id,
                goal_id,
                entry_id,
            ),
        )


def delete_entry(user_id, goal_id, entry_id):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        goal = _get_goal(conn, user_id, goal_id)
        if not any(e.id == entry_id for e in goal.entries):
            raise LookupError("Ikke fundet")
        validate_history(goal, [e for e in goal.entries if e.id != entry_id])
        conn.execute(
            "DELETE FROM goal_entries WHERE user_id=? AND goal_id=? AND id=?",
            (user_id, goal_id, entry_id),
        )


def edit_goal(user_id, goal_id, form):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        goal = _get_goal(conn, user_id, goal_id)
        candidate = replace(goal, **goal_fields(form, kind=goal.kind))
        validate_history(candidate, goal.entries)
        conn.execute(
            "UPDATE goals SET name=?,opening=?,target=?,opened_on=? WHERE user_id=? AND id=?",
            (
                candidate.name,
                candidate.opening,
                candidate.target,
                candidate.opened_on,
                user_id,
                goal_id,
            ),
        )


def delete_goal(user_id, goal_id):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _get_goal(conn, user_id, goal_id)
        conn.execute(
            "DELETE FROM goal_entries WHERE user_id=? AND goal_id=?", (user_id, goal_id)
        )
        conn.execute("DELETE FROM goals WHERE user_id=? AND id=?", (user_id, goal_id))


def add_goal(user_id, form):
    """Create from form fields; monetary inputs are kroner, stored once as øre."""
    fields = goal_fields(form)
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        return conn.execute(
            "INSERT INTO goals(user_id,kind,name,opening,target,opened_on) VALUES (?,?,?,?,?,?)",
            (
                user_id,
                fields["kind"],
                fields["name"],
                fields["opening"],
                fields["target"],
                fields["opened_on"],
            ),
        ).lastrowid
