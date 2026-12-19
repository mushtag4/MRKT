"""Encrypted Telegram MTProto StringSession storage using PyNaCl SecretBox (AEAD).

Security rules (NFR-01 / NFR-02):
- Never store plaintext MTProto session strings on disk or in Git.
- Never include session bytes, plaintext, or encryption keys in logs or exception messages.
- Uses XSalsa20-Poly1305 authenticated encryption via PyNaCl (already in requirements.txt).
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from pathlib import Path

from nacl.exceptions import CryptoError
from nacl.secret import SecretBox
from nacl.utils import random as nacl_random

ENVELOPE_VERSION = 1
ENVELOPE_ALGORITHM = "xsalsa20poly1305"


class TelegramSessionError(RuntimeError):
    """Raised when session encryption, decryption, or loading fails safely."""


def generate_encryption_key() -> str:
    """Generate a new base64-encoded 32-byte key suitable for SecretBox."""
    return base64.urlsafe_b64encode(nacl_random(SecretBox.KEY_SIZE)).decode("ascii")


def _decode_key(key_b64: str | None) -> bytes:
    if not key_b64 or not key_b64.strip():
        raise TelegramSessionError("TELEGRAM_SESSION_ENCRYPTION_KEY is not configured.")
    raw = key_b64.strip()
    try:
        key = base64.urlsafe_b64decode(raw.encode("ascii"))
    except (ValueError, UnicodeEncodeError, binascii.Error) as exc:
        raise TelegramSessionError(
            "TELEGRAM_SESSION_ENCRYPTION_KEY is not valid base64."
        ) from exc
    if len(key) != SecretBox.KEY_SIZE:
        raise TelegramSessionError(
            f"TELEGRAM_SESSION_ENCRYPTION_KEY must decode to {SecretBox.KEY_SIZE} bytes."
        )
    return key


def encrypt_session_string(plaintext_session: str, key_b64: str) -> str:
    """Encrypt a Telethon StringSession into a versioned JSON AEAD envelope."""
    if not plaintext_session or not plaintext_session.strip():
        raise TelegramSessionError("Refusing to encrypt an empty Telegram session string.")
    box = SecretBox(_decode_key(key_b64))
    encrypted = box.encrypt(plaintext_session.strip().encode("utf-8"))
    envelope = {
        "v": ENVELOPE_VERSION,
        "alg": ENVELOPE_ALGORITHM,
        "ciphertext": base64.urlsafe_b64encode(bytes(encrypted)).decode("ascii"),
    }
    return json.dumps(envelope, separators=(",", ":"))


def decrypt_session_string(envelope_json: str, key_b64: str) -> str:
    """Decrypt and authenticate a versioned JSON AEAD envelope into memory."""
    if not envelope_json or not envelope_json.strip():
        raise TelegramSessionError("Encrypted Telegram session payload is empty.")
    box = SecretBox(_decode_key(key_b64))
    try:
        envelope = json.loads(envelope_json)
    except json.JSONDecodeError as exc:
        raise TelegramSessionError("Encrypted Telegram session file is not valid JSON.") from exc

    if not isinstance(envelope, dict):
        raise TelegramSessionError("Encrypted Telegram session envelope must be an object.")
    if envelope.get("v") != ENVELOPE_VERSION or envelope.get("alg") != ENVELOPE_ALGORITHM:
        raise TelegramSessionError("Unsupported encrypted Telegram session envelope format.")

    ct_b64 = envelope.get("ciphertext")
    if not isinstance(ct_b64, str) or not ct_b64:
        raise TelegramSessionError("Encrypted Telegram session envelope is missing ciphertext.")

    try:
        ciphertext = base64.urlsafe_b64decode(ct_b64.encode("ascii"))
    except (ValueError, UnicodeEncodeError, binascii.Error) as exc:
        raise TelegramSessionError(
            "Encrypted Telegram session ciphertext is not valid base64."
        ) from exc

    try:
        plaintext_bytes = box.decrypt(ciphertext)
    except CryptoError as exc:
        raise TelegramSessionError(
            "Failed to decrypt Telegram session (wrong key or tampered ciphertext)."
        ) from exc

    session = plaintext_bytes.decode("utf-8").strip()
    if not session:
        raise TelegramSessionError("Decrypted Telegram session is empty.")
    return session


def save_encrypted_session_file(
    file_path: str | Path,
    plaintext_session: str,
    key_b64: str,
) -> Path:
    """Atomically write an encrypted Telegram session envelope to disk."""
    target = Path(file_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    envelope = encrypt_session_string(plaintext_session, key_b64)
    tmp_path = target.with_suffix(f"{target.suffix}.tmp")
    tmp_path.write_text(envelope, encoding="utf-8")
    try:
        os.chmod(tmp_path, 0o600)
    except OSError:
        # Windows ACLs differ from POSIX chmod; file remains encrypted via SecretBox.
        pass
    os.replace(tmp_path, target)
    return target


def load_encrypted_session_file(file_path: str | Path | None, key_b64: str | None) -> str:
    """Read and decrypt a Telegram session envelope file from disk."""
    if not file_path or not str(file_path).strip():
        raise TelegramSessionError("TELEGRAM_SESSION_FILE is not configured.")
    target = Path(file_path).expanduser()
    if not target.exists():
        raise TelegramSessionError(f"Encrypted Telegram session file not found: {target.name}")
    try:
        envelope_json = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise TelegramSessionError(f"Could not read encrypted session file: {target.name}") from exc
    return decrypt_session_string(envelope_json, key_b64 or "")
