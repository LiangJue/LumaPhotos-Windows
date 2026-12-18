"""Conservative, offline screenshot hints. No full image decode during indexing."""

from __future__ import annotations

import datetime as dt
import re
import struct

from PIL import Image

# Pixel size is only a hint. Require independent signals for a high-confidence match.
DISPLAY_SIZES = {
    (640, 960),
    (640, 1136),
    (750, 1334),
    (828, 1792),
    (1080, 1920),
    (1125, 2436),
    (1170, 2532),
    (1179, 2556),
    (1206, 2622),
    (1242, 2208),
    (1242, 2688),
    (1284, 2778),
    (1290, 2796),
    (1320, 2868),
    (1260, 2736),
    (1136, 640),
    (768, 1024),
    (1536, 2048),
    (1620, 2160),
    (1640, 2360),
    (1668, 2224),
    (1668, 2388),
    (2048, 2732),
    (1080, 2160),
    (1080, 2240),
    (1080, 2280),
    (1080, 2340),
    (1080, 2400),
    (1080, 2424),
    (1440, 2960),
    (1440, 3040),
    (1440, 3120),
    (1440, 3200),
    (1440, 3088),
}
SHOT = re.compile(r"截[图圖屏]|螢幕快照|屏幕快照|screen[ _-]?(?:shot|capture|grab)|截取屏幕", re.IGNORECASE)
DATED = re.compile(
    r"(?<!\d)(20\d\d)[-_.年 ]?([01]\d)[-_.月 ]?([0-3]\d)(?:[日_ T.\-]+([0-2]\d)[.:\- ]?([0-5]\d)[.:\- ]?([0-5]\d))?(?!\d)"
)
MONTH = re.compile(r"^(20\d\d)[-_年]?(0[1-9]|1[0-2])(?:月|__|$)")
FORMATS = {".png", ".heic", ".heif", ".jpg", ".jpeg", ".webp", ".avif"}


def identify(path, raw, meta):
    ext = path.suffix.lower()
    if ext not in FORMATS:
        return
    w, h = meta.get("width", 0), meta.get("height", 0)
    is_png = raw.startswith(b"\x89PNG\r\n\x1a\n")
    if is_png and len(raw) >= 24:
        w, h = struct.unpack_from(">II", raw, 16)
    # Prefer capture information over the filesystem timestamp. Both MakerNote
    # and the image dimensions are optional for screenshots exported from iOS.
    camera = False
    marker = False
    pos = raw.find(b"II*\x00")
    if pos < 0:
        pos = raw.find(b"MM\x00*")
    if pos >= 0:
        try:
            ex = Image.Exif()
            ex.load(b"Exif\0\0" + raw[pos:])
            ifd = ex.get_ifd(34665)
            camera = bool(ifd.get(37386) or ifd.get(33434) or ifd.get(33437) or ifd.get(42036))
            if ifd.get(36867):
                meta["date"] = str(ifd[36867])[:19]
            if not w:
                w, h = int(ifd.get(40962) or ex.get(256) or 0), int(ifd.get(40963) or ex.get(257) or 0)
            marker = bool(re.search(r"screen[ -]?(?:shot|capture)", str(ifd.get(37510, "")), re.IGNORECASE))
        except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, struct.error, SyntaxError):
            marker = False  # Bad optional EXIF must not suppress filename and PNG hints.
    if w and h and w < 100000 and h < 100000:
        meta.update(width=w, height=h)
    if camera:
        meta["camera"] = True
    if meta.get("cid") or meta.get("burst") or camera:
        return
    by_name = SHOT.search(path.stem) is not None or SHOT.fullmatch(path.parent.name) is not None
    if is_png:
        header = raw.split(b"IDAT", 1)[0]
        marker = marker or b"screenshot" in header.lower() or b"screen capture" in header.lower()
    res = tuple(sorted((w, h))) in DISPLAY_SIZES
    named = bool(re.fullmatch(r"IMG_[Ee]?\d{4,8}(?:\s?\(\d+\))?", path.stem, re.IGNORECASE))
    why = []
    if marker:
        why.append("截屏标记")
    if by_name:
        why.append("名称匹配")
    if res:
        why.append(f"屏幕尺寸 {w}×{h}")
    if named and is_png:
        why.append("iPhone 命名的 PNG")
    if marker or by_name or (res and named and is_png):
        meta["shot"] = "likely"
    elif res or (is_png and named) or (is_png and w and h and 1.89 <= max(w, h) / min(w, h) <= 2.42):
        meta["shot"] = "maybe"
    if "shot" in meta:
        meta["why"] = " · ".join(why) or "长屏比例 PNG"
        if not meta.get("date"):
            m = DATED.search(path.stem)
            if m:
                try:
                    meta["date"] = dt.datetime(*[int(x or 0) for x in m.groups()]).isoformat()
                    meta["dateFrom"] = "文件名"
                except ValueError:
                    pass


def display_date(path, meta):
    # The month printed on an Apple USB folder is useful context, not the exact shooting date.
    if meta.get("dated"):
        return meta["date"], meta.get("dateFrom", "拍摄时间")
    m = MONTH.match(path.parent.name)
    if m and (date := f"{m[1]}-{m[2]}") != meta["date"][:7]:
        return date + "-01T00:00:00", "目录月份"
    return meta["date"], "文件时间"
