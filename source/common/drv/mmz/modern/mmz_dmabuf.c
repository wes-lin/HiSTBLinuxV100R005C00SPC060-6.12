// SPDX-License-Identifier: GPL-2.0-only
/* Coherent DMA-BUF export; each importer receives a separate SG mapping. */
#include <linux/dma-buf.h>
#include <linux/err.h>
#include <linux/fcntl.h>
#include <linux/iosys-map.h>
#include <linux/module.h>
#include <linux/slab.h>

#include "mmz_dma.h"

static struct sg_table *hi_mmz_dmabuf_map(struct dma_buf_attachment *attachment,
					enum dma_data_direction direction)
{
	struct hi_mmz_dma_buffer *buffer = attachment->dmabuf->priv;
	struct scatterlist *source, *destination;
	struct sg_table *table;
	unsigned int i;
	int ret;

	if (direction == DMA_NONE)
		return ERR_PTR(-EINVAL);
	table = kzalloc(sizeof(*table), GFP_KERNEL);
	if (!table)
		return ERR_PTR(-ENOMEM);
	ret = sg_alloc_table(table, buffer->table.orig_nents, GFP_KERNEL);
	if (ret)
		goto out_table;
	source = buffer->table.sgl;
	destination = table->sgl;
	for (i = 0; i < table->orig_nents; i++) {
		sg_set_page(destination, sg_page(source), source->length, source->offset);
		source = sg_next(source);
		destination = sg_next(destination);
	}
	/* Coherent allocation has no cached CPU alias requiring maintenance. */
	ret = dma_map_sgtable(attachment->dev, table, direction, DMA_ATTR_SKIP_CPU_SYNC);
	if (ret)
		goto out_sg;
	return table;

out_sg:
	sg_free_table(table);
out_table:
	kfree(table);
	return ERR_PTR(ret);
}

static void hi_mmz_dmabuf_unmap(struct dma_buf_attachment *attachment,
			       struct sg_table *table, enum dma_data_direction direction)
{
	dma_unmap_sgtable(attachment->dev, table, direction, DMA_ATTR_SKIP_CPU_SYNC);
	sg_free_table(table);
	kfree(table);
}

static int hi_mmz_dmabuf_vmap(struct dma_buf *dmabuf, struct iosys_map *map)
{
	struct hi_mmz_dma_buffer *buffer = dmabuf->priv;

	iosys_map_set_vaddr(map, buffer->cpu);
	return 0;
}

static int hi_mmz_dmabuf_mmap(struct dma_buf *dmabuf, struct vm_area_struct *vma)
{
	return hi_mmz_dma_mmap(dmabuf->priv, vma);
}

static void hi_mmz_dmabuf_release(struct dma_buf *dmabuf)
{
	hi_mmz_dma_put(dmabuf->priv);
}

static const struct dma_buf_ops hi_mmz_dmabuf_ops = {
	.map_dma_buf = hi_mmz_dmabuf_map,
	.unmap_dma_buf = hi_mmz_dmabuf_unmap,
	.vmap = hi_mmz_dmabuf_vmap,
	.mmap = hi_mmz_dmabuf_mmap,
	.release = hi_mmz_dmabuf_release,
};

struct dma_buf *hi_mmz_dma_export(struct hi_mmz_dma_buffer *buffer, unsigned int flags)
{
	DEFINE_DMA_BUF_EXPORT_INFO(info);
	struct dma_buf *dmabuf;

	if (!buffer || (flags & ~(O_ACCMODE | O_CLOEXEC)) ||
	    (flags & O_ACCMODE) == O_ACCMODE)
		return ERR_PTR(-EINVAL);
	if (buffer->stream)
		return ERR_PTR(-EOPNOTSUPP);
	info.ops = &hi_mmz_dmabuf_ops;
	info.size = buffer->size;
	info.flags = flags;
	info.priv = buffer;
	hi_mmz_dma_get(buffer);
	dmabuf = dma_buf_export(&info);
	if (IS_ERR(dmabuf))
		hi_mmz_dma_put(buffer);
	return dmabuf;
}

MODULE_IMPORT_NS(DMA_BUF);
