"""Small invented GPS fixtures for map QA. No private library input."""

import datetime as dt
from pathlib import Path

import piexif
from PIL import Image


def gps(lat, lon):
    def parts(v):
        scaled = round(abs(v) * 360000)
        degrees, rest = divmod(scaled, 360000)
        minutes, seconds = divmod(rest, 6000)
        return ((degrees, 1), (minutes, 1), (seconds, 100))

    return {1: b"S" if lat < 0 else b"N", 2: parts(lat), 3: b"W" if lon < 0 else b"E", 4: parts(lon)}


def fixture(path, when="", coord=None, sample=""):
    exif = {}
    if coord is not None:
        exif["GPS"] = gps(*coord)
    if when:
        exif["Exif"] = {36867: when.encode()}
    if sample:
        with Image.open(Path("demo") / sample) as src:
            im = src.convert("RGB")
            im.thumbnail((840, 840))
    else:
        im = Image.new("RGB", (320, 240), (58, 117, 169))
    im.save(path, exif=piexif.dump(exif))


def generate(home):
    roots = [home / f"测试图库_{year}" for year in (2023, 2024, 2025, 2026)]
    for root in roots:
        root.mkdir(parents=True)
    shots = [
        (0, "2023:12:31 21:30:00", (36.66, 117.02), "切尔西.JPG"),
        (1, "2024:01:01 06:15:00", (36.666, 117.009), "午后的咖啡.JPG"),
        (1, "2024:01:01 16:30:00", (36.07, 120.38), "深空.JPG"),
        (1, "2024:01:01 19:47:00", None, "发射.JPG"),
        (2, "2025:04:01 10:28:00", (36.658, 117.025), "宇航员.JPG"),
        (2, "2025:04:02 08:32:00", (36.661, 117.011), "切尔西.JPG"),
        (3, "2026:07:12 09:04:17", (49.276, -123.143), "午后的咖啡.JPG"),
        (3, "2026:07:12 20:20:00", (48.425, -123.374), "宇航员.JPG"),
        (3, "", (31.240, 121.488), "深空.JPG"),
    ]
    for i, (idx, when, coord, sample) in enumerate(shots):
        fixture(roots[idx] / f"旅行{i}.jpg", when, coord, sample)
    return roots


def repeat_visits(home):
    """A routine location, holidays with more photos than home and two return visits."""
    home.mkdir()
    origin = dt.datetime(2024, 10, 1, 9)
    local = (36.66, 117.01)
    for n in range(30):
        fixture(
            home / f"日常{n:02}.jpg",
            (origin + dt.timedelta(days=4 * n)).strftime("%Y:%m:%d %H:%M:%S"),
            local,
            "花开.HEIC" if n == 29 else "",
        )
    # Different countries and frequencies, no real user dates or locations.
    coords = [
        ((36.07, 120.38), (36.07, 120.38)),
        ((31.22, 121.43), (30.25, 120.16)),
        ((49.28, -123.12), (48.42, -123.37)),
        ((35.68, 139.75), (35.01, 135.76)),
        ((48.8566, 2.3522), (48.8566, 2.3522)),
        ((36.07, 120.38), (36.07, 120.38)),
    ]
    covers = ["午后的咖啡.JPG", "花开.HEIC", "入夜.HEIC", "切尔西.JPG", "深空.JPG", "南极光.HEIC"]
    for i, (left, right) in enumerate(coords):
        start = origin + dt.timedelta(days=125 + i * 12)
        for j in range(24):
            stamp = (start + dt.timedelta(minutes=j * 90)).strftime("%Y:%m:%d %H:%M:%S")
            fixture(
                home / f"拍摄{i}{j:02}.jpg",
                stamp,
                left if j < 12 else right,
                covers[i] if j in (0, 9, 12) else "",
            )
        fixture(
            home / f"返程{i}.jpg",
            (start + dt.timedelta(days=2)).strftime("%Y:%m:%d %H:%M:%S"),
            local,
            "花开.HEIC",
        )
    return home
