"""Bounded ISOBMFF reader for Apple camera MOV files and a timed-metadata writer."""

import datetime as dt
import os
import struct
from pathlib import Path

CID_KEY = b"com.apple.quicktime.content.identifier"
TIME_KEY = b"com.apple.quicktime.still-image-time"
DATE_KEY = b"com.apple.quicktime.creationdate"
GPS_KEY = b"com.apple.quicktime.location.ISO6709"


def u(b, n=0):
    return struct.unpack_from(">I", b, n)[0]


def boxes(b, start=0):
    """Yield type and payload. Sizes include their header. Never trust a declared length."""
    i = start
    while i + 8 <= len(b):
        size, kind = struct.unpack_from(">I4s", b, i)
        h = 8
        if size == 1:
            if i + 16 > len(b):
                return
            size, h = struct.unpack_from(">Q", b, i + 8)[0], 16
        if size == 0:
            size = len(b) - i
        if size < h or i + size > len(b):
            return
        yield kind, b[i + h : i + size]
        i += size


def get(b, *kinds):
    for k in kinds:
        b = next((data for kind, data in boxes(b) if kind == k), b"")
        if not b:
            return b""
    return b


def find_moov(f, end=None):
    if end is None:
        end = f.seek(0, 2)
    start = 0
    for _ in range(10000):
        if start + 8 > end:
            break
        f.seek(start)
        size, kind = struct.unpack(">I4s", f.read(8))
        hdr = 8
        if size == 1:
            hdr, size = 16, struct.unpack(">Q", f.read(8))[0]
        if size == 0:
            size = end - start
        if size < hdr or start + size > end:
            break
        if kind == b"moov" and size < 64 * 1024 * 1024:
            return start, f.read(size - hdr)
        start += size
    return 0, b""


def info(meta):
    for skip in (0, 4):
        keys = get(meta[skip:], b"keys")
        if len(keys) < 8:
            continue
        values = [x for _, x in boxes(keys, 8)]
        out = {}
        for key, x in boxes(get(meta[skip:], b"ilst")):
            i = u(key)
            if 1 <= i <= len(values):
                out[values[i - 1]] = get(x, b"data")[8:][:512].decode("utf8", "replace").strip("\x00 ")
        return out
    return {}


def timescale(md):
    if len(md) < 20:
        return 0, 0
    return struct.unpack_from(">IQ" if md[0] == 1 else ">II", md, 20 if md[0] == 1 else 12)


def track_offset(track, scale, tscale):
    elst = get(track, b"edts", b"elst")
    if len(elst) < 20:
        return 0.0
    fmt = ">QqI" if elst[0] else ">IiI"
    offset = 0.0
    pos = 8
    for _ in range(min(64, u(elst, 4))):
        if pos + struct.calcsize(fmt) > len(elst):
            break
        size, t, _rate = struct.unpack_from(fmt, elst, pos)
        if t != -1:
            return offset - t / tscale
        offset += size / scale
        pos += struct.calcsize(fmt)
    return offset


def _table(payload, signed=False):
    out = []
    if len(payload) < 8:
        return out
    for i in range(8, min(len(payload) - 7, 8 + min(4096, u(payload, 4)) * 8), 8):
        # iPhone cameras also write signed composition offsets in version 0 MOVs.
        n, v = struct.unpack_from(">Ii" if signed else ">II", payload, i)
        if n > 4096 - len(out):
            return []
        out.extend([v] * n)
    return out


def frame_times(stbl, scale, offset):
    deltas = _table(get(stbl, b"stts"))
    offsets = _table(get(stbl, b"ctts"), True)
    if len(offsets) != len(deltas):
        offsets = [0] * len(deltas)
    pts = []
    t = 0
    for delta, cts in zip(deltas, offsets):
        sec = (t + cts) / scale + offset
        if sec >= -0.001:
            pts.append(round(max(0, sec), 6))
        t += delta
    return sorted(set(pts))


def read_movie(path, *, include_frames=True, locations_only=False, remember_span=False):
    with open(path, "rb") as f:
        return read_movie_stream(
            f, include_frames=include_frames, locations_only=locations_only, remember_span=remember_span
        )


def read_movie_stream(f, size=None, *, include_frames=True, locations_only=False, remember_span=False):
    # A known length avoids inflating a compressed LIVP member just to seek to EOF.
    _, moov = find_moov(f, size)
    moov_start = f.tell() - len(moov)
    if not moov:
        return {}
    md = info(get(moov, b"meta")) or info(get(moov, b"udta", b"meta"))
    mvhd = get(moov, b"mvhd")
    scale, duration = timescale(mvhd)
    if not scale:
        return {}
    if locations_only:
        return {"gps": md.get(GPS_KEY, "")}
    date = md.get(DATE_KEY, "")
    if not date and len(mvhd) >= 20:
        c = struct.unpack_from(">Q" if mvhd[0] else ">I", mvhd, 4)[0]
        if 2_360_000_000 < c < 6_000_000_000:
            date = (dt.datetime(1904, 1, 1) + dt.timedelta(seconds=c)).isoformat()
    m = {
        "cid": md.get(CID_KEY, "").upper(),
        "date": date,
        "duration": round(duration / scale, 5),
        "gps": md.get(GPS_KEY, ""),
        "sound": False,
        "cover": None,
        "width": 0,
        "height": 0,
        "frames": [],
    }
    if remember_span:
        # Remember just a byte offset and length in the media index. Coordinates
        # are read for the places index only when a geographic view is opened.
        raw = m["gps"].encode("utf-8")
        if not raw:
            m["metaSpan"] = []
        elif len(raw) <= 512 and (at := moov.find(raw)) >= 0:
            m["metaSpan"] = [moov_start + at, len(raw)]
    for kind, track in boxes(moov):
        if kind != b"trak":
            continue
        mdia = get(track, b"mdia")
        typ = get(mdia, b"hdlr")[8:12]
        tscale, _ = timescale(get(mdia, b"mdhd"))
        if not tscale:
            continue
        # Timeline editing needs every presentation timestamp. Bulk indexing
        # just needs the cover track, geometry, audio and identifiers.
        offset = track_offset(track, scale, tscale) if include_frames or typ == b"meta" else 0
        stbl = get(mdia, b"minf", b"stbl")
        stsd = get(stbl, b"stsd")
        if typ == b"soun":
            m["sound"] = True
        elif typ == b"vide" and not m["width"]:
            h = get(track, b"tkhd")
            if len(h) >= 44:
                w, ht = struct.unpack_from(">II", h, len(h) - 8)
                if u(h, len(h) - 44) == 0:
                    w, ht = ht, w
                m.update(width=w >> 16, height=ht >> 16, codec=stsd[12:16].decode("ascii", "replace"))
            if include_frames and m["duration"] <= 100:
                m["frames"] = [v for v in frame_times(stbl, tscale, offset) if v < m["duration"]]
        elif typ == b"meta" and TIME_KEY in stsd:
            m["cover"] = round(max(0, offset), 6)
    return m


def pack(fmt, *args):
    return struct.pack(">" + fmt, *args)


def atom(kind, b=b""):
    return pack("I", len(b) + 8) + kind + b


def add_still_time(path: Path, seconds: float):
    """Add a QuickTime mdta/mebx timed sample for the chosen cover.
    Only operates on our temporary FFmpeg output (moov at EOF). No raw input files.
    """
    with open(path, "r+b") as f:
        pos, b = find_moov(f)
        if not b or pos + len(b) + 8 != os.fstat(f.fileno()).st_size or pos > 0xFFFFFFFF - 16:
            raise ValueError("临时视频的容器结构不适合写入实况标记")
        mv = get(b, b"mvhd")
        scale, dur = timescale(mv)
        tid = u(mv, len(mv) - 4)
        if not tid or not scale or not dur:
            raise ValueError("临时视频缺少时标")
        video_tid = 1
        for k, t in boxes(b):
            if k == b"trak" and get(t, b"mdia", b"hdlr")[8:12] == b"vide":
                hdr = get(t, b"tkhd")
                video_tid = u(hdr, 20 if hdr[0] else 12)
                break
        at = min(dur - 1, max(0, round(seconds * scale)))
        dticks = max(1, min(dur - at, round(scale / 30)))
        sample = atom(pack("I", 1), b"\xff")
        data = atom(b"mdat", sample)
        zeros = b"\0" * 8
        matrix = pack("9I", 65536, 0, 0, 0, 65536, 0, 0, 0, 1073741824)
        tkhd = atom(b"tkhd", pack("6I", 3, 0, 0, tid, 0, at + dticks) + zeros * 2 + matrix + zeros)
        entries = ([pack("IiI", at, -1, 65536)] if at else []) + [pack("IiI", dticks, 0, 65536)]
        edts = atom(b"edts", atom(b"elst", pack("II", 0, len(entries)) + b"".join(entries)))
        tref = atom(b"tref", atom(b"cdsc", pack("I", video_tid)))
        mdhd = atom(b"mdhd", pack("5IHH", 0, 0, 0, scale, dticks, 0x55C4, 0))

        def handler(sub, typ, name):
            return atom(b"hdlr", pack("I", 0) + sub + typ + b"appl" + zeros + bytes([len(name)]) + name)

        meta = handler(b"mhlr", b"meta", b"Core Media Metadata")
        dinf = atom(b"dinf", atom(b"dref", pack("II", 0, 1) + atom(b"alis", pack("I", 1))))
        gmhd = atom(b"gmhd", atom(b"gmin", pack("I6H", 0, 64, 32768, 32768, 32768, 0, 0)))
        keyd = atom(b"keyd", b"mdta" + TIME_KEY)
        keys = atom(b"keys", atom(pack("I", 1), keyd + atom(b"dtyp", pack("II", 0, 65))))
        stsd = atom(b"stsd", pack("II", 0, 1) + atom(b"mebx", pack("II", 0, 1) + keys))
        stbl = atom(
            b"stbl",
            stsd
            + atom(b"stts", pack("4I", 0, 1, 1, dticks))
            + atom(b"stsc", pack("5I", 0, 1, 1, 1, 1))
            + atom(b"stsz", pack("III", 0, len(sample), 1))
            + atom(b"stco", pack("III", 0, 1, pos + 8)),
        )
        minf = atom(b"minf", gmhd + handler(b"dhlr", b"alis", b"Data Handler") + dinf + stbl)
        track = atom(b"trak", tkhd + edts + tref + atom(b"mdia", mdhd + meta + minf))
        updated = b.replace(atom(b"mvhd", mv), atom(b"mvhd", mv[:-4] + pack("I", tid + 1)), 1)
        # Apple camera files put QuickTime movie metadata directly under moov.
        # FFmpeg writes an ISO FullBox inside udta. Move only the verified mdta
        # payload and leave the existing media offsets untouched.
        raw = get(updated, b"udta", b"meta")
        metadata = b""
        if raw and CID_KEY in raw and not get(updated, b"meta"):
            qt = raw[4:] if raw[:4] == bytes(4) else raw
            if CID_KEY in info(qt):
                metadata = atom(b"meta", qt)
                rest = b"".join(atom(k, v) for k, v in boxes(get(updated, b"udta")) if k != b"meta")
                updated = b"".join(atom(k, v) for k, v in boxes(updated) if k != b"udta")
                if rest:
                    updated += atom(b"udta", rest)
        f.seek(pos)
        f.write(data + atom(b"moov", updated + track + metadata))
        f.truncate()
