import datetime as dt
import hashlib
import logging
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

import piexif
from PIL import Image

from . import livp
from .edits import adjust, check_recipe, video_filters
from .media import (
    _SRGB_BYTES,
    frame_image,
    hdr_filters,
    long_exposure,
    require_files,
    run,
    still_image,
    video_in,
)
from .metadata import apple_id, apple_note, originals
from .quicktime import add_still_time, read_movie

LOG = logging.getLogger("luma")


def original_meta(a, identifier, im, location):
    """Make fresh, orientation-normalized EXIF. Do not copy stale depth/thumbnail offsets."""
    exif = {"0th": {274: 1, 305: b"Luma Photos"}, "Exif": {40962: im.width, 40963: im.height}, "GPS": {}}
    if identifier:
        exif["Exif"][37500] = apple_note(identifier)
    if a.get("dated"):
        taken = dt.datetime.fromisoformat(a["date"]).strftime("%Y:%m:%d %H:%M:%S").encode()
        exif["0th"][306] = taken
        exif["Exif"][36867] = taken
        exif["Exif"][36868] = taken
    if a["_file"]["still"]:
        try:
            with Image.open(a["_file"]["path"]) as src:
                e = piexif.load(src.info.get("exif", b""))
                for key in (271, 272):
                    if key in e["0th"]:
                        exif["0th"][key] = e["0th"][key]
                for key in (33434, 33437, 34855, 37386, 41989, 42036, 36881):
                    if key in e["Exif"]:
                        exif["Exif"][key] = e["Exif"][key]
                if location:
                    exif["GPS"] = e["GPS"]
        except Exception:
            LOG.debug("No additional EXIF", exc_info=True)
    if location and not exif.get("GPS") and a.get("_clip"):
        # Some previously edited images only carry the coordinates in their paired movie.
        match = re.match(r"([+-]\d+\.\d+)([+-]\d+\.\d+)", read_movie(a["_clip"]["path"]).get("gps", ""))
        if match:
            lat, lon = map(float, match.groups())

            def dms(n):
                total = round(abs(n) * 3600 * 100000)
                degrees, total = divmod(total, 360000000)
                minutes, total = divmod(total, 6000000)
                return ((degrees, 1), (minutes, 1), (total, 100000))

            if abs(lat) <= 90 and abs(lon) <= 180:
                exif["GPS"] = {
                    1: b"N" if lat >= 0 else b"S",
                    2: dms(lat),
                    3: b"E" if lon >= 0 else b"W",
                    4: dms(lon),
                }
    try:
        return piexif.dump(exif)
    except Exception:
        LOG.debug("Fallback to minimal EXIF", exc_info=True)
        return piexif.dump({"Exif": {37500: apple_note(identifier)}} if identifier else {"0th": {274: 1}})


def save_photo(im, path, a, identifier=None, location=True):
    exif = original_meta(a, identifier, im, location)
    im.info.clear()
    if path.suffix.lower() == ".heic":
        im.save(path, format="HEIF", quality=95, chroma="444", exif=exif, icc_profile=_SRGB_BYTES)
    else:
        im.save(path, "JPEG", quality=97, subsampling=0, exif=exif, icc_profile=_SRGB_BYTES)
    with Image.open(path) as result:
        if result.size != im.size:
            raise ValueError("静态画面校验失败")
        if identifier and apple_id(result.info.get("exif", b"")) != identifier:
            raise ValueError("未写入照片配对标识")


def render_movie(a, r, src, folder, out, identifier, location):
    movie = a["_clip"]
    p = movie["path"]
    frames = src["frames"]
    start = r["start"]
    end = r["end"] if r["end"] is not None else len(frames) - 1
    begin = frames[start]
    stop = frames[end + 1] if end + 1 < len(frames) else src["duration"]
    filters = [f"trim=start_frame={start}:end_frame={end + 1}", "setpts=PTS-STARTPTS"]
    filters += hdr_filters(p, movie["stamp"]) + video_filters(r, folder)
    args = video_in(p) + [
        "-map",
        "0:v:0",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-dn",
        "-sn",
        "-vf",
        ",".join(filters),
        "-fps_mode",
        "passthrough",
        "-c:v",
        "libx264",
        "-crf",
        "15",
        "-preset",
        "fast",
        "-threads",
        "6",
        "-pix_fmt",
        "yuv420p",
        "-bf",
        "0",
        "-video_track_timescale",
        "60000",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_primaries",
        "bt709",
    ]
    if not r["muted"] and src["sound"]:
        args += [
            "-map",
            "0:a:0?",
            "-af",
            f"atrim=start={begin}:end={stop},asetpts=PTS-STARTPTS",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
        ]
    else:
        args += ["-an"]
    if identifier:
        args += [
            "-movflags",
            "use_metadata_tags",
            "-movie_timescale",
            "60000",
            "-metadata",
            "com.apple.quicktime.content.identifier=" + identifier,
        ]
        if src.get("date"):
            args += ["-metadata", "com.apple.quicktime.creationdate=" + src["date"]]
        if location and src.get("gps"):
            args += ["-metadata", "com.apple.quicktime.location.ISO6709=" + src["gps"]]
    else:
        args += ["-movflags", "+faststart"]
    run(args + [out], cwd=folder, timeout=300)
    m = read_movie(out)
    if len(m.get("frames", [])) != end - start + 1:
        raise ValueError("输出的帧数和选择不同，已停止写入，请检查原片")
    if identifier:
        k = r["key"]
        keytime = (
            (src["cover"] if src["cover"] is not None else src["duration"] / 2) if k is None else frames[k]
        )
        new_time = min(m["frames"][-1], max(0, keytime - begin))
        add_still_time(out, new_time)
        final = read_movie(out)
        if (
            final.get("cid") != identifier
            or final.get("cover") is None
            or abs(final["cover"] - new_time) > 0.002
        ):
            raise ValueError("视频封面标记校验失败")
        if final["sound"] != (src["sound"] and not r["muted"]):
            raise ValueError("输出的音轨状态异常")


def destination(parent, name):
    for i in range(10000):
        d = parent / (name + (" (" + str(i + 1) + ")" if i else ""))
        if not d.exists():
            return d
    raise ValueError("同名文件夹太多，请更换目录")


def export(a, recipe, fmt, dest, *, location=True, accept=False, progress=lambda p: None):
    """Write into our own staging directory, publish a new folder in a single rename."""
    require_files(a)
    root = Path(dest).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("请先选定导出文件夹")
    if fmt not in ("original", "live", "live-jpg", "photo", "video", "long"):
        raise ValueError("不支持此导出方式")
    if a["status"] == "name" and fmt != "original" and not accept:
        raise ValueError("这组文件只有同名线索。请先确认动态画面属于同一张照片")
    file = a["_file"]
    p = file["path"]
    if fmt in ("live", "live-jpg", "video", "long") and a["kind"] != "live":
        raise ValueError("请选择实况照片")
    if fmt == "photo" and not file["still"]:
        raise ValueError("请选择照片")
    name = re.sub(r"[^\w.() -]+", "_", p.stem).strip(" .")[:94] or "照片"
    suffix = {
        "original": "原片",
        "live": "实况",
        "live-jpg": "实况",
        "photo": "静态",
        "video": "视频",
        "long": "长曝光",
    }[fmt]
    temp = Path(tempfile.mkdtemp(prefix=".luma-", dir=root))
    published = False
    try:
        progress("检查原片")
        if fmt == "original":
            paths = [r["path"] for r in originals(a)]
            if not a.get("livp"):
                for f in paths[:]:
                    aae = f.with_suffix(".AAE")
                    if aae.is_file() and aae not in paths:
                        paths.append(aae)
            for f in paths:
                if (temp / f.name).exists():
                    raise ValueError("文件名冲突，请分别导出")
                progress("核对原件与副本的 SHA-256")
                source_hash = hashlib.sha256()
                with open(f, "rb") as src, open(temp / f.name, "xb") as dst:
                    while part := src.read(4 * 1024 * 1024):
                        dst.write(part)
                        source_hash.update(part)
                    dst.flush()
                    os.fsync(dst.fileno())
                with open(temp / f.name, "rb") as copied:
                    if hashlib.file_digest(copied, "sha256").digest() != source_hash.digest():
                        raise ValueError("副本校验失败，未保留不完整的文件")
                source_stat = f.stat()
                os.utime(temp / f.name, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
        else:
            with livp.resources(a, still=fmt != "video") as media:
                _render(media, recipe, fmt, name, temp, location, progress)
        progress("核对导出结果")
        require_files(a)
        if any(f.stat().st_size == 0 for f in temp.iterdir()):
            raise ValueError("输出不完整")
        target = destination(root, name + " · " + suffix)
        temp.rename(target)
        published = True
        return {"folder": str(target), "files": sorted(f.name for f in target.iterdir())}
    finally:
        if not published and temp.parent == root and temp.name.startswith(".luma-"):
            shutil.rmtree(temp, ignore_errors=True)


def _render(a, recipe, fmt, name, temp, location, progress):
    clip = a["_clip"]
    src = read_movie(clip["path"]) if clip else {}
    frames = src.get("frames", [])
    if clip and not frames:
        raise ValueError("无法解析此实况照片的时间轴")
    r = check_recipe(recipe, len(frames))
    key = r["key"]
    cid = str(uuid.uuid4()).upper() if fmt.startswith("live") else None
    if fmt not in ("photo", "long"):
        progress("渲染动态画面与声音")
        movie = temp / (name + (".MOV" if cid else ".mp4"))
        render_movie(a, r, src, temp, movie, cid, location)
        (temp / "grade.cube").unlink(missing_ok=True)
    if fmt != "video":
        progress("生成静态封面")
        # Preserve full sensor resolution when the user chooses Original.
        im = (
            long_exposure(a, r)
            if fmt == "long"
            else frame_image(clip["path"], key, hdr=True)
            if key is not None
            else still_image(a["_file"]["path"])
        )
        im = adjust(im, r)
        save_photo(im, temp / (name + (".HEIC" if fmt == "live" else ".JPG")), a, cid, location)
