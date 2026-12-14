"""Convert the two optional per-model rates into the SDK's schema input."""

import re
from collections.abc import Mapping
from decimal import Decimal

INPUT = "input_price_per_1m"
OUTPUT = "output_price_per_1m"
UNIT = "0.000001"
CURRENCY = "RMB"


def _rate(value: object) -> str:
    text = str(value).strip()
    if not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
        raise ValueError("Prices must be non-negative decimals in RMB per million tokens.")
    amount = Decimal(text)
    if amount.adjusted() > 15:
        raise ValueError("Use at most 16 digits before the decimal point.")
    return format(amount, "f")


def rates(credentials: Mapping) -> tuple[str, str] | None:
    values = [credentials.get(field) for field in (INPUT, OUTPUT)]
    blank = [v is None or (isinstance(v, str) and not v.strip()) for v in values]
    if all(blank):
        return None
    if any(blank):
        raise ValueError("Set both prices or leave both blank. Use 0 for a free direction.")
    return _rate(values[0]), _rate(values[1])


def schema_credentials(credentials: Mapping) -> dict:
    """Never modify the original credentials, request payload or endpoint."""
    pair = rates(credentials)
    result = dict(credentials)
    for key in (INPUT, OUTPUT, "input_price", "output_price", "unit", "currency"):
        result.pop(key, None)
    if pair is not None:
        result.update(input_price=pair[0], output_price=pair[1], unit=UNIT, currency=CURRENCY)
    return result
