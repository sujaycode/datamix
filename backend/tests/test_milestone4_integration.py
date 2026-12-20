from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_deepseek_client
from app.core.config import Settings
from app.core.storage import LocalDiskStorage
from app.services.auth import create_referral_code
from tests.conftest import make_client
from tests.test_api_integration import _register_user


class _RecordingDeepSeekClient:
    def __init__(self, next_response: dict[str, Any]) -> None:
        self.next_response = next_response
        self.calls: list[dict[str, Any]] = []

    async def complete_json(
        self,
        *,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "api_key": api_key,
                "model": model,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "max_tokens": max_tokens,
            }
        )
        return self.next_response


async def test_deepseek_opt_in_local_only_firewall_citations_and_isolation(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, _settings, _storage = app_ctx
    fake_llm = _RecordingDeepSeekClient(next_response={})
    app.dependency_overrides[get_deepseek_client] = lambda: fake_llm

    async with sessionmaker() as db:
        _, invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=2, grants_role="member"
        )

    async with make_client(app) as alice, make_client(app) as bob:
        alice_reg, _ = await _register_user(
            alice, handle="alice_m4", display_name="Alice", referral_code=invite
        )
        bob_reg, _ = await _register_user(
            bob, handle="bob_m4", display_name="Bob", referral_code=invite
        )
        a_csrf = alice_reg["csrf_token"]
        b_csrf = bob_reg["csrf_token"]

        # 1. Without a configured key, LLM routes must reject with 400.
        no_key = await alice.post(
            "/api/v1/llm/extract-draft",
            headers={"X-CSRF-Token": a_csrf},
            json={"raw_text": "Spoke with Alex about Acme Q4 growth", "local_only": False},
        )
        assert no_key.status_code == 400
        assert fake_llm.calls == []

        # 2. Save key with llm_enabled=False -> must reject with 403.
        await alice.put(
            "/api/v1/settings/llm",
            headers={"X-CSRF-Token": a_csrf},
            json={"api_key": "sk-deepseek-alice-key-1234", "llm_enabled": False},
        )
        disabled = await alice.post(
            "/api/v1/llm/extract-draft",
            headers={"X-CSRF-Token": a_csrf},
            json={"raw_text": "Spoke with Alex about Acme Q4 growth", "local_only": False},
        )
        assert disabled.status_code == 403
        assert fake_llm.calls == []

        # 3. Enable DeepSeek for Alice and Bob.
        await alice.put(
            "/api/v1/settings/llm",
            headers={"X-CSRF-Token": a_csrf},
            json={"llm_enabled": True},
        )
        await bob.put(
            "/api/v1/settings/llm",
            headers={"X-CSRF-Token": b_csrf},
            json={"api_key": "sk-deepseek-bob-key-5678", "llm_enabled": True},
        )

        # 4. local_only=True draft must NEVER reach DeepSeek.
        blocked_local = await alice.post(
            "/api/v1/llm/extract-draft",
            headers={"X-CSRF-Token": a_csrf},
            json={"raw_text": "TOP SECRET CONFIDENTIAL NOTE", "local_only": True},
        )
        assert blocked_local.status_code == 403
        assert fake_llm.calls == []

        # 5. Valid draft extract parses structured fields using Alice's decrypted key.
        fake_llm.next_response = {
            "summary_claim": "Acme enterprise NRR hit 135% in Q4 2026.",
            "suggested_source": "Alex",
            "suggested_vantage": "insider",
            "suggested_claim_type": "fact",
            "suggested_reference_period": "Q4 2026",
            "suggested_companies": ["Acme AI"],
            "suggested_themes": ["Inference Economics"],
        }
        ext_resp = await alice.post(
            "/api/v1/llm/extract-draft",
            headers={"X-CSRF-Token": a_csrf},
            json={
                "raw_text": "Alex (employee) said Acme AI enterprise NRR hit 135% in Q4 2026",
                "local_only": False,
            },
        )
        assert ext_resp.status_code == 200
        assert ext_resp.json()["suggested_vantage"] == "insider"
        assert ext_resp.json()["suggested_companies"] == ["Acme AI"]
        assert fake_llm.calls[-1]["api_key"] == "sk-deepseek-alice-key-1234"

        # 6. Cited synthesis: hard local_only exclusion + hallucinated citation stripping.
        acme = (
            await alice.post(
                "/api/v1/companies",
                headers={"X-CSRF-Token": a_csrf},
                json={"name": "Acme AI"},
            )
        ).json()

        s_pub1 = (
            await alice.post(
                "/api/v1/signals",
                headers={"X-CSRF-Token": a_csrf},
                json={
                    "body": "Acme Q4 NRR accelerated to 135%",
                    "company_ids": [acme["id"]],
                    "local_only": False,
                },
            )
        ).json()
        s_pub2 = (
            await alice.post(
                "/api/v1/signals",
                headers={"X-CSRF-Token": a_csrf},
                json={
                    "body": "Competitor claims Acme discounting on renewals",
                    "company_ids": [acme["id"]],
                    "local_only": False,
                },
            )
        ).json()
        await alice.post(
            "/api/v1/signals",
            headers={"X-CSRF-Token": a_csrf},
            json={
                "body": "SECRET_CANARY_NEVER_SEND_TO_DEEPSEEK",
                "company_ids": [acme["id"]],
                "local_only": True,
            },
        )

        fake_llm.next_response = {
            "overview": "Strong NRR alongside renewal discounting reports.",
            "key_points": [
                {"statement": "NRR hit 135%", "citations": ["S1", "S99"]},
                {"statement": "Hallucinated point with fake ref", "citations": ["S42"]},
            ],
            "potential_contradictions": [
                {"statement": "Growth vs discounting tension", "citations": ["S1", "S2"]},
            ],
            "open_questions": ["Is discounting limited to SMB?"],
        }

        synth_resp = await alice.post(
            "/api/v1/llm/synthesize",
            headers={"X-CSRF-Token": a_csrf},
            json={"company_id": acme["id"]},
        )
        assert synth_resp.status_code == 200
        synth = synth_resp.json()
        assert synth["analyzed_signal_count"] == 2
        assert synth["excluded_local_only_count"] == 1
        assert "SECRET_CANARY_NEVER_SEND_TO_DEEPSEEK" not in fake_llm.calls[-1]["user_prompt"]

        # Hallucinated S99 stripped; uncited S42 point dropped; S1/S2 mapped to real UUIDs.
        assert len(synth["key_points"]) == 1
        assert synth["key_points"][0]["citation_refs"] == ["S1"]
        cited_ids = {c["id"] for c in synth["cited_signals"]}
        assert cited_ids == {s_pub1["id"], s_pub2["id"]}

        # 7. Strict tenant isolation: Bob cannot synthesize Alice's company.
        bob_synth = await bob.post(
            "/api/v1/llm/synthesize",
            headers={"X-CSRF-Token": b_csrf},
            json={"company_id": acme["id"]},
        )
        assert bob_synth.status_code == 404
