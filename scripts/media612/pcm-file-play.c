/* Bounded PCM-file playback trial, linked against SDK alsa-lib 1.0.28.
 * The private hw opener avoids dependence on the board's ALSA config/plugins.
 * It is intentionally pinned to the bundled library's exact prototype.
 */
#include <alsa/asoundlib.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern int snd_pcm_hw_open(snd_pcm_t **, const char *, int, int, int,
                          snd_pcm_stream_t, int, int, int);

static void check(int ret, const char *op)
{
    if (ret < 0) {
        fprintf(stderr, "%s: %s\n", op, snd_strerror(ret));
        exit(1);
    }
}

int main(int argc, char **argv)
{
    snd_pcm_t *pcm;
    snd_pcm_hw_params_t *hw;
    snd_pcm_sw_params_t *sw;
    snd_pcm_uframes_t period = 1024, buffer = 8192;
    unsigned rate = 48000, seconds = 20;
    FILE *input;
    int16_t samples[2048];
    unsigned long sent = 0;
    int dir = 0, ret;

    if (argc != 2) { fprintf(stderr,"Usage: %s stereo-48k-s16le.pcm (20 seconds)\n",argv[0]); return 2; }
    input=fopen(argv[1],"rb"); if(!input){perror("PCM input");return 1;}
    if (!seconds || seconds > 30) return 2;
    setvbuf(stdout, NULL, _IONBF, 0);
    check(snd_pcm_hw_open(&pcm, "hw:0,0", 0, 0, -1,
                         SND_PCM_STREAM_PLAYBACK, 0, 0, 1), "open");
    snd_pcm_hw_params_alloca(&hw);
    snd_pcm_sw_params_alloca(&sw);
    check(snd_pcm_hw_params_any(pcm, hw), "hw any");
    check(snd_pcm_hw_params_set_access(pcm, hw, SND_PCM_ACCESS_RW_INTERLEAVED), "access");
    check(snd_pcm_hw_params_set_format(pcm, hw, SND_PCM_FORMAT_S16_LE), "format");
    check(snd_pcm_hw_params_set_channels(pcm, hw, 2), "channels");
    check(snd_pcm_hw_params_set_rate_near(pcm, hw, &rate, &dir), "rate");
    check(snd_pcm_hw_params_set_period_size_near(pcm, hw, &period, &dir), "period");
    check(snd_pcm_hw_params_set_buffer_size_near(pcm, hw, &buffer), "buffer");
    check(snd_pcm_hw_params(pcm, hw), "hw params");
    check(snd_pcm_sw_params_current(pcm, sw), "sw current");
    check(snd_pcm_sw_params_set_start_threshold(pcm, sw, buffer - period), "start threshold");
    check(snd_pcm_sw_params_set_avail_min(pcm, sw, period), "avail min");
    check(snd_pcm_sw_params(pcm, sw), "sw params");
    printf("PCM rate=%u period=%lu buffer=%lu; original audio PCM stereo, gain 0.25\n",
           rate, (unsigned long)period, (unsigned long)buffer);
    while (sent < (unsigned long)rate * seconds) {
        unsigned long frames = (unsigned long)rate * seconds - sent;
        if (frames > 1024) frames = 1024;
        size_t got = fread(samples, sizeof(int16_t) * 2, frames, input);
        if (got != frames) { fprintf(stderr, "short PCM input\n"); snd_pcm_close(pcm); fclose(input); return 1; }
        for (unsigned long i = 0; i < frames * 2; i++) samples[i] /= 4;
        unsigned long offset=0;
        while(offset<frames) {
            ret=(int)snd_pcm_writei(pcm,samples+offset*2,frames-offset);
            check(ret,"write (no automatic xrun recovery)");
            if(!ret){fprintf(stderr,"zero-length write\n");snd_pcm_close(pcm);fclose(input);return 1;}
            offset+=(unsigned)ret;
        }
        sent+=frames;
    }
    check(snd_pcm_drain(pcm), "drain");
    check(snd_pcm_close(pcm), "close");
    fclose(input);
    printf("PASS: wrote and drained %lu frames; audible output requires listener confirmation\n", sent);
    return 0;
}
