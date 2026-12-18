"""User-relative home and destination logic. Fixtures contain public city centres only."""

import datetime as dt
import sqlite3
import time
from collections import Counter
from contextlib import closing

import pytest

from app import journeys, place_worker, places, travel
from app.atlas import nearest
from app.db import connect
from app.server import Desktop
from scripts.place_samples import generate
from tests.test_photos import complete
from tests.test_places import index, settled
from tests.test_unified import hashes, open_lib

CITIES = [
    (36.66, 117.01),
    (36.07, 120.38),
    (49.28, -123.12),
    (43.65, -79.39),
    (31.2184, 121.43456),
    (48.42, -123.37),
]
START = dt.datetime(2024, 10, 1, 9)


def shot(name, i, days, hour=0, mins=0):
    lat, lon = CITIES[i]
    key, label, code = nearest(lat, lon)
    stamp = START + dt.timedelta(days=days, hours=hour, minutes=mins)
    return {
        "id": name,
        "time": stamp.isoformat(),
        "lat": lat,
        "lon": lon,
        "place": label,
        "country": code,
        "city": key,
    }


def residence(i):
    return [shot("day" + str(j), i, j * 5) for j in range(18)]


def profile(points):
    return travel.profile(None, "", points)


def edited(c, **kwargs):
    snap = c.places.snapshot(1)
    return c.places.change_trip({"g": 1, "revision": snap["revision"], **kwargs})


@pytest.mark.parametrize(("here", "there"), [(0, 1), (1, 0), (2, 0), (3, 2), (4, 3), (4, 0)])
def test_different_homes_and_short_trip_with_more_photos(here, there):
    # Identical timing, entirely different cities and countries. Camera volume
    # cannot turn the heavily photographed destination into the home city.
    local = residence(here)
    vacation = [shot("away" + str(j), there, 88, mins=j) for j in range(1000)]
    points = local + vacation + [shot("return", here, 89)]
    settings = profile(points)
    assert settings.inferred["id"] == local[0]["city"] and settings.inferred["days"] == 19
    rows = list(travel.outings(reversed(points), settings))
    assert rows == [[p["id"] for p in vacation]]
    assert sum(1 for p in points if p["city"] == local[0]["city"]) == 19
    assert not any(k.startswith("day") or k == "return" for k in rows[0])


def test_photo_of_home_ends_trip_even_if_that_photo_is_in_manual_journey():
    points = residence(2) + [
        shot("a", 0, 90),
        shot("b", 0, 90, 1),
        shot("c", 0, 90, 4),
        shot("back", 2, 90, 8),
        shot("d", 0, 91),
        shot("e", 0, 91, 1),
        shot("f", 0, 91, 3),
    ]
    assert list(travel.outings(points, profile(points), {"back"})) == [["a", "b", "c"], ["d", "e", "f"]]


def test_cross_year_multiple_stops_and_unlocated_time_excluded():
    points = residence(3) + [shot("a", 0, 91), shot("b", 0, 91, 4), shot("c", 1, 92), shot("d", 1, 93)]
    points += [dict(shot("unknown", 3, 92), time=None), shot("home", 3, 94)]
    assert list(travel.outings(points, profile(points))) == [["a", "b", "c", "d"]]


def test_many_days_one_journey_not_daily_fragments():
    points = residence(3) + [shot(f"journey{d}", 0, 90 + d) for d in range(25)] + [shot("return", 3, 116)]
    assert len(list(journeys.suggestions(points))) == 1
    assert len(next(journeys.suggestions(points))) == 25


def test_moving_outside_town_or_crossing_midnight_briefly_is_not_enough():
    points = residence(0) + [shot("burst" + str(j), 1, 90, 14, mins=j) for j in range(120)]
    assert not list(journeys.suggestions(points))
    points = residence(0) + [shot("errand" + str(j), 1, 92, mins=j) for j in range(26)]
    assert not list(journeys.suggestions(points))
    sparse = [shot(str(j), 2, j) for j in range(7)]
    assert not profile(sparse).homes


def test_ambiguous_home_not_guessed_and_manual_home_has_priority():
    points = residence(0) + residence(1)
    assert not profile(points).homes
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(travel.SCHEMA)
        travel.save(
            db,
            "local",
            {
                "mode": "manual",
                "cities": [points[0]["city"], points[-1]["city"]],
                "radius": 25,
                "sensitivity": "balanced",
            },
        )
        prefs = travel.profile(db, "local", points)
        assert len(prefs.homes) == 2 and not list(travel.outings(points, prefs))
        assert not travel.profile(db, "demo", points).homes


def test_nearby_boundary_and_overnight_modes():
    points = residence(1) + [shot("a", 2, 95), shot("b", 2, 95, hour=1), shot("c", 2, 95, 5)]
    p = profile(points)
    assert list(travel.outings(points, p)) == [["a", "b", "c"]]
    p.sensitivity = "overnight"
    assert not list(travel.outings(points, p))
    p.sensitivity = "nearby"
    assert list(travel.outings(points[:-1], p)) == [["a", "b"]]
    nearby = dict(points[0], city=None, lat=points[0]["lat"] + 0.10)
    assert p.away(nearby) == 0
    p.radius = 0
    assert p.away(nearby) > 0


def test_preferences_hide_restore_clear_are_local_no_original_reread(tmp_path, monkeypatch):
    roots = generate(tmp_path)
    before = hashes(roots)
    lib = open_lib(tmp_path, roots)
    result = index(lib)
    assert len(result["trips"]) == 3
    monkeypatch.setattr(places, "read_point", lambda _: pytest.fail("Should only regroup"))
    key = next(p["city"] for p in result["points"] if p["place"] == "济南")
    body = {"op": "preferences", "mode": "manual", "radius": 25, "sensitivity": "balanced", "cities": [key]}
    edited(lib, **body)
    assert len(lib.places.snapshot(1)["trips"]) == 1
    again = open_lib(tmp_path, roots)
    again.places.enter(1)
    s = again.places.snapshot(1)
    assert len(s["trips"]) == 1 and s["preferences"]["homes"][0]["id"] == key
    assert len(s["points"]) == len(result["points"])
    edited(again, op="hide", id=s["trips"][0]["id"])
    assert not again.places.snapshot(1)["trips"]
    edited(again, **body, restore=True)
    assert len(again.places.snapshot(1)["trips"]) == 1
    with pytest.raises(ValueError):
        edited(again, **{**body, "cities": [key, key]})
    with pytest.raises(ValueError):
        edited(again, **{**body, "radius": 900})
    manual = edited(again, op="create", ids=result["missing"], name="手动保留")
    edited(again, **{**body, "mode": "auto", "cities": []})
    assert any(t["id"] == manual for t in again.places.snapshot(1)["trips"])
    again.places.clear(1, False)
    fresh = open_lib(tmp_path, roots)
    fresh.places.enter(1)
    s = fresh.places.snapshot(1)
    assert not s["enabled"] and not s["checked"] and not s["work"]
    assert s["preferences"]["mode"] == "auto" and not s["preferences"]["homes"]
    assert len(s["trips"]) == 1 and not s["trips"][0]["auto"]
    assert hashes(roots) == before


def test_enter_from_geo_only_queued_waits_and_can_pause(tmp_path):
    d = Desktop(tmp_path / "db")
    d.host = "localhost"
    lib = d.catalog
    lib.start(generate(tmp_path / "four"))
    complete(lib)
    client = d.app.test_client()

    def post(op):
        return client.post(
            d.scope + "/places", json={"g": 1, "op": op}, headers={"Origin": "http://localhost"}
        )

    assert not client.get(d.scope + "/places?g=1").json["checked"]
    assert post("sample").status_code == 400
    with lib.analysis_worker:
        assert post("enter").json["work"]["phase"] == "waiting"
        assert post("pause").status_code == 200
        assert settled(lib)["done"] == 0
        assert not post("enter").json["work"]["active"]
    assert post("resume").status_code == 200
    assert settled(lib)["done"] == 9
    assert post("enter").json["complete"]
    assert len(post("enter").json["trips"]) == 3
    assert client.get(d.scope + "/places/changes?g=1&after=-1").status_code == 400
    assert client.get(d.scope + "/places/changes?g=2&after=0").status_code == 400
    d.stop()


def test_scan_finishes_entire_scope_only_then_groups(tmp_path, monkeypatch):
    roots = generate(tmp_path)
    for j in range(247):
        (roots[-1] / f"day{j}.jpg").write_bytes((roots[0] / "旅行0.jpg").read_bytes())
    lib = open_lib(tmp_path, roots)
    raw = places.read_point
    calls = Counter()

    def delayed(item):
        calls[item["id"]] += 1
        time.sleep(0.004)
        return raw(item)

    monkeypatch.setattr(places, "read_point", delayed)
    lib.places.enter(1)
    deadline = time.monotonic() + 6
    while lib.places.state(1).get("saved", 0) < 8 and time.monotonic() < deadline:
        time.sleep(0.01)
    first = lib.places.snapshot(1)
    assert first["points"] and not first["complete"] and not first["trips"]
    lib.places.enter(1)
    assert settled(lib)["done"] == 256
    last = lib.places.snapshot(1)
    assert last["complete"] and last["trips"] and last["checked"] == 256
    delta = lib.places.changes(1, first["cursor"])
    assert len(delta["points"]) + len(first["points"]) == len(last["points"])
    assert all(n == 1 for n in calls.values()) and len(calls) == 256
    with connect(lib.db) as db:
        assert db.execute("SELECT COUNT(*) FROM places_v1").fetchone() == (256,)
    lib.places.enter(1)
    assert not lib.places.active
    assert list(place_worker.batches([], None, lib.places.cancel)) == []


def test_short_sqlite_contention_does_not_interrupt_full_scan(tmp_path):
    lib = open_lib(tmp_path, generate(tmp_path / "sources"))
    with connect(lib.db) as other:
        other.execute("BEGIN IMMEDIATE")
        lib.places.enter(1)
        # Long enough to exercise more than one short busy timeout.
        time.sleep(0.36)
        assert lib.places.active and not lib.places.state(1)["saved"]
        other.commit()
    finished = settled(lib)
    assert finished["phase"] == "done" and finished["saved"] == 9
    assert lib.places.snapshot(1)["complete"]


def test_no_failed_or_local_results_are_added_as_automatic_trips_on_pause(tmp_path, monkeypatch):
    roots = generate(tmp_path)
    lib = open_lib(tmp_path, roots)
    raw = places.read_point
    calls = []

    def delayed(a):
        calls.append(a["id"])
        if len(calls) == 9:
            raise MemoryError
        return raw(a)

    monkeypatch.setattr(places, "read_point", delayed)
    lib.places.enter(1)
    assert settled(lib)["phase"] == "paused"
    partial = lib.places.snapshot(1)
    assert partial["checked"] == 8 and not partial["trips"] and not partial["complete"]
    resumed = index(lib, "resume")
    assert resumed["checked"] == 9 and resumed["complete"] and resumed["trips"]
    assert len(calls) == 10
