"""Optional companion to scripts.build_localities. Offline GeoNames / association data only."""

import json
import math
import re
import sqlite3
import zlib
from collections import defaultdict
from contextlib import closing

from .build_localities import ATLAS, DATA, SPECIAL, han, records


def _names():
    names = defaultdict(set)
    for province in json.loads((DATA / "pcas-code.json").read_text("utf8")):
        for city in province["children"]:
            for county in city["children"]:
                if county["name"] == "市辖区":
                    continue
                for unit in [county, *county.get("children", [])]:
                    full = unit["name"].removesuffix("办事处")
                    if len(full) > 14:
                        continue
                    stem = re.sub(r"(街道|区|市|县|镇|乡)$", "", full)
                    label = county["name"] if unit is county else county["name"] + " · " + full
                    for alias in {full, stem}:
                        if len(alias) >= 2:
                            names[city["code"], alias].add(label)
    return names


def _cn(r, names, code):
    terms = han(r[3])
    if not terms:
        return None
    district = r[7] in ("ADM3", "PPLA3")
    for word in sorted(terms, key=len, reverse=True):
        options = names.get((code, word))
        if options and len(options) == 1:
            name = next(iter(options))
            if district == (" · " not in name):
                return name, 2 if district else 1
    # A standalone township name never implies a particular county.
    if district:
        return None
    name = next((n for n in terms if n.endswith(("街道", "乡", "镇"))), terms[0])
    if len(name) < 2 or name.endswith(("市", "县", "省", "区")):
        return None
    return name, 1 if name.endswith(("街道", "乡", "镇")) else 0


def build_names(regions, region_id, fallback):
    # Bin small public blocks so a lookup need not decompress the whole gazetteer.
    names = _names()
    cells = defaultdict(set)
    metros = {"22": "1101", "23": "3101", "28": "1201", "33": "5001"}
    codes = {v: metros.get(k[3:], k.rsplit(".", 1)[-1]) for k, v in regions.items() if k.startswith("CN.")}
    for cc in ("CN", "JP", "TW", *SPECIAL, "CA"):
        for r in records(cc):
            kind = r[7]
            if kind not in ("ADM3", "PPLA3", "ADM4", "PPLA4", "PPLX"):
                continue
            parent = regions.get(region_id(cc, r)) if cc != "CA" else None
            y, x = round(float(r[4]), 5), round(float(r[5]), 5)
            if not (-90 < y < 90 and -180 < x < 180):
                continue
            if cc == "CN":
                # Some township centres lack a parent code in the dump. Use
                # public settlement votes only if the township also matches
                # exactly one entry in that city's administrative directory.
                candidate = parent or fallback(y, x, cc)
                entry = _cn(r, names, codes.get(candidate, ""))
                if not entry:
                    continue
                name, tier = entry
                if " · " in name:
                    parent = candidate
            else:
                terms = han(r[3])
                name = terms[0] if terms else r[1]
                tier = 2 if kind in ("ADM3", "PPLA3") else 0
            if not 2 <= len(name) <= 26:
                continue
            key = (math.floor(y * 4) + 360) * 1440 + math.floor(x * 4) + 720
            cells[key].add((y, x, name, tier, cc, parent or 0))
    out = ATLAS / "route-names.luma"
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE areas(cell INTEGER PRIMARY KEY, names BLOB NOT NULL)")
        for key, rows in sorted(cells.items()):
            raw = json.dumps(sorted(rows), ensure_ascii=False, separators=(",", ":")).encode()
            db.execute("INSERT INTO areas VALUES(?, ?)", (key, zlib.compress(raw, 9)))
        db.commit()
        out.write_bytes(db.serialize())
    print("route names", sum(map(len, cells.values())), "cells", len(cells), "bytes", out.stat().st_size)
