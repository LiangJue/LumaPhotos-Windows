"""Offline public place hierarchy. No user coordinates are cached here."""

import base64
import gzip
import json
import math
import sys
from array import array
from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .atlas import distance

DATA = Path(__file__).resolve().parent / "atlas" / "localities.gz"


@lru_cache(maxsize=1)
def _index():
    with gzip.open(DATA, "rt", encoding="utf8") as f:
        data = json.load(f)
    cities = {int(k): v for k, v in data["cities"].items()}
    parents = {int(k): v for k, v in data["parents"].items()}
    cells = array("Q")
    cells.frombytes(base64.b64decode(data["areas"]))
    if sys.byteorder != "little":
        cells.byteswap()
    hubs = defaultdict(list)
    for label in ("airports", "stations"):
        for lat, lon in data[label]:
            hubs[(math.floor(lat * 5), math.floor(lon * 5))].append((lat, lon, label == "airports"))
    return cities, parents, cells, hubs


def city_key(key):
    row = _index()[1].get(key)
    return row[0] if row else key


def city_info(key):
    row = _index()[0].get(city_key(key))
    return tuple(row[:4]) if row else None


def name_index():
    cities, parents, _, _ = _index()
    return {"cities": {k: (v[0], v[1], v[4]) for k, v in cities.items()}, "parents": parents}


def _populated_cell(lat, lon):
    # A confidence-limited fallback for unlabeled points near known populated
    # areas. Never snap sea, mountain or flight coordinates to a distant city.
    if not (17 <= lat <= 55 and 72 <= lon <= 154):
        return None
    cells = _index()[2]
    row, col = math.floor(lat * 20), math.floor(lon * 20)
    best = None
    best_distance = 7
    for y in (row, row - 1, row + 1):
        for x in (col, col - 1, col + 1):
            key = (y + 1800) * 7200 + x + 3600
            pos = bisect_left(cells, key << 32)
            if pos >= len(cells) or cells[pos] >> 32 != key:
                continue
            d = distance(lat, lon, (y + 0.5) / 20, (x + 0.5) / 20)
            if d < best_distance:
                best_distance = d
                best = (cells[pos] & 0xFFFFFFFF) - 2**31
                if x == col and y == row:
                    return best
    return best


def resolve(point):
    """Project an existing nearest-place row for the UI, leaving storage intact."""
    cities, parents, _, _ = _index()
    k = point.get("city")
    local = ""
    if k in parents:
        k, local = parents[k]
    elif k is None or point.get("country") == "CN" and k not in cities:
        k = _populated_cell(point["lat"], point["lon"])
        if k is not None:
            local = point.get("place", "")
    city = cities.get(k)
    if not city:
        return point
    # Preserve the original label for district searches. Never bake the
    # presentation change into the fingerprint, time, coordinates or raw tag.
    return {
        **point,
        "city": k,
        "place": city[0],
        "country": city[1],
        "areaId": point.get("city"),
        "district": local if local != city[0] else "",
    }


def transport_hub(p):
    """Close to a known public airport or station. Only one clue, never a stop decision."""
    lat, lon = p["lat"], p["lon"]
    cells = _index()[3]
    y, x = math.floor(lat * 5), math.floor(lon * 5)
    span = 1 if abs(lat) < 78 else 3
    rail = False
    for row in range(y - 1, y + 2):
        for col in range(x - span, x + span + 1):
            for yy, xx, airport in cells.get((row, (col + 900) % 1800 - 900), ()):
                d = distance(lat, lon, yy, xx)
                if airport and d <= 4.2:
                    return "air"
                if not airport and d <= 0.85:
                    rail = True
    return "rail" if rail else ""
