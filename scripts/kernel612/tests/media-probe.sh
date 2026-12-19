#!/bin/sh
# Isolated compile audit of the vendor common modules.
set -eu
target=${1:-modules}
case "$target" in
    audio|physical|modules|hi_media.o|mmz/modern/mmz_dma.o|mmz/modern/mmz_dmabuf.o|mmz/modern/mmz_stream.o|mmz/modern/mmz_core.o|mmz/modern/mmz_kapi.o) ;;
    *) echo "Usage: $0 [modules|hi_media.o|mmz/modern/mmz_dma.o]" >&2; exit 2 ;;
esac
physical=n
audio=n
if [ "$target" = audio ]; then
    audio=y
fi
if [ "$target" = physical ] || [ "$target" = audio ]; then
    physical=y
    target=modules
fi
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
kernel="$sdk/source/kernel/linux-6.12.y"
probe=${HISTB_MEDIA_PROBE:-"$sdk/out/hi3798mv200_6.12/media-probe"}
build="$probe/kernel"
modules="$probe/common"
cross="$sdk/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-"
mkdir -p "$build" "$modules"
log="$probe/compile.log"
errors="$probe/errors.txt"
if [ "$target" = mmz/modern/mmz_stream.o ] || [ "$target" = mmz/modern/mmz_dma.o ] || [ "$target" = mmz/modern/mmz_dmabuf.o ] || [ "$target" = mmz/modern/mmz_core.o ] || [ "$target" = mmz/modern/mmz_kapi.o ]; then
    log="$probe/$(basename "$target" .o)-compile.log"
    errors="$probe/$(basename "$target" .o)-errors.txt"
fi
set --
if [ "$physical" = y ]; then
    log="$probe/physical-compile.log"
    errors="$probe/physical-errors.txt"
    set -- HISTB_MMZ_PHYSICAL=y CFG_HI_SMMU_SUPPORT=n CFG_HI_TEE_SUPPORT=n
fi
cp "${HISTB_BASE_KERNEL_CONFIG:-$kernel/.build/.config}" "$build/.config"
"$kernel/scripts/config" --file "$build/.config" --enable MODULES
"$kernel/scripts/config" --file "$build/.config" --disable CMDLINE_FORCE --enable CMDLINE_FROM_BOOTLOADER
# The independent test kernel keeps the serial console and mirrors printk on fbcon.
python3 - "$build/.config" <<'PYCONFIG'
import pathlib, sys
config = pathlib.Path(sys.argv[1])
text = config.read_text()
old = 'CONFIG_CMDLINE="console=ttyAMA0,'
new = 'CONFIG_CMDLINE="console=tty0 console=ttyAMA0,'
if old in text:
    config.write_text(text.replace(old, new, 1))
elif new not in text:
    raise SystemExit('unexpected kernel command line in media probe config')
PYCONFIG
if [ "$physical" = y ]; then
    "$kernel/scripts/config" --file "$build/.config" --enable CMA --enable DMA_CMA --enable SYNC_FILE --enable FB --enable VT --enable VT_CONSOLE --enable FRAMEBUFFER_CONSOLE --enable FB_HISTB_EXTERNAL --disable FTRACE --disable FUNCTION_TRACER --enable HISTB_MCOUNT_COMPAT --set-str LOCALVERSION -media-physical
fi
if [ "$audio" = y ]; then
    "$kernel/scripts/config" --file "$build/.config" --enable SOUND --enable SND --enable SND_PCM --enable SND_TIMER --enable SND_SOC --enable SND_PCM_TIMER --enable SND_HRTIMER --set-str LOCALVERSION -media-audio
fi
make -C "$kernel" O="$build" ARCH=arm64 CROSS_COMPILE="$cross" olddefconfig modules_prepare > "$probe/prepare.log" 2>&1
if [ "${HISTB_PROBE_BUILD_KERNEL:-0}" = 1 ]; then
    make -C "$kernel" O="$build" ARCH=arm64 CROSS_COMPILE="$cross" -j4 Image modules > "$probe/kernel-build.log" 2>&1
fi
# Symlink source subdirectories; objects stay in the probe directory.
for path in "$sdk/source/common/drv/"*; do
    [ -d "$path" ] || continue
    name=$(basename "$path")
    mkdir -p "$modules/$name"
    for file in "$path/"*; do
        [ -f "$file" ] || continue
        ln -sf "$file" "$modules/$name/$(basename "$file")"
    done
done
mkdir -p "$modules/mmz/modern"
for file in "$sdk/source/common/drv/mmz/modern/"*; do
    [ -f "$file" ] || continue
    ln -sf "$file" "$modules/mmz/modern/$(basename "$file")"
done
cat > "$modules/Kbuild" <<EOF
SDK_DIR := $sdk
HISI_LINUX_ENV := ok
SDK_CFGFILE := cfg.mak
include \$(SDK_DIR)/base.mak
HI_DRV_BUILDTYPE := m
CFG_HI_EXPORT_FLAG := y
include \$(SDK_DIR)/source/common/drv/Makefile
EOF
# No full kernel/Module.symvers yet: this audit targets compilation errors.
set +e
make -k -C "$kernel" O="$build" ARCH=arm64 CROSS_COMPILE="$cross" M="$modules" CFG_HI_OUT_DIR=media612-probe KCFLAGS="${HISTB_MEDIA_KCFLAGS:-${KCFLAGS:-}}" -j4 "$@" "$target" > "$log" 2>&1
result=$?
set -e
python3 - "$log" "$errors" <<'PYERRORS'
from pathlib import Path
import sys
log = Path(sys.argv[1]).read_text()
Path(sys.argv[2]).write_text(''.join(line + '\n' for line in log.splitlines() if 'error:' in line or 'ERROR:' in line or 'No rule to make target' in line))
PYERRORS
printf 'Probe exit status: %s\nLog: %s\n' "$result" "$log"
exit "$result"
