"""Tests for Fernet credential encryption, thinking tag cleanup, and Vietnamese normalization."""

from myrag.utils.encryption import decrypt_value, encrypt_value
from myrag.utils.text_utils import clean_thinking_content, norm_unicode_for_fts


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
