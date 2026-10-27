#!/bin/bash
# Build a disposable copy against the same kernel used by the Debian adapter.
set -eu
SDK_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
if [ "$#" -ne 1 ]; then
    echo "Usage: bash $0 NEW_BUILD_DIRECTORY" >&2
    exit 1
fi
mkdir -p -- "$(dirname -- "$1")"
mkdir -- "$1"
BUILD_DIR=$(cd -- "$1" && pwd)
cp -a "$SDK_DIR/source/component/wifi/drv/usb_rtl8188fu/rtl8188FU_linux_v4.3.23.6_20964.20170110/." "$BUILD_DIR/"
cd "$SDK_DIR"
source ./env.sh
command make -C "$SDK_DIR/out/hi3798mv200/hi3798mv2dmo/obj64/source/kernel/linux-4.4.y" \
    M="$BUILD_DIR" ARCH=arm64 CROSS_COMPILE=aarch64-histbv100-linux- \
    CFG_HI_EXPORT_FLAG=y CFG_HI_CPU_ARCH=arm64 \
    HI_KERNEL_TOOLCHAINS_NAME=aarch64-histbv100-linux \
    COMPONENT_DIR="$SDK_DIR/source/component" RTL_8188FU_SRC="$BUILD_DIR" \
    -j"${RTL8188FU_JOBS:-8}" modules
