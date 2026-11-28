"""Exact amount parsing for independent ledgers (no float rounding).

The legacy parse_danish_amount rounds excess precision and removes every dot;
these ledgers must reject excess decimals instead, before converting to øre.
"""

import re
from datetime import date
from decimal import Decimal


def text_field(value, label, maximum, *, required=False):
    value = str(value or "").strip()
    if (required and not value) or len(value) > maximum:
        raise ValueError(
            f"{label} skal være mellem {1 if required else 0} og {maximum} tegn."
        )
    return value


def valid_date(value):
    value = str(value or "")
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Dato skal være en gyldig dato.") from None
    return value


def goal_fields(form, kind=None):
    kind = kind or form.get("kind")
    if kind not in ("loan", "savings"):
        raise ValueError("Vælg lån eller opsparing.")
    return dict(
        kind=kind,
        name=text_field(form.get("name"), "Navn", 120, required=True),
        opening=money(form.get("opening"), zero=kind == "savings"),
        target=money(form.get("target")) if kind == "savings" else 0,
        opened_on=valid_date(form.get("opened_on")),
    )


MAX_AMOUNT = 100_000_000_000  # 1 billion kroner per amount


def money(value, *, zero=False):
    text = str(value or "").strip()
    if zero and not text:
        return 0
    if len(text) > 24 or not re.fullmatch(
        r"(?:[0-9]+(?:[,.][0-9]{1,2})?|[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?)", text
    ):
        raise ValueError("Beløb skal være et tal med højst to decimaler, fx 1.234,56.")
    if "," in text or re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+", text):
        text = text.replace(".", "").replace(",", ".")
    ore = int(Decimal(text) * 100)
    if ore < (0 if zero else 1) or ore > MAX_AMOUNT:
        raise ValueError(
            "Beløb skal være positivt og højst 1.000.000.000 kr. (startsaldo må være 0)."
        )
    return ore
