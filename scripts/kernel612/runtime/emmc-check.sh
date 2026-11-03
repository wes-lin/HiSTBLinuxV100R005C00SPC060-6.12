#!/bin/sh
# Read-only checks for the stage-2 initramfs. Never mounts or writes storage.
set -eu
BB=/bin/busybox
printf '\n--- kernel and command line ---\n'
$BB uname -a
$BB cat /proc/cmdline
printf '\n--- memory ---\n'
$BB head -3 /proc/meminfo
printf '\n--- MMC messages ---\n'
$BB dmesg | $BB grep -iE 'mmc|dwmmc|crg|clock|defer' || true
printf '\n--- partitions ---\n'
$BB cat /proc/partitions
if [ ! -b /dev/mmcblk0 ]; then
    echo 'mmcblk0 is absent; save the full boot log for diagnosis.'
    exit 1
fi
printf '\n--- eMMC identity ---\n'
for item in name type cid csd; do
    if [ -r /sys/block/mmcblk0/device/$item ]; then
        printf '%s: ' "$item"
        $BB cat /sys/block/mmcblk0/device/$item
    fi
done
printf '\n--- first 1 MiB read, twice (hashes should match) ---\n'
# Read into RAM first so dd failures cannot be hidden by a successful hash.
$BB dd if=/dev/mmcblk0 of=/tmp/emmc-read-check.bin bs=4096 count=256
$BB sha256sum /tmp/emmc-read-check.bin
$BB dd if=/dev/mmcblk0 of=/tmp/emmc-read-check.bin bs=4096 count=256
$BB sha256sum /tmp/emmc-read-check.bin
$BB rm -f /tmp/emmc-read-check.bin
