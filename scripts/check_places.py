"""Exercise the built offline map in a dedicated WebView2 private profile."""

import time

from app.db import connect
from scripts.check_collections import helpers, snapshot
from scripts.place_samples import fixture, generate, repeat_visits


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, expect, choose, home, enter, _, cards = helpers(ev, click, until)
    lib = desktop.catalog

    def organize(action):
        if not count(".trip-tools"):
            click(".trip-organize")
        click(action)

    def board():
        until("!!document.querySelector('.atlas-canvas.leaflet-container')")
        until(
            "!!document.querySelector('.leaflet-tile-loaded') && !!document.querySelector('.atlas-label')", 20
        )
        assert not count(".atlas-error")
        assert ev(
            "Array.from(document.querySelectorAll('.geo-bar,.geo-rail,.geo-rail-content,.library-top,.places,.journey-toolbar')).every(x=>x.scrollWidth<=x.clientWidth+1)"
        )

    def level():
        return int(ev("document.querySelector('.atlas-canvas').dataset.level"))

    def capture():
        return ev("Array.from(document.querySelectorAll('.atlas-pin'),p=>[p.style.left,p.style.top,p.title])")

    def multiyear():
        click(".geo-bar .segdark button:nth-child(2)")
        expect(".journey-card", 3)
        choose(".geo-year", "2023")
        expect(".journey-card", 1)
        assert "2024年" in text(".journey-card")
        choose(".geo-year", "2024")
        expect(".journey-card", 1)
        click(".journey-card .trip-cover")
        expect(".tile", 3)
        expect(".trip-album-bar", 1)
        click(".trip-album-bar .mini")
        expect(".geo-stop", 3)
        click(".route-mode button:last-child")
        expect(".geo-stop", 2)

    # A demo is marked and never writes fabricated coordinates to the index.
    click(".buttons .secondary")
    until("!!document.querySelector('.demo-return')")
    click(".demo-return")
    until("!!document.querySelector('.tile')")
    home()
    shot("50-places")
    enter("map", ".place-cards")
    board()
    state()
    shot("51-map")
    assert "模拟地点" in text(".geo-demo")
    assert count(".atlas-pin") == 2, capture()
    start_level = level()
    click(".atlas-credit button")
    expect(".geo-dialog", 1)
    assert ev("""(()=>{const x=document.querySelector('.geo-dialog .modal-title button');
        const r=x.getBoundingClientRect();return x.contains(document.elementFromPoint(r.x+10,r.y+10))})()""")
    click(".geo-dialog .modal-title button")
    ev("""(()=>{const m=document.querySelector('.atlas-canvas');
       m.dispatchEvent(new WheelEvent('wheel',{deltaY:-180,clientX:240,clientY:360,bubbles:true,cancelable:true}))})()""")
    until(f"Number(document.querySelector('.atlas-canvas').dataset.level)>{start_level}")
    click('[title="显示全部地点"]')
    expect(".atlas-pin", 2)
    p0 = capture()
    ev("""(()=>{const m=document.querySelector('.atlas-canvas');
      const event=(name,x)=>new MouseEvent(name,{view:window,buttons:1,button:0,clientX:x,clientY:330,bubbles:true,cancelable:true});
      m.dispatchEvent(event('mousedown',285));
      m.dispatchEvent(event('mousemove',344));
      m.dispatchEvent(event('mouseup',344));})()""")
    time.sleep(0.35)
    assert p0 != capture(), capture()
    assert ev("""[...document.querySelectorAll('.atlas-pin')].every(p=>{
      const r=p.querySelector('.map-bubble').getBoundingClientRect();
      return document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('.atlas-pin')===p
    })""")
    click('[title="显示全部地点"]')
    click('.actions [title="固定地图"]')
    click('[title="放大地图"]')
    click('[title="显示全部地点"]')
    click('.atlas-pin[title*="济南"]')
    until("!!document.querySelector('.geo-grid')")
    assert level() >= 10
    before = capture(), level()
    until("!document.querySelector('.toast')")
    shot("52-city")
    click(".geo-grid button")
    until("document.querySelector('.viewer video')?.readyState >= 2", 15)
    key("Escape")
    until("!!document.querySelector('.geo-grid')")
    assert before == (capture(), level()), (before, capture(), level())
    click(".open-geo-photos")
    expect(".tile", 3)
    click(".back-page")
    until("!!document.querySelector('.geo-grid')")
    assert before == (capture(), level())
    click(".geo-bar .segdark button:nth-child(2)")
    expect(".journey-card", 1)
    shot("53-journeys")
    click(".journey-card .trip-cover")
    expect(".tile", 5)
    click(".tile")
    until("!!document.querySelector('.viewer .frame')")
    key("Escape")
    expect(".tile", 5)
    click(".back-page")
    click(".journey-card .trip-route")
    click(".route-mode button:last-child")
    expect(".geo-stop", 2)
    board()
    shot("54-journey")
    organize(".trip-rename")
    choose(".geo-fields input", "西海岸的一天")
    click(".trip-save")
    until("document.querySelector('.trip-name')?.innerText==='西海岸的一天'")
    organize(".trip-album")
    click(".trip-save")
    expect(".trip-editor", 0)
    row = lib.albums.snapshot(lib.counter)["albums"][0]
    assert row["name"] == "西海岸的一天" and row["order"] == "manual" and len(row["ids"]) == 5
    organize(".trip-split")
    click(".geo-picker button:nth-child(2)")
    choose(".geo-fields input", "早晨")
    choose(".geo-fields label:nth-child(2) input", "下午")
    until("!document.querySelector('.toast')")
    shot("55-split")
    click(".trip-save")
    until("document.querySelector('.trip-name')?.innerText==='早晨'")
    organize(".trip-merge")
    choose(".geo-pick-top input", "下午")
    expect(".geo-merge-list button", 1)
    click(".geo-merge-list button")
    choose(".geo-fields input", "合并测试")
    click(".trip-save")
    until("document.querySelector('.trip-name')?.innerText==='合并测试'")
    assert "5 项" in text(".geo-rail-content")
    organize(".trip-reset")
    click(".trip-save")
    expect(".journey-card", 1)
    assert all(t["auto"] for t in lib.places.snapshot(lib.counter)["trips"])
    home()
    expect(".pin-deck [data-collection=map]", 1)
    with connect(lib.db) as db:
        assert db.execute("SELECT COUNT(*) FROM places_v1").fetchone() == (0,)

    # Test four *invented* sources, cross-year, repeated cities, no date and no GPS.
    parent = lib.home / "坐标样本"
    roots = generate(parent)
    original = snapshot(parent)
    desktop.pick = lambda output=False: list(map(str, roots))
    click(".choose-source")
    until("!!document.querySelector('.tile') && !!document.querySelector('.source-bar')")
    # A single point can be checked without starting any library indexing.
    click(".tile[aria-label*=旅行6]")
    click('.viewer-top [title^="信息"]')
    click(".photo-map-link")
    expect(".photo-map .atlas-pin", 1)
    board()
    until("!document.querySelector('.toast')")
    shot("56-photo-map")
    click(".photo-map .modal-title button")
    click(".info-modal .modal-title button")
    key("Escape")
    assert not lib.places.snapshot(lib.counter)["checked"]
    home()
    enter("map", ".pin-deck")
    board()
    assert not count(".geo-sample,.partial-places")
    until("document.querySelector('.summary')?.innerText.includes('8 项有定位')")
    click('[title="显示全部地点"]')
    shot("57-indexed")
    assert lib.places.snapshot(lib.counter)["checked"] == 9
    choose(".geo-year", "unknown")
    expect(".atlas-pin", 1)
    assert "1 项" in text(".geo-rail")
    choose(".geo-year", "")
    choose(".geo-search input", "jinan")
    expect(".place-result", 1)
    click(".place-result")
    expect(".geo-grid .geo-print", 4)
    assert count(".geo-rail .place-result") == 2
    shot("58-repeat")
    click(".geo-search button")
    click(".geo-bar .segdark button:nth-child(2)")
    expect(".journey-card", 3)
    click(".trip-preferences")
    click(".home-heading .segdark button:last-child")
    choose(".home-selector .geo-search input", "济南")
    until("document.querySelector('.home-option strong')?.innerText==='济南'")
    click(".home-option")
    click(".apply-travel")
    expect(".journey-card", 1)
    assert "济南" not in text(".journeys-page")
    click(".trip-route")
    organize(".trip-hide")
    click(".trip-save")
    expect(".journey-card", 0)
    click(".trip-preferences")
    click(".home-heading .segdark button:first-child")
    click(".travel-settings .geo-check input")
    click(".apply-travel")
    expect(".journey-card", 3)
    multiyear()
    shot("59-newyear")
    click(".day-toggle button:last-child")
    expect(".trip-day", 2)
    click(".trip-day .geo-link")
    expect(".tile", 1)
    click(".back-page")
    expect(".trip-day", 2)
    click(".day-toggle button")
    organize(".trip-add")
    click(".geo-check input")
    expect(".geo-picker button", 1)
    click(".geo-picker button")
    click(".trip-save")
    until("document.querySelector('.geo-stops')?.innerText.includes('未标在地图上')")
    assert "4 项" in text(".geo-rail-content")
    click(".open-geo-photos")
    expect(".tile", 4)
    assert len(cards()) == 4
    click(".select-mode")
    click(".tile")
    click(".selection-bar .danger-cta")
    expect(".affected-journeys", 1)
    assert "济南" in text(".affected-journeys")
    click(".confirm-footer .danger-cta")
    until("!!document.querySelector('.undo-note')")
    expect(".tile", 3)
    assert len(lib.places.snapshot(lib.counter)["points"]) == 7
    click(".undo-note button")
    expect(".affected-journeys", 1)
    click(".confirm-footer .primary")
    expect(".tile", 4)
    assert len(lib.places.snapshot(lib.counter)["points"]) == 8 and original == snapshot(parent)
    click(".back-page")
    organize(".trip-remove")
    click(".geo-picker button:nth-child(4)")
    click(".trip-save")
    until("document.querySelector('.geo-rail-content')?.innerText.includes('3 项')")
    click(".geo-manage")
    until("!document.querySelector('.toast')")
    shot("60-manage")
    click(".geo-index .geo-total:nth-child(2)")
    expect(".tile", 1)
    click(".back-page")
    click(".geo-manage")
    click(".geo-clear")
    click(".geo-clear-confirm")
    until("!document.querySelector('.geo-dialog')")
    result = lib.places.snapshot(lib.counter)
    assert not result["points"] and not result["checked"] and len(result["trips"]) == 1
    click(".geo-manage")
    click(".geo-clear")
    click(".geo-check input")
    click(".geo-clear-confirm")
    until("!document.querySelector('.geo-dialog')")
    assert not lib.places.snapshot(lib.counter)["trips"]
    # A personal journey can be created from scratch without any GPS indexing.
    click(".trip-new")
    choose(".geo-fields input", "仅作整理")
    click(".geo-picker button")
    click(".geo-picker button:nth-child(2)")
    click(".trip-save")
    until("document.querySelector('.trip-name')?.innerText==='仅作整理'")
    assert not count(".atlas-pin") and not lib.places.snapshot(lib.counter)["checked"]
    organize(".trip-reset")
    click(".trip-save")
    expect(".trip-editor", 0)
    assert original == snapshot(parent)
    # The two points touch opposite edges of the conventional world map.
    # They must fit together and must not be projected through Europe.
    islands = lib.home / "跨日界线"
    islands.mkdir()
    fixture(islands / "west.jpg", "2025:12:31 23:00:00", (-17, -179.89))
    fixture(islands / "east.jpg", "2026:01:01 08:30:00", (-17, 179.89))
    desktop.pick = lambda output=False: str(islands)
    click(".choose-source")
    expect(".tile", 2)
    home()
    enter("map", ".pin-deck")
    expect(".geo-remaining", 1)
    assert not lib.places.active and not lib.places.snapshot(lib.counter)["checked"]
    click(".geo-remaining")
    expect(".atlas-pin", 2)
    assert level() >= 9, level()
    assert not count(".atlas-error")
    click(".geo-bar .segdark button:nth-child(2)")
    expect(".journey-card", 1)
    assert "2025年" in text(".journey-card") and "2026年" in text(".journey-card")
    # Start a complete scan via Trips itself. No suggestions from a partial
    # timeline. A trip card goes to the photos and the map retains local counts.
    from app import places

    folder = repeat_visits(lib.home / "常住地模拟")
    raw = places.read_point

    def delayed(item):
        time.sleep(0.035)
        return raw(item)

    places.read_point = delayed
    desktop.pick = lambda output=False: str(folder)
    click(".choose-source")
    until("!!document.querySelector('.tile')")
    home()
    enter("trips", ".place-cards")
    until("!!document.querySelector('.geo-pause')")
    assert not count(".journey-card") and lib.places.work["total"] == 180
    click(".geo-pause")
    expect(".geo-resume", 1)
    assert not count(".journey-card")
    click(".geo-resume")
    # Two distant cities within the same two calendar days are now two trips.
    expect(".journey-card", 7)
    assert "东京之旅" in text(".journey-deck") and "京都一日" in text(".journey-deck")
    places.read_point = raw
    assert "济南" not in text(".journey-deck")
    assert "已自动排除常住地" in text(".journey-toolbar")
    assert "青岛" in text(".journey-deck")
    assert ev(
        "Array.from(document.querySelectorAll('.geo-bar,.journey-toolbar,.trip-facts,.trip-cover')).every(el=>el.scrollWidth<=el.clientWidth+2)"
    )
    shot("63-outings")
    # Verify the user's wide-screen layout in our isolated gallery.
    import json

    from System import Action

    def viewport(width, height):
        result = []

        def apply():
            result.append(
                win.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                    "Emulation.setDeviceMetricsOverride",
                    json.dumps({"width": width, "height": height, "mobile": False, "deviceScaleFactor": 1}),
                )
            )

        win.native.Invoke(Action(apply))
        result[0].Wait(4000)
        until(f"innerWidth==={width} && innerHeight==={height}")

    w, h = ev("[innerWidth,innerHeight]")
    viewport(2559, 1360)
    until(
        "document.querySelector('.journey-card:nth-child(6)').getBoundingClientRect().top===document.querySelector('.journey-card').getBoundingClientRect().top"
    )
    assert ev("""[...document.querySelectorAll('.journey-card .trip-cover')].every(el=>{
        const r=el.getBoundingClientRect()
        return el.contains(document.elementFromPoint(r.x+12,r.y+r.height/2))
    })""")
    shot("66-trips-wide")
    viewport(w, h)
    click(".trip-preferences")
    until("document.querySelector('.home-detected')?.innerText.includes('济南')")
    shot("64-travel-settings")
    click(".home-heading button:last-child")
    choose(".home-selector .geo-search input", "vancouver")
    until("!!document.querySelector('.home-option')")
    assert "加拿大" in text(".home-options")
    assert ev("""(()=>{const el=document.querySelector('.apply-travel'), r=el.getBoundingClientRect();
       return r.bottom<innerHeight && el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()""")
    shot("65-home-search")
    click(".travel-settings .modal-title button")
    click(".journey-card .trip-cover")
    expect(".trip-album-bar", 1)
    assert "24 个项目" in text(".summary")
    click(".back-page")
    click(".geo-bar .segdark button:first-child")
    expect(".city-scope", 1)
    choose(".geo-search input", "济南")
    expect(".place-result", 1)
    assert "36 项" in text(".place-result")
    click(".place-result")
    assert "36 项" in text(".geo-rail")
    assert not count(".geo-rail .place-result")
    assert ev(
        "performance.getEntriesByType('resource').every(r=>new URL(r.name,location.href).origin===location.origin||r.name.startsWith('data:')||r.name.startsWith('blob:'))"
    )
    print("PASS places and journeys (isolated)", flush=True)
