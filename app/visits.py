"""Stop evidence and geographic grouping, independent of calendar boundaries.

Each observation is (original point, local camera time, distance from home).
Keep every original id, including transfer shots. Only sustained visits can
anchor a region, earn a stop number or supply a destination name.
"""

from dataclasses import dataclass

from .atlas import distance
from .localities import transport_hub

REGION_LEG_KM = 350
REGION_SPAN_KM = 500


def km(a, b):
    return distance(a["lat"], a["lon"], b["lat"], b["lon"])


def same_city(a, b):
    return a.get("city") is not None and a["city"] == b.get("city")


def hours(a, b):
    return abs((a[1] - b[1]).total_seconds()) / 3600


@dataclass
class Visit:
    shots: list
    reason: str = ""

    @property
    def first(self):
        return self.shots[0]

    @property
    def last(self):
        return self.shots[-1]

    @property
    def anchor(self):
        return self.shots[len(self.shots) // 2][0]

    @property
    def duration(self):
        return hours(self.first, self.last)


def _visits(event):
    rows = []
    for item in event:
        p = item[0]
        if rows:
            prev = rows[-1]
            first = prev.first[0]
            # Do not allow successive unlabelled airborne points to drift
            # arbitrarily far by comparing only to the previous frame.
            if same_city(first, p) or ((not first.get("city") or not p.get("city")) and km(first, p) <= 15):
                prev.shots.append(item)
                continue
        rows.append(Visit([item]))
    return rows


def _in_motion(visit):
    if visit.duration > 4 or len(visit.shots) < 2:
        return False
    displacement = km(visit.first[0], visit.last[0])
    if displacement < 10 or displacement / max(visit.duration, 1 / 60) < 85:
        return False
    # A stop along the way is real evidence, even when the overall speed
    # appears high. Require a coherent direction for a multi-shot pass.
    path = sum(km(a[0], b[0]) for a, b in zip(visit.shots, visit.shots[1:]))
    return displacement >= 0.60 * path


def _transfer(visit, before, after):
    if _in_motion(visit):
        return "moving"
    if visit.duration >= 16:
        return ""
    links = []
    if before:
        links.append((km(before.last[0], visit.first[0]), hours(before.last, visit.first)))
    if after:
        links.append((km(visit.last[0], after.first[0]), hours(visit.last, after.first)))
    if not links:
        return ""
    fastest = max((d / max(h, 1 / 60) for d, h in links if d >= 20), default=0)
    far = any(d >= REGION_LEG_KM and h <= 14 for d, h in links)
    if far or fastest >= 85:
        hubs = [transport_hub(p) for p, _, _ in visit.shots]
        if any(hubs):
            # Waiting at a terminal can span hours. Time spent *away* from
            # the transport facility is stronger evidence of visiting a city.
            outside = [s for s, h in zip(visit.shots, hubs) if not h]
            dwell = hours(outside[0], outside[-1]) if outside else 0
            has_terminal = (hubs[0] or hubs[-1]) and sum(bool(h) for h in hubs) * 4 >= len(hubs)
            if has_terminal and dwell < 1.5 and (far or visit.duration < 3):
                return "connection"
    if visit.duration >= 0.75:
        return ""
    if fastest >= 85 or far:
        return "moving"
    if before and after and (same_city(before.anchor, after.anchor) or km(before.anchor, after.anchor) < 15):
        return "brief"
    # Keep sparse but temporally separate records. A few images at one
    # instant between larger visits are weak evidence, even if numerous.
    if visit.duration >= 0.3 and len(visit.shots) >= 4 and km(visit.first[0], visit.last[0]) >= 0.5:
        return ""
    if min(h for d, h in links) >= 4 and all(d <= REGION_LEG_KM for d, h in links):
        return ""
    return "brief"


def _new_region(first, last, next_visit):
    a, b, c = first.anchor, last.anchor, next_visit.anchor
    if same_city(b, c) or same_city(a, c):
        return False
    # A connected urban area can include several cities, even on opposite
    # sides of a border. The span limit prevents unrelated destinations
    # being joined by a succession of short hops.
    return km(b, c) > REGION_LEG_KM or km(a, c) > REGION_SPAN_KM


@dataclass
class Leg:
    shots: list
    transit: dict

    @property
    def stays(self):
        return [r for r in self.shots if r[0]["id"] not in self.transit]

    @property
    def ids(self):
        return [p["id"] for p, _, _ in self.shots]


def regional_legs(event):
    """Split between genuine stays, never at an incidental geotag.

    A run of transfer images belongs to a neighbouring trip. When it
    straddles two separate trips the cut is made at the largest spatial
    break in the transfer, so membership cannot overlap or interleave.
    """
    if not event:
        return
    visits = _visits(event)
    for i, v in enumerate(visits):
        v.reason = _transfer(v, visits[i - 1] if i else None, visits[i + 1] if i + 1 < len(visits) else None)
    stays = [i for i, v in enumerate(visits) if not v.reason]
    if not stays:
        return
    start = 0
    initial = prev = stays[0]

    def pack(rows):
        return Leg(
            [shot for v in rows for shot in v.shots],
            {p["id"]: v.reason for v in rows if v.reason for p, _, _ in v.shots},
        )

    for i in stays[1:]:
        if _new_region(visits[initial], visits[prev], visits[i]):
            cut = max(range(prev + 1, i + 1), key=lambda j: km(visits[j - 1].last[0], visits[j].first[0]))
            yield pack(visits[start:cut])
            start = cut
            initial = i
        prev = i
    yield pack(visits[start:])
