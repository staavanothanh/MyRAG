"""Field-level Fernet encryption for stored credentials.

Selectively adapted from Open Notebook (`open_notebook/utils/encryption.py`, MIT License).
"""

import base64
import hashlib
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

PBKDF2_MARKER = "pbkdf2v1:"
PBKDF2_ITERATIONS = 600_000
PBKDF2_SALT = b"open-notebook-credential-v1"


def get_secret_from_env(var_name: str) -> str | None:
    """Read secret from `<VAR>_FILE` if set, otherwise `<VAR>` environment variable."""
    file_path = os.environ.get(f"{var_name}_FILE")
    if file_path:
        path = Path(file_path)
        if path.exists() and path.is_file():
            secret = path.read_text(encoding="utf-8").strip()
            if secret:
                return secret
    return os.environ.get(var_name)


def derive_fernet_key(passphrase: str) -> bytes:
    """Derive a URL-safe base64 Fernet key from an arbitrary passphrase using PBKDF2."""
    derived = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), PBKDF2_SALT, PBKDF2_ITERATIONS)
    return base64.urlsafe_b64encode(derived)


def _get_passphrase(encryption_key: str | None = None) -> str:
    key = (
        encryption_key
        if encryption_key is not None
        else get_secret_from_env("OPEN_NOTEBOOK_ENCRYPTION_KEY")
    )
    if not key:
        raise ValueError(
            "OPEN_NOTEBOOK_ENCRYPTION_KEY is not set. Configure it to encrypt/decrypt credentials."
        )
    return key


def encrypt_value(value: str, *, encryption_key: str | None = None) -> str:
    """Encrypt plaintext with PBKDF2-derived Fernet key and version prefix."""
    if value.startswith(PBKDF2_MARKER):
        try:
            decrypt_value(value, encryption_key=encryption_key)
        except ValueError:
            pass
        else:
            return value
    fernet = Fernet(derive_fernet_key(_get_passphrase(encryption_key)))
    return PBKDF2_MARKER + fernet.encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_value(value: str, *, encryption_key: str | None = None) -> str:
    """Decrypt a `pbkdf2v1:` ciphertext (or legacy SHA-256 Fernet token)."""
    passphrase = _get_passphrase(encryption_key)
    if value.startswith(PBKDF2_MARKER):
        token = value[len(PBKDF2_MARKER) :].encode("ascii")
        try:
            return Fernet(derive_fernet_key(passphrase)).decrypt(token).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError(
                "Decryption failed: check OPEN_NOTEBOOK_ENCRYPTION_KEY configuration."
            ) from exc

    legacy_key = base64.urlsafe_b64encode(hashlib.sha256(passphrase.encode()).digest())
    try:
        return Fernet(legacy_key).decrypt(value.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Decryption failed: legacy ciphertext does not match OPEN_NOTEBOOK_ENCRYPTION_KEY."
        ) from exc
