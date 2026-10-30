#!/usr/bin/env python3
"""Exercise the actual DMA-BUF exporter together with the DMA backend."""
from pathlib import Path
import ast
import re
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
tree=ast.parse((sdk/'scripts/tests/kernel612-mmz-dma-test.py').read_text())
mock=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='mock' for t in n.targets))
mock=mock.replace('unsigned length;','unsigned length, offset;').replace('{phys,n/2}','{.phys=phys,.length=n/2}').replace('{phys+n/2,n/2}','{.phys=phys+n/2,.length=n/2}')
extra=r'''
#include <fcntl.h>
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define MODULE_IMPORT_NS(n)
#define DMA_ATTR_SKIP_CPU_SYNC 32UL
struct dma_buf;
struct dma_buf_attachment { struct device *dev; struct dma_buf *dmabuf; };
struct iosys_map {void *vaddr;};
struct dma_buf_ops {
 struct sg_table *(*map_dma_buf)(struct dma_buf_attachment *,enum dma_data_direction);
 void (*unmap_dma_buf)(struct dma_buf_attachment *,struct sg_table *,enum dma_data_direction);
 int (*vmap)(struct dma_buf *,struct iosys_map *);
 int (*mmap)(struct dma_buf *,struct vm_area_struct *);
 void (*release)(struct dma_buf *);
};
struct dma_buf {void *priv; const struct dma_buf_ops *ops; size_t size;};
struct dma_buf_export_info {void *priv; const struct dma_buf_ops *ops; size_t size; unsigned flags;};
#define DEFINE_DMA_BUF_EXPORT_INFO(n) struct dma_buf_export_info n={0}
static int dbufs,imports;
static int sg_alloc_table(struct sg_table *s,unsigned n,int g)
{(void)g;if(mode==10)return -ENOMEM;s->sgl=calloc(n,sizeof(*s->sgl));assert(s->sgl);s->orig_nents=n;tables++;return 0;}
#define sg_next(s) ((s)+1)
#define sg_page(s) (&(s)->phys)
static void sg_set_page(struct scatterlist *s,uint64_t *p,unsigned len,unsigned offset)
{s->phys=*p;s->length=len;s->offset=offset;}
static int dma_map_sgtable(struct device *d,struct sg_table *s,enum dma_data_direction dir,unsigned long attrs)
{(void)d;(void)s;assert(dir!=DMA_NONE && attrs==DMA_ATTR_SKIP_CPU_SYNC);if(mode==11)return -EIO;imports++;return 0;}
static void dma_unmap_sgtable(struct device *d,struct sg_table *s,enum dma_data_direction dir,unsigned long attrs)
{(void)d;(void)s;assert(dir!=DMA_NONE && attrs==DMA_ATTR_SKIP_CPU_SYNC && imports>0);imports--;}
static void iosys_map_set_vaddr(struct iosys_map *m,void *p) {m->vaddr=p;}
static struct dma_buf *dma_buf_export(struct dma_buf_export_info *i)
{if(mode==12)return ERR_PTR(-ENFILE);struct dma_buf *b=malloc(sizeof(*b));assert(b);*b=(struct dma_buf){i->priv,i->ops,i->size};dbufs++;return b;}
static void dma_buf_put(struct dma_buf *b) {assert(dbufs>0);dbufs--;b->ops->release(b);free(b);}
'''
files=[sdk/'source/common/drv/mmz/modern'/n for n in ['mmz_stream.h','mmz_dma.h','mmz_stream.c','mmz_dma.c','mmz_dmabuf.c']]
code='\n'.join(re.sub(r'^#include .*\n','',p.read_text(),flags=re.M) for p in files)
tests=r'''
int main(void)
{
 uint64_t mask=U32_MAX;
 struct device source={&mask,U32_MAX,NULL},consumer={&mask,U32_MAX,NULL};
 struct hi_mmz_dma_buffer *buffer;
 struct dma_buf *dbuf;
 struct sg_table *a,*b;
 struct dma_buf_attachment attach;
 struct iosys_map map;
 assert(!hi_mmz_dma_alloc(&source,8192,0,&buffer));
 assert(IS_ERR(hi_mmz_dma_export(NULL,O_RDWR)));
 assert(IS_ERR(hi_mmz_dma_export(buffer,O_ACCMODE)));
 assert(IS_ERR(hi_mmz_dma_export(buffer,O_RDWR|O_CREAT)));
 mode=12;assert(PTR_ERR(hi_mmz_dma_export(buffer,O_RDWR))==-ENFILE && buffer->ref.count==1);
 mode=0;dbuf=hi_mmz_dma_export(buffer,O_RDWR|O_CLOEXEC);assert(!IS_ERR(dbuf) && dbuf->size==8192 && buffer->ref.count==2);
 attach=(struct dma_buf_attachment){&consumer,dbuf};
 assert(PTR_ERR(dbuf->ops->map_dma_buf(&attach,DMA_NONE))==-EINVAL);
 mode=1;assert(PTR_ERR(dbuf->ops->map_dma_buf(&attach,DMA_TO_DEVICE))==-ENOMEM);
 mode=10;assert(PTR_ERR(dbuf->ops->map_dma_buf(&attach,DMA_TO_DEVICE))==-ENOMEM);
 mode=11;assert(PTR_ERR(dbuf->ops->map_dma_buf(&attach,DMA_TO_DEVICE))==-EIO);
 assert(tables==1 && objects==1 && imports==0);
 mode=0;a=dbuf->ops->map_dma_buf(&attach,DMA_TO_DEVICE);assert(!IS_ERR(a));
 b=dbuf->ops->map_dma_buf(&attach,DMA_FROM_DEVICE);assert(!IS_ERR(b));
 assert(a!=b && a->sgl!=b->sgl && a->sgl!=buffer->table.sgl && b->sgl!=buffer->table.sgl);
 assert(a->sgl[0].phys==buffer->phys && a->sgl[1].length==4096 && imports==2);
 a->sgl[0].length=123;assert(b->sgl[0].length==4096 && buffer->table.sgl[0].length==4096);
 a->sgl[0].length=4096;
 assert(!dbuf->ops->vmap(dbuf,&map) && map.vaddr==buffer->cpu);
 hi_mmz_dma_put(buffer);assert(dmas==1);
 dbuf->ops->unmap_dma_buf(&attach,a,DMA_TO_DEVICE);
 dbuf->ops->unmap_dma_buf(&attach,b,DMA_FROM_DEVICE);
 dma_buf_put(dbuf);
 assert(!dbufs && !imports && !dmas && !tables && !objects && !devices);
 assert(!hi_mmz_dma_alloc_cached(&source,8192,0,&buffer));
 assert(PTR_ERR(hi_mmz_dma_export(buffer,O_RDWR))==-EOPNOTSUPP);
 hi_mmz_dma_put(buffer);
 assert(!dbufs && !dmas && !objects && !devices);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-dmabuf-test-') as directory:
    source=Path(directory)/'test.c';binary=Path(directory)/'test'
    source.write_text(mock+extra+code+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer','-no-pie',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: actual DMA-BUF export faults, independent importer SG maps, cleanup, vmap and exporter lifetime (ASan/UBSan)')
