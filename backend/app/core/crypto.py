import hashlib
import os
import secrets
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_NONCE_BYTES = 12
_hasher = PasswordHasher()
# Equalizes login latency when a handle does not exist.
_DUMMY_PASSWORD_HASH = _hasher.hash("dummy-timing-equalization-secret")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return _hasher.verify(stored_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    verify_password(password, _DUMMY_PASSWORD_HASH)


def password_needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> bytes:
    return hashlib.sha256(raw_token.encode("utf-8")).digest()


def llm_key_aad(user_id: UUID, provider: str) -> bytes:
    return f"{user_id}:{provider}".encode()


def encrypt_secret(plaintext: str, aad: bytes, master_key: bytes) -> tuple[bytes, bytes]:
    nonce = os.urandom(_NONCE_BYTES)
    ciphertext = AESGCM(master_key).encrypt(nonce, plaintext.encode("utf-8"), aad)
    return ciphertext, nonce


def decrypt_secret(ciphertext: bytes, nonce: bytes, aad: bytes, master_key: bytes) -> str:
    raw = AESGCM(master_key).decrypt(nonce, ciphertext, aad)
    return raw.decode("utf-8")


def mask_api_key(raw_key: str) -> str:
    stripped = raw_key.strip()
    if len(stripped) <= 8:
        return "••••"
    if stripped.startswith("sk-") and len(stripped) > 10:
        return f"sk-••••{stripped[-4:]}"
    return f"••••{stripped[-4:]}"


def _random_grouped_code(groups: int, group_len: int) -> str:
    parts = [
        "".join(secrets.choice(_CODE_ALPHABET) for _ in range(group_len)) for _ in range(groups)
    ]
    return "-".join(parts)


def normalize_code(raw: str) -> str:
    return raw.strip().upper().replace("-", "").replace(" ", "")


def generate_referral_code() -> tuple[str, str, bytes]:
    raw = _random_grouped_code(groups=4, group_len=5)
    normalized = normalize_code(raw)
    return raw, raw[:5], hash_token(normalized)


def hash_referral_code(raw: str) -> bytes:
    return hash_token(normalize_code(raw))


def generate_recovery_codes(count: int = 10) -> list[tuple[str, str, str]]:
    results: list[tuple[str, str, str]] = []
    for _ in range(count):
        raw = _random_grouped_code(groups=4, group_len=4)
        normalized = normalize_code(raw)
        prefix = normalized[:4]
        results.append((raw, prefix, _hasher.hash(normalized)))
    return results


def verify_recovery_code(raw: str, stored_hash: str) -> bool:
    try:
        return _hasher.verify(stored_hash, normalize_code(raw))
    except (VerifyMismatchError, InvalidHashError):
        return False
