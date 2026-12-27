#!/usr/bin/env python3
"""Canonical Hi3798MV200 kernel policy shared by Debian, EmuELEC and HisiELEC."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess

PROFILE = "histb-common-v1"
REQUIRED = ("COMPAT", "COMPAT_32BIT_TIME", "COMPAT_BINFMT_ELF", "EXT4_FS", "MMC", "MMC_BLOCK",
            "MMC_DW", "MMC_DW_HI3798MV200", "BLK_DEV_SD", "DEVTMPFS",
            "DEVTMPFS_MOUNT", "USB_STORAGE", "USB_XHCI_HCD", "USB_XHCI_PLATFORM",
            "USB_XHCI_HI3798MV200", "NLS", "NLS_CODEPAGE_437", "NLS_UTF8")


def run(*args):
    return subprocess.check_output(list(map(str, args)), text=True, errors="replace").strip()


def prepare(source):
    sdk = Path(__file__).resolve().parents[3]
    origin = sdk / "scripts/kernel612/runtime/hi3798mv200-boot-logo.c"
    target = source / "drivers/soc/hisilicon/hi3798mv200-boot-logo.c"
    if not target.exists() or target.read_bytes() != origin.read_bytes():
        shutil.copy2(origin, target)
    makefile = source / "drivers/soc/hisilicon/Makefile"
    entry = "obj-y += hi3798mv200-boot-logo.o\n"
    if entry not in makefile.read_text():
        makefile.write_text(makefile.read_text() + entry)


def dtb(path):
    for prop in ("#address-cells", "#size-cells"):
        if run("fdtget", "-t", "x", path, "/reserved-memory", prop) != "2":
            raise ValueError("reserved-memory must use two address/size cells")
    if run("fdtget", "-t", "x", path, "/reserved-memory", "ranges"):
        raise ValueError("reserved-memory ranges must be empty")
    node = "/reserved-memory/boot-logo@3c000000"
    children = run("fdtget", "-l", path, "/reserved-memory").splitlines()
    if "boot-logo@3c000000" not in children:
        # Reject overlap with static reservations. Dynamic MMZ allocations
        # already exclude no-map reservations through Linux's memblock code.
        for child in children:
            name = "/reserved-memory/" + child
            if "reg" not in run("fdtget", "-p", path, name).splitlines():
                continue
            values = [int(x, 16) for x in run("fdtget", "-t", "x", path, name, "reg").split()]
            if len(values) % 4:
                raise ValueError("unsupported reserved-memory geometry")
            for i in range(0, len(values), 4):
                start = (values[i] << 32) | values[i + 1]
                length = (values[i + 2] << 32) | values[i + 3]
                if start < 0x40000000 and start + length > 0x3c000000:
                    raise ValueError("boot-logo memory overlaps " + child)
        run("fdtput", "-c", path, node)
    run("fdtput", "-t", "x", path, node, "reg", "0", "3c000000", "0", "4000000")
    run("fdtput", path, node, "no-map")
    run("fdtput", "-t", "s", path, "/chosen", "hisilicon,boot-logo-handoff", "restore-v1")


def check(candidate):
    if json.loads((candidate / "candidate.json").read_text()).get("profile") != PROFILE:
        raise ValueError("not a common SDK kernel/module package")
    release = (candidate / "kernel-release.txt").read_text().strip()
    if not re.fullmatch(r"6\.12\.0-[0-9]{8}", release):
        raise ValueError("common kernel release must be 6.12.0-YYYYMMDD")
    if b"hisilicon,boot-logo-handoff" not in (candidate / "fastboot.bin").read_bytes():
        raise ValueError("common bootloader lacks Logo handoff support")
    # Every hi3798mv200 sysreg table must have its own fastboot image, and
    # every image must carry the Logo handoff support and its own reg table.
    sysreg = Path(__file__).resolve().parents[3] / "source/boot/sysreg/hi3798mv200"
    expected_regs = sorted(p.name for p in sysreg.glob("*.reg"))
    fastboot_variants = candidate / "fastboot"
    manifest = json.loads((fastboot_variants / "manifest.json").read_text())
    if manifest.get("schema") != "histb-fastboot-variants-v1" or manifest.get("target") != "hi3798mv200":
        raise ValueError("common bootloader variant manifest is invalid")
    variants = manifest.get("variants", [])
    if sorted(item.get("reg") for item in variants) != expected_regs:
        raise ValueError("common bootloader variants do not cover every hi3798mv200 reg table")
    for item in variants:
        image = fastboot_variants / item["file"]
        data = image.read_bytes()
        if len(data) > 1024 * 1024 or hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("common bootloader variant is invalid: " + item["file"])
        if b"hisilicon,boot-logo-handoff" not in data:
            raise ValueError("common bootloader variant lacks Logo handoff support: " + item["file"])
        reg = (sysreg / item["reg"]).read_bytes()
        if data[0x480:0x480 + len(reg)] != reg or data[0x480 + len(reg):0x2EC0] != bytes(0x2EC0 - 0x480 - len(reg)):
            raise ValueError("common bootloader variant carries another reg table: " + item["file"])
        if data[0x480 + 0x20:0x480 + 0x20 + len(item["reg"])] != item["reg"].encode():
            raise ValueError("common bootloader variant header names another reg table: " + item["file"])
    config = (candidate / "kernel.config").read_text().splitlines()
    # Both env images are generated from checked-in text descriptions: the
    # default USB -> TF -> eMMC boot order and the one-shot eMMC-only override.
    for name, forced in (("emmc_bootargs.txt", False),
                         ("emmc_bootargs_force_emmc.txt", True)):
        entries = dict(line.split("=", 1) for line in (candidate / name).read_text().splitlines() if "=" in line)
        command = entries["bootcmd"]
        if forced:
            if "fatload" in command or "mmc read" not in command or "${bootargs_emmc}" not in command:
                raise ValueError("forced bootargs must skip USB/TF and boot eMMC directly")
        elif not command.index("fatload usb") < command.index("fatload mmc") < command.index("mmc read"):
            raise ValueError("boot order must be USB, TF, eMMC")
        for key, device in (("bootargs", "/dev/mmcblk0p8"),
                            ("bootargs_emmc", "/dev/mmcblk0p8"),
                            ("bootargs_tf", "/dev/mmcblk1p2"), ("bootargs_usb", "/dev/sda2")):
            if "root=" + device not in entries[key].split():
                raise ValueError("incorrect root device in " + key)
        for key in ("bootargs", "bootargs_emmc", "bootargs_tf", "bootargs_usb"):
            tokens = entries[key].split()
            layout = next((token for token in tokens if token.startswith("blkdevparts=")), "")
            if ",4M(deviceinfo),-(rootfs)" not in layout:
                raise ValueError("blkdevparts must add the p7 deviceinfo partition in " + key)
    blobs = []
    for name in ("bootargs.bin", "bootargs-force-emmc.bin"):
        blob = candidate / name
        if not blob.is_file() or blob.stat().st_size != 64 * 1024:
            raise ValueError("common package lacks the 64 KiB " + name)
        blobs.append(blob.read_bytes())
    if blobs[0] == blobs[1]:
        raise ValueError("default and forced bootargs images must differ")
    # The p7 deviceinfo record is 512 KiB filled with 0xFF; only its structure
    # is checked here so a placeholder (all-F) MAC still validates.
    deviceinfo = candidate / "deviceinfo.img"
    if not deviceinfo.is_file() or deviceinfo.stat().st_size != 512 * 1024:
        raise ValueError("common package lacks the 512 KiB p7 deviceinfo image")
    if b"MAGICNUM=deviceinfo" not in deviceinfo.read_bytes()[:256]:
        raise ValueError("deviceinfo image lacks the MAGICNUM=deviceinfo marker")
    for entry in ['CONFIG_LOCALVERSION="' + release.removeprefix('6.12.0') + '"', 'CONFIG_INITRAMFS_SOURCE=""', 'CONFIG_RTL8XXXU=m'] + ["CONFIG_" + x + "=y" for x in REQUIRED]:
        if entry not in config:
            raise ValueError("common kernel config is missing " + entry)
    wifi = candidate / "in-tree/drivers/net/wireless/realtek/rtl8xxxu/rtl8xxxu.ko"
    if not wifi.is_file():
        raise ValueError("common package lacks the deferred Wi-Fi module")
    firmware = candidate / "firmware/rtlwifi/rtl8188fufw.bin"
    if not firmware.is_file() or hashlib.sha256(firmware.read_bytes()).hexdigest() != "e6189d6d7032b83f0ed4284629c43db66262449a866f33fd329e611239f62e1f":
        raise ValueError("common package lacks matching RTL8188FU firmware")
    tree = candidate / "hi3798mv200-hisielec.dtb"
    for prop in ("#address-cells", "#size-cells"):
        if run("fdtget", "-t", "x", tree, "/reserved-memory", prop) != "2":
            raise ValueError("invalid reserved-memory address/size cells")
    if run("fdtget", "-t", "x", tree, "/reserved-memory", "ranges"):
        raise ValueError("reserved-memory ranges must be empty")
    if run("fdtget", "-t", "s", tree, "/chosen", "hisilicon,boot-logo-handoff") != "restore-v1":
        raise ValueError("common DT lacks logo handoff")
    if run("fdtget", "-t", "x", tree, "/reserved-memory/boot-logo@3c000000", "reg") != "0 3c000000 0 4000000":
        raise ValueError("common DT has wrong logo reservation")
    props = run("fdtget", "-p", tree, "/reserved-memory/boot-logo@3c000000").splitlines()
    if "no-map" not in props or "reusable" in props or "status" in props:
        raise ValueError("common logo memory must be exclusively reserved no-map")
    if b"histb-boot-logo:" not in (candidate / "hi_kernel.bin").read_bytes():
        raise ValueError("common kernel lacks the logo driver")
    modules = list(candidate.rglob("*.ko"))
    if not modules:
        raise ValueError("common kernel package has no modules")
    for module in modules:
        # Host kmod may resolve a builtin with the same name (e.g. libsha256)
        # instead of reporting the target ELF. Inspect target metadata directly.
        if "vermagic=" + release + " " not in run("readelf", "-p", ".modinfo", module):
            raise ValueError("module release mismatch: " + str(module))
    listed = set()
    for line in (candidate / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split("  ", 1)
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("unsafe package checksum path")
        if hashlib.sha256((candidate / relative).read_bytes()).hexdigest() != expected:
            raise ValueError("package checksum mismatch: " + name)
        listed.add(name)
    actual = {str(p.relative_to(candidate)) for p in candidate.rglob("*")
              if p.is_file() and p.name != "SHA256SUMS"}
    if listed != actual:
        raise ValueError("package checksum manifest does not cover the complete bundle")
    print("PASS: common kernel, logo reservation, builtin boot drivers and matching modules")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("--source", type=Path, required=True)
    commands.add_parser("dtb").add_argument("--dtb", type=Path, required=True)
    commands.add_parser("check").add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare": prepare(args.source)
    elif args.command == "dtb": dtb(args.dtb)
    else: check(args.candidate)
