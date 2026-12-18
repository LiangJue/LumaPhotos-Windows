"""Destination, district and transit regression cases built from public place data."""

import datetime as dt
import sqlite3
from contextlib import closing

import pytest

from app import journeys, localities, travel, visits
from app.atlas import atlas_db, nearest
from app.db import connect
from app.places import purge_locations
from app.server import Desktop
from scripts.destination_samples import LOCATIONS, scenes
from scripts.place_samples import fixture
from tests.test_photos import complete
from tests.test_places import index
from tests.test_unified import act, hashes, node, open_lib

START = dt.datetime(2023, 5, 1, 8)


def point(name, place, hour):
    lat, lon = LOCATIONS[place] if isinstance(place, str) else place
    near = nearest(lat, lon)
    return localities.resolve(
        {
            "id": name,
            "lat": lat,
            "lon": lon,
            "city": near[0] if near else None,
            "place": near[1] if near else "",
            "country": near[2] if near else "",
            "time": (START + dt.timedelta(hours=hour)).isoformat(),
        }
    )


def timeline(sequence):
    pts = [point(f"home{i}", "base", -120 * (18 - i)) for i in range(18)]
    return pts + [point(f"shot{i}", v[0], v[1]) for i, v in enumerate(sequence)]


def proposed(sequence):
    pts = timeline(sequence)
    items = {p["id"]: {"dateFrom": "拍摄时间", "dated": True, "date": p["time"]} for p in pts}
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(journeys.SCHEMA)
        result = journeys.trips(db, "local", items, list(reversed(pts)))
    assert not any(k.startswith("home") for t in result for k in t["ids"])
    seen = []
    for t in result:
        ids = t["ids"]
        stays = [k for s in t["stops"] for k in s["ids"]]
        transit = [k for s in t["passages"] for k in s["ids"]]
        assert not (set(stays) & set(transit))
        assert sorted(stays + transit) == sorted(ids)
        seen.extend(ids)
    assert len(set(seen)) == len(seen)
    return result


@pytest.mark.parametrize(
    ("key", "name", "detail"),
    [
        (1795727, "青岛", "沙子口"),
        (8708356, "青岛", "黄岛区"),
        (1803728, "青岛", "李哥庄"),
        (1789998, "杭州", "萧山区"),
        (1803594, "杭州", "临安区"),
        (1784178, "淄博", "周村区"),
        (1793036, "枣庄", "滕州市"),
        (1796823, "廊坊", "三河"),
        (13308620, "深圳", "宝安"),
        (1787031, "济宁", "兖州区"),
        (1784796, "商洛", "柞水县"),
        (1797766, "徐州", "青山泉"),
        (1865387, "尼崎", ""),
        (1791779, "万宁", ""),
    ],
)
def test_public_parent_index(key, name, detail):
    with closing(atlas_db()) as db:
        local, country, lat, lon = db.execute(
            "SELECT name,country,lat,lon FROM cities WHERE id=?", (key,)
        ).fetchone()
    raw = {
        "id": "k",
        "place": local,
        "city": key,
        "lat": lat,
        "lon": lon,
        "country": country,
        "time": "2024-04-05T12:00:00",
    }
    result = localities.resolve(raw)
    assert result["place"] == name and detail in result["district"]
    assert result["city"] == localities.city_key(key) and result["areaId"] == key
    assert raw["place"] == local and raw["city"] == key
    assert (result["lat"], result["lon"], result["time"]) == (lat, lon, raw["time"])
    assert travel.city_info(key)[0] == name


def test_all_public_city_keys_have_stable_parents_and_non_chinese_cities_survive():
    names = localities.name_index()
    assert len(names["parents"]) >= 6900
    for cid, _ in names["parents"].values():
        assert cid in names["cities"]
        assert localities.city_key(cid) == cid
    raw = {"id": "a", "city": 6173331, "country": "CA", "place": "温哥华", "lat": 49.28, "lon": -123.12}
    assert localities.resolve(raw) == raw
    empty = point("ocean", (0.0, -148.0), 0)
    assert empty["city"] is None and not empty["place"]


def test_same_named_districts_are_disambiguated_by_id():
    assert len({localities.city_key(k) for k in (1796823, 1796824, 8408551)}) == 3
    assert localities.city_key(1803594) != localities.city_key(1806146)


def test_separate_far_destinations_do_not_lose_or_repeat_photos():
    result = proposed(dict(scenes())["separate"])
    assert len(result) == 3
    assert {t["name"] for t in result} == {"长沙一日", "万宁 · 三亚", "青岛之旅"}
    assert [len(t["ids"]) for t in reversed(result)] == [3, 4, 3]
    assert not any(t["passages"] for t in result)


def test_nearby_city_group_and_return_visits_do_not_split():
    (t,) = proposed(dict(scenes())["southbay"])
    assert [s["label"] for s in t["stops"]] == ["深圳", "香港", "澳门", "广州"]
    assert len(t["ids"]) == 12 and not t["passages"]
    # Same destination after a four-day gap is still one regional trip.
    (t,) = proposed([("coast", 0), ("coast", 5), ("station", 106), ("harbour", 109), ("coast", 110)])
    assert len(t["stops"]) == 1 and t["name"] == "青岛之旅"
    # Returning home and a longer break still split repeated visits.
    for mid in ([("base", 10)], []):
        start = 24 if mid else 180
        assert (
            len(
                proposed(
                    [("coast", 0), ("coast", 2), ("coast", 5)]
                    + mid
                    + [("coast", start), ("coast", start + 3), ("coast", start + 5)]
                )
            )
            == 2
        )


def test_grouping_survives_transit_at_beginning_and_end():
    (t,) = proposed(dict(scenes())["shore"])
    assert len(t["stops"]) == 1 and t["name"] == "青岛之旅"
    assert len(t["ids"]) == 7 and len(t["stops"][0]["ids"]) == 6
    assert t["passages"][0]["label"] == "淄博" and t["passages"][0]["reason"] == "moving"
    assert "崂山区" in str(t["stops"][0]["districts"])
    (t,) = proposed(dict(scenes())["flight"])
    assert t["name"] == "重庆 · 成都"
    assert sum(len(p["ids"]) for p in t["passages"]) == 3
    assert [s["label"] for s in t["stops"]] == ["重庆", "成都"]


def test_dense_transfer_does_not_count_as_stay_but_a_real_visit_does():
    (t,) = proposed(dict(scenes())["connection"])
    assert t["name"] == "京都 · 大阪"
    assert sum(len(s["ids"]) for s in t["passages"]) == 22
    assert any(s["reason"] == "connection" and len(s["ids"]) == 20 for s in t["passages"])
    # A long, off-terminal visit in the very same city must stay visible.
    a, b = proposed(
        [
            ((35.08194, 118.32803), 0),
            ((35.08194, 118.32803), 4),
            ("airport", 8),
            ("temple", 13),
            ("temple", 21),
            ("temple", 29),
        ]
    )
    assert a["name"] == "京都之旅"
    assert b["name"] == "临沂一日"
    assert not b["passages"]


def test_in_motion_never_creates_a_standalone_trip_or_bridge():
    assert not proposed([("air1", 0), ("air1", 0.02), ("air2", 0.5), ("runway", 1.2)])
    rows = proposed(
        [
            ("north", 0),
            ("north", 1),
            ("north", 4),
            ("air1", 5),
            ("air2", 5.2),
            ("temple", 8),
            ("temple", 12),
            ("temple", 16),
        ]
    )
    assert len(rows) == 2 and sum(len(t["ids"]) for t in rows) == 8
    assert sum(len(s["ids"]) for t in rows for s in t["passages"]) == 2


def test_local_repeated_city_with_short_detour_has_one_stop():
    (t,) = proposed(
        [
            ((39.91, 116.4), 0),
            ((39.91, 116.4), 5),
            ((39.98, 117.07), 17),
            ((39.98, 117.07), 17.46),
            ((39.91, 116.4), 22),
            ((39.91, 116.4), 33),
        ]
    )
    assert t["name"] == "北京之旅" and len(t["stops"]) == 1 and len(t["passages"]) == 1


def test_unknown_sea_points_do_not_name_a_trip():
    (t,) = proposed([((-17, 179.89), 0), ((-17, -179.89), 11), ((-17, -179.92), 24)])
    assert "°" not in t["name"]
    assert visits.km({"lat": -17, "lon": 179.89}, {"lat": -17, "lon": -179.89}) < 25


def manual(lib, **body):
    return lib.places.change_trip({"g": 1, "revision": lib.places.snapshot(1)["revision"], **body})


def test_manual_transit_override_reclassifies_without_moving_or_reading_files(tmp_path, monkeypatch):
    root = tmp_path / "camera"
    root.mkdir()
    for i, (p, h) in enumerate(dict(scenes())["shore"]):
        fixture(
            root / f"{i}.jpg", (START + dt.timedelta(hours=h)).strftime("%Y:%m:%d %H:%M:%S"), LOCATIONS[p]
        )
    before = hashes([root])
    lib = open_lib(tmp_path, root)
    data = index(lib)
    (trip,) = data["trips"]
    moving = trip["passages"][0]["ids"]
    assert len(moving) == 1
    monkeypatch.setattr("app.places.read_point", lambda a: pytest.fail("no rescan"))

    def save(name, include):
        s = lib.places.snapshot(1)
        return act(
            lib,
            "create",
            name=name,
            kind="album",
            trip=s["trips"][0]["id"],
            tripRevision=s["revision"],
            includeTransit=include,
        )["changed"]

    short = save("仅停留", False)
    full = save("全部", True)
    assert len(node(lib, short)["ids"]) == 6 and len(node(lib, full)["ids"]) == 7
    for bad in (moving * 2, trip["ids"], ["ghost"], 42, [None]):
        with pytest.raises(ValueError):
            manual(lib, op="classify", id=trip["id"], transit=bad)
    key = manual(lib, op="classify", id=trip["id"], transit=[])
    (changed,) = lib.places.snapshot(1)["trips"]
    assert key != trip["id"] and changed["name"] == "青岛 · 淄博" and not changed["passages"]
    manual(lib, op="classify", id=key, transit=moving)
    manual(lib, op="rename", id=key, name="我的假期")
    again = open_lib(tmp_path, root)
    again.places.enter(1)
    (t,) = again.places.snapshot(1)["trips"]
    assert t["name"] == "我的假期" and t["passages"][0]["ids"] == moving
    manual(again, op="classify", id=key, transit=[])
    assert again.places.snapshot(1)["trips"][0]["name"] == "我的假期"
    assert hashes([root]) == before
    manual(again, op="classify", id=key, transit=moving)
    with connect(again.db) as db:
        purge_locations(db, moving[0])
        assert db.execute("SELECT COUNT(*) FROM journey_passages").fetchone() == (0,)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_public_hierarchy_endpoint_contains_no_private_data(tmp_path):
    d = Desktop(tmp_path / "app")
    d.host = "localhost"
    lib = d.catalog
    lib.start("demo", True)
    complete(lib)
    data = d.app.test_client().get(d.scope + "/atlas/localities").get_json()
    assert set(data) == {"cities", "parents"} and data["parents"]["1795727"][0] == 1797929
    assert data["cities"]["1797929"][0] == "青岛"
    d.stop()
