"""Hidden WebView checks using only public sample photos and simulated places."""

from scripts.check_collections import helpers, snapshot
from scripts.destination_samples import prepare


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, expect, choose, home, enter, _, cards = helpers(ev, click, until)
    lib = desktop.catalog

    def organize(action):
        if not count(".trip-tools"):
            click(".trip-organize")
        click(action)

    folder = prepare(lib.home / "行程样片")
    before = snapshot(folder)
    desktop.pick = lambda output=False: str(folder)

    def stable():
        until("!document.querySelector('.toast')")
        assert ev(
            """[...document.querySelectorAll('.geo-bar,.trip-album-bar,.trip-parts,.trip-facts,.geo-rail-content,.day-toggle,.transit-editor,.transit-option')].every(el=>el.scrollWidth<=el.clientWidth+2)"""
        )

    click(".buttons .primary")
    until("!!document.querySelector('.tile')")
    home()
    enter("trips", ".place-cards")
    expect(".journey-card", 7)
    stable()
    assert "周村" not in text(".journey-deck") and "兖州" not in text(".journey-deck")
    shot("70-destinations")
    click(".journey-card .trip-cover")
    expect(".trip-parts", 1)
    expect(".tile", 6)
    stable()
    shot("71-stays")
    click('.trip-parts [data-part="transit"]')
    expect(".tile", 1)
    assert lib.items[cards()[0]]["name"] == "shore6.jpg"
    click(".tile")
    click('.viewer-top [title^="信息"]')
    expect(".capture-city", 1)
    assert "淄博" in text(".capture-city") and "周村区" in text(".capture-city")
    click(".info-modal .modal-title button")
    key("Escape")
    click('.trip-parts [data-part="all"]')
    expect(".tile", 7)
    click(".trip-album-bar .mini")
    expect(".geo-stop", 4)
    assert "崂山区" in text('[data-stop="3"]')
    assert "香港中路街道" in text('[data-stop="2"]') and "香港中路街道" in text('[data-stop="4"]')
    click(".route-mode button:last-child")
    expect(".geo-stop", 1)
    assert text(".trip-name") == "青岛之旅"
    assert "青岛" in text(".geo-stop") and "崂山区" in text(".stop-areas")
    assert ev("[...document.querySelectorAll('.atlas-pin')].every(p=>p.title.includes('青岛'))")
    stable()
    shot("72-journey-city")
    click(".show-transit")
    expect(".transit-list .transit-row", 1)
    assert "周村区" in text(".transit-row")
    assert not count(".geo-stop")
    stable()
    shot("73-on-the-way")
    click(".transit-row .geo-print")
    until("!!document.querySelector('.viewer .frame')")
    key("Escape")
    expect(".transit-row", 1)
    organize(".trip-album")
    click(".trip-editor .geo-check input")
    click(".trip-save")
    expect(".trip-editor", 0)
    saved = lib.albums.snapshot(lib.counter)["albums"]
    assert len(saved) == 1 and len(saved[0]["ids"]) == 6
    organize(".trip-classify")
    expect(".transit-option", 5)
    stable()
    shot("74-correct")
    click(".transit-option:nth-child(5) .place-result")
    expect(".transit-editor .geo-print", 1)
    click(".transit-editor .geo-print")
    click(".save-transit")
    expect(".geo-stop", 5)
    assert not count(".show-transit") and "淄博" in text(".trip-name")
    organize(".trip-classify")
    click(".transit-option:nth-child(5) .segdark button:last-child")
    click(".save-transit")
    expect(".geo-stop", 4)
    assert text(".trip-name") == "青岛之旅"
    click(".back-page")
    expect(".journey-card", 7)
    click(".journey-card:nth-child(2) .trip-route")
    expect(".geo-stop", 2)
    assert "京都" in text(".trip-name") and "临沂" not in text(".geo-stops")
    click(".show-transit")
    expect(".transit-row", 2)
    assert "临沂" in text(".transit-list") and "转乘" in text(".transit-list")
    stable()
    shot("75-flight")
    click(".back-page")
    click(".journey-card:last-child .trip-route")
    expect(".geo-stop", 4)
    stable()
    shot("76-bay")
    click(".back-page")
    click(".geo-bar .segdark button:first-child")
    expect(".city-scope", 1)
    choose(".geo-search input", "青岛")
    expect(".place-result", 1)
    assert "9 项" in text(".place-result")
    choose(".geo-search input", "沙子口")
    expect(".place-result", 1)
    assert "1 项" in text(".place-result")
    choose(".geo-search input", "周村")
    expect(".place-result", 1)
    assert "淄博" in text(".place-result")
    click(".place-result")
    expect(".geo-grid .geo-print", 1)
    assert not count(".geo-rail .place-result")
    assert snapshot(folder) == before
    assert ev(
        "performance.getEntriesByType('resource').every(r=>new URL(r.name,location.href).origin===location.origin||r.name.startsWith('data:')||r.name.startsWith('blob:'))"
    )
    print(
        "PASS destinations, transit, 3 regions, stop correction, photo places, district search, independent album and file hashes",
        flush=True,
    )
