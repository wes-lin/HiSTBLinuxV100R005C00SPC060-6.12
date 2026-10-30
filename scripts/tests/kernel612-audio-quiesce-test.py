#!/usr/bin/env python3
"""Check that queued PCM START cannot rearm callbacks after runtime teardown."""
from pathlib import Path
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]
text = (sdk / 'source/msp/drv/aiao/aiao_v1_1/alsa/dsp_mix_v2/hiaiao_dma.c').read_bytes().decode('latin1').replace('\r\n', '\n')
a = text.index('static void aiao_pcm_quiesce(')
b = text.index('\n}\n', a) + 3
code = text[a:b]
mock = r'''
#include <assert.h>
#include <stddef.h>
#define SNDRV_PCM_STREAM_PLAYBACK 0
#define HI_ALSA_HRTIMER_SUPPORT 1
struct snd_pcm_substream { int stream; };
struct hiaudio_data { void *workq; int atmTrackState,active; };
static struct hiaudio_data *current;
static int step,flushes,cancels;
static void flush_workqueue(void *q)
{assert(q && step==0);step=1;flushes++;current->active=1;current->atmTrackState=1;}
static void atomic_set(int *state,int value)
{assert(step==1 || !current->workq);assert(!value);*state=value;step=2;}
static void HRTimerDestory(struct hiaudio_data *h)
{assert(step==2&&!h->atmTrackState);h->active=0;step=3;cancels++;}
'''
tests = r'''
int main(void)
{
 struct snd_pcm_substream playback={0},capture={1};
 struct hiaudio_data h={.workq=&h};current=&h;
 aiao_pcm_quiesce(&capture,&h);assert(!step&&!flushes&&!cancels);
 aiao_pcm_quiesce(&playback,&h);assert(step==3&&flushes==1&&cancels==1&&!h.active&&!h.atmTrackState);
 step=0;aiao_pcm_quiesce(&playback,&h);assert(step==3&&!h.active&&flushes==2&&cancels==2);
 step=0;h.workq=NULL;aiao_pcm_quiesce(&playback,&h);
 assert(step==3&&!h.active&&flushes==2&&cancels==3);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-audio-quiesce-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(mock + code + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: actual PCM quiesce drains pending START before timer cancellation and runtime release (ASan/UBSan)')
