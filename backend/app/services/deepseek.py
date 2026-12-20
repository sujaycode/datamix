import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import httpx

from app.schemas.entities import ClaimType, VantageKind
from app.schemas.llm import CitedPointResponse

_VALID_VANTAGES: set[str] = {
    "insider",
    "customer",
    "investor",
    "competitor",
    "hearsay",
    "self",
    "other",
}
_VALID_CLAIM_TYPES: set[str] = {"fact", "opinion", "prediction", "rumor", "observation"}

_EXTRACT_SYSTEM_PROMPT = (
    "You extract structured metadata from a short investing or startup intelligence note. "
    "Return ONLY valid JSON with keys: "
    "summary_claim (string, concise faithful restatement), "
    "suggested_source (string or null, person/publication mentioned as source), "
    "suggested_vantage (one of insider, customer, investor, competitor, hearsay, self, other), "
    "suggested_claim_type (one of fact, opinion, prediction, rumor, observation), "
    "suggested_reference_period (string or null, e.g. 'Q1 2026'), "
    "suggested_companies (array of strings, up to 5), "
    "suggested_themes (array of strings, up to 5). "
    "Never invent credibility scores or facts not in the note."
)

_SYNTHESIS_SYSTEM_PROMPT = (
    "You synthesize a user's private investing/startup signals. "
    "Each signal is labeled [S1], [S2], etc. "
    "Return ONLY valid JSON with keys: "
    "overview (string, 2-4 sentences summarizing evolution and patterns), "
    "key_points (array of {statement: string, citations: array of ref strings like 'S1'}), "
    "potential_contradictions (array of {statement: string, citations: array of ref strings}), "
    "open_questions (array of up to 5 concise diligence questions). "
    "Every key_point and contradiction MUST cite ONLY provided ref IDs (S1..Sn). "
    "Never invent credibility scores or facts outside the provided signals."
)


class DeepSeekError(Exception):
    pass


class DeepSeekClient(Protocol):
    async def complete_json(
        self,
        *,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
    ) -> dict[str, Any]: ...


class HttpDeepSeekClient:
    def __init__(self, base_url: str, timeout_seconds: float = 25.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    async def complete_json(
        self,
        *,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
    ) -> dict[str, Any]:
        url = f"{self._base_url}/chat/completions"
        payload = {
            "model": model,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise DeepSeekError("Could not reach DeepSeek API") from exc

        if resp.status_code in (401, 403):
            raise DeepSeekError("DeepSeek rejected the stored API key")
        if resp.status_code != 200:
            raise DeepSeekError(f"DeepSeek API returned HTTP {resp.status_code}")

        body = resp.json()
        try:
            content = str(body["choices"][0]["message"]["content"])
            parsed = json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise DeepSeekError("DeepSeek returned invalid structured JSON") from exc

        if not isinstance(parsed, dict):
            raise DeepSeekError("DeepSeek response must be a JSON object")
        return parsed


@dataclass(frozen=True)
class ParsedDraftExtract:
    summary_claim: str
    suggested_source: str | None
    suggested_vantage: VantageKind
    suggested_claim_type: ClaimType
    suggested_reference_period: str | None
    suggested_companies: list[str]
    suggested_themes: list[str]


def _clean_str_list(raw: object, *, limit: int = 5) -> list[str]:
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()[:120]
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            out.append(cleaned)
        if len(out) >= limit:
            break
    return out


def parse_extract_output(raw: Mapping[str, Any], *, fallback_text: str) -> ParsedDraftExtract:
    summary = raw.get("summary_claim")
    summary_str = (
        summary.strip()[:2000]
        if isinstance(summary, str) and summary.strip()
        else fallback_text.strip()[:2000]
    )

    src = raw.get("suggested_source")
    source_str = src.strip()[:120] if isinstance(src, str) and src.strip() else None

    vantage_raw = str(raw.get("suggested_vantage", "other")).strip().lower()
    vantage: VantageKind = (
        vantage_raw if vantage_raw in _VALID_VANTAGES else "other"  # type: ignore[assignment]
    )

    ctype_raw = str(raw.get("suggested_claim_type", "observation")).strip().lower()
    claim_type: ClaimType = (
        ctype_raw if ctype_raw in _VALID_CLAIM_TYPES else "observation"  # type: ignore[assignment]
    )

    period = raw.get("suggested_reference_period")
    period_str = period.strip()[:64] if isinstance(period, str) and period.strip() else None

    return ParsedDraftExtract(
        summary_claim=summary_str,
        suggested_source=source_str,
        suggested_vantage=vantage,
        suggested_claim_type=claim_type,
        suggested_reference_period=period_str,
        suggested_companies=_clean_str_list(raw.get("suggested_companies"), limit=5),
        suggested_themes=_clean_str_list(raw.get("suggested_themes"), limit=5),
    )


@dataclass(frozen=True)
class VerifiedSynthesis:
    overview: str
    key_points: list[CitedPointResponse]
    potential_contradictions: list[CitedPointResponse]
    open_questions: list[str]
    used_refs: list[str]


def _verify_points(
    raw_items: object, allowed_refs: Mapping[str, UUID]
) -> tuple[list[CitedPointResponse], list[str]]:
    if not isinstance(raw_items, list):
        return [], []
    points: list[CitedPointResponse] = []
    used_refs: list[str] = []
    for entry in raw_items:
        if not isinstance(entry, Mapping):
            continue
        statement = entry.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            continue
        raw_cits = entry.get("citations")
        valid_refs: list[str] = []
        valid_ids: list[UUID] = []
        if isinstance(raw_cits, Sequence) and not isinstance(raw_cits, (str, bytes)):
            for ref in raw_cits:
                if not isinstance(ref, str):
                    continue
                norm_ref = ref.strip().upper().lstrip("[").rstrip("]")
                if norm_ref in allowed_refs and norm_ref not in valid_refs:
                    valid_refs.append(norm_ref)
                    valid_ids.append(allowed_refs[norm_ref])
                    if norm_ref not in used_refs:
                        used_refs.append(norm_ref)
        # Drop any claim that fails to cite at least one verified input signal.
        if valid_refs:
            points.append(
                CitedPointResponse(
                    statement=statement.strip()[:1000],
                    citation_refs=valid_refs,
                    signal_ids=valid_ids,
                )
            )
    return points, used_refs


def verify_synthesis_output(
    raw: Mapping[str, Any], allowed_refs: Mapping[str, UUID]
) -> VerifiedSynthesis:
    overview_raw = raw.get("overview")
    overview = (
        overview_raw.strip()[:3000]
        if isinstance(overview_raw, str) and overview_raw.strip()
        else "No summary generated."
    )

    key_points, refs_kp = _verify_points(raw.get("key_points"), allowed_refs)
    contradictions, refs_c = _verify_points(raw.get("potential_contradictions"), allowed_refs)
    open_questions = _clean_str_list(raw.get("open_questions"), limit=5)

    combined_refs: list[str] = []
    for ref in [*refs_kp, *refs_c]:
        if ref not in combined_refs:
            combined_refs.append(ref)

    return VerifiedSynthesis(
        overview=overview,
        key_points=key_points,
        potential_contradictions=contradictions,
        open_questions=open_questions,
        used_refs=combined_refs,
    )


def get_extract_system_prompt() -> str:
    return _EXTRACT_SYSTEM_PROMPT


def get_synthesis_system_prompt() -> str:
    return _SYNTHESIS_SYSTEM_PROMPT
