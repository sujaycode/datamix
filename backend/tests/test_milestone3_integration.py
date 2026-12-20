import math
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.storage import LocalDiskStorage
from app.services.auth import create_referral_code
from tests.conftest import make_client
from tests.test_api_integration import _register_user


async def test_credibility_matrix_thesis_ledger_calibration_graph_and_isolation(
    app_ctx: tuple[Any, async_sessionmaker[AsyncSession], Settings, LocalDiskStorage],
) -> None:
    app, sessionmaker, _settings, _storage = app_ctx

    async with sessionmaker() as db:
        _, invite = await create_referral_code(
            db, created_by_user_id=None, max_uses=2, grants_role="member"
        )

    async with make_client(app) as alice, make_client(app) as bob:
        alice_reg, _ = await _register_user(
            alice, handle="alice_m3", display_name="Alice", referral_code=invite
        )
        bob_reg, _ = await _register_user(
            bob, handle="bob_m3", display_name="Bob", referral_code=invite
        )
        a_csrf = alice_reg["csrf_token"]
        b_csrf = bob_reg["csrf_token"]

        # Create sources, company, and two domains (themes).
        alex = (
            await alice.post(
                "/api/v1/sources",
                headers={"X-CSRF-Token": a_csrf},
                json={"name": "Alex", "kind": "person", "default_vantage": "customer"},
            )
        ).json()
        rumor_bob = (
            await alice.post(
                "/api/v1/sources",
                headers={"X-CSRF-Token": a_csrf},
                json={"name": "RumorBob", "kind": "person", "default_vantage": "hearsay"},
            )
        ).json()
        acme = (
            await alice.post(
                "/api/v1/companies",
                headers={"X-CSRF-Token": a_csrf},
                json={"name": "Acme AI"},
            )
        ).json()
        infra = (
            await alice.post(
                "/api/v1/themes",
                headers={"X-CSRF-Token": a_csrf},
                json={"name": "Infra"},
            )
        ).json()
        biotech = (
            await alice.post(
                "/api/v1/themes",
                headers={"X-CSRF-Token": a_csrf},
                json={"name": "Biotech"},
            )
        ).json()

        # Alex is strong in Infra (3 confirmed) and weak in Biotech (2 refuted).
        infra_signals: list[str] = []
        for idx in range(3):
            sig = (
                await alice.post(
                    "/api/v1/signals",
                    headers={"X-CSRF-Token": a_csrf},
                    json={
                        "body": f"Infra call #{idx}: Acme GPU utilization jumped",
                        "source_id": alex["id"],
                        "company_ids": [acme["id"]],
                        "theme_ids": [infra["id"]],
                    },
                )
            ).json()
            infra_signals.append(sig["id"])
            out = await alice.put(
                f"/api/v1/signals/{sig['id']}/outcome",
                headers={"X-CSRF-Token": a_csrf},
                json={"verdict": "confirmed"},
            )
            assert out.status_code == 200

        for idx in range(2):
            sig = (
                await alice.post(
                    "/api/v1/signals",
                    headers={"X-CSRF-Token": a_csrf},
                    json={
                        "body": f"Biotech call #{idx}: phase 3 readout beats",
                        "source_id": alex["id"],
                        "theme_ids": [biotech["id"]],
                    },
                )
            ).json()
            await alice.put(
                f"/api/v1/signals/{sig['id']}/outcome",
                headers={"X-CSRF-Token": a_csrf},
                json={"verdict": "refuted"},
            )

        # RumorBob has only 1 hearsay confirmed signal -> must remain unverified.
        rumor_sig = (
            await alice.post(
                "/api/v1/signals",
                headers={"X-CSRF-Token": a_csrf},
                json={
                    "body": "Heard Acme might lose a key enterprise customer",
                    "source_id": rumor_bob["id"],
                    "company_ids": [acme["id"]],
                    "theme_ids": [infra["id"]],
                },
            )
        ).json()
        await alice.put(
            f"/api/v1/signals/{rumor_sig['id']}/outcome",
            headers={"X-CSRF-Token": a_csrf},
            json={"verdict": "confirmed"},
        )

        # Credibility matrix distinguishes Alex's Infra domain vs Biotech domain.
        matrix = (await alice.get("/api/v1/analytics/credibility-matrix")).json()
        cells = {(c["source_name"], c["domain_name"]): c for c in matrix["cells"]}
        assert cells[("Alex", "Infra")]["mean"] > 0.65
        assert cells[("Alex", "Biotech")]["mean"] < 0.40
        assert cells[("RumorBob", "Infra")]["tier"] == "unverified"

        # Thesis + weighted evidence ledger + echo discounting + blind-spot warnings.
        thesis = (
            await alice.post(
                "/api/v1/theses",
                headers={"X-CSRF-Token": a_csrf},
                json={
                    "title": "Long Acme AI",
                    "action": "invest",
                    "company_id": acme["id"],
                    "theme_id": infra["id"],
                    "initial_confidence": 0.8,
                },
            )
        ).json()
        thesis_id = thesis["id"]

        await alice.post(
            f"/api/v1/theses/{thesis_id}/signals",
            headers={"X-CSRF-Token": a_csrf},
            json={"signal_id": infra_signals[0], "stance": "supports"},
        )
        detail = (
            await alice.post(
                f"/api/v1/theses/{thesis_id}/signals",
                headers={"X-CSRF-Token": a_csrf},
                json={"signal_id": infra_signals[1], "stance": "supports"},
            )
        ).json()
        echo_discounts = sorted(ev["echo_discount"] for ev in detail["evidence"])
        assert echo_discounts == [0.5, 1.0]
        assert any("contradicting" in w.lower() for w in detail["evidence_summary"]["warnings"])
        assert any("single source" in w.lower() for w in detail["evidence_summary"]["warnings"])

        # Attaching a contradicting signal from a second source clears the no-contradiction alert.
        detail2 = (
            await alice.post(
                f"/api/v1/theses/{thesis_id}/signals",
                headers={"X-CSRF-Token": a_csrf},
                json={"signal_id": rumor_sig["id"], "stance": "contradicts"},
            )
        ).json()
        assert detail2["evidence_summary"]["unique_sources_count"] == 2
        assert 0.0 < detail2["evidence_summary"]["evidence_balance"] < 1.0
        assert not any(
            "contradicting" in w.lower() for w in detail2["evidence_summary"]["warnings"]
        )

        # Resolve 2 theses and verify exact Brier score: ((0.8-1)^2 + (0.6-0)^2)/2 = 0.20.
        t2 = (
            await alice.post(
                "/api/v1/theses",
                headers={"X-CSRF-Token": a_csrf},
                json={"title": "Watch Biotech", "action": "watch", "initial_confidence": 0.6},
            )
        ).json()
        await alice.put(
            f"/api/v1/theses/{thesis_id}/outcome",
            headers={"X-CSRF-Token": a_csrf},
            json={"verdict": "correct", "realized_return_pct": 45.0},
        )
        await alice.put(
            f"/api/v1/theses/{t2['id']}/outcome",
            headers={"X-CSRF-Token": a_csrf},
            json={"verdict": "incorrect", "realized_return_pct": -15.0},
        )

        cal = (await alice.get("/api/v1/analytics/calibration")).json()
        assert cal["scored_theses"] == 2
        assert math.isclose(cal["brier_score"], 0.20, rel_tol=1e-6)
        assert len(cal["monthly_velocity"]) >= 1

        graph = (await alice.get("/api/v1/analytics/graph")).json()
        node_labels = {n["label"] for n in graph["nodes"]}
        assert {"@Alex", "Acme AI", "#Infra", "Long Acme AI"}.issubset(node_labels)
        assert len(graph["edges"]) >= 4

        # Strict tenant isolation: Bob cannot touch Alice's outcomes/theses or see her analytics.
        assert (await bob.get(f"/api/v1/theses/{thesis_id}")).status_code == 404
        assert (
            await bob.put(
                f"/api/v1/signals/{infra_signals[0]}/outcome",
                headers={"X-CSRF-Token": b_csrf},
                json={"verdict": "refuted"},
            )
        ).status_code == 404
        assert (
            await bob.put(
                f"/api/v1/theses/{thesis_id}/outcome",
                headers={"X-CSRF-Token": b_csrf},
                json={"verdict": "incorrect"},
            )
        ).status_code == 404

        bob_thesis = (
            await bob.post(
                "/api/v1/theses",
                headers={"X-CSRF-Token": b_csrf},
                json={"title": "Bob Thesis", "action": "watch", "initial_confidence": 0.5},
            )
        ).json()
        assert (
            await bob.post(
                f"/api/v1/theses/{bob_thesis['id']}/signals",
                headers={"X-CSRF-Token": b_csrf},
                json={"signal_id": infra_signals[0], "stance": "supports"},
            )
        ).status_code == 404

        assert (await bob.get("/api/v1/analytics/credibility-matrix")).json()["sources"] == []
        assert (await bob.get("/api/v1/analytics/calibration")).json()["scored_theses"] == 0
        assert len((await bob.get("/api/v1/analytics/graph")).json()["nodes"]) == 1
