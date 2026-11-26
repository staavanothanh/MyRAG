.PHONY: dev-api dev-frontend test lint format typecheck check

PYTHON := .venv/Scripts/python.exe

dev-api:
	$(PYTHON) -m uvicorn myrag.api.main:app --host 127.0.0.1 --port 5055 --reload

dev-frontend:
	cd frontend && npm run dev

test:
	$(PYTHON) -m pytest tests/ -v

lint:
	$(PYTHON) -m ruff check myrag tests

format:
	$(PYTHON) -m ruff format myrag tests

typecheck:
	$(PYTHON) -m mypy myrag

check: lint typecheck test
	cd frontend && npm run lint && npm run build
