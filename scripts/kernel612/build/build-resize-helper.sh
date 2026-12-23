#!/usr/bin/env bash
# Build the shared rootfs resize helper and install it into both port trees.
#
# There is exactly one source of truth for the resize logic:
#   runtime/histb-resize-root   POSIX sh core (eMMC / TF / USB detection)
#   runtime/histb-mbr-grow.c    MBR update + BLKPG online partition resize
#   runtime/histb-deviceinfo.c  eMMC p7 deviceinfo reader/writer/MAC setter
#
# This script cross-compiles the helper for both userlands, builds a static
# resize2fs for each (EmuELEC ships neither resize2fs nor e2fsck), and installs
# the target-correct set:
#   Debian  -> AArch64 (the Debian userland is 64-bit)
#   EmuELEC -> AArch64 by default (mv200 ABI); the armhf pair is kept in
#              port/resize-bin so prepare-sdk-integration.sh can stage it for
#              the 32-bit mv100 profile.
#
# Usage: build-resize-helper.sh [--aarch64-resize2fs PATH] [--armhf-resize2fs PATH]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="$(cd "${SCRIPT_DIR}/../runtime" && pwd)"
SDK_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
WORK_ROOT="${HISTB_WORK_ROOT:-$(cd "${SDK_ROOT}/.." && pwd)}"
DEBIAN_ROOT="${HISTB_DEBIAN_ROOT:-${WORK_ROOT}/debian-for-hi3798/rootfs}"
EMUELEC_OVERLAY="${HISTB_EMUELEC_OVERLAY:-${WORK_ROOT}/emuelec-for-hi3798/port/rootfs-overlay}"
EMUELEC_BIN_DIR="${HISTB_EMUELEC_BIN_DIR:-${WORK_ROOT}/emuelec-for-hi3798/port/resize-bin}"

TOOLS="${SDK_ROOT}/tools/linux/toolchains"
AARCH64_CC="${TOOLS}/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-gcc"
AARCH64_AR="${TOOLS}/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-ar"
AARCH64_RANLIB="${TOOLS}/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-ranlib"
AARCH64_STRIP="${TOOLS}/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-strip"
ARMHF_CC="${TOOLS}/arm-gcc12-linux-gnueabihf/bin/arm-none-linux-gnueabihf-gcc"
ARMHF_AR="${TOOLS}/arm-gcc12-linux-gnueabihf/bin/arm-none-linux-gnueabihf-ar"
ARMHF_RANLIB="${TOOLS}/arm-gcc12-linux-gnueabihf/bin/arm-none-linux-gnueabihf-ranlib"
ARMHF_STRIP="${TOOLS}/arm-gcc12-linux-gnueabihf/bin/arm-none-linux-gnueabihf-strip"

AARCH64_RESIZE2FS="${HISTB_AARCH64_RESIZE2FS:-${WORK_ROOT}/build/e2fsprogs-aarch64/src/obj/resize/resize2fs}"
ARMHF_RESIZE2FS="${HISTB_ARMHF_RESIZE2FS:-${WORK_ROOT}/build/e2fsprogs-armhf/src/obj/resize/resize2fs}"

die() { echo "ERROR: $*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --aarch64-resize2fs) AARCH64_RESIZE2FS="$2"; shift 2 ;;
        --armhf-resize2fs) ARMHF_RESIZE2FS="$2"; shift 2 ;;
        -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done

[[ -f "${RUNTIME_DIR}/histb-resize-root" ]] || die "missing resize core: ${RUNTIME_DIR}/histb-resize-root"
[[ -f "${RUNTIME_DIR}/histb-mbr-grow.c" ]] || die "missing helper source: ${RUNTIME_DIR}/histb-mbr-grow.c"
[[ -f "${RUNTIME_DIR}/histb-deviceinfo.c" ]] || die "missing helper source: ${RUNTIME_DIR}/histb-deviceinfo.c"
[[ -x "${AARCH64_CC}" ]] || die "missing aarch64 compiler: ${AARCH64_CC}"
[[ -x "${ARMHF_CC}" ]] || die "missing armhf compiler: ${ARMHF_CC}"

# Build a static resize2fs from the e2fsprogs tarball when one is not supplied.
build_e2fsprogs() {
    local tag=$1 cc=$2 ar=$3 ranlib=$4
    local build="${WORK_ROOT}/build/e2fsprogs-${tag}"
    local tarball="${WORK_ROOT}/build/hisielec/downloads/e2fsprogs-1.46.5.tar.xz"
    [[ -f "${build}/src/obj/resize/resize2fs" ]] && return 0
    [[ -f "${tarball}" ]] || die "missing e2fsprogs source tarball: ${tarball}"
    echo "==> building static ${tag} resize2fs" >&2
    rm -rf "${build}"
    mkdir -p "${build}/src/obj"
    tar -xf "${tarball}" -C "${build}/src" --strip-components=1
    (
        cd "${build}/src/obj"
        export CC="${cc}" AR="${ar}" RANLIB="${ranlib}"
        ../configure --host="$(${cc} -dumpmachine)" --build="$(gcc -dumpmachine)" \
            --enable-static --disable-shared --disable-nls --disable-elf-shlibs \
            --disable-defrag --disable-fuse2fs --disable-lto \
            CFLAGS="-O2 -static" LDFLAGS="-static"
        make -j"$(nproc)"
    )
    [[ -f "${build}/src/obj/resize/resize2fs" ]] || die "${tag} resize2fs build produced nothing"
}

if [[ ! -f "${AARCH64_RESIZE2FS}" ]]; then
    build_e2fsprogs aarch64 "${AARCH64_CC}" "${AARCH64_AR}" "${AARCH64_RANLIB}"
    AARCH64_RESIZE2FS="${WORK_ROOT}/build/e2fsprogs-aarch64/src/obj/resize/resize2fs"
fi
if [[ ! -f "${ARMHF_RESIZE2FS}" ]]; then
    build_e2fsprogs armhf "${ARMHF_CC}" "${ARMHF_AR}" "${ARMHF_RANLIB}"
    ARMHF_RESIZE2FS="${WORK_ROOT}/build/e2fsprogs-armhf/src/obj/resize/resize2fs"
fi
[[ -f "${AARCH64_RESIZE2FS}" ]] || die "missing aarch64 resize2fs: ${AARCH64_RESIZE2FS}"
[[ -f "${ARMHF_RESIZE2FS}" ]] || die "missing armhf resize2fs: ${ARMHF_RESIZE2FS}"

OUT="${RUNTIME_DIR}/build-out"
mkdir -p "${OUT}"

echo "==> compiling histb-mbr-grow"
"${AARCH64_CC}" -O2 -static -Wall -Wextra -o "${OUT}/histb-mbr-grow.aarch64" "${RUNTIME_DIR}/histb-mbr-grow.c"
"${ARMHF_CC}" -O2 -static -Wall -Wextra -o "${OUT}/histb-mbr-grow.armhf" "${RUNTIME_DIR}/histb-mbr-grow.c"
"${AARCH64_STRIP}" "${OUT}/histb-mbr-grow.aarch64"
"${ARMHF_STRIP}" "${OUT}/histb-mbr-grow.armhf"

echo "==> compiling histb-deviceinfo"
"${AARCH64_CC}" -O2 -static -Wall -Wextra -o "${OUT}/histb-deviceinfo.aarch64" "${RUNTIME_DIR}/histb-deviceinfo.c"
"${ARMHF_CC}" -O2 -static -Wall -Wextra -o "${OUT}/histb-deviceinfo.armhf" "${RUNTIME_DIR}/histb-deviceinfo.c"
"${AARCH64_STRIP}" "${OUT}/histb-deviceinfo.aarch64"
"${ARMHF_STRIP}" "${OUT}/histb-deviceinfo.armhf"

cp "${AARCH64_RESIZE2FS}" "${OUT}/resize2fs.aarch64"
cp "${ARMHF_RESIZE2FS}" "${OUT}/resize2fs.armhf"
"${AARCH64_STRIP}" "${OUT}/resize2fs.aarch64"
"${ARMHF_STRIP}" "${OUT}/resize2fs.armhf"

echo "==> installing into Debian rootfs overlay (AArch64)"
install -D -m 0755 "${RUNTIME_DIR}/histb-resize-root" "${DEBIAN_ROOT}/usr/sbin/histb-resize-root"
install -D -m 0755 "${OUT}/histb-mbr-grow.aarch64" "${DEBIAN_ROOT}/usr/sbin/histb-mbr-grow"
install -D -m 0755 "${OUT}/histb-deviceinfo.aarch64" "${DEBIAN_ROOT}/usr/sbin/histb-deviceinfo"

echo "==> installing into EmuELEC rootfs overlay (AArch64, mv200)"
install -D -m 0755 "${RUNTIME_DIR}/histb-resize-root" "${EMUELEC_OVERLAY}/usr/sbin/histb-resize-root"
install -D -m 0755 "${OUT}/histb-mbr-grow.aarch64" "${EMUELEC_OVERLAY}/usr/sbin/histb-mbr-grow"
install -D -m 0755 "${OUT}/histb-deviceinfo.aarch64" "${EMUELEC_OVERLAY}/usr/sbin/histb-deviceinfo"
install -D -m 0755 "${OUT}/resize2fs.aarch64" "${EMUELEC_OVERLAY}/usr/sbin/resize2fs"

echo "==> staging both arches for per-target selection"
install -D -m 0755 "${OUT}/histb-mbr-grow.aarch64" "${EMUELEC_BIN_DIR}/histb-mbr-grow.aarch64"
install -D -m 0755 "${OUT}/histb-mbr-grow.armhf" "${EMUELEC_BIN_DIR}/histb-mbr-grow.armhf"
install -D -m 0755 "${OUT}/histb-deviceinfo.aarch64" "${EMUELEC_BIN_DIR}/histb-deviceinfo.aarch64"
install -D -m 0755 "${OUT}/histb-deviceinfo.armhf" "${EMUELEC_BIN_DIR}/histb-deviceinfo.armhf"
install -D -m 0755 "${OUT}/resize2fs.aarch64" "${EMUELEC_BIN_DIR}/resize2fs.aarch64"
install -D -m 0755 "${OUT}/resize2fs.armhf" "${EMUELEC_BIN_DIR}/resize2fs.armhf"

echo "==> result"
file "${DEBIAN_ROOT}/usr/sbin/histb-mbr-grow" \
     "${DEBIAN_ROOT}/usr/sbin/histb-deviceinfo" \
     "${EMUELEC_OVERLAY}/usr/sbin/histb-mbr-grow" \
     "${EMUELEC_OVERLAY}/usr/sbin/histb-deviceinfo" \
     "${EMUELEC_OVERLAY}/usr/sbin/resize2fs"
sha256sum "${RUNTIME_DIR}/histb-resize-root" \
          "${DEBIAN_ROOT}/usr/sbin/histb-resize-root" \
          "${EMUELEC_OVERLAY}/usr/sbin/histb-resize-root" \
          "${DEBIAN_ROOT}/usr/sbin/histb-deviceinfo" \
          "${EMUELEC_OVERLAY}/usr/sbin/histb-deviceinfo"
