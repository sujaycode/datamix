import asyncio
import base64
import os
from io import BytesIO
from typing import Any
from uuid import UUID

import pytest
from cryptography.exceptions import InvalidTag
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.crypto import decrypt_secret, llm_key_aad
from app.core.storage import LocalDiskStorage
from app.models.tables import ReferralCode, User, UserLLMKey
from app.services.auth import create_referral_code
from tests.conftest import make_client
from tests.test_uploads import make_jpeg_with_exif_gps


def _new_cred_id() -> str:
    return base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode("ascii")


async def _register_user(
    client: AsyncClient, *, handle: str, display_name: str, referral_code: str
) -> tuple[dict[str, Any], str]:
    opt_resp = await client.post(
        "/api/v1/auth/register/options",
        json={"handle": handle, "display_name": display_name, "referral_code": referral_code},
    )
    assert opt_resp.status_code == 200, opt_resp.text
    opt_data = opt_resp.json()

    cred_id = _new_cred_id()
    verify_resp = await client.post(
        "/api/v1/auth/register/verify",
        json={
            "challenge_id": opt_data["challenge_id"],
            "credential": {
                "id": cred_id,
                "rawId": cred_id,
                "challenge": opt_data["options"]["challenge"],
                "sign_count": 1,
            },
            "nickname": f"{handle}-laptop",
        },
    )
    assert verify_resp.status_code == 200, verify_resp.text
    return verify_resp.json(), cred_id


async def test_full_auth_recovery_csrf_and_tenant_isolation(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, settings, _storage = app_ctx

    async with sessionmaker() as db:
        _, admin_invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=1, grants_role="admin", note="bootstrap"
        )

    async with make_client(app) as admin_client, make_client(app) as bob_client:
        admin_reg, admin_cred = await _register_user(
            admin_client, handle="alice", display_name="Alice", referral_code=admin_invite
        )
        assert admin_reg["user"]["role"] == "admin"
        assert len(admin_reg["recovery_codes"]) == 10
        alice_csrf = admin_reg["csrf_token"]

        # Mutating endpoint without CSRF header must fail with 403.
        no_csrf = await admin_client.post(
            "/api/v1/signals", json={"body": "missing csrf", "local_only": True}
        )
        assert no_csrf.status_code == 403

        # Admin creates a single-use member invite for Bob.
        ref_resp = await admin_client.post(
            "/api/v1/admin/referrals",
            headers={"X-CSRF-Token": alice_csrf},
            json={"max_uses": 1, "ttl_hours": 24, "grants_role": "member", "note": "Bob"},
        )
        assert ref_resp.status_code == 201
        bob_invite = ref_resp.json()["raw_code"]

        bob_reg, _ = await _register_user(
            bob_client, handle="bob", display_name="Bob", referral_code=bob_invite
        )
        assert bob_reg["user"]["role"] == "member"
        bob_csrf = bob_reg["csrf_token"]

        # Exhausted referral code must be rejected.
        reuse_resp = await bob_client.post(
            "/api/v1/auth/register/options",
            json={"handle": "charlie", "display_name": "Charlie", "referral_code": bob_invite},
        )
        assert reuse_resp.status_code == 400

        # Non-admin cannot access admin referral endpoints.
        assert (await bob_client.get("/api/v1/admin/referrals")).status_code == 403

        # Alice creates a signal + uploads a JPEG containing EXIF GPS.
        sig_resp = await admin_client.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": alice_csrf},
            json={"body": "Acme Q4 NRR hit 132%", "source_label": "@founder", "local_only": True},
        )
        assert sig_resp.status_code == 201
        sig_id = sig_resp.json()["id"]

        jpeg_bytes = make_jpeg_with_exif_gps()
        att_resp = await admin_client.post(
            f"/api/v1/signals/{sig_id}/attachments",
            headers={"X-CSRF-Token": alice_csrf},
            files={"file": ("gps.jpg", jpeg_bytes, "image/jpeg")},
        )
        assert att_resp.status_code == 201
        att_id = att_resp.json()["id"]

        dl_resp = await admin_client.get(f"/api/v1/attachments/{att_id}")
        assert dl_resp.status_code == 200
        assert dl_resp.headers["x-content-type-options"] == "nosniff"
        with Image.open(BytesIO(dl_resp.content)) as downloaded:
            assert len(downloaded.getexif()) == 0

        # Alice saves encrypted DeepSeek key; raw DB row must hold ciphertext only.
        raw_deepseek = "sk-deepseek-supersecret-99887766"
        llm_put = await admin_client.put(
            "/api/v1/settings/llm",
            headers={"X-CSRF-Token": alice_csrf},
            json={"api_key": raw_deepseek, "llm_enabled": True},
        )
        assert llm_put.status_code == 200
        assert llm_put.json()["key_hint"] == "sk-••••7766"
        assert raw_deepseek not in llm_put.text

        async with sessionmaker() as db:
            row = await db.scalar(
                select(UserLLMKey).where(UserLLMKey.user_id == UUID(admin_reg["user"]["id"]))
            )
            assert row is not None
            assert raw_deepseek.encode("utf-8") not in row.ciphertext
            assert (
                decrypt_secret(
                    row.ciphertext,
                    row.nonce,
                    llm_key_aad(row.user_id, "deepseek"),
                    settings.master_key_bytes,
                )
                == raw_deepseek
            )
            with pytest.raises(InvalidTag):
                decrypt_secret(
                    row.ciphertext,
                    row.nonce,
                    llm_key_aad(UUID(bob_reg["user"]["id"]), "deepseek"),
                    settings.master_key_bytes,
                )

        # Strict tenant isolation: Bob cannot read or mutate any of Alice's resources.
        assert (await bob_client.get(f"/api/v1/signals/{sig_id}")).status_code == 404
        assert (
            await bob_client.delete(
                f"/api/v1/signals/{sig_id}", headers={"X-CSRF-Token": bob_csrf}
            )
        ).status_code == 404
        assert (await bob_client.get(f"/api/v1/attachments/{att_id}")).status_code == 404
        assert (
            await bob_client.delete(
                f"/api/v1/attachments/{att_id}", headers={"X-CSRF-Token": bob_csrf}
            )
        ).status_code == 404
        assert (
            await bob_client.post(
                f"/api/v1/signals/{sig_id}/attachments",
                headers={"X-CSRF-Token": bob_csrf},
                files={"file": ("x.jpg", jpeg_bytes, "image/jpeg")},
            )
        ).status_code == 404
        assert (await bob_client.get("/api/v1/settings/llm")).json()["configured"] is False

        # Login + challenge replay protection + sign_count rollback protection.
        login_opt = (
            await admin_client.post("/api/v1/auth/login/options", json={"handle": "alice"})
        ).json()
        login_ok = await admin_client.post(
            "/api/v1/auth/login/verify",
            json={
                "challenge_id": login_opt["challenge_id"],
                "credential": {
                    "id": admin_cred,
                    "rawId": admin_cred,
                    "challenge": login_opt["options"]["challenge"],
                    "sign_count": 2,
                },
            },
        )
        assert login_ok.status_code == 200
        # Replay of the exact same challenge must fail.
        replay = await admin_client.post(
            "/api/v1/auth/login/verify",
            json={
                "challenge_id": login_opt["challenge_id"],
                "credential": {
                    "id": admin_cred,
                    "rawId": admin_cred,
                    "challenge": login_opt["options"]["challenge"],
                    "sign_count": 3,
                },
            },
        )
        assert replay.status_code == 400

        # Sign-count rollback (2 -> 2) must be rejected.
        rollback_opt = (
            await admin_client.post("/api/v1/auth/login/options", json={"handle": "alice"})
        ).json()
        rollback_resp = await admin_client.post(
            "/api/v1/auth/login/verify",
            json={
                "challenge_id": rollback_opt["challenge_id"],
                "credential": {
                    "id": admin_cred,
                    "rawId": admin_cred,
                    "challenge": rollback_opt["options"]["challenge"],
                    "sign_count": 2,
                },
            },
        )
        assert rollback_resp.status_code == 401

        # Recovery code flow: restricted scope until a replacement passkey is enrolled.
        recovery_code = admin_reg["recovery_codes"][0]
        async with make_client(app) as rec_client:
            rec_resp = await rec_client.post(
                "/api/v1/auth/recovery/redeem",
                json={"handle": "alice", "recovery_code": recovery_code},
            )
            assert rec_resp.status_code == 200
            assert rec_resp.json()["scope"] == "recovery_rebind"
            rec_csrf = rec_resp.json()["csrf_token"]

            # Normal endpoints must reject recovery_rebind scope with 403.
            assert (await rec_client.get("/api/v1/signals")).status_code == 403
            assert (await rec_client.get("/api/v1/settings/llm")).status_code == 403
            assert (await rec_client.get("/api/v1/admin/referrals")).status_code == 403

            # Same recovery code cannot be redeemed twice.
            reuse_rec = await rec_client.post(
                "/api/v1/auth/recovery/redeem",
                json={"handle": "alice", "recovery_code": recovery_code},
            )
            assert reuse_rec.status_code == 401

            # Enrolling a replacement passkey promotes the session to full scope.
            pk_opt = (
                await rec_client.post(
                    "/api/v1/auth/passkeys/options", headers={"X-CSRF-Token": rec_csrf}
                )
            ).json()
            new_cred = _new_cred_id()
            upgraded = await rec_client.post(
                "/api/v1/auth/passkeys/verify",
                headers={"X-CSRF-Token": rec_csrf},
                json={
                    "challenge_id": pk_opt["challenge_id"],
                    "credential": {
                        "id": new_cred,
                        "rawId": new_cred,
                        "challenge": pk_opt["options"]["challenge"],
                        "sign_count": 1,
                    },
                    "nickname": "Replacement Phone",
                },
            )
            assert upgraded.status_code == 200
            assert upgraded.json()["scope"] == "full"
            assert (await rec_client.get("/api/v1/signals")).status_code == 200


async def test_referral_code_concurrent_redemption_invariant(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, _settings, _storage = app_ctx

    max_uses = 2
    async with sessionmaker() as db:
        ref_row, raw_code = await create_referral_code(
            db, created_by_user_id=None, max_uses=max_uses, grants_role="member"
        )
        ref_id = ref_row.id

    async def attempt(idx: int) -> int:
        async with make_client(app) as client:
            opt = await client.post(
                "/api/v1/auth/register/options",
                json={
                    "handle": f"racer_{idx}",
                    "display_name": f"Racer {idx}",
                    "referral_code": raw_code,
                },
            )
            if opt.status_code != 200:
                return opt.status_code
            data = opt.json()
            cred_id = _new_cred_id()
            verify = await client.post(
                "/api/v1/auth/register/verify",
                json={
                    "challenge_id": data["challenge_id"],
                    "credential": {
                        "id": cred_id,
                        "rawId": cred_id,
                        "challenge": data["options"]["challenge"],
                        "sign_count": 1,
                    },
                    "nickname": "dev",
                },
            )
            return verify.status_code

    statuses = await asyncio.gather(*(attempt(i) for i in range(8)))
    assert statuses.count(200) == max_uses

    async with sessionmaker() as db:
        ref = await db.scalar(select(ReferralCode).where(ReferralCode.id == ref_id))
        assert ref is not None
        assert ref.uses_count == max_uses


async def test_upload_quota_concurrency_and_signal_delete_reclaim(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, settings, _storage = app_ctx

    async with sessionmaker() as db:
        _, invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=1, grants_role="member"
        )

    async with make_client(app) as client:
        reg, _ = await _register_user(
            client, handle="quota_user", display_name="Quota", referral_code=invite
        )
        csrf = reg["csrf_token"]
        user_id = UUID(reg["user"]["id"])

        sig_resp = await client.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": csrf},
            json={"body": "Quota test", "local_only": False},
        )
        sig_id = sig_resp.json()["id"]

        sample_jpeg = make_jpeg_with_exif_gps()
        first = await client.post(
            f"/api/v1/signals/{sig_id}/attachments",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("one.jpg", sample_jpeg, "image/jpeg")},
        )
        assert first.status_code == 201
        one_size = first.json()["size_bytes"]

        # Tighten user quota so at most 2 more uploads can fit (3 total).
        tight_quota = int(one_size * 3.2)
        async with sessionmaker() as db:
            await db.execute(
                update(User)
                .where(User.id == user_id)
                .values(storage_quota_bytes=tight_quota)
            )
            await db.commit()

        async def upload_one(i: int) -> int:
            resp = await client.post(
                f"/api/v1/signals/{sig_id}/attachments",
                headers={"X-CSRF-Token": csrf},
                files={"file": (f"img_{i}.jpg", sample_jpeg, "image/jpeg")},
            )
            return resp.status_code

        results = await asyncio.gather(*(upload_one(i) for i in range(6)))
        assert results.count(201) == 2
        assert results.count(413) == 4

        async with sessionmaker() as db:
            user = await db.scalar(select(User).where(User.id == user_id))
            assert user is not None
            assert user.storage_used_bytes == one_size * 3
            assert user.storage_used_bytes <= tight_quota

        # Deleting the signal must reclaim all storage bytes and delete disk files.
        del_resp = await client.delete(
            f"/api/v1/signals/{sig_id}", headers={"X-CSRF-Token": csrf}
        )
        assert del_resp.status_code == 204

        async with sessionmaker() as db:
            user = await db.scalar(select(User).where(User.id == user_id))
            assert user is not None
            assert user.storage_used_bytes == 0

        user_upload_dir = settings.uploads_dir / str(user_id)
        remaining_files = list(user_upload_dir.glob("*")) if user_upload_dir.exists() else []
        assert remaining_files == []
