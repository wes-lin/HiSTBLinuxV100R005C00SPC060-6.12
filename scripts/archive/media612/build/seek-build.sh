#!/bin/sh
# Build the isolated session-rebuilding seek trial.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
HISTB_CONTAINER_OUT="${HISTB_SEEK_OUT:-$sdk/out/hi3798mv200_6.12/seek-boardtest}" \
HISTB_CONTAINER_SOURCE=scripts/archive/media612/src/container-seek-play.c \
exec "$sdk/scripts/archive/media612/build/container-build.sh"
