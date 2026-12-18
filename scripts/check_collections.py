"""End-to-end checks on a fresh, hidden WebView2 and an isolated practice copy."""

import hashlib
import json
import time
from pathlib import Path

from app.catalog import connect


def snapshot(folder):
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def helpers(ev, click, until):
    def text(css):
        return ev("document.querySelector(" + json.dumps(css) + ")?.innerText")

    def count(css):
        return ev("document.querySelectorAll(" + json.dumps(css) + ").length")

    def expect_count(css, n):
        until("document.querySelectorAll(" + json.dumps(css) + f").length==={n}")

    def choose(css, value):
        ev(
            "(()=>{const b=document.querySelector("
            + json.dumps(css)
            + ");const p=b instanceof HTMLSelectElement?HTMLSelectElement:HTMLInputElement;"
            "Object.getOwnPropertyDescriptor(p.prototype,'value').set.call(b,"
            + json.dumps(value)
            + ");b.dispatchEvent(new Event('input',{bubbles:true}));b.dispatchEvent(new Event('change',{bubbles:true}))})()"
        )
        time.sleep(0.2)

    def home():
        click(".nav-group button:nth-child(2)")
        until("!!document.querySelector('.collections')")

    def enter(name, section=".collection-list"):
        click(section + ' [data-collection="' + name + '"]')

    def return_home():
        click(".back-page")
        until("!!document.querySelector('.collections')")

    def cards():
        return ev("Array.from(document.querySelectorAll('.wall-cell'),c=>c.dataset.key)")

    return text, count, expect_count, choose, home, enter, return_home, cards


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, expect_count, choose, home, enter, return_home, cards = helpers(ev, click, until)
    click(".practice-link")
    until("!!document.querySelector('.collections')")
    root = Path(desktop.catalog.state["path"])
    assert desktop.catalog.state["practice"] and root.parent == desktop.catalog.home
    base = snapshot(root)
    assert len(base) == 26 and len(desktop.catalog.items) == 25
    assert count(".nav-group button") == 2 and not count(".clean-open")
    assert not desktop.clean.matcher.state and not desktop.clean.matcher.results
    with connect(desktop.catalog.db) as db:
        assert db.execute("SELECT COUNT(*) FROM visual_v2").fetchone() == (0,)
    assert "开始查找" in text('.collection-list [data-collection="near"]')
    assert "开始查找" in text('.collection-list [data-collection="exact"]')
    assert "8 项" in text('.pin-deck [data-collection="screens"]')
    state()
    shot("14-collections")
    enter("screens", ".pin-deck")
    expect_count(".tile", 8)
    assert not count(".tick") and not count(".selection-bar")
    pinned = cards()
    shot("15-screens")
    click(".tile")
    until("!!document.querySelector('.viewer .frame') && !document.querySelector('.loading-chip')")
    key("ArrowRight")
    key("Escape")
    assert cards() == pinned and not count(".selection-bar")
    assert snapshot(root) == base
    return_home()
    enter("screens")
    expect_count(".tile", 8)
    assert cards() == pinned and not count(".tick")
    click(".select-mode")
    click(".peek-tile")
    until("document.querySelector('.select-photo')?.disabled===false")
    key(" ")
    key("ArrowRight")
    until("document.querySelector('.select-photo')?.disabled===false")
    key(" ")
    assert "已选中" in text(".select-photo")
    shot("16-peek")
    key("Escape")
    assert "已选 2 项" in text(".selection-bar")
    choose(".shot-controls select", "90")
    assert "已选 0 项" in text(".selection-bar")
    click(".tile")
    click(".shot-controls .mini")
    assert "已选 0 项" in text(".selection-bar") and cards() == list(reversed(pinned))
    click(".shot-controls .mini")
    click(".tile")
    choose(".shot-controls select", "date")
    choose(".shot-controls input[type=date]", "2025-06-01")
    assert "已选 0 项" in text(".selection-bar")
    expect_count(".tile", 3)
    key("a", True)
    assert "已选 3 项" in text(".selection-bar")
    shot("16-selected")
    click(".selection-bar .danger-cta")
    assert snapshot(root) == base and "3 个项目" in text(".plan-count")
    shot("17-review")
    click(".spare-toggle")
    click(".confirm-footer .primary")
    until("document.querySelector('.plan-count')?.innerText.includes('2 个项目')")
    assert snapshot(root) == base
    click(".confirm-footer .secondary")
    assert snapshot(root) == base
    click(".selection-bar .danger-cta")
    click(".confirm-footer .danger-cta")
    until("!!document.querySelector('.undo-note')")
    assert len(desktop.catalog.items) == 22 and len(list(root.glob("*.png"))) == 5
    return_home()
    assert "5 项" in text('.pin-deck [data-collection="screens"]')
    assert "3 项" in text('.collection-list [data-collection="trash"]')
    enter("trash")
    expect_count(".basket-row", 3)
    shot("18-bin")
    click(".basket-tick")
    click(".clean-actions .red")
    assert ev("document.querySelector('.confirm-footer .danger-cta').disabled")
    choose(".purge-label input", "错误内容")
    assert ev("document.querySelector('.confirm-footer .danger-cta').disabled")
    click(".confirm-footer .secondary")
    click(".clean-row .text-button")
    click(".clean-actions .primary")
    click(".confirm-footer .primary")
    expect_count(".basket-row", 0)
    assert snapshot(root) == base and len(desktop.catalog.items) == 25
    return_home()
    assert "8 项" in text('.collection-list [data-collection="screens"]')
    enter("near")
    until("!document.querySelector('.toast')")
    shot("19-find")
    click(".clean-empty .primary")
    expect_count(".set-card", 3)
    assert "完全重复 2 组" in text(".exact-link")
    shot("20-groups")
    click(".set-card .set-link")
    expect_count(".duo-photo", 2)
    until("document.querySelector('.seen-status')?.innerText.includes('2 / 5')")
    assert ev("document.querySelector('.duo .danger-cta').disabled")
    shot("21-compare")
    key("2")
    click(".duo-photo:nth-child(2) .mini")
    assert "保留 2 张" in text(".duo .clean-actions")
    click(".zoom-links button:last-child")
    shot("22-choice")
    click(".duo .danger-cta")
    assert "3 个项目" in text(".plan-count")
    click(".confirm-footer .danger-cta")
    until("!!document.querySelector('.undo-note')")
    assert len(desktop.catalog.items) == 22
    expect_count(".set-card", 2)
    click(".sets-page .clean-row .mini")
    expect_count(".set-card", 1)
    assert "已选留" in text(".set-caption")
    click(".sets-page .clean-row .mini")
    click(".undo-note button")
    click(".confirm-footer .primary")
    until("!document.querySelector('.working-modal') && document.querySelectorAll('.set-card').length===3")
    assert snapshot(root) == base
    click(".set-card .set-options button")
    expect_count(".set-card", 2)
    click(".sets-page .clean-row .mini")
    expect_count(".set-card", 1)
    click(".set-card .set-options button")
    click(".sets-page .clean-row .mini")
    expect_count(".set-card", 3)
    click(".exact-link")
    expect_count(".set-card", 2)
    assert "查找全部" in text(".match-run")
    click(".match-run")
    until("document.querySelector('.match-run')?.innerText.includes('重新查找')")
    expect_count(".set-card", 2)
    shot("23-duplicates")
    click(".set-link")
    assert "完全相同" in text(".duo-heading")
    key("Escape")
    click(".back-page")
    expect_count(".set-card", 3)
    return_home()
    assert "2 组" in text('.collection-list [data-collection="exact"]')
    shot("23-found")
    click(".nav-group button")
    shot("24-gallery")
    click(".search-btn")
    choose(".searchfield input", "花开时分")
    expect_count(".tile", 5)
    click(".select-mode")
    click(".tile")
    click(".wall-cell:nth-child(2) .tile")
    click(".compare-selected")
    assert "手动比较 · 2 张" in text(".duo-header")
    key("Escape")
    assert "已选 2 项" in text(".selection-bar")
    choose(".searchfield input", "极光")
    assert "已选 0 项" in text(".selection-bar")
    key("Escape")
    click("[title=结束搜索]")
    home()
    assert snapshot(root) == base
    print(
        "PASS collections, browsing, selection, date reset, confirm, cancel, recovery, zoom, undo, skip, duplicate priority and scoped manual compare.",
        flush=True,
    )
