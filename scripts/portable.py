"""Build the optional single-file viewer and verify the archive before releasing it."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

from app.startup import REQUIRED
from scripts import release

EXE = f"{release.label}-Portable-x64.exe"
NOTICES = ("LICENSE", "PRIVACY.md", "THIRD_PARTY.md", "SECURITY.md")


def checked_resources(root):
    names = {"app.ico", "ui/pictures/mark.png", *NOTICES}
    for folder in ("web", "guide", "demo", "practice", "app/atlas"):
        names.update(p.relative_to(root).as_posix() for p in (root / folder).rglob("*") if p.is_file())
    guide = (root / "guide/使用说明.html").read_text("utf8")
    screens = set(re.findall(r'src="\.\./(docs/screens/[a-z0-9-]+\.webp)"', guide))
    if len(screens) != 22:
        raise ValueError("Missing manual illustrations")
    return names | screens


def verify_archive(archive, root):
    expected = checked_resources(root)
    files = {}
    for key, metadata in archive.toc.items():
        if metadata[-1] not in ("x", "b", "Z"):
            continue
        file = PureWindowsPath(key)
        name = file.as_posix()
        if file.anchor or ".." in file.parts or name in files:
            raise ValueError(f"Invalid package entry: {name}")
        if name not in expected and (
            file.parts[0] in ("web", "guide", "app", "practice", "demo", "docs", "ui", "work")
            or file.suffix.lower() in {
                ".jpg", ".jpeg", ".heic", ".png", ".webp", ".ico", ".mov", ".mp4", ".livp",
                ".log", ".sqlite3", ".db", ".pem", ".key", ".env",
            }
        ):
            raise ValueError(f"Unexpected resource: {name}")
        files[name] = key
    if not (set(REQUIRED) | expected) <= files.keys():
        raise ValueError("Missing viewer components or offline resources")
    programs = [name for name in files if name.lower().endswith(".exe")]
    if len(programs) != 1 or not programs[0].startswith("imageio_ffmpeg/binaries/"):
        raise ValueError("Expected the bundled FFmpeg only")

    def digest(name):
        return hashlib.sha256(archive.extract(files[name])).hexdigest()

    if digest(programs[0]) != release.FFMPEG_SHA256:
        raise ValueError("Unverified FFmpeg")
    for name in expected:
        if digest(name) != release.digest(root / name):
            raise ValueError(f"Changed resource: {name}")


def build():
    from PyInstaller.archive.readers import CArchiveReader

    release.source_files()
    release.web_inputs()
    output = release.release / EXE
    if output.exists():
        raise FileExistsError(output)
    if os.name != "nt" or sys.maxsize < 2**32:
        raise OSError("Use 64-bit Windows")
    work = release.base / "work"
    work.mkdir(exist_ok=True)
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="portable-", dir=work) as temp:
        path = Path(temp).resolve()
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--distpath", str(path / "dist"),
             "--workpath", str(path / "build"), "LumaPhotos.spec", "--", "--portable"],
            cwd=release.base,
            check=True,
        )
        candidate = path / "dist" / EXE
        if not candidate.is_file() or set(candidate.parent.iterdir()) != {candidate}:
            raise ValueError("Expected a single Windows executable")
        verify_archive(CArchiveReader(str(candidate)), release.base)
        candidate.rename(output)
    print(release.digest(output), output.name)


if __name__ == "__main__":
    build()
