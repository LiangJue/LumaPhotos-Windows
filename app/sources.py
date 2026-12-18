"""Identity and selection of local roots. Only native pickers supply new paths."""

import os
from pathlib import Path

from .metadata import drive_id, uid


def disk_identity(root):
    drive_id.cache_clear()
    st = root.stat()
    return uid(drive_id(root.anchor), os.path.normcase(str(root.relative_to(root.anchor))), st.st_ino)


def leaf(path):
    return path.name or path.anchor


def selected_source(path):
    root = Path(path).resolve()
    if any(part.casefold() == ".luma-trash" for part in root.parts):
        raise ValueError("请从原图库的「精选集 → 最近删除」查看回收项目")
    if not root.is_dir():
        raise ValueError("未找到文件夹，请确认移动硬盘已连接")
    return {"id": disk_identity(root), "path": str(root)}


def source_status(source):
    """Never accept an unrelated directory that appeared under the old drive letter."""
    root = Path(source["path"])
    try:
        if not root.is_dir():
            return "未连接"
        if (
            root.is_symlink()
            or root.is_junction()
            or root.resolve() != root
            or disk_identity(root) != source["id"]
        ):
            return "来源已改变"
    except OSError:
        return "无法访问"
    return ""


def prepare_sources(entries):
    """No overlapping roots. Nesting would give one file two possible recovery folders."""
    result = []
    paths = []
    for ref in entries:
        path = Path(ref["path"])
        if not path.is_absolute() or any(p.casefold() in ("..", ".luma-trash") for p in path.parts):
            raise ValueError("来源路径无效，请重新选择文件夹")
        if any(s["id"] == ref["id"] for s in result):
            raise ValueError("这个文件夹已在图库中，不需要重复添加")
        if any(p.is_relative_to(path) or path.is_relative_to(p) for p in paths):
            raise ValueError("所选来源包含相同目录或上下级目录。请选择互不包含的文件夹，以免重复显示。")
        paths.append(path)
        issue = source_status(ref)
        result.append({"id": ref["id"], "path": str(path), "online": not issue, "issue": issue})
    if not result:
        raise ValueError("请至少选择一个照片文件夹")
    for i, path in enumerate(paths):
        # Use the shortest distinctive path suffix for homonymous source folders.
        label = leaf(path)
        if sum(leaf(p).casefold() == label.casefold() for p in paths) > 1:
            for n in range(2, len(path.parts) + 1):
                label = str(Path(*path.parts[-n:]))
                if all(j == i or Path(*p.parts[-n:]) != Path(label) for j, p in enumerate(paths)):
                    break
        result[i]["label"] = label
    return result


def source_spec(sources):
    return [{"id": entry["id"], "path": entry["path"]} for entry in sources]


def set_id(sources):
    return uid("selected-sources", *sorted(entry["id"] for entry in sources))


def indexed_entry(record, source, root=None):
    record["_root"] = root or Path(source["path"])
    record["_source"] = source["id"]
    return record


def decorate(items, sources):
    """Keep a source separate from album membership and from the editable asset ID."""
    roots = {s["id"]: s for s in sources}
    counts = dict.fromkeys(roots, 0)
    for item in items:
        source = item["_file"]["_source"]
        item["source"] = source
        counts[source] += 1
        if item["kind"] == "live" and item["_clip"]["_source"] != source:
            item["splitSource"] = item["_clip"]["_source"]
        if len(roots) > 1:
            rel = item["folder"]
            label = roots[source]["label"]
            item["folder"] = label if rel == "." else label + os.sep + rel
    return [{**s, "count": counts[s["id"]]} for s in sources]
