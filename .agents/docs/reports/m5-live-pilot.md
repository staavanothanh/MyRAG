# M5 live pilot — 2026-11-29

## Outcome

TechLead ran the real adapters and public RAG stream on application artifact `159eda2`, using `scripts/m5_live_runner.py` with one repeat. The pilot completed four of four requests, retained four route traces, and recorded no failed/incomplete requests or missing traces. This is live-provider evidence on synthetic temporary data, not a production benchmark.

Machine-readable evidence: `m5-live-pilot.json`. Measurement timestamp: `2026-11-29T12:29:11.704366+00:00`.

## Safety and execution

- Shinn authorized controlled credit use for all three model roles. No additional provider run was started after this pilot.
- The designated secure configuration was parsed only inside the foreground process. Values were never printed, copied to an artifact, or committed. No `.env` was read.
- Nine required provider fields were supplied. `MYRAG_EMBEDDING_DIM=1024` was explicitly supplied from the project's existing schema/configuration default; it was not inferred from a provider response.
- Each role kept its own supplied endpoint, model and API key. Endpoint validation required HTTPS and disallowed URL credentials, query strings and fragments.
- The existing runner supplied the synthetic workbook, temporary Vault, SQLite and DuckDB. No source data from `.agents/data` or `D:/MyRAG_Vault` was sent. No real Vault/index was modified or re-indexed.
- The foreground wrapper enforced a 180-second asynchronous timeout and a maximum of 30 HTTP send attempts. The pilot took 29.18 seconds and used 17 send attempts. These bounds are NOT a USD spending cap.
- An observer wrapped `httpx.AsyncClient.send` to count requests/status codes without logging payloads, URLs, headers or response content. It delegated to the original transport and did not replace adapters, routing decisions or provider responses.
- All 17 observed responses were HTTP 200: 3 embedding requests and 14 requests at a shared configured endpoint. The observer could not separate LLM and System One at that shared endpoint; do not invent per-role counts.
- Raw logs and exception bodies were suppressed. Only allowlisted aggregate metrics and error type names could be emitted. Secret configuration stayed in process memory and was cleared after execution.

## Measurements

Each executed route has only two samples. p95 is an interpolated statistic of these two observations, not a stable production percentile.

| Executed action / route | Completed | p50 total ms | p95 total ms | p50 TTFT ms | p95 TTFT ms | p50 Planner ms | p95 Planner ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| direct / direct | 2 | 2931.57 | 3018.72 | 2852.36 | 2906.18 | 0.00 | 0.00 |
| retrieve / tabular_sql | 2 | 9587.22 | 10740.20 | 7383.45 | 8028.31 | 1705.12 | 1970.06 |

- Chốt 1 decisions: `direct:hybrid_chunks=2`, `retrieve:tabular_sql=2`. These differ deliberately from the executed route grouping.
- Planner calls: direct 0, retrieve 2. Wasted Planner calls: 0 for both groups.
- Citation counts/payload bytes: direct 0/4; retrieve 3/1829. Empty citation lists serialize to bytes; zero citations does not imply zero serialized bytes.
- `clarify` and other retrieval routes were not observed. The runner did not force a route. No p50/p95 is claimed for unobserved routes.
- Provider usage and monetary cost remain `unavailable`; HTTP request counts are not token usage or a price estimate.
- A completed trace is not proof that every live answer was semantically correct. Correctness evidence remains the separate deterministic, differential and browser acceptance suites.

## Decision and remaining verification

Keep sequential routing. The small live sample provides no basis for changing routing thresholds, speculative Planner calls, or treating the observed route mix as representative traffic. Keep Phase A hierarchy fallback; real re-index is unnecessary for this pilot.

The configuration blocker is resolved. Submit this pilot and the Planner-duration fix to QA for final contract assessment. Do not claim full M5 route coverage, production latency/cost readiness, or merge approval merely because the pilot exited successfully. QA must explicitly address the unobserved clarify route and unavailable cost against the original measurement-only scope. Do not silently weaken the gate or run more paid samples to manufacture route coverage.
