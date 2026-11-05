#!/bin/sh
# Headers: Debian9 FFmpeg3.2.18 dev packages extracted in isolated sysroot.
# Link libraries copied read-only from the test board, never installed globally.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
cd "$sdk"
deps="$sdk/out/hi3798mv200_6.12/container-boardtest"
out="${HISTB_CONTAINER_OUT:-$deps}"
client="${HISTB_CONTAINER_SOURCE:-scripts/archive/media612/src/container-hdmi-play.c}"
mkdir -p "$out"
cc="$sdk/tools/linux/toolchains/aarch64-histbv100-linux/bin/aarch64-histbv100-linux-gcc"
libs="$sdk/out/hi3798mv200/hi3798mv2dmo/lib64/share"
api="$deps/api"
if [ ! -f "$api/mpi_vdec.o" ]; then
 HISTB_VDEC_OUT="$deps" "$sdk/scripts/archive/media612/build/vdec-smoke-build.sh"
fi
"$cc" -O2 -g -Wall -Wextra -D_GNU_SOURCE -DCHIP_TYPE_hi3798mv200 \
 -DHI_VDEC_USERDATA_CC_SUPPORT=1 -DHI_VDEC_USERDATA_CC_BUFSIZE=0xC000 \
 -DHI_VDEC_DFS_SUPPORT=1 -DHI_VDEC_REG_CODEC_SUPPORT=1 -DHI_VDEC_MJPEG_SUPPORT=0 \
 -I source/common/include -I source/common/api/include -I source/common/drv/include \
 -I source/msp/include -I source/msp/api/include -I source/msp/drv/include \
 -I source/msp/drv/vdec/vdec_v2.0 -I source/msp/drv/vfmw/vfmw_v5.0/adapter \
 -I out/hi3798mv200/hi3798mv2dmo/include \
 -I "$deps/sysroot/usr/include/aarch64-linux-gnu" \
 -I "$sdk/out/hi3798mv200_6.12/audio-boardtest/alsa/alsa-lib-1.0.28/include" \
 "$client" "$api"/*.o \
 -L "$libs" -Wl,--no-as-needed -lhi_msp -lhi_common -ljpeg \
 -L "$deps/board-libs" -Wl,--allow-shlib-undefined \
 -l:libavformat.so.57.56.101 -l:libavcodec.so.57.64.101 -l:libavutil.so.55.34.101 \
 -l:libavresample.so.3.1.0 -l:libasound.so.2.0.0 \
 -lpthread -ldl -lrt -lm -o "$out/container-hdmi-play"
