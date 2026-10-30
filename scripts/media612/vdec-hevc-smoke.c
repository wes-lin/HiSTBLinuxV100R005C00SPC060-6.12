/* Isolated HEVC stream decode/VPSS trial, without WIN or audio. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "hi_common.h"
#include "hi_mpi_vdec.h"
#include "mpi_mmz.h"

#define CALL(expr) do { ret = (expr); printf("%s: %#x\n", #expr, ret); \
    if (ret != HI_SUCCESS) goto out; } while (0)
#define CLEANUP(expr) do { ret = (expr); printf("%s: %#x\n", #expr, ret); \
    if (ret != HI_SUCCESS) result = 1; } while (0)

static int dump_luma(const HI_DRV_VIDEO_FRAME_S *frame, const char *path)
{
    HI_U32 phys = frame->stBufAddr[0].u32PhyAddr_Y;
    HI_U32 stride = frame->stBufAddr[0].u32Stride_Y, mapped_phys, remaining;
    unsigned char *memory;
    FILE *file;
    int result = 0;

    if (frame->ePixFormat != HI_DRV_PIX_FMT_NV21 || !frame->u32Width || frame->u32Width > 1920 ||
        !frame->u32Height || frame->u32Height > 1080 || stride < frame->u32Width || stride > 16384) return 1;
    memory = HI_MPI_MMZ_Map(phys, HI_FALSE);
    if (!memory) return 1;
    if (HI_MPI_MMZ_GetPhyAddr(memory, &mapped_phys, &remaining) || mapped_phys != phys ||
        remaining < stride * (frame->u32Height - 1) + frame->u32Width) { result = 1; goto unmap; }
    file = fopen(path, "wb");
    if (!file) { result = 1; goto unmap; }
    if (fprintf(file, "P5\n%u %u\n255\n", frame->u32Width, frame->u32Height) < 0) result = 1;
    for (unsigned y = 0; y < frame->u32Height; y++)
        if (fwrite(memory + y * stride, 1, frame->u32Width, file) != frame->u32Width) result = 1;
    if (fclose(file)) result = 1;
unmap:
    if (HI_MPI_MMZ_Unmap(phys)) result = 1;
    printf("luma dump: %s, phys=%#x stride=%u result=%d\n", path, phys, stride, result);
    return result;
}

int main(int argc, char **argv)
{
    HI_HANDLE channel = HI_INVALID_HANDLE, port = HI_INVALID_HANDLE;
    HI_UNF_AVPLAY_OPEN_OPT_S opt = {HI_UNF_VCODEC_DEC_TYPE_NORMAL,
        HI_UNF_VCODEC_CAP_LEVEL_D1, HI_UNF_VCODEC_PRTCL_LEVEL_H264};
    HI_UNF_AVPLAY_I_FRAME_S input;
    HI_DRV_VPSS_PORT_CFG_S cfg;
    HI_DRV_VIDEO_FRAME_PACKAGE_S frames;
    HI_UNF_VCODEC_ATTR_S attr;
    VDEC_ES_BUF_S es;
    FILE *file;
    long size;
    HI_S32 ret = HI_FAILURE;
    int sys = 0, init = 0, stream = 0, running = 0, result = 1;
    unsigned received = 0, wanted = 1, width = 320, height = 240, outputs = 0;
    HI_U32 indices[300];

    if ((argc != 2 && argc != 3 && argc != 6) ||
        (argc >= 3 && strcmp(argv[2], "--isolate") && strcmp(argv[2], "--stream")) ||
        (argc == 6 && strcmp(argv[2], "--stream"))) {
        fprintf(stderr, "Usage: %s input.h265 [--isolate|--stream [width height frames]]\n", argv[0]); return 2;
    }
    if (argc == 6) {
        char *end;
        unsigned long values[3];
        for (unsigned i = 0; i < 3; i++) {
            values[i] = strtoul(argv[i + 3], &end, 10);
            if (!*argv[i + 3] || *end || !values[i] || values[i] > 1920) return 2;
        }
        width = values[0]; height = values[1]; wanted = values[2];
        if (height > 1080 || wanted > 300) return 2;
        opt.enCapLevel = HI_UNF_VCODEC_CAP_LEVEL_FULLHD;
    }
    if (argc < 3 || strcmp(argv[2], "--stream")) return 2;
    setvbuf(stdout, NULL, _IONBF, 0);
    memset(&input, 0, sizeof(input));
    file = fopen(argv[1], "rb");
    if (!file) { perror("fopen"); return 1; }
    if (fseek(file, 0, SEEK_END) || (size = ftell(file)) <= 0 || size > 1048576 ||
        fseek(file, 0, SEEK_SET)) { fclose(file); return 1; }
    input.pu8Addr = malloc((size_t)size);
    if (!input.pu8Addr) { fclose(file); return 1; }
    if (fread(input.pu8Addr, 1, (size_t)size, file) != (size_t)size) {
        fclose(file); free(input.pu8Addr); return 1;
    }
    fclose(file);
    input.u32BufSize = (HI_U32)size;
    input.enType = HI_UNF_VCODEC_TYPE_HEVC;
    if (argc == 2 || strcmp(argv[2], "--isolate")) {
        CALL(HI_SYS_Init()); sys = 1;
    } else {
        puts("DIAGNOSTIC: global SDK init skipped; this does not validate HI_SYS_Init");
    }
    CALL(HI_MPI_VDEC_Init()); init = 1;
    CALL(HI_MPI_VDEC_AllocChan(&channel, &opt));
    CALL(HI_MPI_VDEC_ChanBufferInit(channel, 1048576, HI_INVALID_HANDLE));
    stream = 1;
    CALL(HI_MPI_VDEC_CreatePort(channel, &port, VDEC_PORT_HD));
    CALL(HI_MPI_VDEC_SetPortType(channel, port, VDEC_PORT_TYPE_MASTER));
    CALL(HI_MPI_VDEC_GetPortAttr(channel, port, &cfg));
    cfg.s32OutputWidth = 0;
    cfg.s32OutputHeight = 0;
    cfg.eFormat = HI_DRV_PIX_FMT_NV21;
    CALL(HI_MPI_VDEC_SetPortAttr(channel, port, &cfg));
    CALL(HI_MPI_VDEC_EnablePort(channel, port));
    if (argc >= 3 && !strcmp(argv[2], "--stream")) {
        if (argc == 3) wanted = 25;
        CALL(HI_MPI_VDEC_GetChanAttr(channel, &attr));
        attr.enType = HI_UNF_VCODEC_TYPE_HEVC;
        CALL(HI_MPI_VDEC_SetChanAttr(channel, &attr));
        CALL(HI_MPI_VDEC_ChanStart(channel)); running = 1;
        memset(&es, 0, sizeof(es));
        CALL(HI_MPI_VDEC_ChanGetBuffer(channel, input.u32BufSize, &es));
        if (es.u32BufSize < input.u32BufSize) goto out;
        memcpy(es.pu8Addr, input.pu8Addr, input.u32BufSize);
        es.u32BufSize = input.u32BufSize;
        es.u64Pts = 0;
        CALL(HI_MPI_VDEC_ChanPutBuffer(channel, &es));
        CALL(HI_MPI_VDEC_SetEosFlag(channel));
    } else {
        CALL(HI_MPI_VDEC_ChanIFrameDecode(channel, &input, HI_TRUE));
    }
    result = 0;
    for (unsigned attempt = 0; attempt < 150 && received < wanted; attempt++) {
        memset(&frames, 0, sizeof(frames));
        ret = HI_MPI_VDEC_ReceiveFrame(channel, &frames, 100);
        if (ret) { usleep(10000); continue; }
        if (!frames.u32FrmNum || frames.u32FrmNum > DEF_HI_DRV_FRAME_PACKAGE_MAX_FRAME_NUMBER) {
            result = 1; break;
        }
        for (unsigned i = 0; i < frames.u32FrmNum; i++) {
            HI_DRV_VIDEO_FRAME_S *f = &frames.stFrame[i].stFrameVideo;
            unsigned seen;
            for (seen = 0; seen < received; seen++)
                if (indices[seen] == f->u32FrameIndex) break;
            printf("output %u: %ux%u format=%u index=%u progressive=%u field=%u rate=%u duplicate=%u\n",
                   outputs++, f->u32Width, f->u32Height, f->ePixFormat, f->u32FrameIndex,
                   f->bProgressive, f->enFieldMode, f->u32FrameRate, seen < received);
            if (f->u32Width != width || f->u32Height != height) result = 1;
            if (!received && getenv("HISTB_VDEC_DUMP"))
                result |= dump_luma(f, getenv("HISTB_VDEC_DUMP"));
            ret = HI_MPI_VDEC_ReleaseFrame(frames.stFrame[i].hport, f);
            if (ret) { printf("ReleaseFrame: %#x\n", ret); result = 1; }
            if (seen == received && received < 300) indices[received++] = f->u32FrameIndex;
        }
    }
    printf("Received %u/%u unique indices, %u output frames\n", received, wanted, outputs);
    if (received < wanted) result = 1;
out:
    if (running) CLEANUP(HI_MPI_VDEC_ChanStop(channel));
    if (port != HI_INVALID_HANDLE) {
        CLEANUP(HI_MPI_VDEC_DisablePort(channel, port));
        CLEANUP(HI_MPI_VDEC_DestroyPort(channel, port));
    }
    if (stream) CLEANUP(HI_MPI_VDEC_ChanBufferDeInit(channel));
    if (channel != HI_INVALID_HANDLE) CLEANUP(HI_MPI_VDEC_FreeChan(channel));
    if (init) CLEANUP(HI_MPI_VDEC_DeInit());
    if (sys) CLEANUP(HI_SYS_DeInit());
    free(input.pu8Addr);
    printf("%s: VDEC/VPSS decode smoke\n", result ? "FAIL" : "PASS");
    return result;
}
