import hashlib
import shutil
import time
import uuid
from pathlib import Path

import pytest
from PIL import Image

from app.catalog import Catalog
from app.edits import DEFAULT, check_recipe
from app.exporter import export
from app.media import details, frame_image
from app.metadata import ALL, apple_id, apple_note, entry, extract, join_files
from app.quicktime import read_movie
from app.server import Desktop

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"


def scan(d):
    return join_files(
        [entry(p, p.stat(), extract(p, p.stat())) for p in d.rglob("*") if p.suffix.lower() in ALL], d
    )


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_live(folder=DEMO):
    return next(a for a in scan(folder) if a["kind"] == "live")


def complete(c):
    for _ in range(300):
        if c.state.get("phase") == "ready":
            break
        time.sleep(0.02)
    assert c.state["phase"] == "ready", c.state


def test_embedded_unique_id():
    x = str(uuid.uuid4()).upper()
    assert apple_id(b"fake" + str(uuid.uuid4()).encode() + apple_note(x)) == x
    assert not apple_id(apple_note(x)[:-10])
    assert not apple_id(b"Apple iOS\0\0\1MM\xff\xff" + b"\xff" * 1024)


def test_demo():
    records = scan(DEMO)
    assert len(records) == 8
    assert sum(a["kind"] == "live" for a in records) == 3
    for a in records:
        m = details(a)
        assert m["w"] > 0 and m["h"] > 0
        if a["kind"] == "live":
            assert m["identifier"] == m["videoId"] and m["identifier"]
            assert len(m["frames"]) == 96
            assert a["originalKey"] is not None


def test_renamed_split_and_duplicates(tmp_path):
    d1 = tmp_path / "2024"
    d2 = tmp_path / "2026"
    d1.mkdir()
    d2.mkdir()
    shutil.copy(DEMO / "花开.HEIC", d1 / "a.heic")
    shutil.copy(DEMO / "花开.MOV", d2 / "b.mov")
    a = scan(tmp_path)
    assert len(a) == 1 and a[0]["status"] == "id"
    shutil.copy(DEMO / "花开.MOV", d2 / "c.mov")
    a = scan(tmp_path)
    assert len(a) == 3 and all(v["status"] == "ambiguous" for v in a)
    shutil.copy(DEMO / "花开.MOV", d1 / "a.mov")
    a = scan(tmp_path)
    assert len(a) == 3 and sum(v["status"] == "id" for v in a) == 1
    assert sum(v["kind"] == "live" for v in a) == 1


def test_bogus_pair(tmp_path):
    shutil.copy(DEMO / "花开.HEIC", tmp_path / "旅途.heic")
    shutil.copy(DEMO / "南极光.MOV", tmp_path / "旅途.mov")
    a = scan(tmp_path)
    assert len(a) == 2 and all(v["status"] == "conflict" for v in a)


def test_name_only_and_approval(tmp_path):
    shutil.copy(DEMO / "切尔西.JPG", tmp_path / "001.jpg")
    shutil.copy(DEMO / "南极光.MOV", tmp_path / "001.mov")
    a = scan(tmp_path)
    assert len(a) == 1 and a[0]["status"] == "name"
    with pytest.raises(ValueError, match="同名"):
        export(a[0], {}, "live", tmp_path)
    assert len(list(tmp_path.iterdir())) == 2


def test_missing(tmp_path):
    shutil.copy(DEMO / "花开.HEIC", tmp_path / "IMG_0002.heic")
    shutil.copy(DEMO / "入夜.MOV", tmp_path / "IMG_0003.mov")
    assert [a["status"] for a in scan(tmp_path)] == ["missing"] * 2


def test_edit_saved_restored(tmp_path):
    c = Catalog(tmp_path / "cache")
    x = tmp_path / "照片"
    x.mkdir()
    shutil.copytree(DEMO, x / "我的 旅行")
    c.start(x)
    complete(c)
    key = next(iter(c.items))
    c.change(key, {"edit": {**DEFAULT, "key": 20, "contrast": 30}, "favorite": True, "stars": 4, "note": "❤"})
    new = Catalog(tmp_path / "cache")
    new.start(x)
    complete(new)
    t = new.fetch(key)
    assert t["edit"]["key"] == 20 and t["note"] == "❤" and t["favorite"] and t["stars"] == 4
    new.change(key, {"edit": DEFAULT})
    new.start(x)
    complete(new)
    assert not new.fetch(key)["edit"] and new.fetch(key)["stars"] == 4


@pytest.mark.parametrize(
    "bad",
    [
        {"turn": 4},
        {"turn": -1},
        {"crop": [0.9, 0, 0.2, 1]},
        {"crop": [-1, 0, 1, 1]},
        {"exposure": 201},
        {"warmth": float("nan")},
        {"key": 80, "end": 55},
        {"start": 90, "end": 3},
        {"muted": "false"},
        {"style": "bad"},
    ],
)
def test_reject_bad(bad):
    with pytest.raises(ValueError):
        check_recipe(bad, 96)


@pytest.mark.parametrize("fmt", ["live", "live-jpg", "photo", "video", "original"])
def test_writes(fmt, tmp_path):
    a = find_live()
    pic, vid = (a[k]["path"] for k in ("_file", "_clip"))
    digests = list(map(checksum, [pic, vid]))
    edit = {
        "key": 33,
        "start": 11,
        "end": 59,
        "muted": True,
        "turn": 1,
        "flip": True,
        "crop": [0.1, 0.1, 0.8, 0.8],
        "style": "cool",
        "warmth": -14,
    }
    f = Path(export(a, edit, fmt, tmp_path)["folder"])
    assert list(map(checksum, [pic, vid])) == digests
    assert f.parent == tmp_path and len(list(tmp_path.iterdir())) == 1
    if fmt == "original":
        assert list(map(checksum, [f / pic.name, f / vid.name])) == digests
        r = Path(export(a, edit, fmt, tmp_path)["folder"])
        assert r != f and f.is_dir() and r.is_dir()
        return
    if fmt != "photo":
        mov = next(p for p in f.iterdir() if p.suffix in (".MOV", ".mp4"))
        stream = read_movie(mov)
        assert len(stream["frames"]) == 49
        assert not stream["sound"]
        assert stream["width"] < stream["height"]
        if fmt.startswith("live"):
            belongs = scan(f)
            assert len(belongs) == 1 and belongs[0]["status"] == "id"
            assert stream["cid"] != a["_file"]["cid"]
            assert abs(stream["cover"] - 22 / 30) < 0.002
            assert stream["cid"] == apple_id(belongs[0]["_file"]["path"].read_bytes())
            assert belongs[0]["date"] == a["date"]
            assert frame_image(mov, 22).size == (stream["width"], stream["height"])
    if fmt != "video":
        jpg = next(p for p in f.iterdir() if p.suffix in (".HEIC", ".JPG"))
        with Image.open(jpg) as im:
            assert im.height > im.width


def test_truncation_rejected(tmp_path):
    d = tmp_path / "source"
    shutil.copytree(DEMO, d)
    a = find_live(d)
    a["_clip"]["path"].write_bytes(b"missing")
    with pytest.raises(ValueError):
        export(a, DEFAULT, "live", tmp_path)
    assert list(tmp_path.iterdir()) == [d]


def test_keep_audio_original_cover(tmp_path):
    a = find_live()
    b = scan(Path(export(a, {"saturation": -100}, "live", tmp_path)["folder"]))[0]
    assert b["sound"] and b["kind"] == "live"
    assert abs(b["originalKey"] - a["originalKey"]) < 0.001
    assert details(a)["w"] == details(b)["w"]


def test_local_api(tmp_path):
    server = Desktop(tmp_path)
    server.host = "localhost"
    client = server.app.test_client()
    base = server.scope
    assert client.get("/state").status_code == 404
    assert client.get(base + "/state").status_code == 200
    assert client.get(base + "/media/thumb/absent").status_code == 400
    assert client.post(base + "/folder", json={"op": "demo"}).status_code == 403
    assert (
        client.post(base + "/folder", json={"op": "demo"}, headers={"Origin": "http://localhost"}).status_code
        == 200
    )
    complete(server.catalog)
    a = client.get(base + "/items?g=1").json[0]
    assert "_file" not in a
    res = client.get(base + "/media/movie/" + a["id"], headers={"Range": "bytes=0-100"})
    assert res.status_code == 206 and len(res.get_data()) == 101
    res.close()


def test_actual_apple(tmp_path):
    folder = ROOT / "work/samples"
    if not (folder / "IMG_0527.HEIC").exists():
        pytest.skip("external fixtures not available")
    for a in scan(folder):
        if not a["name"].startswith("IMG"):
            continue
        assert a["kind"] == "live" and a["status"] == "id"
        src = details(a)
        assert len(src["frames"]) == 88
        assert abs(a["originalKey"] - 1.467) < 0.003
        assert src["gps"]
        recipe = {"start": 9, "end": 72, "key": 36, "contrast": 12, "crop": [0.12, 0.17, 0.78, 0.67]}
        new = Path(export(a, recipe, "live", tmp_path, location=False)["folder"])
        b = scan(new)[0]
        result = details(b)
        assert result["sound"] if "sound" in result else b["sound"]
        assert len(result["frames"]) == 64 and b["status"] == "id"
        assert not result["gps"]
        assert abs(src["frames"][36] - src["frames"][9] - b["originalKey"]) < 0.002
        assert abs(result["videoW"] / result["videoH"] - result["w"] / result["h"]) < 0.01
