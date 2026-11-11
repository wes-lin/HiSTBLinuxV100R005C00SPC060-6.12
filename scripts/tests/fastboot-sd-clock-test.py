#!/usr/bin/env python3
"""Exercise actual SD startup branch and clock setter after negotiation."""
from pathlib import Path
import re
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[2]
src=(ROOT/'source/boot/fastboot/drivers/mmc/mmc.c').read_text()
header=(ROOT/'source/boot/fastboot/include/mmc.h').read_text()
a=src.index('SwitchDDR50:\n\tif (IS_SD(mmc)) {')
a=src.index('{',a)+1
depth=1;b=a
while depth:
    if src[b]=='{':depth+=1
    elif src[b]=='}':depth-=1
    b+=1
branch=src[a:b-1]
def func(sig):
    start=src.index(sig+'\n{')
    return src[start:src.index('\n}',start)+2]
names={'MMC_MODE_4BIT','MMC_MODE_HS','MMC_CMD_APP_CMD','SD_CMD_APP_SET_BUS_WIDTH',
       'MMC_RSP_R1','MMC_RSP_PRESENT','MMC_RSP_CRC','MMC_RSP_OPCODE'}
constants='\n'.join(line for line in re.sub(r'\\\n\s*','',header).splitlines()
                    if line.startswith('#define ') and line.split()[1] in names)
preamble=r'''
#include <assert.h>
#include <stdio.h>
typedef unsigned int uint;
struct mmc { uint card_caps, rca, tran_speed, clock, bus_width, f_min, f_max; };
struct mmc_cmd { uint cmdidx, resp_type, cmdarg, flags; };
static int sends, fail_on, ios_calls;
static void mmc_set_ios(struct mmc *m) { (void)m; ios_calls++; }
static int mmc_send_cmd(struct mmc *m,struct mmc_cmd *c,void *data) {
    (void)m; assert(data==0); sends++;
    assert(c->cmdidx==MMC_CMD_APP_CMD || c->cmdidx==SD_CMD_APP_SET_BUS_WIDTH);
    return sends==fail_on ? -7 : 0;
}
'''
main=r'''
static struct mmc card(uint caps) {
    struct mmc m={0}; m.card_caps=caps; m.clock=400000;
    m.bus_width=1; m.f_min=400000; m.f_max=25000000;
    sends=ios_calls=0; fail_on=-1; return m;
}
int main(void) {
    struct mmc m=card(MMC_MODE_4BIT);
    assert(sd_finish(&m)==0 && m.bus_width==4 && m.clock==25000000 && sends==2 && ios_calls==2);
    m=card(0);
    assert(sd_finish(&m)==0 && m.bus_width==1 && m.clock==25000000 && sends==0 && ios_calls==1);
    m=card(MMC_MODE_HS|MMC_MODE_4BIT);
    assert(sd_finish(&m)==0 && m.tran_speed==50000000 && m.clock==25000000);
    m=card(MMC_MODE_4BIT); fail_on=2;
    assert(sd_finish(&m)==-7 && m.clock==400000);
    puts("PASS: SD negotiation applies 25MHz clock, respects host cap, and stops on bus-width errors");
}
'''
with tempfile.TemporaryDirectory(prefix='fastboot-sd-clock-') as tmp:
    p=Path(tmp)/'test.c'
    p.write_text(constants+'\n'+preamble+func('void mmc_set_clock(struct mmc *mmc, uint clock)')+'\n'+
                 func('void mmc_set_bus_width(struct mmc *mmc, uint width)')+'\n'+
                 'static int sd_finish(struct mmc *mmc) { int err; struct mmc_cmd cmd;\n'+branch+'\nreturn 0; }\n'+main)
    binary=Path(tmp)/'test'
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror',str(p),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
