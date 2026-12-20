from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any
from uuid import UUID

from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.storage import LocalDiskStorage
from app.ml.ocr import RapidOcrProvider
from app.services.auth import create_referral_code
from app.services.intel import process_attachment_ocr
from tests.conftest import make_client
from tests.test_api_integration import _register_user
from tests.test_uploads import make_jpeg_with_exif_gps


class _StubOcrProvider:
    def __init__(self, text: str) -> None:
        self._text = text

    def extract_text(self, image_bytes: bytes) -> str:
        assert len(image_bytes) > 0
        return self._text


async def test_entities_resurface_hybrid_search_timelines_and_isolation(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, _settings, _storage = app_ctx

    async with sessionmaker() as db:
        _, invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=2, grants_role="member"
        )

    async with make_client(app) as alice, make_client(app) as bob:
        alice_reg, _ = await _register_user(
            alice, handle="alice_m2", display_name="Alice", referral_code=invite
        )
        bob_reg, _ = await _register_user(
            bob, handle="bob_m2", display_name="Bob", referral_code=invite
        )
        alice_csrf = alice_reg["csrf_token"]
        bob_csrf = bob_reg["csrf_token"]

        # Alice creates a source, company, and theme.
        src_resp = await alice.post(
            "/api/v1/sources",
            headers={"X-CSRF-Token": alice_csrf},
            json={
                "name": "Alex Chen",
                "kind": "person",
                "default_vantage": "insider",
                "external_links": {"linkedin": "https://linkedin.com/in/alexchen"},
            },
        )
        assert src_resp.status_code == 201
        src_id = src_resp.json()["id"]

        comp_resp = await alice.post(
            "/api/v1/companies",
            headers={"X-CSRF-Token": alice_csrf},
            json={"name": "Acme AI", "stage": "series_b"},
        )
        assert comp_resp.status_code == 201
        comp_id = comp_resp.json()["id"]

        theme_resp = await alice.post(
            "/api/v1/themes",
            headers={"X-CSRF-Token": alice_csrf},
            json={"name": "Inference Economics", "description": "GPU cost curves"},
        )
        assert theme_resp.status_code == 201
        theme_id = theme_resp.json()["id"]

        # Bob can create identically named entities in his own tenant, but cannot reference Alice's.
        bob_same_name = await bob.post(
            "/api/v1/companies",
            headers={"X-CSRF-Token": bob_csrf},
            json={"name": "Acme AI"},
        )
        assert bob_same_name.status_code == 201

        bob_hijack = await bob.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": bob_csrf},
            json={"body": "Try linking Alice company", "company_ids": [comp_id]},
        )
        assert bob_hijack.status_code == 404
        assert (await bob.get(f"/api/v1/timelines/companies/{comp_id}")).status_code == 404
        assert (await bob.get(f"/api/v1/timelines/themes/{theme_id}")).status_code == 404
        assert (await bob.get(f"/api/v1/timelines/sources/{src_id}")).status_code == 404

        # Bob logs an identical-text signal to verify cross-tenant isolation in search & resurface.
        await bob.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": bob_csrf},
            json={
                "body": "Acme AI enterprise churn dropped after GPU pricing shift",
                "company_names": ["Acme AI"],
            },
        )

        # Alice logs historical signals across time.
        t1 = (datetime.now(UTC) - timedelta(days=180)).isoformat()
        t2 = (datetime.now(UTC) - timedelta(days=60)).isoformat()
        t3 = datetime.now(UTC).isoformat()

        s1 = await alice.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": alice_csrf},
            json={
                "body": "Acme AI enterprise churn spiked in Q1 due to GPU inference latency",
                "source_id": src_id,
                "claim_type": "fact",
                "reference_period": "Q1 2026",
                "company_ids": [comp_id],
                "theme_ids": [theme_id],
                "occurred_at": t1,
            },
        )
        assert s1.status_code == 201
        s1_data = s1.json()
        assert s1_data["vantage"] == "insider"
        assert s1_data["related_signals"] == []

        s2 = await alice.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": alice_csrf},
            json={
                "body": "Biotech wet-lab lease rates in Boston softened 12%",
                "source_label": "@RealEstateBroker",
                "company_names": ["BioSpace"],
                "occurred_at": t2,
            },
        )
        assert s2.status_code == 201
        assert s2.json()["source"]["name"] == "RealEstateBroker"

        # Signal 3 should immediately resurface Signal 1 on ingest (and NEVER Bob's signal).
        s3 = await alice.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": alice_csrf},
            json={
                "body": "Acme AI enterprise churn dropped sharply after inference pricing shift",
                "source_id": src_id,
                "vantage": "customer",
                "claim_type": "fact",
                "reference_period": "Q4 2026",
                "company_names": ["Acme AI"],
                "theme_names": ["Inference Economics"],
                "occurred_at": t3,
            },
        )
        assert s3.status_code == 201
        s3_data = s3.json()
        resurfaced_ids = [r["id"] for r in s3_data["related_signals"]]
        assert s1_data["id"] in resurfaced_ids
        assert s3_data["id"] not in resurfaced_ids
        top_related = s3_data["related_signals"][0]
        assert top_related["id"] == s1_data["id"]
        assert "Acme AI" in top_related["shared_companies"]
        assert "Inference Economics" in top_related["shared_themes"]

        # Hybrid search ranks Alice's signals cleanly with filters and tenant isolation.
        search_resp = await alice.get(
            "/api/v1/search",
            params={"q": "enterprise churn inference", "company_id": comp_id},
        )
        assert search_resp.status_code == 200
        hits = search_resp.json()["results"]
        hit_ids = [h["signal"]["id"] for h in hits]
        assert s1_data["id"] in hit_ids
        assert s3_data["id"] in hit_ids
        assert s2.json()["id"] not in hit_ids
        assert len(hit_ids) == 2

        # Company, theme, and source timelines return chronological order (newest first).
        comp_tl = (await alice.get(f"/api/v1/timelines/companies/{comp_id}")).json()
        assert [s["id"] for s in comp_tl["signals"]] == [s3_data["id"], s1_data["id"]]
        theme_tl = (await alice.get(f"/api/v1/timelines/themes/{theme_id}")).json()
        assert [s["id"] for s in theme_tl["signals"]] == [s3_data["id"], s1_data["id"]]
        src_tl = (await alice.get(f"/api/v1/timelines/sources/{src_id}")).json()
        assert [s["id"] for s in src_tl["signals"]] == [s3_data["id"], s1_data["id"]]


async def test_attachment_ocr_pipeline_indexes_screenshot_text_and_cleans_on_delete(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, _settings, storage = app_ctx

    async with sessionmaker() as db:
        _, invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=1, grants_role="member"
        )

    async with make_client(app) as client:
        reg, _ = await _register_user(
            client, handle="ocr_user", display_name="OCR", referral_code=invite
        )
        csrf = reg["csrf_token"]

        sig = (
            await client.post(
                "/api/v1/signals",
                headers={"X-CSRF-Token": csrf},
                json={"body": "Deck screenshot from investor update"},
            )
        ).json()

        att = (
            await client.post(
                f"/api/v1/signals/{sig['id']}/attachments",
                headers={"X-CSRF-Token": csrf},
                files={"file": ("deck.jpg", make_jpeg_with_exif_gps(), "image/jpeg")},
            )
        ).json()
        att_id = UUID(att["id"])
        assert att_id in app.state.test_enqueuer.ocr_attachment_ids

        # Execute the background OCR processor against real Postgres + storage.
        async with sessionmaker() as db:
            status_val = await process_attachment_ocr(
                db,
                storage=storage,
                ocr_provider=_StubOcrProvider("Quarterly ARR hit 42M with 138% net retention"),
                embed_provider=app.state.test_embedder,
                attachment_id=att_id,
            )
            assert status_val == "done"

        # Searching for text that ONLY appeared inside the screenshot must now match the signal.
        found = (await client.get("/api/v1/search", params={"q": "42M net retention"})).json()
        assert [h["signal"]["id"] for h in found["results"]] == [sig["id"]]
        assert found["results"][0]["signal"]["attachments"][0]["ocr_status"] == "done"
        assert "42M" in found["results"][0]["signal"]["attachments"][0]["ocr_text"]

        # Deleting the attachment must remove OCR text from search index and re-embed.
        del_resp = await client.delete(
            f"/api/v1/attachments/{att_id}", headers={"X-CSRF-Token": csrf}
        )
        assert del_resp.status_code == 204
        after_delete = (await client.get("/api/v1/search", params={"q": "42M"})).json()
        assert after_delete["results"] == []


def test_real_rapidocr_extracts_text_from_rendered_screenshot() -> None:
    img = Image.new("RGB", (480, 120), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((24, 40), "DATAMIX REVENUE 2026", fill=(0, 0, 0), font_size=32)
    buf = BytesIO()
    img.save(buf, format="PNG")

    extracted = RapidOcrProvider().extract_text(buf.getvalue()).upper()
    assert "DATAMIX" in extracted
    assert "2026" in extracted
