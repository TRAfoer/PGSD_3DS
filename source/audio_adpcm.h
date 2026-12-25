#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdbool.h>

/* DSP ADPCM, one 8-byte frame per channel, interleaved every 14 samples.
 * Decode on the audio worker: NDSP has no stereo ADPCM input and the two
 * sides must stay on a single playback clock. */
typedef struct {
    int16_t coef[2][16], hist[2][2], pending[28];
    unsigned start;
} AdpcmReader;

static inline bool adpcm_frame(const uint8_t *in,const int16_t *coef,int16_t hist[2],
                               int16_t *out,unsigned stride)
{
    unsigned predictor=in[0]>>4, exponent=in[0]&15;
    if (predictor>=8 || exponent>12) return false;
    int a=coef[predictor*2],b=coef[predictor*2+1],x=hist[0],y=hist[1];
    int scale=2048<<exponent;
    for (unsigned i=0;i<14;i++) {
        int v=(in[1+i/2]>>(i&1 ? 0 : 4))&15;
        int sample=((v>=8 ? v-16 : v)*scale+a*x+b*y+1024)>>11;
        if (sample>32767) sample=32767;
        if (sample< -32768) sample=-32768;
        y=x;x=sample;
        out[stride*i]=(int16_t)x;
    }
    hist[0]=x;hist[1]=y;
    return true;
}

static inline bool adpcm_begin(AdpcmReader *d,FILE *f,unsigned channels)
{
    memset(d,0,sizeof *d);
    d->start=14;
    if (channels<1 || channels>2 || fread(d->coef,32,channels,f)!=channels) return false;
    for (unsigned i=0;i<16*channels;i++) {
        int v=d->coef[i/16][i%16];
        if (v< -8192 || v>8192) return false;
    }
    return true;
}

static inline unsigned adpcm_read(AdpcmReader *d,FILE *f,unsigned channels,int16_t *out,unsigned count)
{
    unsigned done=0;
    if (d->start<14) {
        unsigned n=14-d->start;
        if (n>count) n=count;
        memcpy(out,d->pending+d->start*channels,n*channels*sizeof(int16_t));
        d->start+=n;
        done=n;
    }
    while (done<count) {
        uint8_t packet[64*16];
        unsigned blocks=(count-done+13)/14;
        if (blocks>64) blocks=64;
        if (fread(packet,8*channels,blocks,f)!=blocks) break;
        for (unsigned k=0;k<blocks;++k) {
            unsigned n=count-done;
            int16_t *dest=n<14 ? d->pending : out+done*channels;
            for (unsigned c=0;c<channels;++c)
                if (!adpcm_frame(packet+8*(k*channels+c),d->coef[c],d->hist[c],dest+c,channels))
                    return done;
            if (n<14) {
                memcpy(out+done*channels,d->pending,n*channels*sizeof(int16_t));
                d->start=n;
                return count;
            }
            done+=14;
        }
    }
    return done;
}
