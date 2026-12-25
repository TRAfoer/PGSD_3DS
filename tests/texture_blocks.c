/* Compile with PGSD_TEXTURE_LZ4 and the production decoder. Compare the two
 * private RomFS trees from standalone.py --compact and --compact512. */
#include "texture_blocks.h"
#include <assert.h>
#include <dirent.h>
#include <stdint.h>
#include <string.h>

static unsigned char expected[524288], actual[524288];

static unsigned compare(const char *base,const char *packed,const char *folder,
                        const char *suffix,unsigned offset)
{
    char path[1024];
    snprintf(path,sizeof path,"%s/%s",base,folder);
    DIR *d=opendir(path);
    assert(d);
    unsigned count=0;
    struct dirent *e;
    while ((e=readdir(d))) {
        size_t len=strlen(e->d_name);
        if (len<4 || strcmp(e->d_name+len-4,suffix)) continue;
        snprintf(path,sizeof path,"%s/%s/%s",base,folder,e->d_name);
        FILE *src=fopen(path,"rb");
        snprintf(path,sizeof path,"%s/%s/%s",packed,folder,e->d_name);
        FILE *dst=fopen(path,"rb");
        assert(src && dst);
        assert(fread(expected,1,offset,src)==offset && fread(actual,1,offset,dst)==offset);
        assert(!memcmp(expected,actual,offset));
        unsigned n=fread(expected,1,sizeof expected,src);
        assert(n && fgetc(src)==EOF && !ferror(src));
        assert(texture_blocks_read(dst,actual,n) && !memcmp(expected,actual,n));
        fclose(src);
        fclose(dst);
        ++count;
    }
    closedir(d);
    assert(count);
    return count;
}

int main(int argc,char **argv)
{
    assert(argc==3);
    unsigned ui=compare(argv[1],argv[2],"original/ui/images",".pgi",28);
    unsigned pages=compare(argv[1],argv[2],"sprites/pages",".pgt",8);
    static const unsigned char bad[][11]={
        "TXB0", "TXB1\x05", "TXB1\x04\0abc", "TXB1\x02\0\xff\xff", "TXB1\0\0junk"
    };
    const unsigned lengths[]={6,6,9,8,10};
    for (unsigned i=0;i<sizeof bad/sizeof *bad;++i) {
        FILE *f=tmpfile();
        assert(f && fwrite(bad[i],1,lengths[i],f)==lengths[i]);
        rewind(f);
        assert(!texture_blocks_read(f,actual,4));
        fclose(f);
    }
    printf("PASS. %u UI images and %u sprite pages byte-identical, invalid blocks rejected.\n",ui,pages);
}
