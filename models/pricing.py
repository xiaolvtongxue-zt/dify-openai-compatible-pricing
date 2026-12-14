"""Parse optional model prices and adapt paired token rates to SDK credentials."""

import re
from collections.abc import Mapping
from decimal import Decimal

INPUT = "input_price_per_1m"
OUTPUT = "output_price_per_1m"
UNIT = "0.000001"
CURRENCY = "RMB"


def optional_rate(value: object) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    text = str(value).strip()
    if not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
        raise ValueError("Prices must be non-negative decimals in the displayed unit.")
    amount = Decimal(text)
    if amount.adjusted() > 15:
        raise ValueError("Use at most 16 digits before the decimal point.")
    return amount


def rates(credentials: Mapping, fields=(INPUT, OUTPUT)) -> tuple[str, str] | None:
    a, b = (optional_rate(credentials.get(field)) for field in fields)
    if a is None and b is None:
        return None
    if a is None or b is None:
        raise ValueError("Set both prices or leave both blank. Use 0 for a free direction.")
    return format(a, "f"), format(b, "f")


def schema_credentials(credentials: Mapping) -> dict:
    """Never modify the original credentials, request payload or endpoint."""
    pair = rates(credentials)
    result = dict(credentials)
    for key in (INPUT, OUTPUT, "input_price", "output_price", "unit", "currency"):
        result.pop(key, None)
    if pair is not None:
        result.update(input_price=pair[0], output_price=pair[1], unit=UNIT, currency=CURRENCY)
    return result
