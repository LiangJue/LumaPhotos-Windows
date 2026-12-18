"""Synthetic directory benchmark; no user library access. Generate independent copies of a tiny valid JPEG."""

import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

from app.catalog import Catalog

root = Path("work").resolve()
root.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="load-", dir=root) as directory:
    base = Path(directory).resolve()
    assert base.parent == root and base.name.startswith("load-")
    count = int(sys.argv[1] if len(sys.argv) > 1 else 20000)
    source = (Path("demo") / "午后的咖啡.JPG").resolve()
    folder = base / "相册"
    folder.mkdir()
    tiny = base / "sample.jpg"
    with Image.open(source) as im:
        im.thumbnail((50, 50))
        im.save(tiny)
    data = tiny.read_bytes()
    for i in range(count):
        d = folder / str(i // 500)
        if not i % 500:
            d.mkdir()
        p = d / f"IMG_{i % 500:04d}.JPG"
        p.write_bytes(data)
    catalog = Catalog(base / "appdata")
    for name in ("cold", "cached"):
        start = time.perf_counter()
        catalog.start(folder)
        while catalog.state["phase"] not in ("ready", "error"):
            time.sleep(0.02)
        stop = time.perf_counter()
        assert catalog.state["phase"] == "ready", catalog.state
        assert len(catalog.items) == count
        print(name, count, "files", round(stop - start, 3), "s", flush=True)
