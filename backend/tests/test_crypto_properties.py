import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from cryptography.exceptions import InvalidTag
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.crypto import (
    decrypt_secret,
    encrypt_secret,
    generate_recovery_codes,
    generate_referral_code,
    hash_password,
    hash_referral_code,
    llm_key_aad,
    mask_api_key,
    verify_password,
    verify_recovery_code,
)
from app.core.storage import LocalDiskStorage


@given(
    plaintext=st.text(min_size=1, max_size=256),
    user_id=st.uuids(),
    provider=st.sampled_from(["deepseek", "openai", "anthropic"]),
)
@settings(max_examples=100)
def test_aes_gcm_roundtrip_and_aad_binding(
    plaintext: str, user_id: UUID, provider: str
) -> None:
    master_key = os.urandom(32)
    aad = llm_key_aad(user_id, provider)

    ct1, nonce1 = encrypt_secret(plaintext, aad, master_key)
    ct2, nonce2 = encrypt_secret(plaintext, aad, master_key)

    assert nonce1 != nonce2
    assert ct1 != ct2
    assert decrypt_secret(ct1, nonce1, aad, master_key) == plaintext

    other_aad = llm_key_aad(uuid4(), provider)
    with pytest.raises(InvalidTag):
        decrypt_secret(ct1, nonce1, other_aad, master_key)

    tampered_ct = bytes([ct1[0] ^ 0x01]) + ct1[1:]
    with pytest.raises(InvalidTag):
        decrypt_secret(tampered_ct, nonce1, aad, master_key)

    tampered_nonce = bytes([nonce1[0] ^ 0x01]) + nonce1[1:]
    with pytest.raises(InvalidTag):
        decrypt_secret(ct1, tampered_nonce, aad, master_key)


@given(
    raw_key=st.text(
        alphabet=st.characters(min_codepoint=33, max_codepoint=126), min_size=10, max_size=128
    )
)
@settings(max_examples=100)
def test_mask_api_key_never_reveals_full_secret(raw_key: str) -> None:
    masked = mask_api_key(raw_key)
    assert masked != raw_key
    assert "••••" in masked
    assert raw_key not in masked


def test_referral_and_recovery_codes_normalization() -> None:
    raw, prefix, digest = generate_referral_code()
    assert raw.startswith(prefix)
    assert hash_referral_code(raw.lower().replace("-", " ")) == digest

    codes = generate_recovery_codes(10)
    assert len({c[0] for c in codes}) == 10
    raw_code, code_prefix, code_hash = codes[0]
    assert raw_code.startswith(code_prefix)
    assert verify_recovery_code(raw_code, code_hash)
    assert verify_recovery_code(raw_code.lower().replace("-", ""), code_hash)
    assert not verify_recovery_code("AAAA-BBBB-CCCC-DDDD", code_hash)


@given(password=st.text(min_size=12, max_size=64))
@settings(max_examples=12, deadline=None)
def test_argon2id_password_salting_and_verification(password: str) -> None:
    h1 = hash_password(password)
    h2 = hash_password(password)
    assert h1 != h2
    assert h1.startswith("$argon2id$")
    assert verify_password(password, h1)
    assert verify_password(password, h2)
    assert not verify_password(password + "x", h1)


def test_local_storage_blocks_path_traversal(tmp_path: Path) -> None:
    storage = LocalDiskStorage(tmp_path)
    storage.write_bytes("user1/sample.png", b"ok")
    assert storage.read_bytes("user1/sample.png") == b"ok"
    storage.delete("user1/sample.png")
    storage.delete("user1/sample.png")

    for bad_key in ["../escape.png", "/etc/passwd", "a/../../escape.png", ""]:
        with pytest.raises(ValueError):
            storage.write_bytes(bad_key, b"nope")
        with pytest.raises(ValueError):
            storage.read_bytes(bad_key)
