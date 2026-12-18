"""Run the actual desktop library against generated JPEGs. Never accepts an input directory."""

import io
import os
import tempfile
import time
from pathlib import Path

from PIL import Image

from app.catalog import connect
from scripts.check_collections import helpers


def exercise(win, desktop, ev, click, shot, key, until, state):
    text, count, _, choose, home, enter, return_home, _cards = helpers(ev, click, until)
    n = int(os.environ["QA_LARGE"])
    assert 1000 <= n <= 100000
    db = desktop.catalog
    workspace = Path("work").resolve()
    assert db.home.parent == workspace and db.home.name.startswith("qa-ui-")
    with tempfile.TemporaryDirectory(dir=db.home, prefix="synthetic-") as temp:
        root = Path(temp).resolve()
        assert root.parent == db.home and root.name.startswith("synthetic-")
        data = io.BytesIO()
        with Image.open("demo/午后的咖啡.JPG") as im:
            im.thumbnail((64, 64))
            im.save(data, format="JPEG")
        sample = data.getvalue()
        unified = bool(os.environ.get("QA_MULTI"))
        sources = [root / f"iPhone_{year}" for year in range(2023, 2027)] if unified else [root]
        for s in sources:
            s.mkdir(exist_ok=True)
        start = time.perf_counter()
        for i in range(n):
            if i % 500 == 0:
                folder = sources[(i // 500) % len(sources)] / f"自测-{i // 500:04}"
                folder.mkdir()
            s = "截屏" if i % 13 == 0 else "小图"
            (folder / f"{s}_{i:06}.jpg").write_bytes(sample)
        print("generated", n, "in", round(time.perf_counter() - start, 2), "s", flush=True)

        def scroll_to(ratio):
            ev(f"(()=>{{const el=document.querySelector('.wall'); el.scrollTop=el.scrollHeight*{ratio}}})()")
            time.sleep(0.5)
            return ev("document.querySelector('.wall').scrollTop")

        def first_visible():
            return ev(
                "Array.from(document.querySelectorAll('.wall-cell')).find(el=>el.getBoundingClientRect().top>=document.querySelector('.wall').getBoundingClientRect().top)?.dataset.key"
            )

        def check_wall():
            until("!!document.querySelector('.gallery:not(.index-browser) .tile img')", 180)
            assert len(db.items) == n and count(".tile") < 150
            until("document.querySelector('.tile img')?.naturalWidth>0")
            assert Path(db.state["path"]) == sources[0]
            assert len(db.state["sources"]) == len(sources)

        desktop.pick = lambda output=False: list(map(str, sources))
        start = time.perf_counter()
        click(".buttons .primary")
        check_wall()
        print(
            "cold gallery",
            n,
            "full gallery",
            round(time.perf_counter() - start, 2),
            "s",
            count(".tile"),
            "mounted",
            flush=True,
        )
        expected = list(db.items)
        assert first_visible() == expected[0]
        scroll_to(1)
        until(
            "Array.from(document.querySelectorAll('.wall-cell')).at(-1)?.dataset.key===" + repr(expected[-1])
        )
        assert count(".tile") < 150
        y = scroll_to(0.62)
        first = first_visible()
        assert y > 5000 and first
        click('[data-key="' + first + '"] .tile')
        until("!!document.querySelector('.viewer .frame')")
        key("Escape")
        assert abs(ev("document.querySelector('.wall').scrollTop") - y) < 3
        start = time.perf_counter()
        home()
        until("!!document.querySelector('.pin-deck [data-collection=screens]')")
        shots = (n + 12) // 13
        assert f"{shots:,}" in text(".pin-deck [data-collection=screens]")
        assert count(".collections img") < 40
        print(
            "collections include",
            shots,
            "screens",
            count(".collections img"),
            "mounted images after",
            round(time.perf_counter() - start, 3),
            "s",
            flush=True,
        )
        assert not desktop.clean.matcher.state
        with connect(db.db) as con:
            assert con.execute("SELECT COUNT(*) FROM visual_v2").fetchone() == (0,)
        if n > 15000:
            click(".part-folders .section-heading .text-button")
            assert count(".part-folders .group-card") == 30
            click('.part-folders .section-heading [title="下一页"]')
            assert text(".part-folders .clean-pages").startswith("2 /")
            assert count(".collections img") < 55
            click(".part-folders .section-heading .text-button")
        enter("screens")
        until("!!document.querySelector('.tile')")
        shot_y = scroll_to(0.61)
        shot_top = first_visible()
        assert shot_y > 2000 and shot_top
        click(".select-mode")
        click(".select-screen")
        if not count(".wall-cell.checked"):
            assert "对齐照片" in text(".toast"), text(".toast")
            click(".select-screen")
        assert 0 < count(".wall-cell.checked") < count(".wall-cell")
        assert ev(
            "Array.from(document.querySelectorAll('.wall-cell.checked')).every(el=>{const t=el.getBoundingClientRect(),f=document.querySelector('.wall').getBoundingClientRect();return t.top>=f.top-1 && t.bottom<=f.bottom+1})"
        )
        click(".select-mode")
        shot_y = ev("document.querySelector('.wall').scrollTop")
        shot_top = first_visible()
        click(".search-btn")
        choose(".searchfield input", "截屏_000013")
        until("document.querySelectorAll('.tile').length===1")
        click("[title=结束搜索]")
        until("document.querySelector('.wall')?.scrollTop>1000")
        time.sleep(0.35)
        delta = ev("document.querySelector('.wall').scrollTop") - shot_y
        print("screenshot search return delta", delta, "px", flush=True)
        assert abs(delta) < 3 and first_visible() == shot_top
        return_home()
        click(".nav-group button")
        until("document.querySelector('.wall')?.scrollTop>1000")
        time.sleep(0.35)
        delta = ev("document.querySelector('.wall').scrollTop") - y
        print("gallery return delta", delta, "px", flush=True)
        assert abs(delta) < 3 and first_visible() == first
        key("f", True)
        start = time.perf_counter()
        choose(".searchfield input", "小图_000004")
        until("document.querySelectorAll('.tile').length===1")
        print(
            "unique search including 200ms harness delay",
            round(time.perf_counter() - start, 3),
            "s",
            flush=True,
        )
        click("[title=结束搜索]")
        scroll_to(0.5)
        time.sleep(0.65)
        middle = first_visible()
        midpoint = ev("document.querySelector('.wall').scrollTop")
        home()
        enter("near")
        click(".request-all")
        click(".confirm-all")
        until("!!document.querySelector('.stop-scan')")
        click(".stop-scan")
        until("document.querySelector('.match-run')?.textContent.includes('继续查找')")
        assert desktop.clean.matcher.status()["phase"] == "paused"
        if os.environ.get("QA_FULL_MATCH"):
            # This branch can only run on the generated test directory above.
            assert all(Path(s["path"]).resolve().is_relative_to(root) for s in db.state["sources"])
            import ctypes
            import statistics

            def memory_mib():
                buf = (ctypes.c_uint32 * 18)()
                buf[0] = ctypes.sizeof(buf)
                assert ctypes.windll.kernel32.K32GetProcessMemoryInfo(
                    ctypes.c_void_p(-1), ctypes.byref(buf), buf[0]
                )
                return round(ctypes.cast(buf, ctypes.POINTER(ctypes.c_size_t))[1] / 1048576, 1)

            start = time.perf_counter()
            responses = []
            current = memory_mib()
            click(".match-run")
            until(
                "!!document.querySelector('.stop-scan') || document.querySelector('.match-run')?.innerText.includes('重新查找')"
            )
            deadline = time.time() + 420
            while time.time() < deadline:
                tick = time.perf_counter()
                complete = ev("document.querySelector('.match-run')?.innerText.includes('重新查找')||false")
                responses.append(1000 * (time.perf_counter() - tick))
                if complete:
                    break
                time.sleep(0.2)
            result = desktop.clean.matcher.status(True)
            assert result.get("phase") == "done" and complete
            data = result["results"]["near"]
            assert data["checked"] == n - shots and not data["limited"] and not data["errors"]
            print(
                "synthetic full",
                data["checked"],
                "candidates",
                round(time.perf_counter() - start, 2),
                "s, peak working set before/after (MiB)",
                current,
                memory_mib(),
                "response probes",
                len(responses),
                "median/max ms",
                round(statistics.median(responses), 2),
                round(max(responses), 2),
                flush=True,
            )
            click(".exact-link")
            click(".set-link")
            until("!!document.querySelector('.duo-strip button')")
            size = len(result["results"]["exact"]["groups"][0]["ids"])
            assert size == n - shots and 0 < count(".duo-strip button") < 64
            ev("document.querySelector('.duo-strip').scrollLeft=99999999")
            until("!!document.querySelector('.duo-strip button[aria-label=\"对比第 " + str(size) + " 张\"]')")
            print(
                "virtual comparison strip", size, count(".duo-strip button"), "mounted at the end", flush=True
            )
            key("Escape")
        key("F5")
        start = time.perf_counter()
        check_wall()
        time.sleep(0.45)
        dy = ev("document.querySelector('.wall').scrollTop") - midpoint
        print("reload offset difference", dy, "px", db.state["reused"], "file headers reused", flush=True)
        assert db.state["read"] == 0 and db.state["reused"] == n
        assert abs(dy) < 3 and first_visible() == middle
        print("warm gallery after refresh key", round(time.perf_counter() - start, 2), "s", flush=True)
        assert not desktop.clean.matcher.state
        click(".source")
        click(".source-options [data-action=home]")
        until("!!document.querySelector('.welcome')")
        assert db.state["phase"] == "idle" and not db.items
        print(
            "PASS desktop synthetic load, return positions, no analysis on entry, pause and reload",
            flush=True,
        )
