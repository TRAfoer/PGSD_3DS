#pragma once
#include "original_ui.h"
#include <math.h>
#include <string.h>

/* The largest complete Chinese strike in font.pgf. The text box leaves
 * room for the wait glyph, the edge of the LCD and the corner menu. */
enum { CAPTION_PX=13, CAPTION_STEP=16, CAPTION_WIDTH=348, CAPTION_ROWS=13 };
typedef struct {
    char text[4096+CAPTION_ROWS];
    unsigned count;
    struct { unsigned start; float width; } row[CAPTION_ROWS];
} Caption;

static bool caption_closing(const char *s)
{
    /* Keep Chinese stops, commas, closing quotes and ellipses off the
     * beginning of a newly wrapped line. Authored breaks have priority. */
    static const char stops[]="\u3002\uff0c\uff01\uff1f\u3001\uff1a\uff1b\u2026\u201d\u300d\uff09";
    if ((unsigned char)s[0]<128) return *s && strchr(".,!?:;)",*s);
    for (const char *p=stops;*p;p+=3)
        if (!strncmp(p,s,3)) return true;
    return false;
}

/* Called when the VM changes speakers or text, never per eye. Preserve
 * authored lines. Balance overwide lines instead of orphaning one glyph. */
static void caption_layout(Caption *out,const char *src)
{
    unsigned used=0;
    out->count=0;
    while (*src && out->count<CAPTION_ROWS) {
        size_t len=strcspn(src,"\n");
        if (used+len+1>sizeof out->text) break;
        char *line=out->text+used;
        memcpy(line,src,len);
        line[len]=0;
        float width=original_ui_text_width(line,CAPTION_PX);
        if (width>CAPTION_WIDTH) {
            float target=width/ceilf(width/CAPTION_WIDTH);
            size_t split=0,word=0;
            for (size_t i=1;i<len;++i) {
                if ((line[i]&0xc0)==0x80) continue;
                char next=line[i];
                line[i]=0;
                float part=original_ui_text_width(line,CAPTION_PX);
                line[i]=next;
                if (part>CAPTION_WIDTH) break;
                split=i;
                if (line[i-1]==' ' && part>=target*.70f) word=i;
                if (part>=target && !caption_closing(line+i)) {
                    if (word) split=word;
                    break;
                }
            }
            if (!split) break;
            len=split;
            line[len]=0;
            width=original_ui_text_width(line,CAPTION_PX);
        }
        out->row[out->count].start=used;
        out->row[out->count++].width=width;
        used+=len+1;
        src+=len;
        if (*src=='\n') ++src;
    }
}
