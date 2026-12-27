#!/usr/bin/env python3
"""Integration: actual ext4/FAT/MBR, sparse round-trip and failed-release retention.

Uses a freshly adapted Debian rootfs and the real common package. It never boots
or writes a device. Optional --emuelec-rootfs checks that system's assembled image.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
import tempfile

SDK = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('images', SDK / 'scripts/images/package.py')
images = importlib.util.module_from_spec(spec)
spec.loader.exec_module(images)


def run(*args, ok=True):
    result = subprocess.run(list(map(str, args)), text=True, capture_output=True)
    if ok and result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rootfs', type=Path, required=True)
    p.add_argument('--platform', type=Path, default=SDK / 'out/hi3798mv200_6.12/platform/bookworm/kernel-candidate')
    p.add_argument('--emuelec-rootfs', type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix='histb-image-test-') as name:
        root = Path(name)
        sparse = root / 'rootfs.sparse'
        images.encode_sparse(args.rootfs, sparse)
        decoded = root / 'decoded.raw'
        images.sparse.convert(sparse, decoded)
        assert images.sha256(decoded) == images.sha256(args.rootfs)
        # Verify no skipped zero blocks and bounded transport payloads.
        with sparse.open('rb') as f:
            header = struct.unpack('<IHHHHIIII', f.read(28))
            for _ in range(header[7]):
                kind, _, blocks, length = struct.unpack('<HHII', f.read(12))
                assert kind in (0xCAC1, 0xCAC2)
                assert kind != 0xCAC1 or length - 12 <= images.RAW_LIMIT
                f.seek(length - 12, 1)
        out = root / 'published'
        command = ['python3', SDK / 'scripts/images/package.py', '--system', 'debian',
                   '--rootfs', sparse, '--platform', args.platform, '--output', out]
        run(*command)
        subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=out, check=True, stdout=subprocess.DEVNULL)
        assert [f.name for f in out.glob('*.img')] == ['debian-mv200.img']
        meta = json.loads((out / 'manifest.json').read_text())
        assert meta['kernel_release'] == (args.platform / 'kernel-release.txt').read_text().strip()
        assert meta['labels'] == ['HISTBBOOT', 'SYSTEM'] and meta['media'] == ['USB', 'TF']
        raw = root / 'published.raw'
        images.sparse.convert(out / 'partitions/rootfs.ext4', raw)
        images.validate_disk(out / 'debian-mv200.img', raw, args.platform)
        metadata = run('debugfs', '-R', 'stat /usr/sbin/histb-resize-root', raw).stdout
        assert 'Mode:  0755' in metadata
        core = root / 'resize-core'
        images.image_file(raw, '/usr/sbin/histb-resize-root', core)
        assert images.sha256(core) == images.sha256(images.RUNTIME / 'histb-resize-root')
        # Shared one-shot boot-medium switch and both 64 KiB env images.
        switch_meta = run('debugfs', '-R', 'stat /usr/sbin/histb-system-switch', raw).stdout
        assert 'Mode:  0755' in switch_meta
        switch = root / 'system-switch'
        images.image_file(raw, '/usr/sbin/histb-system-switch', switch)
        assert images.sha256(switch) == images.sha256(images.RUNTIME / 'histb-system-switch')
        for target, name in (('/etc/histb-bootargs-auto.bin', 'bootargs.bin'),
                             ('/etc/histb-bootargs-force-emmc.bin', 'bootargs-force-emmc.bin')):
            blob = root / name
            images.image_file(raw, target, blob)
            assert blob.stat().st_size == 64 * 1024
            assert images.sha256(blob) == images.sha256(args.platform / name)
        root_fstab = run('debugfs', '-R', 'cat /etc/fstab', raw).stdout
        assert 'UUID=' + meta['rootfs_uuid'] in root_fstab and '/dev/mmcblk0p7' not in root_fstab
        # The eMMC partition package ships the p7 deviceinfo record and a p8
        # rootfs row; the common package supplies the 512 KiB deviceinfo image.
        partition_parts = out / 'partitions'
        assert (partition_parts / 'deviceinfo.img').is_file()
        assert (partition_parts / 'deviceinfo.img').stat().st_size == 512 * 1024
        assert images.sha256(partition_parts / 'deviceinfo.img') == images.sha256(args.platform / 'deviceinfo.img')
        # Per-register fastboot images travel with the eMMC partition package.
        fastboot_manifest = json.loads((partition_parts / 'fastboot/manifest.json').read_text())
        assert fastboot_manifest['target'] == 'hi3798mv200'
        assert len(fastboot_manifest['variants']) == len(list((SDK / 'source/boot/sysreg/hi3798mv200').glob('*.reg')))
        for item in fastboot_manifest['variants']:
            variant = partition_parts / 'fastboot' / item['file']
            assert variant.is_file() and images.sha256(variant) == item['sha256']
            assert images.sha256(variant) == images.sha256(args.platform / 'fastboot' / item['file'])
        assert 'partitions/fastboot/' in (out / 'README.txt').read_text()
        partition_xml = (partition_parts / 'emmc_partitions.xml').read_text(encoding='utf-8')
        assert 'PartitionName="deviceinfo"' in partition_xml and 'Start="46M"' in partition_xml
        assert 'PartitionName="rootfs"' in partition_xml and 'Start="50M"' in partition_xml
        # The retained package must survive a stale module, even with the same release.
        before = images.sha256(out / 'SHA256SUMS')
        bad = root / 'bad.raw'
        shutil.copyfile(args.rootfs, bad)
        release = meta['kernel_release']
        target = images.root_path(bad, '/lib/modules/' + release + '/kernel/drivers/histb612/hi_fb.ko')
        run('debugfs', '-w', '-R', 'rm ' + target, bad)
        result = run('python3', SDK / 'scripts/images/package.py', '--system', 'debian',
                     '--rootfs', bad, '--platform', args.platform, '--output', out, ok=False)
        assert result.returncode and 'rootfs/common package mismatch' in result.stderr
        assert images.sha256(out / 'SHA256SUMS') == before
        # Missing HisiELEC app must not turn a plain Debian rootfs into a HisiELEC release.
        result = run('python3', SDK / 'scripts/images/package.py', '--system', 'hisielec',
                     '--rootfs', args.rootfs, '--platform', args.platform, '--output', root / 'hisi', ok=False)
        assert result.returncode and not (root / 'hisi').exists()
        # Selecting a format must omit the unrequested products, not generate
        # and discard them. Disk-only also works without board Logo/PQ inputs.
        for form in ('partitions', 'disk', 'rootfs'):
            selected = root / ('only-' + form)
            command = ['python3', SDK / 'scripts/images/package.py', '--system', 'debian',
                       '--rootfs', args.rootfs, '--platform', args.platform,
                       '--output', selected, '--formats', form]
            if form != 'partitions':
                command += ['--board-images', root / 'no-board-files']
            run(*command)
            selected_meta = json.loads((selected / 'manifest.json').read_text())
            assert selected_meta['formats'] == [form]
            assert (selected / 'partitions').exists() == (form == 'partitions')
            assert (selected / 'debian-mv200.img').exists() == (form == 'disk')
            assert (selected / 'rootfs.ext4').exists() == (form == 'rootfs')
            assert ('MBR/FAT/ext4' in selected_meta['checks']) == (form == 'disk')
            subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=selected,
                           check=True, stdout=subprocess.DEVNULL)
        # ROM payloads are a removable-media feature.  The disk image must carry
        # the whole tree, the eMMC partition package built in the same run must
        # stay byte-identical to the ROM-free input, and asking for ROMs without
        # the disk output must fail instead of silently dropping them.  A plain
        # Debian rootfs has no /storage, so the fixture adds it first; the
        # EmuELEC rootfs already ships one.
        roms_archive = root / 'roms.tar.gz'
        xz_archive = root / 'roms.tar.xz'
        for name, size in (('nes/Super Mario Bros.zip', 4096),
                           ('snes/Contra III.SMC', 8192),
                           ('fbneo/1941/images/1941-title.png', 512)):
            payload = root / 'roms-fixture' / name
            payload.parent.mkdir(parents=True, exist_ok=True)
            payload.write_bytes(b'\xa5' * size)
        # roms_tree() used to pass tar --gzip unconditionally; packaging must
        # accept both the legacy gzip archive and the xz one used for larger
        # ROM collections.
        for archive_path, mode in ((roms_archive, 'w:gz'), (xz_archive, 'w:xz')):
            with tarfile.open(archive_path, mode) as archive:
                archive.add(root / 'roms-fixture', arcname='roms')
        # The real, multi-gigabyte ROM collection is delivered as .tar.xz.
        # roms_tree() must extract it through tar's magic auto-detection (the
        # old code forced --gzip); prove both formats yield the same file set.
        xz_tree = images.roms_tree(xz_archive, root)
        assert sorted(str(p.relative_to(xz_tree)) for p in xz_tree.rglob('*')
                      if p.is_file()) == ['fbneo/1941/images/1941-title.png',
                                         'nes/Super Mario Bros.zip',
                                         'snes/Contra III.SMC']
        roms_rootfs = root / 'roms-rootfs.raw'
        shutil.copyfile(args.rootfs, roms_rootfs)
        run('debugfs', '-w', '-R', 'mkdir /storage', roms_rootfs)
        roms_out = root / 'with-roms'
        # partitions/ is produced in the same run, so the real board artifacts
        # must stay reachable; this is exactly the mixed release a builder ships.
        run('python3', SDK / 'scripts/images/package.py', '--system', 'debian',
            '--rootfs', roms_rootfs, '--platform', args.platform,
            '--output', roms_out, '--formats', 'partitions', 'disk',
            '--roms-tar', roms_archive)
        roms_meta = json.loads((roms_out / 'manifest.json').read_text())
        assert roms_meta['roms']['path'] == '/storage/roms'
        assert roms_meta['roms']['files'] == 3 and roms_meta['roms']['directories'] == 5
        assert roms_meta['roms']['bytes'] == 4096 + 8192 + 512
        assert 'ROM tree listing' in roms_meta['checks']
        assert 'no ROM payload' not in (roms_out / 'README.txt').read_text()
        # partitions/ is the eMMC package and must not contain the ROM tree.
        media = root / 'with-roms-media.raw'
        images.sparse.convert(roms_out / 'partitions/rootfs.ext4', media)
        absent = run('debugfs', '-R', 'ls /storage/roms', media, ok=False)
        # debugfs exits 0 for a missing path, so the lookup message is the signal.
        assert 'File not found' in absent.stderr, absent.stdout + absent.stderr
        # The published raw rootfs stays ROM-free while the media copy grew.
        assert roms_meta['roms']['media_rootfs_bytes'] > roms_meta['rootfs_bytes']
        # The disk image skips its own per-image digest when ROMs are present;
        # the release SHA256SUMS is the single full read of the image.
        assert not (roms_out / 'debian-mv200.img.sha256').exists()
        subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=roms_out,
                       check=True, stdout=subprocess.DEVNULL)
        # The disk image carries the ROMs inside p2.
        disk_meta = roms_meta['layout']
        base = disk_meta['p2_start'] * 512
        with (roms_out / 'debian-mv200.img').open('rb') as handle:
            handle.seek(base + 1024 + 56)
            assert handle.read(2) == b'\x53\xef'
        p2 = root / 'with-roms-p2.ext4'
        with (roms_out / 'debian-mv200.img').open('rb') as handle, p2.open('wb') as stream:
            handle.seek(base)
            for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                stream.write(chunk)
        listing = run('debugfs', '-R', 'ls -l "/storage/roms/nes"', p2).stdout
        assert 'Super Mario Bros.zip' in listing
        # Rejecting ROMs without the disk output keeps the eMMC package honest.
        result = run('python3', SDK / 'scripts/images/package.py', '--system', 'debian',
                     '--rootfs', args.rootfs, '--platform', args.platform,
                     '--output', root / 'roms-only-parts', '--formats', 'partitions',
                     '--roms-tar', roms_archive, ok=False)
        assert result.returncode and 'disk output' in result.stderr
        assert not (root / 'roms-only-parts').exists()
        if args.emuelec_rootfs:
            run('python3', SDK / 'scripts/images/package.py', '--system', 'emuelec',
                '--rootfs', args.emuelec_rootfs, '--platform', args.platform, '--output', root / 'emu')
            assert [f.name for f in (root / 'emu').glob('*.img')] == ['emuelec-mv200.img']
    print('PASS: shared images, sparse bounds/zero policy, UUID, exact rootfs bytes, module mismatch rejection and atomic publication')


if __name__ == '__main__':
    main()
