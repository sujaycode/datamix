import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import AttachmentStorage
from app.ml.embeddings import EmbeddingProvider, compose_signal_text
from app.ml.ocr import OcrProvider
from app.ml.ranking import rrf_fuse
from app.models.tables import (
    Attachment,
    Company,
    Signal,
    SignalCompany,
    SignalOutcome,
    SignalTheme,
    Source,
    Theme,
)
from app.schemas.entities import EntityRef
from app.schemas.signals import (
    AttachmentResponse,
    RelatedSignalResponse,
    SearchHitResponse,
    SignalOutcomeResponse,
    SignalResponse,
)

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_entity_name(name: str) -> str:
    cleaned = _WHITESPACE_RE.sub(" ", name.strip().lstrip("@")).strip()
    return cleaned.lower()


def serialize_attachment(row: Attachment) -> AttachmentResponse:
    return AttachmentResponse(
        id=row.id,
        signal_id=row.signal_id,
        media_type=row.media_type,
        size_bytes=row.size_bytes,
        width=row.width,
        height=row.height,
        ocr_status=row.ocr_status,
        ocr_text=row.ocr_text,
        ocr_error=row.ocr_error,
        created_at=row.created_at,
    )


async def resolve_source_for_signal(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    source_id: UUID | None,
    source_label: str | None,
    vantage: str,
    now: datetime,
) -> tuple[Source | None, str | None, str]:
    if source_id is not None:
        source = await db.scalar(
            select(Source).where(Source.id == source_id, Source.owner_user_id == owner_user_id)
        )
        if source is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
        effective_vantage = source.default_vantage if vantage == "other" else vantage
        return source, source_label or source.name, effective_vantage

    if source_label:
        norm = normalize_entity_name(source_label)
        if norm:
            existing = await db.scalar(
                select(Source).where(
                    Source.owner_user_id == owner_user_id,
                    Source.normalized_name == norm,
                )
            )
            if existing is not None:
                effective_vantage = existing.default_vantage if vantage == "other" else vantage
                return existing, source_label, effective_vantage
            clean_display = source_label.strip().lstrip("@").strip() or source_label.strip()
            created = Source(
                id=uuid4(),
                owner_user_id=owner_user_id,
                name=clean_display[:120],
                normalized_name=norm[:120],
                kind="person",
                default_vantage=vantage,
                bio=None,
                external_links={},
                created_at=now,
                updated_at=now,
            )
            db.add(created)
            await db.flush()
            return created, source_label, vantage

    return None, source_label, vantage


async def resolve_companies_for_signal(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    company_ids: Sequence[UUID],
    company_names: Sequence[str],
    now: datetime,
) -> list[Company]:
    resolved: dict[UUID, Company] = {}
    unique_ids = list(dict.fromkeys(company_ids))
    if unique_ids:
        rows = list(
            await db.scalars(
                select(Company).where(
                    Company.owner_user_id == owner_user_id,
                    Company.id.in_(unique_ids),
                )
            )
        )
        if len(rows) != len(unique_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="One or more companies not found"
            )
        for row in rows:
            resolved[row.id] = row

    for raw_name in company_names:
        norm = normalize_entity_name(raw_name)
        if not norm:
            continue
        existing = await db.scalar(
            select(Company).where(
                Company.owner_user_id == owner_user_id,
                Company.normalized_name == norm,
            )
        )
        if existing is not None:
            resolved[existing.id] = existing
        else:
            clean = _WHITESPACE_RE.sub(" ", raw_name.strip())[:120]
            created = Company(
                id=uuid4(),
                owner_user_id=owner_user_id,
                name=clean,
                normalized_name=norm[:120],
                created_at=now,
                updated_at=now,
            )
            db.add(created)
            await db.flush()
            resolved[created.id] = created

    return list(resolved.values())


async def resolve_themes_for_signal(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    theme_ids: Sequence[UUID],
    theme_names: Sequence[str],
    now: datetime,
) -> list[Theme]:
    resolved: dict[UUID, Theme] = {}
    unique_ids = list(dict.fromkeys(theme_ids))
    if unique_ids:
        rows = list(
            await db.scalars(
                select(Theme).where(
                    Theme.owner_user_id == owner_user_id,
                    Theme.id.in_(unique_ids),
                )
            )
        )
        if len(rows) != len(unique_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="One or more themes not found"
            )
        for row in rows:
            resolved[row.id] = row

    for raw_name in theme_names:
        norm = normalize_entity_name(raw_name)
        if not norm:
            continue
        existing = await db.scalar(
            select(Theme).where(
                Theme.owner_user_id == owner_user_id,
                Theme.normalized_name == norm,
            )
        )
        if existing is not None:
            resolved[existing.id] = existing
        else:
            clean = _WHITESPACE_RE.sub(" ", raw_name.strip())[:120]
            created = Theme(
                id=uuid4(),
                owner_user_id=owner_user_id,
                name=clean,
                normalized_name=norm[:120],
                created_at=now,
                updated_at=now,
            )
            db.add(created)
            await db.flush()
            resolved[created.id] = created

    return list(resolved.values())


async def hydrate_signals(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    signals: Sequence[Signal],
    related_by_id: dict[UUID, list[RelatedSignalResponse]] | None = None,
) -> list[SignalResponse]:
    if not signals:
        return []

    signal_ids = [s.id for s in signals]
    source_ids = list({s.source_id for s in signals if s.source_id is not None})

    attachments = list(
        await db.scalars(
            select(Attachment)
            .where(
                Attachment.owner_user_id == owner_user_id,
                Attachment.signal_id.in_(signal_ids),
            )
            .order_by(Attachment.created_at.asc())
        )
    )
    att_by_signal: dict[UUID, list[Attachment]] = {sid: [] for sid in signal_ids}
    for att in attachments:
        att_by_signal[att.signal_id].append(att)

    sources_by_id: dict[UUID, Source] = {}
    if source_ids:
        for src in await db.scalars(
            select(Source).where(
                Source.owner_user_id == owner_user_id, Source.id.in_(source_ids)
            )
        ):
            sources_by_id[src.id] = src

    comp_rows = (
        await db.execute(
            select(SignalCompany.signal_id, Company.id, Company.name)
            .join(Company, Company.id == SignalCompany.company_id)
            .where(
                SignalCompany.signal_id.in_(signal_ids),
                Company.owner_user_id == owner_user_id,
            )
            .order_by(Company.name.asc())
        )
    ).all()
    comps_by_signal: dict[UUID, list[EntityRef]] = {sid: [] for sid in signal_ids}
    for sig_id, cid, cname in comp_rows:
        comps_by_signal[sig_id].append(EntityRef(id=cid, name=cname))

    theme_rows = (
        await db.execute(
            select(SignalTheme.signal_id, Theme.id, Theme.name)
            .join(Theme, Theme.id == SignalTheme.theme_id)
            .where(
                SignalTheme.signal_id.in_(signal_ids),
                Theme.owner_user_id == owner_user_id,
            )
            .order_by(Theme.name.asc())
        )
    ).all()
    themes_by_signal: dict[UUID, list[EntityRef]] = {sid: [] for sid in signal_ids}
    for sig_id, tid, tname in theme_rows:
        themes_by_signal[sig_id].append(EntityRef(id=tid, name=tname))

    outcomes_by_signal: dict[UUID, SignalOutcome] = {}
    for outcome in await db.scalars(
        select(SignalOutcome).where(
            SignalOutcome.owner_user_id == owner_user_id,
            SignalOutcome.signal_id.in_(signal_ids),
        )
    ):
        outcomes_by_signal[outcome.signal_id] = outcome

    results: list[SignalResponse] = []
    for sig in signals:
        src_obj = sources_by_id.get(sig.source_id) if sig.source_id else None
        out_obj = outcomes_by_signal.get(sig.id)
        results.append(
            SignalResponse(
                id=sig.id,
                body=sig.body,
                source_label=sig.source_label,
                source=EntityRef(id=src_obj.id, name=src_obj.name) if src_obj else None,
                vantage=sig.vantage,
                claim_type=sig.claim_type,
                reference_period=sig.reference_period,
                companies=comps_by_signal[sig.id],
                themes=themes_by_signal[sig.id],
                outcome=(
                    SignalOutcomeResponse(
                        verdict=out_obj.verdict,
                        notes=out_obj.notes,
                        resolved_at=out_obj.resolved_at,
                        updated_at=out_obj.updated_at,
                    )
                    if out_obj
                    else None
                ),
                local_only=sig.local_only,
                occurred_at=sig.occurred_at,
                created_at=sig.created_at,
                updated_at=sig.updated_at,
                attachments=[serialize_attachment(a) for a in att_by_signal[sig.id]],
                related_signals=(related_by_id or {}).get(sig.id, []),
            )
        )
    return results


async def compute_and_set_signal_embedding(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    signal: Signal,
    provider: EmbeddingProvider,
) -> None:
    source_name: str | None = signal.source_label
    if signal.source_id is not None:
        src = await db.scalar(
            select(Source.name).where(
                Source.id == signal.source_id, Source.owner_user_id == owner_user_id
            )
        )
        if src:
            source_name = src

    company_names = list(
        await db.scalars(
            select(Company.name)
            .join(SignalCompany, SignalCompany.company_id == Company.id)
            .where(
                SignalCompany.signal_id == signal.id,
                Company.owner_user_id == owner_user_id,
            )
        )
    )
    theme_names = list(
        await db.scalars(
            select(Theme.name)
            .join(SignalTheme, SignalTheme.theme_id == Theme.id)
            .where(
                SignalTheme.signal_id == signal.id,
                Theme.owner_user_id == owner_user_id,
            )
        )
    )

    text = compose_signal_text(
        body=signal.body,
        source_name=source_name,
        company_names=company_names,
        theme_names=theme_names,
        reference_period=signal.reference_period,
        ocr_text=signal.ocr_combined_text,
    )
    signal.embedding = provider.embed_text(text)
    signal.embedding_model = provider.model_name


async def find_related_signals(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    signal: Signal,
    limit: int = 5,
    min_cosine: float = 0.25,
) -> list[RelatedSignalResponse]:
    candidate_pool = max(limit * 4, 20)

    vector_ids: list[UUID] = []
    cosine_by_id: dict[UUID, float] = {}
    if signal.embedding is not None:
        distance_expr: Any = Signal.embedding.cosine_distance(signal.embedding)
        vec_rows = (
            await db.execute(
                select(Signal.id, (1.0 - distance_expr).label("sim"))
                .where(
                    Signal.owner_user_id == owner_user_id,
                    Signal.id != signal.id,
                    Signal.embedding.is_not(None),
                )
                .order_by(distance_expr.asc())
                .limit(candidate_pool)
            )
        ).all()
        for row in vec_rows:
            sid: UUID = row[0]
            sim_val = float(row[1])
            if sim_val >= min_cosine:
                vector_ids.append(sid)
                cosine_by_id[sid] = sim_val

    ts_query = func.plainto_tsquery("english", signal.body[:500])
    lex_rank = func.ts_rank_cd(Signal.search_tsv, ts_query)
    lex_rows = list(
        await db.scalars(
            select(Signal.id)
            .where(
                Signal.owner_user_id == owner_user_id,
                Signal.id != signal.id,
                Signal.search_tsv.op("@@")(ts_query),
            )
            .order_by(lex_rank.desc())
            .limit(candidate_pool)
        )
    )

    own_company_ids = list(
        await db.scalars(
            select(SignalCompany.company_id).where(SignalCompany.signal_id == signal.id)
        )
    )
    own_theme_ids = list(
        await db.scalars(select(SignalTheme.theme_id).where(SignalTheme.signal_id == signal.id))
    )

    shared_entity_ids: list[UUID] = []
    if own_company_ids or own_theme_ids:
        entity_candidates: list[UUID] = []
        if own_company_ids:
            entity_candidates.extend(
                await db.scalars(
                    select(Signal.id)
                    .join(SignalCompany, SignalCompany.signal_id == Signal.id)
                    .where(
                        Signal.owner_user_id == owner_user_id,
                        Signal.id != signal.id,
                        SignalCompany.company_id.in_(own_company_ids),
                    )
                    .order_by(Signal.occurred_at.desc())
                    .limit(candidate_pool)
                )
            )
        if own_theme_ids:
            entity_candidates.extend(
                await db.scalars(
                    select(Signal.id)
                    .join(SignalTheme, SignalTheme.signal_id == Signal.id)
                    .where(
                        Signal.owner_user_id == owner_user_id,
                        Signal.id != signal.id,
                        SignalTheme.theme_id.in_(own_theme_ids),
                    )
                    .order_by(Signal.occurred_at.desc())
                    .limit(candidate_pool)
                )
            )
        shared_entity_ids = list(dict.fromkeys(entity_candidates))

    rankings = [r for r in (vector_ids, lex_rows, shared_entity_ids) if r]
    if not rankings:
        return []

    fused = rrf_fuse(rankings, k=60)[:limit]
    winner_ids = [doc_id for doc_id, _ in fused]
    score_by_id = dict(fused)

    rows = list(
        await db.scalars(
            select(Signal).where(
                Signal.owner_user_id == owner_user_id, Signal.id.in_(winner_ids)
            )
        )
    )
    by_id = {row.id: row for row in rows}

    src_ids = list({r.source_id for r in rows if r.source_id is not None})
    src_names: dict[UUID, str] = {}
    if src_ids:
        for sid_key, sname in (
            await db.execute(
                select(Source.id, Source.name).where(
                    Source.owner_user_id == owner_user_id, Source.id.in_(src_ids)
                )
            )
        ).all():
            src_names[sid_key] = sname

    shared_comp_map: dict[UUID, list[str]] = {wid: [] for wid in winner_ids}
    if own_company_ids:
        for wid, cname in (
            await db.execute(
                select(SignalCompany.signal_id, Company.name)
                .join(Company, Company.id == SignalCompany.company_id)
                .where(
                    SignalCompany.signal_id.in_(winner_ids),
                    SignalCompany.company_id.in_(own_company_ids),
                    Company.owner_user_id == owner_user_id,
                )
            )
        ).all():
            shared_comp_map[wid].append(cname)

    shared_theme_map: dict[UUID, list[str]] = {wid: [] for wid in winner_ids}
    if own_theme_ids:
        for wid, tname in (
            await db.execute(
                select(SignalTheme.signal_id, Theme.name)
                .join(Theme, Theme.id == SignalTheme.theme_id)
                .where(
                    SignalTheme.signal_id.in_(winner_ids),
                    SignalTheme.theme_id.in_(own_theme_ids),
                    Theme.owner_user_id == owner_user_id,
                )
            )
        ).all():
            shared_theme_map[wid].append(tname)

    output: list[RelatedSignalResponse] = []
    for wid in winner_ids:
        sig = by_id.get(wid)
        if sig is None:
            continue
        output.append(
            RelatedSignalResponse(
                id=sig.id,
                body=sig.body,
                source_label=sig.source_label,
                source_name=src_names.get(sig.source_id) if sig.source_id else None,
                vantage=sig.vantage,
                claim_type=sig.claim_type,
                reference_period=sig.reference_period,
                occurred_at=sig.occurred_at,
                score=score_by_id[wid],
                cosine_similarity=cosine_by_id.get(wid),
                shared_companies=shared_comp_map[wid],
                shared_themes=shared_theme_map[wid],
            )
        )
    return output


def _apply_signal_filters[*Ts](
    stmt: Select[*Ts],
    *,
    owner_user_id: UUID,
    company_id: UUID | None = None,
    theme_id: UUID | None = None,
    source_id: UUID | None = None,
    claim_type: str | None = None,
    vantage: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> Select[*Ts]:
    stmt = stmt.where(Signal.owner_user_id == owner_user_id)
    if source_id is not None:
        stmt = stmt.where(Signal.source_id == source_id)
    if claim_type is not None:
        stmt = stmt.where(Signal.claim_type == claim_type)
    if vantage is not None:
        stmt = stmt.where(Signal.vantage == vantage)
    if date_from is not None:
        stmt = stmt.where(Signal.occurred_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Signal.occurred_at <= date_to)
    if company_id is not None:
        stmt = stmt.join(SignalCompany, SignalCompany.signal_id == Signal.id).where(
            SignalCompany.company_id == company_id
        )
    if theme_id is not None:
        stmt = stmt.join(SignalTheme, SignalTheme.signal_id == Signal.id).where(
            SignalTheme.theme_id == theme_id
        )
    return stmt


async def hybrid_search_signals(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    provider: EmbeddingProvider,
    query: str,
    company_id: UUID | None = None,
    theme_id: UUID | None = None,
    source_id: UUID | None = None,
    claim_type: str | None = None,
    vantage: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 20,
) -> list[SearchHitResponse]:
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    candidate_limit = max(limit * 3, 40)
    query_vec = provider.embed_text(cleaned_query)

    distance_expr: Any = Signal.embedding.cosine_distance(query_vec)
    vec_stmt: Select[Any] = _apply_signal_filters(
        select(Signal.id, (1.0 - distance_expr).label("sim")).where(
            Signal.embedding.is_not(None)
        ),
        owner_user_id=owner_user_id,
        company_id=company_id,
        theme_id=theme_id,
        source_id=source_id,
        claim_type=claim_type,
        vantage=vantage,
        date_from=date_from,
        date_to=date_to,
    ).order_by(distance_expr.asc()).limit(candidate_limit)

    vec_rows = (await db.execute(vec_stmt)).all()
    vector_ids: list[UUID] = []
    cosine_by_id: dict[UUID, float] = {}
    for row in vec_rows:
        sid: UUID = row[0]
        sim_val = float(row[1])
        if sim_val > 0.0:
            vector_ids.append(sid)
            cosine_by_id[sid] = sim_val

    ts_query = func.websearch_to_tsquery("english", cleaned_query)
    lex_rank = func.ts_rank_cd(Signal.search_tsv, ts_query)
    lex_stmt = _apply_signal_filters(
        select(Signal.id).where(Signal.search_tsv.op("@@")(ts_query)),
        owner_user_id=owner_user_id,
        company_id=company_id,
        theme_id=theme_id,
        source_id=source_id,
        claim_type=claim_type,
        vantage=vantage,
        date_from=date_from,
        date_to=date_to,
    ).order_by(lex_rank.desc()).limit(candidate_limit)

    lexical_ids = list(await db.scalars(lex_stmt))

    fused = rrf_fuse([vector_ids, lexical_ids], k=60)[:limit]
    if not fused:
        return []

    vec_rank_map = {sid: idx + 1 for idx, sid in enumerate(vector_ids)}
    lex_rank_map = {sid: idx + 1 for idx, sid in enumerate(lexical_ids)}
    winner_ids = [sid for sid, _ in fused]
    score_map = dict(fused)

    signals = list(
        await db.scalars(
            select(Signal).where(
                Signal.owner_user_id == owner_user_id, Signal.id.in_(winner_ids)
            )
        )
    )
    hydrated = await hydrate_signals(db, owner_user_id=owner_user_id, signals=signals)
    hydrated_by_id = {item.id: item for item in hydrated}

    hits: list[SearchHitResponse] = []
    for sid in winner_ids:
        item = hydrated_by_id.get(sid)
        if item is not None:
            hits.append(
                SearchHitResponse(
                    signal=item,
                    score=score_map[sid],
                    vector_rank=vec_rank_map.get(sid),
                    lexical_rank=lex_rank_map.get(sid),
                    cosine_similarity=cosine_by_id.get(sid),
                )
            )
    return hits


async def refresh_signal_ocr_and_embedding(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    signal_id: UUID,
    embed_provider: EmbeddingProvider,
) -> None:
    signal = await db.scalar(
        select(Signal).where(Signal.id == signal_id, Signal.owner_user_id == owner_user_id)
    )
    if signal is None:
        return
    texts = list(
        await db.scalars(
            select(Attachment.ocr_text)
            .where(
                Attachment.signal_id == signal.id,
                Attachment.owner_user_id == owner_user_id,
                Attachment.ocr_status == "done",
                Attachment.ocr_text.is_not(None),
            )
            .order_by(Attachment.created_at.asc())
        )
    )
    signal.ocr_combined_text = "\n".join(t for t in texts if t and t.strip())
    signal.updated_at = datetime.now(UTC)
    await compute_and_set_signal_embedding(
        db, owner_user_id=owner_user_id, signal=signal, provider=embed_provider
    )


async def process_attachment_ocr(
    db: AsyncSession,
    *,
    storage: AttachmentStorage,
    ocr_provider: OcrProvider,
    embed_provider: EmbeddingProvider,
    attachment_id: UUID,
) -> str:
    attachment = await db.scalar(select(Attachment).where(Attachment.id == attachment_id))
    if attachment is None:
        return "missing"

    try:
        image_bytes = storage.read_bytes(attachment.storage_key)
        extracted = ocr_provider.extract_text(image_bytes)
    except (OSError, ValueError) as exc:
        attachment.ocr_status = "failed"
        attachment.ocr_error = str(exc)[:255]
        await db.commit()
        return "failed"

    attachment.ocr_text = extracted or None
    attachment.ocr_error = None
    attachment.ocr_status = "done"
    await db.flush()

    await refresh_signal_ocr_and_embedding(
        db,
        owner_user_id=attachment.owner_user_id,
        signal_id=attachment.signal_id,
        embed_provider=embed_provider,
    )
    await db.commit()
    return "done"
