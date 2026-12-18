import pytest

from tests.test_photos import (
    DEMO,
    Catalog,
    Image,
    Path,
    check_recipe,
    checksum,
    complete,
    export,
    find_live,
    scan,
    shutil,
)


def test_more_trim_too_short():
    with pytest.raises(ValueError):
        check_recipe({"end": 1}, 96)


def test_long_exp(tmp_path):
    a = find_live()
    p = Path(export(a, {"start": 12, "end": 48, "key": 16, "style": "noir"}, "long", tmp_path)["folder"])
    with Image.open(next(p.glob("*.JPG"))) as im:
        assert im.size == (960, 540)
        assert im.getextrema()[0] == im.getextrema()[2]
    assert not list(p.glob("*.mov"))


def test_remember_nested_folder(tmp_path):
    d = tmp_path / "parent" / "2026年"
    shutil.copytree(DEMO, d)
    c = Catalog(tmp_path / "home")
    c.start(d)
    complete(c)
    key = next(iter(c.items))
    c.change(key, {"favorite": True})
    c.start(d.parent)
    complete(c)
    assert c.fetch(key)["favorite"]
    c.home_screen()
    assert c.state["phase"] == "idle" and not c.items


def test_no_raw_photo_edited(tmp_path):
    d = tmp_path / "original"
    d.mkdir()
    shutil.copy2(DEMO / "切尔西.JPG", d / "IMG_0888.JPG")
    (d / "IMG_0888.AAE").write_bytes(b"side car")
    a = scan(d)[0]
    for _ in range(2):
        output = Path(export(a, {}, "original", tmp_path)["folder"])
        assert all(checksum(f) == checksum(output / f.name) for f in d.iterdir())
