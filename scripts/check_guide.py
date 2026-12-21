import sys
import time
import traceback
from pathlib import Path

import webview

guide = Path("guide").resolve()
out = Path("work/screens-057").resolve()
out.mkdir(exist_ok=True, parents=True)
win = webview.create_window(
    "guide", (guide / "功能地图.html").as_uri(), width=1255, height=870, hidden=True, focus=False
)
ok = []


def run():
    from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
    from System import Action
    from System.IO import FileAccess, FileMode, FileStream

    def show():
        f = win.native
        f.ShowInTaskbar = False
        f.Opacity = 0
        f.Left = -8000
        f.Show()
        f.Left = -8000

    def capture(filename):
        time.sleep(0.43)
        res = []

        def do():
            s = FileStream(str(out / filename), FileMode.Create, FileAccess.Write)
            t = win.native.webview.CoreWebView2.CapturePreviewAsync(
                CoreWebView2CapturePreviewImageFormat.Png, s
            )
            res.extend([s, t])

        win.native.Invoke(Action(do))
        res[1].Wait(6000)
        res[0].Dispose()

    try:
        win.events.loaded.wait(10)
        win.native.Invoke(Action(show))
        ev = win.evaluate_js
        print(ev("document.title"))
        assert ev("document.querySelectorAll('#list .tr').length===60")
        assert ev("document.querySelectorAll('#list a.how').length===28")
        assert ev(
            "document.querySelectorAll('#list .tr a[href^=\"https://support.apple.com/\"]').length===60"
        )
        capture("map.png")
        ev("document.querySelector('[data-go]').click()")
        assert ev('document.querySelectorAll("#list .tr").length>5')
        ev(
            "document.querySelector('.reset').click();const i=document.querySelector('input'); i.value='实况';i.dispatchEvent(new Event('input'));"
        )
        print(ev("document.querySelector('.summary').textContent"))
        assert ev(
            "document.querySelector('#list').textContent.includes('逐帧')||document.querySelector('#list').textContent.includes('选帧')"
        )
        ev("document.querySelector('nav a').click()")
        time.sleep(1)
        assert ev(
            "document.querySelectorAll('figure img').length>=18&&Array.from(document.images).every(x=>x.naturalWidth>40)"
        )
        assert ev(
            "['调整停留点','详细路线','上一站','整理旅程','0.5.7','打开文件','重试原范围','.livp'].every(t=>document.body.innerText.includes(t))"
        )
        assert ev(
            "['open','library','places','trips','albums','collections','compare','recovery','view','edit','export'].every(k=>document.getElementById(k))"
        )
        capture("guide.png")
        print(ev("document.title"))
        ok.append(True)
    finally:
        if not ok:
            traceback.print_exc()
        win.destroy()


webview.start(run, gui="edgechromium")
if not ok:
    sys.exit(1)
