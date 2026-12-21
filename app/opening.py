"""Turn native file selections into a focused, non-recursive local view."""

import json
import os
import stat
from pathlib import Path

from .db import connect
from .metadata import ALL, LOOSE, entry, join_files, uid
from .sources import decorate, indexed_entry


def normalize_selection(paths):
    """A shell open is one item (or its two files), or one or more folders."""
    raw = paths if isinstance(paths, (list, tuple)) else [paths]
    if not raw or not all(isinstance(v, (str, os.PathLike)) and str(v).strip() for v in raw):
        raise ValueError("请选择一张照片、一段视频或照片文件夹")
    selected = []
    for value in raw:
        p = Path(value)
        if p.is_symlink() or p.is_junction():
            raise ValueError("请打开实际文件或文件夹，不要使用链接")
        try:
            p = p.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError("找不到选中的文件或文件夹，请确认原盘已连接") from exc
        if any(part.casefold().startswith(".luma-") for part in p.parts):
            raise ValueError("请从原图库的「最近删除」查看回收项目")
        if p not in selected:
            selected.append(p)
    if all(p.is_dir() for p in selected):
        return selected, None
    if any(p.is_dir() for p in selected):
        raise ValueError("请分开打开文件和文件夹")
    for p in selected:
        if not p.is_file() or p.suffix.lower() not in ALL or p.name.startswith("._"):
            raise ValueError("暂不支持这种文件，请选择 LIVP、HEIC、JPEG、PNG、MOV 或 MP4 等照片和视频")
        if getattr(p.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400:
            raise ValueError("请先将文件完整保存在本机或移动硬盘")
    target = selected[0]
    if len(selected) > 1 and not (
        len(selected) == 2
        and selected[1].parent == target.parent
        and selected[1].stem.casefold() == target.stem.casefold()
        and {p.suffix.lower() for p in selected} & {".heic", ".heif", ".jpg", ".jpeg"}
        and any(p.suffix.lower() == ".mov" for p in selected)
    ):
        raise ValueError("一次打开一张照片、一段视频或一组同名实况。要合看多张，请选择文件夹")
    return [target.parent], target


def media_key(path, info, source, root):
    return uid(
        "m7",
        source["id"],
        os.path.normcase(str(path.relative_to(root))),
        info.st_ino,
        info.st_mtime_ns,
        info.st_size,
    )


def contains_path(item, target):
    return item["_file"]["path"] == target or item["_clip"].get("path") == target


def first_item(db_path, source, target, read, allowed):
    """Read the requested resource and same-stem siblings before unrelated headers.

    A renamed partner may only become known at the final content-ID join. In
    that case keep the provisional image read-only to avoid orphaned edits.
    """
    root = Path(source["path"])
    records = []
    fresh = {}
    with connect(db_path) as db:

        def add(path):
            info = path.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                return
            k = media_key(path, info, source, root)
            found = db.execute("SELECT meta FROM files WHERE id=?", (k,)).fetchone()
            meta = json.loads(found[0]) if found else read(path, info)
            if not found and not meta["err"]:
                fresh[k] = meta
            records.append(indexed_entry(entry(path, info, meta), source, root))

        add(target)
        if not records:
            raise ValueError("无法打开选中的文件")
        # A LIVP is self-contained. Its first view never waits for sibling
        # enumeration, and loose photos cannot use it as their partner.
        if target.suffix.lower() in LOOSE:
            with os.scandir(root) as names:
                for desc in names:
                    if not allowed():
                        return None, {}
                    stem, ext = os.path.splitext(desc.name)
                    if ext.lower() not in LOOSE or stem.casefold() != target.stem.casefold():
                        continue
                    p = Path(desc.path)
                    if p != target and desc.is_file(follow_symlinks=False):
                        add(p)
        if fresh:
            db.executemany(
                "INSERT OR REPLACE INTO files VALUES (?,?)",
                [(k, json.dumps(meta)) for k, meta in fresh.items()],
            )
        items = join_files(records, root)
        decorate(items, [source])
        item = next(a for a in items if contains_path(a, target))
        row = db.execute("SELECT state FROM assets WHERE id=?", (item["id"],)).fetchone()
        if row:
            item.update(json.loads(row[0]))
    return item, fresh
