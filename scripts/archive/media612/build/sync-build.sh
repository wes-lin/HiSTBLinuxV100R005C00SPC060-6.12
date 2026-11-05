#!/bin/sh
# Build the isolated threaded playback trial; preserve the working serial client.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
HISTB_CONTAINER_OUT="${HISTB_SYNC_OUT:-$sdk/out/hi3798mv200_6.12/sync-boardtest}" \
HISTB_CONTAINER_SOURCE=scripts/archive/media612/src/container-sync-play.c \
exec "$sdk/scripts/archive/media612/build/container-build.sh"
