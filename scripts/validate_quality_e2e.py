"""Bounded live Discovery → Research → Assessment → static-site validation.

Only writes to a fresh output directory. Never dispatches, pushes, publishes,
notifies external recipients, or connects to a portfolio/broker.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
from itertools import combinations

import yaml

from idos.ai.service import LLMService
from idos.data.journal import JournalRepository
from idos.decision.assessment_pipeline import run_full_pipeline
from idos.discovery.operability import OperabilityFilter
from idos.market.quotes import json_safe
from idos.site.builder import write_site
from idos.timezone import AR_TZ
from idos.workers.ai.research_worker import ResearchWorker
from idos.workers.data.refresh_worker import DataRefreshWorker
from idos.workers.data.strategy_pipeline import MonthlyStrategyWorker
from idos.workers.data.universe_pipeline import UniversePipeline


def check_public_integrity(data: dict) -> list[str]:
    errors = []
    for key in ("positions", "ledger", "portfolio", "learning"):
        if data.get(key):
            errors.append(f"private output is not empty: {key}")
    quotes = {}
    for opportunity in data.get("opportunities", []):
        ticker = opportunity["ticker"]
        price, day = opportunity.get("current_price"), opportunity.get("price_date")
        if price is not None and not day:
            errors.append(f"{ticker}: undated price")
        if ticker in quotes and quotes[ticker] != (price, day):
            errors.append(f"{ticker}: different quotes across strategies")
        quotes[ticker] = (price, day)
        if opportunity.get("intrinsic_value") is None and opportunity.get("upside_pct") is not None:
            errors.append(f"{ticker}: upside without independent valuation")
    for entry in data.get("buylist", []):
        if entry.get("valuation_review_required") and (entry.get("target_price") or entry.get("buy_zone_top")):
            errors.append(f"{entry['ticker']}: unverified Buy List valuation")
    return sorted(set(errors))


def select_quality_candidates(candidates: list[dict]) -> list[dict]:
    """Maximize strategy coverage, then ticker diversity, within two LLM cases."""
    fundamental = sorted(
        (o for o in candidates if o.get("research_profile") != "systematic"),
        key=lambda o: (o.get("strategy_id", ""), o["ticker"], o["id"]),
    )
    choices = [combo for size in (1, 2) for combo in combinations(fundamental, size)]
    chosen = max(choices, key=lambda combo: (
        len({o.get("strategy_id") for o in combo}), len({o["ticker"] for o in combo}), len(combo),
    ), default=())
    return list(chosen) + sorted(
        (o for o in candidates if o.get("research_profile") == "systematic"),
        key=lambda o: o["id"],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tickers", default="AAPL,ASML,XLE")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    tickers = OperabilityFilter(str(source / "idos-config/universe/operable.yml")).validate_manual_selection(args.tickers, limit=3)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    root = output / "workspace"
    root.mkdir()
    shutil.copytree(source / "idos-config", root / "idos-config")
    for ticker in tickers:
        company = source / "idos-knowledge/companies" / ticker
        if company.is_dir():
            shutil.copytree(company, root / "idos-knowledge/companies" / ticker)
    summary = {
        "head_sha": os.environ.get("GITHUB_SHA"), "tickers": tickers,
        "started_at": datetime.now(AR_TZ).isoformat(), "discovery": [],
        "research": [], "assessments": [], "errors": [],
        "limits": {"fundamental_research_max": 2, "portfolio": False, "publication": False},
    }
    previous_cwd = Path.cwd()
    try:
        # Replay the historical public state separately from the live test state.
        write_site(source, output / "historical-site")
        historical = json.loads((output / "historical-site/data.json").read_text(encoding="utf-8"))
        summary["historical_integrity_errors"] = check_public_integrity(historical)
        os.chdir(root)
        refresh = DataRefreshWorker({"config_path": str(root / "idos-config")}).run({"tickers": tickers})
        summary["refresh"] = refresh
        for strategy in ("COMPOUNDER", "MULTIBAGGERS"):
            worker = UniversePipeline({"strategy_id": strategy, "config_path": str(root / "idos-config"),
                                       "journal_path": str(root / "idos-journal"), "cache_path": str(root / "cache")})
            result = worker.execute({"candidate_tickers": tickers})
            if result.status.value == "failed":
                summary["errors"].append(f"{strategy}: Discovery failed: {result.error}")
            summary["discovery"].append({"strategy_id": strategy, "status": result.status.value,
                                         "output": result.output, "error": result.error})
        systematic = MonthlyStrategyWorker().execute({"base_path": str(root), "candidate_tickers": tickers})
        summary["systematic_discovery"] = {"status": systematic.status.value, "output": systematic.output, "error": systematic.error}
        journal = JournalRepository(root / "idos-journal")
        candidates = [o for o in journal.list_all_opportunities() if o.get("status") in {"SCREENED", "UNDER_RESEARCH"}]
        service = LLMService(root / "idos-config/models.yml")
        worker = ResearchWorker({"llm_service": service, "prompts_path": str(root / "idos-config/prompts")})
        selected = select_quality_candidates(candidates)
        fundamental_count = sum(o.get("research_profile") != "systematic" for o in selected)
        for opportunity in selected:
            ticker, opp_id = opportunity["ticker"], opportunity["id"]
            result = worker.run({"ticker": ticker, "opp_id": opp_id, "base_path": str(root), "force_reprocess": True})
            summary["research"].append(result)
            if result.get("status") != "completed":
                summary["errors"].append(f"{ticker}/{opp_id}: Research {result.get('status')}")
                continue
            report_path = journal.opportunity_path(ticker, opp_id) / "ddd_report.yml"
            report = yaml.safe_load(report_path.read_text(encoding="utf-8"))
            if report.get("scenario_validation", {}).get("status") not in {"valid_pending_decision_board", "not_applicable"}:
                summary["errors"].append(f"{ticker}/{opp_id}: invalid Research scenarios")
                continue
            summary["assessments"].append(run_full_pipeline(opp_id, ticker, root, force_reprocess=True))
        summary["provider_health"] = service.health()
        write_site(root, output / "site")
        rendered = json.loads((output / "site/data.json").read_text(encoding="utf-8"))
        summary["errors"].extend(check_public_integrity(rendered))
        summary["errors"].extend(summary["historical_integrity_errors"])
        summary["site_counts"] = {key: len(rendered.get(key, [])) for key in ("opportunities", "buylist")}
        if not summary["assessments"] or not fundamental_count:
            summary["errors"].append("No completed fundamental business E2E; no-op is not acceptance")
        summary["assessed_strategies"] = sorted({o.get("strategy_id") for o in selected
            if any(a.get("opp_id") == o["id"] for a in summary["assessments"])})
        if len(summary["assessed_strategies"]) < 2:
            summary["errors"].append("Fewer than two strategies reached final validation")
    except Exception as exc:
        summary["errors"].append(f"{type(exc).__name__}: {exc}")
        raise
    finally:
        os.chdir(previous_cwd)
        summary["completed_at"] = datetime.now(AR_TZ).isoformat()
        summary["status"] = "failed" if summary["errors"] else "completed"
        (output / "summary.json").write_text(json.dumps(json_safe(summary), ensure_ascii=False, indent=2, default=str, allow_nan=False), encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("status", "errors", "site_counts", "assessed_strategies")}, ensure_ascii=False))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
