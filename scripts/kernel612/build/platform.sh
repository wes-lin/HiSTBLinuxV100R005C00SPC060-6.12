#!/bin/bash
# Isolated kernel candidate; never installs or flashes a running device.
set -euo pipefail
sdk=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
work=${HISTB_PLATFORM_WORK:-"$sdk/out/hi3798mv200_6.12/platform"}
mkdir -p "$work"
work=$(realpath "$work")
export HISIELEC_KERNEL_WIFI=1
source="$sdk/source/kernel/linux-6.12.y"
probe="$work/bookworm/media-probe"
kernel="$probe/kernel"
cross="$sdk/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-"
# Suppress setlocalversion's '+' for this explicitly named development build.
export LOCALVERSION=
release="-$(bash "$sdk/scripts/kernel612/build/release-date.sh")"
dtb=hi3798mv200-media-gpu.dtb
if [ "${HISIELEC_KERNEL_WIFI:-0}" = 1 ]; then
    dtb=hi3798mv200-media-wifi.dtb
fi
mkdir -p "$probe"
if [ ! -f "$kernel/.config" ]; then
    if [ ! -f "$sdk/out/hi3798mv200_6.12/media-probe/kernel/.config" ]; then
        printf 'Missing platform initialization: %s\nUse the existing initialized HISTB_PLATFORM_WORK, or restore the media-probe seed before building in a new directory.\n' \
            "$sdk/out/hi3798mv200_6.12/media-probe/kernel/.config" >&2
        exit 1
    fi
    cp -a "$sdk/out/hi3798mv200_6.12/media-probe/." "$probe/"
fi
"$source/scripts/config" --file "$kernel/.config" \
    --set-str LOCALVERSION "$release" --disable LOCALVERSION_AUTO \
    --set-str INITRAMFS_SOURCE "" \
    --enable COMPAT --enable COMPAT_32BIT_TIME \
    --enable EXT4_FS --enable MMC --enable MMC_BLOCK --enable MMC_DW --enable MMC_DW_HI3798MV200 \
    --enable BLK_DEV_SD --enable DEVTMPFS --enable DEVTMPFS_MOUNT --enable USB_STORAGE \
    --enable USB_XHCI_HCD --enable USB_XHCI_PLATFORM --enable USB_XHCI_HI3798MV200 \
    --enable NLS --enable NLS_CODEPAGE_437 --enable NLS_ISO8859_1 --enable NLS_UTF8 \
    --enable CFG80211 --enable MAC80211 --enable WLAN --enable WLAN_VENDOR_REALTEK --module RTL8XXXU \
    --enable PM_DEVFREQ --enable DEVFREQ_GOV_SIMPLE_ONDEMAND --enable DEVFREQ_GOV_PERFORMANCE \
    --enable INPUT_EVDEV --enable INPUT_MISC --module INPUT_UINPUT \
    --module RC_CORE --enable RC_DECODERS --module IR_NEC_DECODER
if [ "${HISIELEC_KERNEL_WIFI:-0}" = 1 ]; then
    "$source/scripts/config" --file "$kernel/.config" \
        --enable USB_XHCI_HCD --enable USB_XHCI_PLATFORM --enable USB_XHCI_HI3798MV200
fi
# Production builds exclude temporary suspend/USB diagnostics.
if [ "${HISIELEC_KERNEL_DEBUG:-0}" = 0 ]; then
    "$source/scripts/config" --file "$kernel/.config" \
        --disable PM_DEBUG --disable PM_ADVANCED_DEBUG --disable PM_SLEEP_DEBUG \
        --disable DYNAMIC_DEBUG --disable DYNAMIC_DEBUG_CORE --disable USB_MON
fi
python3 "$sdk/scripts/kernel612/build/common-profile.py" prepare --source "$source"
make -C "$source" O="$kernel" ARCH=arm64 CROSS_COMPILE="$cross" olddefconfig
make -C "$source" O="$kernel" ARCH=arm64 CROSS_COMPILE="$cross" \
    -j"${JOBS:-4}" Image modules dtbs "hisilicon/$dtb"
# Preserve the base Debian USB/network changes and add only the proven GPU
# nodes. This DT also reserves 256 MiB MMZ for the UHD decode path.
cp "$kernel/arch/arm64/boot/dts/hisilicon/$dtb" "$probe/hi3798mv200-hisielec.dtb"
python3 "$sdk/scripts/kernel612/build/common-profile.py" dtb --dtb "$probe/hi3798mv200-hisielec.dtb"
for driver in common pdm pq hdmi vo tde hifb vfmw vpss vdec adsp aiao adec; do
    symbols=""
    for dependency in common pdm pq hdmi vo tde hifb vfmw vpss vdec adsp aiao adec; do
        if [ "$dependency" != "$driver" ]; then
            symbols="$symbols $probe/$dependency/Module.symvers"
        fi
    done
    make -C "$kernel" ARCH=arm64 CROSS_COMPILE="$cross" M="$probe/$driver" \
        HISI_LINUX_ENV=ok HISTB_MMZ_PHYSICAL=y CFG_HI_SMMU_SUPPORT=n CFG_HI_TEE_SUPPORT=n \
        KCFLAGS='-Wno-error=missing-prototypes -Wno-error=enum-conversion -Wno-error=old-style-declaration -DHI_MEDIA_COLD_BOOT -DHI_MEDIA_PHYSICAL' \
        KBUILD_EXTRA_SYMBOLS="$symbols" -j"${JOBS:-4}" modules
done
HISTB_612_KERNEL="$kernel" bash "$sdk/scripts/kernel612/build/platform-gpu.sh"
printf 'Candidate kernel: %s\n' "$kernel"

python3 "$sdk/scripts/kernel612/build/platform-firmware.py" "$work/firmware"
