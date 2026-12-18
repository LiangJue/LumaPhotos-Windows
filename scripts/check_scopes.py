"""Additional isolated WebView2 coverage for groups, preferences and selection boundaries."""

import os
import shutil
import time
import uuid
from pathlib import Path

import piexif
from PIL import Image

from app.catalog import connect
from app.metadata import apple_note
from scripts.check_collections import helpers, snapshot


def populate(root):
    month = root / "202407__"
    trip = root / "旅行"
    month.mkdir(parents=True)
    trip.mkdir()
    note = apple_note(str(uuid.uuid4())).replace(b"\x00\x11\x00\x02", b"\x00\x0b\x00\x02")
    for i in range(3):
        with Image.open(Path("practice") / f"花开时分_{i + 1}.JPG") as im:
            im.save(
                trip / f"连拍{i}.jpg",
                exif=piexif.dump({"Exif": {37500: note, 36867: f"2024:07:21 08:01:0{i}".encode()}}),
            )
    for name in ("极光_1.JPG", "极光_2.JPG", "极光_3.JPG", "极光_4.JPG", "花开.HEIC", "花开.MOV"):
        shutil.copy2(Path("practice") / name, trip / name)
    (trip / "花开.AAE").write_bytes(b"practice attachment")
    for i in range(2):
        f = month / f"截屏_订单{i}.png"
        Image.new("RGB", (250, 360), (62, 100, 195 + i)).save(f)
        os.utime(f, (1767000000, 1767000000))
    for i in range(2):
        Image.new("RGB", (240, 260), (200, 98, 37 + i)).save(root / f"IMG_400{i}.png")
    shutil.copy2("practice/午后的咖啡.JPG", root / "极光_其他目录.JPG")


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, expect_count, choose, home, enter, return_home, _cards = helpers(ev, click, until)
    root = desktop.catalog.home / "示例图库"
    populate(root)
    before = snapshot(root)
    single = desktop.catalog.home / "单张测试"
    single.mkdir()
    shutil.copy2("practice/发射.JPG", single / "仅此一张.jpg")
    single_before = snapshot(single)
    desktop.pick = lambda output=False: str(root)
    click(".buttons .primary")
    until("!!document.querySelector('.tile')")
    assert Path(desktop.catalog.state["path"]) == root and len(desktop.catalog.items) == 13
    click(".select-mode")
    click(".select-all")
    assert "已选 11 项" in text(".selection-count")
    click(".select-mode")
    click(".segments button:nth-child(2)")
    click('.periods [title="2025年3月"]')
    expect_count(".tile", 4)
    click(".back-page")
    assert count(".periods .group-card") > 1
    click(".segments button:last-child")
    click('[title="排序和筛选"]')
    click(".filter-options .pref-row:nth-child(5)")
    click(".apply-filter")
    expect_count(".tile", 2)
    assert count(".shot-controls") == 1
    click(".back-page")
    home()
    until("!!document.querySelector('[data-collection=burst]')")
    assert "1 组" in text("[data-collection=burst]")
    enter("burst")
    expect_count(".set-card", 1)
    click(".set-link")
    assert "相机连拍 · 3 张" in text(".duo-heading")
    key("Escape")
    click(".set-options button")
    expect_count(".set-card", 0)
    click(".sets-page .clean-row .mini")
    click(".set-options button")
    return_home()
    with connect(desktop.catalog.db) as db:
        assert db.execute("SELECT COUNT(*) FROM visual_v2").fetchone() == (0,)
    assert not desktop.clean.matcher.state
    click('.collection-line [title="固定完全重复"]')
    expect_count(".pin-deck [data-collection=exact]", 1)
    click('.collection-line [title="取消固定截屏"]')
    expect_count(".pin-deck [data-collection=screens]", 0)
    assert "2 项" in text(".collection-list [data-collection=screens]") and snapshot(root) == before
    click(".customize-button")
    click('[aria-label="上移完全重复"]')
    click('[aria-label="上移最近的日子"]')
    shot("25-custom")
    click(".custom-buttons .primary")
    click(".part-folders h2 button")
    assert not count(".part-folders .cover-row")
    layout = desktop.catalog.layout()
    assert layout["pinned"] == ["live", "near", "favorite", "exact", "trash"]
    assert layout["sections"] == ["pinned", "albums", "places", "media", "days", "more", "folders"]
    assert layout["collapsed"] == ["folders"]
    key("F5")
    until("!!document.querySelector('.tile')")
    home()
    until("!!document.querySelector('.pin-deck [data-collection=exact]')")
    assert not count(".part-folders .cover-row") and not count(".pin-deck [data-collection=screens]")
    click(".part-folders h2 button")
    shot("26-layout")
    enter("screens")
    expect_count(".tile", 2)
    assert "2024-07" in text(".shot-label") and "2024-07-01" not in text(".shot-label")
    choose(".shot-controls select", "date")
    choose(".shot-controls input", "2024-07-22")
    expect_count(".tile", 0)
    choose(".shot-controls input", "2024-08-01")
    expect_count(".tile", 2)
    click(".shot-controls .segdark button:nth-child(2)")
    expect_count(".tile", 0)
    choose(".shot-controls select", "all")
    expect_count(".tile", 2)
    click(".select-mode")
    key("a", True)
    assert "已选 0 项" in text(".selection-bar") and not count(".select-all")
    click(".select-mode")
    click(".tile")
    click(".quick-classify")
    until("!document.querySelector('.viewer')")
    expect_count(".tile", 1)
    click(".shot-controls .segdark button")
    expect_count(".tile", 3)
    key("f", True)
    choose(".searchfield input", "订单")
    expect_count(".tile", 2)
    click(".select-mode")
    click(".tile")
    click(".mark-favorite")
    until("!!document.querySelector('.shot-wall:not(.selecting)')")
    click(".tile")
    click(".quick-classify")
    until("!document.querySelector('.viewer')")
    expect_count(".tile", 1)
    click(".select-mode")
    click(".tile")
    click(".search-range button:nth-child(2)")
    assert "已选 0 项" in text(".selection-bar")
    expect_count(".tile", 2)
    choose(".searchfield input", "截屏")
    expect_count(".tile", 2)
    click(".select-mode")
    click("[title=结束搜索]")
    return_home()
    assert "1 项" in text(".collection-list [data-collection=favorite]")
    assert "2 项" in text(".collection-list [data-collection=screens]")
    enter("favorite")
    expect_count(".tile", 1)
    click(".tile")
    key("i")
    click(".classification .pref-row")
    key("Escape")
    return_home()
    assert "3 项" in text(".collection-list [data-collection=screens]")
    enter("screens")
    click(".select-mode")
    click(".select-all")
    assert "1 项受保护" in text(".selection-bar")
    click(".selection-bar .danger-cta")
    assert "2 个项目" in text(".plan-count")
    click(".confirm-footer .secondary")
    click(".select-mode")
    return_home()
    ev("document.querySelector('.collections').scrollTop=10000")
    time.sleep(0.25)
    y = ev("document.querySelector('.collections').scrollTop")
    assert y > 0
    click('.part-folders [title="旅行"]')
    expect_count(".tile", 8)
    click(".search-btn")
    choose(".searchfield input", "极光")
    expect_count(".tile", 4)
    shot("27-scope")
    click(".search-range button:nth-child(2)")
    expect_count(".tile", 5)
    click(".search-range button")
    expect_count(".tile", 4)
    click(".select-mode")
    click(".tile")
    ev(
        "document.querySelectorAll('.tile')[3].dispatchEvent(new MouseEvent('click',{shiftKey:true,bubbles:true}))"
    )
    until("document.querySelector('.selection-count').textContent.includes('已选 4 项')")
    click(".compare-selected")
    assert "手动比较 · 4 张" in text(".duo-heading")
    key("Escape")
    click(".select-mode")
    click("[title=结束搜索]")
    return_home()
    assert abs(ev("document.querySelector('.collections').scrollTop") - y) < 2
    click('.part-days [title="2024年7月21日"]')
    expect_count(".tile", 3)
    return_home()
    enter("live")
    click(".select-mode")
    click(".tile")
    click(".selection-bar .danger-cta")
    assert "1 个项目" in text(".plan-count") and "3 个文件" in text(".plan-count")
    assert all(ext in text(".plan-list") for ext in ("HEIC", "MOV", "AAE"))
    click(".confirm-footer .danger-cta")
    until("!!document.querySelector('.undo-note')")
    assert not list((root / "旅行").glob("花开.*"))
    click(".undo-note button")
    click(".confirm-footer .primary")
    until("!!document.querySelector('.tile') && !document.querySelector('.working-modal')")
    assert snapshot(root) == before
    desktop.pick = lambda output=False: str(single)
    click(".choose-source")
    expect_count(".tile", 1)
    assert Path(desktop.catalog.state["path"]) == single
    click(".select-mode")
    click(".tile")
    click(".selection-bar .danger-cta")
    click(".confirm-footer .danger-cta")
    until("!!document.querySelector('.to-bin')")
    assert not desktop.catalog.items
    key("F5")
    until("!!document.querySelector('.to-bin')")
    home()
    enter("near")
    click(".match-run")
    until("document.querySelector('.match-run')?.innerText.includes('重新查找')")
    return_home()
    assert "0 组" in text(".collection-list [data-collection=near]")
    assert "开始查找" in text(".collection-list [data-collection=exact]")
    enter("trash")
    expect_count(".basket-row", 1)
    click(".basket-row .mini")
    click(".confirm-footer .primary")
    expect_count(".basket-row", 0)
    return_home()
    assert snapshot(single) == single_before
    assert snapshot(root) == before
    print(
        "PASS burst with zero analysis, customization across reload, correction, month, selection protection, local/global search, return position, Live+AAE, empty library restore.",
        flush=True,
    )
