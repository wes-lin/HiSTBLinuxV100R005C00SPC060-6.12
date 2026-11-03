#!/bin/sh
# Package the complete default platform (media, Mali, xHCI and Wi-Fi firmware).
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
exec python3 "$sdk/scripts/kernel612/build/platform-package.py"
