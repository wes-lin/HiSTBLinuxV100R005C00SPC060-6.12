#!/bin/sh
# Build the bounded H264/HEVC player without replacing earlier trial artifacts.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
HISTB_CONTAINER_OUT="${HISTB_DURATION_OUT:-$sdk/out/hi3798mv200_6.12/duration-boardtest}" \
HISTB_CONTAINER_SOURCE=scripts/archive/media612/src/container-duration-play.c \
exec "$sdk/scripts/archive/media612/build/container-build.sh"
