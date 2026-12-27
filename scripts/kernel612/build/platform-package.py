#!/usr/bin/env python3
"""Package the isolated candidate. No board access or flashing."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[3]
work = Path(os.environ.get('HISTB_PLATFORM_WORK', sdk / 'out/hi3798mv200_6.12/platform'))
subprocess.run(['bash', str(sdk / 'scripts/kernel612/build/platform-bootloader.sh')], check=True)
probe = work / 'bookworm/media-probe'
kernel = probe / 'kernel'
publish_out = work / 'bookworm/kernel-candidate'
publish_out.parent.mkdir(parents=True, exist_ok=True)
# fip_create updates existing files in-place; always build a fresh FIP in staging.
# Preserve the last published package until all validation has succeeded.
workspace = tempfile.TemporaryDirectory(prefix='kernel-package-', dir=publish_out.parent)
out = Path(workspace.name) / 'package'
out.mkdir()
shutil.copy2(work / 'bootloader/fastboot/fastboot-burn.bin', out / 'fastboot.bin')
# Per-register fastboot variants: one image per hi3798mv200 sysreg table.
variants = work / 'fastboot-variants'
if not (variants / 'manifest.json').is_file():
    raise SystemExit('fastboot variants are missing; rerun platform-bootloader.sh')
shutil.copytree(variants, out / 'fastboot')
release = (kernel / 'include/config/kernel.release').read_text().strip()
image = (kernel / 'arch/arm64/boot/Image').read_bytes()
size = max(len(image), struct.unpack_from('<Q', image, 16)[0])
(out / 'Image.pad').write_bytes(image + bytes(size - len(image)))
# Repackaging the same common Image must not change FIP bytes merely because
# another application invoked the packager at a different wall-clock time.
image_env = dict(os.environ)
image_env.setdefault('SOURCE_DATE_EPOCH', subprocess.check_output(
    ['git', '-C', str(sdk / 'source/kernel/linux-6.12.y'), 'show', '-s', '--format=%ct', 'HEAD'], text=True).strip())
subprocess.run(['mkimage', '-A', 'arm64', '-O', 'linux', '-T', 'kernel', '-C', 'none',
                '-a', '0x02000000', '-e', '0x02000000', '-n', release,
                '-d', str(out / 'Image.pad'), str(out / 'uImage')], check=True, env=image_env)
with (out / 'uImage').open('ab') as f:
    f.write((probe / 'hi3798mv200-hisielec.dtb').read_bytes())
bl31 = sdk / 'out/hi3798mv200/hi3798mv2dmo/obj64/source/kernel/arm-trusted-firmware/build/hi3798mv200/debug/bl31.bin'
fip_tool = sdk / 'out/tools/fip_create/fip_create'
if not fip_tool.is_file():
    fip_tool = sdk / 'source/kernel/arm-trusted-firmware/tools/fip_create/fip_create'
subprocess.run([str(fip_tool),
                '--bl31', str(bl31), '--bl33', str(out / 'uImage'), str(out / 'hi_kernel.bin')], check=True)
subprocess.run(['python3', str(sdk / 'scripts/kernel612/build/align-fip.py'), str(out / 'hi_kernel.bin')], check=True)
modules = out / 'modules'
modules.mkdir(exist_ok=True)
exports = set()
for path in [kernel / 'Module.symvers', *probe.glob('*/Module.symvers')]:
    exports.update(line.split()[1] for line in path.read_text().splitlines() if len(line.split()) > 1)
for driver in ['common', 'pdm', 'pq', 'hdmi', 'vo', 'tde', 'hifb', 'vfmw', 'vpss', 'vdec', 'adsp', 'aiao', 'adec']:
    for module in (probe / driver).rglob('*.ko'):
        vermagic = subprocess.check_output(['modinfo', '-F', 'vermagic', str(module)], text=True)
        assert vermagic.startswith(release + ' '), module
        undefined = subprocess.check_output(['nm', '-u', str(module)], text=True)
        missing = [line.split()[-1] for line in undefined.splitlines() if line.split()[0] == 'U' and line.split()[-1] not in exports]
        assert not missing, (module, missing)
        shutil.copy2(module, modules / module.name)
assert len(list(modules.glob('*.ko'))) == 15
in_tree = out / 'in-tree'
for entry in (kernel / 'modules.order').read_text().splitlines():
    module = kernel / Path(entry).with_suffix('.ko')
    destination = in_tree / module.relative_to(kernel)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(module, destination)
for name in ['modules.builtin', 'modules.builtin.modinfo', 'modules.order']:
    shutil.copy2(kernel / name, out / name)
(out / 'kernel-release.txt').write_text(release + '\n')
bootargs = sdk / 'configs/hi3798mv200/prebuilts/emmc_bootargs.txt'
shutil.copy2(bootargs, out / 'emmc_bootargs.txt')
subprocess.run([str(sdk / 'tools/linux/utils/bin/mkbootargs'), '-s', '64', '-r',
                str(bootargs), '-o', str(out / 'bootargs.bin')], check=True)
# One-shot internal-boot override: skip USB/TF and boot the eMMC root directly.
force_bootargs = sdk / 'configs/hi3798mv200/prebuilts/emmc_bootargs_force_emmc.txt'
shutil.copy2(force_bootargs, out / 'emmc_bootargs_force_emmc.txt')
subprocess.run([str(sdk / 'tools/linux/utils/bin/mkbootargs'), '-s', '64', '-r',
                str(force_bootargs), '-o', str(out / 'bootargs-force-emmc.bin')], check=True)
for name, source in [('kernel.config', kernel / '.config'), ('System.map', kernel / 'System.map'),
                     ('hi3798mv200-hisielec.dtb', probe / 'hi3798mv200-hisielec.dtb')]:
    shutil.copy2(source, out / name)
metadata = {'profile': 'histb-common-v1', 'release': release, 'status': 'built-not-board-tested', 'mmz_mib': int(subprocess.check_output(['fdtget', '-t', 'x', str(probe / 'hi3798mv200-hisielec.dtb'), '/reserved-memory/mmz-pool', 'size'], text=True).split()[-1], 16) // (1024 * 1024),
            'gpu': 'Mali-450 DT + external modules', 'input': 'evdev built-in, uinput/RC modules',
            'base': 'Debian 12 current media-probe kernel configuration',
            'limitations': ['HDR deferred', 'no automatic flashing', 'new kernel requires matching media modules']}
source = sdk / 'source/kernel/linux-6.12.y'
metadata['kernel_commit'] = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
changes = subprocess.check_output(['git', '-C', str(source), 'ls-files', '--modified', '--others', '--exclude-standard'], text=True).splitlines()
metadata['kernel_worktree_files'] = []
for name in sorted(set(changes)):
    path = source / name
    if path.is_file():
        destination = out / 'kernel-source-changes' / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        metadata['kernel_worktree_files'].append({'path': name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
(out / 'candidate.json').write_text(json.dumps(metadata, indent=2) + '\n')
# Ship the exact matching GPU modules and pinned Wi-Fi firmware as part of the default.
shutil.copytree(work / 'bookworm/gpu/modules', out / 'gpu', dirs_exist_ok=True)
shutil.copytree(work / 'firmware', out / 'firmware', dirs_exist_ok=True)
(out / 'firmware/rtlwifi').mkdir(exist_ok=True)
shutil.copy2(work / 'firmware/rtl8188fufw.bin', out / 'firmware/rtlwifi/rtl8188fufw.bin')
for module in [*modules.glob('*.ko'), *in_tree.rglob('*.ko'), *(out / 'gpu').glob('*.ko')]:
    info = subprocess.check_output(['readelf', '-p', '.modinfo', str(module)]).decode(errors='replace')
    assert 'vermagic=' + release + ' ' in info, module
shutil.copy2(kernel / 'arch/arm64/boot/Image', out / 'Image')
shutil.copy2(kernel / 'Module.symvers', out / 'Module.symvers')
(out / 'Image.pad').unlink()
# The p7 deviceinfo partition is a 512 KiB record filled with 0xFF; generate it
# from the workspace text description (local override wins over the example).
workspace_root = Path(os.environ.get('HISTB_WORKSPACE_ROOT', sdk.parent))
deviceinfo_tool = workspace_root / 'scripts/deviceinfo.py'
if not deviceinfo_tool.is_file():
    raise SystemExit('deviceinfo generator missing: ' + str(deviceinfo_tool))
deviceinfo_input = Path(os.environ['HISTB_DEVICEINFO_INPUT']) if os.environ.get('HISTB_DEVICEINFO_INPUT') else None
if deviceinfo_input is None:
    local = workspace_root / 'build/deviceinfo.local'
    deviceinfo_input = local if local.is_file() else workspace_root / 'configs/deviceinfo.example'
if not deviceinfo_input.is_file():
    raise SystemExit('deviceinfo input missing: ' + str(deviceinfo_input))
subprocess.run(['python3', str(deviceinfo_tool), 'generate', '--input', str(deviceinfo_input),
                '--output', str(out / 'deviceinfo.img')], check=True)
deviceinfo_size = (out / 'deviceinfo.img').stat().st_size
if deviceinfo_size != 512 * 1024:
    raise SystemExit('deviceinfo.img must be 524288 bytes, got ' + str(deviceinfo_size))
entries = [hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + str(p.relative_to(out))
           for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'SHA256SUMS']
(out / 'SHA256SUMS').write_text('\n'.join(entries) + '\n')
subprocess.run(['sha256sum', '--status', '-c', 'SHA256SUMS'], cwd=out, check=True)
subprocess.run(['python3', str(sdk / 'scripts/kernel612/build/common-profile.py'), 'check', '--candidate', str(out)], check=True)
previous = publish_out.with_name(publish_out.name + '.previous')
if previous.exists():
    shutil.rmtree(previous)
if publish_out.exists():
    publish_out.rename(previous)
try:
    out.rename(publish_out)
except BaseException:
    if previous.exists():
        previous.rename(publish_out)
    raise
if previous.exists():
    shutil.rmtree(previous)
# Keep legacy public SDK output names as exact mirrors, never separate builds.
if work.resolve() == (sdk / 'out/hi3798mv200_6.12/platform').resolve():
    root_output = sdk / 'out/hi3798mv200_6.12'
    shutil.copy2(publish_out / 'hi_kernel.bin', root_output / 'hi_kernel.bin')
    compatibility = root_output / 'kernel'
    compatibility.mkdir(exist_ok=True)
    for name in ('hi_kernel.bin', 'uImage', 'Image', 'hi3798mv200-hisielec.dtb'):
        shutil.copy2(publish_out / name, compatibility / name)
workspace.cleanup()
print(publish_out)
