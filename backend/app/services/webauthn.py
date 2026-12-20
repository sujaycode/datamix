import json
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.core.config import Settings


@dataclass(frozen=True)
class VerifiedRegistrationResult:
    credential_id: bytes
    public_key: bytes
    sign_count: int
    backup_eligible: bool
    backup_state: bool
    transports: list[str]


@dataclass(frozen=True)
class VerifiedAuthenticationResult:
    new_sign_count: int
    backup_state: bool


class WebAuthnVerifier(Protocol):
    def create_registration_options(
        self,
        *,
        user_id: UUID,
        handle: str,
        display_name: str,
        challenge: bytes,
        exclude_credential_ids: list[bytes],
    ) -> dict[str, Any]: ...

    def verify_registration(
        self,
        *,
        credential: dict[str, Any],
        expected_challenge: bytes,
    ) -> VerifiedRegistrationResult: ...

    def create_authentication_options(
        self,
        *,
        challenge: bytes,
        allow_credential_ids: list[bytes],
    ) -> dict[str, Any]: ...

    def verify_authentication(
        self,
        *,
        credential: dict[str, Any],
        expected_challenge: bytes,
        public_key: bytes,
        current_sign_count: int,
    ) -> VerifiedAuthenticationResult: ...


class PyWebAuthnVerifier:
    def __init__(self, settings: Settings) -> None:
        self._rp_id = settings.webauthn_rp_id
        self._rp_name = settings.webauthn_rp_name
        self._origin = settings.webauthn_origin

    def create_registration_options(
        self,
        *,
        user_id: UUID,
        handle: str,
        display_name: str,
        challenge: bytes,
        exclude_credential_ids: list[bytes],
    ) -> dict[str, Any]:
        opts = generate_registration_options(
            rp_id=self._rp_id,
            rp_name=self._rp_name,
            user_id=user_id.bytes,
            user_name=handle,
            user_display_name=display_name,
            challenge=challenge,
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=cid) for cid in exclude_credential_ids
            ],
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
        )
        result: dict[str, Any] = json.loads(options_to_json(opts))
        return result

    def verify_registration(
        self,
        *,
        credential: dict[str, Any],
        expected_challenge: bytes,
    ) -> VerifiedRegistrationResult:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=expected_challenge,
            expected_origin=self._origin,
            expected_rp_id=self._rp_id,
            require_user_verification=False,
        )
        raw_transports = credential.get("response", {}).get("transports", [])
        transports = [str(t) for t in raw_transports] if isinstance(raw_transports, list) else []
        return VerifiedRegistrationResult(
            credential_id=verified.credential_id,
            public_key=verified.credential_public_key,
            sign_count=verified.sign_count,
            backup_eligible=verified.credential_device_type == CredentialDeviceType.MULTI_DEVICE,
            backup_state=verified.credential_backed_up,
            transports=transports,
        )

    def create_authentication_options(
        self,
        *,
        challenge: bytes,
        allow_credential_ids: list[bytes],
    ) -> dict[str, Any]:
        allow = [PublicKeyCredentialDescriptor(id=cid) for cid in allow_credential_ids] or None
        opts = generate_authentication_options(
            rp_id=self._rp_id,
            challenge=challenge,
            allow_credentials=allow,
            user_verification=UserVerificationRequirement.PREFERRED,
        )
        result: dict[str, Any] = json.loads(options_to_json(opts))
        return result

    def verify_authentication(
        self,
        *,
        credential: dict[str, Any],
        expected_challenge: bytes,
        public_key: bytes,
        current_sign_count: int,
    ) -> VerifiedAuthenticationResult:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=expected_challenge,
            expected_rp_id=self._rp_id,
            expected_origin=self._origin,
            credential_public_key=public_key,
            credential_current_sign_count=current_sign_count,
            require_user_verification=False,
        )
        # W3C WebAuthn signCount monotonicity: non-zero counters must strictly increase.
        if (current_sign_count > 0 or verified.new_sign_count > 0) and (
            verified.new_sign_count <= current_sign_count
        ):
            raise ValueError("Authenticator sign count did not advance")
        return VerifiedAuthenticationResult(
            new_sign_count=verified.new_sign_count,
            backup_state=verified.credential_backed_up,
        )
