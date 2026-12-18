"""Synthetic sources, original files and SQLite state live in the test directory only."""

import hashlib
import os
import shutil
import threading

import pytest
from PIL import Image

from app import catalog, trash
from app.catalog import Catalog
from app.cleanup_api import reload_restored
from app.server import Desktop
from app.similar import Matcher
from app.trash import Recycle
from tests.test_organize import wait_scan
from tests.test_photos import complete


def tree(tmp_path):
    sources = [tmp_path / f"iPhone_{year}" for year in range(2023, 2027)]
    for n, folder in enumerate(sources):
        folder.mkdir()
        Image.new("RGB", (300, 200), (15, 20 + n, 80)).save(folder / "IMG_0001.JPG")
        timestamp = 1680000000 + n * 31536000
        os.utime(folder / "IMG_0001.JPG", (timestamp, timestamp))
    for ext in ("HEIC", "MOV"):
        shutil.copy2("demo/花开." + ext, sources[0] / ("IMG_0022." + ext))
    (sources[0] / "IMG_0022.AAE").write_bytes(b"attachment")
    shutil.copy2("practice/发射.JPG", sources[1] / "相同.JPG")
    shutil.copy2("practice/发射.JPG", sources[2] / "副本.JPG")
    return sources


def open_lib(tmp_path, sources):
    lib = Catalog(tmp_path / "state")
    lib.start(sources)
    complete(lib)
    return lib


def hashes(roots):
    return {
        p: hashlib.sha256(p.read_bytes()).hexdigest()
        for root in roots
        for p in root.rglob("*")
        if p.is_file()
    }


def act(lib, op, **kw):
    before = lib.albums.snapshot(lib.counter)
    return lib.albums.apply({"g": lib.counter, "revision": before["revision"], "op": op, **kw})


def node(lib, key):
    return next(a for a in lib.albums.snapshot(lib.counter)["albums"] if a["id"] == key)


def test_combined_timeline_preserves_identity_and_state(tmp_path):
    roots = tree(tmp_path)
    unselected = tmp_path / "private"
    unselected.mkdir()
    shutil.copy2("practice/发射.JPG", unselected / "unselected.jpg")
    lib = open_lib(tmp_path, roots[0])
    live = next(k for k, a in lib.items.items() if a["kind"] == "live")
    lib.change(live, {"stars": 4, "favorite": True, "edit": {"exposure": 25}, "note": "家人"})
    lib.source_update(1, "add", paths=roots[1:])
    complete(lib)
    assert len(lib.items) == 7 and len(lib.state["sources"]) == 4
    assert lib.fetch(live)["favorite"] and lib.fetch(live)["edit"]["exposure"] == 25
    assert lib.fetch(live)["note"] == "家人"
    assert all(a["name"] != "unselected.jpg" for a in lib.items.values())
    same = [a for a in lib.items.values() if a["name"] == "IMG_0001.JPG"]
    assert len({a["id"] for a in same}) == 4 and len({a["folder"] for a in same}) == 4
    dates = [a["date"] for a in lib.items.values()]
    assert dates == sorted(dates, reverse=True)
    worker = Matcher(lib)
    worker.analyze(2, "exact")
    wait_scan(worker)
    exact = worker.status(True)["results"]["exact"]["groups"]
    assert len(exact) == 1 and len({lib.fetch(k)["source"] for k in exact[0]["ids"]}) == 2
    lib.save_position(2, {"anchor": live, "columns": 9, "source": "all", "search": "not persisted"})
    reopened = Catalog(tmp_path / "state")
    recent = reopened.recent()[0]
    assert len(recent["paths"]) == 4
    reopened.open_recent(recent["id"])
    complete(reopened)
    assert set(lib.items) == set(reopened.items) and reopened.state["spot"]["anchor"] == live
    assert "search" not in reopened.state["spot"]
    assert reopened.state["read"] == 0
    reopened.forget(recent["id"])
    assert not reopened.recent()


def test_incremental_refresh_reads_only_changes(tmp_path, monkeypatch):
    roots = tree(tmp_path)
    lib = open_lib(tmp_path, roots)
    old = next(k for k, a in lib.items.items() if a["name"] == "副本.JPG")
    raw = catalog.extract
    seen = []

    def observe(path, st, **kwargs):
        seen.append(path)
        return raw(path, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", observe)
    lib.refresh()
    complete(lib)
    assert not seen and lib.state["read"] == 0
    (roots[2] / "副本.JPG").unlink()
    new = roots[3] / "added.JPG"
    changed = roots[0] / "IMG_0001.JPG"
    shutil.copy2("demo/切尔西.JPG", new)
    Image.new("RGB", (127, 221), "blue").save(changed)
    lib.refresh()
    complete(lib)
    assert set(seen) == {new, changed} and old not in lib.items and len(lib.items) == 7
    assert lib.state["read"] == 2 and lib.state["reused"] == 6


def test_overlap_duplicate_and_cancel(tmp_path, monkeypatch):
    roots = tree(tmp_path)
    lib = open_lib(tmp_path, roots[0])
    original = list(lib.items)
    for path in [roots[0], tmp_path]:
        with pytest.raises(ValueError):
            lib.source_update(1, "add", paths=[path])
    assert list(lib.items) == original and lib.counter == 1
    with pytest.raises(ValueError, match="图库"):
        lib.source_update(4, "drop", lib.root_sig)
    wait = threading.Event()
    start = threading.Event()
    raw = catalog.extract

    def blocked(path, st, **kwargs):
        start.set()
        wait.wait(3)
        return raw(path, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", blocked)
    lib.source_update(1, "add", paths=roots[1:])
    assert start.wait(2)
    lib.cancel()
    wait.set()
    assert list(lib.items) == original and len(lib.state["sources"]) == 1
    assert len(lib.recent()) == 1 and lib.state["phase"] == "ready"


def test_offline_reconnect_replaced_drive_and_drop(tmp_path):
    roots = tree(tmp_path)
    original = hashes(roots)
    lib = open_lib(tmp_path, roots)
    sid = lib.state["sources"][0]["id"]
    offline = tmp_path / "offline"
    roots[0].rename(offline)
    lib.refresh()
    complete(lib)
    assert not lib.state["sources"][0]["online"] and len(lib.items) == 5
    assert lib.connections()[sid] == "未连接"
    roots[0].mkdir()
    shutil.copy2("practice/发射.JPG", roots[0] / "impostor.jpg")
    assert lib.connections()[sid] == "来源已改变"
    with pytest.raises(ValueError, match="不一致"):
        lib.source_update(lib.counter, "relink", sid, paths=[roots[0]])
    other = open_lib(tmp_path, roots[1])
    other.open_recent(next(r["id"] for r in other.recent() if len(r["paths"]) == 4))
    complete(other)
    assert not other.state["sources"][0]["online"]
    assert all(a["name"] != "impostor.jpg" for a in other.items.values())
    roots[0].rename(tmp_path / "substitute")
    offline.rename(roots[0])
    lib.source_update(lib.counter, "relink", sid, [roots[0]])
    complete(lib)
    assert len(lib.items) == 7 and all(a["online"] for a in lib.state["sources"])
    lib.source_update(lib.counter, "drop", sid)
    complete(lib)
    assert len(lib.items) == 5 and len(lib.recent()[0]["paths"]) == 3
    assert hashes(roots) == original


def test_split_pair_and_name_only_do_not_cross_sources(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    shutil.copy2("demo/花开.HEIC", a / "still.HEIC")
    shutil.copy2("demo/花开.MOV", b / "other.MOV")
    shutil.copy2("practice/发射.JPG", a / "test.JPG")
    shutil.copy2("demo/入夜.MOV", b / "test.MOV")
    lib = open_lib(tmp_path, [a, b])
    split = next(i for i in lib.items.values() if i["kind"] == "live")
    assert split["splitSource"] != split["source"] and split["status"] == "id"
    assert len(lib.items) == 3
    with pytest.raises(ValueError, match="两个来源"):
        Recycle(lib).preview(1, "trash", [split["id"]])
    assert not any((d / ".luma-trash").exists() for d in (a, b))


def test_cross_root_undo_and_album_impact(tmp_path):
    roots = tree(tmp_path)
    base = hashes(roots)
    lib = open_lib(tmp_path, roots)
    ids = [k for k, a in lib.items.items() if a["name"] == "IMG_0001.JPG" or a["kind"] == "live"]
    a = act(lib, "create", kind="album", name="家人", ids=ids)["changed"]
    b = act(lib, "create", kind="album", name="旅行", ids=ids[:2])["changed"]
    act(lib, "cover", id=a, ids=[ids[1]])
    rec = Recycle(lib)
    plan = rec.preview(1, "trash", ids)
    assert {e["rootPath"] for e in plan["items"]} == set(map(str, roots))
    assert {i["name"]: i["count"] for i in plan["albums"]} == {"家人": 5, "旅行": 2}
    assert plan["fileCount"] == 7
    act(lib, "rename", id=b, name="出发")
    with pytest.raises(ValueError, match="变化"):
        rec.confirm(plan["token"])
    assert hashes(roots) == base
    result = rec.confirm(rec.preview(1, "trash", ids)["token"])
    assert rec.count(1) == 5 and len(lib.items) == 2
    assert all((r / ".luma-trash").is_dir() for r in roots)
    assert node(lib, a)["ids"] == [] and node(lib, a)["trashed"] == 5
    assert node(lib, b)["ids"] == [] and node(lib, b)["trashed"] == 2
    assert len({v["source"] for v in rec.list(1)}) == 4
    fresh = open_lib(tmp_path, roots[::-1])
    recycle = Recycle(fresh)
    plan = recycle.preview(1, "restore", result["entries"])
    recycle.confirm(plan["token"])
    reload_restored(fresh, roots[0], plan["items"])
    assert hashes(roots) == base and len(fresh.items) == 7 and not recycle.count(1)
    assert set(node(fresh, a)["ids"]) == set(ids) and node(fresh, a)["cover"] == ids[1]
    assert set(node(fresh, b)["ids"]) == set(ids[:2])


def test_stale_source_prevents_any_move(tmp_path):
    roots = tree(tmp_path)
    lib = open_lib(tmp_path, roots)
    recycle = Recycle(lib)
    plan = recycle.preview(1, "trash", list(lib.items))
    roots[-1].rename(tmp_path / "offline")
    with pytest.raises(ValueError):
        recycle.confirm(plan["token"])
    assert not any((p / ".luma-trash").exists() for p in roots)


def test_interrupted_second_source_reports_success_and_preserves_undo(tmp_path, monkeypatch):
    roots = tree(tmp_path)
    before = hashes(roots)
    lib = open_lib(tmp_path, roots)
    rec = Recycle(lib)
    ids = [k for k, a in lib.items.items() if a["name"] == "IMG_0001.JPG"]
    failed_root = lib.fetch(ids[1])["_file"]["path"].parent
    raw = trash.safe_move

    def locked(src, dst):
        if src.parent == failed_root:
            raise PermissionError("busy")
        raw(src, dst)

    monkeypatch.setattr(trash, "safe_move", locked)
    result = rec.confirm(rec.preview(1, "trash", ids)["token"])
    assert len(result["entries"]) == 1 and len(result["failed"]) == 3
    rec.confirm(rec.preview(1, "restore", result["entries"])["token"])
    assert hashes(roots) == before


def test_api_native_picker_and_stale_requests(tmp_path):
    roots = tree(tmp_path)
    desktop = Desktop(tmp_path / "state")
    desktop.host = "localhost"
    c = desktop.app.test_client()

    def post(route, **body):
        return c.post(desktop.scope + "/" + route, json=body, headers={"Origin": "http://localhost"})

    desktop.pick = lambda: list(map(str, roots[:2]))
    assert post("folder", op="pick", path=str(tmp_path)).status_code == 200
    complete(desktop.catalog)
    assert len(desktop.catalog.state["sources"]) == 2
    desktop.pick = lambda: str(roots[2])
    assert post("folder", op="add", g=1).status_code == 200
    complete(desktop.catalog)
    assert len(desktop.catalog.state["sources"]) == 3
    assert post("albums", op="create", g=1, revision=0, kind="album", name="stale").status_code == 400
    assert post("albums", op="create", g=2, revision=0, kind="album", name="选片").status_code == 200
    assert post("albums", op="create", g=2, revision=0, kind="album", name="其他").status_code == 400
    assert c.get(desktop.scope + "/albums?g=1").status_code == 400
    desktop.stop()
