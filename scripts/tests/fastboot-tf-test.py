#!/usr/bin/env python3
"""Host-side protocol dispatch and MMIO isolation tests; no hardware access."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MMC = (ROOT / 'source/boot/fastboot/drivers/mmc/mmc.c').read_text()
SD = ROOT / 'source/boot/fastboot/drivers/mmc/himciv300_hi3798mv200_sd.c'


def function(signature):
    start = MMC.index(signature + '\n{')
    end = MMC.index('\n}', start) + 2
    return MMC[start:end]


preamble = r'''
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#define TIMEOUT -19
#define UNUSABLE_ERR -17
#define CONFIG_ARCH_HI3798MV2X 1
typedef struct { int detected; } block_dev_desc_t;
struct mmc { int is_init, sd_only; int (*init)(struct mmc *); block_dev_desc_t block_dev; };
static struct mmc *lookup;
static struct mmc *find_mmc_device(int dev) { return dev == 1 ? lookup : NULL; }
static void init_part(block_dev_desc_t *dev) { dev->detected++; }
static int sd_calls, emmc_calls, starts, sd_result, present = 1;
static int hw_init(struct mmc *m) { (void)m; return present ? 0 : -1; }
static void mmc_set_bus_width(struct mmc *m, int n) { (void)m; (void)n; }
static void mmc_set_clock(struct mmc *m, int n) { (void)m; (void)n; }
static int mmc_go_idle(struct mmc *m) { (void)m; return 0; }
static int mmc_send_if_cond(struct mmc *m) { (void)m; return TIMEOUT; }
static int sd_send_op_cond(struct mmc *m) { (void)m; sd_calls++; return sd_result; }
static int mmc_send_op_cond(struct mmc *m) { (void)m; emmc_calls++; return 0; }
static int mmc_startup(struct mmc *m) { (void)m; starts++; return 0; }
typedef int bd_t;
static int mmc_devices, cur_dev_num, registrations;
#define INIT_LIST_HEAD(p) (*(p) = 0)
static int board_mmc_init(bd_t *b) { (void)b; registrations++; mmc_devices = 2; return 0; }
'''
mmio = r'''
#define REG_BASE_CRG 0xf8a22000u
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define MCI_CTRL 0
#define MCI_DBADDR 0x88
#define CTRL_RESET 1
#define FIFO_RESET 2
#define DMA_RESET 4
struct reg { unsigned int address, value; };
static struct reg regs[16];
static unsigned int nregs, writes;
static unsigned int *regptr(unsigned int addr) {
    unsigned int i;
    /* Fail on any access to the eMMC controller, CRG or pad bank. */
    assert(addr != 0xf8a220a0u);
    assert(addr < 0xf9830000u || addr >= 0xf9831000u);
    assert(addr < 0xf8a21010u || addr >= 0xf8a21040u);
    for (i = 0; i < nregs; i++) if (regs[i].address == addr) return &regs[i].value;
    assert(nregs < ARRAY_SIZE(regs));
    regs[nregs].address = addr;
    regs[nregs].value = 0xa5a5a5a7u;
    return &regs[nregs++].value;
}
#define himci_readl(a) (*regptr(a))
#define himci_writel(v, a) do { *regptr(a) = (v); writes++; } while (0)
#define mdelay(n) ((void)(n))
#define udelay(n) ((void)(n))
'''
main = r'''
int main(void) {
    struct mmc emmc = {.init=hw_init}, sd = {.sd_only=1, .init=hw_init};
    unsigned int old_crg, old_ldo;
    assert(mmc_initialize(0) == 0 && registrations == 1 && mmc_devices == 2);
    cur_dev_num = 2;
    assert(mmc_initialize(0) == 0 && registrations == 1 && mmc_devices == 2 && cur_dev_num == 2);
    assert(mmc_init(&emmc) == 0 && emmc_calls == 1 && sd_calls == 0);
    assert(mmc_init(&emmc) == 0 && emmc_calls == 1 && starts == 1);
    assert(mmc_init(&sd) == 0 && sd_calls == 1 && emmc_calls == 1 && starts == 2);
    sd.is_init = 0; sd_result = TIMEOUT;
    assert(mmc_init(&sd) == TIMEOUT && emmc_calls == 1 && !sd.is_init && starts == 2);
    sd_result = 0; present = 0;
    assert(mmc_init(&sd) == -1 && sd_calls == 2 && emmc_calls == 1);
    lookup = &sd;
    assert(mmc_get_dev(99) == NULL);
    assert(mmc_get_dev(1) == NULL && sd.block_dev.detected == 0);
    present = 1;
    assert(mmc_get_dev(1) == &sd.block_dev && sd.block_dev.detected == 1);
    assert(sd.is_init == 1);
    hi_mci_sd_shutdown(); assert(writes == 0);
    old_crg = himci_readl(HI_MCI_SD_CRG); old_ldo = himci_readl(HI_MCI_SD_LDO);
    hi_mci_sd_sys_init();
    assert((himci_readl(HI_MCI_SD_LDO) & ~(7u << 4)) == (old_ldo & ~(7u << 4)));
    assert((himci_readl(HI_MCI_SD_LDO) & (7u << 4)) == (6u << 4));
    assert((himci_readl(HI_MCI_SD_CRG) & ((7u << 8)|(7u << 12)|(7u << 16)|0x13u)) == ((3u << 8)|(4u << 16)|3u));
    assert((himci_readl(HI_MCI_SD_CRG) & ~((7u << 8)|(7u << 12)|(7u << 16)|0x13u)) == (old_crg & ~((7u << 8)|(7u << 12)|(7u << 16)|0x13u)));
    {
        const unsigned int offsets[] = {4, 8, 12, 16, 20, 24};
        unsigned int i;
        for (i = 0; i < ARRAY_SIZE(offsets); i++) {
            unsigned int val = himci_readl(HI_MCI_SD_PADS + offsets[i]);
            /* Board default mux 3 must survive drive-strength changes. */
            assert((val & 3u) == 3u);
            assert((val & ~((15u << 4) | (1u << 8))) ==
                   (0xa5a5a5a7u & ~((15u << 4) | (1u << 8))));
        }
    }
    hi_mci_sd_shutdown(); assert(himci_readl(HI_MCI_SD_BASE + MCI_DBADDR) == 0);
    puts("PASS: SD/eMMC dispatch, absent/failed SD, repeated initialization, TF MMIO isolation and handoff");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='fastboot-tf-test-') as tmp:
    source = Path(tmp) / 'test.c'
    source.write_text(preamble + function('int mmc_init(struct mmc *mmc)') + '\n' +
                      function('int mmc_initialize(bd_t *bis)') + '\n' +
                      function('block_dev_desc_t *mmc_get_dev(int dev)') + '\n' + mmio +
                      f'\n#include "{SD}"\n' + main)
    binary = Path(tmp) / 'test'
    subprocess.run(['cc', '-std=c99', '-Wall', '-Wextra', '-Werror', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
