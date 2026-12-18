import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import scripts.ddd_research as ddd_research




def test_event_ramp_run_preserves_existing_pending_research_queue(tmp_path, monkeypatch):
    queue_path = tmp_path / "cache" / "ddd_research_resume.json"
    queue_path.parent.mkdir()
    original = [{"ticker": "AAPL", "opp_id": "OPP-AAPL"}]
    queue_path.write_text(json.dumps({"schema_version": 1, "pending": original}), encoding="utf-8")
    monkeypatch.setattr(ddd_research, "RESUME_QUEUE_PATH", queue_path)

    assert ddd_research._resume_queue_for_run(resume_pending=False, hourly_ramp=True) == original
    assert ddd_research._resume_queue_for_run(resume_pending=False, hourly_ramp=False) == []


def test_ddd_strategy_selector_is_optional_validated_and_case_insensitive(tmp_path, monkeypatch):
    from idos.strategy.catalog import StrategyCatalog

    config = tmp_path / "idos-config" / "strategies.yml"
    config.parent.mkdir(parents=True)
    common = {
        "core": "CORE_3_GROWTH",
        "sleeve": "HIGH_CONVICTION",
        "thesis_type": "STRATEGIC",
        "discovery_profile": "compounder",
        "research_profile": "strategic",
        "entry_policy": "VALUATION_ZONE",
        "enabled": True,
    }
    config.write_text(yaml.safe_dump({"strategies": {
        "COMPOUNDER": common,
        "MULTIBAGGERS": {**common, "discovery_profile": "multibaggers", "research_profile": "multibaggers"},
    }}), encoding="utf-8")
    catalog = StrategyCatalog(config)

    monkeypatch.setenv("STRATEGY_ID", "multibaggers")
    selected = ddd_research._selected_strategy_id(catalog)
    assert selected == "MULTIBAGGERS"
    assert ddd_research._matches_strategy({"strategy_id": "MULTIBAGGERS"}, selected)
    assert not ddd_research._matches_strategy({"strategy_id": "COMPOUNDER"}, selected)
    assert not ddd_research._matches_strategy({}, selected)

    monkeypatch.delenv("STRATEGY_ID")
    assert ddd_research._selected_strategy_id(catalog) is None
    assert ddd_research._matches_strategy({"strategy_id": "COMPOUNDER"}, None)

    monkeypatch.setenv("STRATEGY_ID", "UNKNOWN")
    with pytest.raises(ValueError, match="Unknown strategy_id"):
        ddd_research._selected_strategy_id(catalog)

def test_research_worker_failure_marks_run_failed_and_returns_nonzero(
    tmp_path: Path, monkeypatch
):
    models_path = tmp_path / "idos-config" / "models.yml"
    models_path.parent.mkdir(parents=True)
    models_path.write_text("llm: {}\n", encoding="utf-8")
    opportunity_dir = (
        tmp_path / "idos-journal" / "companies" / "TEST" / "case_file"
        / "opportunities" / "OPP-TEST-001"
    )
    opportunity_dir.mkdir(parents=True)
    (opportunity_dir / "opportunity.yml").write_text(
        yaml.safe_dump({
            "id": "OPP-TEST-001",
            "ticker": "TEST",
            "status": "SCREENED",
            "conviction": {"overall": 55},
        }),
        encoding="utf-8",
    )
    second_opportunity = (
        tmp_path / "idos-journal" / "companies" / "TWO" / "case_file"
        / "opportunities" / "OPP-TWO-001"
    )
    second_opportunity.mkdir(parents=True)
    (second_opportunity / "opportunity.yml").write_text(
        yaml.safe_dump({
            "id": "OPP-TWO-001",
            "ticker": "TWO",
            "status": "SCREENED",
            "conviction": {"overall": 50},
        }),
        encoding="utf-8",
    )

    service = object()
    captured_config = {}
    captured_service_path = {}

    def fake_llm_service(config_path=None):
        captured_service_path["path"] = config_path
        return service

    class FailedResearchWorker:
        def __init__(self, config):
            captured_config.update(config)

        def run(self, context):
            return {
                "status": "ddd_failed",
                "error": "Failed to parse JSON",
            }

    monkeypatch.setattr(
        "idos.workers.ai.research_worker.ResearchWorker", FailedResearchWorker
    )
    monkeypatch.setattr("idos.ai.service.LLMService", fake_llm_service)
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("FORCE", "false")
    monkeypatch.setenv("TICKER", "")
    monkeypatch.setenv("EVENT_TYPE", "monthly")
    monkeypatch.setenv("DDD_HOURLY_RAMP", "true")
    monkeypatch.setenv("RESUME_PENDING", "true")
    monkeypatch.chdir(tmp_path)

    exit_code = ddd_research.main()

    results = json.loads((tmp_path / "cache" / "ddd_results.json").read_text(encoding="utf-8"))
    assert exit_code == 1
    assert results["status"] == "failed"
    assert results["total"] == 1
    assert results["errors"] == [{
        "ticker": "TEST",
        "opp_id": "OPP-TEST-001",
        "status": "ddd_failed",
        "error": "Failed to parse JSON",
        "errors": [],
    }]
    ramp_state = json.loads((tmp_path / "cache" / "ddd_research_capacity.json").read_text(encoding="utf-8"))
    resume_queue = json.loads((tmp_path / "cache" / "ddd_research_resume.json").read_text(encoding="utf-8"))
    assert ramp_state["paused"] is False
    assert ramp_state["next_batch_size"] == 1
    assert ramp_state["updated_at"] == ramp_state["last_failure"]["at"]
    assert len(resume_queue["pending"]) == 2
    failed = next(item for item in resume_queue["pending"] if item["ticker"] == "TEST")
    assert failed["attempt_count"] == 1
    assert failed["force_reprocess"] is True
    assert results["total"] == 1
    assert captured_service_path["path"] == str(models_path.relative_to(tmp_path))
    assert captured_config["llm_service"] is service
    assert captured_config["prompts_path"] == "idos-config/prompts"


def test_provider_cooldown_preserves_queue_without_calling_llm(tmp_path, monkeypatch):
    opportunity_dir = (
        tmp_path / "idos-journal" / "companies" / "TEST" / "case_file"
        / "opportunities" / "OPP-TEST-001"
    )
    opportunity_dir.mkdir(parents=True)
    (opportunity_dir / "opportunity.yml").write_text(
        yaml.safe_dump({
            "id": "OPP-TEST-001",
            "ticker": "TEST",
            "status": "SCREENED",
            "conviction": {"overall": 55},
        }),
        encoding="utf-8",
    )
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "ddd_research_capacity.json").write_text(json.dumps({
        "schema_version": 1,
        "next_batch_size": 1,
        "last_successful_batch_size": 0,
        "paused": False,
        "pause_reason": "",
        "last_failure": None,
        "updated_at": None,
        "provider_retry_after": (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat(),
        "provider_failure_count": 1,
    }), encoding="utf-8")
    (tmp_path / "cache" / "ddd_research_resume.json").write_text(json.dumps({
        "schema_version": 1,
        "pending": [{"ticker": "TEST", "opp_id": "OPP-TEST-001", "next_attempt_date": datetime.now(timezone.utc).date().isoformat()}],
    }), encoding="utf-8")

    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("FORCE", "false")
    monkeypatch.setenv("TICKER", "")
    monkeypatch.setenv("EVENT_TYPE", "monthly")
    monkeypatch.setenv("DDD_HOURLY_RAMP", "true")
    monkeypatch.setenv("RESUME_PENDING", "true")
    monkeypatch.setattr("idos.ai.service.LLMService", lambda *_args, **_kwargs: pytest.fail("cooldown must not call providers"))
    monkeypatch.chdir(tmp_path)

    assert ddd_research.main() == 0
    result = json.loads((tmp_path / "cache" / "ddd_results.json").read_text(encoding="utf-8"))
    queue = json.loads((tmp_path / "cache" / "ddd_research_resume.json").read_text(encoding="utf-8"))
    assert result["total"] == 0
    assert queue["pending"][0]["opp_id"] == "OPP-TEST-001"


def test_combined_ddd_digest_persists_results(tmp_path, monkeypatch):
    import json
    from scripts.ddd_digest import main

    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "ddd_results.json").write_text(json.dumps({
        "total": 1,
        "processed": [{"ticker": "XLF", "opp_id": "OPP-XLF", "status": "completed", "score": 23}],
        "assessments": [{"ticker": "XLF", "opp_id": "OPP-XLF", "recommendation": "WAIT", "board_approved": False}],
        "errors": [],
    }), encoding="utf-8")
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))

    main()

    digest = (cache / "weekly_digest.md").read_text(encoding="utf-8")
    assert "**XLF**" in digest
    assert "**Assessment completados:** 1" in digest
    assert "**Approved:** 0" in digest


def test_selected_research_count_survives_assessment_and_digest(tmp_path, monkeypatch):
    from scripts import ddd_assessment, ddd_digest

    opportunity = tmp_path / "idos-journal/companies/XLF/case_file/opportunities/OPP-XLF"
    opportunity.mkdir(parents=True)
    (opportunity / "opportunity.yml").write_text(yaml.safe_dump({
        "id": "OPP-XLF", "ticker": "XLF", "status": "SCREENED",
    }), encoding="utf-8")

    class Research:
        def __init__(self, config):
            pass

        def run(self, context):
            return {"status": "completed", "score": 23}

    monkeypatch.setattr("idos.workers.ai.research_worker.ResearchWorker", Research)
    monkeypatch.setattr("idos.ai.service.LLMService", lambda *args: object())
    monkeypatch.setattr("idos.decision.assessment_pipeline.run_full_pipeline", lambda *args, **kwargs: {
        "ticker": "XLF", "opp_id": "OPP-XLF", "recommendation": "WAIT", "board_approved": False,
    })
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("FORCE", "false")
    monkeypatch.setenv("TICKER", "XLF")
    monkeypatch.chdir(tmp_path)
    assert ddd_research.main() == 0
    ddd_assessment.main()
    ddd_digest.main()
    result = json.loads((tmp_path / "cache/ddd_results.json").read_text(encoding="utf-8"))
    assert result["total"] == len(result["processed"]) == len(result["assessments"]) == 1
    digest = (tmp_path / "cache/weekly_digest.md").read_text(encoding="utf-8")
    assert "**Total encontradas:** 1" in digest


def test_assessment_only_replaces_selected_persisted_assessment_without_research(tmp_path, monkeypatch):
    from scripts import ddd_assessment

    opp_id = "OPP-ASML"
    opportunity = tmp_path / "idos-journal/companies/ASML/case_file/opportunities" / opp_id
    opportunity.mkdir(parents=True)
    (opportunity / "ddd_report.yml").write_text("ticker: ASML\ntesis_inversion: thesis\n", encoding="utf-8")
    previous = {
        "ticker": "ASML",
        "opp_id": opp_id,
        "status": "completed",
        "recommendation": "BLOCKED",
        "assessments": {"PortfolioAssessmentEngine": 90},
    }
    other = {"ticker": "AAPL", "opp_id": "OPP-AAPL", "recommendation": "WAIT"}
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "ddd_results.json").write_text(json.dumps({
        "processed": [], "assessments": [previous.copy(), other.copy()], "errors": [], "total": 2,
    }), encoding="utf-8")

    calls = []
    def run_assessment(selected_id, selected_ticker, *_args, **_kwargs):
        calls.append((selected_id, selected_ticker))
        return {
            "ticker": selected_ticker,
            "opp_id": selected_id,
            "status": "completed",
            "recommendation": "BLOCKED",
            "assessments": {"PortfolioAssessmentEngine": 50},
        }

    monkeypatch.setattr("idos.decision.assessment_pipeline.run_full_pipeline", run_assessment)
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("TICKER", "ASML")
    monkeypatch.setenv("REASSESS_EXISTING", "true")
    monkeypatch.chdir(tmp_path)

    ddd_assessment.main()

    saved = json.loads((cache / "ddd_results.json").read_text(encoding="utf-8"))
    assert calls == [(opp_id, "ASML")]
    assert len(saved["assessments"]) == 2
    assert saved["assessments"][0]["assessments"]["PortfolioAssessmentEngine"] == 50
    assert saved["assessments"][1] == other


def test_assessment_only_requires_one_ticker(tmp_path, monkeypatch):
    from scripts import ddd_assessment

    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("TICKER", "ASML,AAPL")
    monkeypatch.setenv("REASSESS_EXISTING", "true")
    with pytest.raises(ValueError, match="exactly one selected ticker"):
        ddd_assessment.main()


def test_assessment_only_skips_when_persisted_research_is_missing(tmp_path, monkeypatch):
    from scripts import ddd_assessment

    previous = {"ticker": "ASML", "opp_id": "OPP-ASML", "recommendation": "BLOCKED"}
    cache = tmp_path / "cache"
    cache.mkdir()
    results_path = cache / "ddd_results.json"
    results_path.write_text(json.dumps({"processed": [], "assessments": [previous], "errors": []}), encoding="utf-8")
    monkeypatch.setattr(
        "idos.decision.assessment_pipeline.run_full_pipeline",
        lambda *_args, **_kwargs: pytest.fail("must not assess without persisted Research"),
    )
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("TICKER", "ASML")
    monkeypatch.setenv("REASSESS_EXISTING", "true")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="persisted Research"):
        ddd_assessment.main()

    saved = json.loads(results_path.read_text(encoding="utf-8"))
    assert saved["assessments"] == [previous]
    assert saved["errors"] == []


def test_event_research_is_strategy_configured_and_never_applies_to_systematic(tmp_path):
    from idos.strategy.catalog import StrategyCatalog

    config = tmp_path / "idos-config" / "strategies.yml"
    config.parent.mkdir(parents=True)
    config.write_text(yaml.safe_dump({"strategies": {
        "COMPOUNDER": {
            "core": "CORE_3_GROWTH", "sleeve": "HIGH_CONVICTION",
            "thesis_type": "STRATEGIC", "discovery_profile": "compounder",
            "research_profile": "strategic", "entry_policy": "VALUATION_ZONE",
            "enabled": True,
            "parameters": {"research": {"event_triggers": ["quarterly_results"]}},
        },
        "MOMENTUM_ETF": {
            "core": "CORE_3_GROWTH", "sleeve": "SYSTEMATIC_RETURN",
            "thesis_type": "SYSTEMATIC", "discovery_profile": "momentum_monthly",
            "research_profile": "systematic", "entry_policy": "SIGNAL_REBALANCE",
            "enabled": True,
            "parameters": {"research": {"event_triggers": ["quarterly_results"]}},
        },
        "DISABLED": {
            "core": "CORE_3_GROWTH", "sleeve": "HIGH_CONVICTION",
            "thesis_type": "STRATEGIC", "discovery_profile": "compounder",
            "research_profile": "strategic", "entry_policy": "VALUATION_ZONE",
            "enabled": False,
            "parameters": {"research": {"event_triggers": ["quarterly_results"]}},
        },
    }}), encoding="utf-8")
    catalog = StrategyCatalog(config)

    assert ddd_research._configured_event_trigger(
        {"strategy_id": "COMPOUNDER"}, "quarterly-results", catalog,
    ) == "quarterly_results"
    assert ddd_research._configured_event_trigger(
        {"strategy_id": "COMPOUNDER"}, "guidance-change", catalog,
    ) is None
    assert ddd_research._configured_event_trigger(
        {"strategy_id": "MOMENTUM_ETF"}, "quarterly-results", catalog,
    ) is None
    assert ddd_research._configured_event_trigger(
        {"strategy_id": "DISABLED"}, "quarterly-results", catalog,
    ) is None


def test_material_event_researches_approved_but_not_terminal_opportunities(monkeypatch):
    monkeypatch.setattr(ddd_research, "SKIP_TICKERS", {"ASML"})
    approved = {"ticker": "ASML", "status": "APPROVED"}
    terminal = {"ticker": "ASML", "status": "WATCHLIST"}

    should_research, force_reprocess, reason = ddd_research._needs_research(
        approved, False, event_trigger="quarterly_results",
    )
    terminal_research, _, _ = ddd_research._needs_research(
        terminal, False, event_trigger="quarterly_results",
    )

    assert should_research is True
    assert force_reprocess is True
    assert "quarterly_results" in reason
    assert terminal_research is False


def test_event_preview_researches_only_exact_buylist_entry_for_configured_strategy(tmp_path, monkeypatch):
    from scripts import ddd_research as research_script

    config = tmp_path / "idos-config" / "strategies.yml"
    config.parent.mkdir(parents=True)
    config.write_text(yaml.safe_dump({"strategies": {
        "COMPOUNDER": {
            "core": "CORE_3_GROWTH", "sleeve": "HIGH_CONVICTION",
            "thesis_type": "STRATEGIC", "discovery_profile": "compounder",
            "research_profile": "strategic", "entry_policy": "VALUATION_ZONE",
            "enabled": True,
            "parameters": {"research": {"event_triggers": ["quarterly_results"]}},
        },
    }}), encoding="utf-8")
    opportunity_root = tmp_path / "idos-journal/companies/ASML/case_file/opportunities"
    opportunity_root.mkdir(parents=True)
    for opp_id in ("OPP-BUYLIST", "OPP-OTHER"):
        opp_dir = opportunity_root / opp_id
        opp_dir.mkdir()
        (opp_dir / "opportunity.yml").write_text(yaml.safe_dump({
            "id": opp_id, "ticker": "ASML", "strategy_id": "COMPOUNDER",
            "status": "APPROVED",
        }), encoding="utf-8")
    buylist = tmp_path / "idos-journal/portfolio/buylist.yml"
    buylist.parent.mkdir(parents=True)
    buylist.write_text(yaml.safe_dump({"entries": [{
        "ticker": "ASML", "opp_id": "OPP-BUYLIST",
    }]}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("TICKER", "ASML")
    monkeypatch.setenv("FORCE", "true")
    monkeypatch.setenv("EVENT_TYPE", "quarterly-results")
    monkeypatch.setenv("REVIEW_BUYLIST", "false")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    event_payload = tmp_path / "github-event.json"
    event_payload.write_text(json.dumps({"inputs": {
        "event_date": "2026-10-14",
        "event_source_name": "ASML Investor Relations",
        "event_source_url": "https://www.asml.com/en/news/press-releases/2026/q3-results",
        "event_summary": "Quarterly results published; verify figures in the primary release.",
    }}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_payload))

    research_script.preview()

    preview = json.loads((tmp_path / "cache/ddd_preview.json").read_text(encoding="utf-8"))
    assert [(entry["ticker"], entry["opp_id"]) for entry in preview["selected"]] == [
        ("ASML", "OPP-BUYLIST"),
    ]
    assert preview["selected"][0]["trigger_type"] == "quarterly_results"
    assert preview["selected"][0]["force_reprocess"] is True
    assert preview["selected"][0]["event_evidence"]["source_name"] == "ASML Investor Relations"


def test_material_event_without_evidence_fails_closed_even_when_force_is_true(tmp_path, monkeypatch):
    config = tmp_path / "idos-config" / "strategies.yml"
    config.parent.mkdir(parents=True)
    config.write_text(yaml.safe_dump({"strategies": {
        "COMPOUNDER": {
            "core": "CORE_3_GROWTH", "sleeve": "HIGH_CONVICTION",
            "thesis_type": "STRATEGIC", "discovery_profile": "compounder",
            "research_profile": "strategic", "entry_policy": "VALUATION_ZONE",
            "enabled": True,
            "parameters": {"research": {"event_triggers": ["quarterly_results"]}},
        },
    }}), encoding="utf-8")
    opp_dir = tmp_path / "idos-journal/companies/ASML/case_file/opportunities/OPP-ASML"
    opp_dir.mkdir(parents=True)
    (opp_dir / "opportunity.yml").write_text(yaml.safe_dump({
        "id": "OPP-ASML", "ticker": "ASML", "strategy_id": "COMPOUNDER",
        "status": "UNDER_DEEP_DD",
    }), encoding="utf-8")
    event_payload = tmp_path / "github-event.json"
    event_payload.write_text(json.dumps({"inputs": {}}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("TICKER", "ASML")
    monkeypatch.setenv("FORCE", "true")
    monkeypatch.setenv("EVENT_TYPE", "quarterly-results")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_payload))

    assert ddd_research.preview() == 2
    preview = json.loads((tmp_path / "cache/ddd_preview.json").read_text(encoding="utf-8"))
    assert preview["selected"] == []
    assert "occurred_at" in preview["skipped"][0]["reason"]


def test_buylist_re_review_requires_manual_single_ticker_and_selects_exact_entry(tmp_path, monkeypatch):
    opportunity_root = tmp_path / "idos-journal/companies/TEST/case_file/opportunities"
    opportunity_root.mkdir(parents=True)
    for opp_id in ("OPP-APPROVED", "OPP-OTHER"):
        path = opportunity_root / opp_id
        path.mkdir()
        (path / "opportunity.yml").write_text(yaml.safe_dump({
            "id": opp_id,
            "ticker": "TEST",
            "status": "UNDER_DEEP_DD",
            "conviction": {"overall": 75},
        }), encoding="utf-8")
    buylist_path = tmp_path / "idos-journal/portfolio/buylist.yml"
    buylist_path.parent.mkdir(parents=True, exist_ok=True)
    buylist_path.write_text(yaml.safe_dump({"entries": [
        {"ticker": "TEST", "opp_id": "OPP-APPROVED"},
    ]}), encoding="utf-8")
    positions_dir = tmp_path / "idos-journal/paper/positions"
    positions_dir.mkdir(parents=True)
    (positions_dir / "AAPL.yml").write_text(yaml.safe_dump({"ticker": "AAPL"}), encoding="utf-8")

    selected = []

    class Research:
        def __init__(self, config):
            pass

        def run(self, context):
            selected.append(context)
            return {"status": "completed", "score": 75}

    monkeypatch.setattr("idos.workers.ai.research_worker.ResearchWorker", Research)
    monkeypatch.setattr("idos.ai.service.LLMService", lambda *args: object())
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("FORCE", "true")
    monkeypatch.setenv("TICKER", "TEST")
    monkeypatch.setenv("EVENT_TYPE", "manual")
    monkeypatch.setenv("REVIEW_BUYLIST", "true")
    monkeypatch.chdir(tmp_path)

    ddd_research.preview()
    preview = json.loads((tmp_path / "cache/ddd_preview.json").read_text(encoding="utf-8"))
    assert [(item["ticker"], item["opp_id"]) for item in preview["selected"]] == [
        ("TEST", "OPP-APPROVED"),
    ]

    assert ddd_research.main() == 0
    results = json.loads((tmp_path / "cache/ddd_results.json").read_text(encoding="utf-8"))
    assert [(item["ticker"], item["opp_id"]) for item in selected] == [("TEST", "OPP-APPROVED")]
    assert selected[0]["force_reprocess"] is True
    assert results["skipped"] == [{
        "opp_id": "OPP-OTHER", "ticker": "TEST", "status": "UNDER_DEEP_DD",
        "reason": "in BUY_LIST/PORTFOLIO; explicit re-review not selected",
    }]
    assert all(item["ticker"] != "AAPL" for item in results["processed"])


def test_buylist_re_review_rejects_nonmanual_or_unbounded_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("FORCE", "true")
    monkeypatch.setenv("TICKER", "TEST,AAPL")
    monkeypatch.setenv("EVENT_TYPE", "manual")
    monkeypatch.setenv("REVIEW_BUYLIST", "true")
    monkeypatch.chdir(tmp_path)

    assert ddd_research.main() == 2


def test_buylist_re_review_is_opt_in_and_pages_workflow_run_is_main_only():
    repository_root = Path(__file__).resolve().parents[2]
    ddd_workflow = yaml.load(
        (repository_root / ".github/workflows/ddd-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    pages_workflow = yaml.load(
        (repository_root / ".github/workflows/gh-pages.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )

    input_config = ddd_workflow["on"]["workflow_dispatch"]["inputs"]["review_buylist"]
    assert input_config["type"] == "boolean"
    assert input_config["default"] == "false"
    assert pages_workflow["on"]["workflow_run"]["branches"] == ["main"]


def test_monthly_pipeline_calls_ddd_only_when_eligible_candidates_exist():
    repository_root = Path(__file__).resolve().parents[2]
    ddd_workflow = yaml.load(
        (repository_root / ".github/workflows/ddd-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    monthly_workflow = yaml.load(
        (repository_root / ".github/workflows/monthly-universe-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )

    assert "workflow_call" in ddd_workflow["on"]
    assert "workflow_run" not in ddd_workflow["on"]
    caller = monthly_workflow["jobs"]["ddd-after-monthly"]
    assert caller["needs"] == "pipeline"
    assert caller["uses"] == "./.github/workflows/ddd-pipeline.yml"
    assert "has_eligible_opportunities == 'true'" in caller["if"]
    assert "allow_production_e2e" in ddd_workflow["on"]["workflow_call"]["inputs"]
    assert "inputs.allow_production_e2e" in caller["with"]["allow_production_e2e"]
    assert caller["with"]["skip_portfolio_reevaluation"] == "true"
    assert caller["with"]["trigger_type"] == "monthly"
    manual_scope = next(
        step for step in ddd_workflow["jobs"]["ddd"]["steps"]
        if step.get("name") == "Validate bounded manual candidate scope"
    )
    assert manual_scope["env"]["IDOS_TRIGGER_TYPE"] == (
        "${{ inputs.trigger_type || github.event.inputs.trigger_type || 'manual' }}"
    )
    assert ddd_workflow["on"]["workflow_call"]["inputs"]["trigger_type"]["type"] == "string"
    assert ddd_workflow["on"]["workflow_call"]["inputs"]["ticker"]["required"] == "false"
    assert ddd_workflow["on"]["workflow_call"]["inputs"]["candidate_tickers"]["required"] == "false"
    assert "candidate_tickers" not in caller["with"]


def test_monthly_manual_dispatch_scans_full_operable_universe():
    repository_root = Path(__file__).resolve().parents[2]
    ddd_workflow = yaml.load(
        (repository_root / ".github/workflows/ddd-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    monthly_workflow = yaml.load(
        (repository_root / ".github/workflows/monthly-universe-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    monthly_inputs = monthly_workflow["on"]["workflow_dispatch"]["inputs"]
    monthly_steps = monthly_workflow["jobs"]["pipeline"]["steps"]
    preview = next(step for step in monthly_steps if step.get("id") == "ddd-preview")
    caller = monthly_workflow["jobs"]["ddd-after-monthly"]
    ddd_inputs = ddd_workflow["on"]["workflow_call"]["inputs"]

    assert "candidate_tickers" not in monthly_inputs
    assert "allow_production_e2e" in monthly_inputs
    assert all(step.get("name") != "Validate bounded manual candidate scope" for step in monthly_steps)
    assert all("IDOS_CANDIDATE_TICKERS" not in step.get("env", {}) for step in monthly_steps)
    assert "TICKER" not in preview.get("env", {})
    assert "candidate_tickers" not in caller["with"]
    assert ddd_inputs["candidate_tickers"]["required"] == "false"


def test_monthly_changes_dispatch_pages_before_downstream_ddd():
    repository_root = Path(__file__).resolve().parents[2]
    workflow = yaml.load(
        (repository_root / ".github/workflows/monthly-universe-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    job = workflow["jobs"]["pipeline"]
    steps = job["steps"]
    save = next(step for step in steps if step.get("name") == "Save & commit results")
    publish = next(step for step in steps if step.get("name") == "Publish monthly Discovery updates")

    assert save["id"] == "save-results"
    assert 'echo "changed=true" >> "$GITHUB_OUTPUT"' in save["run"]
    assert 'echo "changed=false" >> "$GITHUB_OUTPUT"' in save["run"]
    assert publish["if"] == (
        "success() && steps.save-results.outputs.changed == 'true' "
        "&& github.ref == 'refs/heads/main'"
    )
    assert publish["run"] == "gh workflow run gh-pages.yml --ref main"
    assert job["permissions"]["actions"] == "write"


def test_monthly_workflow_uses_the_ddd_selector_for_downstream_gate():
    repository_root = Path(__file__).resolve().parents[2]
    workflow = yaml.load(
        (repository_root / ".github/workflows/monthly-universe-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    job = workflow["jobs"]["pipeline"]
    assert job["outputs"]["has_eligible_opportunities"] == (
        "${{ steps.ddd-preview.outputs.has_research_candidates }}"
    )
    preview = next(step for step in job["steps"] if step.get("id") == "ddd-preview")
    assert preview["if"] == "github.ref == 'refs/heads/main'"
    assert preview["env"]["EVENT_TYPE"] == "monthly"
    assert preview["run"] == "python scripts/ddd_research.py --preview"


def test_ddd_preview_exports_whether_any_candidates_were_selected(tmp_path):
    output_file = tmp_path / "github-output.txt"

    ddd_research.write_preview_output(False, output_file)
    ddd_research.write_preview_output(True, output_file)

    assert output_file.read_text(encoding="utf-8") == (
        "has_research_candidates=false\nhas_research_candidates=true\n"
    )


def test_assessment_only_workflow_runs_assessment_but_skips_research_and_monthly():
    repository_root = Path(__file__).resolve().parents[2]
    workflow = yaml.load(
        (repository_root / ".github/workflows/ddd-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    steps = {step["name"]: step for step in workflow["jobs"]["ddd"]["steps"] if step.get("name")}

    assert "assessment_only != 'true'" in steps["STEP 2 - ResearchWorker (DDD + AOIF + Hypothesis)"]["if"]
    assert steps["STEP 3-7 - Assessment Engines + Conviction + Rules + Board + Entry"]["if"] == (
        "github.event.inputs.preview_only != 'true'"
    )
    assert steps["STEP 3-7 - Assessment Engines + Conviction + Rules + Board + Entry"]["env"][
        "REASSESS_EXISTING"
    ] == "${{ inputs.assessment_only || false }}"
    assert "assessment_only != 'true'" in steps[
        "STEP 8 - Monthly Re-Assessment (Thesis + Conviction + Portfolio)"
    ]["if"]


def test_research_resume_queue_is_atomic_versioned_and_validated(tmp_path, monkeypatch):
    queue_path = tmp_path / "cache" / "ddd_research_resume.json"
    monkeypatch.setattr(ddd_research, "RESUME_QUEUE_PATH", queue_path)
    pending = [{"ticker": "AAPL", "opp_id": "OPP-AAPL", "next_attempt_date": "2026-10-27"}]

    ddd_research._save_resume_queue(pending)

    assert ddd_research._load_resume_queue() == pending
    assert not queue_path.with_suffix(".json.tmp").exists()
    queue_path.write_text('{"schema_version": 99, "pending": []}', encoding="utf-8")
    assert ddd_research._load_resume_queue() == []


def test_newly_completed_research_replaces_existing_assessment(tmp_path, monkeypatch):
    from scripts import ddd_assessment

    cache = tmp_path / "cache"
    cache.mkdir()
    previous = {"ticker": "AAPL", "opp_id": "OPP-AAPL", "recommendation": "BLOCKED"}
    (cache / "ddd_results.json").write_text(json.dumps({
        "processed": [{"ticker": "AAPL", "opp_id": "OPP-AAPL", "status": "completed"}],
        "assessments": [previous], "errors": [], "total": 1,
    }), encoding="utf-8")
    monkeypatch.setattr("idos.decision.assessment_pipeline.run_full_pipeline", lambda *args, **kwargs: {
        "ticker": "AAPL", "opp_id": "OPP-AAPL", "status": "completed", "recommendation": "WAIT",
    })
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("TICKER", "")
    monkeypatch.setenv("REASSESS_EXISTING", "false")
    monkeypatch.chdir(tmp_path)

    ddd_assessment.main()

    saved = json.loads((cache / "ddd_results.json").read_text(encoding="utf-8"))
    assert saved["assessments"] == [{
        "ticker": "AAPL", "opp_id": "OPP-AAPL", "status": "completed", "recommendation": "WAIT",
    }]


def test_scheduled_results_pr_requires_a_published_commit():
    repository_root = Path(__file__).parents[2]
    workflow = yaml.load(
        (repository_root / ".github/workflows/ddd-pipeline.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    steps = workflow["jobs"]["ddd"]["steps"]
    dispatch_inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert "continue_hourly_ramp" in dispatch_inputs
    input_validation = next(
        step for step in steps if step.get("name") == "Validate manual production opt-in and input combinations"
    )["run"]
    assert "RAMP_MODE_COUNT" in input_validation
    assert "inputs.continue_hourly_ramp" in input_validation
    run_context = next(step for step in steps if step.get("name") == "Set run context")["run"]
    continue_branch = run_context.split('inputs.continue_hourly_ramp', 1)[1].split(
        'elif [ "${{ github.event_name }}" = "repository_dispatch" ]', 1
    )[0]
    assert "RESET_DDD_HOURLY_RAMP=true" in run_context
    assert "RESUME_PENDING=true" in continue_branch
    assert "RESET_DDD_HOURLY_RAMP=true" not in continue_branch
    publish = next(step for step in steps if step.get("name") == "Commit results")
    publish_pr = next(step for step in steps if step.get("name") == "Validate and merge scheduled results PR")

    assert publish["id"] == "publish-results"
    assert "gh pr list --base main --head codex/ddd-research-results --state open" in publish_pr["run"]
    assert 'DISPATCH_OUTPUT=$(gh workflow run ci.yml --ref codex/ddd-research-results 2>&1)' in publish_pr["run"]
    assert 'actions/runs/([0-9]+)' in publish_pr["run"]
    assert 'headSha ==' in publish_pr["run"]
    assert 'createdAt >=' in publish_pr["run"]
    assert 'gh pr view "$OPEN_PR_NUMBER" --json headRefOid --jq' in publish_pr["run"]
    assert 'gh run view "$RUN_ID" --json event,headSha,status,conclusion' in publish_pr["run"]
    assert '"$CI_EVENT" != "workflow_dispatch"' in publish_pr["run"]
    assert '"$CI_SHA" != "$EXPECTED_SHA"' in publish_pr["run"]
    assert '"$CI_CONCLUSION" = "success"' in publish_pr["run"]
    assert '"$CURRENT_SHA" != "$EXPECTED_SHA"' in publish_pr["run"]
    assert "gh pr checks" not in publish_pr["run"]
    assert 'GitHub Actions run status temporarily unavailable' in publish_pr["run"]
    assert 'gh pr merge "$OPEN_PR_NUMBER" --squash' in publish_pr["run"]
    assert "--auto" not in publish_pr["run"]
    assert 'gh pr view "$OPEN_PR_NUMBER" --json state' in publish_pr["run"]
    assert 'if [ "$PR_STATE" != "MERGED" ]' in publish_pr["run"]
    continuation = next(step for step in steps if step.get("name") == "Continue hourly Research while due work remains")
    assert steps.index(continuation) > steps.index(publish_pr)
    assert "steps.publish-scheduled-results.outcome == 'success'" in continuation["if"]
    assert "git show origin/main:cache/ddd_research_resume.json" in continuation["run"]
    assert 'git merge --no-edit "origin/$TARGET_BRANCH"' in publish["run"]
    assert 'git rebase "origin/$TARGET_BRANCH"' not in publish["run"]
    assert "git merge --abort" in publish["run"]
    assert 'echo "changed=false"' in publish["run"]
    assert 'echo "changed=true"' in publish["run"]
    assert "steps.publish-results.outputs.changed == 'true'" in publish_pr["if"]
    assert "inputs.continue_hourly_ramp" in publish_pr["if"]
    assert "always()" in publish["if"]
    assert "cache/ddd_research_capacity.json" in publish["run"]
    assert "0 * * * *" in workflow["on"]["schedule"][0]["cron"] or any(
        item["cron"] == "0 * * * *" for item in workflow["on"]["schedule"]
    )
    assert any(step.get("name") == "Notify immediately on Research failure" for step in steps)
    assert any(step.get("name") == "Notify on downstream pipeline failure" for step in steps)
    assert "secrets.IDOS_GITHUB_TOKEN || secrets.GITHUB_TOKEN" in workflow["env"]["GH_TOKEN"]
    checkout = next(step for step in steps if step.get("uses") == "actions/checkout@v4")
    assert str(checkout["with"]["fetch-depth"]) == "0"
    results_branch = next(step for step in steps if step.get("name") == "Resume scheduled results branch")
    assert results_branch["run"] == "python scripts/sync_ddd_results_branch.py"




def test_resume_queue_prunes_quarantined_candidates_and_keeps_other_work(tmp_path, monkeypatch):
    queue_path = tmp_path / "cache" / "ddd_research_resume.json"
    quarantine_path = tmp_path / "cache" / "ddd_research_quarantine.json"
    monkeypatch.setattr(ddd_research, "RESUME_QUEUE_PATH", queue_path)
    monkeypatch.setattr(ddd_research, "QUARANTINE_PATH", quarantine_path)
    pending = [
        {"ticker": "XLF", "opp_id": "OPP-XLF", "next_attempt_date": "2026-11-23"},
        {"ticker": "ASML", "opp_id": "OPP-ASML", "next_attempt_date": "2026-11-23"},
    ]
    ddd_research._save_resume_queue(pending)
    ddd_research._save_quarantine([{"ticker": "XLF", "opp_id": "OPP-XLF"}])

    eligible = ddd_research._clean_resume_queue()

    assert eligible == [pending[1]]
    assert ddd_research._load_resume_queue() == [pending[1]]


def test_resume_queue_keeps_previous_checkpoint_when_commit_is_interrupted(tmp_path, monkeypatch):
    path = tmp_path / "cache/ddd_research_resume.json"
    monkeypatch.setattr(ddd_research, "RESUME_QUEUE_PATH", path)
    original = [{"ticker": "AAPL", "opp_id": "OPP-AAPL"}, {"ticker": "ASML", "opp_id": "OPP-ASML"}]
    ddd_research._save_resume_queue(original)
    replace = Path.replace
    def interrupted_replace(self, target):
        if self == path.with_suffix(".json.tmp"):
            raise KeyboardInterrupt("simulated process interruption before atomic commit")
        return replace(self, target)
    with monkeypatch.context() as interruption:
        interruption.setattr(Path, "replace", interrupted_replace)
        with pytest.raises(KeyboardInterrupt):
            ddd_research._save_resume_queue(original[1:])
    # A restarted process sees the complete previous queue, never a partial JSON.
    assert ddd_research._load_resume_queue() == original
    ddd_research._save_resume_queue(original[1:])
    assert ddd_research._load_resume_queue() == original[1:]
    assert not path.with_suffix(".json.tmp").exists()
