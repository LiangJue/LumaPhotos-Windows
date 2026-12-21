"""Mouse events sent to our own offscreen desktop renderer, no system pointer changes."""

import hashlib
import json
import logging
import os
import shutil
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

from app.metadata import ALL, entry, extract, join_files
from app.quicktime import read_movie
from main import run_desktop

workspace = Path("work").resolve()
workspace.mkdir(exist_ok=True)
temporary = tempfile.TemporaryDirectory(dir=workspace, prefix="interaction-")
ROOT = Path(temporary.name)
assert ROOT.parent == workspace and ROOT.name.startswith("interaction-")
picked = ROOT / "原片 测试"
picked.mkdir()
apple = Path("work/samples")
livp = os.environ.get("QA_LIVP") == "1"
primary = "IMG_0527.LiVp" if livp else "IMG_0527.HEIC"
if livp:
    with zipfile.ZipFile(picked / primary, "x", zipfile.ZIP_DEFLATED) as package:
        package.write(apple / "IMG_0527.HEIC", "photo/IMG_0527.HEIC")
        package.write(apple / "IMG_0527.MOV", "video/motion.MOV")
for f in apple.glob("IMG*"):
    if livp and f.stem == "IMG_0527":
        continue
    shutil.copy2(f, picked / f.name)
shutil.copy2(Path("demo") / "切尔西.JPG", picked / "321.jpg")
shutil.copy2(Path("demo") / "入夜.MOV", picked / "321.mov")
results = ROOT / "out"
results.mkdir()


def hashes():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in picked.iterdir()}


def scan(folder):
    return join_files(
        [entry(f, f.stat(), extract(f, f.stat())) for f in folder.rglob("*") if f.suffix.lower() in ALL],
        folder,
    )


def interact(win, desktop):
    from System import Action

    ev = win.evaluate_js
    choices = iter((picked, results))

    def fake_picker(*args, **kwargs):
        assert not win.native.InvokeRequired
        return (str(next(choices)),)

    win.create_file_dialog = fake_picker

    def show():
        f = win.native
        f.ShowInTaskbar = False
        f.Opacity = 0
        f.Left = -8000
        f.Show()
        f.Left = -8000

    win.native.Invoke(Action(show))

    def wait(test, t=12):
        end = time.monotonic() + t
        while time.monotonic() < end:
            if ev(test):
                return
            time.sleep(0.075)
        print("UI state", ev("document.body.innerText.slice(0,420)"))
        raise RuntimeError(test)

    def element(css):
        return "document.querySelector(" + json.dumps(css) + ")"

    def box(css):
        p = element(css)
        wait("!!" + p)
        return ev(
            "(()=>{let r="
            + p
            + ".getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2,r.width,r.height]})()"
        )

    def mouse(kind, x, y):
        args = {
            "type": kind,
            "x": float(x),
            "y": float(y),
            "button": "left",
            "buttons": 0 if kind == "mouseReleased" else 1,
            "clickCount": 0 if kind == "mouseMoved" else 1,
            "pointerType": "mouse",
        }
        calls = []

        def dispatch():
            calls.append(
                win.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                    "Input.dispatchMouseEvent", json.dumps(args)
                )
            )

        win.native.Invoke(Action(dispatch))
        calls[0].Wait(3500)
        time.sleep(0.047)

    def tap(css, dx=0, dy=0, hold=0):
        x, y, _w, _h = box(css)
        mouse("mousePressed", x, y)
        if hold:
            time.sleep(hold)
            print(
                "held",
                ev("[document.querySelector('video')?.currentTime,document.querySelector('video')?.paused]"),
            )
            assert ev(
                "document.querySelector('video').currentTime>.1 && !document.querySelector('video').paused"
            )
        if dx or dy:
            for k in range(1, 9):
                mouse("mouseMoved", x + dx * k / 8, y + dy * k / 8)
        mouse("mouseReleased", x + dx, y + dy)
        time.sleep(0.33)

    before = hashes()
    tap(".buttons .primary")
    wait('document.querySelectorAll(".tile").length===3')
    print("pairs", ev("Array.from(document.querySelectorAll('.tile')).map(a=>a.title)"), flush=True)
    pos = box('[aria-label*="IMG_0527"]')

    def hover():
        args = {"type": "mouseMoved", "x": pos[0], "y": pos[1], "buttons": 0, "pointerType": "mouse"}
        win.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
            "Input.dispatchMouseEvent", json.dumps(args)
        )

    win.native.Invoke(Action(hover))
    wait("document.querySelector('.tile video')?.currentTime>.05")
    print("hover preview OK")
    tap('[aria-label*="IMG_0527"]')
    wait("document.querySelector('.viewer video')?.readyState>=2")
    tap(".mat", hold=0.75)
    assert ev("document.querySelector('video').paused")
    tap(".effect-live .icon-btn")
    tap(".panel .pref-row:nth-child(4)")
    wait(
        "document.querySelector('.mat img:not(.soft)')?.src.includes('/long/')&&document.querySelector('.mat img:not(.soft)').naturalWidth>0"
    )
    print("long exposure OK")
    tap(".edit-btn")
    wait('!!document.querySelector(".cells")')
    tap(".handle.left", 121)
    tap(".handle.right", -142)
    tap(".rail", 20)
    print("selected", ev("document.querySelector('.trim-meta').innerText"))
    tap(".set-key")
    tap(".live-rail-line .icon-btn:last-child")
    tap(".tool:nth-child(2)")
    tap("input[type=range]", 62)
    tap(".tool:nth-child(4)")
    tap(".crop-grip.nw", 35, 30)
    tap(".done")
    wait('!!document.querySelector(".edit-btn")')
    time.sleep(0.25)
    a = next(a for a in desktop.catalog.items.values() if a["name"] == primary)
    assert bool(a.get("livp")) == livp
    r = a["edit"]
    print("recipe", r, flush=True)
    assert (
        r["exposure"] > 1
        and r["muted"]
        and r["key"] > 0
        and r["start"] > 0
        and r["end"] < 87
        and r["crop"][0] > 0.01
    )
    tap(".export")
    tap(".export-panel button.primary")
    wait('!!document.querySelector(".job-done")', 30)
    b = scan(results)[0]
    stream = read_movie(b["_clip"]["path"])
    assert b["status"] == "id" and not b["sound"] and len(stream["frames"]) == r["end"] - r["start"] + 1
    print("export", len(stream["frames"]), "frames, new cover at", b["originalKey"], flush=True)
    tap(".job-done .secondary")
    tap(".viewer-top .red")
    tap(".panel button.red")
    wait('!!document.querySelector(".viewer-top") && !document.querySelector(".viewer-top .red")')
    assert not desktop.catalog.fetch(a["id"])["edit"]
    tap(".viewer-top .icon-btn")
    tap('[aria-label*="321.jpg"]')
    wait('!!document.querySelector(".pair-warning")')
    tap(".pair-warning")
    tap(".facts .text-button")
    assert next(x for x in desktop.catalog.items.values() if x["name"] == "321.jpg")["accepted"]
    assert hashes() == before
    print("OK: hold, trim, cover, mute, color, crop, export, revert, confirm, hashes unchanged")


status = []


def run(win, d):
    try:
        interact(win, d)
        status.append(True)
    finally:
        if not status:
            traceback.print_exc()
        win.destroy()


try:
    run_desktop(ROOT / "db", qa=run)
finally:
    logging.shutdown()
    temporary.cleanup()
if not status:
    sys.exit(1)
