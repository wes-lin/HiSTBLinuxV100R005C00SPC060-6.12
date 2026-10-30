/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef HI_MMZ_DMA_H
#define HI_MMZ_DMA_H

#include <linux/device.h>
#include <linux/dma-buf.h>
#include <linux/dma-mapping.h>
#include <linux/kref.h>
#include <linux/mm.h>
#include <linux/scatterlist.h>

#include "mmz_stream.h"

/* Physical addresses and DMA addresses are deliberately distinct. */
struct hi_mmz_dma_buffer {
	struct device *dev;
	struct module *owner;
	struct hi_mmz_stream_buffer *stream;
	void *cpu;
	dma_addr_t dma;
	phys_addr_t phys;
	size_t size;
	unsigned long attrs;
	struct sg_table table;
	struct kref ref;
};

/* Caller must configure the real DMA device/mask and hold its driver active. */
int hi_mmz_dma_alloc(struct device *dev, size_t size, size_t align,
		    struct hi_mmz_dma_buffer **result);
int hi_mmz_dma_alloc_cached(struct device *dev, size_t size, size_t align,
			    struct hi_mmz_dma_buffer **result);
void hi_mmz_dma_get(struct hi_mmz_dma_buffer *buffer);
void hi_mmz_dma_put(struct hi_mmz_dma_buffer *buffer);
/* Caller holds a buffer reference and the VMA write lock during mmap. */
int hi_mmz_dma_mmap(struct hi_mmz_dma_buffer *buffer, struct vm_area_struct *vma);

bool hi_mmz_dma_vma_matches(struct hi_mmz_dma_buffer *buffer, struct vm_area_struct *vma);

/* Returned DMA-BUF owns a reference; caller must dma_buf_put() on failure. */
struct dma_buf *hi_mmz_dma_export(struct hi_mmz_dma_buffer *buffer, unsigned int flags);

#endif
