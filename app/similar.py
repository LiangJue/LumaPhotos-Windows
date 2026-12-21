"""Offline near-duplicate search and conservative grouping for photo selection.
A scored suggestion is only for ordering. It never authorizes a file operation.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from array import array
from collections import defaultdict, deque
from datetime import datetime
from math import cos, log2, pi, sqrt, sumprod
from statistics import median

from PIL import Image, ImageFilter, ImageOps, ImageStat

from . import livp
from .catalog import connect
from .media import padded_heif, require_files
from .metadata import originals, uid
from .workload import lower_priority, memory_pressure, yield_to_viewer

LOG = logging.getLogger("luma")
WINDOW = 60
TRIAL = 120
HASH_VERSION = "photo_v3"
_BASIS = tuple(tuple(cos((2 * x + 1) * k * pi / 32) for x in range(16)) for k in range(8))


def shot_status(a):
    return (
        "manual"
        if a.get("classification") == "screenshot"
        else ""
        if a.get("classification") == "photo"
        else a.get("shot", "")
    )


def phash(im):
    # Low-frequency DCT, excluding the DC coefficient.
    plane = im.resize((16, 16), Image.Resampling.LANCZOS).tobytes()
    rows = [[sumprod(plane[i : i + 16], b) for b in _BASIS] for i in range(0, 256, 16)]
    coeff = [sumprod(column, b) for column in zip(*rows) for b in _BASIS][1:]
    mid = median(coeff)
    return sum(int(x > mid) << i for i, x in enumerate(coeff))


def descriptor(photo, original_size=None):
    im = photo.convert("RGB")
    w, h = original_size or im.size
    y = im.convert("L")
    px = y.resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    d = sum((px[i] < px[i + 1]) << i for i in range(71) if i % 9 != 8)
    tile = y.resize((10, 10), Image.Resampling.LANCZOS).tobytes()
    mean = sum(tile) / 100
    diff = [int(v - mean) for v in tile]
    spread = sqrt(sumprod(diff, diff))
    preview = y.copy()
    preview.thumbnail((420, 420))
    edges = preview.filter(ImageFilter.Kernel((3, 3), (0, -1, 0, -1, 4, -1, 0, -1, 0), scale=1, offset=128))
    if min(edges.size) > 5:
        edges = edges.crop((2, 2, edges.width - 2, edges.height - 2))
    sharpness = ImageStat.Stat(edges).stddev[0]
    # Relative, not a claim that a particular frame is aesthetically better.
    quality = round(
        14 * log2(1 + sharpness) + 2 * log2(1 + w * h / 1e6) - max(0, abs(125 - mean) - 67) * 0.6, 2
    )
    return {
        "ph": phash(y),
        "dh": d,
        "luma": diff,
        "std": round(spread, 3),
        "mean": round(mean, 1),
        "rgb": list(im.resize((4, 4), Image.Resampling.BILINEAR).tobytes()),
        "w": w,
        "h": h,
        "quality": quality,
        "sharp": round(sharpness, 2),
    }


def describe_item(a):
    require_files(a)
    with livp.resources(a, motion=False) as media:
        return _describe_photo(media["_file"]["path"])


def _describe_photo(p):
    # Resize before orienting so a full-resolution phone photograph isn't
    # duplicated just to rotate the small analysis image.
    try:
        with Image.open(p) as raw:
            size = raw.size[::-1] if raw.getexif().get(274) in (5, 6, 7, 8) else raw.size
            raw.draft("RGB", (176, 176) if raw.format == "HEIF" else (320, 320))
            raw.thumbnail((320, 320), Image.Resampling.LANCZOS, reducing_gap=2)
            im = ImageOps.exif_transpose(raw)
    except ValueError as problem:
        im = padded_heif(p, problem)
        size = im.size
        im.thumbnail((320, 320), Image.Resampling.LANCZOS, reducing_gap=2)
    return descriptor(im, size)


def affinity(x, y, near):
    # Score spatial structure, gradients, palette and geometry, not only timestamps.
    pd = (x["ph"] ^ y["ph"]).bit_count()
    dd = (x["dh"] ^ y["dh"]).bit_count()
    if pd > (26 if near else 17) and dd > (16 if near else 10):
        return 0
    ratio = x["w"] * y["h"] / max(1, x["h"] * y["w"])
    aspect = min(ratio, 1 / ratio)
    if aspect < (0.65 if near else 0.82):
        return 0
    delta = sum(abs(a - b) for a, b in zip(x["rgb"], y["rgb"])) / 48
    if min(x["std"], y["std"]) < 36:
        # Blank sky/single-colour frames give misleading hash collisions.
        return 95 if near and delta < 4 and pd <= 6 and dd <= 8 else 0
    corr = sumprod(x["luma"], y["luma"]) / (x["std"] * y["std"])
    if corr < (0.64 if near else 0.81) or delta > (58 if near else 38):
        return 0
    if not near and pd > 14 and dd > 12:
        return 0
    value = (
        0.44 * corr
        + 0.22 * (1 - pd / 63)
        + 0.19 * (1 - dd / 64)
        + 0.1 * max(0, 1 - delta / 105)
        + 0.05 * aspect
    )
    if value < (0.738 if near else 0.844):
        return 0
    return min(99, round(value * 100))


def shot_time(a):
    try:
        return int((datetime.fromisoformat(a["date"]) - datetime(1970, 1, 1)).total_seconds())
    except (KeyError, TypeError, ValueError, OverflowError):
        return 0


def candidates(assets, scope):
    items = [a for a in assets if a["kind"] != "video" and a["status"] != "error"]
    if scope == "exact":
        return items
    items = [a for a in items if not shot_status(a)]
    if scope == "all":
        return items

    def relevant(i):
        if items[i]["_file"].get("burst"):
            return True
        return any(
            0 <= j < len(items) and abs(shot_time(items[i]) - shot_time(items[j])) <= WINDOW
            for j in (i - 1, i + 1)
        )

    return [a for i, a in enumerate(items) if relevant(i)]


def group_record(members, features, kind, lo=100):
    def order(a):
        quality = features.get(a["id"], {}).get("quality", 0)
        return (bool(a.get("favorite")), a.get("stars", 0), bool(a.get("edit")), quality, a["size"])

    best = max(members, key=order)
    review = (
        "收藏"
        if best.get("favorite")
        else "星级"
        if best.get("stars")
        else "已编辑"
        if best.get("edit")
        else ("最早一份" if kind == "exact" else "相机连拍" if kind == "burst" else "清晰度与曝光")
    )
    if kind == "exact" and review == "最早一份":
        best = min(members, key=lambda a: a["date"])
    keys = [a["id"] for a in members]
    tips = {k: {f: features[k][f] for f in ("w", "h", "sharp")} for k in keys if k in features}
    return {
        "id": uid("set", kind, *sorted(keys)),
        "ids": keys,
        "pick": best["id"],
        "reason": review,
        "kind": kind,
        "similarity": lo,
        "metrics": tips,
    }


def retained_key(ids):
    """A decision refers to the exact remaining set, not a previous group or its label."""
    return uid("retained-set", *sorted(ids))


def indices(feature):
    h = feature["ph"]
    return [(i, (h >> i) & 1023) for i in range(0, 55, 9)] + [("d", (feature["dh"] >> 24) & 1023)]


def burst_groups(assets):
    """Group the already indexed camera markers without opening any media."""
    burst = defaultdict(list)
    for a in assets:
        marker = a["_file"].get("burst")
        if marker and a["kind"] != "video" and a["status"] != "error" and not shot_status(a):
            burst[marker].append(a)
    return [group_record(ms, {}, "burst") for ms in burst.values() if len(ms) > 1]


def cluster(assets, values, wide, stop):
    """Fixed representative prevents a chain of weak matches swallowing a day."""
    groups = burst_groups(assets)
    used = {k for group in groups for k in group["ids"]}
    anchors = []
    nearby = deque(maxlen=20)
    buckets = defaultdict(lambda: deque(maxlen=44))
    for a in assets:
        if stop.is_set():
            return []
        if a["id"] in used or a["id"] not in values:
            continue
        f = values[a["id"]]
        sec = shot_time(a)
        possible = set(nearby)
        if wide:
            for k in indices(f):
                possible.update(buckets[k])
        best_score = 0
        match = None
        for j in sorted(possible, reverse=True):
            row = anchors[j]
            near = abs(sec - row["t"]) <= WINDOW
            if not near and not wide:
                continue
            score = affinity(f, row["f"], near)
            if score > best_score:
                best_score = score
                match = j
            if score >= 98:
                break
        if match is not None:
            anchor = anchors[match]
            anchor["ms"].append(a)
            anchor["low"] = min(anchor["low"], best_score)
            if abs(sec - anchor["t"]) > WINDOW:
                anchor["kind"] = "similar"
        else:
            j = len(anchors)
            anchors.append({"t": sec, "f": f, "ms": [a], "low": 100, "kind": "sequence"})
            nearby.append(j)
            if wide:
                for k in indices(f):
                    buckets[k].append(j)
    groups.extend(group_record(g["ms"], values, g["kind"], g["low"]) for g in anchors if len(g["ms"]) > 1)
    return groups


def auxiliary(a):
    files = [r["path"] for r in originals(a)]
    if a.get("livp"):
        return [("livp", files[0])]
    parts = [("photo", files[0])]
    if len(files) == 2:
        parts.append(("motion", files[1]))
    seen = set()
    for i, p in enumerate(files):
        for ext in (".AAE", ".XMP"):
            f = p.with_suffix(ext)
            if not f.exists():
                f = p.with_suffix(ext.lower())
            if f.is_symlink() or (f.exists() and not f.is_file()):
                raise ValueError("无法核对附件")
            if f.is_file() and f not in seen:
                seen.add(f)
                parts.append((str(i) + ext, f))
    return parts


def duplicate_groups(assets, cancel, report, unread=None):
    """Compare size, then SHA-256 of each resource including live motion and sidecars."""
    sizes = defaultdict(list)
    skipped = 0
    for a in assets:
        if cancel.is_set():
            return []
        sizes[(a["kind"], a["_file"]["size"], a["_clip"].get("size", 0))].append(a)
    possible = [a for group in sizes.values() if len(group) > 1 for a in group]
    hashes = defaultdict(list)
    report(0, len(possible), 0)
    for i, a in enumerate(possible):
        if cancel.is_set():
            return []
        try:
            require_files(a)
            components = []
            parts = auxiliary(a)
            for role, p in parts:
                before = p.stat()
                h = hashlib.sha256()
                with p.open("rb") as f:
                    while data := f.read(1024 * 1024):
                        if cancel.is_set():
                            return []
                        h.update(data)
                after = p.stat()
                if (before.st_mtime_ns, before.st_size, before.st_ino) != (
                    after.st_mtime_ns,
                    after.st_size,
                    after.st_ino,
                ):
                    raise ValueError("核对期间文件已变化")
                components.append((role, h.digest()))
            require_files(a)
            if auxiliary(a) != parts:
                raise ValueError("附件已变化")
            hashes[(a["kind"], *components)].append(a)
        except (ValueError, OSError):
            skipped += 1
            if unread is not None and len(unread) < 100:
                unread.append(a["id"])
        report(i + 1, len(possible), skipped)
    return [group_record(g, {}, "exact") for g in hashes.values() if len(g) > 1]


class Matcher:
    def __init__(self, lib, album=""):
        self.lib = lib
        self.album = album
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.state = {}
        self.results = {}
        self.coverage = {}
        # A paused decoder may still be finishing its current frame when
        # the user switches from an album to the library or vice versa.
        self.worker = lib.analysis_worker

    def current_items(self):
        if not self.album:
            return self.lib.items
        members = self.lib.albums.member_ids(self.album)
        # Keep temporal order for the near-shot window even if the album was reordered.
        return {k: a for k, a in self.lib.items.items() if k in members}

    def stop(self):
        with self.lock:
            self.cancel.set()
            if self.state.get("active"):
                self.state.update(active=False, phase="paused")

    def discard(self):
        self.stop()
        with self.lock:
            self.results = {}
            self.coverage = {}
            self.state = {}

    def status(self, with_results=False):
        if with_results:
            with self.lib.gate, self.lock:
                if self.lib.state.get("phase") != "ready":
                    return {}
                current = self.state.get("generation") == self.lib.counter
                data = self.state.copy() if current else {}
                data["results"] = self._collections(self.results if current else {})
                return data
        with self.lock:
            if self.state.get("generation") != self.lib.counter:
                return {}
            return self.state.copy()

    def _collections(self, results):
        # Preserve raw candidate sets for Undo. Every displayed set is projected onto
        # the current library, including manual corrections, protections and restores.
        items = self.current_items()
        with connect(self.lib.db) as db:
            skips = {k for (k,) in db.execute("SELECT id FROM clean_skips")}

        def mark(group):
            kept = retained_key(group["ids"]) in skips
            return {**group, "skip": kept or group["id"] in skips, "retained": kept}

        bursts = burst_groups(items.values())
        out = {"burst": {"groups": [mark(g) for g in bursts]}}
        duplicates = {}
        for scope in ("exact", "near", "all"):
            if scope not in results:
                continue
            groups = []
            for raw in results[scope]["groups"]:
                if raw["kind"] == "burst":
                    continue
                ids = [k for k in raw["ids"] if k in items]
                if scope != "exact":
                    # Keep one representative of each verified set in a mixed
                    # visual group. A pair of identical copies is shown only once.
                    unique = {}
                    for k in ids:
                        if not shot_status(items[k]):
                            group_id = duplicates.get(k, k)
                            if group_id not in unique or k == raw["pick"]:
                                unique[group_id] = k
                    ids = list(unique.values())
                if len(ids) < 2:
                    continue
                if scope == "exact":
                    duplicates.update((k, raw["id"]) for k in ids)
                if ids == raw["ids"]:
                    group = raw
                else:
                    group = {
                        **raw,
                        "id": uid("set", raw["kind"], *sorted(ids)),
                        "ids": ids,
                        "pick": raw["pick"] if raw["pick"] in ids else ids[0],
                        "metrics": {k: raw["metrics"][k] for k in ids if k in raw["metrics"]},
                    }
                groups.append(mark(group))
            if groups or not results[scope].get("partial"):
                stale = scope in self.coverage and not self._covered(scope, items.values())
                out[scope] = {**results[scope], "groups": groups, "stale": stale}
        return out

    def _covered(self, scope, assets):
        known = self.coverage.get(scope, set())
        return all(
            a["id"] in known
            for a in assets
            if a["kind"] != "video" and a["status"] != "error" and (scope == "exact" or not shot_status(a))
        )

    def estimate(self, g, scope):
        if scope not in ("near", "all"):
            raise ValueError("请选择近拍或跨时间相似")
        with self.lib.gate:
            if g != self.lib.counter or self.lib.state.get("phase") != "ready":
                raise ValueError("图库正在更新")
            assets = list(self.current_items().values())
        items = candidates(assets, scope)
        native = {k for s in burst_groups(items) for k in s["ids"]}
        keys = [uid(HASH_VERSION, a["id"]) for a in items if a["id"] not in native]
        cached = 0
        # Only query primary keys. Never read the original images for the estimate.
        with connect(self.lib.db) as db:
            for i in range(0, len(keys), 500):
                batch = keys[i : i + 500]
                placeholders = ",".join("?" * len(batch))
                cached += db.execute(
                    f"SELECT count(*) FROM visual_v2 WHERE id IN ({placeholders})", batch
                ).fetchone()[0]
        return {"eligible": len(keys), "cached": cached, "batch": TRIAL}

    def analyze(self, g, scope, portion="full"):
        if scope not in ("near", "all", "exact"):
            raise ValueError("不支持的分组方式")
        with self.lib.gate, self.lock:
            if self.lib.counter != g or self.lib.state.get("phase") != "ready":
                raise ValueError("请重新打开图库")
            if self.lib.places.active:
                raise ValueError("正在读取照片位置，请先暂停位置识别或等待完成")
            if self.state.get("active"):
                raise ValueError("已有查找任务")
            if portion not in ("first", "next", "full", "resume", "retry"):
                raise ValueError("查找批次无效")
            if self.state.get("generation") != g:
                self.results = {}
                self.coverage = {}
            limit = 0
            if portion == "retry":
                prev = self.results.get(scope, {})
                if not prev.get("errors") or prev.get("partial"):
                    raise ValueError("请重新选择需要查找的范围")
                if prev.get("limited"):
                    limit = prev["checked"]
            if scope != "exact":
                if portion == "first":
                    limit = TRIAL
                elif portion == "next":
                    prev = self.results.get(scope, {})
                    if not prev.get("limited"):
                        raise ValueError("请重新选择查找范围")
                    limit = prev["checked"] + TRIAL
                elif portion == "resume":
                    if self.state.get("phase") != "paused" or self.state.get("scope") != scope:
                        raise ValueError("此查找已结束，请重新开始")
                    limit = self.state.get("limit", TRIAL)
            self.cancel.set()
            self.cancel = threading.Event()
            assets = list(self.current_items().values())
            elapsed = self.state.get("elapsed", 0) if portion == "resume" and scope != "exact" else 0
            self.state = {
                "generation": g,
                "phase": "start",
                "scope": scope,
                "active": True,
                "total": 0,
                "done": 0,
                "errors": 0,
                "cached": 0,
                "limit": limit,
                "elapsed": elapsed,
            }
            threading.Thread(
                target=self._run, args=(assets, scope, self.cancel, limit), daemon=True, name="FindSets"
            ).start()
            return self.status()

    def _run(self, assets, scope, cancel, limit):
        def change(**kw):
            with self.lock:
                if not cancel.is_set() and self.cancel is cancel:
                    self.state.update(**kw)

        try:
            lower_priority()
            with self.worker:
                if cancel.is_set():
                    return
                items = candidates(assets, scope)
                partial = None
                batch_info = {}
                unread = []
                if scope == "exact":
                    groups = duplicate_groups(
                        items, cancel, lambda i, n, e: change(phase="hash", done=i, total=n, errors=e), unread
                    )
                else:
                    native = {k for group in burst_groups(items) for k in group["ids"]}
                    visual = [a for a in items if a["id"] not in native]
                    eligible = len(visual)
                    limited = 0 < limit < eligible
                    if limited:
                        visual = visual[:limit]
                        items = visual
                    batch_info = {"eligible": eligible, "checked": len(visual), "limited": limited}
                    change(**batch_info)
                    scores = self._descriptors(visual, cancel, change, unread)
                    if cancel.is_set():
                        return
                    if memory_pressure():
                        change(
                            phase="paused",
                            active=False,
                            pauseReason="可用内存偏低，已保留分析进度。释放内存后可继续。",
                        )
                        return
                    change(phase="cluster")
                    groups = cluster(items, scores, scope == "all", cancel)
                    del scores
                    # Only hash visual candidates. This is not a full-library
                    # duplicate search and must never turn an unrun search into "0".
                    with self.lock:
                        known = self.results.get("exact")
                        visual_total = self.state.get("total", 0)
                        visual_errors = self.state.get("errors", 0)
                        needs_check = not known or known.get("partial") or not self._covered("exact", assets)
                    if needs_check:
                        keys = {k for s in groups if s["kind"] != "burst" for k in s["ids"]}
                        if known and not limited:
                            keys.update(k for s in known["groups"] for k in s["ids"])
                        subset = [a for a in assets if a["id"] in keys]
                        verification = {}

                        def report(i, n, errors):
                            verification.update(total=n, errors=errors)
                            change(phase="hash", done=i, total=n)

                        hash_unread = []
                        verified = duplicate_groups(subset, cancel, report, hash_unread)
                        unread.extend(hash_unread[: 100 - len(unread)])
                        if known and limited:
                            verified.extend(
                                group for group in known["groups"] if keys.isdisjoint(group["ids"])
                            )
                        partial = dict(groups=verified, partial=True, unread=hash_unread, **verification)
                        change(
                            done=visual_total,
                            total=visual_total,
                            errors=visual_errors + verification.get("errors", 0),
                        )
                if cancel.is_set():
                    return
                dates = {a["id"]: a["date"] for a in items}
                groups.sort(key=lambda g: dates[g["ids"][0]], reverse=True)
                with connect(self.lib.db) as db:
                    skips = {k for (k,) in db.execute("SELECT id FROM clean_skips")}
                with self.lock:
                    if cancel.is_set() or self.cancel is not cancel:
                        return
                    if partial is not None:
                        self.results["exact"] = partial
                        self.coverage.pop("exact", None)
                    self.coverage[scope] = {a["id"] for a in assets if scope == "exact" or not shot_status(a)}
                    self.results[scope] = {
                        **batch_info,
                        "groups": [{**s, "skip": s["id"] in skips} for s in groups],
                        "errors": self.state["errors"],
                        "unread": unread,
                        "total": self.state["total"],
                    }
                    change(phase="done", active=False)
        except MemoryError:
            change(phase="paused", active=False, pauseReason="内存不足，已暂停。请关闭部分应用再继续。")
        except Exception:
            LOG.exception("Feature search failed")
            change(phase="error", active=False, error="查找中断，请检查磁盘并重试。")

    def _descriptors(self, items, cancel, change, unread):
        """One image at a time. Persist completed work even on a mid-batch pause."""
        vectors = {}
        cached = failed = done = 0
        total = len(items)
        change(phase="describe", total=total)
        last_check = 0.0
        started = time.monotonic()
        elapsed_before = self.state.get("elapsed", 0)
        with connect(self.lib.db) as db:
            pending = []
            last_commit = started

            def checkpoint():
                nonlocal last_commit
                if pending:
                    db.executemany("INSERT OR REPLACE INTO visual_v2 VALUES (?,?)", pending)
                    db.commit()
                    pending.clear()
                    last_commit = time.monotonic()

            try:
                for i in range(0, total, 128):
                    if cancel.is_set():
                        break
                    batch = [(a, uid(HASH_VERSION, a["id"])) for a in items[i : i + 128]]
                    clause = ",".join("?" * len(batch))
                    known = dict(
                        db.execute(
                            f"SELECT id,descriptor FROM visual_v2 WHERE id IN ({clause})",
                            [k for _, k in batch],
                        )
                    )
                    for a, k in batch:
                        if cancel.is_set():
                            break
                        now = time.monotonic()
                        if now - last_check >= 0.35:
                            last_check = now
                            if memory_pressure():
                                checkpoint()
                                change(
                                    phase="paused",
                                    active=False,
                                    pauseReason="可用内存偏低，已自动暂停。关闭部分应用后可以继续。",
                                )
                                cancel.set()
                                break
                        v = None
                        if k in known:
                            try:
                                v = json.loads(known[k])
                            except (ValueError, TypeError):
                                v = None
                        if v is not None:
                            cached += 1
                        else:
                            yield_to_viewer(cancel)
                            if cancel.is_set():
                                break
                            try:
                                v = describe_item(a)
                            except MemoryError:
                                raise
                            except Exception:
                                # Codec-specific exceptions from one bad original
                                # should not abort the rest of a long batch.
                                LOG.debug("Could not decode a candidate", exc_info=True)
                                v = None
                            if v is not None:
                                pending.append((k, json.dumps(v, separators=(",", ":"))))
                            if len(pending) >= 16 or time.monotonic() - last_commit >= 1.0:
                                checkpoint()
                        if v is not None:
                            # Preserve identical integer arithmetic while keeping
                            # the in-memory representation small on long searches.
                            v["luma"] = array("h", v["luma"])
                            v["rgb"] = bytes(v["rgb"])
                            vectors[a["id"]] = v
                        else:
                            failed += 1
                            if len(unread) < 100:
                                unread.append(a["id"])
                        done += 1
                        change(
                            done=done,
                            errors=failed,
                            cached=cached,
                            elapsed=round(time.monotonic() - started + elapsed_before, 1),
                        )
            finally:
                checkpoint()
        return vectors

    def remember_retained(self, ids):
        if len(ids) > 1:
            with connect(self.lib.db) as db:
                db.execute("INSERT OR REPLACE INTO clean_skips VALUES(?,?)", (retained_key(ids), time.time()))

    def skip(self, g, key, value):
        with self.lib.gate, self.lock:
            if g != self.lib.counter or self.lib.state.get("phase") != "ready":
                raise ValueError("请刷新图库")
            sets = [s for r in self.results.values() for s in r["groups"] if s["id"] == key]
            shown = [
                s for r in self._collections(self.results).values() for s in r["groups"] if s["id"] == key
            ]
            if not shown and not sets:
                raise ValueError("该分组已改变")
            with connect(self.lib.db) as db:
                if value:
                    db.execute("INSERT OR REPLACE INTO clean_skips VALUES(?,?)", (key, time.time()))
                else:
                    db.execute("DELETE FROM clean_skips WHERE id=?", (key,))
                    for s in shown:
                        db.execute("DELETE FROM clean_skips WHERE id=?", (retained_key(s["ids"]),))
            for s in sets:
                s["skip"] = value
