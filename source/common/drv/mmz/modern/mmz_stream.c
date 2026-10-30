// SPDX-License-Identifier: GPL-2.0-only
/* Physically contiguous WB pages using the streaming DMA allocation API. */
#include <linux/err.h>
#include <linux/log2.h>
#include <linux/slab.h>

#include "mmz_stream.h"

int hi_mmz_stream_alloc(struct device *dev, size_t size, size_t align,
			struct hi_mmz_stream_buffer **result)
{
	struct hi_mmz_stream_buffer *buffer;
	int ret = -ENOMEM;

	if (!result)
		return -EINVAL;
	*result = NULL;
	if (!dev || !dev->dma_mask || !dev->coherent_dma_mask || !size ||
	    size > (U32_MAX & PAGE_MASK))
		return -EINVAL;
	if (!align)
		align = PAGE_SIZE;
	if (!is_power_of_2(align))
		return -EINVAL;
	buffer = kzalloc(sizeof(*buffer), GFP_KERNEL);
	if (!buffer)
		return -ENOMEM;
	buffer->dev = get_device(dev);
	buffer->size = PAGE_ALIGN(size);
	buffer->pages = dma_alloc_pages(dev, buffer->size, &buffer->dma,
					DMA_BIDIRECTIONAL, GFP_KERNEL);
	if (!buffer->pages)
		goto out_device;
	buffer->cpu = page_address(buffer->pages);
	buffer->phys = page_to_phys(buffer->pages);
	if (!buffer->cpu || !buffer->phys || buffer->phys > U32_MAX ||
	    buffer->size - 1 > U32_MAX - buffer->phys ||
	    buffer->dma > U32_MAX || buffer->size - 1 > U32_MAX - buffer->dma) {
		ret = -ERANGE;
		goto out_pages;
	}
	if (!IS_ALIGNED(buffer->phys, align) || !IS_ALIGNED(buffer->dma, align)) {
		ret = -EINVAL;
		goto out_pages;
	}
	/* Zero before publication; no coherent/uncached CPU alias is created. */
	memset(buffer->cpu, 0, buffer->size);
	*result = buffer;
	return 0;

out_pages:
	dma_free_pages(dev, buffer->size, buffer->pages, buffer->dma, DMA_BIDIRECTIONAL);
out_device:
	put_device(buffer->dev);
	kfree(buffer);
	return ret;
}

void hi_mmz_stream_free(struct hi_mmz_stream_buffer *buffer)
{
	if (!buffer)
		return;
	dma_free_pages(buffer->dev, buffer->size, buffer->pages,
		       buffer->dma, DMA_BIDIRECTIONAL);
	put_device(buffer->dev);
	kfree(buffer);
}

int hi_mmz_stream_flush(struct hi_mmz_stream_buffer *buffer, size_t offset, size_t size)
{
	if (!buffer || offset > buffer->size || size > buffer->size - offset)
		return -EINVAL;
	if (!size)
		return 0;
	/*
	 * The SDK's legacy callback is clean+invalidate, not an ownership token.
	 * Clean CPU writes first, then invalidate. Reversing these calls can lose
	 * dirty CPU data on ARM64. Hardware must be quiescent during this call.
	 */
	dma_sync_single_for_device(buffer->dev, buffer->dma + offset,
				   size, DMA_BIDIRECTIONAL);
	dma_sync_single_for_cpu(buffer->dev, buffer->dma + offset,
				size, DMA_BIDIRECTIONAL);
	dma_wmb();
	return 0;
}
