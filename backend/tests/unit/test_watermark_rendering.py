"""
Tests for the watermark rendering helpers (P3-02 Turn 2).

We don't mock Pillow — ``_stamp_image`` is a pure function (bytes in,
bytes out) and exercising it end-to-end is both cheaper and more
informative than mocking PIL. The Celery orchestration layer is
covered separately; this file pins the rendering behaviour.
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

import pytest
from PIL import Image

from app.tasks.watermark_tasks import _derive_watermark_key, _stamp_image


def _make_png(size: tuple[int, int] = (640, 480), colour=(200, 180, 160)) -> bytes:
    """Build a small RGB PNG in memory — one dependency-free fixture for
    every rendering test."""
    img = Image.new("RGB", size, colour)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestDeriveWatermarkKey:
    def test_preserves_directory_structure(self):
        assert _derive_watermark_key(
            "clinical/b1/e1/abc123.png"
        ) == "clinical/b1/e1/abc123.wm.jpg"

    def test_handles_missing_extension(self):
        assert _derive_watermark_key(
            "clinical/b1/e1/photo"
        ) == "clinical/b1/e1/photo.wm.jpg"

    @pytest.mark.parametrize("ext", ["jpg", "jpeg", "png", "webp"])
    def test_always_outputs_jpg(self, ext: str):
        result = _derive_watermark_key(f"photo.{ext}")
        assert result.endswith(".wm.jpg")

    def test_keeps_dot_separator_in_stem(self):
        # A filename like 'hello.world.png' should keep the double-dot
        # in the stem so we don't lose the user's original naming.
        assert _derive_watermark_key(
            "hello.world.png"
        ) == "hello.world.wm.jpg"


class TestStampImage:
    @pytest.fixture
    def sample_png(self) -> bytes:
        return _make_png()

    @pytest.fixture
    def taken_at(self) -> datetime:
        return datetime(2026, 4, 20, 14, 30, tzinfo=timezone.utc)

    def test_output_is_jpeg(self, sample_png: bytes, taken_at: datetime):
        out = _stamp_image(
            sample_png,
            clinic_name    = "HASTA Kochi",
            hac_code       = "HAC-2026-0001",
            photo_id_short = "A1B2C3D4",
            taken_at       = taken_at,
        )
        assert out[:3] == b"\xff\xd8\xff"   # JPEG SOI marker

    def test_output_preserves_dimensions(self, sample_png: bytes, taken_at: datetime):
        out = _stamp_image(
            sample_png,
            clinic_name="HASTA", hac_code="X", photo_id_short="ABCD1234",
            taken_at=taken_at,
        )
        with Image.open(io.BytesIO(out)) as img:
            assert img.size == (640, 480)
            assert img.mode == "RGB"

    def test_handles_rgba_png_source(self, taken_at: datetime):
        # Uploads from mobile devices often carry an alpha channel.
        rgba = Image.new("RGBA", (400, 400), (100, 100, 200, 128))
        buf  = io.BytesIO()
        rgba.save(buf, format="PNG")

        out = _stamp_image(
            buf.getvalue(),
            clinic_name="HASTA", hac_code="X", photo_id_short="ABCD1234",
            taken_at=taken_at,
        )
        with Image.open(io.BytesIO(out)) as img:
            assert img.mode == "RGB"   # flattened cleanly

    def test_is_deterministic_for_same_input(self, sample_png: bytes, taken_at: datetime):
        # Deterministic output is a useful property for the
        # retrofit-then-diff workflow Ops might run. If Pillow's JPEG
        # encoder ever changes and this breaks, the assertion tells us
        # immediately rather than on a mystery Ops ticket.
        a = _stamp_image(sample_png, clinic_name="H", hac_code="X",
                         photo_id_short="ABCD1234", taken_at=taken_at)
        b = _stamp_image(sample_png, clinic_name="H", hac_code="X",
                         photo_id_short="ABCD1234", taken_at=taken_at)
        assert a == b

    def test_scales_font_with_image_size(self, taken_at: datetime):
        # A 4K-ish photo and a 400x300 preview should both produce
        # legible output. We can't easily assert "legible", but we can
        # assert the call succeeds on both and the output is a valid
        # JPEG of the expected dimensions.
        big = _make_png(size=(3840, 2160))
        sm  = _make_png(size=(400, 300))

        for src, expected in [(big, (3840, 2160)), (sm, (400, 300))]:
            out = _stamp_image(
                src, clinic_name="HASTA Mumbai Andheri",
                hac_code="HAC-2026-99999",
                photo_id_short="ABCD1234", taken_at=taken_at,
            )
            with Image.open(io.BytesIO(out)) as img:
                assert img.size == expected

    def test_survives_tiny_image(self, taken_at: datetime):
        # Edge case: a 32x32 photo. The watermark footer won't fit
        # inside the image, but the function must not raise — it's
        # OK for the watermark to overflow or clip at this size; the
        # test just pins "doesn't crash on degenerate input".
        tiny = _make_png(size=(32, 32))
        out = _stamp_image(
            tiny, clinic_name="H", hac_code="X",
            photo_id_short="ABCD1234", taken_at=taken_at,
        )
        with Image.open(io.BytesIO(out)) as img:
            assert img.size == (32, 32)
