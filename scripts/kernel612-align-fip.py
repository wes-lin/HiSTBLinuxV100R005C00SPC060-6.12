#!/usr/bin/env python3
"""Align BL33 payload for HiSTB's in-place boot at FIP base 0x01ffffc0."""
import struct
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = bytearray(path.read_bytes())
magic, _, _, toc = struct.unpack_from('<IIII', data)
assert magic == 0xaa640001, 'invalid FIP'
entries = []
for pos in range(toc or 16, len(data), 40):
    uuid = data[pos:pos + 16]
    if not any(uuid):
        break
    offset, size, flags = struct.unpack_from('<QQQ', data, pos + 16)
    assert offset + size <= len(data), 'truncated FIP'
    entries.append((pos, bytes(uuid), offset, size))
bl33 = bytes.fromhex('d6d0eea7fcead54b97829934f234b6e4')
entry = next(e for e in entries if e[1] == bl33)
pos, _, offset, size = entry
# FIP base + uImage header = 0x02000000; align ToC offset to 2 MiB.
assert offset + size == len(data), 'BL33 must be last payload'
assert data[offset:offset + 4] == bytes.fromhex('27051956'), 'expected uImage'
aligned = (offset + 0x1fffff) & ~0x1fffff
payload = data[offset:offset + size]
data = data[:offset] + bytes(aligned - offset) + payload
struct.pack_into('<Q', data, pos + 16, aligned)
path.write_bytes(data)
print(f'BL33 offset {offset:#x} -> {aligned:#x}; kernel entry {0x2000000 + aligned:#x}')
