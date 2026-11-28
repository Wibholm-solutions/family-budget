"""Independent two-person outlay ledgers; all money is integer øre."""

from dataclasses import dataclass, field

from ..outlay_validation import entry_fields, ledger_fields
from .connection import get_connection, transaction


@dataclass
class OutlayEntry:
    id: int
    user_id: int
    ledger_id: int
    kind: str
    payer: int
    amount: int
    occurred_on: str
    note: str
    share1: int

    @property
    def expected1(self):
        # HALF_UP to the nearest øre; person 2 receives the exact remainder.
        return (self.amount * self.share1 + 5000) // 10000


@dataclass
class OutlayLedger:
    id: int
    user_id: int
    name: str
    person1: str
    person2: str
    opened_on: str
    default_share1: int = 5000
    balance: int = 0
    entries: list[OutlayEntry] = field(default_factory=list)
    settled1: int = 0
    settled2: int = 0
    paid1: int = 0
    paid2: int = 0
    expected1: int = 0
    expected2: int = 0

    @property
    def difference(self):
        return self.paid1 - self.paid2


def create_tables(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS outlay_ledgers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        name TEXT NOT NULL, person1 TEXT NOT NULL, person2 TEXT NOT NULL,
        opened_on TEXT NOT NULL, default_share1 INTEGER NOT NULL DEFAULT 5000
        CHECK(default_share1 BETWEEN 0 AND 10000)
    )""")
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_outlay_owner ON outlay_ledgers(user_id,id)"
    )
    cur.execute("""CREATE TABLE IF NOT EXISTS outlay_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        ledger_id INTEGER NOT NULL REFERENCES outlay_ledgers(id),
        kind TEXT NOT NULL CHECK(kind IN ('expense','settlement')),
        payer INTEGER NOT NULL CHECK(payer IN (1,2)),
        amount INTEGER NOT NULL CHECK(amount > 0), occurred_on TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '', share1 INTEGER NOT NULL CHECK(share1 BETWEEN 0 AND 10000)
    )""")
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_outlay_entries_owner ON outlay_entries(user_id,ledger_id,occurred_on,id)"
    )


def _get_ledger(conn, user_id, ledger_id) -> OutlayLedger:
    row = conn.execute(
        "SELECT * FROM outlay_ledgers WHERE user_id=? AND id=?", (user_id, ledger_id)
    ).fetchone()
    if row is None:
        raise LookupError("Ikke fundet")
    entries = conn.execute(
        "SELECT * FROM outlay_entries WHERE user_id=? AND ledger_id=? ORDER BY occurred_on,id",
        (user_id, ledger_id),
    ).fetchall()
    return summarize(
        OutlayLedger(**dict(row)), [OutlayEntry(**dict(e)) for e in entries]
    )


def get_ledger(user_id, ledger_id) -> OutlayLedger:
    with get_connection() as conn:
        return _get_ledger(conn, user_id, ledger_id)


def list_ledgers(user_id) -> list[OutlayLedger]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id FROM outlay_ledgers WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        return [_get_ledger(conn, user_id, row["id"]) for row in rows]


def summarize(ledger: OutlayLedger, entries: list[OutlayEntry]) -> OutlayLedger:
    ledger.entries = entries
    expenses = [e for e in entries if e.kind == "expense"]
    ledger.paid1 = sum(e.amount for e in expenses if e.payer == 1)
    ledger.paid2 = sum(e.amount for e in expenses if e.payer == 2)
    ledger.expected1 = sum(e.expected1 for e in expenses)
    ledger.expected2 = sum(e.amount - e.expected1 for e in expenses)
    ledger.settled1 = sum(
        e.amount for e in entries if e.kind == "settlement" and e.payer == 1
    )
    ledger.settled2 = sum(
        e.amount for e in entries if e.kind == "settlement" and e.payer == 2
    )
    ledger.balance = ledger.paid1 - ledger.expected1 + ledger.settled1 - ledger.settled2
    return ledger


def validate_history(ledger: OutlayLedger, entries: list[OutlayEntry]):
    balance = 0
    for e in sorted(entries, key=lambda e: (e.occurred_on, e.id)):
        if e.occurred_on < ledger.opened_on:
            raise ValueError("Dato må ikke være før startdatoen.")
        if e.kind == "expense":
            balance += (e.amount if e.payer == 1 else 0) - e.expected1
        else:
            owed = balance if e.payer == 2 else -balance
            if e.amount > owed:
                raise ValueError(
                    "Afregning har forkert retning eller overstiger det skyldige beløb på datoen."
                )
            balance += e.amount if e.payer == 1 else -e.amount


def add_entry(user_id, ledger_id, form):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ledger = _get_ledger(conn, user_id, ledger_id)
        fields = entry_fields(form, ledger.default_share1)
        candidate = OutlayEntry(
            id=max((e.id for e in ledger.entries), default=0) + 1,
            user_id=user_id,
            ledger_id=ledger_id,
            **fields,
        )
        validate_history(ledger, [*ledger.entries, candidate])
        return conn.execute(
            "INSERT INTO outlay_entries(user_id,ledger_id,kind,payer,amount,occurred_on,note,share1) VALUES (?,?,?,?,?,?,?,?)",
            (
                user_id,
                ledger_id,
                fields["kind"],
                fields["payer"],
                fields["amount"],
                fields["occurred_on"],
                fields["note"],
                fields["share1"],
            ),
        ).lastrowid


def edit_entry(user_id, ledger_id, entry_id, form):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ledger = _get_ledger(conn, user_id, ledger_id)
        current = next((e for e in ledger.entries if e.id == entry_id), None)
        if current is None:
            raise LookupError("Ikke fundet")
        fields = entry_fields(form, current.share1)
        candidate = OutlayEntry(
            id=entry_id, user_id=user_id, ledger_id=ledger_id, **fields
        )
        validate_history(
            ledger, [candidate if e.id == entry_id else e for e in ledger.entries]
        )
        conn.execute(
            "UPDATE outlay_entries SET kind=?,payer=?,amount=?,occurred_on=?,note=?,share1=? WHERE user_id=? AND ledger_id=? AND id=?",
            (
                fields["kind"],
                fields["payer"],
                fields["amount"],
                fields["occurred_on"],
                fields["note"],
                fields["share1"],
                user_id,
                ledger_id,
                entry_id,
            ),
        )


def delete_entry(user_id, ledger_id, entry_id):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ledger = _get_ledger(conn, user_id, ledger_id)
        if not any(e.id == entry_id for e in ledger.entries):
            raise LookupError("Ikke fundet")
        validate_history(ledger, [e for e in ledger.entries if e.id != entry_id])
        conn.execute(
            "DELETE FROM outlay_entries WHERE user_id=? AND ledger_id=? AND id=?",
            (user_id, ledger_id, entry_id),
        )


def delete_ledger(user_id, ledger_id):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _get_ledger(conn, user_id, ledger_id)
        conn.execute(
            "DELETE FROM outlay_entries WHERE user_id=? AND ledger_id=?",
            (user_id, ledger_id),
        )
        conn.execute(
            "DELETE FROM outlay_ledgers WHERE user_id=? AND id=?", (user_id, ledger_id)
        )


def add_ledger(user_id, form):
    fields = ledger_fields(form)
    with transaction() as conn:
        return conn.execute(
            "INSERT INTO outlay_ledgers(user_id,name,person1,person2,opened_on,default_share1) VALUES (?,?,?,?,?,?)",
            (
                user_id,
                fields["name"],
                fields["person1"],
                fields["person2"],
                fields["opened_on"],
                fields["default_share1"],
            ),
        ).lastrowid


def edit_ledger(user_id, ledger_id, form):
    with transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ledger = _get_ledger(conn, user_id, ledger_id)
        fields = ledger_fields(form)
        if any(e.occurred_on < fields["opened_on"] for e in ledger.entries):
            raise ValueError("Dato må ikke være før startdatoen.")
        conn.execute(
            "UPDATE outlay_ledgers SET name=?,person1=?,person2=?,opened_on=?,default_share1=? WHERE user_id=? AND id=?",
            (
                fields["name"],
                fields["person1"],
                fields["person2"],
                fields["opened_on"],
                fields["default_share1"],
                user_id,
                ledger_id,
            ),
        )
