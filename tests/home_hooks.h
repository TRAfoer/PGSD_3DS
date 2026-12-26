#pragma once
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
