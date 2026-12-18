"""Exercise progressive indexing, small-batch analysis, pause and restart on throwaway media."""

import os
import shutil
import time
from pathlib import Path

from PIL import Image

from app import catalog, similar
from app.catalog import connect
from scripts.check_collections import helpers, snapshot


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, _expect_count, _, home, enter, _, _ = helpers(ev, click, until)
    lib = desktop.catalog
    root = lib.home / "模拟图库"
    root.mkdir()
    assert root.parent == lib.home and lib.home.name.startswith("qa-ui-")
    dirs = [root / f"iPhone_{year}" for year in range(2023, 2027)]
    for folder in dirs:
        folder.mkdir()
    # Distinct files with short bursts and mixed brightness. No external samples.
    shots = sorted(Path("demo").glob("*.JPG"))
    for i in range(360):
        folder = dirs[i % 4]
        path = folder / f"旅途_{i:04}.JPG"
        with Image.open(shots[(i // 4) % len(shots)]) as im:
            im.thumbnail((380, 360))
            im.save(path, quality=75 + i % 8)
        stamp = 1700000000 + 300 * (i // 4) + i % 4
        os.utime(path, (stamp, stamp))
    for suffix in ("HEIC", "MOV"):
        path = dirs[-1] / ("花开." + suffix)
        shutil.copy2(Path("demo") / path.name, path)
        os.utime(path, (1790000000, 1790000000))
    before = snapshot(root)
    desktop.pick = lambda: list(map(str, dirs))
    # Slow down test I/O to force a visible preview and to exercise pause mid-read.
    read = catalog.extract

    def slow_header(path, st, **kwargs):
        time.sleep(0.028)
        return read(path, st, **kwargs)

    catalog.extract = slow_header
    click(".buttons .primary")
    until("!!document.querySelector('.index-browser .tile img')")
    click(".index-toggle")
    until("document.querySelector('.index-toggle')?.innerText.includes('继续')")
    assert lib.state["paused"] and 0 < lib.state["count"] < lib.state["total"]
    until("!!document.querySelector('.tile[aria-label*=花开]')")
    shot("41-index")
    n = lib.state["count"]
    time.sleep(0.3)
    assert n == lib.state["count"]
    click(".tile[aria-label*=花开]")
    until("document.querySelector('.viewer video')?.readyState>=2")
    key(" ")
    until("document.querySelector('.viewer video')?.currentTime>0.05")
    key("f")
    key("e")
    key("s", True)
    assert count(".viewer .edit-btn,.viewer .export,.viewer .done,.confirm-plan") == 0
    assert count(".index-readonly") == 1
    key("Escape")
    click(".index-cancel")
    until("!!document.querySelector('.welcome')")
    with connect(lib.db) as db:
        assert not db.execute("SELECT * FROM assets").fetchall()
        known = db.execute("SELECT count(*) FROM files").fetchone()[0]
    assert known > 0
    click(".buttons .primary")
    until("!!document.querySelector('.index-browser .tile img')")
    click(".index-toggle")
    until("document.querySelector('.index-toggle')?.innerText.includes('继续')")
    click(".index-toggle")
    until("document.querySelector('.index-toggle')?.innerText.includes('暂停')")
    click(".tile[aria-label*=花开]")
    until("!!document.querySelector('.viewer .edit-btn')", 20)
    assert lib.state["reused"] >= known and lib.state["phase"] == "ready"
    assert "花开" in ev("document.querySelector('.viewer').getAttribute('aria-label')")
    key("Escape")
    assert len(lib.items) == 361 and len(list(lib.items)) == len(set(lib.items))
    home()
    enter("near")
    until("!!document.querySelector('.request-all')")
    assert "120" in text(".match-run") and "360" in text(".match-estimate")
    shot("42-estimate")
    click(".request-all")
    click(".analysis-confirm .secondary")
    assert not desktop.clean.matcher.state
    click(".match-run")
    until("document.querySelector('.clean-note')?.innerText.includes('仅覆盖')", 20)
    assert desktop.clean.matcher.results["near"]["checked"] == 120
    with connect(lib.db) as db:
        assert db.execute("SELECT count(*) FROM visual_v2").fetchone()[0] == 120
    shot("43-batch")
    click(".match-run")
    until("document.querySelector('.clean-note')?.innerText.includes('240')", 20)
    assert desktop.clean.matcher.results["near"]["checked"] == 240
    original = similar.describe_item

    def slow_photo(item):
        time.sleep(0.03)
        return original(item)

    similar.describe_item = slow_photo
    click(".request-all")
    click(".confirm-all")
    until("!!document.querySelector('.stop-scan')")
    click(".nav-group button")
    click(".pause-background")
    until("!!document.querySelector('.resume-background')")
    assert desktop.clean.matcher.status()["phase"] == "paused"
    shot("44-paused")
    click(".resume-background")
    until("!!document.querySelector('.pause-background')")
    click(".pause-background")
    until("!!document.querySelector('.resume-background')")
    home()
    enter("near")
    until("document.querySelector('.match-run')?.innerText.includes('继续查找')")
    click(".match-run")
    until("document.querySelector('.match-run')?.innerText.includes('重新查找')", 20)
    assert desktop.clean.matcher.status()["cached"] >= 240
    assert desktop.clean.matcher.results["near"]["checked"] == 360
    assert not desktop.clean.matcher.results["near"]["limited"]
    assert snapshot(root) == before
    print(
        "PASS preview Live playback, pause/cancel, cached resume, 120 and 240 candidates, full confirmation, background pause, 360 total, hashes identical",
        flush=True,
    )
