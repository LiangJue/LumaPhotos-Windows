import logging

import pytest

from app import media
from app.diagnostics import LOG_NAME, event_log, failure_kind


def test_error_log_excludes_input_path(tmp_path, caplog):
    source = tmp_path / "Synthetic_Name_Only.HEIC"
    source.write_bytes(b"example unreadable file")
    with caplog.at_level(logging.WARNING, logger="luma"), pytest.raises(ValueError):
        media.run(["-i", str(source), "-frames:v", "1", "-f", "null", "-"], timeout=15)
    assert "FFmpeg exited with code" in caplog.text
    assert source.name not in caplog.text and str(tmp_path) not in caplog.text


def test_rotating_log_ignores_paths_tracebacks_and_foreign_messages(tmp_path):
    handler = event_log(tmp_path)
    handler.maxBytes = 300
    logger = logging.getLogger("luma.privacy_test")
    logger.addHandler(handler)
    foreign = logging.getLogger("waitress.privacy_test")
    foreign.addHandler(handler)
    secret = "D:/私人目录/IMG_001.HEIC?token=secret123"
    try:
        for _ in range(3):
            try:
                raise PermissionError(secret)
            except PermissionError:
                logger.exception("Export failed: %s", secret, stack_info=True)
            logger.warning(secret)
            foreign.warning("unrelated %s", secret)
            logger.warning("FFmpeg exited with code %d", 23)
    finally:
        logger.removeHandler(handler)
        foreign.removeHandler(handler)
        handler.close()
    files = list(tmp_path.glob(LOG_NAME + "*"))
    assert len(files) == 2
    text = "".join(p.read_text("utf8") for p in files)
    assert "PermissionError" in text and "exit=23" in text
    assert all(
        part not in text for part in ("secret", "私人", "IMG_", "Traceback", "unrelated", str(tmp_path))
    )
    assert failure_kind(Exception(secret)) == "Error"


def test_metadata_probe_uses_local_protocols_only(tmp_path, monkeypatch):
    monkeypatch.setenv("FFREPORT", "file=details.txt")
    args = []

    def capture(command, **options):
        assert "FFREPORT" not in options["env"]
        args.extend(command)
        return media.subprocess.CompletedProcess(command, 1, stderr=b"")

    monkeypatch.setattr(media.subprocess, "run", capture)
    path = tmp_path / "empty.mov"
    assert media.hdr_filters(path, 1) == []
    assert args[-4:] == ["-protocol_whitelist", "file,pipe", "-i", str(path)]
