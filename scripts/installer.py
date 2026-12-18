"""Package the verified Windows release into a per-user MSI, using CPython 3.12 on Windows."""

import argparse
import ctypes
import hashlib
import os
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath

from scripts import release

# Stable only for the x64 per-user product family.
FAMILY = uuid.UUID("76fb308b-9f5b-4dec-8df5-c2944c04e656")
PRODUCT = "流光相册"
WEBVIEW = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
HAS_BROWSER = '(WEBUSER AND WEBUSER <> "0.0.0.0") OR (WEBMACHINE AND WEBMACHINE <> "0.0.0.0")'
HOME = "https://github.com/LiangJue/LumaPhotos-Windows"
SETUP = release.label + "-Setup-x64.msi"


def guid(name):
    return "{" + str(uuid.uuid5(FAMILY, name)).upper() + "}"


def unpack(archive, expected, tmp):
    """Use ASCII cabinet keys. Never interpret archive member names as filesystem paths."""
    files, seen = {}, set()
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected.lower():
            raise ValueError("Windows ZIP does not match the reviewed SHA-256")
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            for info in sorted(z.infolist(), key=lambda entry: entry.filename):
                full = PurePosixPath(info.filename)
                if (info.orig_filename != info.filename or full.as_posix() != info.filename or len(full.parts) < 2 or
                        full.parts[0] != release.label or info.is_dir() or
                        (info.external_attr >> 28) == 10):
                    raise ValueError("Unexpected ZIP entry")
                name = full.relative_to(release.label)
                for part in name.parts:
                    if (not part.strip(" .") or part.endswith((" ", ".")) or
                            any(ch in part for ch in '\\:*?"<>|[]') or
                            not part.isprintable() or PureWindowsPath(part).is_reserved()):
                        raise ValueError("Invalid Windows file name")
                    part.encode("gbk")
                if name.as_posix().casefold() in seen:
                    raise ValueError("Duplicate Windows file name")
                seen.add(name.as_posix().casefold())
                target = tmp / f"F{len(files)+1:05d}"
                with z.open(info) as source, target.open("xb") as dest:
                    while block := source.read(1024 * 1024):
                        dest.write(block)
                files[name] = target
    for required in ("流光相册.exe", "_internal/pythonnet/runtime/Python.Runtime.dll",
                     "_internal/webview/lib/Microsoft.Web.WebView2.Core.dll",
                     "_internal/webview/lib/Microsoft.Web.WebView2.WinForms.dll",
                     "_internal/webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
                     "_internal/app.ico", "LICENSE", "THIRD_PARTY.md", "PRIVACY.md"):
        if PurePosixPath(required) not in files:
            raise ValueError(f"Missing {required}")
    return files


def cabinet(tmp, files):
    # MakeCab only sees generated ASCII keys, never user filenames or paths.
    directives = [
        ".OPTION EXPLICIT", ".Set Cabinet=on", ".Set Compress=on",
        ".Set CompressionType=LZX", ".Set CompressionMemory=21",
        ".Set MaxDiskSize=0", ".Set MaxCabinetSize=0", ".Set MaxDiskFileCount=0",
        ".Set CabinetNameTemplate=payload.cab", ".Set DiskDirectoryTemplate=.",
    ]
    ddf = tmp / "payload.ddf"
    ddf.write_text("\n".join(directives + [p.name for p in files.values()]) + "\n", "ascii")
    tool = Path(os.environ["SystemRoot"]) / "System32" / "makecab.exe"
    subprocess.run([str(tool), "/F", ddf.name], cwd=tmp, stdout=subprocess.DEVNULL, check=True)
    return tmp / "payload.cab"


def new_database(path):
    import msilib as m
    from msilib import schema

    # The default neutral MSI code page can corrupt the Chinese executable and sample names.
    page = path.with_suffix(".idt")
    page.write_bytes(b"\r\n\r\n936\t_ForceCodepage\r\n")
    api = ctypes.WinDLL("msi.dll")
    handle = ctypes.c_uint()

    def check(status):
        if status:
            raise ctypes.WinError(status)

    check(api.MsiOpenDatabaseW(str(path), ctypes.c_void_p(m.MSIDBOPEN_CREATE), ctypes.byref(handle)))
    try:
        check(api.MsiDatabaseImportW(handle, str(page.parent), page.name))
        check(api.MsiDatabaseCommit(handle))
    finally:
        api.MsiCloseHandle(handle)
    db = m.OpenDatabase(str(path), m.MSIDBOPEN_TRANSACT)
    for table in schema.tables:
        table.create(db)
    m.add_data(db, "_Validation", schema._Validation_records)
    summary = db.GetSummaryInformation(20)
    for key, value in [
        (m.PID_CODEPAGE, 936), (m.PID_TITLE, "Installation Database"), (m.PID_SUBJECT, "Luma Photos"),
        (m.PID_AUTHOR, "LiangJue"), (m.PID_TEMPLATE, "x64;2052"),
        (m.PID_REVNUMBER, m.gen_uuid()), (m.PID_PAGECOUNT, 500),
        (m.PID_WORDCOUNT, 2 | 8),  # Embedded cabinet, no elevation.
        (m.PID_APPNAME, "Luma Photos Installer"),
    ]:
        summary.SetProperty(key, value)
    summary.Persist()
    return db


def identity(add):
    version = release.version
    family = "{" + str(FAMILY).upper() + "}"
    add("Property", [
        ("ProductName", PRODUCT), ("ProductCode", guid("product/" + version)),
        ("ProductVersion", version), ("Manufacturer", "LiangJue"), ("ProductLanguage", "2052"),
        ("UpgradeCode", family), ("ARPPRODUCTICON", "Album.ico"), ("ARPURLINFOABOUT", HOME),
        ("ARPNOMODIFY", "1"), ("DefaultUIFont", "Body"),
        ("SecureCustomProperties", "OLDERLUMA;NEWERLUMA;WEBUSER;WEBMACHINE"),
    ])
    add("Upgrade", [(family, None, version, None, 0, None, "OLDERLUMA"),
                    (family, version, None, None, 2, None, "NEWERLUMA")])
    # Search both official WebView2 locations, using the 32-bit view of HKLM.
    add("RegLocator", [("WebUser", 1, WEBVIEW, "pv", 2), ("WebMachine", 2, WEBVIEW, "pv", 2)])
    add("AppSearch", [("WEBUSER", "WebUser"), ("WEBMACHINE", "WebMachine")])
    add("LaunchCondition", [
        ("Installed OR (VersionNT64 AND NOT ALLUSERS)", "请在 64 位 Windows 中为当前用户安装。"),
        ("Installed OR NOT NEWERLUMA", "已安装更新版本的流光相册。"),
        ("Installed OR " + HAS_BROWSER, "请先安装 Microsoft Edge WebView2 运行时，然后重新打开安装包。"),
    ])


def payload(add, files):
    from msilib import Binary

    api = ctypes.WinDLL("msi.dll")
    icon = Binary(str(files[PurePosixPath("_internal/app.ico")]))
    add("Icon", [("Album.ico", icon)])
    add("Binary", [("Mark", icon)])
    add("Feature", [("Photos", None, PRODUCT, None, 1, 1, "INSTALLDIR", 0)])
    add("Directory", [
        ("TARGETDIR", None, "SourceDir"), ("ProgramMenuFolder", "TARGETDIR", "."),
        ("DesktopFolder", "TARGETDIR", "."), ("LocalAppDataFolder", "TARGETDIR", "."),
        ("UserPrograms", "LocalAppDataFolder", "Programs"),
        ("INSTALLDIR", "UserPrograms", "LUMAPHOT|LumaPhotos"),
    ])
    root = PurePosixPath(".")
    directories = {root: "INSTALLDIR"}
    components = {}
    folders = {parent for name in files for parent in name.parents}
    for i, folder in enumerate(sorted(folders, key=lambda f: (len(f.parts), f.as_posix()))):
        if folder != root:
            directories[folder] = f"D{i}"
            add("Directory", [(f"D{i}", directories[folder.parent], f"LD{i:06d}|{folder.name}")])
        component, key = f"C{i}", f"K{i}"
        components[folder] = component
        cid = guid("folder/" + folder.as_posix())
        # Each component has its own per-user registry key path (ICE38).
        add("Component", [(component, cid, directories[folder], 256 | 4, None, key)])
        add("Registry", [(key, 1, r"Software\LiangJue\LumaPhotos\Installer", cid, "[ProductVersion]", component)])
        add("FeatureComponents", [("Photos", component)])
        # A null filename removes the folder only if empty. Never delete unknown files.
        add("RemoveFile", [(f"R{i}", component, None, directories[folder], 2)])
    rows, hashes = [], []
    for seq, (name, source) in enumerate(files.items(), 1):
        version = ctypes.create_unicode_buffer(128)
        size = ctypes.c_uint(len(version))
        rc = api.MsiGetFileVersionW(str(source), version, ctypes.byref(size), None, None)
        if rc:
            values = (ctypes.c_int32 * 5)(20)
            rc = api.MsiGetFileHashW(str(source), 0, ctypes.byref(values))
            if rc:
                raise ctypes.WinError(rc)
            hashes.append((source.name, 0, *values[1:]))
        ext = name.suffix[1:4]
        suffix = "." + ext.upper() if ext.isascii() and ext.isalnum() else ""
        rows.append((source.name, components[name.parent], f"{source.name}{suffix}|{name.name}",
                     source.stat().st_size, version.value or None, None, 512, seq))
    add("File", rows)
    add("MsiFileHash", hashes)
    exe = files[PurePosixPath("流光相册.exe")].name
    add("Shortcut", [
        (key, folder, "LUMAPHOT|流光相册", components[root], f"[#{exe}]", None, "打开流光相册",
         None, "Album.ico", 0, 1, "INSTALLDIR")
        for key, folder in (("Menu", "ProgramMenuFolder"), ("Desktop", "DesktopFolder"))
    ])
    add("Media", [(1, len(files), None, "#payload.cab", None, None)])


def interface(add):
    # Windows Installer handles all actions. The MSI contains no scripts, services
    # or custom actions and never needs to start an elevated helper.
    add("TextStyle", [("Body", "Microsoft YaHei UI", 9, None, 0),
                      ("Title", "Microsoft YaHei UI", 14, None, 1)])
    click_exit = [("EndDialog", "Exit")]
    ok = [("EndDialog", "Return")]

    def page(key, title, message, buttons, flags=7):
        first, last = buttons[0][0], buttons[-1][0]
        add("Dialog", [(key, 50, 50, 348, 172, flags, "[ProductName]", first, first, last)])
        controls = [
            ("Logo", "Icon", 14, 13, 36, 36, 0x700003, None, "Mark", None, None),
            ("Title", "Text", 58, 18, 280, 25, 3, None, r"{\Title}" + title, None, None),
            ("Info", "Text", 20, 58, 311, 44, 3, None, message, None, None),
            ("Rule", "Line", 0, 130, 348, 1, 1, None, None, None, None),
        ]
        for i, (button, caption, events) in enumerate(buttons):
            x = 335 - 76 * (len(buttons) - i)
            nxt = buttons[(i + 1) % len(buttons)][0]
            controls.append((button, "PushButton", x, 140, 69, 21, 3, None, caption, nxt, None))
            add("ControlEvent", [(key, button, event, arg, "1", n)
                                 for n, (event, arg) in enumerate(events, 1)])
        add("Control", [(key, *c) for c in controls])

    cancel = ("Cancel", "取消", click_exit)
    page("Ready", "安装流光相册  [ProductVersion]",
         "只为当前用户安装。安装完成后，可从桌面或开始菜单打开。"
         "\r\n\r\n照片和相簿保留在本机。", [("Install", "安装", ok), cancel])
    page("NeedWeb", "需要 Microsoft Edge WebView2",
         "流光相册需要微软的显示组件。请先安装 WebView2 运行时，"
         "然后重新打开流光相册安装包。", [("Close", "关闭", click_exit)])
    add("Control", [("NeedWeb", "Link", "Hyperlink", 20, 101, 310, 21, 3, None,
                     ('<a href="https://developer.microsoft.com/zh-cn/microsoft-edge/webview2/#download-section">'
                      '从微软官网下载 WebView2 运行时</a>'), None, None)])
    page("Manage", "管理流光相册",
         "修复可补齐缺失的程序文件。卸载只移除本程序及快捷方式，不会删除照片、相簿或编辑记录。",
         [("Repair", "修复", [("ReinstallMode", "omus"), ("Reinstall", "ALL"), *ok]),
          ("Remove", "卸载", [("Remove", "ALL"), *ok]), cancel])
    page("Working", "流光相册  [ProductVersion]", "正在处理程序文件，请稍候。", [cancel], 5)
    add("Control", [("Working", "Progress", "ProgressBar", 20, 96, 308, 11, 1, None, None, None, None)])
    add("EventMapping", [("Working", "Progress", "SetProgress", "Progress")])
    page("Complete", "流光相册已就绪",
         "双击桌面上的「流光相册」即可打开。\r\n\r\n第一次使用，可以先点「体验实况照片」。",
         [("Done", "完成", ok)])
    page("Failed", "安装未完成",
         "请关闭正在运行的流光相册，确认磁盘空间充足，再重新打开安装包。",
         [("Close", "关闭", ok)])
    # Success on removal must not show the "open app" instructions.
    add("InstallUISequence", [
        ("FindRelatedProducts", None, 100), ("AppSearch", None, 200),
        ("NeedWeb", "NOT Installed AND NOT (" + HAS_BROWSER + ")", 300),
        ("LaunchConditions", None, 400),
        ("CostInitialize", None, 800), ("FileCost", None, 900), ("CostFinalize", None, 1000),
        ("Ready", "NOT Installed", 1100), ("Manage", "Installed AND NOT REMOVE AND NOT REINSTALL", 1110),
        ("Working", None, 1200), ("ExecuteAction", None, 1300),
        ("Complete", 'NOT (REMOVE = "ALL") AND NOT (&Photos = 2)', -1),
        ("Failed", None, -3),
    ])


def sequences(add):
    # Standard actions only. Upgrades remove the prior MSI in the same transaction.
    execute = [
        ("FindRelatedProducts", None, 100), ("AppSearch", None, 200),
        ("LaunchConditions", None, 400),
        ("CostInitialize", None, 800), ("FileCost", None, 900), ("CostFinalize", None, 1000),
        ("InstallValidate", None, 1400), ("InstallInitialize", None, 1500),
        ("RemoveExistingProducts", "OLDERLUMA", 1501), ("ProcessComponents", None, 1600),
        ("UnpublishFeatures", None, 1800), ("RemoveRegistryValues", None, 2600),
        ("RemoveShortcuts", None, 3200), ("RemoveFiles", None, 3500),
        ("InstallFiles", None, 4000), ("CreateShortcuts", None, 4500),
        ("WriteRegistryValues", None, 5000), ("RegisterUser", None, 6000),
        ("RegisterProduct", None, 6100), ("PublishFeatures", None, 6300),
        ("PublishProduct", None, 6400), ("InstallFinalize", None, 6600),
    ]
    add("InstallExecuteSequence", execute)
    add("AdminExecuteSequence", [r for r in execute if r[0] in {
        "CostInitialize", "FileCost", "CostFinalize", "InstallValidate", "InstallInitialize",
        "InstallFiles", "InstallFinalize"
    }] + [("InstallAdminPackage", None, 3900)])


def write_msi(target, files, cab):
    import msilib as m

    db = new_database(target)
    try:
        def add(table, rows):
            m.add_data(db, table, rows)

        identity(add)
        payload(add, files)
        interface(add)
        sequences(add)
        m.add_stream(db, "payload.cab", str(cab))
        db.Commit()
    finally:
        db.Close()


def build(archive, expected, output):
    if os.name != "nt":
        raise OSError("The installer requires a Windows x64 build machine")
    output.mkdir(parents=True, exist_ok=True)
    dest = output / SETUP
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(prefix="setup-", dir=output) as work:
        tmp = Path(work).resolve()
        files = unpack(archive, expected, tmp)
        target = tmp / SETUP
        write_msi(target, files, cabinet(tmp, files))
        # On Windows rename fails if another build already produced this release.
        target.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Reviewed Windows x64 ZIP")
    parser.add_argument("--sha256", required=True, help="Previously verified digest of that ZIP")
    parser.add_argument("--out", type=Path, default=release.release)
    args = parser.parse_args()
    result = build(args.archive, args.sha256, args.out)
    print(release.digest(result), result.name)


if __name__ == "__main__":
    main()
