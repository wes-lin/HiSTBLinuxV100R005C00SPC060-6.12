/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef MALI_LINUX612_COMPAT_H
#define MALI_LINUX612_COMPAT_H
#include <linux/version.h>
#include <linux/mm.h>
#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
#include <linux/io.h>
#include <linux/gfp.h>
#include <linux/wait.h>
#include <linux/timekeeping.h>
/* ioremap() already provides the device mapping formerly requested here. */
#define ioremap_nocache ioremap
#define __GFP_REPEAT __GFP_RETRY_MAYFAIL
/* The removed cold-page placement hint has no modern allocation equivalent. */
#define __GFP_COLD 0
typedef wait_queue_entry_t wait_queue_t;
#define HAVE_UNLOCKED_IOCTL 1
#define mali_access_ok(type, addr, size) access_ok((void __user *)(uintptr_t)(addr), size)
#define mali_wait_list(wait) (&(wait)->entry)
#define mali_add_wait_tail(head, wait) __add_wait_queue_entry_tail(head, wait)
static inline void mali_vm_flags_set(struct vm_area_struct *vma, unsigned long flags)
{ vm_flags_set(vma, flags); }
static inline void mali_vm_flags_clear(struct vm_area_struct *vma, unsigned long flags)
{ vm_flags_clear(vma, flags); }
static inline int mali_vm_insert_pfn(struct vm_area_struct *vma, unsigned long addr, unsigned long pfn)
{
	vm_fault_t fault = vmf_insert_pfn(vma, addr, pfn);
	if (fault & VM_FAULT_OOM) return -ENOMEM;
	if (fault & VM_FAULT_ERROR) return -EFAULT;
	return 0;
}
#else
#define mali_access_ok(type, addr, size) access_ok(type, addr, size)
#define mali_wait_list(wait) (&(wait)->task_list)
#define mali_add_wait_tail(head, wait) __add_wait_queue_tail(head, wait)
#define mali_vm_flags_set(vma, flags) ((vma)->vm_flags |= (flags))
#define mali_vm_flags_clear(vma, flags) ((vma)->vm_flags &= ~(flags))
#define mali_vm_insert_pfn vm_insert_pfn
#endif
#endif
