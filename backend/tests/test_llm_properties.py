from uuid import UUID, uuid4

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.deepseek import parse_extract_output, verify_synthesis_output

_VALID_VANTAGES = {"insider", "customer", "investor", "competitor", "hearsay", "self", "other"}
_VALID_CLAIM_TYPES = {"fact", "opinion", "prediction", "rumor", "observation"}


@given(
    valid_count=st.integers(min_value=1, max_value=8),
    raw_refs=st.lists(
        st.one_of(
            st.sampled_from(["S1", "s2", "[S3]", "S99", "INVALID", "", "S0"]),
            st.text(max_size=12),
        ),
        min_size=0,
        max_size=10,
    ),
    statement=st.text(min_size=1, max_size=80),
)
@settings(max_examples=120)
def test_synthesis_verifier_never_emits_hallucinated_citations(
    valid_count: int, raw_refs: list[str], statement: str
) -> None:
    allowed: dict[str, UUID] = {f"S{i}": uuid4() for i in range(1, valid_count + 1)}
    raw = {
        "overview": "Summary",
        "key_points": [
            {"statement": statement, "citations": raw_refs},
            {"statement": "Uncited hallucination", "citations": ["S999"]},
            {"statement": "Empty citations", "citations": []},
        ],
        "potential_contradictions": [
            {"statement": "Conflict", "citations": raw_refs},
        ],
        "open_questions": ["Q1", "Q1", "  ", "Q2"],
    }

    verified = verify_synthesis_output(raw, allowed)
    allowed_ids = set(allowed.values())

    for pt in [*verified.key_points, *verified.potential_contradictions]:
        assert len(pt.citation_refs) >= 1
        assert len(pt.citation_refs) == len(pt.signal_ids)
        assert len(pt.citation_refs) == len(set(pt.citation_refs))
        for ref, sid in zip(pt.citation_refs, pt.signal_ids, strict=True):
            assert ref in allowed
            assert allowed[ref] == sid
            assert sid in allowed_ids

    for ref in verified.used_refs:
        assert ref in allowed

    assert len(verified.open_questions) == len(set(verified.open_questions))


@given(
    vantage=st.text(max_size=24),
    claim_type=st.text(max_size=24),
    companies=st.lists(st.text(max_size=40), max_size=10),
    themes=st.lists(st.text(max_size=40), max_size=10),
)
@settings(max_examples=80)
def test_extract_parser_always_returns_valid_enums_and_bounded_lists(
    vantage: str, claim_type: str, companies: list[str], themes: list[str]
) -> None:
    parsed = parse_extract_output(
        {
            "summary_claim": "",
            "suggested_vantage": vantage,
            "suggested_claim_type": claim_type,
            "suggested_companies": companies,
            "suggested_themes": themes,
        },
        fallback_text="Fallback raw note",
    )
    assert parsed.summary_claim == "Fallback raw note"
    assert parsed.suggested_vantage in _VALID_VANTAGES
    assert parsed.suggested_claim_type in _VALID_CLAIM_TYPES
    assert len(parsed.suggested_companies) <= 5
    assert len(parsed.suggested_themes) <= 5
