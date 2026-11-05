#!/usr/bin/env python3
"""A closing auxiliary plane must not remove the live G0 diagnostics."""
from pathlib import Path
import subprocess
import tempfile
sdk = Path(__file__).resolve().parents[2]
source = (sdk / 'source/msp/drv/hifb/src/drv_hifb_proc.c').read_text(encoding='latin1')
start = source.index('HI_VOID DRV_HIFB_DestoryProc(HI_U32 LayerID)\n{')
end = source.index('\n}\n', start) + 3
mock = r'''
#include <assert.h>
#include <stddef.h>
typedef void HI_VOID;
typedef unsigned HI_U32;
#define KERNEL_VERSION(a,b,c) (((a)<<16)|((b)<<8)|(c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6,12,0)
#define HIFB_LAYER_HD_0 0
#define HIFB_CHECK_LAYERID_SUPPORT_UNRETURN(id) do {if ((id)>=8)return;} while(0)
#define HIFB_CHECK_NULLPOINTER_UNRETURN(p) do {if (!(p))return;} while(0)
typedef struct {struct {HI_U32 WbcLayerID;} stProcInfo;} HIFB_PAR_S;
struct fb_info {void *par;};
static struct {struct fb_info *pstInfo;} s_stLayer[8];
static unsigned removed[8],count;
static void HIFB_DestoryProc(unsigned id) {removed[count++]=id;}
'''
test = r'''
int main(void) {
 HIFB_PAR_S p[8]={0};struct fb_info f[8];
 for(unsigned i=0;i<8;i++){f[i].par=&p[i];s_stLayer[i].pstInfo=&f[i];}
 DRV_HIFB_DestoryProc(1);assert(count==1&&removed[0]==1);
 count=0;DRV_HIFB_DestoryProc(0);assert(count==1&&removed[0]==0);
 count=0;p[0].stProcInfo.WbcLayerID=4;DRV_HIFB_DestoryProc(0);
 assert(count==2&&removed[0]==0&&removed[1]==4);
 count=0;DRV_HIFB_DestoryProc(99);assert(count==0);
 return 0;
}
'''
with tempfile.TemporaryDirectory() as temporary:
    folder=Path(temporary);path=folder/'proc-owner.c';binary=folder/'proc-owner'
    path.write_text(mock+source[start:end]+test)
    subprocess.run(['cc','-Wall','-Wextra','-Werror',str(path),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: G1 close preserves G0; G0 and configured WBC cleanup remain valid')
