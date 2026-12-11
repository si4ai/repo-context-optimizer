"""rco.ci.suspect_archive: a package archive read into memory, never extracted (card 1498, step 1).

Every archive is built in memory here; none is a committed file.
"""
from __future__ import annotations

import builtins
import hashlib
import io
import os
import stat
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rco.ci import suspect_archive as A  # noqa: E402

TAR_MODES = ("w", "w:gz", "w:bz2", "w:xz")


def make_zip(files: dict[str, bytes] | None = None, extra=(), compress=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compress) as z:
        for name, body in (files or {}).items():
            info = zipfile.ZipInfo("x")
            info.filename = name  # set after init: ZipInfo rewrites a backslash on Windows
            info.compress_type = compress
            z.writestr(info, body)
        for info, body in extra:
            z.writestr(info, body)
    return buf.getvalue()


def mark_encrypted(data: bytes, name: str) -> bytes:
    """Set the encrypted flag in the central directory entry for `name` (writestr clears it)."""
    out = bytearray(data)
    i = data.rfind(b"PK\x01\x02")
    while i != -1:
        n = int.from_bytes(data[i + 28 : i + 30], "little")
        if data[i + 46 : i + 46 + n] == name.encode():
            out[i + 8] |= 0x1
            return bytes(out)
        i = data.rfind(b"PK\x01\x02", 0, i)
    raise AssertionError(name)


def zip_entry(name: str, mode: int = 0) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo("x")
    info.filename = name
    info.external_attr = mode << 16
    return info


def make_tar(files: dict[str, bytes] | None = None, extra=(), mode: str = "w") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as t:
        for name, body in (files or {}).items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            t.addfile(info, io.BytesIO(body))
        for info, body in extra:
            t.addfile(info, io.BytesIO(body) if body is not None else None)
    return buf.getvalue()


def tar_entry(name: str, kind: bytes, link: str = "") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = link
    return info


def both(files: dict[str, bytes], extra_zip=(), extra_tar=()):
    """The same archive as a zip and as each kind of tar."""
    yield "zip", make_zip(files, extra_zip)
    for m in TAR_MODES:
        yield m, make_tar(files, extra_tar, m)


# --- the happy path

@pytest.mark.parametrize("kind", ("zip",) + TAR_MODES)
def test_reads_every_file_with_its_sha256(kind):
    files = {"pkg/a.py": b"print(1)\n", "pkg/data.bin": bytes(range(256)), "setup.py": b""}
    data = make_zip(files) if kind == "zip" else make_tar(files, mode=kind)
    got = A.extract(data)
    assert {m.path: m.data for m in got.members} == files
    for m in got.members:
        assert m.sha256 == hashlib.sha256(files[m.path]).hexdigest()
    assert got.total_bytes == sum(map(len, files.values()))
    assert got.skipped == ()


def test_names_are_normalized_and_the_root_names_no_file():
    got = A.extract(make_tar({"./pkg//a.py": b"a", "./": b"", ".": b""}))
    assert [m.path for m in got.members] == ["pkg/a.py"]


def test_directories_are_not_files():
    z = make_zip(extra=[(zip_entry("pkg/", stat.S_IFDIR | 0o755), b"")])
    t = make_tar(extra=[(tar_entry("pkg", tarfile.DIRTYPE), None)])
    for data in (z, t):
        got = A.extract(data)
        assert got.members == () and got.skipped == ()


# --- path escapes are refused, not read

ESCAPES = ["../evil.py", "a/../../evil.py", "a/b/../../../evil.py", "/etc/evil", "C:/evil", "c:\\evil",
           "..\\evil", "a\\b", "\\\\srv\\share\\evil", "//abs/evil", "..", "a/../.."]


@pytest.mark.parametrize("name", ESCAPES)
def test_escaping_names_are_refused_and_listed(name):
    for kind, data in both({name: b"payload", "ok.py": b"fine"}):
        got = A.extract(data)
        assert [m.path for m in got.members] == ["ok.py"], kind
        assert got.skipped == (A.Skipped(name, "escape"),), kind
        assert got.total_bytes == len(b"fine"), "a refused member is not read"


def test_safe_path_keeps_harmless_dots():
    assert A.safe_path("a/./b/..c/d.") == "a/b/..c/d."
    assert A.safe_path("...") == "..."
    assert A.safe_path("ab:c") == "ab:c"
    assert A.safe_path("a:b/c") is None  # drive-relative on Windows
    assert A.safe_path("") == ""


def test_safe_path_refuses_a_nul():
    assert A.safe_path("a/b\x00.py") is None
    # zipfile and tarfile both cut a name at the NUL, so it cannot reach safe_path from an archive today


# --- links and special files are skipped

def test_symlink_is_skipped_in_a_zip_and_a_tar():
    z = make_zip({"real.txt": b"x"}, [(zip_entry("link", stat.S_IFLNK | 0o777), b"/etc/hostname")])
    t = make_tar({"real.txt": b"x"}, [(tar_entry("link", tarfile.SYMTYPE, "/etc/hostname"), None)])
    for data in (z, t):
        got = A.extract(data)
        assert [m.path for m in got.members] == ["real.txt"]
        assert got.skipped == (A.Skipped("link", "symlink"),)


def test_hardlink_and_special_files_are_skipped_in_a_tar():
    t = make_tar({"real.txt": b"x"}, [
        (tar_entry("hard", tarfile.LNKTYPE, "real.txt"), None),
        (tar_entry("fifo", tarfile.FIFOTYPE), None),
        (tar_entry("dev", tarfile.CHRTYPE), None),
    ])
    got = A.extract(t)
    assert [m.path for m in got.members] == ["real.txt"]
    assert got.skipped == (A.Skipped("hard", "hardlink"), A.Skipped("fifo", "special"), A.Skipped("dev", "special"))


def test_zip_device_and_encrypted_members_are_skipped():
    z = make_zip({"real.txt": b"x"}, [(zip_entry("dev", stat.S_IFCHR | 0o600), b""),
                                      (zip_entry("secret.bin", stat.S_IFREG | 0o644), b"cipher")])
    got = A.extract(mark_encrypted(z, "secret.bin"))
    assert [m.path for m in got.members] == ["real.txt"]
    assert got.skipped == (A.Skipped("dev", "special"), A.Skipped("secret.bin", "encrypted"))


def test_a_link_is_never_followed_to_its_target():
    t = make_tar({"target.txt": b"TARGET"}, [(tar_entry("link", tarfile.SYMTYPE, "target.txt"), None)])
    got = A.extract(t)
    assert [m.path for m in got.members] == ["target.txt"]  # one copy, from the file itself


# --- caps and bombs

@pytest.mark.parametrize("kind", ("zip",) + TAR_MODES)
def test_total_bytes_cap_is_exact(kind):
    files = {"a": b"x" * 60, "b": b"y" * 40}
    data = make_zip(files) if kind == "zip" else make_tar(files, mode=kind)
    assert A.extract(data, max_total=100).total_bytes == 100
    with pytest.raises(A.ArchiveLimit) as e:
        A.extract(data, max_total=99)
    assert (e.value.which, e.value.limit) == ("total_bytes", 99)


@pytest.mark.parametrize("kind", ("zip",) + TAR_MODES)
def test_a_bomb_stops_at_the_cap(kind):
    zeros = bytes(8 * 1024 * 1024)
    data = make_zip({"big": zeros}) if kind == "zip" else make_tar({"big": zeros}, mode=kind)
    if kind in ("zip", "w:gz", "w:bz2", "w:xz"):
        assert len(data) < 100_000, "the fixture is a real compression bomb"
    with pytest.raises(A.ArchiveLimit) as e:
        A.extract(data, max_total=64 * 1024)
    assert e.value.which == "total_bytes"


def test_a_bomb_across_many_small_members_stops_at_the_cap():
    files = {f"f{i}": bytes(1024) for i in range(50)}
    for _, data in both(files):
        with pytest.raises(A.ArchiveLimit) as e:
            A.extract(data, max_total=10 * 1024)
        assert e.value.which == "total_bytes"


class Endless:
    """A stream with no end, and a count of what was asked of it."""

    def __init__(self):
        self.served = 0

    def read(self, n=-1):
        assert n > 0, "an unbounded read would never return"
        self.served += n
        return b"\x00" * n


def test_read_capped_counts_the_bytes_it_reads_not_a_header():
    s = Endless()
    assert A.read_capped(s, 1000) is None
    assert 1000 < s.served <= 1000 + A.CHUNK
    s = Endless()
    assert A.read_capped(s, 0) is None
    assert s.served == 1
    assert A.read_capped(io.BytesIO(b"abc"), 3) == b"abc"
    assert A.read_capped(io.BytesIO(b""), 0) == b""


def test_a_header_larger_than_the_cap_is_refused_before_any_read():
    t = make_tar({"big": bytes(5000)})
    r = A._Reader(max_total=1000, max_members=10)

    class Boom:
        def read(self, n=-1):
            raise AssertionError("read a member the header already put over the cap")

    with pytest.raises(A.ArchiveLimit):
        r.take("big", 5000, Boom())
    assert A.extract(t, max_total=5000).total_bytes == 5000


@pytest.mark.parametrize("kind", ("zip",) + TAR_MODES)
def test_member_count_cap_is_exact(kind):
    files = {f"f{i}": b"" for i in range(4)}
    data = make_zip(files) if kind == "zip" else make_tar(files, mode=kind)
    assert len(A.extract(data, max_members=4).members) == 4
    with pytest.raises(A.ArchiveLimit) as e:
        A.extract(data, max_members=3)
    assert (e.value.which, e.value.limit) == ("members", 3)


def test_directories_links_and_refused_names_count_as_members():
    z = make_zip({"../x": b""}, [(zip_entry("d/", stat.S_IFDIR | 0o755), b""),
                                 (zip_entry("l", stat.S_IFLNK | 0o777), b"t")])
    t = make_tar({"../x": b""}, [(tar_entry("d", tarfile.DIRTYPE), None),
                                 (tar_entry("l", tarfile.SYMTYPE, "t"), None)])
    for data in (z, t):
        assert A.extract(data, max_members=3).members == ()
        with pytest.raises(A.ArchiveLimit):
            A.extract(data, max_members=2)


def test_a_cap_hit_returns_nothing_not_a_partial_package():
    data = make_tar({"a": b"x" * 10, "b": b"y" * 10})
    with pytest.raises(A.ArchiveLimit):
        got = A.extract(data, max_total=15)
        pytest.fail(f"a partial result came back: {got}")


def test_default_caps_are_set():
    assert A.MAX_TOTAL_BYTES == 128 * 1024 * 1024 and A.MAX_MEMBERS == 20_000
    sig = A.extract.__defaults__
    assert sig == (A.MAX_TOTAL_BYTES, A.MAX_MEMBERS)


# --- not an archive

@pytest.mark.parametrize("data", [b"", b"just text", b"PK\x03\x04" + b"\x00" * 10, os.urandom(2048)])
def test_bytes_that_are_not_an_archive_raise(data):
    with pytest.raises(A.ArchiveError):
        A.extract(data)


def test_a_truncated_archive_raises_archive_error():
    z = make_zip({"a": b"x" * 5000})
    t = make_tar({"a": os.urandom(5000)}, mode="w:gz")
    for data in (z[: len(z) // 2], t[: len(t) // 2]):
        with pytest.raises(A.ArchiveError):
            A.extract(data)


def test_a_cap_error_is_an_archive_error():
    assert issubclass(A.ArchiveLimit, A.ArchiveError)


# --- nothing is written, imported or run

def test_nothing_is_written_to_disk(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "mkfifo", raising=False)  # as on Windows
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    names = {"pkg/a.py": b"a", "../evil.py": b"e", "/abs/evil": b"e", "..\\evil": b"e", "C:/evil": b"e"}
    links = [(tar_entry("lnk", tarfile.SYMTYPE, "../evil"), None), (tar_entry("hl", tarfile.LNKTYPE, "pkg/a.py"), None)]
    archives = [make_zip(names), *(make_tar(names, links, m) for m in TAR_MODES)]
    before = set(os.listdir(tmp_path))

    def refuse(*a, **k):
        raise AssertionError(f"disk write attempted: {a[:1]}")

    with monkeypatch.context() as m:
        calls = [(builtins, "open"), (io, "open"), (os, "open"), (os, "mkdir"), (os, "makedirs"),
                 (os, "symlink"), (os, "link"), (os, "mkfifo"), (os, "rename"), (os, "replace"),
                          (tarfile.TarFile, "extract"), (tarfile.TarFile, "extractall"),
                          (zipfile.ZipFile, "extract"), (zipfile.ZipFile, "extractall"),
                 (Path, "write_bytes"), (Path, "write_text"), (Path, "mkdir")]
        for mod, attr in calls:
            if hasattr(mod, attr):  # os.mkfifo does not exist on Windows
                m.setattr(mod, attr, refuse)
        for data in archives:
            got = A.extract(data)
            assert [x.path for x in got.members] == ["pkg/a.py"]
    assert os.listdir(cwd) == []
    assert set(os.listdir(tmp_path)) == before
    assert not (tmp_path / "evil.py").exists() and not Path("/abs/evil").exists()


def test_a_member_is_only_bytes_never_run_or_imported(tmp_path, monkeypatch):
    marker = "_rco_archive_test_ran"
    body = f"import sys\nsys.modules[{marker!r}] = True\nraise SystemExit(9)\n".encode()
    monkeypatch.chdir(tmp_path)
    files = {"setup.py": body, "pkg/__init__.py": body, "pkg/__main__.py": body, "conftest.py": body}
    for _, data in both(files):
        got = A.extract(data)
        assert {m.path: m.data for m in got.members} == files
    assert marker not in sys.modules
    assert "pkg" not in sys.modules
    assert list(tmp_path.iterdir()) == []
