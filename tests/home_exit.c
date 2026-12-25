/* Emulator-only link wrapper. Dispatch the installed APT callbacks in the
 * SDK's order, including Citro3D's suspend hook. Azahar has no HOME menu. */
#include <3ds.h>

bool __real_aptMainLoop(void);
bool aptDspSleep(void);
void aptDspWakeup(void);
void aptDspCancel(void);

static void noop(APT_HookType type,void *data) { (void)type; (void)data; }

static void dispatch(APT_HookType type)
{
    /* aptHook moves the previous head into the supplied cookie. */
    aptHookCookie previous;
    aptHook(&previous,noop,NULL);
    for (aptHookCookie *it=&previous;it && it->callback;it=it->next)
        it->callback(type,it->param);
    aptUnhook(&previous);
}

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
