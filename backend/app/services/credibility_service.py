from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ml.credibility import (
    CalibrationRecord,
    LedgerInput,
    OutcomeObservation,
    compute_beta_posterior,
    compute_calibration,
    compute_evidence_ledger,
)
from app.models.tables import (
    Company,
    Signal,
    SignalCompany,
    SignalOutcome,
    SignalTheme,
    Source,
    Theme,
    Thesis,
    ThesisOutcome,
    ThesisSignal,
)
from app.schemas.entities import EntityRef
from app.schemas.theses import (
    CalibrationAnalyticsResponse,
    CalibrationBucketResponse,
    CredibilityCellResponse,
    CredibilityMatrixResponse,
    EntityGraphResponse,
    EvidenceSummaryResponse,
    GraphEdgeResponse,
    GraphNodeResponse,
    MonthlyVelocityResponse,
    SourceCredibilityRollupResponse,
    ThesisDetailResponse,
    ThesisEvidenceItemResponse,
    ThesisOutcomeResponse,
    ThesisResponse,
)
from app.services.intel import hydrate_signals

_GENERAL_DOMAIN = "General"


async def build_credibility_matrix(
    db: AsyncSession, *, owner_user_id: UUID, now: datetime | None = None
) -> CredibilityMatrixResponse:
    ts = now or datetime.now(UTC)

    sources = list(
        await db.scalars(
            select(Source).where(Source.owner_user_id == owner_user_id).order_by(Source.name.asc())
        )
    )
    if not sources:
        return CredibilityMatrixResponse(sources=[], domains=[], cells=[])

    themes = list(
        await db.scalars(
            select(Theme).where(Theme.owner_user_id == owner_user_id).order_by(Theme.name.asc())
        )
    )
    theme_name_by_id = {t.id: t.name for t in themes}

    outcome_rows = (
        await db.execute(
            select(Signal.id, Signal.source_id, Signal.vantage, SignalOutcome)
            .join(SignalOutcome, SignalOutcome.signal_id == Signal.id)
            .where(
                Signal.owner_user_id == owner_user_id,
                SignalOutcome.owner_user_id == owner_user_id,
                Signal.source_id.is_not(None),
            )
        )
    ).all()

    signal_ids = [r[0] for r in outcome_rows]
    signal_themes_map: dict[UUID, list[UUID]] = defaultdict(list)
    if signal_ids:
        for sig_id, tid in (
            await db.execute(
                select(SignalTheme.signal_id, SignalTheme.theme_id).where(
                    SignalTheme.signal_id.in_(signal_ids)
                )
            )
        ).all():
            signal_themes_map[sig_id].append(tid)

    obs_by_source_all: dict[UUID, list[OutcomeObservation]] = defaultdict(list)
    obs_by_source_domain: dict[tuple[UUID, UUID | None, str], list[OutcomeObservation]] = (
        defaultdict(list)
    )
    active_domains: set[str] = set()

    for sig_id, source_id, vantage, outcome in outcome_rows:
        if source_id is None:
            continue
        obs = OutcomeObservation(
            verdict=outcome.verdict,
            vantage=vantage,
            resolved_at=outcome.resolved_at,
        )
        obs_by_source_all[source_id].append(obs)
        tids = [t for t in signal_themes_map.get(sig_id, []) if t in theme_name_by_id]
        if tids:
            for tid in tids:
                dname = theme_name_by_id[tid]
                active_domains.add(dname)
                obs_by_source_domain[(source_id, tid, dname)].append(obs)
        else:
            active_domains.add(_GENERAL_DOMAIN)
            obs_by_source_domain[(source_id, None, _GENERAL_DOMAIN)].append(obs)

    source_rollups: list[SourceCredibilityRollupResponse] = []
    source_name_by_id: dict[UUID, str] = {}
    for src in sources:
        source_name_by_id[src.id] = src.name
        est = compute_beta_posterior(obs_by_source_all.get(src.id, []), now=ts)
        source_rollups.append(
            SourceCredibilityRollupResponse(
                source_id=src.id,
                source_name=src.name,
                kind=src.kind,
                default_vantage=src.default_vantage,
                mean=est.mean,
                ci_low=est.ci_low,
                ci_high=est.ci_high,
                tier=est.tier,
                effective_n=est.effective_n,
                resolved_count=est.resolved_count,
                confirmed_count=est.confirmed_count,
                partially_true_count=est.partially_true_count,
                refuted_count=est.refuted_count,
            )
        )

    ordered_domains = sorted(d for d in active_domains if d != _GENERAL_DOMAIN)
    if _GENERAL_DOMAIN in active_domains:
        ordered_domains.append(_GENERAL_DOMAIN)

    cells: list[CredibilityCellResponse] = []
    for (src_id, dom_id, dom_name), obs_list in obs_by_source_domain.items():
        if src_id not in source_name_by_id:
            continue
        est = compute_beta_posterior(obs_list, now=ts)
        cells.append(
            CredibilityCellResponse(
                source_id=src_id,
                source_name=source_name_by_id[src_id],
                domain_id=dom_id,
                domain_name=dom_name,
                mean=est.mean,
                ci_low=est.ci_low,
                ci_high=est.ci_high,
                tier=est.tier,
                effective_n=est.effective_n,
                resolved_count=est.resolved_count,
                confirmed_count=est.confirmed_count,
                partially_true_count=est.partially_true_count,
                refuted_count=est.refuted_count,
            )
        )
    cells.sort(key=lambda c: (c.source_name.lower(), c.domain_name.lower()))

    return CredibilityMatrixResponse(
        sources=source_rollups,
        domains=ordered_domains,
        cells=cells,
    )


async def _source_credibility_lookup(
    db: AsyncSession, *, owner_user_id: UUID, theme_id: UUID | None, now: datetime
) -> dict[UUID, float]:
    matrix = await build_credibility_matrix(db, owner_user_id=owner_user_id, now=now)
    overall = {s.source_id: s.mean for s in matrix.sources}
    if theme_id is None:
        return overall
    domain_override = {
        c.source_id: c.mean
        for c in matrix.cells
        if c.domain_id == theme_id and c.effective_n >= 0.5
    }
    return {**overall, **domain_override}


async def hydrate_theses(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    theses: list[Thesis],
    include_evidence: bool = False,
) -> list[ThesisResponse] | list[ThesisDetailResponse]:
    if not theses:
        return []

    now = datetime.now(UTC)
    thesis_ids = [t.id for t in theses]

    comp_ids = list({t.company_id for t in theses if t.company_id is not None})
    companies: dict[UUID, Company] = {}
    if comp_ids:
        for c in await db.scalars(
            select(Company).where(Company.owner_user_id == owner_user_id, Company.id.in_(comp_ids))
        ):
            companies[c.id] = c

    theme_ids = list({t.theme_id for t in theses if t.theme_id is not None})
    themes: dict[UUID, Theme] = {}
    if theme_ids:
        for th in await db.scalars(
            select(Theme).where(Theme.owner_user_id == owner_user_id, Theme.id.in_(theme_ids))
        ):
            themes[th.id] = th

    outcomes: dict[UUID, ThesisOutcome] = {}
    for out in await db.scalars(
        select(ThesisOutcome).where(
            ThesisOutcome.owner_user_id == owner_user_id,
            ThesisOutcome.thesis_id.in_(thesis_ids),
        )
    ):
        outcomes[out.thesis_id] = out

    link_rows = (
        await db.execute(
            select(ThesisSignal, Signal)
            .join(Signal, Signal.id == ThesisSignal.signal_id)
            .where(
                ThesisSignal.thesis_id.in_(thesis_ids),
                Signal.owner_user_id == owner_user_id,
            )
            .order_by(Signal.occurred_at.desc())
        )
    ).all()

    links_by_thesis: dict[UUID, list[tuple[ThesisSignal, Signal]]] = defaultdict(list)
    all_signals: dict[UUID, Signal] = {}
    for link, sig in link_rows:
        links_by_thesis[link.thesis_id].append((link, sig))
        all_signals[sig.id] = sig

    hydrated_signals_map = {}
    if include_evidence and all_signals:
        hydrated_list = await hydrate_signals(
            db, owner_user_id=owner_user_id, signals=list(all_signals.values())
        )
        hydrated_signals_map = {item.id: item for item in hydrated_list}

    matrix = await build_credibility_matrix(db, owner_user_id=owner_user_id, now=now)
    overall_cred = {s.source_id: s.mean for s in matrix.sources}
    domain_cred = {
        (c.source_id, c.domain_id): c.mean
        for c in matrix.cells
        if c.domain_id is not None and c.effective_n >= 0.5
    }

    details: list[ThesisDetailResponse] = []
    summaries: list[ThesisResponse] = []

    for thesis in theses:
        attached = links_by_thesis.get(thesis.id, [])
        ledger_inputs: list[LedgerInput] = []
        for link, sig in attached:
            if sig.source_id is None:
                cred = 0.5
            elif thesis.theme_id is not None and (sig.source_id, thesis.theme_id) in domain_cred:
                cred = domain_cred[(sig.source_id, thesis.theme_id)]
            else:
                cred = overall_cred.get(sig.source_id, 0.5)
            ledger_inputs.append(
                LedgerInput(
                    signal_id=sig.id,
                    source_id=sig.source_id,
                    stance=link.stance,
                    vantage=sig.vantage,
                    occurred_at=sig.occurred_at,
                    source_credibility=cred,
                )
            )

        ledger = compute_evidence_ledger(ledger_inputs, now=now)
        comp_obj = companies.get(thesis.company_id) if thesis.company_id else None
        theme_obj = themes.get(thesis.theme_id) if thesis.theme_id else None
        outcome_obj = outcomes.get(thesis.id)

        outcome_resp = (
            ThesisOutcomeResponse(
                verdict=outcome_obj.verdict,
                realized_return_pct=outcome_obj.realized_return_pct,
                retrospective=outcome_obj.retrospective,
                resolved_at=outcome_obj.resolved_at,
                updated_at=outcome_obj.updated_at,
            )
            if outcome_obj
            else None
        )
        summary_resp = EvidenceSummaryResponse(
            support_weight=ledger.support_weight,
            contradict_weight=ledger.contradict_weight,
            evidence_balance=ledger.evidence_balance,
            unique_sources_count=ledger.unique_sources_count,
            max_source_share=ledger.max_source_share,
            total_signals=len(attached),
            warnings=ledger.warnings,
        )
        comp_ref = EntityRef(id=comp_obj.id, name=comp_obj.name) if comp_obj else None
        theme_ref = EntityRef(id=theme_obj.id, name=theme_obj.name) if theme_obj else None

        if include_evidence:
            evidence_items: list[ThesisEvidenceItemResponse] = []
            for link, sig in attached:
                sig_resp = hydrated_signals_map[sig.id]
                w = ledger.item_weights[sig.id]
                evidence_items.append(
                    ThesisEvidenceItemResponse(
                        signal=sig_resp,
                        stance=link.stance,
                        note=link.note,
                        source_credibility=w.source_credibility,
                        recency_factor=w.recency_factor,
                        vantage_factor=w.vantage_factor,
                        echo_discount=w.echo_discount,
                        effective_weight=w.effective_weight,
                        attached_at=link.created_at,
                    )
                )
            details.append(
                ThesisDetailResponse(
                    id=thesis.id,
                    title=thesis.title,
                    summary=thesis.summary,
                    action=thesis.action,
                    status=thesis.status,
                    company=comp_ref,
                    theme=theme_ref,
                    initial_confidence=thesis.initial_confidence,
                    review_at=thesis.review_at,
                    outcome=outcome_resp,
                    evidence_summary=summary_resp,
                    created_at=thesis.created_at,
                    updated_at=thesis.updated_at,
                    evidence=evidence_items,
                )
            )
        else:
            summaries.append(
                ThesisResponse(
                    id=thesis.id,
                    title=thesis.title,
                    summary=thesis.summary,
                    action=thesis.action,
                    status=thesis.status,
                    company=comp_ref,
                    theme=theme_ref,
                    initial_confidence=thesis.initial_confidence,
                    review_at=thesis.review_at,
                    outcome=outcome_resp,
                    evidence_summary=summary_resp,
                    created_at=thesis.created_at,
                    updated_at=thesis.updated_at,
                )
            )

    return details if include_evidence else summaries


async def build_calibration_analytics(
    db: AsyncSession, *, owner_user_id: UUID
) -> CalibrationAnalyticsResponse:
    rows = (
        await db.execute(
            select(Thesis.initial_confidence, ThesisOutcome.verdict)
            .join(ThesisOutcome, ThesisOutcome.thesis_id == Thesis.id)
            .where(
                Thesis.owner_user_id == owner_user_id,
                ThesisOutcome.owner_user_id == owner_user_id,
            )
        )
    ).all()

    summary = compute_calibration(
        [CalibrationRecord(confidence=float(r[0]), verdict=str(r[1])) for r in rows]
    )

    sig_rows = (
        await db.execute(
            select(Signal.occurred_at, SignalOutcome.verdict)
            .outerjoin(
                SignalOutcome,
                (SignalOutcome.signal_id == Signal.id)
                & (SignalOutcome.owner_user_id == owner_user_id),
            )
            .where(Signal.owner_user_id == owner_user_id)
        )
    ).all()

    monthly: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "confirmed": 0, "refuted": 0}
    )
    for occurred_at, verdict in sig_rows:
        month_key = occurred_at.strftime("%Y-%m")
        monthly[month_key]["total"] += 1
        if verdict == "confirmed":
            monthly[month_key]["confirmed"] += 1
        elif verdict == "refuted":
            monthly[month_key]["refuted"] += 1

    velocity = [
        MonthlyVelocityResponse(
            month=m,
            total=counts["total"],
            confirmed=counts["confirmed"],
            refuted=counts["refuted"],
        )
        for m, counts in sorted(monthly.items())
    ]

    return CalibrationAnalyticsResponse(
        scored_theses=summary.scored_count,
        brier_score=summary.brier_score,
        avg_confidence=summary.avg_confidence,
        realized_accuracy=summary.realized_accuracy,
        buckets=[
            CalibrationBucketResponse(
                label=b.label,
                lower=b.lower,
                upper=b.upper,
                count=b.count,
                avg_confidence=b.avg_confidence,
                actual_rate=b.actual_rate,
            )
            for b in summary.buckets
        ],
        monthly_velocity=velocity,
    )


async def build_entity_graph(db: AsyncSession, *, owner_user_id: UUID) -> EntityGraphResponse:
    sources = list(await db.scalars(select(Source).where(Source.owner_user_id == owner_user_id)))
    companies = list(
        await db.scalars(select(Company).where(Company.owner_user_id == owner_user_id))
    )
    themes = list(await db.scalars(select(Theme).where(Theme.owner_user_id == owner_user_id)))
    theses = list(await db.scalars(select(Thesis).where(Thesis.owner_user_id == owner_user_id)))

    node_weights: dict[str, int] = defaultdict(int)
    edge_weights: dict[tuple[str, str, str], int] = defaultdict(int)

    sc_rows = (
        await db.execute(
            select(Signal.source_id, SignalCompany.company_id)
            .join(SignalCompany, SignalCompany.signal_id == Signal.id)
            .where(Signal.owner_user_id == owner_user_id)
        )
    ).all()
    for src_id, comp_id in sc_rows:
        comp_node = f"company:{comp_id}"
        node_weights[comp_node] += 1
        if src_id is not None:
            src_node = f"source:{src_id}"
            node_weights[src_node] += 1
            edge_weights[(src_node, comp_node, "mentions")] += 1

    st_rows = (
        await db.execute(
            select(Signal.source_id, SignalTheme.theme_id)
            .join(SignalTheme, SignalTheme.signal_id == Signal.id)
            .where(Signal.owner_user_id == owner_user_id)
        )
    ).all()
    for src_id, theme_id in st_rows:
        th_node = f"theme:{theme_id}"
        node_weights[th_node] += 1
        if src_id is not None:
            src_node = f"source:{src_id}"
            node_weights[src_node] += 1
            edge_weights[(src_node, th_node, "discusses")] += 1

    ct_rows = (
        await db.execute(
            select(SignalCompany.company_id, SignalTheme.theme_id)
            .join(Signal, Signal.id == SignalCompany.signal_id)
            .join(SignalTheme, SignalTheme.signal_id == Signal.id)
            .where(Signal.owner_user_id == owner_user_id)
        )
    ).all()
    for comp_id, theme_id in ct_rows:
        edge_weights[(f"company:{comp_id}", f"theme:{theme_id}", "in_theme")] += 1

    for thesis in theses:
        t_node = f"thesis:{thesis.id}"
        node_weights[t_node] += 1
        if thesis.company_id is not None:
            edge_weights[(t_node, f"company:{thesis.company_id}", "targets")] += 1
        if thesis.theme_id is not None:
            edge_weights[(t_node, f"theme:{thesis.theme_id}", "targets")] += 1

    nodes: list[GraphNodeResponse] = []
    for s in sources:
        nid = f"source:{s.id}"
        nodes.append(
            GraphNodeResponse(
                id=nid,
                entity_id=s.id,
                label=f"@{s.name}",
                category="source",
                weight=max(1, node_weights[nid]),
            )
        )
    for c in companies:
        nid = f"company:{c.id}"
        nodes.append(
            GraphNodeResponse(
                id=nid,
                entity_id=c.id,
                label=c.name,
                category="company",
                weight=max(1, node_weights[nid]),
            )
        )
    for th in themes:
        nid = f"theme:{th.id}"
        nodes.append(
            GraphNodeResponse(
                id=nid,
                entity_id=th.id,
                label=f"#{th.name}",
                category="theme",
                weight=max(1, node_weights[nid]),
            )
        )
    for thesis in theses:
        nid = f"thesis:{thesis.id}"
        nodes.append(
            GraphNodeResponse(
                id=nid,
                entity_id=thesis.id,
                label=thesis.title,
                category="thesis",
                weight=max(1, node_weights[nid]),
            )
        )

    valid_ids = {n.id for n in nodes}
    edges = [
        GraphEdgeResponse(source=src, target=dst, weight=w, relation=rel)
        for (src, dst, rel), w in sorted(edge_weights.items())
        if src in valid_ids and dst in valid_ids
    ]
    return EntityGraphResponse(nodes=nodes, edges=edges)
