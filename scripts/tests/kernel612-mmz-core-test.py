#!/usr/bin/env python3
"""Run the actual pool bookkeeping and allocator against owner/lifetime cases."""
from pathlib import Path
import ast
import re
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
tree=ast.parse((sdk/'scripts/tests/kernel612-mmz-dma-test.py').read_text())
mock=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='mock' for t in n.targets))
extra=r'''
#include <limits.h>
#include <stdio.h>
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
typedef uint32_t u32;
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define EXPORT_SYMBOL(n)
#define lockdep_assert_held(m) assert((m)->held)
struct rwlock {int held;};
#define DEFINE_RWLOCK(n) struct rwlock n={0}
#define write_lock_irqsave(l,f) do {(f)=0;assert(!(l)->held);(l)->held=1;}while(0)
#define write_unlock_irqrestore(l,f) do {(void)(f);assert((l)->held);(l)->held=0;}while(0)
#define read_lock_irqsave(l,f) write_lock_irqsave(l,f)
#define read_unlock_irqrestore(l,f) write_unlock_irqrestore(l,f)
struct mutex {int held;};
#define DEFINE_MUTEX(n) struct mutex n={0}
static void mutex_lock(struct mutex *m) {assert(!m->held);m->held=1;}
static void mutex_unlock(struct mutex *m) {assert(m->held);m->held=0;}
struct list_head {struct list_head *next,*prev;};
#define LIST_HEAD(n) struct list_head n={&n,&n}
static void list_add_tail(struct list_head *n,struct list_head *h)
{n->prev=h->prev;n->next=h;h->prev->next=n;h->prev=n;}
static void list_del(struct list_head *n) {n->prev->next=n->next;n->next->prev=n->prev;}
#define list_for_each_entry(pos,h,m) for(struct list_head *iter=(h)->next;iter!=(h) && ((pos)=container_of(iter,__typeof__(*(pos)),m),1);iter=iter->next)
#define list_for_each_entry_safe(pos,n,h,m) for(struct list_head *iter=(h)->next,*following=iter->next;iter!=(h) && ((pos)=container_of(iter,__typeof__(*(pos)),m),(n)=following==(h)?NULL:container_of(following,__typeof__(*(pos)),m),(void)(n),1);iter=following,following=iter->next)
static int strscpy(char *d,const char *s,size_t n) {size_t l=strlen(s);memcpy(d,s,l<n?l:n-1);d[l<n?l:n-1]=0;return l<n?(int)l:-E2BIG;}
typedef unsigned HI_U32;
typedef int HI_S32;
typedef struct { HI_U32 u32StartPhyAddr, u32Size; unsigned char *pu8StartVirAddr; } MMZ_BUFFER_S;
int HI_DRV_MMZ_GetPoolSize(HI_U32 *size);
int HI_DRV_MMZ_Init(void);
void HI_DRV_MMZ_Exit(void);
'''
files=[sdk/'source/common/drv/mmz/modern'/n for n in ['mmz_stream.h','mmz_dma.h','mmz_stream.c','mmz_dma.c']]
code='\n'.join(re.sub(r'^#include .*\n','',p.read_text(),flags=re.M) for p in files)
core=(sdk/'source/common/drv/mmz/modern/mmz_core.c').read_text()
core=core[core.index('struct hi_mmz_block {'):core.index('static int hi_mmz_pool_probe')]
kapi=(sdk/'source/common/drv/mmz/modern/mmz_kapi.c').read_text()
for name in ['HI_DRV_MMZ_Alloc', 'HI_DRV_MMZ_AllocCached']:
    core+='\n'+kapi[kapi.index('HI_S32 '+name+'('):kapi.index('EXPORT_SYMBOL('+name+');')]
tests=r'''
static void balanced(void) {assert(!objects && !devices && !dmas && !tables && !pool_lock.held);assert(blocks.next==&blocks);}
int main(void)
{
 uint64_t mask=U32_MAX;
 struct module module={0};
 struct device_driver driver={&module};
 struct device dev={&mask,U32_MAX,&driver};
 struct hi_mmz_dma_buffer *buffer,*lookup;
 int owner_a,owner_b;
 void *cpu=NULL;
 u32 address;
 HI_U32 mb=999;
 assert(HI_DRV_MMZ_Init()==-ENODEV);
 assert(HI_DRV_MMZ_GetPoolSize(&mb)==-ENODEV && mb==999);
 assert(hi_mmz_core_alloc(&owner_a,"a",NULL,4096,0,&buffer)==-ENODEV);
 balanced();pool_device=&dev;pool_base=0x2000;pool_size=128UL<<20;pool_name="ddr";
 assert(!HI_DRV_MMZ_GetPoolSize(&mb) && mb==128);
 assert(hi_mmz_core_alloc(&owner_a,"a","iommu",4096,0,&buffer)==-EOPNOTSUPP);
 assert(hi_mmz_core_alloc(&owner_a,"a","unknown",4096,0,&buffer)==-ENOENT);balanced();
 phys=pool_base+pool_size;
 assert(hi_mmz_core_alloc(&owner_a,"a",NULL,4096,0,&buffer)==-ENOSPC);balanced();assert(!module.refs);phys=pool_base;
 assert(!hi_mmz_core_alloc(&owner_a,"a","ddr",8192,0,&buffer));
 assert(buffer->ref.count==2 && module.refs==1);
 assert(PTR_ERR(hi_mmz_core_lookup(phys,&owner_b,true))==-ENOENT);
 lookup=hi_mmz_core_lookup(phys+64,&owner_a,true);assert(!IS_ERR(lookup) && lookup==buffer);hi_mmz_dma_put(lookup);
 assert(hi_mmz_core_free(phys,&owner_b,true)==-ENOENT);
 assert(hi_mmz_core_free(phys+64,&owner_a,true)==-ENOENT);
 assert(hi_mmz_core_map(phys+64,8192,&cpu,true)<0);
 assert(!hi_mmz_core_map(phys+64,4096,&cpu,true) && cpu==(char *)buffer->cpu+64);
 assert(!hi_mmz_core_phys(cpu,&address) && address==phys+64);
 hi_mmz_dma_put(buffer);
 assert(!hi_mmz_core_free(phys,&owner_a,true) && dmas==1);
 assert(!hi_mmz_core_phys(cpu,&address) && address==phys+64);
 assert(IS_ERR(hi_mmz_core_lookup(phys,&owner_a,true)));
 assert(!hi_mmz_core_map(phys+64,4096,&cpu,false) && !cpu);balanced();assert(!module.refs);
 assert(!hi_mmz_core_alloc(&owner_a,"pinned",NULL,4096,0,&buffer));hi_mmz_dma_put(buffer);
 assert(!hi_mmz_core_pin(phys,true));hi_mmz_core_close(&owner_a);assert(dmas==1);
 assert(hi_mmz_core_pin(phys,true)<0);
 assert(!hi_mmz_core_pin(phys,false));balanced();assert(!module.refs);
 assert(!hi_mmz_core_alloc(&owner_a,"owner-a",NULL,4096,0,&buffer));hi_mmz_dma_put(buffer);
 phys+=8192;
 assert(!hi_mmz_core_alloc(&owner_b,"owner-b",NULL,4096,0,&buffer));hi_mmz_dma_put(buffer);
 hi_mmz_core_close(&owner_a);assert(dmas==1);
 lookup=hi_mmz_core_lookup(phys,&owner_b,true);assert(!IS_ERR(lookup));hi_mmz_dma_put(lookup);
 hi_mmz_core_close(&owner_b);balanced();assert(!module.refs);
 { MMZ_BUFFER_S sdkbuf;
   const unsigned requested=0x30420;
   assert(!HI_DRV_MMZ_Alloc("logical-size",NULL,requested,0,&sdkbuf));
   assert(sdkbuf.u32Size==requested);
   lookup=hi_mmz_core_lookup(sdkbuf.u32StartPhyAddr,NULL,false);
   assert(!IS_ERR(lookup) && lookup->size==PAGE_ALIGN(requested));
   hi_mmz_dma_put(lookup);
   assert(!hi_mmz_core_free(sdkbuf.u32StartPhyAddr,NULL,false));
   balanced();assert(!module.refs);
   assert(!HI_DRV_MMZ_AllocCached("logical-wb",NULL,requested,0,&sdkbuf));
   assert(sdkbuf.u32Size==requested);
   lookup=hi_mmz_core_lookup(sdkbuf.u32StartPhyAddr,NULL,false);
   assert(!IS_ERR(lookup) && lookup->stream && lookup->size==PAGE_ALIGN(requested));
   hi_mmz_dma_put(lookup);
   assert(!hi_mmz_core_free(sdkbuf.u32StartPhyAddr,NULL,false));
   balanced();assert(!module.refs);
 }
 assert(!hi_mmz_core_alloc_cached(&owner_a,"cached",NULL,8192,0,&buffer));
 assert(buffer->stream && module.refs==1);
 assert(hi_mmz_core_map(phys,4096,&cpu,true)==-EOPNOTSUPP);
 assert(!hi_mmz_core_map_cached(phys+64,128,&cpu));
 assert(cpu==(char *)buffer->cpu+64);
 { void *borrowed=NULL;
   pool_lock.held=1;
   assert(!hi_mmz_core_cpu(phys+64,&borrowed) && borrowed==cpu);
   assert(!hi_mmz_core_cpu_range(phys+64,128,&borrowed) && borrowed==cpu);
   assert(hi_mmz_core_cpu_range(phys+64,8192,&borrowed)==-EINVAL && !borrowed);
   assert(!hi_mmz_core_phys(cpu,&address) && address==phys+64);
   pool_lock.held=0;
 }

 assert(hi_mmz_core_flush(phys+64,(char *)cpu+1,128)==-EINVAL);
 assert(hi_mmz_core_flush(phys+64,cpu,8192)==-EINVAL);
 /* Cache sync must not acquire the sleeping pool mutex. */
 pool_lock.held=1;
 assert(!hi_mmz_core_flush(phys+64,cpu,128));
 pool_lock.held=0;
 assert(sync_device_calls==1 && sync_cpu_calls==1 && !sync_lock.held);
 hi_mmz_dma_put(buffer);
 assert(!hi_mmz_core_free(phys,&owner_a,true) && dmas==1);
 assert(!hi_mmz_core_flush(phys+64,cpu,128));
 assert(!hi_mmz_core_map(phys+64,128,&cpu,false));balanced();assert(!module.refs);
 assert(hi_mmz_core_flush(phys,NULL,1)==-ENOENT);
 { void *borrowed=(void *)1; assert(hi_mmz_core_cpu(phys,&borrowed)==-ENOENT && !borrowed); }
 phys=pool_base+pool_size;
 assert(hi_mmz_core_alloc_cached(&owner_a,"outside",NULL,4096,0,&buffer)==-ENOSPC);
 balanced();assert(!module.refs);phys=pool_base;
 assert(!hi_mmz_core_alloc(&owner_a,"coherent",NULL,4096,0,&buffer));
 assert(hi_mmz_core_map_cached(phys,4096,&cpu)==-EOPNOTSUPP);
 assert(!hi_mmz_core_flush(phys,buffer->cpu,4096));
 assert(sync_device_calls==2 && sync_cpu_calls==2);
 hi_mmz_dma_put(buffer);hi_mmz_core_close(&owner_a);balanced();assert(!module.refs);
 /* Privileged legacy mapping permits only driver-owned or own-session data. */
 assert(!hi_mmz_core_alloc(NULL,"driver-shared",NULL,4096,0,&buffer));
 hi_mmz_dma_put(buffer);
 assert(IS_ERR(hi_mmz_core_lookup_user(phys,&owner_a,false)));
 assert(IS_ERR(hi_mmz_core_lookup_user(phys,NULL,true)));
 lookup=hi_mmz_core_lookup_user(phys+128,&owner_a,true);
 assert(!IS_ERR(lookup));hi_mmz_dma_put(lookup);
 assert(IS_ERR(hi_mmz_core_lookup_user(phys+4096,&owner_a,true)));
 assert(hi_mmz_core_free(phys,&owner_a,true)==-ENOENT);
 assert(!hi_mmz_core_free(phys,NULL,false));
 assert(IS_ERR(hi_mmz_core_lookup_user(phys,&owner_a,true)));
 balanced();assert(!module.refs);
 assert(!hi_mmz_core_alloc(&owner_b,"other-user",NULL,4096,0,&buffer));
 hi_mmz_dma_put(buffer);
 assert(IS_ERR(hi_mmz_core_lookup_user(phys,&owner_a,false)));
 assert(IS_ERR(hi_mmz_core_lookup_user(phys,&owner_a,true)));
 lookup=hi_mmz_core_lookup_user(phys,&owner_b,false);
 assert(!IS_ERR(lookup));hi_mmz_dma_put(lookup);
 hi_mmz_core_close(&owner_b);balanced();assert(!module.refs);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-mmz-core-test-') as directory:
    source=Path(directory)/'test.c';binary=Path(directory)/'test'
    source.write_text(mock+extra+code+core+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer','-no-pie',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: actual MMZ pool ownership, range limits, deferred free/maps/pins, session close and provider module lifetime (ASan/UBSan)')
