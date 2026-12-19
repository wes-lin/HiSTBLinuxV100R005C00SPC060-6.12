#!/bin/bash
# Prepare a source-only SDK checkout; no device access or prebuilt local out/.
set -euo pipefail
sdk=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
work=${HISTB_PLATFORM_WORK:-"$sdk/out/hi3798mv200_6.12/platform"}
probe=$work/bookworm/media-probe
cross=$sdk/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-
[[ -x ${cross}gcc ]] || { echo 'Install the pinned GCC12 toolchain first.' >&2; exit 1; }
cd "$sdk"
source ./env.sh >/dev/null
export SHELL=/bin/bash

# These targets prepare userspace, headers, host tools and boot inputs without
# compiling the obsolete 4.4 kernel or composing an application rootbox.
make SHELL=/bin/bash -j"${JOBS:-4}" prebuilts
make SHELL=/bin/bash -j"${JOBS:-4}" tools
make SHELL=/bin/bash -j"${JOBS:-4}" common
make SHELL=/bin/bash -j"${JOBS:-4}" msp gpu rootfs
# Prepare the shared userspace libraries consumed by the image recipes.
# Keep dependency order explicit: PNG uses zlib and HarfBuzz uses FreeType.
for component in zlib freetype harfbuzz jpeg png ha_codec openssl; do
    make -C source/component SHELL=/bin/bash -j"${JOBS:-4}" "$component"
done
for library in libz.so libfreetype.so libssl.so libcrypto.so libpng.so libjpeg.so; do
    [[ -r $sdk/out/hi3798mv200/hi3798mv2dmo/lib64/share/$library ]] || {
        echo "SDK userspace component is missing: $library" >&2; exit 1;
    }
done
# Enter through the vendor root Makefile so CFG_HI_EXPORT_FLAG and BOOT_DIR
# reach product sub-makes with the correct out-of-tree values.
make SHELL=/bin/bash -j"${JOBS:-4}" hiboot
make -C source/kernel/arm-trusted-firmware \
    CROSS_COMPILE=aarch64-histbv100-linux- PLAT=hi3798mv200 SPD=none \
    DEBUG=1 DISABLE_TEE=1 \
    O="$sdk/out/hi3798mv200/hi3798mv2dmo/obj64/source/kernel/arm-trusted-firmware" \
    -j"${JOBS:-4}" bl31
fip=$sdk/out/tools/fip_create
mkdir -p "$fip"
cp source/kernel/arm-trusted-firmware/tools/fip_create/*.[ch] \
    source/kernel/arm-trusted-firmware/tools/fip_create/Makefile "$fip/"
make -C "$fip"

if [[ ! -f $probe/adec/Module.symvers ]]; then
    # First collect symbol tables from all vendor drivers. Some peer modules
    # refer to each other; the normal platform build below rebuilds the whole
    # set with complete symbol tables and performs strict unresolved-symbol
    # validation before publishing anything.
    export HISTB_MEDIA_PROBE=$probe
    export HISTB_MEDIA_KCFLAGS='-Wno-error=missing-prototypes -Wno-error=enum-conversion -Wno-error=old-style-declaration -DHI_MEDIA_COLD_BOOT -DHI_MEDIA_PHYSICAL'
    HISTB_BASE_KERNEL_CONFIG="$sdk/configs/hi3798mv200/linux612_defconfig" \
        HISTB_PROBE_BUILD_KERNEL=1 KBUILD_MODPOST_WARN=1 \
        sh scripts/kernel612/tests/media-probe.sh audio
    for driver in pdm pq hdmi vo tde hifb vfmw vpss vdec adsp aiao adec; do
        KBUILD_MODPOST_WARN=1 sh scripts/kernel612/tests/display-probe.sh "$driver"
    done
fi
echo "Source-only SDK initialized: $probe"
