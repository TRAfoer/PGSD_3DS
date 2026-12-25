#pragma once
#include <stdbool.h>
#include <stddef.h>
#ifdef PGSD_LOCALE
bool locale_select(unsigned language);
unsigned locale_current(void);
const char *locale_text(const char *key,const char *fallback);
#else
static inline unsigned locale_current(void) { return 0; }
static inline const char *locale_text(const char *key,const char *fallback)
{
    (void)key;
    return fallback;
}
#endif

/* Whole labels only. Never localize identifiers or individual lines after wrapping. */
static inline const char *ui_label(const char *s)
{
    if (!locale_current() || !s) return s;
    for (const unsigned char *p=(const unsigned char*)s;*p;p++)
        if (*p>=0xe4 && *p<=0xe9) return locale_text(NULL,s);
    return s;
}
