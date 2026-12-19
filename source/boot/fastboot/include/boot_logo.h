#ifndef __HISTB_BOOT_LOGO_H
#define __HISTB_BOOT_LOGO_H
#ifdef CONFIG_ARCH_HI3798MV2X
void prepare_boot_logo_handoff(const void *fdt);
#else
static inline void prepare_boot_logo_handoff(const void *fdt) { (void)fdt; }
#endif
#endif
