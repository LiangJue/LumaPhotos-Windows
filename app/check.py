"""Opt-in self test of the packaged desktop app, scoped to built-in demonstration media."""

import datetime
import hashlib
import io
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

from .diagnostics import failure_kind


def verify(win, desktop):
    from PIL import Image

    from .metadata import ALL, entry, extract, join_files
    from .quicktime import read_movie
    from .server import BASE

    base = desktop.catalog.home
    report = {"ok": False}
    try:
        from System import Action

        def show():
            w = win.native
            w.Opacity = 0
            w.ShowInTaskbar = False
            w.Left = -8000
            w.Show()
            w.Left = -8000

        win.native.Invoke(Action(show))

        def expect(expr, seconds=20):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                if win.evaluate_js(expr):
                    return
                time.sleep(0.12)
            raise RuntimeError(expr + " | " + str(win.evaluate_js("document.body.innerText.slice(0,180)")))

        def tap(sel):
            element = "document.querySelector(" + json.dumps(sel) + ")"
            expect(element + " && !" + element + ".disabled")
            win.evaluate_js(element + ".click()")
            time.sleep(0.18)

        single_dir = base / "单件样张"
        single_dir.mkdir()
        for part in ("花开.HEIC", "花开.MOV"):
            shutil.copy2(BASE / "demo" / part, single_dir / part)
        native_pick = desktop.pick
        desktop.pick = lambda *, single: str(single_dir / "花开.MOV") if single else None
        tap(".open-single")
        expect('document.querySelector(".viewer video")?.readyState>=2')
        expect("!!document.querySelector('.gallery[data-phase=ready]')")
        if not desktop.catalog.state.get("shallow") or len(desktop.catalog.items) != 1:
            raise RuntimeError("Single-file launch did not isolate its parent directory")
        report["singleFile"] = desktop.catalog.fetch(desktop.catalog.state["focusId"])["status"]
        if report["singleFile"] != "id":
            raise RuntimeError("Single-file launch did not match the still and motion")
        tap(".viewer-top .round")
        tap(".source")
        tap(".source-options [data-action=home]")

        # Generate, open and round-trip a single package in this test profile.
        # The frozen EXE must include all ZIP, image and movie decoders.
        folder = base / "封装测试"
        folder.mkdir()
        packed = folder / "花开 01.LiVp"
        with zipfile.ZipFile(packed, "x", zipfile.ZIP_DEFLATED) as archive:
            archive.write(BASE / "demo" / "花开.HEIC", "still/IMG_01.heic")
            archive.write(BASE / "demo" / "花开.MOV", "motion/clip.mov")
        digest = hashlib.sha256(packed.read_bytes()).digest()
        copies = base / "封装导出"
        copies.mkdir()
        # Keep Desktop.pick in the loop and replace only the blocking OS dialog.
        # This checks the actual filter that reaches the Windows file picker.
        desktop.pick = native_pick
        native_dialog = win.create_file_dialog

        def fixture_dialog(_dialog_type, **opts):
            if "file_types" in opts:
                report["livpPicker"] = "*.livp" in opts["file_types"][0] and not opts["allow_multiple"]
                return (str(packed),)
            return (str(copies),)

        win.create_file_dialog = fixture_dialog
        tap(".open-single")
        expect('document.querySelector(".viewer video")?.readyState>=2')
        expect("!!document.querySelector('.gallery[data-phase=ready]')")
        expect("document.querySelector('.mat img:not(.soft)')?.naturalWidth>0")
        item = desktop.catalog.fetch(desktop.catalog.state["focusId"])
        if (
            not report.get("livpPicker")
            or len(desktop.catalog.items) != 1
            or not item.get("livp")
            or item["kind"] != "live"
            or item["status"] != "id"
            or not item["sound"]
            or item["size"] != packed.stat().st_size
        ):
            raise RuntimeError("Incorrect LIVP identification")
        if win.evaluate_js("matchMedia('(prefers-reduced-motion: reduce)').matches"):
            tap(".effect-live button")
        expect('document.querySelector(".viewer video")?.currentTime>0.1')
        tap(".export")
        tap(".export-panel .primary")
        expect("!!document.querySelector('.job-done')")
        copied = Path(desktop.job["folder"]) / packed.name
        if (
            desktop.job["files"] != [packed.name]
            or list(folder.iterdir()) != [packed]
            or any(hashlib.sha256(p.read_bytes()).digest() != digest for p in (packed, copied))
        ):
            raise RuntimeError("LIVP original copy did not match")
        report.update(livpPlayback=True, livpOriginal=True)
        win.create_file_dialog = native_dialog
        tap(".job-done .secondary")
        tap(".viewer-top .round")
        # Only rename the sample directory we just created. Test the media
        # routes separately so a warm WebView HTTP cache cannot mask a miss.
        expect("document.querySelectorAll('.tile').length===1")
        for kind in ("thumb", "photo", "movie"):
            desktop.catalog.cache.get(item, kind)
        detached = base / "封装测试已断开"
        if folder.resolve().parent != base.resolve() or detached.exists():
            raise RuntimeError("Unexpected test source")
        folder.rename(detached)
        try:
            with desktop.app.test_client() as client:
                for kind in ("thumb", "photo", "movie"):
                    url = desktop.scope + "/media/" + kind + "/" + item["id"]
                    with client.get(url, headers={"Host": desktop.host, "Range": "bytes=0-63"}) as response:
                        if response.status_code != 206 or len(response.get_data()) != 64:
                            raise RuntimeError("Cached LIVP media unavailable")
            tap(".tile")
            expect("!!document.querySelector('.viewer .cached-preview')")
            expect("document.querySelector('.viewer video')?.readyState>=2")
            expect("document.querySelector('.mat img:not(.soft)')?.naturalWidth>0")
            if win.evaluate_js("document.querySelector('.viewer video').paused"):
                tap(".effect-live button")
            expect("document.querySelector('.viewer video')?.currentTime>0.1")
            expect("document.querySelector('.edit-btn').disabled && document.querySelector('.export').disabled")
            tap(".viewer-top .round")
        finally:
            detached.rename(folder)
        tap(".tile")
        expect("document.querySelector('.edit-btn')?.disabled===false && !document.querySelector('.cached-preview')")
        if hashlib.sha256(packed.read_bytes()).digest() != digest:
            raise RuntimeError("Offline test changed the original")
        report.update(livpOfflineCache=True, livpOfflinePlayback=True, livpReconnected=True)
        tap(".viewer-top .round")
        tap(".source")
        tap(".source-options [data-action=home]")
        desktop.pick = lambda output=False: str(base / "export") if output else str(BASE / "demo")
        (base / "export").mkdir(exist_ok=True)
        tap(".buttons .secondary")
        expect('!!document.querySelector(".demo-return")')
        report["items"] = len(desktop.catalog.items)
        expect('document.querySelector(".viewer video")?.readyState>=2')
        if win.evaluate_js("matchMedia('(prefers-reduced-motion: reduce)').matches"):
            tap(".effect-live button")
        expect('document.querySelector(".viewer video")?.currentTime>0.1')
        if not win.evaluate_js('document.querySelector(".viewer video").muted'):
            raise RuntimeError("Automatic demonstration was not muted")
        report["demoMuted"] = True
        report["video"] = True
        tap(".edit-btn")
        expect('!!document.querySelector(".cells")')
        tap(".key-actions button:last-child")
        tap(".set-key")
        tap(".tool:nth-child(3)")
        tap(".styles button:nth-child(2)")
        tap(".done")
        tap(".export")
        tap(".export-panel .primary")
        expect("!!document.querySelector('.job-done')", 45)
        path = Path(desktop.job["folder"])
        samples = join_files(
            [entry(p, p.stat(), extract(p, p.stat())) for p in path.iterdir() if p.suffix.lower() in ALL],
            path,
        )
        if len(samples) != 1 or samples[0]["status"] != "id":
            raise RuntimeError("Pair did not survive re-import")
        clip = read_movie(samples[0]["_clip"]["path"])
        report.update(
            frames=len(clip["frames"]), cover=clip["cover"], audio=clip["sound"], pair=samples[0]["status"]
        )
        if not clip["sound"] or len(clip["frames"]) != 96 or abs(clip["cover"] - 57 / 30) > 0.002:
            raise RuntimeError("Wrong edit")
        # Exercise recovery exclusively in the throwaway, app-controlled practice folder.
        tap(".job-done .secondary")
        tap(".viewer-top .round")
        tap(".nav-group button:nth-child(2)")
        tap(".place-entry-map")
        expect(
            "document.querySelectorAll('.atlas-pin').length===2 && !!document.querySelector('.leaflet-tile-loaded')"
        )
        expect("!!document.querySelector('.geo-demo') && !!document.querySelector('.atlas-label')")
        tap('.atlas-pin[title*="济南"]')
        expect("document.querySelectorAll('.geo-grid button').length===3")
        expect("document.querySelector('.atlas-overlay').innerText.includes('街道')")
        if win.evaluate_js("!!document.querySelector('.atlas-error')"):
            raise RuntimeError("Regional atlas missing")
        tap(".geo-bar .segdark button:last-child")
        expect("document.querySelectorAll('.journey-card').length===1")
        tap(".journey-card .trip-cover")
        expect("document.querySelectorAll('.tile').length===5")
        tap(".trip-album-bar .mini")
        expect("document.querySelectorAll('.geo-stop').length>=2")
        tap(".route-mode button:last-child")
        expect("document.querySelectorAll('.geo-stop').length===2")
        tap(".route-mode button:first-child")
        tap(".trip-organize")
        tap(".trip-album")
        tap(".trip-save")
        expect("!document.querySelector('.trip-editor')")
        saved = desktop.catalog.albums.snapshot(desktop.catalog.counter)["albums"]
        if not saved or len(saved[0]["ids"]) != 5:
            raise RuntimeError("Trip membership was not saved")
        report.update(offlineAtlas=True, journeyAlbum=5)
        tap(".source")
        tap(".source-options [data-action=home]")
        tap(".practice-link")
        expect("document.querySelectorAll('.nav-group button').length===2")
        expect("!!document.querySelector('.part-media [data-collection=screens]')")
        practice = Path(desktop.catalog.state["path"])
        if practice.parent != base or not desktop.catalog.state.get("practice"):
            raise RuntimeError("Self-test must never edit user photos")
        if desktop.clean.matcher.state:
            raise RuntimeError("Opening collections triggered analysis")

        def hashes():
            return {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in practice.iterdir() if p.is_file()
            }

        before = hashes()
        tap(".pin-deck [data-collection=screens]")
        expect("document.querySelectorAll('.tile').length===8 && !document.querySelector('.tick')")
        tap(".tile")
        expect("!!document.querySelector('.viewer .frame')")
        tap(".viewer-top .round")
        tap(".back-page")
        tap(".part-media [data-collection=screens]")
        expect("document.querySelectorAll('.tile').length===8 && !document.querySelector('.tick')")
        report["collections"] = True
        tap(".select-mode")
        tap(".tile")
        tap(".selection-bar .danger-cta")
        tap(".confirm-footer .danger-cta")
        expect("!!document.querySelector('.undo-note')")
        if len(desktop.catalog.items) != 24:
            raise RuntimeError("Unexpected item count after moving to Recently Deleted")
        tap(".undo-note button")
        tap(".confirm-footer .primary")
        expect("document.querySelectorAll('.tile').length===8&&!document.querySelector('.working-modal')")
        report["recovery"] = (
            len(desktop.catalog.items) == 25
            and not (practice / ".luma-trash").exists()
            and before == hashes()
        )
        if not report["recovery"]:
            raise RuntimeError("Practice restore failed")
        tap(".back-page")
        tap(".part-more [data-collection=near]")
        tap(".clean-empty button")
        expect("document.querySelectorAll('.set-card').length===3")
        tap(".exact-link")
        tap(".match-run")
        expect("document.querySelector('.match-run')?.innerText.includes('重新查找')")
        expect("document.querySelectorAll('.set-card').length===2")
        report["duplicates"] = 2
        tap(".back-page")
        tap(".set-card .set-link")
        expect("document.querySelectorAll('.duo-photo').length===2")
        tap(".duo-header .round")
        tap(".nav-group button")
        tap(".select-mode")
        tap(".tile")
        tap(".wall-cell:nth-child(2) .tile")
        tap(".compare-selected")
        expect("document.querySelector('.duo-heading')?.innerText.includes('手动比较')")
        report["compare"] = True
        tap(".duo-header .round")
        tap(".select-mode")
        # Native chooser substitution stays confined to copies in the self-test directory.
        root_a = base / "年度 A"
        root_b = base / "年度 B"
        root_a.mkdir()
        root_b.mkdir()
        for root, name in ((root_a, "花开.HEIC"), (root_a, "花开.MOV"), (root_b, "发射.JPG")):
            shutil.copy2(BASE / "demo" / name, root / name)
        desktop.pick = lambda output=False: [str(root_a), str(root_b)]
        tap(".choose-source")
        expect(
            "document.querySelectorAll('.root-chips button').length===3 && document.querySelectorAll('.tile').length===2"
        )
        if {Path(s["path"]) for s in desktop.catalog.state["sources"]} != {root_a, root_b}:
            raise RuntimeError("Incorrect multi-source scope")
        tap(".select-mode")
        tap(".select-all")
        tap(".add-album")
        tap(".new-from-selection")
        win.evaluate_js("""(()=>{const field=document.querySelector('.album-input');
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,'跨目录相簿');
          field.dispatchEvent(new Event('input',{bubbles:true}))})()""")
        tap(".album-submit")
        tap(".nav-group button:nth-child(2)")
        tap(".album-link")
        expect("document.querySelectorAll('.tile').length===2 && !!document.querySelector('.album-bar')")
        tap(".select-mode")
        tap(".tile")
        tap(".remove-member")
        tap(".album-confirm")
        expect("document.querySelectorAll('.tile').length===1")
        if (
            len(desktop.catalog.items) != 2
            or len(list(root_a.iterdir())) != 2
            or len(list(root_b.iterdir())) != 1
        ):
            raise RuntimeError("Album removal must preserve the original files")
        report.update(sources=2, album=True)
        # Many implicit grid rows previously grew shorter than their cover cards.
        data = io.BytesIO()
        Image.new("RGB", (96, 64), "#2d73bb").save(data, format="JPEG")
        periods = base / "月份测试"
        periods.mkdir()
        for month in range(36):
            for n in range(7):
                pic = periods / f"样张_{month}_{n}.jpg"
                pic.write_bytes(data.getvalue())
                stamp = datetime.datetime(2023 + month // 12, 1 + month % 12, 15, 10, 0, n).timestamp()
                os.utime(pic, (stamp, stamp))
        desktop.pick = lambda output=False: str(periods)
        tap(".choose-source")
        expect("!!document.querySelector('.segments button')")
        tap(".segments button:nth-child(2)")
        expect("""(()=>{const cells=[...document.querySelectorAll('.period-grid .group-card')].map(x=>x.getBoundingClientRect());
          if(cells.length!==36)return false;
          const columns=cells.filter(cell=>Math.abs(cell.top-cells[0].top)<1).length;
          return cells.every((cell,i)=>i<columns||cell.top>cells[i-columns].bottom)})()""")
        report["months"] = 36
        tap(".nav-group button:nth-child(2)")
        tap(".part-more [data-collection=near]")
        expect("document.querySelector('.match-run')?.textContent.includes('120')")
        tap(".match-run")
        expect("document.querySelector('.clean-note')?.textContent.includes('仅覆盖')")
        trial = desktop.clean.matcher.results["near"]
        if not trial["limited"] or trial["checked"] != 120:
            raise RuntimeError("Initial search must be limited to 120 candidates")
        report["trial"] = trial["checked"]
        # Check real EXIF parsing with made-up coordinates, even in a frozen build.
        import piexif

        fixture = base / "位置索引自测"
        fixture.mkdir()
        # Public town centres, followed by a brief, fast-moving return shot.
        locations = [((36, 6, 54), (120, 32, 13)), ((36, 4, 12), (120, 22, 48)), ((36, 49, 0), (117, 49, 0))]
        for i, stamp in enumerate(
            (b"2024:12:31 22:59:59", b"2025:01:01 09:00:00", b"2025:01:01 10:00:00", b"2025:01:01 10:10:00")
        ):
            meta = {"Exif": {36867: stamp}}
            if i < len(locations):
                lat, lon = locations[i]
                meta["GPS"] = {
                    1: b"N",
                    2: tuple((part, 1) for part in lat),
                    3: b"E",
                    4: tuple((part, 1) for part in lon),
                }
            Image.new("RGB", (128, 80), "#405272").save(fixture / f"自测{i}.jpg", exif=piexif.dump(meta))
        desktop.pick = lambda output=False: str(fixture)
        tap(".choose-source")
        expect("document.querySelectorAll('.tile').length===4")
        tap(".nav-group button:nth-child(2)")
        geo = desktop.catalog.places
        g = desktop.catalog.counter
        if geo.snapshot(g)["checked"]:
            raise RuntimeError("Unexpected automatic location indexing")
        tap(".place-entry-map")
        expect("!!document.querySelector('.atlas-pin')")
        actual = geo.snapshot(g)
        if len(actual["missing"]) != 1 or len(actual["points"]) != 3 or len(actual["trips"]) != 1:
            raise RuntimeError("Expected one cross-year trip")
        t = actual["trips"][0]
        if t["name"] != "青岛之旅" or len(t["stops"]) != 1 or len(t["passages"]) != 1:
            raise RuntimeError("Incorrect city consolidation or transit classification")
        if len(t["route"]) != 2 or not t["route"][1].get("nearby"):
            raise RuntimeError("Expected two detailed stops and an offline place reference")
        tap(".geo-bar .segdark button:last-child")
        tap(".journey-card .trip-cover")
        expect("document.querySelectorAll('.tile').length===2")
        tap('[data-part="transit"]')
        expect("document.querySelectorAll('.tile').length===1")
        tap(".trip-album-bar .mini")
        expect("document.querySelectorAll('.geo-stop').length===2")
        tap(".route-step button:last-child")
        tap(".route-step button:last-child")
        expect("!!document.querySelector('.geo-stop.active[data-stop=\"2\"]')")
        report["routeStops"] = len(t["route"])
        tap(".show-transit")
        expect("document.querySelector('.transit-row')?.innerText.includes('周村区')")
        tap(".geo-manage")
        tap(".geo-clear")
        tap(".geo-clear-confirm")
        expect("!!document.querySelector('.geo-remaining')")
        if geo.snapshot(g)["checked"] or len(list(fixture.iterdir())) != 4:
            raise RuntimeError("Location clear failed")
        report.update(located=3, crossYear=True, cityGrouping=True, transit=1, locationsCleared=True)
        report["ok"] = True
    except BaseException as ex:  # noqa: BLE001 - always leave the isolated self-test a failure report.
        report["error"] = failure_kind(ex)
    finally:
        (base / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        win.destroy()
