"""Parse existing coordinates from one asset, without using a network service."""

import math
import re

# Decimal degrees from the QuickTime location tag. Signs must be explicit.
_MOVIE = re.compile(r"^([+-]\d{1,2}\.\d+)([+-]\d{1,3}\.\d+)(?:[+-]\d+(?:\.\d+)?)?/?$")


def _coordinate(values, ref, allowed):
    if isinstance(ref, bytes):
        ref = ref.decode("ascii", "ignore")
    ref = str(ref).strip().upper()
    if ref not in allowed:
        return None
    degrees, minutes, seconds = map(float, values)
    if not (degrees >= 0 and 0 <= minutes < 60 and 0 <= seconds < 60):
        return None
    return (-1 if ref == allowed[1] else 1) * (degrees + minutes / 60 + seconds / 3600)


def _valid(lat, lon):
    return (
        lat is not None
        and lon is not None
        and math.isfinite(lat)
        and math.isfinite(lon)
        and -90 <= lat <= 90
        and -180 <= lon <= 180
    )


def trusted_motion(item):
    """Using a secondary file's position requires a known or confirmed pairing."""
    return item.get("kind") != "live" or item.get("status") in ("id", "package") or bool(item.get("accepted"))


def shot_time(item):
    if not item.get("dated") or item.get("dateFrom") != "拍摄时间":
        return None
    if not trusted_motion(item) and not item.get("_file", {}).get("dated"):
        return None
    return item["date"]


def capture_location(item, gps, movie=""):
    """Return one point per photo/Live/video. Never invent a capture time from the copy time."""
    lat = lon = None
    via = "photo"
    if gps:
        try:
            lat = _coordinate(gps[2], gps[1], ("N", "S"))
            lon = _coordinate(gps[4], gps[3], ("E", "W"))
        except (KeyError, TypeError, ValueError, ArithmeticError):
            lat = lon = None
    if not _valid(lat, lon):
        match = _MOVIE.fullmatch(movie.strip()) if trusted_motion(item) and isinstance(movie, str) else None
        if not match:
            return None
        lat, lon = map(float, match.groups())
        via = "movie"
        if not _valid(lat, lon):
            return None
    return {
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "via": via,
        "capturedAt": shot_time(item),
    }
