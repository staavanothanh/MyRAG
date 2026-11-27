"""Tests for Fernet credential encryption, thinking tag cleanup, and Vietnamese normalization."""

from myrag.utils.encryption import decrypt_value, encrypt_value
from myrag.utils.text_utils import (
    clean_thinking_content,
    norm_unicode_for_fts,
    safe_fts_trigram_terms,
    safe_fts_unicode_query,
)


def test_encryption_and_thinking_cleanup_roundtrip() -> None:
    secret = "sk-or-v1-test-placeholder-value"
    key = "unit-test-passphrase-123"
    token = encrypt_value(secret, encryption_key=key)
    assert token.startswith("pbkdf2v1:")
    assert secret not in token
    assert decrypt_value(token, encryption_key=key) == secret
    assert encrypt_value(token, encryption_key=key) == token

    assert clean_thinking_content("<think>hidden steps</think>\nFinal answer") == "Final answer"
    assert clean_thinking_content("reasoning</think>Actual reply") == "Actual reply"


def test_norm_unicode_for_fts_handles_vietnamese_d_stroke() -> None:
    assert norm_unicode_for_fts("Điều kiện kiểm tra ĐẶC BIỆT") == "dieu kien kiem tra dac biet"


def test_fts_query_builders_prioritize_numeric_codes_in_long_queries() -> None:
    query = (
        "theo phụ lục của thông tư đó, mã HS 5208.22.00 là mặt hàng gì "
        "và thuộc danh mục quản lý rủi ro nào?"
    )
    trigrams = safe_fts_trigram_terms(query)
    unicode_q = safe_fts_unicode_query(query)
    assert '"5208.22.00"' in trigrams
    assert unicode_q is not None
    assert '"5208"' in unicode_q
