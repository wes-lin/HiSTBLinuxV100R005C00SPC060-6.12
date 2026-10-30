#!/usr/bin/env python3
"""Exercise the actual 6.12 file wrappers with mocked VFS and resource accounting."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]
source = (sdk / 'source/common/drv/file/drv_file_ext.c').read_text(encoding='latin1')
start = source.index('HI_S32 HI_DRV_FILE_Read(struct file *file,')
end = source.index('\n#else', start)
functions = source[start:end]
harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef int HI_S32;
typedef unsigned int HI_U32;
typedef unsigned char HI_U8;
typedef char HI_S8;
#define FMODE_READ 1
#define FMODE_WRITE 2
#define LOOKUP_FOLLOW 1
#define STATX_BASIC_STATS 0
#define AT_STATX_SYNC_AS_STAT 0
#define LAST_NORM 0
#define I_MUTEX_PARENT 0
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
struct file { int f_mode; long f_pos; };
struct kfilestat { long size, blksize, blocks; };
struct kstat { long size, blksize, blocks; };
struct inode { int unused; };
struct dentry { int unused; };
struct path { struct dentry *dentry; void *mnt; };
struct filename { const char *name; };
struct qstr { const char *name; int len; };
static struct dentry entry;
static struct inode inode;
static struct filename filename;
static int mode, names, paths, mounts, locks, dentries, reads, writes, unlinks;
static int kernel_read(struct file *f, void *b, unsigned n, long *p)
{ (void)f; memset(b, 'a', n); *p += n; reads++; return n; }
static int kernel_write(struct file *f, const void *b, unsigned n, long *p)
{ (void)f; (void)b; *p += n; writes++; return n; }
static int kern_path(const char *n, int flags, struct path *p)
{ (void)n; (void)flags; if(mode==7) return -ENOENT; p->dentry=&entry; paths++; return 0; }
static int vfs_getattr(struct path *p, struct kstat *v, int a, int b)
{ (void)p; (void)a; (void)b; if(mode==8) return -EIO; *v=(struct kstat){12,4096,8}; return 0; }
static void path_put(struct path *p) { (void)p; assert(paths>0); paths--; }
static struct filename *getname_kernel(const char *n)
{ if(mode==1) return ERR_PTR(-ENOMEM); names++; filename.name=n; return &filename; }
static void putname(struct filename *n) { (void)n; assert(names>0); names--; }
static int vfs_path_parent_lookup(struct filename *n, int f, struct path *p, struct qstr *q, int *t, void *r)
{ (void)f; (void)r; if(mode==2) return -ENOENT; paths++; p->dentry=&entry; p->mnt=&entry; q->name=n->name; q->len=strlen(n->name); *t=mode==3?1:LAST_NORM; return 0; }
static int mnt_want_write(void *m) { (void)m; if(mode==4) return -EROFS; mounts++; return 0; }
static void mnt_drop_write(void *m) { (void)m; assert(mounts>0); mounts--; }
static struct inode *d_inode(struct dentry *d) { (void)d; return &inode; }
static void inode_lock_nested(struct inode *i, int n) { (void)i; (void)n; locks++; }
static void inode_unlock(struct inode *i) { (void)i; assert(locks>0); locks--; }
static struct dentry *lookup_one_len(const char *n, struct dentry *d, int l)
{ (void)n; (void)d; (void)l; assert(locks==1); if(mode==5) return ERR_PTR(-EACCES); dentries++; return &entry; }
static void *mnt_idmap(void *m) { return m; }
static int vfs_unlink(void *idmap, struct inode *i, struct dentry *d, void *delegated)
{ (void)idmap; (void)i; (void)d; (void)delegated; assert(mounts==1 && locks==1 && dentries==1); unlinks++; return mode==6?-EBUSY:0; }
static void dput(struct dentry *d) { (void)d; assert(dentries>0); dentries--; }
'''
tests = r'''
static void balanced(void) { assert(!names && !paths && !mounts && !locks && !dentries); }
int main(void)
{
    char buf[8];
    struct file f={FMODE_READ|FMODE_WRITE,0};
    struct kfilestat stat={0};
    assert(HI_DRV_FILE_Read(NULL,(HI_U8 *)buf,1)==-ENOENT);
    assert(HI_DRV_FILE_Write(&f,NULL,1)==-ENOENT);
    assert(HI_DRV_FILE_Read(&f,(HI_U8 *)buf,3)==3 && f.f_pos==3 && buf[0]=='a');
    assert(HI_DRV_FILE_Write(&f,buf,2)==2 && f.f_pos==5);
    f.f_mode=FMODE_READ;
    assert(HI_DRV_FILE_Write(&f,buf,1)==-EACCES);
    f.f_mode=FMODE_WRITE;
    assert(HI_DRV_FILE_Read(&f,(HI_U8 *)buf,1)==-EACCES);
    assert(reads==1 && writes==1);
    assert(HI_DRV_FILE_Stat(NULL,&stat)==-ENOENT);
    assert(HI_DRV_FILE_Stat("file",&stat)==0 && stat.size==12 && stat.blksize==4096 && stat.blocks==8); balanced();
    for(mode=7;mode<=8;mode++) { assert(HI_DRV_FILE_Stat("file",&stat)<0); balanced(); }
    mode=0;
    assert(HI_DRV_FILE_Remove(NULL)==-ENOENT);
    assert(HI_DRV_FILE_Remove("")==-ENOENT);
    assert(HI_DRV_FILE_Remove("file/")==-EINVAL); balanced();
    for(mode=0;mode<=6;mode++) {
        int result=HI_DRV_FILE_Remove("file");
        assert(mode==0 ? result==0 : result<0); balanced();
    }
    assert(unlinks==2);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-common-test-') as directory:
    cfile = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    cfile.write_text(harness + functions + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(cfile), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: actual file wrappers, permissions/offsets, stat, unlink failure paths and balanced VFS resources (ASan/UBSan)')
