"""Local full-library location indexing triggered by a visit to the map or trips."""

import json
import logging
import sqlite3
import struct
import threading
import time

from PIL import Image

from . import journeys, livp, localities, travel
from .atlas import nearest
from .db import connect
from .gpsmeta import coordinates, photo_gps, saved_span
from .location import capture_location, trusted_motion
from .media import require_files
from .place_worker import batches, disk_order
from .quicktime import read_movie
from .workload import lower_priority

LOG = logging.getLogger("luma")
SCHEMA = (
    journeys.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS places_v1(
 space TEXT NOT NULL, asset TEXT NOT NULL, trust INTEGER NOT NULL,
 result TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(space,asset)
);
"""
)
# Bundled demonstration images use illustrative locations only, never copied
# to the originals or applied to the user's files even if the names coincide.
EXAMPLES = {
    "花开.HEIC": (36.6668, 117.0107),
    "切尔西.JPG": (36.6748, 117.0236),
    "午后的咖啡.JPG": (36.6602, 117.0347),
    "南极光.HEIC": (49.3026, -123.1530),
    "入夜.HEIC": (48.4213, -123.3692),
    "宇航员.JPG": (48.4231, -123.3617),
    "发射.JPG": (49.2892, -123.1162),
    "深空.JPG": (49.2812, -123.1056),
}


def trusted(item):
    return int(trusted_motion(item))


def read_point(item):
    require_files(item)
    if item["status"] == "error":
        raise ValueError("媒体信息不可读")
    if item.get("livp"):
        record = item["_file"]
        _, sample, movie = livp.headers(record["path"], {}, record["livp"]["signature"])
        require_files(item)
        return capture_location(item, coordinates(sample), movie.get("gps", "") if item["_clip"] else "")
    point = None
    failed = False
    if item["_file"]["still"]:
        try:
            point = capture_location(item, photo_gps(item["_file"]))
        except (ValueError, OSError, KeyError, TypeError, IndexError, SyntaxError):
            failed = True
    if not point and item["_clip"] and trusted(item):
        raw = item["_clip"].get("_packet")
        if raw is None:
            raw = saved_span(item["_clip"], 512)
        if raw is not None:
            point = capture_location(item, {}, raw.decode("utf8", "replace"))
        if raw is None or (raw and not point):
            header = read_movie(item["_clip"]["path"], include_frames=False, locations_only=True)
            if not header:
                failed = True
            point = capture_location(item, {}, header.get("gps", ""))
    require_files(item)
    if not point and failed:
        raise ValueError("无法核对位置数据")
    return point


def describe(point):
    if not point:
        return {}
    lat, lon = point["latitude"], point["longitude"]
    city = nearest(lat, lon)
    return {
        "lat": lat,
        "lon": lon,
        "via": point["via"],
        "time": point["capturedAt"],
        "city": city[0] if city else None,
        "place": city[1] if city else "",
        "country": city[2] if city else "",
    }


def purge_locations(db, key):
    db.execute("DELETE FROM places_v1 WHERE asset=?", (key,))
    affected = db.execute("SELECT trip FROM journey_members WHERE asset=?", (key,)).fetchall()
    if affected:
        spaces = {
            s
            for (s,) in db.execute(
                "SELECT j.space FROM journey_members m JOIN journeys j ON j.id=m.trip WHERE m.asset=?", (key,)
            )
        }
        db.execute("DELETE FROM journey_members WHERE asset=?", (key,))
        db.executemany(
            "DELETE FROM journeys WHERE id=? AND NOT EXISTS(SELECT 1 FROM journey_members WHERE trip=?)",
            [(k, k) for (k,) in affected],
        )
        for space in spaces:
            journeys.advance(db, space)


class Places:
    def __init__(self, lib):
        self.lib = lib
        self.buffer = None
        self.cancel = threading.Event()
        self.work = {}

    @property
    def active(self):
        return bool(self.work.get("active"))

    def stop(self):
        with self.lib.gate:
            self.cancel.set()
            if self.active:
                self.work = {**self.work, "stopping": True}

    def reset_session(self):
        self.cancel.set()
        self.buffer = None
        self.work = {}

    def state(self, g):
        with self.lib.gate:
            self.lib.albums.check(g)
            return self.work.copy() if self.work.get("generation") == g else {}

    def affected(self, ids):
        """Include manual trip references in the original-file confirmation."""
        affected = {}
        with connect(self.lib.db) as db:
            space = self.lib.albums.space
            if not db.execute("SELECT 1 FROM journeys WHERE space=? LIMIT 1", (space,)).fetchone():
                return []
            for i in range(0, len(ids), 300):
                batch = ids[i : i + 300]
                markers = ",".join("?" for _ in batch)
                for key, name, asset in db.execute(
                    "SELECT j.id,j.name,m.asset FROM journey_members m JOIN journeys j ON j.id=m.trip "
                    f"WHERE j.space=? AND m.asset IN ({markers})",
                    (space, *batch),
                ):
                    affected.setdefault(key, {"id": key, "name": name, "ids": []})["ids"].append(asset)
        return [{**affected[k], "ids": sorted(affected[k]["ids"])} for k in sorted(affected)]

    def _read(self, db, space, items):
        points = []
        none = []
        errors = []
        checked = set()
        if space == "demo":
            for key, a in items.items():
                coords = EXAMPLES.get(a["name"])
                checked.add(key)
                if coords:
                    point = describe(
                        {
                            "latitude": coords[0],
                            "longitude": coords[1],
                            "via": "demo",
                            "capturedAt": journeys.capture(a),
                        }
                    )
                    points.append(localities.resolve({"id": key, **point}))
                else:
                    none.append(key)
        else:
            for key, trust, result, payload in db.execute(
                "SELECT asset,trust,result,payload FROM places_v1 WHERE space=?", (space,)
            ):
                item = items.get(key)
                if not item or trust != trusted(item):
                    continue
                checked.add(key)
                if result == "found":
                    points.append(localities.resolve({"id": key, **json.loads(payload)}))
                elif result == "none":
                    none.append(key)
                else:
                    errors.append(key)
        return points, none, errors, checked

    def _enabled(self, db, space):
        row = db.execute("SELECT enabled FROM location_switch WHERE space=?", (space,)).fetchone()
        return row is None or bool(row[0])

    def snapshot(self, g):
        with self.lib.gate:
            self.lib.albums.check(g)
            space = self.lib.albums.space
            items = self.lib.items.copy()
            state = self.state(g)
        with connect(self.lib.db) as db:
            db.execute("BEGIN")
            cursor = db.execute("SELECT coalesce(max(rowid),0) FROM places_v1").fetchone()[0]
            points, none, errors, checked = self._read(db, space, items)
            complete = len(checked) == len(items) and not state.get("active")
            policy = travel.profile(db, space, points, complete)
            trips = journeys.trips(db, space, items, points, complete=complete, policy=policy)
            return {
                "points": points,
                "missing": none,
                "errors": errors,
                "checked": len(checked),
                "total": len(items),
                "trips": trips,
                "demo": space == "demo",
                "work": state,
                "revision": journeys.revision(db, space),
                "cursor": cursor,
                "complete": complete,
                "preferences": policy.public(),
                "enabled": self._enabled(db, space),
            }

    def changes(self, g, after):
        """Stream only committed rows since the previous response.

        Read the cursor and rows from the same SQLite snapshot. Pausing and
        finishing trigger a full, authoritative view with the final trips.
        """
        if type(after) is not int or after < 0 or after > 2**63 - 1:
            raise ValueError("位置读取进度无效")
        with self.lib.gate:
            self.lib.albums.check(g)
            items = self.lib.items
            space = self.lib.albums.space
            state = self.state(g)
        points, none, errors = [], [], []
        with connect(self.lib.db) as db:
            db.execute("BEGIN")
            cursor = db.execute("SELECT coalesce(max(rowid),0) FROM places_v1").fetchone()[0]
            for key, trust, status, payload in db.execute(
                "SELECT asset,trust,result,payload FROM places_v1 NOT INDEXED WHERE rowid>? AND space=? ORDER BY rowid",
                (after, space),
            ):
                a = items.get(key)
                if not a or trusted(a) != trust:
                    continue
                if status == "found":
                    points.append(localities.resolve({"id": key, **json.loads(payload)}))
                elif status == "none":
                    none.append(key)
                else:
                    errors.append(key)
        return {"work": state, "cursor": cursor, "points": points, "missing": none, "errors": errors}

    def enter(self, g):
        """Only an intentional visit to the map or trips page activates indexing."""
        with self.lib.gate:
            self.lib.albums.check(g)
            space = self.lib.albums.space
            if space == "demo" or self.active or self.work.get("phase") in ("paused", "error"):
                return
            with connect(self.lib.db) as db:
                if not self._enabled(db, space):
                    return
            self.start(g, "remaining", automatic=True)

    def start(self, g, mode, *, automatic=False):
        with self.lib.gate:
            self.lib.albums.check(g)
            space = self.lib.albums.space
            if space == "demo":
                raise ValueError("体验地点已提供，无需扫描")
            if self.active:
                raise ValueError("位置读取已在运行")
            if mode not in ("remaining", "retry", "resume"):
                raise ValueError("识别范围无效")
            if mode == "resume":
                if self.work.get("phase") != "paused" or self.work.get("generation") != g:
                    raise ValueError("本次任务已结束")
                mode = self.work["mode"]
            with connect(self.lib.db) as db:
                known = {
                    k: (t, r)
                    for k, t, r in db.execute(
                        "SELECT asset,trust,result FROM places_v1 WHERE space=?", (space,)
                    )
                }
                if not automatic and not self._enabled(db, space):
                    db.execute("INSERT OR REPLACE INTO location_switch VALUES(?,1)", (space,))
            entries = []
            for k, a in self.lib.items.items():
                trust, result = known.get(k, (None, None))
                if (mode == "retry" and result == "error") or (mode != "retry" and trust != trusted(a)):
                    entries.append(a)
            if not entries:
                if automatic:
                    self.buffer = None
                    return
                raise ValueError("当前范围没有待检查的项目")
            self.cancel.set()
            self.cancel = threading.Event()
            waiting = self.lib.analysis_worker.locked()
            self.work = {
                "generation": g,
                "phase": "waiting" if waiting else "reading",
                "active": True,
                "done": 0,
                "total": len(entries),
                "mode": mode,
                "found": 0,
                "errorCount": 0,
                "saved": 0,
            }
            self.worker = threading.Thread(
                target=self._run, args=(g, space, entries, self.cancel), daemon=True, name="LocationHeaders"
            )
            self.worker.start()
            return self.work.copy()

    def _run(self, g, space, entries, cancel):
        buffer = self.buffer

        def valid():
            return self.cancel is cancel and self.lib.counter == g and self.work.get("generation") == g

        def update(**fields):
            with self.lib.gate:
                if valid():
                    self.work = {**self.work, **fields}

        def read(a):
            try:
                point = describe(read_point(buffer.attach(a) if buffer is not None else a))
                status = "found" if point else "none"
            except (
                OSError,
                ValueError,
                ArithmeticError,
                TypeError,
                LookupError,
                SyntaxError,
                struct.error,
                Image.DecompressionBombError,
            ):
                point = {}
                status = "error"
            payload = json.dumps(point, ensure_ascii=False, separators=(",", ":")) if point else "{}"
            return (space, a["id"], trusted(a), status, payload)

        held = False
        try:
            lower_priority()
            while not cancel.is_set():
                held = self.lib.analysis_worker.acquire(timeout=0.12)
                if held:
                    break
            if not held:
                update(active=False, phase="paused", stopping=False)
                return
            update(phase="reading")
            entries = disk_order(entries)
            with connect(self.lib.db) as db:
                # Keep retries outside the catalog lock. A slow concurrent
                # write must not freeze navigation or lose the current batch.
                db.execute("PRAGMA busy_timeout=120")
                pending = []
                found = failures = done = saved = 0
                stamp = time.monotonic()
                reason = ""

                def checkpoint():
                    nonlocal saved, stamp
                    if not pending:
                        return
                    for attempt in range(7):
                        try:
                            with self.lib.gate:
                                if not valid():
                                    return
                                eligible = [
                                    r
                                    for r in pending
                                    if r[1] in self.lib.items and trusted(self.lib.items[r[1]]) == r[2]
                                ]
                                db.executemany(
                                    "INSERT OR REPLACE INTO places_v1 VALUES (?,?,?,?,?)", eligible
                                )
                                db.commit()
                                pending.clear()
                                saved = done
                                stamp = time.monotonic()
                                return
                        except sqlite3.OperationalError as exc:
                            db.rollback()
                            code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
                            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or attempt == 6:
                                raise
                            cancel.wait(min(0.24, 0.02 * 2**attempt))

                try:
                    for rows in batches(entries, read, cancel):
                        done += len(rows)
                        pending.extend(rows)
                        found += sum(r[3] == "found" for r in rows)
                        failures += sum(r[3] == "error" for r in rows)
                        if not saved or len(pending) >= 128 or time.monotonic() - stamp > 0.55:
                            checkpoint()
                        update(done=done, found=found, errorCount=failures, saved=saved)
                except MemoryError:
                    reason = "可用内存较低，已暂停。释放内存后可继续。"
                checkpoint()
            paused = done < len(entries)
            with self.lib.gate:
                if valid() and not paused:
                    self.buffer = None
            update(
                active=False,
                phase="paused" if paused else "done",
                stopping=False,
                saved=saved,
                reason=reason if paused else "",
            )
        except Exception:
            LOG.exception("Location index interrupted")
            update(active=False, phase="error", reason="位置索引中断，请检查本机存储后重试。")
        finally:
            if held:
                self.lib.analysis_worker.release()

    def clear(self, g, include_trips):
        with self.lib.gate, connect(self.lib.db) as db:
            self.lib.albums.check(g)
            if self.active:
                raise ValueError("请先暂停位置识别")
            space = self.lib.albums.space
            if space == "demo":
                raise ValueError("演示位置无需清除")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM places_v1 WHERE space=?", (space,))
            db.execute("DELETE FROM travel_options WHERE space=?", (space,))
            db.execute("DELETE FROM ignored_outings WHERE space=?", (space,))
            db.execute("INSERT OR REPLACE INTO location_switch VALUES(?,0)", (space,))
            if include_trips:
                db.execute("DELETE FROM journeys WHERE space=?", (space,))
            journeys.advance(db, space)
            self.reset_session()

    def for_album(self, db, space, key, revision, *, include_transit=True):
        """Resolve the trip inside the album transaction, in its actual display order."""
        if self.active or type(revision) is not int or journeys.revision(db, space) != revision:
            raise ValueError("请在位置读取结束后重新核对旅程")
        points, _, _, checked = self._read(db, space, self.lib.items)
        for row in journeys.trips(
            db, space, self.lib.items, points, complete=len(checked) == len(self.lib.items)
        ):
            if row["id"] == key:
                if row["unavailable"]:
                    raise ValueError("请先接回或恢复旅程里的全部项目")
                if include_transit:
                    return row["ids"]
                moving = {k for group in row["passages"] for k in group["ids"]}
                ids = [k for k in row["ids"] if k not in moving]
                if not ids:
                    raise ValueError("这段旅程只有途中照片")
                return ids
        raise ValueError("旅程已变化，请重新选择")

    def change_trip(self, body):
        with self.lib.gate, connect(self.lib.db) as db:
            self.lib.albums.check(body.get("g"))
            if self.active:
                raise ValueError("请先暂停位置识别，防止旅程在调整时发生变化")
            space = self.lib.albums.space
            db.execute("BEGIN IMMEDIATE")
            points, _, _, checked = self._read(db, space, self.lib.items)
            rows = journeys.trips(
                db, space, self.lib.items, points, complete=len(checked) == len(self.lib.items)
            )
            return journeys.apply(db, space, rows, self.lib.items, body, points)
