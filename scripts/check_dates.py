"""Regression for the six-column month cards on a maximized desktop window."""

import datetime
import json
import os
import time
from pathlib import Path

from PIL import Image

from scripts.check_collections import helpers


def exercise(win, desktop, ev, click, shot, key, until, state):
    from System import Action

    text, _count, expect_count, *_ = helpers(ev, click, until)
    profiles = [(2559, 1360), (1920, 920), (1264, 809), (872, 643), (2559, 780)]

    def size(width, height):
        result = []

        def apply():
            result.append(
                win.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                    "Emulation.setDeviceMetricsOverride",
                    json.dumps({"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False}),
                )
            )

        win.native.Invoke(Action(apply))
        result[0].Wait(4000)
        until(f"innerWidth==={width} && innerHeight==={height}")
        time.sleep(0.12)

    roots = [desktop.catalog.home / f"照片_{year}" for year in range(2023, 2027)]
    for p in roots:
        p.mkdir()
    names = sorted(Path("demo").glob("*.JPG")) + sorted(Path("practice").glob("极光*.JPG"))
    for i in range(36):
        y, m = divmod(i + 9, 12)
        dt = datetime.datetime(2023 + y, 1 + m, 15, 12)
        p = roots[y] / f"测试照片{i}.jpg"
        with Image.open(names[i % len(names)]) as im:
            im.thumbnail((550, 480))
            im.save(p)
        os.utime(p, (dt.timestamp(), dt.timestamp()))
    desktop.pick = lambda: list(map(str, roots))
    size(*profiles[0])
    click(".buttons .primary")
    until("!!document.querySelector('.segments')")
    click(".segments button:nth-child(2)")
    expect_count(".periods .group-card", 36)
    script = """(()=>{
      const cards=Array.from(document.querySelectorAll('.periods .group-card'));
      const rect=cards.map(b=>b.getBoundingClientRect());
      const columns=rect.filter(b=>Math.abs(b.top-rect[0].top)<1).length;
      const rowGap=rect[columns]?rect[columns].top-rect[0].bottom:99;
      const overlaps=rect.filter((b,i)=>i>=columns&&rect[i-columns].bottom>b.top+.5).length;
      const titles=cards.filter(b=>{let d=b.querySelector('strong'),r=d.getBoundingClientRect();
          return r.bottom>b.getBoundingClientRect().bottom || d.scrollWidth>d.clientWidth+1}).length;
      return {width:innerWidth,height:innerHeight,columns,overlaps,titles,rowGap};
    })()"""
    for i, pair in enumerate(profiles):
        size(*pair)
        data = ev(script)
        print("month", data, flush=True)
        if i == 0:
            if not data["overlaps"]:
                shot("40-months-top")
            ev("document.querySelector('.periods').scrollTop=999999")
            shot("40-months-overlap" if data["overlaps"] else "40-months")
        assert not data["overlaps"] and not data["titles"] and data["rowGap"] >= 7, data
        assert ev("""(()=>{const pane=document.querySelector('.periods'), r=pane.getBoundingClientRect();
          const list=[...pane.querySelectorAll('.group-card')].filter(b=>{
           const t=b.getBoundingClientRect(); return t.top>=r.top&&t.bottom<=r.bottom+1});
          return list.length>0 && list.every(b=>{const t=b.querySelector('strong').getBoundingClientRect();
            return b.contains(document.elementFromPoint(t.left+5,t.top+t.height/2))})})()""")
    click(".periods .group-card:last-child")
    expect_count(".tile", 1)
    assert "2023年10月" in text(".title-box")
    click(".back-page")
    click(".segments button:first-child")
    expect_count(".periods .group-card", 4)
    for pair in profiles:
        size(*pair)
        data = ev(script)
        assert not data["overlaps"] and not data["titles"]
    print("PASS 36 months and 4 years, 5 viewport sizes, labels clickable and unobstructed", flush=True)
