#!/usr/bin/env python3
"""Off-device contract test for the persistent boot-medium switch helper.

Uses the helper's environment overrides so no device is touched: the bootargs
"partition" is a temporary regular file, /proc/cmdline is a temporary file and
the reboot hook is replaced by a marker command.
"""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

SDK = Path(__file__).resolve().parents[2]
HELPER = SDK / 'scripts/kernel612/runtime/histb-system-switch'
SIZE = 64 * 1024
AUTO = b'A' * SIZE
EMMC = b'B' * SIZE
# The blobs are stored in the test with different bytes, but the helper only
# compares digests, so any 64 KiB content works.


def digest(data):
    return hashlib.sha256(data).hexdigest()


with tempfile.TemporaryDirectory(prefix='histb-switch-') as name:
    root = Path(name)
    part = root / 'p2.bin'
    auto = root / 'auto.bin'
    emmc = root / 'emmc.bin'
    cmdline = root / 'cmdline'
    rebooted = root / 'rebooted'
    auto.write_bytes(AUTO)
    emmc.write_bytes(EMMC)
    part.write_bytes(AUTO)
    reboot_cmd = str(root / 'reboot.sh')
    Path(reboot_cmd).write_text('#!/bin/sh\necho rebooted >> ' + str(rebooted) + '\n')
    Path(reboot_cmd).chmod(0o755)

    def run(command, medium):
        cmdline.write_text('console=tty0 root=' + medium + ' rootfstype=ext4\n')
        env = dict(os.environ,
                   HISTB_SWITCH_BOOTARGS_PART=str(part),
                   HISTB_SWITCH_AUTO_BOOTARGS=str(auto),
                   HISTB_SWITCH_EMMC_BOOTARGS=str(emmc),
                   HISTB_SWITCH_CMDLINE=str(cmdline),
                   HISTB_SWITCH_REBOOT=reboot_cmd)
        return subprocess.run(['sh', str(HELPER), command], env=env,
                              text=True, capture_output=True)

    assert run('status', '/dev/mmcblk0p8').stdout.strip() == 'medium=internal'
    assert run('status', '/dev/mmcblk1p2').stdout.strip() == 'medium=external'
    assert run('status', '/dev/sda2').stdout.strip() == 'medium=external'
    assert run('status', '/dev/unknown').stdout.strip() == 'medium=unknown'

    # Internal -> external: restore the default image, then reboot.
    part.write_bytes(EMMC)
    result = run('switch', '/dev/mmcblk0p8')
    assert result.returncode == 0, result.stderr
    assert 'switching to external system' in result.stdout
    assert part.read_bytes() == AUTO
    assert rebooted.is_file()

    # External -> internal: write the eMMC-only image, then reboot.
    rebooted.unlink()
    part.write_bytes(AUTO)
    result = run('switch', '/dev/mmcblk1p2')
    assert result.returncode == 0, result.stderr
    assert 'switching to internal system' in result.stdout
    assert part.read_bytes() == EMMC
    assert rebooted.is_file()

    # The choice is persistent: an internal boot keeps the eMMC-only image.
    part.write_bytes(EMMC)
    result = run('status', '/dev/mmcblk0p8')
    assert result.returncode == 0 and result.stdout.strip() == 'medium=internal'
    assert part.read_bytes() == EMMC

    # Switching back to external restores the default USB -> TF -> eMMC image.
    rebooted.unlink()
    result = run('switch', '/dev/mmcblk0p8')
    assert result.returncode == 0, result.stderr
    assert part.read_bytes() == AUTO
    assert rebooted.is_file()

    # There is no automatic restore command any more.
    result = run('restore', '/dev/mmcblk0p8')
    assert result.returncode != 0 and 'usage:' in result.stderr
    assert part.read_bytes() == AUTO

    # The shared resize core must not reset the switch on internal boot.
    resize = (SDK / 'scripts/kernel612/runtime/histb-resize-root').read_text()
    assert 'histb-system-switch' not in resize

    # A short or missing blob is rejected without touching the partition.
    short = root / 'short.bin'
    short.write_bytes(b'x')
    cmdline.write_text('root=/dev/sda2\n')
    env = dict(os.environ,
               HISTB_SWITCH_BOOTARGS_PART=str(part),
               HISTB_SWITCH_AUTO_BOOTARGS=str(auto),
               HISTB_SWITCH_EMMC_BOOTARGS=str(short),
               HISTB_SWITCH_CMDLINE=str(cmdline),
               HISTB_SWITCH_REBOOT=reboot_cmd)
    before = part.read_bytes()
    result = subprocess.run(['sh', str(HELPER), 'switch'], env=env,
                            text=True, capture_output=True)
    assert result.returncode != 0 and 'invalid bootargs image size' in result.stderr
    assert part.read_bytes() == before

    # Unknown medium is refused.
    result = run('switch', '/dev/unknown')
    assert result.returncode != 0 and 'cannot determine current boot medium' in result.stderr

print('PASS: persistent boot-medium switch writes the chosen image and keeps it across reboots')
