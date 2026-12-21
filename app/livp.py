"""Read a single still/short movie from a LIVP package. Never use ZIP names as disk paths."""

import io
import os
import stat
import struct
import tempfile
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pillow_heif
from PIL import Image

from .quicktime import read_movie_stream
from .stillmeta import read_header

STILLS = {".heic", ".heif", ".jpg", ".jpeg"}
MOVIES = {".mov", ".mp4"}
MIB = 1024 * 1024
MAX_ENTRIES = 64
MAX_TOTAL = 256 * MIB
MAX_STILL = 64 * MIB
MAX_MOVIE = 192 * MIB
INVALID = "LIVP 文件损坏或格式不受支持"
BAD_STILL = "LIVP 内的照片无法读取"
CHANGED = "LIVP 原件已变化，请刷新图库"
READ_ERRORS = (zipfile.BadZipFile, EOFError, zlib.error, struct.error, UnicodeError, RuntimeError, OSError)


class PackageError(ValueError):
    """A safe message for a single bad package, without internal file names."""


class _Reader(io.BufferedReader):
    # ZipFile reads the central directory into memory before we can count its
    # entries. Limit this initial read too, including a forged ZIP64 length.
    opening = True

    def read(self, size=-1):
        if self.opening:
            count = size if size >= 0 else os.fstat(self.fileno()).st_size - self.tell()
            if count > 256 * 1024:
                raise PackageError("LIVP 文件目录过大")
        return super().read(size)


def _select(archive):
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL:
        raise PackageError("LIVP 内的文件过多或过大")
    photos, videos = [], []
    for member in entries:
        name = member.orig_filename.replace("\\", "/")
        path = PureWindowsPath(name)
        if (
            path.anchor
            or ":" in name
            or "\0" in name
            or ".." in path.parts
            or stat.S_ISLNK(member.external_attr >> 16)
        ):
            raise PackageError("LIVP 包含不安全的文件路径")
        if member.flag_bits & 1:
            raise PackageError("暂不支持加密的 LIVP")
        if member.is_dir() or path.name.startswith("._") or "__macosx" in name.lower().split("/"):
            continue
        ext = path.suffix.lower()
        if ext not in STILLS | MOVIES:
            continue
        if member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise PackageError("不支持此 LIVP 的压缩方式")
        if member.compress_type == zipfile.ZIP_STORED and member.compress_size != member.file_size:
            raise PackageError(INVALID)
        if member.file_size > (MAX_STILL if ext in STILLS else MAX_MOVIE):
            raise PackageError("LIVP 内的照片或短片过大")
        (photos if ext in STILLS else videos).append(member)
    if not photos:
        raise PackageError("LIVP 内缺少 HEIC 或 JPEG 照片")
    if len(photos) != 1:
        raise PackageError("LIVP 内有多张照片，无法确定封面")
    return photos[0], videos


def _signature(info):
    return [PureWindowsPath(info.filename).suffix.lower(), info.file_size, info.CRC]


@contextmanager
def _package(path, expected=None):
    try:
        with _Reader(io.FileIO(path, "rb")) as source:
            if os.fstat(source.fileno()).st_size > MAX_TOTAL + MIB:
                raise PackageError("LIVP 文件过大")
            with zipfile.ZipFile(source) as archive:
                source.opening = False
                photo, videos = _select(archive)
                signature = [_signature(photo), *map(_signature, videos)]
                if expected is not None and signature != expected:
                    raise PackageError(CHANGED)
                yield archive, photo, videos, signature
    except PackageError:
        raise
    except (*READ_ERRORS, ValueError, IndexError, OverflowError) as exc:
        raise PackageError(INVALID) from exc


def _movie(archive, member, *, frames):
    with archive.open(member) as stream:
        return read_movie_stream(stream, member.file_size, include_frames=frames)


def _still(stream, length, tags):
    """Require a real image header, without decoding pixels or reading the whole movie."""
    prefix = stream.read(12)
    stream.seek(0)
    if prefix.startswith(b"\xff\xd8\xff"):
        ext = ".jpg"
        try:
            with Image.open(stream, formats=("JPEG",)) as image:
                tags.update(width=image.width, height=image.height)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise PackageError(BAD_STILL) from exc
        stream.seek(0)
    elif pillow_heif.is_supported(prefix):
        ext = ".heic"
    else:
        raise PackageError(BAD_STILL)
    sample = read_header(Path("still" + ext), SimpleNamespace(st_size=length), tags, stream=stream)
    tags.pop("metaSpan", None)
    # For HEIF, read_header looks up ispe in the image's property container.
    if not (tags.get("width") and tags.get("height")):
        raise PackageError(BAD_STILL)
    return ext, sample


def headers(path, tags, expected=None):
    """Stream just the needed headers. Offsets and GPS bytes belong to members, not the outer file."""
    with _package(path, expected) as (archive, photo, videos, signature):
        with archive.open(photo) as stream:
            ext, sample = _still(stream, photo.file_size, tags)
        pack = {"signature": signature, "ext": ext}
        movie = {}
        if not videos:
            pack.update(status="missing", issue="LIVP 内缺少短片")
        elif len(videos) > 1:
            pack.update(status="ambiguous", issue="LIVP 内有多段短片，无法确定配对")
        else:
            try:
                movie = _movie(archive, videos[0], frames=False)
            except (*READ_ERRORS, ValueError, IndexError, ArithmeticError):
                movie = {}
            if not (movie.get("width") and movie.get("height") and 0 < movie["duration"] <= 60):
                pack.update(status="missing", issue="LIVP 内的短片损坏或不受支持")
                movie = {}
        return pack, sample, movie


def movie_details(record):
    with _package(record["path"], record["livp"]["signature"]) as (archive, _, videos, _):
        if len(videos) != 1:
            raise PackageError(CHANGED)
        return _movie(archive, videos[0], frames=True)


def _copy(archive, member, target):
    # Bound actual writes independently of the central directory. Sequential
    # reads also check the ZIP CRC before a decoder can see the file.
    remaining = member.file_size
    with archive.open(member) as src, target.open("xb") as dst:
        while chunk := src.read(256 * 1024):
            remaining -= len(chunk)
            if remaining < 0:
                raise PackageError(INVALID)
            dst.write(chunk)
    if remaining:
        raise PackageError(INVALID)
    return target


@contextmanager
def resources(item, *, still=True, motion=True):
    """Give path-based codecs short-lived private inputs. Catalog paths always stay physical."""
    record = item["_file"]
    pack = record.get("livp")
    if not pack:
        yield item
        return
    if "signature" not in pack:
        raise PackageError(pack["issue"])
    with tempfile.TemporaryDirectory(prefix=".luma-livp-") as folder:
        media = dict(item)
        with _package(record["path"], pack["signature"]) as (archive, photo, videos, _):
            if still:
                name = "still.jpg" if pack["ext"] == ".jpg" else "still.heic"
                p = _copy(archive, photo, Path(folder) / name)
                media["_file"] = {**record, "path": p}
            if motion and item["_clip"]:
                if len(videos) != 1 or "issue" in pack:
                    raise PackageError(CHANGED)
                p = _copy(archive, videos[0], Path(folder) / "motion.mov")
                media["_clip"] = {**item["_clip"], "path": p}
        yield media
