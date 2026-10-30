/* Bounded on-board container demux + H.264 hardware video + AAC software audio trial.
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
/* Only this worker receives/queues frames. Main owns PCM and demux.
 * Counters are read after join; stop/failure flags use acquire/release atomics.
 */
struct video_pump {
    HI_HANDLE ch,win;
    double deadline;
    int stop,failed,ready;
    unsigned queued,unique;
    unsigned char seen[1024];
};
static void *pump_video(void *opaque)
{
    struct video_pump *p=opaque;
    while(!__atomic_load_n(&p->stop,__ATOMIC_ACQUIRE)&&!is_stopped()&&now()<p->deadline) {
        HI_DRV_VIDEO_FRAME_PACKAGE_S frames={0};
        HI_S32 ret=HI_MPI_VDEC_ReceiveFrame(p->ch,&frames,0);
        if(ret){usleep(1000);continue;}
        if(!frames.u32FrmNum||frames.u32FrmNum>DEF_HI_DRV_FRAME_PACKAGE_MAX_FRAME_NUMBER) {
            __atomic_store_n(&p->failed,1,__ATOMIC_RELEASE);break;
        }
        for(unsigned i=0;i<frames.u32FrmNum;i++) {
            HI_DRV_VIDEO_FRAME_S *f=&frames.stFrame[i].stFrameVideo;
            do {
                ret=HI_MPI_WIN_QueueFrame(p->win,f);
                if(ret)usleep(2000);
            } while(ret&&!__atomic_load_n(&p->stop,__ATOMIC_ACQUIRE)&&!is_stopped()&&now()<p->deadline);
            if(ret) {
                for(unsigned j=i;j<frames.u32FrmNum;j++) {
                    HI_S32 released=HI_MPI_VDEC_ReleaseFrame(frames.stFrame[j].hport,&frames.stFrame[j].stFrameVideo);
                    if(released)__atomic_store_n(&p->failed,1,__ATOMIC_RELEASE);
                }
                if(!__atomic_load_n(&p->stop,__ATOMIC_ACQUIRE)&&!is_stopped())
                    __atomic_store_n(&p->failed,1,__ATOMIC_RELEASE);
                return NULL;
            }
            p->queued++;
            __atomic_store_n(&p->ready,1,__ATOMIC_RELEASE);
            if(f->u32FrameIndex<sizeof(p->seen)&&!p->seen[f->u32FrameIndex]) {
                p->seen[f->u32FrameIndex]=1;p->unique++;
            }
        }
    }
    return NULL;
}
#define AUDIO_PACKETS 128
struct audio_pump {
    AVCodecContext *codec;
    AVAudioResampleContext **resampler;
    AVFrame *frame;
    snd_pcm_t *pcm;
    struct video_pump *video;
    pthread_mutex_t lock,clock_lock;
    AVPacket packets[AUDIO_PACKETS];
    unsigned head,tail,count;
    int stop,eof,failed,done;
    uint64_t sent;
};
static int audio_push(struct audio_pump *p,AVPacket *packet)
{
    while(!is_stopped()&&!__atomic_load_n(&p->stop,__ATOMIC_ACQUIRE)&&now()<p->video->deadline) {
        pthread_mutex_lock(&p->lock);
        if(p->count<AUDIO_PACKETS) {
            int ret=av_packet_ref(&p->packets[p->tail],packet);
            if(ret>=0){p->tail=(p->tail+1)%AUDIO_PACKETS;p->count++;}
            pthread_mutex_unlock(&p->lock);return ret<0?-1:0;
        }
        pthread_mutex_unlock(&p->lock);
        if(__atomic_load_n(&p->failed,__ATOMIC_ACQUIRE))return -1;
        usleep(1000);
    }
    return -1;
}
static void *pump_audio(void *opaque)
{
    struct audio_pump *p=opaque;
    /* First decode/queue video independently; start PCM only after a real
     * current image exists. Demux keeps up to128 AAC packets ahead.
     */
    while(!is_stopped()&&!__atomic_load_n(&p->stop,__ATOMIC_ACQUIRE)&&now()<p->video->deadline) {
        if(__atomic_load_n(&p->video->ready,__ATOMIC_ACQUIRE)) {
            HI_DRV_VIDEO_FRAME_S f={0};
            if(!HI_MPI_WIN_GetLatestFrameInfo(p->video->win,&f)&&f.u32Width) {
                printf("AUDIO_START first_display_pts=%u\n",f.u32Pts);break;
            }
        }
        usleep(2000);
    }
    while(!is_stopped()&&!__atomic_load_n(&p->stop,__ATOMIC_ACQUIRE)&&now()<p->video->deadline) {
        AVPacket packet={0};int got=0;
        pthread_mutex_lock(&p->lock);
        if(p->count) {
            av_packet_move_ref(&packet,&p->packets[p->head]);
            p->head=(p->head+1)%AUDIO_PACKETS;p->count--;got=1;
        }
        pthread_mutex_unlock(&p->lock);
        if(!got) {
            if(__atomic_load_n(&p->eof,__ATOMIC_ACQUIRE)) {
                if(snd_pcm_drain(p->pcm)<0)__atomic_store_n(&p->failed,1,__ATOMIC_RELEASE);
                __atomic_store_n(&p->done,1,__ATOMIC_RELEASE);return NULL;
            }
            usleep(1000);continue;
        }
        int failed=audio_packet(p->codec,p->resampler,p->frame,&packet,p->pcm,&p->sent,&p->clock_lock);
        av_packet_unref(&packet);
        if(failed){__atomic_store_n(&p->failed,1,__ATOMIC_RELEASE);return NULL;}
    }
    return NULL;
}
int main(int argc,char **argv)
{
    HI_HANDLE ch=HI_INVALID_HANDLE,port=HI_INVALID_HANDLE,win=HI_INVALID_HANDLE;
    HI_UNF_AVPLAY_OPEN_OPT_S opt={HI_UNF_VCODEC_DEC_TYPE_NORMAL,HI_UNF_VCODEC_CAP_LEVEL_FULLHD,HI_UNF_VCODEC_PRTCL_LEVEL_H264};
    HI_UNF_VCODEC_ATTR_S attr;
    HI_UNF_AVPLAY_FRMRATE_PARAM_S fps={HI_UNF_AVPLAY_FRMRATE_TYPE_USER,{25,0}};
    HI_DRV_WIN_ATTR_S wa={0};
    HI_DRV_WIN_SRC_HANDLE_S src={0};
    HI_DRV_WIN_PLAY_INFO_S info;
    HI_DRV_VIDEO_FRAME_S latest;
    VDEC_ES_BUF_S es;
    struct video_pump pump={0};
    struct audio_pump sound={0};
    pthread_t audio_worker;
    int audio_worker_started=0,audio_locks=0;
    pthread_t worker;
    int worker_started=0;
    AVFormatContext *input=NULL;
    AVBitStreamFilterContext *bsf=NULL;
    AVCodecContext *audio_codec=NULL;
    AVAudioResampleContext *resampler=NULL;
    AVFrame *audio_frame=NULL;
    AVPacket packet;
    snd_pcm_t *pcm=NULL;
    uint8_t *pending=NULL;
    int packet_live=0,pending_owned=0,video=-1,audio=-1,audio_ready=0;
    uint64_t audio_sent=0;
    int64_t pending_pts=-1,audio_origin=AV_NOPTS_VALUE;
    int input_eof=0;
    const int64_t clip_ms=20000;
    double max_drift=0;

    HI_S32 ret;
    HI_BOOL original_show=HI_TRUE,hide=HI_FALSE;
    int sys=0,dec=0,winit=0,buf=0,run=0,attached=0,enabled=0,fb=-1,hidden=0,result=1,eos=0;
    unsigned seconds=25,bytes=0,reports=0,changes=0,last=~0U,queued=0,dropped=0;
    int count=0;

    unsigned queued_unique=0;

    double start=0;
    if(argc!=2) { fprintf(stderr,"Usage: %s input.mkv (H264/HEVC <=1080p, AAC/AC3/EAC3, first20s trial)\n",argv[0]);return 2; }
    setvbuf(stdout,NULL,_IONBF,0);
    signal(SIGINT,stop_trial);signal(SIGTERM,stop_trial);
    av_register_all();
    if(avformat_open_input(&input,argv[1],NULL,NULL)<0||avformat_find_stream_info(input,NULL)<0)goto out;
    video=av_find_best_stream(input,AVMEDIA_TYPE_VIDEO,-1,-1,NULL,0);
    audio=av_find_best_stream(input,AVMEDIA_TYPE_AUDIO,-1,-1,NULL,0);
    if(video<0||audio<0)goto out;
    AVCodecContext *vc=input->streams[video]->codec;
    AVRational input_rate=av_guess_frame_rate(input,input->streams[video],NULL);
    audio_codec=input->streams[audio]->codec;
    if((vc->codec_id!=AV_CODEC_ID_H264&&vc->codec_id!=AV_CODEC_ID_HEVC)||
       vc->width<=0||vc->height<=0||vc->width>1920||vc->height>1080||
       input_rate.den<=0||av_q2d(input_rate)<23||av_q2d(input_rate)>60||
       (audio_codec->codec_id!=AV_CODEC_ID_AAC&&audio_codec->codec_id!=AV_CODEC_ID_AC3&&audio_codec->codec_id!=AV_CODEC_ID_EAC3)||
       (audio_codec->sample_rate!=44100&&audio_codec->sample_rate!=48000)||audio_codec->channels<1||audio_codec->channels>8) {
        fprintf(stderr,"Unsupported first20s test input\n");goto out;
    }
    unsigned milli_rate=(unsigned)av_rescale(input_rate.num,1000,input_rate.den);
    fps.stSetFrmRate.u32fpsInteger=milli_rate/1000;
    fps.stSetFrmRate.u32fpsDecimal=milli_rate%1000;
    AVCodec *codec=avcodec_find_decoder(audio_codec->codec_id);
    if(!codec||avcodec_open2(audio_codec,codec,NULL)<0)goto out;
    audio_ready=1;audio_frame=av_frame_alloc();if(!audio_frame)goto out;
    bsf=av_bitstream_filter_init(vc->codec_id==AV_CODEC_ID_HEVC?"hevc_mp4toannexb":"h264_mp4toannexb");if(!bsf)goto out;
    if(audio_open(&pcm))goto out;
    av_init_packet(&packet);packet.data=NULL;packet.size=0;
    puts("Independent video/audio workers, bounded AAC queue; no frame dropping");
    printf("BOARD source=%s video=%dx%d codec=%s fps=%u.%03u audio=%s/%d/%dch output=48000/stereo\n",
       argv[1],vc->width,vc->height,avcodec_get_name(vc->codec_id),milli_rate/1000,milli_rate%1000,
       avcodec_get_name(audio_codec->codec_id),audio_codec->sample_rate,audio_codec->channels);
    CHECK(HI_SYS_Init());sys=1;
    CHECK(HI_MPI_VDEC_Init());dec=1;
    CHECK(HI_MPI_WIN_Init());winit=1;
    CHECK(HI_MPI_VDEC_AllocChan(&ch,&opt));
    CHECK(HI_MPI_VDEC_ChanBufferInit(ch,2*1024*1024,HI_INVALID_HANDLE));buf=1;
    CHECK(HI_MPI_VDEC_GetChanAttr(ch,&attr));attr.enType=vc->codec_id==AV_CODEC_ID_HEVC?HI_UNF_VCODEC_TYPE_HEVC:HI_UNF_VCODEC_TYPE_H264;
    CHECK(HI_MPI_VDEC_SetChanAttr(ch,&attr));
    CHECK(HI_MPI_VDEC_SetChanFrmRate(ch,&fps));
    CHECK(HI_MPI_VDEC_CreatePort(ch,&port,VDEC_PORT_HD));
    CHECK(HI_MPI_VDEC_SetPortType(ch,port,VDEC_PORT_TYPE_MASTER));
    wa.enDisp=HI_DRV_DISPLAY_1;wa.enARCvrs=HI_DRV_ASP_RAT_MODE_LETTERBOX;
    wa.stOutRect.s32Width=1280;wa.stOutRect.s32Height=720;
    wa.enDataFormat=HI_DRV_PIX_FMT_NV21;
    CHECK(HI_MPI_WIN_Create(&wa,&win));
    src.enSrcMode=HI_ID_VDEC;src.hSrc=port;src.hSecondSrc=HI_INVALID_HANDLE;
    CHECK(HI_MPI_WIN_SetSource(win,&src));attached=1;
    CHECK(HI_MPI_VDEC_EnablePort(ch,port));
    CHECK(HI_MPI_WIN_SetEnable(win,HI_TRUE));enabled=1;
    CHECK(HI_MPI_VDEC_ChanStart(ch));run=1;
    fb=open("/dev/fb0",O_RDWR);
    if(fb<0||ioctl(fb,FB_GET_SHOW,&original_show)<0){perror("fb get show");goto out;}
    if(ioctl(fb,FB_SET_SHOW,&hide)<0){perror("fb hide");goto out;}hidden=1;
    start=now();pump.ch=ch;pump.win=win;pump.deadline=start+seconds;
    ret=pthread_create(&worker,NULL,pump_video,&pump);
    if(ret){fprintf(stderr,"pthread_create: %s\n",strerror(ret));goto out;}
    worker_started=1;
    sound.codec=audio_codec;sound.resampler=&resampler;sound.frame=audio_frame;sound.pcm=pcm;sound.video=&pump;
    ret=pthread_mutex_init(&sound.lock,NULL);if(ret)goto out;
    ret=pthread_mutex_init(&sound.clock_lock,NULL);
    if(ret){pthread_mutex_destroy(&sound.lock);goto out;}audio_locks=1;
    ret=pthread_create(&audio_worker,NULL,pump_audio,&sound);
    if(ret){fprintf(stderr,"audio pthread_create: %s\n",strerror(ret));goto out;}
    audio_worker_started=1;
    while(!is_stopped()&&now()-start<seconds&&!__atomic_load_n(&pump.failed,__ATOMIC_ACQUIRE)&&!__atomic_load_n(&sound.failed,__ATOMIC_ACQUIRE)) {
        if(!count&&!input_eof) {
            int readret=av_read_frame(input,&packet);
            if(readret==AVERROR_EOF){input_eof=1;__atomic_store_n(&sound.eof,1,__ATOMIC_RELEASE);}
            else if(readret<0) {fprintf(stderr,"demux error %d\n",readret);goto out;}
            else {
                packet_live=1;
                AVStream *st=input->streams[packet.stream_index];
                int64_t dts=packet.dts!=AV_NOPTS_VALUE?packet.dts:packet.pts;
                int64_t origin=input->start_time==AV_NOPTS_VALUE?0:input->start_time/1000;
                if((packet.stream_index==video||packet.stream_index==audio)&&dts!=AV_NOPTS_VALUE&&
                   av_rescale_q(dts,st->time_base,(AVRational){1,1000})-origin>=clip_ms) {
                    av_packet_unref(&packet);packet_live=0;input_eof=1;
                    __atomic_store_n(&sound.eof,1,__ATOMIC_RELEASE);continue;
                }
                if(packet.stream_index==video) {
                    int filtered=av_bitstream_filter_filter(bsf,st->codec,NULL,&pending,&count,
                                           packet.data,packet.size,!!(packet.flags&AV_PKT_FLAG_KEY));
                    if(filtered<0||count<=0||count>1024*1024)goto out;
                    pending_owned=filtered>0;
                    pending_pts=packet.pts==AV_NOPTS_VALUE?-1:av_rescale_q(packet.pts,st->time_base,(AVRational){1,1000});
                } else if(packet.stream_index==audio) {
                    if(audio_origin==AV_NOPTS_VALUE&&packet.pts!=AV_NOPTS_VALUE)
                        audio_origin=av_rescale_q(packet.pts,st->time_base,(AVRational){1,1000});
                    if(audio_push(&sound,&packet))goto out;
                }
                if(!count){av_packet_unref(&packet);packet_live=0;}
            }
        }
        if(!count&&input_eof&&!eos) { CHECK(HI_MPI_VDEC_SetEosFlag(ch));eos=1; }
        if(count) {
            memset(&es,0,sizeof(es));
            ret=HI_MPI_VDEC_ChanGetBuffer(ch,(HI_U32)count,&es);
            if(!ret) {
                if(es.u32BufSize<(HI_U32)count)goto out;
                memcpy(es.pu8Addr,pending,count);es.u32BufSize=count;
                es.u64Pts=pending_pts<0?~(HI_U64)0:(HI_U64)pending_pts;
                ret=HI_MPI_VDEC_ChanPutBuffer(ch,&es);if(ret)goto out;
                bytes+=count;count=0;
                if(pending_owned)av_free(pending);
                pending=NULL;pending_owned=0;
                av_packet_unref(&packet);packet_live=0;
            } else usleep(1000);
        }
        if(input_eof)usleep(1000);
        if((unsigned)(now()-start)>=reports) {
            memset(&info,0,sizeof(info));ret=HI_MPI_WIN_GetPlayInfo(win,&info);
            memset(&latest,0,sizeof(latest));
            ret=HI_MPI_WIN_GetLatestFrameInfo(win,&latest);
            printf("PLAY t=%.2f bytes=%u ret=%#x index=%u size=%ux%u queue=%u\n",now()-start,bytes,ret,
                latest.u32FrameIndex,latest.u32Width,
                latest.u32Height,info.u32FrameNumInBufQn);
            if(!ret&&latest.u32Width) {
                if(last!=latest.u32FrameIndex)changes++;
                last=latest.u32FrameIndex;
            }
            snd_pcm_sframes_t delay=0;
            pthread_mutex_lock(&sound.clock_lock);
            audio_sent=__atomic_load_n(&sound.sent,__ATOMIC_ACQUIRE);
            int delay_ret=snd_pcm_delay(pcm,&delay);
            pthread_mutex_unlock(&sound.clock_lock);
            /* Re-read current video after any wait for the PCM writer lock. */
            if(!HI_MPI_WIN_GetLatestFrameInfo(win,&latest)&&audio_origin!=AV_NOPTS_VALUE&&delay_ret>=0&&latest.u32Width&&latest.u32Pts!=~0U) {
                double audio_ms=audio_origin+((double)audio_sent-delay)*1000/48000;
                double drift=(double)latest.u32Pts-audio_ms;
                if(audio_ms>1000&&audio_ms<19000&&fabs(drift)>max_drift)max_drift=fabs(drift);
                printf("CLOCK video_ms=%u audio_ms=%.1f delta_ms=%.1f written=%llu delay=%ld\n",
                       latest.u32Pts,audio_ms,drift,(unsigned long long)audio_sent,(long)delay);
            }
            reports++;
        }
    }
    __atomic_store_n(&sound.stop,1,__ATOMIC_RELEASE);
    ret=pthread_join(audio_worker,NULL);audio_worker_started=0;
    if(ret){fprintf(stderr,"audio pthread_join: %s\n",strerror(ret));goto out;}
    audio_sent=__atomic_load_n(&sound.sent,__ATOMIC_ACQUIRE);
    __atomic_store_n(&pump.stop,1,__ATOMIC_RELEASE);
    ret=pthread_join(worker,NULL);worker_started=0;
    if(ret){fprintf(stderr,"pthread_join: %s\n",strerror(ret));goto out;}
    queued=pump.queued;queued_unique=pump.unique;
    result=is_stopped()||!input_eof||count||changes<5||audio_sent<48000*19||pump.failed||sound.failed||!sound.done||queued_unique<(unsigned)(av_q2d(input_rate)*18);
    printf("QUEUED_UNIQUE indices=%u (bounded index table0..1023)\n",queued_unique);
    printf("ONBOARD audio_frames=%llu max_sampled_drift_ms=%.1f\n",(unsigned long long)audio_sent,max_drift);
    printf("VIDEO trial: bytes=%u queued=%u late_dropped=%u displayed-index changes=%u last=%u result=%d\n",bytes,queued,dropped,changes,last,result);
out:
    if(audio_worker_started) {
        __atomic_store_n(&sound.stop,1,__ATOMIC_RELEASE);
        int joined=pthread_join(audio_worker,NULL);
        if(joined){fprintf(stderr,"audio pthread_join: %s\n",strerror(joined));result=1;}
    }
    if(audio_locks) {
        for(unsigned i=0;i<AUDIO_PACKETS;i++)av_packet_unref(&sound.packets[i]);
        pthread_mutex_destroy(&sound.clock_lock);pthread_mutex_destroy(&sound.lock);
    }
    /* Join the producer before disabling WIN or freeing VDEC/VPSS buffers. */
    if(worker_started) {
        __atomic_store_n(&pump.stop,1,__ATOMIC_RELEASE);
        int joined=pthread_join(worker,NULL);
        if(joined){fprintf(stderr,"pthread_join: %s\n",strerror(joined));result=1;}
    }
    /* Stop callbacks and destroy the window before freeing its source buffers. */
    if(enabled) CLEAN(HI_MPI_WIN_SetEnable(win,HI_FALSE));
    if(attached) {
        src.enSrcMode=HI_ID_BUTT;src.hSrc=src.hSecondSrc=HI_INVALID_HANDLE;
        CLEAN(HI_MPI_WIN_SetSource(win,&src));
    }
    if(win!=HI_INVALID_HANDLE) CLEAN(HI_MPI_WIN_Destroy(win));
    if(hidden&&ioctl(fb,FB_SET_SHOW,&original_show)<0){perror("fb restore");result=1;}
    if(fb>=0) close(fb);
    if(run) CLEAN(HI_MPI_VDEC_ChanStop(ch));
    if(port!=HI_INVALID_HANDLE){CLEAN(HI_MPI_VDEC_DisablePort(ch,port));CLEAN(HI_MPI_VDEC_DestroyPort(ch,port));}
    if(buf) CLEAN(HI_MPI_VDEC_ChanBufferDeInit(ch));
    if(ch!=HI_INVALID_HANDLE) CLEAN(HI_MPI_VDEC_FreeChan(ch));
    if(winit) CLEAN(HI_MPI_WIN_DeInit());
    if(dec) CLEAN(HI_MPI_VDEC_DeInit());
    if(sys) CLEAN(HI_SYS_DeInit());
    if(pcm)snd_pcm_close(pcm);
    if(pending_owned)av_free(pending);
    if(packet_live)av_packet_unref(&packet);

    if(resampler)avresample_free(&resampler);
    if(audio_frame)av_frame_free(&audio_frame);
    if(bsf)av_bitstream_filter_close(bsf);
    if(audio_ready)avcodec_close(audio_codec);
    if(input)avformat_close_input(&input);
    printf("%s: on-board container trial (screen/audio confirmation required)\n",result?"FAIL":"PASS");return result;
}
