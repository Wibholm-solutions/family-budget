"""Exact two-decimal percentages, stored as integer basis points."""

import re
from decimal import Decimal
from typing import TypedDict

from .goal_validation import money, text_field, valid_date


class LedgerFields(TypedDict):
    name: str
    person1: str
    person2: str
    opened_on: str
    default_share1: int


class EntryFields(TypedDict):
    kind: str
    payer: int
    amount: int
    occurred_on: str
    note: str
    share1: int


def percentage(value):
    text = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", text):
        raise ValueError(
            "Fordeling skal være mellem 0 og 100 % med højst to decimaler."
        )
    points = int(Decimal(text) * 100)
    if points > 10000:
        raise ValueError("Fordeling skal være mellem 0 og 100 %.")
    return points


def split(form, key, default):
    first = percentage(form[key]) if key in form else default
    second_key = key.replace("1", "2")
    if second_key in form and first + percentage(form[second_key]) != 10000:
        raise ValueError("Fordelingen skal tilsammen være 100 %.")
    return first


def ledger_fields(form) -> LedgerFields:
    first = text_field(form.get("person1"), "Person 1", 120, required=True)
    second = text_field(form.get("person2"), "Person 2", 120, required=True)
    if first.casefold() == second.casefold():
        raise ValueError("De to personer skal have forskellige navne.")
    return LedgerFields(
        name=text_field(form.get("name"), "Navn", 120, required=True),
        person1=first,
        person2=second,
        opened_on=valid_date(form.get("opened_on")),
        default_share1=split(form, "default_share1", 5000),
    )


def entry_fields(form, default_share1) -> EntryFields:
    kind = form.get("kind")
    if kind not in ("expense", "settlement"):
        raise ValueError("Vælg udlæg eller afregning.")
    payer = str(form.get("payer"))
    if payer not in ("1", "2"):
        raise ValueError("Vælg en af de to personer.")
    return EntryFields(
        kind=kind,
        payer=int(payer),
        amount=money(form.get("amount")),
        occurred_on=valid_date(form.get("occurred_on")),
        note=text_field(form.get("note"), "Note", 500),
        share1=split(form, "share1", default_share1),
    )
