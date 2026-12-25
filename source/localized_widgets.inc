/* The base sheet owns brushes, borders and focus state. These rectangles
 * are lower_menu.py's final LCD coordinates, also used for hit testing. */
static void fit_line(const char *text,float cx,float cy,float width,float px,uint32_t colour)
{
    float span=original_ui_text_width(text,px);
    if (span>width && px>10) {
        px=10;
        span=original_ui_text_width(text,px);
    }
    float scale=span>width ? width/span : 1;
    float x=cx-span*scale*.5f,y=cy-px*scale*.5f;
    if (primary.glyphs) pixel_text(text,x,y,span+1,px,colour,true,scale);
    else original_ui_text(text,x,y,width+1,px*scale,colour);
}

void ui_fit(const char *s,float cx,float cy,float w,float px,uint32_t colour)
{
    fit_line(ui_label(s),cx,cy,w,px,colour);
}

/* Cache word wrapping across eyes and stationary frames. Own the characters
 * because an applied language change releases the previous string table. */
typedef struct {
    char source[1024],lines[1060];
    unsigned offsets[32],count;
    int w,h,px;
    float scale;
} UiParagraph;

static void wrap_panel(UiParagraph *box,const char *s,int w,int h,int px)
{
    snprintf(box->source,sizeof box->source,"%s",s);
    box->w=w; box->h=h; box->px=px;
    char clean[1024];
    unsigned len=0;
    for (const char *p=box->source;*p;p++) {
        if (*p=='<') {
            const char *q=strchr(p,'>');
            if (q && q-p<80) { p=q;continue; }
        }
        if (*p!='\r') clean[len++]=*p;
    }
    clean[len]=0;
    for (int pass=0;pass<10;pass++) {
        int width=w+pass*w/8;
        box->count=0;
        unsigned used=0;
        for (char *p=clean;*p && box->count<32;) {
            while (*p==' ' || *p=='\n') p++;
            if (!*p) break;
            char *end=p,*space=NULL;
            float span=0;
            while (*end && *end!='\n') {
                char *next=end+1;
                while ((*next&0xc0)==0x80) next++;
                char keep=*next; *next=0;
                span+=original_ui_text_width(end,px);
                *next=keep;
                if (span>width && end!=p) {
                    if (space && space-p>(end-p)/2) end=space;
                    break;
                }
                if (*end==' ') space=end;
                end=next;
            }
            box->offsets[box->count++]=used;
            memcpy(box->lines+used,p,end-p);
            used+=end-p;
            box->lines[used++]=0;
            p=end;
        }
        box->scale=(float)w/width;
        if (!box->count || box->count*(px+2)*box->scale<=h) break;
        if (pass==9) box->scale=(float)h/(box->count*(px+2));
    }
}

void ui_paragraph(const char *s,int x,int y,int w,int h,int px,uint32_t colour)
{
    static UiParagraph cache[5];
    static unsigned cursor;
    const char *text=ui_label(s);
    UiParagraph *box=NULL;
    for (unsigned i=0;i<5;i++) {
        UiParagraph *b=&cache[i];
        if (w==b->w && h==b->h && px==b->px && !strcmp(b->source,text)) { box=b;break; }
    }
    if (!box) {
        box=&cache[cursor++%5];
        wrap_panel(box,text,w,h,px);
    }
    for (unsigned i=0;i<box->count;i++) {
        const char *row=box->lines+box->offsets[i];
        float top=y+i*(px+2)*box->scale;
        if (primary.glyphs) pixel_text(row,x,top,4096,px,colour,true,box->scale);
        else original_ui_text(row,x,top,w,px*box->scale,colour);
    }
}

static bool translated_layer(const char *s)
{
    return !strncmp(s,"lcd_title_",10) || !strncmp(s,"lcd_pause_",10) ||
           !strncmp(s,"lcd_volume_",11) || !strncmp(s,"lcd_trick_",10) ||
           !strncmp(s,"lcd_challenge_confirm_",22) ||
           !strcmp(s,"select_glass") || !strcmp(s,"status_check") || !strcmp(s,"status_back") ||
           !strcmp(s,"challenge_bonus") || !strcmp(s,"round_info");
}

static void translated_labels(const char *s,float x,float y,float opacity)
{
    const uint32_t paper=C2D_Color32(255,255,255,(unsigned)(255*opacity));
    const uint32_t pink=0xff5a00ffu, dark=0xff382938u, mint=0xff84cd2cu;
    if (strncmp(s,"lcd_",4)) {
        if (!strcmp(s,"select_glass")) ui_fit("选吧",x+200,y+198,124,13,paper);
        if (!strcmp(s,"status_check")) ui_fit("查看状态",x+362,y+127,68,10,paper);
        if (!strcmp(s,"status_back")) ui_fit("返回",x+335,y+205,66,10,paper);
        if (!strcmp(s,"challenge_bonus")) {
            ui_fit("挑战加成",200,y+154,115,8,paper);
            ui_fit("基础点数",134,y+170,30,7,paper);
            ui_fit("特殊酒",130,y+181,25,7,paper);
            ui_fit("同类",179,y+170,24,7,paper);
            ui_fit("查看手牌",362,y+108,65,8,paper);
        }
        if (!strcmp(s,"round_info")) ui_fit("TURN",335,y+57,54,8,paper);
        return;
    }
    unsigned focus=(unsigned)atoi(strrchr(s,'_')+1);
    if (strstr(s,"_quit_") || strstr(s,"_confirm_") || strstr(s,"pause_title")) {
        const char *prompt=strstr(s,"pause_title") ? "是否返回标题画面？\n当前轮进度将无法保存。" :
            strstr(s,"pause_quit") ? "是否退出游戏？\n当前轮进度将无法保存。" :
            strstr(s,"challenge") ? "要覆盖当前存档吗？" : "要退出游戏吗？";
        const char *line=ui_label(prompt),*split=strchr(line,'\n');
        if (split) {
            char first[256];
            snprintf(first,sizeof first,"%.*s",(int)(split-line),line);
            fit_line(first,160,63,238,13,paper);
            fit_line(split+1,160,85,238,13,paper);
        } else fit_line(line,160,74,238,13,paper);
        ui_fit("是",160,137,185,13,focus ? dark : paper);
        ui_fit("否",160,180,185,13,focus ? paper : dark);
    } else if (!strncmp(s,"lcd_title_",10)) {
        const char *items[]={"新游戏","继续游戏","地狱的99场对决","设置","鉴赏","退出游戏"};
        for (unsigned i=0;i<6;i++) ui_fit(items[i],160,37+32.5f*i,158,13,focus==i ? paper : pink);
    } else if (!strncmp(s,"lcd_volume_",11)) {
        ui_fit("设置",160,14,126,10,mint);
        ui_fit("默认",246,91,67,10,focus==6 ? paper : 0xffc9c4c9);
        ui_fit("更改声音设置",116,91,149,10,paper);
        const char *channels[]={"总音量","音效","背景音乐","语音"};
        for (unsigned i=0;i<4;i++) ui_fit(channels[i],96+128*(i%2),111+38*(i/2),117,10,paper);
    } else if (!strncmp(s,"lcd_trick_",10)) {
        ui_fit("酒诡",160,14,126,10,mint);
        ui_fit("返回",255,194,60,10,focus==10 ? paper : dark);
    } else {
        ui_fit("菜单",160,14,126,10,mint);
        ui_fit("等级",90,91,48,8,paper);
        const char *stats[]={"醉酒度上限","剩余生命（蜡烛数）","初始手牌数","手牌上限"};
        for (unsigned i=0;i<4;i++) ui_fit(stats[i],92,108+10*i,80,8,paper);
        ui_fit("灵魂",77,156,51,8,paper);
        const char *items[]={"酒诡","设置","标题画面","退出游戏","返回"};
        for (unsigned i=0;i<5;i++)
            ui_fit(items[i],i==4 ? 255 : 233,i==4 ? 194 : 91+24.5f*i,
                   i==4 ? 59 : 92,10,focus==i ? paper : dark);
    }
}
