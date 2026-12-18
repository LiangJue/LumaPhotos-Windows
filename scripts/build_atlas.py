"""Optional offline cartography build. The source archive already includes the result.

Run from the repository root with Python 3.12 and Node:
  python -m pip install --target work/map-data/tools pyshp==2.3.1
  npm install --prefix work/map-data/buildtools geojson-vt@4.0.2
  python -m scripts.build_atlas
Input ZIPs (also recorded under docs/atlas.json):
  https://naturalearth.s3.amazonaws.com/10m_{physical,cultural}/ne_10m_<name>.zip
  https://download.geonames.org/export/dump/cities1000.zip
  https://download.geonames.org/export/dump/{CN,HK,MO,TW,CA}.zip
Use the file names in SOURCES. No media or user database is read.
"""

import collections
import gzip
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN = ROOT / "work/map-data"
OUT = ROOT / "app/atlas"
sys.path.insert(0, str(IN / "tools"))
LAYERS = [
    "land",
    "urban_areas",
    "lakes",
    "rivers_lake_centerlines",
    "admin_1_states_provinces_lines",
    "admin_0_boundary_lines_land",
    "roads",
]
SOURCES = {
    f"{s}.zip": f"https://naturalearth.s3.amazonaws.com/10m_{'physical' if s in ['land', 'lakes', 'rivers_lake_centerlines'] else 'cultural'}/ne_10m_{s}.zip"
    for s in LAYERS + ["admin_0_countries", "populated_places"]
}
SOURCES["populated.zip"] = SOURCES.pop("populated_places.zip")
SOURCES["cities1000.zip"] = "https://download.geonames.org/export/dump/cities1000.zip"
REGIONS = ("CN", "HK", "MO", "TW", "CA")
SOURCES.update(
    {f"regions/{code}.zip": f"https://download.geonames.org/export/dump/{code}.zip" for code in REGIONS}
)
SHORT_NAMES = {
    "中华人民共和国": "中国",
    "中华民国": "台湾",
    "大韩民国": "韩国",
    "朝鲜民主主义人民共和国": "朝鲜",
    "阿拉伯联合酋长国": "阿联酋",
    "波斯尼亚和黑塞哥维那": "波黑",
}


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def vector(name, layer):
    import shapefile

    shp = shapefile.Reader(str(IN / (name + ".zip")))
    attributes = {v[0].lower(): v[0] for v in shp.fields[1:]}
    n = 0
    with gzip.open(IN / (name + ".json.gz"), "wb", compresslevel=2) as out:
        out.write(b'{"type":"FeatureCollection","features":[')
        for obj in shp.iterShapeRecords():
            r = obj.record

            def get(key, default=0, attrs=attributes, rec=r):
                return rec[attrs[key]] if key in attrs else default

            if not obj.shape.points:
                continue
            k = layer
            rank = int(get("scalerank") or 0)
            z = 0
            if name == "roads":
                if "Ferry" in get("type", ""):
                    continue
                k = 7 if get("type") in ("Major Highway", "Beltway", "Bypass") else 6
                z = (4 if rank < 5 else 5) if k == 7 else (5 if rank < 6 else 6)
            if name == "admin_1_states_provinces_lines":
                z = 3 if rank < 5 else 4
            if name == "admin_0_boundary_lines_land" and get("type") != "Land":
                continue
            if name == "rivers_lake_centerlines":
                z = max(2, rank // 2)
            if name == "lakes":
                z = max(0, rank // 2 - 1)
            if name == "urban_areas":
                z = 4 if rank <= 5 else 6
            feature = {
                "type": "Feature",
                "properties": {"k": k, "z": z},
                "geometry": obj.shape.__geo_interface__,
            }
            if n:
                out.write(b",")
            out.write(dump(feature))
            n += 1
        out.write(b"]}")
    print("prepared", name, n, flush=True)


def compact_tile(raw):
    """Use lossless x/y offsets when smaller. Preserve the public JSON geometry."""
    layers = json.loads(raw)
    for _, paths in layers:
        for points in paths:
            points[2:] = [b - a for a, b in zip(points, points[2:])]
    encoded = b"D1" + gzip.compress(dump(layers), compresslevel=9, mtime=0)
    return min(encoded, gzip.compress(raw, compresslevel=9, mtime=0), key=len)


def tiles(db):
    pending = collections.defaultdict(list)
    for name in LAYERS:
        with (IN / (name + ".parts")).open("rb") as f:
            for line in f:
                # Geometry contains only integer arrays; combine layers without re-decoding every coordinate.
                z, x, y, rest = line.split(b",", 3)
                pending[int(z[1:]), int(x), int(y)].append(rest.strip()[1:-2])
    for (z, x, y), parts in sorted(pending.items()):
        raw = b"[" + b",".join(parts) + b"]"
        db.execute(
            "insert into tiles values(?,?,?,?)", (z, x, y, compact_tile(raw))
        )
    print("tile count", len(pending), flush=True)


def regional_labels(db, cities):
    """Supplemental names for reading a map, never a claim about the shot.

    Match missing Chinese names to nearby administrative labels only when
    their Romanization agrees. Keep local attractions out of nearest-city lookup.
    """
    areas = collections.defaultdict(list)
    aliases = collections.defaultdict(list)
    used = set()
    metros = set()
    for lat, lon, _, _, code, pop, _ in cities.values():
        if code == "CN" and pop >= 100000:
            metros.update(
                (math.floor(lat * 4) + dy, math.floor(lon * 4) + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
            )
    sparse = set()
    for code in REGIONS:
        with zipfile.ZipFile(IN / "regions" / (code + ".zip")) as src:
            for line in src.open(code + ".txt"):
                v = line.decode().split("\t")
                kind = v[7]
                if kind not in (
                    "ADM2",
                    "ADM3",
                    "ADM4",
                    "PPL",
                    "PPLX",
                    "PPLA3",
                    "PPLA4",
                    "PPLA2",
                    "PK",
                    "PRK",
                    "ISL",
                    "MT",
                    "AIRP",
                    "RSTN",
                    "MUS",
                    "STDM",
                    "UNIV",
                    "BAY",
                    "MTRO",
                    "BDG",
                ):
                    continue
                lat, lon = round(float(v[4]), 5), round(float(v[5]), 5)
                urban = (math.floor(lat * 4), math.floor(lon * 4)) in metros
                if kind == "PPL" and code == "CN" and not urban:
                    continue
                if kind in ("BDG", "MTRO", "ISL", "MT", "BAY") and code == "CA":
                    continue
                hans = [a for a in v[3].split(",") if re.fullmatch(r"[\u4e00-\u9fff]{2,16}", a)]
                if code == "CN" and kind.startswith("ADM") and hans:
                    # Use the shorter form next to a camera pin (e.g. 青州).
                    stem = re.sub(" (Qu|Shi|Xian|Jiedao|Zhen)$", "", v[2]).lower()
                    aliases[stem].append((lat, lon, min(hans, key=len)))
                if int(v[0]) in cities or kind == "ADM2":
                    continue
                if not hans and code == "CN":
                    continue
                name = (max(hans, key=len) if kind.startswith("ADM") else hans[0]) if hans else v[1]
                if len(name) > 28:
                    continue
                if kind == "PPL" and code == "CN":
                    area = (math.floor(lat * 30), math.floor(lon * 30))
                    if area in sparse:
                        continue
                    sparse.add(area)
                stamp = (round(lat, 2), round(lon, 2), name)
                if stamp in used:
                    continue
                used.add(stamp)
                z = (
                    9
                    if kind in ("ADM3", "PPLA2", "AIRP")
                    else 10
                    if kind in ("PPLA3", "PPLA4", "PPLX")
                    else 11
                    if kind == "ADM4"
                    else 12
                )
                if kind == "PPL" and code == "CN":
                    z = 13
                areas[f"{math.floor(lat)},{math.floor(lon)}"].append([lat, lon, name, z])
    for gid, (lat, lon, name, ascii_name, code, pop, level) in cities.items():
        if code != "CN" or re.search(r"[\u4e00-\u9fff]", name):
            continue
        stem = re.sub(" (City|Shi|Xian|Zhen)$", "", ascii_name).lower()
        near = [
            (abs(lat - y) + abs(lon - x), s)
            for y, x, s in aliases[stem]
            if abs(lat - y) + abs(lon - x) < 0.38
        ]
        if near:
            cities[gid] = (lat, lon, min(near)[1], ascii_name, code, pop, level)
    for bucket in areas.values():
        bucket.sort(key=lambda p: p[3])
    db.execute("insert into extras values('areas',?)", (gzip.compress(dump(areas), mtime=0),))
    print("regional names", sum(map(len, areas.values())), flush=True)


def gazetteer(db):
    import shapefile

    countries = []
    for rec in shapefile.Reader(str(IN / "admin_0_countries.zip")).iterRecords():
        name = rec["NAME_ZH"] or rec["NAME"]
        if name and rec["LABEL_X"] is not None and rec["LABEL_Y"] is not None:
            countries.append(
                [
                    round(rec["LABEL_Y"], 4),
                    round(rec["LABEL_X"], 4),
                    SHORT_NAMES.get(name, name),
                    int(rec["LABELRANK"] or 4),
                ]
            )
    countries.sort(key=lambda a: a[3])
    cities = {}
    for rec in shapefile.Reader(str(IN / "populated.zip")).iterRecords():
        gid = int(rec["GEONAMESID"] or 0)
        if gid <= 0:
            gid = -len(cities) - 1
        name = rec["NAME_ZH"] or rec["NAME"]
        if not name:
            continue
        cities[gid] = (
            round(rec["LATITUDE"], 5),
            round(rec["LONGITUDE"], 5),
            name,
            str(rec["NAMEASCII"] or rec["NAME"]),
            rec["ISO_A2"] or "",
            int(rec["POP_MAX"] or 0),
            max(2, round(rec["MIN_ZOOM"] or 6) + 1),
        )
    with zipfile.ZipFile(IN / "cities1000.zip") as source:
        for line in source.open("cities1000.txt"):
            parts = line.decode().split("\t")
            gid = int(parts[0])
            if gid in cities or parts[7] in ("PPLX", "PPLH", "PPLQ", "PPLW", "PPLA5"):
                continue
            pop = int(parts[14])
            if pop < 5000 and parts[7] not in ("PPLA", "PPLA2") and parts[8] not in ("CA", "CN"):
                continue
            cn = next((n for n in parts[3].split(",") if re.fullmatch(r"[\u4e00-\u9fff]{2,12}", n)), None)
            name = cn if cn and parts[8] in ("CN", "HK", "TW", "MO", "SG", "CA", "US") else parts[1]
            cities[gid] = (
                round(float(parts[4]), 5),
                round(float(parts[5]), 5),
                name,
                parts[2],
                parts[8],
                pop,
                7 if pop >= 200000 else 8 if pop >= 30000 else 9 if pop >= 10000 else 10,
            )
    regional_labels(db, cities)
    # A latitude or longitude of zero is valid on the equator or prime meridian.
    assert all(-90 <= v[0] <= 90 and -180 <= v[1] <= 180 for v in cities.values())
    labels = [[*v[:3], v[6], gid, v[3], v[5], v[4]] for gid, v in cities.items()]
    labels.sort(key=lambda r: (r[3], -r[6], r[4]))
    db.executemany(
        "insert into cities values(?,?,?,?,?,?,?,?,?)",
        [
            (key, math.floor(lat), math.floor(lon), lat, lon, name, ascii_name, code, pop)
            for key, (lat, lon, name, ascii_name, code, pop, level) in cities.items()
        ],
    )
    db.execute("create index locality on cities(row,col)")
    db.execute(
        "insert into extras values('labels',?)",
        (gzip.compress(dump({"countries": countries, "cities": labels}), mtime=0),),
    )
    print("offline labels", len(labels), flush=True)


def build():
    OUT.mkdir(exist_ok=True)
    manifest = []
    for name, url in SOURCES.items():
        p = IN / name
        with zipfile.ZipFile(p) as z:
            assert z.testzip() is None
            version = next((z.read(n).decode().strip() for n in z.namelist() if "VERSION" in n), "")
        manifest.append(
            {
                "file": name,
                "url": url,
                "version": version,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
        )
    for i, name in enumerate(LAYERS):
        vector(name, i)
    subprocess.run(
        ["node", "--expose-gc", "--max-old-space-size=4096", str(ROOT / "scripts/build_atlas.mjs"), str(IN)],
        check=True,
    )
    tmp = IN / "earth.luma"
    if tmp.exists():
        tmp.unlink()
    db = sqlite3.connect(tmp)
    db.executescript("""
      PRAGMA page_size=1024;
      CREATE TABLE tiles(z INTEGER,x INTEGER,y INTEGER,data BLOB,PRIMARY KEY(z,x,y)) WITHOUT ROWID;
      CREATE TABLE cities(id INTEGER PRIMARY KEY,row INTEGER,col INTEGER,lat REAL,lon REAL,name TEXT,ascii_name TEXT,country TEXT,pop INTEGER);
      CREATE TABLE extras(name TEXT PRIMARY KEY,data BLOB);
    """)
    with db:
        tiles(db)
        gazetteer(db)
    assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    db.close()
    tmp.replace(OUT / "earth.luma")
    (ROOT / "docs/atlas.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print("atlas bytes", (OUT / "earth.luma").stat().st_size)


if __name__ == "__main__":
    build()
