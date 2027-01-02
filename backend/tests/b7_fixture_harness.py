"""Standalone stdlib driver for 3.9.6 and 3.13. Pass the test CPython 3.13 path."""

import subprocess
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 2 or not __debug__:
        raise SystemExit(2)
    root = Path(__file__).resolve().parents[1]
    command = [sys.argv[1], "-I", "-S", "-B", "-c"]
    # Product code runs only on its supported interpreter. No installed paths.
    bootstrap = """
import sys
assert sys.version_info[:2] == (3,13)
from pathlib import Path
site = Path(sys.executable).parent.parent / 'lib/python3.13/site-packages'
sys.path[:0] = [str(Path.cwd()),str(site)]
from app import v1_denial_authority as source
from app import v1ctl as controller
"""
    ticket = (
        bootstrap
        + """
try:
    assert source.Provider.ticket(source.monotonic() + 1) == 'b' * 64
except ValueError:
    sys.exit(2)
"""
    )
    frame = b"b" * 64 + b"\n"
    vectors = [
        (frame, 0),
        (b"", 2),
        (frame[:-1], 2),
        (frame + b"a", 2),
        (frame + frame, 2),
        (frame.upper(), 2),
        (frame[:-1] + b"\r\n", 2),
    ]
    for data, expected in vectors:
        run = subprocess.run(
            command + [ticket], input=data, capture_output=True, timeout=5, env={}, cwd=root
        )
        assert (run.returncode, run.stdout, run.stderr) == (expected, b"", b"")
    # Exercise fixed output with no real provider or host measurements.
    cases = (
        bootstrap
        + """
from contextlib import nullcontext
from unittest.mock import Mock
source.installed = lambda verb: nullcontext(Mock(t0=0.0))
controller.monotonic = lambda: 200.0
sys.argv = ["v1ctl", "preflight"]
sys.exit(controller.main())
"""
    )
    run = subprocess.run(
        command + [cases], input=b"", capture_output=True, timeout=5, env={}, cwd=root
    )
    assert (run.returncode, run.stdout, run.stderr) == (2, b"", b"P6_FAIL dispatch Refused\n")
    survey = (
        bootstrap
        + r"""
import struct
from unittest.mock import Mock
r = source.rec
r.reference = Mock()
r.monotonic_ns = lambda: 10**9
r.vacancy = Mock()
header = struct.pack("<IIQQ",24,1,1,1)
def snapshot(port):
    row = bytearray(472)
    struct.pack_into("<I",row,0,472)
    struct.pack_into(">H",row,22,port)
    row[96] = 3
    struct.pack_into("<ii",row,176,6,30)
    struct.pack_into("<i",row,292,1)
    return header+row+header
read = Mock(return_value="p1\nf2\nn*:7777\n")
profile = Path(r.PROFILE).read_bytes()
live = r.Release(profile,"x","26C91")
r._tcp_snapshot = Mock(side_effect=[snapshot(FIRST),snapshot(7777)])
try:
    r.controls(dict(profile_sha256=r.PROFILE_PIN),live,4,read,"before")
    assert FIRST != 18765
except ValueError:
    assert FIRST == 18765
assert read.call_count == r._tcp_snapshot.call_count == (2 if FIRST == 8888 else 1)
r.vacancy.assert_called_once()
"""
    )
    for port in (7777, 8888, 18765):
        run = subprocess.run(
            command + [survey.replace("FIRST", str(port))],
            input=b"",
            capture_output=True,
            timeout=5,
            env={},
            cwd=root,
        )
        assert (run.returncode, run.stdout, run.stderr) == (0, b"", b"")
    # Use only the shim text with synthetic paths, never the installed executable.
    shim = (root / "bin/v1ctl").read_text()
    fixture = shim.replace("/Users/andrew/BizziV1/v1", "/nonexistent-fixture")
    for args in ([], ["invalid"], ["selfcheck"]):
        run = subprocess.run(
            ["/bin/sh", "-c", fixture, "fixture", *args],
            input=b"",
            capture_output=True,
            timeout=5,
            env={},
            cwd=root,
        )
        assert (run.returncode, run.stdout, run.stderr) == (2, b"", b"P6_FAIL launcher Refused\n")
    print("driver", sys.version.split()[0], "product 3.13", len(vectors) + 7, "passed, 0 skipped")


if __name__ == "__main__":
    main()
