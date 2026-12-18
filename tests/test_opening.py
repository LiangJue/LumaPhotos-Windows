"""All media and profiles used here are independent copies in pytest's sandbox."""

import json
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import catalog
from app.catalog import Catalog, connect
from app.opening import normalize_selection
from app.server import Desktop
from tests.test_photos import checksum, complete
from tests.test_speed import wait_for


@pytest.fixture
def photos(tmp_path):
    root = tmp_path / "My camera · 今天"
    root.mkdir()
    for name in ("花开.HEIC", "花开.MOV", "切尔西.JPG"):
        shutil.copy2(Path("demo") / name, root / name)
    (root / "其他文件夹").mkdir()
    shutil.copy2("demo/入夜.MOV", root / "其他文件夹" / "入夜.MOV")
    return root


@pytest.mark.parametrize("name", ["花开.HEIC", "花开.MOV", "切尔西.JPG"])
def test_shell_opens_the_right_item_not_the_first_in_the_directory(tmp_path, photos, name):
    c = Catalog(tmp_path / "profile")
    files = {f: checksum(f) for f in photos.rglob("*") if f.is_file()}
    c.open_selection(photos / name)
    complete(c)
    assert c.state["shallow"] and c.state["total"] == 3
    assert c.recent() == []
    item = c.fetch(c.state["focusId"])
    if name == "切尔西.JPG":
        assert item["name"] == name and item["kind"] == "photo"
    else:
        assert item["name"] == "花开.HEIC"
        assert item["kind"] == "live" and item["status"] == "id"
    assert len(c.items) == 2
    c.save_position(c.counter, {"anchor": item["id"]})
    with connect(c.db) as db:
        assert not db.execute("SELECT * FROM browse_positions").fetchall()
    c.refresh()
    complete(c)
    assert not c.state["focusId"] and c.state["reused"] == 3 and len(c.items) == 2
    c.open_selection(photos)
    complete(c)
    assert c.state["total"] == 4 and len(c.recent()) == 1
    assert files == {f: checksum(f) for f in photos.rglob("*") if f.is_file()}


def test_live_is_editable_before_other_headers_and_edits_survive(tmp_path, photos, monkeypatch):
    c = Catalog(tmp_path / "profile")
    started = threading.Event()
    finish = threading.Event()
    reads = []
    original = catalog.extract

    def delayed(p, st, **kwargs):
        reads.append(p.name)
        if p.suffix == ".JPG":
            started.set()
            finish.wait(10)
        return original(p, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", delayed)
    c.open_selection([photos / "花开.MOV", photos / "花开.HEIC"])
    try:
        assert started.wait(4)
        assert reads == ["花开.MOV", "花开.HEIC", "切尔西.JPG"]
        assert c.state["phase"] == "reading" and not c.state["quickReadOnly"]
        launched = c.state["launch"]
        assert "_file" not in launched
        assert launched["kind"] == "live"
        c.change(launched["id"], {"edit": {"key": 27}, "stars": 4, "note": "旅行"})
        with pytest.raises(ValueError):
            c.favorites(1, [launched["id"]], True)
    finally:
        finish.set()
    complete(c)
    active = c.fetch(c.state["focusId"])
    assert active["id"] == launched["id"]
    assert active["stars"] == 4 and active["edit"]["key"] == 27
    c.start(photos)
    complete(c)
    assert c.items[active["id"]]["note"] == "旅行"
    assert not c.state.get("launch")


def test_late_identifier_match_follows_renamed_movie(tmp_path, photos, monkeypatch):
    c = Catalog(tmp_path / "profile")
    p = photos / "不同名字.MOV"
    (photos / "花开.MOV").rename(p)
    original = catalog.extract
    finish = threading.Event()

    def delayed(path, st, **kwargs):
        if path != p:
            finish.wait(8)
        return original(path, st, **kwargs)

    monkeypatch.setattr(catalog, "extract", delayed)
    c.open_selection(p)
    try:
        wait_for(lambda: bool(c.state.get("launch")))
        assert c.state["quickReadOnly"]
        before = c.state["focusId"]
        assert c.viewable(before)["kind"] == "video"
        with pytest.raises(ValueError):
            c.change(before, {"favorite": True})
    finally:
        finish.set()
    complete(c)
    assert before != c.state["focusId"]
    actual = c.fetch(c.state["focusId"])
    assert actual["kind"] == "live" and actual["_clip"]["path"] == p


def test_demo_opens_animated_sample_but_never_replaces_personal_history(tmp_path, photos):
    c = Catalog(tmp_path / "qa")
    c.start(photos)
    complete(c)
    originals = c.recent()
    c.start("demo", True, showcase=True)
    complete(c)
    assert c.fetch(c.state["focusId"])["name"] == "花开.HEIC"
    assert c.state["showcase"] and c.recent() == originals
    c.refresh()
    complete(c)
    assert not c.state["focusId"] and not c.state["showcase"]
    assert c.recent() == originals


def test_invalid_inputs_are_rejected_without_replacing_open_library(tmp_path, photos):
    c = Catalog(tmp_path / "profile")
    c.start(photos)
    complete(c)
    bad = photos / "note.txt"
    bad.write_text("hello", encoding="utf-8")
    hidden = photos / ".luma-trash" / "sample"
    hidden.mkdir(parents=True)
    removed = hidden / "a.jpg"
    shutil.copy2("demo/切尔西.JPG", removed)
    for invalid in (
        [],
        "",
        bad,
        removed,
        [photos, photos / "花开.MOV"],
        [photos / "花开.HEIC", photos / "切尔西.JPG"],
        photos / "不存在.JPG",
    ):
        with pytest.raises(ValueError):
            c.open_selection(invalid)
        assert c.counter == 1 and c.state["phase"] == "ready"
    assert normalize_selection([photos, photos])[0] == [photos.resolve()]


def test_drop_uses_only_native_file_objects_and_one_shot_tokens(tmp_path, photos):
    d = Desktop(tmp_path / "profile")
    d.url = "http://localhost/luma/"
    d.host = "localhost"
    client = d.app.test_client()
    seen = []
    sender = SimpleNamespace(PostWebMessageAsJson=lambda message: seen.append(json.loads(message)))
    file = type("CoreWebView2File", (), {"Path": str(photos / "花开.MOV")})()
    args = SimpleNamespace(
        Source="http://localhost/other/",
        get_WebMessageAsJson=lambda: '"FilesDropped"',
        get_AdditionalObjects=lambda: [file],
    )
    d.receive_drop(sender, args)
    assert not seen
    args.Source = d.url
    d.receive_drop(sender, args)
    assert seen[0]["type"] == "luma-drop" and "MOV" not in json.dumps(seen)

    def post(body):
        return client.post(d.scope + "/folder", json=body, headers={"Origin": "http://localhost"})

    assert post({"op": "native", "id": str(photos), "g": 0}).status_code == 400
    token = seen[0]["token"]
    assert post({"op": "native", "g": 0, "id": token}).status_code == 200
    complete(d.catalog)
    assert d.catalog.state["shallow"] and d.catalog.state["length"] == 2
    assert post({"op": "native", "g": 0, "id": token}).status_code == 400
    assert post({"op": "expand", "g": 1}).status_code == 200
    complete(d.catalog)
    assert not d.catalog.state["shallow"] and len(d.catalog.items) == 3
    assert post({"op": "expand", "g": 2}).status_code == 400


def test_file_picker_cancel_and_multiple_folders(tmp_path, photos):
    d = Desktop(tmp_path / "test")
    d.host = "localhost"
    client = d.app.test_client()

    def open_file():
        return client.post(d.scope + "/folder", json={"op": "file"}, headers={"Origin": "http://localhost"})

    d.pick = lambda *, single: None
    assert open_file().json["phase"] == "idle"
    d.pick = lambda *, single: str(photos / "花开.HEIC")
    assert open_file().status_code == 200
    complete(d.catalog)
    extra = tmp_path / "另一年"
    extra.mkdir()
    d.catalog.open_selection([photos, extra])
    complete(d.catalog)
    assert len(d.catalog.state["sources"]) == 2 and not d.catalog.state["focusId"]
