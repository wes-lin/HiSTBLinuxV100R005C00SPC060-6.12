#!/usr/bin/env python3
"""Execute the real logo policy with real libfdt and simulated display MMIO."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
s = (ROOT / 'source/boot/fastboot/arch/arm/cpu/hi3798mv2x/cpu.c').read_text()
code = s[s.index('#define BOOT_LOGO_START'):s.index('int cleanup_before_linux(void)')]
preamble = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <libfdt.h>
typedef uint32_t u32;
#define _HI3798M_V200 200
static unsigned chip=200, regs[0x4000], writes, reads;
static char *override;
static int get_chipid(void) {return chip;}
static char *test_getenv(const char *name) {(void)name;return override;}
#define getenv test_getenv
static u32 readl(unsigned long addr) {
    assert(addr>=0xf8cc0000UL&&addr<0xf8cd0000UL);reads++;
    return regs[(addr-0xf8cc0000UL)/4];
}
static void writel(u32 v,unsigned long addr) {
    assert(addr>=0xf8cc0000UL&&addr<0xf8cd0000UL);writes++;
    regs[(addr-0xf8cc0000UL)/4]=v;
}
static void udelay(unsigned x) {(void)x;}
'''
tests = r'''
#define R(off) regs[(0x7000+(off))/4]
static char original[8192],dt[16384];
static void reset(void) {
    assert(!fdt_open_into(original,dt,sizeof(dt)));memset(regs,0,sizeof(regs));
    chip=200;writes=reads=0;override=NULL;
    R(0)=R(0xe0)=0xcc008368;R(0x10)=R(0xe4)=0x3ed5d000;
    R(0x1c)=7680/16;R(0x20)=R(0xec)=0x0043777f;
    R(0x28)=R(0xf0)=15;
}
static void rejected(void) {
    prepare_boot_logo_handoff(dt);assert(!keep_boot_logo);
    stop_boot_logo();assert(!(R(0)&(1U<<31))&&writes>=2);
}
int main(int argc,char **argv) {
    int n;FILE *f;assert(argc==2);f=fopen(argv[1],"rb");assert(f);
    assert(fread(original,1,sizeof(original),f)>0);fclose(f);
    reset();prepare_boot_logo_handoff(dt);assert(keep_boot_logo);
    stop_boot_logo();assert(!writes&&(R(0)&(1U<<31)));
    /* Only G0 is retained; other firmware DMA layers are still disabled. */
    reset();regs[0x7200/4]=regs[0x800/4]=1U<<31;
    prepare_boot_logo_handoff(dt);stop_boot_logo();
    assert((R(0)&(1U<<31))&&!regs[0x7200/4]&&!regs[0x800/4]&&writes==4);
    prepare_boot_logo_handoff(NULL);assert(!keep_boot_logo);
    reset();n=fdt_path_offset(dt,"/chosen");
    assert(!fdt_delprop(dt,n,"hisilicon,boot-logo-handoff"));
    prepare_boot_logo_handoff(dt);assert(!reads&&!keep_boot_logo);
    stop_boot_logo();assert(writes>=2);
    reset();override="off";rejected();
    reset();n=fdt_path_offset(dt,"/reserved-memory/boot-logo@3c000000");
    assert(!fdt_delprop(dt,n,"no-map"));rejected();
    reset();n=fdt_path_offset(dt,"/reserved-memory/boot-logo@3c000000");
    assert(!fdt_setprop(dt,n,"reusable",NULL,0));rejected();
    reset();n=fdt_path_offset(dt,"/reserved-memory/boot-logo@3c000000");
    assert(!fdt_setprop_string(dt,n,"status","disabled"));rejected();
    reset();n=fdt_path_offset(dt,"/reserved-memory/boot-logo@3c000000");
    assert(!fdt_setprop_u32(dt,n,"reg",0x3c000000));rejected();
    reset();n=fdt_path_offset(dt,"/reserved-memory");
    assert(!fdt_setprop_u32(dt,n,"#address-cells",1));rejected();
    reset();R(0x10)=0x20000000;rejected();
    reset();R(0x10)=0x3ffff000;rejected();
    reset();R(0xe4)=0x20000000;rejected();
    reset();R(0x18)=0x20000000;rejected();
    reset();R(0xe8)=0x20000000;rejected();
    reset();R(0)=R(0xe0)=0xcc008368|(1U<<24);rejected();
    reset();R(0)=R(0xe0)=0xcc008368|(1U<<25);rejected();
    reset();R(0)=R(0xe0)=0xcc008368&~(1U<<26);rejected();
    reset();R(0x28)=0;rejected();reset();R(0xf0)=0;rejected();
    reset();R(0xe0)=0;rejected();reset();R(0xec)=0;rejected();
    reset();R(0x1c)=0;rejected();
    reset();chip=0;prepare_boot_logo_handoff(dt);stop_boot_logo();assert(!reads&&!writes);
    puts("PASS: protected G0 continuity, unchanged default, other-layer blanking and fail-closed policy");
}
'''
dts = '''/dts-v1/; / {
    #address-cells = <2>; #size-cells = <2>;
    chosen { hisilicon,boot-logo-handoff = "restore-v1"; };
    reserved-memory { #address-cells = <2>; #size-cells = <2>; ranges;
        boot-logo@3c000000 { reg = <0 0x3c000000 0 0x04000000>; no-map; };
    };
};'''
with tempfile.TemporaryDirectory() as temp:
    p=Path(temp)
    (p/'test.c').write_text(preamble+code+tests)
    (p/'test.dts').write_text(dts)
    subprocess.run(['dtc','-I','dts','-O','dtb','-o',str(p/'test.dtb'),str(p/'test.dts')],check=True)
    subprocess.run(['gcc','-Wall','-Wextra','-Werror','-Wno-sign-compare',
                    '-I',str(ROOT/'source/kernel/linux-6.12.y/scripts/dtc/libfdt'),
                    str(p/'test.c'),'-Wl,-l:libfdt.so.1','-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test'),str(p/'test.dtb')],check=True)
bootm=(ROOT/'source/boot/fastboot/arch/arm/lib/bootm.c').read_text()
fip=(ROOT/'source/boot/fastboot/common/load_fip.c').read_text()
assert bootm.index('prepare_boot_logo_handoff((void *)')<bootm.index('cleanup_before_linux ();')
assert fip.index('prepare_boot_logo_handoff(NULL)')<fip.index('prepare_boot_logo_handoff(fdt)')<fip.index('cleanup_before_linux();')
