#!/usr/bin/env python3
"""Test the actual DMA backend using a fault-injectable DMA/VMA model."""
from pathlib import Path
import re
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
c=(sdk/'source/common/drv/mmz/modern/mmz_stream.c').read_text()+'\n'+(sdk/'source/common/drv/mmz/modern/mmz_dma.c').read_text()
h=(sdk/'source/common/drv/mmz/modern/mmz_stream.h').read_text()+'\n'+(sdk/'source/common/drv/mmz/modern/mmz_dma.h').read_text()
c=re.sub(r'^#include .*\n','',c,flags=re.M)
h=re.sub(r'^#include .*\n','',h,flags=re.M)
mock=r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t phys_addr_t;
typedef uint64_t dma_addr_t;
#define U32_MAX UINT32_MAX
#define PAGE_SHIFT 12
#define PAGE_SIZE (1UL<<PAGE_SHIFT)
#define PAGE_MASK (~(PAGE_SIZE-1))
#define PAGE_ALIGN(n) (((n)+PAGE_SIZE-1)&PAGE_MASK)
#define IS_ALIGNED(n,a) (!((n)&((a)-1)))
#define GFP_KERNEL 0
#define DMA_ATTR_FORCE_CONTIGUOUS 64UL
#define VM_SHARED 1UL
#define VM_EXEC 2UL
#define VM_MAYEXEC 4UL
#define VM_DONTEXPAND 8UL
#define VM_DONTDUMP 16UL
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
struct module { int refs; };
struct device_driver { struct module *owner; };
struct device { uint64_t *dma_mask,coherent_dma_mask; struct device_driver *driver; };
static int try_module_get(struct module *m) { if(m) m->refs++; return 1; }
static void module_put(struct module *m) { if(m) {assert(m->refs>0);m->refs--;} }
struct kref { int count; };
struct scatterlist { uint64_t phys; unsigned length; };
struct sg_table { struct scatterlist *sgl; unsigned orig_nents; };
struct vm_area_struct;
struct vm_operations_struct { void (*open)(struct vm_area_struct *); void (*close)(struct vm_area_struct *); };
struct vm_area_struct { unsigned long vm_start,vm_end,vm_pgoff,vm_flags; const struct vm_operations_struct *vm_ops; void *vm_private_data; };
static int mode,objects,devices,dmas,tables,mmap_calls;
static uint64_t phys=0x2000,dma=0x8000;
static int is_power_of_2(size_t n) {return n && !(n&(n-1));}
static void *kzalloc(size_t n,int g) {(void)g; if(mode==1)return NULL; objects++;return calloc(1,n);}
static void kfree(void *p) {assert(p && objects>0);objects--;free(p);}
static struct device *get_device(struct device *d) {devices++;return d;}
static void put_device(struct device *d) {(void)d;assert(devices>0);devices--;}
static void *dma_alloc_attrs(struct device *d,size_t n,dma_addr_t *address,int g,unsigned long attrs)
{(void)d;(void)g;assert(attrs==DMA_ATTR_FORCE_CONTIGUOUS);if(mode==2)return NULL;void *p=malloc(n);assert(p);memset(p,0xa5,n);*address=dma;dmas++;return p;}
static void dma_free_attrs(struct device *d,size_t n,void *cpu,dma_addr_t addr,unsigned long attrs)
{(void)d;(void)n;(void)addr;(void)attrs;assert(dmas>0);dmas--;free(cpu);}
static int dma_get_sgtable_attrs(struct device *d,struct sg_table *s,void *cpu,dma_addr_t addr,size_t n,unsigned long attrs)
{(void)d;(void)cpu;(void)addr;(void)attrs;if(mode==3)return -EIO;s->sgl=calloc(2,sizeof(*s->sgl));assert(s->sgl);tables++;s->orig_nents=2;s->sgl[0]=(struct scatterlist){phys,n/2};s->sgl[1]=(struct scatterlist){phys+n/2,n/2};if(mode==4)s->sgl[1].phys+=4096;if(mode==5)s->sgl[1].length--;if(mode==6)s->sgl[1].length++;if(mode==7)s->orig_nents=0;return 0;}
enum dma_data_direction {DMA_BIDIRECTIONAL,DMA_TO_DEVICE,DMA_FROM_DEVICE,DMA_NONE};
struct page { void *cpu; phys_addr_t phys; };
static struct page *dma_alloc_pages(struct device *d,size_t n,dma_addr_t *address,enum dma_data_direction dir,int g)
{(void)d;(void)g;assert(dir==DMA_BIDIRECTIONAL);if(mode==2)return NULL;
 struct page *p=malloc(sizeof(*p));assert(p);p->cpu=malloc(n);assert(p->cpu);
 memset(p->cpu,0xa5,n);p->phys=phys;*address=dma;dmas++;return p;}
static void dma_free_pages(struct device *d,size_t n,struct page *p,dma_addr_t address,enum dma_data_direction dir)
{(void)d;(void)n;(void)address;assert(dir==DMA_BIDIRECTIONAL && dmas>0);dmas--;free(p->cpu);free(p);}
#define page_address(p) ((p)->cpu)
#define page_to_phys(p) ((p)->phys)
static unsigned sync_device_calls,sync_cpu_calls;
static void dma_sync_single_for_device(struct device *d,dma_addr_t addr,size_t n,enum dma_data_direction dir)
{(void)d;assert(addr>=dma && n && dir==DMA_BIDIRECTIONAL);assert(sync_device_calls==sync_cpu_calls);sync_device_calls++;}
static void dma_sync_single_for_cpu(struct device *d,dma_addr_t addr,size_t n,enum dma_data_direction dir)
{(void)d;assert(addr>=dma && n && dir==DMA_BIDIRECTIONAL);assert(sync_device_calls==sync_cpu_calls+1);sync_cpu_calls++;}
static void dma_wmb(void) {}
static void sg_free_table(struct sg_table *s) {assert(tables>0);tables--;free(s->sgl);}
#define sg_phys(s) ((s)->phys)
#define for_each_sg(first,sg,n,i) for(i=0,sg=(first);i<(n);i++,sg++)
static void kref_init(struct kref *k) {k->count=1;}
static void kref_get(struct kref *k) {assert(k->count>0);k->count++;}
static void kref_put(struct kref *k,void (*release)(struct kref *)) {assert(k->count>0);if(!--k->count)release(k);}
static unsigned long vma_pages(struct vm_area_struct *v) {return (v->vm_end-v->vm_start)>>PAGE_SHIFT;}
static int dma_can_mmap(struct device *d) {(void)d;return mode!=8;}
static int dma_mmap_attrs(struct device *d,struct vm_area_struct *v,void *cpu,dma_addr_t addr,size_t n,unsigned long attrs)
{(void)d;(void)v;(void)cpu;(void)addr;(void)n;(void)attrs;mmap_calls++;return mode==9?-EIO:0;}
static void vm_flags_clear(struct vm_area_struct *v,unsigned long flags) {v->vm_flags&=~flags;}
static void vm_flags_set(struct vm_area_struct *v,unsigned long flags) {v->vm_flags|=flags;}
'''
tests=r'''
static void balanced(void) {assert(!objects && !devices && !dmas && !tables);}
int main(void)
{
    uint64_t mask=U32_MAX;
    struct device dev={&mask,U32_MAX,NULL};
    struct hi_mmz_dma_buffer *b=(void *)1;
    struct vm_area_struct v,clone;
    assert(hi_mmz_dma_alloc(&dev,1,0,NULL)==-EINVAL);
    assert(hi_mmz_dma_alloc(NULL,1,0,&b)==-EINVAL && !b);
    assert(hi_mmz_dma_alloc(&dev,0,0,&b)==-EINVAL && !b);
    assert(hi_mmz_dma_alloc(&dev,SIZE_MAX,0,&b)==-EINVAL);
    assert(hi_mmz_dma_alloc(&dev,1,3,&b)==-EINVAL);
    dev.dma_mask=NULL;assert(hi_mmz_dma_alloc(&dev,1,0,&b)==-EINVAL);dev.dma_mask=&mask;
    for(mode=1;mode<=7;mode++){assert(hi_mmz_dma_alloc(&dev,8192,0,&b)<0 && !b);balanced();}
    mode=0;
    phys=0;assert(hi_mmz_dma_alloc(&dev,1,0,&b)==-ERANGE);balanced();
    phys=1ULL<<32;assert(hi_mmz_dma_alloc(&dev,1,0,&b)==-ERANGE);balanced();
    phys=0xfffff000;assert(hi_mmz_dma_alloc(&dev,8192,0,&b)==-ERANGE);balanced();
    phys=0x2100;assert(hi_mmz_dma_alloc(&dev,1,4096,&b)==-EINVAL);balanced();
    phys=0x2000;dma=0xfffff000;assert(hi_mmz_dma_alloc(&dev,8192,0,&b)==-ERANGE);balanced();
    dma=1ULL<<32;assert(hi_mmz_dma_alloc(&dev,1,0,&b)==-ERANGE);balanced();dma=0x8000;
    assert(!hi_mmz_dma_alloc(&dev,5000,0,&b));
    assert(b->phys==0x2000 && b->dma==0x8000 && b->size==8192);
    for(size_t i=0;i<b->size;i++)assert(!((unsigned char *)b->cpu)[i]);
    v=(struct vm_area_struct){.vm_start=4096,.vm_end=8192,.vm_flags=VM_SHARED|VM_MAYEXEC};
    clone=v;clone.vm_flags|=VM_EXEC;assert(hi_mmz_dma_mmap(b,&clone)==-EACCES);
    clone=v;clone.vm_flags=0;assert(hi_mmz_dma_mmap(b,&clone)==-EINVAL);
    clone=v;clone.vm_pgoff=2;assert(hi_mmz_dma_mmap(b,&clone)==-EINVAL);
    clone=v;clone.vm_end=16384;assert(hi_mmz_dma_mmap(b,&clone)==-EINVAL);
    clone=v;clone.vm_private_data=b;assert(hi_mmz_dma_mmap(b,&clone)==-EINVAL);
    mode=8;assert(hi_mmz_dma_mmap(b,&v)==-EOPNOTSUPP && b->ref.count==1);
    mode=9;assert(hi_mmz_dma_mmap(b,&v)==-EIO && b->ref.count==1);
    mode=0;v.vm_pgoff=1;assert(!hi_mmz_dma_mmap(b,&v));
    assert(b->ref.count==2 && !(v.vm_flags&VM_MAYEXEC));
    assert((v.vm_flags&(VM_DONTEXPAND|VM_DONTDUMP))==(VM_DONTEXPAND|VM_DONTDUMP));
    clone=v;clone.vm_ops->open(&clone);assert(b->ref.count==3);
    hi_mmz_dma_put(b);assert(dmas==1 && b->ref.count==2);
    v.vm_ops->close(&v);assert(dmas==1 && b->ref.count==1);
    clone.vm_ops->close(&clone);balanced();
    assert(mmap_calls==2);
    for(mode=1;mode<=2;mode++){assert(hi_mmz_dma_alloc_cached(&dev,8192,0,&b)<0 && !b);balanced();}
    mode=0;
    assert(hi_mmz_dma_alloc_cached(&dev,0,0,&b)==-EINVAL);balanced();
    assert(hi_mmz_dma_alloc_cached(&dev,SIZE_MAX,0,&b)==-EINVAL);balanced();
    assert(hi_mmz_dma_alloc_cached(&dev,4096,3,&b)==-EINVAL);balanced();
    phys=0;assert(hi_mmz_dma_alloc_cached(&dev,4096,0,&b)==-ERANGE);balanced();
    phys=0x2000;dma=1ULL<<32;
    assert(hi_mmz_dma_alloc_cached(&dev,4096,0,&b)==-ERANGE);balanced();dma=0x8000;
    phys=0xfffff000;
    assert(hi_mmz_dma_alloc_cached(&dev,8192,0,&b)==-ERANGE);balanced();
    phys=0x2100;assert(hi_mmz_dma_alloc_cached(&dev,4096,0,&b)==-EINVAL);balanced();
    phys=0x2000;assert(!hi_mmz_dma_alloc_cached(&dev,5000,0,&b));
    assert(b->stream && b->size==8192 && !b->table.sgl);
    for(size_t i=0;i<b->size;i++)assert(!((unsigned char *)b->cpu)[i]);
    assert(hi_mmz_stream_flush(b->stream,8193,0)==-EINVAL);
    assert(hi_mmz_stream_flush(b->stream,4096,4097)==-EINVAL);
    assert(!hi_mmz_stream_flush(b->stream,8192,0) && !sync_device_calls);
    assert(!hi_mmz_stream_flush(b->stream,64,128));
    assert(sync_device_calls==1 && sync_cpu_calls==1);
    v=(struct vm_area_struct){.vm_start=4096,.vm_end=8192,.vm_flags=VM_SHARED};
    assert(hi_mmz_dma_mmap(b,&v)==-EOPNOTSUPP);
    hi_mmz_dma_put(b);balanced();
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-mmz-dma-test-') as directory:
    source=Path(directory)/'test.c';binary=Path(directory)/'test'
    source.write_text(mock+h+c+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer','-no-pie',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: actual coherent/WB DMA backends allocation faults, address/SG checks, zeroing, mmap bounds/permissions and fork/close lifetime (ASan/UBSan)')
