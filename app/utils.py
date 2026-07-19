from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

_CENTS = Decimal("0.01")


def money(value) -> Decimal:
    """Coerce a value to a 2-dp Decimal, rounding half-up. Never use float for money."""
    return Decimal(str(value)).quantize(_CENTS, rounding=ROUND_HALF_UP)


def utcnow() -> datetime:
    """Naive UTC timestamp (portable across SQLite and PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
