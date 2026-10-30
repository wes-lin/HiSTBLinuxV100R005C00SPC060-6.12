#!/usr/bin/env python3
"""Check the real optional boot-information parser and persistent typed getters."""
from pathlib import Path
import ast
import re
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
source=(sdk/'source/kernel/linux-6.12.y/arch/arm64/kernel/hisi-bootparams.c').read_text()
start=source.index('#define HISI_ATAG_SDK_VERSION')
code=source[start:source.index('void __init hisi_capture_boot_mac')]
tree=ast.parse((sdk/'scripts/tests/kernel612-boot-mac-test.py').read_text())
prelude=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='prelude' for t in n.targets))
# The information parser does not use the MAC-only helpers.
prelude='\n'.join(l for l in prelude.splitlines() if not any(x in l for x in ['get_unaligned_le16','is_valid_ether_addr']))
prelude+=r'''
#include <sys/types.h>
#define HISI_ATAG_CORE 0x54410001
#define min(a,b) ((a)<(b)?(a):(b))
#define EXPORT_SYMBOL_GPL(n)
static ssize_t strscpy(char *d,const char *s,size_t n)
{size_t len=strlen(s);if(!n)return -E2BIG;size_t copy=len<n?len:n-1;memcpy(d,s,copy);d[copy]=0;return len<n?(ssize_t)len:-E2BIG;}
'''
tests=r'''
static void put32(u8 *p,u32 n) {for(int i=0;i<4;i++)p[i]=n>>(8*i);}
int main(void)
{
 u8 data[128]={0}; char version[64]; u32 trim=123;
 assert(hisi_boot_sdk_version(version,sizeof(version))==-ENODATA);
 assert(hisi_boot_chiptrim(0,&trim)==-ENODATA && trim==123);
 put32(data,2);put32(data+4,HISI_ATAG_CORE);
 put32(data+8,6);put32(data+12,HISI_ATAG_SDK_VERSION);memcpy(data+16,"HiSTB-test",11);
 put32(data+32,4);put32(data+36,HISI_ATAG_CHIPTRIM);put32(data+40,0x00046b12);put32(data+44,0xc0012345);
 assert(!hisi_tags_info(data,56));
 assert(!hisi_boot_sdk_version(version,sizeof(version)) && !strcmp(version,"HiSTB-test"));
 assert(hisi_boot_sdk_version(version,4)==-E2BIG);
 assert(!hisi_boot_chiptrim(0,&trim) && trim==0x00046b12);
 assert(!hisi_boot_chiptrim(1,&trim) && trim==0xc0012345);
 assert(hisi_boot_chiptrim(UINT32_MAX,&trim)==-ENODATA);
 assert(hisi_boot_chiptrim(0,NULL)==-EINVAL);
 /* A malformed trailing tag must not commit partial new information. */
 data[16]='X';put32(data+48,1);put32(data+52,1);
 assert(hisi_tags_info(data,56)==-EINVAL);
 assert(!hisi_boot_sdk_version(version,sizeof(version)) && !strcmp(version,"HiSTB-test"));
 memset(data,0,sizeof(data));put32(data,2);put32(data+4,HISI_ATAG_CORE);
 put32(data+8,18);put32(data+12,HISI_ATAG_SDK_VERSION);memset(data+16,'A',64);
 assert(hisi_tags_info(data,sizeof(data))==-EINVAL);
 put32(data+8,0);put32(data+12,0);assert(!hisi_tags_info(data,16));
 assert(hisi_boot_sdk_version(version,sizeof(version))==-ENODATA);
 unsigned state=123456;
 for(int trial=0;trial<50000;trial++) {
  size_t len=(state>>16)%sizeof(data);state=state*1103515245+12345;
  for(size_t i=0;i<len;i++){state=state*1103515245+12345;data[i]=state>>24;}
  if(trial%2==0 && len>=8){put32(data,2);put32(data+4,HISI_ATAG_CORE);}
  (void)hisi_tags_info(data,len);
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-boot-info-test-') as directory:
    path=Path(directory)/'test.c';binary=Path(directory)/'test'
    path.write_text(prelude+code+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer','-no-pie',str(path),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: actual boot SDK/trim parser, bounds, endian handling, atomic commit and 50000 fuzz inputs (ASan/UBSan)')
