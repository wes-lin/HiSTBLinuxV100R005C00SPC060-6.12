#!/usr/bin/env python3
"""Run the actual ALSA registration/unregistration pipeline with fault injection."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]
base = sdk / 'source/msp/drv/aiao/aiao_v1_1/alsa/dsp_mix_v2'

def function(path, signature):
    text = path.read_bytes().decode('latin1').replace('\r\n', '\n')
    start = text.rindex(signature)
    brace = text.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end] + '\n'

code = ''
for file, init, deinit in [
    ('hiaiao_dma.c', 'hiaudio_dma_init', 'hiaudio_dma_deinit'),
    ('hiaiao_i2s.c', 'hiaudio_i2s_init', 'hiaudio_i2s_deinit'),
    ('hiaiao_codec.c', 'aiao_codec_init', 'aiao_codec_deinit'),
    ('hiaiao_card.c', 'hisndcard_init', 'hisndcard_exit')]:
    code += function(base / file, 'int ' + init + '(void)')
    code += function(base / file, 'void ' + deinit + '(void)')
code += function(base / 'hiaiao_card.c', 'int AO_ALSA_ModInit(void)')
code += function(base / 'hiaiao_card.c', 'void AO_ALSA_ModExit(void)')
code += function(base / 'alsa_aiao_volume_func.c', 'int hiaudio_volume_register(')
code += function(base / 'alsa_aiao_volume_func.c', 'void hiaudio_volume_unregister(void)')
mock = r'''
#include <assert.h>
#include <stdlib.h>
#include <errno.h>
#define ATRCC(...) ((void)0)
#define TRP() ((void)0)
struct platform_device { int added; };
struct platform_driver { int id,registered; };
static struct platform_driver hiaudio_dma_driver={.id=0},hisi_i2s_driver={.id=1},
 aiao_codec_driver={.id=2},htd_sndcard_driver={.id=3};
static struct platform_device *hiaudio_dma_device,*hisi_i2s_device,*aiao_codec_device,*hisi_snd_device;
static int fail_at,step,devices,added,drivers,removed[4],nremoved;
#define HI_NULL NULL
#define HI_ID_AO 0
#define GFP_KERNEL 0
#define HI_FAILURE (-1)
#define HI_ERR_AO(...) ((void)0)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct AIAO_CODEC {int unused;};
struct hiaudio_sw_volume {int v_all,v_hdmi,v_spdif,v_adac,v_capture,v_mute;};
static struct hiaudio_sw_volume *hswvol;
static char hisi_snd_controls[3];
static int vol_mode,vol_allocs;
static void *vol_alloc(unsigned id,size_t size,int g)
{(void)id;(void)g;if(vol_mode==1)return NULL;vol_allocs++;return calloc(1,size);}
static void vol_free(unsigned id,void *p) {(void)id;assert(p&&vol_allocs==1);vol_allocs--;free(p);}
#define HI_KZALLOC(id,size,g) vol_alloc(id,size,g)
#define HI_KFREE(id,p) vol_free(id,p)
static int aiao_add_controls(struct AIAO_CODEC *c,const void *controls,size_t n)
{(void)c;(void)controls;assert(n==3);return vol_mode==2?-ENOMEM:0;}
static int fails(void) {return ++step==fail_at;}
static struct platform_device *platform_device_alloc(const char *name,int id)
{(void)name;assert(id==-1);if(fails())return NULL;devices++;return calloc(1,sizeof(struct platform_device));}
static int platform_device_add(struct platform_device *p)
{if(fails())return -EIO;assert(!p->added);p->added=1;added++;return 0;}
static void platform_device_put(struct platform_device *p)
{assert(!p->added&&devices>0);devices--;free(p);}
static void platform_device_unregister(struct platform_device *p)
{assert(p->added&&devices>0&&added>0);devices--;added--;free(p);}
static int platform_driver_register(struct platform_driver *p)
{if(fails())return -EIO;assert(!p->registered);p->registered=1;drivers++;return 0;}
static void platform_driver_unregister(struct platform_driver *p)
{assert(p->registered&&drivers>0);p->registered=0;drivers--;removed[nremoved++]=p->id;}
'''
tests = r'''
int main(void)
{
 for(fail_at=1;fail_at<=12;fail_at++) {
  step=nremoved=0;
  assert(AO_ALSA_ModInit()<0);
  assert(!devices&&!added&&!drivers);
 }
 fail_at=0;step=nremoved=0;
 assert(!AO_ALSA_ModInit()&&devices==4&&added==4&&drivers==4);
 AO_ALSA_ModExit();assert(!devices&&!added&&!drivers&&nremoved==4);
 assert(removed[0]==3&&removed[1]==2&&removed[2]==1&&removed[3]==0);
 struct AIAO_CODEC codec={0};
 for(vol_mode=1;vol_mode<=2;vol_mode++) {
  assert(hiaudio_volume_register(&codec)<0&&!vol_allocs&&!hswvol);
 }
 vol_mode=0;assert(!hiaudio_volume_register(&codec)&&vol_allocs==1&&hswvol->v_hdmi==30);
 hiaudio_volume_unregister();assert(!vol_allocs&&!hswvol);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-audio-registration-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: actual ALSA device/driver pipeline, twelve failure points, mixer-control rollback and card-before-component teardown (ASan/UBSan)')
