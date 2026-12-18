"""Album changes are local database transactions, independent of disk organization."""

import shutil

import pytest

from app.catalog import connect
from app.server import Desktop
from app.similar import Matcher
from app.trash import Recycle
from tests.test_organize import wait_scan
from tests.test_photos import complete
from tests.test_unified import act, hashes, node, open_lib, tree


@pytest.fixture
def albums(tmp_path):
    roots = tree(tmp_path)
    lib = open_lib(tmp_path, roots)
    ids = list(lib.items)
    return lib, roots, ids


def test_duplicate_add_one_live_in_two_albums_and_reopening(albums, tmp_path):
    lib, roots, ids = albums
    base = hashes(roots)
    live = next(k for k in ids if lib.fetch(k)["kind"] == "live")
    lib.change(live, {"edit": {"exposure": 28}, "favorite": True})
    a = act(lib, "create", name="实况", kind="album", ids=[live])["changed"]
    b = act(lib, "create", name="旅行", kind="album")["changed"]
    for _ in range(3):
        act(lib, "add", id=b, ids=ids)
    assert set(node(lib, b)["ids"]) == set(ids) and len(node(lib, b)["ids"]) == len(ids)
    act(lib, "remove", id=a, ids=[live])
    assert not node(lib, a)["ids"]
    act(lib, "delete", id=a)
    fresh = open_lib(tmp_path, roots[::-1])
    assert live in node(fresh, b)["ids"]
    assert fresh.fetch(live)["favorite"] and fresh.fetch(live)["edit"]["exposure"] == 28
    act(fresh, "delete", id=b)
    assert not fresh.albums.snapshot(1)["albums"] and hashes(roots) == base


def test_tree_cycles_names_and_dissolving_folder(albums):
    c, roots, _ = albums
    base = hashes(roots)
    folder = act(c, "create", kind="folder", name="旅行")["changed"]
    sub = act(c, "create", kind="folder", name="境外", parent=folder)["changed"]
    a = act(c, "create", kind="album", name="春天", parent=sub)["changed"]
    with pytest.raises(ValueError, match="子文件夹"):
        act(c, "move", id=folder, parent=sub)
    with pytest.raises(ValueError, match="有效"):
        act(c, "move", id=sub, parent=a)
    b = act(c, "create", kind="album", name="春天", parent=folder)["changed"]
    with pytest.raises(ValueError, match="同名"):
        act(c, "delete", id=sub)
    assert node(c, a)["parent"] == sub
    act(c, "rename", id=b, name="花园")
    act(c, "delete", id=sub)
    assert node(c, a)["parent"] == folder
    act(c, "move", id=a, parent="")
    assert node(c, a)["parent"] == ""
    act(c, "delete", id=folder)
    assert node(c, b)["parent"] == "" and hashes(roots) == base


@pytest.mark.parametrize("name", ["", None, "   ", "x" * 81, "换\n行", 42])
def test_bad_album_name_is_atomic(albums, name):
    c, _, ids = albums
    with pytest.raises(ValueError):
        act(c, "create", kind="album", name=name, ids=ids)
    assert c.albums.snapshot(1) == {"revision": 0, "albums": []}


def test_invalid_assets_cannot_be_smuggled_into_an_album(albums):
    c, _, ids = albums
    with pytest.raises(ValueError):
        act(c, "create", kind="album", name="错误", ids=[ids[0], "f" * 32])
    assert not c.albums.snapshot(1)["albums"]
    key = act(c, "create", kind="album", name="Valid", ids=ids[:2])["changed"]
    with pytest.raises(ValueError, match="同名"):
        act(c, "create", kind="folder", name=" valid ")
    for op, batch in [
        ("add", ["../../photo"]),
        ("cover", ids[:2]),
        ("remove", ids[2:3]),
        ("reorder", ids[1:2]),
    ]:
        with pytest.raises(ValueError):
            act(c, op, id=key, ids=batch)
    assert set(node(c, key)["ids"]) == set(ids[:2])


def test_order_and_cover_survive_offline_members(albums, tmp_path):
    c, roots, ids = albums
    key = act(c, "create", name="相簿", kind="album", ids=ids[::-1])["changed"]
    act(c, "sort", id=key, order="manual")
    act(c, "cover", id=key, ids=[ids[0]])
    assert node(c, key)["ids"] == ids[::-1]
    act(c, "reorder", id=key, ids=[ids[0]], target=ids[-1])
    expected = [ids[0], *ids[:0:-1]]
    assert node(c, key)["ids"] == expected
    sid = c.fetch(ids[0])["source"]
    c.source_update(c.counter, "drop", sid)
    complete(c)
    missing = node(c, key)
    assert missing["missing"] > 0 and not missing["trashed"] and missing["cover"] != ids[0]
    with pytest.raises(ValueError):
        act(c, "add", id=key, ids=[ids[0]])
    fresh = open_lib(tmp_path, roots)
    assert node(fresh, key)["ids"] == expected and node(fresh, key)["cover"] == ids[0]


def test_practice_and_demo_are_separate_spaces(albums):
    c, _roots, ids = albums
    personal = act(c, "create", kind="album", name="私有", ids=ids)["changed"]
    c.start("demo", True)
    complete(c)
    assert c.albums.snapshot(c.counter)["albums"] == []
    with pytest.raises(ValueError):
        act(c, "delete", id=personal)
    demo = act(c, "create", kind="folder", name="样本")["changed"]
    c.start("practice", True, True)
    complete(c)
    assert c.albums.snapshot(c.counter)["albums"] == []
    with pytest.raises(ValueError):
        act(c, "create", kind="album", name="不允许", parent=demo)


def test_purge_removes_membership_and_cover_but_leaves_other_members(albums):
    c, _roots, ids = albums
    a = act(c, "create", kind="album", name="组合", ids=ids)["changed"]
    act(c, "cover", id=a, ids=[ids[0]])
    bin = Recycle(c)
    moved = bin.confirm(bin.preview(1, "trash", ids[:1])["token"])
    assert node(c, a)["trashed"] == 1
    purge = bin.preview(1, "purge", moved["entries"])
    assert purge["albums"] == [{"name": "组合", "count": 1}]
    bin.confirm(purge["token"], "删除1项")
    assert not node(c, a)["trashed"] and node(c, a)["cover"] != ids[0]
    assert set(node(c, a)["ids"]) == set(ids[1:])
    with connect(c.db) as db:
        assert not db.execute("SELECT * FROM album_members WHERE asset=?", (ids[0],)).fetchall()


def test_album_search_limits_the_work_itself_and_separates_global_results(tmp_path, monkeypatch):
    folder = tmp_path / "sample"
    folder.mkdir()
    for name in ("a", "b", "c"):
        shutil.copy2("practice/花开时分_1.JPG", folder / (name + ".JPG"))
    shutil.copy2("practice/花开时分_2.JPG", folder / "variant.JPG")
    lib = open_lib(tmp_path, folder)
    by_name = {a["name"]: k for k, a in lib.items.items()}
    inside = [by_name[k] for k in ("a.JPG", "b.JPG", "variant.JPG")]
    album = act(lib, "create", kind="album", name="子集", ids=inside)["changed"]
    global_scan = Matcher(lib)
    global_scan.analyze(1, "exact")
    wait_scan(global_scan)
    assert len(global_scan.status(True)["results"]["exact"]["groups"][0]["ids"]) == 3
    scoped = Matcher(lib, album)
    from app import similar

    read = similar.describe_item
    analyzed = []

    def check(a):
        analyzed.append(a["id"])
        return read(a)

    monkeypatch.setattr(similar, "describe_item", check)
    scoped.analyze(1, "near")
    wait_scan(scoped)
    assert set(analyzed) == set(inside)
    result = scoped.status(True)["results"]
    assert len(result["near"]["groups"][0]["ids"]) == 2
    assert set(result["exact"]["groups"][0]["ids"]) == set(inside[:2])
    scoped.analyze(1, "exact")
    wait_scan(scoped)
    act(lib, "remove", id=album, ids=inside[:1])
    assert not scoped.status(True)["results"]["exact"]["groups"]
    act(lib, "add", id=album, ids=[by_name["c.JPG"]])
    assert scoped.status(True)["results"]["exact"]["stale"]
    assert len(global_scan.status(True)["results"]["exact"]["groups"][0]["ids"]) == 3


def test_reopen_deleted_album_resumes_library(albums, tmp_path):
    c, roots, ids = albums
    key = act(c, "create", kind="album", name="旧相簿", ids=ids)["changed"]
    c.save_position(1, {"source": "album", "value": key, "anchor": ids[0]})
    fresh = open_lib(tmp_path, roots)
    assert fresh.state["spot"]["value"] == key
    act(fresh, "delete", id=key)
    assert not open_lib(tmp_path, roots).state["spot"]


def test_review_distinguishes_homonymous_albums_and_rechecks_parents(albums):
    c, roots, ids = albums
    before = hashes(roots)
    folders = []
    for name in ["加拿大", "中国"]:
        folder = act(c, "create", name=name, kind="folder")["changed"]
        folders.append(folder)
        act(c, "create", name="秋天", kind="album", parent=folder, ids=ids[:1])
    recycle = Recycle(c)
    plan = recycle.preview(1, "trash", ids[:1])
    assert {a["name"] for a in plan["albums"]} == {"加拿大 / 秋天", "中国 / 秋天"}
    act(c, "rename", id=folders[0], name="远行")
    with pytest.raises(ValueError, match="发生变化"):
        recycle.confirm(plan["token"])
    assert hashes(roots) == before


def test_invalid_match_context_fails_before_reading(albums):
    lib, _roots, _ids = albums
    d = Desktop(lib.home)
    d.host = "localhost"
    d.catalog.start(_roots)
    complete(d.catalog)
    c = d.app.test_client()
    for key in ("not-an-id", "f" * 32, ["bad"]):
        r = c.post(
            d.scope + "/clean/match",
            json={"g": 1, "scope": "near", "album": key},
            headers={"Origin": "http://localhost"},
        )
        assert r.status_code == 400
    assert not d.clean.matcher.results
    d.stop()
