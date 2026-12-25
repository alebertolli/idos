from idos.research.quality import research_consistency_errors


def test_fair_price_classification_cannot_simultaneously_claim_undervaluation():
    report = {"clasificacion_oportunidad": {"categoria": "quality_at_fair_price"}, "opinion_valoracion": "infravalorado"}
    assert research_consistency_errors(report, {})
    report["opinion_valoracion"] = "precio_justo"
    assert research_consistency_errors(report, {}) == []


def test_unknown_interest_coverage_is_not_a_zero_measurement():
    report = {"dominio_riesgos": [{"descripcion": "Interest coverage ratio reportado es 0, por debajo del umbral."}]}
    assert research_consistency_errors(report, {"interest_coverage_ratio": "N/D (sin dato verificado)"})
    assert research_consistency_errors(report, {"interest_coverage_ratio": 0}) == []


def test_hypothesis_price_prediction_must_not_already_be_satisfied():
    from datetime import date
    from idos.workers.ai.research_worker import ResearchWorker
    hypothesis = {
        "enunciado": "La expansión impulsará el precio", "por_que": "Mayor generación de caja",
        "prediccion": "El precio superará 600 USD", "fecha_objetivo": "2027-12-31",
        "magnitud": {"metrica": "precio_accion", "valor_esperado": 600},
        "criterios_falsacion": ["La expansión se frena"], "cuando_dejar_de_creerla": "Si cae el margen",
    }
    raw = [dict(hypothesis) for _ in range(3)]
    assert any("already satisfied" in e for e in ResearchWorker._validate_hypothesis_contract(raw, date(2026, 12, 16), current_price=1036.56))
    assert ResearchWorker._validate_hypothesis_contract(raw, date(2026, 12, 16), current_price=500) == []
    for hypothesis in raw:
        hypothesis["magnitud"] = {"metrica": "price_earnings_ratio", "valor_esperado": 35, "unidad": "x"}
        hypothesis["prediccion"] = "El múltiplo superará 35 veces"
    assert ResearchWorker._validate_hypothesis_contract(raw, date(2026, 12, 16), current_price=1036.56) == []


def test_ddd_semantic_repair_is_bounded_and_carries_rejection_reason(monkeypatch):
    from idos.workers.ai.research_worker import ResearchWorker
    worker = ResearchWorker.__new__(ResearchWorker)
    requests = []
    invalid = {"clasificacion_oportunidad": {"categoria": "quality_at_fair_price"}, "opinion_valoracion": "infravalorado"}
    def respond(name, ticker, inputs, **kwargs):
        requests.append(inputs)
        return invalid
    monkeypatch.setattr(worker, "_run_prompt", respond)
    result = worker._run_ddd_prompt_with_repair("ddd", "AAPL", {}, {})
    assert result == invalid
    assert len(requests) == 2
    assert "contradicts" in requests[1]["_quality_feedback"]
