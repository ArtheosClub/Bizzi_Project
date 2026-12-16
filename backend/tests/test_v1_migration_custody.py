import os
from types import SimpleNamespace

import pytest

from app import v1_migration_custody as custody


@pytest.fixture
def credential(tmp_path, monkeypatch):
    # Reuse the real stat/read calls on the fixture. The pinned ancestor
    # below / is represented by the fixture, independent of CI's TMPDIR mode.
    root = tmp_path.resolve()
    root.chmod(0o700)
    path = root / "synthetic-credential"
    path.write_bytes(b"a" * 64 + b"\n")
    path.chmod(0o600)
    real_open = os.open

    def open_from_fixture(name, flags, **kwargs):
        return real_open(root if name == "/" and not kwargs else name, flags, **kwargs)

    monkeypatch.setattr(custody.os, "open", open_from_fixture)
    binding = SimpleNamespace(
        path="/" + path.name, uid=os.geteuid(),
        chain=[custody._identity(item.stat()) for item in (root, path)],
        acl_pins=("directory-pin", "file-pin"),
    )
    # Introduce one private directory beneath the mocked root.
    private = root / "private"
    private.mkdir(mode=0o700)
    path = path.rename(private / path.name)
    binding.path = "/private/" + path.name
    binding.chain = tuple(custody._identity(item.stat()) for item in (root, private, path))
    binding.acl_pins = ("root-pin", "directory-pin", "file-pin")
    return path, binding


def test_private_fixed_record_and_descriptor_acl(credential):
    path, binding = credential
    calls = []

    def acl(fd, pin):
        calls.append((os.fstat(fd).st_ino, pin))
        return True

    assert custody.read_migrator_secret(binding, acl) == b"a" * 64
    assert [pin for _, pin in calls] == [*binding.acl_pins, *binding.acl_pins]
    assert calls[2][0] == path.stat().st_ino


@pytest.mark.parametrize("payload", [b"a"*64, b"a"*65+b"\n", b"A"*64+b"\n", b"a"*64+b"\r"])
def test_refuses_bad_shape(credential, payload):
    path, binding = credential
    path.write_bytes(payload)
    with pytest.raises(ValueError, match="^MIGRATION_CUSTODY_REFUSED$"):
        custody.read_migrator_secret(binding, lambda *_: True)


@pytest.mark.parametrize("change", ["mode", "uid", "device", "hardlink", "symlink", "acl"])
def test_refuses_before_read(credential, monkeypatch, change):
    path, binding = credential
    if change == "mode":
        path.chmod(0o640)
    if change == "uid":
        binding.uid += 1
    if change == "device":
        identity = binding.chain[-1]
        binding.chain = (*binding.chain[:-1], (identity[0] + 1, *identity[1:]))
    if change == "hardlink":
        os.link(path, path.parent / "other")
    if change == "symlink":
        moved = path.rename(path.parent / "other")
        path.symlink_to(moved)

    def unexpected_read(*_args):
        pytest.fail("read before complete custody checks")

    monkeypatch.setattr(custody.os, "read", unexpected_read)
    with pytest.raises(ValueError, match="^MIGRATION_CUSTODY_REFUSED$") as caught:
        custody.read_migrator_secret(binding, lambda *_: change != "acl")
    assert caught.value.__context__ is None


def test_refuses_changed_file_after_read(credential):
    path, binding = credential
    count = 0

    def acl(_fd, _pin):
        nonlocal count
        count += 1
        if count == 3:
            os.utime(path, ns=(1, 1))
        return True

    with pytest.raises(ValueError, match="^MIGRATION_CUSTODY_REFUSED$"):
        custody.read_migrator_secret(binding, acl)
