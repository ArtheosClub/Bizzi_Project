import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from app.v1_product_custody import ProductCustodyError, read_credential


@pytest.fixture
def credential():
    # pytest's default tmp path can have a shared or symlinked ancestor.
    with TemporaryDirectory(prefix="bizzi-custody-fixture-", dir=Path.home().resolve()) as scratch:
        path = Path(scratch) / "private" / "fixture"
        path.parent.mkdir(mode=0o700)
        path.write_bytes(b"a0" * 32 + b"\n")
        path.chmod(0o600)
        yield path


def read(path, **options):
    return read_credential(str(path), **({"expected_uid": os.geteuid()} | options))


def refuses(path, **options):
    with pytest.raises(ProductCustodyError) as caught:
        read(path, **options)
    assert str(caught.value) == "V1 product credential refused"
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_exact_payload(credential):
    assert read(credential, max_bytes=65) == b"a0" * 32


@pytest.mark.parametrize("data", [
    b"a" * 64, b"a" * 63 + b"\n", b"a" * 65 + b"\n", b"A" * 64 + b"\n",
    b"g" * 64 + b"\n", b"a" * 63 + b"\r\n", b"a" * 64 + b"\n\n",
])
def test_exact_encoding(credential, data):
    credential.write_bytes(data)
    refuses(credential)


def test_short_positive_reads(credential, monkeypatch):
    native = os.read
    monkeypatch.setattr(os, "read", lambda fd, size: native(fd, min(size, 2)))
    assert read(credential) == b"a0" * 32


@pytest.mark.parametrize(
    "raw",
    [b"", b"\n", b"a b", b"a\r\n", b"a\n\n", b"a\xff", b"a\x00", b"x" * 4097],
)
def test_refuses_bad_payloads(credential, raw):
    credential.write_bytes(raw)
    refuses(credential)


def test_refuses_lf_that_exceeds_bound(credential):
    refuses(credential, max_bytes=64)


@pytest.mark.parametrize("bound", [True, 0, -1, 4097, 1.0, "20"])
def test_refuses_invalid_bounds(credential, bound):
    refuses(credential, max_bytes=bound)


@pytest.mark.parametrize("uid", [True, 0, -1, 1.0, "1"])
def test_refuses_invalid_uids(credential, uid):
    refuses(credential, expected_uid=uid)


def test_refuses_different_uid_and_path_object(credential):
    refuses(credential, expected_uid=os.geteuid() + 1)
    with pytest.raises(ProductCustodyError):
        read_credential(credential, expected_uid=os.geteuid())


@pytest.mark.parametrize(
    "path",
    ["relative/file", "/", "/file", "//a/b", "/a//b", "/a/./b", "/a/../b", "/a/b/", "/a/\0b"],
)
def test_refuses_noncanonical_path(path):
    refuses(path)


@pytest.mark.parametrize("level", [0, 1, 2])
def test_refuses_symlink_at_any_level(credential, level):
    outer = credential.parent.parent
    if level == 0:
        link = outer / "outer-alias"
        link.symlink_to(outer, target_is_directory=True)
        path = link / credential.relative_to(outer)
    elif level == 1:
        link = outer / "parent-alias"
        link.symlink_to(credential.parent, target_is_directory=True)
        path = link / credential.name
    else:
        path = credential.with_name("leaf-alias")
        path.symlink_to(credential)
    refuses(path)


@pytest.mark.parametrize("mode", [0o720, 0o702, 0o1777])
def test_refuses_writable_ancestor(credential, mode):
    credential.parent.parent.chmod(mode)
    try:
        refuses(credential)
    finally:
        credential.parent.parent.chmod(0o700)


@pytest.mark.parametrize(("which", "mode"), [("parent", 0o711), ("leaf", 0o640), ("leaf", 0o1600)])
def test_refuses_wrong_mode(credential, which, mode):
    target = credential.parent if which == "parent" else credential
    target.chmod(mode)
    try:
        refuses(credential)
    finally:
        target.chmod(0o700 if which == "parent" else 0o600)


def _with_stat_changes(info, **changes):
    fields = (
        "st_dev", "st_ino", "st_uid", "st_gid", "st_mode", "st_nlink",
        "st_size", "st_mtime_ns", "st_ctime_ns",
    )
    return SimpleNamespace(**({field: getattr(info, field) for field in fields} | changes))


@pytest.mark.parametrize("level", [0, 1, 2])
def test_refuses_wrong_owner(credential, monkeypatch, level):
    target = [credential.parent.parent, credential.parent, credential][level].stat()
    native = os.fstat

    def wrong_owner(fd):
        info = native(fd)
        if (info.st_dev, info.st_ino) == (target.st_dev, target.st_ino):
            return _with_stat_changes(info, st_uid=os.geteuid() + 1)
        return info

    monkeypatch.setattr(os, "fstat", wrong_owner)
    refuses(credential)


def test_refuses_hardlink(credential):
    os.link(credential, credential.with_name("other"))
    refuses(credential)


@pytest.mark.parametrize("kind", ["directory", "fifo"])
def test_refuses_special_files_before_open(credential, monkeypatch, kind):
    target = credential.with_name("special")
    if kind == "fifo":
        os.mkfifo(target, 0o600)
    else:
        target.mkdir()
    native = os.open

    def forbid_special_open(path, flags, *args, **kwargs):
        assert path != target.name
        return native(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", forbid_special_open)
    refuses(target)


@pytest.mark.parametrize("scenario", ["eof", "extra", "read_error"])
def test_read_refusal_cleans_descriptors_and_exception(credential, monkeypatch, scenario):
    native_open, native_read, native_close = os.open, os.read, os.close
    opened, closed = [], []

    def tracked_open(path, flags, *args, **kwargs):
        fd = native_open(path, flags, *args, **kwargs)
        opened.append(fd)
        return fd

    def tracked_close(fd):
        closed.append(fd)
        native_close(fd)

    def inconsistent_read(fd, size):
        if scenario == "read_error":
            raise OSError("private diagnostic", str(credential), b"synthetic-token")
        if scenario == "eof":
            return b""
        return native_read(fd, size) or b"x"

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", tracked_open)
        patch.setattr(os, "close", tracked_close)
        patch.setattr(os, "read", inconsistent_read)
        try:
            raise RuntimeError("unrelated private diagnostic")
        except RuntimeError:
            refuses(credential)
    assert opened and opened[::-1] == closed


@pytest.mark.parametrize(
    "field",
    ["st_ino", "st_mode", "st_uid", "st_gid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns"],
)
def test_refuses_changed_final_metadata(credential, monkeypatch, field):
    native = os.fstat
    observations = 0

    def changed_metadata(fd):
        nonlocal observations
        info = native(fd)
        if stat.S_ISREG(info.st_mode):
            observations += 1
            if observations == 2:
                return _with_stat_changes(info, **{field: getattr(info, field) + 1})
        return info

    monkeypatch.setattr(os, "fstat", changed_metadata)
    refuses(credential)
    assert observations == 2


def test_refuses_entry_descriptor_mismatch(credential, monkeypatch):
    native = os.fstat

    def wrong_inode(fd):
        info = native(fd)
        if stat.S_ISREG(info.st_mode):
            return _with_stat_changes(info, st_ino=info.st_ino + 1)
        return info

    monkeypatch.setattr(os, "fstat", wrong_inode)
    refuses(credential)


def test_unsupported_descriptor_api_fails_closed(credential, monkeypatch):
    native = os.open

    def without_dir_fd(path, flags, *args, dir_fd=None, **kwargs):
        if dir_fd is not None:
            raise NotImplementedError("descriptor-relative operation unavailable")
        return native(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", without_dir_fd)
    refuses(credential)


def test_does_not_read_environment(credential, monkeypatch):
    class ForbiddenEnvironment:
        def __getitem__(self, _name):
            raise AssertionError("environment read")

        get = __getitem__

    with monkeypatch.context() as patch:
        patch.setattr(os, "environ", ForbiddenEnvironment())
        patch.setattr(os, "getenv", ForbiddenEnvironment().get)
        assert read(credential) == b"a0" * 32
