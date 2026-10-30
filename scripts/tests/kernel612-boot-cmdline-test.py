#!/usr/bin/env python3
"""Exercise the actual HiSTB ATAG command-line parser under sanitizers."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'source/kernel/linux-6.12.y/arch/arm64/kernel/hisi-bootparams.c').read_text()
parser = source[source.index('static int __init hisi_tags_cmdline'):source.index('#define HISI_ATAG_SDK_VERSION')]
program = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint32_t u32;
#define __init
#define HISI_ATAG_CORE 0x54410001
#define HISI_ATAG_CMDLINE 0x54410009
#define COMMAND_LINE_SIZE 2048
static u32 get_unaligned_le32(const u8 *p)
{ return (u32)p[0] | (u32)p[1]<<8 | (u32)p[2]<<16 | (u32)p[3]<<24; }
static void put32(u8 *p, u32 x)
{ for (int i=0; i<4; i++) p[i]=x>>(8*i); }
''' + parser + r'''
int main(void)
{
    u8 data[256]={0}; const char *line=NULL; size_t length=99;
    put32(data,2); put32(data+4,HISI_ATAG_CORE);
    put32(data+8,10); put32(data+12,HISI_ATAG_CMDLINE);
    memcpy(data+16,"console=ttyAMA0 console=tty0",29);
    assert(!hisi_tags_cmdline(data,56,&line,&length));
    assert(length==28 && !strcmp(line,"console=ttyAMA0 console=tty0"));
    data[16]=0; assert(hisi_tags_cmdline(data,56,&line,&length)==-EINVAL);
    data[16]='c'; data[52]=1;
    assert(hisi_tags_cmdline(data,56,&line,&length)==-EINVAL);
    data[52]=0; put32(data+48,1); put32(data+52,2);
    assert(hisi_tags_cmdline(data,56,&line,&length)==-EINVAL);
    memset(data,0,sizeof(data));put32(data,2);put32(data+4,HISI_ATAG_CORE);
    assert(hisi_tags_cmdline(data,16,&line,&length)==-ENOENT);
    unsigned state=1234567;
    for(int trial=0;trial<50000;trial++) {
        size_t len=(state>>16)%sizeof(data);
        state=state*1664525U+1013904223U;
        for(size_t i=0;i<len;i++) {state=state*1664525U+1013904223U;data[i]=state>>24;}
        if(len>=8 && trial%2==0){put32(data,2);put32(data+4,HISI_ATAG_CORE);}
        (void)hisi_tags_cmdline(data,len,&line,&length);
    }
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-boot-cmdline-') as directory:
    cfile = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    cfile.write_text(program)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(cfile), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: actual ATAG command-line parser and 50000 fuzz inputs (ASan/UBSan)')
