"""Regression test for offscreen thumbnail backlog and counts in a year/month subset.
Run with QA_SCROLL=1 via scripts.ui_test. No external images, drive paths or browsers required.
"""

import io
import os
import re
import time
from pathlib import Path

import piexif
from PIL import Image

from scripts.check_collections import helpers


def exercise(win, desktop, ev, click, shot, key, until, state):
    lib = desktop.catalog
    assert lib.home.parent == Path("work").resolve() and lib.home.name.startswith("qa-ui-")
    text, _, _, choose, *_ = helpers(ev, click, until)
    a, b = lib.home / "一号来源", lib.home / "二号来源"
    a.mkdir()
    b.mkdir()
    jpegs = []
    for month in (3, 9):
        image = io.BytesIO()
        when = f"2025:{month:02d}:05 10:30:25".encode()
        Image.new("RGB", (120, 90), (162, 116, month * 22)).save(
            image, format="JPEG", exif=piexif.dump({"Exif": {36867: when}})
        )
        jpegs.append(image.getvalue())
    for i in range(3750):
        (a / f"T{i:05d}.jpg").write_bytes(jpegs[int(i % 3 == 0)])
    for i, (root, when) in enumerate(
        [(a, "2025-09-02"), (a, "2025-09-15"), (a, "2025-03-01"), (b, "2026-01-01")]
    ):
        f = root / f"截屏 {when} 12.40.0{i}.png"
        Image.new("RGB", (750, 1334), (240, 236, i * 33)).save(f)
        os.utime(f, (1756983838, 1756983838))

    desktop.pick = lambda: [str(a), str(b)]
    jobs = []
    real = lib.cache.get

    def slow(item, kind, frame=None):
        if kind == "thumb":
            jobs.append(item["id"])
            time.sleep(0.026)
        return real(item, kind, frame)

    lib.cache.get = slow
    click(".buttons .primary")
    until("document.querySelector('.gallery[data-phase=ready] .tile img')?.naturalWidth>0", 40)
    assert len(lib.items) == 3754
    time.sleep(0.8)
    start = len(jobs)
    ev("""(()=>{
      const w=document.querySelector('.wall');
      const moves=[1220,1830,2130,2960,3600,5110,6200,5900,6500,8800];
      const timer=setInterval(()=>{w.scrollTop+=moves.shift();if(!moves.length){
          clearInterval(timer);window.qaStopped=performance.now()
      }},65)
    })()""")
    until(
        """!!window.qaStopped&&performance.now()-window.qaStopped>150&&(()=>{
      const w=document.querySelector('.wall'),r=w.getBoundingClientRect()
      const a=[...w.querySelectorAll('.wall-cell')].filter(x=>{
        const q=x.getBoundingClientRect();return q.bottom>r.top+2&&q.top<r.bottom-2
      })
      return w.scrollTop>1000&&a.length>3&&a.every(x=>x.querySelector('img.object')?.naturalWidth>0)
    })()""",
        20,
    )
    latency = ev("Math.round(performance.now()-window.qaStopped)")
    time.sleep(0.55)
    print("thumbnail work", len(jobs) - start, "after stop", latency, "ms", flush=True)
    # Count work instead of imposing a timing threshold on slow hardware.
    assert 0 < len(jobs) - start < 275
    lib.cache.get = real

    # A previously displayed screen must mount its <img> tags immediately.
    # Test the first DOM commit rather than enforcing a wall-clock threshold.
    ev("""(()=>{
      const w=document.querySelector('.wall'), box=w.getBoundingClientRect()
      const seen=[...w.querySelectorAll('.wall-cell')].filter(t=>{
        const r=t.getBoundingClientRect()
        return r.top<box.bottom-2 && r.bottom>box.top+2 && t.querySelector('img.object')?.naturalWidth
      }).map(t=>t.dataset.key)
      window.qaReturn={top:w.scrollTop,seen}
      w.scrollTop+=15000
    })()""")
    until(
        """window.qaReturn.seen.length>3 &&
        ![...document.querySelectorAll('.wall-cell')].some(t=>window.qaReturn.seen.includes(t.dataset.key)) &&
        [...document.querySelectorAll('.wall-cell img.object')].some(img=>img.naturalWidth>0)"""
    )
    ev("""(()=>{
      const w=document.querySelector('.wall'), p=window.qaReturn
      const observer=new MutationObserver(()=>{
        const cells=[...w.querySelectorAll('.wall-cell')].filter(t=>p.seen.includes(t.dataset.key))
        if(cells.length===p.seen.length){
          p.immediate=cells.filter(t=>t.querySelector('img.object')).length
          observer.disconnect()
        }
      })
      observer.observe(w,{childList:true,subtree:true})
      w.scrollTop=p.top
    })()""")
    until("window.qaReturn.immediate!==undefined")
    immediate, expected = ev("[window.qaReturn.immediate, window.qaReturn.seen.length]")
    print("return mounted immediately", immediate, "of", expected, flush=True)
    assert immediate == expected
    until(
        """window.qaReturn.seen.every(k=>
          document.querySelector('.wall-cell[data-key="'+k+'"] img.object')?.naturalWidth>0)"""
    )

    def page_size():
        return int(text(".summary span").split()[0].replace(",", ""))

    def filter_counts():
        click('[title="排序和筛选"]')
        numbers = re.findall(r"·\s*([\d,]+)", text(".filter-options"))
        return tuple(int(numbers[i].replace(",", "")) for i in (0, 4))

    click(".segments button:first-child")
    click('.period-grid button[title="2026年"]')
    assert page_size() == 1 and filter_counts() == (1, 1)
    key("Escape")
    click(".back-page")
    click(".root-chips button:nth-child(2)")
    click(".segments button:nth-child(2)")
    click('.period-grid button[title="2025年9月"]')
    assert page_size() == 1252 and filter_counts() == (1252, 2)
    click(".filter-options button:nth-child(5)")
    click(".apply-filter")
    assert page_size() == 2 and text(".shot-controls button").endswith("2")
    choose(".shot-controls select", "date")
    choose(".shot-controls input", "2025-09-10")
    assert page_size() == 1 and text(".shot-controls button").endswith("1")
    print("PASS 3754 fixture items, year, month, cutoff, bounded thumbnail requests", flush=True)
