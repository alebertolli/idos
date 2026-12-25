import json

import yaml

from idos.site.builder import write_site
from scripts.validate_quality_e2e import check_public_integrity


def test_cache_to_public_opportunities_and_buylist_preserves_evidence(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "ASML.json").write_text(json.dumps({
        "price_history": [1271.57, float("nan")],
        "price_history_dates": ["2026-12-14", "2026-12-15"],
    }), encoding="utf-8")
    for strategy, old_price in (("COMPOUNDER", 1303.08), ("MULTIBAGGERS", 1560.54)):
        case = tmp_path / "idos-journal/companies/ASML/case_file/opportunities" / strategy
        case.mkdir(parents=True)
        (case / "opportunity.yml").write_text(yaml.safe_dump({
            "id": strategy, "ticker": "ASML", "status": "UNDER_RESEARCH",
            "strategy_id": strategy, "current_price": old_price, "intrinsic_value": 2112.82,
            "conviction": {"overall": 70},
        }), encoding="utf-8")
    portfolio = tmp_path / "idos-journal/portfolio"
    portfolio.mkdir()
    (portfolio / "buylist.yml").write_text(yaml.safe_dump({"entries": [{
        "ticker": "ASML", "opp_id": "COMPOUNDER", "target_price": 2112.82, "buy_zone_top": 1625.25,
    }]}), encoding="utf-8")
    output = write_site(tmp_path, tmp_path / "site")
    data = json.loads((output / "data.json").read_text(encoding="utf-8"))
    assert len(data["opportunities"]) == 2
    for opportunity in data["opportunities"]:
        assert (opportunity["current_price"], opportunity["price_date"]) == (1271.57, "2026-12-14")
        assert opportunity["intrinsic_value"] is None
        assert opportunity["upside_pct"] is None
        assert opportunity["conviction_overall"] is None
        assert opportunity["assessment_review_required"] is True
    assert data["buylist"][0]["target_price"] is None
    assert data["buylist"][0]["buy_zone_top"] is None
    assert check_public_integrity(data) == []


def test_e2e_cannot_accept_private_payload_or_inconsistent_quotes():
    errors = check_public_integrity({"positions": [{"ticker": "PRIVATE"}], "opportunities": [
        {"ticker": "TEST", "current_price": 100, "price_date": "2026-12-14"},
        {"ticker": "TEST", "current_price": 110, "price_date": None},
    ]})
    assert len(errors) == 3


def test_live_selection_covers_two_strategies_without_relaxing_discovery():
    from scripts.validate_quality_e2e import select_quality_candidates
    candidates = [
        {"id": "c-aapl", "ticker": "AAPL", "strategy_id": "COMPOUNDER"},
        {"id": "c-asml", "ticker": "ASML", "strategy_id": "COMPOUNDER"},
        {"id": "m-aapl", "ticker": "AAPL", "strategy_id": "MULTIBAGGERS"},
    ]
    selected = select_quality_candidates(candidates)
    assert {o["id"] for o in selected} == {"c-asml", "m-aapl"}
    assert select_quality_candidates([]) == []
