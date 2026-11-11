#!/usr/bin/env python3
"""Run the real SD SCR/switch paths with a simulated DMA writer."""
from pathlib import Path
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parents[2]
src = (ROOT / 'source/boot/fastboot/drivers/mmc/mmc.c').read_text()
header = (ROOT / 'source/boot/fastboot/include/mmc.h').read_text()
common = (ROOT / 'source/boot/fastboot/include/common.h').read_text()
def func(signature):
    start = src.index(signature + '\n{')
    return src[start:src.index('\n}', start) + 2]
constants = '\n'.join(line for line in header.splitlines() if line.startswith('#define ') and line.split()[1] in {
    'MMC_CMD_APP_CMD', 'SD_CMD_APP_SEND_SCR', 'SD_CMD_SWITCH_FUNC', 'MMC_RSP_R1',
    'MMC_RSP_PRESENT', 'MMC_RSP_CRC', 'MMC_RSP_OPCODE', 'MMC_DATA_READ',
    'SD_VERSION_SD', 'SD_VERSION_1_0', 'SD_VERSION_1_10', 'SD_VERSION_2',
    'SD_DATA_4BIT', 'MMC_MODE_4BIT', 'MMC_MODE_HS', 'SD_SWITCH_CHECK',
    'SD_SWITCH_SWITCH', 'SD_HIGHSPEED_BUSY', 'SD_HIGHSPEED_SUPPORTED'})
a = common.index('#define ALLOC_ALIGN_BUFFER(')
b = common.index('\n\n', common.index('#define ALLOC_CACHE_ALIGN_BUFFER(', a))
macros = common[a:b]
preamble = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef unsigned int uint;
typedef unsigned char u8;
#define ARCH_DMA_MINALIGN 64
#define ALIGN(x,a) (((x)+(a)-1)&~((uintptr_t)(a)-1))
#define ROUND(x,a) ALIGN(x,a)
#define __be32_to_cpu(x) (x)
struct mmc { uint card_caps, host_caps, rca, scr[2], version; };
struct mmc_cmd { uint cmdidx, resp_type, cmdarg, flags; };
struct mmc_data { char *dest; uint blocksize, blocks, flags; };
static int scr_reads, switch_reads;
static int mmc_send_cmd(struct mmc *m, struct mmc_cmd *cmd, struct mmc_data *data) {
    (void)m;
    if (cmd->cmdidx == MMC_CMD_APP_CMD) return 0;
    assert(data && data->flags == MMC_DATA_READ);
    /* DMA must target the aligned buffer, never the address of its pointer. */
    assert(((uintptr_t)data->dest & 63) == 0);
    assert(data->blocks == 1);
    memset(data->dest, 0, data->blocksize);
    if (cmd->cmdidx == SD_CMD_APP_SEND_SCR) {
        assert(data->blocksize == 8);
        ((uint *)data->dest)[0] = 0x02000000 | SD_DATA_4BIT;
        scr_reads++;
    } else {
        assert(cmd->cmdidx == SD_CMD_SWITCH_FUNC && data->blocksize == 64);
        ((uint *)data->dest)[3] = SD_HIGHSPEED_SUPPORTED;
        ((uint *)data->dest)[4] = 0x01000000;
        switch_reads++;
    }
    return 0;
}
'''
main = r'''
int main(void) {
    struct mmc card = {0};
    card.host_caps = MMC_MODE_4BIT;
    assert(sd_change_freq(&card) == 0);
    assert(scr_reads == 1 && switch_reads == 0);
    assert(card.card_caps == MMC_MODE_4BIT && card.version == SD_VERSION_2);
    card.host_caps |= MMC_MODE_HS;
    assert(sd_change_freq(&card) == 0);
    assert(scr_reads == 2 && switch_reads == 2);
    assert(card.card_caps == (MMC_MODE_4BIT | MMC_MODE_HS));
    puts("PASS: real SCR and SD switch DMA buffers, default-speed and high-speed paths");
}
'''
with tempfile.TemporaryDirectory(prefix='fastboot-sd-buffer-') as tmp:
    p = Path(tmp) / 'test.c'
    p.write_text(constants + '\n' + preamble + macros + '\n' +
                 func('int sd_switch(struct mmc *mmc, int mode, int group, u8 value, u8 *resp)') + '\n' +
                 func('int sd_change_freq(struct mmc *mmc)') + main)
    binary = Path(tmp) / 'test'
    subprocess.run(['cc', '-O0', '-std=c99', '-Wall', '-Wextra', '-Werror', str(p), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
