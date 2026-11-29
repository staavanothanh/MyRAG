"""Independent CLI safety and aggregate contracts; never live measurement evidence."""

import json
import socket

import httpx
import pytest

from scripts.benchmarks import rag_live as runner


def test_missing_config_never_initializes_settings_or_opens_network(monkeypatch, capsys):
    from myrag.config import MyRAGSettings

    def forbidden(*args, **kwargs):
        pytest.fail("preflight invoked settings or network")

    monkeypatch.setattr(runner.os, "environ", {})
    monkeypatch.setattr(MyRAGSettings, "__init__", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "request", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    monkeypatch.setattr(runner, "run_live", forbidden)
    assert runner.main(["--live"]) == 2
    assert set(json.loads(capsys.readouterr().out)["missing_or_invalid"]) == set(runner.REQUIRED)


@pytest.mark.parametrize("repeats", ["0", "26", "-1"])
def test_invalid_call_budget_is_rejected_before_execution(monkeypatch, repeats):
    def forbidden(*args, **kwargs):
        pytest.fail("invalid CLI budget executed live runner")

    monkeypatch.setattr(runner, "run_live", forbidden)
    with pytest.raises(SystemExit) as exc:
        runner.main(["--live", "--repeats", repeats])
    assert exc.value.code == 2


def test_route_counts_do_not_hide_failed_or_incomplete_ttft():
    completed = [
        {
            "outcome": "completed",
            "executed_action": "direct",
            "executed_route": "direct",
            "total_latency_ms": value,
            "ttft_ms": None,
        }
        for value in range(1, 21)
    ]
    failed = [
        {
            "outcome": outcome,
            "executed_action": "direct",
            "executed_route": "direct",
            "total_latency_ms": 100000,
            "ttft_ms": 100000,
        }
        for outcome in ("error", "incomplete")
    ]
    result = runner.summarize(completed + failed, 23)
    route = result["routes"][0]
    assert result["attempted"] == 23 and result["missing_traces"] == 1
    assert route["count"] == 22 and route["completed"] == 20
    assert route["failed_or_incomplete"] == 2
    assert route["latency_samples"] == 20
    assert route["p50_latency_ms"] == 10.5
    assert route["p95_latency_ms"] == 19.05
    assert route["ttft_samples"] == 0
    assert route["p50_ttft_ms"] is None and route["p95_ttft_ms"] is None
    assert route["small_sample"] is False
    assert result["usage"] == result["cost"] == "unavailable"
