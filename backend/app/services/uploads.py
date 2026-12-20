import hashlib
from dataclasses import dataclass
from io import BytesIO

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

_MAX_IMAGE_PIXELS = 25_000_000
_CHUNK_SIZE = 64 * 1024

_ALLOWED_FORMATS: dict[str, tuple[str, str]] = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}

Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS


@dataclass(frozen=True)
class SanitizedImage:
    data: bytes
    media_type: str
    ext: str
    width: int
    height: int
    sha256: str

    @property
    def size_bytes(self) -> int:
        return len(self.data)


async def read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Upload exceeds maximum size of {max_bytes} bytes",
            )
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty upload")
    return b"".join(chunks)


def sanitize_image(raw: bytes) -> SanitizedImage:
    try:
        with Image.open(BytesIO(raw)) as probe:
            fmt = probe.format
            probe.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported or corrupted image file",
        ) from exc

    if fmt not in _ALLOWED_FORMATS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only JPEG, PNG, and WEBP images are allowed",
        )

    media_type, ext = _ALLOWED_FORMATS[fmt]

    try:
        with Image.open(BytesIO(raw)) as img:
            transposed = ImageOps.exif_transpose(img)
            width, height = transposed.size
            if width <= 0 or height <= 0 or width * height > _MAX_IMAGE_PIXELS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Image dimensions exceed safety limits",
                )

            # Re-encode through Pillow without forwarding EXIF/GPS/info chunks.
            clean = transposed.convert("RGB") if fmt == "JPEG" else transposed.copy()
            out = BytesIO()
            if fmt == "JPEG":
                clean.save(out, format="JPEG", quality=90, optimize=True)
            elif fmt == "PNG":
                clean.save(out, format="PNG", optimize=True)
            else:
                clean.save(out, format="WEBP", quality=90)
    except HTTPException:
        raise
    except (Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to process image safely",
        ) from exc

    data = out.getvalue()
    return SanitizedImage(
        data=data,
        media_type=media_type,
        ext=ext,
        width=width,
        height=height,
        sha256=hashlib.sha256(data).hexdigest(),
    )
