#!/usr/bin/env python3
"""Exercise the actual HiSTB early MAC parser with sanitizer-instrumented C."""
from pathlib import Path
import struct
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
kernel = root / 'source/kernel/linux-6.12.y'
source = (kernel / 'arch/arm64/kernel/hisi-bootparams.c').read_text()
parser = source[source.index('static int __init hisi_param_mac'):source.index('/* fastboot passes its environment bootargs')]
constants = '\n'.join(line for line in source.splitlines() if line.startswith('#define HISI_'))
net = (kernel / 'lib/net_utils.c').read_text()
mac_pton = net[net.index('bool mac_pton('):net.index('EXPORT_SYMBOL(mac_pton)')]
hex_source = (kernel / 'lib/hexdump.c').read_text()
hex_func = hex_source[hex_source.index('int hex_to_bin('):hex_source.index('EXPORT_SYMBOL(hex_to_bin)')]
CORE, MAC, PARAM = 0x54410001, 0x726d6d73, 0x70000001
core = struct.pack('<IIIII', 5, CORE, 1, 4096, 0)
end = bytes(8)
first = bytes.fromhex('7c525972c7d1')
second = bytes.fromhex('02123456789a')


def tag(kind, payload):
    payload += bytes((-len(payload)) % 4)
    return struct.pack('<II', 2 + len(payload) // 4, kind) + payload


def param(text=b'02:12:34:56:78:9a', offset=0, length=None, count=1, size=None, version=0x100000):
    if length is None:
        length = len(text)
    item = b'ethaddr\0' + struct.pack('<HH', offset, length)
    content = item + text
    # Vendor get_param_tag_data includes the four-byte buf member in sizeof.
    return tag(PARAM, struct.pack('<III', version, count, len(content) if size is None else size) + content + bytes(4))


vectors = [
    ('legacy', core + tag(MAC, first) + end, 0, first),
    ('different_device', core + tag(MAC, second) + end, 0, second),
    ('named_param', core + param() + end, 0, second),
    ('named_param_nul', core + param(b'02:12:34:56:78:9a\0') + end, 0, second),
    ('legacy_priority', core + param() + tag(MAC, first) + end, 0, first),
    ('invalid_legacy_fallback', core + tag(MAC, bytes(6)) + param() + end, 0, second),
    ('missing', core + end, -2, None),
    ('multicast', core + tag(MAC, bytes.fromhex('ff525972c7d1')) + end, -2, None),
    ('truncated_header', bytes(7), -22, None),
    ('no_terminator', core + tag(MAC, first), -22, None),
    ('overflow_words', core + struct.pack('<II', 0xffffffff, MAC) + end, -22, None),
    ('undersized_words', core + struct.pack('<II', 1, MAC) + end, -22, None),
    ('bad_terminator', core + tag(MAC, first) + struct.pack('<II', 0, 1), -22, None),
    ('param_count_overflow', core + param(count=0xffffffff) + end, -22, None),
    ('param_size_overflow', core + param(size=0xffffffff) + end, -22, None),
    ('param_offset_overflow', core + param(offset=65535) + end, -22, None),
    ('param_length_overflow', core + param(length=65535) + end, -22, None),
    ('param_bad_version', core + param(version=0) + end, -22, None),
    ('param_nonhex', core + param(b'0g:12:34:56:78:9a') + end, -22, None),
    ('param_bad_nul', core + param(b'02:12:34:56:78:9aX') + end, -22, None),
]
prelude = r'''
#include <assert.h>
#include <ctype.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
#define __init
#define ETH_ALEN 6
#define SZ_64K 65536
static u32 get_unaligned_le32(const u8 *p) { return (u32)p[0]|(u32)p[1]<<8|(u32)p[2]<<16|(u32)p[3]<<24; }
static u16 get_unaligned_le16(const u8 *p) { return p[0]|(u16)p[1]<<8; }
static bool is_valid_ether_addr(const u8 *p) { u8 any=0; for(int i=0;i<6;i++) any|=p[i]; return any && !(p[0]&1); }
#define ether_addr_copy(a,b) memcpy(a,b,6)
'''
checks = []
for name, data, expected, result in vectors:
    literal = ','.join(str(n) for n in data)
    output = ','.join(str(n) for n in (result if result else bytes([0xa5]) * 6))
    checks.append(f'''{{
        const u8 data[] = {{{literal}}}, expected[] = {{{output}}};
        u8 mac[6]; memset(mac,0xa5,6);
        int ret=hisi_tags_mac(data,sizeof(data),mac);
        if(ret!={expected} || memcmp(mac,expected,6)) {{ fprintf(stderr,"FAIL: {name} (%d)\\n",ret); return 1; }}
    }}''')
fuzz = r'''
    unsigned int state=1234567;
    for(int trial=0;trial<50000;trial++) {
        size_t len=(unsigned int)trial%256;
        u8 *data=malloc(len ? len:1), mac[6];
        for(size_t i=0;i<len;i++){state=state*1664525U+1013904223U;data[i]=state>>24;}
        if(len>=8 && trial%2==0){data[0]=2;data[1]=data[2]=data[3]=0;data[4]=1;data[5]=0;data[6]=0x41;data[7]=0x54;}
        hisi_tags_mac(data,len,mac);
        free(data);
    }
    puts("PASS: 20 valid/malformed boot-tag cases and 50000 sanitizer-checked inputs");
    return 0;
}
'''
program = prelude + constants + '\n' + hex_func + '\n' + mac_pton + '\n' + parser + '\nint main(void) {\n' + '\n'.join(checks) + fuzz
with tempfile.TemporaryDirectory(prefix='histb-boot-mac-') as directory:
    cfile = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    cfile.write_text(program)
    subprocess.run(['gcc', '-Wall', '-Wextra', '-Werror', '-g', '-fsanitize=address,undefined', str(cfile), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
