# Luma Photos for Windows

**Windows x64 · 0.5.6 · Free and open source** · [中文说明](README.md) · [Privacy](PRIVACY.md) · [Security](SECURITY.md)

Browse iPhone originals from a Windows folder or external drive. Open either part of a Live Photo, play it, change the key frame, trim the clip, or adjust color and composition. Luma also supports multiple folders, albums, side-by-side comparison, a recovery area and offline trip maps. The interface is in Simplified Chinese.

**[Download for Windows x64 · 115 MB](https://github.com/LiangJue/LumaPhotos-Windows/releases/download/v0.5.6/LumaPhotos-0.5.6-Windows-x64.zip)** · [Release notes](https://github.com/LiangJue/LumaPhotos-Windows/releases/tag/v0.5.6) · [SHA-256](https://github.com/LiangJue/LumaPhotos-Windows/releases/download/v0.5.6/LumaPhotos-0.5.6-SHA256.txt)

## Run the portable app

1. Extract the entire Windows x64 ZIP to a new folder. Keep `_internal` beside `流光相册.exe` and double-click the executable. This build is unsigned.
2. Select **体验实况照片** to try a sample. Use **打开文件** to open a file or **打开文件夹** for a library. Ctrl-select multiple independent folders. Keep the photo and the matching MOV together.
3. **完成** saves adjustments on this PC. **导出副本** writes an independent copy to a new folder. **最近删除** moves confirmed originals into a recovery directory on the source drive. Keep a separate backup.

The package includes the codecs, maps, practice library and documentation. No Python, Node.js, account or photo upload is required for normal use. The [Microsoft Edge WebView2 Runtime](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution) must be present. Windows 11 normally includes it.

Luma uses existing files on disk. Copy phone originals first. Edited Live Photos are rendered in SDR. Native iPhone round-trip editing, HDR, depth and Apple's editing history are not guaranteed. Preserve both the original files and the local library before moving to a new PC.

## Develop

Use 64-bit CPython 3.12 and Node.js 24 on Windows. Start in a clean checkout. The Python lock files select the Windows x64 wheels used for this release. The source-only proxy-tools dependency builds with the pinned tools.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-deps -r requirements-build.txt
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-deps --no-build-isolation -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
npm.cmd ci --ignore-scripts
npm.cmd run build
.\.venv\Scripts\python.exe -m scripts.make_docs
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --demo
```

The [Chinese guide](README.md) lists the desktop tests and optional external fixtures. [Contributions](CONTRIBUTING.md) should include a focused regression test and use only synthetic or cleared sample media.

Original code and documentation are licensed under the [GNU GPL version 2 or later](LICENSE), SPDX `GPL-2.0-or-later`. Separate notices apply to [third-party code, maps and samples](THIRD_PARTY.md). No endorsement by Apple, Microsoft or any material provider is implied.
