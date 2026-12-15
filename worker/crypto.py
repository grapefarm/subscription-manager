from __future__ import annotations

import base64
import os
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_SIZE = 12
TAG_SIZE = 16


def _decode_key(key_b64: str) -> bytes:
    raw = base64.b64decode(key_b64.strip(), validate=True)
    if len(raw) != 32:
        raise ValueError("GMAIL_TOKEN_ENCRYPTION_KEY must decode to exactly 32 bytes.")
    return raw


def encrypt_refresh_token(plaintext: str, user_id: UUID, key_b64: str) -> str:
    """Encrypt refresh token using AES-256-GCM with user_id as AAD.

    Format: base64(12-byte nonce + ciphertext + 16-byte tag), matching C# AesGcm.
    """
    if not plaintext:
        raise ValueError("Refresh token plaintext cannot be empty.")
    key = _decode_key(key_b64)
    nonce = os.urandom(NONCE_SIZE)
    aad = str(user_id).encode("utf-8")
    ct_and_tag = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), aad)
    return base64.b64encode(nonce + ct_and_tag).decode("ascii")


def decrypt_refresh_token(encrypted_b64: str, user_id: UUID, key_b64: str) -> str:
    """Decrypt AES-256-GCM payload encrypted by C# or Python using user_id as AAD."""
    key = _decode_key(key_b64)
    combined = base64.b64decode(encrypted_b64.strip(), validate=True)
    if len(combined) < NONCE_SIZE + TAG_SIZE + 1:
        raise ValueError("Encrypted refresh token payload is too short.")
    nonce = combined[:NONCE_SIZE]
    ct_and_tag = combined[NONCE_SIZE:]
    aad = str(user_id).encode("utf-8")
    plain = AESGCM(key).decrypt(nonce, ct_and_tag, aad)
    return plain.decode("utf-8")
