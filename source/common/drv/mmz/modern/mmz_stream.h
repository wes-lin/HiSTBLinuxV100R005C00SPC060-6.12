/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef HI_MMZ_STREAM_H
#define HI_MMZ_STREAM_H

#include <linux/dma-mapping.h>
#include <linux/mm.h>

/* Kernel-only WB storage, allocated separately from coherent display buffers. */
struct hi_mmz_stream_buffer {
	struct device *dev;
	struct page *pages;
	void *cpu;
	dma_addr_t dma;
	phys_addr_t phys;
	size_t size;
};

int hi_mmz_stream_alloc(struct device *dev, size_t size, size_t align,
			struct hi_mmz_stream_buffer **result);
void hi_mmz_stream_free(struct hi_mmz_stream_buffer *buffer);
/* Legacy clean+invalidate contract; caller excludes concurrent CPU/device access. */
int hi_mmz_stream_flush(struct hi_mmz_stream_buffer *buffer, size_t offset, size_t size);

#endif
