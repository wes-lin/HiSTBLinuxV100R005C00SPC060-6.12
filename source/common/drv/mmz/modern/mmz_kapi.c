// SPDX-License-Identifier: GPL-2.0-only
/* SDK physical-MMZ kernel ABI backed by coherent DMA allocations. */
#include <linux/err.h>
#include <linux/module.h>

#include "mmz_core.h"

HI_S32 HI_DRV_MMZ_Alloc(const char *name, char *zone, HI_U32 size, int align,
		      MMZ_BUFFER_S *output)
{
	struct hi_mmz_dma_buffer *buffer;
	int ret;

	if (!output || align < 0)
		return -EINVAL;
	memset(output, 0, sizeof(*output));
	ret = hi_mmz_core_alloc(NULL, name, zone, size, align, &buffer);
	if (ret)
		return ret;
	output->u32StartPhyAddr = buffer->phys;
	/* SDK reports the requested length; DMA backing remains page aligned. */
	output->u32Size = size;
	hi_mmz_dma_put(buffer);
	return 0;
}
EXPORT_SYMBOL(HI_DRV_MMZ_Alloc);

HI_S32 HI_DRV_MMZ_Map(MMZ_BUFFER_S *buffer)
{
	void *cpu;
	int ret;

	if (!buffer)
		return -EINVAL;
	ret = hi_mmz_core_map(buffer->u32StartPhyAddr, buffer->u32Size, &cpu, true);
	if (!ret)
		buffer->pu8StartVirAddr = cpu;
	return ret;
}
EXPORT_SYMBOL(HI_DRV_MMZ_Map);

HI_S32 HI_DRV_MMZ_AllocCached(const char *name, char *zone, HI_U32 size, int align,
			     MMZ_BUFFER_S *output)
{
	struct hi_mmz_dma_buffer *buffer;
	int ret;

	if (!output || align < 0)
		return -EINVAL;
	memset(output, 0, sizeof(*output));
	ret = hi_mmz_core_alloc_cached(NULL, name, zone, size, align, &buffer);
	if (ret)
		return ret;
	output->u32StartPhyAddr = buffer->phys;
	output->u32Size = size;
	hi_mmz_dma_put(buffer);
	return 0;
}
EXPORT_SYMBOL(HI_DRV_MMZ_AllocCached);

HI_S32 HI_DRV_MMZ_MapCache(MMZ_BUFFER_S *buffer)
{
	void *cpu;
	int ret;

	if (!buffer)
		return -EINVAL;
	ret = hi_mmz_core_map_cached(buffer->u32StartPhyAddr, buffer->u32Size, &cpu);
	if (!ret)
		buffer->pu8StartVirAddr = cpu;
	return ret;
}
EXPORT_SYMBOL(HI_DRV_MMZ_MapCache);

HI_VOID HI_DRV_MMZ_Unmap(MMZ_BUFFER_S *buffer)
{
	void *cpu;

	if (!buffer || !buffer->pu8StartVirAddr)
		return;
	cpu = buffer->pu8StartVirAddr;
	if (!hi_mmz_core_map(buffer->u32StartPhyAddr, buffer->u32Size, &cpu, false))
		buffer->pu8StartVirAddr = NULL;
}
EXPORT_SYMBOL(HI_DRV_MMZ_Unmap);

HI_VOID HI_DRV_MMZ_Release(MMZ_BUFFER_S *buffer)
{
	if (buffer && buffer->u32StartPhyAddr)
		hi_mmz_core_free(buffer->u32StartPhyAddr, NULL, false);
}
EXPORT_SYMBOL(HI_DRV_MMZ_Release);

HI_S32 HI_DRV_MMZ_AllocAndMap(const char *name, char *zone, HI_U32 size, int align,
			    MMZ_BUFFER_S *output)
{
	int ret;

	ret = HI_DRV_MMZ_Alloc(name, zone, size, align, output);
	if (ret)
		return ret;
	ret = HI_DRV_MMZ_Map(output);
	if (ret) {
		HI_DRV_MMZ_Release(output);
		memset(output, 0, sizeof(*output));
	}
	return ret;
}
EXPORT_SYMBOL(HI_DRV_MMZ_AllocAndMap);

HI_VOID HI_DRV_MMZ_UnmapAndRelease(MMZ_BUFFER_S *buffer)
{
	HI_DRV_MMZ_Unmap(buffer);
	HI_DRV_MMZ_Release(buffer);
	if (buffer)
		memset(buffer, 0, sizeof(*buffer));
}
EXPORT_SYMBOL(HI_DRV_MMZ_UnmapAndRelease);

HI_S32 HI_DRV_MMZ_Flush(MMZ_BUFFER_S *buffer)
{
	if (!buffer)
		return -EINVAL;
	return hi_mmz_core_flush(buffer->u32StartPhyAddr, buffer->pu8StartVirAddr,
				 buffer->u32Size);
}
EXPORT_SYMBOL(HI_DRV_MMZ_Flush);

HI_S32 HI_DRV_MMZ_GetVirtByPhy(MMZ_BUFFER_S *buffer)
{
	void *cpu;
	int ret;

	if (!buffer)
		return -EINVAL;
	ret = hi_mmz_core_cpu_range(buffer->u32StartPhyAddr, buffer->u32Size, &cpu);
	buffer->pu8StartVirAddr = ret ? NULL : cpu;
	return ret;
}
EXPORT_SYMBOL(HI_DRV_MMZ_GetVirtByPhy);

HI_S32 HI_DRV_MMZ_GetPhyByVirt(MMZ_BUFFER_S *buffer)
{
	if (!buffer)
		return -EINVAL;
	return hi_mmz_core_phys(buffer->pu8StartVirAddr, &buffer->u32StartPhyAddr);
}
EXPORT_SYMBOL(HI_DRV_MMZ_GetPhyByVirt);

HI_S32 HI_DRV_MMZ_Buffer_Get(MMZ_BUFFER_S *buffer)
{
	return buffer ? hi_mmz_core_pin(buffer->u32StartPhyAddr, true) : -EINVAL;
}
EXPORT_SYMBOL(HI_DRV_MMZ_Buffer_Get);

HI_S32 HI_DRV_MMZ_Buffer_Put(MMZ_BUFFER_S *buffer)
{
	return buffer ? hi_mmz_core_pin(buffer->u32StartPhyAddr, false) : -EINVAL;
}
EXPORT_SYMBOL(HI_DRV_MMZ_Buffer_Put);

struct dma_buf *HI_DRV_MMZ_ExportBuffer(HI_U32 phys, size_t size, unsigned int flags)
{
	struct hi_mmz_dma_buffer *buffer;
	struct dma_buf *dmabuf;

	buffer = hi_mmz_core_lookup(phys, NULL, false);
	if (IS_ERR(buffer))
		return ERR_CAST(buffer);
	if (phys != buffer->phys || size != buffer->size)
		dmabuf = ERR_PTR(-EINVAL);
	else
		dmabuf = hi_mmz_dma_export(buffer, flags);
	hi_mmz_dma_put(buffer);
	return dmabuf;
}
EXPORT_SYMBOL(HI_DRV_MMZ_ExportBuffer);

int HI_DRV_MMZ_MmapBuffer(HI_U32 phys, size_t size, struct vm_area_struct *vma)
{
	struct hi_mmz_dma_buffer *buffer;
	unsigned long original;
	size_t offset;
	int ret;

	if (!vma || !IS_ALIGNED(phys, PAGE_SIZE) || !IS_ALIGNED(size, PAGE_SIZE))
		return -EINVAL;
	buffer = hi_mmz_core_lookup(phys, NULL, false);
	if (IS_ERR(buffer))
		return PTR_ERR(buffer);
	offset = phys - buffer->phys;
	if (!size || size > buffer->size - offset ||
	    vma->vm_pgoff >= size >> PAGE_SHIFT ||
	    vma_pages(vma) > (size >> PAGE_SHIFT) - vma->vm_pgoff) {
		ret = -EINVAL;
		goto out;
	}
	original = vma->vm_pgoff;
	vma->vm_pgoff += offset >> PAGE_SHIFT;
	ret = hi_mmz_dma_mmap(buffer, vma);
	if (ret)
		vma->vm_pgoff = original;
out:
	hi_mmz_dma_put(buffer);
	return ret;
}
EXPORT_SYMBOL(HI_DRV_MMZ_MmapBuffer);

/* Optional protected-buffer entry points reject this physical-only build. */
HI_S32  HI_DRV_SECMMZ_Alloc(const HI_CHAR *bufname, HI_U32 size, HI_U32 align, MMZ_BUFFER_S *pSecMBuf)
{
	if (pSecMBuf)
		memset(pSecMBuf, 0, sizeof(*pSecMBuf));
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECMMZ_Alloc);

HI_S32 HI_DRV_SECMMZ_Release(const MMZ_BUFFER_S *pSecMBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECMMZ_Release);

HI_S32  HI_DRV_SECSMMU_Alloc(const HI_CHAR *bufname, HI_U32 size, HI_U32 align, SMMU_BUFFER_S *pSecSmmuBuf)
{
	if (pSecSmmuBuf)
		memset(pSecSmmuBuf, 0, sizeof(*pSecSmmuBuf));
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECSMMU_Alloc);

HI_S32 HI_DRV_SECSMMU_Release(const SMMU_BUFFER_S *pSecSmmuBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECSMMU_Release);

HI_S32 HI_DRV_SMMU_MapToSecSmmu(HI_U32 nonSecsmmu, SMMU_BUFFER_S *pSecSmmuBuf)
{
	if (pSecSmmuBuf)
		memset(pSecSmmuBuf, 0, sizeof(*pSecSmmuBuf));
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SMMU_MapToSecSmmu);

HI_S32 HI_DRV_SMMU_UnmapFromSecSmmu(const SMMU_BUFFER_S *pSecSmmuBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SMMU_UnmapFromSecSmmu);

HI_S32 HI_DRV_MMZ_MapToSecSmmu(const MMZ_BUFFER_S *psMBuf, SMMU_BUFFER_S *pSecSmmuBuf)
{
	if (pSecSmmuBuf)
		memset(pSecSmmuBuf, 0, sizeof(*pSecSmmuBuf));
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_MMZ_MapToSecSmmu);

HI_S32 HI_DRV_MMZ_UnmapFromSecSmmu(const SMMU_BUFFER_S *pSecSmmuBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_MMZ_UnmapFromSecSmmu);

HI_S32 HI_DRV_SECMMZ_Buffer_Get(MMZ_BUFFER_S *pSecMBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECMMZ_Buffer_Get);

HI_S32 HI_DRV_SECMMZ_Buffer_Put(MMZ_BUFFER_S *pSecMBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECMMZ_Buffer_Put);

HI_S32 HI_DRV_SECSMMU_Buffer_Get(SMMU_BUFFER_S *pSecSmmuBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECSMMU_Buffer_Get);

HI_S32 HI_DRV_SECSMMU_Buffer_Put(SMMU_BUFFER_S *pSecSmmuBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECSMMU_Buffer_Put);

HI_S32 HI_DRV_SECMMZ2_Alloc(const HI_CHAR *bufname, HI_U32 size, SMMU_BUFFER_S *pSecSmmuBuf)
{
	if (pSecSmmuBuf)
		memset(pSecSmmuBuf, 0, sizeof(*pSecSmmuBuf));
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECMMZ2_Alloc);

HI_S32 HI_DRV_SECMMZ2_Release(const SMMU_BUFFER_S *pSecSmmuBuf)
{
	return -EOPNOTSUPP;
}
EXPORT_SYMBOL(HI_DRV_SECMMZ2_Release);
