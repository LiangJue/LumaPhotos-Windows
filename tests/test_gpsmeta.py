"""Only synthetic images are used to check this import and metadata path."""

import json
import struct
from pathlib import Path

import piexif
import pytest
from PIL import Image

from app import gpsmeta, places
from app.db import connect
from app.media import run
from app.metadata import entry, extract
from scripts.place_samples import fixture, gps
from tests.test_places import index, settled
from tests.test_unified import open_lib


@pytest.mark.parametrize("ext", ["jpg", "heic", "webp", "png"])
def test_import_reuses_metadata_in_memory_without_extra_image_content_reads(ext, tmp_path, monkeypatch):
    folder = tmp_path / "photos"
    folder.mkdir()
    p = folder / ("camera." + ext)
    fixture(p, "2025:02:06 17:19:04", (36.67, 117.012))
    lib = open_lib(tmp_path, folder)
    assert not lib.places.snapshot(1)["checked"]
    assert lib.places.buffer and len(lib.places.buffer._raw) == 1
    with connect(lib.db) as db:
        fields = json.loads(db.execute("SELECT meta FROM files").fetchone()[0])
        assert all(key not in fields for key in ("lat", "lon", "gps", "location", "_packet"))
        assert len(fields["metaSpan"]) == 2
        assert db.execute("SELECT count(*) FROM places_v1").fetchone() == (0,)
    raw = Path.open

    def unchanged(path, *args, **kwargs):
        if path == p:
            pytest.fail("an already available header must not reopen the original")
        return raw(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", unchanged)
    lib.places.enter(1)
    settled(lib)
    points = lib.places.snapshot(1)["points"]
    assert len(points) == 1
    assert abs(points[0]["lat"] - 36.67) < 0.0001 and abs(points[0]["lon"] - 117.012) < 0.0001
    assert lib.places.buffer is None
    monkeypatch.undo()
    lib.places.clear(1, False)
    assert not lib.places.snapshot(1)["enabled"]
    # Activating again reads a bounded range and has the same answer.
    assert index(lib)["points"] == points


def test_no_bytes_after_clear_or_from_other_source(tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    fixture(folder / "one.jpg", "2026:01:01 16:30:00", (31.21, 121.43))
    lib = open_lib(tmp_path, folder)
    assert lib.places.buffer
    lib.places.clear(1, False)
    assert lib.places.buffer is None
    fixture(folder / "two.jpg", "2026:01:02 16:30:00", (31.21, 121.44))
    lib = open_lib(tmp_path, folder)
    assert lib.places.buffer is None
    lib.places.enter(1)
    assert not lib.places.active and not lib.places.snapshot(1)["checked"]
    assert index(lib)["checked"] == 2


def test_movie_index_reuses_tags_and_legacy_and_fresh_answers_are_equal(tmp_path, monkeypatch):
    root = tmp_path / "video"
    root.mkdir()
    path = root / "shot.MOV"
    run(
        [
            "-i",
            Path("demo/花开.MOV"),
            "-map",
            "0:v",
            "-map_metadata",
            "-1",
            "-c",
            "copy",
            "-movflags",
            "use_metadata_tags",
            "-metadata",
            "com.apple.quicktime.location.ISO6709=+36.674+117.010+0.0/",
            path,
        ]
    )
    lib = open_lib(tmp_path, root)
    val = next(iter(lib.items.values()))
    assert "metaSpan" in val["_clip"]
    assert "36.674" not in json.dumps(val["_file"]["metaSpan"])
    monkeypatch.setattr(places, "read_movie", lambda *_a, **_kw: pytest.fail("must not parse entire movie"))
    cached = index(lib)["points"]
    assert cached[0]["lat"] == 36.674
    lib.places.clear(1, False)
    assert index(lib)["points"] == cached
    monkeypatch.undo()
    lib.places.clear(1, False)
    val["_clip"].pop("metaSpan")
    assert index(lib)["points"] == cached


def test_late_png_chunk_not_misclassified_no_pixel_decode(tmp_path, monkeypatch):
    p = tmp_path / "photo.png"
    img = Image.effect_noise((460, 380), 64)
    img.save(p, exif=piexif.dump({"GPS": gps(-15.1, 44.28)}))
    raw = p.read_bytes()
    at = raw.index(b"eXIf") - 4
    size = struct.unpack_from(">I", raw, at)[0] + 12
    block = raw[at : at + size]
    body = raw[:at] + raw[at + size :]
    p.write_bytes(body[:-12] + block + body[-12:])
    meta = extract(p, p.stat())
    assert not meta.get("metaSpan")
    monkeypatch.setattr(Image, "open", lambda *_args, **kw: pytest.fail("must not decode image pixels"))
    tags = gpsmeta.photo_gps(entry(p, p.stat(), meta))
    assert tags[1] == b"S" and tags[3] == b"E"
    assert tags[2][:2] == (15, 6)


def test_bounded_packets_invalid_spans_and_changed_images(tmp_path):
    p = tmp_path / "a.jpg"
    fixture(p, "2025:01:20 19:00:00", (22.3, 113.92))
    buf = gpsmeta.HeaderBuffer()
    st = p.stat()
    headers = extract(p, st, buffer=buf)
    a = entry(p, st, headers)
    assert "_packet" in buf.attach({"_file": a, "_clip": None})["_file"]
    a["stamp"] += 1
    assert "_packet" not in buf.attach({"_file": a, "_clip": None})["_file"]
    for span in (None, [-1, 0], [1, 2**48], [False, True], [10, -1], ["22", 42], {}, [23]):
        assert gpsmeta.saved_span({**a, "metaSpan": span}, 4096) is None
    assert gpsmeta.compact(b"II*\0\xff\xff\xfe\xff") is None
    assert not gpsmeta.unpack(b"I" + bytes(50))
    buf.LIMIT = 1
    buf.put(tmp_path / "b", st, b"A" * 47)
    assert len(buf._raw) == 1
