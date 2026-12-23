#!/usr/bin/env python3
"""Check the actual video OSAL file wrappers, especially O_RDONLY == 0."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]

def function(path, signature):
    text = (sdk / path).read_bytes().decode('latin1').replace('\r\n', '\n')
    a = text.index(signature)
    b = text.index('{', a)
    depth = 1
    end = b + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[a:end] + '\n'

vpss = 'source/msp/drv/vpss/vpss_v4_0/vpss_osal.c'
vfmw = 'source/msp/drv/vfmw/vfmw_v5.0/platform/osal/linux_kernel/vfmw_linux_kernel_osal.c'
vdec = 'source/msp/drv/vdec/vdec_v2.0/drv_vdec_buf_mng.c'
code = ''.join(function(p, s) for p, s in [
    (vpss, 'int VPSS_OSAL_fread('), (vpss, 'int VPSS_OSAL_fwrite('),
    (vfmw, 'SINT32 klib_fread('), (vfmw, 'SINT32 klib_fwrite('),
    (vdec, 'static ssize_t vdec_dump_write('),
    ('source/kernel/linux-6.12.y/arch/arm64/kernel/hisi-bootparams.c',
     'size_t hisi_boot_cmdline(')])
mock = r'''
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/types.h>
#define KERNEL_VERSION(a,b,c) (((a)<<16)|((b)<<8)|(c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6,12,0)
#define SINT32 int
#define UINT32 unsigned
#define VOID void
struct file { int f_flags; loff_t f_pos; };
static int fault, calls;
static const char *saved_command_line = "console=tty0 root=/dev/mmcblk0p8";
#define min(a,b) ((a) < (b) ? (a) : (b))
static ssize_t kernel_read(struct file *f, void *buf, size_t len, loff_t *pos)
{ (void)f; calls++; if (fault) return -EIO; memset(buf, 42, len); *pos += len; return len; }
static ssize_t kernel_write(struct file *f, const void *buf, size_t len, loff_t *pos)
{ (void)f; (void)buf; calls++; if (fault) return -ENOSPC; *pos += len; return len; }
'''
tests = r'''
int main(void)
{
 char data[8] = {0};
 struct file f = {O_RDONLY, 0};
 assert(VPSS_OSAL_fread(data, 2, NULL) == -ENOENT);
 assert(klib_fwrite(data, 2, NULL) == -ENOENT);
 assert(VPSS_OSAL_fread(data, 2, &f) == 2 && data[0] == 42 && f.f_pos == 2);
 assert(klib_fread(data, 2, &f) == 2 && f.f_pos == 4);
 assert(VPSS_OSAL_fwrite(data, 1, &f) == -EACCES);
 assert(klib_fwrite(data, 1, &f) == -EACCES);
 f.f_flags = O_WRONLY;
 assert(VPSS_OSAL_fread(data, 1, &f) == -EACCES);
 assert(klib_fread(data, 1, &f) == -EACCES);
 assert(VPSS_OSAL_fwrite(data, -1, &f) == -EINVAL);
 assert(VPSS_OSAL_fwrite(data, 2, &f) == 2 && f.f_pos == 6);
 assert(klib_fwrite(data, 2, &f) == 2 && f.f_pos == 8);
 f.f_flags = O_RDWR;
 assert(VPSS_OSAL_fread(data, 1, &f) == 1);
 assert(klib_fwrite(data, 1, &f) == 1);
 fault = 1;
 assert(VPSS_OSAL_fread(data, 1, &f) == -EIO);
 assert(klib_fwrite(data, 1, &f) == -ENOSPC);
 assert(vdec_dump_write(&f, data, 1, &f.f_pos) == -ENOSPC);
 fault = 0;
 assert(vdec_dump_write(&f, data, 3, &f.f_pos) == 3 && f.f_pos == 13);
 assert(calls == 10);
 assert(hisi_boot_cmdline(NULL, 0) == strlen(saved_command_line));
 assert(hisi_boot_cmdline(data, 1) == strlen(saved_command_line) && data[0] == 0);
 memset(data, 42, sizeof(data));
 assert(hisi_boot_cmdline(data, sizeof(data)) == strlen(saved_command_line));
 assert(!strcmp(data, "console") && data[7] == 0);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-video-file-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: video OSAL file modes, offset, errors and kernel-buffer writes (ASan/UBSan)')
