"""Automatic suggestions, editable references and cleanup boundaries."""

import datetime as dt

import pytest

from app import journeys
from app.cleanup_api import reload_restored
from app.db import connect
from app.trash import Recycle
from scripts.place_samples import generate
from tests.test_photos import complete
from tests.test_places import index
from tests.test_unified import act, hashes, node, open_lib


def snapshot(c):
    return c.places.snapshot(c.counter)


def edit(c, op, **fields):
    return c.places.change_trip({"g": c.counter, "revision": snapshot(c)["revision"], "op": op, **fields})


def current(c, key):
    return next(t for t in snapshot(c)["trips"] if t["id"] == key)


@pytest.fixture
def sample(tmp_path):
    roots = generate(tmp_path)
    before = hashes(roots)
    c = open_lib(tmp_path, roots)
    index(c)
    return c, roots, before


def test_repeat_visits_combined_on_map_separated_across_visits_cross_year_trip(sample):
    c, roots, base = sample
    latest, local, newyear = snapshot(c)["trips"]
    assert newyear["start"] == "2023-12-31" and newyear["end"] == "2024-01-01"
    assert newyear["name"] == "济南 · 青岛" and [s["label"] for s in newyear["stops"]] == ["济南", "青岛"]
    assert local["name"] == "济南之旅" and local["start"] == "2025-04-01"
    assert latest["name"] == "温哥华 · 维多利亚"
    assert len(set(latest["ids"] + local["ids"] + newyear["ids"])) == 7
    assert [c.items[k]["name"] for k in newyear["ids"]] == ["旅行0.jpg", "旅行1.jpg", "旅行2.jpg"]
    c.start(roots[::-1])
    complete(c)
    assert snapshot(c)["trips"] == [latest, local, newyear]
    assert hashes(roots) == base


def test_manual_members_survive_changing_source_set_and_clear_preserves_album(sample, tmp_path):
    c, roots, base = sample
    auto = snapshot(c)["trips"][-1]
    trip = edit(c, "rename", id=auto["id"], name="过年")
    missing = snapshot(c)["missing"]
    edit(c, "add", id=trip, ids=missing)
    t = current(c, trip)
    assert not t["auto"] and t["ids"] == auto["ids"] + missing
    assert [k for stop in t["stops"] for k in stop["ids"]] == auto["ids"]
    album = act(
        c, "create", kind="album", name="保留这个顺序", trip=trip, tripRevision=snapshot(c)["revision"]
    )["changed"]
    assert node(c, album)["ids"] == t["ids"] and node(c, album)["order"] == "manual"
    edit(c, "remove", id=trip, ids=missing)
    assert node(c, album)["ids"] == t["ids"]
    c.start(roots[0])
    complete(c)
    assert current(c, trip)["unavailable"] == 2
    with pytest.raises(ValueError, match="恢复"):
        edit(c, "split", id=trip, name="a", second="b", at=auto["ids"][1])
    with pytest.raises(ValueError, match="恢复"):
        act(c, "create", kind="album", name="不能部分保存", trip=trip, tripRevision=snapshot(c)["revision"])
    assert len(c.albums.snapshot(c.counter)["albums"]) == 1
    edit(c, "rename", id=trip, name="新年")
    c = open_lib(tmp_path, roots)
    assert current(c, trip)["ids"] == auto["ids"] and current(c, trip)["name"] == "新年"
    c.places.clear(c.counter, False)
    s = snapshot(c)
    assert not s["points"] and not s["checked"] and len(s["trips"]) == 1
    assert current(c, trip)["ids"] == auto["ids"] and not current(c, trip)["stops"]
    index(c)
    assert current(c, trip)["stops"] == auto["stops"]
    c.places.clear(c.counter, True)
    assert not snapshot(c)["trips"] and node(c, album)["ids"] == t["ids"]
    assert hashes(roots) == base


def test_split_rollback_on_invalid_second_name_merge_and_reset(sample):
    c, roots, base = sample
    first = snapshot(c)["trips"][-1]
    personal = edit(c, "rename", id=first["id"], name="保留")
    initial = snapshot(c)
    at = first["ids"][1]
    with pytest.raises(ValueError):
        edit(c, "split", id=personal, at=at, name="a", second="   ")
    assert snapshot(c) == initial
    key = edit(c, "split", id=personal, at=at, name="第一段", second="第二段")
    right = next(t for t in snapshot(c)["trips"] if t["name"] == "第二段")
    assert current(c, key)["ids"] == first["ids"][:1]
    assert right["ids"] == first["ids"][1:]
    combined = edit(c, "merge", id=right["id"], other=key, name="新年快乐")
    assert current(c, combined)["ids"] == first["ids"]
    assert edit(c, "reset", id=combined) == ""
    assert first in snapshot(c)["trips"] and hashes(roots) == base


def test_new_manual_trip_missing_time_and_location_no_fabrication(sample):
    c, _, _ = sample
    s = snapshot(c)
    unknown = next(p["id"] for p in s["points"] if not p["time"])
    manual = edit(c, "create", name="自行整理", ids=[unknown] + s["missing"])
    t = current(c, manual)
    assert t["start"] == t["end"] == "2024-01-01"
    assert t["ids"] == s["missing"] + [unknown]
    assert t["stops"][0]["ids"] == [unknown] and len(t["stops"]) == 1
    edit(c, "remove", id=manual, ids=s["missing"])
    assert not current(c, manual)["start"]
    with pytest.raises(ValueError, match="留"):
        edit(c, "remove", id=manual, ids=[unknown])
    edit(c, "reset", id=manual)
    assert s["trips"] == snapshot(c)["trips"]


def test_invalid_and_stale_operations_are_atomic(sample):
    c, _, _ = sample
    s = snapshot(c)
    t = s["trips"][0]
    for invalid in (
        {"op": "create", "name": "", "ids": t["ids"]},
        {"op": "create", "name": "x", "ids": ["unknown"]},
        {"op": "create", "name": "x", "ids": t["ids"] * 2},
        {"op": "rename", "id": "missing", "name": "old"},
        {"op": "split", "id": t["id"], "at": t["ids"][0], "name": "a", "second": "b"},
        {"op": "merge", "id": t["id"], "other": t["id"], "name": "c"},
        {"op": "remove", "id": t["id"], "ids": [s["missing"][0]]},
        {"op": "reset", "id": t["id"]},
    ):
        with pytest.raises(ValueError):
            edit(c, **invalid)
        assert snapshot(c) == s
    edit(c, "rename", id=t["id"], name="新的")
    with pytest.raises(ValueError, match="已更新"):
        c.places.change_trip({"g": 1, "revision": s["revision"], "op": "reset", "id": t["id"]})
    with pytest.raises(ValueError):
        act(c, "create", kind="album", name="outdated", trip=t["id"], tripRevision=s["revision"])
    assert not c.albums.snapshot(c.counter)["albums"]


def test_recently_deleted_hides_points_restores_and_purge_forgets_references(sample):
    c, roots, base = sample
    t = snapshot(c)["trips"][-1]
    personal = edit(c, "rename", id=t["id"], name="手动")
    key = t["ids"][0]
    recycle = Recycle(c)
    plan = recycle.preview(1, "trash", [key])
    assert plan["journeys"] == [{"name": "手动", "count": 1}]
    edit(c, "rename", id=personal, name="已变更")
    with pytest.raises(ValueError, match="重新核对"):
        recycle.confirm(plan["token"])
    assert hashes(roots) == base
    moved = recycle.confirm(recycle.preview(1, "trash", [key])["token"])
    assert key not in c.items and len(snapshot(c)["points"]) == 7
    assert current(c, personal)["unavailable"] == 1
    selected = recycle.list(1)
    assert recycle.preview(1, "restore", moved["entries"])["journeys"] == [{"name": "已变更", "count": 1}]
    recycle.confirm(recycle.preview(1, "restore", moved["entries"])["token"])
    reload_restored(c, roots[0], selected)
    assert current(c, personal)["ids"] == t["ids"] and len(snapshot(c)["points"]) == 8
    assert hashes(roots) == base
    moved = recycle.confirm(recycle.preview(1, "trash", [key])["token"])
    before = snapshot(c)["revision"]
    recycle.confirm(recycle.preview(1, "purge", moved["entries"])["token"], "删除1项")
    assert not current(c, personal)["unavailable"] and snapshot(c)["revision"] > before
    with connect(c.db) as db:
        assert not db.execute("SELECT 1 FROM places_v1 WHERE asset=?", (key,)).fetchall()
        assert not db.execute("SELECT 1 FROM journey_members WHERE asset=?", (key,)).fetchall()


def test_demo_and_local_have_separate_places_and_manual_trips(sample):
    c, _, _ = sample
    s = snapshot(c)
    key = edit(c, "create", name="本机", ids=s["missing"])
    c.start("demo", True)
    complete(c)
    demo = snapshot(c)
    assert len(demo["points"]) == 8 and demo["demo"] and all(p["via"] == "demo" for p in demo["points"])
    assert not any(t["id"] == key for t in demo["trips"])
    with pytest.raises(ValueError):
        c.places.start(c.counter, "remaining")
    with pytest.raises(ValueError):
        c.places.clear(c.counter, True)
    with pytest.raises(ValueError):
        edit(c, "reset", id=key)
    c.start("demo", True, practice=True)
    complete(c)
    assert not snapshot(c)["points"] and not snapshot(c)["trips"]
    c.places.clear(c.counter, True)
    with connect(c.db) as db:
        assert db.execute("SELECT count(*) FROM places_v1 WHERE space='local'").fetchone() == (9,)
        assert db.execute("SELECT count(*) FROM journeys WHERE space='local'").fetchone() == (1,)


def test_long_daily_sequences_do_not_swallow_a_short_outing():
    start = dt.datetime(2025, 5, 1)
    points = []
    for day in range(30):
        for j in range(2):
            lat = 48 if 14 <= day < 17 else 43
            points.append(
                {
                    "id": f"{day:02}-{j}",
                    "time": (start + dt.timedelta(days=day, hours=j)).isoformat(),
                    "lat": lat,
                    "lon": -79,
                }
            )
    points.append({"id": "unknown", "time": None, "lat": 40, "lon": 0})
    rows = list(journeys.suggestions(list(reversed(points))))
    assert len(rows) == 1 and max(map(len, rows)) == 6
    assert ["14-0", "14-1", "15-0", "15-1", "16-0", "16-1"] in rows
    assert sum(len(x) for x in rows) == 6
