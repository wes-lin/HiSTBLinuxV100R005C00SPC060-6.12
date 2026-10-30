#!/usr/bin/env python3
"""Run actual hwmon conversion and OTP-read helpers against simulated MMIO."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
s = (root / 'source/kernel/linux-6.12.y/drivers/hwmon/hi3798mv200-temp.c').read_text()
code = s[s.index('#define SENSOR_CONTROL'):s.index('static umode_t hi3798mv200_temp_visible')]
pre = r'''
#include <stdint.h>
#include <errno.h>
#include <assert.h>
#include <stdio.h>
typedef uint32_t u32;
#define __iomem
#define BIT(n) (1U<<(n))
#define U32_MAX UINT32_MAX
#define usleep_range(a,b) ((void)0)
enum hwmon_sensor_types { hwmon_temp };
enum { hwmon_temp_input };
struct device { void *data; };
static void *dev_get_drvdata(struct device *d) { return d->data; }
static u32 otp[8],sensor[6];
static int writes;
static u32 readl(void *p) { return *(u32 *)p; }
static void writel(u32 value,void *p) {
 uintptr_t off=(uintptr_t)p-(uintptr_t)otp;
 /* No write-data, write-address or programming-start access is allowed. */
 assert(off==0 || off==4 || off==0x18);
 if(off==4)assert(value==2);
 if(off==0x18)assert(value==0x258);
 writes++;*(u32 *)p=value;
}
#define readl_poll_timeout(a,v,c,d,t) ({(v)=readl(a);(c)?0:-ETIMEDOUT;})
'''
post = r'''
int main(void) {
 int offset;long value;
 struct hi3798mv200_temp data={.sensor=sensor,.offset=0};
 struct device dev={.data=&data};
 otp[0]=0xa5a50001;otp[3]=1;otp[4]=5U<<18;
 assert(hi3798mv200_temperature_offset(otp,&offset)==0 && offset==5);
 assert(otp[0]==0xa5a50002 && otp[1]==2 && otp[6]==0x258 && writes==3);
 otp[4]=(12U<<18)|BIT(22);
 assert(hi3798mv200_temperature_offset(otp,&offset)==0 && offset==-12);
 otp[4]=UINT32_MAX;assert(hi3798mv200_temperature_offset(otp,&offset)==-EIO);
 writes=0;otp[3]=0;
 assert(hi3798mv200_temperature_offset(otp,&offset)==-ETIMEDOUT && writes==0);
 for(int i=2;i<6;i++)sensor[i]=(931U<<16)|931U|0xfc00fc00;
 assert(hi3798mv200_temp_read(&dev,hwmon_temp,hwmon_temp_input,0,&value)==0 && value==125000);
 for(int i=2;i<6;i++)sensor[i]=(138U<<16)|138U;
 assert(hi3798mv200_temp_read(&dev,hwmon_temp,hwmon_temp_input,0,&value)==0 && value==-40000);
 data.offset=-3;
 assert(hi3798mv200_temp_read(&dev,hwmon_temp,hwmon_temp_input,0,&value)==0 && value==-43000);
 for(int i=2;i<6;i++)sensor[i]=0;
 assert(hi3798mv200_temp_read(&dev,hwmon_temp,hwmon_temp_input,0,&value)==-EAGAIN);
 for(int i=2;i<6;i++)sensor[i]=0x03ff03ff;
 assert(hi3798mv200_temp_read(&dev,hwmon_temp,hwmon_temp_input,0,&value)==-EAGAIN);
 puts("PASS: MV200 conversion, signed OTP offset, invalid samples, OTP error/timeout and read-only command whitelist");
}
'''
with tempfile.TemporaryDirectory(prefix='histb-temperature-') as directory:
    src = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    src.write_text(pre + code + post)
    subprocess.run(['gcc', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-fsanitize=address,undefined', str(src), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
