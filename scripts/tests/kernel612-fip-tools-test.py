#!/usr/bin/env python3
"""Exercise BL31 extraction and BL33 alignment through the relocated CLI tools."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import uuid

sdk = Path(__file__).resolve().parents[2]
tools = sdk / 'scripts/kernel612/build'
bl31_uuid = uuid.UUID('6d08d447-fe4c-4698-9b95-2950cbbd5a00').bytes_le
bl33_uuid = uuid.UUID('a7eed0d6-eafc-4bd5-9782-9934f234b6e4').bytes_le
bl31 = b'fixture-bl31'
bl33 = bytes.fromhex('27051956') + b'fixture-uimage'
offset31 = 16 + 3 * 40
offset33 = offset31 + len(bl31)
header = struct.pack('<IIII', 0xaa640001, 0x12345678, 0, 0)
entry31 = bl31_uuid + struct.pack('<QQQ', offset31, len(bl31), 0)
entry33 = bl33_uuid + struct.pack('<QQQ', offset33, len(bl33), 0)
fixture = header + entry31 + entry33 + bytes(40) + bl31 + bl33

with tempfile.TemporaryDirectory(prefix='kernel612-fip-tools-') as temporary:
    directory = Path(temporary)
    image = directory / 'kernel.bin'
    output = directory / 'bl31.bin'
    image.write_bytes(fixture)

    def run(name, *args):
        subprocess.run([sys.executable, str(tools / name), *map(str, args)], check=True)

    run('extract-bl31.py', image, output)
    assert output.read_bytes() == bl31
    run('align-fip.py', image)
    aligned = image.read_bytes()
    new_offset = struct.unpack_from('<Q', aligned, 16 + 40 + 16)[0]
    assert new_offset == 0x200000
    assert aligned[offset31:offset31 + len(bl31)] == bl31
    assert aligned[new_offset:] == bl33
    run('align-fip.py', image)
    assert image.read_bytes() == aligned
    run('extract-bl31.py', image, output)
    assert output.read_bytes() == bl31
    missing = directory / 'missing.bin'
    absent = directory / 'absent.bin'
    missing.write_bytes(fixture[:16] + bytes(16) + fixture[32:])
    result = subprocess.run([sys.executable, str(tools / 'extract-bl31.py'), str(missing), str(absent)], capture_output=True)
    assert result.returncode != 0 and not absent.exists()
print('PASS: BL31 UUID byte order, payload preservation, BL33 alignment, idempotence and missing BL31')
