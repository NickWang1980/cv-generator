import os
import base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from packages.common.config import get_settings


def _load_kek() -> bytes:
    raw = get_settings().master_kek_base64
    if not raw:
        raise RuntimeError("MASTER_KEK_BASE64 not set")
    kek = base64.b64decode(raw)
    if len(kek) != 32:
        raise RuntimeError("MASTER_KEK_BASE64 must decode to 32 bytes")
    return kek


def generate_dek() -> bytes:
    """Per-tenant data encryption key."""
    return AESGCM.generate_key(bit_length=256)


def seal(plaintext: bytes, key: bytes, aad: bytes | None = None) -> bytes:
    """Returns nonce(12) || ciphertext || tag(16)."""
    aes = AESGCM(key)
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, plaintext, aad)
    return nonce + ct


def open_(blob: bytes, key: bytes, aad: bytes | None = None) -> bytes:
    aes = AESGCM(key)
    nonce, ct = blob[:12], blob[12:]
    return aes.decrypt(nonce, ct, aad)


def seal_with_kek(plaintext: bytes) -> bytes:
    return seal(plaintext, _load_kek())


def open_with_kek(blob: bytes) -> bytes:
    return open_(blob, _load_kek())
