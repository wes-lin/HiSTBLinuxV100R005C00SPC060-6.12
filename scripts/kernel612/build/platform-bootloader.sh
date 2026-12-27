#!/bin/bash
# Build the same Logo-preserving, removable-media-capable fastboot for all images.
set -euo pipefail
sdk=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
work=${HISTB_PLATFORM_WORK:-"$sdk/out/hi3798mv200_6.12/platform"}
cd "$sdk"
source ./env.sh >/dev/null
libproduct="$sdk/out/hi3798mv200/hi3798mv2dmo/obj/source/boot/product/libproduct.a"
make -C source/boot SDK_DIR="$sdk" O="$work/bootloader" prepare
make -C source/boot SDK_DIR="$sdk" O="$work/bootloader" \
    LIBSPRODUCT="$libproduct" \
    -o product -j"${JOBS:-4}" fastboot

# Build one verifyable single-register image; the other seven variants only
# differ in the default reg table at CONFIG_DEFAULT_BOOT_REG_POS.
sysreg="$sdk/source/boot/sysreg/hi3798mv200"
baseline=$(basename "$(find "$sysreg" -maxdepth 1 -name '*.reg' -print | sort | head -n 1)")
[ -n "$baseline" ] || { echo 'No hi3798mv200 .reg tables found' >&2; exit 1; }
single="$work/fastboot-single"
make -C source/boot SDK_DIR="$sdk" O="$single" prepare \
    CFG_HI_BOOT_REG_NAME="$baseline" CFG_HI_BOOT_REG1_NAME= CFG_HI_BOOT_REG2_NAME= \
    CFG_HI_BOOT_REG3_NAME= CFG_HI_BOOT_REG4_NAME= CFG_HI_BOOT_REG5_NAME=
make -C source/boot SDK_DIR="$sdk" O="$single" \
    LIBSPRODUCT="$libproduct" -o product -j"${JOBS:-4}" fastboot \
    CFG_HI_BOOT_REG_NAME="$baseline" CFG_HI_BOOT_REG1_NAME= CFG_HI_BOOT_REG2_NAME= \
    CFG_HI_BOOT_REG3_NAME= CFG_HI_BOOT_REG4_NAME= CFG_HI_BOOT_REG5_NAME=
python3 scripts/kernel612/build/fastboot-variants.py \
    --single "$single/fastboot/fastboot-burn.bin" --baseline-reg "$baseline" \
    --sysreg-dir "$sysreg" --output "$work/fastboot-variants"
