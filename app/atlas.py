"""Read-only world geography. Bundled data is independent of the user's library."""

import gzip
import json
import math
import sqlite3
from contextlib import closing
from functools import lru_cache
from itertools import accumulate
from pathlib import Path

from flask import Response, abort

ATLAS = Path(__file__).resolve().parent / "atlas" / "earth.luma"


def atlas_db():
    return sqlite3.connect(ATLAS.as_uri() + "?mode=ro&immutable=1", uri=True)


def distance(lat1, lon1, lat2, lon2):
    """Great-circle distance in km. The sin term wraps across the date line."""
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2
    a += (
        math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 12742.0 * math.asin(min(1, math.sqrt(max(0, a))))


@lru_cache(maxsize=1024)
def _cell(row, col):
    with closing(atlas_db()) as db:
        return db.execute(
            "SELECT id,name,lat,lon,pop,country FROM cities WHERE row=? AND col=?", (row, col)
        ).fetchall()


def nearest(lat, lon):
    """Label a nearby populated place, not a street, home, or reverse-geocoded address."""
    limit = 38
    delta = limit / 110
    dx = min(180, delta / max(0.001, math.cos(math.radians(min(90, abs(lat) + delta)))))
    best = None
    score = 999
    for y in range(max(-90, math.floor(lat - delta)), min(89, math.floor(lat + delta)) + 1):
        for x in range(math.floor(lon - dx), math.floor(lon + dx) + 1):
            for key, name, clat, clon, pop, code in _cell(y, (x + 180) % 360 - 180):
                d = distance(lat, lon, clat, clon)
                # A nearby metropolitan centre is a useful grouping label, but
                # avoid assigning distant tiny settlements to rural photos.
                if d > min(limit, max(7, math.sqrt(max(0, pop)) / 36)):
                    continue
                candidate = d - min(10, max(0, math.log10(max(1, pop)) - 4) * 3.5)
                if candidate < score:
                    best = (key, name, code)
                    score = candidate
    return best


@lru_cache(maxsize=32)
def expand_tile(blob):
    """Restore integer vertices for the original JSON API. Old gzip tiles pass through."""
    if not blob.startswith(b"D1"):
        return blob
    layers = json.loads(gzip.decompress(blob[2:]))
    for _, paths in layers:
        for points in paths:
            points[::2] = accumulate(points[::2])
            points[1::2] = accumulate(points[1::2])
    return gzip.compress(json.dumps(layers, separators=(",", ":")).encode(), compresslevel=1, mtime=0)


def atlas_routes(app, prefix):
    def packed(blob):
        return Response(blob, content_type="application/json", headers={"Content-Encoding": "gzip"})

    @app.get(prefix + "/atlas/labels")
    def labels():
        with closing(atlas_db()) as db:
            return packed(db.execute("SELECT data FROM extras WHERE name='labels'").fetchone()[0])

    @app.get(prefix + "/atlas/areas")
    def areas():
        with closing(atlas_db()) as db:
            return packed(db.execute("SELECT data FROM extras WHERE name='areas'").fetchone()[0])

    @app.get(prefix + "/atlas/<int:z>/<int:x>/<int:y>")
    def tile(z, x, y):
        if not (0 <= z <= 7 and 0 <= x < 2**z and 0 <= y < 2**z):
            abort(404)
        with closing(atlas_db()) as db:
            result = db.execute("SELECT data FROM tiles WHERE z=? AND x=? AND y=?", (z, x, y)).fetchone()
        return packed(expand_tile(result[0]) if result else gzip.compress(b"[]"))
