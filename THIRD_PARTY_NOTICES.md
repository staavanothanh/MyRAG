# Third-Party Notices

## Open Notebook (MIT License)

MyRAG incorporates selectively adapted utilities, design tokens, and UI component
foundations derived from **Open Notebook** (`v1.15.1`, commit `0c1e7ab`), created
by Luis Novo (`https://github.com/lfnovo/open-notebook`).

- Upstream License: MIT License (see `LICENSE` in the repository root)
- Copyright (c) 2024 Luis Novo
- Adapted components:
  - Fernet / PBKDF2-HMAC-SHA256 encryption helper (`myrag/utils/encryption.py`)
  - Reasoning tag cleanup and text extraction helpers (`myrag/utils/text_utils.py`)
  - Ask-entry Query Strategy Planner & grounded answer citation structure (`myrag/rag/query_planner.py`, adapted from `prompts/ask/entry.jinja` and `prompts/ask/final_answer.jinja`)
  - Quiet Green Tailwind CSS design tokens and Radix UI / shadcn primitives (`frontend/src/app/globals.css`, `frontend/src/components/ui/`)
