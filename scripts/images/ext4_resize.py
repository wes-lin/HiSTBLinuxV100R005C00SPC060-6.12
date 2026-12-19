#!/usr/bin/env python3
"""Check reserved GDT pointers missed by old make_ext4fs/e2fsck.

Repair is for offline regular raw images only, never a mounted filesystem.
"""
import argparse
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys


def check(image):
    with image.open("rb") as stream:
        def read(offset, length):
            stream.seek(offset)
            data = stream.read(length)
            if len(data) != length:
                raise ValueError("truncated ext4 image")
            return data

        sb = read(1024, 1024)
        u16 = lambda offset: struct.unpack_from("<H", sb, offset)[0]
        u32 = lambda offset: struct.unpack_from("<I", sb, offset)[0]
        if u16(56) != 0xEF53:
            raise ValueError("not an ext filesystem")
        if u32(96) & 4:
            raise ValueError("journal needs recovery; use a clean offline image")
        if not u32(92) & 0x10 or not u16(206):
            return None
        if u32(24) > 6 or not u32(32):
            raise ValueError("invalid ext4 geometry")
        block_size = 1024 << u32(24)
        if u32(96) & 0x10:
            raise ValueError("resize_inode with meta_bg is unsupported")
        blocks = u32(4)
        desc_size = 32
        if u32(96) & 0x80:
            blocks |= u32(336) << 32
            desc_size = max(64, u16(254))
        if blocks * block_size > image.stat().st_size:
            raise ValueError("image is shorter than its filesystem")
        groups = (blocks - u32(20) + u32(32) - 1) // u32(32)
        gdt_blocks = (groups * desc_size + block_size - 1) // block_size
        descriptor = read((u32(20) + 1) * block_size, desc_size)
        table = struct.unpack_from("<I", descriptor, 8)[0]
        if desc_size >= 64:
            table |= struct.unpack_from("<I", descriptor, 40)[0] << 32
        inode_size = u16(88) if u32(76) else 128
        inode = read(table * block_size + 6 * inode_size, inode_size)
        dind = struct.unpack_from("<I", inode, 92)[0]
        if not dind or struct.unpack_from("<H", inode)[0] & 0xF000 != 0x8000:
            return "resize inode is missing"
        pointers = read(dind * block_size, block_size)
        for index in range(u16(206)):
            slot = (gdt_blocks + index) % (block_size // 4)
            expected = u32(20) + 1 + gdt_blocks + index
            actual = struct.unpack_from("<I", pointers, slot * 4)[0]
            if actual != expected:
                return f"resize inode slot {slot}: block {actual}, expected {expected}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--repair", action="store_true")
    args = parser.parse_args()
    if not stat.S_ISREG(args.image.stat().st_mode):
        raise ValueError("requires an offline regular raw image, not a device")
    problem = check(args.image)
    if problem and args.repair:
        print(f"Rebuilding reserved resize inode: {problem}", flush=True)
        # e2fsck recreates reserved inode 7's complete tree once it is cleared.
        # No user file inode is cleared. Keep new inode timestamps stable.
        env = dict(os.environ, E2FSPROGS_FAKE_TIME="1")
        subprocess.run(["debugfs", "-w", "-R", "clri <7>", str(args.image)],
                       check=True, env=env)
        result = subprocess.run(["e2fsck", "-fy", str(args.image)], env=env)
        if result.returncode not in (0, 1):
            raise ValueError(f"e2fsck repair failed: {result.returncode}")
        problem = check(args.image)
        subprocess.run(["e2fsck", "-fn", str(args.image)], check=True, env=env)
    if problem:
        raise ValueError(problem)
    print(f"PASS: ext4 reserved resize pointers: {args.image}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"ERROR: {error}")
