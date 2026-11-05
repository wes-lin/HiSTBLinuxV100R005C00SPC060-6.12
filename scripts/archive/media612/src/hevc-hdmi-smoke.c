/* Bounded HEVC ES -> VDEC/VPSS -> HDMI window trial.
 * Display timing is supplied by the already running display driver.
 * No audio or A/V synchronization is implied by this video-only tool.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <signal.h>
#include <time.h>
#include <sys/ioctl.h>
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
    unsigned char data[65536];
    FILE *input=NULL;
    HI_S32 ret;
    HI_BOOL original_show=HI_TRUE,hide=HI_FALSE;
    int sys=0,dec=0,winit=0,buf=0,run=0,attached=0,enabled=0,fb=-1,hidden=0,result=1,eos=0;
    unsigned seconds=8,bytes=0,reports=0,changes=0,last=~0U,queued=0;
    size_t count=0;
    double start=0;
    if(argc!=2&&argc!=3&&argc!=4) { fprintf(stderr,"Usage: %s input.h265 [24|25] [--small-window] (<=1080p, 8-second limit)\n",argv[0]);return 2; }
    if(argc>=3) {
        if(strcmp(argv[2],"24")&&strcmp(argv[2],"25"))return 2;
        fps.stSetFrmRate.u32fpsInteger=(unsigned)atoi(argv[2]);
    }
    setvbuf(stdout,NULL,_IONBF,0);
    signal(SIGINT,stop_trial);signal(SIGTERM,stop_trial);
    input=fopen(argv[1],"rb");if(!input){perror("input");return 1;}
    CHECK(HI_SYS_Init());sys=1;
    CHECK(HI_MPI_VDEC_Init());dec=1;
    CHECK(HI_MPI_WIN_Init());winit=1;
    CHECK(HI_MPI_VDEC_AllocChan(&ch,&opt));
    CHECK(HI_MPI_VDEC_ChanBufferInit(ch,2*1024*1024,HI_INVALID_HANDLE));buf=1;
    CHECK(HI_MPI_VDEC_GetChanAttr(ch,&attr));attr.enType=HI_UNF_VCODEC_TYPE_HEVC;
    CHECK(HI_MPI_VDEC_SetChanAttr(ch,&attr));
    CHECK(HI_MPI_VDEC_SetChanFrmRate(ch,&fps));
    CHECK(HI_MPI_VDEC_CreatePort(ch,&port,VDEC_PORT_HD));
    CHECK(HI_MPI_VDEC_SetPortType(ch,port,VDEC_PORT_TYPE_MASTER));
    wa.enDisp=HI_DRV_DISPLAY_1;wa.enARCvrs=HI_DRV_ASP_RAT_MODE_LETTERBOX;
    wa.stOutRect.s32Width=1280;wa.stOutRect.s32Height=720;
    if(argc==4) {
        if(strcmp(argv[3],"--small-window"))goto out;
        wa.stOutRect.s32X=213;wa.stOutRect.s32Y=120;
        wa.stOutRect.s32Width=854;wa.stOutRect.s32Height=480;
        puts("SMALL_WINDOW virtual=854x480 (display virtual screen 1280x720)");
    }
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
        if(!count&&!feof(input)) {
            count=fread(data,1,sizeof(data),input);
            if(ferror(input)){perror("read");goto out;}
        }
        if(!count&&feof(input)&&!eos) { CHECK(HI_MPI_VDEC_SetEosFlag(ch));eos=1; }
        if(count) {
            memset(&es,0,sizeof(es));
            ret=HI_MPI_VDEC_ChanGetBuffer(ch,(HI_U32)count,&es);
            if(!ret) {
                if(es.u32BufSize<count) goto out;
                memcpy(es.pu8Addr,data,count);es.u32BufSize=(HI_U32)count;
                es.u64Pts=bytes?~(HI_U64)0:0;
                CHECK(HI_MPI_VDEC_ChanPutBuffer(ch,&es));bytes+=(unsigned)count;count=0;
            } else usleep(5000);
        } else usleep(10000);
        memset(&frames,0,sizeof(frames));
        ret=HI_MPI_VDEC_ReceiveFrame(ch,&frames,0);
        if(!ret) {
            if(!frames.u32FrmNum||frames.u32FrmNum>DEF_HI_DRV_FRAME_PACKAGE_MAX_FRAME_NUMBER) goto out;
            for(unsigned i=0;i<frames.u32FrmNum;i++) {
                /* SetSource installs the VDEC release callback. After a successful
                 * QueueFrame the window owns this reference until ISR release.
                 */
                HI_DRV_VIDEO_FRAME_S *f=&frames.stFrame[i].stFrameVideo;
                do {
                    ret=HI_MPI_WIN_QueueFrame(win,f);
                    if(ret) usleep(5000);
                } while(ret&&!stopped&&now()-start<seconds);
                if(!ret) queued++;
                else {
                    for(unsigned j=i;j<frames.u32FrmNum;j++)
                        CLEAN(HI_MPI_VDEC_ReleaseFrame(frames.stFrame[j].hport,&frames.stFrame[j].stFrameVideo));
                    goto out;
                }
            }
        }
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
            reports++;
        }
    }
    result=stopped||!feof(input)||count||queued<25||last==~0U;
    printf("VIDEO trial: bytes=%u queued=%u displayed-index changes=%u last=%u result=%d\n",bytes,queued,changes,last,result);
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
    if(input) fclose(input);
    printf("%s: video window trial (screen confirmation required)\n",result?"FAIL":"PASS");return result;
}
