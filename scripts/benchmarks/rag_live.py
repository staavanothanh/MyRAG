"""Opt-in M5 measurement using disposable storage; no provider calls by default."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import tempfile
from pathlib import Path
from typing import Any

REQUIRED = (
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "MYRAG_LLM_MODEL",
    "DECISION_MODEL_API_KEY",
    "DECISION_MODEL_BASE_URL",
    "MYRAG_SYSTEM_ONE_MODEL",
    "EMBEDDING_MODEL_API_KEY",
    "EMBEDDING_MODEL_BASE_URL",
    "MYRAG_EMBEDDING_MODEL",
    "MYRAG_EMBEDDING_DIM",
)
# Synthetic, public-domain fixture; prompts are never emitted in output.
QUESTIONS = (
    "Hello!",
    "What is the quantity of the blue item in the fixture workbook?",
    "Compare the item quantities in the fixture workbook.",
    "Can you clarify what I mean?",
)


def missing_config(env: dict[str, str]) -> list[str]:
    missing = [name for name in REQUIRED if not env.get(name, "").strip()]
    try:
        if int(env.get("MYRAG_EMBEDDING_DIM", "0")) != 1024:
            raise ValueError
    except ValueError:
        if "MYRAG_EMBEDDING_DIM" not in missing:
            missing.append("MYRAG_EMBEDDING_DIM")
    return missing


def build_settings(env: dict[str, str], root: Path):
    # model_construct does not invoke BaseSettings sources, including dotenv or ambient env.
    from myrag.config import MyRAGSettings

    return MyRAGSettings.model_construct(
        LLM_API_KEY=env["LLM_API_KEY"],
        LLM_BASE_URL=env["LLM_BASE_URL"],
        MYRAG_LLM_MODEL=env["MYRAG_LLM_MODEL"],
        DECISION_MODEL_API_KEY=env["DECISION_MODEL_API_KEY"],
        DECISION_MODEL_BASE_URL=env["DECISION_MODEL_BASE_URL"],
        MYRAG_SYSTEM_ONE_MODEL=env["MYRAG_SYSTEM_ONE_MODEL"],
        EMBEDDING_MODEL_API_KEY=env["EMBEDDING_MODEL_API_KEY"],
        EMBEDDING_MODEL_BASE_URL=env["EMBEDDING_MODEL_BASE_URL"],
        MYRAG_EMBEDDING_MODEL=env["MYRAG_EMBEDDING_MODEL"],
        MYRAG_EMBEDDING_DIM=int(env["MYRAG_EMBEDDING_DIM"]),
        MYRAG_VAULT_DIR=root / "vault",
        MYRAG_INDEX_DIR=root / "index",
    )


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * fraction
    lo = math.floor(position)
    hi = math.ceil(position)
    return round(values[lo] + (values[hi] - values[lo]) * (position - lo), 2)


def sum_if_present(rows: list[dict[str, Any]], name: str) -> int | None:
    values = [row.get(name) for row in rows]
    if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
        return None
    return sum(values)


def summarize(traces: list[dict[str, Any]], attempted: int) -> dict[str, Any]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for trace in traces:
        action = trace.get("executed_action")
        route = trace.get("executed_route")
        key = (
            action if action in {"direct", "clarify", "retrieve"} else "unknown",
            route
            if route
            in {
                "direct",
                "clarify",
                "full_doc",
                "hybrid_chunks",
                "tabular_sql",
                "multi_source_hybrid",
                "structured_doc_tree",
            }
            else "unknown",
        )
        groups.setdefault(key, []).append(trace)
    routes = []
    for (action, route), rows in sorted(groups.items()):
        completed = [row for row in rows if row.get("outcome") == "completed"]
        latency = [
            float(row["total_latency_ms"])
            for row in completed
            if row.get("total_latency_ms") is not None
        ]
        ttft = [float(row["ttft_ms"]) for row in completed if row.get("ttft_ms") is not None]
        planner_latency = [
            float(row["planner_latency_ms"])
            for row in completed
            if row.get("planner_latency_ms") is not None
        ]
        routes.append(
            {
                "executed_action": action,
                "executed_route": route,
                "count": len(rows),
                "completed": len(completed),
                "failed_or_incomplete": len(rows) - len(completed),
                "latency_samples": len(latency),
                "p50_latency_ms": percentile(latency, 0.5),
                "p95_latency_ms": percentile(latency, 0.95),
                "ttft_samples": len(ttft),
                "p50_ttft_ms": percentile(ttft, 0.5),
                "p95_ttft_ms": percentile(ttft, 0.95),
                "planner_latency_samples": len(planner_latency),
                "p50_planner_latency_ms": percentile(planner_latency, 0.5),
                "p95_planner_latency_ms": percentile(planner_latency, 0.95),
                "planner_calls": sum_if_present(rows, "planner_calls"),
                "planner_wasted_calls": sum_if_present(rows, "planner_wasted_calls"),
                "citation_count": sum_if_present(rows, "citation_count"),
                "citation_payload_bytes": sum_if_present(rows, "citation_payload_bytes"),
                "small_sample": len(completed) < 20,
            }
        )
    decisions: dict[str, int] = {}
    for trace in traces:
        action = trace.get("chot1_action")
        route = trace.get("chot1_route")
        action = action if action in {"direct", "clarify", "retrieve"} else "unknown"
        route = (
            route
            if route
            in {"hybrid_chunks", "tabular_sql", "multi_source_hybrid", "structured_doc_tree"}
            else "unknown"
        )
        key = f"{action}:{route}"
        decisions[key] = decisions.get(key, 0) + 1
    return {
        "chot1_decisions": decisions,
        "attempted": attempted,
        "traces": len(traces),
        "missing_traces": max(0, attempted - len(traces)),
        "routes": routes,
        "usage": "unavailable",
        "cost": "unavailable",
        "limitations": (
            "Synthetic prompts and fixture; small route samples do not establish production "
            "percentiles. Actual route coverage is not guaranteed."
        ),
    }


async def run_live(env: dict[str, str], repeats: int) -> dict[str, Any]:
    from loguru import logger
    from openpyxl import Workbook

    from myrag.api.dependencies import build_default_container

    # Providers log raw response bodies on errors. Suppress all such logs and tracebacks.
    logger.remove()
    logging.disable(logging.CRITICAL)
    traces: list[dict[str, Any]] = []
    attempted = 0
    with tempfile.TemporaryDirectory(prefix="myrag-m5-") as directory:
        root = Path(directory)
        cfg = build_settings(env, root)
        cfg.myrag_vault_dir.mkdir(parents=True)
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Item", "Quantity"])
        sheet.append(["Blue", 7])
        sheet.append(["Green", 4])
        workbook.save(cfg.myrag_vault_dir / "fixture.xlsx")
        container = build_default_container(cfg)
        await container.store.initialize()
        report = await container.vault_sync.sync()
        if report.errors or report.added != 1:
            return {"status": "prerequisite_failed", "reason": "fixture_ingest_failed"}
        original = container.store.log_route_telemetry

        async def record(*, session_id, metadata):
            await original(session_id=session_id, metadata=metadata)
            traces.append(dict(metadata))

        container.store.log_route_telemetry = record
        for _ in range(repeats):
            for question in QUESTIONS:
                attempted += 1
                try:
                    session = await container.store.create_session()
                    async for _event in container.chat_rag.stream_answer(
                        session_id=session["id"], user_query=question
                    ):
                        pass
                except Exception:
                    # Errors may contain provider response bodies or user content.
                    continue
    result = summarize(traces, attempted)
    result["status"] = (
        "completed"
        if len(traces) == attempted and all(t.get("outcome") == "completed" for t in traces)
        else "partial_failure"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="M5 opt-in live benchmark on temporary synthetic data"
    )
    parser.add_argument(
        "--live", action="store_true", help="explicitly authorize provider calls and charges"
    )
    parser.add_argument("--repeats", type=int, default=1, choices=range(1, 26), metavar="1..25")
    args = parser.parse_args(argv)
    if not args.live:
        print(
            json.dumps(
                {
                    "status": "dry_run",
                    "network_calls": 0,
                    "fixture": "temporary",
                    "live_opt_in": "--live",
                }
            )
        )
        return 0
    env = dict(os.environ)
    missing = missing_config(env)
    if missing:
        print(json.dumps({"status": "prerequisite_failed", "missing_or_invalid": missing}))
        return 2
    try:
        result = asyncio.run(run_live(env, args.repeats))
    except Exception:
        result = {"status": "prerequisite_failed", "reason": "setup_or_provider_error"}
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
