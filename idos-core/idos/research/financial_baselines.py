"""Auditable financial baselines for quantitative hypothesis generation."""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Any


def financial_baselines(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Use explicit statement denominations only; never inherit a merged currency."""
    result = []
    for metric in ("revenue_history", "fcf_history", "net_income_history", "operating_income_history"):
        points = data.get(metric, [])
        if not isinstance(points, list):
            continue
        valid = []
        for point in points:
            if not isinstance(point, dict) or point.get("unit") != "currency":
                continue
            value, scale = point.get("value"), point.get("scale")
            currency, source = point.get("currency"), point.get("source_url")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (value, scale)) or scale <= 0:
                continue
            if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency) or not source:
                continue
            try:
                end = date.fromisoformat(point.get("period_end", ""))
            except (ValueError, TypeError):
                continue
            if end > date.today() or not point.get("period"):
                continue
            valid.append({"metric": metric, "value": value * scale, "unit": currency,
                          "period": point["period"], "period_end": end.isoformat(), "source_url": source})
        result.extend(sorted(valid, key=lambda p: p["period_end"], reverse=True)[:2])
    return result


def financial_prediction_errors(item: dict[str, Any], baselines: list[dict[str, Any]]) -> list[str]:
    """Check absolute financial targets against the exact supplied baseline and unit."""
    magnitude = item.get("magnitud") or item.get("magnitude") or {}
    if not isinstance(magnitude, dict):
        return []  # The structural contract reports this separately.
    metric = str(magnitude.get("metrica") or magnitude.get("metric") or "")
    unit = str(magnitude.get("unidad") or magnitude.get("unit") or "").strip()
    relative_unit = re.match(r"(?:%|percent|percentage|porcentaje|pct|percentage.points|puntos.porcentuales|bps|x|veces)(?:\W|$)", unit, re.I)
    relative_metric = re.search(r"growth|crecimiento|margen|margin|yield|rentabilidad|ratio", metric, re.I)
    monetary_unit = re.search(r"\b(?:USD|EUR|GBP|JPY|CNY|CHF|CAD|AUD|ARS|BRL)\b|[$€£¥]", unit, re.I)
    if relative_unit and relative_metric and not monetary_unit:
        return []
    # Sales can mean machines/customers/contracts, rather than money. Do not
    # compare such operational counts with a monetary statement baseline.
    count_unit = re.search(r"\b(?:unidades|units|equipos|sistemas|machines|m[aá]quinas|clientes|customers|contratos|contracts)\b", unit, re.I)
    currency_unit = re.search(r"USD|EUR|GBP|JPY|CNY|CHF|CAD|AUD|ARS|BRL|d[oó]lares|euros|[$€£¥]", unit, re.I)
    if count_unit and not currency_unit and not re.search(r"fcf|free.cash.flow|flujo.*caja|net.income|beneficio|operating.income", metric, re.I):
        return []
    if not re.search(r"fcf|free.cash.flow|flujo.*caja|revenue|ingresos|ventas|net.income|beneficio|operating.income", metric, re.I):
        return []
    baseline = item.get("base_financiera")
    if not isinstance(baseline, dict) or baseline not in baselines:
        return ["absolute financial prediction requires an exact sourced base_financiera"]
    expected = magnitude.get("valor_esperado", magnitude.get("expected_value"))
    if unit != baseline["unit"]:
        return ["financial target unit/currency must equal the baseline unit (base currency, no millions/billions)"]
    metric_patterns = {"fcf_history": r"fcf|free.cash.flow|flujo.*caja",
                       "revenue_history": r"revenue|ingresos|ventas",
                       "net_income_history": r"net.income|beneficio.*net",
                       "operating_income_history": r"operating.income|beneficio.*operati"}
    if not re.search(metric_patterns[baseline["metric"]], metric, re.I):
        return ["financial target metric differs from its sourced baseline"]
    prediction = str(item.get("prediccion") or item.get("prediction") or "")
    if (isinstance(expected, (int, float)) and not isinstance(expected, bool)
            and re.search(r"crecer|crecerá|aument|growth|grow|superar|superará|expand", prediction, re.I)
            and expected - baseline["value"] <= 1):
        return ["financial growth target is at or trivially above its sourced baseline"]
    return []
