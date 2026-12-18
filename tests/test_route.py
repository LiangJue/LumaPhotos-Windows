"""The detailed sequence must never decide what qualifies as a trip or transfer."""

import datetime as dt
from copy import deepcopy

import pytest

from app import journeys, route
from scripts.destination_samples import scenes
from tests.test_destinations import point, proposed


def photo(key, minute, east, district="", city=101):
    return {
        "id": key,
        "time": (dt.datetime(2024, 12, 31, 22) + dt.timedelta(minutes=minute)).isoformat()
        if minute is not None
        else "",
        "lat": 0.0,
        "lon": east / 111.2,
        "district": district,
        "city": city,
        "place": "沿海" if city == 101 else "山城",
    }


def trip(points, transit=None, missing=None):
    by_id = {p["id"]: p for p in points}
    times = {k: p["time"] for k, p in by_id.items()}
    times.update(missing or {})
    return journeys.trip_info("key", "自定名称", list(reversed(times)), times, by_id, False, transit=transit)


def groups(t):
    return [s["ids"] for s in t["route"]]


@pytest.mark.parametrize("name,series", scenes())
def test_every_automatic_destination_in_exact_order_once(name, series):
    for t in proposed(series):
        moving = {k for s in t["passages"] for k in s["ids"]}
        expected = [k for k in t["ids"] if k not in moving]
        actual = [k for row in groups(t) for k in row]
        assert expected == actual and len(actual) == len(set(actual))
        assert not t["undatedStops"]
        if name == "shore":
            assert t["name"] == "青岛之旅" and len(t["stops"]) == 1
            a, b, c, again = t["route"]
            assert "李哥庄镇" in a["districts"][0]
            assert b["nearby"] == again["nearby"] == "市南区 · 香港中路街道"
            assert c["districts"] == ["崂山区 · 沙子口街道"]
            assert len(moving) == 1
        if name == "southbay":
            assert [s["label"] for s in t["route"]] == ["深圳", "香港", "澳门", "广州"]


def test_neighbourhood_return_and_later_city_return_both_keep_their_order():
    pts = [
        photo("z", 0, 0, "西区"),
        photo("y", 1, 0.02, "西区"),
        photo("middle", 22, 0.8, "东区"),
        photo("m", 31, 0, "西区"),
        photo("n", 300, 20, "河口镇", city=202),
        photo("a", 1400, 0.01, "西区"),
    ]
    before = deepcopy(pts)
    t = trip(pts)
    assert groups(t) == [["z", "y"], ["middle"], ["m"], ["n"], ["a"]]
    assert [s.get("returnTo") for s in t["route"]] == [None, None, 1, None, 3]
    assert [s["label"] for s in t["stops"]] == ["沿海", "山城", "沿海"]
    assert t["start"] == "2024-12-31" and t["end"] == "2025-01-01"
    assert t == trip(pts[::-1]) and pts == before


def test_label_jitter_and_midnight_do_not_create_false_stops():
    t = trip([photo("a", 119, 0, "北区"), photo("b", 121, 0.06, "南区"), photo("c", 640, 0.08, "北区")])
    assert groups(t) == [["a", "b", "c"]]
    assert t["route"][0]["districts"] == ["北区", "南区"]


def test_same_label_alone_does_not_imply_a_return_and_grid_edges_do_not_hide_a_real_one():
    pts = [photo("a", 0, -0.04), photo("b", 100, 8), photo("c", 200, 0.05), photo("d", 300, 10)]
    t = trip(pts)
    assert [s.get("returnTo") for s in t["route"]] == [None, None, 1, None]
    for p in pts:
        p["lon"] = (p["lon"] + 360) % 360 - 180
    assert [s.get("returnTo") for s in trip(pts)["route"]] == [None, None, 1, None]


def test_separate_local_anchors_in_one_city_and_no_guessed_address_in_open_areas(monkeypatch):
    def reference(p, _districts):
        return "中心区 · 东街" if p["lon"] > 0.005 else "中心区 · 西街"

    monkeypatch.setattr(route, "_nearby", reference)
    t = trip([photo("a", 0, 0), photo("b", 20, 1.2), photo("c", 41, 0)])
    assert groups(t) == [["a"], ["b"], ["c"]]
    assert t["route"][-1]["returnTo"] == 1


def test_unnamed_stops_use_their_own_recorded_position():
    pts = [{**photo("a", 0, 0), "place": "", "city": None}, {**photo("b", 75, 9), "place": "", "city": None}]
    t = trip(pts)
    assert len(t["stops"]) == 1 and len(t["route"]) == 2
    assert t["route"][0]["label"] != t["route"][1]["label"]
    assert all("nearby" not in s for s in t["route"])


def test_unlabelled_areas_use_displacement_and_time_gap_without_splitting_every_burst():
    pts = [
        photo("a", 0, 0),
        photo("b", 1, 0.1),
        photo("c", 2, 0.15),
        photo("d", 44, 2.03),
        photo("e", 91, 0),
        photo("f", 450, 0.9),
        photo("g", 469, 8.5),
    ]
    assert groups(trip(pts)) == [["a", "b", "c"], ["d"], ["e"], ["f"], ["g"]]
    # A continuous walk measured only from the previous frame must not
    # collapse a whole city to a point.
    steps = [photo(str(i), i * 7, i * 0.7) for i in range(16)]
    assert len(groups(trip(steps))) == 2


def test_fast_bursts_do_not_invent_a_stop_at_each_frame():
    t = trip([photo("a", 0, 0), photo("b", 2, 6), photo("c", 4, 13), photo("d", 60, 23)])
    assert groups(t) == [["a", "b", "c"], ["d"]]
    assert not t["passages"]


def test_unknown_time_and_unlocated_manual_members_never_get_a_route_number():
    pts = [photo("a", 10, 0), photo("rail", 12, 20), photo("b", 14, 0), photo("u", None, 0)]
    t = trip(pts, {"rail": "manual"}, {"nodate": "", "nogps": "2024-12-31T22:13:00"})
    assert t["name"] == "自定名称"
    assert t["ids"] == ["a", "rail", "nogps", "b", "nodate", "u"]
    assert groups(t) == [["a", "b"]]
    assert [s["ids"] for s in t["undatedStops"]] == [["u"]]
    assert t["passages"][0]["ids"] == ["rail"]
    assert not trip([photo("u", None, 0)])["route"]
    assert not trip([], missing={"a": "2024-01-01T00:00:00"})["route"]


def test_same_second_order_is_deterministic_and_manual_reclassification_is_respected():
    pts = [photo("b", 2, 0), photo("a", 2, 0), photo("c", 2, 10), photo("d", 4, 0)]
    assert groups(trip(pts, {"c": "manual"})) == [["a", "b", "d"]]
    assert trip(pts) == trip(pts[::-1])


def test_optional_reference_never_replaces_an_explicit_district_or_raw_point(monkeypatch, tmp_path):
    p = point("id", "coast", 1)
    before = deepcopy(p)
    assert trip([p])["route"][0]["nearby"] == "市南区 · 香港中路街道"
    assert p == before
    assert "nearby" not in trip([{**p, "country": "CA"}])["route"][0]
    assert "nearby" not in trip([{**p, "district": "西区"}])["route"][0]
    monkeypatch.setattr(route, "NAMES", tmp_path / "missing.luma")
    route._area.cache_clear()
    assert "nearby" not in trip([p])["route"][0]
    assert not (tmp_path / "missing.luma").exists()
    assert trip([p])["route"][0]["label"] == "青岛"


def test_large_stationary_sequence_does_not_expand_into_a_route_per_day():
    points = [photo(str(i), i, 0.02 * (i % 5)) for i in range(12000)]
    t = trip(points)
    assert groups(t) == [t["ids"]]
