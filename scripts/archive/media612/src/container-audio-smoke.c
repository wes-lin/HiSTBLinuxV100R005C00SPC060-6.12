/* Bounded audio-only container trial; no video hardware initialization.
 * Display timing is supplied by the already running display driver.
 * Uses the board FFmpeg 3.2 ABI and ALSA; logs PTS drift, not a general player.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <signal.h>
#include <time.h>
#include <sys/ioctl.h>
#include <stdint.h>
#include <pthread.h>
#include <math.h>
#include <libavformat/avformat.h>
#include <libavcodec/avcodec.h>
#include <libavutil/opt.h>
#include <libavutil/channel_layout.h>
#include <libavresample/avresample.h>
#include <alsa/asoundlib.h>
#include "hi_common.h"
#include "hi_mpi_vdec.h"
#include "hi_mpi_win.h"

#define CHECK(x) do { ret=(x); printf("%s: %#x\n",#x,ret); if(ret) goto out; } while(0)
#define CLEAN(x) do { ret=(x); printf("%s: %#x\n",#x,ret); if(ret) result=1; } while(0)
#define FB_SET_SHOW _IOW('F',101,HI_BOOL)
#define FB_GET_SHOW _IOR('F',102,HI_BOOL)
static sig_atomic_t stopped;
static void stop_trial(int sig) { (void)sig; __atomic_store_n(&stopped,1,__ATOMIC_RELAXED); }
static int is_stopped(void) { return __atomic_load_n(&stopped,__ATOMIC_RELAXED); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return t.tv_sec+t.tv_nsec/1e9; }
static int audio_open(snd_pcm_t **pcm)
{
    snd_pcm_hw_params_t *hw;
    snd_pcm_sw_params_t *sw;
    snd_pcm_uframes_t period=1024,buffer=8192;
    unsigned rate=48000;
    int ret,dir=0;
#define ALSA(x) do { ret=(x);if(ret<0){fprintf(stderr,"%s: %s\n",#x,snd_strerror(ret));return -1;} } while(0)
    ALSA(snd_pcm_open(pcm,"hw:0,0",SND_PCM_STREAM_PLAYBACK,0));
    snd_pcm_hw_params_alloca(&hw);snd_pcm_sw_params_alloca(&sw);
    ALSA(snd_pcm_hw_params_any(*pcm,hw));
    ALSA(snd_pcm_hw_params_set_access(*pcm,hw,SND_PCM_ACCESS_RW_INTERLEAVED));
    ALSA(snd_pcm_hw_params_set_format(*pcm,hw,SND_PCM_FORMAT_S16_LE));
    ALSA(snd_pcm_hw_params_set_channels(*pcm,hw,2));
    ALSA(snd_pcm_hw_params_set_rate_near(*pcm,hw,&rate,&dir));
    if(rate!=48000)return -1;
    ALSA(snd_pcm_hw_params_set_period_size_near(*pcm,hw,&period,&dir));
    ALSA(snd_pcm_hw_params_set_buffer_size_near(*pcm,hw,&buffer));
    ALSA(snd_pcm_hw_params(*pcm,hw));
    ALSA(snd_pcm_sw_params_current(*pcm,sw));
    ALSA(snd_pcm_sw_params_set_start_threshold(*pcm,sw,buffer-period));
    ALSA(snd_pcm_sw_params_set_avail_min(*pcm,sw,period));
    ALSA(snd_pcm_sw_params(*pcm,sw));
    printf("PCM rate=%u period=%lu buffer=%lu gain=0.25\n",rate,
           (unsigned long)period,(unsigned long)buffer);
#undef ALSA
    return 0;
}
static int audio_packet(AVCodecContext *codec,AVAudioResampleContext **resampler,
                        AVFrame *frame,AVPacket *packet,snd_pcm_t *pcm,uint64_t *sent,pthread_mutex_t *clock_lock)
{
    int got=0,used=avcodec_decode_audio4(codec,frame,&got,packet);
    if(used<0||used!=packet->size)return -1;
    if(!got)return 0;
    if((frame->sample_rate!=44100&&frame->sample_rate!=48000)||frame->channels<1||frame->channels>8||frame->nb_samples>4096)return -1;
    if(!*resampler) {
        *resampler=avresample_alloc_context();if(!*resampler)return -1;
        int64_t layout=frame->channel_layout?frame->channel_layout:av_get_default_channel_layout(frame->channels);
        if(av_opt_set_int(*resampler,"in_channel_layout",layout,0)<0||
           av_opt_set_int(*resampler,"in_sample_rate",frame->sample_rate,0)<0||
           av_opt_set_int(*resampler,"in_sample_fmt",frame->format,0)<0||
           av_opt_set_int(*resampler,"out_channel_layout",AV_CH_LAYOUT_STEREO,0)<0||
           av_opt_set_int(*resampler,"out_sample_rate",48000,0)<0||
           av_opt_set_int(*resampler,"out_sample_fmt",AV_SAMPLE_FMT_S16,0)<0||
           avresample_open(*resampler)<0)return -1;
    }
    int16_t samples[8192];uint8_t *output=(uint8_t*)samples;
    int count=avresample_convert(*resampler,&output,sizeof(samples),4096,
                                frame->extended_data,frame->linesize[0],frame->nb_samples);
    if(count<0)return -1;
    for(int i=0;i<count*2;i++)samples[i]/=4;
    for(int off=0;off<count;) {
        pthread_mutex_lock(clock_lock);
        int n=snd_pcm_writei(pcm,samples+off*2,count-off);
        if(n>0)__atomic_fetch_add(sent,(uint64_t)n,__ATOMIC_RELEASE);
        pthread_mutex_unlock(clock_lock);
        if(n<=0){fprintf(stderr,"PCM write: %s\n",snd_strerror(n));return -1;}
        off+=n;
    }
    return 0;
}

int main(int argc,char **argv)
{
    AVFormatContext *input=NULL;
    AVCodecContext *codec=NULL;
    AVAudioResampleContext *resampler=NULL;
    AVFrame *frame=NULL;
    snd_pcm_t *pcm=NULL;
    AVPacket packet;
    pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
    uint64_t sent=0;
    int opened=0,result=1,stream;
    if(argc!=2)return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    signal(SIGINT,stop_trial);signal(SIGTERM,stop_trial);
    av_register_all();av_init_packet(&packet);packet.data=NULL;packet.size=0;
    if(avformat_open_input(&input,argv[1],NULL,NULL)<0||avformat_find_stream_info(input,NULL)<0)goto out;
    stream=av_find_best_stream(input,AVMEDIA_TYPE_AUDIO,-1,-1,NULL,0);
    if(stream<0)goto out;
    codec=input->streams[stream]->codec;
    AVCodec *decoder=avcodec_find_decoder(codec->codec_id);
    if(!decoder||avcodec_open2(codec,decoder,NULL)<0)goto out;
    opened=1;frame=av_frame_alloc();if(!frame||audio_open(&pcm))goto out;
    printf("AUDIO_ONLY codec=%s rate=%d channels=%d target=960000 samples\n",
           avcodec_get_name(codec->codec_id),codec->sample_rate,codec->channels);
    double deadline=now()+30;
    while(!is_stopped()&&now()<deadline&&sent<960000) {
        int ret=av_read_frame(input,&packet);
        if(ret==AVERROR_EOF)break;
        if(ret<0)goto out;
        if(packet.stream_index==stream&&audio_packet(codec,&resampler,frame,&packet,pcm,&sent,&lock)<0)goto out;
        av_packet_unref(&packet);
    }
    if(!is_stopped()&&sent>=960000&&snd_pcm_drain(pcm)>=0)result=0;
    printf("AUDIO_ONLY samples=%llu result=%d\n",(unsigned long long)sent,result);
out:
    av_packet_unref(&packet);
    if(pcm)snd_pcm_close(pcm);
    if(resampler)avresample_free(&resampler);
    if(frame)av_frame_free(&frame);
    if(opened)avcodec_close(codec);
    if(input)avformat_close_input(&input);
    pthread_mutex_destroy(&lock);
    return result;
}
