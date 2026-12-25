#include "goods_qr.h"
#define SET_MINT C2D_Color32(53,255,194,255)
#define SET_INK C2D_Color32(39,25,40,255)
#define SET_WHITE 0xffffffffu

static void settings_button(const char *text,int x,int y,int w,int h,bool focus)
{
    original_ui_button(focus,x-w/2,y-h/2,w,h);
    ui_fit(text,x,y-1,w-6,13,focus ? SET_WHITE : SET_INK);
}

static void settings_draw(const GameMenu *m)
{
    static const char *const tabs[]={"常规设置","声音设置","语言设置"};
    static const char *const actions[]={"默认","确定","返回"};
    static const char *const names[]={"简体中文","繁體中文","日本語","English","한국어","Français","Deutsch",
        "Polski","Русский","Português BR","Español ES","Español LAT","Italiano","Türkçe","ไทย"};
    const Preferences *p=&m->pending;
    if (m->tab!=1) {
        C2D_DrawRectSolid(29,30,.5f,262,181,C2D_Color32(23,19,25,255));
        original_ui_dialogue(true,29,30,262,181);
    }
    if (m->settings_error)
        centred("设置保存失败，请检查存储空间",160,42,13,0xff8282ff);
    else if (m->tab==2)
        ui_fit("界面与字幕",122,42,170,13,SET_WHITE);
    if (m->tab==2 && !m->settings_error)
        ui_fit("配音  JP",250,42,71,10,SET_MINT);
    else if (!m->settings_error && m->tab==0 && m->focus==GENERAL_ROWS-1)
        ui_fit("开启 3D 时自动降低一档",160,42,244,13,SET_MINT);
    else if (!m->settings_error) centred("L  /  R     切换设置",160,42,13,SET_WHITE);
    for (unsigned i=0;i<3;i++)
        settings_button(tabs[i],74+86*i,69,82,23,i==m->tab);
    if (m->tab==1) {
        settings_button("确定",160,194,96,23,m->focus==4);
        settings_button("返回",254,194,68,23,m->focus==5);
        return;
    }
    if (m->tab==0) {
        static const char *const label[]={"镜头灵敏度","上下反转","移动速度","特殊特效","场景抗锯齿"};
        static const char *const aa[AA_COUNT]={"无","2×","4×"};
        static const char *const sensitivity[]={"低","中","高"},*const speed[]={"慢","普通","快"};
        const char *values[]={sensitivity[p->sensitivity],p->invert ? "开启" : "关闭",
                              speed[p->speed],p->effects ? "开启" : "关闭",aa[p->aa]};
        for (unsigned i=0;i<GENERAL_ROWS;i++) {
            int y=GENERAL_TOP+GENERAL_STEP/2+i*GENERAL_STEP;
            if (i==m->focus) original_ui_draw("dialogue.fam",34,y-GENERAL_STEP/2,252,GENERAL_STEP,false);
            ui_fit(label[i],100,y,120,13,SET_WHITE);
            centred("<",174,y,13,SET_WHITE);
            ui_fit(values[i],215,y,66,13,i==m->focus ? SET_WHITE : SET_MINT);
            centred(">",256,y,13,SET_WHITE);
        }
    } else {
        for (unsigned i=0;i<15;i++) {
            int x=74+(i%3)*86,y=93+(i/3)*20;
            settings_button(names[i],x,y,82,19,m->focus==i);
            if (i==p->language) C2D_DrawRectSolid(x-27,y+6,.5f,54,3,SET_MINT);
        }
    }
    for (unsigned i=0;i<3;i++)
        settings_button(actions[i],74+86*i,197,82,23,m->focus==(m->tab==2 ? 15 : GENERAL_ROWS)+i);
}

void original_hud_about(void)
{
    C2D_DrawRectSolid(0,0,.5f,400,240,C2D_Color32(12,8,14,248));
    original_ui_draw("logo.zh",9,12,208,117,true);
    ui_fit("官方周边与联动清单",113,145,200,13,SET_MINT);
    ui_fit("手机扫码查看日文页面",113,167,200,13,SET_WHITE);
    ui_fit("在售情况以官方页面为准",113,187,200,10,SET_WHITE);
    centred("alliance-arts.co.jp/news-detail/3383/",200,219,13,SET_WHITE);
    C2D_DrawRectSolid(230,41,.5f,148,148,SET_WHITE);
    for (unsigned y=0;y<33;y++) {
        uint64_t bits=goods_qr[y];
        for (unsigned x=0;x<33;) {
            if (!(bits>>x&1)) { x++; continue; }
            unsigned start=x;
            while (bits>>x&1) x++;
            C2D_DrawRectSolid(238+start*4,49+y*4,.5f,(x-start)*4,4,0xff000000);
        }
    }
}

static void credits_draw(void)
{
    indexed_layer("title",0);
    C2D_DrawRectSolid(29,24,.5f,262,192,C2D_Color32(19,13,21,255));
    original_ui_dialogue(true,29,24,262,192);
    centred("原作   酒鬼女神的酒诡",160,42,13,SET_MINT);
    centred("开发   Alliance Arts / WHO YOU",160,64,13,SET_WHITE);
    centred("发行   Alliance Arts",160,82,13,SET_WHITE);
    centred("角色设计   odyk      配音   Nanahira",160,100,13,SET_WHITE);
    centred("音乐   Aiobahn +81",160,118,13,SET_WHITE);
    centred("© Alliance Arts Inc.",160,135,10,SET_WHITE);
    centred("PGSD_3DS（非官方移植）",160,163,13,SET_MINT);
    settings_button("B   返回",160,196,142,26,true);
}
