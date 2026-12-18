"""Bounded metadata-only position reads for the background photo index."""

import struct
from types import SimpleNamespace

from PIL import Image

from .stillmeta import read_header


def saved_span(record, max_bytes):
    """An optional offset from an earlier scan of the same file fingerprint.

    No value means the location of the tag is unknown. An empty span denotes
    known absence. Stale, invalid and older hints take the normal fallback.
    """
    span = record.get("metaSpan")
    if span == []:
        return b""
    if not isinstance(span, list) or len(span) != 2 or not all(type(i) is int for i in span):
        return None
    pos, length = span
    if pos < 0 or not 0 < length <= max_bytes or pos + length > record["size"]:
        return None
    with record["path"].open("rb") as f:
        f.seek(pos)
        body = f.read(length)
    if len(body) != length:
        raise OSError("文件读取不完整")
    return body


def _packet(tiff):
    """Copy at most 51 undecoded bytes from a conventional TIFF GPS IFD.

    A packet can live in the current scan's memory, never in the file index.
    Unusual EXIF encodings return None and still use the Pillow fallback.
    """
    order = "<" if tiff[:2] == b"II" else ">"
    short = struct.Struct(order + "H").unpack_from
    long = struct.Struct(order + "I").unpack_from
    entry = struct.Struct(order + "HHII").unpack_from

    def ifd(at):
        count = short(tiff, at)[0]
        if count > 1024 or at + 2 + 12 * count > len(tiff):
            raise ValueError("Invalid EXIF directory")
        return range(at + 2, at + 2 + 12 * count, 12)

    for offset in ifd(long(tiff, 4)[0]):
        if short(tiff, offset)[0] != 34853:
            continue
        _, fmt, n, gps = entry(tiff, offset)
        if fmt != 4 or n != 1:
            return None
        out = {}
        for pos in ifd(gps):
            key, fmt, n, value = entry(tiff, pos)
            if key in (1, 3):
                if fmt != 2 or n != 2 or tiff[pos + 9] != 0:
                    return None
                out[key] = tiff[pos + 8 : pos + 9]
            elif key in (2, 4):
                if fmt != 5 or n != 3 or value + 24 > len(tiff):
                    return None
                out[key] = tiff[value : value + 24]
        if len(out) != 4:
            return None
        return tiff[:1] + out[1] + out[3] + out[2] + out[4]
    return b""


def compact(body):
    if not body:
        return b""
    starts = [i for signature in (b"II*\x00", b"MM\x00*") if (i := body.find(signature)) >= 0]
    if not starts:
        return None
    try:
        return _packet(body[min(starts) :])
    except (ValueError, struct.error, IndexError):
        return None


def unpack(raw):
    if not raw:
        return {}
    dms = struct.Struct(("<" if raw[:1] == b"I" else ">") + "6I").unpack_from

    def read(offset):
        a, b, c, d, e, f = dms(raw, offset)
        return a / b, c / d, e / f

    try:
        return {1: raw[1:2], 2: read(3), 3: raw[2:3], 4: read(27)}
    except ZeroDivisionError:
        return {}


def coordinates(body):
    packed = compact(body)
    if packed is not None:
        return unpack(packed)
    starts = [i for signature in (b"II*\x00", b"MM\x00*") if (i := body.find(signature)) >= 0]
    if not starts:
        return {}
    ex = Image.Exif()
    ex.load(b"Exif\x00\x00" + body[min(starts) :])
    return ex.get_ifd(34853)


def embedded_span(body, ext):
    """Look only inside the bytes the gallery has already read.

    No EXIF before the first PNG image chunk is not proof of absence:
    eXIf can appear later. In that case a subsequent scan still checks it.
    """
    if ext == ".png" and body.startswith(b"\x89PNG\r\n\x1a\n"):
        at = 8
        while at + 8 <= len(body):
            n, kind = struct.unpack_from(">I4s", body, at)
            if kind == b"eXIf" and at + 12 + n <= len(body) and n:
                return [at + 8, n]
            if kind == b"IEND":
                break
            at += 12 + n
    if ext == ".webp" and body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        at = 12
        while at + 8 <= len(body):
            kind, n = struct.unpack_from("<4sI", body, at)
            if kind == b"EXIF" and at + 8 + n <= len(body) and n:
                return [at + 8, n]
            at += 8 + n + (n % 2)
    return None


def remember(path, st, meta, body, buffer):
    ext = path.suffix.lower()
    if ext in (".png", ".webp"):
        span = embedded_span(body, ext)
        if not span:
            return
        meta["metaSpan"] = span
        body = body[span[0] : span[0] + span[1]]
    if not meta.get("metaSpan"):
        return
    # A TIFF directory with no GPSInfo entry cannot carry a GPS IFD.
    if b"\x88\x25" not in body and b"\x25\x88" not in body:
        meta["metaSpan"] = []
    elif buffer is not None:
        packet = compact(body)
        if packet == b"":
            meta["metaSpan"] = []
        else:
            buffer.put(path, st, packet)


def _chunk_gps(record):
    """Skip PNG pixel streams, including when an EXIF chunk follows the image."""
    path = record["path"]
    png = path.suffix.lower() == ".png"
    length = record["size"]
    with path.open("rb") as f:
        if png:
            if f.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError("Invalid PNG")
        else:
            head = f.read(12)
            if head[:4] != b"RIFF" or head[8:12] != b"WEBP":
                raise ValueError("Invalid WebP")
        offset = f.tell()
        for _ in range(8192):
            if offset + 8 > length:
                break
            f.seek(offset)
            if png:
                size, tag = struct.unpack(">I4s", f.read(8))
                next_offset = offset + size + 12
            else:
                tag, size = struct.unpack("<4sI", f.read(8))
                next_offset = offset + size + 8 + (size % 2)
            if next_offset > length:
                raise ValueError("Truncated image chunk")
            if tag == b"IEND":
                return {}
            if tag in (b"eXIf", b"EXIF"):
                if size > 2 * 1024 * 1024:
                    raise ValueError("EXIF too large")
                return coordinates(f.read(size))
            if (
                png
                and tag in (b"tEXt", b"zTXt", b"iTXt")
                and f.read(min(size, 32)).startswith(b"Raw profile type exif")
            ):
                # Rare ImageMagick profiles require a decoder-specific path.
                with Image.open(path) as im:
                    return im.getexif().get_ifd(34853)
            offset = next_offset
        if png or offset != length:
            raise ValueError("Incomplete image metadata")
    return {}


def photo_gps(record):
    path = record["path"]
    if "_packet" in record:
        return unpack(record["_packet"])
    if path.suffix.lower() in (".heic", ".heif", ".avif", ".jpg", ".jpeg"):
        body = saved_span(record, 2 * 1024 * 1024)
        if body is None:
            body = read_header(path, SimpleNamespace(st_size=record["size"]))
        return coordinates(body)
    if path.suffix.lower() in (".png", ".webp"):
        body = saved_span(record, 2 * 1024 * 1024)
        if body is not None:
            return coordinates(body)
        return _chunk_gps(record)
    if path.suffix.lower() in (".tif", ".tiff"):
        with Image.open(path) as im:
            return im.getexif().get_ifd(34853)
    return {}


class HeaderBuffer:
    """Bounded, session-only reuse of data already read by normal import.

    No path or bytes are serialized. A refresh, closing, clearing locations
    or completing location processing drops this temporary buffer.
    """

    LIMIT = 65536

    def __init__(self):
        self._raw = {}

    def put(self, path, st, data):
        if data and len(data) <= 128 and len(self._raw) < self.LIMIT:
            self._raw[(path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)] = data

    def attach(self, item):
        def packet(record):
            if not record:
                return record
            data = self._raw.get(
                (record["path"], record.get("device"), record.get("inode"), record["size"], record["stamp"])
            )
            return record if data is None else {**record, "_packet": data}

        primary = packet(item["_file"])
        clip = primary if item["_file"] is item["_clip"] else packet(item["_clip"])
        return {**item, "_file": primary, "_clip": clip}
