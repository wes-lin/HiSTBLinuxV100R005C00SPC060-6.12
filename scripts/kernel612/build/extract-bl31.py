#!/usr/bin/env python3
"""Extract the BL31 image from a vendor HiSTB FIP (hi_kernel.bin).

Usage: extract-bl31.py <fip.bin> <out-bl31.bin>

The vendor ATF release used by Hi3798MV200 stores the ToC at offset 0x10
when the header's toc_offset field is zero.  Each ToC entry is
16 bytes UUID + 8 bytes offset + 8 bytes size + 8 bytes flags.
"""

import struct
import sys

# The vendor C UUID structure stores its first three fields little-endian.
BL31_UUID = bytes.fromhex("47d4086d4cfe98469b952950cbbd5a00")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    data = open(src, "rb").read()
    magic, _serial, _flags, toc = struct.unpack_from("<IIII", data, 0)
    if magic != 0xAA640001:
        sys.exit("not a FIP: %s" % src)
    start = toc if toc >= 0x10 else 0x10

    for off in range(start, min(len(data), start + 40 * 8), 40):
        uuid = data[off:off + 16]
        img_off, img_size, _flags2 = struct.unpack_from("<QQQ", data, off + 16)
        if uuid == BL31_UUID and img_size:
            open(dst, "wb").write(data[img_off:img_off + img_size])
            print("extracted BL31 (%d bytes) -> %s" % (img_size, dst))
            return
    sys.exit("BL31 not found in FIP: %s" % src)


if __name__ == "__main__":
    main()
