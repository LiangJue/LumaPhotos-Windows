import time
from pathlib import Path

from PIL import Image

from app.media import Cache, details
from app.metadata import ALL, entry, extract, join_files
from app.quicktime import read_movie

base = Path("work/samples").resolve()
files = [entry(p, p.stat(), extract(p, p.stat())) for p in base.glob("*") if p.suffix.lower() in ALL]
items = join_files(files, base)
c = Cache(Path("work/probe"))
if __name__ == "__main__":
    for item in items:
        print(item["name"], item["status"])
        if item["kind"] == "live":
            print(details(item)["w"])
            for k in ("thumb", "movie", "strip", "frame"):
                t = time.perf_counter()
                out = c.get(item, k, 30 if k == "frame" else None)
                print(
                    out.name,
                    k,
                    round(time.perf_counter() - t, 2),
                    len(read_movie(out)["frames"]) if k == "movie" else Image.open(out).size,
                )
