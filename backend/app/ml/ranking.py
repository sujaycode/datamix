import math
from collections.abc import Sequence
from uuid import UUID


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        raise ValueError("Vectors must have equal length")
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def rrf_fuse(
    ranked_lists: Sequence[Sequence[UUID]],
    *,
    k: int = 60,
    weights: Sequence[float] | None = None,
) -> list[tuple[UUID, float]]:
    if k <= 0:
        raise ValueError("RRF constant k must be positive")
    effective_weights = (
        [1.0] * len(ranked_lists) if weights is None else [float(w) for w in weights]
    )
    if len(effective_weights) != len(ranked_lists):
        raise ValueError("weights length must match ranked_lists length")
    if any(w <= 0.0 for w in effective_weights):
        raise ValueError("All RRF weights must be strictly positive")

    scores: dict[UUID, float] = {}
    for ranking, weight in zip(ranked_lists, effective_weights, strict=True):
        seen_in_list: set[UUID] = set()
        rank = 0
        for doc_id in ranking:
            if doc_id in seen_in_list:
                continue
            seen_in_list.add(doc_id)
            rank += 1
            scores[doc_id] = scores.get(doc_id, 0.0) + weight / (k + rank)

    return sorted(scores.items(), key=lambda pair: (-pair[1], str(pair[0])))
