"""Locally scoped routes for supervised culling. No file paths accepted from UI."""

import json
import logging
import secrets
import threading
from pathlib import Path

from flask import jsonify, request, send_file

from .catalog import connect
from .metadata import entry, extract, join_files
from .similar import Matcher
from .sources import decorate, indexed_entry
from .trash import Recycle, path_pair, signature

LOG = logging.getLogger("luma")


def reload_restored(lib, root, selected):
    records = []
    sources = lib.state["sources"]
    index = {s["id"]: s for s in sources}
    for a in selected:
        source = index.get(a.get("source"), sources[0])
        location = Path(source["path"])
        for rel in a["paths"]:
            if Path(rel).suffix.lower() in (".aae", ".xmp"):
                continue
            p = location / rel
            st = p.stat()
            records.append(indexed_entry(entry(p, st, extract(p, st)), source, location))
    restored = join_files(records, root)
    decorate(restored, sources)
    with connect(lib.db) as db:
        for item in restored:
            row = db.execute("SELECT state FROM assets WHERE id=?", (item["id"],)).fetchone()
            if row:
                item.update(json.loads(row[0]))
            lib.items[item["id"]] = item
    lib.items = dict(sorted(lib.items.items(), key=lambda kv: (kv[1]["date"], kv[1]["name"]), reverse=True))
    lib.recount()


class Cleanup:
    def __init__(self, desktop):
        self.lib = desktop.catalog
        self.desktop = desktop
        self.matcher = Matcher(self.lib)
        self.album_matcher = None
        self.search_lock = threading.RLock()
        self.recycle = Recycle(self.lib)
        self.job = {}

    @property
    def busy(self):
        return bool(self.job.get("active"))

    def before_switch(self):
        if self.busy:
            raise ValueError("整理正在进行中，请等待结束")
        with self.search_lock:
            self.matcher.discard()
            if self.album_matcher:
                self.album_matcher.discard()
                self.album_matcher = None

    def stop_search(self):
        with self.search_lock:
            self.matcher.stop()
            if self.album_matcher:
                self.album_matcher.stop()

    def forget_album(self, key):
        with self.search_lock:
            if self.album_matcher and self.album_matcher.album == key:
                self.album_matcher.discard()
                self.album_matcher = None

    def _view(self, album):
        if not album:
            return self.matcher
        if self.album_matcher and self.album_matcher.album == album:
            return self.album_matcher
        return None

    def search_state(self, album, full):
        with self.search_lock:
            view = self._view(album)
            data = view.status(full) if view else {}
            for other in (self.matcher, self.album_matcher):
                if other and other is not view:
                    running = other.status()
                    if running.get("active"):
                        return {**data, **running, "foreign": True, "taskAlbum": other.album}
                    if (
                        running.get("phase") == "paused"
                        and not data.get("active")
                        and data.get("phase") != "paused"
                    ):
                        # Keep the pause banner discoverable outside its album.
                        # Preserve the current view's own results and controls.
                        data["pausedTask"] = {
                            "album": other.album,
                            "scope": running["scope"],
                            "done": running.get("done", 0),
                            "total": running.get("total", 0),
                        }
            return {**data, "taskAlbum": album}

    def routes(self, app, prefix):
        lib = self.lib
        scope = prefix + "/clean"

        @app.get(scope + "/match")
        def status():
            if "g" in request.args and request.args.get("g", type=int) != lib.counter:
                raise ValueError("图库已切换，请重新打开分组")
            return jsonify(self.search_state(request.args.get("album", ""), request.args.get("full") == "1"))

        @app.get(scope + "/estimate")
        def estimate():
            album = request.args.get("album", "")
            if album and len(album) != 32:
                raise ValueError("相簿已变化")
            return jsonify(
                Matcher(lib, album).estimate(request.args.get("g", type=int), request.args.get("scope"))
            )

        @app.post(scope + "/match")
        def match():
            body = request.get_json()
            if self.busy:
                raise ValueError("请等待整理完成")
            album = body.get("album", "")
            if not isinstance(album, str) or (album and len(album) != 32) or body.get("g") != lib.counter:
                raise ValueError("请重新打开要比较的范围")
            with self.search_lock:
                view = self._view(album)
                if body.get("op") == "stop":
                    self.stop_search()
                elif body.get("op") == "skip":
                    if not view:
                        raise ValueError("分组已变化，请重新查找")
                    view.skip(body.get("g"), body.get("id"), bool(body.get("skip")))
                else:
                    if any(m and m.status().get("active") for m in (self.matcher, self.album_matcher)):
                        raise ValueError("已有查找任务，请等待或暂停后重试")
                    if not view:
                        # A single additional snapshot bounds memory when visiting many albums.
                        view = Matcher(lib, album)
                        self.album_matcher = view
                    view.analyze(body.get("g"), body.get("scope"), body.get("portion", "first"))
                return jsonify(self.search_state(album, False))

        @app.get(scope + "/trash")
        def trash():
            if self.busy:
                raise ValueError("整理正在进行中")
            if request.args.get("count") == "1":
                return jsonify(self.recycle.count(request.args.get("g", type=int)))
            return jsonify(self.recycle.list(request.args.get("g", type=int)))

        @app.get(scope + "/thumb/<key>")
        def thumb(key):
            # Recovery previews only read the image component of an indexed item.
            with connect(lib.db) as db:
                row = db.execute("SELECT payload,root FROM clean_baskets WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("无法找到这项记录")
            root, _ = self.recycle.context(request.args.get("g", type=int), row[1])
            rec = json.loads(row[0])
            rel = rec["paths"][0]
            _, p = path_pair(root, rec, rel)
            if signature(p) != rec["_parts"][rel]:
                raise ValueError("文件已改变")
            st = p.stat()
            meta = extract(p, st) if p.suffix.lower() == ".livp" else {}
            asset = {"id": rec["_asset"], "_file": entry(p, st, meta), "_clip": {}}
            return send_file(lib.cache.get(asset, "thumb"), conditional=True)

        @app.post(scope + "/review")
        def review():
            data = request.get_json()
            if self.busy:
                raise ValueError("上一项操作尚未完成")
            return jsonify(
                self.recycle.preview(data.get("g"), data.get("op"), data.get("ids"), data.get("keep", []))
            )

        @app.get(scope + "/job")
        def get_job():
            return jsonify(self.job)

        @app.post(scope + "/commit")
        def commit():
            data = request.get_json()
            if not self.desktop.job_lock.acquire(blocking=False):
                raise ValueError("导出或整理正在进行中")
            jid = secrets.token_hex(8)

            def progress(done, total):
                self.job = {"active": True, "id": jid, "done": done, "total": total}

            def process():
                try:
                    with self.recycle.lock, lib.gate:
                        token = data.get("token")
                        _, plan = self.recycle.tokens.get(token, (None, None))
                        if not plan:
                            raise ValueError("已过期，请重新选择")
                        changed = self.recycle.confirm(token, data.get("phrase", ""), progress)
                        if changed["op"] == "trash" and plan["keep"] and not changed.get("failed"):
                            try:
                                self.matcher.remember_retained(plan["keep"])
                            except Exception:
                                # A preference failure must not turn a successful move into a failed job.
                                LOG.exception("Could not remember the retained photos")
                        if changed["op"] == "restore":
                            subset = [a for a in plan["items"] if a["id"] in changed["entries"]]
                            try:
                                reload_restored(lib, Path(lib.state["path"]), subset)
                            except Exception:
                                LOG.exception("Refresh required after restore")
                                changed["refresh"] = True
                        self.job = {"active": False, "id": jid, "result": changed}
                except Exception as e:
                    LOG.exception("Cleanup failed")
                    self.job = {
                        "active": False,
                        "id": jid,
                        "error": str(e)
                        if isinstance(e, ValueError)
                        else "操作中断。请检查硬盘和写入权限，再刷新图库核对。",
                    }
                finally:
                    self.desktop.job_lock.release()

            progress(0, 0)
            self.stop_search()
            lib.places.stop()
            threading.Thread(target=process, name="PhotoRecovery", daemon=False).start()
            return jsonify(self.job)
