# MyRAG

Single-user, local-first Chatbot RAG application powered by SQLite (`FTS5` + `sqlite-vec`), DuckDB, OpenRouter / OpenAI-compatible AI models, and **System One** (`clef-flash`) evidence verification.

## Quickstart

1. Copy `.env.example` to `.env` and fill in your API keys (`LLM_API_KEY`, `DECISION_MODEL_API_KEY`, `EMBEDDING_MODEL_API_KEY`) and `OPEN_NOTEBOOK_ENCRYPTION_KEY`.
2. Install Python dependencies in `.venv`:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
3. Start the FastAPI backend:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn myrag.api.main:app --host 127.0.0.1 --port 5055 --reload
   ```
4. Install & start the Next.js frontend:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
5. Put documents (`.md`, `.txt`, `.pdf`, `.docx`) into `./data/vault/` (subfolders act as collection filters), open `http://localhost:3000`, click **Đồng bộ kho**, and start chatting with citations.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
.\.venv\Scripts\python.exe -m ruff check myrag tests
.\.venv\Scripts\python.exe -m mypy myrag
```

## RAG benchmark

Run the isolated benchmark in dry-run mode (no network calls):

```powershell
.\\.venv\\Scripts\\python.exe -m scripts.benchmarks.rag_live
```

The benchmark tests are offline and use fake adapters:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest tests/benchmarks/test_rag_live.py tests/benchmarks/test_rag_live_integration.py tests/acceptance/test_rag_live_audit.py -q
```

Live mode is opt-in, uses temporary fixture/storage, and may incur provider charges. Export the three provider roles explicitly before running it:

```powershell
.\\.venv\\Scripts\\python.exe -m scripts.benchmarks.rag_live --live --repeats 1
```

The runner does not load `.env`, does not use the real Vault/index, and keeps live output to safe aggregate telemetry.

## License & Attribution

Licensed under the MIT License (`LICENSE`). Derived selectively from Open Notebook — see `THIRD_PARTY_NOTICES.md`.
