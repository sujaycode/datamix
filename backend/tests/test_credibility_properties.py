import math
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from hypothesis import given, settings
from hypothesis import strategies as st

from app.ml.credibility import (
    CalibrationRecord,
    LedgerInput,
    OutcomeObservation,
    compute_beta_posterior,
    compute_calibration,
    compute_evidence_ledger,
    recency_decay,
)

_NOW = datetime(2026, 12, 21, 0, 0, tzinfo=UTC)

_verdicts = st.sampled_from(["confirmed", "partially_true", "refuted", "inconclusive"])
_vantages = st.sampled_from(
    ["self", "customer", "insider", "competitor", "other", "investor", "hearsay"]
)


def _obs_strategy() -> st.SearchStrategy[OutcomeObservation]:
    return st.builds(
        lambda v, vant, age: OutcomeObservation(
            verdict=v,
            vantage=vant,
            resolved_at=_NOW - timedelta(days=age),
        ),
        _verdicts,
        _vantages,
        st.integers(min_value=0, max_value=1500),
    )


@given(obs=st.lists(_obs_strategy(), min_size=0, max_size=25))
@settings(max_examples=120)
def test_beta_posterior_bounds_and_inconclusive_invariance(
    obs: list[OutcomeObservation],
) -> None:
    est = compute_beta_posterior(obs, now=_NOW)
    assert 0.0 < est.ci_low < est.mean < est.ci_high < 1.0
    assert est.effective_n >= 0.0
    assert est.resolved_count == (
        est.confirmed_count + est.partially_true_count + est.refuted_count
    )

    with_extra_inconclusive = [
        *obs,
        OutcomeObservation(verdict="inconclusive", vantage="customer", resolved_at=_NOW),
    ]
    est2 = compute_beta_posterior(with_extra_inconclusive, now=_NOW)
    assert math.isclose(est.mean, est2.mean, rel_tol=1e-12)
    assert math.isclose(est.effective_n, est2.effective_n, rel_tol=1e-12)


@given(obs=st.lists(_obs_strategy(), min_size=0, max_size=15), vant=_vantages)
@settings(max_examples=80)
def test_bayesian_update_direction_monotonicity(
    obs: list[OutcomeObservation], vant: str
) -> None:
    base = compute_beta_posterior(obs, now=_NOW)
    plus_confirmed = compute_beta_posterior(
        [*obs, OutcomeObservation(verdict="confirmed", vantage=vant, resolved_at=_NOW)],
        now=_NOW,
    )
    plus_refuted = compute_beta_posterior(
        [*obs, OutcomeObservation(verdict="refuted", vantage=vant, resolved_at=_NOW)],
        now=_NOW,
    )
    assert plus_confirmed.mean > base.mean
    assert plus_refuted.mean < base.mean


@given(
    age_fresh=st.integers(min_value=0, max_value=300),
    delta=st.integers(min_value=1, max_value=500),
)
@settings(max_examples=80)
def test_recency_and_vantage_monotonicity(age_fresh: int, delta: int) -> None:
    age_old = age_fresh + delta
    assert recency_decay(age_fresh) > recency_decay(age_old) > 0.0

    fresh_est = compute_beta_posterior(
        [
            OutcomeObservation(
                verdict="confirmed",
                vantage="customer",
                resolved_at=_NOW - timedelta(days=age_fresh),
            )
        ],
        now=_NOW,
    )
    old_est = compute_beta_posterior(
        [
            OutcomeObservation(
                verdict="confirmed",
                vantage="customer",
                resolved_at=_NOW - timedelta(days=age_old),
            )
        ],
        now=_NOW,
    )
    assert fresh_est.mean > old_est.mean

    hearsay_est = compute_beta_posterior(
        [
            OutcomeObservation(
                verdict="confirmed",
                vantage="hearsay",
                resolved_at=_NOW - timedelta(days=age_fresh),
            )
        ],
        now=_NOW,
    )
    assert fresh_est.mean > hearsay_est.mean


def test_ci_width_shrinks_with_more_evidence() -> None:
    small = compute_beta_posterior(
        [
            OutcomeObservation("confirmed", "customer", _NOW),
            OutcomeObservation("refuted", "customer", _NOW),
        ],
        now=_NOW,
    )
    large = compute_beta_posterior(
        [
            OutcomeObservation("confirmed", "customer", _NOW),
            OutcomeObservation("refuted", "customer", _NOW),
        ]
        * 10,
        now=_NOW,
    )
    assert (large.ci_high - large.ci_low) < (small.ci_high - small.ci_low)


@given(cred=st.floats(min_value=0.1, max_value=0.95, allow_nan=False, allow_infinity=False))
@settings(max_examples=60)
def test_echo_discount_rewards_independent_sources(cred: float) -> None:
    single_src = uuid4()
    repeated = [
        LedgerInput(
            signal_id=uuid4(),
            source_id=single_src,
            stance="supports",
            vantage="customer",
            occurred_at=_NOW,
            source_credibility=cred,
        )
        for _ in range(3)
    ]
    independent = [
        LedgerInput(
            signal_id=uuid4(),
            source_id=uuid4(),
            stance="supports",
            vantage="customer",
            occurred_at=_NOW,
            source_credibility=cred,
        )
        for _ in range(3)
    ]
    rep_summary = compute_evidence_ledger(repeated, now=_NOW)
    ind_summary = compute_evidence_ledger(independent, now=_NOW)

    assert ind_summary.support_weight > rep_summary.support_weight
    assert math.isclose(rep_summary.max_source_share, 1.0, rel_tol=1e-9)
    assert math.isclose(ind_summary.max_source_share, 1.0 / 3.0, rel_tol=1e-9)
    assert rep_summary.unique_sources_count == 1
    assert ind_summary.unique_sources_count == 3


@given(
    records=st.lists(
        st.builds(
            CalibrationRecord,
            confidence=st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
            verdict=st.sampled_from(["correct", "partially_correct", "incorrect", "inconclusive"]),
        ),
        min_size=0,
        max_size=30,
    )
)
@settings(max_examples=100)
def test_calibration_brier_bounds_and_bucket_partition(
    records: list[CalibrationRecord],
) -> None:
    summary = compute_calibration(records)
    assert sum(b.count for b in summary.buckets) == summary.scored_count
    if summary.scored_count == 0:
        assert summary.brier_score is None
    else:
        assert summary.brier_score is not None
        assert 0.0 <= summary.brier_score <= 1.0
