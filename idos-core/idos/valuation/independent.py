"""Shared acceptance contract for persisted independent valuations."""

import math
from typing import Any


def independent_intrinsic_value(opportunity: dict[str, Any]) -> float | None:
    conviction = opportunity.get("conviction")
    conviction = conviction if isinstance(conviction, dict) else {}
    basis = opportunity.get("intrinsic_value_basis") or conviction.get("intrinsic_value_basis")
    normalized = basis.strip().lower().replace("-", "_") if isinstance(basis, str) else ""
    if normalized not in {"independent_dcf", "dcf_model", "discounted_cash_flow"}:
        return None
    value = conviction.get("intrinsic_value") or opportunity.get("intrinsic_value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        return None
    return float(value)
