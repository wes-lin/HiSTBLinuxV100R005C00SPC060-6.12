#!/bin/bash
# One SDK-owned date; consumers read kernel-release.txt rather than retagging.
set -euo pipefail
stamp=${HISTB_BUILD_DATE:-$(TZ=Asia/Shanghai date +%Y%m%d)}
[[ $stamp =~ ^[0-9]{8}$ ]] || { echo 'HISTB_BUILD_DATE must be YYYYMMDD' >&2; exit 1; }
printf '%s\n' "$stamp"
