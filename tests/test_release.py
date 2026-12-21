"""The local working directory and a source distribution have different scopes."""

import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest

from scripts import installer, portable, release


def test_archive_preserves_nested_files_and_ignores_plain_directories(tmp_path):
    folder = tmp_path / "Windows"
    nested = folder / "_internal" / "离线说明"
    nested.mkdir(parents=True)
    (nested / "guide.txt").write_bytes(b"sample")
    dest = tmp_path / "test.zip"
    release.archive(dest, [(p, p.relative_to(tmp_path)) for p in folder.rglob("*")])
    with zipfile.ZipFile(dest) as z:
        assert z.namelist() == ["Windows/_internal/离线说明/guide.txt"]
        assert z.read(z.namelist()[0]) == b"sample"
    with pytest.raises(ValueError):
        release.archive(tmp_path / "invalid.zip", [(nested / "guide.txt", Path("../outside.txt"))])


def test_failed_packaging_removes_only_new_temp_outputs(tmp_path, monkeypatch):
    def fail_after_staging(_candidate, _sources, staging):
        (staging / "incomplete.zip").write_bytes(b"partial")
        raise ValueError("interrupted")

    prior = tmp_path / "previous.zip"
    prior.write_bytes(b"original")
    monkeypatch.setattr(release, "release", tmp_path)
    monkeypatch.setattr(release, "verify_runtime", lambda _: None)
    monkeypatch.setattr(release, "assemble", fail_after_staging)
    with pytest.raises(ValueError, match="interrupted"):
        release.package(tmp_path, [])
    assert list(tmp_path.iterdir()) == [prior] and prior.read_bytes() == b"original"


def test_manifest_is_portable_and_excludes_local_only_data():
    files = {p.relative_to(release.base).as_posix() for p in release.source_files()}
    assert {"app/opening.py", "ui/drop.tsx", "docs/开发路线.md", "app/atlas/earth.luma"} <= files
    assert not any(
        f.startswith(("work/", "release/", ".venv/", "node_modules/", "流光相册-"))
        or f.endswith((".pyc", ".sqlite3", ".exe", ".env", ".log"))
        for f in files
    )
    features = json.loads((release.base / "docs/features.json").read_text(encoding="utf8"))
    manual = (release.base / "docs/help.template.html").read_text(encoding="utf8")
    assert len(features) == 60
    assert len([f for f in features if f.get("help")]) == 28
    for f in features:
        if f.get("help"):
            assert 'id="' + f["help"] + '"' in manual


def test_packaging_refuses_accidental_media_and_temporary_files(tmp_path, monkeypatch):
    for file in release.source_files():
        rel = file.relative_to(release.base)
        dest = tmp_path / rel
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(file, dest)
    monkeypatch.setattr(release, "base", tmp_path)
    assert release.source_files()
    for path in (
        "demo/unlisted.JPG",
        "demo/unlisted.LiVp",
        "app/private.sqlite3",
        "practice/.luma-trash/picture.JPG",
        "docs/私人笔记.md",
        "docs/screens/private.webp",
        "guide/notes.txt",
        "tests/local.py",
        "app/run.log",
    ):
        item = tmp_path / path
        item.parent.mkdir(exist_ok=True, parents=True)
        item.write_bytes(b"unlisted sample")
        with pytest.raises(ValueError):
            release.source_files()
        item.unlink()
        if item.parent.name == ".luma-trash":
            item.parent.rmdir()
    for name in [
        "docs/screens/054-start.webp",
        "app/atlas/earth.luma",
        "ui/pictures/mark.png",
        "app.ico",
        "demo/花开.HEIC",
    ]:
        p = tmp_path / name
        original = p.read_bytes()
        p.write_bytes(b"changed content")
        with pytest.raises(ValueError):
            release.source_files()
        p.write_bytes(original)


def test_build_rejects_private_files_and_does_not_implicitly_ship_work(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "base", tmp_path)
    web = tmp_path / "web"
    assets = web / "assets"
    assets.mkdir(parents=True)
    (web / "index.html").write_text("test", "utf8")
    (assets / "index-test1234.js").write_text("test", "utf8")
    release.web_inputs()
    for f in (web / "cache.sqlite3", assets / "vacation-test1234.jpg", assets / "index.js.map"):
        f.write_bytes(b"not allowed")
        with pytest.raises(ValueError):
            release.web_inputs()
        f.unlink()


def test_release_documents_and_version():
    files = {p.relative_to(release.base).as_posix() for p in release.source_files()}
    assert {"LICENSE", "THIRD_PARTY.md", "PRIVACY.md", "SECURITY.md", "requirements-build.txt"} <= files
    for filename in ("main.py", "scripts/version.rc", "ui/menus.tsx", "guide/使用说明.html", "README.md"):
        assert release.version in (release.base / filename).read_text("utf8")
    assert "GPL-2.0-or-later" in (release.base / "CONTRIBUTING.md").read_text("utf8")
    assert json.loads((release.base / "package.json").read_text("utf8"))["license"] == "GPL-2.0-or-later"
    # During local testing the buttons must still point to real downloads.
    log = (release.base / "CHANGELOG.md").read_text("utf8")
    published = re.findall(
        r"^## \[([\d.]+)\]\(https://github\.com/LiangJue/LumaPhotos-Windows/releases/tag/v\1\)", log, re.MULTILINE
    )[0]
    if published != release.version:
        assert log.startswith(f"# 版本记录\n\n## {release.version} · 未发布\n")
    for name in ("README.md", "README.en.md"):
        intro = (release.base / name).read_text("utf8")
        assert release.version in intro
        if published != release.version:
            assert f"/releases/download/v{release.version}/" not in intro
        for asset in (installer.SETUP, portable.EXE):
            asset = asset.replace(release.version, published)
            link = f"https://github.com/LiangJue/LumaPhotos-Windows/releases/download/v{published}/{asset}"
            assert intro.count(f'href="{link}"') == 2
            assert f'href="{link}"><img' in intro
        assert f"{release.label}-Windows-x64.zip" not in intro
        assert f"LumaPhotos-{published}-Windows-x64.zip" not in intro
        assert f"/releases/tag/v{published}" in intro
        assert "npm.cmd" not in intro and "pip install" not in intro
