from datetime import date
import json

import pytest

from idos.market.quotes import latest_dated_close, json_safe


def test_last_finite_close_keeps_its_date_and_ignores_incomplete_new_session():
    quote = latest_dated_close({
        "price_history": [1271.57, float("nan")],
        "price_history_dates": ["2026-12-14", "2026-12-15"],
    }, today=date(2026, 12, 16))
    assert quote == {"price": 1271.57, "date": "2026-12-14"}


@pytest.mark.parametrize("data", [
    {"price_history": [100], "price_history_dates": []},
    {"price_history": [True, 0, -1, float("inf")], "price_history_dates": ["2026-12-14"] * 4},
    {"price_history": [100], "price_history_dates": ["2026-12-17"]},
    {"price_history": [100], "price_history_dates": ["20261214"]},
])
def test_unverifiable_quotes_fail_closed(data):
    assert latest_dated_close(data, today=date(2026, 12, 16)) == {"price": None, "date": None}


def test_serialization_preserves_missing_observation_alignment():
    raw = {"price_history": [100, float("nan"), float("inf")], "dates": ["a", "b", "c"]}
    safe = json_safe(raw)
    assert json.loads(json.dumps(safe, allow_nan=False))["price_history"] == [100, None, None]
    assert raw["price_history"][1] != raw["price_history"][1]
