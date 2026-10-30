// SPDX-License-Identifier: GPL-2.0-only
/* Physical MMZ SDK ioctl bridge. SMMU, secure and WB aliases are unsupported. */
#include <linux/compat.h>
#include <linux/capability.h>
#include <linux/dma-buf.h>
#include <linux/err.h>
#include <linux/file.h>
#include <linux/mman.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/sched/mm.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

#include "mmz_core.h"
#include "hi_drv_dev.h"
#include "drv_mmz_ioctl.h"

struct hi_mmz_user_map {
	struct list_head list;
	struct hi_mmz_dma_buffer *buffer;
	struct mm_struct *mm;
	unsigned long address;
	unsigned int refs;
	unsigned long prot;
};

struct hi_mmz_session {
	struct mutex lock;
	struct list_head maps;
};

struct hi_mmz_compat_info {
	u32 phys, smmu, align, size, mapped, access;
	char name[16], zone[16];
	u32 gfp;
};

static_assert(sizeof(struct mmb_info) == 64);
static_assert(sizeof(struct hi_mmz_compat_info) == 60);

static bool hi_mmz_user_mapping_valid(struct hi_mmz_user_map *map)
{
	struct vm_area_struct *vma;
	bool valid;

	if (map->mm != current->mm)
		return false;
	mmap_read_lock(current->mm);
	vma = find_vma(current->mm, map->address);
	valid = vma && vma->vm_start == map->address &&
		vma->vm_end - vma->vm_start == map->buffer->size &&
		vma->vm_pgoff == 0 && hi_mmz_dma_vma_matches(map->buffer, vma);
	mmap_read_unlock(current->mm);
	return valid;
}

static void hi_mmz_user_drop_map(struct hi_mmz_user_map *map)
{
	list_del(&map->list);
	hi_mmz_dma_put(map->buffer);
	mmdrop(map->mm);
	kfree(map);
}

static int hi_mmz_user_remap(struct hi_mmz_session *session, struct mmb_info *info)
{
	struct hi_mmz_user_map *map, *next;
	struct hi_mmz_dma_buffer *buffer;
	struct dma_buf *dmabuf;
	unsigned long address, offset, prot = info->prot;
	int ret;

	if (info->flags && info->flags != MAP_SHARED)
		return -EOPNOTSUPP;
	if (!prot)
		prot = PROT_READ | PROT_WRITE;
	if (prot & ~(PROT_READ | PROT_WRITE))
		return -EACCES;
	buffer = hi_mmz_core_lookup_user(info->phys_addr, session, capable(CAP_SYS_RAWIO));
	if (IS_ERR(buffer))
		return PTR_ERR(buffer);
	offset = info->phys_addr - buffer->phys;
	list_for_each_entry_safe(map, next, &session->maps, list) {
		if (map->mm != current->mm || map->buffer != buffer)
			continue;
		if (!hi_mmz_user_mapping_valid(map)) {
			hi_mmz_user_drop_map(map);
			continue;
		}
		if (map->prot != prot || map->refs == UINT_MAX) {
			ret = -EINVAL;
			goto out_buffer;
		}
		map->refs++;
		address = map->address;
		goto out_result;
	}
	map = kzalloc(sizeof(*map), GFP_KERNEL);
	if (!map) {
		ret = -ENOMEM;
		goto out_buffer;
	}
	dmabuf = hi_mmz_dma_export(buffer, O_RDWR | O_CLOEXEC);
	if (IS_ERR(dmabuf)) {
		ret = PTR_ERR(dmabuf);
		goto out_map;
	}
	/* Use the DMA-BUF file, avoiding recursive mmap of the MMZ ioctl file. */
	address = vm_mmap(dmabuf->file, 0, buffer->size, prot, MAP_SHARED, 0);
	dma_buf_put(dmabuf);
	if (IS_ERR_VALUE(address)) {
		ret = (long)address;
		goto out_map;
	}
	map->buffer = buffer;
	hi_mmz_dma_get(buffer);
	map->address = address;
	map->mm = current->mm;
	mmgrab(map->mm);
	map->refs = 1;
	map->prot = prot;
	list_add_tail(&map->list, &session->maps);
out_result:
	info->mapped = (void *)(address + offset);
	info->size = buffer->size - offset;
	info->smmu_addr = 0;
	hi_mmz_dma_put(buffer);
	return 0;

out_map:
	kfree(map);
out_buffer:
	hi_mmz_dma_put(buffer);
	return ret;
}

static int hi_mmz_user_unmap(struct hi_mmz_session *session, struct mmb_info *info)
{
	struct hi_mmz_user_map *map;
	unsigned long address = (unsigned long)info->mapped;
	int ret;

	list_for_each_entry(map, &session->maps, list) {
		if (map->mm != current->mm)
			continue;
		if (address) {
			if (address < map->address || address - map->address >= map->buffer->size)
				continue;
		} else if (info->phys_addr < map->buffer->phys ||
			   info->phys_addr - map->buffer->phys >= map->buffer->size) {
			continue;
		}
		if (!hi_mmz_user_mapping_valid(map)) {
			hi_mmz_user_drop_map(map);
			return -ENOENT;
		}
		if (map->refs == 1) {
			ret = vm_munmap(map->address, map->buffer->size);
			if (ret)
				return ret;
			hi_mmz_user_drop_map(map);
		} else {
			map->refs--;
		}
		info->mapped = NULL;
		return 0;
	}
	return -ENOENT;
}

static int hi_mmz_user_getphys(struct hi_mmz_session *session, struct mmb_info *info)
{
	struct hi_mmz_user_map *map;
	struct vm_area_struct *vma;
	unsigned long address = (unsigned long)info->mapped, offset;
	int ret = -ENOENT;

	mmap_read_lock(current->mm);
	vma = find_vma(current->mm, address);
	if (!vma || address < vma->vm_start)
		goto out;
	list_for_each_entry(map, &session->maps, list) {
		if (!hi_mmz_dma_vma_matches(map->buffer, vma))
			continue;
		offset = (vma->vm_pgoff << PAGE_SHIFT) + address - vma->vm_start;
		if (offset >= map->buffer->size)
			break;
		info->phys_addr = map->buffer->phys + offset;
		info->size = map->buffer->size - offset;
		info->smmu_addr = 0;
		ret = 0;
		break;
	}
out:
	mmap_read_unlock(current->mm);
	return ret;
}

static int hi_mmz_user_command(struct hi_mmz_session *session, unsigned int cmd,
			       struct mmb_info *info)
{
	struct hi_mmz_dma_buffer *buffer;
	int ret;

	switch (cmd) {
	case IOC_MMB_ALLOC:
		if (!memchr(info->mmb_name, 0, sizeof(info->mmb_name)) ||
		    !memchr(info->mmz_name, 0, sizeof(info->mmz_name)) || info->gfp)
			return -EINVAL;
		ret = hi_mmz_core_alloc(session, info->mmb_name, info->mmz_name,
					info->size, info->align, &buffer);
		if (ret)
			return ret;
		info->phys_addr = buffer->phys;
		info->size = buffer->size;
		info->smmu_addr = 0;
		info->mapped = NULL;
		hi_mmz_dma_put(buffer);
		return 0;
	case IOC_MMB_FREE:
		return hi_mmz_core_free(info->phys_addr, session, true);
	case IOC_MMB_USER_REMAP:
		return hi_mmz_user_remap(session, info);
	case IOC_MMB_USER_UNMAP:
		return hi_mmz_user_unmap(session, info);
	case IOC_MMB_USER_GETPHYADDR:
		return hi_mmz_user_getphys(session, info);
	case IOC_MMB_USER_REMAP_CACHED:
	case IOC_MMB_USER_CMA_MAPTO_SMMU:
	case IOC_MMB_USER_CMA_UNMAPTO_SMMU:
		return -EOPNOTSUPP;
	case IOC_MMB_FLUSH_DCACHE:
		buffer = hi_mmz_core_lookup(info->phys_addr, session, true);
		if (IS_ERR(buffer))
			return PTR_ERR(buffer);
		dma_wmb();
		hi_mmz_dma_put(buffer);
		return 0;
	default:
		return _IOC_TYPE(cmd) == 's' ? -EOPNOTSUPP : -ENOTTY;
	}
}

static long hi_mmz_user_ioctl_common(struct file *file, unsigned int cmd,
				    unsigned long arg, bool compat)
{
	struct hi_mmz_session *session = file->private_data;
	struct hi_mmz_compat_info compat_info;
	struct mmb_info info;
	void __user *pointer = compat ? compat_ptr(arg) : (void __user *)arg;
	unsigned int size = compat ? sizeof(compat_info) : sizeof(info);
	int ret;

	if (_IOC_TYPE(cmd) == 's')
		return -EOPNOTSUPP;
	if (_IOC_TYPE(cmd) != 'm' && _IOC_TYPE(cmd) != 'c')
		return -ENOTTY;
	if (!arg || _IOC_SIZE(cmd) != size)
		return -EINVAL;
	memset(&info, 0, sizeof(info));
	if (compat) {
		if (copy_from_user(&compat_info, pointer, sizeof(compat_info)))
			return -EFAULT;
		info.phys_addr = compat_info.phys;
		info.smmu_addr = compat_info.smmu;
		info.align = compat_info.align;
		info.size = compat_info.size;
		info.mapped = compat_ptr(compat_info.mapped);
		info.prot = compat_info.access & 0xff;
		info.flags = (compat_info.access >> 8) & 0xfff;
		memcpy(info.mmb_name, compat_info.name, sizeof(info.mmb_name));
		memcpy(info.mmz_name, compat_info.zone, sizeof(info.mmz_name));
		info.gfp = compat_info.gfp;
		cmd = _IOC(_IOC_DIR(cmd), _IOC_TYPE(cmd), _IOC_NR(cmd), sizeof(info));
	} else if (copy_from_user(&info, pointer, sizeof(info))) {
		return -EFAULT;
	}
	mutex_lock(&session->lock);
	ret = hi_mmz_user_command(session, cmd, &info);
	if (!ret && (_IOC_DIR(cmd) & _IOC_READ)) {
		if (compat) {
			compat_info.phys = info.phys_addr;
			compat_info.smmu = info.smmu_addr;
			compat_info.size = info.size;
			compat_info.mapped = (uintptr_t)info.mapped;
			ret = copy_to_user(pointer, &compat_info, sizeof(compat_info)) ? -EFAULT : 0;
		} else {
			ret = copy_to_user(pointer, &info, sizeof(info)) ? -EFAULT : 0;
		}
		if (ret && cmd == IOC_MMB_ALLOC)
			hi_mmz_core_free(info.phys_addr, session, true);
		if (ret && cmd == IOC_MMB_USER_REMAP)
			hi_mmz_user_unmap(session, &info);
	}
	mutex_unlock(&session->lock);
	return ret;
}

static long hi_mmz_user_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	return hi_mmz_user_ioctl_common(file, cmd, arg, false);
}

#ifdef CONFIG_COMPAT
static long hi_mmz_user_compat_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	return hi_mmz_user_ioctl_common(file, cmd, arg, true);
}
#endif

static int hi_mmz_user_open(struct inode *inode, struct file *file)
{
	struct hi_mmz_session *session = kzalloc(sizeof(*session), GFP_KERNEL);

	if (!session)
		return -ENOMEM;
	mutex_init(&session->lock);
	INIT_LIST_HEAD(&session->maps);
	file->private_data = session;
	return 0;
}

static int hi_mmz_user_release(struct inode *inode, struct file *file)
{
	struct hi_mmz_session *session = file->private_data;
	struct hi_mmz_user_map *map, *next;

	list_for_each_entry_safe(map, next, &session->maps, list)
		hi_mmz_user_drop_map(map);
	hi_mmz_core_close(session);
	kfree(session);
	return 0;
}

static const struct file_operations hi_mmz_user_fops = {
	.owner = THIS_MODULE,
	.open = hi_mmz_user_open,
	.release = hi_mmz_user_release,
	.unlocked_ioctl = hi_mmz_user_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = hi_mmz_user_compat_ioctl,
#endif
};

static PM_DEVICE_S hi_mmz_user_device = {
	.minor = HIMEDIA_DYNAMIC_MINOR,
	.name = "mmz_userdev",
	.owner = THIS_MODULE,
	.app_ops = &hi_mmz_user_fops,
};

HI_S32 DRV_MMZ_ModInit(HI_VOID)
{
	int ret;

	ret = hi_mmz_pool_register();
	if (ret)
		return ret;
	ret = HI_DRV_MMZ_Init();
	if (ret)
		goto out_pool;
	ret = HI_DRV_PM_Register(&hi_mmz_user_device);
	if (!ret)
		return 0;
out_pool:
	hi_mmz_pool_unregister();
	return ret;
}
EXPORT_SYMBOL(DRV_MMZ_ModInit);

HI_VOID DRV_MMZ_ModExit(HI_VOID)
{
	HI_DRV_PM_UnRegister(&hi_mmz_user_device);
	hi_mmz_pool_unregister();
}
EXPORT_SYMBOL(DRV_MMZ_ModExit);

module_init(DRV_MMZ_ModInit);
module_exit(DRV_MMZ_ModExit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("HiSTB physical MMZ bridge for Linux 6.12");
MODULE_IMPORT_NS(DMA_BUF);
