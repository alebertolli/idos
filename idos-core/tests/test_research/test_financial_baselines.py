from copy import deepcopy

from bs4 import BeautifulSoup

from idos.research.financial_baselines import financial_baselines, financial_prediction_errors
from idos.workers.data.stockanalysis import StockAnalysisWorker
from idos.workers.ai.research_worker import ResearchWorker
from idos.decision.assessment_pipeline import _normalize_decimal_pcts, _enrich_roic


def statement():
    return BeautifulSoup("""<p>Financials in millions EUR.</p><table>
    <tr><th>Fiscal Year</th><th>TTM</th><th>FY 2025</th></tr>
    <tr><td>Period Ending</td><td>Sep 30, 2026</td><td>Dec 31, 2025</td></tr>
    <tr><td>Free Cash Flow</td><td>21,162</td><td>11,085</td></tr>
    <tr><td>Earnings Per Share</td><td>34.97</td><td>24.71</td></tr>
    </table>""", "lxml")


def test_statement_denomination_survives_into_hypothesis_baseline_and_persistence(tmp_path):
    from idos.data.journal import JournalRepository
    from idos.data.sqlite import SQLiteStore
    data = StockAnalysisWorker()._parse_financials(statement())
    assert data["eps_history"][0]["scale"] == 1
    for points in data["financial_history"].values():
        for point in points:
            point["source_url"] = "https://stockanalysis.com/stocks/asml/financials/"
    baselines = financial_baselines(data)
    base = baselines[0]
    assert base["value"] == 21_162_000_000
    assert base["unit"] == "EUR"
    item = {"id": "H1", "enunciado": "Crecerá la caja", "prediccion": "El FCF crecerá a 23000000000 EUR",
            "base_financiera": base, "magnitud": {"metrica": "fcf", "valor_esperado": 23_000_000_000, "unidad": "EUR"}}
    assert financial_prediction_errors(item, baselines) == []
    journal = JournalRepository(tmp_path / "journal")
    sqlite = SQLiteStore(tmp_path / "test.db")
    try:
        ResearchWorker.__new__(ResearchWorker)._persist_hypotheses("ASML", "OPP-1", "Tesis", [item], journal, sqlite)
        assert sqlite.get_hypothesis("H1-OPP-1")["financial_baseline"] == base
        import yaml
        persisted = yaml.safe_load((journal.opportunity_path("ASML", "OPP-1") / "hypotheses.yml").read_text(encoding="utf-8"))
        assert persisted["hypotheses"][0]["financial_baseline"] == base
    finally:
        sqlite.close()


def test_absolute_financial_target_cannot_invent_baseline_currency_or_growth():
    base = {"metric": "fcf_history", "value": 21_162_000_000, "unit": "EUR", "period": "TTM",
            "period_end": "2026-09-30", "source_url": "https://example.com/statement"}
    item = {"prediccion": "El FCF crecerá a 2800000000 EUR", "base_financiera": base,
            "magnitud": {"metrica": "fcf", "valor_esperado": 2_800_000_000, "unidad": "EUR"}}
    assert "trivially above" in financial_prediction_errors(item, [base])[0]
    item["magnitud"]["valor_esperado"] = base["value"] + 1
    assert "trivially above" in financial_prediction_errors(item, [base])[0]
    item["magnitud"]["valor_esperado"] = 23_000_000_000
    item["magnitud"]["unidad"] = "USD"
    assert "unit/currency" in financial_prediction_errors(item, [base])[0]
    item["base_financiera"] = {**base, "value": 2_300_000_000}
    assert "exact sourced" in financial_prediction_errors(item, [base])[0]
    assert financial_prediction_errors({"magnitud": {"metrica": "fcf", "valor_esperado": 4e9, "unidad": "USD"}}, [])
    assert financial_prediction_errors({"magnitud": {"metrica": "fcf_growth", "valor_esperado": 10, "unidad": "%"}}, []) == []
    assert financial_prediction_errors({"magnitud": {"metrica": "crecimiento del FCF TTM frente a la base", "valor_esperado": 5, "unidad": "porcentaje"}}, []) == []
    assert financial_prediction_errors({"magnitud": {"metrica": "Crecimiento interanual de ingresos TTM", "valor_esperado": 10, "unidad": "porcentaje; umbral estricto superior a 10 %"}}, []) == []
    assert financial_prediction_errors({"magnitud": {"metrica": "Margen FCF TTM", "valor_esperado": 45, "unidad": "porcentaje; mínimo"}}, []) == []
    assert financial_prediction_errors({"magnitud": {"metrica": "fcf_growth_absolute", "valor_esperado": 4e9, "unidad": "USD"}}, [])


def test_unknown_statement_scale_cannot_be_promoted_from_global_currency():
    data = {"financial_currency": "EUR", "fcf_history": [{"value": 21162, "unit": "source_reported_amount", "period": "TTM", "period_end": "2026-09-30"}]}
    assert financial_baselines(data) == []


def test_operational_sales_counts_are_not_monetary_revenue():
    item = {"magnitud": {"metrica": "ventas_high_na", "valor_esperado": 12, "unidad": "unidades"}}
    assert financial_prediction_errors(item, []) == []
    item["magnitud"]["unidad"] = "unidades High-NA"
    assert financial_prediction_errors(item, []) == []
    item["magnitud"]["unidad"] = "EUR"
    assert financial_prediction_errors(item, [])
    item["magnitud"] = {"metrica": "fcf", "valor_esperado": 12, "unidad": "unidades"}
    assert financial_prediction_errors(item, [])


def test_research_and_assessment_preserve_missingness_and_debt_equity_ratio():
    for normalize, enrich in ((ResearchWorker._normalize_decimal_pcts, ResearchWorker._enrich_roic), (_normalize_decimal_pcts, _enrich_roic)):
        data = {"source": "stockanalysis.com", "debt_equity_ratio": 1.45, "roe_pct": 40,
                "interest_coverage_ratio": None, "roic_pct": float("nan"), "pe_ratio": True, "fcf_yield": 0}
        result = enrich(normalize(deepcopy(data)))
        assert result["debt_equity_ratio"] == 1.45
        assert result["fcf_yield"] == 0
        assert not {"interest_coverage_ratio", "roic_pct", "pe_ratio", "operating_margin_pct"} & result.keys()
