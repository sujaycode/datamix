import asyncio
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


async def _register_user(
    client: AsyncClient,
    *,
    handle: str,
    display_name: str,
    referral_code: str,
    password: str | None = None,
) -> tuple[dict[str, Any], str]:
    pw = password or f"{handle}-strong-passphrase-2026"
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "handle": handle,
            "display_name": display_name,
            "password": pw,
            "referral_code": referral_code,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json(), pw


async def test_full_auth_recovery_csrf_and_tenant_isolation(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, settings, _storage = app_ctx

    async with sessionmaker() as db:
        _, admin_invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=1, grants_role="admin", note="bootstrap"
        )

    async with make_client(app) as admin_client, make_client(app) as bob_client:
        # Short password (< 12 chars) must be rejected before consuming referral.
        weak = await admin_client.post(
            "/api/v1/auth/register",
            json={
                "handle": "alice",
                "display_name": "Alice",
                "password": "short",
                "referral_code": admin_invite,
            },
        )
        assert weak.status_code == 422

        admin_reg, alice_pw = await _register_user(
            admin_client, handle="alice", display_name="Alice", referral_code=admin_invite
        )
        assert admin_reg["user"]["role"] == "admin"
        assert len(admin_reg["recovery_codes"]) == 10
        alice_csrf = admin_reg["csrf_token"]

        # Stored password must be an Argon2id hash, never plaintext.
        async with sessionmaker() as db:
            alice_row = await db.scalar(select(User).where(User.handle == "alice"))
            assert alice_row is not None
            assert alice_row.password_hash.startswith("$argon2id$")
            assert alice_pw not in alice_row.password_hash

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
            "/api/v1/auth/register",
            json={
                "handle": "charlie",
                "display_name": "Charlie",
                "password": "charlie-strong-password-2026",
                "referral_code": bob_invite,
            },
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

        # Wrong password fails; valid login works; password change revokes other sessions.
        async with make_client(app) as second_device:
            bad_login = await second_device.post(
                "/api/v1/auth/login",
                json={"handle": "alice", "password": "wrong-password-12345"},
            )
            assert bad_login.status_code == 401

            good_login = await second_device.post(
                "/api/v1/auth/login",
                json={"handle": "alice", "password": alice_pw},
            )
            assert good_login.status_code == 200
            second_csrf = good_login.json()["csrf_token"]

            new_pw = "alice-rotated-passphrase-2026"
            chg = await second_device.post(
                "/api/v1/auth/password",
                headers={"X-CSRF-Token": second_csrf},
                json={"current_password": alice_pw, "new_password": new_pw},
            )
            assert chg.status_code == 204
            # Original admin_client session must have been revoked by password change.
            assert (await admin_client.get("/api/v1/auth/me")).status_code == 401

        # Recovery code password reset revokes all prior sessions and consumes code once.
        recovery_code = admin_reg["recovery_codes"][0]
        recovered_pw = "alice-recovered-passphrase-2026"
        async with make_client(app) as rec_client:
            rec_resp = await rec_client.post(
                "/api/v1/auth/recovery/reset",
                json={
                    "handle": "alice",
                    "recovery_code": recovery_code,
                    "new_password": recovered_pw,
                },
            )
            assert rec_resp.status_code == 200
            assert rec_resp.json()["scope"] == "full"
            assert (await rec_client.get("/api/v1/signals")).status_code == 200

            # Same recovery code cannot be redeemed twice.
            reuse_rec = await rec_client.post(
                "/api/v1/auth/recovery/reset",
                json={
                    "handle": "alice",
                    "recovery_code": recovery_code,
                    "new_password": "another-strong-password-2026",
                },
            )
            assert reuse_rec.status_code == 401

            # New password works for normal login.
            login_after = await rec_client.post(
                "/api/v1/auth/login",
                json={"handle": "alice", "password": recovered_pw},
            )
            assert login_after.status_code == 200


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
            resp = await client.post(
                "/api/v1/auth/register",
                json={
                    "handle": f"racer_{idx}",
                    "display_name": f"Racer {idx}",
                    "password": f"racer-password-{idx}-2026",
                    "referral_code": raw_code,
                },
            )
            return resp.status_code

    statuses = await asyncio.gather(*(attempt(i) for i in range(8)))
    assert statuses.count(201) == max_uses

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
