"""Local codecs, on-demand proxies and sibling-safe export."""

import io
import logging
import math
import os
import struct
import subprocess
import threading
import uuid
from functools import lru_cache

import imageio_ffmpeg
import pillow_heif
from PIL import Image, ImageCms, ImageOps, ImageStat

from . import livp, localities
from .atlas import nearest
from .edits import DEFAULT, check_recipe
from .location import capture_location
from .metadata import originals, uid
from .quicktime import read_movie
from .workload import foreground_read

pillow_heif.register_heif_opener(thumbnails=True, depth_images=False, aux_images=False, decode_threads=2)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
LOG = logging.getLogger("luma")
WINDOW_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VIDEO_LOCK = threading.BoundedSemaphore(2)
IMAGE_LOCK = threading.BoundedSemaphore(2)
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
_SRGB_BYTES = SRGB.tobytes()


def run(args, cwd=None, timeout=95):
    result = subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-threads",
            "4",
            "-filter_threads",
            "4",
            *args,
        ],
        check=False,  # A nonzero status becomes a safe, localized error below.
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env=ffmpeg_env(),
        creationflags=WINDOW_FLAGS,
        cwd=cwd,
        timeout=timeout,
    )
    if result.returncode:
        LOG.warning("FFmpeg exited with code %d", result.returncode)
        raise ValueError("无法解码这段视频，文件可能不完整或编码不受支持")
    return result.stdout


def ffmpeg_env():
    # An inherited FFREPORT would write the full command and media paths to disk.
    env = os.environ.copy()
    env.pop("FFREPORT", None)
    return env


@lru_cache(maxsize=80)
def hdr_filters(path, stamp):
    # Camera clips flagged HLG/PQ require tone mapping for conventional SDR output.
    probe = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostdin", *video_in(path)],
        check=False,  # This metadata probe intentionally has no output file.
        capture_output=True,
        env=ffmpeg_env(),
        creationflags=WINDOW_FLAGS,
        timeout=15,
    )
    if b"arib-std-b67" in probe.stderr or b"smpte2084" in probe.stderr:
        return [
            "zscale=t=linear:npl=100",
            "format=gbrpf32le",
            "zscale=p=bt709",
            "tonemap=tonemap=mobius:desat=1.5",
            "zscale=t=bt709:m=bt709:r=tv",
            "format=yuv420p",
        ]
    return []


def video_in(f):
    return ["-protocol_whitelist", "file,pipe", "-i", str(f)]


class OriginalUnavailable(ValueError):
    """An absent source can still have a usable preview. A replaced source cannot."""


def require_files(a):
    for r in originals(a):
        try:
            stat = r["path"].stat()
        except PermissionError as exc:
            raise ValueError("无法访问原片，请检查读取权限") from exc
        except OSError as exc:
            raise OriginalUnavailable("未找到原片，请连接硬盘后刷新图库") from exc
        if (
            stat.st_mtime_ns != r["stamp"]
            or stat.st_size != r["size"]
            or stat.st_ino != r.get("inode", stat.st_ino)
            or stat.st_dev != r.get("device", stat.st_dev)
        ):
            raise ValueError("原片已发生变化，请先刷新图库")


def _trim_heif_padding(frame, size):
    """Reject arbitrary decoder/header disagreements. Only trailing, flat encoder padding is safe."""
    w, h = size
    extra_x, extra_y = frame.width - w, frame.height - h
    if (
        w < 1
        or h < 1
        or not (0 <= extra_x < 64 and 0 <= extra_y < 64)
        or not (extra_x or extra_y)
        or (extra_x and frame.width % 64)
        or (extra_y and frame.height % 64)
    ):
        raise ValueError("HEIF 图像的实际尺寸与标注不一致，无法安全确定有效画面")
    for band in ((w, 0, frame.width, h), (0, h, w, frame.height)):
        if band[0] == band[2] or band[1] == band[3]:
            continue
        if max(ImageStat.Stat(frame.crop(band)).stddev) > 4:
            raise ValueError("HEIF 边缘包含画面细节，已停止兼容解码")
    return frame.crop((0, 0, w, h))


def padded_heif(path, problem):
    """Bounded fallback for primary, unrotated SDR HEIF with a declared-size mismatch."""
    if path.suffix.lower() not in (".heic", ".heif") or "invalid image size" not in str(problem).lower():
        raise problem
    with Image.open(path) as source:
        w, h = size = source.size
        info = source.info
        profile = info.get("nclx_profile") or {}
        if (
            source.format != "HEIF"
            or not info.get("primary")
            or source.mode != "RGB"
            or info.get("original_orientation") not in (None, 1)
            or source.getexif().get(274, 1) != 1
            or info.get("icc_profile")
            or profile.get("transfer_characteristics") not in (1, 13)
            or profile.get("color_primaries") != 1
            or not 0 < w * h <= 25_000_000
        ):
            raise problem
    # Do not let the video reader choose an embedded preview, silently rotate
    # the frame, follow external URLs or allocate an unbounded output image.
    data = run(
        [
            "-xerror",
            "-noautorotate",
            "-max_pixels",
            str((w + 63) * (h + 63)),
            *video_in(path),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-an",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "pipe:1",
        ],
        timeout=25,
    )
    with Image.open(io.BytesIO(data)) as frame:
        return _trim_heif_padding(frame, size).convert("RGB")


def still_image(p, max_side=0):
    try:
        return _standard_still(p, max_side)
    except ValueError as problem:
        image = padded_heif(p, problem)
        if max_side:
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS, reducing_gap=2.0)
        image.info.clear()
        return image


def _standard_still(p, max_side):
    with Image.open(p) as source:
        if max_side:
            # Only the small grid may use an orientation/geometry-compatible HEIF thumbnail.
            # The full viewer and exported photo always read the primary resource.
            min_edge = 192 if source.format == "HEIF" and max_side == 480 else max_side
            source.draft("RGB", (min_edge, min_edge))
        if max_side:
            source.thumbnail((max_side, max_side), Image.Resampling.LANCZOS, reducing_gap=2.0)
        im = ImageOps.exif_transpose(source)
        im = im.convert("RGB")
        prof = source.info.get("icc_profile")
        if prof:
            try:
                im = ImageCms.profileToProfile(
                    im, ImageCms.ImageCmsProfile(io.BytesIO(prof)), SRGB, outputMode="RGB"
                )
            except (ImageCms.PyCMSError, ValueError, TypeError, OSError):
                pass
        im.info.clear()
        return im


def frame_image(p, index, max_side=0, hdr=False):
    filters = [f"select=eq(n\\,{int(index)})"]
    if hdr:
        filters += hdr_filters(p, p.stat().st_mtime_ns)
    if max_side:
        filters.append(
            f"scale=w='min({max_side},iw)':h='min({max_side},ih)':force_original_aspect_ratio=decrease"
        )
    out = run(
        video_in(p)
        + [
            "-map",
            "0:v:0",
            "-vf",
            ",".join(filters),
            "-frames:v",
            "1",
            "-an",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "pipe:1",
        ]
    )
    if not out:
        raise ValueError("无法提取指定帧，请重新载入")
    return Image.open(io.BytesIO(out)).convert("RGB")


def long_exposure(a, recipe):
    """Approximate a long exposure using uniformly sampled frames in the trimmed region."""
    clip = a["_clip"]
    p = clip["path"]
    times = read_movie(p).get("frames", [])
    if len(times) < 3 or len(times) > 1200:
        raise ValueError("此视频不适合合成长曝光")
    r = check_recipe(recipe, len(times))
    left = r["start"]
    right = r["end"] if r["end"] is not None else len(times) - 1
    indices = sorted({round(left + (right - left) * i / 19) for i in range(20)})
    n = len(indices)
    pick = "select=" + "+".join(f"eq(n\\,{i})" for i in indices)
    vf = (
        [pick]
        + hdr_filters(p, clip["stamp"])
        + [
            "scale=w='min(iw,1920)':h='min(ih,1920)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "format=yuv420p",
            f"tmix=frames={n}:weights='" + " ".join(["1"] * n) + "'",
            f"select=eq(n\\,{n - 1})",
        ]
    )
    data = run(
        video_in(p)
        + [
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            ",".join(vf),
            "-frames:v",
            "1",
            "-vcodec",
            "png",
            "-f",
            "image2pipe",
            "pipe:1",
        ]
    )
    if not data:
        raise ValueError("没有可合成的画面")
    return Image.open(io.BytesIO(data)).convert("RGB")


def details(a):
    foreground_read()
    require_files(a)
    gps = {}
    movie_gps = ""
    f, m = a["_file"], a["_clip"]
    p = f["path"]
    data = {
        "camera": "",
        "w": m.get("width", 0),
        "h": m.get("height", 0),
        "gps": "",
        "technical": "",
        "path": str(p),
        "movie": str(m["path"]) if m else None,
        "identifier": f["cid"],
        "issue": a.get("livpIssue", ""),
    }
    if f["still"] and not (a.get("livp") and a.get("status") == "error"):
        try:
            with livp.resources(a, motion=False) as media, Image.open(media["_file"]["path"]) as im:
                ex = im.getexif()
                e = ex.get_ifd(34665)
                data["w"], data["h"] = im.size[::-1] if ex.get(274) in (5, 6, 7, 8) else im.size
                data["camera"] = str(ex.get(272, "")).strip()
                txt = []
                if e.get(34855):
                    txt.append("ISO " + str(e[34855]))
                if e.get(41989):
                    txt.append(f"{e[41989]} mm")
                if e.get(33437):
                    txt.append(f"ƒ/{float(e[33437]):.1f}")
                if e.get(33434):
                    txt.append(
                        f"1/{round(1 / float(e[33434]))} s"
                        if float(e[33434]) < 1
                        else f"{float(e[33434]):.2f} s"
                    )
                data["technical"] = "  ·  ".join(txt)
                gps = ex.get_ifd(34853)

        except livp.PackageError:
            raise
        except Exception:
            LOG.info("Some EXIF fields could not be read", exc_info=True)
    if m:
        info = livp.movie_details(f) if a.get("livp") else read_movie(m["path"])
        if not info:
            raise ValueError("视频无法解析。请检查源文件是否完整")
        data.update(
            frames=info["frames"],
            duration=info["duration"],
            videoW=info["width"],
            videoH=info["height"],
            codec=info.get("codec", ""),
            videoId=info.get("cid", ""),
        )
        movie_gps = info.get("gps", "")
    else:
        data.update(frames=[], duration=0)
    location = capture_location(a, gps, movie_gps)
    data["location"] = location
    if location:
        lat, lon = location["latitude"], location["longitude"]
        city = nearest(lat, lon)
        row = localities.resolve(
            {
                "lat": lat,
                "lon": lon,
                "place": city[1] if city else "",
                "city": city[0] if city else None,
                "country": city[2] if city else "",
            }
        )
        location.update(
            place=row["place"], district=row.get("district", ""), city=row["city"], country=row["country"]
        )
        data["gps"] = f"{location['latitude']:.5f}, {location['longitude']:.5f}"
    return data


def proxy(a, target):
    m = a["_clip"]
    if not m:
        raise ValueError("这张照片没有视频部分")
    p = m["path"]
    if a["kind"] == "video" and m.get("duration", 0) > 600:
        raise ValueError("长视频请在系统播放器中打开，避免生成大型缓存")
    vf = hdr_filters(p, m["stamp"]) + [
        "scale=w='min(1440,iw)':h='min(1440,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2:out_range=tv",
        "setsar=1",
        "format=yuv420p",
    ]
    run(
        video_in(p)
        + [
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-vf",
            ",".join(vf),
            "-fps_mode",
            "passthrough",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "veryfast",
            "-crf",
            "17",
            "-g",
            "8" if a["kind"] == "live" else "48",
            "-bf",
            "0",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            "-f",
            "mp4",
            target,
        ],
        timeout=400,
    )


def contact_strip(a, target):
    m = a["_clip"]
    if not m:
        raise ValueError("没有实况片段")
    n = len(read_movie(m["path"])["frames"])
    if not 0 < n <= 1200:
        raise ValueError("片段过长，无法生成逐帧预览")
    vf = hdr_filters(m["path"], m["stamp"]) + [
        "scale=128:88:force_original_aspect_ratio=increase",
        "crop=128:88",
        "setsar=1",
        f"tile=10x{math.ceil(n / 10)}:nb_frames={n}",
    ]
    run(
        video_in(m["path"])
        + ["-map", "0:v:0", "-an", "-vf", ",".join(vf), "-frames:v", "1", "-q:v", "3", target]
    )
    if not target.exists():
        raise ValueError("未生成帧条")


class Cache:
    def __init__(self, folder):
        self.folder = folder
        self.folder.mkdir(exist_ok=True, parents=True)
        self.locks = [threading.Lock() for _ in range(129)]

    def _path(self, a, kind, key=None):
        if kind not in ("photo", "thumb", "movie", "strip", "frame", "long"):
            raise ValueError("资源类型未知")
        suffix = ".mp4" if kind == "movie" else ".jpg"
        h = uid("v4", a["id"], kind, key, str(a.get("edit")) if kind == "long" else "")
        return self.folder / h[:2] / (h + suffix)

    @staticmethod
    def _hit(a, path):
        if not path.is_file():
            return False
        if a.get("livp"):
            # Keep the existing replacement check when the package is online.
            # Only a cache hit may tolerate a missing original.
            try:
                require_files(a)
            except OriginalUnavailable:
                pass
        return True

    def cached_timing(self, a):
        """Read only the proxy timeline so offline playback respects saved trim points."""
        if a["kind"] != "live":
            return None
        movie = self._path(a, "movie")
        if not self._hit(a, movie):
            return None
        try:
            meta = read_movie(movie)
        except (OSError, ValueError, struct.error, ArithmeticError, IndexError):
            return None
        if not meta.get("width") or not meta.get("height") or not meta.get("duration"):
            return None
        frames = meta["frames"]
        edit = a.get("edit") or {}
        start, end = edit.get("start", 0), edit.get("end")
        if (start or end is not None) and (start >= len(frames) or (end is not None and end >= len(frames))):
            return None
        return {"cachedOnly": True, "frames": frames, "duration": meta["duration"]}

    def get(self, a, kind, key=None):
        path = self._path(a, kind, key)
        if self._hit(a, path):
            return path
        h, suffix = path.stem, path.suffix
        foreground_read()
        with self.locks[int(h[0:6], 16) % len(self.locks)]:
            if self._hit(a, path):
                return path
            require_files(a)
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.stem + "-" + uuid.uuid4().hex[:8] + suffix)
            try:
                video = (
                    kind in ("movie", "strip", "frame", "long") or key is not None or not a["_file"]["still"]
                )
                with (
                    VIDEO_LOCK if video else IMAGE_LOCK,
                    livp.resources(a, still=not video, motion=video) as media,
                ):
                    if kind == "movie":
                        proxy(media, temp)
                    elif kind == "strip":
                        contact_strip(media, temp)
                    elif kind == "long":
                        long_exposure(media, a.get("edit") or DEFAULT).save(
                            temp, "JPEG", quality=95, subsampling=0
                        )
                    else:
                        size = 480 if kind == "thumb" else 4096
                        if key is not None or not a["_file"]["still"]:
                            if not a["_clip"] or (key is not None and not 0 <= key <= 4096):
                                raise ValueError("帧不可用")
                            im = frame_image(media["_clip"]["path"], key or 0, size, True)
                        else:
                            im = still_image(media["_file"]["path"], size)
                        im.save(temp, "JPEG", quality=85 if kind == "thumb" else 95, subsampling=0)
                if a.get("livp"):
                    require_files(a)
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return path

    def trim(self, limit=2048 * 1024 * 1024):
        files = []
        for p in self.folder.glob("??/*"):
            try:
                if len(p.stem) == 32 and p.suffix in (".jpg", ".mp4"):
                    st = p.stat()
                    files.append((st.st_mtime, p, st.st_size))
            except OSError:
                pass
        size = sum(v[2] for v in files)
        if size > limit:
            for _, path, n in sorted(files):
                if size <= limit * 0.88:
                    break
                try:
                    path.unlink()
                    size -= n
                except OSError:
                    pass
        return size
