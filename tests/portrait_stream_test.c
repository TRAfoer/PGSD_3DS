/* Compare the actual packet reader with the pre-existing frame CRCs.
 * Pass the generated portrait.bin and the original media folder. */
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
static const char *bundle;
static FILE *test_open(const char *path,const char *mode)
{
    assert(!strcmp(path,"romfs:/media/portrait.bin"));
    return fopen(bundle,mode);
}
#define fopen test_open
#include "portrait_stream.h"
#undef fopen

int main(int argc,char **argv)
{
    assert(argc==3);
    bundle=argv[1];
    portraits_open();
    assert(portraits.file);
    unsigned char *buffer[2]={malloc(1048576),malloc(1048576)};
    assert(buffer[0] && buffer[1]);
    unsigned frames=0;
    unsigned char *gpu=malloc(1048576);
    assert(gpu);
    unsigned long long transferred=0,total=0;
    for (unsigned i=0;i<sizeof portrait_clips/sizeof *portrait_clips;++i) {
        const PortraitClip *c=portrait_clips+i;
        const PortraitPacket *p=portrait_find(c->id,c->count);
        assert(p && p->key);
        char path[1024];
        snprintf(path,sizeof path,"%s/%.16s.m3d",argv[2],c->id);
        FILE *file=fopen(path,"rb");
        assert(file && fseek(file,48,SEEK_SET)==0);
        for (unsigned j=0;j<c->count;++j) {
            unsigned index[4];
            assert(fread(index,sizeof index,1,file)==1 && index[2]<=1048576);
            unsigned char *dst=buffer[j&1];
            assert(portrait_decode(p,j,dst,index[2],j ? buffer[(j&1)^1] : NULL));
            assert(crc32(0,dst,index[2])==index[3]);
            total+=index[2];
            transferred+=portrait_publish(gpu,dst,index[2],&dirty);
            assert(!memcmp(gpu,dst,index[2]));
            if (j==c->count-1) {
                memset(dst,0x55,index[2]);
                assert(portrait_decode(p,j,dst,index[2],NULL));
                assert(crc32(0,dst,index[2])==index[3]);
            }
            ++frames;
        }
        fclose(file);
    }
    PortraitPacket damaged=portrait_packets[0];
    damaged.crc^=1;
    assert(!portrait_apply(&damaged,buffer[0],1048576));
    free(buffer[0]);
    free(buffer[1]);
    printf("Published %llu of %llu bytes\n",transferred,total);
    free(gpu);
    portraits_close();
    printf("PASS: %u frame CRCs, end-of-clip seeks and rejection of damaged packets\n",frames);
    return 0;
}
