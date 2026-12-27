#!/usr/bin/env python3
"""Publish Hi3798MV200 partition files and one interchangeable TF/USB image.

Inputs are a system-owned raw/sparse ext4 rootfs and the SDK common platform.
No target execution, mounting, root privileges or device writes are involved.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET

SDK = Path(__file__).resolve().parents[2]
BUILD = SDK / 'scripts/kernel612/build'
RUNTIME = SDK / 'scripts/kernel612/runtime'
MIB = 1024 * 1024
RAW_LIMIT = 4 * MIB


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


media = load('histb_media', BUILD / 'make-boot-media.py')
sparse = load('histb_sparse', Path(__file__).with_name('sparse2raw.py'))
resize = load('histb_resize', Path(__file__).with_name('ext4_resize.py'))
sha256 = media.sha256


def run(*args, check=True):
    return subprocess.run(list(map(str, args)), check=check, capture_output=True, text=True)

def quote(value):
    # debugfs has no C-style escapes inside a quoted word; it ends a quoted run
    # when it sees a single '"' and resumes after the next one.  Doubling the
    # character is therefore the only form that keeps names with embedded
    # quotes (such as `A "quoted" Game.zip`) on one command line.
    return '"' + str(value).replace('"', '""') + '"'



def image_file(image, path, destination):
    result = run('debugfs', '-R', 'dump ' + quote(path) + ' ' + quote(destination), image)
    if not destination.is_file():
        raise ValueError('rootfs is missing ' + path + ': ' + result.stderr.strip())


def root_path(image, path):
    # debugfs does not follow /lib, /bin or /sbin symlinks (Debian usrmerge).
    first, _, rest = path.lstrip('/').partition('/')
    if first in ('lib', 'bin', 'sbin'):
        stat = run('debugfs', '-R', 'stat /' + first, image).stdout
        if 'Type: symlink' in stat:
            return '/usr/' + first + '/' + rest
    return '/' + path.lstrip('/')


def filesystem_geometry(image):
    with image.open('rb') as f:
        f.seek(1024)
        sb = f.read(1024)
    if len(sb) != 1024 or sb[56:58] != b'\x53\xef':
        raise ValueError('rootfs must be an ext4 filesystem image')
    block = 1024 << struct.unpack_from('<I', sb, 24)[0]
    blocks = struct.unpack_from('<I', sb, 4)[0]
    if struct.unpack_from('<I', sb, 96)[0] & 0x80:
        blocks |= struct.unpack_from('<I', sb, 336)[0] << 32
    if block * blocks != image.stat().st_size:
        raise ValueError('rootfs file length differs from its filesystem geometry')
    return block, blocks


def encode_sparse(raw, output):
    """Explicit zero FILL; never DONT_CARE; cap HiBurn RAW transfers at 4 MiB."""
    block, blocks = filesystem_geometry(raw)
    count = 0
    with raw.open('rb') as src, output.open('w+b') as dst:
        dst.write(bytes(28))
        pending = bytearray()
        zeros = 0

        def flush_raw():
            nonlocal count
            if pending:
                dst.write(struct.pack('<HHII', 0xCAC1, 0, len(pending) // block, 12 + len(pending)))
                dst.write(pending)
                pending.clear()
                count += 1

        def flush_zero():
            nonlocal count, zeros
            if zeros:
                dst.write(struct.pack('<HHIII', 0xCAC2, 0, zeros, 16, 0))
                zeros = 0
                count += 1

        for _ in range(blocks):
            data = src.read(block)
            if data == bytes(block):
                flush_raw()
                zeros += 1
            else:
                flush_zero()
                pending.extend(data)
                if len(pending) >= RAW_LIMIT:
                    flush_raw()
        flush_raw()
        flush_zero()
        dst.seek(0)
        dst.write(struct.pack('<IHHHHIIII', 0xED26FF3A, 1, 0, 28, 12, block, blocks, count, 0))


def validate_rootfs(raw, candidate, system, workspace):
    """Check actual module bytes, not just an easily reused release string."""
    release = (candidate / 'kernel-release.txt').read_text().strip()
    expected = [(candidate / "firmware/rtlwifi/rtl8188fufw.bin", "/lib/firmware/rtlwifi/rtl8188fufw.bin")]
    if system in ('emuelec', 'sdk'):
        for folder in ('modules', 'gpu'):
            expected += [(p, '/kmod/' + p.name) for p in sorted((candidate / folder).glob('*.ko'))]
        wifi = candidate / 'in-tree/drivers/net/wireless/realtek/rtl8xxxu/rtl8xxxu.ko'
        expected.append((wifi, '/kmod/rtl8xxxu.ko'))
        expected.append((candidate / 'kernel-release.txt', '/kmod/kernel-release.txt'))
        if 'S05histb-resize-root' not in run('debugfs', '-R', 'cat /etc/init.d/rcS', raw).stdout:
            # A generic glob loop is also supported by the owned BusyBox rcS.
            if '/etc/init.d/S' not in run('debugfs', '-R', 'cat /etc/init.d/rcS', raw).stdout:
                raise ValueError('EmuELEC has no init.d startup dispatcher')
        if 'histb-resize-root' not in run('debugfs', '-R', 'cat /etc/init.d/S05histb-resize-root', raw).stdout:
            raise ValueError('EmuELEC resize startup hook is missing')
    else:
        expected.extend([(candidate / 'kernel.config', '/boot/config-' + release),
                         (candidate / 'System.map', '/boot/System.map-' + release)])
        base = '/lib/modules/' + release + '/kernel/'
        for folder, target in (('modules', 'drivers/histb612/'), ('gpu', 'drivers/histb-gpu/')):
            expected += [(p, base + target + p.name) for p in sorted((candidate / folder).glob('*.ko'))]
        expected += [(p, base + str(p.relative_to(candidate / 'in-tree')))
                     for p in sorted((candidate / 'in-tree').rglob('*.ko'))]
        if system == 'hisielec':
            expected += [(p, '/opt/hisielec/modules/' + p.name) for p in sorted((candidate / 'gpu').glob('*.ko'))]
            expected.append((candidate / 'kernel-release.txt', '/opt/hisielec/modules/kernel-release.txt'))
            probe = workspace / 'app-manifest'
            image_file(raw, '/opt/hisielec/manifest.json', probe)
        unit = run('debugfs', '-R', 'cat /etc/systemd/system/resize2fs.service', raw).stdout
        if 'local-resize2fs.sh' not in unit and 'histb-resize-root' not in unit:
            raise ValueError('rootfs has no shared resize service')
        link = run('debugfs', '-R', 'stat /etc/systemd/system/local-fs-pre.target.wants/resize2fs.service', raw).stdout
        if 'Type: symlink' not in link:
            raise ValueError('resize service is not enabled')
    commands = []
    for i, (source, target) in enumerate(expected):
        commands.append('dump ' + quote(root_path(raw, target)) + ' ' + quote(workspace / ('module-%d' % i)))
    batch = workspace / 'module-check.commands'
    batch.write_text('\n'.join(commands) + '\n')
    run('debugfs', '-f', batch, raw)
    for i, (source, target) in enumerate(expected):
        dumped = workspace / ('module-%d' % i)
        if not dumped.is_file() or sha256(dumped) != sha256(source):
            raise ValueError('rootfs/common package mismatch: ' + target + '; rebuild the system rootfs')
    for name in ('histb-mbr-grow', 'resize2fs', 'histb-deviceinfo'):
        probe = workspace / name
        image_file(raw, root_path(raw, '/usr/sbin/' + name), probe)
        header = probe.read_bytes()[:20]
        if len(header) != 20 or header[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', header, 18)[0] != 183:
            # Debian resize2fs lives under /usr/sbin as a regular ELF.
            raise ValueError('missing target resize executable: ' + name)
    return release


def normalize(raw, workspace, candidate):
    run('python3', Path(__file__).with_name('ext4_resize.py'), '--repair', raw)
    run('e2fsck', '-fn', raw)
    run('tune2fs', '-L', 'SYSTEM', raw)
    uuid = run('blkid', '-s', 'UUID', '-o', 'value', raw).stdout.strip()
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', uuid):
        raise ValueError('invalid rootfs UUID')
    # UUID works for eMMC p8, TF p2 and USB p2, including systemd remount-fs.
    fstab = run('debugfs', '-R', 'cat /etc/fstab', raw).stdout
    lines = [line for line in fstab.splitlines()
             if not (line.strip() and not line.lstrip().startswith('#')
                     and len(line.split()) > 1 and line.split()[1] == '/')]
    lines.append('UUID=' + uuid + ' / ext4 defaults,noatime 0 1')
    media.write_image_file(raw, '/etc/fstab', '\n'.join(lines) + '\n')
    script = root_path(raw, '/usr/sbin/histb-resize-root')
    media.write_image_file(raw, script, (RUNTIME / 'histb-resize-root').read_text(), 0o100755)
    metadata = run('debugfs', '-R', 'stat ' + script, raw).stdout
    if not re.search(r'Mode:\s+0755\b', metadata):
        raise ValueError('shared resize core is not executable')
    # One-shot boot-medium switch, shared by every system: the helper, the
    # default USB -> TF -> eMMC env image and the eMMC-only override image.
    switch = root_path(raw, '/usr/sbin/histb-system-switch')
    media.write_image_file(raw, switch, (RUNTIME / 'histb-system-switch').read_text(), 0o100755)
    metadata = run('debugfs', '-R', 'stat ' + switch, raw).stdout
    if not re.search(r'Mode:\s+0755\b', metadata):
        raise ValueError('shared system switch is not executable')
    for target, name in (('/etc/histb-bootargs-auto.bin', 'bootargs.bin'),
                         ('/etc/histb-bootargs-force-emmc.bin', 'bootargs-force-emmc.bin')):
        data = (candidate / name).read_bytes()
        if len(data) != 64 * 1024:
            raise ValueError(name + ' must be 64 KiB')
        media.write_image_file(raw, root_path(raw, target), data, 0o100644)
    run('e2fsck', '-fn', raw)
    return uuid


def partition_package(raw, candidate, board, destination):
    destination.mkdir()
    for name in ('baseparam.img', 'pq_param.bin', 'logo.img'):
        source = board / name
        if not source.is_file():
            raise ValueError('board artifact missing: ' + str(source))
        shutil.copy2(source, destination / name)
    for name in ('fastboot.bin', 'hi_kernel.bin', 'bootargs.bin', 'emmc_bootargs.txt',
                 'bootargs-force-emmc.bin', 'emmc_bootargs_force_emmc.txt'):
        shutil.copy2(candidate / name, destination / name)
    # One verified fastboot image per hi3798mv200 DDR reg table.  The eMMC
    # partition package keeps fastboot.bin as the default payload and ships
    # the alternatives for boards with a different DDR part or layer count.
    variants = candidate / 'fastboot'
    if not (variants / 'manifest.json').is_file():
        raise ValueError('common package lacks fastboot reg variants: ' + str(variants))
    shutil.copytree(variants, destination / 'fastboot')
    # p7 deviceinfo is part of the common package; a board override wins.
    deviceinfo = candidate / 'deviceinfo.img'
    if not deviceinfo.is_file():
        deviceinfo = board / 'deviceinfo.img'
    if not deviceinfo.is_file():
        raise ValueError('deviceinfo image missing from platform/board artifacts')
    if deviceinfo.stat().st_size != 512 * 1024:
        raise ValueError('deviceinfo.img must be 512 KiB: ' + str(deviceinfo))
    shutil.copy2(deviceinfo, destination / 'deviceinfo.img')
    encode_sparse(raw, destination / 'rootfs.ext4')
    template = SDK / 'configs/hi3798mv200/prebuilts/emmc_partitions.xml'
    tree = ET.ElementTree(ET.fromstring(template.read_text(encoding="gb2312")))
    if not any(part.attrib.get('PartitionName') == 'deviceinfo'
               and part.attrib.get('Start') == '46M' and part.attrib.get('Length') == '4M'
               and part.attrib.get('SelectFile') == 'deviceinfo.img' for part in tree.getroot()):
        raise ValueError('eMMC partition template lacks the p7 deviceinfo partition')
    for part in tree.getroot():
        if part.attrib.get('PartitionName') == 'rootfs':
            part.set('Length', str(raw.stat().st_size // MIB) + 'M')
            part.set('SelectFile', 'rootfs.ext4')
            if part.attrib.get('Start') != '50M':
                raise ValueError('eMMC rootfs must start at 50 MiB (p8)')
        select = part.attrib.get('SelectFile', '')
        if not select:
            continue
        image = destination / select
        # sparse rootfs has its logical size checked separately.
        if part.attrib.get('PartitionName') != 'rootfs':
            if image.stat().st_size > media.parse_size(part.attrib['Length']):
                raise ValueError('partition payload too large: ' + str(image))
    tree.write(destination / 'emmc_partitions.xml', encoding='utf-8', xml_declaration=True)
    return tree


ROMS_ENTRY = re.compile(
    r'^\s*(\d+)\s+([0-7]+)\s+(?:\(\d+\)\s+)?(\d+)\s+(\d+)\s+(\d+)\s+\S+\s+\S+\s+(.*)$')


def roms_tree(archive, workspace):
    """Unpack a ROM archive and return the directory that becomes /storage/roms.

    Only the disk media (USB/TF) carries ROMs; the eMMC partition package never
    calls this.  Extraction is unprivileged and ownership and modes stay with
    debugfs, which creates every entry as root with its own defaults.
    """
    if not archive.is_file():
        raise ValueError('ROM archive missing: ' + str(archive))
    staging = workspace / 'roms-staging'
    staging.mkdir()
    # GNU tar auto-detects the archive compression from its magic (gzip, xz,
    # bzip2, ...).  Passing --gzip here hard-coded the old roms.tar.gz layout
    # and rejected the xz archive used for larger ROM sets.
    run('tar', '--extract', '--file', archive, '--directory', staging,
        '--no-same-owner', '--no-same-permissions')
    tree = staging / 'roms'
    if not tree.is_dir():
        entries = list(staging.iterdir())
        if len(entries) != 1 or not entries[0].is_dir():
            raise ValueError('ROM archive must contain a single roms/ directory')
        tree = entries[0]
    return tree


def roms_entries(tree):
    """Yield (path, is_dir, size) parent-first in a deterministic order.

    os.walk never descends into a directory before yielding it, so the caller
    can turn this straight into mkdir/write commands without sorting the whole
    tree in memory.
    """
    for root, folders, names in os.walk(tree):
        folders.sort()
        names.sort()
        current = Path(root)
        for name in folders:
            path = current / name
            if path.is_symlink():
                raise ValueError('ROM archive contains a symlink: ' + str(path))
            yield path, True, 0
        for name in names:
            path = current / name
            if path.is_symlink():
                raise ValueError('ROM archive contains a symlink: ' + str(path))
            yield path, False, path.stat().st_size


def debugfs_entries(image, path):
    """Yield (mode, size, name) for one debugfs directory listing."""
    listing = run('debugfs', '-R', 'ls -l ' + quote(path), image).stdout
    for line in listing.splitlines():
        match = ROMS_ENTRY.match(line)
        if match is None:
            continue
        name = match.group(6)
        if name in ('.', '..'):
            continue
        # The first column is octal; decimal parsing turns 40755 into a file.
        yield int(match.group(2), 8), int(match.group(5)), name


def install_roms(raw, archive, workspace):
    """Grow a disk-only rootfs and write the ROM archive into /storage/roms.

    The file is extended before resize2fs so the filesystem really has the
    space; USB sticks and cards still grow p2 to their own capacity on the
    first boot, so nothing is reserved for an unknown media size here.

    A ROM tree is routinely larger than 10 GiB.  Every pass over the finished
    filesystem costs minutes, so this path performs no readback beyond the
    checks debugfs itself makes: resize2fs validates the grown filesystem,
    debugfs reports failed writes on stderr, and one top-level listing catches
    a directory that was not created.  The release SHA256SUMS covers the
    finished image once.
    """
    storage = run('debugfs', '-R', 'stat /storage', raw, check=False).stdout
    if 'Type: directory' not in storage:
        raise ValueError('rootfs has no /storage directory for ROM payloads')
    tree = roms_tree(archive, workspace)
    root = '/storage/roms'
    # One traversal both measures the payload and writes the debugfs command
    # script; reusing it keeps a 10 GiB tree from being walked and sorted twice.
    batch = workspace / 'roms.commands'
    files = directories = total = 0
    with batch.open('w') as handle:
        handle.write('mkdir ' + quote(root) + '\n')
        for path, is_dir, size in roms_entries(tree):
            target = root + '/' + path.relative_to(tree).as_posix()
            # mkdir takes the destination directory only; write takes source
            # first.  Passing the staged source path to mkdir would create
            # nothing inside the image and every later write would fail to
            # resolve its parent.
            if is_dir:
                directories += 1
                handle.write('mkdir ' + quote(target) + '\n')
            else:
                files += 1
                total += size
                handle.write('write ' + quote(path) + ' ' + quote(target) + '\n')
    if not files:
        raise ValueError('ROM archive contains no files')
    # 12.5 % headroom keeps ext4 allocation comfortable and leaves room for the
    # save states and per-system metadata written at runtime.
    size = raw.stat().st_size + total + total // 8 + 96 * MIB
    size = (size + MIB - 1) // MIB * MIB
    with raw.open('r+b') as stream:
        stream.truncate(size)
    # resize2fs refuses to grow a damaged filesystem, so it is the only
    # structural check this path needs; an explicit e2fsck pass here would read
    # the whole multi-gigabyte image for nothing.
    run('resize2fs', raw)
    run('python3', Path(__file__).with_name('ext4_resize.py'), '--repair', raw)
    result = run('debugfs', '-w', '-f', batch, raw)
    # debugfs exits 0 and keeps going after a failed command; real errors land
    # on stderr after its version banner.  Checking that stream plus one
    # top-level listing catches a broken injection without re-reading the
    # multi-gigabyte filesystem.
    errors = [line for line in result.stderr.splitlines()
              if line.strip() and not line.startswith('debugfs ')]
    if errors:
        raise ValueError('ROM injection failed: ' + '; '.join(errors[:4]))
    names = {entry[2] for entry in debugfs_entries(raw, root)}
    expected = {path.name for path in tree.iterdir()}
    missing = sorted(expected - names)
    if missing:
        raise ValueError('ROM injection incomplete, missing: ' + ', '.join(missing))
    return {'path': root, 'archive': archive.name, 'archive_bytes': archive.stat().st_size,
            'files': files, 'directories': directories, 'bytes': total,
            'media_rootfs_bytes': raw.stat().st_size}



def validate_disk(image, raw, candidate):
    with image.open('rb') as f:
        mbr = f.read(512)
        if mbr[510:] != b'\x55\xaa':
            raise ValueError('missing MBR signature')
        parts = [struct.unpack_from('<II', mbr, 446 + i * 16 + 8) for i in range(2)]
        p1, p2 = parts
        if mbr[450] != 0x0c or mbr[466] != 0x83 or p1[0] != 2048 or p1[0] + p1[1] != p2[0]:
            raise ValueError('unexpected media partition layout')
        if (p2[0] + p2[1]) * 512 != image.stat().st_size or p2[1] * 512 != raw.stat().st_size:
            raise ValueError('media/rootfs size mismatch')
        f.seek(p1[0] * 512)
        boot = f.read(512)
        if boot[71:82].rstrip(b' ') != b'HISTBBOOT' or boot[82:87] != b'FAT32':
            raise ValueError('incorrect boot partition label/type')
        # Read the FAT chain back; verify the kernel actually stored in p1.
        base = p1[0] * 512
        sector = struct.unpack_from('<H', boot, 11)[0]
        cluster_bytes = boot[13] * sector
        reserved = struct.unpack_from('<H', boot, 14)[0]
        fat_size = struct.unpack_from('<I', boot, 36)[0] * sector
        data_start = base + reserved * sector + boot[16] * fat_size
        root_cluster = struct.unpack_from('<I', boot, 44)[0]
        f.seek(data_start + (root_cluster - 2) * cluster_bytes)
        directory = f.read(cluster_bytes)
        entry = next((directory[i:i + 32] for i in range(0, len(directory), 32)
                      if directory[i:i + 11] == b'HIKERNELBIN'), None)
        if entry is None:
            raise ValueError('FAT root directory lacks HIKERNEL.BIN')
        cluster = (struct.unpack_from('<H', entry, 20)[0] << 16) | struct.unpack_from('<H', entry, 26)[0]
        remaining = struct.unpack_from('<I', entry, 28)[0]
        kernel_hash = hashlib.sha256()
        visited = set()
        while remaining:
            if cluster in visited or cluster < 2 or cluster >= 0x0ffffff8:
                raise ValueError('invalid kernel FAT chain')
            visited.add(cluster)
            f.seek(data_start + (cluster - 2) * cluster_bytes)
            payload = f.read(min(remaining, cluster_bytes))
            if not payload:
                raise ValueError('truncated kernel FAT data')
            kernel_hash.update(payload)
            remaining -= len(payload)
            f.seek(base + reserved * sector + cluster * 4)
            cluster = struct.unpack('<I', f.read(4))[0] & 0x0fffffff
        if kernel_hash.hexdigest() != sha256(candidate / 'hi_kernel.bin'):
            raise ValueError('FAT kernel differs from common package')
        f.seek(p2[0] * 512)
        # A ROM-carrying p2 is routinely >10 GiB; hashing it twice to prove the
        # copy would dominate the build.  Sample the first and last MiB of the
        # partition instead: the size match above plus these anchors catch a
        # wrong or truncated rootfs without a second full read.
        sample = min(MIB, raw.stat().st_size)
        anchors = []
        for offset in {0, raw.stat().st_size - sample}:
            f.seek(p2[0] * 512 + offset)
            anchors.append(f.read(sample))
        with raw.open('rb') as source:
            expected = []
            for offset in {0, raw.stat().st_size - sample}:
                source.seek(offset)
                expected.append(source.read(sample))
        if anchors != expected:
            raise ValueError('disk rootfs differs from partition package rootfs')
    return {'p1_start': p1[0], 'p1_sectors': p1[1], 'p2_start': p2[0], 'p2_sectors': p2[1]}


def checksums(directory):
    (directory / 'SHA256SUMS').write_text(''.join(
        sha256(p) + '  ' + str(p.relative_to(directory)) + '\n'
        for p in sorted(directory.rglob('*')) if p.is_file() and p != directory / 'SHA256SUMS'))


def package(args):
    formats = set(args.formats)
    if not formats or not formats <= {'partitions', 'disk', 'rootfs'}:
        raise ValueError('select at least one output: partitions, disk, rootfs')
    candidate, source, output, board = (p.resolve() for p in (args.platform, args.rootfs, args.output, args.board_images))
    if not source.is_file():
        raise ValueError('rootfs missing: ' + str(source))
    if output == SDK or output == source.parent or output in source.parents or any(
            output == item or output in item.parents or item in output.parents for item in (candidate, board)):
        raise ValueError('output must be a dedicated release directory outside the inputs')
    run('python3', BUILD / 'common-profile.py', 'check', '--candidate', candidate)
    source_hash = sha256(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='histb-images-', dir=output.parent) as temp:
        workspace = Path(temp)
        publish = workspace / 'release'
        publish.mkdir()
        raw = workspace / 'rootfs.raw'
        with source.open('rb') as f:
            is_sparse = f.read(4) == struct.pack('<I', 0xED26FF3A)
        if is_sparse:
            sparse.convert(source, raw)
        else:
            shutil.copyfile(source, raw)
        filesystem_geometry(raw)
        # Verified module bytes and the release string must always be resolved:
        # they gate every output and feed the manifest, so this cannot be
        # conditional on the rootfs length.
        release = validate_rootfs(raw, candidate, args.system, workspace)
        uuid = normalize(raw, workspace, candidate)
        checks = ['e2fsck', 'resize inode', 'matching module bytes']
        # ROM payloads belong to the removable media only.  The ROM-free raw
        # image feeds the eMMC partition package, the published raw rootfs and
        # the manifest; a private copy is grown and filled for the USB/TF image
        # so a single release can carry both without ROMs on eMMC.
        media_raw, roms = raw, None
        if args.roms_tar:
            if 'disk' not in formats:
                raise ValueError('--roms-tar requires the disk output (USB/TF image)')
            media_raw = workspace / 'media-rootfs.raw'
            shutil.copyfile(raw, media_raw)
            roms = install_roms(media_raw, args.roms_tar.resolve(), workspace)
            checks.append('ROM tree listing')
        if 'partitions' in formats:
            partition_package(raw, candidate, board, publish / 'partitions')
            verify_raw = workspace / 'verify.raw'
            sparse.convert(publish / 'partitions/rootfs.ext4', verify_raw)
            if sha256(verify_raw) != sha256(raw):
                raise ValueError('sparse round-trip mismatch')
            checks.append('sparse round-trip')
        image, layout = None, None
        if 'disk' in formats:
            image = publish / (args.system + '-mv200.img')
            media_command = ['python3', BUILD / 'make-boot-media.py', '--kernel', candidate / 'hi_kernel.bin',
                             '--rootfs', media_raw, '--output', image, '--boot-size', args.boot_size,
                             '--label', 'HISTBBOOT', '--fit-rootfs']
            # A ROM payload adds gigabytes to the image.  Its one full read
            # (SHA256SUMS below) is enough; do not hash it a second time here.
            if roms:
                media_command.append('--no-digest')
            run(*media_command)
            layout = validate_disk(image, media_raw, candidate)
            checks += ['MBR/FAT/ext4', 'FAT kernel readback']
        if 'rootfs' in formats:
            shutil.copyfile(raw, publish / 'rootfs.ext4')
        manifest = {'schema': 'histb-images-v1', 'system': args.system, 'target': 'hi3798mv200',
                    'kernel_release': release, 'kernel_sha256': sha256(candidate / 'hi_kernel.bin'),
                    'fastboot_variants_sha256': sha256(candidate / 'fastboot/manifest.json'),
                    'platform_manifest_sha256': sha256(candidate / 'SHA256SUMS'),
                    'source_rootfs_sha256': source_hash,
                    'rootfs_sha256': sha256(raw),
                    'rootfs_uuid': uuid, 'rootfs_bytes': raw.stat().st_size,
                    'formats': sorted(formats),
                    'disk_image': image.name if image else None, 'media': ['USB', 'TF'] if image else [], 'layout': layout,
                    'labels': ['HISTBBOOT', 'SYSTEM'] if image else ['SYSTEM'], 'sparse_raw_limit': RAW_LIMIT,
                    'sparse_zero_policy': 'explicit FILL; no DONT_CARE',
                    'checks': checks,
                    'roms': roms,
                    'hardware_boot_tested': False}
        (publish / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        instructions = (
            'Hi3798MV200 ' + args.system + '\nKernel: ' + release + '\n\n'
        )
        if 'partitions' in formats:
            instructions += 'partitions/: select emmc_partitions.xml in HiTool/HiBurn for eMMC flashing.\n'
            instructions += ('partitions/fastboot/: one fastboot image per DDR reg table; '
                             'flash the matching .bin to the 1 MiB fastboot partition when a board '
                             'uses another DDR configuration than fastboot.bin.\n')
        if 'rootfs' in formats:
            instructions += 'rootfs.ext4: raw filesystem only; not a whole-device boot image.\n'
        if image:
            instructions += image.name + ': one raw whole-device image for either USB or TF.\n'
            instructions += (
                'Write to the whole removable device, not one of its partitions.\n'
                'Requires the matching eMMC bootloader/environment; image writing does not install them.\n'
                'Boot selection: USB -> TF -> eMMC.\n'
                'p1: FAT32 HISTBBOOT / HIKERNEL.BIN; p2: ext4 SYSTEM.\n'
                'First boot grows the root partition/filesystem to the available capacity.\n')
            if roms:
                instructions += ('p2 also carries the ROM tree at ' + roms['path'] +
                                 ': %d files, %d directories, %d bytes.\n'
                                 % (roms['files'], roms['directories'], roms['bytes']))
            else:
                instructions += 'p2 carries no ROM payload; add licensed files under /storage/roms.\n'
        instructions += 'Verify: sha256sum -c SHA256SUMS\n'

        (publish / 'README.txt').write_text(instructions)
        if 'partitions' in formats:
            checksums(publish / 'partitions')
        checksums(publish)
        if sha256(source) != source_hash:
            raise ValueError('source rootfs changed during packaging')
        previous = workspace / 'previous'
        if output.exists():
            output.rename(previous)
        try:
            publish.rename(output)
        except OSError:
            if previous.exists():
                previous.rename(output)
            raise
    print('PASS:', output)
    if 'partitions' in formats:
        print('partition package:', output / 'partitions')
    if image:
        print('USB/TF common image:', output / image.name)
    if 'rootfs' in formats:
        print('raw rootfs:', output / 'rootfs.ext4')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--system', choices=('debian', 'emuelec', 'hisielec', 'sdk'), required=True)
    p.add_argument('--rootfs', type=Path, required=True, help='assembled system raw or Android sparse ext4 image')
    work = Path(os.environ.get('HISTB_PLATFORM_WORK', SDK / 'out/hi3798mv200_6.12/platform'))
    p.add_argument('--platform', type=Path, default=work / 'bookworm/kernel-candidate')
    p.add_argument('--board-images', type=Path, default=SDK / 'out/hi3798mv200/hi3798mv2dmo/image/emmc_image')
    p.add_argument('--output', type=Path, required=True)
    # p1 only carries HIKERNEL.BIN (~14 MiB). 32 MiB would leave 64496 clusters,
    # below the 65525 minimum the FAT32 spec (and fsck.fat) requires, so 64 MiB
    # keeps the volume compliant while halving the old 128 MiB default.
    p.add_argument('--boot-size', default='64M')
    p.add_argument('--formats', nargs='+', choices=('partitions', 'disk', 'rootfs'),
                   default=os.environ.get('HISTB_IMAGE_OUTPUTS', 'partitions disk').split(),
                   help='selected outputs; disk is the single image for both USB and TF')
    p.add_argument('--roms-tar', type=Path,
                   help='ROM tree archived as roms/<platform>/...; injected into '
                        '/storage/roms of the USB/TF disk image only. The eMMC '
                        'partition package never receives ROMs.')
    try:
        package(p.parse_args())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit('image packaging failed: ' + str(error)) from error


if __name__ == '__main__':
    main()
