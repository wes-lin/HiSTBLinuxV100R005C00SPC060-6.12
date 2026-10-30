#!/usr/bin/env python3
"""Check the actual native/compat ioctl entry, including copy-out rollback."""
from pathlib import Path
import subprocess
import tempfile
sdk=Path(__file__).resolve().parents[2]
text=(sdk/'source/common/drv/mmz/modern/mmz_user.c').read_text()
compat=text[text.index('struct hi_mmz_compat_info {'):text.index('static_assert(')]
start=text.index('static long hi_mmz_user_ioctl_common(')
entry=text[start:text.index('\nstatic long hi_mmz_user_ioctl(',start)]
abi=(sdk/'source/common/drv/include/drv_mmz_ioctl.h').read_text(encoding='latin1')
mock=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <errno.h>
#include <sys/ioctl.h>
typedef uint32_t HI_U32;
typedef uint8_t HI_U8;
typedef uint32_t u32;
#define __user
struct mutex {int held;};
struct hi_mmz_session {struct mutex lock;};
struct file {void *private_data;};
static int calls,copy_failure,to_calls,frees,unmaps,command_result;
static unsigned expected_cmd;
static void *compat_storage;
static void *compat_ptr(unsigned long n) {return n==0xeeeeefffUL?compat_storage:(void *)(uintptr_t)(uint32_t)n;}
static unsigned copy_from_user(void *d,const void *s,size_t n) {if(copy_failure==1)return n;memcpy(d,s,n);return 0;}
static unsigned copy_to_user(void *d,const void *s,size_t n) {to_calls++;if(copy_failure==2)return n;memcpy(d,s,n);return 0;}
static void mutex_lock(struct mutex *m) {assert(!m->held);m->held=1;}
static void mutex_unlock(struct mutex *m) {assert(m->held);m->held=0;}
'''
callbacks=r'''
static int hi_mmz_user_command(struct hi_mmz_session *s,unsigned cmd,struct mmb_info *i)
{assert(s->lock.held && cmd==expected_cmd);calls++;if(command_result)return command_result;
 if(cmd==IOC_MMB_ALLOC){i->phys_addr=0x2000;i->smmu_addr=0;i->size=8192;i->mapped=NULL;}
 if(cmd==IOC_MMB_USER_REMAP){assert(i->phys_addr==0x2000 && i->prot==3 && i->flags==1);i->mapped=(void *)0x10000;i->size=8192;}
 return 0;}
static int hi_mmz_core_free(u32 p,void *owner,bool check)
{assert(p==0x2000 && owner && check);frees++;return 0;}
static int hi_mmz_user_unmap(struct hi_mmz_session *s,struct mmb_info *i)
{assert(s->lock.held && i->mapped==(void *)0x10000);unmaps++;return 0;}
'''
tests=r'''
int main(void)
{
 struct hi_mmz_session session={0};struct file file={&session};
 struct mmb_info native={0};struct hi_mmz_compat_info small={0};
 unsigned command;
 assert(sizeof(native)==64 && sizeof(small)==60);
 expected_cmd=IOC_MMB_ALLOC;
 assert(hi_mmz_user_ioctl_common(&file,IOC_MMB_ALLOC,0,false)==-EINVAL && !calls);
 assert(hi_mmz_user_ioctl_common(&file,_IOWR('m',10,int),(uintptr_t)&native,false)==-EINVAL && !calls);
 assert(hi_mmz_user_ioctl_common(&file,_IO('s',10),0,false)==-EOPNOTSUPP);
 assert(hi_mmz_user_ioctl_common(&file,_IO('x',10),0,false)==-ENOTTY);
 copy_failure=1;assert(hi_mmz_user_ioctl_common(&file,IOC_MMB_ALLOC,(uintptr_t)&native,false)==-EFAULT && !calls);
 copy_failure=0;assert(!hi_mmz_user_ioctl_common(&file,IOC_MMB_ALLOC,(uintptr_t)&native,false));assert(native.phys_addr==0x2000 && native.size==8192);
 copy_failure=2;assert(hi_mmz_user_ioctl_common(&file,IOC_MMB_ALLOC,(uintptr_t)&native,false)==-EFAULT && frees==1);
 command=_IOC(_IOC_READ|_IOC_WRITE,'m',10,sizeof(small));compat_storage=&small;
 copy_failure=0;assert(!hi_mmz_user_ioctl_common(&file,command,0xeeeeefffUL,true));assert(small.phys==0x2000 && small.size==8192);
 expected_cmd=IOC_MMB_USER_REMAP;native=(struct mmb_info){.phys_addr=0x2000,.prot=3,.flags=1};
 copy_failure=2;assert(hi_mmz_user_ioctl_common(&file,expected_cmd,(uintptr_t)&native,false)==-EFAULT && unmaps==1);
 small=(struct hi_mmz_compat_info){.phys=0x2000,.access=3|(1<<8)};
 command=_IOC(_IOC_READ|_IOC_WRITE,'m',20,sizeof(small));copy_failure=0;
 assert(!hi_mmz_user_ioctl_common(&file,command,0xeeeeefffUL,true) && small.mapped==0x10000 && small.size==8192);
 command_result=-EOPNOTSUPP;assert(hi_mmz_user_ioctl_common(&file,command,0xeeeeefffUL,true)==-EOPNOTSUPP);
 assert(!session.lock.held);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-mmz-ioctl-test-') as directory:
    source=Path(directory)/'test.c';binary=Path(directory)/'test'
    source.write_text(mock+abi+compat+callbacks+entry+tests)
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer','-no-pie',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS: actual 64/32-bit ioctl ABI, command validation, copy faults, lock balance and allocation/mmap rollback (ASan/UBSan)')
