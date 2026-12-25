/* Native rendering probe: source array timing, alpha and UMG mirror orientation. */
#include <3ds.h>
#include <citro2d.h>
#include <string.h>
#include "original_player.h"
#include "original_presentation.h"

static OriginalPresentationState state;
const OriginalPresentationState *original_presentation_state(void) { return &state; }
void original_presentation_player_frame(unsigned frame,bool finished)
{
    state.player_frame=frame;
    if (finished && state.player_auto_remove) state.player_visible=false;
}

int main(void)
{
    gfxInitDefault();romfsInit();
    C3D_Init(C3D_DEFAULT_CMDBUF_SIZE);C2D_Init(C2D_DEFAULT_MAX_OBJECTS);C2D_Prepare();
    C3D_RenderTarget *top=C2D_CreateScreenTarget(GFX_TOP,GFX_LEFT);
    C3D_RenderTarget *bottom=C2D_CreateScreenTarget(GFX_BOTTOM,GFX_LEFT);
    if (!original_player_init()) return 2;
    original_player_style(true,false,0,0,0,0);
    state.player_visible=true;state.player_max_frame=24;
    strcpy(state.player_array,"62e511ff226b3e99");
    unsigned frame=0;
    while (aptMainLoop()) {
        hidScanInput();if (hidKeysDown()&KEY_START) break;
        if (!C3D_FrameBegin(C3D_FRAME_SYNCDRAW)) continue;
        state.player_elapsed_ms=frame*1000/60;
        C2D_TargetClear(top,C2D_Color32(24,36,56,255));C2D_SceneBegin(top);
        C2D_DrawRectSolid(0,0,0,200,120,C2D_Color32(50,65,85,255));
        C2D_DrawRectSolid(200,120,0,200,120,C2D_Color32(50,65,85,255));
        original_player_draw(400,240);
        C2D_TargetClear(bottom,C2D_Color32(24,36,56,255));C2D_SceneBegin(bottom);
        C3D_FrameEnd(0);++frame;
    }
    original_player_close();C2D_Fini();C3D_Fini();romfsExit();gfxExit();return 0;
}
