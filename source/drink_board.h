#pragma once
#include <stdbool.h>

/* BP_DrinkBoard uses a reversible 0..1 CurveFloat and linear VEase.
 * All coordinates below are metres in the converted scene's XZY axes. */
enum { SHELF_MS=250, SHUFFLE_MS=1167 };
typedef struct {
    unsigned elapsed;
    bool active,show,status;
} DrinkBoard;

static inline bool drink_board_update(DrinkBoard *b,bool active,bool show,bool status,unsigned ms)
{
    bool down=active && (show || status) && !b->show;
    if (!active) { *b=(DrinkBoard){0};return false; }
    /* Keep the rack on the same side throughout its return travel. */
    show=show || status;
    b->active=true;b->show=show;
    if (show || !b->elapsed) b->status=status;
    if (show) b->elapsed+=ms<SHELF_MS-b->elapsed ? ms : SHELF_MS-b->elapsed;
    else b->elapsed=ms<b->elapsed ? b->elapsed-ms : 0;
    return down;
}

static inline float drink_board_x(const DrinkBoard *b) { return b->status ? -.65f : 0; }
static inline float drink_board_y(const DrinkBoard *b) { return 3.05f-1.50f*b->elapsed/SHELF_MS; }
static inline bool drink_board_light(const DrinkBoard *b)
{
    return b->show && !b->status && b->elapsed==SHELF_MS;
}

static inline void drink_board_point(const DrinkBoard *b,unsigned slot,float out[3])
{
    float side=(float)slot-1;
    out[0]=drink_board_x(b)+side*.15f;
    out[1]=drink_board_y(b);
    out[2]=-1.4f-side*.001f;
}
