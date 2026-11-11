#!/bin/bash
#================================================================
#  initramfs.sh - build the Debian boot initramfs for
#  Hi3798MV200 / Linux 6.12 (ARM64).
#
#  The initramfs is intentionally tiny: a statically linked
#  aarch64 busybox plus an /init that mounts /proc, /sys and
#  /dev, mounts the eMMC root and starts Debian (with a rescue shell).
#
#  Output:
#    out/hi3798mv200_6.12/initramfs.cpio.gz
#
#  Usage:
#    ./scripts/kernel612/build/initramfs.sh
#================================================================
set -euo pipefail

SDK_DIR="$(cd "$(dirname "$0")/../../.." && pwd)"
OUT_DIR="${HISTB_INITRAMFS_OUT:-${SDK_DIR}/out/hi3798mv200_6.12}"
mkdir -p "$OUT_DIR"
BB="${HISTB_INITRAMFS_BUSYBOX:-${SDK_DIR}/out/hi3798mv200_6.12/initramfs-build/busybox-1_26_2/busybox}"
KERNEL_BUILD="${SDK_DIR}/source/kernel/linux-6.12.y/.build"
GEN_INIT_CPIO="${KERNEL_BUILD}/usr/gen_init_cpio"
CPIO_GZ="${OUT_DIR}/initramfs.cpio.gz"
SPEC="${OUT_DIR}/initramfs.list"

die() { echo "ERROR: $*" >&2; exit 1; }

INIT_SOURCE="${SDK_DIR}/scripts/kernel612/runtime/init"
[ -f "${INIT_SOURCE}" ] || die "missing ${INIT_SOURCE}"
[ -x "${BB}" ] || die "busybox not built: ${BB}
  build it with:
    cd ${OUT_DIR}/initramfs-build/busybox-1_26_2 && \
    PATH=${SDK_DIR}/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin:\$PATH \
    make ARCH=arm64 CROSS_COMPILE=aarch64-none-linux-gnu- -j\$(nproc) busybox"

# gen_init_cpio is built as part of a kernel build; rebuild it if the
# output tree was wiped but the source tree is intact.
if [ ! -x "${GEN_INIT_CPIO}" ]; then
    echo "building gen_init_cpio ..."
    make -C "${SDK_DIR}/source/kernel/linux-6.12.y" \
        ARCH=arm64 CROSS_COMPILE=aarch64-none-linux-gnu- \
        O="${KERNEL_BUILD}" usr/gen_init_cpio >/dev/null
fi
[ -x "${GEN_INIT_CPIO}" ] || die "gen_init_cpio not found: ${GEN_INIT_CPIO}"

cat > "${SPEC}" <<EOF
# <name> <type> <mode> <uid> <gid> [<location> | <major> <minor>]
dir  /bin    0755 0 0
dir  /sbin   0755 0 0
dir  /etc    0755 0 0
dir  /proc   0555 0 0
dir  /sys    0555 0 0
dir  /dev    0755 0 0
dir  /tmp    1777 0 0
dir  /run    0755 0 0
dir  /newroot 0755 0 0

file /init       ${INIT_SOURCE}  0755 0 0
file /bin/busybox ${BB}        0755 0 0
file /bin/emmc-check ${SDK_DIR}/scripts/kernel612/runtime/emmc-check.sh 0755 0 0

slink /bin/sh        busybox 0777 0 0
slink /bin/ash       busybox 0777 0 0
slink /bin/mount     busybox 0777 0 0
slink /bin/umount    busybox 0777 0 0
slink /bin/cat       busybox 0777 0 0
slink /bin/ls        busybox 0777 0 0
slink /bin/echo      busybox 0777 0 0
slink /bin/dmesg     busybox 0777 0 0
slink /bin/free      busybox 0777 0 0
slink /bin/grep      busybox 0777 0 0
slink /bin/head      busybox 0777 0 0
slink /bin/ps        busybox 0777 0 0
slink /bin/kill      busybox 0777 0 0
slink /bin/sleep     busybox 0777 0 0
slink /bin/mkdir     busybox 0777 0 0
slink /bin/mknod     busybox 0777 0 0
slink /bin/uname     busybox 0777 0 0
slink /bin/vi        busybox 0777 0 0
slink /bin/less      busybox 0777 0 0
slink /bin/more      busybox 0777 0 0
slink /bin/reboot    busybox 0777 0 0
slink /bin/poweroff  busybox 0777 0 0
slink /sbin/init     ../bin/busybox 0777 0 0

nod  /dev/console 0600 0 0 c 5 1
nod  /dev/null    0666 0 0 c 1 3
EOF

cd "${OUT_DIR}"
"${GEN_INIT_CPIO}" "${SPEC}" | gzip -9 -n > "${CPIO_GZ}.tmp"
mv -f "${CPIO_GZ}.tmp" "${CPIO_GZ}"

echo "initramfs: ${CPIO_GZ} ($(stat -c%s "${CPIO_GZ}") bytes)"
