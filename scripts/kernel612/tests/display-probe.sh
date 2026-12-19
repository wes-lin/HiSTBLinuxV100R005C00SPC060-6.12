#!/bin/sh
# Compile selected media drivers against the isolated physical-MMZ kernel.
set -eu
driver=${1:-hdmi}
case "$driver" in pdm|pq|hdmi|vo|tde|hifb|vdec|vpss|vfmw|adsp|aiao|adec|gpu) ;; *) echo "Unsupported driver: $driver" >&2; exit 2 ;; esac
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
kernel="$sdk/source/kernel/linux-6.12.y"
probe=${HISTB_MEDIA_PROBE:-"$sdk/out/hi3798mv200_6.12/media-probe"}
build="${HISTB_MEDIA_KERNEL_BUILD:-$probe/kernel}"
module="${HISTB_MEDIA_MODULE_OUT:-$probe/$driver}"
source="$sdk/source/msp/drv/$driver"
makefile="$source/Makefile"
if [ "$driver" = vfmw ]; then
    source="$source/vfmw_v5.0"
    makefile="$source/product/make_stb/Makefile"
fi
cross="$sdk/tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-"
target=modules
if [ "${HISTB_MEDIA_COMPILE_ONLY:-0}" = 1 ]; then
    [ "$driver" = gpu ] || { echo 'Compile-only mode currently supports gpu.' >&2; exit 2; }
    target=utgard/r8p0-01rel0/mali.o
fi
if { [ "$target" = modules ] && [ ! -f "$build/Module.symvers" ]; } || [ ! -f "$probe/common/Module.symvers" ]; then
    echo 'Build the physical common modules with HISTB_PROBE_BUILD_KERNEL=1 first.' >&2
    exit 2
fi
python3 - "$source" "$module" <<'PY'
from pathlib import Path
import sys
source, target = map(Path, sys.argv[1:])
for path in source.rglob('*'):
    if not path.is_file():
        continue
    output = target / path.relative_to(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink():
        output.unlink()
    if not output.exists():
        output.symlink_to(path)
PY
cat > "$module/Kbuild" <<KBUILD
SDK_DIR := $sdk
HISI_LINUX_ENV := ok
SDK_CFGFILE := cfg.mak
include \$(SDK_DIR)/base.mak
ccflags-y += -DHI_MEDIA_COLD_BOOT -DHI_MEDIA_PHYSICAL
subdir-ccflags-y += -DHI_MEDIA_COLD_BOOT -DHI_MEDIA_PHYSICAL
HI_DRV_BUILDTYPE := m
CFG_HI_EXPORT_FLAG := y
include $makefile
asflags-y += -DHI_MEDIA_PHYSICAL
subdir-asflags-y += -DHI_MEDIA_PHYSICAL
KBUILD
if [ "$driver" = vfmw ]; then
    cat >> "$module/Kbuild" <<'KBUILD'
# Vendor paths are relative to product/make_stb. Keep every object in M=.
hi_vfmw-y := $(patsubst ../Hi3798MV200/../../%,%,$(hi_vfmw-y))
hi_vfmw-y := $(patsubst ../Hi3798MV200/%,product/Hi3798MV200/%,$(hi_vfmw-y))
KBUILD
fi
symbols="$probe/common/Module.symvers"
for peer in pdm pq hdmi vo tde hifb vdec vpss vfmw adsp aiao adec; do
    [ "$peer" = "$driver" ] && continue
    if [ -f "$probe/$peer/Module.symvers" ]; then
        symbols="$symbols $probe/$peer/Module.symvers"
    fi
done
set +e
make -k -C "$kernel" O="$build" ARCH=arm64 CROSS_COMPILE="$cross" M="$module" \
    HISI_LINUX_ENV=ok CFG_HI_OUT_DIR=media612-probe CFG_HI_SMMU_SUPPORT=n CFG_HI_TEE_SUPPORT=n \
    CFG_HI_HDMI_SUPPORT_HDCP=n CFG_HI_HDMI_SUPPORT_CEC=n \
    CFG_HI_FB0_SMMU_SUPPORT=n CFG_HI_FB1_SMMU_SUPPORT=n CFG_HI_FB2_SMMU_SUPPORT=n \
    KCFLAGS="-Wno-error=missing-prototypes -Wno-error=enum-conversion -Wno-error=old-style-declaration" \
    KBUILD_EXTRA_SYMBOLS="$symbols" -j4 "$target" > "$probe/$driver-compile.log" 2>&1
result=$?
set -e
python3 - "$probe/$driver-compile.log" "$probe/$driver-errors.txt" <<'PY'
from pathlib import Path
import sys
log=Path(sys.argv[1]).read_text()
Path(sys.argv[2]).write_text(''.join(line+'\n' for line in log.splitlines()
    if 'error:' in line or 'ERROR:' in line or 'No rule to make target' in line))
PY
printf 'Driver: %s, exit: %s\nLog: %s\n' "$driver" "$result" "$probe/$driver-compile.log"
exit "$result"
