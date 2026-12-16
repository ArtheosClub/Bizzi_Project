"""Bounded migrator credential read under an independently pinned descriptor chain."""

import os
import stat
import typing

_REFUSAL = "MIGRATION_CUSTODY_REFUSED"
_BYTES = 65
_HEX = b"0123456789abcdef"
_Identity = tuple[int, int, int, int, int]
_VerifyACL = typing.Callable[[int, str], bool]


class _CustodyBinding(typing.Protocol):
    path: str
    uid: int
    chain: tuple[_Identity, ...]
    acl_pins: tuple[str, ...]


def _identity(info: os.stat_result) -> _Identity:
    return info.st_dev, info.st_ino, info.st_uid, info.st_gid, info.st_mode


def _version(info: os.stat_result) -> tuple[_Identity, int, int, int, int]:
    return _identity(info), info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _require(condition: object) -> None:
    if not condition:
        raise ValueError(_REFUSAL)


def _checkout(binding: _CustodyBinding, verify_acl: _VerifyACL) -> bytearray:
    path = binding.path
    uid = binding.uid
    _require(type(path) is str and path.startswith("/") and "\0" not in path)
    _require(type(uid) is int and uid > 0 and uid == os.geteuid())
    parts = path.split("/")[1:]
    _require(len(parts) >= 2 and not any(part in {"", ".", ".."} for part in parts))
    _require(len(binding.chain) == len(parts) + 1 and len(binding.acl_pins) == len(binding.chain))

    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    opened: list[int] = []
    entry: os.stat_result | None = None
    secret = bytearray()
    try:
        opened.append(os.open("/", directory_flags))
        for index, name in enumerate(parts):
            is_leaf = index == len(parts) - 1
            if is_leaf:
                entry = os.stat(name, dir_fd=opened[-1], follow_symlinks=False)
                _require(stat.S_ISREG(entry.st_mode))
            flags = file_flags if is_leaf else directory_flags
            opened.append(os.open(name, flags, dir_fd=opened[-1]))
        observed = [os.fstat(fd) for fd in opened]
        _require(entry is not None and _identity(entry) == _identity(observed[-1]))
        for index, info in enumerate(observed):
            mode = stat.S_IMODE(info.st_mode)
            if index == len(opened) - 1:
                _require(stat.S_ISREG(info.st_mode) and info.st_uid == uid and mode == 0o600)
                _require(info.st_nlink == 1 and info.st_size == _BYTES)
            elif index == len(opened) - 2:
                _require(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and mode == 0o700)
            else:
                trusted = info.st_uid in {0, uid} and not mode & 0o022
                _require(stat.S_ISDIR(info.st_mode) and trusted)
            _require(_identity(info) == binding.chain[index])
            # This platform verifier attests the effective ACL of the open FD.
            # Missing/unsupported evidence must never be treated as an empty ACL.
            _require(verify_acl(opened[index], binding.acl_pins[index]) is True)
        _require(observed[-1].st_dev == observed[-2].st_dev)
        while len(secret) < _BYTES:
            chunk = os.read(opened[-1], _BYTES - len(secret))
            _require(bool(chunk))
            secret.extend(chunk)
        _require(not os.read(opened[-1], 1))
        _require(secret[-1:] == b"\n" and all(char in _HEX for char in secret[:-1]))
        for index, info in enumerate(observed):
            _require(_version(info) == _version(os.fstat(opened[index])))
            _require(verify_acl(opened[index], binding.acl_pins[index]) is True)
        return secret[:-1]
    finally:
        secret[:] = b"\0" * len(secret)
        failed = False
        for fd in reversed(opened):
            try:
                os.close(fd)
            except OSError:
                failed = True
        _require(not failed)


def read_migrator_secret(binding: _CustodyBinding, verify_acl: _VerifyACL) -> bytearray:
    """Used only by the admitted worker, never by the owner/DBA process."""
    try:
        return _checkout(binding, verify_acl)
    except Exception:
        pass
    try:
        raise ValueError(_REFUSAL) from None
    except ValueError as refusal:
        refusal.__context__ = None
        raise
