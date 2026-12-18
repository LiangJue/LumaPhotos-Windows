"""Geographic data stays local and opt-in. All coordinates here are invented."""

import gzip
import json
import shutil
import threading
import time
from contextlib import closing
from pathlib import Path

import piexif
import pytest
from PIL import Image

from app import atlas, place_worker, places
from app.catalog import connect, valid_layout
from app.location import capture_location
from app.media import run
from app.server import Desktop
from app.similar import Matcher
from scripts.place_samples import fixture, generate, gps
from tests.test_photos import complete
from tests.test_unified import hashes, open_lib


def settled(lib, timeout=12):
    end = time.monotonic() + timeout
    while lib.places.active and time.monotonic() < end:
        time.sleep(0.01)
    state = lib.places.state(lib.counter)
    assert not state.get("active") and state.get("phase") in ("done", "paused"), state
    return state


def index(lib, mode="remaining"):
    lib.places.start(lib.counter, mode)
    settled(lib)
    return lib.places.snapshot(lib.counter)


def test_no_implicit_geographic_index_no_other_roots_and_no_reread(tmp_path, monkeypatch):
    dirs = generate(tmp_path)
    before = hashes(dirs)
    lib = open_lib(tmp_path, dirs)
    s = lib.places.snapshot(1)
    assert not s["checked"] and s["total"] == 9 and not s["trips"]
    with connect(lib.db) as db:
        assert not db.execute("SELECT 1 FROM places_v1").fetchall()
        assert all("gps" not in json.loads(raw) for (raw,) in db.execute("SELECT meta FROM files"))
    s = index(lib)
    assert len(s["points"]) == 8 and len(s["missing"]) == 1
    assert not s["errors"] and s["checked"] == 9
    assert sum(p["place"] == "济南" for p in s["points"]) == 4
    assert sum(p["time"] is None for p in s["points"]) == 1
    assert all(p["via"] == "photo" for p in s["points"])
    assert all("lat" not in item and "lon" not in item for item in lib.get_items(1))
    monkeypatch.setattr(places, "read_point", lambda _: pytest.fail("must use stored data"))
    other = open_lib(tmp_path, dirs[0])
    assert len(other.places.snapshot(1)["points"]) == 1
    assert not other.places.snapshot(1)["trips"]
    again = open_lib(tmp_path, dirs[::-1])
    assert again.places.snapshot(1)["checked"] == 9 and hashes(dirs) == before
    with pytest.raises(ValueError, match="没有待检查"):
        again.places.start(1, "remaining")
    assert not again.places.active


def test_changed_file_does_not_inherit_prior_location(tmp_path):
    roots = generate(tmp_path)
    lib = open_lib(tmp_path, roots)
    prev = index(lib)
    fixture(roots[0] / "旅行0.jpg", "2023:12:31 22:30:00", (-33.857, 151.215))
    lib.refresh()
    complete(lib)
    snapshot = lib.places.snapshot(lib.counter)
    assert snapshot["checked"] == prev["checked"] - 1
    after = index(lib)
    assert lib.places.work["total"] == 1
    assert sum(p["lat"] < 0 for p in after["points"]) == 1


def test_indexing_reads_heic_and_movie_as_one_live_or_video(tmp_path):
    root = tmp_path / "photos"
    root.mkdir()
    # Plain HEIC, one independent QuickTime movie and a trusted Live Photo.
    with Image.open("demo/花开.HEIC") as src:
        src.thumbnail((256, 256))
        src.save(
            root / "定位.HEIC",
            exif=piexif.dump({"GPS": gps(-33.85, 151.21), "Exif": {36867: b"2026:05:12 10:20:30"}}),
        )
    for suffix in ("HEIC", "MOV"):
        shutil.copy2(Path("demo") / ("入夜." + suffix), root / ("实况." + suffix))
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
            "com.apple.quicktime.location.ISO6709=+49.2821-123.1207+2.50/",
            "-metadata",
            "com.apple.quicktime.creationdate=2026-05-12T10:21:30+0800",
            root / "独立.MOV",
        ]
    )
    lib = open_lib(tmp_path, root)
    base = hashes([root])
    a = index(lib)
    assert a["checked"] == 3 and len(a["points"]) == 2 and len(a["missing"]) == 1, a
    photo = next(p for p in a["points"] if p["via"] == "photo")
    assert photo["lat"] == -33.85 and photo["lon"] == 151.21
    video = next(p for p in a["points"] if p["via"] == "movie")
    assert video["lat"] == 49.2821 and video["lon"] == -123.1207
    assert hashes([root]) == base


def test_unconfirmed_pairs_never_borrow_companion_location_or_time(tmp_path, monkeypatch):
    root = tmp_path / "pair"
    root.mkdir()
    # The two files below intentionally share a basename only.
    fixture(root / "相同.jpg")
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
            "com.apple.quicktime.location.ISO6709=+36.660+117.010/",
            "-metadata",
            "com.apple.quicktime.creationdate=2026-04-01T03:04:05+0800",
            root / "相同.MOV",
        ]
    )
    lib = open_lib(tmp_path, root)
    assert len(lib.items) == 1
    item = next(iter(lib.items.values()))
    assert item["kind"] == "live" and item["status"] == "name"
    assert not index(lib)["points"]
    assert capture_location(item, {}, "+36.660+117.010/") is None
    assert capture_location(item, {1: "N", 2: (30, 0, 0), 3: "E", 4: (112, 0, 0)})["capturedAt"] is None
    lib.change(item["id"], {"accepted": True})
    assert not lib.places.snapshot(1)["checked"]
    result = index(lib)
    assert result["points"][0]["via"] == "movie"
    lib.change(item["id"], {"accepted": False})
    assert not lib.places.snapshot(1)["points"]
    # Even a confirmed pair must prioritize its own photo over the companion.
    lib.change(item["id"], {"accepted": True})
    monkeypatch.setattr(places, "photo_gps", lambda path: {1: "N", 2: (32, 0, 0), 3: "E", 4: (112, 0, 0)})
    monkeypatch.setattr(places, "read_movie", lambda *args, **kw: pytest.fail("already found photo location"))
    assert places.read_point(lib.items[item["id"]])["via"] == "photo"


def test_invalid_or_absent_date_not_inferred_from_file_time(tmp_path):
    root = tmp_path / "photos"
    root.mkdir()
    for i, stamp in enumerate(["", "2025:19:01 27:10:00", "2026:02:29 14:25:00"]):
        fixture(root / f"photo_{i}.jpg", stamp, (36.66, 117.01))
    data = index(open_lib(tmp_path, root))
    assert len(data["points"]) == 3 and not data["trips"]
    assert all(p["time"] is None for p in data["points"])


def test_failed_file_separate_from_missing_and_retry(tmp_path):
    dirs = generate(tmp_path)
    lib = open_lib(tmp_path, dirs)
    original = dirs[0] / "旅行0.jpg"
    moved = tmp_path / "offline.jpg"
    original.rename(moved)
    s = index(lib)
    assert len(s["errors"]) == 1 and len(s["missing"]) == 1
    moved.rename(original)
    result = index(lib, "retry")
    assert not result["errors"] and len(result["points"]) == 8
    assert result["work"]["total"] == 1


def test_whole_library_yields_pauses_and_resumes_without_duplication(tmp_path, monkeypatch):
    root = tmp_path / "many"
    root.mkdir()
    fixture(root / "a.jpg", "2026:02:01 10:00:00", (36.66, 117.01))
    for i in range(124):
        shutil.copy2(root / "a.jpg", root / f"{i:03}.jpg")
    lib = open_lib(tmp_path, root)
    calls = []
    ready = threading.Event()
    proceed = threading.Event()
    raw = places.read_point

    def hold(item):
        calls.append(item["id"])
        if len(calls) == 36:
            ready.set()
            assert proceed.wait(6)
        return raw(item)

    monkeypatch.setattr(places, "read_point", hold)
    lib.places.enter(1)
    assert ready.wait(5)
    try:
        assert lib.places.state(1)["saved"] >= 8
        assert lib.places.state(1)["total"] == 125
        first = lib.places.changes(1, 0)
        assert first["points"] and not lib.places.changes(1, first["cursor"])["points"]
        assert not lib.places.snapshot(1)["complete"]
        with pytest.raises(ValueError, match="请先暂停"):
            Matcher(lib).analyze(1, "near", "first")
        with pytest.raises(ValueError, match="暂停"):
            lib.places.clear(1, True)
        with pytest.raises(ValueError, match="暂停"):
            lib.places.change_trip({"g": 1, "revision": 0, "op": "create", "name": "x", "ids": calls[:2]})
        lib.places.stop()
    finally:
        proceed.set()
    assert settled(lib)["phase"] == "paused"
    assert lib.places.snapshot(1)["checked"] == len(calls)
    assert 36 <= len(calls) <= 45
    lib.places.enter(1)
    assert not lib.places.active
    data = index(lib, "resume")
    assert data["checked"] == 125 and len(calls) == len(set(calls)) == 125
    assert data["complete"]
    with pytest.raises(ValueError):
        lib.places.start(1, "resume")
    lib.places.enter(1)
    assert not lib.places.active and len(calls) == 125


def test_memory_pressure_pauses_and_switch_cannot_republish(tmp_path, monkeypatch):
    dirs = generate(tmp_path)
    lib = open_lib(tmp_path, dirs)
    monkeypatch.setattr(place_worker, "memory_pressure", lambda: True)
    snapshot = index(lib)
    assert not snapshot["checked"] and snapshot["work"]["phase"] == "paused"
    assert "内存" in snapshot["work"]["reason"]
    monkeypatch.setattr(place_worker, "memory_pressure", lambda: False)
    ready = threading.Event()
    release = threading.Event()
    original = places.read_point

    def hold(a):
        ready.set()
        assert release.wait(5)
        return original(a)

    monkeypatch.setattr(places, "read_point", hold)
    lib.places.start(1, "resume")
    assert ready.wait(5)
    lib.start(dirs[1])
    release.set()
    complete(lib)
    assert lib.analysis_worker.acquire(timeout=4)
    lib.analysis_worker.release()
    assert not lib.places.active and not lib.places.snapshot(2)["checked"]
    with connect(lib.db) as db:
        assert not db.execute("SELECT 1 FROM places_v1").fetchall()
    with pytest.raises(ValueError):
        lib.places.clear(1, True)


def test_api_range_checks_and_offline_vector_data(tmp_path):
    d = Desktop(tmp_path / "db")
    d.host = "localhost"
    client = d.app.test_client()
    origin = {"Origin": "http://localhost"}
    path = d.scope
    d.catalog.start(generate(tmp_path / "test"))
    complete(d.catalog)
    res = client.get(path + "/atlas/0/0/0", headers={"Accept-Encoding": "gzip"})
    assert res.status_code == 200 and res.headers["Content-Encoding"] == "gzip"
    assert len(json.loads(gzip.decompress(res.data))) > 3
    assert int(client.get(path + "/atlas/8/0/0").status_code) == 404
    assert client.get(path + "/atlas/1/5/0").status_code == 404
    labels = client.get(path + "/atlas/labels")
    data = json.loads(gzip.decompress(labels.data))
    assert len(data["cities"]) >= 80000 and data["countries"]
    areas = json.loads(gzip.decompress(client.get(path + "/atlas/areas").data))
    assert any("街道" in label[2] for label in areas["36,117"])
    assert sum(map(len, areas.values())) > 200000
    assert atlas.nearest(36.664, 117.008)[1] == "济南"
    assert atlas.nearest(49.28, -123.12)[1] == "温哥华"
    assert atlas.nearest(0, -148) is None
    assert atlas.distance(0, 179.99, 0, -179.99) < 3
    with closing(atlas.atlas_db()) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert {p[4] for p in data["cities"]} == {r[0] for r in db.execute("SELECT id FROM cities")}
        assert any(p[0] == 0 for p in data["cities"]) and any(p[1] == 0 for p in data["cities"])
        assert {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")} == {
            "cities",
            "extras",
            "tiles",
        }
    assert client.get(path + "/places?g=0").status_code == 400
    assert client.get(path + "/places?g=1").headers["Cache-Control"] == "no-store"
    assert client.post(path + "/places", json={"op": "sample", "g": 1}).status_code == 403
    for route, body in [
        ("places", []),
        ("journeys", []),
        ("places", {"op": "invalid", "g": 1}),
        ("places", {"op": "clear", "g": 1}),
        ("journeys", {"g": 1, "revision": False, "op": "reset"}),
    ]:
        assert client.post(path + "/" + route, json=body, headers=origin).status_code == 400
    d.stop()


def test_legacy_layout_supports_map_and_trip_migration():
    sections = ["pinned", "media", "days", "more", "folders"]
    for s in [sections, sections + ["albums"], sections + ["albums", "places"]]:
        assert valid_layout({"sections": s, "pinned": ["map", "trips"], "collapsed": []})
    assert not valid_layout({"sections": sections + ["places"], "pinned": [], "collapsed": []})
