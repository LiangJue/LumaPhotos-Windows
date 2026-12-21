"""Find the Exif entity using HEIF iinf/iloc. Avoid reading image tiles on slow disks."""

import struct
from contextlib import nullcontext

from .quicktime import boxes, get


def read_entity(meta):
    # HEIF item-info v2/v3 and item-location v0/v1/v2, data from local mdat extents.
    iinf = get(meta[4:], b"iinf")
    iloc = get(meta[4:], b"iloc")
    if len(iinf) < 6 or len(iloc) < 8:
        return []
    exif = set()
    for fourcc, entry in boxes(iinf, 6 if not iinf[0] else 8):
        if fourcc != b"infe" or len(entry) < 12 or entry[0] not in (2, 3):
            continue
        size = 2 if entry[0] == 2 else 4
        if entry[6 + size : 10 + size] == b"Exif":
            exif.add(int.from_bytes(entry[4 : 4 + size]))
    if not exif:
        return []
    version = iloc[0]
    if version > 2:
        return []
    offset, length = iloc[4] >> 4, iloc[4] & 15
    base, index = iloc[5] >> 4, (iloc[5] & 15 if version else 0)
    if max(offset, length, base, index) > 8 or not length:
        return []
    pos = 6

    def read(n):
        nonlocal pos
        if pos + n > len(iloc):
            raise ValueError("truncated iloc")
        v = int.from_bytes(iloc[pos : pos + n])
        pos += n
        return v

    id_size = 2 if version < 2 else 4
    item_count = read(id_size)
    for _ in range(min(item_count, 65536)):
        number = read(id_size)
        method = read(2) & 15 if version else 0
        external = read(2)
        start = read(base)
        count = read(2)
        if number not in exif or method or external or count > 64:
            pos += (index + offset + length) * count
            continue
        extents = []
        for _ in range(count):
            read(index)
            at = start + read(offset)
            extent = read(length)
            extents.append((at, extent))
        if 0 < sum(n for _, n in extents) <= 2 * 1024 * 1024:
            return extents
    return []


def read_header(path, stat, tags=None, *, stream=None):
    ext = path.suffix.lower()
    with path.open("rb") if stream is None else nullcontext(stream) as f:
        if ext in (".jpg", ".jpeg"):
            # Camera Exif appears in an APP1 segment preceding the compressed scan.
            sample = f.read(65536)
            pos = sample.find(b"Exif\0\0")
            if 4 <= pos:
                size = int.from_bytes(sample[pos - 2 : pos])
                if size > 2:
                    if tags is not None and pos + size - 2 <= stat.st_size:
                        tags["metaSpan"] = [pos, size - 2]
                    return (sample + f.read(max(0, pos + size - len(sample))))[pos : pos + size - 2]
            return sample
        if ext not in (".heic", ".heif", ".avif"):
            return f.read(32768)
        small = f.read(65536)
        try:
            meta = get(small, b"meta")
            if not meta and len(small) >= 65536:
                off = 0
                for _ in range(80):
                    if off + 8 > stat.st_size:
                        break
                    f.seek(off)
                    size, typ = struct.unpack(">I4s", f.read(8))
                    hdr = 8
                    if size == 1:
                        hdr = 16
                        size = struct.unpack(">Q", f.read(8))[0]
                    if size < hdr or off + size > stat.st_size:
                        break
                    if typ == b"meta" and size <= 2 * 1024 * 1024:
                        meta = f.read(size - hdr)
                        break
                    off += size
            if tags is not None and meta:
                props = get(meta[4:], b"iprp", b"ipco")
                sizes = [
                    struct.unpack_from(">II", v, 4) for k, v in boxes(props) if k == b"ispe" and len(v) >= 12
                ]
                if sizes:
                    width, height = max(sizes, key=lambda xy: xy[0] * xy[1])
                    if 0 < width < 100000 and 0 < height < 100000:
                        tags.update(width=width, height=height)
            spans = read_entity(meta)
            if spans and all(x + n <= stat.st_size for x, n in spans):
                if tags is not None and len(spans) == 1:
                    tags["metaSpan"] = list(spans[0])
                data = []
                for off, size in spans:
                    if off + size <= len(small):
                        data.append(small[off : off + size])
                    else:
                        f.seek(off)
                        data.append(f.read(size))
                return b"".join(data)
        except (ValueError, IndexError, struct.error, OverflowError):
            pass
        if b"Apple iOS" in small or stat.st_size <= len(small):
            return small
        f.seek(max(0, stat.st_size - 131072))
        return small + f.read(131072)
