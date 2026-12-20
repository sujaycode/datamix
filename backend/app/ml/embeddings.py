import math
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

EMBEDDING_DIM = 384


class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def embed_text(self, text: str) -> list[float]: ...


def l2_normalize(vec: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return [0.0 for _ in vec]
    return [float(v / norm) for v in vec]


def compose_signal_text(
    *,
    body: str,
    source_name: str | None = None,
    company_names: Sequence[str] = (),
    theme_names: Sequence[str] = (),
    reference_period: str | None = None,
    ocr_text: str | None = None,
) -> str:
    parts: list[str] = [body.strip()]
    if source_name:
        parts.append(f"Source: {source_name.strip()}")
    if company_names:
        parts.append(f"Companies: {', '.join(c.strip() for c in company_names if c.strip())}")
    if theme_names:
        parts.append(f"Themes: {', '.join(t.strip() for t in theme_names if t.strip())}")
    if reference_period:
        parts.append(f"Period: {reference_period.strip()}")
    if ocr_text and ocr_text.strip():
        parts.append(f"Screenshot text: {ocr_text.strip()}")
    return "\n".join(parts)


class FastEmbedProvider:
    """Lazy-loaded ONNX CPU embedding provider using fastembed (no PyTorch dependency)."""

    def __init__(self, model_name: str, cache_dir: Path) -> None:
        self._model_name = model_name
        self._cache_dir = cache_dir
        self._lock = threading.Lock()
        self._model: object | None = None

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_model(self) -> object:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    self._cache_dir.mkdir(parents=True, exist_ok=True)
                    self._model = TextEmbedding(
                        model_name=self._model_name,
                        cache_dir=str(self._cache_dir),
                    )
        return self._model

    def embed_text(self, text: str) -> list[float]:
        cleaned = text.strip()
        if not cleaned:
            return [0.0] * EMBEDDING_DIM
        model = self._get_model()
        vec = next(model.embed([cleaned]))  # type: ignore[attr-defined]
        raw = [float(x) for x in vec.tolist()]
        if len(raw) != EMBEDDING_DIM:
            raise ValueError(f"Expected {EMBEDDING_DIM}-dim embedding, got {len(raw)}")
        return l2_normalize(raw)
