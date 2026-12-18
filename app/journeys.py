"""Conservative trip suggestions from recorded photo stops, and editable local references."""

import uuid
from collections import defaultdict

from . import route, travel, visits
from .atlas import distance
from .location import shot_time
from .metadata import uid

SCHEMA = (
    travel.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS journeys(
 id TEXT PRIMARY KEY, space TEXT NOT NULL, name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS journey_space ON journeys(space);
CREATE TABLE IF NOT EXISTS journey_members(
 trip TEXT NOT NULL REFERENCES journeys(id) ON DELETE CASCADE,
 asset TEXT NOT NULL, position INTEGER NOT NULL,
 PRIMARY KEY(trip,asset)
);
CREATE INDEX IF NOT EXISTS journey_asset ON journey_members(asset);
CREATE TABLE IF NOT EXISTS journey_passages(
 trip TEXT NOT NULL, asset TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(trip,asset),
 FOREIGN KEY(trip,asset) REFERENCES journey_members(trip,asset) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS journey_revs(space TEXT PRIMARY KEY, rev INTEGER NOT NULL);
"""
)


def km(a, b):
    return distance(a["lat"], a["lon"], b["lat"], b["lon"])


def capture(item):
    return shot_time(item) or ""


def location_name(p):
    return p.get("place") or f"{p['lat']:.2f}°, {p['lon']:.2f}°"


def suggestions(points, policy=None):
    """Convenience for unconfigured timelines. Use the same logic as library scans."""
    if policy is None:
        points = list(points)
        policy = travel.profile(None, "", points)
    yield from travel.outings(points, policy)


def _group(ids, by_id, transit):
    """Collapse consecutive districts into one city visit. Transit never splits it."""
    stops = []
    passages = []
    for i, key in enumerate(ids):
        p = by_id.get(key)
        if p is None:
            continue
        reason = transit.get(key)
        rows = passages if reason else stops
        last = rows[-1] if rows else None
        if reason and (i == 0 or ids[i - 1] not in transit):
            last = None
        if last:
            prev = by_id[last["ids"][0]]
            together = visits.same_city(prev, p)
            if not prev.get("city") or not p.get("city"):
                together = km(prev, p) <= 15
            if together:
                last["ids"].append(key)
                continue
        row = {"label": location_name(p), "ids": [key], "lat": p["lat"], "lon": p["lon"]}
        if reason:
            row["reason"] = reason
        rows.append(row)
    for row in stops + passages:
        names = list(dict.fromkeys(by_id[k]["district"] for k in row["ids"] if by_id[k].get("district")))
        if names:
            row["districts"] = names
    return stops, passages


def _suggest_name(ids, by_id, transit):
    """Choose the main cities from confirmed stops, in visiting order."""
    seen = defaultdict(list)
    dates = []
    for k in ids:
        if k in transit:
            continue
        p = by_id.get(k)
        if not p:
            continue
        if p.get("time"):
            dates.append(p["time"][:10])
        if p.get("place"):
            seen[p["place"]].append(p)
    total = sum(map(len, seen.values()))
    one_day = bool(dates and dates[0] == dates[-1])
    if not seen:
        return "一日旅程" if one_day else "未命名旅程"

    def weight(name):
        points = seen[name]
        days = len({p["time"][:10] for p in points if p.get("time")})
        return (min(days, 4), len(points))

    primary = max(seen, key=weight)
    labels = [
        name for name in seen if name == primary or len(seen[name]) >= total * 0.05 or weight(name)[0] >= 2
    ]
    if len(labels) > 4 or len(" · ".join(labels)) > 18:
        strongest = set(sorted(labels, key=weight, reverse=True)[:2])
        labels = [name for name in labels if name in strongest]
    if len(labels) == 1:
        return (labels[0] + ("一日" if one_day else "之旅"))[:80]
    return " · ".join(labels)[:80]


def trip_info(key, name, ids, ts, by_id, automatic, unavailable=0, transit=None):
    ids = sorted(ids, key=lambda s: (ts[s] or "9999", s))
    dates = [ts[k][:10] for k in ids if ts[k]]
    transit = transit or {}
    stops, passages = _group(ids, by_id, transit)
    itinerary, undated_stops = route.build(stops, by_id, ts)
    return {
        "id": key,
        "name": name or _suggest_name(ids, by_id, transit),
        "ids": ids,
        "auto": automatic,
        "stops": stops,
        "route": itinerary,
        "undatedStops": undated_stops,
        "passages": passages,
        "start": dates[0] if dates else "",
        "end": dates[-1] if dates else "",
        "unavailable": unavailable,
        "undated": len(ids) - len(dates),
    }


def trips(db, space, items, points, *, complete=True, policy=None):
    by_id = {p["id"]: p for p in points}
    ts = {k: capture(a) for k, a in items.items()}
    claimed = set()
    retained = defaultdict(list)
    flags = defaultdict(dict)
    records = []
    for trip, asset, reason in db.execute(
        "SELECT m.trip,m.asset,f.reason FROM journey_members m JOIN journeys j ON j.id=m.trip "
        "LEFT JOIN journey_passages f ON f.trip=m.trip AND f.asset=m.asset "
        "WHERE j.space=? ORDER BY m.trip,m.position",
        (space,),
    ):
        retained[trip].append(asset)
        if reason:
            flags[trip][asset] = reason
    for key, name in db.execute("SELECT id,name FROM journeys WHERE space=?", (space,)):
        members = retained[key]
        ids = [k for k in members if k in items]
        claimed.update(ids)
        if ids:
            records.append(trip_info(key, name, ids, ts, by_id, False, len(members) - len(ids), flags[key]))
    if complete:
        policy = policy or travel.profile(db, space, points)
        for leg in travel.itineraries(points, policy, claimed):
            ids = leg.ids
            key = uid("auto-trip", *sorted(ids))
            if key not in policy.ignored:
                records.append(trip_info(key, "", ids, ts, by_id, True, transit=leg.transit))
    return sorted(records, key=lambda a: (a["end"], a["id"]), reverse=True)


def revision(db, space):
    row = db.execute("SELECT rev FROM journey_revs WHERE space=?", (space,)).fetchone()
    return row[0] if row else 0


def advance(db, space):
    db.execute("INSERT INTO journey_revs VALUES(?,1) ON CONFLICT(space) DO UPDATE SET rev=rev+1", (space,))


def title(text):
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text.strip()) > 80
        or any(ord(x) < 32 for x in text)
    ):
        raise ValueError("请输入 1 至 80 个字符的旅程名")
    return text.strip()


def apply(db, space, rows, items, body, points=()):
    if type(body.get("revision")) is not int or body["revision"] != revision(db, space):
        raise ValueError("旅程已更新，请重新核对")
    index = {j["id"]: j for j in rows}

    def entry(key):
        if not isinstance(key, str) or key not in index:
            raise ValueError("旅程已变化，请返回后重新选择")
        return index[key]

    def flags(row):
        return {k: s["reason"] for s in row["passages"] for k in s["ids"]}

    def create(name, ids, transit=None):
        key = uuid.uuid4().hex
        db.execute("INSERT INTO journeys VALUES(?,?,?)", (key, space, title(name)))
        db.executemany("INSERT INTO journey_members VALUES(?,?,?)", [(key, k, i) for i, k in enumerate(ids)])
        if transit:
            db.executemany(
                "INSERT INTO journey_passages VALUES(?,?,?)",
                [(key, k, transit[k]) for k in ids if k in transit],
            )
        return key

    def remove(row):
        if not row["auto"]:
            db.execute("DELETE FROM journeys WHERE id=? AND space=?", (row["id"], space))

    def selected():
        ids = body.get("ids")
        if (
            not isinstance(ids, list)
            or not 0 < len(ids) <= 6000
            or not all(isinstance(k, str) and k in items for k in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("请选择当前图库中的 1 到 6,000 个项目")
        return ids

    op = body.get("op")
    if op == "preferences":
        travel.save(db, space, body)
        advance(db, space)
        return ""
    if op == "create":
        key = create(body.get("name"), selected())
    else:
        row = entry(body.get("id"))
        key = row["id"]
        ids = row["ids"]
        transit = flags(row)
        if op == "classify":
            if row["unavailable"]:
                raise ValueError("请先接回或恢复未载入的项目")
            moving = body.get("transit")
            by_id = {p["id"]: p for p in points}
            if (
                not isinstance(moving, list)
                or not all(isinstance(k, str) for k in moving)
                or len(moving) != len(set(moving))
            ):
                raise ValueError("请检查途中照片")
            points_here = set(ids) & by_id.keys()
            if not set(moving) <= points_here or len(moving) >= len(points_here):
                raise ValueError("请至少保留一处实际停留")
            updated = {k: transit.get(k, "manual") for k in moving}
            label = row["name"]
            if row["auto"] or label == _suggest_name(ids, by_id, transit):
                label = _suggest_name(ids, by_id, updated)
            if row["auto"]:
                key = create(label, ids, updated)
            else:
                db.execute("UPDATE journeys SET name=? WHERE id=?", (label, key))
                db.execute("DELETE FROM journey_passages WHERE trip=?", (key,))
                db.executemany(
                    "INSERT INTO journey_passages VALUES(?,?,?)", [(key, k, v) for k, v in updated.items()]
                )
        elif op == "rename":
            label = title(body.get("name"))
            if row["auto"]:
                key = create(label, ids, transit)
            else:
                db.execute("UPDATE journeys SET name=? WHERE id=?", (label, key))
        elif op == "add":
            extra = selected()
            if row["auto"]:
                key = create(row["name"], ids, transit)
            last = db.execute("SELECT max(position) FROM journey_members WHERE trip=?", (key,)).fetchone()[0]
            db.executemany(
                "INSERT OR IGNORE INTO journey_members VALUES(?,?,?)",
                [(key, k, last + i + 1) for i, k in enumerate(extra)],
            )
        elif op == "remove":
            drop = set(selected())
            if not drop.issubset(ids) or len(drop) >= len(ids):
                raise ValueError("请至少留下一项，或恢复自动分组")
            if row["auto"]:
                key = create(row["name"], [k for k in ids if k not in drop], transit)
            else:
                db.executemany(
                    "DELETE FROM journey_members WHERE trip=? AND asset=?", [(key, k) for k in drop]
                )
        elif op == "split":
            if row["unavailable"]:
                raise ValueError("还有未载入或在最近删除中的成员，恢复后再拆分")
            first = body.get("at")
            if first not in ids[1:]:
                raise ValueError("拆分后每段旅程都要保留照片")
            i = ids.index(first)
            remove(row)
            key = create(body.get("name"), ids[:i], transit)
            create(body.get("second"), ids[i:], transit)
        elif op == "merge":
            other = entry(body.get("other"))
            if other["id"] == key or row["unavailable"] or other["unavailable"]:
                raise ValueError("请选两次不同且成员均已载入的旅程")
            joined = list(dict.fromkeys(ids + other["ids"]))
            remove(row)
            remove(other)
            key = create(body.get("name"), joined, {**transit, **flags(other)})
        elif op == "hide" and row["auto"]:
            db.execute("INSERT OR IGNORE INTO ignored_outings VALUES(?,?)", (space, key))
            key = ""
        elif op == "reset" and not row["auto"]:
            remove(row)
            key = ""
        else:
            raise ValueError("旅程操作无效")
    advance(db, space)
    return key
