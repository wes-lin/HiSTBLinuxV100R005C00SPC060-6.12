#!/usr/bin/env python3
"""Exercise actual VFMW/PMV allocation bridges and cached-map rollback."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]

def function(path, signature):
    text = (sdk / path).read_bytes().decode('latin1').replace('\r\n', '\n')
    start = text.index(signature)
    brace = text.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end] + '\n'

code = function('source/msp/drv/vfmw/vfmw_v5.0/platform/osal/linux_kernel/vfmw_linux_kernel_osal.c',
                'SINT32 KernelMemMalloc(')
code += function('source/msp/drv/vdec/vdec_v2.0/drv_vdec_buf_mng.c', 'HI_S32 HI_DRV_VDEC_AllocPmv(')
mock = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define HI_MEDIA_PHYSICAL 1
#define HI_S32 int
#define SINT32 int
#define HI_U32 unsigned
#define UINT32 unsigned
#define UINT8 unsigned char
#define HI_SUCCESS 0
#define HI_FAILURE (-1)
#define PTR_UINT64(p) ((uint64_t)(uintptr_t)(p))
typedef struct { unsigned char *pu8StartVirAddr; unsigned u32StartPhyAddr,u32Size; } MMZ_BUFFER_S;
typedef MMZ_BUFFER_S VDEC_BUFFER_S;
typedef struct { unsigned PhyAddr; uint64_t VirAddr; int Length; } MEM_DESC_S;
static int mode,allocations,cached,normal_allocs,cached_allocs;
static unsigned char memory[8192];
static int alloc(unsigned size,MMZ_BUFFER_S *out,int wb)
{ if(mode==1)return -12;assert(!allocations);allocations++;cached=wb;
 *out=(MMZ_BUFFER_S){NULL,0x2000,size};return 0; }
static int HI_DRV_MMZ_Alloc(const void *name,void *zone,unsigned size,unsigned align,MMZ_BUFFER_S *out)
{(void)name;(void)zone;(void)align;normal_allocs++;return alloc(size,out,0);}
static int HI_DRV_MMZ_AllocCached(const void *name,void *zone,unsigned size,unsigned align,MMZ_BUFFER_S *out)
{(void)name;(void)zone;(void)align;cached_allocs++;return alloc(size,out,1);}
static int HI_DRV_MMZ_MapCache(MMZ_BUFFER_S *b)
{assert(cached && allocations==1);if(mode==2)return -5;b->pu8StartVirAddr=memory;return 0;}
static int HI_DRV_MMZ_Map(MMZ_BUFFER_S *b)
{assert(!cached && allocations==1);if(mode==2)return -5;b->pu8StartVirAddr=memory;return 0;}
static void HI_DRV_MMZ_Release(MMZ_BUFFER_S *b)
{assert(allocations==1 && b->u32StartPhyAddr==0x2000);allocations--;}
'''
tests = r'''
int main(void)
{
 VDEC_BUFFER_S pmv;
 MEM_DESC_S desc;
 for(mode=1;mode<=2;mode++) {
  memset(&pmv,0xa5,sizeof(pmv));
  assert(HI_DRV_VDEC_AllocPmv(4096,&pmv)<0 && !allocations);
  assert(!pmv.pu8StartVirAddr && !pmv.u32StartPhyAddr && !pmv.u32Size);
  for(unsigned wb=0;wb<2;wb++) {
   memset(&desc,0xa5,sizeof(desc));
   assert(KernelMemMalloc((UINT8 *)"test",4096,0,wb,&desc)<0 && !allocations);
   assert(!desc.PhyAddr && !desc.VirAddr && !desc.Length);
  }
 }
 mode=0;
 assert(!HI_DRV_VDEC_AllocPmv(4096,&pmv) && cached && allocations==1);
 assert(pmv.pu8StartVirAddr==memory && pmv.u32StartPhyAddr==0x2000 && pmv.u32Size==4096);
 HI_DRV_MMZ_Release(&pmv);
 for(unsigned wb=0;wb<2;wb++) {
  assert(!KernelMemMalloc((UINT8 *)"test",4096,0,wb,&desc) && cached==(int)wb);
  assert(desc.PhyAddr==0x2000 && desc.VirAddr==(uintptr_t)memory && desc.Length==4096);
  MMZ_BUFFER_S b={memory,desc.PhyAddr,desc.Length};HI_DRV_MMZ_Release(&b);
 }
 assert(normal_allocs==3 && cached_allocs==6 && !allocations);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-video-alloc-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: actual VFMW/PMV cached-vs-coherent selection and allocation/map rollback (ASan/UBSan)')
