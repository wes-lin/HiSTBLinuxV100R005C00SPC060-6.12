#!/usr/bin/env python3
"""Android sparse image -> raw image converter.

HiSilicon HiBurn consumes Android sparse images, but a U-Boot FAT partition and
a raw block device both need the plain logical bytes.  This converter keeps the
original sparse chunk semantics (RAW / FILL / DONT_CARE / CRC32).

Usage:
    images/sparse2raw.py INPUT.img OUTPUT.raw
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

FILE_HEADER = struct.Struct("<IHHHHIIII")
CHUNK_HEADER = struct.Struct("<HHII")

SPARSE_MAGIC = 0xED26FF3A
CHUNK_RAW = 0xCAC1
CHUNK_FILL = 0xCAC2
CHUNK_DONT_CARE = 0xCAC3
CHUNK_CRC32 = 0xCAC4

CHUNK_NAMES = {
    CHUNK_RAW: "RAW",
    CHUNK_FILL: "FILL",
    CHUNK_DONT_CARE: "DONT_CARE",
    CHUNK_CRC32: "CRC32",
}


def die(message: str) -> "NoReturn":
    raise SystemExit(message)


def convert(source_path: Path, destination_path: Path) -> None:
    if source_path.resolve() == destination_path.resolve():
        die("input and output must be different files")
    temporary = destination_path.with_name(destination_path.name + ".new")

    with source_path.open("rb") as source:
        header = source.read(FILE_HEADER.size)
        if len(header) != FILE_HEADER.size:
            die("truncated Android sparse header")
        (
            magic,
            major,
            minor,
            file_header_size,
            chunk_header_size,
            block_size,
            total_blocks,
            total_chunks,
            image_checksum,
        ) = FILE_HEADER.unpack(header)
        if magic != SPARSE_MAGIC or major != 1:
            die("input is not an Android sparse v1 image")
        if file_header_size < FILE_HEADER.size or chunk_header_size < CHUNK_HEADER.size:
            die("invalid sparse header sizes")

        extension = source.read(file_header_size - FILE_HEADER.size)
        if len(extension) != file_header_size - FILE_HEADER.size:
            die("truncated sparse file-header extension")

        written = 0
        chunks = 0
        with temporary.open("wb") as destination:
            for _ in range(total_chunks):
                fixed = source.read(CHUNK_HEADER.size)
                if len(fixed) != CHUNK_HEADER.size:
                    die("truncated sparse chunk header")
                chunk_type, _reserved, chunk_blocks, total_size = CHUNK_HEADER.unpack(fixed)
                extra = source.read(chunk_header_size - CHUNK_HEADER.size)
                if len(extra) != chunk_header_size - CHUNK_HEADER.size:
                    die("truncated sparse chunk-header extension")
                if total_size < chunk_header_size:
                    die("invalid sparse chunk total size")
                payload_size = total_size - chunk_header_size
                expected = chunk_blocks * block_size

                if chunk_type == CHUNK_RAW:
                    if payload_size != expected:
                        die("RAW chunk payload size mismatch")
                    remaining = payload_size
                    while remaining:
                        data = source.read(min(8 * 1024 * 1024, remaining))
                        if not data:
                            die("truncated RAW chunk payload")
                        destination.write(data)
                        remaining -= len(data)
                elif chunk_type == CHUNK_FILL:
                    if payload_size != 4:
                        die("FILL chunk must carry a 4-byte pattern")
                    pattern = source.read(4)
                    if len(pattern) != 4:
                        die("truncated FILL pattern")
                    unit = pattern * (1024 * 1024 // 4)
                    remaining = expected
                    while remaining:
                        step = min(len(unit), remaining)
                        destination.write(unit[:step])
                        remaining -= step
                elif chunk_type == CHUNK_DONT_CARE:
                    if payload_size != 0:
                        die("DONT_CARE chunk must not carry payload")
                    destination.seek(expected, 1)
                elif chunk_type == CHUNK_CRC32:
                    if payload_size != 4:
                        die("CRC32 chunk must carry 4 bytes")
                    source.read(4)
                    continue
                else:
                    die("unsupported sparse chunk type 0x%04x" % chunk_type)

                written += expected
                chunks += 1

            destination.truncate(total_blocks * block_size)

        if source.read(1):
            die("trailing data after declared sparse chunks")
        expected_total = total_blocks * block_size
        if written != expected_total:
            die("logical size mismatch: wrote %d expected %d" % (written, expected_total))

    temporary.replace(destination_path)
    print("result=PASS")
    print("logical_bytes=%d" % (total_blocks * block_size))
    print("chunks=%d" % chunks)
    if image_checksum:
        print("image_checksum=0x%08x" % image_checksum)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    convert(args.input, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
