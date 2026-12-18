"""Prepare the offline city hierarchy and transport reference points.

Optional build using public files in docs/localities.json and CA.zip from docs/atlas.json.
Run after scripts.build_atlas. Never reads photos or the user's catalog.
python -m pip install --target work/travel-052/tools pypinyin==0.55.0
"""

import base64
import csv
import gzip
import hashlib
import json
import math
import re
import sqlite3
import struct
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "work/map-data/regions"
DATA = ROOT / "work/travel-052"
ATLAS = ROOT / "app/atlas"
SOURCES = {
    BASE / "CN.zip": "https://download.geonames.org/export/dump/CN.zip",
    BASE / "HK.zip": "https://download.geonames.org/export/dump/HK.zip",
    BASE / "MO.zip": "https://download.geonames.org/export/dump/MO.zip",
    BASE / "TW.zip": "https://download.geonames.org/export/dump/TW.zip",
    DATA / "JP.zip": "https://download.geonames.org/export/dump/JP.zip",
    DATA
    / "pcas-code.json": "https://raw.githubusercontent.com/modood/Administrative-divisions-of-China/master/dist/pcas-code.json",
    DATA / "airports.csv": "https://davidmegginson.github.io/ourairports-data/airports.csv",
}
# GeoNames ADM1 identifiers for direct-administered municipalities. County
# labels in these areas should resolve to the municipality itself.
METRO = {"22": "北京", "23": "上海", "28": "天津", "33": "重庆"}
SPECIAL = {"HK": "香港", "MO": "澳门"}
HAN = re.compile(r"^[\u3400-\u9fff]{1,20}$")


def han(text):
    return [word for word in text.split(",") if HAN.fullmatch(word)]


def stem(name):
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", name).lower())


def cnshort(name):
    return re.sub(r"(市|地区|特别行政区)$", "", name)


def jpname(aliases):
    candidates = han(aliases)
    kana = next((s for s in aliases.split(",") if re.fullmatch(r"[\u3040-\u30ff\u3400-\u9fff]+市", s)), "")
    # Prefer an administrative name to old or abbreviated alternatives.
    return next(
        (
            s
            for s in candidates
            if len(s) > 1 and s.endswith(("市", "府", "都", "区", "县", "県", "郡", "町"))
        ),
        kana or (candidates[0] if candidates else ""),
    )


def records(cc):
    src = DATA if cc == "JP" else BASE
    with zipfile.ZipFile(src / (cc + ".zip")) as archive:
        for row in archive.open(cc + ".txt"):
            yield row.decode("utf8").rstrip("\n").split("\t")


def build():
    sys.path.insert(0, str(DATA / "tools"))
    from pypinyin import lazy_pinyin

    with closing(sqlite3.connect((ATLAS / "earth.luma").as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        indexed = {
            gid: (name, english, cc, lat, lon, pop)
            for gid, name, english, cc, lat, lon, pop in db.execute(
                "SELECT id,name,ascii_name,country,lat,lon,pop FROM cities WHERE country IN ('CN','HK','MO','TW','JP')"
            )
        }
    official = {}
    counties = defaultdict(set)
    divisions = defaultdict(set)
    domestic_aliases = defaultdict(set)
    direct = set()
    for province in json.loads((DATA / "pcas-code.json").read_text("utf8")):
        for city in province["children"]:
            tag = city["code"]
            if "直辖县" in city["name"]:
                direct.update(c["name"] for c in city.get("children", []))
                continue
            official[tag] = cnshort(province["name"] if city["name"] in ("市辖区", "县") else city["name"])
            for c in city.get("children", []):
                if c["name"] == "市辖区":
                    continue
                counties[tag].add(c["name"])
                domestic_aliases[c["name"]].add((tag, c["name"]))
                if not c.get("children"):
                    continue
                for unit in [c, *c["children"]]:
                    full = unit["name"]
                    name = re.sub("(街道办事处|街道|区|市|县|镇|乡)$", "", full)
                    if not name:
                        continue
                    token = "".join(lazy_pinyin(name))
                    label = c["name"] if unit is c else c["name"] + " · " + full.removesuffix("办事处")
                    divisions[(tag, token)].add(label)
                    if len(name) >= 2:
                        domestic_aliases[name].add((tag, label))

    def region_id(cc, r):
        if cc in SPECIAL:
            return cc
        if cc == "CN" and r[10] in METRO:
            return "CN." + r[10]
        if not r[11]:
            return None
        return cc + "." + r[10] + "." + r[11]

    adm = {}
    jp_pref = {}
    seats = defaultdict(list)
    subnames = defaultdict(list)
    members = {}
    samples = Counter()
    stations = set()
    for cc in ("CN", "HK", "MO", "TW", "JP"):
        for r in records(cc):
            gid = int(r[0])
            kind = r[7]
            key = region_id(cc, r)
            x, y = float(r[5]), float(r[4])
            if kind in ("RSTN", "RSTP"):
                stations.add((round(y, 4), round(x, 4)))
            if cc == "JP" and kind == "ADM1":
                jp_pref[r[10]] = jpname(r[3])
            if cc == "CN" and kind in ("ADM3", "ADM4", "PPLA3", "PPLA4") and key:
                zh = han(r[3])
                if zh:
                    proper = next((alias for alias in zh if alias in counties[r[11]]), None)
                    s = proper or next(
                        (n for n in zh if n.endswith(("街道", "镇", "区", "市", "县")) and len(n) > 1), zh[0]
                    )
                    subnames[(key, stem(re.sub(" (Qu|Shi|Xian|Jiedao|Zhen|Xiang)$", "", r[2])))].append(
                        (y, x, s)
                    )
            if gid in indexed:
                members[gid] = (key, r[2], r[3], kind)
            if key is None:
                continue
            if kind == "ADM2" or kind == "ADM1" and key in ("CN.22", "CN.23", "CN.28", "CN.33"):
                adm[key] = r
            if kind in ("PPLC", "PPLA", "PPLA2", "PPLA3", "PPL") and gid in indexed:
                seats[key].append(gid)
            if r[6] == "P" and not kind.endswith("H") and x and y:
                samples[(math.floor(y * 20), math.floor(x * 20), key)] += 1

    regions = {}
    public = {}
    rank = {"PPLC": 0, "PPLA": 1, "PPLA2": 2, "PPLA3": 3, "PPL": 4}
    for key in sorted(set(adm) | set(seats) | set(SPECIAL)):
        v = adm.get(key)
        cc = key[:2]
        prov = key.split(".")[1] if "." in key else ""
        admin = key.split(".")[-1]
        name = ""
        if cc in SPECIAL:
            name = SPECIAL[cc]
        if cc == "CN":
            name = METRO.get(prov) or official.get(admin, "")
            if not name and v:
                zh = han(v[3])
                name = cnshort(next((n for n in zh if n in direct), ""))
                if not name:
                    name = cnshort(
                        next((n for n in zh if n.endswith(("市", "自治州", "地区", "盟")) and len(n) > 1), "")
                    )
        if cc == "TW" and v:
            names = han(v[3])
            name = next(
                (s.removesuffix("市") for s in names if s.endswith(("市", "縣", "县"))),
                names[0] if names else "",
            )
            name = name.replace("臺", "台")
        if cc == "JP" and v:
            jp = jpname(v[3])
            if re.search(r"[- ]shi$", v[2], re.IGNORECASE):
                name = jp.removesuffix("市")
            elif prov == "40" and re.search(r"[- ]ku$", v[2], re.IGNORECASE):
                name = "东京"
            else:
                pref = jp_pref.get(prov, "")
                name = re.sub(r"(県|县|府|都)$", "", pref) if pref else ""
        choices = seats[key]
        if not choices and not v:
            continue

        def priority(gid, target=name):
            candidate = indexed[gid]
            return (rank.get(members[gid][3], 5), candidate[0] != target, -candidate[5], gid)

        seat = min(choices, key=priority) if choices else None
        native = indexed.get(seat)
        if not name and seat and priority(seat)[0] <= 2:
            name = native[0]
        if not name:
            continue
        if native and (native[0] == name or priority(seat)[0] <= 2):
            canonical = seat
            lat, lon = native[3:5]
            english = native[1]
        elif v:
            canonical = -100000000 - int(v[0])
            lat, lon = round(float(v[4]), 5), round(float(v[5]), 5)
            english = v[2]
        else:
            continue
        public[canonical] = [name, cc, lat, lon, english]
        regions[key] = canonical
    # Tokyo wards share one identity. Keep independent towns as local
    # details when only a wider Japanese area has a usable name.
    aliases = {}
    for key, cid in regions.items():
        label, cc, *_ = public[cid]
        same = (key.split(".")[1] if cc == "JP" else cc, label)
        known = aliases.get(same)
        if (
            known is None
            or indexed.get(cid, ["", "", "", 0, 0, 0])[5] > indexed.get(known, ["", "", "", 0, 0, 0])[5]
        ):
            aliases[same] = cid
    for key, cid in list(regions.items()):
        name, cc, *_ = public[cid]
        if cc == "JP":
            regions[key] = aliases[(key.split(".")[1], name)]
    parents = {}
    for gid, (key, english, aliases, kind) in members.items():
        if not key or key not in regions:
            continue
        cid = regions[key]
        city = public[cid][0]
        old, _, cc, lat, lon, _ = indexed[gid]
        local = ""
        if gid != cid:
            if cc == "CN":
                code = key.split(".")[-1]
                if key.startswith("CN.") and len(key) == 5:
                    code = {"22": "1101", "23": "3101", "28": "1201", "33": "5001"}[key[3:]]
                district = next((n for n in han(aliases) if n in counties[code]), "")
                if not district:
                    simple = [
                        s
                        for s in counties[code]
                        if any(s.removesuffix(end) == old for end in ("区", "县", "市"))
                    ]
                    if len(simple) == 1:
                        district = simple[0]
                token = stem(re.sub(" (Qu|Shi|Jiedao|Zhen|Xian|Xiang)$", "", english))
                possible = divisions[(code, token)]
                if not district and len(possible) == 1:
                    district = next(iter(possible))
                nearby = subnames[(key, stem(english))]
                if not district and nearby:
                    d, s = min((abs(y - lat) + abs(x - lon), s) for y, x, s in nearby)
                    if d < 0.35 and not s.endswith("县") and not s.endswith("市"):
                        district = s
                local = district or (old if HAN.fullmatch(old) else "")
            elif cc == "JP":
                local = jpname(aliases) or (old if HAN.fullmatch(old) else "")
            else:
                local = old
        if local in (city, city + "市"):
            local = ""
        parents[gid] = [cid, local]
    # Sparse, five-hundredths-of-a-degree cells fill in unmatched locations
    # only near populated areas. Prefer explicit parent codes over proximity.
    votes = defaultdict(Counter)
    for (y, x, key), n in samples.items():
        if key in regions:
            votes[(y, x)][regions[key]] += n
    grid = []
    for (y, x), choices in votes.items():
        cid, count = choices.most_common(1)[0]
        if count * 2 > sum(choices.values()):
            grid.append((y, x, cid))
    grid.sort()

    def fallback(lat, lon, cc):
        x, y = math.floor(lon * 20), math.floor(lat * 20)
        choices = Counter()
        for i in range(y - 1, y + 2):
            for j in range(x - 1, x + 2):
                for cid, n in votes.get((i, j), {}).items():
                    if public[cid][1] == cc:
                        choices[cid] += n * (5 if x == j and y == i else 1)
        return choices.most_common(1)[0][0] if choices else None

    by_admin = {
        k.rsplit(".", 1)[1]: v for k, v in regions.items() if k.startswith("CN.") and k.count(".") == 2
    }
    from .build_route_names import build_names

    build_names(regions, region_id, fallback)
    if "--routes-only" in sys.argv:
        return
    for key, (old, english, cc, y, x, pop) in indexed.items():
        if key in parents:
            continue
        cid = fallback(y, x, cc)
        local = old if HAN.fullmatch(old) else ""
        if not cid and cc == "CN":
            # Island communities and very sparse areas occasionally lack
            # admin codes. Require a unique name AND a nearby parent seat.
            candidates = domestic_aliases.get(old) or domestic_aliases.get(old + "岛", set())
            if len(candidates) == 1:
                code, detail = next(iter(candidates))
                parent = by_admin.get(code)
                if parent and abs(public[parent][2] - y) + abs(public[parent][3] - x) < 3:
                    cid = parent
                    local = detail
        if cid:
            parents[key] = [cid, local if public[cid][0] != local else ""]
    airports = set()
    with (DATA / "airports.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (
                r["type"] in ("large_airport", "medium_airport")
                or r["scheduled_service"] == "yes"
                and r["type"] == "small_airport"
            ):
                airports.add((round(float(r["latitude_deg"]), 4), round(float(r["longitude_deg"]), 4)))
    # A sorted, compact index of public settlement cells. The runtime needs
    # one 64-bit word per cell instead of hundreds of thousands of objects.
    cells = bytearray()
    for y, x, cid in grid:
        cells.extend(struct.pack("<Q", (((y + 1800) * 7200 + x + 3600) << 32) + (cid + 2**31)))
    result = {
        "version": 1,
        "cities": public,
        "parents": parents,
        "areas": base64.b64encode(cells).decode(),
        "airports": sorted(airports),
        "stations": sorted(stations),
    }
    packed = gzip.compress(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    (ATLAS / "localities.gz").write_bytes(packed)
    manifest = [
        {
            "file": path.relative_to(ROOT / "work").as_posix(),
            "url": url,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        for path, url in SOURCES.items()
    ]
    (ROOT / "docs/localities.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf8", newline="\n"
    )
    print(
        "parents",
        len(parents),
        "of",
        len(indexed),
        "cities",
        len(public),
        "cells",
        len(grid),
        "hubs",
        len(airports),
        len(stations),
        "bytes",
        len(packed),
    )


if __name__ == "__main__":
    build()
