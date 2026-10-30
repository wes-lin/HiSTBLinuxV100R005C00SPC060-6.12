/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef HI_MMZ_CORE_H
#define HI_MMZ_CORE_H

#include "mmz_dma.h"
#include "hi_drv_mmz.h"

int hi_mmz_core_alloc(void *owner, const char *name, const char *zone,
		      size_t size, size_t align, struct hi_mmz_dma_buffer **result);
int hi_mmz_core_alloc_cached(void *owner, const char *name, const char *zone,
			     size_t size, size_t align, struct hi_mmz_dma_buffer **result);
int hi_mmz_core_map_cached(u32 phys, size_t size, void **cpu);
int hi_mmz_core_flush(u32 phys, void *cpu, size_t size);
struct hi_mmz_dma_buffer *hi_mmz_core_lookup(u32 phys, void *owner, bool check_owner);
struct hi_mmz_dma_buffer *hi_mmz_core_lookup_user(u32 phys, void *owner, bool allow_kernel);
int hi_mmz_core_free(u32 phys, void *owner, bool check_owner);
void hi_mmz_core_close(void *owner);
int hi_mmz_core_pin(u32 phys, bool get);
int hi_mmz_core_map(u32 phys, size_t size, void **cpu, bool map);
int hi_mmz_core_cpu(u32 phys, void **cpu);
int hi_mmz_core_cpu_range(u32 phys, size_t size, void **cpu);
int hi_mmz_core_phys(void *cpu, u32 *phys);
int hi_mmz_pool_register(void);
void hi_mmz_pool_unregister(void);

#endif
