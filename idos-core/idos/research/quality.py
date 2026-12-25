"""Small semantic checks on explicit Research claims, independent of the model."""

import re
from typing import Any


def research_consistency_errors(report: dict[str, Any], inputs: dict[str, Any]) -> list[str]:
    errors = []
    classification = report.get("clasificacion_oportunidad") or {}
    category = str(classification.get("categoria", "")).strip().lower() if isinstance(classification, dict) else ""
    opinion = str(report.get("opinion_valoracion") or "").strip().lower()
    if category == "quality_at_fair_price" and opinion in {"infravalorado", "sobrevalorado", "undervalued", "overvalued"}:
        errors.append("classification quality_at_fair_price contradicts valuation opinion")
    coverage = inputs.get("interest_coverage_ratio")
    if coverage is None or (isinstance(coverage, str) and coverage.startswith("N/D")):
        claims = str(report.get("dominio_riesgos", [])) + str(report.get("risk_flags", []))
        if re.search(r"(?:interest coverage|cobertura de intereses)[^.;\n]{0,90}\b(?:es|is|=|reportado)[^.;\n]{0,15}\b0\b", claims, re.I):
            errors.append("unavailable interest coverage must not be interpreted as zero")
    return errors
