import base64
import hashlib
import json
import os
import struct
from uuid import uuid4

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidRegistrationResponse,
)

from app.core.config import Settings
from app.services.webauthn import PyWebAuthnVerifier


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _software_authenticator_register(
    *, rp_id: str, origin: str, challenge: bytes
) -> tuple[dict[str, object], ec.EllipticCurvePrivateKey, bytes]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    pub_numbers = private_key.public_key().public_numbers()
    cose_key = {
        1: 2,  # EC2
        3: -7,  # ES256
        -1: 1,  # P-256
        -2: pub_numbers.x.to_bytes(32, "big"),
        -3: pub_numbers.y.to_bytes(32, "big"),
    }
    cose_bytes = cbor2.dumps(cose_key)
    cred_id = os.urandom(32)
    rp_id_hash = hashlib.sha256(rp_id.encode("utf-8")).digest()
    flags = 0x41  # UP | AT
    sign_count = 1
    aaguid = b"\x00" * 16
    auth_data = (
        rp_id_hash
        + bytes([flags])
        + struct.pack(">I", sign_count)
        + aaguid
        + struct.pack(">H", len(cred_id))
        + cred_id
        + cose_bytes
    )
    attestation_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
    client_data = json.dumps(
        {
            "type": "webauthn.create",
            "challenge": _b64u(challenge),
            "origin": origin,
            "crossOrigin": False,
        }
    ).encode("utf-8")
    credential = {
        "id": _b64u(cred_id),
        "rawId": _b64u(cred_id),
        "type": "public-key",
        "response": {
            "attestationObject": _b64u(attestation_obj),
            "clientDataJSON": _b64u(client_data),
            "transports": ["internal"],
        },
    }
    return credential, private_key, cred_id


def _software_authenticator_assert(
    *,
    rp_id: str,
    origin: str,
    challenge: bytes,
    private_key: ec.EllipticCurvePrivateKey,
    cred_id: bytes,
    sign_count: int,
) -> dict[str, object]:
    rp_id_hash = hashlib.sha256(rp_id.encode("utf-8")).digest()
    auth_data = rp_id_hash + bytes([0x01]) + struct.pack(">I", sign_count)
    client_data = json.dumps(
        {
            "type": "webauthn.get",
            "challenge": _b64u(challenge),
            "origin": origin,
            "crossOrigin": False,
        }
    ).encode("utf-8")
    client_data_hash = hashlib.sha256(client_data).digest()
    signature = private_key.sign(auth_data + client_data_hash, ec.ECDSA(hashes.SHA256()))
    return {
        "id": _b64u(cred_id),
        "rawId": _b64u(cred_id),
        "type": "public-key",
        "response": {
            "authenticatorData": _b64u(auth_data),
            "clientDataJSON": _b64u(client_data),
            "signature": _b64u(signature),
        },
    }


def test_real_pywebauthn_registration_authentication_and_clone_detection() -> None:
    settings = Settings(
        app_master_key=base64.urlsafe_b64encode(os.urandom(32)).decode("ascii"),
        webauthn_rp_id="localhost",
        webauthn_origin="http://localhost:8080",
    )
    verifier = PyWebAuthnVerifier(settings)

    reg_challenge = os.urandom(32)
    opts = verifier.create_registration_options(
        user_id=uuid4(),
        handle="alice",
        display_name="Alice",
        challenge=reg_challenge,
        exclude_credential_ids=[],
    )
    assert opts["rp"]["id"] == "localhost"

    reg_cred, priv_key, cred_id = _software_authenticator_register(
        rp_id="localhost", origin="http://localhost:8080", challenge=reg_challenge
    )
    verified_reg = verifier.verify_registration(
        credential=reg_cred, expected_challenge=reg_challenge
    )
    assert verified_reg.credential_id == cred_id
    assert verified_reg.sign_count == 1
    assert verified_reg.transports == ["internal"]

    # Origin mismatch must fail registration verification.
    wrong_origin_cred, _, _ = _software_authenticator_register(
        rp_id="localhost", origin="https://evil.example", challenge=reg_challenge
    )
    with pytest.raises(InvalidRegistrationResponse):
        verifier.verify_registration(
            credential=wrong_origin_cred, expected_challenge=reg_challenge
        )

    # Valid assertion with advancing sign_count succeeds.
    login_challenge = os.urandom(32)
    assertion = _software_authenticator_assert(
        rp_id="localhost",
        origin="http://localhost:8080",
        challenge=login_challenge,
        private_key=priv_key,
        cred_id=cred_id,
        sign_count=2,
    )
    verified_auth = verifier.verify_authentication(
        credential=assertion,
        expected_challenge=login_challenge,
        public_key=verified_reg.public_key,
        current_sign_count=verified_reg.sign_count,
    )
    assert verified_auth.new_sign_count == 2

    # Sign-count rollback (cloned authenticator) must be rejected.
    replay_challenge = os.urandom(32)
    rollback_assertion = _software_authenticator_assert(
        rp_id="localhost",
        origin="http://localhost:8080",
        challenge=replay_challenge,
        private_key=priv_key,
        cred_id=cred_id,
        sign_count=2,
    )
    with pytest.raises((InvalidAuthenticationResponse, ValueError)):
        verifier.verify_authentication(
            credential=rollback_assertion,
            expected_challenge=replay_challenge,
            public_key=verified_reg.public_key,
            current_sign_count=2,
        )
