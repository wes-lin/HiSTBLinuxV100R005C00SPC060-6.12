#!/usr/bin/env python3
"""Exercise the real block-read loop across chunk boundaries and failures."""
from pathlib import Path
import subprocess
import tempfile
import re
ROOT = Path(__file__).resolve().parents[2]
src = (ROOT/'source/boot/fastboot/drivers/mmc/mmc.c').read_text()
header = (ROOT/'source/boot/fastboot/include/mmc.h').read_text()
start = src.index('static ulong mmc_mbread(')
body = src[start:src.index('\n}', start)+2]
names = {'MMC_RW_STEP_BLKS','SD_RW_STEP_BLKS','MMC_MODE_CMD23','MMC_CMD_READ_MULTIPLE_BLOCK',
         'MMC_CMD_READ_SINGLE_BLOCK','MMC_CMD_SET_BLOCK_COUNT','MMC_CMD_STOP_TRANSMISSION',
         'MMC_RSP_R1','MMC_RSP_R1b','MMC_RSP_PRESENT','MMC_RSP_CRC','MMC_RSP_OPCODE',
         'MMC_RSP_BUSY','MMC_DATA_READ'}
constants = '\n'.join(x for x in re.sub(r'\\\n\s*', '', src+'\n'+header).splitlines()
                      if x.startswith('#define ') and x.split()[1] in names)
preamble = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned long ulong;
typedef unsigned long lbaint_t;
typedef uint32_t u32;
typedef int32_t s32;
struct mmc { int sd_only, high_capacity; u32 read_bl_len, host_caps; };
struct mmc_cmd { u32 cmdidx, cmdarg, resp_type, flags; };
struct mmc_data { char *dest; u32 blocks, blocksize, flags; };
static struct mmc card;
static unsigned int reads, stops, sbcs, fail_on, block_limit;
static struct mmc *find_mmc_device(int dev) { return dev == 1 ? &card : NULL; }
static int mmc_set_blocklen(struct mmc *m, u32 len) { (void)m; assert(len==512); return 0; }
static int mmc_send_status(struct mmc *m, int timeout) { (void)m; assert(timeout==1000); return 0; }
static int mmc_send_cmd(struct mmc *m, struct mmc_cmd *cmd, struct mmc_data *data) {
    u32 i;
    (void)m;
    if (cmd->cmdidx == MMC_CMD_SET_BLOCK_COUNT) { sbcs++; return 0; }
    if (cmd->cmdidx == MMC_CMD_STOP_TRANSMISSION) { stops++; return 0; }
    assert(data && data->blocksize == 512 && data->flags == MMC_DATA_READ);
    assert(data->blocks && data->blocks <= block_limit);
    assert(cmd->cmdidx == (data->blocks>1 ? MMC_CMD_READ_MULTIPLE_BLOCK : MMC_CMD_READ_SINGLE_BLOCK));
    reads++;
    if (fail_on && reads == fail_on) return -1;
    for (i=0;i<data->blocks;i++) memset(data->dest+i*512,(cmd->cmdarg+i)&255,512);
    return 0;
}
'''
main = r'''
static void run(unsigned int count, int sd) {
    unsigned int i, expected;
    unsigned char *buf = malloc((size_t)(count+1)*512);
    assert(buf);
    memset(buf, 0xcc, (size_t)(count+1)*512);
    card.sd_only=sd; card.high_capacity=1; card.read_bl_len=512;
    card.host_caps=sd ? 0 : MMC_MODE_CMD23;
    reads=stops=sbcs=fail_on=0;
    block_limit=sd ? SD_RW_STEP_BLKS : MMC_RW_STEP_BLKS;
    expected=(count+block_limit-1)/block_limit;
    assert(mmc_mbread(1,37,count,buf)==count);
    assert(reads==expected);
    for (i=0;i<count;i++) {
        assert(buf[i*512]==((37+i)&255));
        assert(buf[i*512+511]==((37+i)&255));
    }
    assert(buf[count*512]==0xcc);
    if (sd) assert(sbcs==0);
    else assert(stops==0);
    free(buf);
}
int main(void) {
    static const unsigned int sizes[]={0,1,8,128,129,256,65536,65539};
    unsigned int i;
    unsigned char buf[129*512];
    for(i=0;i<sizeof(sizes)/sizeof(sizes[0]);i++) { run(sizes[i],1); run(sizes[i],0); }
    card.sd_only=1; card.host_caps=0; reads=stops=sbcs=0; fail_on=2; block_limit=SD_RW_STEP_BLKS;
    assert(mmc_mbread(1,37,129,buf)!=129);
    assert(reads==2 && stops==1);
    assert(mmc_mbread(99,0,1,buf)==0);
    puts("PASS: SD 64KiB chunking, 32MiB reads, tails, data offsets, failures and unchanged eMMC limit");
}
'''
with tempfile.TemporaryDirectory(prefix='fastboot-sd-read-') as tmp:
    p=Path(tmp)/'test.c'; p.write_text(constants+'\n'+preamble+body+main)
    binary=Path(tmp)/'test'
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror',str(p),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
