"""Deterministic handling of dated public closes and non-finite provider data."""

from datetime import date, datetime
import math
from typing import Any

from idos.timezone import AR_TZ


def json_safe(value: Any) -> Any:
    """Preserve array alignment while representing missing numbers as JSON null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def latest_dated_close(data: Any, *, today: date | None = None) -> dict[str, Any]:
    """Select the latest finite positive close with its own canonical ISO date.

    Undated, misaligned and future observations cannot establish a market quote.
    The result never substitutes a retrieval date for an observation date.
    """
    missing = {"price": None, "date": None}
    if not isinstance(data, dict):
        return missing
    prices, dates = data.get("price_history"), data.get("price_history_dates")
    if not isinstance(prices, list) or not isinstance(dates, list) or len(prices) != len(dates):
        return missing
    cutoff = today or datetime.now(AR_TZ).date()
    observations = []
    for price, day in zip(prices, dates):
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            continue
        try:
            parsed = date.fromisoformat(day) if isinstance(day, str) else None
        except ValueError:
            continue
        if parsed is not None and parsed.isoformat() == day and parsed <= cutoff:
            observations.append((day, float(price)))
    if not observations:
        return missing
    day, price = max(observations, key=lambda row: row[0])
    return {"price": round(price, 2), "date": day}
