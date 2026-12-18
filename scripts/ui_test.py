"""Internal desktop QA. Test only our own hidden WebView with a dedicated database."""

import json
import logging
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

from main import run_desktop

out = Path("work/screens-054-min" if os.environ.get("QA_NARROW") else "work/screens-054").resolve()
out.mkdir(exist_ok=True, parents=True)
status = []


def suite(win, desktop):
    try:
        from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
        from System import Action
        from System.IO import FileAccess, FileMode, FileStream

        def shot(name):
            time.sleep(0.44)
            win.evaluate_js(
                "document.getAnimations().filter(a=>a.effect.getTiming().iterations<10).forEach(a=>a.finish())"
            )
            time.sleep(0.12)
            results = []

            def do():
                s = FileStream(str(out / (name + ".png")), FileMode.Create, FileAccess.Write)
                task = win.native.webview.CoreWebView2.CapturePreviewAsync(
                    CoreWebView2CapturePreviewImageFormat.Png, s
                )
                results.extend([s, task])

            win.native.Invoke(Action(do))
            if results:
                s, t = results
                for i in range(220):
                    if t.IsCompleted:
                        break
                    time.sleep(0.05)
                s.Dispose()
                print(name, t.Status)

        ev = win.evaluate_js

        def until(expr, timeout=10):
            end = time.time() + timeout
            while time.time() < end:
                if ev(expr):
                    return
                time.sleep(0.12)
            print(ev("document.body.innerText.slice(0,250)"))
            raise RuntimeError(expr)

        def find(css):
            return "document.querySelector(" + json.dumps(css) + ")"

        def click(css):
            sel = find(css)
            until(sel + " && !" + sel + ".disabled")
            ev(sel + ".click()")
            time.sleep(0.23)

        def key(name, ctrl=False):
            ev(
                "window.dispatchEvent(new KeyboardEvent('keydown',{key:"
                + json.dumps(name)
                + ",ctrlKey:"
                + json.dumps(ctrl)
                + "}))"
            )
            time.sleep(0.21)

        def state():
            print(ev("[innerWidth,innerHeight,document.body.innerText.slice(0,220)]"), flush=True)

        def render_offscreen():
            f = win.native
            f.ShowInTaskbar = False
            f.Opacity = 0
            if os.environ.get("QA_NARROW"):
                f.Width = 888
                f.Height = 682
            f.Left = -8000
            f.Show()
            f.Left = -8000

        win.native.Invoke(Action(render_offscreen))
        print("ready", ev("document.visibilityState"), flush=True)
        state()
        until("document.querySelector('.welcome')!=null")
        time.sleep(1.3)
        shot("01-home")
        if any(
            os.environ.get(k)
            for k in (
                "QA_OPENING",
                "QA_SCROLL",
                "QA_ORGANIZE",
                "QA_SCOPES",
                "QA_LARGE",
                "QA_ALBUMS",
                "QA_DATES",
                "QA_INDEX",
                "QA_PLACES",
                "QA_PLACE_VOLUME",
                "QA_DESTINATIONS",
                "QA_ROUTES",
            )
        ):
            if os.environ.get("QA_OPENING"):
                from scripts.check_opening import exercise
            elif os.environ.get("QA_SCROLL"):
                from scripts.check_scroll import exercise
            elif os.environ.get("QA_ROUTES"):
                from scripts.check_routes import exercise
            elif os.environ.get("QA_DESTINATIONS"):
                from scripts.check_destinations import exercise
            elif os.environ.get("QA_PLACE_VOLUME"):
                from scripts.check_place_volume import exercise
            elif os.environ.get("QA_PLACES"):
                from scripts.check_places import exercise
            elif os.environ.get("QA_DATES"):
                from scripts.check_dates import exercise
            elif os.environ.get("QA_INDEX"):
                from scripts.check_index import exercise
            elif os.environ.get("QA_ALBUMS"):
                from scripts.check_albums import exercise
            elif os.environ.get("QA_LARGE"):
                from scripts.check_large import exercise
            elif os.environ.get("QA_SCOPES"):
                from scripts.check_scopes import exercise
            else:
                from scripts.check_collections import exercise

            exercise(win, desktop, ev, click, shot, key, until, state)
            status.append(True)
            return
        click(".buttons .secondary")
        until("document.querySelector('.viewer video')?.readyState>=2")
        if not ev("matchMedia('(prefers-reduced-motion: reduce)').matches"):
            until("document.querySelector('.viewer video')?.currentTime>0.05")
        assert ev("document.querySelector('.viewer video').muted")
        shot("02-first-live")
        click(".demo-return")
        until("document.querySelectorAll('.tile').length>=4")
        time.sleep(1)
        state()
        shot("02-gallery")
        if os.environ.get("QA_SHORT"):
            status.append(True)
            return
        click(".tile")
        time.sleep(1.45)
        print(
            ev(
                "(()=>{const v=document.querySelector('video');return [v?.readyState,v?.error?.message,v?.networkState,v?.videoWidth,document.visibilityState]})()"
            )
        )
        until("document.querySelector('video')?.readyState>=2")
        state()
        shot("03-view")
        key(" ")
        time.sleep(0.5)
        print(
            "playback",
            ev("[document.querySelector('video').currentTime, document.querySelector('video').paused]"),
        )
        shot("04-play")
        key("e")
        until("document.querySelector('.cells')!=null")
        shot("05-edit")
        key("ArrowRight")
        key("ArrowRight")
        key("k")
        shot("06-frame")
        click(".tool:nth-child(2)")
        shot("07-color")
        click(".tool:nth-child(3)")
        click(".styles button:nth-child(3)")
        shot("08-styles")
        click(".tool:nth-child(4)")
        click(".ratios button:nth-child(2)")
        shot("09-crop")
        click(".done")
        until("document.querySelector('.edit-btn')!=null")
        time.sleep(3)
        shot("10-rendered")
        click('.viewer-top [title^="信息"]')
        shot("11-info")
        click(".scrim .modal-title button")
        click(".export")
        shot("12-export")
        click(".scrim .modal-title button")
        key("Escape")
        click(".nav-group button:nth-child(2)")
        shot("13-collections")
        click(".nav-group button:nth-child(1)")
        click('.actions [title="排序和筛选"]')
        shot("14-filters")
        status.append(True)
    finally:
        if not status:
            traceback.print_exc()
        win.destroy()


if __name__ == "__main__":
    # Only screenshots are persistent. Never leave a test database and
    # hundreds of copies of the generated originals behind on success.
    with tempfile.TemporaryDirectory(prefix="qa-ui-", dir="work") as home:
        try:
            run_desktop(Path(home).resolve(), qa=suite)
        finally:
            logging.shutdown()
    if not status:
        sys.exit(1)
