"""Exercise chronological playback on public city-centre fixtures in an isolated WebView."""

import json
import time
from datetime import datetime, timedelta

from scripts.check_collections import helpers, snapshot
from scripts.destination_samples import LOCATIONS
from scripts.place_samples import fixture


def prepare(folder):
    folder.mkdir()
    pictures = ["入夜.HEIC", "午后的咖啡.JPG", "花开.HEIC", "南极光.HEIC", "深空.JPG", "切尔西.JPG"]
    start = datetime(2024, 5, 1, 9)

    def add(name, when, loc, picture=""):
        fixture(folder / (name + ".jpg"), when.strftime("%Y:%m:%d %H:%M:%S"), LOCATIONS[loc], picture)

    for i in range(28):
        add(f"day{i}", start - timedelta(days=120 - 4 * i), "base")
    for i in range(67):
        add(f"many{i:02}", start + timedelta(hours=i), "coast" if i % 2 == 0 else "harbour")
    add("return", start + timedelta(days=7), "base")
    start = datetime(2024, 12, 31, 8, 30)
    for index, (loc, hour, n) in enumerate(
        [
            ("coast", 0, 8),
            ("harbour", 4, 6),
            ("coast", 8, 5),
            ("station", 25, 3),
            ("rail", 27, 1),
        ]
    ):
        for j in range(n):
            # Reverse file names to ensure date order is independent of directory order.
            add(
                f"daytrip{index}{n - j}",
                start + timedelta(hours=hour, minutes=7 * j),
                loc,
                pictures[(index + j) % len(pictures)],
            )
    add("end", start + timedelta(hours=28), "base")
    fixture(folder / "withouttime.jpg", coord=LOCATIONS["harbour"], sample=pictures[2])
    return folder


def exercise(win, desktop, ev, click, shot, key, until, state):
    from System import Action

    text, count, expect, choose, home, enter, _, cards = helpers(ev, click, until)
    lib = desktop.catalog
    folder = prepare(lib.home / "海边样片")
    before = snapshot(folder)
    desktop.pick = lambda output=False: str(folder)

    def viewport(w, h):
        result = []

        def apply():
            result.append(
                win.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                    "Emulation.setDeviceMetricsOverride",
                    json.dumps({"width": w, "height": h, "mobile": False, "deviceScaleFactor": 1}),
                )
            )

        win.native.Invoke(Action(apply))
        result[0].Wait(4000)
        until(f"innerWidth==={w} && innerHeight==={h}")

    def stable():
        until(
            "!document.querySelector('.toast,.atlas-error') && !!document.querySelector('.leaflet-tile-loaded')"
        )
        assert ev(
            """[...document.querySelectorAll('.geo-rail-content,.route-toolbar,.geo-stop,.geo-stop-head,.stop-photos,.day-toggle')].every(el=>el.scrollWidth<=el.clientWidth+2)"""
        )

    def current(n):
        until(f"document.querySelector('.geo-stop.active')?.dataset.stop === '{n}'")
        until("!!document.querySelector('.atlas-pin.lit')")
        assert ev("""(()=>{const el=document.querySelector('.geo-stop.active .geo-stop-head');
           const r=el.getBoundingClientRect();
           return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()"""), n

    click(".buttons .primary")
    until("!!document.querySelector('.tile')")
    home()
    enter("trips", ".place-cards")
    expect(".journey-card", 2)
    choose(".journey-toolbar input", "市南区")
    expect(".journey-card", 2)
    choose(".journey-toolbar input", "李哥庄镇")
    expect(".journey-card", 1)
    choose(".journey-toolbar input", "")
    expect(".journey-card", 2)
    assert "4 个停留点" in text(".trip-route")
    click(".journey-card .trip-route")
    expect(".geo-stop", 4)
    stable()
    assert not count(".trip-tools")
    assert "2024年12月31日" in text(".route-date") and "2025年1月1日" in text(".geo-stops")
    assert "08:30 – 09:19" in text(".stop-photos")
    assert "沙子口街道" in text('[data-stop="2"]')
    assert [text(f'[data-stop="{i}"] strong') for i in [1, 3]] == ["青岛 · 市南区\n香港中路街道附近"] * 2
    assert "12-31 16:30" in text('[data-stop="3"] .stop-photos')
    assert "1 · 3" in text(".atlas-overlay")
    assert "周村" not in text(".geo-stops")
    shot("80-route")
    w, h = ev("[innerWidth,innerHeight]")
    viewport(2559, 1360)
    stable()
    shot("81-route-wide")
    viewport(w, h)

    def forward_position():
        return ev(
            "(()=>{ const r=document.querySelector('.route-step button:last-child').getBoundingClientRect();return [r.x,r.y] })()"
        )

    stable()
    start_button = forward_position()
    click(".route-step button:last-child")
    current(1)
    assert forward_position() == start_button
    click(".route-step button:last-child")
    current(2)
    assert forward_position() == start_button
    click(".route-step button:last-child")
    current(3)
    assert forward_position() == start_button
    click(".route-step button:first-child")
    current(2)
    click(".route-mode button:last-child")
    expect(".geo-stop", 1)
    current(1)
    click(".route-mode button:first-child")
    current(2)
    click(".route-all")
    expect(".geo-stop.active", 0)
    until("!!document.querySelector('.atlas-pin[title*=\"第 1 站\"]')")
    click('.atlas-pin[title*="第 1 站"]')
    current(1)
    click('.atlas-pin[title*="第 3 站"]')
    current(3)
    stable()
    shot("82-revisit")
    assert "第 1 站附近" in text(".geo-stop.active .revisit")
    click(".geo-stop.active .revisit")
    current(1)
    click('[data-stop="3"] .geo-stop-head')
    current(3)
    pos = ev("document.querySelector('.geo-rail-content').scrollTop")
    assert pos > 0
    click(".geo-stop.active .geo-grid button:nth-child(2)")
    until("!!document.querySelector('.viewer .frame')")
    key("Escape")
    expect(".geo-stop", 4)
    current(3)
    assert abs(ev("document.querySelector('.geo-rail-content').scrollTop") - pos) < 4
    click(".geo-stop.active .stop-photos")
    expect(".tile", 5)
    assert [lib.items[k]["name"] for k in cards()] == [f"daytrip2{i}.jpg" for i in (5, 4, 3, 2, 1)]
    click(".back-page")
    current(3)
    click(".geo-stop.active .geo-grid button:last-child")
    expect(".tile", 5)
    click(".back-page")
    current(3)
    click(".day-toggle button:nth-child(2)")
    expect(".trip-day", 2)
    click(".show-transit")
    expect(".transit-row", 1)
    assert "周村区" in text(".transit-list")
    click(".day-toggle button:first-child")
    expect(".geo-stop", 4)
    click(".trip-organize")
    expect(".trip-tools", 1)
    click(".trip-classify")
    expect(".transit-option", 5)
    click(".transit-option:nth-child(2) .segdark button:last-child")
    click(".save-transit")
    expect(".geo-stop", 2)
    assert "途中 7 项" in text(".trip-summary")
    click(".trip-organize")
    click(".trip-add")
    choose(".geo-pick-top input", "withouttime")
    expect(".geo-picker button", 1)
    click(".geo-picker button")
    click(".trip-save")
    expect(".route-unknown", 1)
    expect(".geo-stop", 2)
    assert "沙子口" in text(".route-unknown")
    click(".route-mode button:last-child")
    expect(".geo-stop", 1)
    assert "沙子口" not in text(".geo-stop")
    assert "拍摄时间未知" in text(".route-unknown")
    click(".route-unknown .geo-print")
    until("!!document.querySelector('.viewer .frame')")
    key("Escape")
    expect(".route-unknown", 1)
    click(".back-page")
    expect(".journey-card", 2)
    click(".journey-card:last-child .trip-route")
    expect(".geo-stop", 64)
    click('[data-stop="64"] .geo-stop-head')
    current(64)
    click(".route-step button:last-child")
    expect(".geo-stop", 3)
    current(65)
    click(".route-step button:first-child")
    expect(".geo-stop", 64)
    current(64)
    click(".route-mode button:last-child")
    expect(".geo-stop", 1)
    click(".route-mode button:first-child")
    current(64)
    stable()
    shot("83-many-stops")
    click('.geo-stops [title="下一页"]')
    current(65)
    click('.geo-stops [title="上一页"]')
    current(1)
    assert ev(
        "performance.getEntriesByType('resource').every(r=>new URL(r.name,location.href).origin===location.origin||r.name.startsWith('data:')||r.name.startsWith('blob:'))"
    )
    assert snapshot(folder) == before
    time.sleep(0.1)
    print(
        "PASS route chronology, district repeats, cross-year, thumb and station album, linked map, correction, 67 stops, no external requests or source changes",
        flush=True,
    )
