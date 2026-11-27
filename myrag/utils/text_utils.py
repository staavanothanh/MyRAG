"""Text cleanup, reasoning-tag stripping, and multilingual FTS5 normalization helpers."""

import re
import unicodedata
from typing import Any

THINK_PATTERN = re.compile(r"<think>(.*?)</think>", re.DOTALL)
THINK_PATTERN_NO_OPEN = re.compile(r"^(.*?)</think>", re.DOTALL)
_TOKEN_RE = re.compile(r"[0-9a-zA-Z]+")


def clean_thinking_content(content: str) -> str:
    """Strip `<think>...</think>` blocks cleanly (adapted from Open Notebook)."""
    if not isinstance(content, str):
        return str(content) if content is not None else ""
    if len(content) > 250_000:
        return content

    if THINK_PATTERN.search(content):
        cleaned = THINK_PATTERN.sub("", content)
        return re.sub(r"\n\s*\n\s*\n", "\n\n", cleaned).strip()

    malformed = THINK_PATTERN_NO_OPEN.match(content)
    if malformed:
        return content[malformed.end() :].strip()

    stripped = content.lstrip()
    if stripped.startswith("<think>"):
        return ""

    return content


def extract_text_content(content: Any) -> str:
    """Extract plain text from string or OpenAI/Gemini multimodal content parts."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and "text" in part:
                parts.append(str(part["text"]))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return str(content)


def norm_unicode_for_fts(text: str) -> str:
    """Normalize multilingual text for SQLite FTS5 `unicode61 remove_diacritics 2`.

    Explicitly maps Vietnamese `đ/Đ -> d/D` before NFD combining-mark stripping so
    accentless and accented Vietnamese queries match identically.
    """
    mapped = text.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", mapped)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return stripped.lower()


def safe_fts_unicode_query(query: str, max_terms: int = 16) -> str | None:
    """Convert raw user query into a safe `OR`-joined FTS5 unicode61 query string."""
    norm = norm_unicode_for_fts(query)
    terms = [tok for tok in _TOKEN_RE.findall(norm) if len(tok) >= 2]
    deduped = list(dict.fromkeys(terms))
    if not deduped:
        return None
    digit_terms = [t for t in deduped if any(ch.isdigit() for ch in t)]
    other_terms = [t for t in deduped if not any(ch.isdigit() for ch in t)]
    prioritized = (digit_terms + other_terms)[:max_terms]
    return " OR ".join(f'"{t}"' for t in prioritized)


def safe_fts_trigram_terms(query: str, max_terms: int = 8) -> list[str]:
    """Extract quoted trigram terms (>= 3 chars) prioritizing numeric/code identifiers."""
    cleaned = re.sub(r'["\'\(\)\*\:\^\{\}\[\]]', " ", query)
    candidates: list[str] = []
    for raw_part in cleaned.split():
        part = raw_part.strip(".,;:!?")
        if len(part) >= 3:
            candidates.append(part)
    deduped = list(dict.fromkeys(candidates))
    digit_terms = [t for t in deduped if any(ch.isdigit() for ch in t)]
    longer_terms = [
        t for t in deduped if not any(ch.isdigit() for ch in t) and len(t) >= 4
    ]
    short_terms = [
        t for t in deduped if not any(ch.isdigit() for ch in t) and len(t) < 4
    ]
    prioritized = (digit_terms + longer_terms + short_terms)[:max_terms]
    return [f'"{term.replace(chr(34), "")}"' for term in prioritized]
