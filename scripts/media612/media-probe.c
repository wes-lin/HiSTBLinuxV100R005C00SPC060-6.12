/* Metadata-only probe using the board's existing FFmpeg3.2 ABI. */
#include <stdio.h>
#include <libavformat/avformat.h>
#include <libavutil/pixdesc.h>
int main(int argc,char **argv)
{
    AVFormatContext *f=NULL;
    if(argc!=2)return 2;
    av_register_all();
    if(avformat_open_input(&f,argv[1],NULL,NULL)<0)return 1;
    if(avformat_find_stream_info(f,NULL)<0){avformat_close_input(&f);return 1;}
    av_dump_format(f,0,argv[1],0);
    for(unsigned i=0;i<f->nb_streams;i++) {
        AVStream *s=f->streams[i];AVCodecContext *c=s->codec;
        AVRational rate=av_guess_frame_rate(f,s,NULL);
        printf("stream=%u codec=%s size=%dx%d pixfmt=%s fps=%d/%d sample_rate=%d channels=%d raw_bits=%d\n",
          i,avcodec_get_name(c->codec_id),c->width,c->height,
          av_get_pix_fmt_name(c->pix_fmt)?av_get_pix_fmt_name(c->pix_fmt):"none",
          rate.num,rate.den,c->sample_rate,c->channels,c->bits_per_raw_sample);
    }
    avformat_close_input(&f);return 0;
}
