#!/usr/bin/env python3
"""Run the actual 6.12 VDEC metadata importer with injected DMA-BUF faults."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]
text = (sdk / 'source/msp/drv/vdec/vdec_v2.0/drv_vdec_intf_k.c').read_bytes().decode('latin1')
start = text.index('static HI_S32 VDEC_DRV_ION_Mmap(VDEC_ION_BUF_S *pIonBuf)')
code = text[start:text.index('\n#else', start)]
mock = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#define HI_S32 int
#define HI_VOID void
#define HI_U8 unsigned char
#define HI_NULL NULL
#define HI_FAILURE (-1)
#define HI_SUCCESS 0
#define DMA_BIDIRECTIONAL 0
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
struct iosys_map { void *vaddr; bool is_iomem; };
typedef struct { unsigned BufFd; unsigned char *pu8StartVirAddr, *pu8DmaBuf;
 unsigned u32Offset, u32MapSize; struct iosys_map map; } VDEC_ION_BUF_S;
struct dma_buf { size_t size; };
static struct dma_buf buffer = {8192};
static unsigned char memory[8192];
static int mode, refs, access, maps;
static struct dma_buf *dma_buf_get(unsigned fd)
{ assert(fd == 4); if (mode == 1) return (void *)(intptr_t)-9; refs++; return &buffer; }
static void dma_buf_put(struct dma_buf *b) { assert(b == &buffer && refs > 0); refs--; }
static int dma_buf_begin_cpu_access(struct dma_buf *b, int dir)
{ assert(b == &buffer && dir == 0); if (mode == 2) return -5; access++; return 0; }
static void dma_buf_end_cpu_access(struct dma_buf *b, int dir)
{ assert(b == &buffer && dir == 0 && access > 0); access--; }
static int dma_buf_vmap_unlocked(struct dma_buf *b, struct iosys_map *map)
{ assert(b == &buffer && access); if (mode == 3) return -12;
 *map = (struct iosys_map){mode == 5 ? NULL : memory, mode == 4}; maps++; return 0; }
static void dma_buf_vunmap_unlocked(struct dma_buf *b, struct iosys_map *map)
{ assert(b == &buffer && maps > 0); (void)map; maps--; }
static bool iosys_map_is_null(struct iosys_map *m) { return !m->vaddr; }
static void iosys_map_clear(struct iosys_map *m) { *m = (struct iosys_map){0}; }
'''
tests = r'''
int main(void)
{
 VDEC_ION_BUF_S v = {.BufFd=4, .u32Offset=4096, .u32MapSize=4096};
 assert(VDEC_DRV_ION_Mmap(NULL) == HI_FAILURE);
 VDEC_DRV_ION_Unmap(NULL);
 for (mode=1; mode<=5; mode++) {
  assert(VDEC_DRV_ION_Mmap(&v) == HI_FAILURE);
  assert(!refs && !access && !maps && !v.pu8DmaBuf && !v.pu8StartVirAddr);
 }
 mode=0;
 v.u32Offset=8193; assert(VDEC_DRV_ION_Mmap(&v) == HI_FAILURE);
 v.u32Offset=8192; v.u32MapSize=1; assert(VDEC_DRV_ION_Mmap(&v) == HI_FAILURE);
 v.u32Offset=UINT32_MAX; v.u32MapSize=UINT32_MAX;
 assert(VDEC_DRV_ION_Mmap(&v) == HI_FAILURE && !refs && !access && !maps);
 v.u32Offset=4096; v.u32MapSize=4096;
 assert(VDEC_DRV_ION_Mmap(&v) == HI_SUCCESS);
 assert(v.pu8StartVirAddr == memory && refs == 1 && access == 1 && maps == 1);
 assert(VDEC_DRV_ION_Mmap(&v) == HI_FAILURE && refs == 1);
 v.pu8StartVirAddr[v.u32Offset] = 42; assert(memory[4096] == 42);
 VDEC_DRV_ION_Unmap(&v);
 assert(!refs && !access && !maps && !v.pu8DmaBuf && !v.pu8StartVirAddr && !v.map.vaddr);
 VDEC_DRV_ION_Unmap(&v);
 assert(!refs && !access && !maps);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-vdec-dmabuf-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: VDEC metadata DMA-BUF errors, bounds, vmap, CPU access and reference cleanup (ASan/UBSan)')
