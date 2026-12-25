/* Lower LCD ownership and scene overlays for CS_Search_Rabbit / CS_Search_Tips. */
#include "original_search.h"
#include "notebook_data.h"

enum { READING=1, REWARD, RECEIPT, ROOM_EXIT };
enum { TARGET_NONE=-1, TARGET_BOOK=12 };

static unsigned loose_note(const StorySave *p)
{
    unsigned free[NOTE_COUNT],n=0;
    for (unsigned i=0;i<NOTE_COUNT;++i)
        if (!notes[i].painting && !(p->tips&(2u<<i))) free[n++]=i;
    return n ? free[(p->seed^(p->seed>>16))%n]+1 : 0;
}

static void visit_notebook(App *s)
{
    const StorySave *save=&s->story.save;
    bool room=save->inspected&IN_FAM_ROOM;
    /* Only reachable points in the active zone. Roll independently of
     * cards and soul offers so loading a visit preserves its placement. */
    static const unsigned bar[]={0,1,4,7},bedroom[]={2,6};
    u32 roll=save->seed*1664525u+1013904223u;
    unsigned rabbit=room ? bedroom[roll>>31] : s->story.lower ? 5 : bar[roll>>30];
    s->book=(Notebook){.rabbit=rabbit,.target=TARGET_NONE};
    if (room) s->hub.player=(Walker){-3.2f,-.85f,-1.57079633f,-.2173f};
    debug_log("PGSD rabbit=%s\n",discoveries[rabbit].name);
}

static bool can_find(const App *s)
{
    return !s->frontend && !s->paused && s->story.state==FLOW_SEARCH &&
           s->story.control && !entry_pending() && !original_events_busy();
}

static void locate_notebook(App *s)
{
    Notebook *b=&s->book;
    if (!can_find(s) || b->mode) {
        b->target=TARGET_NONE;
        b->visible=false;
        b->cached=false;
        return;
    }
    const StorySave *save=&s->story.save;
    bool room=save->inspected&IN_FAM_ROOM;
    float eye[3],look[3];
    original_scene_camera(eye,look);
    if (b->cached && !memcmp(b->eye,eye,sizeof eye) && !memcmp(b->look,look,sizeof look)) return;
    b->cached=true;
    memcpy(b->eye,eye,sizeof eye);memcpy(b->look,look,sizeof look);
    int previous=b->target;
    b->target=TARGET_NONE;
    b->visible=false;
    float dir[3],from[3],d[3],dist=0;
    const SearchPoint *point=&discoveries[b->rabbit];
    for (unsigned i=0;i<3;++i) {
        dir[i]=look[i]-eye[i];
        from[i]=eye[i]-(i==1 ? .10f : 0);
        d[i]=point->center[i]-eye[i];
        dist+=d[i]*d[i];
    }
    static const SearchTrace trace={1.f,.05f,{0,-.1f,0}};
    if (!(save->inspected&(room ? ROOM_RABBIT : FOUND_RABBIT)) && dist>.01f &&
        (s->story.challenge || loose_note(save))) {
        dist=sqrtf(dist);
        float dot=0;
        for (unsigned i=0;i<3;++i) { d[i]/=dist;dot+=dir[i]*d[i]; }
        if (dot>.60f && !original_scene_blocked(eye,d,dist-.20f,NULL,0)) {
            b->visible=true;
            if (dot>.76f && original_search_hit(point,from,dir,&trace)>=0)
                b->target=b->rabbit;
        }
    }
    if (b->target<0 && room && original_search_hit(&discoveries[11],from,dir,&trace)>=0)
        b->target=11;
    if (b->target<0 && !s->story.challenge) {
        unsigned art=room ? 0 : s->story.lower ? 1 : 2;
        unsigned bit=2u<<(8+3*art);
        if ((!art || (save->tips&(bit>>3))) &&
            original_search_hit(&discoveries[8+art],from,dir,&trace)>=0) b->target=8+art;
    }
    if (b->target<0 && !room && original_outlines_book()) b->target=TARGET_BOOK;
    if (previous!=b->target && b->target>=0) {
        if (b->target!=TARGET_BOOK)
            audio_play_named("/Game/Bacchus/Audio/SE/SearchFocus",AUDIO_EFFECT);
        debug_log("PGSD examine=%d\n",b->target);
    }
}

static void book_open(App *s)
{
    Notebook *b=&s->book;
    StoryFlow *flow=&s->story;
    if (b->target==TARGET_BOOK) {
        b->mode=READING;
        b->row=0;
        while (b->row<NOTE_COUNT && !(flow->save.tips&(2u<<b->row))) ++b->row;
        if (b->row==NOTE_COUNT) b->row=0;
        audio_play_named("/Game/Bacchus/Audio/SE/Book_Open",AUDIO_EFFECT);
    } else if (b->target==11) {
        b->mode=ROOM_EXIT;
        b->row=1;
    } else if (b->target>=0) {
        bool rabbit=b->target<8;
        if (!rabbit) {
            if (!story_painting(flow,b->target-8)) audio_play(SFX_DENY);
            return;
        }
        unsigned note=rabbit ? flow->challenge ? 0 : loose_note(&flow->save) : 9u+3u*(b->target-8);
        if (!story_discover(flow,note,rabbit)) { audio_play(SFX_DENY);return; }
        b->row=note ? note-1 : NOTE_COUNT;
        b->mode=rabbit ? REWARD : RECEIPT;
        b->started=flow->now;
        b->stage=0;
        audio_play_named(rabbit ? "/Game/Bacchus/Audio/SE/TrickCardVanish" :
                                  "/Game/Bacchus/Audio/SE/Memo_Open",AUDIO_EFFECT);
    }
    b->target=TARGET_NONE;
    b->cached=false;
    b->press=0;
}

static int book_hit(const Notebook *b,int x,int y)
{
    if (b->mode==RECEIPT) return 1;
    if (b->mode==ROOM_EXIT)
        return x>=50 && x<270 && y>=75 && y<165 ? (y<120 ? 4 : 5) : 0;
    if (b->mode!=READING) return 0;
    if (x>=198 && x<298 && y>=184 && y<217) return 1;
    if (x<28 || x>=292 || y<34 || y>=184) return 0;
    int row=(y-34)/25*3+(x-28)/88;
    return row<NOTE_COUNT ? 4+row : 0;
}

static void book_input(App *s,u32 keys)
{
    Notebook *b=&s->book;
    if (b->mode==REWARD) {
        unsigned age=s->story.now-b->started;
        if (age>=1100 && !b->stage) {
            audio_play_named("/Game/Bacchus/Audio/SE/GainCoins",AUDIO_EFFECT);
            b->stage=1;
        }
        if (age>=2100 && b->row==NOTE_COUNT) b->mode=0;
        else if (age>=4100) {
            audio_play_named("/Game/Bacchus/Audio/SE/Memo_Open",AUDIO_EFFECT);
            b->mode=RECEIPT;
        }
        return;
    }
    int tap=0;
    if (keys&~KEY_TOUCH) b->press=0;
    else if (hidKeysHeld()&KEY_TOUCH) {
        touchPosition p;hidTouchRead(&p);
        int target=book_hit(b,p.px,p.py);
        if (keys&KEY_TOUCH) b->press=target;
        else if (target!=b->press) b->press=0;
    } else {
        if (hidKeysUp()&KEY_TOUCH) tap=b->press;
        b->press=0;
    }
    if (tap==1 || (keys&KEY_B) || (b->mode==RECEIPT && (keys&KEY_A))) {
        b->mode=0;
        audio_play(SFX_CANCEL);
    } else if (b->mode==ROOM_EXIT) {
        if (keys&(KEY_UP|KEY_DOWN)) b->row^=1;
        if (tap>=4 || (keys&KEY_A)) {
            if (tap>=4) b->row=tap-4;
            b->mode=0;
            if (!b->row) {
                s->story.save.inspected&=~IN_FAM_ROOM;
                story_inspect(&s->story,0,false);
                lounge_warp(&s->hub.player,SPOT_TABLE);
                visit_notebook(s);
                audio_play_named("/Game/Bacchus/Audio/SE/CloseFamDoor",AUDIO_EFFECT);
            }
        }
    } else if (b->mode==READING) {
        int row=b->row;
        if (tap>=4) row=tap-4;
        else if ((keys&KEY_UP) && row>=3) row-=3;
        else if ((keys&KEY_DOWN) && row+3<NOTE_COUNT) row+=3;
        else if ((keys&KEY_LEFT) && row%3) --row;
        else if ((keys&KEY_RIGHT) && row%3!=2) ++row;
        if (row<0) row=0;
        if (row>=NOTE_COUNT) row=NOTE_COUNT-1;
        if (row!=(int)b->row) { b->row=row;audio_play(SFX_MOVE); }
    }
}

static void note_label(const char *text,float x,float y,u32 ink)
{
    ui_fit(text,x,y,180,13,ink);
}

static void book_lower(const App *s)
{
    const Notebook *b=&s->book;
    unsigned age=s->story.now-b->started;
    original_ui_page("lcd_battle",0,0,320,240);
    note_label("笔记",160,14,0xffd4ff92);
    if (b->mode==READING) {
        for (unsigned i=0;i<NOTE_COUNT;++i) {
            int cx=72+88*(i%3),cy=46+25*(i/3);
            bool open=s->story.save.tips&(2u<<i),focus=b->row==i;
            original_ui_button(focus,cx-42,cy-11,84,22);
            if (!open) C2D_DrawRectSolid(cx-42,cy-11,.5f,84,22,0x80000000u);
            const char *name=open ? notes[i].title : "? ? ? ? ?";
            ui_fit(name,cx,cy-1,79,10,focus ? 0xffffffff : 0xff312832);
        }
        original_ui_button(0,204,187,82,22);
        note_label("返回",245,198,0xff342532);
    } else if (b->mode==REWARD) {
        if (age>=700) {
            char text[40];
            snprintf(text,sizeof text,"%u   +50",(unsigned)s->story.save.coins-(age<1100 ? 50 : 0));
            original_ui_draw("coin",145,67,30,30,true);
            note_label(text,160,119,0xffffffff);
            if (age>=2100) note_label(discovery_title,160,158,0xffffffff);
        }
    } else if (b->mode==ROOM_EXIT) {
        for (unsigned i=0;i<2;++i) {
            original_ui_button(i==b->row,65,80+48*i,190,32);
            note_label(i ? "继续留在这里" : "返回酒吧",160,96+48*i,i==b->row ? 0xffffffff : 0xff342532);
        }
    } else {
        note_label(notes[b->row].painting ? notes[b->row].title : discovery_title,160,106,0xffffffff);
        original_ui_button(1,88,158,144,32);
        note_label("确定",160,174,0xffffffff);
    }
}

static void book_upper(const App *s)
{
    const Notebook *b=&s->book;
    if (b->mode==READING || b->mode==RECEIPT) {
        bool open=s->story.save.tips&(2u<<b->row);
        C2D_DrawRectSolid(0,0,.2f,400,240,0x98000000);
        original_ui_draw("/Game/Bacchus/Art/UI/Setting/Texture/DialogueBox_sub",20,17,360,206,false);
        note_label(open ? notes[b->row].title : "???",200,43,0xffd4ff92);
        if (open) ui_paragraph(notes[b->row].text,46,65,310,138,13,0xffffffff);
        return;
    }
    unsigned age=s->story.now-b->started;
    bool smoke=b->mode==REWARD && age<500;
    if (!b->visible && !smoke) return;
    const SearchPoint *rabbit=&discoveries[b->rabbit];
    const float *p=rabbit->center;
    const C3D_Mtx *vp=original_scene_view_projection();
    C3D_FVec q=Mtx_MultiplyFVec4(vp,FVec4_New(p[0],p[1],p[2],1));
    if (q.w<.1f) return;
    /* Per-eye perspective billboard. 340 pixels / 6.8686867 px per cm. */
    float x=200*(1-q.y/q.w),y=119.5f-112.5f*q.x/q.w;
    float size=112.5f*.495f*FVec3_Magnitude(vp->r[0])/q.w;
    char path[96]="/Game/Bacchus/Gameplay/Search/Rabbit/S_Rabbit_Temp";
    if (smoke) snprintf(path,sizeof path,"/Game/Bacchus/Gameplay/Search/Rabbit/S_RabbitSmoke_Temp_%02u",1+age*12/1000);
    original_ui_draw(path,x-size*.5f,y-size*.5f,size,size,true);
}
