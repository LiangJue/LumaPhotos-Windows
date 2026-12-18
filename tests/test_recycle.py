"""Every mutation in these tests is scoped to pytest's own temporary directory."""

import hashlib
import shutil
import time
from pathlib import Path

import pytest

from app import trash
from app.catalog import Catalog
from app.trash import TRASH, Recycle, guard_path


def loaded(path, db):
    lib = Catalog(db)
    lib.start(path)
    end = time.time() + 10
    while time.time() < end and lib.state["phase"] not in ("ready", "error"):
        time.sleep(0.015)
    assert lib.state["phase"] == "ready", lib.state
    return lib, Recycle(lib)


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "测试 · library"
    src = root / "202509__"
    src.mkdir(parents=True)
    for ext in (".HEIC", ".MOV"):
        shutil.copy2(Path("demo") / ("花开" + ext), src / ("IMG_1234" + ext))
    (src / "IMG_1234.AAE").write_bytes(b"sidecar")
    shutil.copy2(Path("demo") / "切尔西.JPG", src / "Screenshot-2025-10-09.jpg")
    lib, bin = loaded(root, tmp_path / "db")
    ids = {a["kind"]: k for k, a in lib.items.items()}
    return root, src, lib, bin, ids


def fingerprint(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}


def test_live_undo_and_restart(tree, tmp_path):
    root, src, c, b, ids = tree
    orig = fingerprint(src)
    k = ids["live"]
    plan = b.preview(1, "trash", [k], [ids["photo"]])
    assert plan["fileCount"] == 3 and not (root / TRASH).exists()
    result = b.confirm(plan["token"])
    assert len(fingerprint(src)) == 1 and k not in c.items
    with pytest.raises(ValueError):
        b.confirm(plan["token"])
    c1, b1 = loaded(root, tmp_path / "db")
    assert len(c1.items) == 1 and len(b1.list(1)) == 1
    b1.confirm(b1.preview(1, "restore", result["entries"])["token"])
    assert not b1.list(1) and fingerprint(src) == orig
    assert not (root / TRASH).exists()


def test_screenshot_and_empty(tree):
    root, src, c, b, ids = tree
    k = ids["photo"]
    assert c.items[k]["shot"] == "likely"
    orig = fingerprint(src)
    r = b.confirm(b.preview(1, "trash", [k])["token"])
    assert len(fingerprint(src)) == 3
    with pytest.raises(ValueError, match="确认文字"):
        b.confirm(b.preview(1, "purge", r["entries"])["token"], "")
    assert b.list(1)
    b.confirm(b.preview(1, "purge", r["entries"])["token"], "删除1项")
    assert not b.list(1) and not (root / TRASH).exists()
    assert all(orig[n] == v for n, v in fingerprint(src).items())


def test_stale_file_invalidates_approval(tree):
    root, src, _c, b, ids = tree
    p = b.preview(1, "trash", [ids["live"]])
    (src / "IMG_1234.MOV").write_bytes(b"changed")
    with pytest.raises(ValueError):
        b.confirm(p["token"])
    assert not (root / TRASH).exists()


def test_keep_must_survive_review(tree):
    _root, src, _c, b, ids = tree
    p = b.preview(1, "trash", [ids["photo"]], [ids["live"]])
    (src / "IMG_1234.MOV").unlink()
    with pytest.raises((ValueError, OSError)):
        b.confirm(p["token"])
    assert (src / "Screenshot-2025-10-09.jpg").exists()
    with pytest.raises(ValueError):
        b.preview(1, "trash", [ids["live"]], [ids["live"]])


@pytest.mark.parametrize(
    "field,value", [("favorite", True), ("stars", 3), ("edit", {"exposure": 24}), ("note", "保留")]
)
def test_protection_even_after_review(tree, field, value):
    root, _src, c, b, ids = tree
    k = ids["live"]
    p = b.preview(1, "trash", [k])
    c.change(k, {field: value})
    with pytest.raises(ValueError, match="保护"):
        b.confirm(p["token"])
    assert not (root / TRASH).exists()


def test_no_overwrite_on_restore(tree):
    _root, src, _c, b, ids = tree
    r = b.confirm(b.preview(1, "trash", [ids["live"]])["token"])
    (src / "IMG_1234.MOV").write_bytes(b"new recording")
    with pytest.raises(ValueError, match="没有覆盖"):
        b.preview(1, "restore", r["entries"])
    assert (src / "IMG_1234.MOV").read_bytes() == b"new recording" and len(b.list(1)) == 1


def test_rollback_on_locked_movie(tree, monkeypatch):
    _root, src, _c, b, ids = tree
    orig = fingerprint(src)
    real = trash.safe_move

    def simulate_locked(a, t):
        if a.suffix.lower() == ".mov":
            raise PermissionError("simulated")
        real(a, t)

    monkeypatch.setattr(trash, "safe_move", simulate_locked)
    with pytest.raises(ValueError, match="回滚"):
        b.confirm(b.preview(1, "trash", [ids["photo"], ids["live"]])["token"])
    assert orig == fingerprint(src) and not b.list(1)


def test_reject_path_escape(tree):
    root, _src, _c, b, _ids = tree
    for path in ("../escape.jpg", "D:\\bad.jpg", "./.luma-trash/d/a.jpg", "hi.exe", "file:bad.jpg"):
        with pytest.raises(ValueError):
            guard_path(root, path)
    with pytest.raises(ValueError):
        b.preview(1, "trash", ["0" * 32])


def test_stale_library_after_refresh(tree):
    root, _src, c, b, ids = tree
    p = b.preview(1, "trash", [ids["live"]])
    c.home_screen()
    with pytest.raises(ValueError):
        b.confirm(p["token"])
    assert not (root / TRASH).exists()


def test_replaced_drive_blocks_stale_approval(tree):
    root, src, _c, b, ids = tree
    p = b.preview(1, "trash", [ids["live"]])
    absent = root.parent / "offline-original"
    # Both names are inside pytest's temporary directory.
    assert root.resolve().parent == absent.parent.resolve() and not absent.exists()
    root.rename(absent)
    root.mkdir()
    with pytest.raises(ValueError, match="硬盘"):
        b.confirm(p["token"])
    assert sorted(x.suffix for x in (absent / src.name).iterdir()) == [".AAE", ".HEIC", ".MOV", ".jpg"]
    assert not (root / TRASH).exists()


def test_mixed_journal_after_interrupted_rename(tree, tmp_path):
    root, src, _c, b, ids = tree
    before = fingerprint(src)
    res = b.confirm(b.preview(1, "trash", [ids["live"]])["token"])
    # Simulate a restore that stopped after the first file.
    moved = next((root / TRASH).rglob("*.HEIC"))
    assert moved.resolve().is_relative_to(tmp_path.resolve()) and not (src / moved.name).exists()
    moved.rename(src / moved.name)
    _lib, b2 = loaded(root, tmp_path / "db")
    with pytest.raises(ValueError):
        b2.preview(1, "purge", res["entries"])
    b2.confirm(b2.preview(1, "restore", res["entries"])["token"])
    assert fingerprint(src) == before and not b2.list(1)


def test_manual_change_in_trash_blocks_purge(tree):
    root, _src, _c, b, ids = tree
    res = b.confirm(b.preview(1, "trash", [ids["live"]])["token"])
    plan = b.preview(1, "purge", res["entries"])
    next((root / TRASH).rglob("*.MOV")).write_bytes(b"replaced in recycle area")
    with pytest.raises(ValueError):
        b.confirm(plan["token"], "删除1项")
    assert len(list((root / TRASH).rglob("IMG*"))) == 3


def test_last_review_supersedes_first(tree):
    _root, src, _c, b, ids = tree
    multi = b.preview(1, "trash", [ids["photo"], ids["live"]])
    only = b.preview(1, "trash", [ids["photo"]], [ids["live"]])
    with pytest.raises(ValueError):
        b.confirm(multi["token"])
    b.confirm(only["token"])
    assert (src / "IMG_1234.MOV").is_file()


def test_locked_resource_preflight(tree, monkeypatch):
    root, _src, _c, b, ids = tree
    removed = b.confirm(b.preview(1, "trash", [ids["live"]])["token"])

    def lock_movie(files):
        assert len(files) == 3
        raise ValueError("模拟文件占用")

    monkeypatch.setattr(trash, "check_purge_access", lock_movie)
    with pytest.raises(ValueError, match="占用"):
        b.confirm(b.preview(1, "purge", removed["entries"])["token"], "删除1项")
    assert len(list((root / TRASH).rglob("IMG*"))) == 3


def test_with_raw(tree):
    root, src, _c, b, ids = tree
    (src / "IMG_1234.DNG").write_bytes(b"test RAW placeholder")
    with pytest.raises(ValueError, match="RAW"):
        b.preview(1, "trash", [ids["live"]])
    assert not (root / TRASH).exists()
