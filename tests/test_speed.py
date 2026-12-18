"""Streaming and resource limits are tested only on generated copies."""

import shutil
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

from app import catalog, similar
from app.catalog import Catalog, connect
from app.metadata import extract
from app.quicktime import read_movie
from app.server import Desktop
from app.similar import TRIAL, Matcher
from tests.test_organize import wait_scan
from tests.test_photos import complete


def make_images(parent, count=256):
    root = parent / "samples"
    root.mkdir()
    sample = root / "photo-0000.jpg"
    Image.new("RGB", (80, 60), "#259cf1").save(sample)
    for i in range(1, count):
        shutil.copy2(sample, root / f"photo-{i:04}.jpg")
    return root


def wait_for(condition):
    end = time.monotonic() + 12
    while not condition() and time.monotonic() < end:
        time.sleep(0.02)
    assert condition()


def test_indexing_keeps_motion_metadata_and_skips_frame_table(monkeypatch):
    from app import quicktime

    p = Path("demo/花开.MOV")
    full = read_movie(p)
    assert len(full["frames"]) == 96

    def forbidden(*args):
        raise AssertionError("Bulk scans must not build the editing timeline")

    monkeypatch.setattr(quicktime, "frame_times", forbidden)
    basic = read_movie(p, include_frames=False)
    assert basic["frames"] == []
    assert {**basic, "frames": full["frames"]} == full
    indexed = extract(p, p.stat())
    for field in ("cid", "duration", "sound", "width", "height", "cover", "codec"):
        assert full[field] == indexed[field]


def test_read_only_before_global_pairing_and_no_early_edits(tmp_path, monkeypatch):
    root = make_images(tmp_path)
    d = Desktop(tmp_path / "qa")
    d.host = "localhost"
    c = d.catalog
    client = d.app.test_client()
    proceed = threading.Event()
    counts = []
    real = catalog.extract

    def slow(p, st, **kwargs):
        counts.append(True)
        if len(counts) > 34:
            proceed.wait(10)
        return real(p, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", slow)
    c.start(root)
    try:
        wait_for(lambda: c.state.get("previewCount", 0) >= 12)
        assert c.state["phase"] == "reading" and not c.items
        early = client.get(d.scope + "/previews?g=1&first=0").json
        assert len(early) >= 12 and all("_file" not in a for a in early)
        key = early[0]["id"]
        assert not client.get(d.scope + "/previews?g=4").json
        assert client.get(d.scope + "/media/thumb/" + key).status_code == 200
        assert client.get(d.scope + "/detail/" + key).status_code == 200

        def post(path, data):
            return client.post(d.scope + "/" + path, json=data, headers={"Origin": "http://localhost"})

        assert post("edit/" + key, {"stars": 4}).status_code == 400
        assert post("clean/review", {"op": "trash", "g": 1, "ids": [key]}).status_code == 400
        assert post("clean/match", {"g": 1, "scope": "near"}).status_code == 400
        assert (
            post("albums", {"g": 1, "op": "create", "kind": "album", "name": "X", "revision": 0}).status_code
            == 400
        )
        assert post("scan", {"g": 1, "paused": True}).json == {"ok": True}
        proceed.set()
        time.sleep(0.16)
        mark = len(counts)
        time.sleep(0.12)
        assert len(counts) == mark and c.state["paused"]
        assert post("scan", {"g": 1, "paused": False}).json == {"ok": True}
        complete(c)
        assert len(c.items) == 256 and c.state["read"] == 256 and key in c.items
        assert not c.preview and not client.get(d.scope + "/previews?g=1").json
        assert not (root / ".luma-trash").exists()
    finally:
        proceed.set()
        d.stop()


def test_slow_walk_previews_without_extra_reads(tmp_path, monkeypatch):
    root = make_images(tmp_path)
    c = Catalog(tmp_path / "qa")
    monkeypatch.setattr(catalog, "WALK_PREVIEW_DELAY", 0)
    native_stat = Path.stat
    calls = []

    def delayed(p, *args, **kw):
        if p.suffix == ".jpg" and p.parent == root:
            calls.append(p)
            if len(calls) == 55:
                time.sleep(0.21)
            if len(calls) == 72:
                time.sleep(0.21)
        return native_stat(p, *args, **kw)

    monkeypatch.setattr(Path, "stat", delayed)
    raw = catalog.extract
    seen = []

    def reading(p, st, **kwargs):
        seen.append(p)
        return raw(p, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", reading)
    c.start(root)
    wait_for(lambda: c.state.get("phase") == "walking" and c.state.get("previewCount", 0) > 0)
    first = c.preview_items(1, 0)
    assert 0 < len(first) <= 32
    complete(c)
    assert {v["id"] for v in first} <= set(c.items)
    assert len(seen) == len(set(seen)) == 256
    assert c.state["reused"] == 0 and c.state["read"] == 256


def test_cancel_paused_scan_persists_checkpoints_without_partial_view(tmp_path, monkeypatch):
    root = make_images(tmp_path)
    c = Catalog(tmp_path / "qa")
    c.start("demo", True)
    complete(c)
    baseline = set(c.items)
    raw = catalog.extract

    def read(p, st, **kwargs):
        time.sleep(0.005)
        return raw(p, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", read)
    c.start(root)
    wait_for(lambda: c.state.get("count", 0) >= 24)
    assert c.pause_scan(2, True)
    c.cancel()
    assert not c.preview and set(c.items) == baseline and not c.pause_scan(2, False)
    c.start(root)
    complete(c)
    assert 0 < c.state["reused"] < 256 and c.state["reused"] + c.state["read"] == 256


def test_previews_do_not_guess_pairs(tmp_path):
    from app.metadata import entry
    from app.scanpreview import Preview
    from app.sources import indexed_entry, selected_source

    root = tmp_path / "images"
    root.mkdir()
    for path, name in (
        ("demo/花开.HEIC", "a.heic"),
        ("demo/花开.MOV", "a.mov"),
        ("demo/入夜.MOV", "b.mov"),
        ("demo/切尔西.JPG", "b.jpg"),
    ):
        shutil.copy2(path, root / name)
    source = selected_source(root)
    rows = [(f, f.stat(), "", source, root) for f in sorted(root.iterdir())]
    feed = Preview(rows, [source])

    def ready(row):
        p, st, _, s, path = row
        return feed.prepare([indexed_entry(entry(p, st, extract(p, st)), s, path)])

    assert not ready(rows[0])
    pair = ready(rows[1])
    assert len(pair) == 1 and pair[0]["kind"] == "live"
    assert not ready(rows[2])
    assert not ready(rows[3])


def test_estimate_does_not_decode_and_sample_expands_in_batches(tmp_path, monkeypatch):
    c = Catalog(tmp_path / "qa")
    c.start(make_images(tmp_path, 2 * TRIAL + 5))
    complete(c)
    m = Matcher(c)
    observed = []
    original = similar.describe_item

    def tracked(item):
        observed.append(item["id"])
        return original(item)

    monkeypatch.setattr(similar, "describe_item", tracked)
    assert m.estimate(1, "near") == {"eligible": 245, "cached": 0, "batch": 120}
    assert observed == [] and not m.state
    for mode, n in [("first", 120), ("next", 240), ("next", 245)]:
        m.analyze(1, "near", mode)
        wait_scan(m)
        result = m.status(True)["results"]["near"]
        assert result["checked"] == n and result["limited"] == (n < 245)
        assert set(observed) == set(list(c.items)[:n]) and len(observed) == n
        assert m.estimate(1, "near")["cached"] == n
    assert len(m.status(True)["results"]["exact"]["groups"][0]["ids"]) == 245
    with pytest.raises(ValueError):
        m.analyze(1, "near", "next")
    m.analyze(1, "all", "full")
    wait_scan(m)
    assert m.status()["cached"] == 245 and len(observed) == 245


def test_low_memory_pauses_and_resumes_only_requested_size(tmp_path, monkeypatch):
    c = Catalog(tmp_path / "qa")
    c.start(make_images(tmp_path))
    complete(c)
    m = Matcher(c)
    monkeypatch.setattr(similar, "memory_pressure", lambda: True)
    m.analyze(1, "all", "first")
    wait_for(lambda: m.status().get("phase") == "paused")
    assert m.status()["done"] == 0 and "内存" in m.status()["pauseReason"]
    monkeypatch.setattr(similar, "memory_pressure", lambda: False)
    m.analyze(1, "all", "resume")
    wait_scan(m)
    assert m.results["all"]["checked"] == TRIAL and m.results["all"]["limited"]


def test_pause_does_not_queue_an_entire_batch(tmp_path, monkeypatch):
    c = Catalog(tmp_path / "qa")
    c.start(make_images(tmp_path))
    complete(c)
    m = Matcher(c)
    proceed = threading.Event()
    calls = []
    raw = similar.describe_item

    def slow(a):
        calls.append(a["id"])
        if len(calls) == 7:
            proceed.wait(8)
        return raw(a)

    monkeypatch.setattr(similar, "describe_item", slow)
    m.analyze(1, "all", "first")
    wait_for(lambda: len(calls) == 7)
    m.stop()
    proceed.set()
    wait_for(lambda: not m.worker.locked())
    with connect(c.db) as db:
        assert db.execute("select count(*) from visual_v2").fetchone()[0] == 7
    assert m.status()["phase"] == "paused" and len(calls) == 7
    m.analyze(1, "all", "resume")
    wait_scan(m)
    assert m.status()["cached"] == 7 and len(calls) == 120


def test_decoder_exception_skips_one_without_stopping_the_search(tmp_path, monkeypatch):
    c = Catalog(tmp_path / "qa")
    c.start(make_images(tmp_path, 18))
    complete(c)
    bad = next(iter(c.items))
    orig = similar.describe_item

    def broken(a):
        if a["id"] == bad:
            raise ValueError("Invalid input: Invalid image size")
        return orig(a)

    monkeypatch.setattr(similar, "describe_item", broken)
    m = Matcher(c)
    m.analyze(1, "near", "first")
    wait_scan(m)
    assert m.results["near"]["errors"] == 1 and m.status()["done"] == 18
    assert m.estimate(1, "near")["cached"] == 17
    assert len(c.items) == 18 and bad in c.items
    assert m.status(True)["results"]["near"]["unread"] == [bad]
    monkeypatch.setattr(similar, "describe_item", orig)
    m.analyze(1, "near", "retry")
    wait_scan(m)
    assert m.status()["cached"] == 17
    assert m.results["near"]["unread"] == [] and m.results["near"]["errors"] == 0
    with pytest.raises(ValueError):
        m.analyze(1, "near", "retry")


def test_no_stale_cancel_or_pause_after_success(tmp_path):
    c = Catalog(tmp_path / "qa")
    c.start(make_images(tmp_path, 2))
    complete(c)
    c.cancel(1)
    assert c.counter == 1 and len(c.items) == 2
    assert not c.pause_scan(1, True)
    assert Matcher(c).worker is Matcher(c, "other").worker


def test_api_limits_a_large_default_request_even_without_ui(tmp_path):
    desk = Desktop(tmp_path / "qa")
    desk.host = "localhost"
    c = desk.catalog
    c.start(make_images(tmp_path, 152))
    complete(c)
    client = desk.app.test_client()
    url = desk.scope + "/clean/"
    assert client.get(url + "estimate?g=7&scope=near").status_code == 400
    assert client.get(url + "estimate?g=1&scope=near").json == {"eligible": 152, "cached": 0, "batch": 120}
    assert not desk.clean.matcher.state
    with connect(c.db) as db:
        assert not db.execute("SELECT * FROM visual_v2").fetchone()
    r = client.post(url + "match", json={"g": 1, "scope": "near"}, headers={"Origin": "http://localhost"})
    assert r.status_code == 200
    wait_scan(desk.clean.matcher)
    assert desk.clean.matcher.results["near"]["limited"]
    assert client.get(url + "estimate?g=1&scope=near").json["cached"] == 120
    desk.stop()
