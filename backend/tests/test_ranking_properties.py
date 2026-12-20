import math
from uuid import UUID

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.ml.embeddings import l2_normalize
from app.ml.ranking import cosine_similarity, rrf_fuse

_uuid_lists = st.lists(st.lists(st.uuids(), min_size=0, max_size=12), min_size=1, max_size=4)


@given(
    ranked_lists=_uuid_lists,
    k=st.integers(min_value=1, max_value=200),
)
@settings(max_examples=120)
def test_rrf_invariants_bounds_union_ordering_and_symmetry(
    ranked_lists: list[list[UUID]], k: int
) -> None:
    fused = rrf_fuse(ranked_lists, k=k)
    expected_union = {doc_id for lst in ranked_lists for doc_id in lst}
    returned_ids = [doc_id for doc_id, _ in fused]

    assert len(returned_ids) == len(set(returned_ids))
    assert set(returned_ids) == expected_union

    upper_bound = len(ranked_lists) / (k + 1)
    for _, score in fused:
        assert 0.0 < score <= upper_bound + 1e-12

    for idx in range(len(fused) - 1):
        id_a, score_a = fused[idx]
        id_b, score_b = fused[idx + 1]
        assert score_a > score_b or (score_a == score_b and str(id_a) < str(id_b))

    reversed_fused = rrf_fuse(list(reversed(ranked_lists)), k=k)
    assert [doc_id for doc_id, _ in reversed_fused] == returned_ids
    for (_, s1), (_, s2) in zip(fused, reversed_fused, strict=True):
        assert math.isclose(s1, s2, rel_tol=1e-12, abs_tol=1e-12)


@given(
    docs=st.lists(st.uuids(), min_size=3, max_size=10, unique=True),
    k=st.integers(min_value=1, max_value=100),
)
@settings(max_examples=80)
def test_rrf_rank_monotonicity(docs: list[UUID], k: int) -> None:
    target = docs[-1]
    base_scores = dict(rrf_fuse([docs], k=k))
    promoted = [target, *docs[:-1]]
    promoted_scores = dict(rrf_fuse([promoted], k=k))
    assert promoted_scores[target] > base_scores[target]


@given(
    vec=st.lists(
        st.floats(min_value=-1e3, max_value=1e3, allow_nan=False, allow_infinity=False),
        min_size=4,
        max_size=32,
    ),
    scale=st.floats(min_value=0.01, max_value=100.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100)
def test_cosine_and_l2_normalize_invariants(vec: list[float], scale: float) -> None:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm < 1e-9:
        assert l2_normalize([0.0] * len(vec)) == [0.0] * len(vec)
        return

    unit = l2_normalize(vec)
    unit_norm = math.sqrt(sum(v * v for v in unit))
    assert math.isclose(unit_norm, 1.0, rel_tol=1e-6, abs_tol=1e-6)
    assert math.isclose(cosine_similarity(vec, vec), 1.0, rel_tol=1e-6, abs_tol=1e-6)

    scaled = [v * scale for v in vec]
    assert math.isclose(cosine_similarity(vec, scaled), 1.0, rel_tol=1e-6, abs_tol=1e-6)


def test_rrf_rejects_invalid_arguments() -> None:
    with pytest.raises(ValueError):
        rrf_fuse([[]], k=0)
    with pytest.raises(ValueError):
        rrf_fuse([[], []], weights=[1.0])
    with pytest.raises(ValueError):
        rrf_fuse([[]], weights=[0.0])
