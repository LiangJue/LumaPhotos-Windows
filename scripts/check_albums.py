"""Real WebView2 multi-source and album workflows, never pointed at the user's data."""

import json
import shutil
import time
from pathlib import Path

from app.media import run
from scripts.check_collections import helpers, snapshot


def sample_sources(home):
    names = [
        ("花开.HEIC", "花开.MOV", "午后的咖啡.JPG", "切尔西.JPG"),
        ("发射.JPG", "南极光.HEIC", "南极光.MOV", "深空.JPG"),
        ("入夜.HEIC", "入夜.MOV", "宇航员.JPG"),
        ("花开时分_2.JPG", "极光_3.JPG", "夜幕_1.JPG"),
    ]
    roots = []
    for year, files in enumerate(names, 2023):
        root = home / f"iPhone_{year}"
        root.mkdir()
        roots.append(root)
        for name in files:
            media = Path("demo") / name
            if not media.exists():
                media = Path("practice") / name
            shutil.copy2(media, root / name)
    (roots[0] / "花开.AAE").write_bytes(b"test edits")
    run(
        [
            "-i",
            Path("demo/入夜.MOV"),
            "-map",
            "0:v",
            "-map_metadata",
            "-1",
            "-c",
            "copy",
            roots[2] / "冬日.mp4",
        ]
    )
    return roots


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, expect_count, choose, home, _enter, _return_home, cards = helpers(ev, click, until)
    lib = desktop.catalog
    parent = lib.home / "媒体样本"
    parent.mkdir()
    roots = sample_sources(parent)
    original = snapshot(parent)
    picked = [roots, [roots[0]]]

    def dialog(*args, **kw):
        assert kw["allow_multiple"] and not win.native.InvokeRequired
        return tuple(map(str, picked.pop(0)))

    win.create_file_dialog = dialog

    def nodes():
        return lib.albums.snapshot(lib.counter)["albums"]

    def album(name):
        return next(n for n in nodes() if n["name"] == name)

    def title(name):
        until("document.querySelector('.title-box h1')?.innerText===" + json.dumps(name))

    def form(name):
        until("!!document.querySelector('.album-input')")
        choose(".album-input", name)
        click(".album-submit")
        until("!document.querySelector('.album-panel')")

    def tile(name):
        return '[data-key="' + byname[name] + '"] .tile'

    def card(name):
        click('.album-link[title="' + name + '"]')
        title(name)

    def all_fit():
        assert ev(
            "Array.from(document.querySelectorAll('.library-top,.album-bar,.source-bar,.selection-bar,.root-chips,.adding-bar')).every(el=>el.scrollWidth<=el.clientWidth+1 || el.matches('.root-chips'))"
        )

    def settle():
        until("!document.querySelector('.toast')")

    click(".buttons .primary")
    until("!!document.querySelector('.source-bar')")
    assert len(lib.state["sources"]) == 4 and len(lib.items) == 12 and not lib.state["demo"]
    byname = {a["name"]: a["id"] for a in lib.items.values()}
    assert len(byname) == 12
    expect_count(".tile", 12)
    all_fit()
    state()
    shot("30-unified")
    click(".source")
    expect_count(".root-row", 4)
    shot("31-sources")
    click(".source-panel .modal-title button")
    click(".root-chips button:nth-child(2)")
    title("iPhone_2023")
    expect_count(".tile", 3)
    click(".root-chips button")
    title("图库")
    click(".select-mode")
    for name in ("花开.HEIC", "发射.JPG", "入夜.HEIC", "极光_3.JPG", "冬日.mp4"):
        click(tile(name))
    all_fit()
    click(".add-album")
    click(".new-from-selection")
    form("四季")
    assert len(album("四季")["ids"]) == 5
    assert snapshot(parent) == original
    click(tile("花开.HEIC"))
    click(".viewer-add")
    assert ev("document.querySelector('.album-destination').disabled")
    click(".new-from-selection")
    form("实况精选")
    key("Escape")
    assert len(album("实况精选")["ids"]) == 1
    home()
    click(".part-albums .create-folder")
    form("旅行")
    title("旅行")
    click(".folder-bar .create-album")
    form("雨后")
    title("雨后")
    click(".album-bar .add-members")
    expect_count(".tile", 12)
    click(".root-chips button:nth-child(3)")
    expect_count(".tile", 3)
    click(tile("南极光.HEIC"))
    click(".add-confirm")
    title("雨后")
    assert len(album("雨后")["ids"]) == 1 and album("雨后")["parent"] == album("旅行")["id"]
    click(".album-tools")
    click(".album-panel .pref-row:first-child")
    form("夜空")
    title("夜空")
    home()
    settle()
    shot("32-albums")
    card("四季")
    assert set(cards()) == set(album("四季")["ids"])
    click(".album-exact")
    assert "四季" in text(".scope-note")
    click(".match-run")
    until("document.querySelector('.match-run')?.innerText.includes('重新查找')")
    assert not desktop.clean.matcher.results and desktop.clean.album_matcher.album == album("四季")["id"]
    assert len(desktop.clean.album_matcher.current_items()) == 5
    click(".back-page")
    title("四季")
    click(".album-near")
    assert "四季" in text(".scope-note")
    click(".match-run")
    until("document.querySelector('.match-run')?.innerText.includes('重新查找')")
    assert not desktop.clean.matcher.results
    click(".back-page")
    title("四季")
    click(".select-mode")
    click(tile("极光_3.JPG"))
    click(".album-cover")
    assert album("四季")["cover"] == byname["极光_3.JPG"]
    choose(".album-bar select", "oldest")
    assert [lib.fetch(k)["date"] for k in cards()] == sorted(lib.fetch(k)["date"] for k in cards())
    choose(".album-bar select", "manual")
    before = cards()
    ev("""(()=>{const t=document.querySelectorAll('.tile'),dt=new DataTransfer();
      t[0].dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:dt}));
      t[2].dispatchEvent(new DragEvent('dragover',{bubbles:true,dataTransfer:dt}));
      t[2].dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}))})()""")
    time.sleep(0.4)
    assert cards() == [before[1], before[2], before[0], *before[3:]], cards()
    click(".select-mode")
    click(".tile")
    click('[title="后移一位"]')
    assert cards()[1] == before[1]
    click(".select-mode")
    ordered = cards()
    settle()
    shot("33-inside")
    click(".search-btn")
    choose(".searchfield input", "极光")
    expect_count(".tile", 1)
    click(".search-range button:nth-child(2)")
    expect_count(".tile", 2)
    click("[title=结束搜索]")
    assert cards() == ordered
    click(".select-mode")
    click(tile("冬日.mp4"))
    assert ev("document.querySelector('.compare-selected').disabled")
    key("Delete")
    assert count(".album-confirm") == 1 and not count(".confirm-plan")
    click(".album-confirm")
    assert len(album("四季")["ids"]) == 4 and snapshot(parent) == original
    click(".select-mode")
    click(tile("花开.HEIC"))
    click(tile("发射.JPG"))
    all_fit()
    click(".compare-selected")
    assert "手动比较 · 2 张" in text(".duo-heading")
    key("Escape")
    click(".trash-members")
    until("!!document.querySelector('.confirm-plan')")
    assert "2 个项目" in text(".plan-count") and "4 个文件" in text(".plan-count")
    assert "实况精选" in text(".affected-albums") and "四季" in text(".affected-albums")
    assert all(
        label in text(".plan-list") for label in ("iPhone_2023", "iPhone_2024", "花开.MOV", "花开.AAE")
    )
    shot("34-affected")
    click(".confirm-footer .danger-cta")
    until("!!document.querySelector('.undo-note')")
    expect_count(".tile", 2)
    assert album("实况精选")["trashed"] == 1
    assert all((r / ".luma-trash").is_dir() for r in roots[:2])
    click(".undo-note button")
    click(".confirm-footer .primary")
    until("!document.querySelector('.working-modal') && document.querySelectorAll('.tile').length===4")
    assert album("实况精选")["trashed"] == 0 and snapshot(parent) == original
    order = cards()
    time.sleep(0.5)
    click(".source")
    click(".source-options [data-action=home]")
    until("!!document.querySelector('.welcome')")
    assert "统一图库" in text(".recent-line")
    click(".recent-line button:first-child")
    title("四季")
    expect_count(".tile", 4)
    assert cards() == order and lib.state["read"] == 0
    home()
    card("旅行")
    card("夜空")
    assert cards() == [byname["南极光.HEIC"]]
    click(".album-tools")
    click(".album-panel .pref-row:nth-child(2)")
    choose(".album-field select", "")
    click(".album-submit")
    assert album("夜空")["parent"] == ""
    home()
    card("旅行")
    click(".album-tools")
    click(".album-panel .pref-row:last-child")
    click(".album-confirm")
    until("!!document.querySelector('.collections')")
    assert all(a["name"] != "旅行" for a in nodes()) and len(nodes()) == 3
    card("四季")
    click(".album-tools")
    click(".album-panel .pref-row:last-child")
    click(".album-confirm")
    until("!!document.querySelector('.collections')")
    assert len(nodes()) == 2 and len(album("实况精选")["ids"]) == 1
    click(".source")
    click(".drop-root")
    click(".confirm-drop")
    until("document.querySelectorAll('.root-chips button').length===4")
    assert len(lib.items) == 9 and album("实况精选")["missing"] == 1
    click(".source")
    click(".add-source")
    until("document.querySelectorAll('.root-chips button').length===5")
    assert len(lib.items) == 12 and len(album("实况精选")["ids"]) == 1
    offline = parent / "断开模拟"
    assert (
        roots[0].resolve().parent == parent.resolve()
        and offline.resolve().parent == parent.resolve()
        and not offline.exists()
    )
    roots[0].rename(offline)
    key("F5")
    until("!!document.querySelector('.availability')")
    assert len(lib.items) == 9 and album("实况精选")["missing"] == 1
    assert (
        offline.resolve().parent == parent.resolve()
        and roots[0].resolve().parent == parent.resolve()
        and not roots[0].exists()
    )
    offline.rename(roots[0])
    ev("window.dispatchEvent(new Event('focus'))")
    until("document.querySelector('.availability')?.textContent.includes('重新连接')")
    click(".availability button:last-child")
    until("!document.querySelector('.availability') && document.querySelectorAll('.tile').length===12")
    assert len(album("实况精选")["ids"]) == 1
    assert snapshot(parent) == original and not picked
    print(
        "PASS 4 sources, 2 albums per Live, folders, add, move, rename, drag, search, reference deletion, cross-source recovery, position and reattach",
        flush=True,
    )
