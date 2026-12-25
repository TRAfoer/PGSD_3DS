/* Minimal native probe for custom-font normalization and original minus artwork. */
#include <3ds.h>
#include <citro2d.h>
#include "original_ui.h"

int main(void)
{
    gfxInitDefault();
    romfsInit();
    C3D_Init(C3D_DEFAULT_CMDBUF_SIZE);
    C2D_Init(C2D_DEFAULT_MAX_OBJECTS);
    C2D_Prepare();
    C3D_RenderTarget *top=C2D_CreateScreenTarget(GFX_TOP,GFX_LEFT);
    C3D_RenderTarget *bottom=C2D_CreateScreenTarget(GFX_BOTTOM,GFX_LEFT);
    if (!original_ui_init()) return 2;
    while (aptMainLoop()) {
        hidScanInput();
        if (hidKeysDown()&KEY_START) break;
        if (!C3D_FrameBegin(C3D_FRAME_SYNCDRAW)) continue;
        original_ui_begin_frame();
        C2D_TargetClear(top,C2D_Color32(30,25,30,255));
        C2D_SceneBegin(top);
        original_ui_text("梵 醉酒度 硬币 暂停",15,20,370,12,C2D_Color32(255,255,255,255));
        original_ui_text("梵 醉酒度 硬币 暂停",15,50,370,14,C2D_Color32(255,255,255,255));
        original_ui_text("梵 醉酒度 硬币 暂停",15,85,370,18,C2D_Color32(255,255,255,255));
        original_ui_number(-1,90,150,27,false);
        original_ui_number(2,180,150,27,false);
        original_ui_number(4,270,150,27,false);
        C2D_TargetClear(bottom,C2D_Color32(30,25,30,255));
        C2D_SceneBegin(bottom);
        original_ui_text("这是原作字体的中文换行测试，没有空格也应在掌机屏幕宽度内换行。",12,22,296,14,C2D_Color32(255,255,255,255));
        C3D_FrameEnd(0);
    }
    original_ui_close();
    C2D_Fini();
    C3D_Fini();
    romfsExit();
    gfxExit();
    return 0;
}
