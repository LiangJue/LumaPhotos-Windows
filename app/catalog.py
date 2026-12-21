"""Per-user library index. Original media is always read-only in this module."""

import concurrent.futures as cf
import json
import logging
import os
import re
import stat
import threading
import time
from pathlib import Path

from .albums import ALBUM_SCHEMA, Albums
from .db import connect
from .edits import DEFAULT, check_recipe
from .gpsmeta import HeaderBuffer
from .media import Cache, details
from .metadata import ALL, entry, extract, join_files, uid
from .opening import contains_path, first_item, media_key, normalize_selection
from .places import SCHEMA as PLACE_SCHEMA
from .places import Places
from .scanpreview import WALK_PREVIEW_DELAY, Preview, leading_files, walk_preview
from .sources import (
    decorate,
    indexed_entry,
    prepare_sources,
    selected_source,
    set_id,
    source_spec,
    source_status,
)

LOG = logging.getLogger("luma")
ASSET_FIELDS = ("edit", "favorite", "stars", "accepted", "note", "classification")
SECTIONS = {"pinned", "albums", "media", "more", "days", "folders", "places"}
COLLECTIONS = {
    "map",
    "trips",
    "screens",
    "live",
    "photo",
    "video",
    "burst",
    "near",
    "exact",
    "trash",
    "favorite",
    "edited",
    "rated",
    "review",
}


def valid_layout(layout):
    """Layout is device-local. It must never carry paths, search text or asset IDs."""
    if not isinstance(layout, dict) or set(layout) != {"sections", "pinned", "collapsed"}:
        return False
    for key, choices in (("sections", SECTIONS), ("collapsed", SECTIONS), ("pinned", COLLECTIONS)):
        values = layout[key]
        if (
            not isinstance(values, list)
            or len(values) > len(choices)
            or not all(isinstance(v, str) and v in choices for v in values)
            or len(set(values)) != len(values)
            or (
                key == "sections"
                and set(values) not in (SECTIONS, SECTIONS - {"places"}, SECTIONS - {"places", "albums"})
            )
        ):
            return False
    return True


def short(a):
    return {k: v for k, v in a.items() if not k.startswith("_")}


class Catalog:
    def __init__(self, home):
        self.home = Path(home)
        self.home.mkdir(exist_ok=True, parents=True)
        self.db = self.home / "index.sqlite3"
        with connect(self.db) as con:
            con.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,meta TEXT);
                CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,state TEXT);
                CREATE TABLE IF NOT EXISTS roots(id TEXT PRIMARY KEY,path TEXT,seen REAL);
                CREATE TABLE IF NOT EXISTS visual_v2(id TEXT PRIMARY KEY, descriptor TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS clean_baskets(id TEXT PRIMARY KEY,root TEXT NOT NULL,stamp TEXT NOT NULL,payload TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS by_cleanup_folder ON clean_baskets(root,stamp);
                CREATE TABLE IF NOT EXISTS clean_skips(id TEXT PRIMARY KEY,when_skipped REAL);
                CREATE TABLE IF NOT EXISTS collection_layout(id INTEGER PRIMARY KEY CHECK(id=1), layout TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_sets(id TEXT PRIMARY KEY, spec TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS browse_positions(id TEXT PRIMARY KEY, spot TEXT NOT NULL);
            """)
            con.executescript(ALBUM_SCHEMA)
            con.executescript(PLACE_SCHEMA)
        self.albums = Albums(self)
        self.places = Places(self)
        self.cache = Cache(self.home / "cache")
        self.gate = threading.RLock()
        self.analysis_worker = threading.Lock()
        self.items = {}
        self.counter = 0
        self.previous = None
        self.state = {"generation": 0, "phase": "idle", "total": 0, "count": 0, "skipped": 0, "demo": False}
        self.stop = threading.Event()
        self.preview = None
        self.permit = threading.Event()
        self.permit.set()
        threading.Thread(target=self.cache.trim, daemon=True).start()

    def recent(self):
        with connect(self.db) as db:
            rows = db.execute(
                "SELECT r.id,r.path,s.spec FROM roots r LEFT JOIN source_sets s ON r.id=s.id "
                "ORDER BY r.seen DESC LIMIT 8"
            )
            result = []
            for rid, path, spec in rows:
                paths = [x["path"] for x in json.loads(spec)] if spec else [path]
                label = (
                    path if len(paths) == 1 else "统一图库 · " + "、".join(Path(p).name or p for p in paths)
                )
                result.append({"id": rid, "path": label, "paths": paths})
            return result

    def forget(self, rid):
        with connect(self.db) as db:
            row = db.execute("SELECT spec FROM source_sets WHERE id=?", (rid,)).fetchone()
            if row:
                db.execute("DELETE FROM browse_positions WHERE id=?", (set_id(json.loads(row[0])),))
            db.execute("DELETE FROM source_sets WHERE id=?", (rid,))
            db.execute("DELETE FROM roots WHERE id=?", (rid,))

    def open_recent(self, rid):
        with connect(self.db) as db:
            row = db.execute(
                "SELECT r.path,s.spec FROM roots r LEFT JOIN source_sets s ON r.id=s.id WHERE r.id=?",
                (rid,),
            ).fetchone()
        if not row:
            raise ValueError("请重新选择文件夹")
        if row[1]:
            self._begin(json.loads(row[1]))
        else:
            self.start(row[0])

    def _remember(self, sources, replace, items):
        key = set_id(sources)
        rid = uid(Path(sources[0]["path"])) if len(sources) == 1 else key
        # Older builds can still open the first real directory in their recent list.
        name = sources[0]["path"]
        with connect(self.db) as db:
            if replace and replace != rid:
                db.execute("DELETE FROM roots WHERE id=?", (replace,))
            db.execute("INSERT OR REPLACE INTO roots VALUES(?,?,?)", (rid, name, time.time()))
            db.execute(
                "INSERT OR REPLACE INTO source_sets VALUES(?,?)", (rid, json.dumps(source_spec(sources)))
            )
            db.execute("DELETE FROM roots WHERE id NOT IN (SELECT id FROM roots ORDER BY seen DESC LIMIT 8)")
            db.execute("DELETE FROM source_sets WHERE id NOT IN (SELECT id FROM roots)")
            old = db.execute("SELECT spot FROM browse_positions WHERE id=?", (key,)).fetchone()
            spot = json.loads(old[0]) if old else None
            if spot and (replace or spot.get("anchor") not in items):
                spot = None
            if (
                spot
                and spot.get("source") == "album"
                and not db.execute(
                    "SELECT 1 FROM album_members m JOIN album_nodes n ON m.album=n.id "
                    "WHERE n.space='local' AND m.album=? AND m.asset=?",
                    (spot.get("value"), spot["anchor"]),
                ).fetchone()
            ):
                spot = None
        return rid, spot

    def save_position(self, g, data):
        with self.gate:
            if (
                self.counter != g
                or self.state["phase"] != "ready"
                or self.state["demo"]
                or self.state.get("shallow")
            ):
                return
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("anchor"), str)
                or data["anchor"] not in self.items
            ):
                raise ValueError("浏览位置已变化")
            spot = {"anchor": data["anchor"], "ascending": data.get("ascending") is True}
            offset = data.get("offset")
            if type(offset) in (int, float) and 0 <= offset < 1:
                spot["offset"] = offset
            if data.get("age") in ("30", "90", "180", "365", "date"):
                spot["age"] = data["age"]
                date = data.get("date")
                if isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                    spot["date"] = date
                elif data["age"] == "date":
                    spot.pop("age")
            if data.get("maybe") is True:
                spot["maybe"] = True
            period = data.get("period")
            if isinstance(period, str) and re.fullmatch(r"\d{4}(-\d{2})?", period):
                spot["period"] = period
            for key in ("columns", "shotColumns"):
                value = data.get(key)
                if type(value) is int and 3 <= value <= 13:
                    spot[key] = value
            filters = ("all", "photo", "live", "video", "screens", "review", "favorite", "edited", "rated")
            if data.get("filter") in filters:
                spot["filter"] = data["filter"]
            if data.get("source") in (*filters, "album", "root", "folder", "day"):
                spot["source"] = data["source"]
            if spot.get("source") == "folder":
                # Derive the directory from the indexed photo, not a path from the WebView.
                spot["value"] = self.items[spot["anchor"]]["folder"]
            if spot.get("source") == "day":
                spot["value"] = self.items[spot["anchor"]]["date"][:10]
            if (
                spot.get("source") in ("album", "root")
                and isinstance(data.get("value"), str)
                and len(data["value"]) == 32
            ):
                spot["value"] = data["value"]
            with connect(self.db) as db:
                db.execute(
                    "INSERT OR REPLACE INTO browse_positions VALUES(?,?)",
                    (set_id(self.state["sources"]), json.dumps(spot)),
                )

    def source_update(self, g, op, sid=None, paths=()):
        with self.gate:
            current = self.state
            if self.counter != g or current["phase"] != "ready" or current["demo"]:
                raise ValueError("请先打开自己的图库")
            if current.get("shallow"):
                raise ValueError("当前只看同一文件夹，请先打开完整文件夹再管理来源")
            refs = source_spec(current["sources"])
            if op == "add":
                refs.extend(selected_source(p) for p in paths)
            else:
                match = next((s for s in refs if s["id"] == sid), None)
                if not match:
                    raise ValueError("未找到这个来源，请刷新")
                if op == "drop":
                    refs.remove(match)
                    if not refs:
                        self.forget(current.get("recentId"))
                        self.home_screen()
                        return
                elif op == "relink":
                    new = selected_source(paths[0])
                    if new["id"] != sid:
                        raise ValueError("所选目录和原来的磁盘或文件夹不一致。请重新连接原盘，再选择原目录。")
                    match.update(new)
                else:
                    raise ValueError("来源操作无效")
            self._begin(refs, replace=current.get("recentId"))

    def refresh(self):
        s = self.state
        if s["phase"] != "ready":
            raise ValueError("请等待图库加载完成")
        self._begin(
            source_spec(s["sources"]), s["demo"], s.get("practice", False), shallow=s.get("shallow", False)
        )

    def connections(self):
        s = self.state
        return {v["id"]: source_status(v) for v in s.get("sources", ())}

    def recount(self):
        counts = {}
        for a in self.items.values():
            k = a.get("source")
            counts[k] = counts.get(k, 0) + 1
        self.state = {
            **self.state,
            "length": len(self.items),
            "sources": [{**s, "count": counts.get(s["id"], 0)} for s in self.state["sources"]],
        }

    def layout(self):
        with connect(self.db) as db:
            row = db.execute("SELECT layout FROM collection_layout WHERE id=1").fetchone()
        if row:
            try:
                layout = json.loads(row[0])
                if valid_layout(layout):
                    return layout
            except ValueError:
                LOG.warning("Ignored invalid collection preferences")
        return None

    def save_layout(self, layout):
        if not valid_layout(layout):
            raise ValueError("精选集设置无效，请重新设置")
        with connect(self.db) as db:
            db.execute("INSERT OR REPLACE INTO collection_layout VALUES(1,?)", (json.dumps(layout),))
        return layout

    def fetch(self, key):
        with self.gate:
            if key not in self.items:
                raise ValueError("图库已切换，请重新打开照片")
            return self.items[key]

    def viewable(self, key):
        # In-progress assets are exposed exclusively to read-only media/detail
        # routes. Editing, cleanup, albums, export and analysis require final IDs.
        with self.gate:
            if key in self.items:
                return self.items[key]
            if self.preview and self.state["phase"] in ("walking", "reading", "pairing"):
                asset = self.preview.visible.get(key)
                if asset:
                    return asset
            return self.fetch(key)

    def preview_items(self, g, offset):
        with self.gate:
            if (
                self.counter != g
                or not self.preview
                or self.state["phase"] not in ("walking", "reading", "pairing")
            ):
                return []
            return [short(a) for a in self.preview.page(max(0, offset), 480)]

    def pause_scan(self, g, paused):
        with self.gate:
            if g != self.counter or self.state["phase"] not in ("walking", "reading"):
                return False
            if paused:
                self.permit.clear()
            else:
                self.permit.set()
            self.update(g, paused=bool(paused))
            return True

    def get_items(self, generation):
        with self.gate:
            if generation != self.state["generation"]:
                raise ValueError("图库正在更新")
            items = list(self.items.values())
        return [short(a) for a in items]

    def change(self, key, data):
        with self.gate:
            item = self.fetch(key)
            generation = self.counter
        patch = {k: bool(data[k]) for k in ("favorite", "accepted") if k in data}
        if "classification" in data:
            if data["classification"] not in ("screenshot", "photo", None) or item["kind"] != "photo":
                raise ValueError("只有静态照片可更改截屏标记")
            patch["classification"] = data["classification"]
        if "note" in data:
            patch["note"] = str(data["note"])[:400]
        if "stars" in data and type(data["stars"]) == int and 0 <= data["stars"] <= 5:
            patch["stars"] = data["stars"]
        if "edit" in data:
            recipe = data["edit"]
            if recipe:
                n = len(details(item)["frames"]) if item["kind"] == "live" else 0
                recipe = check_recipe(recipe, n)
            patch["edit"] = recipe if recipe and recipe != DEFAULT else None
        with self.gate:
            if self.counter != generation:
                raise ValueError("图库已切换，请重新打开照片")
            return self._apply([key], patch)[0]

    def favorites(self, generation, ids, value):
        with self.gate:
            if generation != self.counter or self.state.get("phase") != "ready":
                raise ValueError("图库已变化，请重新选择")
            if (
                type(value) is not bool
                or not isinstance(ids, list)
                or not 0 < len(ids) <= 6000
                or not all(isinstance(k, str) and k in self.items for k in ids)
                or len(set(ids)) != len(ids)
            ):
                raise ValueError("请选择当前图库中的 1 到 6000 个项目")
            return self._apply(ids, {"favorite": value})

    def _apply(self, keys, patch):
        # Caller holds gate. Publish to the gallery only after every row commits.
        changed = {}
        rows = []
        for key in keys:
            item = self.fetch(key)
            state = {k: item[k] for k in ASSET_FIELDS if k in item}
            state.update(patch)
            changed[key] = {**item, **state}
            rows.append((key, json.dumps(state, ensure_ascii=False)))
        with connect(self.db) as db:
            db.executemany("INSERT OR REPLACE INTO assets VALUES(?,?)", rows)
        self.items.update(changed)
        launch = self.state.get("launch")
        if launch and launch["id"] in changed:
            self.update(self.counter, launch=short(changed[launch["id"]]))
        return [short(a) for a in changed.values()]

    def update(self, generation, **patch):
        with self.gate:
            if self.counter == generation:
                self.state = {**self.state, **patch}

    def open_selection(self, paths):
        roots, target = normalize_selection(paths)
        self._begin([selected_source(p) for p in roots], target=target, shallow=target is not None)

    def start(self, path, demo=False, practice=False, *, showcase=False):
        if not path:
            return
        paths = path if isinstance(path, (tuple, list)) else [path]
        self._begin([selected_source(p) for p in paths], demo, practice, showcase=showcase)

    def _begin(
        self, entries, demo=False, practice=False, replace=None, *, target=None, shallow=False, showcase=False
    ):
        sources = prepare_sources(entries)
        root = Path(sources[0]["path"])
        label = sources[0]["label"] if len(sources) == 1 else f"统一图库 · {len(sources)} 个来源"
        with self.gate:
            self.stop.set()
            self.places.reset_session()
            self.permit.set()
            self.stop = threading.Event()
            self.permit = threading.Event()
            self.permit.set()
            self.preview = None
            self.counter += 1
            g = self.counter
            if self.state["phase"] in ("ready", "idle"):
                self.previous = (self.state, self.items)
            self.items = {}
            self.state = {
                "generation": g,
                "phase": "walking",
                "count": 0,
                "total": 0,
                "skipped": 0,
                "demo": demo,
                "practice": practice,
                "shallow": shallow,
                "showcase": showcase,
                "path": str(root),
                "sources": sources,
                "label": "整理练习" if practice else "体验图库" if demo else label,
            }
            threading.Thread(
                target=self.scan,
                args=(sources, g, self.stop, replace, self.permit, target, shallow),
                name="ReadLibrary",
                daemon=True,
            ).start()

    def home_screen(self):
        with self.gate:
            self.places.reset_session()
            self.stop.set()
            self.permit.set()
            self.preview = None
            self.counter += 1
            self.previous = None
            self.items = {}
            self.state = {"generation": self.counter, "phase": "idle", "total": 0, "count": 0, "skipped": 0, "demo": False}

    def cancel(self, generation=None):
        with self.gate:
            if generation is not None and (
                generation != self.counter or self.state["phase"] in ("ready", "idle")
            ):
                return
            self.stop.set()
            self.places.reset_session()
            self.permit.set()
            self.preview = None
            self.counter += 1
            self.state, self.items = self.previous or ({"phase": "idle", "demo": False}, {})
            self.state = {**self.state, "generation": self.counter, "focusId": "", "showcase": False}
            if self.state.get("sources"):
                self.root_sig = self.state["sources"][0]["id"]
            self.previous = None

    def scan(self, sources, g, cancel, replace, permit, target=None, shallow=False):
        try:
            self._scan(sources, g, cancel, replace, permit, target, shallow)
        except Exception:
            LOG.exception("Scan failed")
            with self.gate:
                if g == self.counter:
                    self.preview = None
                    self.update(g, phase="error", error="读取文件夹失败，请检查硬盘连接和访问权限。")

    def _scan(self, sources, g, cancel, replace, permit, target=None, shallow=False):
        # Reuse bytes already in the identification pass, without putting
        # private EXIF data in files.meta or reading any extra media here.
        with self.gate, connect(self.db) as db:
            if g != self.counter or cancel.is_set():
                return
            space = self.albums.space
            buffer = HeaderBuffer() if space != "demo" and self.places._enabled(db, space) else None

        def read_header_for_index(path, st):
            return extract(path, st, buffer=buffer)

        # Enumerate the explicit roots on refresh. Only new/changed fingerprints
        # require media header reads; deletions disappear from the rebuilt view.
        skipped = reused = 0

        def allowed():
            while not permit.is_set():
                if cancel.is_set():
                    return False
                permit.wait(0.08)
            return not cancel.is_set()

        todo = []
        ignore = {
            "system volume information",
            "$recycle.bin",
            ".trash",
            ".spotlight-v100",
            ".fseventsd",
            ".trashes",
            ".thumbnails",
            "node_modules",
            "__macosx",
        }
        last = started = time.monotonic()
        first_page = None
        primed = {}
        if target is not None:
            focus, primed = first_item(self.db, sources[0], target, read_header_for_index, allowed)
            with self.gate:
                if focus is None or cancel.is_set() or g != self.counter:
                    return
                first_page = Preview([], sources)
                first_page.add([focus])
                self.preview = first_page
                # Only a definitive local identity may be edited before the
                # complete directory join. Uncertain pairs stay read-only.
                confirmed = focus["status"] in ("", "id", "package")
                if confirmed:
                    self.items[focus["id"]] = focus
                self.update(
                    g, launch=short(focus), focusId=focus["id"], quickReadOnly=not confirmed, previewCount=1
                )
        for source in sources:
            if not source["online"]:
                continue
            root = Path(source["path"])
            self.update(g, scanning=source["label"])

            def onerror(ex, current=root):
                nonlocal skipped
                if os.path.normcase(str(ex.filename)) == os.path.normcase(str(current)):
                    raise ex
                skipped += 1

            for base, dirs, files in os.walk(root, onerror=onerror, followlinks=False):
                if not allowed():
                    return
                here = Path(base)
                dir_start = len(todo)
                if shallow:
                    dirs.clear()
                dirs[:] = [
                    d
                    for d in dirs
                    if d.lower() not in ignore
                    and not d.casefold().startswith((".luma-", "._"))
                    and not (here / d).is_symlink()
                    and not (here / d).is_junction()
                    and (here / d) != self.home
                ]
                for name in files:
                    if name.startswith("._") or os.path.splitext(name)[1].lower() not in ALL:
                        continue
                    if not allowed():
                        return
                    p = here / name
                    try:
                        st = p.stat(follow_symlinks=False)
                        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                            continue
                    except OSError:
                        skipped += 1
                        continue
                    fingerprint = media_key(p, st, source, root)
                    todo.append((p, st, fingerprint, source, root))
                    if time.monotonic() - last > 0.18:
                        self.update(g, total=len(todo), skipped=skipped)
                        last = time.monotonic()
                        if first_page is None and len(todo) >= 48 and last - started >= WALK_PREVIEW_DELAY:
                            # Include all siblings of the first names or omit the
                            # name entirely while this directory is incomplete.
                            sample = todo[:32]
                            if dir_start < len(sample):
                                counts = {}
                                for candidate in files:
                                    stem, ext = os.path.splitext(candidate)
                                    if ext.lower() in ALL:
                                        counts[stem.casefold()] = counts.get(stem.casefold(), 0) + 1
                                present = {}
                                for candidate, *_ in sample[dir_start:]:
                                    stem = candidate.stem.casefold()
                                    present[stem] = present.get(stem, 0) + 1
                                sample = sample[:dir_start] + [
                                    r
                                    for r in sample[dir_start:]
                                    if counts.get(r[0].stem.casefold()) == present[r[0].stem.casefold()]
                                ]
                            first_page, primed = walk_preview(
                                self.db, sample, sources, read_header_for_index, allowed
                            )
                            with self.gate:
                                if cancel.is_set() or g != self.counter:
                                    return
                                self.preview = first_page
                                self.update(g, previewCount=len(first_page.ids))
        first_count = len(first_page.ids) if first_page else 0
        self.update(g, phase="reading", total=len(todo), skipped=skipped, previewCount=first_count)
        results = []
        with connect(self.db) as db:
            states = dict(db.execute("SELECT id,state FROM assets"))
            known = {}
            for i in range(0, len(todo), 600):
                if not allowed():
                    return
                keys = [r[2] for r in todo[i : i + 600]]
                known.update(
                    db.execute(
                        "SELECT id,meta FROM files WHERE id IN (" + ",".join("?" for _ in keys) + ")", keys
                    )
                )
            reused = len(known) - sum(k in known for k in primed)
            pending = [r for r in todo if r[2] not in known]
            # Cached assets need no disk reads. Publish them before indexing new
            # imports. Fully warm opens skip the extra provisional join entirely.
            preview = Preview(todo, sources) if pending and len(todo) >= 240 else None
            if preview:
                if first_page:
                    preview.add(first_page.visible.values())
                with self.gate:
                    if self.counter != g or cancel.is_set():
                        return
                    self.preview = preview

            def apply_states(items):
                for a in items:
                    if a["id"] in states:
                        a.update(json.loads(states[a["id"]]))

            def publish(batch, source):
                visible = preview.prepare(batch) if preview else []
                if visible:
                    apply_states(visible)
                with self.gate:
                    if self.counter != g or cancel.is_set():
                        return
                    if visible:
                        preview.add(visible)
                    self.update(
                        g,
                        count=len(results),
                        reused=min(len(results), reused),
                        scanning=source["label"],
                        previewCount=len(preview.ids) if preview else first_count,
                    )

            prior = 0
            for p, st, k, source, root in todo:
                if k not in known:
                    continue
                if not allowed():
                    return
                results.append(indexed_entry(entry(p, st, json.loads(known.pop(k))), source, root))
                if len(results) - prior >= 480:
                    publish(results[prior:], source)
                    prior = len(results)
            if len(results) > prior:
                publish(results[prior:], source)
                prior = len(results)

            def read(rec):
                p, st, key, *_ = rec
                if not allowed():
                    return None
                return primed[key] if key in primed else read_header_for_index(p, st)

            pending = leading_files(pending) if preview else pending
            with cf.ThreadPoolExecutor(max_workers=2, thread_name_prefix="Headers") as pool:
                i = 0
                while i < len(pending):
                    if not allowed():
                        return
                    # Show the first verified photographs early. Commit small
                    # checkpoints so cancel/reopen can reuse completed headers.
                    step = 24 if preview and not preview.ids else 120
                    batch = pending[i : i + step]
                    i += len(batch)
                    new = []
                    for (p, st, k, source, root), m in zip(batch, pool.map(read, batch)):
                        if m is None or cancel.is_set():
                            break
                        if not m["err"]:
                            new.append((k, json.dumps(m)))
                        results.append(indexed_entry(entry(p, st, m), source, root))
                        if time.monotonic() - last > 0.35 or (
                            preview and not preview.ids and len(results) - prior >= 12
                        ):
                            publish(results[prior:], source)
                            prior = len(results)
                            last = time.monotonic()
                    if new:
                        db.executemany("INSERT OR REPLACE INTO files VALUES(?,?)", new)
                        db.commit()
                    if cancel.is_set():
                        return
                    if len(results) > prior:
                        publish(results[prior:], source)
                        prior = len(results)
            if not allowed():
                return
            self.update(g, phase="pairing", paused=False, count=len(results), reused=reused, scanning="")
            # Recompute the definitive cross-folder set without depending on
            # which headers were cached or which source reached the screen first.
            joined = join_files(results, Path(sources[0]["path"]))
            sources = decorate(joined, sources)
            apply_states(joined)
        for source in sources:
            if source["online"] and source_status(source):
                raise OSError(f"{source['label']} 在扫描期间断开或已变更，请接回并重新打开。")
        with self.gate:
            if cancel.is_set() or self.counter != g:
                return
            active = {a["id"]: a for a in joined}
            focus_id = ""
            if target is not None:
                focus_id = next((k for k, a in active.items() if contains_path(a, target)), "")
                if not focus_id:
                    raise ValueError("选中的文件已移动或不可用，请重新打开")
                # A local edit can commit after the initial snapshot of assets.
                for k, item in self.items.items():
                    if k in active:
                        active[k].update({name: item[name] for name in ASSET_FIELDS if name in item})
            elif self.state.get("showcase"):
                live = [a for a in joined if a["kind"] == "live" and a["status"] == "id"]
                if live:
                    focus_id = next((a for a in live if a["name"] == "花开.HEIC"), live[0])["id"]
            self.places.buffer = buffer
            rid, spot = (
                (None, None) if self.state["demo"] or shallow else self._remember(sources, replace, active)
            )
            self.items = active
            self.preview = None
            self.root_sig = sources[0]["id"]
            self.previous = None
            self.update(
                g,
                phase="ready",
                focusId=focus_id,
                launch=None,
                quickReadOnly=False,
                previewCount=0,
                length=len(self.items),
                sources=sources,
                recentId=rid,
                spot=spot,
                reused=reused,
                read=len(results) - reused,
            )
