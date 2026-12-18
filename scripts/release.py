"""Create reproducible-scope portable and source archives without including any working data."""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

base = Path(__file__).resolve().parents[1]
version = json.loads((base / "package.json").read_text("utf-8"))["version"]
label = "LumaPhotos-" + version
release = base / "release"
folder = release / label

# These folders are passed to PyInstaller as well as the source packager.
# Do not silently ship a local photo, recovery folder or generated cache.
ALLOWED = {
    "app": {".py", ".luma", ".gz"},
    "ui": {".tsx", ".ts", ".css", ".html", ".jpg", ".png"},
    "scripts": {".py", ".mjs", ".rc"},
    "tests": {".py"},
    "docs": {".md", ".webp", ".html", ".json", ".txt"},
    "guide": {".html", ".txt"},
    "demo": {".heic", ".mov", ".jpg"},
    "practice": {".heic", ".mov", ".jpg", ".png"},
}


ROOT_FILES = (
    "LICENSE",
    "README.md",
    "README.en.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "PRIVACY.md",
    "THIRD_PARTY.md",
    ".gitattributes",
    ".gitignore",
    ".prettierrc.json",
    "main.py",
    "app.ico",
    "LumaPhotos.spec",
    "build.ps1",
    "requirements.txt",
    "requirements-build.txt",
    "package.json",
    "tsconfig.json",
    "package-lock.json",
)
ASSET_DIRS = ("demo", "practice", "app/atlas", "docs/screens", "ui/pictures")
FFMPEG_SHA256 = "3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec"


def source_files():
    sources = [base / name for name in ROOT_FILES]
    for sub, extensions in ALLOWED.items():
        directory = base / sub
        if directory.is_symlink() or directory.is_junction():
            raise ValueError(f"Release inputs must be local directories: {sub}")
        for f in sorted(directory.rglob("*")):
            rel = f.relative_to(base)
            if f.is_symlink() or f.is_junction():
                raise ValueError(f"Remove links from release inputs: {rel}")
            if "__pycache__" in rel.parts or f.suffix == ".pyc":
                continue
            if any(part.startswith(".") for part in rel.parts):
                raise ValueError(f"Unexpected hidden path in release inputs: {rel}")
            if f.is_file():
                if f.suffix.lower() not in extensions:
                    raise ValueError(f"Unexpected file in release inputs: {rel}")
                sources.append(f)
    if not all(f.is_file() and not f.is_symlink() for f in sources):
        raise FileNotFoundError("Missing source archive input")
    samples = json.loads((base / "docs" / "sample-files.json").read_text("utf-8"))
    for sub in ASSET_DIRS:
        actual = {
            f.relative_to(base / sub).as_posix(): digest(f) for f in sources if f.is_relative_to(base / sub)
        }
        if actual != samples[sub]:
            raise ValueError(f"Unexpected or modified assets in {sub}")
    listed = {p.relative_to(base).as_posix() for p in sources}
    if listed != set(samples["approved"]) or digest(base / "app.ico") != samples["icon"]:
        raise ValueError("Release inputs changed. Review docs/sample-files.json before packaging.")
    return sources


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive(dest, entries):
    with zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for path, relative in entries:
            if path.is_symlink() or path.is_junction() or relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Invalid archive input: {relative}")
            if path.is_dir():
                continue
            if not path.is_file():
                raise FileNotFoundError(relative)
            out.write(path, relative.as_posix())
    with zipfile.ZipFile(dest, "r") as check:
        if check.testzip() is not None:
            raise ValueError("Archive verification failed")
        print(dest.name, len(check.namelist()), dest.stat().st_size, flush=True)


def web_inputs():
    web = base / "web"
    if not (web / "index.html").is_file() or web.is_symlink() or web.is_junction():
        raise ValueError("Missing local Vite build")
    for p in web.rglob("*"):
        rel = p.relative_to(web).as_posix()
        if (
            p.is_symlink()
            or p.is_junction()
            or not re.fullmatch(r"index\.html|assets|assets/[a-zA-Z0-9_-]+-[\w-]{8}\.(?:js|css|jpg)", rel)
        ):
            raise ValueError(f"Unexpected file in web build: {rel}")
        if p.suffix == ".jpg" and digest(p) not in {
            digest(pic) for pic in (base / "ui/pictures").glob("*.jpg")
        }:
            raise ValueError("Unapproved asset in web build")


def verify_runtime(candidate):
    """Check staged resources, including the exact FFmpeg from the locked wheel."""
    if not candidate.is_relative_to((base / "work").resolve()) or not (candidate / "流光相册.exe").is_file():
        raise ValueError("Invalid staging directory")
    web_inputs()
    if {p.name for p in candidate.iterdir()} != {"流光相册.exe", "_internal"}:
        raise ValueError("Unexpected top-level file in runtime")
    internal = candidate / "_internal"
    codecs = list(internal.glob("imageio_ffmpeg/binaries/*.exe"))
    if len(codecs) != 1 or digest(codecs[0]) != FFMPEG_SHA256:
        raise ValueError("Unverified FFmpeg. Check the pinned imageio-ffmpeg wheel and environment.")

    def manifest(root, sub):
        return {p.relative_to(root).as_posix(): digest(p) for p in (root / sub).rglob("*") if p.is_file()}

    for group in ("guide", "demo", "practice", "app/atlas", "web"):
        if manifest(internal, group) != manifest(base, group):
            raise ValueError(f"Unexpected staged files in {group}")
    manual = (internal / "guide" / "使用说明.html").read_text("utf8")
    screens = set(re.findall(r'src="\.\./(docs/screens/[a-z0-9-]+\.webp)"', manual))
    if len(screens) != 22:
        raise ValueError("Incomplete offline help")
    approved = screens | {"ui/pictures/mark.png", "app.ico"}
    for name in approved:
        if digest(internal / name) != digest(base / name):
            raise ValueError(f"Unverified resource {name}")
    for p in candidate.rglob("*"):
        if (
            p.is_symlink()
            or p.is_junction()
            or p.suffix.lower() in {".db", ".sqlite3", ".log", ".pem", ".key"}
        ):
            raise ValueError("Unapproved local data in portable build")
        if p.suffix.lower() in {".jpg", ".jpeg", ".webp", ".png", ".heic", ".mov", ".mp4", ".ico"}:
            rel = p.relative_to(internal)
            if rel.parts[0] not in {"practice", "demo", "web"} and rel.as_posix() not in approved:
                raise ValueError("Unexpected media in portable build")


def package(candidate, sources):
    verify_runtime(candidate)
    # A failed archive or CRC check must leave no partial release blocking a retry.
    with tempfile.TemporaryDirectory(prefix="candidate-", dir=release) as job:
        staged = Path(job).resolve()
        if staged.parent != release.resolve():
            raise ValueError("Unexpected packaging path")
        assemble(candidate, sources, staged)
        outputs = list(staged.iterdir())
        if any((release / p.name).exists() for p in outputs):
            raise FileExistsError("An existing release will not be replaced")
        for p in outputs:
            p.rename(release / p.name)


def assemble(candidate, sources, release):
    folder = release / label
    shutil.copytree(candidate, folder)
    for name in ("LICENSE", "THIRD_PARTY.md", "PRIVACY.md", "SECURITY.md", "CHANGELOG.md"):
        shutil.copy2(base / name, folder / name)
    (folder / "开始使用.txt").write_text(
        "流光相册 " + version + "　·　Windows 10/11 x64\n\n"
        "1. 完整解压，保留 _internal 文件夹。双击 流光相册.exe，点“体验实况照片”即可看花开。点“浏览全部样张”返回网格。\n"
        "2. 点“打开文件”或拖入一张照片、一段视频。只读同层，优先核对实况配对。点“打开文件夹”可用 Ctrl 多选多个目录，合看子文件夹。\n"
        "3. 在图库选照片 → 加入相簿，或点“精选集 → 我的相簿”创建相簿和文件夹。照片只保存引用，不重复复制。从相簿移除不会移动原件。\n"
        "4. 大图库首次载入时，可以先看已核对的照片和实况，等配对完成后再选片和编辑。可以暂停或继续读取。\n"
        "5. 精选集 → 相似照片。候选很多时建议先查最近 120 张，继续分批或确认后查找全部。在图库顶部可暂停或继续。查找不会自动移动文件。\n"
        "6. 精选集 → 地点与旅程。地图逐步显示整座图库的拍摄点。旅程在位置检查完成后自动整理，0.5.0 至 0.5.5 的位置索引可直接复用。\n"
        "7. 点旅程封面看目的地照片。点卡片下方的“看路线”进入详细路线，用左右箭头逐站回看，点时间看本站照片。选“按城市”可合看。途中照片单独保留，点“整理旅程 → 调整停留点”可更正。地名根据离线资料估算，编号仅代表拍摄顺序。来源与许可见使用说明。\n"
        "8. 确认移入最近删除会把原件和附件移入各自来源的 .luma-trash，仍占硬盘空间。重新打开原目录，从“精选集 → 最近删除”恢复。永久删除不可撤销，请保留备份。\n\n"
        "详细说明与功能地图可从程序里打开，也可直接查看 _internal\\guide 目录。\n"
        "需要 Microsoft Edge WebView2 运行时，通常已内置于 Windows 11。本包已含 FFmpeg、HEIF 和离线地图。\n本版本免费开源，程序未经签名。导出的实况已在 Windows 重新读入，未完成 iPhone 实机回导验证。\n",
        encoding="utf-8-sig",
    )
    runtime = release / (label + "-Windows-x64.zip")
    archive(runtime, [(f, f.relative_to(release)) for f in sorted(folder.rglob("*"))])
    src = release / (label + "-Source.zip")
    archive(src, [(f, Path("LumaPhotos") / f.relative_to(base)) for f in sources])
    (release / (label + "-SHA256.txt")).write_text(
        "".join(
            digest(f) + "  " + f.relative_to(release).as_posix() + "\n"
            for f in (runtime, src, folder / "流光相册.exe")
        ),
        encoding="utf-8",
    )


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m scripts.release --check | --build | candidate-directory")
    sources = source_files()
    if sys.argv[1] == "--check":
        print(f"Reviewed {len(sources)} source files")
        return
    web_inputs()
    release.mkdir(exist_ok=True)
    if folder.exists() or any(
        (release / (label + suffix)).exists() for suffix in ("-Source.zip", "-Windows-x64.zip", "-SHA256.txt")
    ):
        raise SystemExit("Refusing to overwrite an existing release. Use a new version.")
    if sys.argv[1] != "--build":
        package((base / sys.argv[1]).resolve(), sources)
        return
    work = base / "work"
    work.mkdir(exist_ok=True)
    # Only the per-run staging directory and PyInstaller intermediates are
    # temporary. User data, app previews, and earlier releases live elsewhere.
    with tempfile.TemporaryDirectory(prefix="bundle-", dir=work) as job:
        path = Path(job)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--distpath",
                str(path / "dist"),
                "--workpath",
                str(path / "freeze"),
                "LumaPhotos.spec",
            ],
            check=True,
            cwd=base,
        )
        package(path / "dist" / "LumaPhotos", sources)


if __name__ == "__main__":
    main()
