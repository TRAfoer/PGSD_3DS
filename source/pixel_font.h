#pragma once
#include "asset_root.h"
/* Private to original_ui.c. Shared A8 strikes and optional subtitle coverage. */
#include <math.h>
#include <zlib.h>

typedef struct { char magic[8]; uint32_t width,height,count,crc; } PixelFontHeader;
typedef struct {
    uint16_t code,x,y;
    uint8_t width,height;
    int8_t left,top;
    uint8_t advance,size;
} PixelGlyph;
_Static_assert(sizeof(PixelFontHeader)==24 && sizeof(PixelGlyph)==12,"PGFONT01 layout");

typedef struct { C3D_Tex atlas; PixelGlyph *glyphs; unsigned count; } PixelFont;
static PixelFont primary;
#ifdef PGSD_LOCALE
static PixelFont supplement;
#endif
static unsigned utf8_character(const unsigned char *p,uint32_t *codepoint);

static void pixel_release(PixelFont *font)
{
    if (font->atlas.data) C3D_TexDelete(&font->atlas);
    font->atlas=(C3D_Tex){0};
    free(font->glyphs);
    font->glyphs=NULL;
    font->count=0;
}

static bool pixel_load(PixelFont *font,const char *path,unsigned height)
{
    FILE *f=fopen(path,"rb");
    if (!f) return false;
    PixelFontHeader h;
    bool ok=fread(&h,sizeof(h),1,f)==1 && !memcmp(h.magic,"PGFONT01",8) &&
            h.width==1024 && h.height==height && h.count>0 && h.count<=16384;
    if (ok) {
        font->glyphs=malloc(h.count*sizeof(*font->glyphs));
        ok=font->glyphs && fread(font->glyphs,sizeof(*font->glyphs),h.count,f)==h.count;
    }
    for (unsigned i=0;ok && i<h.count;++i) {
        const PixelGlyph *g=font->glyphs+i;
        ok=g->size && g->size<=32 && g->x+g->width<=h.width && g->y+g->height<=h.height &&
           (!i || g[-1].code<g->code || (g[-1].code==g->code && g[-1].size<g->size));
    }
    if (ok) ok=C3D_TexInit(&font->atlas,h.width,h.height,GPU_A8);
    if (ok) ok=fread(font->atlas.data,1,font->atlas.size,f)==font->atlas.size && fgetc(f)==EOF;
    fclose(f);
    if (ok) {
        uint32_t crc=crc32(0,(const Bytef *)font->glyphs,h.count*sizeof(*font->glyphs));
        ok=crc32(crc,font->atlas.data,font->atlas.size)==h.crc;
    }
    if (!ok) { pixel_release(font);return false; }
    C3D_TexSetFilter(&font->atlas,GPU_NEAREST,GPU_NEAREST);
    C3D_TexSetWrap(&font->atlas,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
    C3D_TexFlush(&font->atlas);
    font->count=h.count;
    return true;
}

static const PixelGlyph *pixel_lookup(const PixelFont *font,uint32_t code,int size)
{
    unsigned lo=0,hi=font->count;
    while (lo<hi) {
        unsigned mid=lo+(hi-lo)/2;
        if (font->glyphs[mid].code<code) lo=mid+1;
        else hi=mid;
    }
    if (lo>=font->count || font->glyphs[lo].code!=code) return NULL;
    /* Candidates are adjacent and ordered by size. Prefer larger on a tie. */
    unsigned best=lo;
    for (unsigned i=lo+1;i<font->count && font->glyphs[i].code==code;++i) {
        if (abs(font->glyphs[i].size-size)>abs(font->glyphs[best].size-size)) break;
        best=i;
    }
    return &font->glyphs[best];
}

static void pixel_font_close(void)
{
    pixel_release(&primary);
#ifdef PGSD_LOCALE
    pixel_release(&supplement);
#endif
}

static bool pixel_font_init(void)
{
    if (!pixel_load(&primary,PGSD_PAYLOAD "original/ui/font.pgf",512)) return false;
#ifdef PGSD_LOCALE
    if (!pixel_load(&supplement,"romfs:/locale/extra.pgf",256)) {
        pixel_font_close();
        return false;
    }
#endif
    return true;
}

/* The measurement and draw passes use identical integer advances. Rich-text
 * tags consume no space. Sprite quads batch naturally on the shared texture. */
static unsigned pixel_text(const char *utf8,float x,float y,float limit,float pixels,
                           uint32_t colour,bool draw,float scale)
{
    const unsigned char *p=(const unsigned char *)utf8;
    int size=pixels<6.5f ? 6 : pixels<8 ? 8 : pixels>=18 ? 18 : (int)lroundf(pixels);
    /* The two large counter strikes cover digits and a few HUD literals.
     * Keep mixed-language runs on a common, fully populated strike. */
    if (size>13) {
        for (const unsigned char *q=p;*q;++q)
            if (*q>=128) { size=13;break; }
    }
    int left=(int)lroundf(x),top=(int)lroundf(y+pixels*.5f-size*.5f);
    unsigned line=0,longest=0;
    int height=size;
    C2D_ImageTint tint;
    if (draw) C2D_PlainImageTint(&tint,colour,1);
    while (*p) {
        if (*p=='<') {
            const unsigned char *end=(const unsigned char *)strchr((const char *)p,'>');
            if (end && end-p<80) { p=end+1;continue; }
        }
        uint32_t cp;
        p+=utf8_character(p,&cp);
        if (cp=='\r') continue;
        C3D_Tex *atlas=&primary.atlas;
        const PixelGlyph *g=NULL;
        if (cp!='\n') {
            int wanted=cp>=0x3000 && size<7 ? 7 : size;
            g=pixel_lookup(&primary,cp,wanted);
#ifdef PGSD_LOCALE
            if (!g && (g=pixel_lookup(&supplement,cp,wanted))) atlas=&supplement.atlas;
#endif
            if (!g) g=pixel_lookup(&primary,'?',wanted);
            if (!g) continue;
        }
        float ratio=1;
#ifdef PGSD_LOCALE
        if (g && atlas==&supplement.atlas && size<g->size) ratio=(float)size/g->size;
#endif
        unsigned advance=g ? (unsigned)(g->advance*ratio+.5f) : 0;
        if (!g || (draw && line && line+advance>limit)) {
            if (line>longest) longest=line;
            top+=height+2;
            height=size;
            line=0;
            if (!g) continue;
        }
        if (g->size>height && ratio==1) height=g->size;
        if (draw && g->width && g->height) {
            Tex3DS_SubTexture rect={g->width,g->height,g->x/1024.f,1-g->y/(float)atlas->height,
                                    (g->x+g->width)/1024.f,1-(g->y+g->height)/(float)atlas->height};
            C2D_Image image={atlas,&rect};
            C2D_DrawImageAt(image,left+(line+g->left*ratio)*scale,
                            top+((size-g->size*ratio)*.5f+g->top*ratio)*scale,
                            .5f,&tint,ratio*scale,ratio*scale);
        }
        line+=advance;
    }
    return line>longest ? line : longest;
}
