#!/bin/bash
# Build optional GPU modules against the Debian image's exact kernel tree.
set -euo pipefail
sdk=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
kernel=${HISTB_612_KERNEL:-"$sdk/out/hi3798mv200_6.12/platform/bookworm/media-probe/kernel"}
work=${HISIELEC_WORK:-"$sdk/out/hi3798mv200_6.12/platform"}
output="$work/bookworm/gpu"
cross="$sdk/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-"
export LOCALVERSION=
mkdir -p "$output/support" "$output/modules"
stage=$(mktemp -d "$output/driver-source.XXXXXX")
trap 'rm -rf "$stage"' EXIT
cp -a "$sdk/source/msp/drv/gpu/utgard/r8p0-01rel0/." "$stage/"
rm -rf "$output/driver"
mv "$stage" "$output/driver"
for source in clk/hisilicon/clk-hi3798mv200-gpu regulator/hi3798mv200-gpu-regulator; do
    cp "$sdk/source/kernel/linux-6.12.y/drivers/$source.c" "$output/support/"
done
printf 'obj-m += clk-hi3798mv200-gpu.o hi3798mv200-gpu-regulator.o\n' > "$output/support/Kbuild"
make -C "$kernel" ARCH=arm64 CROSS_COMPILE="$cross" M="$output/support" modules
make -C "$kernel" ARCH=arm64 CROSS_COMPILE="$cross" M="$output/driver" \
    HISI_LINUX_ENV=ok HI_DRV_BUILDTYPE=m CFG_HI_GPU_MALI450_SUPPORT=y \
    CFG_HI_CHIP_TYPE=hi3798mv200 CFG_HI_KERNEL_VERSION=linux-6.12.y \
    CFG_HI_PROC_SUPPORT=y CFG_HI_AVS_SUPPORT=y \
    CFG_HI_TEMP_CTRL_DOWN_THRESHOLD=115 CFG_HI_TEMP_CTRL_UP_THRESHOLD=100 \
    COMMON_UNF_INCLUDE="$sdk/source/common/include" \
    COMMON_DRV_INCLUDE="$sdk/source/common/drv/include" MSP_DRV_INCLUDE="$sdk/source/msp/drv/include" \
    KCFLAGS='-Wno-error=missing-prototypes -Wno-error=enum-conversion -Wno-error=old-style-declaration -DHI_MEDIA_COLD_BOOT -DHI_MEDIA_PHYSICAL' \
    KBUILD_EXTRA_SYMBOLS="$sdk/out/hi3798mv200_6.12/media-probe/common/Module.symvers" \
    -j"${JOBS:-4}" modules
cp "$output/support/"*.ko "$output/modules/"
rm -f "$output/modules/mali-v4.ko"
cp "$output/driver/mali.ko" "$output/modules/mali.ko"
cat "$kernel/include/config/kernel.release" > "$output/modules/kernel-release.txt"
for module in "$output/modules/"*.ko; do
    modinfo -F vermagic "$module"
done
sha256sum "$output/modules/"*.ko > "$output/SHA256SUMS"
printf 'GPU modules: %s\n' "$output/modules"
