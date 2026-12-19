#!/usr/bin/env python3
"""Structural gate for the Android-sparse ext4 images made by make_ext4fs.

HiSTBLinuxV100R005C00SPC060-4.4 ships an ``extfs`` rule that calls
``$(ROOTFS_SRC_DIR)/scripts/check_sparse_ext4.py``, but that file is not part
of the release tree.  This checker is the port-owned equivalent: it verifies
the sparse header, every chunk header and that the chunk block/size totals
describe exactly one complete image.

It deliberately does not expand the image.  The port normalizes and fsck's the
expanded filesystem in port/images/normalize-rootfs-image.sh, which is the real
filesystem gate.
"""

from __future__ import annotations

import os
import struct
import sys

SPARSE_MAGIC = 0xED26FF3A
FILE_HEADER_SIZE = 28
CHUNK_HEADER_SIZE = 12

CHUNK_TYPE_RAW = 0xCAC1
CHUNK_TYPE_FILL = 0xCAC2
CHUNK_TYPE_DONT_CARE = 0xCAC3
CHUNK_TYPE_CRC32 = 0xCAC4


def fail(message: str) -> None:
    print(f"check_sparse_ext4: {message}", file=sys.stderr)
    raise SystemExit(1)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check_sparse_ext4.py <rootfs.ext4>", file=sys.stderr)
        return 2

    path = argv[1]
    size = os.path.getsize(path)
    if size < FILE_HEADER_SIZE:
        fail(f"file is too short: {size} bytes")

    with open(path, "rb") as stream:
        header = stream.read(FILE_HEADER_SIZE)
        (
            magic,
            major,
            _minor,
            file_header_size,
            chunk_header_size,
            block_size,
            total_blocks,
            total_chunks,
            _checksum,
        ) = struct.unpack("<IHHHHIIII", header)

        if magic != SPARSE_MAGIC:
            fail(f"bad sparse magic 0x{magic:08x} (expected 0x{SPARSE_MAGIC:08x})")
        if major != 1:
            fail(f"unsupported sparse major version {major}")
        if file_header_size != FILE_HEADER_SIZE:
            fail(f"unexpected file header size {file_header_size}")
        if chunk_header_size != CHUNK_HEADER_SIZE:
            fail(f"unexpected chunk header size {chunk_header_size}")
        if block_size == 0 or block_size % 4:
            fail(f"invalid block size {block_size}")
        if total_blocks == 0:
            fail("image declares no blocks")
        if total_chunks == 0:
            fail("image declares no chunks")

        seen_blocks = 0
        for index in range(total_chunks):
            chunk_header = stream.read(CHUNK_HEADER_SIZE)
            if len(chunk_header) != CHUNK_HEADER_SIZE:
                fail(f"truncated chunk {index} header")
            chunk_type, _reserved, chunk_blocks, chunk_size = struct.unpack(
                "<HHII", chunk_header
            )
            if chunk_size < CHUNK_HEADER_SIZE:
                fail(f"chunk {index} has impossible size {chunk_size}")
            if chunk_blocks == 0:
                fail(f"chunk {index} covers no blocks")

            if chunk_type == CHUNK_TYPE_RAW:
                payload = chunk_blocks * block_size
            elif chunk_type == CHUNK_TYPE_FILL:
                payload = 4
            elif chunk_type == CHUNK_TYPE_DONT_CARE:
                payload = 0
            elif chunk_type == CHUNK_TYPE_CRC32:
                payload = 4
                if chunk_blocks != 0:
                    fail(f"CRC32 chunk {index} must not cover blocks")
            else:
                fail(f"chunk {index} has unknown type 0x{chunk_type:04x}")

            expected_size = CHUNK_HEADER_SIZE + payload
            if chunk_size != expected_size:
                fail(
                    f"chunk {index} size {chunk_size} does not match "
                    f"type/payload {expected_size}"
                )
            if chunk_type != CHUNK_TYPE_CRC32:
                seen_blocks += chunk_blocks
            if payload:
                stream.seek(payload, os.SEEK_CUR)
                if stream.tell() > size:
                    fail(f"chunk {index} payload runs past end of file")

        if seen_blocks != total_blocks:
            fail(f"chunks cover {seen_blocks} blocks, header declares {total_blocks}")
        if stream.tell() != size:
            fail(f"sparse payload ends at {stream.tell()}, file size is {size}")

    expanded = total_blocks * block_size
    print(
        f"check_sparse_ext4: OK ({total_chunks} chunks, "
        f"{total_blocks} blocks, {expanded} bytes expanded)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
