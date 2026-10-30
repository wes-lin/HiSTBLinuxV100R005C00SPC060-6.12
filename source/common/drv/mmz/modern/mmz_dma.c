// SPDX-License-Identifier: GPL-2.0-only
/* Non-secure, physically contiguous DMA storage for the 6.12 MMZ backend. */
#include <linux/err.h>
#include <linux/device/driver.h>
#include <linux/module.h>
#include <linux/log2.h>
#include <linux/slab.h>

#include "mmz_dma.h"

static int hi_mmz_dma_physical_range(struct hi_mmz_dma_buffer *buffer, size_t align)
{
	struct scatterlist *sg;
	phys_addr_t next, base;
	size_t remaining = buffer->size;
	unsigned int i;

	if (!buffer->table.sgl || !buffer->table.orig_nents)
		return -EINVAL;
	base = sg_phys(buffer->table.sgl);
	/* Physical zero is the existing MMZ ABI's invalid-address sentinel. */
	if (!base || base > U32_MAX || buffer->size - 1 > U32_MAX - base)
		return -ERANGE;
	if (!IS_ALIGNED(base, align))
		return -EINVAL;
	next = base;
	for_each_sg(buffer->table.sgl, sg, buffer->table.orig_nents, i) {
		if (!sg->length || sg_phys(sg) != next || sg->length > remaining)
			return -EINVAL;
		next += sg->length;
		remaining -= sg->length;
	}
	if (remaining)
		return -EINVAL;
	buffer->phys = base;
	return 0;
}

int hi_mmz_dma_alloc(struct device *dev, size_t size, size_t align,
		    struct hi_mmz_dma_buffer **result)
{
	struct hi_mmz_dma_buffer *buffer;
	int ret;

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
	size = PAGE_ALIGN(size);
	buffer = kzalloc(sizeof(*buffer), GFP_KERNEL);
	if (!buffer)
		return -ENOMEM;
	buffer->owner = dev->driver ? dev->driver->owner : NULL;
	if (!try_module_get(buffer->owner)) {
		kfree(buffer);
		return -ENODEV;
	}
	buffer->dev = get_device(dev);
	buffer->size = size;
	buffer->attrs = DMA_ATTR_FORCE_CONTIGUOUS;
	buffer->cpu = dma_alloc_attrs(dev, size, &buffer->dma, GFP_KERNEL,
				      buffer->attrs);
	if (!buffer->cpu) {
		ret = -ENOMEM;
		goto out_device;
	}
	if (buffer->dma > U32_MAX || size - 1 > U32_MAX - buffer->dma) {
		ret = -ERANGE;
		goto out_dma;
	}
	ret = dma_get_sgtable_attrs(dev, &buffer->table, buffer->cpu,
				   buffer->dma, size, buffer->attrs);
	if (ret)
		goto out_dma;
	ret = hi_mmz_dma_physical_range(buffer, align);
	if (ret)
		goto out_table;
	/* Never expose contents from a previous owner through a user mapping. */
	memset(buffer->cpu, 0, size);
	kref_init(&buffer->ref);
	*result = buffer;
	return 0;

out_table:
	sg_free_table(&buffer->table);
out_dma:
	dma_free_attrs(dev, size, buffer->cpu, buffer->dma, buffer->attrs);
out_device:
	module_put(buffer->owner);
	put_device(buffer->dev);
	kfree(buffer);
	return ret;
}

int hi_mmz_dma_alloc_cached(struct device *dev, size_t size, size_t align,
			    struct hi_mmz_dma_buffer **result)
{
	struct hi_mmz_dma_buffer *buffer;
	int ret;

	if (!result)
		return -EINVAL;
	*result = NULL;
	if (!dev)
		return -EINVAL;
	buffer = kzalloc(sizeof(*buffer), GFP_KERNEL);
	if (!buffer)
		return -ENOMEM;
	buffer->owner = dev->driver ? dev->driver->owner : NULL;
	if (!try_module_get(buffer->owner)) {
		kfree(buffer);
		return -ENODEV;
	}
	ret = hi_mmz_stream_alloc(dev, size, align, &buffer->stream);
	if (ret) {
		module_put(buffer->owner);
		kfree(buffer);
		return ret;
	}
	buffer->dev = dev;
	buffer->cpu = buffer->stream->cpu;
	buffer->dma = buffer->stream->dma;
	buffer->phys = buffer->stream->phys;
	buffer->size = buffer->stream->size;
	kref_init(&buffer->ref);
	*result = buffer;
	return 0;
}

static void hi_mmz_dma_release(struct kref *ref)
{
	struct hi_mmz_dma_buffer *buffer = container_of(ref, struct hi_mmz_dma_buffer, ref);
	struct module *owner = buffer->owner;

	if (buffer->stream) {
		hi_mmz_stream_free(buffer->stream);
	} else {
		sg_free_table(&buffer->table);
		dma_free_attrs(buffer->dev, buffer->size, buffer->cpu,
			       buffer->dma, buffer->attrs);
		put_device(buffer->dev);
	}
	kfree(buffer);
	module_put(owner);
}

void hi_mmz_dma_get(struct hi_mmz_dma_buffer *buffer)
{
	kref_get(&buffer->ref);
}

void hi_mmz_dma_put(struct hi_mmz_dma_buffer *buffer)
{
	kref_put(&buffer->ref, hi_mmz_dma_release);
}

static void hi_mmz_dma_vma_open(struct vm_area_struct *vma)
{
	hi_mmz_dma_get(vma->vm_private_data);
}

static void hi_mmz_dma_vma_close(struct vm_area_struct *vma)
{
	hi_mmz_dma_put(vma->vm_private_data);
}

static const struct vm_operations_struct hi_mmz_dma_vm_ops = {
	.open = hi_mmz_dma_vma_open,
	.close = hi_mmz_dma_vma_close,
};

int hi_mmz_dma_mmap(struct hi_mmz_dma_buffer *buffer, struct vm_area_struct *vma)
{
	unsigned long pages;
	const struct vm_operations_struct *initial_ops = vma ? vma->vm_ops : NULL;
	int ret;

	if (!buffer || !vma || !(vma->vm_flags & VM_SHARED) ||
	    vma->vm_private_data || vma->vm_end <= vma->vm_start)
		return -EINVAL;
	/* WB pages remain kernel-only until userspace ownership is implemented. */
	if (buffer->stream)
		return -EOPNOTSUPP;
	if (vma->vm_flags & VM_EXEC)
		return -EACCES;
	pages = buffer->size >> PAGE_SHIFT;
	if (vma->vm_pgoff >= pages || vma_pages(vma) > pages - vma->vm_pgoff)
		return -EINVAL;
	if (!dma_can_mmap(buffer->dev))
		return -EOPNOTSUPP;
	ret = dma_mmap_attrs(buffer->dev, vma, buffer->cpu, buffer->dma,
			     buffer->size, buffer->attrs);
	if (ret)
		return ret;
	/* The standard direct/IOMMU DMA mmap implementations install no VMA ops. */
	if (vma->vm_ops != initial_ops || vma->vm_private_data)
		return -EOPNOTSUPP;
	vm_flags_clear(vma, VM_MAYEXEC);
	vm_flags_set(vma, VM_DONTEXPAND | VM_DONTDUMP);
	hi_mmz_dma_get(buffer);
	vma->vm_private_data = buffer;
	vma->vm_ops = &hi_mmz_dma_vm_ops;
	return 0;
}

bool hi_mmz_dma_vma_matches(struct hi_mmz_dma_buffer *buffer, struct vm_area_struct *vma)
{
	return vma->vm_ops == &hi_mmz_dma_vm_ops && vma->vm_private_data == buffer;
}
