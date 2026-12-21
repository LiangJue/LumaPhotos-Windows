"""Loopback-only UI. File and folder access comes from native dialogs, never URL paths."""

import gzip
import json
import logging
import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file, send_from_directory
from waitress import create_server
from werkzeug.exceptions import HTTPException

from . import localities
from .atlas import atlas_routes
from .catalog import Catalog
from .cleanup_api import Cleanup
from .edits import DEFAULT
from .exporter import export
from .media import OriginalUnavailable, details

BASE = Path(__file__).resolve().parent.parent
LOG = logging.getLogger("luma")


class Desktop:
    def __init__(self, home):
        self.catalog = Catalog(home)
        self.window = None
        self.last_export = None
        self.job = {}
        self.job_lock = threading.Lock()
        self.document = BASE / "guide"
        self.scope = "/" + secrets.token_urlsafe(32)
        self.clean = Cleanup(self)
        self.app = self.make_app()
        self.server = None
        self.dialog_gate = threading.Lock()
        self._drop_lock = threading.Lock()
        self._pending_drop = None

    def pick(self, output=False, *, single=False):
        import webview

        with self.dialog_gate:
            from System import Action

            selected = []

            def choose():
                if single:
                    # File types mirror metadata.ALL. pywebview expects
                    # semicolon-separated Windows patterns.
                    from .metadata import ALL

                    media = ";".join("*" + ext for ext in sorted(ALL))
                    result = self.window.create_file_dialog(
                        webview.FileDialog.OPEN,
                        allow_multiple=False,
                        file_types=(f"照片和视频 ({media})", "所有文件 (*.*)"),
                    )
                    if result:
                        selected.append(str(result[0]))
                    return
                result = self.window.create_file_dialog(
                    webview.FileDialog.FOLDER,
                    allow_multiple=not output,
                    directory=str(self.last_export.parent)
                    if output and self.last_export
                    else str(Path.home()),
                )
                if result:
                    selected.extend(str(p) for p in result)

            # Always show the modal shell picker on the WinForms STA, not a request thread.
            self.window.native.Invoke(Action(choose))
        if not selected:
            return None
        return selected[0] if output or len(selected) == 1 else selected

    def receive_drop(self, sender, args):
        """Accept native WebView2 file objects only, never browser-provided paths."""
        try:
            if str(args.Source) != self.url or args.get_WebMessageAsJson() != '"FilesDropped"':
                return
            objects = args.get_AdditionalObjects()
            paths = [str(f.Path) for f in objects or () if "CoreWebView2File" in str(type(f)) and f.Path]
            token = secrets.token_urlsafe(20)
            with self._drop_lock:
                self._pending_drop = (token, time.monotonic(), paths, self.catalog.counter)
            sender.PostWebMessageAsJson(json.dumps({"type": "luma-drop", "token": token}))
        except Exception:
            LOG.exception("Could not receive the native drop")

    def take_drop(self, token, generation):
        with self._drop_lock:
            value = self._pending_drop
            if not value or token != value[0]:
                raise ValueError("请重新从资源管理器拖入文件或文件夹")
            self._pending_drop = None
        if generation != self.catalog.counter or generation != value[3] or time.monotonic() - value[1] > 20:
            raise ValueError("图库已变化，请重新拖入")
        if not value[2]:
            raise ValueError("没有读到本地路径，请先把文件从手机或压缩包复制到磁盘")
        return value[2]

    def bind(self):
        self.server = create_server(
            self.app,
            host="127.0.0.1",
            port=0,
            threads=12,
            clear_untrusted_proxy_headers=True,
            url_scheme="http",
            channel_timeout=300,
            max_request_body_size=1024 * 1024,
            expose_tracebacks=False,
        )
        self.host = "127.0.0.1:" + str(self.server.effective_port)
        self.url = "http://" + self.host + self.scope + "/"
        threading.Thread(target=self.server.run, name="LocalGallery", daemon=True).start()
        return self.url

    def stop(self):
        self.clean.stop_search()
        self.catalog.places.stop()
        self.catalog.stop.set()
        self.catalog.permit.set()
        if self.server:
            self.server.close()

    def make_app(self):
        app = Flask("LumaPhotos", static_folder=None)
        app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
        scope = self.scope
        lib = self.catalog
        atlas_routes(app, scope)

        @app.before_request
        def local():
            if request.host != self.host or not request.path.startswith(scope + "/"):
                abort(404)
            if request.method != "GET" and (
                request.headers.get("Origin") != "http://" + self.host or not request.is_json
            ):
                abort(403)

        @app.after_request
        def headers(res):
            res.headers["Referrer-Policy"] = "no-referrer"
            res.headers["X-Content-Type-Options"] = "nosniff"
            res.headers["Cross-Origin-Resource-Policy"] = "same-origin"
            res.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            )
            res.headers["Cache-Control"] = (
                "private, max-age=86400"
                if "/media/" in request.path or "/atlas/" in request.path
                else "no-store"
            )
            if (
                res.is_json
                and "Content-Encoding" not in res.headers
                and "gzip" in request.headers.get("Accept-Encoding", "")
                and len(res.get_data()) > 2048
            ):
                res.set_data(gzip.compress(res.get_data(), compresslevel=2))
                res.headers["Content-Encoding"] = "gzip"
            return res

        @app.errorhandler(Exception)
        def error(e):
            if isinstance(e, HTTPException):
                return jsonify(error="请求无效"), e.code
            if isinstance(e, ValueError):
                return jsonify(error=str(e)), 400
            LOG.exception("Gallery operation failed")
            if isinstance(e, PermissionError):
                msg = "没有访问权限，请换一个位置"
            elif isinstance(e, FileNotFoundError):
                msg = "找不到文件，请检查硬盘连接并刷新"
            elif isinstance(e, OSError):
                msg = "文件无法读写，请检查格式及磁盘空间"
            else:
                msg = "无法完成操作，请查看本地日志"
            return jsonify(error=msg), 500

        @app.get(scope + "/")
        def index():
            return send_file(BASE / "web" / "index.html")

        @app.get(scope + "/assets/<path:name>")
        def asset(name):
            return send_from_directory(BASE / "web" / "assets", name)

        @app.get(scope + "/state")
        def get_state():
            return jsonify({**lib.state, "recent": lib.recent(), "export": self.job})

        @app.get(scope + "/connected")
        def connected():
            issues = lib.connections()
            return jsonify(online=not any(issues.values()), issues=issues)

        @app.get(scope + "/places/work")
        def place_work():
            return jsonify(lib.places.state(request.args.get("g", type=int)))

        @app.get(scope + "/atlas/localities")
        def city_names():
            return jsonify(localities.name_index())

        @app.get(scope + "/places/changes")
        def place_changes():
            return jsonify(
                lib.places.changes(request.args.get("g", type=int), request.args.get("after", type=int))
            )

        @app.get(scope + "/places")
        def places():
            return jsonify(lib.places.snapshot(request.args.get("g", type=int)))

        @app.post(scope + "/places")
        def index_places():
            data = request.get_json()
            if not isinstance(data, dict):
                return jsonify(error="位置读取请求无效"), 400
            g = data.get("g")
            op = data.get("op")
            if self.clean.busy:
                raise ValueError("请等待当前文件操作完成")
            if op == "enter":
                lib.places.enter(g)
                return jsonify(lib.places.snapshot(g))
            if op == "pause":
                with lib.gate:
                    lib.albums.check(g)
                    lib.places.stop()
            elif op == "clear":
                if data.get("confirm") is not True:
                    raise ValueError("请先确认清除本机位置记录")
                lib.places.clear(g, data.get("includeTrips") is True)
            else:
                lib.places.start(g, op)
            return jsonify(lib.places.state(g))

        @app.post(scope + "/journeys")
        def journey():
            if self.clean.busy:
                raise ValueError("请等待当前文件操作完成")
            payload = request.get_json()
            if not isinstance(payload, dict):
                return jsonify(error="旅程请求无效"), 400
            changed = lib.places.change_trip(payload)
            return jsonify({**lib.places.snapshot(payload["g"]), "changed": changed})

        @app.post(scope + "/position")
        def position():
            data = request.get_json()
            lib.save_position(data.get("g"), data.get("spot"))
            return jsonify(ok=True)

        @app.route(scope + "/albums", methods=["GET", "POST"])
        def albums():
            if request.method == "GET":
                return jsonify(lib.albums.snapshot(request.args.get("g", type=int)))
            if self.clean.busy:
                raise ValueError("请等待文件操作完成")
            data = request.get_json()
            result = lib.albums.apply(data)
            if data.get("op") == "delete":
                self.clean.forget_album(data.get("id"))
            return jsonify(result)

        @app.get(scope + "/items")
        def items():
            return jsonify(lib.get_items(request.args.get("g", type=int)))

        @app.get(scope + "/previews")
        def previews():
            return jsonify(
                lib.preview_items(request.args.get("g", type=int), request.args.get("first", 0, type=int))
            )

        @app.post(scope + "/scan")
        def scan():
            body = request.get_json()
            if type(body.get("paused")) is not bool:
                raise ValueError("暂停操作无效")
            return jsonify(ok=lib.pause_scan(body.get("g"), body["paused"]))

        @app.route(scope + "/layout", methods=["GET", "POST"])
        def layout():
            return jsonify(lib.layout() if request.method == "GET" else lib.save_layout(request.get_json()))

        @app.post(scope + "/favorites")
        def favorites():
            data = request.get_json()
            return jsonify(lib.favorites(data.get("g"), data.get("ids"), data.get("value")))

        @app.post(scope + "/folder")
        def folder():
            if not self.job_lock.acquire(blocking=False):
                raise ValueError("请等待目录选择、导出或文件操作完成")
            try:
                return change_folder()
            finally:
                self.job_lock.release()

        def change_folder():
            data = request.get_json()
            if self.job.get("active"):
                raise ValueError("请等待当前导出完成")
            op = data.get("op")
            if self.clean.busy:
                raise ValueError("请等待整理完成")
            previous = lib.counter
            if op == "cancel":
                lib.cancel(data.get("g"))
            elif op == "home":
                lib.home_screen()
            elif op == "forget":
                lib.forget(data.get("id"))
            elif op == "practice":
                path = lib.home / "整理练习"
                if not path.exists():
                    shutil.copytree(BASE / "practice", path)
                if path.is_symlink() or path.is_junction():
                    raise ValueError("练习目录异常")
                lib.start(path, True, practice=True)
            elif op == "demo":
                lib.start(BASE / "demo", True, showcase=True)
            elif op == "file":
                path = self.pick(single=True)
                if path:
                    lib.open_selection(path)
            elif op == "native":
                lib.open_selection(self.take_drop(data.get("id"), data.get("g")))
            elif op == "expand":
                if previous != data.get("g") or not lib.state.get("shallow") or lib.state["phase"] != "ready":
                    raise ValueError("请从当前文件夹继续浏览")
                lib.start(lib.state["path"])
            elif op == "recent":
                lib.open_recent(data.get("id"))
            elif op == "refresh":
                lib.refresh()
            elif op == "drop":
                lib.source_update(data.get("g"), op, data.get("id"))
            elif op in ("add", "relink"):
                paths = self.pick()
                if paths:
                    paths = paths if isinstance(paths, (list, tuple)) else [paths]
                    if op == "relink" and len(paths) != 1:
                        raise ValueError("请只选择要重新连接的原文件夹")
                    lib.source_update(data.get("g"), op, data.get("id"), paths)
            elif op == "pick":
                path = self.pick()
                if path:
                    lib.start(path)
            else:
                raise ValueError("未知的图库操作")
            if previous != lib.counter:
                self.clean.before_switch()
            return get_state()

        @app.get(scope + "/detail/<key>")
        def detail(key):
            item = lib.viewable(key)
            try:
                return jsonify(details(item))
            except OriginalUnavailable:
                if request.args.get("preview") == "1":
                    timing = lib.cache.cached_timing(item)
                    if timing is not None:
                        return jsonify(timing)
                raise

        @app.post(scope + "/edit/<key>")
        def edit(key):
            return jsonify(lib.change(key, request.get_json()))

        @app.get(scope + "/media/<kind>/<key>")
        def media(kind, key):
            frame = request.args.get("f", type=int)
            output = lib.cache.get(lib.viewable(key), kind, frame)
            return send_file(output, conditional=True)

        @app.post(scope + "/export/<key>")
        def output(key):
            if not self.job_lock.acquire(blocking=False):
                raise ValueError("已有导出任务")
            try:
                data = request.get_json()
                a = lib.fetch(key)
                dest = self.pick(True)
                if not dest:
                    self.job_lock.release()
                    return jsonify(cancelled=True)
                jid = secrets.token_hex(8)

                def progress(label):
                    self.job = {"active": True, "label": label, "id": jid, "name": a["name"]}

                def process():
                    try:
                        result = export(
                            a,
                            data.get("edit") or a.get("edit") or DEFAULT,
                            data.get("format"),
                            dest,
                            location=bool(data.get("location", True)),
                            accept=bool(a.get("accepted")),
                            progress=progress,
                        )
                        self.last_export = Path(result["folder"])
                        self.job = {"active": False, "id": jid, **result}
                    except Exception as ex:
                        LOG.exception("Export failed")
                        self.job = {
                            "active": False,
                            "id": jid,
                            "error": str(ex)
                            if isinstance(ex, ValueError)
                            else "导出失败，请检查文件、可用空间和写入权限",
                        }
                    finally:
                        self.job_lock.release()

                progress("准备导出")
                threading.Thread(target=process, daemon=False, name="Export").start()
                return jsonify(self.job)
            except Exception:
                self.job_lock.release()
                raise

        @app.post(scope + "/reveal")
        def reveal():
            data = request.get_json()
            if data.get("export"):
                p = self.last_export
                if p and p.is_dir():
                    os.startfile(str(p))
            elif data.get("help"):
                doc = "功能地图.html" if data.get("help") == "roadmap" else "使用说明.html"
                os.startfile(str(self.document / doc))
            else:
                a = lib.fetch(data.get("id"))
                f = a["_file"]["path"]
                if not f.is_file():
                    raise ValueError("未找到原片")
                subprocess.Popen(
                    ["explorer.exe", "/select,", str(f)], creationflags=subprocess.CREATE_NO_WINDOW
                )
            return jsonify(ok=True)

        @app.post(scope + "/cache")
        def cache():
            size = lib.cache.trim(0 if request.get_json().get("clear") else 2**31)
            return jsonify(mb=round(size / 1048576, 1))

        @app.post(scope + "/fullscreen")
        def fullscreen():
            self.window.toggle_fullscreen()
            return jsonify(ok=True)

        self.clean.routes(app, scope)
        return app
