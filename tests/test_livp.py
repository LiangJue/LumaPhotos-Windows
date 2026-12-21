"""Exercise LIVP with redistributable demo assets and locally generated test data."""

import io
import json
import shutil
import stat
import threading
import zipfile
from pathlib import Path

import piexif
import pytest
from PIL import Image

from app import livp
from app.catalog import Catalog
from app.cleanup_api import reload_restored
from app.db import connect
from app.exporter import export
from app.media import details
from app.metadata import extract
from app.opening import first_item, normalize_selection
from app.places import read_point
from app.quicktime import read_movie
from app.server import Desktop
from app.similar import auxiliary, describe_item, duplicate_groups
from app.sources import selected_source
from app.trash import TRASH, Recycle
from tests.test_photos import DEMO, checksum, complete, scan


def package(path, *, still="花开.HEIC", clip="花开.MOV", method=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "x", method) as z:
        z.comment = b"LIVP"
        if still:
            z.write(DEMO / still, "照片/IMG_123.HEIC" + (DEMO / still).suffix.lower())
        if clip:
            z.write(DEMO / clip, "视频/其他名称.MoV")
        z.writestr("__MACOSX/._IMG_123.heic", b"ignore")
        z.writestr("info.json", b"{}")
    return path


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_livp_open_and_refresh(tmp_path, method):
    root = tmp_path / "相册"
    root.mkdir()
    p = package(root / "花开 01.LiVp", method=method)
    original = checksum(p)
    assert normalize_selection([p]) == ([root], p)
    c = Catalog(tmp_path / "profile")
    c.open_selection([p])
    complete(c)
    assert c.state["total"] == c.state["length"] == 1
    item = c.fetch(c.state["focusId"])
    assert item["kind"] == "live" and item["status"] == "id"
    assert item["name"] == p.name and item["size"] == p.stat().st_size
    assert item["sound"] and item["date"] == "2026-06-12T16:28:00"
    assert item["_file"]["path"] == item["_clip"]["path"] == p
    info = details(item)
    assert info["identifier"] == info["videoId"] and info["identifier"]
    assert info["path"] == str(p)
    assert (info["w"], info["h"]) == (960, 540)
    assert len(info["frames"]) == 96 and info["duration"] == pytest.approx(3.2)
    with Image.open(c.cache.get(item, "thumb")) as image:
        assert image.size == (480, 270)
    c.change(item["id"], {"favorite": True, "edit": {"key": 10}})
    c.start(root)
    complete(c)
    assert c.state["reused"] == 1
    saved = c.fetch(item["id"])
    assert saved["favorite"] and saved["edit"]["key"] == 10
    assert details(saved)["frames"] == info["frames"]
    assert list(root.iterdir()) == [p] and checksum(p) == original


def test_package_never_joins_outside_its_container(tmp_path):
    p = package(tmp_path / "IMG_1000.livp")
    for ext in (".HEIC", ".MOV"):
        shutil.copy2(DEMO / ("花开" + ext), p.with_suffix(ext))
    items = scan(tmp_path)
    assert len(items) == 2
    assert all(i["kind"] == "live" and i["status"] == "id" for i in items)
    assert {i["_clip"]["path"] for i in items} == {p, p.with_suffix(".MOV")}
    assert len({i["id"] for i in items}) == 2


def test_first_view_reads_only_its_own_resources(tmp_path):
    root = tmp_path / "quick"
    root.mkdir()
    p = package(root / "a.LIVP")
    for ext in (".HEIC", ".MOV"):
        shutil.copy2(DEMO / ("花开" + ext), p.with_suffix(ext))
    source = selected_source(root)
    seen = []

    def read(path, st):
        seen.append(path)
        return extract(path, st)

    c = Catalog(tmp_path / "packed")
    packed, _ = first_item(c.db, source, p, read, lambda: pytest.fail("unexpected sibling enumeration"))
    assert seen == [p] and packed["kind"] == "live" and packed["livp"]
    seen.clear()
    other = Catalog(tmp_path / "loose")
    loose, _ = first_item(other.db, source, p.with_suffix(".MOV"), read, lambda: True)
    assert set(seen) == {p.with_suffix(".MOV"), p.with_suffix(".HEIC")}
    assert loose["kind"] == "live" and not loose.get("livp")
    assert {i["id"] for i in scan(root)} == {packed["id"], loose["id"]}


def test_jpeg_without_identifier_and_multiple_sources(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    b.mkdir()
    photo = io.BytesIO()
    exif = {
        "0th": {272: b"Demo Camera"},
        "Exif": {36867: b"2024:02:29 10:11:12"},
        "GPS": {1: b"N", 2: ((36, 1), (6, 1), (0, 1)), 3: b"E", 4: ((120, 1), (1, 1), (0, 1))},
    }
    Image.new("RGB", (144, 96), "#669966").save(photo, "JPEG", exif=piexif.dump(exif))
    p = a / "测试.LIVP"
    with zipfile.ZipFile(p, "x", zipfile.ZIP_DEFLATED) as z:
        z.writestr("JPEG/静态.JpEg", photo.getvalue())
        z.write(DEMO / "花开.MOV", "VIDEO/IMG.MOV")
    # A matching loose still in a different source must stay separate.
    shutil.copy2(DEMO / "花开.HEIC", b / "other.HEIC")
    c = Catalog(tmp_path / "profile")
    c.start([a, b])
    complete(c)
    assert len(c.items) == 2
    live = next(x for x in c.items.values() if x["kind"] == "live")
    assert live["status"] == "package" and not live.get("splitSource")
    assert live["date"] == "2024-02-29T10:11:12" and live["dated"]
    d = details(live)
    assert d["camera"] == "Demo Camera" and d["w"] == 144 and d["h"] == 96
    assert d["location"]["via"] == "photo" and d["location"]["latitude"] == 36.1
    assert read_point(live)["longitude"] == d["location"]["longitude"]
    with connect(c.db) as db:
        for (raw,) in db.execute("SELECT meta FROM files"):
            assert not any(word in raw for word in ("GPS", "36.1", "120.016", "JPEG/", "VIDEO/"))
    assert "signature" not in json.dumps(c.get_items(c.counter))
    f = Path(export(live, {}, "photo", tmp_path, location=False)["folder"])
    assert not details(scan(f)[0])["gps"]
    assert not list(a.glob("*.*.*"))


@pytest.mark.parametrize("fmt", ["original", "photo", "live", "live-jpg", "video", "long"])
def test_exports(tmp_path, fmt):
    source = tmp_path / "source"
    source.mkdir()
    p = package(source / "样张 1.LIVP", method=zipfile.ZIP_DEFLATED)
    p.with_suffix(".AAE").write_bytes(b"not part of a package")
    before = checksum(p)
    (item,) = scan(source)
    edit = {"start": 9, "end": 41, "key": 20, "crop": [0.1, 0.1, 0.8, 0.8], "contrast": 3}
    result = export(item, edit, fmt, tmp_path, location=False)
    out = Path(result["folder"])
    assert before == checksum(p) and len(list(source.iterdir())) == 2
    assert not list(tmp_path.glob(".luma-*"))
    if fmt == "original":
        assert result["files"] == [p.name] and checksum(out / p.name) == before
        assert scan(out)[0]["kind"] == "live"
        return
    (written,) = scan(out)
    if fmt in ("photo", "long"):
        assert written["kind"] == "photo"
        with Image.open(written["_file"]["path"]) as im:
            assert im.size == (768, 432) and im.format == "JPEG"
    else:
        m = read_movie(written["_clip"]["path"])
        assert len(m["frames"]) == 33 and m["sound"]
        assert (m["width"], m["height"]) == (768, 432)
        if fmt.startswith("live"):
            assert written["kind"] == "live" and written["status"] == "id"
            assert written["originalKey"] == pytest.approx(11 / 30, abs=0.002)
            assert written["_file"]["cid"] != item["_file"]["cid"]
            assert written["_file"]["path"].suffix == (".HEIC" if fmt == "live" else ".JPG")
        else:
            assert written["kind"] == "video"


def test_render_only_needed_member_and_reuse_cache(tmp_path, monkeypatch):
    root = tmp_path / "cold"
    root.mkdir()
    p = package(root / "01.livp")
    copied = []
    real_copy = livp._copy

    def monitor(z, entry, target):
        copied.append(target)
        return real_copy(z, entry, target)

    monkeypatch.setattr(livp, "_copy", monitor)
    d = Desktop(tmp_path / "profile")
    d.host = "localhost"
    c = d.catalog
    c.start(root)
    complete(c)
    (a,) = c.items.values()
    assert not copied
    assert read_point(a) is None and not copied
    assert not list(c.cache.folder.rglob("*.*"))
    assert c.cache.get(a, "thumb").exists()
    assert c.cache.get(a, "thumb").exists()
    assert [v.suffix for v in copied] == [".heic"]
    client = d.app.test_client()
    with client.get(d.scope + "/media/movie/" + a["id"], headers={"Range": "bytes=10-99"}) as res:
        assert res.status_code == 206 and len(res.get_data()) == 90
    assert [v.suffix for v in copied] == [".heic", ".mov"]
    m = read_movie(c.cache.get(a, "movie"))
    assert m["sound"] and len(m["frames"]) == 96
    for kind, index in (("photo", None), ("frame", 3), ("strip", None), ("long", None)):
        with Image.open(c.cache.get(a, kind, index)) as im:
            im.verify()
    assert all(not path.parent.exists() for path in copied)
    assert list(root.iterdir()) == [p]
    assert describe_item(a)["w"] == 960
    p.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="原片"):
        c.cache.get(a, "thumb")
    c.refresh()
    complete(c)
    (new,) = c.items.values()
    assert new["id"] != a["id"] and new["status"] == "error"


@pytest.mark.parametrize("source", ["loose", "id", "package"])
def test_cached_live_routes_during_disconnect_and_reconnect(tmp_path, monkeypatch, source):
    """A warm preview is readable offline. It never replaces an original for editing or export."""
    root = tmp_path / "photos"
    root.mkdir()
    if source == "loose":
        for ext in (".HEIC", ".MOV"):
            shutil.copy2(DEMO / ("花开" + ext), root / ("test" + ext))
    else:
        package(
            root / "test.LiVp",
            still="花开.HEIC" if source == "id" else "切尔西.JPG",
            method=zipfile.ZIP_DEFLATED if source == "package" else zipfile.ZIP_STORED,
        )
    before = {p.name: checksum(p) for p in root.iterdir()}
    d = Desktop(tmp_path / "profile")
    d.host = "localhost"
    c = d.catalog
    c.start(root)
    complete(c)
    (item,) = c.items.values()
    k = item["id"]
    assert item["kind"] == "live"
    c.change(k, {"edit": {"key": 24, "start": 11, "end": 53, "muted": True}})
    item = c.fetch(k)
    client = d.app.test_client()
    detail = d.scope + "/detail/" + k
    media = d.scope + "/media/"

    def response(kind, tail="", **kw):
        with client.get(media + kind + "/" + k + tail, **kw) as res:
            assert res.status_code == 200, (source, kind, res.status_code)
            return res.get_data()

    warm = {
        (kind, query): response(kind, query)
        for kind, query in [
            ("thumb", ""),
            ("photo", ""),
            ("movie", ""),
            ("photo", "?f=24"),
            ("thumb", "?f=24"),
            ("frame", "?f=17"),
            ("strip", ""),
            ("long", "?f=106011"),
        ]
    }
    original = client.get(detail).json
    assert len(original["frames"]) == 96
    assert client.get(detail + "?preview=1").json == original
    cache_files = {p: p.stat().st_mtime_ns for p in c.cache.folder.rglob("*") if p.is_file()}
    moved = tmp_path / "offline"
    root.rename(moved)
    try:
        with monkeypatch.context() as local:
            local.setattr(livp, "resources", lambda *a, **kw: pytest.fail("unexpected original decode"))
            for (kind, query), data in warm.items():
                assert response(kind, query) == data
            with client.get(media + "movie/" + k, headers={"Range": "bytes=10-99"}) as r:
                assert r.status_code == 206 and r.get_data() == warm["movie", ""][10:100]
            assert client.get(detail).status_code == 400
            timing = client.get(detail + "?preview=1")
            assert timing.status_code == 200
            assert set(timing.json) == {"cachedOnly", "frames", "duration"}
            assert timing.json["cachedOnly"] is True
            assert timing.json["frames"] == pytest.approx(original["frames"], abs=0.002)
            assert timing.json["duration"] == pytest.approx(original["duration"], abs=0.002)
            assert client.get(media + "photo/" + k + "?f=22").status_code == 400
            assert client.get(media + "long/" + k + "?f=0").status_code == 400
            with pytest.raises(ValueError, match="原片"):
                c.change(k, {"edit": {"key": 9}})
            for fmt in ("original", "live"):
                with pytest.raises(ValueError, match="原片"):
                    export(item, {}, fmt, tmp_path)
            assert c.fetch(k)["edit"]["key"] == 24
            assert cache_files == {p: p.stat().st_mtime_ns for p in c.cache.folder.rglob("*") if p.is_file()}
    finally:
        moved.rename(root)
    assert client.get(detail + "?preview=1").json == original
    assert c.cache.get(item, "movie").read_bytes() == warm["movie", ""]
    assert {p.name: checksum(p) for p in root.iterdir()} == before


def test_only_existing_preview_is_available_offline(tmp_path):
    root = tmp_path / "drive"
    root.mkdir()
    package(root / "only.livp")
    d = Desktop(tmp_path / "profile")
    d.host = "localhost"
    c = d.catalog
    c.start(root)
    complete(c)
    (item,) = c.items.values()
    thumb = c.cache.get(item, "thumb")
    moved = tmp_path / "offline"
    root.rename(moved)
    try:
        assert c.cache.get(item, "thumb") == thumb
        for kind in ("photo", "movie", "strip", "frame", "long"):
            with pytest.raises(ValueError, match="原片"):
                c.cache.get(item, kind)
        client = d.app.test_client()
        assert client.get(d.scope + "/detail/" + item["id"] + "?preview=1").status_code == 400
        assert c.cache.trim(0) == 0
        with pytest.raises(ValueError, match="原片"):
            c.cache.get(item, "thumb")
    finally:
        moved.rename(root)
    assert c.cache.get(item, "thumb").is_file()


def test_replaced_package_cannot_borrow_old_preview_or_timeline(tmp_path):
    root = tmp_path / "drive"
    root.mkdir()
    path = package(root / "test.livp")
    d = Desktop(tmp_path / "profile")
    d.host = "localhost"
    c = d.catalog
    c.start(root)
    complete(c)
    (item,) = c.items.values()
    old = {kind: c.cache.get(item, kind) for kind in ("thumb", "photo", "movie")}
    path.rename(tmp_path / "unplugged.livp")
    assert c.cache.get(item, "thumb") == old["thumb"]
    package(path, still="南极光.HEIC", clip="南极光.MOV")
    client = d.app.test_client()
    for kind in old:
        with pytest.raises(ValueError, match="变化"):
            c.cache.get(item, kind)
    with client.get(d.scope + "/detail/" + item["id"] + "?preview=1") as r:
        assert r.status_code == 400 and "变化" in r.json["error"]
    c.refresh()
    complete(c)
    (replacement,) = c.items.values()
    assert replacement["id"] != item["id"]
    assert all(c.cache.get(replacement, k) != p for k, p in old.items())
    assert details(replacement)["identifier"] != item["_file"]["cid"]


def test_recovery_and_exact_match_are_single_file_operations(tmp_path):
    root = tmp_path / "L"
    root.mkdir()
    p = package(root / "甲.livp", still="切尔西.JPG")
    twin = root / "乙.livp"
    shutil.copy2(p, twin)
    loose = p.with_suffix(".MOV")
    shutil.copy2(DEMO / "花开.MOV", loose)
    p.with_suffix(".AAE").write_bytes(b"separate")
    before = {f.name: checksum(f) for f in root.iterdir()}
    d = Desktop(tmp_path / "profile")
    d.host = "localhost"
    c = d.catalog
    c.start(root)
    complete(c)
    a = next(x for x in c.items.values() if x["name"] == p.name)
    live = [x for x in c.items.values() if x["kind"] == "live"]
    assert len(live) == 2 and auxiliary(a) == [("livp", p)]
    assert len(duplicate_groups(live, threading.Event(), lambda *_: None)) == 1
    b = d.clean.recycle
    plan = b.preview(1, "trash", [a["id"]])
    assert plan["fileCount"] == 1
    result = b.confirm(plan["token"])
    assert not p.exists() and twin.is_file() and loose.is_file() and p.with_suffix(".AAE").exists()
    (stored,) = b.list(1)
    assert stored["paths"] == [p.name] and stored["size"] == twin.stat().st_size
    with d.app.test_client().get(d.scope + "/clean/thumb/" + stored["id"] + "?g=1") as res:
        assert res.status_code == 200 and res.get_data().startswith(b"\xff\xd8")
    p.write_bytes(b"occupied")
    with pytest.raises(ValueError, match="同名"):
        b.preview(1, "restore", result["entries"])
    assert p.read_bytes() == b"occupied"
    p.unlink()
    b.confirm(b.preview(1, "restore", result["entries"])["token"])
    reload_restored(c, root, [stored])
    assert c.fetch(a["id"])["kind"] == "live"
    assert not (root / TRASH).exists()
    assert {f.name: checksum(f) for f in root.iterdir()} == before


@pytest.mark.parametrize(
    "case,status,reason",
    [
        ("missing", "missing", "缺少短片"),
        ("several", "ambiguous", "多段短片"),
        ("broken", "missing", "短片损坏"),
        ("different", "conflict", "标识冲突"),
    ],
)
def test_incomplete_motion_retains_the_still_but_cannot_pair_or_move(tmp_path, case, status, reason):
    root = tmp_path / "photos"
    root.mkdir()
    p = package(root / "1.livp", clip="南极光.MOV" if case == "different" else "")
    with zipfile.ZipFile(p, "a") as z:
        if case == "several":
            z.write(DEMO / "花开.MOV", "1.mov")
            z.write(DEMO / "南极光.MOV", "2.mov")
        elif case == "broken":
            z.writestr("1.mov", b"broken")
    shutil.copy2(DEMO / "花开.MOV", root / "1.mov")
    c = Catalog(tmp_path / "profile")
    c.start(root)
    complete(c)
    assert len(c.items) == 2
    item = next(i for i in c.items.values() if i["name"] == p.name)
    assert item["kind"] == "photo" and item["status"] == status
    assert not item["_clip"] and reason in item["livpIssue"]
    assert details(item)["w"] == 960
    assert c.cache.get(item, "photo").exists()
    with pytest.raises(ValueError, match="实况照片"):
        export(item, {}, "live", tmp_path)
    with pytest.raises(ValueError, match="确认配对"):
        Recycle(c).preview(c.counter, "trash", [item["id"]])


@pytest.mark.parametrize(
    "case",
    [
        "empty",
        "garbage",
        "no_photo",
        "bad_photo",
        "multiple",
        "many",
        "large",
        "link",
        "parent",
        "drive",
        "absolute",
        "stream",
        "encrypted",
        "unsupported",
    ],
)
def test_bad_archive_is_local_to_one_item(tmp_path, case, monkeypatch):
    root = tmp_path / "bad"
    root.mkdir()
    p = root / "bad.livp"
    if case == "empty":
        p.touch()
    elif case == "garbage":
        p.write_bytes(b"this is not a ZIP")
    elif case == "bad_photo":
        with zipfile.ZipFile(p, "x") as z:
            z.writestr("a.jpg", b"not a still")
    elif case == "unsupported":
        package(p, method=zipfile.ZIP_BZIP2)
    else:
        package(p, still=None if case == "no_photo" else "花开.HEIC")
        with zipfile.ZipFile(p, "a") as z:
            if case == "multiple":
                z.write(DEMO / "切尔西.JPG", "2.jpg")
            if case == "link":
                link = zipfile.ZipInfo("redirect")
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(link, b"test")
            if case == "many":
                for n in range(livp.MAX_ENTRIES):
                    z.writestr(str(n), b"")
            if case == "large":
                monkeypatch.setattr(livp, "MAX_STILL", (DEMO / "切尔西.JPG").stat().st_size)
            for k, name in {
                "parent": "../outside.txt",
                "drive": "C:\\outside.txt",
                "absolute": "/outside.txt",
                "stream": "file:outside.txt",
            }.items():
                if k == case:
                    z.writestr(name, b"ignore")
        if case == "encrypted":
            data = bytearray(p.read_bytes())
            data[data.index(b"PK\x01\x02") + 8] |= 1
            p.write_bytes(data)
    good = package(root / "good.LIVP", still="切尔西.JPG")
    c = Catalog(tmp_path / "profile")
    c.start(root)
    complete(c)
    current = {i["name"]: i for i in c.items.values()}
    assert len(current) == 2 and current[good.name]["kind"] == "live"
    bad = current[p.name]
    assert bad["status"] == "error" and "LIVP" in bad["livpIssue"]
    assert not bad["_clip"] and not details(bad)["frames"]
    with pytest.raises(livp.PackageError):
        c.cache.get(bad, "thumb")
    assert not (tmp_path / "outside.txt").exists() and len(list(root.iterdir())) == 2


def test_temp_files_removed_on_failure_and_crc_checked(tmp_path, monkeypatch):
    p = package(tmp_path / "one.livp")
    (item,) = scan(tmp_path)
    with pytest.raises(RuntimeError, match="failed"), livp.resources(item) as media:
        temp = media["_file"]["path"].parent
        assert sorted(f.name for f in temp.iterdir()) == ["motion.mov", "still.heic"]
        raise RuntimeError("failed")
    assert not temp.exists() and p.is_file()
    raw = bytearray(p.read_bytes())
    raw[100000] ^= 1
    p.write_bytes(raw)
    paths = []
    copy = livp._copy

    def monitor(archive, member, dest):
        paths.append(dest)
        return copy(archive, member, dest)

    monkeypatch.setattr(livp, "_copy", monitor)
    with pytest.raises(livp.PackageError), livp.resources(item):
        pytest.fail("a damaged payload must not reach the decoder")
    assert paths and all(not dest.parent.exists() for dest in paths)


@pytest.mark.parametrize("case", ["jpeg", "heic", "renamed_movie"])
def test_invalid_cover_is_never_accepted_as_a_live_pair(tmp_path, case):
    p = tmp_path / "unreadable.livp"
    with zipfile.ZipFile(p, "x", zipfile.ZIP_DEFLATED) as z:
        if case == "jpeg":
            z.writestr("still.jpg", b"\xff\xd8\xff\xd9")
        elif case == "heic":
            z.writestr("still.heic", b"\x00\x00\x00\x18ftypheic")
        else:
            z.write(DEMO / "花开.MOV", "still.heic")
        z.write(DEMO / "花开.MOV", "clip.mov")
    (item,) = scan(tmp_path)
    assert item["status"] == "error" and not item["_clip"]
    assert "照片" in item["livpIssue"]


def test_heif_with_mp4_and_renamed_replacement(tmp_path):
    source = next(x for x in scan(DEMO) if x["name"] == "花开.HEIC")
    path = tmp_path / "input"
    path.mkdir()
    movie = Path(export(source, {"muted": True}, "video", tmp_path)["folder"])
    with zipfile.ZipFile(path / "shot.livp", "x") as z:
        z.write(DEMO / "花开.HEIC", "folder/still.HEIF")
        z.write(next(movie.glob("*.mp4")), "folder/video.MP4")
    (item,) = scan(path)
    assert item["kind"] == "live" and item["status"] == "package"
    assert not item["sound"] and len(details(item)["frames"]) == 96
    c = Catalog(tmp_path / "home")
    assert not read_movie(c.cache.get(item, "movie"))["sound"]
    # Changing a member after identification must never silently substitute it.
    replacement = package(tmp_path / "new.livp", clip="入夜.MOV", still="入夜.HEIC")
    replacement.replace(path / "shot.livp")
    with pytest.raises(livp.PackageError, match="变化"), livp.resources(item):
        pytest.fail("should not have exposed changed package contents")


def test_read_only_original_and_cache_rebuild(tmp_path):
    root = tmp_path / "readonly"
    root.mkdir()
    p = package(root / "photo.livp")
    original = checksum(p)
    p.chmod(stat.S_IREAD)
    try:
        c = Catalog(tmp_path / "home")
        c.start(root)
        complete(c)
        (item,) = c.items.values()
        assert item["kind"] == "live" and len(details(item)["frames"]) == 96
        preview = c.cache.get(item, "thumb")
        before = checksum(preview)
        assert c.cache.trim(0) == 0 and not preview.exists()
        assert checksum(c.cache.get(item, "thumb")) == before
        out = Path(export(item, {}, "original", tmp_path)["folder"])
        assert checksum(out / p.name) == checksum(p) == original
        assert list(root.iterdir()) == [p]
    finally:
        p.chmod(stat.S_IWRITE | stat.S_IREAD)


def test_optional_apple_pair_parity(tmp_path):
    """Run against the same optional, non-distributed samples as test_actual_apple."""
    samples = Path("work/samples")
    if not (samples / "IMG_0527.HEIC").is_file():
        pytest.skip("external fixtures not available")
    for i, item in enumerate(scan(samples)):
        if item["kind"] != "live":
            continue
        folder = tmp_path / str(i)
        folder.mkdir()
        src = details(item)
        for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            package(
                folder / f"item-{method}.livp",
                still=item["_file"]["path"].resolve(),
                clip=item["_clip"]["path"].resolve(),
                method=method,
            )
        packed = scan(folder)
        assert len(packed) == 2
        for asset in packed:
            assert asset["kind"] == "live" and asset["status"] == "id"
            actual = details(asset)
            for key in ("frames", "identifier", "videoId", "codec", "duration", "w", "h", "gps", "camera"):
                assert actual[key] == src[key], key
            for key in ("date", "sound", "originalKey"):
                assert asset[key] == item[key]
            assert read_point(asset) == read_point(item)
            out = Path(
                export(asset, {"start": 9, "end": 72, "key": 36}, "live", tmp_path, location=False)["folder"]
            )
            (exported,) = scan(out)
            assert exported["status"] == "id" and not details(exported)["gps"]
