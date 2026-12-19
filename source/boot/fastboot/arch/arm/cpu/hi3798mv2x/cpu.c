/******************************************************************************
 *    COPYRIGHT (C) 2013 Czyong. Hisilicon
 *    All rights reserved.
 * ***
 *    Create by Czyong 2013-02-27
 *
******************************************************************************/

#include <common.h>
#include <command.h>
#include <asm/system.h>
#include <asm/cache.h>
#include <asm/io.h>
#include <config.h>
#include <asm/sizes.h>
#include <asm/cpu_info.h>
#include <libfdt.h>
#include <boot_logo.h>
#ifndef CONFIG_L2_OFF
#include <asm/arch/sys_proto.h>
#endif

extern void uart_early_puts(const char *ss);
extern void uart_early_put_hex(int hex);

/******************************************************************************/

#define BOOT_LOGO_START 0x3c000000U
#define BOOT_LOGO_SIZE  0x04000000U
static int keep_boot_logo;

static int boot_logo_buffer_reserved(u32 address, u32 bytes)
{
	return bytes && address >= BOOT_LOGO_START &&
		address < BOOT_LOGO_START + BOOT_LOGO_SIZE &&
		bytes <= BOOT_LOGO_START + BOOT_LOGO_SIZE - address;
}

/* Only the primary G0 may survive cleanup, and only for an explicitly
 * marked kernel whose DT reserves the entire scanout area as no-map.
 */
void prepare_boot_logo_handoff(const void *fdt)
{
	const u32 *reg, *cells;
	const char *mode, *override;
	unsigned long base = 0xf8cc7000UL;
	u32 ctrl, stride, reso, bytes, address;
	int chosen, parent, node, len;

	keep_boot_logo = 0;
	if (get_chipid() != _HI3798M_V200 || !fdt || fdt_check_header(fdt))
		return;
	override = getenv("histb_logo_handoff");
	if (override && !strcmp(override, "off"))
		return;
	chosen = fdt_path_offset(fdt, "/chosen");
	if (chosen < 0)
		return;
	mode = fdt_getprop(fdt, chosen, "hisilicon,boot-logo-handoff", &len);
	if (!mode || len != sizeof("restore-v1") ||
	    memcmp(mode, "restore-v1", sizeof("restore-v1")))
		return;
	parent = fdt_path_offset(fdt, "/reserved-memory");
	if (parent < 0)
		goto unsafe;
	cells = fdt_getprop(fdt, parent, "#address-cells", &len);
	if (!cells || len != 4 || fdt32_to_cpu(*cells) != 2)
		goto unsafe;
	cells = fdt_getprop(fdt, parent, "#size-cells", &len);
	if (!cells || len != 4 || fdt32_to_cpu(*cells) != 2)
		goto unsafe;
	if (!fdt_getprop(fdt, parent, "ranges", &len) || len)
		goto unsafe;
	node = fdt_path_offset(fdt, "/reserved-memory/boot-logo@3c000000");
	if (node < 0 || !fdt_getprop(fdt, node, "no-map", &len) || len)
		goto unsafe;
	if (fdt_getprop(fdt, node, "reusable", &len) ||
	    fdt_getprop(fdt, node, "status", &len))
		goto unsafe;
	reg = fdt_getprop(fdt, node, "reg", &len);
	if (!reg || len != 16 || fdt32_to_cpu(reg[0]) ||
	    fdt32_to_cpu(reg[1]) != BOOT_LOGO_START ||
	    fdt32_to_cpu(reg[2]) || fdt32_to_cpu(reg[3]) != BOOT_LOGO_SIZE)
		goto unsafe;
	ctrl = readl(base);
	stride = (readl(base + 0x1c) & 0xffffU) * 16U;
	reso = readl(base + 0x20);
	/* Bit 26 is VDP_RMODE_PROGRESSIVE=1, not stereo mode. */
	if (!(ctrl & (1U << 31)) || !(ctrl & (1U << 26)) ||
	    (ctrl & ((1U << 24) | (1U << 25))) || ctrl != readl(base + 0xe0) ||
	    !stride || reso != readl(base + 0xec) ||
	    !(readl(base + 0x28) & 1U) || !(readl(base + 0xf0) & 1U))
		goto unsafe;
	bytes = stride * (((reso >> 12) & 0xfffU) + 1U) + ((reso & 0xfffU) + 1U) * 4U;
	if (!boot_logo_buffer_reserved(readl(base + 0x10), bytes) ||
	    !boot_logo_buffer_reserved(readl(base + 0xe4), bytes))
		goto unsafe;
	address = readl(base + 0x18);
	if (address && !boot_logo_buffer_reserved(address, bytes))
		goto unsafe;
	address = readl(base + 0xe8);
	if (address && !boot_logo_buffer_reserved(address, bytes))
		goto unsafe;
	keep_boot_logo = 1;
	printf("Boot logo handoff: keeping reserved G0 at 0x%x\n", readl(base + 0x10));
	return;
unsafe:
	printf("Boot logo handoff: unsupported layout; using safe blanking\n");
}

/* Hi3798MV200 VDP layout: hal/98mv200/inc/vdp_reg.h and vdp_define.h.
 * Stop firmware scanout before Linux can reuse its buffers. Keep the display
 * channels and HDMI clocks running; only clear the layer surface_en bits.
 * Use MMIO here rather than product-library state (logo may be disabled).
 */
static void stop_boot_logo(void)
{
	unsigned int bank, layer, changed = 0;
	unsigned long ctrl;
	u32 value;
	static const unsigned long first[] = { 0xf8cc0800, 0xf8cc7000 };
	static const unsigned int stride[] = { 0x800, 0x200 };
	static const unsigned int count[] = { 7, 6 };

	if (get_chipid() != _HI3798M_V200)
		return;

	for (bank = 0; bank < 2; bank++) {
		for (layer = 0; layer < count[bank]; layer++) {
			if (keep_boot_logo && bank == 1 && layer == 0)
				continue;
			ctrl = first[bank] + layer * stride[bank];
			value = readl(ctrl);
			if (!(value & (1U << 31)))
				continue;
			writel(value & ~(1U << 31), ctrl);
			/* Vn_UPD/Gn_UPD.regup latches the disable at a frame boundary. */
			writel(readl(ctrl + 4) | 1U, ctrl + 4);
			readl(ctrl + 4);
			changed = 1;
		}
	}
	if (changed) {
		/* Allow two frames even at 24 Hz before memory ownership changes. */
		udelay(100000);
		printf("Boot logo layers disabled before Linux\n");
	}
}

int cleanup_before_linux(void)
{
	unsigned int i;

	stop_boot_logo();

	/*
	 * this function is called just before we call linux
	 * it prepares the processor for linux
	 *
	 * we turn off caches etc ...
	 */
	disable_interrupts();

	/* turn off I/D-cache */
	icache_disable();
	dcache_disable();

	/* invalidate I-cache */
	asm ("mcr p15, 0, %0, c7, c5, 0": :"r" (0));

	i = 0;
	/* mem barrier to sync up things */
	asm("mcr p15, 0, %0, c7, c10, 4": :"r"(i));


	return 0;
}
/******************************************************************************/

static int hi3798mv2x_boot_media(char **media)
{
	int boot_media;
	char *boot_media_str = "Unknown";

	/* read from pin */
	boot_media = readl(REG_BASE_PERI_CTRL + REG_START_MODE);
	boot_media = ((boot_media >> NORMAL_BOOTMODE_OFFSET)
		& NORMAL_BOOTMODE_MASK);

	switch (boot_media) {
	case BOOT_FROM_SPI:
		boot_media     = BOOT_MEDIA_SPIFLASH;
		boot_media_str = "SPI Flash";
		break;
	case BOOT_FROM_NAND:
		boot_media     = BOOT_MEDIA_NAND;
		boot_media_str = "NAND";
		break;
	case BOOT_FROM_SPINAND:
		boot_media     = BOOT_MEDIA_SPI_NAND;
		boot_media_str = "SPI-NAND";
		break;
	case BOOT_FROM_EMMC:
		boot_media     = BOOT_MEDIA_EMMC;
		boot_media_str = "eMMC";
		break;
	default:
		boot_media     = BOOT_MEDIA_UNKNOWN;
		boot_media_str = "Unknown";
		uart_early_puts("Unknown boot mode:");
		uart_early_put_hex(boot_media);
		uart_early_puts("\n");
		break;
	}


	if (media)
		*media = boot_media_str;

	return boot_media;
}
/*****************************************************************************/

static void get_hi3798mv2x_clock(unsigned int *cpu, unsigned int *timer)
{
	unsigned long FREF = HI3798MV2X_OSC_FREQ;

	if (cpu)
		(*cpu) = 0;
	if (timer)
		(*timer) = FREF;
}

/*****************************************************************************/
/* return CHIPSET_CATYPE_NORMAL - normal, CHIPSET_CATYPE_CA - secure */
static int hi3798mv2x_get_ca_type(void)
{
	unsigned int id_word;

	id_word = readl(REG_OTP_ID_WORD);

	if (OTP_ID_WORD_VALUE_SECURE == id_word)
		return CHIPSET_CATYPE_CA;
	else
		return CHIPSET_CATYPE_NORMAL;
}
/*****************************************************************************/

struct cpu_info_t cpu_info[] = {
	{
		.name   = "Unknown",
		.chipid = 0,
		.chipid_mask = ~0,
		.devs = 0,
		.max_ddr_size = 0,
		.boot_media = NULL,
		.get_clock  = NULL,
		.get_cpu_version = NULL,
		.get_ca_type = NULL,
	},
	{
		.name   = "Hi3798Mv200",
		.chipid = _HI3798M_V200,
		.chipid_mask = _HI3798C_V200_MASK,
		.devs = DEV_NOR_HIFMC100 | DEV_HIFMC100 | DEV_EMMCV200,
#ifdef CONFIG_HI3798MV2X_FPGA
		.max_ddr_size = SZ_1G,
#else
		.max_ddr_size = SZ_3G + SZ_750M,
#endif
		.boot_media = hi3798mv2x_boot_media,
		.get_clock  = get_hi3798mv2x_clock,
		.get_cpu_version = NULL,
		.get_ca_type = hi3798mv2x_get_ca_type,
	},
	{
		.name   = "Hi3798Mv300",
		.chipid = _HI3798M_V300,
		.chipid_mask = _HI3798C_V200_MASK,
		.devs = DEV_NOR_HIFMC100 | DEV_HIFMC100 | DEV_EMMCV200,
#ifdef CONFIG_HI3798MV2X_FPGA
		.max_ddr_size = SZ_1G,
#else
		.max_ddr_size = SZ_3G + SZ_750M,
#endif
		.boot_media = hi3798mv2x_boot_media,
		.get_clock  = get_hi3798mv2x_clock,
		.get_cpu_version = NULL,
		.get_ca_type = hi3798mv2x_get_ca_type,
	},
	{0},
};
/*****************************************************************************/

int get_cpuno(void)
{
	int cpuno = 0;
	asm("mrc	p15, 0, %0, c0, c0, 5" :"=r"(cpuno) : :"memory");
	return (cpuno & 0x03);
}
/*****************************************************************************/
