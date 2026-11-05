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
static volatile sig_atomic_t stopped;
static void stop_trial(int sig) { (void)sig; stopped=1; }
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
                        AVFrame *frame,AVPacket *packet,snd_pcm_t *pcm,uint64_t *sent)
{
    int got=0,used=avcodec_decode_audio4(codec,frame,&got,packet);
    if(used<0||used!=packet->size)return -1;
    if(!got)return 0;
    if(frame->sample_rate!=48000||frame->channels!=2||frame->nb_samples>4096)return -1;
    if(!*resampler) {
        *resampler=avresample_alloc_context();if(!*resampler)return -1;
        int64_t layout=frame->channel_layout?frame->channel_layout:AV_CH_LAYOUT_STEREO;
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
        int n=snd_pcm_writei(pcm,samples+off*2,count-off);
        if(n<=0){fprintf(stderr,"PCM write: %s\n",snd_strerror(n));return -1;}
        off+=n;*sent+=n;
    }
    return 0;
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
    HI_DRV_VIDEO_FRAME_PACKAGE_S frames;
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
    double max_drift=0;

    HI_S32 ret;
    HI_BOOL original_show=HI_TRUE,hide=HI_FALSE;
    int sys=0,dec=0,winit=0,buf=0,run=0,attached=0,enabled=0,fb=-1,hidden=0,result=1,eos=0;
    unsigned seconds=25,bytes=0,reports=0,changes=0,last=~0U,queued=0,dropped=0;
    int count=0;
    int sync_drop=getenv("HISTB_AV_SYNC_DROP")&&!strcmp(getenv("HISTB_AV_SYNC_DROP"),"1");
    unsigned queued_unique=0;
    unsigned char seen[1024]={0};
    double start=0;
    if(argc!=2) { fprintf(stderr,"Usage: %s input.mkv (H264 + stereo 48kHz AAC, 25-second limit)\n",argv[0]);return 2; }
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
    if(vc->codec_id!=AV_CODEC_ID_H264||vc->width<=0||vc->height<=0||vc->width>1920||vc->height>1080||
       av_cmp_q(input_rate,(AVRational){25,1})||
       audio_codec->codec_id!=AV_CODEC_ID_AAC||audio_codec->sample_rate!=48000||audio_codec->channels!=2) {
        fprintf(stderr,"Unsupported test input\n");goto out;
    }
    AVCodec *codec=avcodec_find_decoder(audio_codec->codec_id);
    if(!codec||avcodec_open2(audio_codec,codec,NULL)<0)goto out;
    audio_ready=1;audio_frame=av_frame_alloc();if(!audio_frame)goto out;
    bsf=av_bitstream_filter_init("h264_mp4toannexb");if(!bsf)goto out;
    if(audio_open(&pcm))goto out;
    av_init_packet(&packet);packet.data=NULL;packet.size=0;
    printf("EXPERIMENTAL late-frame dropping: %s\n",sync_drop?"ON":"OFF");
    printf("BOARD source=%s video=%dx%d codec=H264 audio=AAC/48000/stereo\n",argv[1],vc->width,vc->height);
    CHECK(HI_SYS_Init());sys=1;
    CHECK(HI_MPI_VDEC_Init());dec=1;
    CHECK(HI_MPI_WIN_Init());winit=1;
    CHECK(HI_MPI_VDEC_AllocChan(&ch,&opt));
    CHECK(HI_MPI_VDEC_ChanBufferInit(ch,2*1024*1024,HI_INVALID_HANDLE));buf=1;
    CHECK(HI_MPI_VDEC_GetChanAttr(ch,&attr));attr.enType=HI_UNF_VCODEC_TYPE_H264;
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
    start=now();
    while(!stopped&&now()-start<seconds) {
        if(!count&&!input_eof) {
            int readret=av_read_frame(input,&packet);
            if(readret==AVERROR_EOF)input_eof=1;
            else if(readret<0) {fprintf(stderr,"demux error %d\n",readret);goto out;}
            else {
                packet_live=1;
                AVStream *st=input->streams[packet.stream_index];
                if(packet.stream_index==video) {
                    int filtered=av_bitstream_filter_filter(bsf,st->codec,NULL,&pending,&count,
                                           packet.data,packet.size,!!(packet.flags&AV_PKT_FLAG_KEY));
                    if(filtered<0||count<=0||count>1024*1024)goto out;
                    pending_owned=filtered>0;
                    pending_pts=packet.pts==AV_NOPTS_VALUE?-1:av_rescale_q(packet.pts,st->time_base,(AVRational){1,1000});
                } else if(packet.stream_index==audio) {
                    if(audio_origin==AV_NOPTS_VALUE&&packet.pts!=AV_NOPTS_VALUE)
                        audio_origin=av_rescale_q(packet.pts,st->time_base,(AVRational){1,1000});
                    if(audio_packet(audio_codec,&resampler,audio_frame,&packet,pcm,&audio_sent))goto out;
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
        memset(&frames,0,sizeof(frames));
        ret=HI_MPI_VDEC_ReceiveFrame(ch,&frames,0);
        if(!ret) {
            if(!frames.u32FrmNum||frames.u32FrmNum>DEF_HI_DRV_FRAME_PACKAGE_MAX_FRAME_NUMBER) goto out;
            for(unsigned i=0;i<frames.u32FrmNum;i++) {
                /* SetSource installs the VDEC release callback. After a successful
                 * QueueFrame the window owns this reference until ISR release.
                 */
                HI_DRV_VIDEO_FRAME_S *f=&frames.stFrame[i].stFrameVideo;
                /* Optional experiment: use the played PCM sample position as master clock. Account
                 * for frames already queued in WIN; release late VPSS output
                 * rather than retaining a fixed lag behind the audio device.
                 */
                snd_pcm_sframes_t delay=0;
                if(sync_drop&&audio_origin!=AV_NOPTS_VALUE&&f->u32Pts!=~0U&&
                   snd_pcm_state(pcm)==SND_PCM_STATE_RUNNING&&snd_pcm_delay(pcm,&delay)>=0) {
                    HI_DRV_WIN_PLAY_INFO_S qinfo={0};
                    if(!HI_MPI_WIN_GetPlayInfo(win,&qinfo)) {
                        double clock_ms=audio_origin+((double)audio_sent-delay)*1000/48000;
                        if((double)f->u32Pts+50<clock_ms+qinfo.u32DelayTime) {
                            ret=HI_MPI_VDEC_ReleaseFrame(frames.stFrame[i].hport,f);
                            if(ret)goto out;
                            dropped++;continue;
                        }
                    }
                }
                do {
                    ret=HI_MPI_WIN_QueueFrame(win,f);
                    if(ret) usleep(5000);
                } while(ret&&!stopped&&now()-start<seconds);
                if(!ret) {
                    queued++;
                    if(f->u32FrameIndex<sizeof(seen)&&!seen[f->u32FrameIndex]) {
                        seen[f->u32FrameIndex]=1;queued_unique++;
                    }
                }
                else {
                    for(unsigned j=i;j<frames.u32FrmNum;j++)
                        CLEAN(HI_MPI_VDEC_ReleaseFrame(frames.stFrame[j].hport,&frames.stFrame[j].stFrameVideo));
                    goto out;
                }
            }
        } else if(input_eof) usleep(1000);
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
            if(audio_origin!=AV_NOPTS_VALUE&&snd_pcm_delay(pcm,&delay)>=0&&latest.u32Width&&latest.u32Pts!=~0U) {
                double audio_ms=audio_origin+((double)audio_sent-delay)*1000/48000;
                double drift=(double)latest.u32Pts-audio_ms;
                if(audio_ms>1000&&audio_ms<19000&&fabs(drift)>max_drift)max_drift=fabs(drift);
                printf("CLOCK video_ms=%u audio_ms=%.1f delta_ms=%.1f written=%llu delay=%ld\n",
                       latest.u32Pts,audio_ms,drift,(unsigned long long)audio_sent,(long)delay);
            }
            reports++;
        }
    }
    if(snd_pcm_drain(pcm)<0)goto out;
    result=stopped||!input_eof||count||changes<5||audio_sent<48000*19;
    printf("QUEUED_UNIQUE indices=%u (bounded index table0..1023)\n",queued_unique);
    printf("ONBOARD audio_frames=%llu max_sampled_drift_ms=%.1f\n",(unsigned long long)audio_sent,max_drift);
    printf("VIDEO trial: bytes=%u queued=%u late_dropped=%u displayed-index changes=%u last=%u result=%d\n",bytes,queued,dropped,changes,last,result);
out:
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
