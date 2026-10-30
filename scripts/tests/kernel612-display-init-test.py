#!/usr/bin/env python3
"""Fault-inject the actual cold DISP initialization sequence and cleanup."""
from pathlib import Path
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
s=(sdk/'source/msp/drv/vo/vdp_v4_0/drv_disp.c').read_text(encoding='latin1')
a=s.index('HI_S32 DRV_DISP_Init2(HI_VOID)\n{');b=s.index('\n}\n',a)+3
code=s[a:b]
mock=r'''
#include <assert.h>
#include <errno.h>
typedef int HI_S32;
#define HI_VOID void
#define HI_SUCCESS 0
#define HI_MEDIA_COLD_BOOT
#define HI_DRV_DISPLAY_0 0
#define HI_DRV_DISPLAY_1 1
static int g_DispCount,stage,failure,proc_count,display,opened[2];
static void atomic_set(int *n,int value) {*n=value;}
static int next(void) {return ++stage==failure?-EIO:0;}
static int DRV_DISP_ProcInit(void) {return next();}
static int DRV_DISP_ProcAdd(int d) {(void)d;int r=next();if(!r)proc_count++;return r;}
static void DRV_DISP_ProcDeInit(void) {proc_count=0;}
static int DISP_Init(void) {int r=next();if(!r)display=1;return r;}
static void DISP_DeInit(void) {assert(display);display=0;opened[0]=opened[1]=0;}
static int HI_DRV_DISP_Open(int d) {assert(display);int r=next();if(!r)opened[d]=1;return r;}
static void HI_DRV_DISP_Close(int d) {assert(opened[d]);opened[d]=0;}
'''
tests=r'''
int main(void)
{
 for(failure=1;failure<=6;failure++) {
  stage=proc_count=display=opened[0]=opened[1]=0;
  assert(DRV_DISP_Init2()==-EIO);
  assert(!g_DispCount && !proc_count && !display && !opened[0] && !opened[1]);
 }
 failure=0;stage=0;
 assert(!DRV_DISP_Init2());
 assert(g_DispCount==1 && proc_count==2 && display && opened[0] && opened[1]);
 DISP_DeInit();DRV_DISP_ProcDeInit();
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-display-init-test-') as d:
    path=Path(d)/'test.c';binary=Path(d)/'test';path.write_text(mock+code+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-no-pie',str(path),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: actual cold display initialization propagates six injected failures and unwinds resources (ASan/UBSan)')
