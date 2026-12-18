"""Optional large desktop QA using only generated thumbnails with mock GPS."""

import datetime as dt
import io
import os
import tempfile
import time
from pathlib import Path

import piexif
from PIL import Image

from app.db import connect
from scripts.check_collections import helpers
from scripts.place_samples import gps


def exercise(win, desktop, ev, click, shot, key, until, state):
    lib = desktop.catalog
    text, count, _, choose, home, enter, _, _ = helpers(ev, click, until)
    n = int(os.environ["QA_PLACE_VOLUME"])
    assert 2000 <= n <= 100000
    assert lib.home.parent == Path("work").resolve() and lib.home.name.startswith("qa-ui-")
    coords = [
        (36.66, 117.01),
        (36.07, 120.38),
        (48.42, -123.37),
        (49.28, -123.13),
        (43.65, -79.39),
        (31.23, 121.49),
        (48.86, 2.35),
        (39.90, 116.40),
    ]
    with tempfile.TemporaryDirectory(dir=lib.home, prefix="synthetic-map-") as temp:
        root = Path(temp).resolve()
        assert root.parent == lib.home and root.name.startswith("synthetic-map-")
        roots = [root / f"iPhone_{year}" for year in range(2023, 2027)]
        missing = 0
        start = time.perf_counter()
        for i in range(n):
            if i % 500 == 0:
                sub = roots[(i // 500) % 4] / f"索引样本_{i // 500:03}"
                sub.mkdir(parents=True)
            if i % 10 == 0:
                day = dt.datetime(2023, 1, 1, 9, 0) + dt.timedelta(
                    days=(i // 160) * 4, minutes=(i // 10 % 16) * 42
                )
                lat, lon = coords[(i // 80) % len(coords)]
                exif = {"Exif": {36867: day.strftime("%Y:%m:%d %H:%M:%S").encode()}}
                no_gps = (i // 10) % 7 == 0
                if not no_gps:
                    exif["GPS"] = gps(lat + (i % 500) * 0.00015, lon + (i % 300) * 0.00025)
                out = io.BytesIO()
                Image.new("RGB", (80, 54), (80, 112 + i % 90, 94 + i % 120)).save(
                    out, format="JPEG", exif=piexif.dump(exif)
                )
                raw = out.getvalue()
            missing += int(no_gps)
            (sub / f"样本_{i:05}.jpg").write_bytes(raw)
        print("generated", n, "in", round(time.perf_counter() - start, 2), "s", flush=True)
        desktop.pick = lambda: list(map(str, roots))
        start = time.perf_counter()
        click(".buttons .primary")
        until("!!document.querySelector('.gallery:not(.index-browser) .tile img')", 240)
        print("cold gallery ready", round(time.perf_counter() - start, 2), "s", flush=True)
        assert len(lib.items) == n
        with connect(lib.db) as db:
            assert db.execute("SELECT COUNT(*) FROM places_v1").fetchone() == (0,)
        home()
        start = time.perf_counter()
        enter("map", ".place-cards")
        until("!!document.querySelector('.atlas-pin')", 25)
        assert lib.places.work["total"] == n and not count(".geo-sample,.partial-places")
        print("first map pin", round(time.perf_counter() - start, 2), "s", flush=True)
        click(".geo-bar .segdark button:nth-child(2)")
        assert not count(".journey-card")
        assert lib.places.active
        click(".nav-group button")
        until("!!document.querySelector('.tile') && !!document.querySelector('.pause-background')")
        click(".tile")
        until("!!document.querySelector('.viewer .frame')")
        key("Escape")
        stop = time.perf_counter()
        click(".pause-background")
        until("!document.querySelector('.pause-background')", 15)
        paused = lib.places.work
        assert paused["phase"] == "paused" and paused["done"] == paused["saved"] and 0 < paused["done"] < n
        print("paused", paused["done"], "in", round(time.perf_counter() - stop, 2), "s", flush=True)
        home()
        enter("map", ".place-cards")
        click(".geo-resume")
        resumed = time.perf_counter()
        until(f"document.querySelector('.summary')?.innerText.includes('{n - missing:,} 项有定位')", 300)
        print(
            "remaining",
            n - paused["done"],
            "to snapshot",
            round(time.perf_counter() - resumed, 2),
            "s",
            flush=True,
        )
        click('[title="显示全部地点"]')
        until("document.querySelectorAll('.atlas-pin').length>=3")
        assert count(".atlas-pin") < 50 and count(".geo-rail img") < 23
        with connect(lib.db) as db:
            assert db.execute("SELECT COUNT(*) FROM places_v1").fetchone() == (n,)
        shot("61-volume")
        choose(".geo-search input", "济南")
        click(".place-result")
        until("!!document.querySelector('.geo-grid')")
        click(".open-geo-photos")
        until("!!document.querySelector('.wall-cell')")
        assert count(".tile") < 150
        click(".back-page")
        until("!!document.querySelector('.geo-grid')")
        click(".geo-bar .segdark button:nth-child(2)")
        until("!!document.querySelector('.journey-card')")
        print("trip list", text(".journey-toolbar"), "mounted", count(".journey-card"), flush=True)
        assert count(".journey-card") <= 24
        click(".journey-card .trip-route")
        until("!!document.querySelector('.geo-stop')")
        shot("62-volume-trip")
        click(".nav-group button")
        key("F5")
        until(
            "!!document.querySelector('.gallery:not(.index-browser) .tile img') && document.querySelectorAll('.nav-group').length===1",
            180,
        )
        assert lib.state["read"] == 0
        home()
        hot = time.perf_counter()
        enter("map", ".place-cards")
        until(
            f"document.querySelector('.summary')?.innerText.includes('{n - missing:,} 项有定位') && !!document.querySelector('.atlas-pin')",
            25,
        )
        print("warm placed view", round(time.perf_counter() - hot, 2), "s", flush=True)
        assert not lib.places.active
        print("PASS", n, "photos", n - missing, "located", missing, "missing", flush=True)
