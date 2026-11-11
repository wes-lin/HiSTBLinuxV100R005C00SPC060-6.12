#!/usr/bin/env python3
"""Run the actual initramfs root selector with BusyBox ash (AArch64)."""
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[2]
s=(ROOT/'scripts/kernel612/runtime/init').read_text()
a=s.index('select_root_device()\n{');b=s.index('\n}',a)+2
func=s[a:b]
bb=ROOT/'out/hi3798mv200_6.12/initramfs-build/busybox-1_26_2/busybox'
for args,expected,ok in [([], '/dev/mmcblk0p7', True),
    (['console=ttyAMA0','root=/dev/mmcblk1p2','rootwait'], '/dev/mmcblk1p2', True),
    (['root=/dev/sda2'], '/dev/sda2', True),
    (['root=/dev/mmcblk0p7','root=/dev/mmcblk1p2'], '/dev/mmcblk1p2', True),
    (['root='], '', False),(['root=UUID=unsupported'], '', False)]:
    r=subprocess.run(['qemu-aarch64-static',str(bb),'sh','-c',func+'\nselect_root_device "$@"','test',*args],capture_output=True,text=True)
    assert (r.returncode==0)==ok,(args,r.returncode,r.stderr)
    assert r.stdout.strip()==expected,(args,r.stdout)
subprocess.run(['sh','-n',str(ROOT/'scripts/kernel612/runtime/init')],check=True)
print('PASS: real AArch64 initramfs root selector: TF, eMMC default, USB, last root and invalid input')
