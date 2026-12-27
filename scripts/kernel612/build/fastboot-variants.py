#!/usr/bin/env python3
"""Create one single-register fastboot variant per Hi3798MV200 sysreg table.

The bootloader build with REGNUM=1 has a fixed code layout: its only reg
table is stored at CONFIG_DEFAULT_BOOT_REG_POS and no tail list is emitted.
Switching that table changes only the reserved header area, so all variants
are derived from one verified single-register build.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct

# Layout from source/boot/fastboot/include/configs/hi3798mv2x.h.
DEFAULT_REG_OFFSET = 0x480
PARAM_AREA_END = 0x2EC0
MULTI_PARAM_OFFSET = 0x2FE0
PARAM_START_OFFSET = 0x2FE4
PARAM_ITEM_OFFSET = 0x2FE8
REG_SIZE = 0x2000
P1_LIMIT = 1024 * 1024
SCHEMA = "histb-fastboot-variants-v1"


def verify_single(baseline, reg_bytes, reg_name):
    if len(baseline) > P1_LIMIT:
        raise ValueError("single-reg fastboot exceeds the 1 MiB bootloader partition")
    area = PARAM_AREA_END - DEFAULT_REG_OFFSET
    if len(reg_bytes) > area:
        raise ValueError("reg table is larger than the default boot reg area: " + reg_name)
    region = baseline[DEFAULT_REG_OFFSET:PARAM_AREA_END]
    if region != reg_bytes + bytes(area - len(reg_bytes)):
        raise ValueError("single-reg fastboot does not contain the expected baseline reg table")
    flag, start, item = struct.unpack_from("<3I", baseline, MULTI_PARAM_OFFSET)
    if flag != 0 or start != len(baseline) or item != REG_SIZE:
        raise ValueError("single-reg fastboot header is not REGNUM=1: "
                         f"flag={flag} start={start} item={item}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--single", type=Path, required=True,
                        help="fastboot-burn.bin built with one CFG_HI_BOOT_REG_NAME")
    parser.add_argument("--baseline-reg", required=True,
                        help="reg file name embedded in the --single image")
    parser.add_argument("--sysreg-dir", type=Path, required=True,
                        help="directory containing hi3798mv200 .reg tables")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    baseline = args.single.read_bytes()
    baseline_reg = args.sysreg_dir / args.baseline_reg
    if not baseline_reg.is_file():
        raise ValueError("baseline reg table is missing: " + str(baseline_reg))
    verify_single(baseline, baseline_reg.read_bytes(), args.baseline_reg)
    if baseline[DEFAULT_REG_OFFSET + 0x20:DEFAULT_REG_OFFSET + 0x20 + 96].split(b"\0")[0] != args.baseline_reg.encode():
        raise ValueError("baseline reg table header does not name " + args.baseline_reg)

    regs = sorted(args.sysreg_dir.glob("*.reg"))
    if not regs:
        raise ValueError("no .reg tables in " + str(args.sysreg_dir))

    if args.output.exists():
        shutil.rmtree(args.output)
    args.output.mkdir(parents=True)

    area = PARAM_AREA_END - DEFAULT_REG_OFFSET
    entries = []
    for reg in regs:
        data = reg.read_bytes()
        if len(data) > area:
            raise ValueError("reg table is larger than the default boot reg area: " + reg.name)
        variant = bytearray(baseline)
        variant[DEFAULT_REG_OFFSET:PARAM_AREA_END] = data + bytes(area - len(data))
        target = args.output / (reg.stem + ".bin")
        target.write_bytes(variant)
        if len(variant) > P1_LIMIT:
            raise ValueError("fastboot variant exceeds the 1 MiB bootloader partition: " + str(target))
        entries.append({
            "board": reg.name.split("_", 1)[0],
            "reg": reg.name,
            "file": target.name,
            "bytes": len(variant),
            "sha256": hashlib.sha256(variant).hexdigest(),
        })

    manifest = {
        "schema": SCHEMA,
        "target": "hi3798mv200",
        "variants": entries,
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
