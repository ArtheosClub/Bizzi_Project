"""Read a synthetic credential fixture through checked file descriptors."""

import os
import stat


class ProductCustodyError(ValueError):
    """The fixture could not be read under the custody contract."""

    def __init__(self) -> None:
        super().__init__("V1 product credential refused")


def _check_directory(fd: int, expected_uid: int, *, immediate: bool) -> None:
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode):
        raise ProductCustodyError()
    mode = stat.S_IMODE(info.st_mode)
    if immediate:
        if info.st_uid != expected_uid or mode != 0o700:
            raise ProductCustodyError()
    elif info.st_uid not in (0, expected_uid) or mode & 0o022:
        raise ProductCustodyError()


def _file_observation(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev, info.st_ino, info.st_uid, info.st_gid, info.st_mode,
        info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
    )


def _read_file(fd: int, before: os.stat_result) -> bytes:
    data = bytearray()
    while len(data) < before.st_size:
        chunk = os.read(fd, before.st_size - len(data))
        if not chunk:
            raise ProductCustodyError()
        data.extend(chunk)
    if os.read(fd, 1) or _file_observation(os.fstat(fd)) != _file_observation(before):
        raise ProductCustodyError()
    payload = bytes(data).removesuffix(b"\n")
    if not payload or any(byte < 0x21 or byte > 0x7E for byte in payload):
        raise ProductCustodyError()
    return payload


def _read_fixture(parts: list[str], expected_uid: int, max_bytes: int) -> bytes:
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    owned = []
    try:
        directory = os.open("/", directory_flags)
        owned.append(directory)
        _check_directory(directory, expected_uid, immediate=False)
        for index, name in enumerate(parts[:-1], start=1):
            directory = os.open(name, directory_flags, dir_fd=directory)
            owned.append(directory)
            _check_directory(directory, expected_uid, immediate=index == len(parts) - 1)
        leaf = parts[-1]
        entry = os.stat(leaf, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(entry.st_mode):
            raise ProductCustodyError()
        fd = os.open(leaf, file_flags, dir_fd=directory)
        owned.append(fd)
        before = os.fstat(fd)
        if (
            (entry.st_dev, entry.st_ino) != (before.st_dev, before.st_ino)
            or not stat.S_ISREG(before.st_mode)
            or before.st_uid != expected_uid
            or stat.S_IMODE(before.st_mode) != 0o600
            or before.st_nlink != 1
            or not 1 <= before.st_size <= max_bytes
        ):
            raise ProductCustodyError()
        return _read_file(fd, before)
    finally:
        close_failed = False
        for fd in reversed(owned):
            try:
                os.close(fd)
            except OSError:
                close_failed = True
        if close_failed:
            raise ProductCustodyError()


def read_credential(path: str, *, expected_uid: int, max_bytes: int = 4096) -> bytes:
    """Read a bounded temporary fixture with a stable identity and private BSD modes."""
    try:
        if (
            type(path) is not str
            or type(expected_uid) is not int
            or expected_uid <= 0
            or expected_uid != os.geteuid()
            or type(max_bytes) is not int
            or not 1 <= max_bytes <= 4096
            or not path.startswith("/")
            or "\0" in path
        ):
            raise ProductCustodyError()
        parts = path.split("/")[1:]
        if len(parts) < 2 or any(part in {"", ".", ".."} for part in parts):
            raise ProductCustodyError()
        return _read_fixture(parts, expected_uid, max_bytes)
    except (AttributeError, NotImplementedError, OSError, ValueError, OverflowError):
        pass
    # A caller may already be handling an unrelated exception.
    try:
        raise ProductCustodyError() from None
    except ProductCustodyError as refusal:
        refusal.__context__ = None
        raise
