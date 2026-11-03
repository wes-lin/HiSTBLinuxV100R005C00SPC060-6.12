#!/usr/bin/env python3
"""Fetch pinned RTL8188FU firmware and its redistribution license."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

output = Path(sys.argv[1])
output.mkdir(parents=True, exist_ok=True)
commit = '02665d2016e1360cd2135998f36cfa303b5be6e1'
repository = 'https://kernel.googlesource.com/pub/scm/linux/kernel/git/firmware/linux-firmware'
files = {
    'rtlwifi/rtl8188fufw.bin': 'e6189d6d7032b83f0ed4284629c43db66262449a866f33fd329e611239f62e1f',
    'LICENSES/LICENCE.rtlwifi_firmware.txt': 'a61351665b4f264f6c631364f85b907d8f8f41f8b369533ef4021765f9f3b62e',
}
for name, expected in files.items():
    target = output / Path(name).name
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
        continue
    data = base64.b64decode(urllib.request.urlopen(
        repository + '/+/' + commit + '/' + name + '?format=TEXT', timeout=60).read())
    if hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError('Firmware source checksum mismatch: ' + name)
    target.write_bytes(data)
(output / 'source.json').write_text(json.dumps(dict(repository=repository, commit=commit, files=files), indent=2) + '\n')
