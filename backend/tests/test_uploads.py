from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from hypothesis import given, settings
from hypothesis import strategies as st
from PIL import Image

from app.services.uploads import read_upload_bounded, sanitize_image


def make_jpeg_with_exif_gps() -> bytes:
    img = Image.new("RGB", (64, 48), color=(40, 120, 200))
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMake"
    exif[0x0110] = "SecretCameraModel"
    exif[0x8825] = {1: "N", 2: (37.0, 46.0, 0.0)}
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def test_sanitize_strips_exif_and_preserves_image() -> None:
    raw = make_jpeg_with_exif_gps()
    with Image.open(BytesIO(raw)) as original:
        assert len(original.getexif()) > 0

    sanitized = sanitize_image(raw)
    assert sanitized.media_type == "image/jpeg"
    assert sanitized.ext == "jpg"
    assert (sanitized.width, sanitized.height) == (64, 48)
    assert b"SecretCameraMake" not in sanitized.data

    with Image.open(BytesIO(sanitized.data)) as cleaned:
        assert len(cleaned.getexif()) == 0


@pytest.mark.parametrize("fmt,expected_mime", [("PNG", "image/png"), ("WEBP", "image/webp")])
def test_sanitize_allows_png_and_webp(fmt: str, expected_mime: str) -> None:
    img = Image.new("RGBA", (32, 24), color=(10, 20, 30, 255))
    buf = BytesIO()
    img.save(buf, format=fmt)
    sanitized = sanitize_image(buf.getvalue())
    assert sanitized.media_type == expected_mime
    assert (sanitized.width, sanitized.height) == (32, 24)


def test_sanitize_rejects_svg_and_gif() -> None:
    with pytest.raises(HTTPException) as svg_exc:
        sanitize_image(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    assert svg_exc.value.status_code == 400

    gif = BytesIO()
    Image.new("RGB", (8, 8)).save(gif, format="GIF")
    with pytest.raises(HTTPException) as gif_exc:
        sanitize_image(gif.getvalue())
    assert gif_exc.value.status_code == 400


@given(payload=st.binary(min_size=1, max_size=512))
@settings(max_examples=75)
def test_sanitize_rejects_arbitrary_non_images(payload: bytes) -> None:
    with pytest.raises(HTTPException) as exc:
        sanitize_image(payload)
    assert exc.value.status_code == 400


async def test_read_upload_bounded_rejects_oversized_and_empty() -> None:
    oversized = UploadFile(file=BytesIO(b"x" * 2048), filename="big.jpg")
    with pytest.raises(HTTPException) as exc:
        await read_upload_bounded(oversized, max_bytes=1024)
    assert exc.value.status_code == 413

    empty = UploadFile(file=BytesIO(b""), filename="empty.jpg")
    with pytest.raises(HTTPException) as empty_exc:
        await read_upload_bounded(empty, max_bytes=1024)
    assert empty_exc.value.status_code == 400
