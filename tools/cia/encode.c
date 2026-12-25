/* Host converter. grok.c is provided by the local CIA SDK. */
#include <stdlib.h>
#include <math.h>
#include "audio_adpcm.h"
void DSPCorrelateCoefs(const short*,int,short*);
void DSPEncodeFrame(short*,int,unsigned char*,const short [8][2]);

int encode(const int16_t *src,unsigned frames,unsigned channels,const char *path,double *stats)
{
    unsigned padded=(frames+13)/14*14;
    short *mono=calloc(padded,sizeof(short)),coef[2][16],pcm[2][16]={{0}};
    FILE *fp=fopen(path,"wb");
    if (!fp || !mono || !frames || channels<1 || channels>2) return 1;
    for (unsigned c=0;c<channels;c++) {
        for (unsigned i=0;i<frames;i++) mono[i]=src[i*channels+c];
        DSPCorrelateCoefs(mono,padded,coef[c]);
    }
    free(mono);
    if (fwrite(coef,32,channels,fp)!=channels) return 2;
    int16_t *ref=malloc(padded*channels*sizeof(short));
    if (!ref) return 3;
    for (unsigned i=0;i<padded;i+=14) for (unsigned c=0;c<channels;c++) {
        uint8_t frame[8];
        short *v=pcm[c];
        for (unsigned k=0;k<14;k++) v[k+2]=i+k<frames ? src[(i+k)*channels+c] : 0;
        DSPEncodeFrame(v,14,frame,(const short (*)[2])coef[c]);
        if (fwrite(frame,8,1,fp)!=1) return 4;
        v[0]=v[14];v[1]=v[15];
        for (unsigned k=0;k<14;k++) ref[(i+k)*channels+c]=v[k+2];
    }
    if (fclose(fp)) return 5;
    fp=fopen(path,"rb");
    int16_t out[8192*2];
    AdpcmReader reader;
    if (!fp || !adpcm_begin(&reader,fp,channels)) return 6;
    double energy=0,error=0;
    for (unsigned i=0;i<frames;) {
        unsigned n=frames-i;
        if (n>8192) n=8192;
        if (adpcm_read(&reader,fp,channels,out,n)!=n) return 7;
        for (unsigned j=0;j<n*channels;j++) {
            unsigned pos=i*channels+j;
            if (ref[pos]!=out[j]) return 8;
            double x=src[pos],e=out[j]-x;
            energy+=x*x;error+=e*e;
        }
        i+=n;
    }
    if (fgetc(fp)!=EOF || fseek(fp,0,SEEK_SET) || !adpcm_begin(&reader,fp,channels)) return 9;
    unsigned n=frames>8093 ? 8093 : frames;
    if (adpcm_read(&reader,fp,channels,out,n)!=n || memcmp(ref,out,n*channels*2)) return 10;
    stats[0]=energy;stats[1]=error;
    free(ref);
    fclose(fp);
    return 0;
}
