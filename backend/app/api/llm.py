from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_deepseek_client,
    get_embedding_provider,
    require_full_session,
)
from app.api.limiter import limiter
from app.core.config import Settings, get_settings
from app.core.crypto import decrypt_secret, llm_key_aad
from app.core.db import get_db
from app.ml.embeddings import EmbeddingProvider
from app.models.tables import (
    Company,
    Signal,
    SignalCompany,
    SignalTheme,
    Source,
    Theme,
    Thesis,
    ThesisSignal,
    UserLLMKey,
)
from app.schemas.llm import (
    CitedSignalSummaryResponse,
    DraftExtractRequest,
    DraftExtractResponse,
    SynthesizeRequest,
    SynthesizeResponse,
)
from app.services.deepseek import (
    DeepSeekClient,
    DeepSeekError,
    get_extract_system_prompt,
    get_synthesis_system_prompt,
    parse_extract_output,
    verify_synthesis_output,
)
from app.services.intel import hybrid_search_signals

router = APIRouter(prefix="/api/v1/llm", tags=["llm"])

_PROVIDER = "deepseek"


async def _load_user_deepseek_key(
    db: AsyncSession, *, user_id: UUID, settings: Settings
) -> str:
    row = await db.scalar(
        select(UserLLMKey).where(
            UserLLMKey.user_id == user_id,
            UserLLMKey.provider == _PROVIDER,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Configure a DeepSeek API key in Settings first",
        )
    if not row.llm_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="DeepSeek analysis is disabled in your Settings",
        )
    return decrypt_secret(
        row.ciphertext,
        row.nonce,
        llm_key_aad(user_id, _PROVIDER),
        settings.master_key_bytes,
    )


@router.post("/extract-draft", response_model=DraftExtractResponse)
@limiter.limit("20/minute")
async def extract_draft(
    request: Request,
    payload: DraftExtractRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    llm_client: DeepSeekClient = Depends(get_deepseek_client),
    settings: Settings = Depends(get_settings),
) -> DraftExtractResponse:
    if payload.local_only:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Signals marked local_only are never sent to external LLM APIs",
        )

    api_key = await _load_user_deepseek_key(db, user_id=ctx.user.id, settings=settings)

    try:
        raw = await llm_client.complete_json(
            api_key=api_key,
            model=settings.deepseek_model,
            system_prompt=get_extract_system_prompt(),
            user_prompt=payload.raw_text,
            max_tokens=500,
        )
    except DeepSeekError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    parsed = parse_extract_output(raw, fallback_text=payload.raw_text)
    return DraftExtractResponse(
        summary_claim=parsed.summary_claim,
        suggested_source=parsed.suggested_source,
        suggested_vantage=parsed.suggested_vantage,
        suggested_claim_type=parsed.suggested_claim_type,
        suggested_reference_period=parsed.suggested_reference_period,
        suggested_companies=parsed.suggested_companies,
        suggested_themes=parsed.suggested_themes,
        model_used=settings.deepseek_model,
    )


@router.post("/synthesize", response_model=SynthesizeResponse)
@limiter.limit("10/minute")
async def synthesize_signals(
    request: Request,
    payload: SynthesizeRequest,
    ctx: AuthContext = Depends(require_full_session),
    db: AsyncSession = Depends(get_db),
    llm_client: DeepSeekClient = Depends(get_deepseek_client),
    embed_provider: EmbeddingProvider = Depends(get_embedding_provider),
    settings: Settings = Depends(get_settings),
) -> SynthesizeResponse:
    api_key = await _load_user_deepseek_key(db, user_id=ctx.user.id, settings=settings)

    # Verify tenant ownership on any scoped entity before querying signals.
    if payload.company_id is not None:
        exists = await db.scalar(
            select(Company.id).where(
                Company.id == payload.company_id, Company.owner_user_id == ctx.user.id
            )
        )
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    if payload.theme_id is not None:
        exists = await db.scalar(
            select(Theme.id).where(
                Theme.id == payload.theme_id, Theme.owner_user_id == ctx.user.id
            )
        )
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Theme not found")
    if payload.source_id is not None:
        exists = await db.scalar(
            select(Source.id).where(
                Source.id == payload.source_id, Source.owner_user_id == ctx.user.id
            )
        )
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    if payload.thesis_id is not None:
        exists = await db.scalar(
            select(Thesis.id).where(
                Thesis.id == payload.thesis_id, Thesis.owner_user_id == ctx.user.id
            )
        )
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thesis not found")

    cutoff = datetime.now(UTC) - timedelta(days=payload.days) if payload.days is not None else None

    if payload.question and payload.thesis_id is None:
        hits = await hybrid_search_signals(
            db,
            owner_user_id=ctx.user.id,
            provider=embed_provider,
            query=payload.question,
            company_id=payload.company_id,
            theme_id=payload.theme_id,
            source_id=payload.source_id,
            date_from=cutoff,
            limit=payload.max_signals,
        )
        excluded_local = sum(1 for h in hits if h.signal.local_only)
        candidate_ids = [h.signal.id for h in hits if not h.signal.local_only]
        signals: list[Signal] = []
        if candidate_ids:
            fetched = list(
                await db.scalars(
                    select(Signal).where(
                        Signal.owner_user_id == ctx.user.id,
                        Signal.id.in_(candidate_ids),
                        Signal.local_only.is_(False),
                    )
                )
            )
            by_id = {s.id: s for s in fetched}
            signals = [by_id[cid] for cid in candidate_ids if cid in by_id]
    else:
        base = select(Signal).where(Signal.owner_user_id == ctx.user.id)
        if cutoff is not None:
            base = base.where(Signal.occurred_at >= cutoff)
        if payload.source_id is not None:
            base = base.where(Signal.source_id == payload.source_id)
        if payload.company_id is not None:
            base = base.join(SignalCompany, SignalCompany.signal_id == Signal.id).where(
                SignalCompany.company_id == payload.company_id
            )
        if payload.theme_id is not None:
            base = base.join(SignalTheme, SignalTheme.signal_id == Signal.id).where(
                SignalTheme.theme_id == payload.theme_id
            )
        if payload.thesis_id is not None:
            base = base.join(ThesisSignal, ThesisSignal.signal_id == Signal.id).where(
                ThesisSignal.thesis_id == payload.thesis_id
            )

        excluded_count_stmt = select(func.count()).select_from(
            base.where(Signal.local_only.is_(True)).subquery()
        )
        excluded_local = int((await db.scalar(excluded_count_stmt)) or 0)

        signals = list(
            await db.scalars(
                base.where(Signal.local_only.is_(False))
                .order_by(Signal.occurred_at.desc(), Signal.created_at.desc())
                .limit(payload.max_signals)
            )
        )

    if not signals:
        return SynthesizeResponse(
            overview="No eligible (non-local-only) signals found for this scope.",
            key_points=[],
            potential_contradictions=[],
            open_questions=[],
            cited_signals=[],
            analyzed_signal_count=0,
            excluded_local_only_count=excluded_local,
            model_used=settings.deepseek_model,
        )

    source_ids = list({s.source_id for s in signals if s.source_id is not None})
    source_names: dict[UUID, str] = {}
    if source_ids:
        for sid_key, sname in (
            await db.execute(
                select(Source.id, Source.name).where(
                    Source.owner_user_id == ctx.user.id, Source.id.in_(source_ids)
                )
            )
        ).all():
            source_names[sid_key] = sname

    allowed_refs: dict[str, UUID] = {}
    ref_to_summary: dict[str, CitedSignalSummaryResponse] = {}
    prompt_lines: list[str] = []
    if payload.question:
        prompt_lines.append(f"Focus question: {payload.question}\n")

    for idx, sig in enumerate(signals, start=1):
        # Hard defense-in-depth invariant: local_only signals can never be serialized to prompt.
        assert not sig.local_only
        ref = f"S{idx}"
        allowed_refs[ref] = sig.id
        src_name = source_names.get(sig.source_id) if sig.source_id else sig.source_label
        ref_to_summary[ref] = CitedSignalSummaryResponse(
            ref=ref,
            id=sig.id,
            body=sig.body,
            source_name=src_name,
            vantage=sig.vantage,
            claim_type=sig.claim_type,
            reference_period=sig.reference_period,
            occurred_at=sig.occurred_at,
        )
        meta = (
            f"date={sig.occurred_at.date().isoformat()}, "
            f"source={src_name or 'unknown'}, vantage={sig.vantage}, type={sig.claim_type}"
        )
        if sig.reference_period:
            meta += f", period={sig.reference_period}"
        line = f"[{ref}] ({meta}) {sig.body}"
        if sig.ocr_combined_text.strip():
            line += f" | Screenshot OCR: {sig.ocr_combined_text.strip()[:400]}"
        prompt_lines.append(line)

    try:
        raw = await llm_client.complete_json(
            api_key=api_key,
            model=settings.deepseek_model,
            system_prompt=get_synthesis_system_prompt(),
            user_prompt="\n".join(prompt_lines),
            max_tokens=1200,
        )
    except DeepSeekError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    verified = verify_synthesis_output(raw, allowed_refs)
    return SynthesizeResponse(
        overview=verified.overview,
        key_points=verified.key_points,
        potential_contradictions=verified.potential_contradictions,
        open_questions=verified.open_questions,
        cited_signals=[ref_to_summary[ref] for ref in verified.used_refs],
        analyzed_signal_count=len(signals),
        excluded_local_only_count=excluded_local,
        model_used=settings.deepseek_model,
    )
