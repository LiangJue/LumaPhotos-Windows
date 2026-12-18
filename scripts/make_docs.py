"""Generate the offline HTML guides, reusing the same local lossless screenshots."""

import json
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
out = HERE / "guide"
out.mkdir(exist_ok=True)
source = HERE / "docs"


icon = "../ui/pictures/mark.png"
features = (source / "features.json").read_text(encoding="utf-8")
entries = json.loads(features)
assert len(entries) == 60 and len({v["source"] for v in entries}) == 60
assert all(a["source"].startswith("https://support.apple.com/") for a in entries)
album = (
    (source / "map.template.html")
    .read_text(encoding="utf8")
    .replace("@@features@@", features)
    .replace("@@icon@@", icon)
)
(out / "功能地图.html").write_text(album, encoding="utf8", newline="\n")
manual = (source / "help.template.html").read_text(encoding="utf8").replace("@@icon@@", icon)
for tag, filename in [
    ("welcome", "054-start.webp"),
    ("firstlive", "054-live.webp"),
    ("pinned", "054-pinned.webp"),
    ("paused", "054-paused.webp"),
    ("placemap", "051-map.webp"),
    ("placedays", "054-route.webp"),
    ("placemanage", "051-index.webp"),
    ("outings", "054-trips.webp"),
    ("citystop", "054-return.webp"),
    ("viaedit", "053-correct.webp"),
    ("travelprefs", "051-settings.webp"),
    ("placeone", "05-single.webp"),
    ("unified", "04-unified.webp"),
    ("albums", "04-albums.webp"),
    ("members", "04-inside.webp"),
    ("previews", "054-index.webp"),
    ("estimate", "041-estimate.webp"),
    ("gallery", "03-gallery.webp"),
    ("editor", "05-edit.webp"),
    ("shots", "03-screens.webp"),
    ("choice", "03-selected.webp"),
    ("compare", "03-compare.webp"),
]:
    p = source / "screens" / filename
    assert p.exists() and p.stat().st_size > 5000, p
    manual = manual.replace("@@" + tag + "@@", "../docs/screens/" + filename)
keys = [
    ("进入选择或切换勾选", "Ctrl + 单击"),
    ("连续选择", "Shift + 单击"),
    ("选择模式切换全选", "Ctrl + A"),
    ("选片大图中勾选", "空格"),
    ("选片大图中勾选并前进", "Delete"),
    ("相簿选择时核对解除引用", "Delete"),
    ("图库选择时打开移除核对单", "Delete"),
    ("对比选择首选", "1 / 2"),
    ("对比时也保留右图", "K"),
    ("对比同步缩放", "Z"),
    ("打开文件夹", "Ctrl + O"),
    ("打开单个文件", "Ctrl + Shift + O"),
    ("搜索当前范围", "Ctrl + F"),
    ("刷新图库", "F5"),
    ("全屏", "F11"),
    ("前后切图或逐帧", "←  →"),
    ("播放 / 暂停", "空格"),
    ("查看信息", "I"),
    ("添加或取消收藏", "F"),
    ("进入编辑", "E"),
    ("设当前帧为封面", "K"),
    ("撤销 / 重做", "Ctrl + Z / Y"),
    ("编辑完成或单张导出", "Ctrl + S"),
    ("返回上层", "Esc"),
]
manual = manual.replace("@@keys@@", "".join("<div>" + k + "<kbd>" + v + "</kbd></div>" for k, v in keys))
assert "@@" not in manual + album
(out / "使用说明.html").write_text(manual, encoding="utf8", newline="\n")
for file in ["素材与组件.txt"]:
    shutil.copy2(source / file, out / file)
notice = out / "licenses"
notice.mkdir(exist_ok=True)
for package in (
    "Flask",
    "Werkzeug",
    "markupsafe",
    "Jinja2",
    "blinker",
    "click",
    "itsdangerous",
    "pillow",
    "pillow-heif",
    "pywebview",
    "pythonnet",
    "clr-loader",
    "pycparser",
    "cffi",
    "typing-extensions",
    "waitress",
    "bottle",
    "imageio-ffmpeg",
    "piexif",
    "proxy-tools",
    "colorama",
    "packaging",
    "pyinstaller",
):
    dist = distribution(package)
    found = False
    for p in dist.files or []:
        if "license" in p.name.lower() or "copying" in p.name.lower():
            path = Path(dist.locate_file(p))
            if path.is_file():
                shutil.copy2(path, notice / (package + "-" + p.name + ".txt"))
                found = True
    if not found and package != "proxy-tools":
        raise FileNotFoundError(f"Missing license text for {package}")
for name in [
    "react",
    "react-dom",
    "scheduler",
    "lucide-react",
    "leaflet",
    "@tanstack/react-virtual",
    "@tanstack/virtual-core",
]:
    mod = HERE / "node_modules" / name
    license_file = next(mod.glob("LICENSE*"), None)
    if not license_file:
        raise FileNotFoundError(f"Missing JavaScript license for {name}")
    shutil.copy2(license_file, notice / (name.replace("/", "-") + ".txt"))
shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", notice / "Python-3.txt")
for p in (source / "licenses").glob("*.txt"):
    shutil.copy2(p, notice / p.name)
print("Rendered 60 topics, 2 guides and", len(list(notice.iterdir())), "notices.")
