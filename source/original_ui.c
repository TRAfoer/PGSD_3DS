#include "original_ui.h"
#include "asset_root.h"
#include "packed_image.h"

#include <citro2d.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "pixel_font.h"
#include "cached_file.h"
#include "texture_blocks.h"
#ifdef __3DS__
#include "ribbon_cache.h"
#endif

enum { MAX_PAGES = 24, MAX_RECORDS = 1024 };
typedef struct { uint32_t id; uint16_t page, index, width, height; } ArtRecord;
typedef struct { uint32_t id; char file[32]; uint16_t x,y,w,h; } WidgetRecord;
_Static_assert(sizeof(WidgetRecord)==44 && offsetof(WidgetRecord,x)==36,"Widget index ABI");
typedef struct { uint32_t id; char file[24]; } ImageRecord;
typedef struct { char magic[8]; uint32_t width,height,tw,th,size; } ImageHeader;
typedef struct { uint32_t id; C3D_Tex texture; Tex3DS_SubTexture subtexture; bool used; } StillImage;
static C2D_SpriteSheet pages[MAX_PAGES];
static bool used[MAX_PAGES];
static ArtRecord *records;
static uint32_t record_count, page_count;
static WidgetRecord *widget_records;
static uint32_t widget_count;
#ifdef PGSD_DUAL_MENU
/* A title plus two choice brushes, or a page plus one confirmation.
 * Never evict a pinned upper HUD to open a dialog on the lower screen. */
enum { HUD_SLOTS=8, WIDGET_CACHE=HUD_SLOTS+3 };
#else
enum { HUD_SLOTS=8, WIDGET_CACHE=HUD_SLOTS };
#endif
static C2D_SpriteSheet widget_sheets[WIDGET_CACHE];
static uint32_t widget_ids[WIDGET_CACHE];
static bool widget_used[WIDGET_CACHE];
static C2D_Font font;
static C2D_TextBuf text_buffer;
static float font_normalization=1.0f, font_cjk_pixels=18.0f;
static ImageRecord *image_records;
static uint32_t image_count;
static StillImage stills[2];
static bool available;

static uint32_t hash_id(const char *id)
{
    uint32_t hash = 2166136261u;
    for (const unsigned char *p=(const unsigned char *)id; *p; ++p)
        hash = (hash ^ *p)*16777619u;
    return hash;
}

/* Only the main thread reads the archive. Avoid reopening an SD path on
 * each first appearance of a widget. No texture pixels live in RomFS. */
#ifdef PGSD_BATTLE_TOUCH
typedef struct { u32 id,offset,size; } SheetEntry;
static SheetEntry sheet_index[256];
static unsigned sheet_count;
static FILE *sheet_file;
static bool open_sheets(void)
{
    sheet_file=fopen(PGSD_PAYLOAD "original/ui/sheets.bin","rb");
    char version[4];
    if (!sheet_file || fread(version,1,4,sheet_file)!=4 || memcmp(version,"UI01",4) ||
        fread(&sheet_count,4,1,sheet_file)!=1 || !sheet_count || sheet_count>256 ||
        fread(sheet_index,sizeof(*sheet_index),sheet_count,sheet_file)!=sheet_count) return false;
    return true;
}
#endif

static C2D_SpriteSheet load_sheet(const char *name)
{
#ifdef PGSD_BATTLE_TOUCH
    u32 id=hash_id(name);
    for (unsigned i=0;i<sheet_count;++i) {
        const SheetEntry *e=&sheet_index[i];
        if (e->id!=id) continue;
        if (!sheet_file || !e->size || e->size>524288 || e->offset>0x7fffffff ||
            fseek(sheet_file,e->offset,SEEK_SET)) return NULL;
        void *data=malloc(e->size);
        if (!data) return NULL;
        C2D_SpriteSheet result=fread(data,1,e->size,sheet_file)==e->size ?
            C2D_SpriteSheetLoadFromMem(data,e->size) : NULL;
        free(data);
        return result;
    }
    return NULL;
#else
    char path[96];
    snprintf(path,sizeof(path),PGSD_PAYLOAD "original/ui/%s",name);
    return C2D_SpriteSheetLoad(path);
#endif
}

static const ArtRecord *find(const char *id)
{
    if (!available || !id) return NULL;
    uint32_t key = hash_id(id), lo=0, hi=record_count;
    while (lo < hi) {
        uint32_t mid=lo+(hi-lo)/2;
        if (records[mid].id < key) lo=mid+1;
        else hi=mid;
    }
    return lo < record_count && records[lo].id == key ? &records[lo] : NULL;
}

void original_ui_release_widgets(void)
{
    for (unsigned i=0; i<WIDGET_CACHE; ++i) {
        if (widget_sheets[i]) C2D_SpriteSheetFree(widget_sheets[i]);
        widget_sheets[i]=NULL;
        widget_ids[i]=0;
        widget_used[i]=false;
    }
}

void original_ui_close(void)
{
    available = false;
#ifdef PGSD_BATTLE_TOUCH
    if (sheet_file) fclose(sheet_file);
    sheet_file=NULL;
    sheet_count=0;
#endif
    for (unsigned i=0; i<MAX_PAGES; ++i) {
        if (pages[i]) C2D_SpriteSheetFree(pages[i]);
        pages[i] = NULL;
    }
    free(records);
    records = NULL;
    record_count = page_count = 0;
    free(widget_records);
    widget_records = NULL;
    widget_count = 0;
    original_ui_release_widgets();
    pixel_font_close();
    if (font) C2D_FontFree(font);
    font = NULL;
    if (text_buffer) C2D_TextBufDelete(text_buffer);
    text_buffer = NULL;
    free(image_records);
    image_records = NULL;
    image_count = 0;
    original_ui_release_stills();
}

void original_ui_release_stills(void)
{
    for (unsigned i=0; i<2; ++i) {
        if (stills[i].texture.data) C3D_TexDelete(&stills[i].texture);
        memset(&stills[i],0,sizeof(stills[i]));
    }
}

bool original_ui_init(void)
{
    if (available) return true;
    FILE *file = fopen("romfs:/original/ui/index.bin", "rb");
    if (!file) return false;
    char magic[8];
    bool ok = fread(magic,8,1,file) == 1 && !memcmp(magic,"PGSDUI01",8) &&
              fread(&record_count,4,1,file) == 1 && fread(&page_count,4,1,file) == 1 &&
              record_count && record_count <= MAX_RECORDS && page_count && page_count <= MAX_PAGES;
    if (ok) {
        records = calloc(record_count,sizeof(*records));
        ok = records && fread(records,sizeof(*records),record_count,file) == record_count && fgetc(file) == EOF;
    }
    fclose(file);
#ifdef PGSD_BATTLE_TOUCH
    if (ok) ok=open_sheets();
#endif
    if (ok) pages[0] = C2D_SpriteSheetLoad(PGSD_PAYLOAD "original/ui/page_000.t3x");
    ok = ok && pages[0];
    for (unsigned i=0; ok && i<record_count; ++i) {
        ArtRecord *r=&records[i];
        ok = r->page < page_count && (!r->page ? r->index < C2D_SpriteSheetCount(pages[0]) : true) && r->width && r->height &&
             (!i || records[i-1].id < r->id);
    }
    if (!ok) { original_ui_close(); return false; }
    file = fopen("romfs:/original/ui/widgets/index.bin","rb");
    if (file) {
        bool widget_ok = fread(magic,8,1,file) == 1 && !memcmp(magic,"PGSDWG0",7) &&
                         (magic[7]=='1' || magic[7]=='2') &&
                         fread(&widget_count,4,1,file) == 1 && widget_count <= 256;
        if (widget_ok) {
            widget_records = calloc(widget_count,sizeof(*widget_records));
            widget_ok=widget_records!=NULL;
            size_t bytes=magic[7]=='2' ? sizeof(WidgetRecord) : offsetof(WidgetRecord,x);
            for (unsigned i=0;widget_ok && i<widget_count;++i) {
                WidgetRecord *r=&widget_records[i];
                r->w=400;r->h=225;
                widget_ok=fread(r,bytes,1,file)==1 && r->x<r->w && r->y<r->h &&
                    (!i || r[-1].id<r->id);
            }
        }
        fclose(file);
        if (!widget_ok) { free(widget_records); widget_records=NULL; widget_count=0; }
    }
    if (!pixel_font_init()) font = C2D_FontLoad(PGSD_PAYLOAD "original/ui/font.bcfnt");
    if (font) {
        C2D_FontSetFilter(font,GPU_LINEAR,GPU_LINEAR);
        text_buffer = C2D_TextBufNew(2048);
        if (text_buffer) {
            /* Citro2D normalizes custom fonts to a 30-pixel glyph cell. FINF's
               height is a merged-font bounding box, not the drawn CJK size. */
            C2D_Text probe;
            C2D_TextFontParse(&probe,font,text_buffer,"梵");
            float line_height=0;
            C2D_TextGetDimensions(&probe,1.0f,1.0f,NULL,&line_height);
            FINF_s *info=C2D_FontGetInfo(font);
            font_normalization=line_height/info->lineFeed;
            int glyph=C2D_FontGlyphIndexFromCodePoint(font,0x68b5);
            charWidthInfo_s *metric=C2D_FontGetCharWidthInfo(font,glyph);
            if (metric && metric->glyphWidth) font_cjk_pixels=metric->glyphWidth*font_normalization;
            C2D_TextBufClear(text_buffer);
        }
    }
    file = fopen("romfs:/original/ui/images/index.bin","rb");
    if (file) {
        bool image_ok = fread(magic,8,1,file) == 1 && !memcmp(magic,"PGSDIM01",8) &&
                        fread(&image_count,4,1,file) == 1 && image_count <= 2048;
        if (image_ok) {
            image_records = calloc(image_count,sizeof(*image_records));
            image_ok = image_records && fread(image_records,sizeof(*image_records),image_count,file) == image_count;
        }
        fclose(file);
        if (!image_ok) { free(image_records); image_records=NULL; image_count=0; }
    }
    available = true;
    return true;
}

bool original_ui_available(void) { return available; }

void original_ui_begin_frame(void)
{
    memset(used,0,sizeof(used));
    /* A stationary lower LCD skips draws. Keep its sheets until another
     * component needs the slot, even if it hasn't drawn for several frames. */
    memset(widget_used,0,sizeof(widget_used));
    if (text_buffer) C2D_TextBufClear(text_buffer);
    for (unsigned i=0; i<2; ++i) stills[i].used=false;
}

static bool draw_still(const char *id,float x,float y,float width,float height,bool contain,
                       const C2D_ImageTint *tint)
{
    if (!image_records || !id) return false;
    uint32_t key=hash_id(id),lo=0,hi=image_count;
    while (lo < hi) {
        uint32_t mid=lo+(hi-lo)/2;
        if (image_records[mid].id < key) lo=mid+1;
        else hi=mid;
    }
    if (lo>=image_count || image_records[lo].id!=key) return false;
    unsigned slot=2;
    for (unsigned i=0; i<2; ++i)
        if (stills[i].texture.data && stills[i].id==key) slot=i;
    if (slot==2) {
        /* Prefer a free slot. Alternating overlays otherwise keep replacing
         * slot zero, even when the second slot has never been allocated. */
        for (unsigned i=0; i<2; ++i) if (!stills[i].texture.data) { slot=i;break; }
        if (slot==2) for (unsigned i=0; i<2; ++i) if (!stills[i].used) { slot=i; break; }
        if (slot==2) return false;
        StillImage *s=&stills[slot];
        if (s->texture.data) C3D_TexDelete(&s->texture);
        memset(s,0,sizeof(*s));
        AssetInput input=CACHED_INPUT(image_records[lo].file);
        if (!input.data) {
            char path[128];
            snprintf(path,sizeof(path),"romfs:/original/ui/images/%.23s.pgi",image_records[lo].file);
            input.file=fopen(path,"rb");
#ifndef PGSD_EMBEDDED_ASSETS
            if (!input.file) {
                snprintf(path,sizeof(path),"sdmc:/3ds/PGSD_3DS/assets/ui/images/%.23s.pgi",image_records[lo].file);
                input.file=fopen(path,"rb");
            }
#endif
            if (!input.file) return false;
        }
        ImageHeader h;
        bool ok=asset_header(&input,&h,sizeof h) && !memcmp(h.magic,"PGIMG001",8) &&
                h.width && h.height && h.tw>=h.width && h.th>=h.height && h.tw<=512 && h.th<=256 &&
                !(h.tw&(h.tw-1)) && !(h.th&(h.th-1)) && h.size==h.tw*h.th*2 && h.size<=512*256*2;
        if (ok) ok=C3D_TexInit(&s->texture,h.tw,h.th,GPU_RGBA4);
        if (ok) {
#ifdef PGSD_TEXTURE_LZ4
            if (input.file) ok=texture_blocks_read(input.file,s->texture.data,h.size);
            else
#endif
                ok=asset_payload(&input,s->texture.data,h.size);
        }
        if (input.file) fclose(input.file);
        if (!ok) {
            if (s->texture.data) C3D_TexDelete(&s->texture);
            memset(s,0,sizeof(*s));
            return false;
        }
        C3D_TexFlush(&s->texture);
        C3D_TexSetFilter(&s->texture,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(&s->texture,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
        s->subtexture=packed_region(h.width,h.height,h.tw,h.th);
        s->id=key;
    }
    StillImage *s=&stills[slot];
    s->used=true;
    float sx=width/s->subtexture.width,sy=height/s->subtexture.height;
    if (contain) {
        float scale=sx<sy?sx:sy;
        x+=(width-s->subtexture.width*scale)/2;
        y+=(height-s->subtexture.height*scale)/2;
        sx=sy=scale;
    }
    C2D_Image image={&s->texture,&s->subtexture};
    C2D_DrawImageAt(image,x,y,0.5f,tint,sx,-sy);
    return true;
}

static bool ensure_page(unsigned page)
{
    if (pages[page]) { used[page]=true; return true; }
    /* One resident common page plus at most one additional original art page.
       Only evict sheets unused since the frame synchronization barrier. */
    for (unsigned i=1; i<page_count; ++i) {
        if (!pages[i]) continue;
        if (used[i]) return false;
        C2D_SpriteSheetFree(pages[i]);
        pages[i] = NULL;
    }
    char path[64];
    snprintf(path,sizeof(path),"page_%03u.t3x",page);
    pages[page] = load_sheet(path);
    used[page] = pages[page] != NULL;
    return pages[page] != NULL;
}

static bool draw_art(const char *id,float x,float y,float width,float height,bool contain,
                     bool standalone,const C2D_ImageTint *tint)
{
    const ArtRecord *r=standalone ? NULL : find(id);
    if (width <= 0 || height <= 0) return false;
    if (!r) return draw_still(id,x,y,width,height,contain,tint);
    if (!ensure_page(r->page)) return false;
    if (r->index >= C2D_SpriteSheetCount(pages[r->page])) return false;
    float sx=width/r->width, sy=height/r->height;
    if (contain) {
        float scale=sx < sy ? sx : sy;
        x += (width-r->width*scale)/2;
        y += (height-r->height*scale)/2;
        sx=sy=scale;
    }
    C2D_Image image=C2D_SpriteSheetGetImage(pages[r->page],r->index);
    C2D_DrawImageAt(image,x,y,0.5f,tint,sx,sy);
    return true;
}

bool original_ui_key(const char *id,float cx,float cy,float height,float opacity)
{
    char label[96];
    snprintf(label,sizeof label,"%s@%u",id,height>120 ? 204u : 100u);
    C2D_ImageTint tint;
    C2D_AlphaImageTint(&tint,opacity);
    float x=cx-height*.5f,y=cy-height*.5f;
    /* Embedded builds carry the two exact LCD sizes. Keep the old atlas
     * fallback for external asset packs and for three simultaneous keys. */
    return draw_still(label,x,y,height,height,true,&tint) ||
           draw_art(id,x,y,height,height,true,false,&tint);
}

bool original_ui_draw(const char *id,float x,float y,float width,float height,bool contain)
{
    if (locale_current()>1 && !strcmp(id,"logo.zh")) id=locale_current()==2 ? "logo.jp" : "logo.en";
    return draw_art(id,x,y,width,height,contain,false,NULL);
}

bool original_ui_overlay(const char *id,float x,float y,float width,float height,float opacity,bool standalone)
{
    C2D_ImageTint tint;
    C2D_AlphaImageTint(&tint,opacity);
    return draw_art(id,x,y,width,height,false,standalone,&tint);
}

bool original_ui_page(const char *widget,float x,float y,float width,float height)
{
    return original_ui_layer(widget,x,y,width,height,1.0f);
}

/* Pixel rectangles in a shared sheet. Keep the pivot in full-card space
 * so the rank patch follows the same turn, squash and landing as the base. */
static bool tile(C2D_Image image,unsigned x,unsigned y,unsigned w,unsigned h,
                 const C2D_DrawParams *params)
{
    Tex3DS_SubTexture part=*image.subtex;
    if (x+w>part.width || y+h>part.height) return false;
    float u=(part.right-part.left)/part.width,v=(part.bottom-part.top)/part.height;
    part.left+=x*u; part.top+=y*v;
    part.right=part.left+w*u; part.bottom=part.top+h*v;
    part.width=w; part.height=h;
    image.subtex=&part;
    return C2D_DrawImage(image,params,NULL);
}

#include "localized_widgets.inc"

static bool load_layer(const char *widget,float x,float y,float width,float height,float opacity,bool prepare,int face,float angle)
{
    if (!available || !widget || width <= 0 || height <= 0) return false;
    uint32_t key=hash_id(widget), lo=0, hi=widget_count;
    while (lo < hi) {
        uint32_t mid=lo+(hi-lo)/2;
        if (widget_records[mid].id < key) lo=mid+1;
        else hi=mid;
    }
    if (lo >= widget_count || widget_records[lo].id != key) return false;
    bool translated=locale_current() && translated_layer(widget);
    if (translated) key^=0x80000000u;
    unsigned first=0,end=HUD_SLOTS;
#ifdef PGSD_DUAL_MENU
    if (widget_records[lo].w==320 || face>=0) { first=HUD_SLOTS;end=WIDGET_CACHE; }
#endif
    unsigned slot=end;
    for (unsigned i=first; i<end; ++i)
        if (widget_sheets[i] && widget_ids[i] == key) slot=i;
    if (slot==end) {
        /* Replace stale focus layers first. Keep the table across a
         * short pause if there is room in the existing three slots. */
        for (unsigned i=first; i<end; ++i) if (!widget_sheets[i]) { slot=i; break; }
        if (first && slot==end) {
            for (unsigned i=first; i<end; ++i) {
                if (widget_used[i] || (widget_sheets[i] && widget_ids[i]==hash_id("lcd_table"))) continue;
                slot=i;
                break;
            }
        }
        if (slot==end)
            for (unsigned i=first; i<end; ++i) if (!widget_used[i]) { slot=i; break; }
        if (slot==end) return false;
        if (widget_sheets[slot]) C2D_SpriteSheetFree(widget_sheets[slot]);
        char path[96];
        snprintf(path,sizeof(path),"widgets/%.31s.t3x",widget_records[lo].file);
        if (translated) {
            snprintf(path,sizeof path,"romfs:/locale/%.48s.t3x",widget);
            widget_sheets[slot]=C2D_SpriteSheetLoad(path);
        } else widget_sheets[slot]=load_sheet(path);
        if (widget_sheets[slot] && (key==hash_id("card_faces") || key==hash_id("draw_sources"))) {
            C2D_Image texture=C2D_SpriteSheetGetImage(widget_sheets[slot],0);
            C3D_TexSetFilter(texture.tex,GPU_LINEAR,GPU_LINEAR);
        }
        widget_ids[slot]=key;
        if (!widget_sheets[slot]) return false;
    }
    if (prepare) return true;
    widget_used[slot]=true;
    C2D_Image image=C2D_SpriteSheetGetImage(widget_sheets[slot],0);
    if (face>=0) {
        C2D_DrawParams params={{x+width*.5f,y+height*.5f,width,height},{width*.5f,height*.5f},.5f,angle};
        if (strcmp(widget,"card_faces")!=0) {
            if (!strcmp(widget,"draw_sources")) {
                if (face==13) return tile(image,256,0,192,192,&params);
                if (face==16) return tile(image,448,0,64,88,&params);
                if (face>=14) return tile(image,256+(face-14)*128,192,128,64,&params);
                return tile(image,face%4*64,face/4*64,64,64,&params);
            }
            unsigned size=image.subtex->width/4;
            return tile(image,face%4*size,face/4*size,size,size,&params);
        }
        /* runtime_widgets.pack_cards: one base per four variants, then 33
         * opaque rose strips. All four copies of the final status are equal. */
        unsigned group=face/4,rank=face%4;
        if (!tile(image,group%5*90,group/5*160,90,160,&params)) return false;
        if (!rank || group==11) return true;
        unsigned slot=group*3+rank-1;
        float sx=width/90,sy=height/160;
        params.center.x-=22*sx; params.center.y-=5*sy;
        params.pos.w=62*sx; params.pos.h=30*sy;
        return slot<16 ? tile(image,450,slot*30,62,30,&params) :
                         tile(image,180+(slot-16)%4*62,320+(slot-16)/4*30,62,30,&params);
    }
    float w=image.subtex->width,h=image.subtex->height;
    /* Texture dimensions may exclude transparent margins. Fit the original
     * viewport first, then place the cropped part at its recorded origin. */
    const WidgetRecord *r=&widget_records[lo];
    if (!r->w || !r->h || r->x+w>r->w || r->y+h>r->h) return false;
    w=r->w; h=r->h;
    float scale=width/w < height/h ? width/w : height/h;
    x+=r->x*scale; y+=r->y*scale;
    C2D_ImageTint tint;
    C2D_AlphaImageTint(&tint,opacity);
    C2D_DrawImageAt(image,x+(width-w*scale)/2,y+(height-h*scale)/2,0.5f,&tint,scale,scale);
    return true;
}

bool original_ui_layer(const char *widget,float x,float y,float width,float height,float opacity)
{
    if (!load_layer(widget,x,y,width,height,opacity,false,-1,0)) return false;
    if (locale_current() && translated_layer(widget)) translated_labels(widget,x,y,opacity);
    return true;
}

bool original_ui_soul(unsigned icon,unsigned ms,float x,float y,float size)
{
    if (icon>=13) return false;
    char sheet[16];
    snprintf(sheet,sizeof sheet,"soul_faces_%u",icon);
    return load_layer(sheet,x,y,size,size,1,false,(ms/125)%8,0);
}

void original_ui_known_ring(float cx,float cy,float width,float height)
{
    width*=.72f;height*=.72f; // Trimmed 576 of 800 source pixels.
    load_layer("draw_sources",cx-width/2,cy-height/2,width,height,1,false,13,0);
}

bool original_ui_table_art(unsigned cell,float x,float y,float w,float h,float angle)
{
    return cell<=16 && load_layer("draw_sources",x,y,w,h,1,false,(int)cell,angle);
}

bool original_ui_draw_source(unsigned source,float x,float y,float size)
{
    return source<13 && load_layer("draw_sources",x,y,size,size,1,false,(int)source,0);
}

bool original_ui_card(unsigned face,float x,float y,float width,float height,float angle)
{
    return face<48 && load_layer("card_faces",x,y,width,height,1,false,(int)face,angle);
}

void original_ui_prepare_table(bool challenge,const char *ribbon)
{
    load_layer("lcd_table",0,0,320,240,1,true,-1,0);
    if (challenge) load_layer("lcd_bonus_plate",0,0,320,240,1,true,-1,0);
    const ArtRecord *r=find(ribbon);
    if (r && ensure_page(r->page)) used[r->page]=false;
}

static unsigned utf8_character(const unsigned char *p,uint32_t *codepoint)
{
    if (*p<128) { *codepoint=*p; return 1; }
    unsigned count=(*p&0xe0)==0xc0 ? 2 : (*p&0xf0)==0xe0 ? 3 : (*p&0xf8)==0xf0 ? 4 : 0;
    if (!count) { *codepoint='?'; return 1; }
    uint32_t value=*p&((1u<<(7-count))-1);
    for (unsigned i=1; i<count; ++i) {
        if (!p[i] || (p[i]&0xc0)!=0x80) { *codepoint='?'; return 1; }
        value=(value<<6)|(p[i]&63);
    }
    *codepoint=value;
    return count;
}

float original_ui_text_width(const char *utf8,float pixels)
{
    if (primary.glyphs && utf8 && pixels>0) return pixel_text(utf8,0,0,0,pixels,0,false,1);
    if (!font || !utf8 || pixels<=0) return 0;
    float scale=pixels/font_cjk_pixels,line=0,maximum=0;
    const unsigned char *p=(const unsigned char *)utf8;
    while (*p) {
        if (*p=='<') {
            const unsigned char *end=(const unsigned char *)strchr((const char *)p,'>');
            if (end && end-p<80) { p=end+1;continue; }
        }
        uint32_t cp;
        p+=utf8_character(p,&cp);
        if (cp=='\n') {
            if (line>maximum) maximum=line;
            line=0;
        } else {
            int glyph=C2D_FontGlyphIndexFromCodePoint(font,cp);
            charWidthInfo_s *metric=C2D_FontGetCharWidthInfo(font,glyph);
            line+=metric ? metric->charWidth*font_normalization*scale : pixels;
        }
    }
    return line>maximum ? line : maximum;
}

bool original_ui_text(const char *utf8,float x,float y,float max_width,float pixels,uint32_t colour)
{
    if (primary.glyphs && utf8 && pixels>0 && max_width>0) {
        pixel_text(utf8,x,y,max_width,pixels,colour,true,1);
        return true;
    }
    if (!font || !text_buffer || !utf8 || max_width<=0 || pixels<=0) return false;
    float scale=pixels/font_cjk_pixels;
    char wrapped[2048];
    size_t length=0;
    float line_width=0;
    const unsigned char *p=(const unsigned char *)utf8;
    while (*p && length+8 < sizeof(wrapped)) {
        if (*p=='<') {
            const unsigned char *end=(const unsigned char *)strchr((const char *)p,'>');
            if (end && end-p<80) { p=end+1; continue; }
        }
        uint32_t cp;
        unsigned count=utf8_character(p,&cp);
        int glyph=C2D_FontGlyphIndexFromCodePoint(font,cp);
        charWidthInfo_s *metric=C2D_FontGetCharWidthInfo(font,glyph);
        float width=metric ? metric->charWidth*font_normalization*scale : pixels;
        if (cp=='\n') line_width=0;
        else if (line_width>0 && line_width+width>max_width) {
            wrapped[length++]='\n';
            line_width=0;
        }
        memcpy(wrapped+length,p,count);
        length+=count;
        p+=count;
        if (cp!='\n') line_width+=width;
    }
    wrapped[length]=0;
    C2D_Text text;
    const char *end=C2D_TextFontParse(&text,font,text_buffer,wrapped);
    if (!end) return false;
    C2D_TextOptimize(&text);
    C2D_DrawText(&text,C2D_WithColor,x,y,0.5f,scale,scale,colour);
    return true;
}

bool original_ui_button(unsigned state,float x,float y,float width,float height)
{
    static const char *const ids[]={"button.normal","button.focus","button.pressed"};
    return original_ui_draw(ids[state < 3 ? state : 0],x,y,width,height,false);
}

bool original_ui_dialogue(bool secondary,float x,float y,float width,float height)
{
    return original_ui_draw(secondary ? "dialogue.sub" : "dialogue.main",x,y,width,height,false);
}

void original_ui_fate_cup(bool selected,float x,float y,float angle)
{
    const ArtRecord *r=find(selected ? "cup.active" : "cup.idle");
    if (!r || !ensure_page(r->page)) return;
    C2D_Image image=C2D_SpriteSheetGetImage(pages[r->page],r->index);
    /* Both source frames live on transparent square canvases. The atlas
     * trims their margins, so give the lifted cup the same visible size. */
    C2D_DrawParams params={.pos={x,y,21,32},.center={10.5f,16},.angle=angle,.depth=.5f};
    C2D_DrawImage(image,&params,NULL);
}

bool original_ui_cup(bool selected,float x,float y,float width,float height)
{
    return original_ui_draw(selected ? "cup.active" : "cup.idle",x,y,width,height,true);
}

bool original_ui_number(int value,float cx,float cy,float height,bool focus)
{
    if (!available || height <= 0) return false;
    char text[16];
    snprintf(text,sizeof(text),"%d",value);
    float widths[16], total=0;
    size_t length=strlen(text);
    for (size_t i=0; i<length; ++i) {
        char id[32];
        if (text[i]=='-') snprintf(id,sizeof(id),"number.minus");
        else snprintf(id,sizeof(id),focus ? "number.focus.%c" : "number.%c",text[i]);
        const ArtRecord *r=find(id);
        if (!r) return false;
        if (text[i]=='-') {
            const ArtRecord *zero=find(focus ? "number.focus.0" : "number.0");
            widths[i]=zero ? height*zero->width/zero->height*.85f : height*.55f;
        } else widths[i]=height*r->width/r->height;
        total += widths[i]+1;
    }
    float x=cx-(total-1)/2;
    for (size_t i=0; i<length; ++i) {
        char id[32];
        if (text[i]=='-') snprintf(id,sizeof(id),"number.minus");
        else snprintf(id,sizeof(id),focus ? "number.focus.%c" : "number.%c",text[i]);
        const ArtRecord *r=find(id);
        float glyph_height=text[i]=='-' ? widths[i]*r->height/r->width : height;
        original_ui_draw(id,x,cy-glyph_height/2,widths[i],glyph_height,false);
        x += widths[i]+1;
    }
    return true;
}
