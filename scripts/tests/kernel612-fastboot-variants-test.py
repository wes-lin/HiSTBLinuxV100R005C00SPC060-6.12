#!/usr/bin/env python3
"""Every hi3798mv200 sysreg table must map to one fastboot image and be checked."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SYSREG = ROOT / "source/boot/sysreg/hi3798mv200"
TOOL = ROOT / "scripts/kernel612/build/fastboot-variants.py"
SIZE = 0xc7a00
PARAM_END = 0x2EC0


def baseline(reg):
    image = bytearray(SIZE)
    image[0x480:0x480 + len(reg)] = reg
    # A single-reg fastboot keeps REGNUM=1: flag 0, list start at image end.
    image[0x2FE0:0x2FE4] = struct.pack("<I", 0)
    image[0x2FE4:0x2FE8] = struct.pack("<I", SIZE)
    image[0x2FE8:0x2FEC] = struct.pack("<I", 0x2000)
    return image


def run(image, baseline_reg, output):
    with tempfile.TemporaryDirectory() as temporary:
        single = Path(temporary) / "single.bin"
        single.write_bytes(image)
        return subprocess.run([sys.executable, str(TOOL), "--single", str(single),
                               "--baseline-reg", baseline_reg, "--sysreg-dir", str(SYSREG),
                               "--output", str(output)], capture_output=True, text=True)


def main():
    regs = sorted(SYSREG.glob("*.reg"))
    assert regs, "no hi3798mv200 reg tables"
    first = regs[0]
    first_bytes = first.read_bytes()
    with tempfile.TemporaryDirectory() as temporary:
        output = Path(temporary) / "variants"
        result = run(baseline(first_bytes), first.name, output)
        assert result.returncode == 0, result.stderr
        manifest = json.loads((output / "manifest.json").read_text())
        assert manifest["schema"] == "histb-fastboot-variants-v1"
        assert manifest["target"] == "hi3798mv200"
        variants = manifest["variants"]
        assert sorted(item["reg"] for item in variants) == sorted(p.name for p in regs)
        assert len(variants) == len(regs)
        for item in variants:
            data = (output / item["file"]).read_bytes()
            reg = (SYSREG / item["reg"]).read_bytes()
            assert len(data) == SIZE and len(data) <= 1024 * 1024
            assert data[0x480:0x480 + len(reg)] == reg
            assert data[0x480 + len(reg):PARAM_END] == bytes(PARAM_END - 0x480 - len(reg))
            assert data[0x480 + 0x20:0x480 + 0x20 + len(item["reg"])] == item["reg"].encode()
            assert item["bytes"] == len(data)
            # A single-reg image keeps REGNUM=1 and all other bytes identical.
            assert item["board"] == item["reg"].split("_", 1)[0]
            if item["reg"] == first.name:
                assert data == baseline(first_bytes)
            else:
                assert data[:0x480] == baseline(first_bytes)[:0x480]
                assert data[PARAM_END:] == baseline(first_bytes)[PARAM_END:]

        # A single-reg build must be rejected if its embedded table is another reg.
        bad = baseline(regs[-1].read_bytes())
        assert run(bad, first.name, output).returncode != 0
        # A multi-reg REGNUM header must be rejected: the layout would differ.
        multi = bytearray(baseline(first_bytes))
        multi[0x2FE0:0x2FE4] = (1).to_bytes(4, "little")
        assert run(multi, first.name, output).returncode != 0
        # A baseline image whose header names another reg table is rejected.
        renamed = bytearray(baseline(first_bytes))
        offset = 0x480 + 0x20
        renamed[offset:offset + len(first.name) + 1] = bytes(len(first.name) + 1)
        assert run(renamed, first.name, output).returncode != 0
    print("PASS: fastboot reg variants cover every sysreg table and match their reg bytes")


if __name__ == "__main__":
    main()
