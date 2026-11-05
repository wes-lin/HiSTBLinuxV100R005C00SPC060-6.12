#!/bin/sh
# Uses the isolated alsa-lib 1.0.28 already built for the audio board test.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
cd "$sdk"
out="${HISTB_PCM_OUT:-$sdk/out/hi3798mv200_6.12/hdmi-boardtest}"
alsa="$sdk/out/hi3798mv200_6.12/audio-boardtest/alsa/alsa-lib-1.0.28"
cc="$sdk/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-gcc"
test -f "$alsa/src/.libs/libasound.a"
mkdir -p "$out"
"$cc" -O2 -Wall -Wextra -static -I "$alsa/include" \
    scripts/archive/media612/src/pcm-file-play.c "$alsa/src/.libs/libasound.a" \
    -lpthread -ldl -lm -lrt -o "$out/pcm-file-play"
echo "Built $out/pcm-file-play (20-second 48kHz stereo S16_LE file trial)"
