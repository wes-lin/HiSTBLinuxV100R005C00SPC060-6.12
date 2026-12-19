#!/bin/bash
# Build the same Logo-preserving, removable-media-capable fastboot for all images.
set -euo pipefail
sdk=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
work=${HISTB_PLATFORM_WORK:-"$sdk/out/hi3798mv200_6.12/platform"}
cd "$sdk"
source ./env.sh >/dev/null
make -C source/boot SDK_DIR="$sdk" O="$work/bootloader" prepare
make -C source/boot SDK_DIR="$sdk" O="$work/bootloader" \
    LIBSPRODUCT="$sdk/out/hi3798mv200/hi3798mv2dmo/obj/source/boot/product/libproduct.a" \
    -o product -j"${JOBS:-4}" fastboot
