"""Synthetic frames only. The real camera file does not belong in source control."""

import io
from pathlib import Path

import pytest
from PIL import Image

from app import media


def padded_image():
    frame = Image.new("RGB", (256, 192), "#1f1f1f")
    frame.paste("#0f9bfe", (0, 0, 215, 180))
    frame.putpixel((214, 179), (1, 2, 3))
    return frame


def test_keep_exact_visible_area():
    trimmed = media._trim_heif_padding(padded_image(), (215, 180))
    assert trimmed.size == (215, 180)
    assert trimmed.getpixel((0, 0)) == (15, 155, 254)
    assert trimmed.getpixel((214, 179)) == (1, 2, 3)


@pytest.mark.parametrize("size", [(0, 0), (300, 192), (192, 180), (256, 192), (100, 100)])
def test_unsafe_mismatch_never_crops(size):
    with pytest.raises(ValueError):
        media._trim_heif_padding(padded_image(), size)


def test_reject_real_edge_detail_and_unaligned_frame():
    frame = padded_image()
    frame.paste("orange", (222, 0, 253, 125))
    with pytest.raises(ValueError):
        media._trim_heif_padding(frame, (215, 180))
    with pytest.raises(ValueError):
        media._trim_heif_padding(Image.new("RGB", (230, 180)), (215, 180))


def test_reject_other_errors_and_non_heif_before_fallback(monkeypatch):
    monkeypatch.setattr(media, "run", lambda *a, **kw: pytest.fail("unexpected fallback"))
    with pytest.raises(ValueError, match="Invalid image size"):
        media.padded_heif(Path("sample.jpg"), ValueError("Invalid image size"))
    with pytest.raises(ValueError, match="unrelated"):
        media.padded_heif(Path("sample.HEIF"), ValueError("unrelated"))


def test_recovered_preview_is_bounded_and_does_not_write_source(tmp_path, monkeypatch):
    file = tmp_path / "frame.heic"
    Image.new("RGB", (215, 180), "blue").save(file, format="HEIF")
    original = file.read_bytes()
    original_open = media.Image.open

    def fake_header(input_file, *args, **kwargs):
        item = original_open(input_file, *args, **kwargs)
        if input_file == file:
            item.info["nclx_profile"] = {"transfer_characteristics": 13, "color_primaries": 1}
        return item

    def fail(*args):
        raise ValueError("Invalid input: Invalid image size")

    def render(command, timeout):
        assert "-max_pixels" in command and "-noautorotate" in command
        assert timeout == 25 and command[-1] == "pipe:1"
        data = io.BytesIO()
        padded_image().save(data, "PNG")
        return data.getvalue()

    monkeypatch.setattr(media.Image, "open", fake_header)
    monkeypatch.setattr(media, "_standard_still", fail)
    monkeypatch.setattr(media, "run", render)
    assert media.still_image(file, 80).size == (80, 67)
    assert media.still_image(file).size == (215, 180)
    assert original == file.read_bytes()
