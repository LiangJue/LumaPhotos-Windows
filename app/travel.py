"""Travel is an excursion away from a routine area, not a day of shooting.

City centres are public gazetteer entries. Inference is transient and never
estimates a home address. Only explicit choices (city identifiers) persist.
"""

import datetime as dt
import json
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache

from . import localities, visits
from .atlas import atlas_db, distance

SCHEMA = """
CREATE TABLE IF NOT EXISTS travel_options(
 space TEXT PRIMARY KEY, mode TEXT NOT NULL, cities TEXT NOT NULL, radius INTEGER NOT NULL,
 sensitivity TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ignored_outings(
 space TEXT NOT NULL, token TEXT NOT NULL, PRIMARY KEY(space, token)
);
CREATE TABLE IF NOT EXISTS location_switch(space TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
"""


@lru_cache(maxsize=256)
def city_info(key):
    mapped = localities.city_info(key)
    if mapped:
        return mapped
    with closing(atlas_db()) as db:
        return db.execute("SELECT name,country,lat,lon FROM cities WHERE id=?", (key,)).fetchone()


def preferences(db, space):
    row = db.execute(
        "SELECT mode,cities,radius,sensitivity FROM travel_options WHERE space=?", (space,)
    ).fetchone()
    if not row:
        return "auto", [], 25, "balanced"
    return row[0], list(dict.fromkeys(localities.city_key(k) for k in json.loads(row[1]))), row[2], row[3]


def save(db, space, body):
    mode = body.get("mode")
    ids = body.get("cities")
    radius = body.get("radius")
    sensitivity = body.get("sensitivity")
    if mode not in ("auto", "manual") or sensitivity not in ("balanced", "overnight", "nearby"):
        raise ValueError("请选择常住地和旅程范围")
    if type(radius) is not int or radius not in (0, 10, 25, 40, 60, 100):
        raise ValueError("请选择有效的常住范围")
    if (
        not isinstance(ids, list)
        or len(ids) > 8
        or (mode == "manual" and not ids)
        or not all(type(k) is int and abs(k) < 2**53 and city_info(k) for k in ids)
        or len(set(ids)) != len(ids)
        or (mode == "auto" and ids)
    ):
        raise ValueError("常住地需要从离线城市列表选择，最多八处")
    ids = list(dict.fromkeys(localities.city_key(k) for k in ids))
    db.execute(
        "INSERT OR REPLACE INTO travel_options VALUES(?,?,?,?,?)",
        (space, mode, json.dumps(ids), radius, sensitivity),
    )
    if body.get("restore") is True:
        db.execute("DELETE FROM ignored_outings WHERE space=?", (space,))


def _day(p):
    try:
        return dt.date.fromisoformat(p["time"][:10]) if p.get("time") else None
    except (ValueError, TypeError):
        return None


def _area(p):
    # For sparsely populated regions use only a coarse, transient cell. Its
    # centre never appears in the response or in persistent settings.
    if p.get("city") is not None:
        return p["city"]
    return (round(p["lat"] * 4), round(p["lon"] * 4))


def _center(key):
    if isinstance(key, tuple):
        return key[0] / 4, key[1] / 4
    return city_info(key)[2:]


@dataclass
class Profile:
    mode: str
    radius: int
    sensitivity: str
    homes: list
    candidates: list
    inferred: dict | None
    ignored: set
    centers: dict

    def public(self):
        return {
            "mode": self.mode,
            "radius": self.radius,
            "sensitivity": self.sensitivity,
            "homes": self.homes,
            "candidates": self.candidates,
            "inferred": self.inferred,
            "ignored": len(self.ignored),
        }

    def away(self, p):
        """Distance to the nearest base. Zero means part of a local area."""
        if not self.centers:
            return None
        if _area(p) in self.centers:
            return 0.0
        km = min(distance(p["lat"], p["lon"], lat, lon) for lat, lon in self.centers.values())
        return 0.0 if km <= self.radius else km


def profile(db, space, points, complete=True):
    mode, manual, radius, sensitivity = (
        preferences(db, space) if db is not None else ("auto", [], 25, "balanced")
    )
    ignored = (
        {key for (key,) in db.execute("SELECT token FROM ignored_outings WHERE space=?", (space,))}
        if db is not None
        else set()
    )
    days = defaultdict(set)
    for p in points:
        key = _area(p)
        d = _day(p)
        if d:
            days[key].add(d)

    def summary(key):
        row = city_info(key) if not isinstance(key, tuple) else ("常去区域", "")
        if not row:
            return None
        seen = days.get(key, set())
        weeks = len({d.toordinal() // 7 for d in seen})
        months = len({(d.year, d.month) for d in seen})
        span = (max(seen) - min(seen)).days if seen else 0
        return {
            "id": key,
            "name": row[0],
            "country": row[1],
            "days": len(seen),
            "weeks": weeks,
            "months": months,
            "span": span,
        }

    # Each city can earn only one observation per shooting day. A holiday
    # with a thousand images in a week cannot beat months of routine visits.
    ranked = []
    if complete:
        for key in sorted(days, key=lambda k: (-len(days[k]), str(k))):
            row = summary(key)
            if row:
                ranked.append(row)
            if len(days[key]) < 12 and len(ranked) >= 12:
                break
    ranked.sort(
        key=lambda c: (3 * c["weeks"] + 4 * c["months"] + min(c["days"], 2 * c["weeks"]), c["days"]),
        reverse=True,
    )

    def recurring(c):
        if c["days"] >= 12 and c["weeks"] >= 6 and c["months"] >= 3 and c["span"] >= 45:
            return True
        # A short library can still show strong before/after evidence.
        # A single busy holiday in an otherwise sparse library is insufficient.
        if c["days"] < 14 or c["weeks"] < 4 or c["span"] < 21:
            return False
        seen = sorted(days[c["id"]])
        lat, lon = _center(c["id"])
        return any(
            seen[3] < d < seen[-4] and d not in days[c["id"]] and distance(lat, lon, p["lat"], p["lon"]) >= 50
            for p in points
            if (d := _day(p))
        )

    qualified = [c for c in ranked if recurring(c)]
    inferred = qualified[0] if qualified else None
    # A split life or an ambiguous album calls for an explicit choice.
    if (
        len(qualified) > 1
        and qualified[1]["weeks"] * 5 >= qualified[0]["weeks"] * 4
        and qualified[1]["days"] * 5 >= qualified[0]["days"] * 4
    ):
        inferred = None
    homes = (
        ([inferred] if inferred else []) if mode == "auto" else [row for k in manual if (row := summary(k))]
    )
    centers = {c["id"]: _center(c["id"]) for c in homes}
    if inferred and isinstance(inferred["id"], tuple):
        inferred["id"] = 0
    candidates = [c for c in ranked if type(c["id"]) is int and c["id"] != 0]
    return Profile(mode, radius, sensitivity, homes, candidates[:10], inferred, ignored, centers)


def _qualifies(event, sensitivity, has_base):
    if len(event) < 2:
        return False
    beg, end = event[0][1], event[-1][1]
    hours = (end - beg).total_seconds() / 3600
    overnight = beg.date() != end.date() and hours >= 6
    if sensitivity == "overnight":
        return overnight
    if overnight:
        return True
    if sensitivity == "nearby":
        return hours >= 0.5
    # Reject brief stops, bursts and routine short-range errands. When no
    # reliable base exists, use geographical movement as additional evidence.
    if hours < 1:
        return False
    if has_base:
        far = max(d for _, _, d in event)
        if far < 50:
            return len(event) >= 4 and hours >= 4
        # A long burst in a single terminal or restaurant is weak evidence
        # of a day trip. Shorter outings should contain distinct places.
        if hours < 3:
            start = event[0][0]
            if not any(distance(start["lat"], start["lon"], p["lat"], p["lon"]) >= 1.5 for p, _, _ in event):
                return False
        return len(event) >= 3 or hours >= 6
    start = event[0][0]
    if any(distance(start["lat"], start["lon"], p["lat"], p["lon"]) >= 35 for p, _, _ in event):
        return len(event) >= 3 or hours >= 6
    return False


def itineraries(points, policy, claimed=()):
    """Separate trips at a return home, a long lull or a distant sustained visit."""
    timeline = sorted((p for p in points if p.get("time")), key=lambda p: (p["time"], p["id"]))
    claimed = set(claimed)
    event = []

    def finish():
        for leg in visits.regional_legs(event):
            if _qualifies(leg.stays, policy.sensitivity, bool(policy.centers)):
                yield leg

    for p in timeline:
        try:
            t = dt.datetime.fromisoformat(p["time"]).replace(tzinfo=None)
        except (ValueError, TypeError):
            continue
        km = policy.away(p)
        local = km == 0
        split = local
        if event and not local:
            last, when, _ = event[-1]
            gap = (t - when).total_seconds() / 3600
            if gap >= 72:
                jump = distance(p["lat"], p["lon"], last["lat"], last["lon"])
                # Missing a few days while staying in the same place does
                # not imply a fresh departure, nor does a calendar change.
                nearby = visits.same_city(p, last) or jump <= 45
                split = gap >= 144 or (gap >= 96 and not nearby) or jump >= 750
        if split:
            yield from finish()
            event = []
        if not local and p["id"] not in claimed:
            event.append((p, t, km))
    yield from finish()


def outings(points, policy, claimed=()):
    for leg in itineraries(points, policy, claimed):
        yield leg.ids
