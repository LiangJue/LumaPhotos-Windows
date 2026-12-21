"""Recoverable, same-volume cleanup for the currently opened library.

Only the in-process catalog supplies paths. A plan is read-only until a one-use
token is confirmed. All moves are journalled before any rename. No operation
recursively removes a directory or falls back to unlinking an original.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import secrets
import stat
import threading
import time
import uuid
from pathlib import Path

from .albums import forget_purged
from .db import connect
from .metadata import ALL, originals
from .places import purge_locations
from .sources import disk_identity

TRASH = ".luma-trash"
LOG = logging.getLogger("luma")
SIDES = {".aae", ".xmp"}
KNOWN = ALL | SIDES
BATCH = re.compile(r"\d{8}-\d{6}-[a-f0-9]{14}")


def check_purge_access(files):
    """Fail before removing the first live component when a companion is read-only/locked."""
    for p in files:
        if getattr(p.stat(), "st_file_attributes", 0) & 1:
            raise ValueError("回收文件为只读，未执行永久删除")
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes as w

    lib = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = lib.CreateFileW
    open_file.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    open_file.restype = w.HANDLE
    close = lib.CloseHandle
    close.argtypes = [w.HANDLE]
    close.restype = w.BOOL
    handles = []
    try:
        for p in files:
            # DELETE access with sharing allowed, OPEN_EXISTING, no deletion flag.
            handle = open_file(str(p), 0x10000, 0x7, None, 3, 0x00200000, None)
            if handle in (0, None, ctypes.c_void_p(-1).value):
                raise ValueError("回收文件被占用或无权限，整组保留。请关闭占用程序后重试")
            handles.append(handle)
    finally:
        for handle in handles:
            close(handle)


def guard_path(root: Path, relative: str, inside=False):
    """Never traverse reparse points, NTFS alternate streams or an absolute relative path."""
    q = Path(relative)
    if not q.parts or q.anchor or ":" in relative or ".." in q.parts or len(q.parts) > 128:
        raise ValueError("文件位置无效")
    if any(s.endswith((" ", ".")) for s in q.parts):
        raise ValueError("文件名无法安全处理")
    if inside != (q.parts[0].casefold() == TRASH) or any(n.casefold() == TRASH for n in q.parts[1:]):
        raise ValueError("回收区与原图目录必须分开")
    p = root
    for part in q.parts:
        p = p / part
        if reparse(p):
            raise ValueError("不能通过快捷方式、联接或云占位文件移动照片")
    absolute = p.resolve(strict=False)
    if not absolute.is_relative_to(root) or absolute != p or p.suffix.casefold() not in KNOWN:
        raise ValueError("文件已超出所选图库或格式不支持")
    return p


def reparse(p):
    try:
        s = p.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


def signature(p):
    st = p.stat()
    if reparse(p) or not stat.S_ISREG(st.st_mode) or not st.st_size:
        raise ValueError("无法安全处理此文件")
    return [st.st_size, st.st_mtime_ns, st.st_ino]


def safe_move(src, dst):
    if dst.exists() or reparse(dst):
        raise ValueError("目标已有同名文件，未覆盖")
    if src.stat().st_dev != dst.parent.stat().st_dev:
        raise ValueError("不能跨磁盘移动")
    # On Windows os.rename uses MoveFileEx without REPLACE_EXISTING.
    # Never copy-then-delete if the device or a file handle is unavailable.
    src.rename(dst)


def is_protected(a):
    return bool(a.get("edit") or a.get("favorite") or a.get("stars") or a.get("note", "").strip())


def selected_files(root, a):
    if a["kind"] == "video":
        raise ValueError("此版本仅整理照片和实况")
    if a["status"] not in ("", "id", "package") and not (a["status"] == "name" and a.get("accepted")):
        raise ValueError("请先确认配对或检查关联文件")
    parts = originals(a)
    mains = {rec["path"] for rec in parts}
    result = {}
    for rec in parts:
        p = rec["path"]
        if not p.is_relative_to(root):
            raise ValueError("文件不在当前图库中")
        rel = str(p.relative_to(root))
        p = guard_path(root, rel)
        sg = signature(p)
        if sg != [rec["size"], rec["stamp"], rec["inode"]] or p.stat().st_dev != rec["device"]:
            raise ValueError("原件已变化，请重新扫描")
        result[rel] = sg
        if a.get("livp"):
            # All components are internal. Never take a loose file or its sidecar.
            continue
        # Do not detach a same-name, ambiguous or unsupported companion.
        for ext in (
            ".heic",
            ".heif",
            ".jpg",
            ".jpeg",
            ".mov",
            ".mp4",
            ".png",
            ".dng",
            ".arw",
            ".aae",
            ".xmp",
        ):
            twin = p.with_suffix(ext)
            if twin in mains:
                continue
            if os.name != "nt" and not twin.exists():
                twin = p.with_suffix(ext.upper())
            if not twin.exists() and not reparse(twin):
                continue
            if ext not in SIDES:
                raise ValueError("有同名媒体或 RAW 附件，需另行核对")
            if p.stem.upper().startswith("IMG_") and not p.stem.upper().startswith("IMG_E"):
                other = p.with_name("IMG_E" + p.stem[4:] + p.suffix)
                if other.exists():
                    raise ValueError("存在关联的苹果编辑版，请先核对附件")
            if reparse(twin):
                raise ValueError("关联附件是特殊链接，请先核对")
            if os.name == "nt":
                # Retain the original spelling in the restore manifest.
                twin = twin.resolve()
            rel_side = str(twin.relative_to(root))
            result[rel_side] = signature(guard_path(root, rel_side))
    return result


def public_record(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


def path_pair(root, record, rel):
    if not BATCH.fullmatch(record["_batch"]):
        raise ValueError("回收记录路径无效")
    return guard_path(root, rel), guard_path(root, str(Path(TRASH) / record["_batch"] / rel), True)


def file_state(root, record):
    """Check stored identities across interruption, unplug and reconnection."""
    flags = set()
    for rel, sg in record["_parts"].items():
        original, stored = path_pair(root, record, rel)
        present = stored.is_file()
        if present:
            if signature(stored) != sg:
                raise ValueError("回收文件已变化，未对其操作")
            flags.add("stored")
        elif original.is_file() and signature(original) == sg:
            flags.add("original")
        else:
            flags.add("missing")
    return flags


def undo_paths(moved):
    for src, dst in reversed(moved):
        try:
            safe_move(dst, src)
        except Exception:
            LOG.exception("Rollback interrupted; keep recovery record")


def safe_parents(root, p):
    # Create only missing descendants; a disconnected root must never be recreated.
    for part in p.parent.relative_to(root).parts:
        root = root / part
        if reparse(root):
            raise ValueError("目录已被替换，请重新连接原硬盘")
        root.mkdir(exist_ok=True)


class Recycle:
    def __init__(self, catalog):
        self.lib = catalog
        self.tokens = {}
        self.lock = threading.RLock()

    def sources(self, generation):
        state = self.lib.state
        if state.get("generation") != generation or state.get("phase") != "ready":
            raise ValueError("当前图库已变更，请重新检查选择")
        return {s["id"]: s for s in state["sources"]}

    def context(self, generation, key=None):
        known = self.sources(generation)
        if key is None and len(known) == 1:
            key = next(iter(known))
        source = known.get(key)
        if not source or not source["online"]:
            raise ValueError("来源未连接或不在当前图库，请接回原盘并刷新")
        root = Path(source["path"])
        if not root.is_dir() or reparse(root) or root.resolve() != root or disk_identity(root) != key:
            raise ValueError("硬盘已断开或来源已改变，请重新打开原图库")
        if reparse(root / TRASH):
            raise ValueError("回收目录为链接，操作已停止")
        return root, key

    def records(self, key):
        with connect(self.lib.db) as db:
            return {
                k: {**json.loads(s), "source": key}
                for k, s in db.execute(
                    "SELECT id,payload FROM clean_baskets WHERE root=? ORDER BY stamp DESC,id", (key,)
                )
            }

    def stored(self, generation):
        records = {}
        for key, source in self.sources(generation).items():
            if source["online"]:
                records.update(self.records(key))
        return records

    def list(self, generation):
        with self.lock, self.lib.gate:
            sources = self.sources(generation)
            rows = sorted(self.stored(generation).values(), key=lambda a: a["removed"], reverse=True)
            return [{**public_record(r), "rootPath": sources[r["source"]]["path"]} for r in rows]

    def count(self, generation):
        with self.lock, self.lib.gate, connect(self.lib.db) as db:
            return sum(
                db.execute("SELECT count(*) FROM clean_baskets WHERE root=?", (key,)).fetchone()[0]
                for key, source in self.sources(generation).items()
                if source["online"]
            )

    def make_plan(self, gen, operation, ids, keep=()):
        self.sources(gen)
        if self.lib.state.get("demo") and not self.lib.state.get("practice"):
            raise ValueError("此体验图库只读，请打开整理练习或自己的文件夹")
        if operation not in ("trash", "restore", "purge"):
            raise ValueError("操作类型无效")
        if not isinstance(ids, list) or not 0 < len(ids) <= 6000 or not isinstance(keep, (tuple, list)):
            raise ValueError("每次请选择 1 到 6000 个项目")
        if (
            any(not isinstance(k, str) or len(k) != 32 for k in [*ids, *keep])
            or len(set(ids)) != len(ids)
            or set(keep) & set(ids)
        ):
            raise ValueError("选择已变化，请重新选择")
        records = self.stored(gen) if operation != "trash" else {}
        roots = {}

        def verified(source):
            if source not in roots:
                roots[source] = self.context(gen, source)[0]
            return roots[source]

        batch = []
        busy_paths = set()
        for k in keep:
            kept = self.lib.fetch(k)
            for primary in originals(kept):
                root = verified(primary["_source"])
                p = primary["path"]
                if signature(guard_path(root, str(p.relative_to(root)))) != [
                    primary["size"],
                    primary["stamp"],
                    primary["inode"],
                ]:
                    raise ValueError("准备保留的照片发生了变化，已取消")
                busy_paths.add(p)
        for k in ids:
            if operation == "trash":
                a = self.lib.fetch(k)
                root = verified(a["source"])
                if a.get("splitSource"):
                    raise ValueError("这张实况的照片和视频分别位于两个来源，已整组保护，未移动任何一半。")
                if is_protected(a):
                    raise ValueError("受保护的照片不能直接移除。请先取消收藏、星级、说明或编辑保护。")
                try:
                    files = selected_files(root, a)
                except (OSError, ValueError) as e:
                    raise ValueError(f"{a['name']} · {e}") from e
                for rel in files:
                    if root / rel in busy_paths:
                        raise ValueError("多张照片共用附件，已停止")
                    busy_paths.add(root / rel)
                batch.append(
                    {
                        "id": k,
                        "source": a["source"],
                        "name": a["name"],
                        "date": a["date"],
                        "kind": a["kind"],
                        "folder": str(a["_file"]["path"].parent.relative_to(root)),
                        "size": sum(v[0] for v in files.values()),
                        "paths": list(files),
                        "_parts": files,
                        "_asset": k,
                    }
                )
            else:
                rec = records.get(k)
                if not rec:
                    raise ValueError("记录不在当前图库中，可能已恢复或来源未连接")
                root = verified(rec["source"])
                flags = file_state(root, rec)
                if operation == "purge" and flags != {"stored"}:
                    raise ValueError("回收文件不完整，不能永久删除，请先核对")
                if operation == "restore":
                    if "missing" in flags:
                        raise ValueError("有文件缺失，请检查硬盘和回收目录")
                    for rel in rec["_parts"]:
                        orig, stored = path_pair(root, rec, rel)
                        if orig.exists() and stored.exists():
                            raise ValueError(f"原位置已有 {orig.name}，没有覆盖。请先另存同名文件。")
                batch.append(rec)
        assets = [a["_asset"] for a in batch]
        affected = self.lib.albums.affected(assets)
        return {
            "roots": {k: str(v) for k, v in roots.items()},
            "g": gen,
            "op": operation,
            "ids": ids,
            "keep": list(keep),
            "items": batch,
            "albums": affected,
            "journeys": self.lib.places.affected(assets),
        }

    def preview(self, gen, op, ids, keep=()):
        with self.lock, self.lib.gate:
            plan = self.make_plan(gen, op, ids, keep)
            now = time.monotonic()
            self.tokens.clear()
            token = secrets.token_urlsafe(28)
            self.tokens[token] = (now + 300, plan)
            return {
                "token": token,
                "op": op,
                "items": [{**public_record(i), "rootPath": plan["roots"][i["source"]]} for i in plan["items"]],
                "size": sum(i["size"] for i in plan["items"]),
                "fileCount": sum(len(i["paths"]) for i in plan["items"]),
                "albums": [{"name": a["name"], "count": len(a["ids"])} for a in plan["albums"]],
                "journeys": [{"name": a["name"], "count": len(a["ids"])} for a in plan["journeys"]],
            }

    def confirm(self, token, phrase="", progress=lambda n, total: None):
        with self.lock, self.lib.gate:
            exp, plan = self.tokens.pop(token, (0, None))
            if not plan or time.monotonic() > exp:
                raise ValueError("这次确认已过期，请重新选择")
            op, ids = plan["op"], plan["ids"]
            if op == "purge" and phrase != f"删除{len(ids)}项":
                raise ValueError("请输入界面中的确认文字")
            again = self.make_plan(plan["g"], op, ids, plan["keep"])
            if plan != again:
                raise ValueError("文件、相簿成员或旅程发生变化，请刷新后重新核对")
            # All roots have passed preflight before any move. Each volume keeps
            # its own recovery journal; a later failure never hides earlier successes.
            batches = {}
            for item in plan["items"]:
                batches.setdefault(item["source"], []).append(item)
            result = {
                "op": op,
                "entries": [],
                "failed": [],
                "size": 0,
                ("removed" if op == "trash" else "restored"): [],
            }
            done = 0
            ordered = list(batches.items())
            for source_index, (key, batch) in enumerate(ordered):

                def tick(n, _total, base=done):
                    progress(base + n, len(ids))

                try:
                    root, _ = self.context(plan["g"], key)
                    if op == "trash":
                        part = self.to_trash(root, key, batch, tick)
                    else:
                        part = self.from_trash(root, key, batch, op == "purge", tick)
                except (OSError, ValueError) as exc:
                    if not result["entries"]:
                        raise
                    for pending_source, pending_items in ordered[source_index:]:
                        detail = str(exc) if pending_source == key else "上一来源中断，未尝试处理"
                        result["failed"].extend(
                            f"{plan['roots'][pending_source]} · {row['name']} · {detail}"
                            for row in pending_items
                        )
                    break
                result["size"] += part["size"]
                for name in ("entries", "failed", "removed", "restored"):
                    if name in part:
                        result[name].extend(part[name])
                done += len(batch)
            self.lib.recount()
            return result

    def to_trash(self, root, key, batch, progress):
        prefix = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:14]
        stamp = dt.datetime.now().isoformat(timespec="seconds")
        location = root / TRASH / prefix
        if reparse(root / TRASH):
            raise ValueError("无法使用此回收路径")
        (root / TRASH).mkdir(exist_ok=True)
        location.mkdir(exist_ok=False)
        records = [{**rec, "id": uuid.uuid4().hex, "removed": stamp, "_batch": prefix} for rec in batch]
        # A manifest helps with manual recovery on another computer. It is never
        # trusted as an instruction to move a file. Only local DB records are used.
        with (location / "恢复清单.json").open("x", encoding="utf8") as f:
            json.dump(
                {"version": 1, "removed": stamp, "items": [i["paths"] for i in records]},
                f,
                ensure_ascii=False,
                indent=2,
            )
            f.flush()
            os.fsync(f.fileno())
        with connect(self.lib.db) as db:
            db.executemany(
                "INSERT INTO clean_baskets VALUES(?,?,?,?)",
                [(row["id"], key, stamp, json.dumps(row, ensure_ascii=False)) for row in records],
            )
        moved = []
        try:
            for i, rec in enumerate(records):
                for rel, sg in rec["_parts"].items():
                    orig, binfile = path_pair(root, rec, rel)
                    safe_parents(root, binfile)
                    if signature(orig) != sg:
                        raise ValueError("操作中原件发生变化，已停止")
                    safe_move(orig, binfile)
                    moved.append((orig, binfile))
                    new_sig = signature(binfile)
                    if new_sig[:2] != sg[:2]:
                        raise ValueError("移动后文件状态改变，已停止")
                    rec["_parts"][rel] = new_sig
                progress(i + 1, len(records))
            with connect(self.lib.db) as db:
                db.executemany(
                    "UPDATE clean_baskets SET payload=? WHERE id=?",
                    [(json.dumps(rec, ensure_ascii=False), rec["id"]) for rec in records],
                )
        except Exception as ex:
            undo_paths(moved)
            # Keep the journal if the disk vanished. Recovery handles batches
            # where some members are still at their original path.
            try:
                if all(
                    all((root / r).is_file() and not (location / r).exists() for r in rec["_parts"])
                    for rec in records
                ):
                    with connect(self.lib.db) as db:
                        db.executemany(
                            "DELETE FROM clean_baskets WHERE id=?", [(row["id"],) for row in records]
                        )
                    self.clean(root, location, records)
            except OSError:
                pass
            raise ValueError("移动未完成，已尝试回滚。请连接原盘，刷新并检查最近删除。") from ex
        for rec in records:
            self.lib.items.pop(rec["_asset"], None)
        self.lib.state = {**self.lib.state, "length": len(self.lib.items)}
        return {
            "op": "trash",
            "removed": [r["_asset"] for r in records],
            "entries": [r["id"] for r in records],
            "size": sum(r["size"] for r in records),
        }

    @staticmethod
    def clean(root, location, records):
        """Only remove our own small manifest after every media file is gone."""
        try:
            if location.parent != root / TRASH or reparse(location.parent) or reparse(location):
                return
            for rec in records:
                if location.name != rec["_batch"]:
                    continue
                for rel in rec["_parts"]:
                    _, dst = path_pair(root, rec, rel)
                    folder = dst.parent
                    while folder != location and folder.is_relative_to(location):
                        try:
                            folder.rmdir()
                        except OSError:
                            break
                        folder = folder.parent
            manifest = location / "恢复清单.json"
            if (
                manifest.is_file()
                and not reparse(manifest)
                and all(f == manifest for f in location.iterdir())
            ):
                manifest.unlink()
            location.rmdir()
            location.parent.rmdir()
        except (OSError, ValueError):
            pass

    def from_trash(self, root, key, batch, purging, progress):
        with connect(self.lib.db) as db:
            return self._apply_stored(db, root, key, batch, purging, progress)

    def _apply_stored(self, db, root, key, batch, purging, progress):
        done = []
        failed = []
        for i, rec in enumerate(batch):
            moved = []
            try:
                if reparse(root) or reparse(root / TRASH) or not root.is_dir():
                    raise ValueError("移动硬盘不可用")
                if purging:
                    if file_state(root, rec) != {"stored"}:
                        raise ValueError("原回收文件已改变")
                    check_purge_access([path_pair(root, rec, r)[1] for r in rec["_parts"]])
                for rel, sg in rec["_parts"].items():
                    orig, store = path_pair(root, rec, rel)
                    if not store.is_file() and not purging and signature(orig) == sg:
                        continue
                    if signature(store) != sg:
                        raise ValueError("回收文件有变化")
                    if purging:
                        if not store.is_relative_to(root / TRASH / rec["_batch"]):
                            raise ValueError("路径异常")
                        store.unlink()
                    else:
                        safe_parents(root, orig)
                        safe_move(store, orig)
                        moved.append((store, orig))
                        if signature(orig)[:2] != sg[:2]:
                            raise ValueError("恢复后的文件有变化")
                db.execute("DELETE FROM clean_baskets WHERE root=? AND id=?", (key, rec["id"]))
                if purging:
                    forget_purged(db, rec["_asset"])
                    purge_locations(db, rec["_asset"])
                done.append(rec)
                if len(done) % 32 == 0:
                    db.commit()
            except (ValueError, OSError, RuntimeError) as exc:
                undo_paths(moved)
                failed.append(rec["name"] + " · " + str(exc))
            progress(i + 1, len(batch))
        db.commit()
        by_batch = {}
        for row in done:
            by_batch.setdefault(row["_batch"], []).append(row)
        for batchid, subset in by_batch.items():
            self.clean(root, root / TRASH / batchid, subset)
        if not done and failed:
            raise ValueError(failed[0])
        return {
            "op": "purge" if purging else "restore",
            "entries": [r["id"] for r in done],
            "failed": failed,
            "restored": [r["_asset"] for r in done] if not purging else [],
            "size": sum(r["size"] for r in done),
        }
