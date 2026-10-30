#!/usr/bin/env python3
"""Exercise the actual modern audio timer, option parser and time wrappers."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]

def read(path):
    return (sdk / path).read_bytes().decode('latin1').replace('\r\n', '\n')

def function(text, signature):
    a = text.index(signature)
    b = text.index('{', a)
    depth, end = 1, b + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[a:end] + '\n'

osal = read('source/msp/drv/adsp/adsp_v1_1/osal/adsp_osal.c')
code = osal[osal.index('static struct timer_list g_adsp_timer'):osal.index('static spinlock_t g_OsalSpinLock')]
code += function(osal, 'static HI_U64 OSAL_GetTimeStampUs(')
code += function(osal, 'static HI_VOID* OSAL_ioremap(')
code += function(osal, 'static HI_VOID OSAL_iounmap(')
code += function(read('source/msp/drv/aiao/aiao_v1_1/common/src/audio_util.c'), 'HI_VOID AUTIL_OS_GetTime(')
code += function(read('source/msp/drv/aiao/aiao_v1_1/ao/drv_ao.c'), 'static int ao_copy_audio_option(')
code += function(read('source/msp/drv/aiao/aiao_v1_1/common/src/hal_aiao_func.c'), 'HI_U32 iHAL_AIAO_P_GetIntStatus(')
mock = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <stddef.h>
#define KERNEL_VERSION(a,b,c) (((a)<<16)|((b)<<8)|(c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6,12,0)
#define HI_MEDIA_PHYSICAL 1
#define __KERNEL__ 1
#define HI_VOID void
#define HI_U32 unsigned
#define HI_U64 uint64_t
#define HI_SUCCESS 0
#define HI_NULL NULL
#define PAGE_SHIFT 12
struct mmz_buffer { unsigned char *pu8StartVirAddr;unsigned u32StartPhyAddr,u32Size; };
#define MMZ_BUFFER_S struct mmz_buffer
static unsigned char ram[8192];
static int io_maps,io_unmaps;
static int pfn_valid(unsigned pfn) {return pfn>=0x10000 && pfn<0x20000;}
static int HI_DRV_MMZ_GetVirtByPhy(MMZ_BUFFER_S *b)
{ if(b->u32StartPhyAddr<0x10004000 || b->u32StartPhyAddr-0x10004000>=sizeof(ram))return -ENOENT;
 unsigned offset=b->u32StartPhyAddr-0x10004000;
 if(b->u32Size>sizeof(ram)-offset)return -EINVAL;
 b->pu8StartVirAddr=ram+offset;return 0; }
static int HI_DRV_MMZ_GetPhyByVirt(MMZ_BUFFER_S *b)
{ uintptr_t ptr=(uintptr_t)b->pu8StartVirAddr;
 if(ptr<(uintptr_t)ram || ptr-(uintptr_t)ram>=sizeof(ram))return -ENOENT;
 b->u32StartPhyAddr=0x10004000+ptr-(uintptr_t)ram;return 0; }
static void *ioremap(unsigned phys,unsigned size)
{assert(phys==0xf8c00000 && size==4096);io_maps++;return (void *)(uintptr_t)0x80000000;}
static void iounmap(void *p) {assert(p==(void *)(uintptr_t)0x80000000);io_unmaps++;}
#define AIAO_PORT_ID_E unsigned
#define TIMER_ID_BUTT 1
#define OSAL_TIMER_ID_E unsigned
struct timer_list { void (*function)(struct timer_list *); unsigned long expires;
 int initialized,pending,shutdown; };
static unsigned long jiffies=100;
static int setups,adds,mods,shutdowns,calls;
static uint64_t now_ns;
#define ktime_get() now_ns
#define ktime_to_us(t) ((t)/1000)
#define ktime_to_ms(t) ((t)/1000000)
#define msecs_to_jiffies(t) (t)
static void timer_setup(struct timer_list *t,void (*fn)(struct timer_list *),int flags)
{ assert(!flags);*t=(struct timer_list){.function=fn,.initialized=1};setups++; }
static void add_timer(struct timer_list *t) { assert(t->initialized&&!t->shutdown);t->pending=1;adds++; }
static void mod_timer(struct timer_list *t,unsigned long expires)
{ assert(t->initialized);mods++;if(!t->shutdown){t->expires=expires;t->pending=1;} }
static void del_timer(struct timer_list *t) { t->pending=0; }
static void timer_shutdown_sync(struct timer_list *t) { t->shutdown=1;t->pending=0;shutdowns++; }
static unsigned AIAO_HW_GetIntStatus(unsigned port) { calls++;return port^0xa5; }
'''
tests = r'''
static int callbacks;
static void callback(unsigned long value)
{ assert(!value);callbacks++;OSAL_ModTimer(0,5); }
int main(void)
{
 char options[64];unsigned ms;
 OSAL_AddTimer(1,callback,5);OSAL_ModTimer(1,5);OSAL_DelTimer(1);OSAL_DelTimerSync(1);
 OSAL_AddTimer(0,NULL,5);assert(!setups&&!adds&&!mods&&!shutdowns);
 OSAL_AddTimer(0,callback,5);assert(setups==1&&adds==1&&g_adsp_timer[0].expires==105);
 g_adsp_timer[0].function(&g_adsp_timer[0]);assert(callbacks==1&&mods==1);
 OSAL_DelTimer(0);assert(!g_adsp_timer[0].pending);
 OSAL_ModTimer(0,9);assert(g_adsp_timer[0].pending&&g_adsp_timer[0].expires==109);
 OSAL_DelTimerSync(0);OSAL_ModTimer(0,5);
 assert(shutdowns==1&&!g_adsp_timer[0].pending);
 OSAL_AddTimer(0,callback,7);assert(!g_adsp_timer[0].shutdown&&g_adsp_timer[0].pending);
 OSAL_DelTimerSync(0);
 now_ns=1234567890ULL;assert(OSAL_GetTimeStampUs()==1234567);
 AUTIL_OS_GetTime(&ms);assert(ms==1234);
 now_ns=(UINT64_C(1)<<32)*1000000+2000000;AUTIL_OS_GetTime(&ms);assert(ms==2);
 assert(!ao_copy_audio_option("console=tty0",options,sizeof(options))&&!strcmp(options,"noadac,nospdif"));
 assert(!ao_copy_audio_option("fooaudio=nohdmi audio=noadac,nospdif x=1",options,sizeof(options))&&!strcmp(options,"noadac,nospdif"));
 assert(!ao_copy_audio_option("audio=nohdmi\taudio=nospdif  ",options,sizeof(options))&&!strcmp(options,"nospdif"));
 assert(!ao_copy_audio_option("audio=",options,sizeof(options))&&!options[0]);
 assert(ao_copy_audio_option("audio=nohdmi",options,3)==-E2BIG);
 assert(ao_copy_audio_option("audio=nohdmi",options,0)==-E2BIG);
 assert(iHAL_AIAO_P_GetIntStatus(3)==(3^0xa5)&&calls==1);
 assert(OSAL_ioremap(0x10004040,128)==ram+64);
 OSAL_iounmap(ram+64);OSAL_iounmap(NULL);assert(!io_maps&&!io_unmaps);
 assert(!OSAL_ioremap(0x10005ff0,32));
 assert(!OSAL_ioremap(0x10008000,64));assert(!io_maps);
 assert(!OSAL_ioremap(0xfffff000,8192));assert(!OSAL_ioremap(0xf8c00000,0));
 void *io=OSAL_ioremap(0xf8c00000,4096);assert(io&&io_maps==1);
 OSAL_iounmap(io);assert(io_unmaps==1);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-audio-compat-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: audio timers, clocks, audio= bounds, IRQ forwarding and MMZ mapping reuse without cache aliases (ASan/UBSan)')
