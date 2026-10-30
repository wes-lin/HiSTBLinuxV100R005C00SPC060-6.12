// SPDX-License-Identifier: GPL-2.0-only
/* Physical-only MMZ pool. No private ION or SMMU addresses are synthesized. */
#include <linux/err.h>
#include <linux/list.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_reserved_mem.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/rwlock.h>

#include "mmz_core.h"

struct hi_mmz_block {
	struct list_head list;
	struct hi_mmz_dma_buffer *buffer;
	void *owner;
	unsigned int maps;
	unsigned int pins;
	bool retired;
	char name[16];
};

static DEFINE_MUTEX(pool_lock);
/* Atomic cache callbacks hold this only around lookup and non-sleeping sync. */
static DEFINE_RWLOCK(sync_lock);
static LIST_HEAD(blocks);
static struct device *pool_device;
static phys_addr_t pool_base;
static size_t pool_size;
static const char *pool_name;

static struct hi_mmz_block *hi_mmz_find(u32 phys)
{
	struct hi_mmz_block *block;

	lockdep_assert_held(&pool_lock);
	list_for_each_entry(block, &blocks, list) {
		if (phys >= block->buffer->phys && phys - block->buffer->phys < block->buffer->size)
			return block;
	}
	return NULL;
}

static void hi_mmz_collect(struct hi_mmz_block *block)
{
	unsigned long flags;

	lockdep_assert_held(&pool_lock);
	if (!block->retired || block->maps || block->pins)
		return;
	write_lock_irqsave(&sync_lock, flags);
	list_del(&block->list);
	write_unlock_irqrestore(&sync_lock, flags);
	hi_mmz_dma_put(block->buffer);
	kfree(block);
}

static int hi_mmz_core_alloc_mode(void *owner, const char *name, const char *zone,
			  size_t size, size_t align, bool cached,
			  struct hi_mmz_dma_buffer **result)
{
	struct hi_mmz_dma_buffer *buffer;
	struct hi_mmz_block *block;
	unsigned long flags;
	int ret;

	if (!result)
		return -EINVAL;
	*result = NULL;
	mutex_lock(&pool_lock);
	if (!pool_device) {
		ret = -ENODEV;
		goto out_unlock;
	}
	if (zone && *zone && strcmp(zone, pool_name)) {
		ret = !strcmp(zone, "iommu") ? -EOPNOTSUPP : -ENOENT;
		goto out_unlock;
	}
	block = kzalloc(sizeof(*block), GFP_KERNEL);
	if (!block) {
		ret = -ENOMEM;
		goto out_unlock;
	}
	if (cached)
		ret = hi_mmz_dma_alloc_cached(pool_device, size, align, &buffer);
	else
		ret = hi_mmz_dma_alloc(pool_device, size, align, &buffer);
	if (ret)
		goto out_block;
	/* DMA allocation may fall back outside CMA: such allocations are not MMZ. */
	if (buffer->phys < pool_base || buffer->size > pool_size ||
	    buffer->phys - pool_base > pool_size - buffer->size) {
		hi_mmz_dma_put(buffer);
		ret = -ENOSPC;
		goto out_block;
	}
	block->buffer = buffer;
	block->owner = owner;
	strscpy(block->name, name ? name : "anonymous", sizeof(block->name));
	write_lock_irqsave(&sync_lock, flags);
	list_add_tail(&block->list, &blocks);
	write_unlock_irqrestore(&sync_lock, flags);
	hi_mmz_dma_get(buffer);
	*result = buffer;
	mutex_unlock(&pool_lock);
	return 0;

out_block:
	kfree(block);
out_unlock:
	mutex_unlock(&pool_lock);
	return ret;
}

int hi_mmz_core_alloc(void *owner, const char *name, const char *zone,
		      size_t size, size_t align, struct hi_mmz_dma_buffer **result)
{
	return hi_mmz_core_alloc_mode(owner, name, zone, size, align, false, result);
}

int hi_mmz_core_alloc_cached(void *owner, const char *name, const char *zone,
			     size_t size, size_t align, struct hi_mmz_dma_buffer **result)
{
	return hi_mmz_core_alloc_mode(owner, name, zone, size, align, true, result);
}

int hi_mmz_core_flush(u32 phys, void *cpu, size_t size)
{
	struct hi_mmz_block *block;
	unsigned long flags;
	size_t offset;
	int ret = -ENOENT;

	/* All list removals wait for sync readers before freeing DMA storage. */
	read_lock_irqsave(&sync_lock, flags);
	list_for_each_entry(block, &blocks, list) {
		struct hi_mmz_dma_buffer *buffer = block->buffer;

		if (phys < buffer->phys || phys - buffer->phys >= buffer->size)
			continue;
		offset = phys - buffer->phys;
		if (size > buffer->size - offset || (cpu && cpu != buffer->cpu + offset)) {
			ret = -EINVAL;
			break;
		}
		if (buffer->stream)
			ret = hi_mmz_stream_flush(buffer->stream, offset, size);
		else {
			dma_wmb();
			ret = 0;
		}
		break;
	}
	read_unlock_irqrestore(&sync_lock, flags);
	return ret;
}

struct hi_mmz_dma_buffer *hi_mmz_core_lookup(u32 phys, void *owner, bool check_owner)
{
	struct hi_mmz_dma_buffer *buffer = ERR_PTR(-ENOENT);
	struct hi_mmz_block *block;

	mutex_lock(&pool_lock);
	block = hi_mmz_find(phys);
	if (block && !block->retired && (!check_owner || block->owner == owner)) {
		buffer = block->buffer;
		hi_mmz_dma_get(buffer);
	}
	mutex_unlock(&pool_lock);
	return buffer;
}

/* Legacy SDK maps driver-owned shared buffers through the MMZ device.
 * The user entry point must require CAP_SYS_RAWIO for this exception.
 * Allocations owned by a different user session are never shared here.
 */
struct hi_mmz_dma_buffer *hi_mmz_core_lookup_user(u32 phys, void *owner, bool allow_kernel)
{
	struct hi_mmz_dma_buffer *buffer = ERR_PTR(-ENOENT);
	struct hi_mmz_block *block;

	if (!owner)
		return ERR_PTR(-EINVAL);
	mutex_lock(&pool_lock);
	block = hi_mmz_find(phys);
	if (block && !block->retired &&
	    (block->owner == owner || (allow_kernel && !block->owner))) {
		buffer = block->buffer;
		hi_mmz_dma_get(buffer);
	}
	mutex_unlock(&pool_lock);
	return buffer;
}

int hi_mmz_core_free(u32 phys, void *owner, bool check_owner)
{
	struct hi_mmz_block *block;
	int ret = -ENOENT;

	mutex_lock(&pool_lock);
	block = hi_mmz_find(phys);
	if (block && !block->retired && block->buffer->phys == phys &&
	    (!check_owner || block->owner == owner)) {
		WRITE_ONCE(block->retired, true);
		hi_mmz_collect(block);
		ret = 0;
	}
	mutex_unlock(&pool_lock);
	return ret;
}

void hi_mmz_core_close(void *owner)
{
	struct hi_mmz_block *block, *next;

	mutex_lock(&pool_lock);
	list_for_each_entry_safe(block, next, &blocks, list) {
		if (block->owner == owner) {
			WRITE_ONCE(block->retired, true);
			hi_mmz_collect(block);
		}
	}
	mutex_unlock(&pool_lock);
}

int hi_mmz_core_pin(u32 phys, bool get)
{
	struct hi_mmz_block *block;
	int ret = -ENOENT;

	mutex_lock(&pool_lock);
	block = hi_mmz_find(phys);
	if (block) {
		if (get && !block->retired && block->pins != UINT_MAX) {
			block->pins++;
			ret = 0;
		} else if (!get && block->pins) {
			block->pins--;
			hi_mmz_collect(block);
			ret = 0;
		}
	}
	mutex_unlock(&pool_lock);
	return ret;
}

static int hi_mmz_core_map_mode(u32 phys, size_t size, void **cpu, bool map, bool cached)
{
	struct hi_mmz_block *block;
	size_t offset;
	int ret = -ENOENT;

	if (!cpu)
		return -EINVAL;
	mutex_lock(&pool_lock);
	block = hi_mmz_find(phys);
	if (block) {
		offset = phys - block->buffer->phys;
		if (map && (!!block->buffer->stream != cached)) {
			ret = -EOPNOTSUPP;
		} else if (map && !block->retired && size <= block->buffer->size - offset &&
		    block->maps != UINT_MAX) {
			WRITE_ONCE(block->maps, block->maps + 1);
			*cpu = block->buffer->cpu + offset;
			ret = 0;
		} else if (!map && block->maps && *cpu == block->buffer->cpu + offset) {
			WRITE_ONCE(block->maps, block->maps - 1);
			*cpu = NULL;
			hi_mmz_collect(block);
			ret = 0;
		}
	}
	mutex_unlock(&pool_lock);
	return ret;
}

int hi_mmz_core_map(u32 phys, size_t size, void **cpu, bool map)
{
	return hi_mmz_core_map_mode(phys, size, cpu, map, false);
}

int hi_mmz_core_map_cached(u32 phys, size_t size, void **cpu)
{
	return hi_mmz_core_map_mode(phys, size, cpu, true, true);
}

int hi_mmz_core_cpu_range(u32 phys, size_t size, void **cpu)
{
	struct hi_mmz_block *block;
	unsigned long flags;
	size_t offset;
	int ret = -ENOENT;

	if (!cpu)
		return -EINVAL;
	*cpu = NULL;
	/* The caller retains its allocation/mapping for the borrowed pointer. */
	read_lock_irqsave(&sync_lock, flags);
	list_for_each_entry(block, &blocks, list) {
		struct hi_mmz_dma_buffer *buffer = block->buffer;

		if (phys < buffer->phys || phys - buffer->phys >= buffer->size)
			continue;
		offset = phys - buffer->phys;
		if (!READ_ONCE(block->retired) && READ_ONCE(block->maps)) {
			if (size > buffer->size - offset) {
				ret = -EINVAL;
				break;
			}
			*cpu = buffer->cpu + offset;
			ret = 0;
		}
		break;
	}
	read_unlock_irqrestore(&sync_lock, flags);
	return ret;
}

int hi_mmz_core_cpu(u32 phys, void **cpu)
{
	return hi_mmz_core_cpu_range(phys, 0, cpu);
}

int hi_mmz_core_phys(void *cpu, u32 *phys)
{
	struct hi_mmz_block *block;
	unsigned long address = (unsigned long)cpu, base;
	unsigned long flags;
	int ret = -ENOENT;

	if (!cpu || !phys)
		return -EINVAL;
	read_lock_irqsave(&sync_lock, flags);
	list_for_each_entry(block, &blocks, list) {
		base = (unsigned long)block->buffer->cpu;
		/* A retired allocation may still have a live owner mapping. */
		if (READ_ONCE(block->maps) && address >= base &&
		    address - base < block->buffer->size) {
			*phys = block->buffer->phys + address - base;
			ret = 0;
			break;
		}
	}
	read_unlock_irqrestore(&sync_lock, flags);
	return ret;
}

int HI_DRV_MMZ_GetPoolSize(HI_U32 *size_mb)
{
	int ret = 0;

	if (!size_mb)
		return -EINVAL;
	mutex_lock(&pool_lock);
	if (!pool_device)
		ret = -ENODEV;
	else
		*size_mb = pool_size >> 20;
	mutex_unlock(&pool_lock);
	return ret;
}
EXPORT_SYMBOL(HI_DRV_MMZ_GetPoolSize);

int HI_DRV_MMZ_Init(void)
{
	HI_U32 size;

	return HI_DRV_MMZ_GetPoolSize(&size);
}
EXPORT_SYMBOL(HI_DRV_MMZ_Init);

void HI_DRV_MMZ_Exit(void)
{
	/* The platform device owns the pool; module exit unregisters it. */
}
EXPORT_SYMBOL(HI_DRV_MMZ_Exit);

static int hi_mmz_pool_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *node;
	struct reserved_mem *region;
	const char *name = "ddr";
	int ret;

	if (!IS_ENABLED(CONFIG_DMA_CMA))
		return dev_err_probe(dev, -EOPNOTSUPP, "MMZ requires DMA_CMA\n");
	node = of_parse_phandle(dev->of_node, "memory-region", 0);
	if (!node)
		return -EINVAL;
	region = of_reserved_mem_lookup(node);
	if (!region || !of_device_is_compatible(node, "shared-dma-pool") ||
	    !of_property_read_bool(node, "reusable") ||
	    of_property_read_bool(node, "no-map")) {
		of_node_put(node);
		return -EINVAL;
	}
	of_node_put(node);
	if (!region->base || !region->size || region->base > U32_MAX ||
	    region->size - 1 > U32_MAX - region->base)
		return -ERANGE;
	if (!dev->dma_mask)
		dev->dma_mask = &dev->coherent_dma_mask;
	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));
	if (ret)
		return ret;
	ret = of_reserved_mem_device_init(dev);
	if (ret)
		return dev_err_probe(dev, ret, "cannot attach MMZ reserved pool\n");
	of_property_read_string(dev->of_node, "hisilicon,pool-name", &name);
	mutex_lock(&pool_lock);
	if (pool_device) {
		ret = -EBUSY;
	} else {
		pool_device = dev;
		pool_base = region->base;
		pool_size = region->size;
		pool_name = name;
	}
	mutex_unlock(&pool_lock);
	if (ret)
		of_reserved_mem_device_release(dev);
	return ret;
}

static void hi_mmz_pool_remove(struct platform_device *pdev)
{
	mutex_lock(&pool_lock);
	WARN_ON(!list_empty(&blocks));
	pool_device = NULL;
	pool_size = 0;
	pool_name = NULL;
	mutex_unlock(&pool_lock);
	of_reserved_mem_device_release(&pdev->dev);
}

static const struct of_device_id hi_mmz_pool_match[] = {
	{ .compatible = "hisilicon,hi3798mv200-mmz" },
	{ }
};
MODULE_DEVICE_TABLE(of, hi_mmz_pool_match);

static struct platform_driver hi_mmz_pool_driver = {
	.probe = hi_mmz_pool_probe,
	.remove = hi_mmz_pool_remove,
	.driver = {
		.name = "hi3798mv200-mmz",
		.of_match_table = hi_mmz_pool_match,
		.suppress_bind_attrs = true,
	},
};

int hi_mmz_pool_register(void)
{
	return platform_driver_register(&hi_mmz_pool_driver);
}

void hi_mmz_pool_unregister(void)
{
	platform_driver_unregister(&hi_mmz_pool_driver);
}
