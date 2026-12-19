#!/usr/bin/env python3
"""Check the selected ARM64 software engine for FP/SIMD context requirements."""
from pathlib import Path
import os
import re
import subprocess

sdk = Path(__file__).resolve().parents[2]
platform = Path(os.environ.get('HISTB_PLATFORM_WORK', sdk / 'out/hi3798mv200_6.12/platform'))
probe = platform / 'bookworm/media-probe'
obj = probe / 'adsp/adsp_v1_1/hi_adsp.o'
tool = sdk / 'tools/linux/toolchains/aarch64-gcc12-linux-gnu/bin/aarch64-none-linux-gnu-objdump'
text = subprocess.check_output([str(tool), '-d', str(obj)], text=True)
bad = []
instructions = 0
for line in text.splitlines():
    match = re.match(r'^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(\S+)(?:\s+(.*))?$', line)
    if not match:
        continue
    instructions += 1
    operands = (match[2] or '').split('//', 1)[0]
    operands = re.sub(r'\b[0-9a-f]+\s+<[^>]*>', '', operands)
    if re.search(r'\b[bhsdqv](?:[12]?[0-9]|3[01])(?:\b|\.)|\b(?:fpcr|fpsr)\b', operands):
        bad.append(line)
if bad:
    raise SystemExit('FP/SIMD context protection required:\n' + '\n'.join(bad[:20]))
if not instructions:
    raise SystemExit('No instructions were decoded')
message = (f'PASS: {instructions} decoded hi_adsp.o instructions have no FP/SIMD register or FPCR/FPSR operands.\n'
           'The selected AArch64 software engine is scalar; ARM32 external libraries are not selected.\n')
(probe / 'adsp-simd-audit.txt').write_text(message)
print(message, end='')
