"""Offline wiring test. Fake adapter measurements are never live evidence."""

import asyncio

import httpx

from scripts.benchmarks import rag_live as runner
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


def test_disposable_fixture_and_public_stream_offline(monkeypatch):
    from loguru import logger

    import myrag.api.dependencies as dependencies

    def no_network(*args, **kwargs):
        raise AssertionError("network forbidden")

    monkeypatch.setattr(httpx.AsyncClient, "request", no_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_network)
    monkeypatch.setattr(logger, "remove", lambda: None)
    monkeypatch.setattr(runner.logging, "disable", lambda *_: None)
    monkeypatch.setattr(
        dependencies, "OpenAICompatEmbeddingAdapter", lambda **kw: FakeEmbeddingAdapter(1024)
    )
    monkeypatch.setattr(dependencies, "OpenAICompatLLMAdapter", lambda **kw: FakeLLMAdapter())
    monkeypatch.setattr(dependencies, "OpenRouterClefAdapter", lambda **kw: FakeSystemOneAdapter())
    env = {key: "test" for key in runner.REQUIRED}
    env["MYRAG_EMBEDDING_DIM"] = "1024"
    result = asyncio.run(runner.run_live(env, 1))
    assert result["attempted"] == len(runner.QUESTIONS)
    assert result["traces"] == len(runner.QUESTIONS)
    assert sum(row["count"] for row in result["routes"]) == len(runner.QUESTIONS)
