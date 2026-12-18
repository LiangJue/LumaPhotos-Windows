"""Classify desktop startup failures without persisting exceptions or personal paths."""

import ctypes
import errno
import os
from enum import Enum

WEBVIEW_DOWNLOAD = "https://developer.microsoft.com/zh-cn/microsoft-edge/webview2/#download-section"
LOADER = "webview/lib/runtimes/win-x64/native/WebView2Loader.dll"
REQUIRED = (
    LOADER,
    "pythonnet/runtime/Python.Runtime.dll",
    "webview/lib/Microsoft.Web.WebView2.Core.dll",
    "webview/lib/Microsoft.Web.WebView2.WinForms.dll",
    "web/index.html",
)


class Problem(Enum):
    RUNTIME = "未检测到 Microsoft Edge WebView2 运行时。请安装微软的常青版运行时后重试。"
    INCOMPLETE = "程序组件不完整。请重新下载单文件免安装版，或用安装包修复流光相册。"
    BLOCKED = "Windows 阻止了程序组件加载。如果使用旧版 ZIP，请改用单文件免安装版或安装版。"
    BRIDGE = "无法加载程序的 .NET 组件。如果使用旧版 ZIP，请改用单文件免安装版或安装版。"
    ACCESS = "无法访问程序或本机资料目录。请检查当前账户是否有读写权限。"
    DISK = "磁盘剩余空间不足。请腾出空间后重试。"
    OTHER = "流光相册未能启动。请重试，若仍然失败，请反馈此窗口的错误代码。"


class StartupError(RuntimeError):
    def __init__(self, problem):
        super().__init__(problem.name)
        self.problem = problem


def runtime_status(loader):
    """Use the bundled Microsoft loader. Only ERROR_FILE_NOT_FOUND confirms absence."""
    query = ctypes.WinDLL(str(loader)).GetAvailableCoreWebView2BrowserVersionString
    query.argtypes = (ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p))
    query.restype = ctypes.c_uint32
    version = ctypes.c_void_p()
    try:
        return query(None, ctypes.byref(version))
    finally:
        if version.value:
            ctypes.windll.ole32.CoTaskMemFree(version)


def check_bundle(root):
    if not all((root / name).is_file() for name in REQUIRED):
        raise StartupError(Problem.INCOMPLETE)
    try:
        status = runtime_status(root / LOADER)
    except (OSError, AttributeError):
        # An inconclusive probe must not block a working WebView2 installation.
        return
    if status == 0x80070002:
        raise StartupError(Problem.RUNTIME)


def startup_problem(exc):
    if isinstance(exc, StartupError):
        return exc.problem
    if isinstance(exc, PermissionError):
        return Problem.ACCESS
    if isinstance(exc, OSError) and (exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in (39, 112)):
        return Problem.DISK
    # Match the CLR code or the specific Python.NET bootstrap operation.
    # Never copy arbitrary exception messages to either the dialog or the log.
    for _ in range(6):
        if exc is None:
            break
        code = getattr(exc, "HResult", None)
        if isinstance(code, int) and code & 0xFFFFFFFF == 0x80131515:
            return Problem.BLOCKED
        if isinstance(exc, RuntimeError) and str(exc).startswith(
            ("Failed to resolve Python.Runtime.Loader.Initialize", "Failed to initialize Python.Runtime.dll")
        ):
            return Problem.BRIDGE
        exc = exc.__cause__ or exc.__context__
    return Problem.OTHER


def show_problem(problem, log):
    message = problem.value + "\n\n错误代码：" + problem.name
    try:
        if log.is_file():
            message += "\n本机诊断记录：" + str(log)
    except OSError:
        pass
    box = ctypes.windll.user32.MessageBoxW
    if problem is Problem.RUNTIME:
        if box(0, message + "\n\n要打开微软官方下载页吗？", "流光相册", 0x124) == 6:
            try:
                os.startfile(WEBVIEW_DOWNLOAD)
            except OSError:
                box(0, "请在浏览器中打开\n" + WEBVIEW_DOWNLOAD, "流光相册", 0x40)
    else:
        box(0, message, "流光相册", 0x10)
