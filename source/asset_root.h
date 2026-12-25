#pragma once

/* The standalone CIA streams its payloads from the installed RomFS. */
#if defined(PGSD_BATTLE_TOUCH) && !defined(PGSD_EMBEDDED_ASSETS)
#define PGSD_PAYLOAD "sdmc:/3ds/PGSD_3DS/assets/runtime/"
#else
#define PGSD_PAYLOAD "romfs:/"
#endif
