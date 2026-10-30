#!/bin/sh
# Preserve the video-stage2 snapshot while collecting the audio-stage3 build.
set -eu
scripts=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$scripts/kernel612-video-package.sh" audio
