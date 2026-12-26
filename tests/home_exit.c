/* Emulator-only link wrapper. Dispatch the installed APT callbacks in the
 * SDK's order, including Citro3D's suspend hook. Azahar has no HOME menu. */
#include "home_hooks.h"

bool __wrap_aptMainLoop(void)
{
    static unsigned frame;
    if (!__real_aptMainLoop()) return false;
    ++frame;
    if (frame==20 || frame==65) {
        dispatch(APTHOOK_ONSUSPEND);
        bool dsp=aptDspSleep();
        if (frame==20) {
            dispatch(APTHOOK_ONRESTORE);
            if (dsp) aptDspWakeup();
            const char msg[]="PGSD test HOME restored\n";
            svcOutputDebugString(msg,sizeof(msg)-1);
        } else {
            if (dsp) aptDspCancel();
            const char msg[]="PGSD test HOME cancelled\n";
            svcOutputDebugString(msg,sizeof(msg)-1);
            return false;
        }
    }
    return true;
}
