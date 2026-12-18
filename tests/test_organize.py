import os
import shutil
import threading
import time
import uuid
from pathlib import Path

import pytest
from PIL import Image, ImageEnhance, ImageFilter

from app.catalog import Catalog
from app.classify import identify
from app.metadata import apple_note, extract
from app.server import Desktop
from app.similar import (
    Matcher,
    affinity,
    descriptor,
    duplicate_groups,
    shot_status,
)
from app.trash import Recycle
from tests.test_photos import complete

ROOT = Path(__file__).resolve().parents[1]


def match(tmp, src, mode):
    c = Catalog(tmp / "state")
    c.start(src)
    complete(c)
    worker = Matcher(c)
    worker.analyze(1, mode)
    wait_scan(worker)
    return c, worker, worker.results[mode]["groups"]


def wait_scan(m):
    end = time.time() + 25
    while m.status().get("active") and time.time() < end:
        time.sleep(0.02)
    assert m.status()["phase"] == "done", m.status()


def test_screenshot_high_low_and_no_match(tmp_path):
    for name, dim, cls in [
        ("IMG_5812.PNG", (1179, 2556), "likely"),
        ("长屏.png", (1290, 2796), "maybe"),
        ("Screenshot_20250308-103030.jpg", (400, 320), "likely"),
        ("截屏2026-02-01.png", (400, 400), "likely"),
        ("PXL_camera.png", (800, 740), None),
        ("IMG_3456.png", (500, 500), "maybe"),
    ]:
        f = tmp_path / name
        Image.new("RGB", dim, "#ff4400").save(f)
        info = extract(f, f.stat())
        assert info.get("shot") == cls
        if name.startswith("Screenshot"):
            assert info["date"] == "2025-03-08T10:30:30"
    f = tmp_path / "Screenshot_12.heic"
    meta = {"cid": str(uuid.uuid4())}
    identify(f, b"", meta)
    assert "shot" not in meta


def test_camera_signal_and_burst(tmp_path):
    import piexif

    note = apple_note(str(uuid.uuid4())).replace(b"\x00\x11\x00\x02", b"\x00\x0b\x00\x02")
    for idx in range(2):
        with Image.open(ROOT / "demo" / ("发射.JPG" if idx else "切尔西.JPG")) as im:
            im.save(
                tmp_path / f"Screenshot_{idx}.jpg", exif=piexif.dump({"Exif": {37500: note, 37386: (50, 1)}})
            )
    lib, _, groups = match(tmp_path, tmp_path, "near")
    assert all(not shot_status(x) and x["burst"] for x in lib.items.values())
    assert len(groups) == 1 and groups[0]["kind"] == "burst"


def test_false_positive_correction(tmp_path):
    root = tmp_path / "screens"
    root.mkdir()
    p = root / "Screenshot_2025-11-17.png"
    Image.new("RGB", (600, 800)).save(p)
    c = Catalog(tmp_path / "users")
    c.start(root)
    complete(c)
    key = next(iter(c.items))
    assert shot_status(c.fetch(key)) == "likely"
    c.change(key, {"classification": "photo"})
    c.start(root)
    complete(c)
    assert not shot_status(c.fetch(key))
    assert shot_status(c.change(key, {"classification": "screenshot"})) == "manual"
    assert shot_status(c.change(key, {"classification": None})) == "likely"


def test_date_month_not_copy_date(tmp_path):
    sub = tmp_path / "202407__"
    sub.mkdir()
    f = sub / "IMG_0333.png"
    Image.new("RGB", (1290, 2796)).save(f)
    os.utime(f, (1767000000, 1767000000))
    lib = Catalog(tmp_path / "db")
    lib.start(sub)
    complete(lib)
    a = next(iter(lib.items.values()))
    assert a["shotDate"].startswith("2024-07") and a["dateFrom"] == "目录月份"


def test_practice_search_cached(tmp_path):
    c, m, gs = match(tmp_path, ROOT / "practice", "near")
    assert len(gs) == 5 and sorted(len(g["ids"]) for g in gs) == [2, 2, 3, 4, 5]
    assert sum(shot_status(a) == "likely" for a in c.items.values()) == 8
    assert m.status()["cached"] == 0
    m.skip(1, gs[1]["id"], True)
    m.analyze(1, "near")
    wait_scan(m)
    assert m.status()["cached"] == m.status()["total"]
    assert sum(g["skip"] for g in m.results["near"]["groups"]) == 1
    m.analyze(1, "exact")
    wait_scan(m)
    assert len(m.results["exact"]["groups"]) == 2


def test_triggered_detection_and_real_content(tmp_path):
    root = tmp_path / "album"
    root.mkdir()
    with Image.open(ROOT / "demo/切尔西.JPG") as cat:
        cat.save(root / "one.jpg", quality=97)
        ImageEnhance.Brightness(cat).enhance(0.82).save(root / "other.jpg", quality=80)
    shutil.copy2(ROOT / "demo/发射.JPG", root / "different.jpg")
    for i, p in enumerate(sorted(root.iterdir())):
        os.utime(p, (1710000000 + i, 1710000000 + i))
    c, _m, g = match(tmp_path, root, "near")
    assert len(g) == 1
    assert {c.fetch(k)["name"] for k in g[0]["ids"]} == {"other.jpg", "one.jpg"}
    assert not duplicate_groups(list(c.items.values()), threading.Event(), lambda *a: None)


def test_cross_time(tmp_path):
    root = tmp_path / "roll"
    root.mkdir()
    for i in range(2):
        with Image.open(ROOT / "demo/切尔西.JPG") as cat:
            p = root / f"{i}.jpg"
            cat.save(p, quality=86 + 7 * i)
            os.utime(p, (1650000000 + i * 30000, 1650000000 + i * 30000))
    _c, m, gs = match(tmp_path, root, "near")
    assert not gs
    m.analyze(1, "all")
    wait_scan(m)
    assert len(m.results["all"]["groups"]) == 1


def test_same_keyframe_different_movie_is_not_exact(tmp_path):
    root = tmp_path / "album"
    root.mkdir()
    for i in range(2):
        for ext in [".HEIC", ".MOV"]:
            shutil.copy2(ROOT / "demo" / ("花开" + ext), root / (str(i) + ext))
    c, _, gs = match(tmp_path, root, "exact")
    assert len(gs) == 1 and len(c.items) == 2
    mov = root / "0.MOV"
    with mov.open("r+b") as f:
        f.seek(400)
        x = f.read(1)
        f.seek(400)
        f.write(bytes([x[0] ^ 1]))
    c, _, gs = match(tmp_path, root, "exact")
    assert len(c.items) == 2 and not gs
    shutil.copy2(root / "1.MOV", mov)
    (root / "0.AAE").write_bytes(b"test edits")
    c, _m, gs = match(tmp_path, root, "exact")
    assert not gs


def test_sharpness_and_exposure():
    with Image.open(ROOT / "demo/切尔西.JPG") as cat:
        c = descriptor(cat)
        b = descriptor(cat.filter(ImageFilter.GaussianBlur(5)))
        assert c["quality"] > b["quality"]
        assert affinity(c, b, True) > 0
    with Image.open(ROOT / "demo/发射.JPG") as other:
        assert affinity(c, descriptor(other), True) == 0


def test_readonly_demo_and_tokens(tmp_path):
    server = Desktop(tmp_path / "db")
    server.host = "localhost"
    client = server.app.test_client()
    p = server.scope
    with client:

        def post(url, body):
            return client.post(p + url, json=body, headers={"Origin": "http://localhost"})

        assert post("/folder", {"op": "demo"}).status_code == 200
        complete(server.catalog)
        k = next(iter(server.catalog.items))
        assert post("/clean/review", {"g": 1, "op": "trash", "ids": [k]}).status_code == 400
        assert not (ROOT / "demo" / ".luma-trash").exists()
        assert post("/folder", {"op": "practice"}).status_code == 200
        complete(server.catalog)
        assert client.post(p + "/clean/review", json={"op": "trash"}).status_code == 403
        k = next(iter(server.catalog.items))
        payload = {"g": 2, "op": "trash", "ids": [k]}
        review = post("/clean/review", payload)
        assert review.status_code == 200 and "token" in review.json
        assert review.json["fileCount"] == 2
        assert all(not Path(t).is_absolute() for t in review.json["items"][0]["paths"])


def test_unpaired_is_blocked(tmp_path):
    folder = tmp_path / "shots"
    folder.mkdir()
    shutil.copy2(ROOT / "demo/花开.HEIC", folder / "lonely.heic")
    c = Catalog(tmp_path / "db")
    c.start(folder)
    complete(c)
    with pytest.raises(ValueError, match="配对"):
        Recycle(c).preview(1, "trash", [next(iter(c.items))])
    assert not (folder / ".luma-trash").exists()
