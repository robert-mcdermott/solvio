"""Estimated USD admission control. Callers hold short database transactions."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, Decimal

from django.db import connection
from django.utils import timezone

from .accounting import today_by_model
from .models import LabBudget

UNIT = 1_000_000


class BudgetDenied(Exception):
    pass


@dataclass(frozen=True)
class Reservation:
    day: date
    amount: int


def micros(usd):
    return int((Decimal(usd) * UNIT).to_integral_value(rounding=ROUND_CEILING))


def dollars(amount):
    return format(Decimal(amount) / UNIT, "f") if amount is not None else None


def parse_amount(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,6})?", value):
        raise ValueError
    return micros(value)


def locked(lab_id):
    # Serialize first activation with settlement even before there is a row to lock.
    # SQLite already starts write transactions in IMMEDIATE mode.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"solvio-budget:{lab_id}"]
            )
    balance = LabBudget.objects.select_for_update().filter(pk=lab_id).first()
    if balance and balance.day != (today := timezone.now().date()):
        balance.day = today
        balance.held = balance.spent = 0
        balance.save(update_fields=["day", "spent", "held"])
    return balance


def configure(lab, daily, reserve):
    if daily is None and reserve is None:
        allowance, amount = None, 0
    else:
        allowance, amount = parse_amount(daily), parse_amount(reserve)
        if not 0 < amount <= allowance:
            raise ValueError
    balance = locked(lab.pk)
    if not balance:
        # Include known costs already recorded today, including runs since deleted.
        spent = sum(
            micros(r["estimatedUsd"]) for r in today_by_model(lab) if r["estimatedUsd"] is not None
        )
        balance = LabBudget(lab=lab, day=timezone.now().date(), spent=spent)
    balance.allowance, balance.reserve = allowance, amount
    balance.save()
    return {
        "dailyUsd": dollars(allowance),
        "reserveUsd": dollars(amount) if allowance is not None else None,
    }


def describe_budget(lab):
    row = LabBudget.objects.filter(pk=lab.pk).first()
    if not row or row.allowance is None:
        return None
    spent, held = (row.spent, row.held) if row.day == timezone.now().date() else (0, 0)
    return {
        "dailyUsd": dollars(row.allowance),
        "reserveUsd": dollars(row.reserve),
        "spentUsd": dollars(spent),
        "heldUsd": dollars(held),
        "availableUsd": dollars(max(0, row.allowance - spent - held)),
    }


def admit(lab_id, route, *, reserve):
    """Preflight queued requests. Only the per-call check places a hold."""
    if not lab_id or not (balance := locked(lab_id)) or balance.allowance is None:
        return None
    if route.rates is None:
        raise BudgetDenied(
            "This lab requires a priced model. Choose another model or contact the administrator."
        )
    if balance.spent + balance.held + balance.reserve > balance.allowance:
        raise BudgetDenied(
            "Insufficient lab budget for another model call. Check Limits or retry after midnight UTC."
        )
    if reserve:
        balance.held += balance.reserve
        balance.save(update_fields=["held"])
        return Reservation(balance.day, balance.reserve)
    return None


def settle(lab_id, calls, holds):
    if not lab_id or not (balance := locked(lab_id)):
        return
    for call in calls:
        hold = holds.get(call["stage"])
        if call["usd"] is None or (hold and hold.day != balance.day):
            # Unknown usage retains its hold. Never release against a later day's balance.
            continue
        if hold:
            balance.held -= hold.amount
        balance.spent += micros(call["usd"])
    balance.save(update_fields=["spent", "held"])
