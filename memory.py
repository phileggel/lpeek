#!/usr/bin/env python3
"""Reading emulated memory back out — game-agnostic.

`savebin` is asynchronous: the debugger command returns before the file exists,
so every read has to wait for it. Doing that in one place avoids the empty-file
race that otherwise shows up as an IndexError halfway through a capture.
"""

import time
from pathlib import Path

SCRATCH = "/tmp/toolkit-memory.bin"


def dump(emulator, address, length, out=None):
    """Banks `length` bytes from `address`, returning them and optionally
    writing them to `out`."""
    path = Path(out) if out else Path(SCRATCH)
    if path.exists():
        path.unlink()
    emulator.savebin(path, address, length)
    for _ in range(60):
        time.sleep(0.2)
        if path.exists() and path.stat().st_size >= length:
            return path.read_bytes()
    raise RuntimeError(f"savebin never produced {length} bytes at ${address:X}")


def word(emulator, address):
    return int.from_bytes(dump(emulator, address, 2), "big")


def long(emulator, address):
    return int.from_bytes(dump(emulator, address, 4), "big")


def byte(emulator, address):
    return dump(emulator, address, 1)[0]


def follow(emulator, pointer):
    """The address a runtime pointer holds — the transit array and the archive
    index both live behind one."""
    return long(emulator, pointer)
