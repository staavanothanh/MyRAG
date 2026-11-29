"""Offline checks only; synthetic traces are never live benchmark evidence."""

import builtins
import json
import socket

from scripts.benchmarks import rag_live as runner


def test_dry_run_avoids_dotenv_network_and_live(monkeypatch, capsys):
    original = builtins.open

    def guarded(file, *args, **kwargs):
        assert not str(file).endswith(".env")
        return original(file, *args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("network or live runner invoked")

    monkeypatch.setattr(builtins, "open", guarded)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(runner, "run_live", forbidden)
    assert runner.main([]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "dry_run"


def test_missing_live_prerequisites_are_safe(monkeypatch, capsys):
    monkeypatch.setattr(runner.os, "environ", {})
    assert runner.main(["--live"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "prerequisite_failed"
    assert set(result["missing_or_invalid"]) == set(runner.REQUIRED)


def test_settings_uses_explicit_role_values_and_no_dotenv(monkeypatch, tmp_path):
    from myrag.api.dependencies import build_default_container
    from myrag.config import MyRAGSettings

    env = {name: f"fixture-{name}" for name in runner.REQUIRED}
    env["MYRAG_EMBEDDING_DIM"] = "8"
    monkeypatch.setattr(
        MyRAGSettings,
        "__init__",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("settings sources invoked")),
    )
    cfg = runner.build_settings(env, tmp_path)
    c = build_default_container(cfg)
    assert c.llm.api_key == env["LLM_API_KEY"]
    assert c.llm.base_url == env["LLM_BASE_URL"]
    assert c.embedder.api_key == env["EMBEDDING_MODEL_API_KEY"]
    assert c.embedder.base_url == env["EMBEDDING_MODEL_BASE_URL"]
    assert c.judge.adapter.api_key == env["DECISION_MODEL_API_KEY"]
    assert c.judge.adapter.base_url == env["DECISION_MODEL_BASE_URL"]
    assert cfg.myrag_vault_dir == tmp_path / "vault"


def test_summary_missing_failure_and_small_samples():
    rows = [
        {
            "executed_action": "retrieve",
            "executed_route": "hybrid_chunks",
            "outcome": "completed",
            "total_latency_ms": 10,
            "ttft_ms": None,
            "planner_calls": 1,
            "planner_wasted_calls": 0,
            "citation_count": 2,
            "citation_payload_bytes": 20,
        },
        {
            "executed_action": "retrieve",
            "executed_route": "hybrid_chunks",
            "outcome": "error",
            "total_latency_ms": 999,
            "ttft_ms": 9,
            "planner_calls": 1,
            "planner_wasted_calls": 1,
            "citation_count": 0,
            "citation_payload_bytes": 0,
        },
        {"executed_action": None, "executed_route": None, "outcome": "incomplete"},
    ]
    result = runner.summarize(rows, 4)
    route = next(x for x in result["routes"] if x["executed_action"] == "retrieve")
    assert result["missing_traces"] == 1
    assert result["usage"] == result["cost"] == "unavailable"
    assert route["count"] == 2 and route["completed"] == 1
    assert route["p95_latency_ms"] == 10 and route["p50_ttft_ms"] is None
    assert route["planner_calls"] == 2 and route["planner_wasted_calls"] == 1
    assert route["citation_count"] == 2 and route["citation_payload_bytes"] == 20
    assert route["small_sample"]
    unknown = next(x for x in result["routes"] if x["executed_action"] == "unknown")
    assert unknown["planner_calls"] is None and unknown["citation_count"] is None
    assert runner.percentile([10, 20], 0.95) == 19.5
    assert "MYRAG_EMBEDDING_DIM" in runner.missing_config(
        {**dict.fromkeys(runner.REQUIRED, "x"), "MYRAG_EMBEDDING_DIM": "8"}
    )


def test_summary_preserves_planner_duration_without_inventing_missing_samples():
    rows = [
        {
            "executed_action": "retrieve",
            "executed_route": "tabular_sql",
            "outcome": "completed",
            "planner_latency_ms": 37.0,
        },
        {
            "executed_action": "retrieve",
            "executed_route": "tabular_sql",
            "outcome": "error",
            "planner_latency_ms": 999.0,
        },
        {
            "executed_action": "retrieve",
            "executed_route": "tabular_sql",
            "outcome": "completed",
        },
    ]
    route = runner.summarize(rows, 3)["routes"][0]
    assert route["planner_latency_samples"] == 1
    assert route["p50_planner_latency_ms"] == 37.0
    assert route["p95_planner_latency_ms"] == 37.0
    missing = runner.summarize([rows[-1]], 1)["routes"][0]
    assert missing["planner_latency_samples"] == 0
    assert missing["p50_planner_latency_ms"] is None
    assert missing["p95_planner_latency_ms"] is None


def test_setup_failure_is_redacted(monkeypatch, capsys):
    for name in runner.REQUIRED:
        monkeypatch.setenv(name, "secret-test-value")
    monkeypatch.setenv("MYRAG_EMBEDDING_DIM", "1024")

    async def fail(*args):
        raise RuntimeError("secret-test-value question answer document")

    monkeypatch.setattr(runner, "run_live", fail)
    assert runner.main(["--live"]) == 1
    output = capsys.readouterr().out
    assert json.loads(output)["reason"] == "setup_or_provider_error"
    assert "secret-test-value" not in output and "question answer document" not in output
