import threading
from io import BytesIO
from typing import Protocol

import numpy as np
from PIL import Image


class OcrProvider(Protocol):
    def extract_text(self, image_bytes: bytes) -> str: ...


class RapidOcrProvider:
    """Lazy-loaded CPU OCR provider using rapidocr-onnxruntime."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine: object | None = None

    def _get_engine(self) -> object:
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-untyped]

                    self._engine = RapidOCR()
        return self._engine

    def extract_text(self, image_bytes: bytes) -> str:
        with Image.open(BytesIO(image_bytes)) as img:
            arr = np.asarray(img.convert("RGB"))
        engine = self._get_engine()
        result, _ = engine(arr)  # type: ignore[operator]
        if not result:
            return ""
        lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines)
