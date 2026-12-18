"""Chronological stops for browsing an existing trip. Never decides trip membership."""

import json
import math
import sqlite3
import zlib
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from .atlas import distance
from .visits import km

NAMES = Path(__file__).with_name("atlas") / "route-names.luma"


@lru_cache(maxsize=128)
def _area(cell):
    # Cache public reference blocks only, never search results or photo coordinates.
    with closing(sqlite3.connect(NAMES.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        row = db.execute("SELECT names FROM areas WHERE cell=?", (cell,)).fetchone()
    return json.loads(zlib.decompress(row[0])) if row else ()


def _nearby(point, districts):
    """Add a nearby name only within a small radius and a compatible parent."""
    country = point.get("country")
    if country not in ("CN", "HK", "MO", "TW", "JP", "CA") or not point.get("city"):
        return ""
    y, x = point["lat"], point["lon"]
    # The longest allowed radius is 5 km for a matching district seat.
    dx = 0.046 / max(0.1, math.cos(math.radians(y)))
    candidates = []
    for row in range(math.floor((y - 0.046) * 4), math.floor((y + 0.046) * 4) + 1):
        for col in range(math.floor((x - dx) * 4), math.floor((x + dx) * 4) + 1):
            key = (row + 360) * 1440 + (col + 720) % 1440
            for lat, lon, label, level, code, parent in _area(key):
                if country != code or parent and parent != point["city"]:
                    continue
                if label in (point.get("place"), (point.get("place") or "") + "市"):
                    continue
                # Never attach a conflicting district to an existing match.
                if districts and not any(label.startswith(d + " · ") for d in districts):
                    continue
                radius = (1.0, 2.5, 5.0)[level] if parent else 0.9
                d = distance(y, x, lat, lon)
                if d <= radius:
                    candidates.append((d + (1.0 if level == 2 else 0), label))
    return min(candidates)[1] if candidates else ""


def _reference(point, districts):
    try:
        return _nearby(point, districts)
    except (sqlite3.Error, OSError, ValueError, zlib.error):
        # A missing optional atlas must not hide a trip or its original labels.
        return ""


def _stop(ids, by_id):
    # Use an actual photo near the middle of the visit, never a centroid between sites.
    point = by_id[ids[len(ids) // 2]]
    districts = list(dict.fromkeys(by_id[k]["district"] for k in ids if by_id[k].get("district")))
    label = point.get("place") or f"{point['lat']:.2f}°, {point['lon']:.2f}°"
    result = {"label": label, "ids": ids, "lat": point["lat"], "lon": point["lon"]}
    if districts:
        result["districts"] = districts
    nearby = _reference(point, districts)
    if nearby:
        result["nearby"] = nearby
    return result


def _seconds(before, after):
    # Use camera-local time, as in trip detection. A malformed optional
    # timestamp cannot by itself justify a new stop.
    try:
        return (datetime.fromisoformat(after[:19]) - datetime.fromisoformat(before[:19])).total_seconds()
    except (ValueError, TypeError):
        return 0


def _new_stop(start, prev, current, last_time, when):
    # Compare against the start as well as the last frame so a sequence of
    # small moves cannot stretch one stop all the way across a city.
    span = km(start, current)
    step = km(prev, current)
    if span >= 5 or step >= 5:
        return True
    if step < 0.35:
        return False
    area = prev.get("district") or prev.get("areaId")
    other = current.get("district") or current.get("areaId")
    if area and other and area != other:
        return True
    gap = _seconds(last_time, when)
    if (step >= 1.6 and gap >= 25 * 60) or (step >= 0.75 and gap >= 4 * 3600):
        return True
    if step >= 1 and gap >= 15 * 60 and not (prev.get("district") or current.get("district")):
        a, b = _reference(prev, []), _reference(current, [])
        if a and b and a != b and not a.startswith(b + " · ") and not b.startswith(a + " · "):
            return True
    return False


def _visits(ids, by_id, times):
    if not ids:
        return
    groups = [[ids[0]]]
    for key in ids[1:]:
        part = groups[-1]
        if _new_stop(by_id[part[0]], by_id[part[-1]], by_id[key], times[part[-1]], times[key]):
            groups.append([])
        groups[-1].append(key)

    # Consecutive short bursts miles apart in minutes are one sequence of
    # pictures on the move. Keep them in order, without inventing many visits.
    batch = groups[0]
    for prev, part in pairwise(groups):
        gap = _seconds(times[prev[-1]], times[part[0]])
        if (
            0 < gap <= 15 * 60
            and _seconds(times[prev[0]], times[prev[-1]]) <= 5 * 60
            and _seconds(times[part[0]], times[part[-1]]) <= 5 * 60
            and km(by_id[prev[-1]], by_id[part[0]]) >= max(5, 85 * gap / 3600)
        ):
            batch.extend(part)
        else:
            yield batch
            batch = part
    yield batch


def _mark_returns(route):
    """Link non-adjacent stops only when their representative photos agree spatially."""
    cells = {}
    for i, row in enumerate(route):
        y, x = math.floor(row["lat"] * 400), math.floor(row["lon"] * 400)
        width = math.ceil(1 / max(0.1, math.cos(math.radians(row["lat"]))))
        earlier = -1
        for a in range(y - 1, y + 2):
            for b in range(x - width, x + width + 1):
                j = cells.get((a, b % 144000), -1)
                if j > earlier and km(row, route[j]) <= 0.25:
                    earlier = j
        if 0 <= earlier < i - 1:
            row["returnTo"] = earlier + 1
        cells[y, x % 144000] = i


def build(cities, by_id, times):
    """Refine each consecutive city visit, preserving repeats and their exact order."""
    route, undated = [], []
    for city in cities:
        ids = [k for k in city["ids"] if times[k]]
        unknown = [k for k in city["ids"] if not times[k]]
        for part in _visits(ids, by_id, times):
            route.append(_stop(part, by_id))
        if unknown:
            undated.append(_stop(unknown, by_id))
    _mark_returns(route)
    return route, undated
