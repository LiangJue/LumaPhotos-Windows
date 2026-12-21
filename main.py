import ctypes
import logging
import os
import sys
import uuid
from pathlib import Path

from app.diagnostics import LOG_NAME, event_log
from app.startup import check_bundle, show_problem, startup_problem

LOG = logging.getLogger("luma")


def run_desktop(home, *, source=None, qa=None):
    home.mkdir(exist_ok=True, parents=True)
    logging.basicConfig(handlers=[event_log(home)], level=logging.WARNING)
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Luma.Photos.Local.1")
        if getattr(sys, "frozen", False):
            check_bundle(Path(sys._MEIPASS))
    import webview

    from app.server import BASE, Desktop

    webview.settings["ALLOW_FILE_URLS"] = False
    desktop = Desktop(home)
    url = desktop.bind()
    if source:
        if source == "--demo":
            desktop.catalog.start(BASE / "demo", True, showcase=True)
        else:
            inputs = source if isinstance(source, (tuple, list)) else [source]
            try:
                desktop.catalog.open_selection(inputs)
            except (ValueError, OSError) as e:
                desktop.catalog.state["notice"] = str(e)
    win = webview.create_window(
        "流光相册  0.5.7 · 实况快看",
        url,
        width=1280,
        height=848,
        min_size=(870, 640),
        background_color="#111113",
        hidden=qa is not None,
        focus=qa is None,
        text_select=False,
        zoomable=False,
    )
    desktop.window = win

    def closing():
        if desktop.job.get("active") or desktop.clean.busy:
            ctypes.windll.user32.MessageBoxW(0, "正在处理文件，请等待完成后再关闭。", "流光相册", 64)
            return False
        return True

    win.events.closing += closing

    def ready():
        win.events.loaded.wait(25)
        try:
            from System import Action
            from System.Drawing import Icon

            def polish():
                form = win.native
                core = form.webview.CoreWebView2
                core.WebMessageReceived += desktop.receive_drop
                ico = BASE / "app.ico"
                if ico.exists():
                    form.Icon = Icon(str(ico))
                handle = form.Handle.ToInt64()
                for a, value in ((20, 1), (35, 0x131311)):
                    flag = ctypes.c_int(value)
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        ctypes.c_void_p(handle), a, ctypes.byref(flag), 4
                    )

            win.native.Invoke(Action(polish))
        except Exception:
            LOG.exception("Window theme")
        if qa is not None:
            qa(win, desktop)

    try:
        webview.start(ready, gui="edgechromium", private_mode=True)
    finally:
        desktop.stop()


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    home = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LumaPhotos"
    verify_run = sys.argv[1:] == ["--self-test"]
    try:
        if verify_run:
            from app.check import verify

            home = home / "diagnostics" / (str(os.getpid()) + "-" + uuid.uuid4().hex[:8])
            run_desktop(home, qa=verify)
        else:
            run_desktop(
                home, source=sys.argv[1:] if len(sys.argv) > 2 else sys.argv[1] if len(sys.argv) > 1 else None
            )
    except Exception as exc:
        problem = startup_problem(exc)
        LOG.exception("Startup failed", extra={"startup_code": problem.name})
        if verify_run:
            sys.exit(1)
        if not getattr(sys, "frozen", False):
            raise
        show_problem(problem, home / LOG_NAME)
