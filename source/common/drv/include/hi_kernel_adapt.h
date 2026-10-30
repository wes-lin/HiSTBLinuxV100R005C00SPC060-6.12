#ifndef __HI_KERNEL_ADAPT_H__
#define __HI_KERNEL_ADAPT_H__

#include <linux/version.h>
#include <linux/dma-buf.h>
#include <linux/interrupt.h>
#include <linux/irq.h>


#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
#define HI_DECLARE_MUTEX(x) DEFINE_SEMAPHORE(x, 1)
#else
#define HI_DECLARE_MUTEX(x) DEFINE_SEMAPHORE(x)
#endif

#define HI_INIT_MUTEX(x)    sema_init(x, 1)

struct osal_dma_buf_export_info {
    const char *exp_name;
    struct module *owner;
    const struct dma_buf_ops *ops;
    size_t size;
    int flags;
#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
    struct dma_resv *resv;
#else
    struct reservation_object *resv;
#endif
    void *priv;
};
extern  struct dma_buf *osal_dma_buf_export(const struct osal_dma_buf_export_info *exp_info);

//typedef int (*osal_irq_handler_t)(int, void *);
extern int osal_request_irq(unsigned int irq, irq_handler_t handler, unsigned long flags,const char *name, void *dev);
extern void osal_free_irq(unsigned int irq, const char *name, void *dev);


#endif

