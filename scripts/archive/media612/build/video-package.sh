#!/bin/sh
# Snapshot locally built video/audio experiment artifacts without deployment.
set -eu
sdk=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd)
probe="$sdk/out/hi3798mv200_6.12/media-probe"
build="$probe/kernel"
stage=${1:-video}
release=$(cat "$build/include/config/kernel.release")
case "$stage:$release" in
    video:*-media-physical-*) target="$sdk/out/hi3798mv200_6.12/video-stage2" ;;
    audio:*-media-audio-*) target="$sdk/out/hi3798mv200_6.12/audio-stage3" ;;
    *) echo "Requires the matching video/physical or audio probe kernel: $release ($stage)" >&2; exit 2 ;;
esac
mkdir -p "$target/modules" "$target/logs"
# Every listed object must have passed its normal modules/modpost build first.
python3 - "$probe" "$target/modules" "$stage" <<'PYMODULES'
from pathlib import Path
import shutil
import subprocess
import sys
probe, output = map(Path, sys.argv[1:3])
stage = sys.argv[3]
sdk = probe.parents[2]
cross = sdk / 'tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-'
release = (probe / 'kernel/include/config/kernel.release').read_text().strip()
exports = set()
for symbols in [probe / 'kernel/Module.symvers', *probe.glob('*/Module.symvers')]:
    for line in symbols.read_text().splitlines():
        fields = line.split()
        if len(fields) >= 2:
            exports.add(fields[1])
validated = []
modules = {
    'common': ['hi_media', 'hi_mmz', 'hi_common'],
    'pdm': ['hi_pdm'], 'pq': ['hi_pq'], 'hdmi': ['hi_hdmi'],
    'vo': ['hi_vou'], 'tde': ['hi_tde'], 'hifb': ['hi_fb'],
    'vfmw': ['hi_vfmw'], 'vpss': ['hi_vpss'], 'vdec': ['hi_vdec'],
}
if stage == 'audio':
    modules.update({'adsp': ['hi_adsp'], 'aiao': ['hi_aiao'], 'adec': ['hi_adec']})
for driver, names in modules.items():
    for name in names:
        matches = list((probe / driver).rglob(name + '.ko'))
        if len(matches) != 1:
            raise SystemExit(f'Expected one built {name}.ko, got {matches}')
        info = subprocess.check_output([str(cross) + 'readelf', '-p', '.modinfo', str(matches[0])], text=True)
        if 'vermagic=' + release + ' ' not in info:
            raise SystemExit(f'Kernel release mismatch: {matches[0]}')
        undefined = subprocess.check_output([str(cross) + 'nm', '-u', str(matches[0])], text=True)
        missing = [line.split()[-1] for line in undefined.splitlines()
                   if len(line.split()) == 2 and line.split()[0] == 'U' and line.split()[-1] not in exports]
        if missing:
            raise SystemExit(f'Unresolved exported symbols in {name}: {missing}')
        shutil.copy2(matches[0], output / matches[0].name)
        validated.append(name)
(output.parent / 'validation.txt').write_text(
    f'Kernel release: {release}\n'
    + 'ELF vermagic and all strong undefined symbols checked against kernel/module exports:\n'
    + '\n'.join(validated) + '\n')
PYMODULES
cp "$build/arch/arm64/boot/Image" "$target/Image"
cp "$build/arch/arm64/boot/dts/hisilicon/hi3798mv200-media.dtb" "$target/"
cp "$build/.config" "$target/kernel.config"
cp "$build/Module.symvers" "$target/kernel.Module.symvers"
cp "$build/System.map" "$target/System.map"
groups='common vfmw vpss vdec pdm pq hdmi vo tde hifb'
logs='cached-common-compile kernel-video-build video-dtb vfmw-compile vpss-compile vdec-compile pdm-compile pq-compile hdmi-compile vo-compile tde-compile hifb-compile'
if [ "$stage" = audio ]; then
    groups="$groups adsp aiao adec"
    logs='physical-compile kernel-build audio-dtb adsp-compile aiao-compile adec-compile vfmw-compile vpss-compile vdec-compile pdm-compile pq-compile hdmi-compile vo-compile tde-compile hifb-compile'
    cp "$probe/adsp-simd-audit.txt" "$target/logs/"
fi
for group in $groups; do
    cp "$probe/$group/Module.symvers" "$target/logs/$group.Module.symvers"
done
for log in $logs; do
    if [ -f "$probe/$log.log" ]; then
        cp "$probe/$log.log" "$target/logs/"
    fi
done
if [ "$stage" = video ]; then
cat > "$target/README.txt" <<README
Hi3798MV200 Linux 6.12 video experiment: local build artifacts
Kernel release: $release

This directory is a build snapshot, not an installation archive.
No device was flashed, rebooted or tested for this video stage.
The known-working HDMI package in media-stage1 is unchanged.
Image is a raw ARM64 kernel, NOT a fastboot/FIP flash image.
Do not flash Image or install these modules over media-stage1.

All 12 modules have completed normal compilation and modpost. Some SDK
sources retain missing-prototypes/enum-conversion/old-style warnings.
The supplied VFMW AArch64 assembly is linked against its original OSAL
layout; critical function-table offsets are compile-time checked.
The kernel adds a read-only final-command-line getter used by VFMW.
Therefore hi_vfmw requires this kernel's export, even though the uname
release is currently the same as the earlier display experiment.

Memory:
- Display/frame buffers retain coherent DMA storage and existing mmap ABI.
- VFMW cached requests and PMV buffers use separate WB streaming-DMA pages.
- CMA pool ownership, physical/DMA range checks, mapping type, and cleanup
  are enforced; no WB alias of a coherent allocation is created.
- WB pages remain kernel-only; WB user mmap and DMA-BUF export are rejected.
- The legacy cache callback cleans then invalidates through DMA sync APIs;
  the caller must exclude simultaneous CPU/device access while it executes.
- SMMU, protected memory, TEE and HDCP remain unsupported in this build.

DT adds only the vendor MV200 primary vpss0/VDH/SCD interrupt mappings.
Secondary engines, real decode/VPSS operation, memory bandwidth, video
presentation, old user libraries and synchronization still require review
and later hardware validation. Build success is not evidence of playback.

Rebuild common modules using scripts/kernel612/tests/media-probe.sh physical;
build each video/display driver using scripts/kernel612/tests/display-probe.sh.
The first full kernel build needs HISTB_PROBE_BUILD_KERNEL=1.
Host tests are in scripts/tests/kernel612-{mmz-*,vdec-*,video-*}-test.py.
README
else
cat > "$target/README.txt" <<README
Hi3798MV200 Linux 6.12 audio experiment: local build artifacts
Kernel release: $release

This snapshot contains raw Image/DTB and 15 modules, not a flash image or
installation archive. No hardware playback/capture was tested. The earlier
media-stage1 and video-stage2 snapshots are preserved. The audio release
has ALSA/PCM/ASoC enabled; use only matching modules when testing later.

New modules: hi_adsp, hi_aiao, hi_adec. The selected MV200 ADSP path is an
AArch64 software AO engine, not an external DSP firmware load. Assembly
OSAL slot offsets are compile-time checked and the decoded engine has been
audited for FP/SIMD register use (see logs/adsp-simd-audit.txt).
The AIAO ALSA interface uses modern ASoC components and a CPU-only managed
vmalloc staging ring. Hardware outputs retain their coherent MMZ buffers;
software AIP cached buffers use separate streaming-DMA WB allocations.

The physical experiment defaults to HDMI output only to avoid depending
on the legacy analog-amplifier GPIO module. An explicit audio= boot token
is copied from the final kernel command line and takes precedence. No
bootloader environment or bootargs partition was modified. Analog DAC,
SPDIF, capture, compressed passthrough and HDMI clock/EDID/AV sync behavior
are not validated. hi_adec supplies the SDK decoder control interface;
CFG_HI_MCE_SUPPORT is off, so this does not add the optional in-kernel MP3
slim decoder or replace required userspace codec libraries.

Primary AIAO IRQ is vendor MV200 SPI84. No new audio auto-load service is
installed. The original display initramfs service still loads its display
chain; audio modules are separate. A future board test needs ADSP before
AIAO, plus the common/PDM/HDMI dependencies. Old 4.4 modules cannot be used.

Host ASan/UBSan tests cover audio timer shutdown/rearm, final-command-line
option parsing, IRQ status forwarding, ALSA device registration failures,
card-before-component teardown, and queued START/timer quiesce ordering.
Kernel and all 15 module exports/vermagic are checked. Legacy SDK sources
retain warnings; successful modpost does not establish real audio output.

Rebuild: HISTB_PROBE_BUILD_KERNEL=1 scripts/kernel612/tests/media-probe.sh audio
Then run scripts/kernel612/tests/display-probe.sh for each desired media driver,
build hisilicon/hi3798mv200-media.dtb in the probe kernel, run
scripts/tests/kernel612-adsp-assembly-test.py, and snapshot with
scripts/archive/media612/build/audio-package.sh.
README
fi
python3 - "$target" <<'PY'
from pathlib import Path
import hashlib
import sys
root = Path(sys.argv[1])
entries = []
for path in sorted(root.rglob('*')):
    if path.is_file() and path.name != 'SHA256SUMS':
        entries.append(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + str(path.relative_to(root)))
(root / 'SHA256SUMS').write_text('\n'.join(entries) + '\n')
PY
printf 'Media build snapshot: %s\n' "$target"
