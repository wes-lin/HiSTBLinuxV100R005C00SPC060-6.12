#!/usr/bin/env python3
"""Test the actual modern SYS query and MMZ pool accounting with fake DT/pools."""
from pathlib import Path
import subprocess
import tempfile
sdk = Path(__file__).resolve().parents[2]
sys = (sdk/'source/common/drv/sys/drv_sys_ext_k.c').read_text(encoding='latin1')
a = sys.index('HI_S32 HI_DRV_SYS_GetMemConfig(HI_SYS_MEM_CONFIG_S *config)')
sysfn = sys[a:sys.index('\n#else', a)]
mmz = (sdk/'source/common/drv/mmz/drv_media_mem.c').read_text(encoding='latin1')
a = mmz.index('int HI_DRV_MMZ_GetPoolSize(HI_U32 *size_mb)')
mmzfn = mmz[a:mmz.index('\nEXPORT_SYMBOL', a)]
mock = r'''
#include <assert.h>
#include <stdint.h>
#include <errno.h>
#include <stddef.h>
#include <string.h>
typedef uint64_t u64;
typedef uint32_t __be32;
typedef unsigned HI_U32;
typedef int HI_S32;
#define U64_MAX UINT64_MAX
#define U32_MAX UINT32_MAX
#define READ_ONCE(x) (x)
struct resource { u64 start, end; };
struct device_node { int enabled, count; struct resource ranges[3]; };
typedef struct { HI_U32 u32TotalSize, u32MMZSize; } HI_SYS_MEM_CONFIG_S;
static struct device_node nodes[3];
static int node_count, puts, translation_error;
#define for_each_node_by_type(node, type) for(node=nodes;node<nodes+node_count;node++)
static int of_device_is_available(struct device_node *n) { return n->enabled; }
static int of_n_addr_cells(struct device_node *n) { (void)n; return 2; }
static int of_n_size_cells(struct device_node *n) { (void)n; return 2; }
static int of_property_count_elems_of_size(struct device_node *n, const char *p, unsigned size)
{ (void)p; assert(size==16); return n->count; }
static int of_address_to_resource(struct device_node *n,int i,struct resource *r)
{ if(translation_error && i==1)return -EIO; if(i>=n->count)return -EINVAL; *r=n->ranges[i];return 0; }
static u64 resource_size(struct resource *r) { return r->end-r->start+1; }
static void of_node_put(struct device_node *n) { (void)n; puts++; }
typedef struct { int iommu; unsigned nbytes; } hil_mmz_t;
static hil_mmz_t pools[4];
static int pool_count, mmz_lock, mmz_list, init_done;
#define list_for_each_entry(zone, head, field) for(zone=pools;zone<pools+pool_count;zone++)
static void down(int *lock) { assert(!*lock); *lock=1; }
static void up(int *lock) { assert(*lock); *lock=0; }
'''
tests = r'''
static void memory(unsigned i,u64 size)
{ nodes[i]=(struct device_node){.enabled=1,.count=1,.ranges={{0,size-1}}}; }
int main(void)
{
    HI_SYS_MEM_CONFIG_S config={123,456};
    unsigned size=99;
    (void)mmz_list;
    assert(HI_DRV_MMZ_GetPoolSize(NULL)==-EINVAL);
    assert(HI_DRV_MMZ_GetPoolSize(&size)==-ENODEV && size==99 && !mmz_lock);
    assert(HI_DRV_SYS_GetMemConfig(NULL)==-EINVAL);
    assert(HI_DRV_SYS_GetMemConfig(&config)==-ENODEV);
    node_count=1; memory(0,1ULL<<30);
    assert(HI_DRV_SYS_GetMemConfig(&config)==-ENODEV);
    assert(config.u32TotalSize==123 && config.u32MMZSize==456);
    init_done=1;
    assert(!HI_DRV_SYS_GetMemConfig(&config));
    assert(config.u32TotalSize==1024 && config.u32MMZSize==0);
    pools[0]=(hil_mmz_t){0,64<<20};
    pools[1]=(hil_mmz_t){1,256<<20};
    pools[2]=(hil_mmz_t){0,2<<20}; pool_count=3;
    assert(!HI_DRV_SYS_GetMemConfig(&config));
    assert(config.u32TotalSize==1024 && config.u32MMZSize==66 && !mmz_lock);
    nodes[0].count=2;
    nodes[0].ranges[1]=(struct resource){1ULL<<32,(1ULL<<32)+(512ULL<<20)-1};
    assert(!HI_DRV_SYS_GetMemConfig(&config) && config.u32TotalSize==1536);
    translation_error=1;
    assert(HI_DRV_SYS_GetMemConfig(&config)==-EIO);
    translation_error=0;
    node_count=2; memory(1,128ULL<<20); nodes[1].enabled=0;
    assert(!HI_DRV_SYS_GetMemConfig(&config) && config.u32TotalSize==1536);
    nodes[1].enabled=1;
    assert(!HI_DRV_SYS_GetMemConfig(&config) && config.u32TotalSize==1664);
    node_count=1; memory(0,1ULL<<54);
    assert(HI_DRV_SYS_GetMemConfig(&config)==-EOVERFLOW);
    nodes[0].count=2;
    nodes[0].ranges[0]=(struct resource){0,(1ULL<<63)-1};
    nodes[0].ranges[1]=nodes[0].ranges[0];
    assert(HI_DRV_SYS_GetMemConfig(&config)==-EOVERFLOW && puts==2);
    assert(!mmz_lock);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-memory-test-') as directory:
    source=Path(directory)/'test.c';binary=Path(directory)/'test'
    source.write_text(mock+mmzfn+sysfn+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer','-no-pie',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: physical DDR ranges, MMZ initialization/errors, physical vs IOVA pools, MiB units and overflow (ASan/UBSan)')
