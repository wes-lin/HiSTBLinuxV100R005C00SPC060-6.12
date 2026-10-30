#ifndef HI_DRV_COMPAT_H
#define HI_DRV_COMPAT_H
#include <linux/version.h>
#include <linux/proc_fs.h>
#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
#define HI_PROC_OPS struct proc_ops
#define HI_PROC_OWNER
#define HI_PROC_OPEN proc_open
#define HI_PROC_READ proc_read
#define HI_PROC_WRITE proc_write
#define HI_PROC_LSEEK proc_lseek
#define HI_PROC_RELEASE proc_release
#define HI_PROC_IOCTL proc_ioctl
#define HI_PROC_COMPAT_IOCTL proc_compat_ioctl
#define HI_PDE_DATA(inode) pde_data(inode)
#else
#define HI_PROC_OPS struct file_operations
#define HI_PROC_OWNER .owner = THIS_MODULE,
#define HI_PROC_OPEN open
#define HI_PROC_READ read
#define HI_PROC_WRITE write
#define HI_PROC_LSEEK llseek
#define HI_PROC_RELEASE release
#define HI_PROC_IOCTL unlocked_ioctl
#define HI_PROC_COMPAT_IOCTL compat_ioctl
#define HI_PDE_DATA(inode) PDE_DATA(inode)
#endif
#endif
