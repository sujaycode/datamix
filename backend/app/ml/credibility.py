from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from scipy.stats import beta as beta_dist  # type: ignore[import-untyped]

CredibilityTier = Literal["unverified", "low", "medium", "high"]

VANTAGE_WEIGHTS: dict[str, float] = {
    "self": 1.0,
    "customer": 1.0,
    "insider": 0.9,
    "competitor": 0.75,
    "other": 0.75,
    "investor": 0.65,
    "hearsay": 0.45,
}

_SIGNAL_VERDICT_SPLITS: dict[str, tuple[float, float]] = {
    "confirmed": (1.0, 0.0),
    "partially_true": (0.5, 0.5),
    "refuted": (0.0, 1.0),
}

_THESIS_VERDICT_TARGETS: dict[str, float] = {
    "correct": 1.0,
    "partially_correct": 0.5,
    "incorrect": 0.0,
}


def vantage_weight(vantage: str) -> float:
    return VANTAGE_WEIGHTS.get(vantage, 0.75)


def recency_decay(age_days: float, half_life_days: float = 365.0) -> float:
    if half_life_days <= 0.0:
        raise ValueError("half_life_days must be positive")
    clamped_age = max(0.0, age_days)
    return float(2.0 ** (-clamped_age / half_life_days))


@dataclass(frozen=True)
class OutcomeObservation:
    verdict: str
    vantage: str
    resolved_at: datetime


@dataclass(frozen=True)
class CredibilityEstimate:
    alpha: float
    beta: float
    mean: float
    ci_low: float
    ci_high: float
    tier: CredibilityTier
    effective_n: float
    resolved_count: int
    confirmed_count: int
    partially_true_count: int
    refuted_count: int


def compute_beta_posterior(
    observations: Sequence[OutcomeObservation],
    *,
    now: datetime,
    prior_alpha: float = 2.0,
    prior_beta: float = 2.0,
    half_life_days: float = 365.0,
) -> CredibilityEstimate:
    if prior_alpha <= 0.0 or prior_beta <= 0.0:
        raise ValueError("Beta prior parameters must be strictly positive")

    alpha = prior_alpha
    beta_val = prior_beta
    effective_n = 0.0
    resolved = 0
    confirmed = 0
    partial = 0
    refuted = 0

    for obs in observations:
        split = _SIGNAL_VERDICT_SPLITS.get(obs.verdict)
        if split is None:
            continue
        age_days = max(0.0, (now - obs.resolved_at).total_seconds() / 86400.0)
        weight = recency_decay(age_days, half_life_days) * vantage_weight(obs.vantage)
        s_frac, f_frac = split
        alpha += weight * s_frac
        beta_val += weight * f_frac
        effective_n += weight
        resolved += 1
        if obs.verdict == "confirmed":
            confirmed += 1
        elif obs.verdict == "partially_true":
            partial += 1
        elif obs.verdict == "refuted":
            refuted += 1

    mean = alpha / (alpha + beta_val)
    ci_low = float(beta_dist.ppf(0.05, alpha, beta_val))
    ci_high = float(beta_dist.ppf(0.95, alpha, beta_val))

    tier: CredibilityTier
    if effective_n < 1.5:
        tier = "unverified"
    elif ci_low >= 0.60:
        tier = "high"
    elif ci_high <= 0.45:
        tier = "low"
    else:
        tier = "medium"

    return CredibilityEstimate(
        alpha=alpha,
        beta=beta_val,
        mean=mean,
        ci_low=ci_low,
        ci_high=ci_high,
        tier=tier,
        effective_n=effective_n,
        resolved_count=resolved,
        confirmed_count=confirmed,
        partially_true_count=partial,
        refuted_count=refuted,
    )


@dataclass(frozen=True)
class LedgerInput:
    signal_id: UUID
    source_id: UUID | None
    stance: str
    vantage: str
    occurred_at: datetime
    source_credibility: float


@dataclass(frozen=True)
class LedgerItemWeight:
    signal_id: UUID
    source_credibility: float
    recency_factor: float
    vantage_factor: float
    echo_discount: float
    effective_weight: float


@dataclass(frozen=True)
class LedgerSummary:
    item_weights: dict[UUID, LedgerItemWeight]
    support_weight: float
    contradict_weight: float
    evidence_balance: float | None
    unique_sources_count: int
    max_source_share: float
    warnings: list[str]


def compute_evidence_ledger(
    items: Sequence[LedgerInput],
    *,
    now: datetime,
    half_life_days: float = 365.0,
) -> LedgerSummary:
    # Sort newest first per (stance, source) so repeated claims from one source decay harmonically.
    ordered = sorted(items, key=lambda x: (-x.occurred_at.timestamp(), str(x.signal_id)))
    seen_per_stance_source: dict[tuple[str, str], int] = {}

    item_weights: dict[UUID, LedgerItemWeight] = {}
    support_weight = 0.0
    contradict_weight = 0.0
    weight_by_source: dict[str, float] = {}
    unique_sources: set[str] = set()

    for item in ordered:
        age_days = max(0.0, (now - item.occurred_at).total_seconds() / 86400.0)
        rec = recency_decay(age_days, half_life_days)
        van = vantage_weight(item.vantage)
        cred = max(0.01, min(0.99, item.source_credibility))
        source_key = str(item.source_id) if item.source_id else f"anon:{item.signal_id}"

        if item.stance in ("supports", "contradicts"):
            bucket_key = (item.stance, source_key)
            occurrence = seen_per_stance_source.get(bucket_key, 0) + 1
            seen_per_stance_source[bucket_key] = occurrence
            echo = 1.0 / occurrence
            eff = cred * rec * van * echo
            unique_sources.add(source_key)
            weight_by_source[source_key] = weight_by_source.get(source_key, 0.0) + eff
            if item.stance == "supports":
                support_weight += eff
            else:
                contradict_weight += eff
        else:
            echo = 1.0
            eff = 0.0

        item_weights[item.signal_id] = LedgerItemWeight(
            signal_id=item.signal_id,
            source_credibility=cred,
            recency_factor=rec,
            vantage_factor=van,
            echo_discount=echo,
            effective_weight=eff,
        )

    total_directional = support_weight + contradict_weight
    balance = (support_weight / total_directional) if total_directional > 0.0 else None
    max_share = (
        max(weight_by_source.values()) / total_directional
        if total_directional > 0.0 and weight_by_source
        else 0.0
    )

    warnings: list[str] = []
    if total_directional > 0.0 and contradict_weight == 0.0 and support_weight > 0.0:
        warnings.append("No contradicting evidence logged yet — check for confirmation bias.")
    if len(unique_sources) >= 1 and max_share > 0.60 and total_directional > 0.0:
        warnings.append(
            f"Single source drives {round(max_share * 100)}% of weighted evidence."
        )

    return LedgerSummary(
        item_weights=item_weights,
        support_weight=support_weight,
        contradict_weight=contradict_weight,
        evidence_balance=balance,
        unique_sources_count=len(unique_sources),
        max_source_share=max_share,
        warnings=warnings,
    )


@dataclass(frozen=True)
class CalibrationRecord:
    confidence: float
    verdict: str


@dataclass(frozen=True)
class CalibrationBucket:
    label: str
    lower: float
    upper: float
    count: int
    avg_confidence: float | None
    actual_rate: float | None


@dataclass(frozen=True)
class CalibrationSummary:
    scored_count: int
    brier_score: float | None
    avg_confidence: float | None
    realized_accuracy: float | None
    buckets: list[CalibrationBucket]


def compute_calibration(records: Sequence[CalibrationRecord]) -> CalibrationSummary:
    bucket_defs = [
        ("0–20%", 0.0, 0.2),
        ("20–40%", 0.2, 0.4),
        ("40–60%", 0.4, 0.6),
        ("60–80%", 0.6, 0.8),
        ("80–100%", 0.8, 1.0001),
    ]
    bucket_entries: list[list[tuple[float, float]]] = [[] for _ in bucket_defs]

    sq_errors: list[float] = []
    confs: list[float] = []
    targets: list[float] = []

    for rec in records:
        target = _THESIS_VERDICT_TARGETS.get(rec.verdict)
        if target is None:
            continue
        conf = max(0.0, min(1.0, rec.confidence))
        sq_errors.append((conf - target) ** 2)
        confs.append(conf)
        targets.append(target)
        for idx, (_, low, high) in enumerate(bucket_defs):
            if low <= conf < high:
                bucket_entries[idx].append((conf, target))
                break

    buckets: list[CalibrationBucket] = []
    for (label, low, high), entries in zip(bucket_defs, bucket_entries, strict=True):
        if entries:
            avg_c = sum(c for c, _ in entries) / len(entries)
            act = sum(t for _, t in entries) / len(entries)
        else:
            avg_c = None
            act = None
        buckets.append(
            CalibrationBucket(
                label=label,
                lower=low,
                upper=min(1.0, high),
                count=len(entries),
                avg_confidence=avg_c,
                actual_rate=act,
            )
        )

    n = len(sq_errors)
    return CalibrationSummary(
        scored_count=n,
        brier_score=(sum(sq_errors) / n) if n > 0 else None,
        avg_confidence=(sum(confs) / n) if n > 0 else None,
        realized_accuracy=(sum(targets) / n) if n > 0 else None,
        buckets=buckets,
    )
