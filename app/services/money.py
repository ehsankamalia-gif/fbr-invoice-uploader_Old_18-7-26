"""Two-decimal money for invoices.

Database columns stay numeric floats so existing rows are unchanged.
Every invoice total is rounded once, half-up, to the paisa, before it is
stored or sent to FBR. That keeps the form, the saved invoice, and the
FBR bill on the same figure.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

_CENT = Decimal("0.01")


def money(value) -> Decimal:
    """Quantize a number to paisa. None is zero."""
    if value is None or value == "":
        return Decimal("0.00")
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def money_float(value) -> float:
    return float(money(value))
