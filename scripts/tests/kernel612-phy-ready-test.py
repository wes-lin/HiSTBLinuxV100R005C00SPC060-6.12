#!/usr/bin/env python3
"""Exercise the driver's actual readiness helper and the kernel poll macro."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2] / 'source/kernel/linux-6.12.y'
source = (root / 'drivers/net/mdio/mdio-hisi-femac.c').read_text()
helper = source[source.index('struct hi3798mv200_phy_id {'):source.index('static int hi3798mv200_mdio_init(')]
poll_source = (root / 'include/linux/iopoll.h').read_text()
poll = poll_source[poll_source.index('#define read_poll_timeout('):poll_source.index('/**\n * read_poll_timeout_atomic')]
pre = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32; typedef uint64_t u64; typedef int64_t ktime_t;
struct mii_bus { int unused; };
#define MII_PHYSID1 2
#define MII_PHYSID2 3
static int mode, calls;
static int64_t now;
#define ktime_get() now
#define ktime_add_us(a,b) ((a)+(b))
#define ktime_compare(a,b) (((a)>(b))-((a)<(b)))
#define might_sleep_if(a) ((void)(a))
#define usleep_range(a,b) ((void)(a),now+=(b))
#define cpu_relax() ((void)0)
static int hisi_femac_mdio_read(struct mii_bus *bus, u32 addr,int reg) {
 (void)bus;assert(addr==2);calls++;now+=500;
 if(mode==3)return -EIO;
 if(mode==1 || (mode==0 && now<80000))return 0;
 if(mode==2 && now<30000)return calls%2?0xffff:0;
 if(mode==4)return calls%4<2?0x1234:0x5678;
 return reg==MII_PHYSID1?0x2066:0x9853;
}
'''
post = r'''
static int run(int test_mode) {
 struct mii_bus bus={0};struct hi3798mv200_phy_id id={0};int status,ret;
 mode=test_mode;calls=0;now=0;
 ret=read_poll_timeout(hi3798mv200_phy_id_ready,status,status!=-EAGAIN,
                      10000,500000,false,&bus,2,&id);
 return ret?ret:status;
}
int main(void) {
 assert(run(0)==0 && now>=80000 && now<500000);
 assert(run(1)==-ETIMEDOUT && now>=500000 && calls<1000);
 assert(run(2)==0 && now>=30000 && now<500000);
 assert(run(3)==-EIO && calls==1);
 assert(run(4)==-ETIMEDOUT && calls<1000);
 puts("PASS: delayed readiness, zero IDs, transient invalid IDs, unstable IDs and I/O errors; only PHY2 is read");
}
'''
with tempfile.TemporaryDirectory(prefix='histb-phy-ready-') as directory:
    cfile = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    cfile.write_text(pre + poll + helper + post)
    subprocess.run(['gcc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', str(cfile), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
