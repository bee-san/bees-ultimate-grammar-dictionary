"""Byte-reproducible gzip output across Python and zlib versions.

`gzip.compress(data, mtime=0)` fixes the timestamp but leaves the header's OS
byte to the linked zlib: older zlib writes 3 (Unix) and newer zlib writes 255
(unknown), so the same content compresses to bytes that differ in byte 9 alone.
Pinning that byte makes the digest the same on every machine and interpreter.
"""

from __future__ import annotations

import gzip

#: OS byte zlib wrote before 1.2.12 (Unix).
GZIP_OS_UNIX = 0x03
#: OS byte newer zlib writes (unknown).
GZIP_OS_UNKNOWN = 0xFF


def gzip_bytes(data: bytes, *, os_byte: int = GZIP_OS_UNKNOWN) -> bytes:
    """Gzip `data` with a fixed mtime and a fixed OS byte, so the bytes never vary.

    The committed snapshot files each pin the OS byte they were published with,
    so a rebuild on any zlib reproduces them byte for byte.
    """
    raw = bytearray(gzip.compress(data, mtime=0))
    if raw[:3] != b"\x1f\x8b\x08":
        raise ValueError("unexpected gzip header")
    raw[9] = os_byte
    return bytes(raw)
