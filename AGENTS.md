# MyRAG — Agent Rules

MyRAG is a single-user, local-first Chatbot RAG application (SQLite + sqlite-vec + DuckDB + FastAPI + Next.js) derived selectively from Open Notebook (`MIT`, see `THIRD_PARTY_NOTICES.md`).

## Stack & Ports

- Frontend: Next.js 16 + React 19 + Tailwind CSS v4 (`http://localhost:3000`, proxies `/api/*` -> `http://127.0.0.1:5055`)
- Backend: FastAPI + Uvicorn (`http://127.0.0.1:5055`)
- Storage: In-process SQLite (WAL + FTS5 `unicode61`/`trigram` + `sqlite-vec`) + DuckDB (`./.myrag_index/`), reading a read-only local Vault folder (`./data/vault/`)

## Commands (Windows PowerShell / `.venv`)

- Run tests: `.\.venv\Scripts\python.exe -m pytest tests/ -v`
- Lint Python: `.\.venv\Scripts\python.exe -m ruff check myrag tests`
- Format Python: `.\.venv\Scripts\python.exe -m ruff format myrag tests`
- Typecheck Python: `.\.venv\Scripts\python.exe -m mypy myrag`
- Start API: `.\.venv\Scripts\python.exe -m uvicorn myrag.api.main:app --host 127.0.0.1 --port 5055 --reload`
- Frontend (inside `frontend/`): `npm run lint` · `npm run build` · `npm run dev`

## Hard Rules

- **Never read, print, echo, or log `.env` or any secret** (`LLM_API_KEY`, `DECISION_MODEL_API_KEY`, `EMBEDDING_MODEL_API_KEY`, `OPEN_NOTEBOOK_ENCRYPTION_KEY`, `MYRAG_APP_PASSWORD`, `Authorization` headers).
- **Decoupled 3-Role Provider Config:** Always route LLM (`LLM_API_KEY`/`LLM_BASE_URL`), System One (`DECISION_MODEL_API_KEY`/`DECISION_MODEL_BASE_URL`), and Embeddings (`EMBEDDING_MODEL_API_KEY`/`EMBEDDING_MODEL_BASE_URL`) through their own adapters/settings.
- **Domain, Language & Template Agnostic (`ADR-05`):** Zero hard-coded business domains, custom regexes, or language-specific rules in `myrag/`. Normalize `đ/Đ -> d/D` before NFD for SQLite FTS5 `unicode61` and index `{title} + {location}` alongside chunk content.
- **Fail-Loud System One:** Never catch System One API errors and degrade to `0.0`. Raise typed `ExternalServiceError` / `RateLimitError`.
- **Read-Only Local Vault:** Never modify, move, or delete user files inside `MYRAG_VAULT_DIR`.
- **Async-First:** Keep HTTP/DB/RAG calls non-blocking (`async def` / `asyncio.to_thread`).

## Architecture Docs

- Specification: [discuss3.md](.agents/docs/discuss3.md)
- Decision Records (ADRs): [.agents/docs/adrs/README.md](.agents/docs/adrs/README.md)
- Phase 0 Benchmarks: [phase0-report.md](.agents/docs/phase0-report.md)
