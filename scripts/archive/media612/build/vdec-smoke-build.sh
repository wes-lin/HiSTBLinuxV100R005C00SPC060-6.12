#!/bin/sh
# Build an isolated physical-mode VDEC client using the existing SDK libraries.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
cd "$sdk"
out="${HISTB_VDEC_OUT:-$sdk/out/hi3798mv200_6.12/video-boardtest}"
cc="$sdk/tools/linux/toolchains/aarch64-histbv100-linux/bin/aarch64-histbv100-linux-gcc"
libs="$sdk/out/hi3798mv200/hi3798mv2dmo/lib64/share"
mkdir -p "$out/api"
set -- -O2 -g -Wall -Wextra -D_GNU_SOURCE -DCHIP_TYPE_hi3798mv200 \
    -DHI_VDEC_USERDATA_CC_SUPPORT=1 -DHI_VDEC_USERDATA_CC_BUFSIZE=0xC000 \
    -DHI_VDEC_DFS_SUPPORT=1 -DHI_VDEC_REG_CODEC_SUPPORT=1 -DHI_VDEC_MJPEG_SUPPORT=0 \
    -I source/common/include -I source/common/api/include -I source/common/drv/include \
    -I source/msp/include -I source/msp/api/include -I source/msp/drv/include \
    -I source/msp/drv/vdec/vdec_v2.0 -I source/msp/drv/vfmw/vfmw_v5.0/adapter \
    -I out/hi3798mv200/hi3798mv2dmo/include
# The installed libhi_msp was built with SMMU. Compile these implementations
# into the test executable so its VDEC calls use the physical MMZ ABI instead.
for name in hi_codec mpi_vdec_adapter mpi_vdec; do
    "$cc" "$@" -fPIC -c "source/msp/api/vdec/vdec_v2.0/$name.c" -o "$out/api/$name.o"
done
"$cc" "$@" scripts/archive/media612/src/vdec-iframe-smoke.c "$out"/api/*.o \
    -L "$libs" -Wl,--no-as-needed -lhi_msp -lhi_common -ljpeg \
    -lpthread -ldl -lrt -lm -o "$out/vdec-iframe-smoke"
echo "Built $out/vdec-iframe-smoke (SDK dynamic libraries required)"

"$cc" "$@" scripts/archive/media612/src/vdec-hdmi-play.c "$out"/api/*.o \
    -L "$libs" -Wl,--no-as-needed -lhi_msp -lhi_common -ljpeg \
    -lpthread -ldl -lrt -lm -o "$out/vdec-hdmi-play"
echo "Built $out/vdec-hdmi-play (video-only 25-second window trial)"
