#!/usr/bin/env python3
"""Exercise real software AIP WB allocation and every allocation/map rollback."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]
text = (sdk / 'source/msp/drv/aiao/aiao_v1_1/ao/drv_ao.c').read_bytes().decode('latin1').replace('\r\n', '\n')
def function(signature):
    start = text.index(signature)
    brace = text.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end] + '\n'

code = function('static HI_S32 AOAllocCacheAipBuf(')
code += function('static HI_VOID AOReleaseCacheAipBuf(')
mock = r'''
#include <assert.h>
#include <stddef.h>
#define HI_S32 int
#define HI_VOID void
#define HI_SUCCESS 0
#define HI_FAILURE (-1)
#define HI_ERR_AO(...) ((void)0)
#define MMZ_OTHERS NULL
#define AO_TRACK_PCM_BUFSIZE_BYTE_MAX 4096
#define AO_TRACK_LBR_BUFSIZE_BYTE_MAX 8192
#define AO_TRACK_HBR_BUFSIZE_BYTE_MAX 16384
#define AIAO_BUFFER_ADDR_ALIGN 64
#define SND_AIP_TYPE_PCM 0
#define SND_AIP_TYPE_SPDIF_RAW 1
#define SND_AIP_TYPE_HDMI_RAW 2
#define SND_MODE_NONE 0
struct buffer {int allocated,mapped;};
typedef struct {int enSpdifPassthrough,enHdmiPassthrough;struct buffer stTrackRbfMmz[3];} SND_CARD_STATE_S;
static int fail_at,step,allocs,maps;
static int AO_MMZ_ALLOC_CACHED(const char *name,void *zone,unsigned size,unsigned align,struct buffer *b)
{(void)name;assert(!zone&&size&&align==64);if(++step==fail_at)return -12;
 assert(!b->allocated);b->allocated=1;allocs++;return 0;}
static int HI_DRV_MMZ_MapCache(struct buffer *b)
{assert(b->allocated&&!b->mapped);if(++step==fail_at)return -5;b->mapped=1;maps++;return 0;}
static void HI_DRV_MMZ_Unmap(struct buffer *b)
{assert(b->mapped&&maps>0);b->mapped=0;maps--;}
static void HI_DRV_MMZ_Release(struct buffer *b)
{assert(b->allocated&&!b->mapped&&allocs>0);b->allocated=0;allocs--;}
'''
tests = r'''
int main(void)
{
 SND_CARD_STATE_S card={.enSpdifPassthrough=1,.enHdmiPassthrough=1};
 for(fail_at=1;fail_at<=6;fail_at++) {
  step=0;assert(AOAllocCacheAipBuf(&card)<0&&!allocs&&!maps);
 }
 fail_at=0;step=0;
 assert(!AOAllocCacheAipBuf(&card)&&allocs==3&&maps==3);
 AOReleaseCacheAipBuf(&card);assert(!allocs&&!maps);
 card.enSpdifPassthrough=0;card.enHdmiPassthrough=0;step=0;
 assert(!AOAllocCacheAipBuf(&card)&&allocs==1&&maps==1);
 AOReleaseCacheAipBuf(&card);assert(!allocs&&!maps);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-audio-buffer-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: actual audio AIP WB buffers, all six allocation/map failures and conditional passthrough cleanup (ASan/UBSan)')
