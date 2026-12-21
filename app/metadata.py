"""Fast, read-only identification and conservative pairing. Never renames an original."""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import struct
import uuid
from collections import defaultdict
from functools import lru_cache

from . import livp
from .classify import display_date, identify
from .gpsmeta import remember
from .quicktime import read_movie
from .stillmeta import read_header

PHOTOS = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".webp", ".avif", ".tif", ".tiff", ".bmp"}
CLIPS = {".mov", ".m4v", ".mp4"}
LOOSE = PHOTOS | CLIPS
ALL = LOOSE | {".livp"}
MAKER = b"Apple iOS\0\x00\x01"
DATE = re.compile(rb"(?:19|20)\d\d:\d\d:\d\d \d\d:\d\d:\d\d\x00")
UUID = re.compile(r"[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}")


def uid(*parts):
    return hashlib.blake2b(
        "\x00".join(map(str, parts)).encode("utf-8", "surrogatepass"), digest_size=16
    ).hexdigest()


def apple_id(b, wanted=17):
    """Apple MakerNote tag 17 stores the asset ID. Other UUIDs can refer to bursts or edits."""
    start = 0
    for _ in range(12):
        i = b.find(MAKER, start)
        if i < 0:
            return ""
        start = i + 12
        if b[i + 12 : i + 14] not in (b"MM", b"II") or i + 16 > len(b):
            continue
        endian = ">" if b[i + 12 : i + 14] == b"MM" else "<"
        n = struct.unpack_from(endian + "H", b, i + 14)[0]
        for j in range(i + 16, min(i + 16 + min(2048, n) * 12, len(b) - 11), 12):
            tag, ty, count, ofs = struct.unpack_from(endian + "HHII", b, j)
            if tag == wanted and 36 <= count <= 60 and ty in (2, 7):
                val = b[i + ofs : i + ofs + 36].decode("ascii", "replace")
                if UUID.fullmatch(val):
                    return val.upper()
    return ""


def apple_note(value: str):
    txt = str(uuid.UUID(value)).upper().encode("ascii") + b"\x00"
    return MAKER + b"MM" + struct.pack(">HHHIII", 1, 17, 2, len(txt), 32, 0) + txt


def capture_date(date):
    if date:
        try:
            return dt.datetime.fromisoformat(
                date[:19].replace(":", "-", 2) if date[4] == ":" else date[:19]
            ).isoformat(timespec="seconds")
        except (ValueError, IndexError, TypeError):
            pass
    return ""


def normalize_date(date, fallback):
    captured = capture_date(date)
    if captured:
        return captured
    try:
        return dt.datetime.fromtimestamp(fallback).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return "1970-01-01T00:00:00"


def _still_tags(path, data, meta):
    meta["cid"] = apple_id(data)
    burst = apple_id(data, 11)
    if burst:
        meta["burst"] = burst
    found = DATE.findall(data)
    if found:
        meta["date"] = found[min(1, len(found) - 1)][:-1].decode()
    identify(path, data, meta)


def _movie_tags(m):
    names = ("cid", "date", "duration", "cover", "sound", "width", "height", "codec", "metaSpan")
    result = {k: m[k] for k in names if k in m}
    if not UUID.fullmatch(m.get("cid", "")):
        result["cid"] = ""
    return result


def _package_tags(path, meta):
    pack, data, movie = livp.headers(path, meta)
    meta["livp"] = pack
    _still_tags(path.with_suffix(pack["ext"]), data, meta)
    if movie:
        clip = _movie_tags(movie)
        both = bool(meta["cid"] and clip["cid"])
        if both and meta["cid"] != clip["cid"]:
            pack.update(status="conflict", issue="LIVP 内的照片与短片配对标识冲突")
            return
        clip["date"] = capture_date(clip.get("date"))
        clip["dated"] = bool(clip["date"])
        # A unique pair in one package has stronger evidence than two loose
        # same-name files. Never claim an Apple ID match without both tags.
        pack.update(status="id" if both else "package", motion=clip)


def extract(path, stat, *, buffer=None):
    ext = path.suffix.lower()
    meta = {"cid": "", "date": "", "err": False}
    try:
        if ext == ".livp":
            _package_tags(path, meta)
        elif not stat.st_size:
            raise ValueError("empty")
        elif ext in PHOTOS:
            data = read_header(path, stat, meta)
            remember(path, stat, meta, data, buffer)
            _still_tags(path, data, meta)
        else:
            m = read_movie(path, include_frames=False, remember_span=True)
            if not m:
                raise ValueError("not quicktime")
            if buffer is not None and m.get("gps"):
                buffer.put(path, stat, m["gps"].encode("utf8"))
            meta.update(_movie_tags(m))
    except (OSError, ValueError, struct.error, ArithmeticError, IndexError) as exc:
        meta["err"] = True
        if ext == ".livp":
            issue = str(exc) if isinstance(exc, livp.PackageError) else livp.INVALID
            meta["livp"] = {"status": "error", "issue": issue}
    captured = capture_date(meta.get("date"))
    meta["dated"] = bool(captured)
    meta["date"] = captured or normalize_date("", stat.st_mtime)
    return meta


def entry(path, stat, meta):
    return {
        **meta,
        "path": path,
        "still": path.suffix.lower() in PHOTOS or "livp" in meta,
        "stamp": stat.st_mtime_ns,
        "inode": stat.st_ino,
        "device": stat.st_dev,
        "size": stat.st_size,
        "key": os.path.normcase(str(path.with_suffix(""))).casefold(),
        "id": uid(path, stat.st_mtime_ns, stat.st_size),
    }


def originals(item):
    """One physical file for a LIVP, still, or video. Two for a loose Live Photo."""
    photo, clip = item["_file"], item["_clip"]
    return (photo, clip) if clip and clip["path"] != photo["path"] else (photo,)


@lru_cache(maxsize=24)
def drive_id(anchor):
    if os.name == "nt":
        import ctypes

        n = ctypes.c_uint32()
        if ctypes.windll.kernel32.GetVolumeInformationW(
            str(anchor), None, 0, ctypes.byref(n), None, None, None, 0
        ):
            return str(n.value)
    return anchor


def join_files(records, root):
    """Prefer exact local IDs, then globally unambiguous IDs. Never pair conflicting IDs.
    A filename-only match is an unconfirmed candidate and needs user approval before export.
    """
    drive_id.cache_clear()
    byname = defaultdict(list)
    bycid = defaultdict(list)
    for item in records:
        if "livp" in item:
            continue
        byname[item["key"]].append(item)
        if item["cid"]:
            bycid[item["cid"]].append(item)
    pairs = {}
    used = set()
    issue = {}

    def attempt(group, reason):
        group = [r for r in group if r["id"] not in used]
        a = [f for f in group if f["still"]]
        b = [f for f in group if not f["still"]]
        if not a or not b:
            return
        if len(a) != 1 or len(b) != 1:
            for r in group:
                issue[r["id"]] = "ambiguous"
            return
        photo, mov = a[0], b[0]
        if reason == "name":
            if photo["cid"] and mov["cid"]:
                issue[photo["id"]] = issue[mov["id"]] = "conflict"
                return
            if not (0.20 <= mov.get("duration", 0) <= 10) or photo["err"] or mov["err"]:
                return
            if (
                photo["path"].suffix.lower() not in (".heic", ".heif", ".jpg", ".jpeg")
                or mov["path"].suffix.lower() != ".mov"
            ):
                return
            if photo["id"] in issue or mov["id"] in issue:
                return
        pairs[photo["id"]] = (mov, reason)
        used.update([photo["id"], mov["id"]])

    for group in byname.values():
        for cid in {r["cid"] for r in group if r["cid"]}:
            attempt([r for r in group if r["cid"] == cid], "id")
    for group in bycid.values():
        attempt(group, "id")
    for group in byname.values():
        attempt(group, "name")
    items = []
    for f in records:
        if f["id"] in used and not f["still"]:
            continue
        movie, pair = pairs.get(f["id"], (None, None))
        pack = f.get("livp")
        if pack:
            pair = pack["status"]
            if "motion" in pack:
                # Both logical resources refer to the same physical file.
                movie = {**f, **pack["motion"], "still": False}
        kind = "live" if movie else ("photo" if f["still"] else "video")
        m = movie or (f if not f["still"] else {})
        status = pair or issue.get(f["id"]) or ("error" if f["err"] else "missing" if f["cid"] else "")
        date = f["date"] if f["dated"] or not movie or not movie.get("dated") else movie["date"]
        path = f["path"]
        # Volume identity + drive-relative path survives a drive-letter change
        # and selecting a different parent folder. Do not reuse the record of a replaced file.
        absolute = path.absolute()
        part = str(absolute.relative_to(absolute.anchor))
        media_id = uid(
            drive_id(absolute.anchor),
            os.path.normcase(part),
            f["size"],
            f["stamp"],
            f.get("cid"),
            m.get("size"),
            m.get("stamp"),
            m.get("cid"),
            *([pack.get("signature")] if pack else []),
        )
        items.append(
            {
                "id": media_id,
                "kind": kind,
                "name": path.name,
                "folder": str(path.parent.relative_to(f.get("_root", root))),
                "date": date,
                "shot": f.get("shot", "") if kind == "photo" else "",
                "why": f.get("why", "") if kind == "photo" else "",
                "shotDate": display_date(path, f)[0] if kind == "photo" else date,
                "dateFrom": display_date(path, f)[1]
                if kind == "photo"
                else ("拍摄时间" if f["dated"] or m.get("dated") else "文件时间"),
                "burst": f.get("burst") is not None,
                "landscape": f.get("width", 0) > f.get("height", 0) if kind == "photo" else False,
                "dated": bool(f.get("dated") or m.get("dated")),
                "size": f["size"] + (movie["size"] if movie and not pack else 0),
                **({"livp": True, "livpIssue": pack.get("issue", "")} if pack else {}),
                "status": status,
                "seconds": m.get("duration", 0),
                "sound": m.get("sound", False),
                "originalKey": m.get("cover"),
                "_file": f,
                "_clip": m,
            }
        )
    return sorted(items, key=lambda f: (f["date"], f["name"]), reverse=True)
