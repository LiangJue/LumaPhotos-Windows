"""Regression coverage for setup media. These tests do not install or uninstall products."""

import os
import zipfile
from pathlib import PurePosixPath

import pytest

from scripts import installer, release


def sample_zip(tmp_path):
    src = tmp_path / "windows.zip"
    with zipfile.ZipFile(src, "w") as z:
        for member in (
            "流光相册.exe",
            "LICENSE",
            "THIRD_PARTY.md",
            "PRIVACY.md",
            "_internal/pythonnet/runtime/Python.Runtime.dll",
            "_internal/webview/lib/Microsoft.Web.WebView2.Core.dll",
            "_internal/webview/lib/Microsoft.Web.WebView2.WinForms.dll",
            "_internal/webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
            "_internal/demo/花开.HEIC",
        ):
            z.writestr(f"{release.label}/{member}", b"fixture")
        z.write(release.base / "app.ico", f"{release.label}/_internal/app.ico")
    return src


def test_check_archive_before_packaging(tmp_path):
    archive = sample_zip(tmp_path)
    out = tmp_path / "work"
    out.mkdir()
    with pytest.raises(ValueError, match="SHA-256"):
        installer.unpack(archive, "0" * 64, out)
    assert not list(out.iterdir())
    files = installer.unpack(archive, release.digest(archive), out)
    assert len(files) == 10
    assert all(p.parent == out and p.name.isascii() for p in files.values())
    assert files[PurePosixPath("_internal/demo/花开.HEIC")].read_bytes() == b"fixture"


@pytest.mark.parametrize("member", ["../private", "x/../file", "notes.txt:stream", "NUL.txt",
                                    "license", "trial\\test", "Trick.", "folder//filename"])
def test_reject_ambiguous_windows_names(tmp_path, member):
    archive = sample_zip(tmp_path)
    with zipfile.ZipFile(archive, "a") as z:
        # Windows ZipFile normalizes backslashes on write. Model a foreign
        # archive by restoring the literal separator in both ZIP headers.
        z.writestr(f"{release.label}/{member.replace(chr(92), '@')}", b"rejected")
    if "\\" in member:
        archive.write_bytes(archive.read_bytes().replace(b"trial@test", b"trial\\test"))
    with pytest.raises(ValueError):
        installer.unpack(archive, release.digest(archive), tmp_path)
    assert not (tmp_path / "private").exists()


def test_incomplete_runtime_rejected(tmp_path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(f"{release.label}/流光相册.exe", b"fixture")
    with pytest.raises(ValueError, match="Python.Runtime.dll"):
        installer.unpack(archive, release.digest(archive), tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="requires Windows Installer")
def test_native_setup_contract(tmp_path):
    import msilib as m

    archive = sample_zip(tmp_path)
    directory = tmp_path / "测试 安装包"
    output = installer.build(archive, release.digest(archive), directory)
    with pytest.raises(FileExistsError):
        installer.build(archive, release.digest(archive), directory)
    assert list(directory.iterdir()) == [output]
    db = m.OpenDatabase(str(output), m.MSIDBOPEN_READONLY)

    def rows(table, *fields):
        columns = ", ".join(f"`{f}`" for f in fields)
        view = db.OpenView(f"SELECT {columns} FROM `{table}`")
        view.Execute(None)
        try:
            result = []
            while rec := view.Fetch():
                result.append(tuple(rec.GetString(i + 1) for i in range(len(fields))))
            return result
        finally:
            view.Close()

    try:
        info = db.GetSummaryInformation(0)
        assert info.GetProperty(m.PID_CODEPAGE) == 936
        assert info.GetProperty(m.PID_WORDCOUNT) == 10
        assert info.GetProperty(m.PID_TEMPLATE) == b"x64;2052"
        del info
        props = dict(rows("Property", "Property", "Value"))
        assert props["ProductName"] == "流光相册" and props["ProductVersion"] == release.version
        assert "ALLUSERS" not in props and "MSIINSTALLPERUSER" not in props
        assert not rows("CustomAction", "Action")
        assert rows("Media", "Cabinet") == [("#payload.cab",)]
        assert set(rows("AppSearch", "Property")) == {("WEBUSER",), ("WEBMACHINE",)}
        assert any("WEBUSER" in c and "WEBMACHINE" in c for (c,) in rows("LaunchCondition", "Condition"))
        assert all(root == "1" for (root,) in rows("Registry", "Root"))
        assert all(not name for (name,) in rows("RemoveFile", "FileName"))
        dirs = dict(rows("Directory", "Directory", "Directory_Parent"))
        assert dirs["INSTALLDIR"] == "UserPrograms" and dirs["UserPrograms"] == "LocalAppDataFolder"
        keys = {long.split("|")[-1]: key for key, long in rows("File", "File", "FileName")}
        assert len(keys) == 10 and "花开.HEIC" in keys
        shortcuts = dict(rows("Shortcut", "Directory_", "Target"))
        assert set(shortcuts) == {"DesktopFolder", "ProgramMenuFolder"}
        assert set(shortcuts.values()) == {"[#" + keys["流光相册.exe"] + "]"}
    finally:
        db.Close()
