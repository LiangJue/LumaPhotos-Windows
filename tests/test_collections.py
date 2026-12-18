"""The collections UI is a view of the indexed library, not another file store."""

import shutil

import pytest
from PIL import Image

from app.catalog import Catalog, connect, valid_layout
from app.server import Desktop
from app.similar import Matcher
from app.trash import Recycle
from scripts.check_scopes import populate
from tests.test_organize import ROOT, match, wait_scan
from tests.test_photos import complete

LAYOUT = {
    "sections": ["pinned", "days", "more", "folders", "media"],
    "pinned": ["exact", "screens", "trash"],
    "collapsed": ["days"],
}


def open_catalog(tmp, root):
    c = Catalog(tmp / "db")
    c.start(root)
    complete(c)
    return c


@pytest.fixture
def desktop(tmp_path):
    d = Desktop(tmp_path / "db")
    d.host = "localhost"
    d.client = d.app.test_client()
    d.catalog.start(ROOT / "practice")
    complete(d.catalog)
    yield d
    d.stop()


def post(d, path, data):
    return d.client.post(d.scope + path, json=data, headers={"Origin": "http://localhost"})


def test_saved_layout_across_libraries_and_processes(desktop):
    d = desktop
    path = d.scope + "/layout"
    assert d.client.get(path).json is None
    assert d.client.post(path, json=LAYOUT).status_code == 403
    assert post(d, "/layout", LAYOUT).json == LAYOUT
    c = Catalog(d.catalog.home)
    c.start(ROOT / "demo", True)
    complete(c)
    assert c.layout() == LAYOUT
    assert valid_layout({**LAYOUT, "pinned": []})
    with connect(c.db) as db:
        assert not db.execute("select * from assets").fetchall()
        assert not db.execute("select * from visual_v2").fetchall()
        db.execute("update collection_layout set layout='invalid'")
    assert c.layout() is None


@pytest.mark.parametrize(
    "bad",
    [
        {"sections": ["days"]},
        {"pinned": ["trash", "trash"]},
        {"collapsed": ["private"]},
        {"pinned": ["D:\\照片"]},
        {"pinned": [[]]},
        {"pinned": "near"},
        {"query": "secret"},
    ],
)
def test_layout_never_stores_item_or_query(desktop, bad):
    desktop.catalog.save_layout(LAYOUT)
    assert post(desktop, "/layout", {**LAYOUT, **bad}).status_code == 400
    assert desktop.catalog.layout() == LAYOUT


def test_favorite_batch_is_atomic_and_preserves_state(desktop):
    d = desktop
    c = d.catalog
    ids = [a["id"] for a in c.items.values() if a["shot"] == "likely"][:3]
    c.change(ids[0], {"classification": "photo", "stars": 4, "note": "保留", "edit": {"brightness": 24}})
    body = {"g": 1, "ids": ids, "value": True}
    for invalid in ({"ids": [ids[0], "0" * 32]}, {"ids": ids + ids}, {"ids": []}, {"g": 2}, {"value": "0"}):
        assert post(d, "/favorites", {**body, **invalid}).status_code == 400
        assert all(not c.fetch(k).get("favorite") for k in ids)
    assert len(post(d, "/favorites", body).json) == 3
    assert all(c.fetch(k)["favorite"] for k in ids)
    assert post(d, "/favorites", {**body, "value": False}).status_code == 200
    c.start(ROOT / "practice")
    complete(c)
    a = c.fetch(ids[0])
    assert a["stars"] == 4 and a["note"] == "保留" and a["edit"]["brightness"] == 24
    assert not a["favorite"] and a["classification"] == "photo"


def test_no_scan_or_thumbnail_on_collection_counts(desktop, monkeypatch):
    d = desktop

    def forbidden(*args, **kwargs):
        raise AssertionError("counts must not load the full recovery list or analyze photos")

    monkeypatch.setattr(d.clean.recycle, "records", forbidden)
    monkeypatch.setattr(d.clean.matcher, "analyze", forbidden)
    monkeypatch.setattr(d.catalog.cache, "get", forbidden)
    assert d.client.get(d.scope + "/clean/trash?g=1&count=1").json == 0
    assert d.client.get(d.scope + "/clean/trash?g=2&count=1").status_code == 400
    assert d.client.get(d.scope + "/clean/match?full=1&g=1").json["results"] == {"burst": {"groups": []}}
    assert not d.clean.matcher.state and not d.clean.matcher.results


def test_camera_marker_can_be_compared_and_skipped_without_visual_work(tmp_path):
    root = tmp_path / "sample"
    populate(root)
    c = open_catalog(tmp_path, root)
    m = Matcher(c)
    groups = m.status(True)["results"]["burst"]["groups"]
    assert len(groups) == 1 and len(groups[0]["ids"]) == 3
    assert groups[0]["metrics"] == {}
    m.skip(1, groups[0]["id"], True)
    assert Matcher(c).status(True)["results"]["burst"]["groups"][0]["skip"]
    with connect(c.db) as db:
        assert not db.execute("SELECT * FROM visual_v2").fetchall()
    m.skip(1, groups[0]["id"], False)
    m.analyze(1, "all")
    wait_scan(m)
    assert all(g["kind"] != "burst" for g in m.status(True)["results"]["all"]["groups"])
    with pytest.raises(ValueError):
        m.skip(0, groups[0]["id"], True)


@pytest.mark.parametrize("first,second", [("near", "exact"), ("exact", "near"), ("all", "exact")])
def test_duplicates_take_precedence_in_both_orders(tmp_path, first, second):
    _c, m, _ = match(tmp_path, ROOT / "practice", first)
    results = m.status(True)["results"]
    if first != "exact":
        assert results["exact"]["partial"]
    else:
        assert "near" not in results and "all" not in results
    m.analyze(1, second)
    wait_scan(m)
    results = m.status(True)["results"]
    mode = "all" if first == "all" else "near"
    assert len(results["exact"]["groups"]) == 2 and not results["exact"].get("partial")
    for group in results[mode]["groups"]:
        for duplicate in results["exact"]["groups"]:
            assert len(set(group["ids"]) & set(duplicate["ids"])) < 2
    if mode == "near":
        assert sorted(len(g["ids"]) for g in results["near"]["groups"]) == [3, 4, 5]


def test_mixed_cluster_and_screenshot_correction(tmp_path):
    root = tmp_path / "mixed"
    root.mkdir()
    for name in ("a", "b"):
        shutil.copy2(ROOT / "practice" / "花开时分_1.JPG", root / (name + ".jpg"))
    shutil.copy2(ROOT / "practice" / "花开时分_2.JPG", root / "c.jpg")
    c, m, _ = match(tmp_path, root, "near")
    data = m.status(True)["results"]
    pair = set(data["exact"]["groups"][0]["ids"])
    mixed = set(data["near"]["groups"][0]["ids"])
    assert len(mixed) == 2 and len(pair & mixed) == 1
    k = next(iter(mixed - pair))
    c.change(k, {"classification": "screenshot"})
    assert not m.status(True)["results"]["near"]["groups"]
    c.change(k, {"classification": None})
    assert len(m.status(True)["results"]["near"]["groups"]) == 1
    rec = Recycle(c)
    moved = rec.confirm(rec.preview(1, "trash", list(pair & mixed))["token"])
    data = m.status(True)["results"]
    assert "exact" not in data and len(data["near"]["groups"][0]["ids"]) == 2
    assert not set(moved["removed"]) & set(data["near"]["groups"][0]["ids"])


def test_same_bytes_different_attachment_roles_are_not_identical(tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    for name, ext in [("a", ".AAE"), ("b", ".XMP")]:
        shutil.copy2(ROOT / "practice" / "发射.JPG", root / (name + ".JPG"))
        (root / (name + ext)).write_bytes(b"same bytes, different attachment")
    _c, m, groups = match(tmp_path, root, "exact")
    assert not groups
    m.analyze(1, "near")
    wait_scan(m)
    assert len(m.status(True)["results"]["near"]["groups"]) == 1


def test_current_members_and_retained_subset_on_undo(tmp_path):
    from app.cleanup_api import reload_restored

    root = tmp_path / "practice"
    shutil.copytree(ROOT / "practice", root)
    c, m, _ = match(tmp_path, root, "near")
    rec = Recycle(c)
    group = next(s for s in m.status(True)["results"]["near"]["groups"] if len(s["ids"]) == 5)
    keep = group["ids"][:2]
    to_move = group["ids"][2:]
    moved = rec.confirm(rec.preview(1, "trash", to_move, keep)["token"])
    m.remember_retained(keep)
    groups = m.status(True)["results"]["near"]["groups"]
    remaining = next(s for s in groups if set(s["ids"]) == set(keep))
    assert remaining["skip"] and remaining["retained"]
    assert rec.count(1) == 3
    assert not any(set(s["ids"]) & set(to_move) for s in groups)
    restore = rec.preview(1, "restore", moved["entries"])
    rec.confirm(restore["token"])
    reload_restored(c, root, restore["items"])
    data = m.status(True)["results"]["near"]
    assert not data["stale"] and not any(g["skip"] for g in data["groups"])
    assert any(g["id"] == group["id"] for g in data["groups"]) and rec.count(1) == 0


def test_restored_since_empty_search_is_not_reported_as_no_matches(tmp_path):
    from app.cleanup_api import reload_restored

    root = tmp_path / "same"
    root.mkdir()
    for i in range(2):
        Image.new("RGB", (32, 32), "red").save(root / f"photo_{i}.png")
    c = open_catalog(tmp_path, root)
    rec = Recycle(c)
    moved = rec.confirm(rec.preview(1, "trash", list(c.items))["token"])
    m = Matcher(c)
    m.analyze(1, "exact")
    wait_scan(m)
    assert not m.status(True)["results"]["exact"]["groups"] and not c.items
    restore = rec.preview(1, "restore", moved["entries"])
    rec.confirm(restore["token"])
    reload_restored(c, root, restore["items"])
    assert m.status(True)["results"]["exact"]["stale"]
    m.analyze(1, "exact")
    wait_scan(m)
    data = m.status(True)["results"]["exact"]
    assert not data["stale"] and len(data["groups"]) == 1
