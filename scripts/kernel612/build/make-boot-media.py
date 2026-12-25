#!/usr/bin/env python3
"""Build one raw boot image usable on both a TF card and a USB drive.

This is the single partition/image generator for the Hi3798MV200 boot media.
It is shared by Debian and EmuELEC; each caller only chooses a layout:

  default            fixed total size (--size), ext4 grown to fill p2 and
                     /etc/fstab rewritten to the new UUID (Debian media)
  --fit-rootfs       image ends exactly at the rootfs; label set to SYSTEM
                     and grown on first boot (EmuELEC USB stick)

Raw layout (MBR):
    p1  FAT32   boot partition, contains HIKERNEL.BIN
    p2  ext4    root filesystem

The image itself is identical for both media.  Fastboot chooses the matching
root device when loading it:

    USB : root=/dev/sda2
    TF  : root=/dev/mmcblk1p2

On first boot histb-resize-root grows the partition and filesystem on whichever
medium booted the image (eMMC, TF card or USB stick).

No root/sudo, loop device or mount is required.  The partition table and FAT32
file are written directly; ext4 is adjusted with e2fsprogs and debugfs.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

SECTOR = 512
MBR_PART_OFFSET = 446
BOOT_PART_LBA = 2048  # 1 MiB alignment


def sdk_root() -> Path:
    return Path(__file__).resolve().parents[3]


def die(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def run(args, *, check: bool = True, capture: bool = True) -> subprocess.CompletedProcess:
    printable = " ".join(str(a) for a in args)
    print(f"+ {printable}")
    result = subprocess.run(
        [str(a) for a in args],
        text=True,
        capture_output=capture,
        check=False,
    )
    if check and result.returncode != 0:
        if result.stdout:
            print(result.stdout, file=sys.stderr)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        die(f"command failed ({result.returncode}): {printable}")
    return result


def tool_path(name: str) -> str:
    search = os.environ.get("PATH", "") + ":/usr/sbin:/usr/local/sbin:/sbin"
    found = shutil.which(name, path=search)
    if not found:
        die(f"required tool not found: {name}")
    return found


def mkfs_fat_tool() -> str:
    search = os.environ.get("PATH", "") + ":/usr/sbin:/usr/local/sbin:/sbin"
    for candidate in ("mkfs.vfat", "mkfs.fat", "mkdosfs"):
        found = shutil.which(candidate, path=search)
        if found:
            return found
    die("required tool not found: mkfs.vfat / mkfs.fat / mkdosfs (dosfstools)")


def parse_size(text: str) -> int:
    value = text.strip().upper()
    units = {
        "GIB": 1 << 30, "MIB": 1 << 20, "KIB": 1 << 10,
        "GB": 1000 ** 3, "MB": 1000 ** 2, "KB": 1000,
        "G": 1 << 30, "M": 1 << 20, "K": 1 << 10,
        "B": 1,
    }
    for suffix, multiplier in units.items():
        if value.endswith(suffix):
            number = value[: -len(suffix)]
            try:
                return int(float(number) * multiplier)
            except ValueError:
                break
    try:
        return int(value)
    except ValueError:
        die(f"invalid size: {text}")


def debugfs(image: Path, command: str, *, write: bool = False) -> subprocess.CompletedProcess:
    args = ["debugfs"]
    if write:
        args.append("-w")
    args.extend(["-R", command, str(image)])
    return subprocess.run(args, text=True, capture_output=True, check=False)


def existing_inode(image: Path, path: str) -> int | None:
    result = debugfs(image, f"stat {path}")
    if result.returncode != 0:
        return None
    match = re.search(r"Inode:\s*(\d+)", result.stdout)
    return int(match.group(1)) if match else None


def read_image_file(image: Path, path: str) -> str:
    result = debugfs(image, f"cat {path}")
    if result.returncode != 0:
        die(f"cannot read {path} from {image}: {result.stderr.strip()}")
    return result.stdout


def write_image_file(image: Path, path: str, content: str | bytes, mode: int = 0o100644) -> None:
    binary = isinstance(content, (bytes, bytearray))
    kwargs = {} if binary else {"encoding": "utf-8"}
    with tempfile.NamedTemporaryFile("wb" if binary else "w", delete=False, **kwargs) as handle:
        handle.write(content)
        temp_name = handle.name
    try:
        debugfs(image, f"rm {path}", write=True)
        debugfs(image, f"write {temp_name} {path}", write=True)
        inode = existing_inode(image, path)
        if inode is None:
            die(f"failed to create {path} in {image}")
        debugfs(image, f"sif <{inode}> mode 0{mode:o}", write=True)
        debugfs(image, f"sif <{inode}> uid 0", write=True)
        debugfs(image, f"sif <{inode}> gid 0", write=True)
        debugfs(image, f"sif <{inode}> links_count 1", write=True)
    finally:
        os.unlink(temp_name)


def patch_rootfs(rootfs: Path, uuid: str) -> None:
    """Point /etc/fstab at the ext4 UUID; the grow service stays enabled."""
    fstab = read_image_file(rootfs, "/etc/fstab")
    lines = fstab.splitlines()
    replaced = False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = stripped.split()
        if len(fields) >= 3 and fields[1] == "/":
            fields[0] = f"UUID={uuid}"
            lines[index] = " ".join(fields)
            replaced = True
            break
    if not replaced:
        lines.append(f"UUID={uuid} / ext4 defaults,noatime 0 1")
    new_fstab = "\n".join(lines).rstrip("\n") + "\n"
    write_image_file(rootfs, "/etc/fstab", new_fstab)
    print("fstab root entry:")
    print("  " + next(line for line in new_fstab.splitlines()
                       if line.split()[:1] and line.split()[0].startswith("UUID=")))

    # resize2fs.service stays enabled: local-resize2fs.sh now delegates to
    # histb-resize-root, which grows eMMC, TF card and USB roots alike.


def tune_uuid(image: Path) -> str:
    tune2fs = tool_path("tune2fs")
    blkid = tool_path("blkid")
    run([tune2fs, "-U", "random", image])
    result = run([blkid, "-s", "UUID", "-o", "value", image])
    uuid = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", uuid):
        die(f"unexpected ext4 UUID: {uuid!r}")
    return uuid


def resize_ext4(image: Path, size_bytes: int) -> None:
    e2fsck = tool_path("e2fsck")
    resize2fs = tool_path("resize2fs")
    with image.open("r+b") as handle:
        handle.truncate(size_bytes)
    run([e2fsck, "-f", "-y", image], check=False)
    run([resize2fs, image])
    run([e2fsck, "-f", "-y", image], check=False)


def fat32_geometry(handle) -> dict:
    boot = handle.read(SECTOR)
    if boot[510:512] != b"\x55\xaa":
        die("FAT boot sector signature missing")
    if not boot[0x52:0x5A].startswith(b"FAT32"):
        die("not a FAT32 filesystem")
    bytes_per_sector = struct.unpack_from("<H", boot, 0x0B)[0]
    sectors_per_cluster = boot[0x0D]
    reserved = struct.unpack_from("<H", boot, 0x0E)[0]
    fat_count = boot[0x10]
    total16 = struct.unpack_from("<H", boot, 0x13)[0]
    total32 = struct.unpack_from("<I", boot, 0x20)[0]
    fat_size = struct.unpack_from("<I", boot, 0x24)[0]
    root_cluster = struct.unpack_from("<I", boot, 0x2C)[0]
    fsinfo = struct.unpack_from("<H", boot, 0x30)[0]
    backup_boot = struct.unpack_from("<H", boot, 0x32)[0]
    total_sectors = total32 or total16
    data_start = reserved + fat_count * fat_size
    cluster_bytes = sectors_per_cluster * bytes_per_sector
    total_clusters = (total_sectors - data_start) // sectors_per_cluster
    return {
        "bytes_per_sector": bytes_per_sector,
        "cluster_bytes": cluster_bytes,
        "fat_count": fat_count,
        "fat_size": fat_size,
        "root_cluster": root_cluster,
        "fsinfo": fsinfo,
        "backup_boot": backup_boot,
        "data_start": data_start,
        "total_clusters": total_clusters,
        "fat_offset": reserved * bytes_per_sector,
    }


def fat32_put_file(image: Path, source: Path, short_name: str) -> None:
    """Insert one file into a freshly formatted FAT32 image (no mount/mtools)."""
    payload = source.read_bytes()
    base, _, ext = short_name.partition(".")
    name11 = (base.upper().ljust(8)[:8] + ext.upper().ljust(3)[:3]).encode("ascii")
    if len(name11) != 11:
        die("short file name is not 8.3 compatible")

    with image.open("r+b") as handle:
        geometry = fat32_geometry(handle)
        cluster_bytes = geometry["cluster_bytes"]
        needed = (len(payload) + cluster_bytes - 1) // cluster_bytes
        max_cluster = geometry["total_clusters"] + 1

        handle.seek(geometry["fat_offset"])
        fat = bytearray(handle.read(geometry["fat_size"] * geometry["bytes_per_sector"]))

        def fat_entry(cluster: int) -> int:
            return struct.unpack_from("<I", fat, cluster * 4)[0] & 0x0FFFFFFF

        free = [c for c in range(2, max_cluster + 1)
                if c != geometry["root_cluster"] and fat_entry(c) == 0]
        if len(free) < needed:
            die("FAT32 boot partition is too small for HIKERNEL.BIN")

        # Prefer a contiguous run; a fresh mkfs leaves the table contiguous.
        clusters = None
        run_start = 0
        for index in range(1, len(free) + 1):
            if index == len(free) or free[index] != free[index - 1] + 1:
                if index - run_start >= needed:
                    clusters = free[run_start:run_start + needed]
                    break
                run_start = index
        if clusters is None:
            clusters = free[:needed]

        for index, cluster in enumerate(clusters):
            following = clusters[index + 1] if index + 1 < len(clusters) else 0x0FFFFFFF
            struct.pack_into("<I", fat, cluster * 4, following)

        for copy in range(geometry["fat_count"]):
            handle.seek(geometry["fat_offset"] + copy * geometry["fat_size"] * geometry["bytes_per_sector"])
            handle.write(fat)

        data_offset = geometry["data_start"] * geometry["bytes_per_sector"]
        for index, cluster in enumerate(clusters):
            chunk = payload[index * cluster_bytes:(index + 1) * cluster_bytes]
            handle.seek(data_offset + (cluster - 2) * cluster_bytes)
            handle.write(chunk.ljust(cluster_bytes, b"\x00"))

        root_offset = data_offset + (geometry["root_cluster"] - 2) * cluster_bytes
        handle.seek(root_offset)
        root = bytearray(handle.read(cluster_bytes))
        slot = None
        for offset in range(0, cluster_bytes, 32):
            if root[offset] in (0x00, 0xE5):
                slot = offset
                break
        if slot is None:
            die("root directory has no free entry")

        entry = bytearray(32)
        entry[0:11] = name11
        entry[11] = 0x20  # archive
        first = clusters[0]
        struct.pack_into("<H", entry, 20, (first >> 16) & 0xFFFF)
        struct.pack_into("<H", entry, 26, first & 0xFFFF)
        struct.pack_into("<I", entry, 28, len(payload))
        root[slot:slot + 32] = entry
        handle.seek(root_offset)
        handle.write(root)

        if geometry["fsinfo"]:
            for sector in [geometry["fsinfo"], geometry["backup_boot"] + 1]:
                if not sector:
                    continue
                handle.seek(sector * geometry["bytes_per_sector"])
                info = bytearray(handle.read(geometry["bytes_per_sector"]))
                if info[0:4] == b"RRaA" and info[484:488] == b"rrAa":
                    current = struct.unpack_from("<I", info, 488)[0]
                    if current != 0xFFFFFFFF:
                        struct.pack_into("<I", info, 488, max(0, current - needed))
                    struct.pack_into("<I", info, 492, clusters[-1] + 1)
                    handle.seek(sector * geometry["bytes_per_sector"])
                    handle.write(info)

    fsck = shutil.which("fsck.fat", path=os.environ.get("PATH", "") + ":/usr/sbin:/sbin")
    if fsck:
        print("+ fsck.fat -n (boot partition)")
        result = subprocess.run([fsck, "-n", str(image)], text=True, capture_output=True)
        if result.returncode not in (0,):
            print(result.stdout)
            print(result.stderr, file=sys.stderr)
            die("FAT32 validation failed")


def write_mbr(target: Path, p1_start: int, p1_sectors: int,
              p2_start: int, p2_sectors: int) -> None:
    mbr = bytearray(SECTOR)
    disk_id = int.from_bytes(os.urandom(4), "little")
    struct.pack_into("<I", mbr, 440, disk_id)

    def entry(index: int, boot: bool, ptype: int, start: int, sectors: int) -> None:
        offset = MBR_PART_OFFSET + index * 16
        mbr[offset] = 0x80 if boot else 0x00
        mbr[offset + 1:offset + 4] = b"\xfe\xff\xff"
        mbr[offset + 4] = ptype
        mbr[offset + 5:offset + 8] = b"\xfe\xff\xff"
        struct.pack_into("<I", mbr, offset + 8, start)
        struct.pack_into("<I", mbr, offset + 12, sectors)

    entry(0, True, 0x0C, p1_start, p1_sectors)   # FAT32 LBA
    entry(1, False, 0x83, p2_start, p2_sectors)  # Linux
    mbr[510:512] = b"\x55\xaa"
    with target.open("r+b") as handle:
        handle.seek(0)
        handle.write(mbr)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    default_kernel = sdk_root() / "out/hi3798mv200_6.12/hi_kernel.bin"
    default_rootfs = Path.home() / "histb/build/debian/rootfs-adapted.img"
    default_output = sdk_root() / "out/hi3798mv200_6.12/media/histb-mv200-boot.img"

    parser = argparse.ArgumentParser(
        description="Build one raw TF/USB boot image (MBR + FAT32 boot + ext4 root).")
    parser.add_argument("--kernel", type=Path, default=default_kernel,
                        help="HIKERNEL.BIN / FIP (default: %(default)s)")
    parser.add_argument("--rootfs", type=Path, default=default_rootfs,
                        help="raw ext4 root filesystem (default: %(default)s)")
    parser.add_argument("--output", type=Path, default=default_output,
                        help="output raw image (default: %(default)s)")
    parser.add_argument("--size", default="4G",
                        help="whole image size, must fit the smallest media; "
                             "ignored with --fit-rootfs (default: 4G)")
    parser.add_argument("--boot-size", default="512M",
                        help="FAT32 boot partition size (default: 512M)")
    parser.add_argument("--label", default="HISTBBOOT",
                        help="FAT32 volume label (default: %(default)s)")
    parser.add_argument("--fit-rootfs", action="store_true",
                        help="end the image exactly at the root filesystem; copy "
                             "the rootfs with label SYSTEM and let it grow on first boot")
    parser.add_argument("--no-digest", action="store_true",
                        help="skip the whole-image SHA-256; the caller verifies the "
                             "image itself (used for multi-gigabyte ROM payloads)")
    args = parser.parse_args()

    fat_mkfs = mkfs_fat_tool()
    required = ["tune2fs"]
    if not args.fit_rootfs:
        required += ["debugfs", "resize2fs", "tune2fs", "e2fsck", "blkid"]
    for name in required:
        tool_path(name)
    if not args.kernel.is_file():
        die(f"kernel image not found: {args.kernel}")
    if not args.rootfs.is_file():
        die(f"root filesystem image not found: {args.rootfs}")

    boot_size = parse_size(args.boot_size)
    boot_sectors = boot_size // SECTOR
    if boot_size % SECTOR or boot_sectors < 2048:
        die("--boot-size must be a multiple of 512 and at least 1 MiB")
    p1_start = BOOT_PART_LBA
    p2_start = p1_start + boot_sectors
    rootfs_size = args.rootfs.stat().st_size
    if args.fit_rootfs:
        p2_size = ((rootfs_size + SECTOR - 1) // SECTOR) * SECTOR
        p2_sectors = p2_size // SECTOR
        image_size = (p2_start + p2_sectors) * SECTOR
    else:
        image_size = parse_size(args.size)
        total_sectors = image_size // SECTOR
        p2_sectors = total_sectors - p2_start
        if p2_sectors <= 0:
            die("image is too small for the requested boot partition")
        p2_size = p2_sectors * SECTOR
        if p2_size < rootfs_size:
            die(f"root partition {p2_size} is smaller than rootfs image {rootfs_size}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="histb-media-", dir=args.output.parent) as temp_name:
        temp = Path(temp_name)
        p1 = temp / "boot.vfat"
        p2 = temp / "root.ext4"

        print(f"preparing FAT32 boot partition ({boot_size} bytes)")
        with p1.open("wb") as handle:
            handle.truncate(boot_size)
        run([fat_mkfs, "-F", "32", "-n", args.label, p1])
        fat32_put_file(p1, args.kernel, "HIKERNEL.BIN")

        with args.rootfs.open("rb") as root:
            root.seek(1024 + 120)
            label = root.read(16).rstrip(b"\0")
        uuid = None
        if args.fit_rootfs and label == b"SYSTEM":
            # p2 is exactly the caller's rootfs, so it can be streamed straight
            # into the image.  Staging a multi-gigabyte ROM rootfs in a temp
            # copy first would write the same payload twice.
            print("fit-rootfs: rootfs label SYSTEM; streamed straight into the image")
        elif args.fit_rootfs:
            # Standalone callers may hand over a differently labelled rootfs;
            # that rare case keeps the staged copy so tune2fs can fix it.
            print("fit-rootfs: rewriting rootfs label to SYSTEM")
            shutil.copy2(args.rootfs, p2)
            run([tool_path("tune2fs"), "-L", "SYSTEM", p2])
        else:
            print(f"preparing ext4 root partition ({p2_size} bytes)")
            shutil.copy2(args.rootfs, p2)
            if label != b"SYSTEM":
                run([tool_path("tune2fs"), "-L", "SYSTEM", p2])
            resize_ext4(p2, p2_size)
            uuid = tune_uuid(p2)
            patch_rootfs(p2, uuid)
            run([tool_path("e2fsck"), "-f", "-y", p2], check=False)

        print(f"assembling {args.output} ({image_size} bytes)")
        with args.output.open("wb") as handle:
            handle.truncate(image_size)
        write_mbr(args.output, p1_start, boot_sectors, p2_start, p2_sectors)
        with args.output.open("r+b") as dst, p1.open("rb") as src:
            dst.seek(p1_start * SECTOR)
            shutil.copyfileobj(src, dst)
        # --fit-rootfs leaves p2 unwritten on purpose: p2 starts exactly where
        # the caller's rootfs starts in the output, so one sequential copy is
        # the whole payload.  Staging it through a temp file would double the
        # writes for a multi-gigabyte ROM image.
        root_source = p2 if p2.exists() else args.rootfs
        with args.output.open("r+b") as dst, root_source.open("rb") as src:
            dst.seek(p2_start * SECTOR)
            shutil.copyfileobj(src, dst)

    if args.no_digest:
        # Multi-gigabyte ROM payloads: the packaging step writes SHA256SUMS
        # anyway, so hashing the just-written image here would read it twice.
        digest = None
        checksum = None
    else:
        digest = sha256(args.output)
        checksum = args.output.with_name(args.output.name + ".sha256")
        checksum.write_text(f"{digest}  {args.output.name}\n", encoding="utf-8")
    print()
    print("image :", args.output)
    print("size  :", args.output.stat().st_size)
    if digest:
        print("sha256:", digest)
        print("sha256 file:", checksum)
    else:
        print("sha256: skipped (--no-digest; see the release SHA256SUMS)")
    if uuid:
        print("rootfs UUID:", uuid)
    print()
    print("layout:")
    print(f"  p1 FAT32  start={p1_start} sectors ({p1_start * SECTOR} bytes), "
          f"size={boot_sectors} sectors, contains HIKERNEL.BIN")
    print(f"  p2 ext4   start={p2_start} sectors ({p2_start * SECTOR} bytes), "
          f"size={p2_sectors} sectors")
    if args.fit_rootfs:
        print("  rootfs label SYSTEM; histb-resize-root grows it on first boot")
    print()
    print("write to TF or USB (this erases the whole device):")
    print(f"  sudo dd if={args.output} of=/dev/sdX bs=4M conv=fsync status=progress")
    print("  USB boot: root=/dev/sda2    TF boot: root=/dev/mmcblk1p2")
    print("Both bootargs are supplied by the eMMC fastboot environment.")


if __name__ == "__main__":
    main()
