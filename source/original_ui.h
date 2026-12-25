#ifndef PGSD_ORIGINAL_UI_H
#define PGSD_ORIGINAL_UI_H

#include <stdbool.h>
#include <stdint.h>
#include "localization.h"

/* Fit one translated label or paragraph to a fixed LCD rectangle. */
void ui_fit(const char *s,float cx,float cy,float w,float px,uint32_t colour);
void ui_paragraph(const char *s,int x,int y,int w,int h,int px,uint32_t colour);

/* Optional original art. False means the ordinary prototype HUD should draw. */
bool original_ui_init(void);
void original_ui_close(void);
bool original_ui_available(void);
/* Once per frame, after C3D_FrameBegin's synchronization and before UI drawing. */
void original_ui_begin_frame(void);
void original_ui_prepare_table(bool challenge,const char *ribbon);
bool original_ui_card(unsigned face,float x,float y,float width,float height,float angle);
void original_ui_known_ring(float cx,float cy,float width,float height);
bool original_ui_table_art(unsigned cell,float x,float y,float w,float h,float angle);
bool original_ui_draw_source(unsigned source,float x,float y,float size);
bool original_ui_soul(unsigned icon,unsigned ms,float x,float y,float size);
/* At a synchronized scene transition, before drawing any widgets. */
void original_ui_release_widgets(void);
void original_ui_release_stills(void);
/* ID is a semantic alias or exact /Game package path from ui/manifest.json. */
bool original_ui_key(const char *id,float cx,float cy,float height,float opacity);
bool original_ui_draw(const char *id, float x, float y, float width, float height, bool contain);
/* A standalone copy lets one overlay coexist with a different resident atlas. */
bool original_ui_overlay(const char *id,float x,float y,float width,float height,float opacity,bool standalone);
bool original_ui_button(unsigned state, float x, float y, float width, float height);
bool original_ui_dialogue(bool secondary, float x, float y, float width, float height);
bool original_ui_number(int value, float centre_x, float centre_y, float height, bool focus);
void original_ui_fate_cup(bool selected,float x,float y,float angle);
bool original_ui_cup(bool selected, float x, float y, float width, float height);
/* Exact source widget template, with its 1920x1080 canvas fitted to the rectangle. */
bool original_ui_page(const char *widget, float x, float y, float width, float height);
bool original_ui_layer(const char *id,float x,float y,float width,float height,float opacity);
/* Original MiSans subset; codepoint wrapping includes Chinese with no spaces. */
bool original_ui_text(const char *utf8, float x, float y, float max_width, float pixels, uint32_t colour);
/* Exact maximum line advance in the same original-font pixels used by text(). */
float original_ui_text_width(const char *utf8, float pixels);

#endif
