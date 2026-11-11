/* Hi3798MV200 TF/SDIO0: conservative 3.3 V, 25 MHz, no UHS/tuning.
 * Included by himciv300.c. Register settings follow the SDK 4.4 SD host
 * and the Linux 6.12 board configuration verified on this device.
 */
#define HI_MCI_SD_BASE 0xf9820000
#define HI_MCI_SD_CRG (REG_BASE_CRG + 0x9c)
#define HI_MCI_SD_LDO 0xf8a2011c
#define HI_MCI_SD_PADS 0xf8a210c0

static int hi_mci_sd_active;

static void hi_mci_sd_sys_init(void)
{
	static const unsigned int offsets[] = { 0x004, 0x008, 0x00c,
		0x010, 0x014, 0x018 };
	unsigned int val, i;

	/* Integrated LDO: 3.3 V bypass + enable, preserve unrelated bits. */
	val = himci_readl(HI_MCI_SD_LDO);
	val = (val & ~(7 << 4)) | (6 << 4);
	himci_writel(val, HI_MCI_SD_LDO);
	mdelay(20);

	for (i = 0; i < ARRAY_SIZE(offsets); i++) {
		val = himci_readl(HI_MCI_SD_PADS + offsets[i]);
		/* Preserve boot-reg pin mux (this board uses function 3).
		 * Match the SDK SD driver: change only drive/slew settings.
		 */
		val &= ~(0xf << 4);
		val |= (1 << 8) | ((offsets[i] == 0x00c ? 0xd : 5) << 4);
		himci_writel(val, HI_MCI_SD_PADS + offsets[i]);
	}

	/* 25 MHz source (mux 3), sample 0 degrees, drive 180 degrees. */
	val = himci_readl(HI_MCI_SD_CRG);
	val &= ~((7 << 8) | (7 << 12) | (7 << 16));
	val |= (3 << 8) | (4 << 16) | (1 << 4);
	himci_writel(val, HI_MCI_SD_CRG);
	udelay(1000);
	val = (val & ~(1 << 4)) | 3;
	himci_writel(val, HI_MCI_SD_CRG);
	udelay(1000);
	hi_mci_sd_active = 1;
}

static void hi_mci_sd_shutdown(void)
{
	/* Quiesce DMA before handing RAM to Linux; leave card power stable. */
	if (hi_mci_sd_active) {
		himci_writel(CTRL_RESET | FIFO_RESET | DMA_RESET,
			HI_MCI_SD_BASE + MCI_CTRL);
		himci_writel(0, HI_MCI_SD_BASE + MCI_DBADDR);
	}
}
