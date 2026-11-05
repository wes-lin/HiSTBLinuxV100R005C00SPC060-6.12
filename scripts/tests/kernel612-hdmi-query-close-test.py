#!/usr/bin/env python3
"""Exercise the actual HDMI file release path with live kernel ownership."""
from pathlib import Path
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
source=(sdk/'source/msp/drv/hdmi/hdmi_2_0/drv_hdmi_intf.c').read_text()
a=source.index('static HI_S32 HdmiFileClose(struct inode *inode, struct file *filp)\n{')
b=source.index('\n}\n',a)+3
mock=r'''
#include <assert.h>
#include <stddef.h>
typedef int HI_S32;typedef unsigned HI_U32;
#define HI_NULL NULL
#define HI_SUCCESS 0
#define HI_TRUE 1
#define HDMI_DEVICE_ID_BUTT 1
#define HDMI_RUN_STATE_OPEN 1
#define HDMI_RUN_STATE_START 2
#define KERNEL_VERSION(a,b,c) (((a)<<16)|((b)<<8)|(c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6,12,0)
#define HDMI_INFO(...) do{}while(0)
#define HDMI_ERR(...) do{}while(0)
#define HDMI_MUTEX_LOCK(m) do{assert(!(m));(m)++;}while(0)
#define HDMI_MUTEX_UNLOCK(m) do{assert((m)==1);(m)--;}while(0)
struct inode{int n;};struct file{int n;};
typedef struct {unsigned u32KernelCnt,u32UserCnt,enRunState;} HDMI_DEVICE_S;
static HDMI_DEVICE_S device;
static int s_HdmiCount,s_HdmiMutex,released,closed;
static int atomic_dec_and_test(int *v){return --*v==0;}
static HDMI_DEVICE_S *GetHdmiDevice(unsigned id){assert(id==0);return &device;}
static void HdmiRelease(HDMI_DEVICE_S *p){assert(s_HdmiMutex);released++;p->enRunState&=~HDMI_RUN_STATE_START;}
static void DRV_HDMI_Close(HDMI_DEVICE_S *p,int user){assert(user);closed++;if(p->u32UserCnt)p->u32UserCnt--;}
static void reset(unsigned kernel,unsigned users,int files){
 device=(HDMI_DEVICE_S){kernel,users,HDMI_RUN_STATE_OPEN|HDMI_RUN_STATE_START};
 s_HdmiCount=files;s_HdmiMutex=released=closed=0;
}
'''
test=r'''
int main(void){
 reset(1,0,1);assert(HdmiFileClose(NULL,NULL)==0);
 assert(device.enRunState&HDMI_RUN_STATE_START);assert(device.u32KernelCnt==1);
 assert(!released&&!closed&&!s_HdmiCount&&!s_HdmiMutex);
 reset(0,1,1);HdmiFileClose(NULL,NULL);assert(released==1);
 assert(!(device.enRunState&HDMI_RUN_STATE_START));assert(!device.u32UserCnt&&!s_HdmiMutex);
 reset(1,0,2);HdmiFileClose(NULL,NULL);assert(!released&&closed==1);
 assert(device.enRunState&HDMI_RUN_STATE_START);assert(device.u32KernelCnt==1&&!s_HdmiMutex);
 reset(0,0,1);device.enRunState=0;HdmiFileClose(NULL,NULL);assert(!released&&!s_HdmiMutex);
 return 0;
}
'''
with tempfile.TemporaryDirectory() as temporary:
 path=Path(temporary)/'close.c';binary=Path(temporary)/'close'
 path.write_text(mock+source[a:b]+test)
 subprocess.run(['cc','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(path),'-o',str(binary)],check=True)
 subprocess.run([str(binary)],check=True)
print('PASS: query close preserves kernel HDMI; real user close and other release paths retained')
