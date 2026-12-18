"""Regression tests for the portable release and the Windows startup dialog."""

import errno
import logging
from types import SimpleNamespace

import pytest

from app import startup
from app.diagnostics import LOG_NAME, event_log
from app.startup import Problem, StartupError, check_bundle, startup_problem
from scripts import portable, release


def bundle(root):
    for item in startup.REQUIRED:
        p = root / item
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"test")


def test_missing_dll_is_not_a_missing_browser(tmp_path, monkeypatch):
    bundle(tmp_path)
    (tmp_path / "pythonnet/runtime/Python.Runtime.dll").unlink()
    monkeypatch.setattr(startup, "runtime_status", lambda _: pytest.fail("Untrusted incomplete bundle"))
    with pytest.raises(StartupError) as info:
        check_bundle(tmp_path)
    assert startup_problem(info.value) is Problem.INCOMPLETE


@pytest.mark.parametrize("status", [0, 0x80004005, 0x80070005, OSError(), AttributeError()])
def test_installed_or_inconclusive_browser_is_not_rejected(tmp_path, monkeypatch, status):
    bundle(tmp_path)

    def probe(loader):
        assert loader == tmp_path / startup.LOADER
        if isinstance(status, Exception):
            raise status
        return status

    monkeypatch.setattr(startup, "runtime_status", probe)
    check_bundle(tmp_path)


def test_only_confirmed_absence_offers_the_runtime(tmp_path, monkeypatch):
    bundle(tmp_path)
    monkeypatch.setattr(startup, "runtime_status", lambda _: 0x80070002)
    with pytest.raises(StartupError) as info:
        check_bundle(tmp_path)
    assert startup_problem(info.value) is Problem.RUNTIME
    assert all("WebView2" not in issue.value for issue in Problem if issue is not Problem.RUNTIME)
    opened = []
    answer = [7, 6]  # No, then Yes.
    ui = SimpleNamespace(MessageBoxW=lambda *args: answer.pop(0))
    monkeypatch.setattr(startup.ctypes, "windll", SimpleNamespace(user32=ui), raising=False)
    monkeypatch.setattr(startup.os, "startfile", opened.append, raising=False)
    startup.show_problem(Problem.RUNTIME, tmp_path / LOG_NAME)
    assert not opened
    startup.show_problem(Problem.RUNTIME, tmp_path / LOG_NAME)
    assert opened == [startup.WEBVIEW_DOWNLOAD]


def test_bridge_errors_do_not_blame_installed_webview():
    err = RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize from X:/Private.dll")
    assert startup_problem(err) is Problem.BRIDGE
    failed = Exception()
    failed.HResult = 0x80131515 - (1 << 32)
    outer = RuntimeError("generic initialization error")
    outer.__cause__ = failed
    assert startup_problem(outer) is Problem.BLOCKED
    assert startup_problem(RuntimeError("random error")) is Problem.OTHER
    assert startup_problem(PermissionError()) is Problem.ACCESS
    assert startup_problem(OSError(errno.ENOSPC, "No space")) is Problem.DISK


def test_startup_log_allows_only_public_reason_codes(tmp_path):
    handler = event_log(tmp_path)
    logger = logging.getLogger("luma.startup-test")
    logger.addHandler(handler)
    secret = r"D:\photos\Private-name.HEIC"
    try:
        try:
            raise RuntimeError(secret)
        except RuntimeError:
            for code in ("BRIDGE", secret):
                logger.exception("Startup failed", extra={"startup_code": code})
    finally:
        logger.removeHandler(handler)
        handler.close()
    content = (tmp_path / LOG_NAME).read_text("utf8")
    assert content.count("startup=") == 1 and "startup=BRIDGE" in content
    assert "Private" not in content


def test_portable_guard_requires_reviewed_resources_and_ffmpeg(monkeypatch, tmp_path):
    for name in startup.REQUIRED:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(name.encode("ascii"))
    ffmpeg = tmp_path / "imageio_ffmpeg/binaries/ffmpeg.exe"
    ffmpeg.parent.mkdir(parents=True)
    ffmpeg.write_bytes(b"fixture")
    monkeypatch.setattr(release, "FFMPEG_SHA256", release.digest(ffmpeg))
    monkeypatch.setattr(portable, "checked_resources", lambda _: {"web/index.html"})
    data = {p.relative_to(tmp_path).as_posix(): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def verify():
        archive = SimpleNamespace(toc={k: ("b",) for k in data}, extract=data.__getitem__)
        portable.verify_archive(archive, tmp_path)

    verify()
    for unwanted in ("unlisted.jpg", "db.sqlite3", "work/unlisted.txt", "../user", "other.exe"):
        data[unwanted] = b"unexpected"
        with pytest.raises(ValueError):
            verify()
        del data[unwanted]
    data["web/index.html"] = b"changed"
    with pytest.raises(ValueError, match="Changed resource"):
        verify()
    data["imageio_ffmpeg/binaries/ffmpeg.exe"] = b"changed codec"
    with pytest.raises(ValueError, match="FFmpeg"):
        verify()
    del data[startup.LOADER]
    with pytest.raises(ValueError, match="Missing viewer components"):
        verify()
