"""A safe, in-memory reader for a package archive (card 1498, step 1).

`extract(data)` reads a zip or a tar (plain, gzip, bzip2 or xz) from bytes and
returns every regular file as bytes in memory, with a sha256 of each.

  - Nothing is written to disk. No member is extracted, installed, imported
    or run; a member is only read as bytes.
  - A symlink, a hardlink, a device or a fifo is skipped, never followed.
  - A member whose name could leave the archive root is refused (not read):
    an absolute path, a `..` component, a drive letter, a backslash or a NUL.
  - Two caps stop a bomb: the total uncompressed bytes and the member count.
    The bytes are counted as they are read, not taken from a header, so a
    header that lies cannot lift the cap. A cap hit raises ArchiveLimit and
    returns nothing, so a partial read is never mistaken for the package.
  - The sha256 is for a cache key and for dedupe only; it is never compared
    with a list of known files.

A skipped or refused member is listed in `Extracted.skipped` with the reason,
so a reviewer sees what rco did not read. Standard library only.
"""
from __future__ import annotations

import hashlib
import io
import stat
import tarfile
import zipfile
from dataclasses import dataclass
from typing import BinaryIO

MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_MEMBERS = 20_000
CHUNK = 64 * 1024


class ArchiveError(ValueError):
    """The bytes are not a readable zip or tar."""


class ArchiveLimit(ArchiveError):
    """A cap was hit. `which` is "total_bytes" or "members"."""

    def __init__(self, which: str, limit: int) -> None:
        super().__init__(f"archive over the {which} cap of {limit}")
        self.which = which
        self.limit = limit


@dataclass(frozen=True, slots=True)
class Member:
    path: str    # normalized, relative, "/" separated
    data: bytes
    sha256: str  # hex digest of data


@dataclass(frozen=True, slots=True)
class Skipped:
    path: str    # the name as the archive gave it
    why: str     # symlink, hardlink, special, encrypted or escape


@dataclass(frozen=True, slots=True)
class Extracted:
    members: tuple[Member, ...]
    skipped: tuple[Skipped, ...]
    total_bytes: int  # bytes actually read


def safe_path(name: str) -> str | None:
    """The normalized relative path for an archive name, or None when it could escape.

    "" is returned for the archive root itself ("./"), which names no file."""
    if "\\" in name or "\x00" in name or name.startswith("/") or name[1:2] == ":":
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if ".." in parts:
        return None
    return "/".join(parts)


def read_capped(fp: BinaryIO, budget: int) -> bytes | None:
    """Read fp to its end, counting the bytes actually returned.

    Returns None when the stream holds more than `budget` bytes, after reading
    at most budget + CHUNK of them. Header sizes play no part."""
    buf = bytearray()
    while True:
        chunk = fp.read(min(CHUNK, budget - len(buf) + 1))
        if not chunk:
            return bytes(buf)
        buf += chunk
        if len(buf) > budget:
            return None


class _Reader:
    def __init__(self, max_total: int, max_members: int) -> None:
        self.max_total = max_total
        self.max_members = max_members
        self.members: list[Member] = []
        self.skipped: list[Skipped] = []
        self.total = 0
        self.seen = 0

    def count(self) -> None:
        self.seen += 1
        if self.seen > self.max_members:
            raise ArchiveLimit("members", self.max_members)

    def take(self, name: str, declared: int, fp: BinaryIO) -> None:
        """Keep one regular file. `declared` is the header size, used only to refuse early:
        a tar skips a member by that size, so a huge refused member would still cost time.
        The cap itself counts the bytes read."""
        if declared > self.max_total - self.total:
            raise ArchiveLimit("total_bytes", self.max_total)
        path = safe_path(name)
        if path is None:
            self.skipped.append(Skipped(name, "escape"))
            return
        if not path:
            return
        data = read_capped(fp, self.max_total - self.total)
        if data is None:
            raise ArchiveLimit("total_bytes", self.max_total)
        self.total += len(data)
        self.members.append(Member(path, data, hashlib.sha256(data).hexdigest()))

    def done(self) -> Extracted:
        return Extracted(tuple(self.members), tuple(self.skipped), self.total)


def _zip_name(info: zipfile.ZipInfo) -> str:
    """The name as the archive stored it. On Windows zipfile rewrites a backslash in
    `filename` to `/`, so `a\\b` would read as `a/b` and pass the escape check;
    `orig_filename` keeps the stored bytes' name (cut at a NUL, as zipfile does)."""
    return info.orig_filename


def _zip_kind(info: zipfile.ZipInfo) -> str:
    mode = info.external_attr >> 16
    if info.is_dir():
        return "dir"
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_IFMT(mode) not in (0, stat.S_IFREG):  # a zip often keeps permission bits with no type bits
        return "special"
    if info.flag_bits & 0x1:
        return "encrypted"
    return "file"


def _read_zip(data: bytes, r: _Reader) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if len(infos) > r.max_members:
                raise ArchiveLimit("members", r.max_members)
            for info in infos:
                r.count()
                kind = _zip_kind(info)
                if kind == "dir":
                    continue
                if kind != "file":
                    r.skipped.append(Skipped(_zip_name(info), kind))
                    continue
                with z.open(info) as fp:
                    r.take(_zip_name(info), info.file_size, fp)
    except ArchiveError:
        raise
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError, ValueError) as e:
        raise ArchiveError(f"unreadable zip: {e}") from e


def _tar_kind(m: tarfile.TarInfo) -> str:
    if m.isdir():
        return "dir"
    if m.issym():
        return "symlink"
    if m.islnk():
        return "hardlink"
    return "file" if m.isreg() else "special"


def _read_tar(data: bytes, r: _Reader) -> None:
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t:
            for m in t:
                r.count()
                kind = _tar_kind(m)
                if kind == "dir":
                    continue
                if kind != "file":
                    r.skipped.append(Skipped(m.name, kind))
                    continue
                fp = t.extractfile(m)
                if fp is None:
                    r.skipped.append(Skipped(m.name, "special"))
                    continue
                r.take(m.name, m.size, fp)
    except ArchiveError:
        raise
    except (tarfile.TarError, EOFError, OSError, ValueError, zipfile.BadZipFile) as e:
        raise ArchiveError(f"unreadable tar: {e}") from e


def extract(data: bytes, max_total: int = MAX_TOTAL_BYTES, max_members: int = MAX_MEMBERS) -> Extracted:
    """Read a zip or tar from `data` into memory. Raises ArchiveError or ArchiveLimit."""
    r = _Reader(max_total, max_members)
    if zipfile.is_zipfile(io.BytesIO(data)):
        _read_zip(data, r)
    else:
        _read_tar(data, r)
    return r.done()
